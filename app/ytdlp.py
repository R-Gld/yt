"""Fonctions pures : validation, commandes yt-dlp et ffmpeg, aperçu, traduction des erreurs."""

import math
import re
from urllib.parse import parse_qs, urlsplit, urlunsplit

from .formats import ALL, CONVERSIONS, ENCODE_HEIGHT, FORMATS, MAX_DURATION, needs_conversion

HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
SHORT_HOST = "youtu.be"

# Autres sites, sous-domaines compris. Liste fermée : le site est public, et accepter
# n'importe quel lien permettrait de faire interroger le réseau interne par le serveur.
SITES = {
    "SoundCloud": ("soundcloud.com",),
    "Dailymotion": ("dailymotion.com", "dai.ly"),
    "Twitch": ("twitch.tv",),
    "Kick": ("kick.com",),
    "TikTok": ("tiktok.com",),
    "X / Twitter": ("x.com", "twitter.com"),
    "Instagram": ("instagram.com",),
    "Facebook": ("facebook.com", "fb.watch"),
    "Bluesky": ("bsky.app",),
    "LinkedIn": ("linkedin.com",),
    "Pinterest": ("pinterest.com", "pinterest.fr", "pinterest.ch"),
    "VK": ("vk.com",),
    "Mixcloud": ("mixcloud.com",),
    "Apple Podcasts": ("podcasts.apple.com",),
    "Streamable": ("streamable.com",),
    "Imgur": ("imgur.com",),
    "9GAG": ("9gag.com",),
    "Coub": ("coub.com",),
    "Loom": ("loom.com",),
    "Medal": ("medal.tv",),
    "Odysee": ("odysee.com", "lbry.tv"),
    "Rutube": ("rutube.ru",),
    "BiliBili": ("bilibili.com",),
    "Niconico": ("nicovideo.jp",),
    "TED": ("ted.com",),
    "RTS / SRF / RSI": ("rts.ch", "srf.ch", "rsi.ch"),
    "BBC": ("bbc.com", "bbc.co.uk"),
}
DOMAINS = {domain for domains in SITES.values() for domain in domains}
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")

BLOCKED_ADMIN_ERROR = "YouTube bloque le serveur. Ajoute ou renouvelle le cookie dans la page Compte."
BLOCKED_USER_ERROR = "YouTube bloque le serveur. Préviens un administrateur du site."
SITE_BLOCKED_ERROR = "Le site bloque temporairement le serveur. Réessaie plus tard."
GENERIC_ERROR = "Le téléchargement a échoué."
LIVE_ERROR = "Les directs et les vidéos à venir ne sont pas pris en charge."
RANGE_ERROR = "Le début de l'extrait dépasse la fin de la vidéo."
NO_SOUND_ERROR = "Cette vidéo n'a pas de son."
NO_VIDEO_ERROR = "Ce lien ne contient pas de vidéo. Choisis un format audio."
NOT_FOUND_ERROR = "Aucune vidéo trouvée à ce lien."
DISK_ERROR = "Espace disque insuffisant sur le serveur. Réessaie plus tard."

# L'ordre compte : l'âge avant le blocage, car les deux messages commencent pareil.
ERRORS = [
    (("confirm your age", "age-restricted", "inappropriate for some users"),
     "Cette vidéo est soumise à une limite d'âge."),
    (("not a bot", "http error 403", "http error 429"),
     SITE_BLOCKED_ERROR),
    (("live event will begin", "premieres in", "premiere will begin"), LIVE_ERROR),
    (("private video", "video is private", "video unavailable", "video is unavailable",
      "video is not available", "video is no longer available", "has been removed",
      "account has been terminated", "available in your country", "members-only",
      "join this channel"),
     "Cette vidéo est privée, supprimée ou indisponible."),
    (("sponsorblock api",),
     "SponsorBlock ne répond pas. Décoche « Retirer les sponsors » et réessaie."),
    (("no space left",), DISK_ERROR),
    (("--cookies", "login required", "log in", "logged-in", "registered users"),
     "Ce site exige d'être connecté pour voir cette vidéo."),
    (("drm",), "Cette vidéo est protégée contre la copie."),
    (("unsupported url", "no suitable extractor", "http error 404", "no video",
      "playlist does not exist", "http error 400"), NOT_FOUND_ERROR),
    (("requested format is not available",),
     "Ce lien ne propose pas ce format. S'il ne contient que du son, choisis un format audio."),
    (("unable to obtain file audio codec",), NO_SOUND_ERROR),
]


def normalize_url(raw: str) -> str | None:
    """Renvoie l'URL canonique de la vidéo, ou None si le lien est refusé."""
    raw = raw.strip()
    if re.search(r"[\s\x00-\x1f\\]", raw):
        return None
    try:
        parts = urlsplit(raw)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https"):
        return None

    # netloc contient aussi les identifiants et le port : l'égalité stricte les exclut.
    host = parts.netloc.lower()
    if any(host == domain or host.endswith("." + domain) for domain in DOMAINS):
        if not re.fullmatch(r"[a-z0-9.-]+", host):
            return None
        return urlunsplit(("https", host, parts.path, parts.query, ""))

    path = parts.path.strip("/").split("/")
    video_id = ""
    if host == SHORT_HOST and len(path) == 1:
        video_id = path[0]
    elif host in HOSTS:
        if path == ["watch"]:
            video_id = parse_qs(parts.query).get("v", [""])[0]
        elif len(path) == 2 and path[0] in ("shorts", "live"):
            video_id = path[1]

    if not VIDEO_ID.fullmatch(video_id):
        return None
    return f"https://www.youtube.com/watch?v={video_id}"


PLAYLIST_ID = re.compile(r"[A-Za-z0-9_-]{10,100}")


def playlist_url(raw: str, mixed: bool = False) -> str | None:
    """URL canonique d'une playlist YouTube ou d'un album SoundCloud, sinon None.

    mixed : accepte aussi le lien d'une vidéo ouverte depuis une playlist.
    """
    try:
        parts = urlsplit(raw.strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https"):
        return None
    host, path = parts.netloc.lower(), parts.path.strip("/").split("/")
    if host in HOSTS or host == SHORT_HOST:
        found = parse_qs(parts.query).get("list", [""])[0]
        if (path == ["playlist"] or mixed) and PLAYLIST_ID.fullmatch(found):
            return f"https://www.youtube.com/playlist?list={found}"
    elif host in ("soundcloud.com", "www.soundcloud.com", "m.soundcloud.com"):
        if (len(path) in (3, 4) and path[1] == "sets"
                and all(re.fullmatch(r"[\w-]+", part, re.ASCII) for part in path)):
            return "https://soundcloud.com/" + "/".join(path)
    return None


def is_youtube(url: str) -> bool:
    return url.startswith("https://www.youtube.com/")


def valid_choice(fmt, quality) -> bool:
    if not isinstance(fmt, str) or fmt not in FORMATS:
        return False
    qualities = FORMATS[fmt].qualities
    return not qualities or (isinstance(quality, str) and quality in qualities)


def max_duration(fmt: str, clipped: bool) -> int:
    return FORMATS[fmt].clip_limit if clipped else FORMATS[fmt].limit


def too_long_error(limit: int) -> str:
    if limit >= 3600:
        text = f"{limit // 3600} heures"
    else:
        text = f"{limit // 60} minutes" if limit >= 60 else f"{limit} secondes"
    return f"La durée maximale est de {text} dans ce format. Coupe un extrait plus court."


def range_error(fmt: str, start, end) -> str | None:
    """Vérifie un extrait en secondes. (None, None) = vidéo entière."""
    for value in (start, end):
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return "Extrait invalide."
        if not 0 <= value <= 360000:  # exclut aussi NaN et l'infini
            return "Extrait invalide."
    if end is not None:
        if end <= (start or 0):
            return "La fin de l'extrait doit être après le début."
        limit = max_duration(fmt, True)
        if end - (start or 0) > limit:
            return too_long_error(limit)
    return None


SORT = "fps,vcodec:h264,acodec:aac,proto"
SOURCE = [
    "yt-dlp", "--ignore-config", "--no-playlist",
    # Publication à plusieurs vidéos, chaîne ou album : le premier élément seulement.
    "--playlist-items", "1", "--lazy-playlist",
    # Sans l'extracteur générique, une redirection ne peut pas mener n'importe où.
    "--use-extractors", "default,-generic",
]
PLAYLIST_SHOWN = 100
TAGS = ["--embed-metadata", "--embed-thumbnail", "--convert-thumbnails", "jpg"]


def _video_options(fmt: str, quality: str | None, clipped: bool) -> list[str]:
    # `res` porte sur la plus petite dimension : correct aussi pour les Shorts.
    quality = quality or "480"
    sort = "res," if quality == "max" else f"res:{quality},"
    options = ["-f", "bv+ba/b[vcodec!=?none]/bv", "-S"]
    if fmt == "webm" and not clipped:
        return [*options, sort + "fps,vcodec:vp9,acodec:opus,proto", "--merge-output-format", "mkv",
                "--embed-metadata"]
    options.append(sort + SORT)
    converted = needs_conversion(fmt, clipped)
    container = "mp4" if converted else fmt
    return [*options, "--merge-output-format", container, "--remux-video", container,
            *(["--embed-metadata"] if converted else TAGS)]


def _audio_options(fmt: str, quality: str | None) -> list[str]:
    if fmt in CONVERSIONS:
        source = "ba[ext=m4a]/ba/b" if fmt == "aac" else "ba/b"
        return ["-f", source, "--embed-metadata"]
    if fmt == "m4a":
        return ["-f", "ba[ext=m4a]/ba/b", "-x", "--audio-format", "m4a", *TAGS]
    source = "ba[acodec=opus]/ba/b" if fmt == "opus" else "ba/b"
    options = ["-f", source, "-x", "--audio-format", {"ogg": "vorbis"}.get(fmt, fmt)]
    if fmt == "mp3":
        options += ["--audio-quality", f"{quality}K"]
    elif fmt in ("opus", "ogg"):
        options += ["--audio-quality", "192K"]
    if fmt != "wav":  # ne sait pas porter de pochette
        options += TAGS
    return options


def tag_error(value) -> bool:
    """Titre ou artiste saisi par le visiteur : texte court, sans caractère de contrôle."""
    return value is not None and not (
        isinstance(value, str) and len(value) <= 150 and value.isprintable())


def _tag_options(fmt: str, title: str | None, artist: str | None) -> list[str]:
    """Remplace le titre (donc aussi le nom du fichier) et l'artiste.

    Le texte saisi passe seulement par le remplacement d'une expression régulière, où
    seule la barre oblique inverse est spéciale : il n'est jamais lu comme un modèle.
    """
    options = []
    targets = [(title, ("title", "meta_title")), (artist, ("meta_artist",))]
    for value, names in targets:
        for name in names if value else ():
            if name.startswith("meta_"):  # champ absent au départ : on le crée
                options += ["--parse-metadata", f"id:%({name})s"]
            options += ["--replace-in-metadata", name, r"(?s)\A.*\Z", value.replace("\\", r"\\")]
    if options and fmt == "wav":  # les autres formats ont déjà l'option
        options.append("--embed-metadata")
    return options


def build_command(url: str, fmt: str, quality: str | None, folder: str,
                  start: float | None = None, end: float | None = None,
                  title: str | None = None, artist: str | None = None,
                  skip_sponsors: bool = False) -> list[str]:
    clipped = start is not None or end is not None
    video = FORMATS[fmt].kind == "video"
    options = _video_options(fmt, quality, clipped) if video else _audio_options(fmt, quality)

    options += _tag_options(fmt, title, artist)
    if skip_sponsors:
        options += ["--sponsorblock-remove", "sponsor"]

    filters = "live_status!=?is_live & live_status!=?is_upcoming"
    if clipped:
        # Les chapitres de la vidéo entière fausseraient la durée de l'extrait.
        options.append("--no-embed-chapters")
        if video:
            # Ne télécharge que l'extrait, sans réencoder. Pas fiable pour l'audio seul
            # (début ignoré ou fichier vide) : voir build_cut_command.
            last = "inf" if end is None else round(end, 3)
            options += ["--download-sections", f"*{round(start or 0, 3)}-{last}"]
        filters += f" & duration>?{int(start or 0)}"
    if end is None:
        filters += f" & duration<=?{max_duration(fmt, clipped) + int(start or 0)}"

    return [
        *SOURCE, "--no-simulate", "--newline", "--progress",
        "--break-match-filters", filters,
        "--print", "pre_process:META %(.{title,duration,live_status})j",
        "--print", "after_move:FILE %(filepath)s",
        "--progress-template",
        "download:PROG %(progress.{status,downloaded_bytes,total_bytes,total_bytes_estimate})j",
        "--progress-template", "postprocess:POST %(progress.{status,postprocessor})j",
        "-P", folder, "-o", "%(title).150B.%(ext)s",
        *options, "--", url,
    ]


FFMPEG = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-nostats", "-progress", "pipe:1"]


def _trim(start: float | None, end: float | None) -> list[str]:
    if start is None and end is None:
        return []
    until = [] if end is None else ["-to", str(round(end, 3))]
    return ["-ss", str(round(start or 0, 3)), *until]


def build_cut_command(source: str, target: str, fmt: str, start: float | None,
                      end: float | None) -> list[str]:
    """Coupe un fichier audio déjà téléchargé, sans perte, en gardant la pochette."""
    command = [*FFMPEG, *_trim(start, end), "-i", f"file:{source}",
               "-i", f"file:{source}",  # seconde lecture : pochette et métadonnées
               "-map", "0:a:0"]
    if fmt in ("mp3", "m4a", "flac"):
        command += ["-map", "1:v?", "-disposition:v", "attached_pic"]
    command += ["-map_metadata", "1", "-map_chapters", "-1", "-c", "copy"]
    if fmt == "flac":  # une copie garderait la durée d'origine dans l'en-tête
        command += ["-c:a", "flac"]
    return [*command, f"file:{target}"]


def build_probe_command(source: str) -> list[str]:
    return ["ffprobe", "-v", "error", "-of", "json", "-show_entries",
            "format=duration:stream=codec_type,codec_name:stream_disposition=attached_pic",
            f"file:{source}"]


def read_probe(probe: dict) -> tuple[str | None, str | None, float]:
    """Codec vidéo, codec audio et durée."""
    codecs = {}
    for stream in probe.get("streams", []):
        if not stream.get("disposition", {}).get("attached_pic"):
            codecs.setdefault(stream.get("codec_type"), stream.get("codec_name"))
    return (codecs.get("video"), codecs.get("audio"),
            float(probe.get("format", {}).get("duration") or 0))


def encodes_video(fmt: str, codec: str | None, clipped: bool) -> bool:
    conversion = CONVERSIONS[fmt]
    if FORMATS[fmt].kind != "video":
        return False
    return codec not in conversion.copy_video or (clipped and not conversion.exact_clips)


def build_convert_command(source: str, target: str, fmt: str, video: str | None,
                          audio: str | None, start: float | None = None,
                          end: float | None = None) -> list[str]:
    conversion = CONVERSIONS[fmt]
    clipped = start is not None or end is not None
    output = [*conversion.output, f"file:{target}"]
    if fmt == "gif":
        graph = ("[0:V:0]fps=12,scale=w='min(480,iw)':h=-2:flags=lanczos,split[a][b];"
                 "[a]palettegen[p];[b][p]paletteuse=dither=bayer")
        return [*FFMPEG, "-i", f"file:{source}", "-filter_complex", graph, *output]
    if FORMATS[fmt].kind == "audio":
        return [*FFMPEG, *_trim(start, end), "-i", f"file:{source}", "-map", "0:a:0",
                "-c:a", *(["copy"] if audio in conversion.copy_audio else conversion.audio), *output]

    # L'extrait a déjà été coupé par yt-dlp.
    command = [*FFMPEG, "-i", f"file:{source}", "-map", "0:V:0", "-map", "0:a:0?"]
    if encodes_video(fmt, video, clipped):
        ratio = f"min(1,{ENCODE_HEIGHT}/min(iw,ih))"
        scale = f"scale=w='trunc(iw*{ratio}/2)*2':h='trunc(ih*{ratio}/2)*2'"
        command += ["-vf", scale, "-c:v", *conversion.video]
    else:
        command += ["-c:v", "copy"]
    # Un extrait réencodé l'est aussi pour le son, pour rester synchronisé.
    keep = audio in conversion.copy_audio and not (clipped and not conversion.exact_clips)
    command += ["-c:a", "copy"] if keep else ["-c:a", *conversion.audio]
    return [*command, "-sn", "-dn", *output]


def build_preview_command(url: str) -> list[str]:
    return [*SOURCE, "-S", f"res,{SORT}", "--dump-json", "--", url]


def build_playlist_command(url: str) -> list[str]:
    return ["yt-dlp", "--ignore-config", "--yes-playlist", "--flat-playlist",
            "--playlist-items", f"1:{PLAYLIST_SHOWN}", "--use-extractors", "default,-generic",
            "--dump-single-json", "--", url]


def summarize_playlist(info: dict) -> dict | None:
    """Titres d'une playlist, sans les vidéos privées ou supprimées. None si elle est vide."""
    entries = []
    for number, entry in enumerate(info.get("entries") or [], 1):
        url = normalize_url((entry or {}).get("url") or "")
        title = (entry or {}).get("title")
        if not url or title in ("[Private video]", "[Deleted video]"):
            continue
        if not title:  # SoundCloud ne donne que l'adresse
            slug = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
            title = f"N° {number}" if slug.isdigit() else slug.replace("-", " ").capitalize()
        entries.append({"url": url, "title": title, "duration": entry.get("duration")})
    if not entries:
        return None
    return {"title": info.get("title"), "entries": entries,
            "count": max(info.get("playlist_count") or 0, len(entries))}


def _size(fmt: dict | None, duration: float | None) -> int | None:
    if not fmt:
        return None
    size = fmt.get("filesize") or fmt.get("filesize_approx")
    if not size and fmt.get("tbr") and duration:
        size = fmt["tbr"] * 125 * duration
    return int(size) if size else None


def _resolution(fmt: dict) -> int:
    sides = [side for side in (fmt.get("width"), fmt.get("height")) if side]
    return min(sides, default=0)


def summarize(info: dict) -> dict:
    """Aperçu : l'essentiel, plus la taille estimée de chaque format et qualité."""
    duration = info.get("duration")
    formats = info.get("formats") or [info]  # triés du moins bon au meilleur
    has = lambda fmt, kind: fmt.get(kind) != "none"  # codec inconnu : supposé présent
    audio = [f for f in formats if has(f, "acodec") and not has(f, "vcodec")]
    silent = [f for f in formats if has(f, "vcodec") and not has(f, "acodec")]
    both = [f for f in formats if has(f, "vcodec") and has(f, "acodec")]
    # Même ordre que le sélecteur de build_command : bv+ba, sinon b, sinon bv.
    merged = bool(silent and audio)
    videos = silent if merged else both or silent

    mp4 = {}
    for quality in ALL if videos else ():
        fitting = videos
        if quality != "max":
            fitting = [f for f in videos if _resolution(f) <= int(quality)]
            if not fitting:
                lowest = min(map(_resolution, videos))
                fitting = [f for f in videos if _resolution(f) == lowest]
        best = fitting[-1]
        size = _size(best, duration)
        if size and merged:
            size += _size(audio[-1], duration) or 0
        mp4[quality] = {"size": size, "resolution": _resolution(best) or None}

    seconds = duration or 0
    m4a = [f for f in audio if f.get("ext") == "m4a"]
    rate = (audio[-1].get("asr") if audio else None) or 48000
    thumbnail = info.get("thumbnail") or ""
    return {
        "title": info.get("title"),
        "uploader": info.get("uploader"),
        # Proposés pour les étiquettes d'un fichier audio.
        "track": info.get("track") or info.get("title"),
        "artist": info.get("artist") or (info.get("uploader") or "").removesuffix(" - Topic") or None,
        "duration": duration,
        "thumbnail": thumbnail if thumbnail.startswith("https://") else None,
        "live": info.get("live_status") in ("is_live", "is_upcoming"),
        "has_video": bool(videos),
        "sizes": {
            "mp4": mp4,
            "mp3": {q: int(q) * 125 * seconds or None for q in FORMATS["mp3"].qualities},
            "m4a": (_size(m4a[-1], duration) if m4a else None) or 128 * 125 * seconds or None,
            "wav": rate * 4 * seconds or None,
        },
    }


def translate_error(output: str) -> str:
    text = output.lower()
    for needles, message in ERRORS:
        if any(needle in text for needle in needles):
            return message
    return GENERIC_ERROR


def rejection_error(meta: dict, fmt: str, start: float | None = None,
                    end: float | None = None) -> str:
    """Message quand yt-dlp sort en 101 : le filtre a refusé la vidéo."""
    if meta.get("live_status") in ("is_live", "is_upcoming"):
        return LIVE_ERROR
    if start and (meta.get("duration") or math.inf) <= int(start):
        return RANGE_ERROR
    return too_long_error(max_duration(fmt, start is not None or end is not None))
