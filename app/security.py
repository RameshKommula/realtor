"""Encryption at rest for communication content and stored secrets.

Uses Fernet (AES-128-CBC + HMAC-SHA256) from the `cryptography` library. A key
is generated once and stored in data/.enc_key with 0600 perms (or supplied via
APP_ENCRYPTION_KEY). Values are stored prefixed with 'enc:v1:' so reads can
transparently detect and decrypt them, and tolerate legacy plaintext.

If `cryptography` is unavailable, the module degrades to a clearly-marked
no-op so the app still runs — but is_active() returns False so the UI can warn.
"""
from __future__ import annotations

import os
from pathlib import Path

from . import config

PREFIX = "enc:v1:"
_KEY_PATH = Path(config.DATABASE_PATH).parent / ".enc_key"

try:  # pragma: no cover - depends on environment
    from cryptography.fernet import Fernet, InvalidToken
    _CRYPTO = True
except Exception:  # noqa: BLE001
    Fernet = None  # type: ignore
    InvalidToken = Exception  # type: ignore
    _CRYPTO = False

_fernet = None


def _load_key() -> bytes | None:
    env_key = os.environ.get("APP_ENCRYPTION_KEY")
    if env_key:
        return env_key.encode()
    try:
        _KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
        if _KEY_PATH.exists():
            return _KEY_PATH.read_bytes().strip()
        key = Fernet.generate_key()
        _KEY_PATH.write_bytes(key)
        os.chmod(_KEY_PATH, 0o600)
        return key
    except Exception:  # noqa: BLE001
        return None


def _get() -> "Fernet | None":
    global _fernet
    if not _CRYPTO:
        return None
    if _fernet is None:
        key = _load_key()
        if key:
            try:
                _fernet = Fernet(key)
            except Exception:  # noqa: BLE001
                return None
    return _fernet


def is_active() -> bool:
    return _get() is not None


def encrypt(text: str | None) -> str | None:
    if text is None or text == "":
        return text
    f = _get()
    if not f:
        return text
    if isinstance(text, str) and text.startswith(PREFIX):
        return text  # already encrypted
    token = f.encrypt(text.encode("utf-8")).decode("ascii")
    return PREFIX + token


def decrypt(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return value  # legacy plaintext
    f = _get()
    if not f:
        return "[encrypted — key unavailable]"
    try:
        return f.decrypt(value[len(PREFIX):].encode("ascii")).decode("utf-8")
    except InvalidToken:
        return "[encrypted — cannot decrypt]"


# convenient alias for read paths/templates
decrypt_maybe = decrypt
