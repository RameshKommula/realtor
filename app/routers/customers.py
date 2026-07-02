from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse

from .. import database as db
from ..ai import assistant
from ..services import automation, import_service
from ..web import templates

router = APIRouter(prefix="/customers")


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


@router.get("")
def list_customers(request: Request, imported: str = "", skipped: str = ""):
    customers = db.query("SELECT * FROM customers ORDER BY id DESC")
    flash = None
    if imported or skipped:
        flash = {"imported": imported, "skipped": skipped}
    return templates.page("customers.html", request, customers=customers, flash=flash)


@router.post("/import")
async def import_file(file: UploadFile = File(...)):
    data = await file.read()
    rows = import_service.parse(file.filename or "", data)
    summary = import_service.import_customers(rows)
    return RedirectResponse(
        f"/customers?imported={summary['imported']}&skipped={summary['skipped']}",
        status_code=303)


@router.post("")
def create_customer(
    name: str = Form(...), email: str = Form(""), phone: str = Form(""),
    min_price: str = Form(""), max_price: str = Form(""), min_bedrooms: str = Form(""),
    preferred_city: str = Form(""), preferred_type: str = Form(""),
    interests: str = Form(""), source: str = Form("manual"),
    opt_in_email: str = Form("on"), opt_in_whatsapp: str = Form(""),
    opt_in_voice: str = Form(""),
):
    db.insert("customers", {
        "name": name, "email": email, "phone": phone,
        "min_price": _int(min_price), "max_price": _int(max_price),
        "min_bedrooms": _int(min_bedrooms), "preferred_city": preferred_city,
        "preferred_type": preferred_type, "interests": interests, "source": source,
        "opt_in_email": 1 if opt_in_email else 0,
        "opt_in_whatsapp": 1 if opt_in_whatsapp else 0,
        "opt_in_voice": 1 if opt_in_voice else 0,
    })
    return RedirectResponse("/customers", status_code=303)


@router.get("/{cid}")
def customer_detail(request: Request, cid: int):
    customer = db.get("customers", cid)
    if not customer:
        return RedirectResponse("/customers", status_code=303)
    props = db.query("SELECT * FROM properties WHERE status IN ('active','pending')")
    matches = assistant.rank_properties(customer, props, top=5)
    interactions = db.query(
        "SELECT * FROM interactions WHERE customer_id = ? ORDER BY id DESC", (cid,))
    return templates.page("customer_detail.html", request, customer=customer,
                          matches=matches, interactions=interactions)


@router.post("/{cid}/edit")
def edit_customer(
    cid: int, name: str = Form(...), email: str = Form(""), phone: str = Form(""),
    status: str = Form("new"), min_price: str = Form(""), max_price: str = Form(""),
    min_bedrooms: str = Form(""), preferred_city: str = Form(""),
    preferred_type: str = Form(""), interests: str = Form(""),
    opt_in_email: str = Form(""), opt_in_whatsapp: str = Form(""),
    opt_in_voice: str = Form(""),
):
    db.update("customers", cid, {
        "name": name, "email": email, "phone": phone, "status": status,
        "min_price": _int(min_price), "max_price": _int(max_price),
        "min_bedrooms": _int(min_bedrooms), "preferred_city": preferred_city,
        "preferred_type": preferred_type, "interests": interests,
        "opt_in_email": 1 if opt_in_email else 0,
        "opt_in_whatsapp": 1 if opt_in_whatsapp else 0,
        "opt_in_voice": 1 if opt_in_voice else 0,
    })
    return RedirectResponse(f"/customers/{cid}", status_code=303)


@router.post("/{cid}/send-matches")
def send_matches(cid: int):
    customer = db.get("customers", cid)
    if customer:
        automation.recommend_and_send(customer)
    return RedirectResponse(f"/customers/{cid}", status_code=303)


@router.post("/{cid}/followup")
def followup(cid: int):
    customer = db.get("customers", cid)
    if customer:
        automation.send_templated(customer, "followup")
    return RedirectResponse(f"/customers/{cid}", status_code=303)


@router.post("/{cid}/feedback")
def feedback(cid: int):
    automation.request_feedback(cid)
    return RedirectResponse(f"/customers/{cid}", status_code=303)


@router.post("/{cid}/delete")
def delete_customer(cid: int):
    # Detach references (history kept) so the FK-enforced delete succeeds.
    db.execute("UPDATE interactions SET customer_id=NULL WHERE customer_id=?", (cid,))
    db.execute("UPDATE openhouse_signups SET customer_id=NULL WHERE customer_id=?", (cid,))
    db.execute("UPDATE tasks SET related_customer_id=NULL WHERE related_customer_id=?", (cid,))
    db.execute("UPDATE documents SET customer_id=NULL WHERE customer_id=?", (cid,))
    db.execute("DELETE FROM feedback WHERE customer_id=?", (cid,))
    db.delete("customers", cid)
    return RedirectResponse("/customers", status_code=303)
