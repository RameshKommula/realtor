"""Jinja2 environment + a render helper that injects shared layout context."""
from __future__ import annotations

from fastapi import Request
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .. import config, database as db, security
from ..ai import assistant

NAV = [
    ("/", "Dashboard", "grid"),
    ("/assistant", "Assistant", "message-circle"),
    ("/tasks", "Tasks", "check-square"),
    ("/properties", "Listings", "home"),
    ("/customers", "Customers", "users"),
    ("/sellers", "Sellers", "briefcase"),
    ("/interactions", "Interactions", "mail"),
    ("/campaigns", "Campaigns", "megaphone"),
    ("/openhouse", "Open Houses", "door-open"),
    ("/documents", "Documents", "file-text"),
    ("/templates", "Templates", "layout"),
    ("/workflows", "Workflows", "git-branch"),
    ("/automation", "Automation", "zap"),
    ("/connections", "Connections", "plug"),
    ("/config", "Configuration", "settings"),
]

_env = Environment(
    loader=FileSystemLoader(str(config.TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)


def _money(value):
    try:
        return f"${int(value):,}"
    except (TypeError, ValueError):
        return "—"


_env.filters["money"] = _money
_env.filters["decrypt"] = security.decrypt_maybe


def render(template_name: str, request: Request, ctx: dict) -> str:
    base = {
        "request": request,
        "nav": NAV,
        "path": request.url.path,
        "agent_name": db.get_setting("agent_name", "Agent"),
        "agency_name": db.get_setting("agency_name", "Agency"),
        "ai_available": assistant.available(),
    }
    base.update(ctx)
    return _env.get_template(template_name).render(**base)


def page(template_name: str, request: Request, **ctx):
    from fastapi.responses import HTMLResponse
    return HTMLResponse(render(template_name, request, ctx))
