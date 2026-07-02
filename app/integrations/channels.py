"""Helpers for reading per-channel feature toggles + modes from settings.

Settings keys (all stored in the `settings` table):
    channel.<name>.enabled  -> "1" / "0"
    channel.<name>.mode     -> "mock" / "real"
where <name> in {email, whatsapp, voice, docs, mls, zillow, realtor}.
"""
from __future__ import annotations

from .. import database as db

CHANNELS = ["email", "whatsapp", "voice"]
INTEGRATIONS = ["docs", "mls", "zillow", "realtor"]

# Defaults: communication channels ON but in safe mock mode.
_DEFAULTS = {
    "channel.email.enabled": "1",
    "channel.email.mode": "mock",
    "channel.whatsapp.enabled": "1",
    "channel.whatsapp.mode": "mock",
    "channel.voice.enabled": "1",
    "channel.voice.mode": "mock",
    "channel.docs.enabled": "1",
    "channel.docs.mode": "mock",
    "channel.mls.enabled": "1",
    "channel.mls.mode": "mock",
    "channel.zillow.enabled": "1",
    "channel.zillow.mode": "mock",
    "channel.realtor.enabled": "1",
    "channel.realtor.mode": "mock",
}


def ensure_defaults() -> None:
    existing = db.all_settings()
    for key, value in _DEFAULTS.items():
        if key not in existing:
            db.set_setting(key, value)


def is_enabled(name: str) -> bool:
    return db.get_setting(f"channel.{name}.enabled", "1") == "1"


def mode(name: str) -> str:
    return db.get_setting(f"channel.{name}.mode", "mock")


def set_channel(name: str, enabled: bool, mode_value: str) -> None:
    db.set_setting(f"channel.{name}.enabled", "1" if enabled else "0")
    db.set_setting(f"channel.{name}.mode", mode_value)


def status_table() -> list[dict]:
    rows = []
    for name in CHANNELS + INTEGRATIONS:
        rows.append(
            {
                "name": name,
                "enabled": is_enabled(name),
                "mode": mode(name),
                "is_channel": name in CHANNELS,
            }
        )
    return rows
