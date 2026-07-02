"""AI inbox sync: read recent WhatsApp + email history, summarize into a digest
document, and create follow-up tasks. Lookback windows are configurable."""
from __future__ import annotations

from .. import database as db, security
from ..ai import assistant
from ..integrations import channels, inbound_email, twilio_history


def lookback(channel: str) -> int:
    default = "7" if channel == "whatsapp" else "2"
    try:
        return int(db.get_setting(f"inbound.{channel}.lookback_days", default))
    except ValueError:
        return int(default)


def _link_customer(contact: str) -> dict | None:
    return db.query_one("SELECT * FROM customers WHERE email = ? OR phone = ?",
                        (contact, contact))


# Local-parts / domains that are clearly automated bulk senders — never personal
# real-estate inquiries, so we skip them entirely (no log, no follow-up).
_AUTOMATED = [
    "no-reply", "noreply", "no_reply", "donotreply", "do-not-reply",
    "mailer-daemon", "postmaster", "notifications@", "notification@",
    "newsletter", "marketing@", "billing@", "reminders@", "reminder@",
    "updates@", "update@", "alerts@", "team@", "hello@", "news@", "info@info",
    "@mail.", "@email.", "@e.", "@em.", "@team.", "beehiiv", "mailchimp",
    "sendgrid", "twilio.com", "googlemail.com", "@news", "@marketing",
]


def _is_automated_sender(contact: str) -> bool:
    c = (contact or "").lower()
    return any(tok in c for tok in _AUTOMATED)


def _log_inbound(channel: str, contact: str, text: str, customer_id):
    db.insert("interactions", {
        "channel": channel, "direction": "inbound", "customer_id": customer_id,
        "subject": "Imported message", "body": security.encrypt(text),
        "summary": security.encrypt(assistant.summarize(text)) if len(text) > 400 else None,
        "status": "received", "mode": "real",
    })


def _make_followup(contact: str, customer, summary: str) -> bool:
    """Create a follow-up task, deduped: skip if an open one exists for contact."""
    who = (customer or {}).get("name") or contact
    existing = db.query_one(
        "SELECT id FROM tasks WHERE status != 'done' AND category='followup' AND title LIKE ?",
        (f"Follow up with {who}%",))
    if existing:
        return False
    db.insert("tasks", {
        "title": f"Follow up with {who}",
        "detail": summary, "category": "followup", "priority": "high",
        "assigned_to": "AI", "created_by": "automation",
        "related_customer_id": (customer or {}).get("id"),
    })
    return True


def sync(do_email: bool = True, do_whatsapp: bool = True) -> dict:
    """Run the inbox sync and return a digest dict (also stored as a Document)."""
    items: list[dict] = []  # {channel, from, text, customer}
    errors = []

    if do_whatsapp and channels.is_enabled("whatsapp") and channels.mode("whatsapp") == "real":
        for m in twilio_history.list_inbound(lookback("whatsapp"), channel="whatsapp"):
            items.append({"channel": "whatsapp", "from": m["from"],
                          "text": m["body"], "date": m.get("date", "")})
    elif do_whatsapp:
        errors.append("WhatsApp not in real mode (no live history to read).")

    if do_email and channels.is_enabled("email") and channels.mode("email") == "real":
        for m in inbound_email.backfill(lookback("email")):
            text = f"{m.get('subject','')}\n{m.get('body','')}".strip()
            items.append({"channel": "email", "from": m["from"],
                          "text": text, "date": m.get("date", "")})
    elif do_email:
        errors.append("Email not in real mode / IMAP creds missing.")

    relevant, followups, lines, skipped_auto = [], 0, [], 0
    for it in items:
        if _is_automated_sender(it["from"]):
            skipped_auto += 1
            continue  # skip bulk/no-reply senders entirely
        customer = _link_customer(it["from"])
        _log_inbound(it["channel"], it["from"], it["text"], (customer or {}).get("id"))
        is_rel, _ = assistant.is_real_estate_related(it["text"])
        if not is_rel:
            continue
        one = assistant.summarize(it["text"])
        relevant.append({**it, "summary": one, "customer": customer})
        lines.append(f"- [{it['channel']}] {(customer or {}).get('name') or it['from']}: {one}")
        if _make_followup(it["from"], customer, one):
            followups += 1

    digest_body = _build_digest(lines, len(items), len(relevant), followups,
                                errors, skipped_auto)
    doc_id = db.insert("documents", {
        "title": f"Inbox digest — {db.now_iso()[:10]}",
        "doc_type": "note", "body": digest_body,
    })
    return {"scanned": len(items), "relevant": len(relevant),
            "followups": followups, "doc_id": doc_id, "errors": errors,
            "skipped_auto": skipped_auto}


def _build_digest(lines, scanned, relevant, followups, errors, skipped_auto=0) -> str:
    overview = (f"INBOX DIGEST ({db.now_iso()[:16]})\n"
                f"Scanned {scanned} message(s); skipped {skipped_auto} automated/bulk; "
                f"{relevant} real-estate related; "
                f"{followups} follow-up task(s) created.\n")
    if errors:
        overview += "Notes: " + "; ".join(errors) + "\n"
    if lines:
        overview += "\nRELEVANT MESSAGES\n" + "\n".join(lines) + "\n"
        # An AI-written executive summary of the relevant items, when available.
        rollup = assistant.summarize("\n".join(lines)) if len(lines) > 1 else ""
        if rollup and rollup != "\n".join(lines):
            overview += f"\nSUMMARY\n{rollup}\n"
    else:
        overview += "\nNo real-estate-related messages found in the window.\n"
    return overview
