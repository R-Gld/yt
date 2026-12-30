"""Routes HTTP."""

import ipaddress
import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import formats, ytdlp
from .jobs import (DiskFull, Job, Manager, PreviewBusy, PreviewFailed, Previews, QueueFull,
                   TooManyJobs)

HERE = Path(__file__).parent
STATIC = HERE / "static"
# La page reçoit le catalogue des formats et la liste des sites : rien à recopier.
PAGE = (
    (HERE / "index.html").read_text()
    .replace("__FORMATS__", json.dumps(formats.catalogue(), ensure_ascii=False))
    .replace("__SITES__", ", ".join(["YouTube", *ytdlp.SITES]))
    .replace("__OTHER_SITES__", str(len(ytdlp.SITES) - 2))
)
manager = Manager()
previews = Previews()


@asynccontextmanager
async def lifespan(_: FastAPI):
    await manager.start()
    yield
    await manager.stop()


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC))


@app.exception_handler(StarletteHTTPException)
async def http_error(_: Request, exc: StarletteHTTPException):
    messages = {"Not Found": "Page introuvable.", "Method Not Allowed": "Méthode non autorisée."}
    return JSONResponse({"error": messages.get(exc.detail, exc.detail)}, exc.status_code,
                        headers=exc.headers)


@app.exception_handler(Exception)
async def server_error(_: Request, __: Exception):
    return JSONResponse({"error": "Erreur interne du serveur."}, 500)


def find(job_id: str) -> Job:
    job = manager.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Cette tâche n'existe plus ou a expiré.")
    return job


@app.get("/")
async def index():
    return HTMLResponse(PAGE, headers={"Cache-Control": "no-cache"})


@app.get("/healthz")
async def healthz():
    return {"ok": True}


def client_key(request: Request) -> str:
    """Identifie un visiteur. X-Real-IP est toujours écrasé par Apache."""
    raw = request.headers.get("x-real-ip") or (request.client.host if request.client else "")
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return raw
    if ip.version == 6:  # un foyer dispose d'un /64 entier
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


# Le corps est lu à la main : exiger application/json bloque les requêtes venant
# d'autres sites (CSRF), et chaque erreur garde la forme {"error": ...}.
async def read_body(request: Request) -> tuple[dict, str]:
    """Renvoie le corps JSON et l'URL validée."""
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Le corps doit être au format JSON.")
    try:
        body = json.loads(await request.body())
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(422, "Requête invalide.")
    raw_url = body.get("url")
    url = ytdlp.normalize_url(raw_url) if isinstance(raw_url, str) else None
    if not url:
        raise HTTPException(400, "Ce lien n'est pas valide ou vient d'un site non pris en charge.")
    return body, url


@app.post("/api/preview")
async def preview(request: Request):
    _, url = await read_body(request)
    try:
        return await previews.get(url, client_key(request))
    except PreviewBusy:
        raise HTTPException(429, "Trop d'aperçus en cours.")
    except PreviewFailed as exc:
        raise HTTPException(422, str(exc))


@app.post("/api/jobs", status_code=202)
async def create_job(request: Request):
    body, url = await read_body(request)
    fmt, quality = body.get("format"), body.get("quality")
    start, end = body.get("start"), body.get("end")
    if not ytdlp.valid_choice(fmt, quality):
        raise HTTPException(422, "Format ou qualité invalide.")
    if not formats.FORMATS[fmt].qualities:
        quality = None
    if error := ytdlp.range_error(fmt, start, end):
        raise HTTPException(422, error)

    try:
        return {"id": manager.add(url, fmt, quality, client_key(request), start, end).id}
    except TooManyJobs:
        raise HTTPException(429, "Tu as déjà 3 téléchargements en cours ou en attente.")
    except QueueFull:
        raise HTTPException(429, "La file d'attente est pleine. Réessaie dans quelques minutes.")
    except DiskFull:
        raise HTTPException(507, ytdlp.DISK_ERROR)


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str):
    return manager.public(find(job_id))


@app.delete("/api/jobs/{job_id}", status_code=204)
async def delete_job(job_id: str):
    await manager.cancel(find(job_id))
    return Response(status_code=204)


@app.get("/api/jobs/{job_id}/file")
async def get_file(job_id: str):
    job = find(job_id)
    if job.status != "done":
        raise HTTPException(404, "Le fichier n'est pas disponible.")
    return FileResponse(job.file, filename=job.file.name)
