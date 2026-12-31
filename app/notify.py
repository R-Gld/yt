"""Message kChat ou Mattermost à chaque téléchargement terminé. Facultatif."""

import json
import logging
import os
import re
import urllib.request
from urllib.parse import quote

WEBHOOK_URL = os.environ.get("KCHAT_WEBHOOK_URL", "")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")

log = logging.getLogger("uvicorn.error")


def escape(text: str) -> str:
    """Le titre vient d'un inconnu : ni mise en forme, ni lien, ni mention (@all)."""
    text = re.sub(r"\s+", " ", text).strip()[:200]
    text = re.sub(r"([\\`*_{}\[\]()<>#|~!:])", r"\\\1", text)
    return text.replace("@", "@\u200b").replace("//", "/\u200b/")


def human_size(size: int) -> str:
    if size >= 1e9:
        return f"{size / 1e9:.1f} Go".replace(".", ",")
    return f"{max(1, round(size / 1e6))} Mo"


def message(title: str | None, label: str, quality: str, size: int, source: str,
            file_url: str | None, minutes: int) -> str:
    details = " ".join(filter(None, (label, quality)))
    lines = [f"⬇️ **{escape(title or 'Sans titre')}** · {details} · {human_size(size)}"]
    if file_url:
        lines.append(f"[Récupérer le fichier]({file_url}) (expire dans {minutes} min)")
    # En dernier : kChat affiche l'aperçu du dernier lien.
    lines.append(f"[Lien d'origine]({quote(source, safe=':/?&=%.-_~+,')})")
    return "\n".join(lines)


def send(text: str) -> None:
    """Bloquant, à lancer dans un thread. Un échec n'a aucun effet sur le téléchargement."""
    request = urllib.request.Request(
        WEBHOOK_URL, data=json.dumps({"text": text}).encode(),
        headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(request, timeout=10).close()
    except Exception as exc:  # sans l'adresse du webhook, qui est secrète
        log.warning("notification non envoyée : %s", type(exc).__name__)
