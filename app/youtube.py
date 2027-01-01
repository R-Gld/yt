"""Accès à YouTube, qui bloque souvent les serveurs : IPv6, puis IPv4, puis le cookie d'un compte."""

import json
import logging
import os
import re
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from . import ytdlp
from .auth import CONFIG, write_private

COOKIES = CONFIG / "youtube-cookies.txt"
STATUS = CONFIG / "youtube.json"
REMEMBER_SECONDS = 30 * 60  # ensuite, l'accès direct est retenté en premier
TEST_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
TEST_TIMEOUT = 45
HEADER = "# Netscape HTTP Cookie File"

BLOCKED = ("not a bot", "http error 429")
AGE = ("confirm your age", "age-restricted", "inappropriate for some users")
LOGGED_OUT = "cookies are no longer valid"

log = logging.getLogger("uvicorn.error")


def has_ipv6() -> bool:
    """Une route IPv6 existe-t-elle ? Connecter une socket UDP n'envoie rien."""
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as probe:
            probe.connect(("2001:4860:4860::8888", 53))
        return True
    except OSError:
        return False


def status() -> dict:
    try:
        return json.loads(STATUS.read_text())
    except (OSError, ValueError):
        return {"route": None, "at": None}


def remember(route: str | None) -> None:
    """Dernière voie qui a marché ; None si tout est bloqué."""
    try:
        write_private(STATUS, json.dumps({"route": route, "at": time.time()}))
    except OSError as exc:
        log.warning("état de YouTube non enregistré : %s", type(exc).__name__)


def routes(url: str) -> list[str | None]:
    """Voies à essayer, dans l'ordre. Hors YouTube : une seule, sans option."""
    if not ytdlp.is_youtube(url):
        return [None]
    found = [*(["ipv6"] if has_ipv6() else []), "ipv4", *(["cookie"] if COOKIES.exists() else [])]
    last = status()
    if last["route"] in found and time.time() - last["at"] < REMEMBER_SECONDS:
        found.sort(key=lambda route: route != last["route"])
    return found


def is_blocked(error: str) -> bool:
    return any(text in error.lower() for text in BLOCKED)


def next_route(left: list, error: str) -> str | None:
    """Voie suivante, si l'erreur vient d'un blocage ou d'une limite d'âge."""
    if any(text in error.lower() for text in AGE):
        return "cookie" if "cookie" in left else None
    return left[0] if left and is_blocked(error) else None


def logged_in(cookies: str) -> bool:
    names = {line.split("\t")[5] for line in cookies.splitlines() if line.count("\t") == 6}
    return "LOGIN_INFO" in names and bool(names & {"SAPISID", "__Secure-1PAPISID", "__Secure-3PAPISID"})


@contextmanager
def session(route: str | None, cookies: str | None = None):
    """Options yt-dlp pour cette voie.

    yt-dlp réécrit le fichier de cookies en sortant : chaque commande a sa copie, et les
    cookies renouvelés par YouTube sont repris s'ils sont toujours connectés.
    """
    if route != "cookie":
        yield {"ipv6": ["-6"], "ipv4": ["-4"]}.get(route, [])
        return
    original = cookies or COOKIES.read_text()
    handle, name = tempfile.mkstemp(prefix="cookies-")
    try:
        with open(handle, "w") as file:
            file.write(original)
        yield ["--cookies", name, *(["-6"] if has_ipv6() else [])]
        if cookies is None:
            fresh = Path(name).read_text()
            if (fresh != original and logged_in(fresh)
                    and COOKIES.exists() and COOKIES.read_text() == original):
                write_private(COOKIES, fresh)
    finally:
        os.unlink(name)


def with_options(command: list[str], options: list[str]) -> list[str]:
    return [command[0], *options, *command[1:]]


def run(command: list[str], route: str | None, timeout: float,
        cookies: str | None = None) -> tuple[bool, str]:
    """Version bloquante, pour les tests. Renvoie (réussite, sortie d'erreur)."""
    with session(route, cookies) as options:
        try:
            result = subprocess.run(with_options(command, options), capture_output=True,
                                    text=True, errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired:
            return False, "délai dépassé"
    return result.returncode == 0, result.stderr


def save_cookies(cookies: str) -> None:
    write_private(COOKIES, cookies)
    if not status()["route"]:  # tout était bloqué : le cookie prend le relais
        remember("cookie")


def test_cookies(cookies: str | None = None) -> str | None:
    """Essaie le cookie fourni, sinon celui enregistré. None si tout va bien, sinon le problème."""
    ok, error = run(ytdlp.build_preview_command(TEST_URL), "cookie", TEST_TIMEOUT, cookies)
    if LOGGED_OUT in error:
        return "Ce cookie est expiré ou déconnecté. Exporte-le à nouveau depuis une fenêtre privée."
    if not ok:
        return "YouTube refuse ce cookie pour l'instant."
    return None


def parse_cookies(text: str) -> str | None:
    """Accepte un fichier cookies.txt, un export JSON ou un en-tête Cookie.

    Ne garde que les cookies de youtube.com. None s'il n'y a pas de compte connecté.
    """
    text = text.strip()
    found = []  # domaine, chemin, sécurisé, expiration, nom, valeur
    try:
        if text.startswith(("[", "{")):
            data = json.loads(text)
            for item in data.get("cookies", []) if isinstance(data, dict) else data:
                found.append((str(item.get("domain", "")), str(item.get("path") or "/"),
                              bool(item.get("secure")), int(item.get("expirationDate") or 0),
                              str(item["name"]), str(item["value"])))
        elif any(len(line.split(None, 6)) == 7 and "youtube.com" in line for line in text.splitlines()):
            for line in text.splitlines():
                line = line.strip().removeprefix("#HttpOnly_")
                fields = line.split(None, 6)  # un copier-coller change parfois les tabulations
                if line.startswith("#") or len(fields) != 7:
                    continue
                domain, _, path, secure, expires, name, value = fields
                found.append((domain, path, secure.upper() == "TRUE", int(float(expires)), name, value))
        else:
            year = int(time.time()) + 365 * 86400
            for part in re.sub(r"(?i)^cookie:\s*", "", text).split(";"):
                name, sep, value = part.strip().partition("=")
                if sep:
                    found.append((".youtube.com", "/", True, year, name, value))
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return None

    lines = [HEADER]
    for domain, path, secure, expires, name, value in found:
        domain = domain.lower()
        if domain.lstrip(".") != "youtube.com" and not domain.endswith(".youtube.com"):
            continue
        fields = (domain, str(domain.startswith(".")).upper(), path, str(secure).upper(),
                  str(max(0, expires)), name, value)
        if all(field and re.fullmatch(r"[\x21-\x7e]+", field) for field in fields):
            lines.append("\t".join(fields))
    cookies = "\n".join(lines) + "\n"
    return cookies if logged_in(cookies) else None
