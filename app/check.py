"""Test de nuit : un vrai téléchargement par site, puis un signal à Uptime Kuma (sonde Push).

Lancé par deploy/update.sh : docker exec yt python -m app.check
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlencode, urlsplit, urlunsplit

from . import ytdlp

TIMEOUT = 90
RETRY_DELAY = 20
LINKS = {
    "YouTube": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
    "TikTok": "https://www.tiktok.com/@patroxofficial/video/6742501081818877190",
    "Instagram": "https://www.instagram.com/p/aye83DjauH/",
    "X": "https://x.com/captainamerica/status/719944021058060289",
    "Facebook": "https://www.facebook.com/cnn/videos/10155529876156509/",
    "Twitch": "https://clips.twitch.tv/FaintLightGullWholeWheat",
    "SoundCloud": "https://soundcloud.com/ethmusic/lostin-powers-she-so-heavy",
}


def works(url: str) -> bool:
    fmt, quality = ("mp3", "128") if "soundcloud" in url else ("mp4", "480")
    folder = tempfile.mkdtemp(prefix="check-", dir="/data")
    try:
        result = subprocess.run(ytdlp.build_command(url, fmt, quality, folder),
                                capture_output=True, text=True, timeout=TIMEOUT)
        if result.returncode == 0 and any(p.stat().st_size for p in Path(folder).iterdir()):
            return True
        print(result.stderr[-500:], file=sys.stderr)
    except subprocess.TimeoutExpired:
        print("délai dépassé", file=sys.stderr)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return False


def push_url(base: str, failed: list[str], total: int) -> str:
    """Kuma donne une URL avec des paramètres d'exemple : on les remplace."""
    message = "KO : " + ", ".join(failed) if failed else f"OK, {total} sites"
    query = urlencode({"status": "down" if failed else "up", "msg": message})
    return urlunsplit((*urlsplit(base)[:3], query, ""))


def main() -> int:
    failed = [name for name, url in LINKS.items() if not works(url)]
    if failed:  # un échec isolé est souvent passager
        time.sleep(RETRY_DELAY)
        failed = [name for name in failed if not works(LINKS[name])]
    print("sites en panne :", ", ".join(failed) or "aucun")

    if base := os.environ.get("KUMA_PUSH_URL"):
        try:
            urllib.request.urlopen(push_url(base, failed, len(LINKS)), timeout=15).close()
            print("Uptime Kuma prévenu")
        except Exception as exc:  # sans l'adresse, qui est secrète
            print("Uptime Kuma injoignable :", type(exc).__name__, file=sys.stderr)
            return 2
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
