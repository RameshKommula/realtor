"""Import customers/clients from CSV, Excel (.xlsx) or a phone address book
(vCard .vcf, or Google/Apple contacts CSV). Flexible column matching."""
from __future__ import annotations

import csv
import io
import re

from .. import database as db

# Column header candidates (substring match, case-insensitive)
_NAME = ["full name", "name", "display name", "contact"]
_FIRST = ["first name", "given name", "first"]
_LAST = ["last name", "family name", "surname", "last"]
_EMAIL = ["e-mail 1 - value", "email address", "email", "e-mail", "mail"]
_PHONE = ["phone 1 - value", "mobile", "phone", "cell", "tel"]
_CITY = ["preferred city", "city", "town"]
_MINP = ["min price", "min_price", "budget min"]
_MAXP = ["max price", "max_price", "budget", "budget max"]
_INTEREST = ["interests", "notes", "interest"]


def _find(headers: list[str], candidates: list[str]) -> str | None:
    low = {h.lower().strip(): h for h in headers}
    for cand in candidates:
        for key, orig in low.items():
            if cand == key:
                return orig
    for cand in candidates:  # looser substring pass
        for key, orig in low.items():
            if cand in key:
                return orig
    return None


def _row_to_customer(row: dict, cols: dict) -> dict | None:
    def g(key):
        c = cols.get(key)
        return (row.get(c) or "").strip() if c else ""

    name = g("name")
    if not name:
        name = " ".join(filter(None, [g("first"), g("last")])).strip()
    email = g("email")
    phone = g("phone")
    if not (name or email or phone):
        return None
    out = {"name": name or email or phone, "email": email, "phone": phone,
           "source": "import", "status": "new"}
    if g("city"):
        out["preferred_city"] = g("city")
    if g("interests"):
        out["interests"] = g("interests")
    for k, key in (("min_price", "minp"), ("max_price", "maxp")):
        v = re.sub(r"[^\d]", "", g(key))
        if v:
            out[k] = int(v)
    return out


def _columns(headers: list[str]) -> dict:
    return {
        "name": _find(headers, _NAME), "first": _find(headers, _FIRST),
        "last": _find(headers, _LAST), "email": _find(headers, _EMAIL),
        "phone": _find(headers, _PHONE), "city": _find(headers, _CITY),
        "minp": _find(headers, _MINP), "maxp": _find(headers, _MAXP),
        "interests": _find(headers, _INTEREST),
    }


def parse_csv(data: bytes) -> list[dict]:
    text = data.decode("utf-8-sig", "replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return []
    cols = _columns(reader.fieldnames)
    out = []
    for row in reader:
        c = _row_to_customer(row, cols)
        if c:
            out.append(c)
    return out


def parse_xlsx(data: bytes) -> list[dict]:
    try:
        from openpyxl import load_workbook
    except Exception:  # noqa: BLE001
        return []
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    headers = [str(h) if h is not None else "" for h in rows[0]]
    cols = _columns(headers)
    out = []
    for r in rows[1:]:
        row = {headers[i]: (r[i] if i < len(r) else None) for i in range(len(headers))}
        row = {k: ("" if v is None else str(v)) for k, v in row.items()}
        c = _row_to_customer(row, cols)
        if c:
            out.append(c)
    return out


def parse_vcf(data: bytes) -> list[dict]:
    text = data.decode("utf-8", "replace")
    out = []
    for card in re.split(r"BEGIN:VCARD", text):
        if "END:VCARD" not in card:
            continue
        name = re.search(r"\nFN[^:]*:(.+)", card)
        email = re.search(r"\nEMAIL[^:]*:(.+)", card)
        phone = re.search(r"\nTEL[^:]*:(.+)", card)
        n = (name.group(1).strip() if name else "")
        e = (email.group(1).strip() if email else "")
        p = (phone.group(1).strip() if phone else "")
        if n or e or p:
            out.append({"name": n or e or p, "email": e, "phone": p,
                        "source": "import", "status": "new"})
    return out


def parse(filename: str, data: bytes) -> list[dict]:
    fn = (filename or "").lower()
    if fn.endswith(".vcf"):
        return parse_vcf(data)
    if fn.endswith(".xlsx"):
        return parse_xlsx(data)
    return parse_csv(data)  # default: CSV


def import_customers(rows: list[dict]) -> dict:
    summary = {"imported": 0, "skipped": 0, "total": len(rows)}
    for c in rows:
        exists = None
        if c.get("email"):
            exists = db.query_one("SELECT id FROM customers WHERE email = ?", (c["email"],))
        if not exists and c.get("phone"):
            exists = db.query_one("SELECT id FROM customers WHERE phone = ?", (c["phone"],))
        if exists:
            summary["skipped"] += 1
            continue
        db.insert("customers", {**c, "opt_in_email": 1 if c.get("email") else 0,
                                "opt_in_whatsapp": 0})
        summary["imported"] += 1
    return summary
