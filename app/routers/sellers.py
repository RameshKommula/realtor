from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from .. import database as db
from ..integrations import providers
from ..services import automation
from ..web import templates

router = APIRouter(prefix="/sellers")


@router.get("")
def list_sellers(request: Request):
    sellers = db.query("SELECT * FROM sellers ORDER BY id DESC")
    for s in sellers:
        s["property_count"] = db.count("properties", "seller_id = ?", (s["id"],))
    return templates.page("sellers.html", request, sellers=sellers)


@router.post("")
def create_seller(name: str = Form(...), email: str = Form(""), phone: str = Form(""),
                  status: str = Form("prospect"), notes: str = Form("")):
    db.insert("sellers", {"name": name, "email": email, "phone": phone,
                          "status": status, "notes": notes})
    return RedirectResponse("/sellers", status_code=303)


@router.get("/{sid}")
def seller_detail(request: Request, sid: int):
    seller = db.get("sellers", sid)
    if not seller:
        return RedirectResponse("/sellers", status_code=303)
    props = db.query("SELECT * FROM properties WHERE seller_id = ? ORDER BY id DESC", (sid,))
    interactions = db.query(
        "SELECT * FROM interactions WHERE seller_id = ? ORDER BY id DESC", (sid,))
    return templates.page("seller_detail.html", request, seller=seller,
                          properties=props, interactions=interactions)


@router.post("/{sid}/edit")
def edit_seller(sid: int, name: str = Form(...), email: str = Form(""),
                phone: str = Form(""), status: str = Form("prospect"),
                notes: str = Form("")):
    db.update("sellers", sid, {"name": name, "email": email, "phone": phone,
                               "status": status, "notes": notes})
    return RedirectResponse(f"/sellers/{sid}", status_code=303)


@router.post("/{sid}/reach-out")
def reach_out(sid: int, message: str = Form(...)):
    seller = db.get("sellers", sid)
    if seller and seller.get("email"):
        res = providers.send_email(seller["email"], "An update on your property", message)
        automation.log_interaction(channel="email", result=res, seller_id=sid,
                                   subject="Seller update")
    return RedirectResponse(f"/sellers/{sid}", status_code=303)


@router.post("/{sid}/delete")
def delete_seller(sid: int):
    # Detach references so the FK-enforced delete succeeds (listings kept).
    db.execute("UPDATE properties SET seller_id=NULL WHERE seller_id=?", (sid,))
    db.execute("UPDATE interactions SET seller_id=NULL WHERE seller_id=?", (sid,))
    db.execute("UPDATE documents SET seller_id=NULL WHERE seller_id=?", (sid,))
    db.delete("sellers", sid)
    return RedirectResponse("/sellers", status_code=303)
