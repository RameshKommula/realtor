from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from .. import database as db
from ..services import templates_service as tpl
from ..web import templates

router = APIRouter(prefix="/templates")

KINDS = ["email", "whatsapp", "voice", "listing_proposal", "sale_proposal"]
PURPOSES = ["property_details", "new_listing", "open_house_invite", "followup",
            "feedback", "proposal"]


@router.get("")
def list_templates(request: Request):
    rows = db.query("SELECT * FROM templates ORDER BY kind, purpose, id")
    return templates.page("templates.html", request, templates_rows=rows,
                          kinds=KINDS, purposes=PURPOSES,
                          placeholders=tpl.PLACEHOLDER_HELP)


@router.post("")
def create_template(name: str = Form(...), kind: str = Form("email"),
                    purpose: str = Form("followup"), subject: str = Form(""),
                    body: str = Form(...)):
    db.insert("templates", {"name": name, "kind": kind, "purpose": purpose,
                            "subject": subject, "body": body, "is_default": 0, "active": 1})
    return RedirectResponse("/templates", status_code=303)


@router.post("/{tid}/edit")
def edit_template(tid: int, name: str = Form(...), subject: str = Form(""),
                  body: str = Form(...), active: str = Form("")):
    db.update("templates", tid, {"name": name, "subject": subject, "body": body,
                                 "active": 1 if active else 0})
    return RedirectResponse("/templates", status_code=303)


@router.post("/{tid}/delete")
def delete_template(tid: int):
    db.delete("templates", tid)
    return RedirectResponse("/templates", status_code=303)
