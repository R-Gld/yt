"""Catalogue des formats. C'est la seule source : la page est générée à partir d'ici."""

from dataclasses import asdict, dataclass

MAX_DURATION = 3 * 3600
# Réencoder une vidéo occupe le processeur longtemps, et le site est public.
ENCODE_LIMIT = 10 * 60
ENCODE_HEIGHT = 1080

ALL = ("max", "1440", "1080", "720", "480")
ENCODED = ("1080", "720", "480")


@dataclass(frozen=True)
class Format:
    label: str
    kind: str  # "video" ou "audio"
    note: str = ""
    qualities: tuple[str, ...] = ()
    default: str | None = None
    limit: int = MAX_DURATION       # durée maximale, en secondes
    clip_limit: int = MAX_DURATION  # la même, pour un extrait
    size: str | int | None = None   # taille estimée : comme "mp4", "m4a", "wav", ou en kbps
    main: bool = False              # bouton principal, sinon dans la liste
    extension: str | None = None    # si différente du nom du format


FORMATS = {
    "mp4": Format("MP4", "video", qualities=ALL, default="max", size="mp4", main=True),
    "mp3": Format("MP3", "audio", qualities=("320", "192", "128"), default="320", main=True),
    "wav": Format("WAV", "audio", size="wav", main=True),

    "mkv": Format("MKV", "video", "sans réencodage", ALL, "max", clip_limit=ENCODE_LIMIT, size="mp4"),
    "webm": Format("WebM", "video", "format du web", ALL, "max", clip_limit=ENCODE_LIMIT, size="mp4"),
    "mov": Format("MOV", "video", "Apple, montage", ENCODED, "1080", size="mp4"),
    "avi": Format("AVI", "video", "vieux lecteurs", ENCODED, "1080", ENCODE_LIMIT, ENCODE_LIMIT),
    "wmv": Format("WMV", "video", "Windows", ENCODED, "1080", ENCODE_LIMIT, ENCODE_LIMIT),
    "mpg": Format("MPG", "video", "MPEG-2, DVD", ENCODED, "1080", ENCODE_LIMIT, ENCODE_LIMIT),
    "flv": Format("FLV", "video", "Flash", ENCODED, "1080", clip_limit=ENCODE_LIMIT, size="mp4"),
    "ts": Format("TS", "video", "flux TV", ENCODED, "1080", clip_limit=ENCODE_LIMIT, size="mp4"),
    "3gp": Format("3GP", "video", "vieux téléphones", ("480",), "480", size="mp4"),
    "ogv": Format("OGV", "video", "Theora, libre", ("720", "480"), "720", ENCODE_LIMIT, ENCODE_LIMIT),
    "gif": Format("GIF", "video", "animé, sans son, 30 s max", limit=30, clip_limit=30),

    "m4a": Format("M4A", "audio", "AAC, Apple", size="m4a"),
    "opus": Format("Opus", "audio", "son d'origine de YouTube", size=130),
    "flac": Format("FLAC", "audio", "sans perte"),
    "alac": Format("ALAC", "audio", "sans perte, Apple", extension="m4a"),
    "aiff": Format("AIFF", "audio", "non compressé", size="wav"),
    "ogg": Format("OGG", "audio", "Vorbis", size=192),
    "aac": Format("AAC", "audio", "brut", size="m4a"),
    "wma": Format("WMA", "audio", "Windows", size=192),
    "ac3": Format("AC3", "audio", "home cinéma", size=384),
    "mp2": Format("MP2", "audio", "radio", size=256),
    "m4r": Format("M4R", "audio", "sonnerie iPhone, 30 s max", limit=30, clip_limit=30, size=192),
}


@dataclass(frozen=True)
class Conversion:
    """Passage par ffmpeg après yt-dlp. Un codec listé dans copy_* est gardé tel quel."""
    output: tuple[str, ...]
    audio: tuple[str, ...]
    video: tuple[str, ...] = ()
    copy_video: frozenset[str] = frozenset()
    copy_audio: frozenset[str] = frozenset()
    # Le conteneur sait-il démarrer entre deux images clés ? Sinon, un extrait est réencodé.
    exact_clips: bool = True


X264 = ("libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p")
AAC = ("aac", "-b:a", "192k")
H264 = frozenset({"h264"})

CONVERSIONS = {
    "mkv": Conversion(("-f", "matroska"), AAC, X264, H264, frozenset({"aac"}), exact_clips=False),
    "webm": Conversion(
        ("-f", "webm"), ("libopus", "-b:a", "160k", "-ac", "2"),
        ("libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", "-row-mt", "1",
         "-crf", "33", "-b:v", "0", "-pix_fmt", "yuv420p"),
        frozenset({"vp8", "vp9", "av1"}), frozenset({"opus", "vorbis"}), exact_clips=False),
    "mov": Conversion(("-f", "mov", "-movflags", "+faststart"), AAC, X264, H264, frozenset({"aac"})),
    "avi": Conversion(("-f", "avi"), ("libmp3lame", "-b:a", "192k", "-ac", "2"),
                      ("mpeg4", "-q:v", "4", "-vtag", "xvid", "-pix_fmt", "yuv420p")),
    "wmv": Conversion(("-f", "asf"), ("wmav2", "-b:a", "192k", "-ac", "2"),
                      ("wmv2", "-q:v", "4", "-pix_fmt", "yuv420p")),
    # MPEG-2 n'accepte que quelques cadences : 25 images/s convient partout.
    "mpg": Conversion(("-f", "vob"), ("mp2", "-b:a", "192k", "-ac", "2", "-ar", "48000"),
                      ("mpeg2video", "-q:v", "4", "-r", "25", "-pix_fmt", "yuv420p")),
    "flv": Conversion(("-f", "flv"), (*AAC, "-ar", "44100"), X264, H264, frozenset({"aac"}),
                      exact_clips=False),
    "ts": Conversion(("-f", "mpegts"), AAC, X264, H264, frozenset({"aac"}), exact_clips=False),
    "3gp": Conversion(("-f", "3gp"), (*AAC, "-ac", "2"), X264, H264, frozenset({"aac"})),
    "ogv": Conversion(("-f", "ogg"), ("libvorbis", "-q:a", "5", "-ac", "2"),
                      # Encodeur très lent, d'où 720p et 30 images/s au plus.
                      ("libtheora", "-q:v", "7", "-fpsmax", "30", "-pix_fmt", "yuv420p")),
    "gif": Conversion(("-f", "gif"), ()),

    # yt-dlp se contenterait de recopier l'AAC d'origine dans ces deux cas.
    "alac": Conversion(("-f", "ipod"), ("alac",)),
    "aac": Conversion(("-f", "adts"), AAC, copy_audio=frozenset({"aac"})),
    "aiff": Conversion(("-f", "aiff", "-write_id3v2", "1"), ("pcm_s16be",)),
    "wma": Conversion(("-f", "asf"), ("wmav2", "-b:a", "192k", "-ac", "2")),
    "ac3": Conversion(("-f", "ac3"), ("ac3", "-b:a", "384k")),
    "mp2": Conversion(("-f", "mp2"), ("mp2", "-b:a", "256k", "-ac", "2", "-ar", "48000")),
    "m4r": Conversion(("-f", "ipod"), (*AAC, "-ac", "2")),
}


def needs_conversion(fmt: str, clipped: bool) -> bool:
    # yt-dlp sait produire un MKV seul ; un extrait précis demande un réencodage.
    return fmt in CONVERSIONS and (fmt != "mkv" or clipped)


def catalogue() -> dict:
    """Ce dont la page a besoin."""
    return {name: asdict(fmt) for name, fmt in FORMATS.items()}
