"""Centralised settings + lightweight .env loader (no extra dependency)."""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    """Minimal .env reader so we don't pull in python-dotenv."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for raw in env_path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv()


def get(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


# --- App ---
APP_SECRET = get("APP_SECRET", "dev-secret-change-me")
APP_HOST = get("APP_HOST", "127.0.0.1")
APP_PORT = int(get("APP_PORT", "8000"))
DATABASE_PATH = get("DATABASE_PATH", str(BASE_DIR / "data" / "realestate.db"))

# --- AI ---
ANTHROPIC_API_KEY = get("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = get("ANTHROPIC_MODEL", "claude-opus-4-8")

TEMPLATES_DIR = BASE_DIR / "app" / "templates"
STATIC_DIR = BASE_DIR / "app" / "static"


def secret(name: str, default: str = "") -> str:
    """Resolve a credential: UI-entered (encrypted in settings) overrides env."""
    try:
        from . import database as _db, security as _sec
        val = _db.get_setting(f"secret.{name}", "")
        if val:
            return _sec.decrypt(val) or default
    except Exception:  # noqa: BLE001 — fall back to env during early bootstrap
        pass
    return get(name, default)


def ai_enabled() -> bool:
    return bool(secret("ANTHROPIC_API_KEY"))
