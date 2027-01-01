"""Routes HTTP."""

import asyncio
import hashlib
import ipaddress
import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import formats, i18n, youtube, ytdlp
from .auth import COOKIE, MAX_LENGTH, MIN_LENGTH, SESSION_SECONDS, Auth
from .jobs import (DiskFull, Job, Manager, PreviewBusy, PreviewFailed, Previews, QueueFull,
                   TooManyJobs)

HERE = Path(__file__).parent
STATIC = HERE / "static"


auth = Auth(initial=os.environ.get("SITE_PASSWORD", ""))
STYLE = hashlib.sha256((STATIC / "style.css").read_bytes()).hexdigest()[:12]


def render_page(name: str, lang: str) -> str:
    """La page reçoit textes, formats et sites du serveur : rien à recopier."""
    catalogue = formats.catalogue()
    for fmt in catalogue.values():
        fmt["note"] = i18n.translate(fmt["note"], lang)
    page = (HERE / f"{name}.html").read_text()
    page = page.replace("__HEAD__", (HERE / "head.html").read_text()).replace("__STYLE__", STYLE)
    page = page.replace("__ACCOUNT__", '<a href="/account">[[Compte]]</a> ' if auth.enabled else "")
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


PAGES = {(name, lang): render_page(name, lang)
         for name in ("index", "login", "account") for lang in i18n.LANGUAGES}
manager = Manager()
previews = Previews()


@asynccontextmanager
async def lifespan(_: FastAPI):
    await manager.start()
    yield
    await manager.stop()


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC))

# Accessibles sans connexion. L'adresse d'un fichier est impossible à deviner, et elle est
# envoyée dans les notifications.
OPEN = re.compile(r"/healthz|/static/.+|/api/login|/api/jobs/[\w-]{22}/file")


class RequireLogin:
    """Refuse tout le reste aux visiteurs non connectés, si un mot de passe est défini."""

    def __init__(self, inner) -> None:
        self.inner = inner

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and auth.enabled:
            request = Request(scope)
            if not OPEN.fullmatch(scope["path"]) and not auth.valid(request.cookies.get(COOKIE)):
                if scope["path"].startswith("/api/"):
                    text = i18n.translate("Connecte-toi d'abord.", language(request))
                    response = JSONResponse({"error": text}, 401)
                else:
                    response = page(request, "login")
                return await response(scope, receive, send)
        await self.inner(scope, receive, send)


app.add_middleware(RequireLogin)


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
    if auth.enabled and data["error"] == ytdlp.SITE_BLOCKED_ERROR and ytdlp.is_youtube(job.url):
        data["error"] = ytdlp.BLOCKED_ERROR
    return {**data, "error": i18n.translate(data["error"], language(request))}


def find(job_id: str) -> Job:
    job = manager.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Cette tâche n'existe plus ou a expiré.")
    return job


def page(request: Request, name: str) -> HTMLResponse:
    chosen = request.query_params.get("lang")
    lang = chosen if chosen in i18n.LANGUAGES else language(request)
    response = HTMLResponse(PAGES[name, lang], headers={
        "Cache-Control": "no-cache", "Vary": "Accept-Language, Cookie"})
    if chosen in i18n.LANGUAGES:
        response.set_cookie("lang", lang, max_age=365 * 86400, httponly=True, samesite="lax")
    return response


@app.get("/")
async def index(request: Request):
    return page(request, "index")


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
    return body


def raw_url(body: dict) -> str:
    return body["url"] if isinstance(body.get("url"), str) else ""


def video_url(body: dict) -> str:
    url = ytdlp.normalize_url(raw_url(body))
    if not url:
        raise HTTPException(400, "Ce lien n'est pas valide ou vient d'un site non pris en charge.")
    return url


@app.post("/api/preview")
async def preview(request: Request):
    """Aperçu d'une vidéo, ou {"playlist": …} pour un lien de playlist."""
    body = await read_body(request)
    playlist = ytdlp.playlist_url(raw_url(body), mixed=body.get("playlist") is True)
    url = playlist or video_url(body)
    try:
        result = await previews.get(url, client_key(request), bool(playlist))
        return {"playlist": result} if playlist else result
    except PreviewBusy:
        raise HTTPException(429, "Trop d'aperçus en cours.")
    except PreviewFailed as exc:
        text = str(exc)
        if auth.enabled and text == ytdlp.SITE_BLOCKED_ERROR and ytdlp.is_youtube(url):
            text = ytdlp.BLOCKED_ERROR
        raise HTTPException(422, text)


@app.post("/api/jobs", status_code=202)
async def create_job(request: Request):
    body = await read_body(request)
    if ytdlp.playlist_url(raw_url(body)):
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


# --- Compte : seulement si un mot de passe est défini ---

login_slots = asyncio.Semaphore(2)  # vérifier un mot de passe coûte cher, exprès
cookie_lock = asyncio.Lock()


def require_account() -> None:
    if not auth.enabled:
        raise HTTPException(404, "Page introuvable.")


def open_session(request: Request, response: Response) -> Response:
    response.set_cookie(COOKIE, auth.token(), max_age=SESSION_SECONDS, httponly=True, samesite="lax",
                        secure=request.headers.get("x-forwarded-proto") == "https")
    return response


async def verify(request: Request, password) -> None:
    client = client_key(request)
    async with login_slots:
        if auth.too_many(client):
            raise HTTPException(429, "Trop d'essais. Réessaie dans 15 minutes.")
        if (not isinstance(password, str) or len(password) > MAX_LENGTH
                or not await asyncio.to_thread(auth.check, password)):
            auth.failed(client)
            raise HTTPException(403, "Mot de passe incorrect.")


@app.get("/account")
async def account(request: Request):
    require_account()
    return page(request, "account")


@app.post("/api/login", status_code=204)
async def login(request: Request):
    require_account()
    await verify(request, (await read_body(request)).get("password"))
    return open_session(request, Response(status_code=204))


@app.post("/api/logout", status_code=204)
async def logout(request: Request):
    require_account()
    if (await read_body(request)).get("everywhere") is True:
        auth.logout_everywhere()
    response = Response(status_code=204)
    response.delete_cookie(COOKIE)
    return response


@app.post("/api/password", status_code=204)
async def change_password(request: Request):
    require_account()
    body = await read_body(request)
    new = body.get("new")
    if not isinstance(new, str) or not MIN_LENGTH <= len(new) <= MAX_LENGTH:
        raise HTTPException(422, "Le mot de passe doit faire au moins 8 caractères.")
    await verify(request, body.get("current"))
    await asyncio.to_thread(auth.set_password, new)
    return open_session(request, Response(status_code=204))


def youtube_state() -> dict:
    """Jamais le cookie lui-même."""
    saved = youtube.COOKIES.stat().st_mtime if youtube.COOKIES.exists() else None
    return {**youtube.status(), "cookie_at": saved}


@app.get("/api/youtube")
async def get_youtube():
    require_account()
    return youtube_state()


@app.put("/api/youtube")
async def set_youtube(request: Request):
    require_account()
    text = (await read_body(request)).get("cookie")
    cookies = youtube.parse_cookies(text) if isinstance(text, str) else None
    if not cookies:
        raise HTTPException(422, "Ce n'est pas le cookie d'un compte YouTube connecté (LOGIN_INFO manque).")
    async with cookie_lock:
        if problem := await asyncio.to_thread(youtube.test_cookies, cookies):
            raise HTTPException(422, problem)
        youtube.save_cookies(cookies)
    return youtube_state()


@app.delete("/api/youtube")
async def delete_youtube():
    require_account()
    youtube.COOKIES.unlink(missing_ok=True)
    return youtube_state()
