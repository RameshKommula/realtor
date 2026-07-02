"""Connection tests for each integration. Each returns (ok, message).

Tests read the *saved* (encrypted) credentials via config.secret(), so the flow
is: enter values → Save → Test connection.
"""
from __future__ import annotations

import smtplib

from .. import config
from . import channels


def _mock_ready(name: str) -> tuple[bool, str] | None:
    """If the channel is in mock mode, it 'works' (simulated) — short-circuit."""
    if channels.mode(name) == "mock":
        return True, "mock mode (ready — simulated, no external call)"
    return None


def test_email(test_to: str = "") -> tuple[bool, str]:
    mock = _mock_ready("email")
    if mock and not test_to:
        return mock
    host = config.secret("SMTP_HOST")
    user = config.secret("SMTP_USER")
    pwd = config.secret("SMTP_PASSWORD")
    port = config.secret("SMTP_PORT", "587")
    if not (host and user and pwd):
        return False, "Missing SMTP host/user/password. Save them first."
    try:
        with smtplib.SMTP(host, int(port), timeout=15) as s:
            s.starttls()
            s.login(user, pwd)
            if test_to:
                from email.mime.text import MIMEText
                msg = MIMEText("✅ EstateAI test email — your SMTP/Gmail setup works!")
                msg["Subject"] = "EstateAI test email"
                msg["From"] = config.secret("SMTP_FROM") or user
                msg["To"] = test_to
                s.send_message(msg)
                return True, f"Authenticated and sent a test email to {test_to}."
        return True, f"Connected to {host}:{port} and authenticated as {user}."
    except Exception as exc:  # noqa: BLE001
        return False, f"Failed: {exc}"


def _twilio_account_ok() -> tuple[bool, str]:
    sid = config.secret("TWILIO_ACCOUNT_SID")
    token = config.secret("TWILIO_AUTH_TOKEN")
    if not (sid and token):
        return False, "Missing Twilio Account SID / Auth Token. Save them first."
    try:
        import httpx

        resp = httpx.get(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}.json",
            auth=(sid, token), timeout=15,
        )
        if resp.status_code == 200:
            name = resp.json().get("friendly_name", sid)
            return True, f"Twilio credentials valid (account: {name})."
        return False, f"Twilio rejected credentials (HTTP {resp.status_code})."
    except Exception as exc:  # noqa: BLE001
        return False, f"Failed: {exc}"


_SANDBOX_FROM = "whatsapp:+14155238886"


def _explain_twilio_error(code, text: str) -> str:
    hints = {
        63007: ("Your 'From' is not a registered WhatsApp sender. For testing set "
                f"WhatsApp from to the sandbox number {_SANDBOX_FROM} and join the "
                "sandbox, or register your number as a WhatsApp sender in Twilio."),
        63016: ("Recipient hasn't messaged you in 24h — outside the session window "
                "you must use an approved template (production senders only)."),
        63015: "Recipient hasn't joined your WhatsApp sandbox yet.",
        21211: "That 'To' number isn't a valid phone number (use E.164, e.g. +1443...).",
        21910: "From/To channel mismatch — both must be WhatsApp.",
    }
    try:
        return hints.get(int(code), text[:200])
    except (TypeError, ValueError):
        return text[:200]


def test_whatsapp(test_to: str = "") -> tuple[bool, str]:
    mock = _mock_ready("whatsapp")
    if mock and not test_to:
        return mock
    ok, msg = _twilio_account_ok()
    if not ok:
        return ok, msg
    from .providers import wa_addr
    frm = wa_addr(config.secret("TWILIO_WHATSAPP_FROM", _SANDBOX_FROM))
    note = ""
    if frm != _SANDBOX_FROM:
        note = (f" ⚠ Your From ({frm}) is not the sandbox number — it must be a "
                "registered WhatsApp sender or sends will fail with 63007.")
    if test_to:
        try:
            import httpx
            sid = config.secret("TWILIO_ACCOUNT_SID")
            token = config.secret("TWILIO_AUTH_TOKEN")
            resp = httpx.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                data={"From": frm, "To": wa_addr(test_to),
                      "Body": "✅ EstateAI test WhatsApp message — setup works!"},
                auth=(sid, token), timeout=20,
            )
            if resp.status_code < 300:
                return True, f"Sent a test WhatsApp to {test_to} (check the phone)."
            try:
                code = resp.json().get("code")
            except Exception:  # noqa: BLE001
                code = None
            return False, f"Send failed: {_explain_twilio_error(code, resp.text)}"
        except Exception as exc:  # noqa: BLE001
            return False, f"Failed: {exc}"
    return True, msg + f" From: {frm}." + note + " Add a recipient (joined the sandbox) to send a real test."


def test_voice() -> tuple[bool, str]:
    mock = _mock_ready("voice")
    if mock:
        return mock
    ok, msg = _twilio_account_ok()
    if not ok:
        return ok, msg
    if not config.secret("TWILIO_VOICE_FROM"):
        return False, "Twilio credentials OK, but no Voice 'from' number saved."
    return True, msg + f" Voice from: {config.secret('TWILIO_VOICE_FROM')}."


def test_ai() -> tuple[bool, str]:
    if not config.secret("ANTHROPIC_API_KEY"):
        return False, "No Claude API key saved."
    try:
        import httpx

        resp = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": config.secret("ANTHROPIC_API_KEY"),
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={"model": config.secret("ANTHROPIC_MODEL") or config.ANTHROPIC_MODEL,
                  "max_tokens": 5, "messages": [{"role": "user", "content": "ping"}]},
            timeout=30,
        )
        if resp.status_code == 200:
            return True, f"Claude reachable (model {config.secret('ANTHROPIC_MODEL') or config.ANTHROPIC_MODEL})."
        return False, f"Claude API error (HTTP {resp.status_code}): {resp.text[:200]}"
    except Exception as exc:  # noqa: BLE001
        return False, f"Failed: {exc}"


def test_portal(name: str) -> tuple[bool, str]:
    """Listing portals (MLS/Zillow/realtor) have no public sandbox API here."""
    mock = _mock_ready(name)
    if mock:
        return mock
    key = config.secret(f"{name.upper()}_API_KEY")
    if not key:
        return False, f"Real mode but no {name} API key saved."
    return True, f"{name} API key is saved. Real portal sync is a prod extension point."


def run(target: str, test_to: str = "") -> tuple[bool, str]:
    return {
        "email": lambda: test_email(test_to),
        "whatsapp": lambda: test_whatsapp(test_to),
        "voice": test_voice,
        "ai": test_ai,
        "mls": lambda: test_portal("mls"),
        "zillow": lambda: test_portal("zillow"),
        "realtor": lambda: test_portal("realtor"),
    }.get(target, lambda: (False, "Unknown target"))()
