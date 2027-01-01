"""Mot de passe partagé, facultatif. Sans mot de passe défini, le site est ouvert à tous."""

import hashlib
import hmac
import json
import os
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path

CONFIG = Path("/config")
COOKIE = "session"
SESSION_SECONDS = 365 * 86400
MIN_LENGTH = 8
MAX_LENGTH = 200
MAX_FAILURES = 5
FAILURE_WINDOW = 15 * 60


def write_private(path: Path, text: str) -> None:
    """Remplace un fichier d'un seul coup, lisible par l'app seule."""
    partial = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    with open(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        file.write(text)
    partial.replace(path)


def _hash(password: str, salt: str) -> str:
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


class Auth:
    def __init__(self, folder: Path = CONFIG, initial: str = "") -> None:
        self.path = folder / "auth.json"
        self.failures: dict[str, deque] = defaultdict(deque)
        self.state = None
        if self.path.exists():  # illisible : l'app refuse de démarrer plutôt que de s'ouvrir
            self.state = json.loads(self.path.read_text())
            self.state["hash"], self.state["salt"], self.state["secret"]
        elif initial:
            self.set_password(initial)

    @property
    def enabled(self) -> bool:
        return self.state is not None

    def _save(self, state: dict) -> None:
        write_private(self.path, json.dumps(state))
        self.state = state

    def set_password(self, password: str) -> None:
        """Change le mot de passe et déconnecte tous les appareils."""
        salt = secrets.token_hex(16)
        self._save({"salt": salt, "hash": _hash(password, salt), "secret": secrets.token_hex(32)})

    def logout_everywhere(self) -> None:
        self._save({**self.state, "secret": secrets.token_hex(32)})

    def check(self, password: str) -> bool:
        return hmac.compare_digest(_hash(password, self.state["salt"]), self.state["hash"])

    def _sign(self, expires: str) -> str:
        return hmac.new(bytes.fromhex(self.state["secret"]), expires.encode(), "sha256").hexdigest()

    def token(self) -> str:
        expires = str(int(time.time()) + SESSION_SECONDS)
        return f"{expires}.{self._sign(expires)}"

    def valid(self, token: str | None) -> bool:
        expires, _, signature = (token or "").partition(".")
        if not (expires.isascii() and expires.isdigit() and signature.isascii()):
            return False
        return (hmac.compare_digest(signature, self._sign(expires))
                and int(expires) > time.time())

    def too_many(self, client: str) -> bool:
        now = time.monotonic()
        for key in list(self.failures):
            while self.failures[key] and now - self.failures[key][0] > FAILURE_WINDOW:
                self.failures[key].popleft()
            if not self.failures[key]:
                del self.failures[key]
        return len(self.failures.get(client, ())) >= MAX_FAILURES

    def failed(self, client: str) -> None:
        self.failures[client].append(time.monotonic())
