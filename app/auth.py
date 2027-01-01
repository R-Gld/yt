"""Comptes, facultatifs. Sans SETUP_CODE, le site est ouvert à tous."""

import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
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
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{1,31}")


def write_private(path: Path, text: str) -> None:
    """Remplace un fichier d'un seul coup, lisible par l'app seule."""
    partial = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    with open(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        file.write(text)
    partial.replace(path)


def _hash(password: str, salt: str) -> str:
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


def generate_password() -> str:
    return "-".join(secrets.token_hex(2) for _ in range(5))


class Auth:
    """Comptes, dans auth.json. Actif si SETUP_CODE est défini ou si le fichier existe."""

    def __init__(self, folder: Path = CONFIG, setup_code: str = "") -> None:
        self.path = folder / "auth.json"
        self.setup_code = setup_code
        self.failures: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()
        self.version = None
        self._users: dict[str, dict] = {}
        self.enabled = bool(setup_code) or self.path.exists()
        self.users  # illisible : l'app refuse de démarrer plutôt que de s'ouvrir

    @property
    def users(self) -> dict[str, dict]:
        """Relu si le fichier a changé, par exemple par la commande de secours ci-dessous."""
        try:
            version = self._version()
        except FileNotFoundError:
            self.version, self._users = None, {}
            return self._users
        if version != self.version:
            data = json.loads(self.path.read_text())
            # La version 1.5.0 n'avait qu'un mot de passe partagé : le premier compte est à créer.
            self._users = {} if "users" not in data and "hash" in data else data["users"]
            self.version = version
        return self._users

    def _version(self) -> tuple:
        stat = self.path.stat()
        return stat.st_mtime_ns, stat.st_ino, stat.st_size

    def _save(self, users: dict[str, dict]) -> None:
        write_private(self.path, json.dumps({"users": users}))
        # Sans attendre une relecture : deux écritures rapprochées peuvent avoir la même date.
        self._users, self.version = users, self._version()

    @staticmethod
    def _secrets(password: str) -> dict:
        """Nouveau mot de passe, et nouvelle clé de session : les appareils sont déconnectés."""
        salt = secrets.token_hex(16)
        return {"salt": salt, "hash": _hash(password, salt), "session": secrets.token_hex(32)}

    def create_first(self, code: str, name: str, password: str) -> bool:
        """Premier compte, administrateur. Faux si le code est mauvais ou déjà utilisé."""
        with self.lock:
            if (self.users or not self.setup_code
                    or not hmac.compare_digest(code.encode(), self.setup_code.encode())):
                return False
            self._add(name, password, True)
            return True

    def _add(self, name: str, password: str, admin: bool) -> None:
        user = {"id": secrets.token_hex(8), "admin": admin, "created": int(time.time())}
        self._save({**self.users, name: user | self._secrets(password)})

    def add(self, name: str, admin: bool) -> str | None:
        """Crée un compte et renvoie son mot de passe ; None si le nom est pris."""
        with self.lock:
            if name in self.users:
                return None
            password = generate_password()
            self._add(name, password, admin)
            return password

    def update(self, name: str, **changes) -> bool:
        """Modifie un compte. Faux s'il n'existe pas ou si plus aucun admin ne resterait."""
        with self.lock:
            if name not in self.users:
                return False
            users = {**self.users, name: {**self.users[name], **changes}}
            if not any(user["admin"] for user in users.values()):
                return False
            self._save(users)
            return True

    def remove(self, name: str) -> bool:
        with self.lock:
            users = {key: user for key, user in self.users.items() if key != name}
            if len(users) == len(self.users) or not any(user["admin"] for user in users.values()):
                return False
            self._save(users)
            return True

    def set_password(self, name: str, password: str) -> bool:
        return self.update(name, **self._secrets(password))

    def logout_everywhere(self, name: str) -> None:
        self.update(name, session=secrets.token_hex(32))

    def check(self, name: str, password: str) -> bool:
        # Même travail pour un nom inconnu : le temps de réponse ne révèle pas les comptes.
        user = self.users.get(name) or {"salt": "00" * 16, "hash": ""}
        return hmac.compare_digest(_hash(password, user["salt"]), user["hash"])

    @staticmethod
    def _sign(user: dict, expires: str) -> str:
        return hmac.new(bytes.fromhex(user["session"]), f"{user['id']}.{expires}".encode(),
                        "sha256").hexdigest()

    def token(self, name: str) -> str:
        user, expires = self.users[name], str(int(time.time()) + SESSION_SECONDS)
        return f"{user['id']}.{expires}.{self._sign(user, expires)}"

    def identify(self, token: str | None) -> dict | None:
        """Compte correspondant à une session : {"name", "id", "admin"}."""
        parts = (token or "").split(".")
        if len(parts) != 3 or not (token.isascii() and parts[1].isdigit()):
            return None
        for name, user in self.users.items():
            if user["id"] == parts[0]:
                if (hmac.compare_digest(parts[2], self._sign(user, parts[1]))
                        and int(parts[1]) > time.time()):
                    return {"name": name, "id": user["id"], "admin": user["admin"]}
        return None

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


def main() -> int:
    """Secours : python -m app.auth NOM donne un nouveau mot de passe à ce compte."""
    auth = Auth()
    if len(sys.argv) != 2 or sys.argv[1] not in auth.users:
        print("comptes :", ", ".join(auth.users) or "aucun", file=sys.stderr)
        return 1
    password = generate_password()
    auth.set_password(sys.argv[1], password)
    print(password)
    return 0


if __name__ == "__main__":
    sys.exit(main())
