from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from .. import database as db, security
from ..ai import assistant
from ..services import automation, history_service
from ..web import templates

router = APIRouter(prefix="/interactions")


@router.get("")
def list_interactions(request: Request, channel: str = "", direction: str = ""):
    where, params = [], []
    if channel:
        where.append("i.channel = ?")
        params.append(channel)
    if direction:
        where.append("i.direction = ?")
        params.append(direction)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    rows = db.query(
        f"SELECT i.*, c.name AS customer_name, s.name AS seller_name "
        f"FROM interactions i LEFT JOIN customers c ON c.id = i.customer_id "
        f"LEFT JOIN sellers s ON s.id = i.seller_id {clause} ORDER BY i.id DESC LIMIT 200",
        params,
    )
    return templates.page("interactions.html", request, interactions=rows,
                          channel=channel, direction=direction)


@router.get("/{iid}")
def interaction_detail(request: Request, iid: int):
    row = db.get("interactions", iid)
    if not row:
        return RedirectResponse("/interactions", status_code=303)
    customer = db.get("customers", row["customer_id"]) if row.get("customer_id") else None
    return templates.page("interaction_detail.html", request, item=row, customer=customer)


@router.post("/{iid}/summarize")
def summarize(iid: int):
    row = db.get("interactions", iid)
    if row and row.get("body"):
        plain = security.decrypt(row["body"])
        db.update("interactions", iid,
                  {"summary": security.encrypt(assistant.summarize(plain))})
    return RedirectResponse(f"/interactions/{iid}", status_code=303)


@router.post("/simulate-inbound")
def simulate_inbound(channel: str = Form("email"), from_contact: str = Form(...),
                     text: str = Form(...)):
    """Simulate an inbound message to exercise the relevance-gated auto-reply."""
    automation.handle_inbound(channel, from_contact, text)
    return RedirectResponse("/interactions", status_code=303)


@router.post("/sync")
def sync_inbox(channel: str = Form("all")):
    """AI reads recent WhatsApp + email history → digest doc + follow-up tasks."""
    result = history_service.sync(
        do_email=channel in ("all", "email"),
        do_whatsapp=channel in ("all", "whatsapp"),
    )
    return RedirectResponse(f"/documents/{result['doc_id']}", status_code=303)
