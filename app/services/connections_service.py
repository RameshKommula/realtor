"""Custom website/API connections the realtor defines themselves.

Supports common auth schemes and a generic request runner used by both the
"Test connection" button and (future) workflow/automation calls.
"""
from __future__ import annotations

import json
from urllib.parse import urljoin

from .. import database as db, security

AUTH_TYPES = [
    ("none", "No auth"),
    ("api_key_header", "API key in header"),
    ("bearer", "Bearer token"),
    ("basic", "Basic auth (user + password)"),
    ("query_param", "API key in query param"),
]


def _decrypt_secret(conn: dict) -> str:
    return security.decrypt(conn.get("auth_secret") or "") or ""


def build_request(conn: dict, path: str | None = None) -> dict:
    """Return kwargs for httpx.request given a connection + optional path."""
    base = (conn.get("base_url") or "").strip()
    rel = (path if path is not None else (conn.get("test_path") or "")).strip()
    url = urljoin(base if base.endswith("/") else base + "/", rel.lstrip("/")) if rel else base

    headers: dict[str, str] = {}
    params: dict[str, str] = {}
    auth = None
    secret = _decrypt_secret(conn)
    key_name = (conn.get("auth_key_name") or "").strip()
    atype = conn.get("auth_type") or "none"

    if atype == "api_key_header" and key_name:
        headers[key_name] = secret
    elif atype == "bearer":
        headers["Authorization"] = f"Bearer {secret}"
    elif atype == "basic":
        auth = (key_name, secret)
    elif atype == "query_param" and key_name:
        params[key_name] = secret

    if conn.get("extra_headers"):
        try:
            headers.update(json.loads(conn["extra_headers"]))
        except (json.JSONDecodeError, TypeError):
            pass

    return {"method": (conn.get("http_method") or "GET").upper(), "url": url,
            "headers": headers, "params": params, "auth": auth}


def test_connection(conn: dict) -> tuple[bool, str]:
    if not (conn.get("base_url") or "").strip():
        return False, "No base URL set."
    try:
        import httpx

        req = build_request(conn)
        with httpx.Client(timeout=20, follow_redirects=True) as client:
            resp = client.request(**req)
        ok = resp.status_code < 400
        msg = f"{req['method']} {req['url']} → HTTP {resp.status_code}"
        if not ok:
            msg += f" — {resp.text[:120]}"
        return ok, msg
    except Exception as exc:  # noqa: BLE001
        return False, f"Failed: {exc}"


def save_test_result(conn_id: int, ok: bool) -> None:
    db.update("connections", conn_id, {
        "last_tested_at": db.now_iso(),
        "last_test_status": "ok" if ok else "failed",
    })
