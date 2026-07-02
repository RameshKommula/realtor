"""Concrete send/sync implementations for each provider.

Each function returns a result dict:
    {"ok": bool, "mode": "mock"|"real", "status": str,
     "transcript": str, "external_url": str|None, "error": str|None}

Persisting an `interactions` row is the caller's job (services layer), so the
provider stays focused on the transport.
"""
from __future__ import annotations

import smtplib
import uuid
from email.mime.text import MIMEText

from .. import config
from . import channels


def wa_addr(addr: str) -> str:
    """Normalize a WhatsApp address to the `whatsapp:+E164` form Twilio requires."""
    a = (addr or "").strip().replace(" ", "")
    if not a:
        return a
    if a.startswith("whatsapp:"):
        a = a[len("whatsapp:"):]
    return "whatsapp:" + a


def _result(ok, mode, status, transcript="", external_url=None, error=None):
    return {
        "ok": ok,
        "mode": mode,
        "status": status,
        "transcript": transcript,
        "external_url": external_url,
        "error": error,
    }


# ----------------------------------------------------------------------- EMAIL
def send_email(to: str, subject: str, body: str, html: str | None = None) -> dict:
    if not channels.is_enabled("email"):
        return _result(False, channels.mode("email"), "disabled",
                       error="Email channel is turned off in Configuration.")
    mode = channels.mode("email")
    transcript = f"To: {to}\nSubject: {subject}\n\n{body}"
    if html:
        transcript += "\n[+ photo slideshow attached]"
    if mode == "mock":
        return _result(True, "mock", "sent", transcript=transcript)
    # real
    try:
        if html:
            from email.mime.multipart import MIMEMultipart
            msg = MIMEMultipart("alternative")
            msg.attach(MIMEText(body, "plain"))
            msg.attach(MIMEText(html, "html"))
        else:
            msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = config.secret("SMTP_FROM") or config.secret("SMTP_USER")
        msg["To"] = to
        with smtplib.SMTP(config.secret("SMTP_HOST"), int(config.secret("SMTP_PORT", "587"))) as s:
            s.starttls()
            s.login(config.secret("SMTP_USER"), config.secret("SMTP_PASSWORD"))
            s.send_message(msg)
        return _result(True, "real", "sent", transcript=transcript)
    except Exception as exc:  # noqa: BLE001 — surface any SMTP failure to the UI
        return _result(False, "real", "failed", error=str(exc))


# -------------------------------------------------------------------- WHATSAPP
def send_whatsapp(to: str, body: str) -> dict:
    if not channels.is_enabled("whatsapp"):
        return _result(False, channels.mode("whatsapp"), "disabled",
                       error="WhatsApp channel is turned off in Configuration.")
    mode = channels.mode("whatsapp")
    if mode == "mock":
        return _result(True, "mock", "sent", transcript=f"WhatsApp to {to}:\n{body}")
    try:
        import httpx

        sid = config.secret("TWILIO_ACCOUNT_SID")
        token = config.secret("TWILIO_AUTH_TOKEN")
        from_ = wa_addr(config.secret("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886"))
        resp = httpx.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            data={"From": from_, "To": wa_addr(to), "Body": body},
            auth=(sid, token),
            timeout=20,
        )
        ok = resp.status_code < 300
        return _result(ok, "real", "sent" if ok else "failed",
                       transcript=f"WhatsApp to {to}:\n{body}",
                       error=None if ok else resp.text)
    except Exception as exc:  # noqa: BLE001
        return _result(False, "real", "failed", error=str(exc))


# ------------------------------------------------------------------------ VOICE
def place_call(to: str, script: str, simulated_reply: str = "") -> dict:
    """Voice call. Mock returns a simulated two-way transcript."""
    if not channels.is_enabled("voice"):
        return _result(False, channels.mode("voice"), "disabled",
                       error="Voice channel is turned off in Configuration.")
    mode = channels.mode("voice")
    if mode == "mock":
        reply = simulated_reply or "Thanks for calling, that sounds great — please send me the details."
        transcript = (
            f"[Outbound call to {to}]\n"
            f"Agent (AI): {script}\n"
            f"Customer: {reply}\n"
            f"Agent (AI): Wonderful, I'll email those over right away. Have a great day!"
        )
        return _result(True, "mock", "completed", transcript=transcript)
    try:
        import httpx

        sid = config.secret("TWILIO_ACCOUNT_SID")
        token = config.secret("TWILIO_AUTH_TOKEN")
        from_ = config.secret("TWILIO_VOICE_FROM")
        twiml = f"<Response><Say voice='Polly.Joanna'>{script}</Say></Response>"
        resp = httpx.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
            data={"From": from_, "To": to, "Twiml": twiml},
            auth=(sid, token),
            timeout=20,
        )
        ok = resp.status_code < 300
        return _result(ok, "real", "initiated" if ok else "failed",
                       transcript=f"[Call to {to}] Script: {script}",
                       error=None if ok else resp.text)
    except Exception as exc:  # noqa: BLE001
        return _result(False, "real", "failed", error=str(exc))


# ------------------------------------------------------------------ GOOGLE DOCS
def create_doc(title: str, body: str) -> dict:
    """Create/store a document. Mock returns a local pseudo-URL."""
    mode = channels.mode("docs")
    if mode == "mock" or not config.secret("GOOGLE_SERVICE_ACCOUNT_JSON"):
        slug = uuid.uuid4().hex[:10]
        return _result(True, "mock", "created",
                       external_url=f"/documents/view/{slug}")
    # Real Google Docs creation requires google-api-python-client + service
    # account; left as an extension point for prod.
    return _result(False, "real", "unsupported",
                   error="Real Google Docs export not configured; using local store.")


# --------------------------------------------------------------- LISTING PORTALS
def sync_listing(portal: str, prop: dict) -> dict:
    """Push a listing to MLS / Zillow / realtor.com. Mock simulates success."""
    if not channels.is_enabled(portal):
        return _result(False, channels.mode(portal), "disabled",
                       error=f"{portal} is turned off in Configuration.")
    mode = channels.mode(portal)
    if mode == "mock":
        ref = f"{portal.upper()}-{uuid.uuid4().hex[:8].upper()}"
        return _result(True, "mock", "listed",
                       transcript=f"Synced '{prop.get('title')}' to {portal} (ref {ref})",
                       external_url=f"https://{portal}.example/listing/{ref}")
    # Real portal APIs vary; extension point for prod.
    return _result(False, "real", "unsupported",
                   error=f"Real {portal} API not configured.")


def fetch_listing_photos(address: str, count: int = 6) -> list[dict]:
    """Pull property photos by address.

    Real path uses a configured Zillow/3rd-party API (extension point). Until
    that's wired, returns address-seeded stock house photos so the slideshow
    works now. Each item: {url, caption}.
    """
    import hashlib

    if channels.mode("zillow") == "real" and config.secret("ZILLOW_API_KEY"):
        # --- Real provider extension point ---------------------------------
        # Zillow's public photo API is deprecated; plug a licensed data
        # provider here (e.g. Bridge Interactive / a RapidAPI Zillow endpoint)
        # using config.secret("ZILLOW_API_KEY"). Fall through to stock on error.
        try:
            import httpx  # noqa: F401  (used once a real endpoint is set)
            # resp = httpx.get(<provider_url>, params={"address": address}, ...)
            # return [{"url": img, "caption": ""} for img in resp.json()[...]]
            pass
        except Exception:  # noqa: BLE001
            pass

    # --- Stock fallback (stable per address) -------------------------------
    seed = int(hashlib.md5((address or "home").encode()).hexdigest()[:6], 16)
    tags = ["house", "house-exterior", "living-room", "kitchen", "bedroom", "bathroom"]
    return [
        {"url": f"https://loremflickr.com/800/600/{t}?lock={seed + i}",
         "caption": t.replace("-", " ").title()}
        for i, t in enumerate(tags[:count])
    ]


def post_social(account: dict, message: str, image_urls: list[str] | None = None) -> dict:
    """Publish a post to a social account (FB page / IG / WhatsApp group / etc.).

    Mock returns a simulated post URL. Real path is a per-platform extension
    point (Facebook/Instagram Graph API, etc.)."""
    from .. import security

    platform = account.get("platform", "social")
    if not account.get("enabled", 1):
        return _result(False, account.get("mode", "mock"), "disabled",
                       error=f"{account.get('name')} is disabled.")
    mode = account.get("mode", "mock")
    if mode == "mock":
        ref = uuid.uuid4().hex[:10]
        imgs = f" (+{len(image_urls)} photo(s))" if image_urls else ""
        return _result(True, "mock", "posted",
                       transcript=f"[{platform}] {account.get('name')}: {message}{imgs}",
                       external_url=f"https://{platform}.example/post/{ref}")
    # --- Real extension point ------------------------------------------------
    token = security.decrypt(account.get("access_token") or "")
    target = account.get("target")
    try:
        import httpx  # noqa: F401
        if platform == "facebook" and token and target:
            resp = httpx.post(
                f"https://graph.facebook.com/{target}/feed",
                data={"message": message, "access_token": token}, timeout=20)
            ok = resp.status_code < 300
            return _result(ok, "real", "posted" if ok else "failed",
                           transcript=f"[facebook] {message}",
                           error=None if ok else resp.text[:200])
        # instagram/whatsapp group posting requires additional setup; stubbed.
        return _result(False, "real", "unsupported",
                       error=f"Real {platform} posting not configured yet.")
    except Exception as exc:  # noqa: BLE001
        return _result(False, "real", "failed", error=str(exc))


def sync_open_house(portal: str, open_house: dict, prop: dict) -> dict:
    """Push an open-house schedule (date/time) to a listing portal."""
    if not channels.is_enabled(portal):
        return _result(False, channels.mode(portal), "disabled",
                       error=f"{portal} is turned off in Configuration.")
    mode = channels.mode(portal)
    when = open_house.get("scheduled_for") or "TBD"
    if mode == "mock":
        ref = f"{portal.upper()}-OH-{uuid.uuid4().hex[:6].upper()}"
        return _result(True, "mock", "scheduled",
                       transcript=(f"Open house for '{(prop or {}).get('title','listing')}' "
                                   f"scheduled {when} synced to {portal} (ref {ref})"),
                       external_url=f"https://{portal}.example/openhouse/{ref}")
    # Real portal open-house APIs vary; extension point for prod.
    return _result(False, "real", "unsupported",
                   error=f"Real {portal} open-house API not configured.")


def fetch_listing_status(portal: str, prop: dict) -> dict:
    """Mock status check — returns simulated views/leads for monitoring."""
    h = abs(hash(f"{portal}{prop.get('id')}"))
    return {
        "portal": portal,
        "views": 40 + h % 400,
        "saves": 2 + h % 30,
        "leads": h % 6,
        "status": prop.get("status", "active"),
    }
