"""Read historical WhatsApp/SMS messages from Twilio for the AI to summarize."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .. import config


def list_inbound(days: int = 7, channel: str = "whatsapp", limit: int = 200) -> list[dict]:
    """Return inbound messages from the last N days.

    channel='whatsapp' filters to whatsapp: addresses; 'sms' to plain numbers.
    Each item: {from, body, date, sid}.
    """
    sid = config.secret("TWILIO_ACCOUNT_SID")
    token = config.secret("TWILIO_AUTH_TOKEN")
    if not (sid and token):
        return []
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    out: list[dict] = []
    try:
        import httpx

        url = (f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
               f"?DateSent%3E={since}&PageSize=100")
        with httpx.Client(timeout=30) as client:
            while url and len(out) < limit:
                resp = client.get(url, auth=(sid, token))
                if resp.status_code != 200:
                    break
                data = resp.json()
                for m in data.get("messages", []):
                    if m.get("direction") != "inbound":
                        continue
                    frm = (m.get("from") or "")
                    is_wa = frm.startswith("whatsapp:")
                    if channel == "whatsapp" and not is_wa:
                        continue
                    if channel == "sms" and is_wa:
                        continue
                    out.append({
                        "from": frm.replace("whatsapp:", ""),
                        "body": m.get("body") or "",
                        "date": m.get("date_sent") or "",
                        "sid": m.get("sid"),
                    })
                nxt = data.get("next_page_uri")
                url = f"https://api.twilio.com{nxt}" if nxt else None
    except Exception:  # noqa: BLE001
        return out
    return out
