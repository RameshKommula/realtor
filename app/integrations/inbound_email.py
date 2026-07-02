"""Poll a Gmail/IMAP inbox for new mail and let the AI auto-reply to
real-estate messages. Runs from the scheduler when enabled in Config."""
from __future__ import annotations

import email
import imaplib
from email.utils import parseaddr

from .. import config, database as db
from . import channels


def enabled() -> bool:
    return (db.get_setting("inbound.email.enabled", "0") == "1"
            and channels.is_enabled("email")
            and channels.mode("email") == "real")


def _extract_text(msg) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in str(
                    part.get("Content-Disposition")):
                try:
                    return part.get_payload(decode=True).decode(
                        part.get_content_charset() or "utf-8", "replace")
                except Exception:  # noqa: BLE001
                    continue
        return ""
    try:
        return msg.get_payload(decode=True).decode(
            msg.get_content_charset() or "utf-8", "replace")
    except Exception:  # noqa: BLE001
        return msg.get_payload() if isinstance(msg.get_payload(), str) else ""


def backfill(days: int = 2, limit: int = 100) -> list[dict]:
    """Read (without marking seen) messages from the last N days for summarizing.

    Returns a list of {from, subject, body, date}. Does not auto-reply."""
    from datetime import datetime, timedelta
    host = config.secret("IMAP_HOST", "imap.gmail.com")
    user = config.secret("SMTP_USER")
    pwd = config.secret("SMTP_PASSWORD")
    if not (user and pwd):
        return []
    since = (datetime.utcnow() - timedelta(days=days)).strftime("%d-%b-%Y")
    out: list[dict] = []
    try:
        M = imaplib.IMAP4_SSL(host)
        M.login(user, pwd)
        M.select("INBOX")
        typ, data = M.search(None, f'(SINCE "{since}")')
        if typ != "OK":
            M.logout()
            return []
        for num in data[0].split()[-limit:]:
            typ, msg_data = M.fetch(num, "(BODY.PEEK[])")  # PEEK = don't mark seen
            if typ != "OK" or not msg_data or not msg_data[0]:
                continue
            msg = email.message_from_bytes(msg_data[0][1])
            out.append({
                "from": parseaddr(msg.get("From", ""))[1],
                "subject": msg.get("Subject", ""),
                "body": _extract_text(msg),
                "date": msg.get("Date", ""),
            })
        M.close()
        M.logout()
    except Exception:  # noqa: BLE001
        return out
    return out


def poll(max_messages: int = 10) -> int:
    """Process up to N unseen messages. Returns count handled."""
    # imported here to avoid a circular import at module load
    from ..services import automation

    host = config.secret("IMAP_HOST", "imap.gmail.com")
    user = config.secret("SMTP_USER")
    pwd = config.secret("SMTP_PASSWORD")
    if not (user and pwd):
        return 0
    handled = 0
    try:
        M = imaplib.IMAP4_SSL(host)
        M.login(user, pwd)
        M.select("INBOX")
        typ, data = M.search(None, "UNSEEN")
        if typ != "OK":
            M.logout()
            return 0
        for num in data[0].split()[:max_messages]:
            typ, msg_data = M.fetch(num, "(RFC822)")
            if typ != "OK" or not msg_data or not msg_data[0]:
                continue
            msg = email.message_from_bytes(msg_data[0][1])
            frm = parseaddr(msg.get("From", ""))[1]
            subject = msg.get("Subject", "")
            text = f"{subject}\n\n{_extract_text(msg)}".strip()
            if frm and text:
                automation.handle_inbound("email", frm, text, auto_send=True)
                handled += 1
        M.close()
        M.logout()
    except Exception:  # noqa: BLE001 — never crash the scheduler
        return handled
    return handled
