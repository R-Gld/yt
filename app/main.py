"""Routes HTTP."""

import ipaddress
import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import formats, i18n, ytdlp
from .jobs import (DiskFull, Job, Manager, PreviewBusy, PreviewFailed, Previews, QueueFull,
                   TooManyJobs)

HERE = Path(__file__).parent
STATIC = HERE / "static"


def render_page(lang: str) -> str:
    """La page reçoit textes, formats et sites du serveur : rien à recopier."""
    catalogue = formats.catalogue()
    for fmt in catalogue.values():
        fmt["note"] = i18n.translate(fmt["note"], lang)
    page = (HERE / "index.html").read_text()
    page = i18n.MARKER.sub(lambda match: i18n.translate(match[1], lang), page)
    other = "en" if lang == "fr" else "fr"
    return (
        page.replace("__LANG__", lang)
        .replace("__OTHER_LANG__", other)
        .replace("__OTHER_LANG_NAME__", {"fr": "Français", "en": "English"}[other])
        .replace("__STRINGS__", json.dumps(i18n.EN if lang == "en" else {}, ensure_ascii=False))
        .replace("__FORMATS__", json.dumps(catalogue, ensure_ascii=False))
        .replace("__SITES__", ", ".join(["YouTube", *ytdlp.SITES]))
        .replace("{n}", str(len(ytdlp.SITES) - 2), 1)
    )


PAGES = {lang: render_page(lang) for lang in i18n.LANGUAGES}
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
async def http_error(request: Request, exc: StarletteHTTPException):
    messages = {"Not Found": "Page introuvable.", "Method Not Allowed": "Méthode non autorisée."}
    text = i18n.translate(messages.get(exc.detail, exc.detail), language(request))
    return JSONResponse({"error": text}, exc.status_code, headers=exc.headers)


@app.exception_handler(Exception)
async def server_error(request: Request, _: Exception):
    text = i18n.translate("Erreur interne du serveur.", language(request))
    return JSONResponse({"error": text}, 500)


def language(request: Request) -> str:
    return i18n.choose(request.cookies.get("lang"), request.headers.get("accept-language", ""))


def public(request: Request, job: Job) -> dict:
    data = manager.public(job)
    return {**data, "error": i18n.translate(data["error"], language(request))}


def find(job_id: str) -> Job:
    job = manager.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Cette tâche n'existe plus ou a expiré.")
    return job


@app.get("/")
async def index(request: Request):
    chosen = request.query_params.get("lang")
    lang = chosen if chosen in i18n.LANGUAGES else language(request)
    response = HTMLResponse(PAGES[lang], headers={
        "Cache-Control": "no-cache", "Vary": "Accept-Language, Cookie"})
    if chosen in i18n.LANGUAGES:
        response.set_cookie("lang", lang, max_age=365 * 86400, httponly=True, samesite="lax")
    return response


@app.get("/healthz")
async def healthz():
    # `active` sert à deploy/update.sh : tâches à finir et fichiers encore disponibles,
    # qu'un redémarrage ferait perdre.
    active = sum(job.status != "error" for job in manager.jobs.values())
    return {"ok": True, "active": active}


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
        raise HTTPException(429, "Tu as déjà 10 téléchargements en cours ou en attente.")
    except QueueFull:
        raise HTTPException(429, "La file d'attente est pleine. Réessaie dans quelques minutes.")
    except DiskFull:
        raise HTTPException(507, ytdlp.DISK_ERROR)


@app.get("/api/jobs")
async def get_jobs(request: Request, ids: str = ""):
    """État de plusieurs tâches ; null pour celles qui n'existent plus."""
    wanted = ids.split(",")[:50]
    return {key: public(request, manager.jobs[key]) if key in manager.jobs else None
            for key in wanted if key}


@app.get("/api/jobs/{job_id}")
async def get_job(request: Request, job_id: str):
    return public(request, find(job_id))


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
