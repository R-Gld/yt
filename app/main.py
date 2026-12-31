"""Routes HTTP."""

import asyncio
import ipaddress
import json
import os
import signal
import time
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
THEME = os.environ.get("THEME", "")


def page_source() -> str:
    """Page par défaut, ou app/themes/<THEME>.html, qui reprend le script de index.html."""
    page = (HERE / "index.html").read_text()
    if not THEME:
        return page
    themes = {path.stem: path for path in (HERE / "themes").glob("*.html")}
    if THEME not in themes:
        raise SystemExit(f"THEME inconnu : {THEME}. Choix : {', '.join(sorted(themes))}")
    script = page[page.rindex("<script>"):page.rindex("</script>") + len("</script>")]
    return themes[THEME].read_text().replace("__SCRIPT__", script)


def render_page(lang: str) -> str:
    """La page reçoit textes, formats et sites du serveur : rien à recopier."""
    catalogue = formats.catalogue()
    for fmt in catalogue.values():
        fmt["note"] = i18n.translate(fmt["note"], lang)
    page = page_source()
    page = i18n.MARKER.sub(lambda match: i18n.translate(match[1], lang), page)
    other = "en" if lang == "fr" else "fr"
    return (
        page.replace("__LANG__", lang)
        .replace("__OTHER_LANG__", other)
        .replace("__OTHER_LANG_NAME__", {"fr": "Français", "en": "English"}[other])
        .replace("__OTHER_LANG_CODE__", other.upper())
        .replace("__STRINGS__", json.dumps(i18n.EN if lang == "en" else {}, ensure_ascii=False))
        .replace("__FORMATS__", json.dumps(catalogue, ensure_ascii=False))
        .replace("__SITES__", ", ".join(["YouTube", *ytdlp.SITES]))
        .replace("{n}", str(len(ytdlp.SITES) - 2), 1)
    )


PAGES = {lang: render_page(lang) for lang in i18n.LANGUAGES}
manager = Manager()
previews = Previews()


async def restart_nightly() -> None:
    """Redémarre entre 4 h et 5 h, hors téléchargement : entrypoint.sh met alors yt-dlp à jour."""
    started = time.monotonic()
    while True:
        await asyncio.sleep(60)
        active = any(job.status not in ("done", "error") for job in manager.jobs.values())
        if time.localtime().tm_hour == 4 and time.monotonic() - started > 7200 and not active:
            os.kill(os.getpid(), signal.SIGTERM)
            return


@asynccontextmanager
async def lifespan(_: FastAPI):
    await manager.start()
    nightly = asyncio.create_task(restart_nightly()) if os.environ.get("NIGHTLY_RESTART") == "1" else None
    yield
    if nightly:
        nightly.cancel()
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
    # `active` sert à deploy/update.sh : tâches qu'un redémarrage ferait perdre.
    active = sum(job.status not in ("done", "error") for job in manager.jobs.values())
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
async def read_body(request: Request) -> dict:
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Le corps doit être au format JSON.")
    try:
        body = json.loads(await request.body())
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(422, "Requête invalide.")
    if not isinstance(body.get("url"), str):
        body["url"] = ""
    return body


def video_url(body: dict) -> str:
    url = ytdlp.normalize_url(body["url"])
    if not url:
        raise HTTPException(400, "Ce lien n'est pas valide ou vient d'un site non pris en charge.")
    return url


@app.post("/api/preview")
async def preview(request: Request):
    """Aperçu d'une vidéo, ou {"playlist": …} pour un lien de playlist."""
    body = await read_body(request)
    playlist = ytdlp.playlist_url(body["url"], mixed=body.get("playlist") is True)
    url = playlist or video_url(body)
    try:
        result = await previews.get(url, client_key(request), bool(playlist))
        return {"playlist": result} if playlist else result
    except PreviewBusy:
        raise HTTPException(429, "Trop d'aperçus en cours.")
    except PreviewFailed as exc:
        raise HTTPException(422, str(exc))


@app.post("/api/jobs", status_code=202)
async def create_job(request: Request):
    body = await read_body(request)
    if ytdlp.playlist_url(body["url"]):
        raise HTTPException(422, "C'est une playlist : colle ce lien seul, puis choisis les titres.")
    url = video_url(body)
    fmt, quality = body.get("format"), body.get("quality")
    start, end = body.get("start"), body.get("end")
    if not ytdlp.valid_choice(fmt, quality):
        raise HTTPException(422, "Format ou qualité invalide.")
    if not formats.FORMATS[fmt].qualities:
        quality = None
    if error := ytdlp.range_error(fmt, start, end):
        raise HTTPException(422, error)

    title, artist = body.get("title"), body.get("artist")
    if ytdlp.tag_error(title) or ytdlp.tag_error(artist):
        raise HTTPException(422, "Titre ou artiste invalide.")
    options = {"keep_long": body.get("keep_long") is True}
    if formats.FORMATS[fmt].kind == "audio":
        options |= {"tag_title": (title or "").strip() or None,
                    "tag_artist": (artist or "").strip() or None}
    # Sans effet ailleurs que sur YouTube, ni sur un extrait, dont les temps seraient décalés.
    if start is None and end is None and ytdlp.is_youtube(url):
        options["skip_sponsors"] = body.get("skip_sponsors") is True

    try:
        return {"id": manager.add(url, fmt, quality, client_key(request), start, end, **options).id}
    except TooManyJobs:
        raise HTTPException(429, "Tu as déjà 30 téléchargements en cours ou en attente.")
    except QueueFull:
        raise HTTPException(429, "La file d'attente est pleine. Réessaie dans quelques minutes.")
    except DiskFull:
        raise HTTPException(507, ytdlp.DISK_ERROR)


@app.get("/api/jobs")
async def get_jobs(request: Request, ids: str = ""):
    """État de plusieurs tâches ; null pour celles qui n'existent plus."""
    wanted = ids.split(",")[:200]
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
