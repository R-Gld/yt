"""File d'attente et aperçus, en mémoire. Chaque tâche est un sous-processus yt-dlp."""

import asyncio
import json
import logging
import os
import secrets
import shutil
import signal
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from pathlib import Path

from . import formats, notify, youtube, ytdlp

DATA = Path("/data")
MAX_RUNNING = 3
MAX_QUEUED = 100
MAX_RUNNING_PER_CLIENT = 1
MAX_ACTIVE_PER_CLIENT = 30  # en cours + en attente
MAX_PREVIEWS = 3
MAX_PREVIEWS_PER_CLIENT = 2
PREVIEW_TIMEOUT = 30
PREVIEW_CACHE_SECONDS = 600
PREVIEW_CACHE_SIZE = 100
MAX_FOLDER_BYTES = 50 * 1024**3  # fusion comprise, qui double la place utilisée
MIN_FREE_BYTES = 30 * 1024**3  # disque partagé avec les autres services
MAX_RUNTIME = 3600
KEEP_SECONDS = 30 * 60
KEEP_LONG_SECONDS = 24 * 3600  # au choix du visiteur, dans la limite de ces deux totaux
MAX_LONG_BYTES_PER_CLIENT = 20 * 1024**3
MAX_LONG_BYTES = 60 * 1024**3
RECORD = ".job.json"  # dans le dossier d'une tâche terminée, qui survit ainsi à un redémarrage
WATCH_INTERVAL = 2
KILL_DELAY = 5
FILTER_REJECTED = 101  # code de sortie de --break-match-filters

log = logging.getLogger("uvicorn.error")


class QueueFull(Exception):
    pass


class TooManyJobs(Exception):
    pass


class PreviewBusy(Exception):
    pass


class PreviewFailed(Exception):
    pass


class DiskFull(Exception):
    pass


@dataclass(eq=False)
class Job:
    id: str
    url: str
    format: str
    quality: str | None
    client: str
    start: float | None = None
    end: float | None = None
    tag_title: str | None = None
    tag_artist: str | None = None
    skip_sponsors: bool = False
    keep_long: bool = False
    shortened: bool = False  # 24 h demandées, mais plus assez de place
    status: str = "queued"
    progress: float | None = None
    title: str | None = None
    error: str | None = None
    file: Path | None = None
    expires_at: float | None = None  # heure réelle, valable après un redémarrage
    meta: dict = field(default_factory=dict)
    errors: deque = field(default_factory=lambda: deque(maxlen=20))
    proc: asyncio.subprocess.Process | None = None
    size: int = 0
    deadline: float = 0
    length: float = 0  # durée à convertir, pour la progression
    stop_error: str | None = None  # limite dépassée
    cancelled: bool = False
    closed: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def folder(self) -> Path:
        return DATA / self.id

    @property
    def clipped(self) -> bool:
        return self.start is not None or self.end is not None

    @property
    def stopping(self) -> bool:
        return self.cancelled or self.stop_error is not None


def disk_low() -> bool:
    return shutil.disk_usage(DATA).free < MIN_FREE_BYTES


def folder_size(folder: Path) -> int:
    total = 0
    for path in folder.rglob("*"):
        try:
            total += path.stat().st_size
        except FileNotFoundError:  # yt-dlp supprime ses fichiers temporaires
            pass
    return total


async def remove(folder: Path) -> None:
    await asyncio.to_thread(shutil.rmtree, folder, ignore_errors=True)


async def kill_group(proc: asyncio.subprocess.Process) -> None:
    """SIGTERM à tout le groupe (yt-dlp et ffmpeg), puis SIGKILL."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        for _ in range(KILL_DELAY * 10):
            await asyncio.sleep(0.1)
            os.killpg(proc.pid, 0)
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass  # plus aucun processus dans le groupe


class Manager:
    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}  # par ordre d'arrivée
        self.running: set[Job] = set()
        self.served: dict[str, float] = {}  # dernier démarrage par visiteur
        self.tasks: set[asyncio.Task] = set()

    async def start(self) -> None:
        for path in DATA.iterdir():
            if not path.is_dir() or path.is_symlink():
                path.unlink(missing_ok=True)
            elif job := self._restore(path):
                self.jobs[job.id] = job
            else:
                await remove(path)
        self._spawn(self._expire())

    def _restore(self, folder: Path) -> Job | None:
        """Tâche terminée avant le redémarrage, ou None si le dossier est à supprimer."""
        try:
            record = json.loads((folder / RECORD).read_text())
            job = Job(folder.name, record["url"], record["format"], record["quality"],
                      record["client"], keep_long=record["keep_long"],
                      shortened=record["shortened"], status="done", progress=100,
                      title=record["title"], file=folder / record["file"],
                      expires_at=record["expires_at"], size=record["size"])
            return job if job.file.is_file() and job.expires_at > time.time() else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _save(self, job: Job) -> None:
        """Fixe la durée de conservation et l'enregistre."""
        job.size = job.file.stat().st_size
        if job.keep_long:
            kept = [other for other in self.jobs.values()
                    if other is not job and other.keep_long and other.status == "done"]
            mine = sum(other.size for other in kept if other.client == job.client)
            if (mine + job.size > MAX_LONG_BYTES_PER_CLIENT
                    or sum(other.size for other in kept) + job.size > MAX_LONG_BYTES):
                job.keep_long, job.shortened = False, True
        job.expires_at = time.time() + (KEEP_LONG_SECONDS if job.keep_long else KEEP_SECONDS)
        names = ("url", "format", "quality", "client", "title", "size", "keep_long",
                 "shortened", "expires_at")
        record = {name: getattr(job, name) for name in names} | {"file": job.file.name}
        partial = job.folder / (RECORD + ".tmp")
        partial.write_text(json.dumps(record))
        partial.replace(job.folder / RECORD)

    async def stop(self) -> None:
        tasks = list(self.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _spawn(self, coroutine) -> None:
        task = asyncio.create_task(coroutine)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def _waiting(self) -> list[Job]:
        """File dans l'ordre de passage : on alterne entre visiteurs, quel que soit
        le nombre de liens de chacun."""
        ahead = Counter(job.client for job in self.running)
        order = []
        for job in self.jobs.values():
            if job.status == "queued":
                order.append((ahead[job.client], self.served.get(job.client, 0), job))
                ahead[job.client] += 1
        return [job for *_, job in sorted(order, key=lambda entry: entry[:2])]

    def add(self, url: str, fmt: str, quality: str | None, client: str,
            start: float | None = None, end: float | None = None, **options) -> Job:
        waiting = self._waiting()
        active = sum(job.client == client for job in [*waiting, *self.running])
        if active >= MAX_ACTIVE_PER_CLIENT:
            raise TooManyJobs
        if len(waiting) >= MAX_QUEUED:
            raise QueueFull
        if disk_low():
            raise DiskFull
        job = Job(secrets.token_urlsafe(16), url, fmt, quality, client, start, end, **options)
        self.jobs[job.id] = job
        self._schedule()
        return job

    def public(self, job: Job) -> dict:
        position = self._waiting().index(job) + 1 if job.status == "queued" else None
        expires_in = None
        if job.status == "done":
            expires_in = max(0, round(job.expires_at - time.time()))
        return {"id": job.id, "status": job.status, "progress": job.progress,
                "position": position, "title": job.title, "error": job.error,
                "expires_in": expires_in, "shortened": job.shortened}

    async def cancel(self, job: Job) -> None:
        self.jobs.pop(job.id, None)
        job.cancelled = True
        if job in self.running:
            if job.proc:
                await kill_group(job.proc)
            await job.closed.wait()
        await remove(job.folder)

    def _schedule(self) -> None:
        """Lance les prochaines tâches possibles, une seule à la fois par visiteur."""
        for job in self._waiting():
            if len(self.running) >= MAX_RUNNING:
                return
            if sum(other.client == job.client for other in self.running) < MAX_RUNNING_PER_CLIENT:
                job.status = "downloading"
                self.running.add(job)
                self.served[job.client] = time.monotonic()
                self._spawn(self._execute(job))

    async def _execute(self, job: Job) -> None:
        try:
            error = await self._run(job)
            if not error and not job.cancelled:
                self._save(job)
        except Exception:
            log.exception("tâche %s : erreur interne", job.id)
            error = ytdlp.GENERIC_ERROR
        if error or job.cancelled:
            await remove(job.folder)
        job.progress = None if error else 100
        job.error = error
        if error:
            job.expires_at = time.time() + KEEP_SECONDS
        job.status = "error" if error else "done"
        self.running.discard(job)
        job.closed.set()
        log.info("tâche %s : %s", job.id, "annulée" if job.cancelled else error or "terminée")
        self._schedule()
        if notify.WEBHOOK_URL and job.status == "done" and not job.cancelled:
            await self._notify(job)

    async def _notify(self, job: Job) -> None:
        quality = job.quality or ""
        if quality:
            video = formats.FORMATS[job.format].kind == "video"
            quality = "Max" if quality == "max" else quality + ("p" if video else " kbps")
        if job.clipped:
            quality = f"{quality} (extrait)".strip()
        expires = f"{KEEP_LONG_SECONDS // 3600} h" if job.keep_long else f"{KEEP_SECONDS // 60} min"
        link = f"{notify.PUBLIC_URL}/api/jobs/{job.id}/file" if notify.PUBLIC_URL else None
        await asyncio.to_thread(notify.send, notify.message(
            job.title, formats.FORMATS[job.format].label, quality, job.size, job.url, link,
            expires))

    async def _run(self, job: Job) -> str | None:
        """Exécute la tâche ; renvoie un message d'erreur, ou None si tout va bien."""
        if disk_low():
            return ytdlp.DISK_ERROR
        job.folder.mkdir()
        job.deadline = time.monotonic() + MAX_RUNTIME
        log.info("tâche %s : %s %s %s", job.id, job.url, job.format, job.quality or "")

        command = ytdlp.build_command(job.url, job.format, job.quality, str(job.folder),
                                      job.start, job.end, job.tag_title, job.tag_artist,
                                      job.skip_sponsors)
        code = await self._download(job, command)
        if job.stop_error:
            return job.stop_error
        if code == FILTER_REJECTED:
            return ytdlp.rejection_error(job.meta, job.format, job.start, job.end)
        if code != 0:
            return ytdlp.translate_error("\n".join(job.errors))
        if not job.file:
            return ytdlp.NOT_FOUND_ERROR
        if (not job.file.is_file()
                or not job.file.resolve().is_relative_to(job.folder.resolve())):
            log.error("tâche %s : fichier final introuvable", job.id)
            return ytdlp.GENERIC_ERROR

        if job.cancelled:
            return None
        if formats.needs_conversion(job.format, job.clipped):
            return await self._convert(job)
        if job.clipped and formats.FORMATS[job.format].kind == "audio":
            target = job.folder / f"sortie{job.file.suffix}"
            command = ytdlp.build_cut_command(str(job.file), str(target), job.format,
                                              job.start, job.end)
            return await self._ffmpeg(job, command, target, job.file)
        return None

    async def _download(self, job: Job, command: list[str]) -> int:
        """Lance yt-dlp, en changeant de voie si YouTube bloque le serveur."""
        left = youtube.routes(job.url)
        route = left.pop(0)
        while True:
            with youtube.session(route) as options:
                code = await self._process(job, youtube.with_options(command, options),
                                           self._read_ytdlp)
            if job.stopping:
                return code
            if code in (0, FILTER_REJECTED):
                if route:
                    youtube.remember(route)
                return code
            errors = "\n".join(job.errors)
            following = youtube.next_route(left, errors)
            if not following:
                if route and youtube.is_blocked(errors):
                    youtube.remember(None)
                return code
            left.remove(following)
            log.info("tâche %s : YouTube refuse la voie %s, essai par %s", job.id, route, following)
            route = following
            await remove(job.folder)
            job.folder.mkdir()
            job.errors.clear()
            job.meta, job.file, job.progress, job.status = {}, None, None, "downloading"

    async def _convert(self, job: Job) -> str | None:
        out: list[str] = []
        code = await self._process(job, ytdlp.build_probe_command(str(job.file)),
                                   lambda _, line: out.append(line))
        if code != 0:
            return job.stop_error or ytdlp.GENERIC_ERROR
        video, audio, duration = ytdlp.read_probe(json.loads("".join(out)))
        kind = formats.FORMATS[job.format].kind
        if kind == "audio" and not audio:
            return ytdlp.NO_SOUND_ERROR
        if kind == "video" and not video:
            return ytdlp.NO_VIDEO_ERROR
        # Format normalement copié, mais dont la source impose un réencodage.
        limit = formats.ENCODE_LIMIT
        if ytdlp.encodes_video(job.format, video, job.clipped) and duration > limit + 5:
            return ytdlp.too_long_error(limit)

        if kind == "audio" and job.clipped:
            duration = min(job.end or duration, duration) - (job.start or 0)
        job.length = duration
        extension = formats.FORMATS[job.format].extension or job.format
        target = job.folder / f"sortie.{extension}"
        command = ytdlp.build_convert_command(str(job.file), str(target), job.format, video,
                                              audio, job.start, job.end)
        return await self._ffmpeg(job, command, target, job.file.with_suffix(f".{extension}"))

    async def _ffmpeg(self, job: Job, command: list[str], target: Path, final: Path) -> str | None:
        """Lance ffmpeg vers `target`, puis remplace le fichier téléchargé par `final`."""
        job.status, job.progress = "converting", None
        code = await self._process(job, command, self._read_ffmpeg)
        if code != 0:
            return job.stop_error or ytdlp.GENERIC_ERROR
        job.file.unlink()
        job.file = target.replace(final)
        return None

    async def _process(self, job: Job, command: list[str], on_line) -> int:
        """Lance une commande surveillée ; renvoie son code de sortie."""
        proc = await asyncio.create_subprocess_exec(
            *command, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, start_new_session=True, limit=1024**2)
        job.proc = proc
        watcher = asyncio.create_task(self._watch(job, proc))
        try:
            if job.cancelled:  # annulée pendant le lancement
                await kill_group(proc)
            await asyncio.gather(self._read(job, proc.stdout, on_line),
                                 self._read(job, proc.stderr, on_line))
            code = await proc.wait()
            if job.stop_error:
                await watcher  # laisse finir l'arrêt du groupe
            return code
        finally:
            watcher.cancel()
            await kill_group(proc)

    async def _watch(self, job: Job, proc: asyncio.subprocess.Process) -> None:
        while True:
            await asyncio.sleep(WATCH_INTERVAL)
            job.size = folder_size(job.folder)
            if job.size > MAX_FOLDER_BYTES:
                job.stop_error = "Fichier trop volumineux pour le serveur."
            elif disk_low() and self._should_free_disk(job):
                job.stop_error = ytdlp.DISK_ERROR
            elif time.monotonic() > job.deadline:
                job.stop_error = "Délai dépassé : le traitement a pris plus d'une heure."
            if job.stop_error:
                await kill_group(proc)
                return

    def _should_free_disk(self, job: Job) -> bool:
        """Disque presque plein : on arrête la plus grosse tâche, une seule à la fois."""
        return (not any(other.stopping for other in self.running)
                and job is max(self.running, key=lambda other: other.size))

    async def _read(self, job: Job, stream: asyncio.StreamReader, on_line) -> None:
        async for raw in stream:
            line = raw.decode(errors="replace").strip()
            if line:
                on_line(job, line)

    def _read_ffmpeg(self, job: Job, line: str) -> None:
        key, sep, value = line.partition("=")
        if key == "out_time_us" and sep:
            if job.length and value.isdigit():
                percent = min(100, round(int(value) / 10_000 / job.length, 1))
                job.progress = max(job.progress or 0, percent)
        elif not (sep and key.isidentifier()):  # le reste de -progress : fps=, speed=…
            log.info("ffmpeg %s : %s", job.id, line)

    def _read_ytdlp(self, job: Job, line: str) -> None:
        kind, _, rest = line.partition(" ")
        if kind == "META":
            job.meta = json.loads(rest)
            job.title = job.tag_title or job.meta.get("title")
        elif kind == "FILE":
            job.file = Path(rest)
        elif kind == "PROG":
            data = json.loads(rest)
            job.meta["started"] = True
            total = data.get("total_bytes") or data.get("total_bytes_estimate")
            if job.status == "downloading" and total:
                percent = min(100, round(100 * (data.get("downloaded_bytes") or 0) / total, 1))
                # Vidéo puis audio : la barre ne recule jamais.
                job.progress = max(job.progress or 0, percent)
        elif kind == "POST":
            # Avant tout PROG, c'est la miniature : le téléchargement n'a pas commencé.
            if job.meta.get("started"):
                job.status = "converting"
                job.progress = None
        else:
            log.info("yt-dlp %s : %s", job.id, line)
            if line.startswith("ERROR"):
                job.errors.append(line)

    async def _expire(self) -> None:
        while True:
            await asyncio.sleep(30)
            for job in list(self.jobs.values()):
                if job.expires_at and job.expires_at < time.time():
                    self.jobs.pop(job.id, None)
                    await remove(job.folder)
            clients = {job.client for job in self.jobs.values()}
            self.served = {key: at for key, at in self.served.items() if key in clients}


class Previews:
    """Aperçus : quelques-uns à la fois, gardés 10 minutes en mémoire."""

    def __init__(self) -> None:
        self.cache: dict[tuple[str, bool], tuple[float, dict]] = {}
        self.running: Counter[str] = Counter()

    async def get(self, url: str, client: str, playlist: bool = False) -> dict:
        key = (url, playlist)
        cached = self.cache.get(key)
        if cached and time.monotonic() - cached[0] < PREVIEW_CACHE_SECONDS:
            return cached[1]
        if (self.running[client] >= MAX_PREVIEWS_PER_CLIENT
                or self.running.total() >= MAX_PREVIEWS):
            raise PreviewBusy
        self.running[client] += 1
        try:
            result = await self._fetch(url, playlist)
        finally:
            self.running[client] -= 1
            self.running += Counter()  # retire les clients à zéro
        self.cache.pop(key, None)
        self.cache[key] = (time.monotonic(), result)
        if len(self.cache) > PREVIEW_CACHE_SIZE:
            del self.cache[next(iter(self.cache))]
        return result

    async def _fetch(self, url: str, playlist: bool) -> dict:
        command = (ytdlp.build_playlist_command if playlist else ytdlp.build_preview_command)(url)
        left = youtube.routes(url)
        route = left.pop(0)
        while True:
            with youtube.session(route) as options:
                code, out, errors = await self._run(youtube.with_options(command, options))
            if code == 0:
                if route:
                    youtube.remember(route)
                break
            following = youtube.next_route(left, errors)
            if not following:
                if route and youtube.is_blocked(errors):
                    youtube.remember(None)
                log.info("aperçu %s : %s", url, errors)
                raise PreviewFailed(ytdlp.translate_error(errors))
            left.remove(following)
            route = following
        if not out.strip():
            raise PreviewFailed(ytdlp.NOT_FOUND_ERROR)
        info = json.loads(out.splitlines()[0])
        if not playlist:
            return ytdlp.summarize(info)
        result = ytdlp.summarize_playlist(info or {})
        if not result:
            raise PreviewFailed(ytdlp.NOT_FOUND_ERROR)
        return result

    async def _run(self, command: list[str]) -> tuple[int, bytes, str]:
        proc = await asyncio.create_subprocess_exec(
            *command, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            start_new_session=True)
        try:
            out, err = await asyncio.wait_for(proc.communicate(), PREVIEW_TIMEOUT)
        except TimeoutError:
            raise PreviewFailed("Le site met trop de temps à répondre.")
        finally:
            await kill_group(proc)
        errors = [line for line in err.decode(errors="replace").splitlines()
                  if line.startswith("ERROR")]
        return proc.returncode, out, "\n".join(errors)
