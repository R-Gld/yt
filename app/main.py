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
from .auth import COOKIE, MAX_LENGTH, MIN_LENGTH, NAME, SESSION_SECONDS, Auth, generate_password
from .jobs import (DiskFull, Job, Manager, PreviewBusy, PreviewFailed, Previews, QueueFull,
                   TooManyJobs)

HERE = Path(__file__).parent
STATIC = HERE / "static"


auth = Auth(setup_code=os.environ.get("SETUP_CODE", ""))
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
         for name in ("index", "login", "setup", "account") for lang in i18n.LANGUAGES}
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
OPEN = re.compile(r"/healthz|/static/.+|/api/login|/api/setup|/api/jobs/[\w-]{22}/file")


class RequireLogin:
    """Refuse tout le reste aux visiteurs non connectés, si les comptes sont activés."""

    def __init__(self, inner) -> None:
        self.inner = inner

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and auth.enabled:
            request = Request(scope)
            scope["account"] = auth.identify(request.cookies.get(COOKIE))
            if not OPEN.fullmatch(scope["path"]) and not scope["account"]:
                if scope["path"].startswith("/api/"):
                    text = i18n.translate("Connecte-toi d'abord.", language(request))
                    response = JSONResponse({"error": text}, 401)
                else:
                    response = page(request, "login" if auth.users else "setup")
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
    error = explain_block(request, data["error"], job.url)
    return {**data, "error": i18n.translate(error, language(request))}


def explain_block(request: Request, error: str | None, url: str) -> str | None:
    """Si YouTube bloque le serveur, dit quoi faire selon le compte."""
    account = account_of(request)
    if not account or error != ytdlp.SITE_BLOCKED_ERROR or not ytdlp.is_youtube(url):
        return error
    return ytdlp.BLOCKED_ADMIN_ERROR if account["admin"] else ytdlp.BLOCKED_USER_ERROR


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


def account_of(request: Request) -> dict | None:
    return request.scope.get("account")


def client_key(request: Request) -> str:
    """Identifie qui télécharge : un compte, sinon une adresse."""
    account = account_of(request)
    return f"compte {account['id']}" if account else address_key(request)


def address_key(request: Request) -> str:
    """X-Real-IP est toujours écrasé par Apache."""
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
        raise HTTPException(422, explain_block(request, str(exc), url))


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


# --- Comptes : seulement si SETUP_CODE est défini ---

login_slots = asyncio.Semaphore(2)  # vérifier un mot de passe coûte cher, exprès
cookie_lock = asyncio.Lock()


def require_account(request: Request, admin: bool = False) -> dict:
    account = account_of(request)
    if not account:
        raise HTTPException(404, "Page introuvable.")
    if admin and not account["admin"]:
        raise HTTPException(403, "Réservé aux administrateurs.")
    return account


def open_session(request: Request, name: str) -> Response:
    response = Response(status_code=204)
    response.set_cookie(COOKIE, auth.token(name), max_age=SESSION_SECONDS, httponly=True,
                        samesite="lax", secure=request.headers.get("x-forwarded-proto") == "https")
    return response


def text_field(body: dict, key: str) -> str:
    value = body.get(key)
    return value if isinstance(value, str) and len(value) <= MAX_LENGTH else ""


def valid_name(body: dict) -> str:
    name = text_field(body, "name").strip().lower()
    if not NAME.fullmatch(name):
        raise HTTPException(422, "Le nom doit faire 2 à 32 caractères : lettres sans accent, chiffres, point, tiret.")
    return name


def valid_password(body: dict, key: str) -> str:
    password = text_field(body, key)
    if len(password) < MIN_LENGTH:
        raise HTTPException(422, "Le mot de passe doit faire au moins 8 caractères.")
    return password


async def verify(request: Request, message: str, function, *args) -> None:
    """Vérifie un secret, avec un nombre d'essais limité par adresse."""
    client = address_key(request)
    async with login_slots:
        if auth.too_many(client):
            raise HTTPException(429, "Trop d'essais. Réessaie dans 15 minutes.")
        if not await asyncio.to_thread(function, *args):
            auth.failed(client)
            raise HTTPException(403, message)


@app.get("/account")
async def account_page(request: Request):
    require_account(request)
    return page(request, "account")


@app.post("/api/setup", status_code=204)
async def setup(request: Request):
    if not auth.enabled or auth.users:
        raise HTTPException(404, "Page introuvable.")
    body = await read_body(request)
    name, password = valid_name(body), valid_password(body, "password")
    await verify(request, "Code d'installation incorrect.",
                 auth.create_first, text_field(body, "code"), name, password)
    return open_session(request, name)


@app.post("/api/login", status_code=204)
async def login(request: Request):
    if not auth.enabled:
        raise HTTPException(404, "Page introuvable.")
    body = await read_body(request)
    name = text_field(body, "name").strip().lower()
    await verify(request, "Nom ou mot de passe incorrect.",
                 auth.check, name, text_field(body, "password"))
    return open_session(request, name)


@app.post("/api/logout", status_code=204)
async def logout(request: Request):
    account = require_account(request)
    if (await read_body(request)).get("everywhere") is True:
        auth.logout_everywhere(account["name"])
    response = Response(status_code=204)
    response.delete_cookie(COOKIE)
    return response


@app.post("/api/password", status_code=204)
async def change_password(request: Request):
    name = require_account(request)["name"]
    body = await read_body(request)
    new = valid_password(body, "new")
    await verify(request, "Mot de passe incorrect.", auth.check, name, text_field(body, "current"))
    await asyncio.to_thread(auth.set_password, name, new)
    return open_session(request, name)


@app.get("/api/me")
async def me(request: Request):
    account = require_account(request)
    return {"name": account["name"], "admin": account["admin"]}


@app.get("/api/users")
async def list_users(request: Request):
    require_account(request, admin=True)
    return [{"name": name, "admin": user["admin"], "created": user["created"]}
            for name, user in auth.users.items()]


@app.post("/api/users", status_code=201)
async def add_user(request: Request):
    """Le mot de passe est généré, et renvoyé cette seule fois."""
    require_account(request, admin=True)
    body = await read_body(request)
    name = valid_name(body)
    password = await asyncio.to_thread(auth.add, name, body.get("admin") is True)
    if not password:
        raise HTTPException(409, "Ce nom est déjà pris.")
    return {"name": name, "password": password}


def other_user(request: Request, name: str) -> None:
    """Un admin ne peut ni se supprimer ni se rétrograder : il en reste donc toujours un."""
    if require_account(request, admin=True)["name"] == name:
        raise HTTPException(409, "Tu ne peux pas faire ça sur ton propre compte.")
    if name not in auth.users:
        raise HTTPException(404, "Ce compte n'existe pas.")


@app.patch("/api/users/{name}")
async def update_user(request: Request, name: str):
    """{"admin": bool} change le rôle ; {"reset": true} donne un nouveau mot de passe."""
    other_user(request, name)
    body = await read_body(request)
    if isinstance(body.get("admin"), bool):
        auth.update(name, admin=body["admin"])
    if body.get("reset") is True:
        password = generate_password()
        await asyncio.to_thread(auth.set_password, name, password)
        return {"name": name, "password": password}
    return {"name": name}


@app.delete("/api/users/{name}", status_code=204)
async def delete_user(request: Request, name: str):
    other_user(request, name)
    auth.remove(name)
    return Response(status_code=204)


def youtube_state() -> dict:
    """Jamais le cookie lui-même."""
    saved = youtube.COOKIES.stat().st_mtime if youtube.COOKIES.exists() else None
    return {**youtube.status(), "cookie_at": saved}


@app.get("/api/youtube")
async def get_youtube(request: Request):
    require_account(request, admin=True)
    return youtube_state()


@app.put("/api/youtube")
async def set_youtube(request: Request):
    require_account(request, admin=True)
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
async def delete_youtube(request: Request):
    require_account(request, admin=True)
    youtube.COOKIES.unlink(missing_ok=True)
    return youtube_state()
