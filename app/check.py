"""Test des sites, puis signal à Uptime Kuma (sonde Push).

    python -m app.check           chaque nuit : un vrai téléchargement par site, et le cookie
    python -m app.check youtube   chaque heure : YouTube seulement, sans télécharger
"""

import json
import os
import shutil
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlencode, urlsplit, urlunsplit

from . import youtube, ytdlp
from .auth import CONFIG, write_private

RESULTS = CONFIG / "check.json"  # le test horaire garde les résultats de la nuit
TIMEOUT = 90
RETRY_DELAY = 20
COOKIE = "cookie YouTube"
LINKS = {
    "YouTube": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
    "TikTok": "https://www.tiktok.com/@patroxofficial/video/6742501081818877190",
    "Instagram": "https://www.instagram.com/p/aye83DjauH/",
    "X": "https://x.com/captainamerica/status/719944021058060289",
    "Facebook": "https://www.facebook.com/cnn/videos/10155529876156509/",
    "Twitch": "https://clips.twitch.tv/FaintLightGullWholeWheat",
    "SoundCloud": "https://soundcloud.com/ethmusic/lostin-powers-she-so-heavy",
}


def works(url: str, download: bool = True) -> bool:
    fmt, quality = ("mp3", "128") if "soundcloud" in url else ("mp4", "480")
    left = youtube.routes(url)
    route = left.pop(0)
    while True:
        folder = tempfile.mkdtemp(prefix="check-", dir="/data")
        try:
            command = (ytdlp.build_command(url, fmt, quality, folder) if download
                       else ytdlp.build_preview_command(url))
            ok, error = youtube.run(command, route, TIMEOUT)
            if ok and download:
                ok = any(path.stat().st_size for path in Path(folder).iterdir())
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        if ok:
            if route:
                youtube.remember(route)
            return True
        print(route or "", error[-400:], file=sys.stderr)
        following = youtube.next_route(left, error)
        if not following:
            if route and youtube.is_blocked(error):
                youtube.remember(None)
            return False
        left.remove(following)
        route = following


def push_url(base: str, failed: list[str], total: int, note: str = "") -> str:
    """Kuma donne une URL avec des paramètres d'exemple : on les remplace."""
    message = "KO : " + ", ".join(failed) if failed else f"OK, {total} sites"
    query = urlencode({"status": "down" if failed else "up", "msg": message + note})
    return urlunsplit((*urlsplit(base)[:3], query, ""))


def main() -> int:
    hourly = sys.argv[1:] == ["youtube"]
    links = {"YouTube": LINKS["YouTube"]} if hourly else LINKS
    results = {name: works(url, not hourly) for name, url in links.items()}
    if not all(results.values()):  # un échec isolé est souvent passager
        time.sleep(RETRY_DELAY)
        results = {name: ok or works(links[name], not hourly) for name, ok in results.items()}
    if not hourly and youtube.COOKIES.exists():
        results[COOKIE] = youtube.test_cookies() is None

    if hourly:
        try:
            results = {**json.loads(RESULTS.read_text()), **results}
        except (OSError, ValueError):
            pass
    if not youtube.COOKIES.exists():
        results.pop(COOKIE, None)
    write_private(RESULTS, json.dumps(results))
    failed = [name for name, ok in results.items() if not ok]
    route = youtube.status()["route"]
    print("en panne :", ", ".join(failed) or "aucun", "| YouTube :", route or "bloqué")

    if base := os.environ.get("KUMA_PUSH_URL"):
        note = " (YouTube par cookie)" if route == "cookie" else ""
        total = sum(name != COOKIE for name in results)
        try:
            urllib.request.urlopen(push_url(base, failed, total, note), timeout=15).close()
            print("Uptime Kuma prévenu")
        except Exception as exc:  # sans l'adresse, qui est secrète
            print("Uptime Kuma injoignable :", type(exc).__name__, file=sys.stderr)
            return 2
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
