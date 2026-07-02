from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

from .. import config, database as db, security
from ..ai import assistant
from ..integrations import channels, diagnostics
from ..services import connections_service
from ..web import templates
from .social import PLATFORMS

router = APIRouter(prefix="/config")

# Each card is one self-contained integration: its own fields, on/off, mode,
# Save and (optionally) Test connection. This replaces the old single big form.
CARDS = [
    {"name": "ai", "label": "AI — Claude", "icon": "sparkles", "channel": None,
     "blurb": "Enables AI drafting, summaries, day-planning and matching.",
     "test": True, "test_to": False,
     "fields": [("ANTHROPIC_API_KEY", "Claude API key", "password"),
                ("ANTHROPIC_MODEL", "Model (optional)", "text")]},
    {"name": "email", "label": "Email — Gmail / SMTP", "icon": "mail", "channel": "email",
     "blurb": "Gmail needs an App Password (2-Step Verification on).",
     "test": True, "test_to": True,
     "fields": [("SMTP_HOST", "SMTP host (smtp.gmail.com)", "text"),
                ("SMTP_PORT", "SMTP port (587)", "text"),
                ("SMTP_USER", "SMTP user (you@gmail.com)", "text"),
                ("SMTP_PASSWORD", "App password", "password"),
                ("SMTP_FROM", "From address", "text")]},
    {"name": "whatsapp", "label": "WhatsApp — Twilio", "icon": "message-circle", "channel": "whatsapp",
     "blurb": "Use the Twilio WhatsApp sandbox to test; recipients must join it.",
     "test": True, "test_to": True,
     "fields": [("TWILIO_ACCOUNT_SID", "Twilio Account SID", "password"),
                ("TWILIO_AUTH_TOKEN", "Twilio Auth Token", "password"),
                ("TWILIO_WHATSAPP_FROM", "WhatsApp from (whatsapp:+1415...)", "text")]},
    {"name": "voice", "label": "Voice — Twilio", "icon": "phone", "channel": "voice",
     "blurb": "Shares the Twilio SID/Token above; add a voice-capable number.",
     "test": True, "test_to": False,
     "fields": [("TWILIO_ACCOUNT_SID", "Twilio Account SID", "password"),
                ("TWILIO_AUTH_TOKEN", "Twilio Auth Token", "password"),
                ("TWILIO_VOICE_FROM", "Voice from (+1...)", "text")]},
    {"name": "docs", "label": "Google Docs", "icon": "file-text", "channel": "docs",
     "blurb": "Service-account JSON path to export documents to Google Docs.",
     "test": False, "test_to": False,
     "fields": [("GOOGLE_SERVICE_ACCOUNT_JSON", "Service account JSON path", "text")]},
    {"name": "mls", "label": "MLS", "icon": "network", "channel": "mls",
     "blurb": "Listing portal sync. Mock mode works with no key.",
     "test": True, "test_to": False,
     "fields": [("MLS_API_KEY", "MLS API key", "password")]},
    {"name": "zillow", "label": "Zillow", "icon": "home", "channel": "zillow",
     "blurb": "Listing portal sync. Mock mode works with no key.",
     "test": True, "test_to": False,
     "fields": [("ZILLOW_API_KEY", "Zillow API key", "password")]},
    {"name": "realtor", "label": "realtor.com", "icon": "home", "channel": "realtor",
     "blurb": "Listing portal sync. Mock mode works with no key.",
     "test": True, "test_to": False,
     "fields": [("REALTOR_API_KEY", "realtor.com API key", "password")]},
]


def _card_state(card: dict) -> dict:
    state = {**card}
    if card["channel"]:
        state["enabled"] = channels.is_enabled(card["channel"])
        state["mode"] = channels.mode(card["channel"])
    if card["name"] == "email":
        state["inbound_enabled"] = db.get_setting("inbound.email.enabled", "0") == "1"
    if card["name"] in ("email", "whatsapp"):
        state["lookback_days"] = db.get_setting(
            f"inbound.{card['name']}.lookback_days", "7" if card["name"] == "whatsapp" else "2")
    fields = []
    for name, label, ftype in card["fields"]:
        stored = db.get_setting(f"secret.{name}", "") or config.get(name)
        fields.append({"name": name, "label": label, "type": ftype, "set": bool(stored)})
    state["fields"] = fields
    return state


@router.get("")
def config_page(request: Request):
    cards = [_card_state(c) for c in CARDS]
    socials = db.query("SELECT * FROM social_accounts ORDER BY id DESC")
    return templates.page(
        "config.html", request, cards=cards, socials=socials, platforms=PLATFORMS,
        ai_available=assistant.available(),
        encryption_active=security.is_active(),
    )


@router.post("/test-all")
def test_all():
    """Run every connection test and return aggregated results."""
    results = []
    for name, _ in [(c["name"], c["label"]) for c in CARDS if c.get("test")]:
        ok, msg = diagnostics.run(name)
        results.append({"group": "Integration", "name": name, "ok": ok, "message": msg})
    for c in db.query("SELECT * FROM connections WHERE enabled = 1"):
        ok, msg = connections_service.test_connection(c)
        results.append({"group": "Connection", "name": c["name"], "ok": ok, "message": msg})
    for s in db.query("SELECT * FROM social_accounts WHERE enabled = 1"):
        # Don't actually post in real mode during a bulk test — just verify config.
        has_token = bool(s.get("access_token"))
        ok = s.get("mode") == "mock" or has_token
        msg = ("mock mode (ready)" if s.get("mode") == "mock"
               else ("token set" if has_token else "no access token saved"))
        results.append({"group": "Social", "name": s["name"], "ok": ok, "message": msg})
    passed = sum(1 for r in results if r["ok"])
    return JSONResponse({"results": results, "passed": passed, "total": len(results)})


@router.post("/identity")
async def save_identity(request: Request):
    form = await request.form()
    db.set_setting("agent_name", (form.get("agent_name") or "").strip() or "Agent")
    db.set_setting("agency_name", (form.get("agency_name") or "").strip() or "Agency")
    base = (form.get("public_base_url") or "").strip().rstrip("/")
    if base:
        db.set_setting("public_base_url", base)
    return RedirectResponse("/config", status_code=303)


@router.post("/integration/{name}")
async def save_integration(request: Request, name: str):
    card = next((c for c in CARDS if c["name"] == name), None)
    if not card:
        return RedirectResponse("/config", status_code=303)
    form = await request.form()
    if card["channel"]:
        enabled = form.get("enabled") == "on"
        mode = form.get("mode", "mock")
        channels.set_channel(card["channel"], enabled, mode if mode in ("mock", "real") else "mock")
    for field_name, _, _ in card["fields"]:
        value = (form.get(field_name) or "").strip()
        if value:  # only overwrite when a new value is supplied
            db.set_setting(f"secret.{field_name}", security.encrypt(value))
    if name == "email":
        db.set_setting("inbound.email.enabled", "1" if form.get("inbound_enabled") == "on" else "0")
    if name in ("email", "whatsapp"):
        lb = (form.get("lookback_days") or "").strip()
        if lb.isdigit():
            db.set_setting(f"inbound.{name}.lookback_days", lb)
    return RedirectResponse(f"/config#{name}", status_code=303)


@router.post("/test/{name}")
async def test_connection(request: Request, name: str):
    form = await request.form()
    ok, message = diagnostics.run(name, (form.get("test_to") or "").strip())
    return JSONResponse({"ok": ok, "message": message})
