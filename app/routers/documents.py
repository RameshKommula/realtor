from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from .. import database as db
from ..integrations import providers
from ..services import templates_service as tpl
from ..web import templates

router = APIRouter(prefix="/documents")


@router.get("")
def library(request: Request, doc_type: str = ""):
    where = "WHERE doc_type = ?" if doc_type else ""
    params = (doc_type,) if doc_type else ()
    docs = db.query(f"SELECT * FROM documents {where} ORDER BY id DESC", params)
    props = db.query("SELECT id, title FROM properties ORDER BY id DESC")
    customers = db.query("SELECT id, name FROM customers ORDER BY name")
    return templates.page("documents.html", request, docs=docs, props=props,
                          customers=customers, doc_type=doc_type)


@router.post("/generate")
def generate(doc_type: str = Form("listing_proposal"), property_id: str = Form(""),
             customer_id: str = Form("")):
    prop = db.get("properties", int(property_id)) if property_id else None
    customer = db.get("customers", int(customer_id)) if customer_id else None
    t = tpl.get_template(doc_type, "proposal")
    ctx = tpl.build_context(customer=customer, prop=prop)
    title = tpl.render((t or {}).get("subject") or doc_type, ctx)
    body = tpl.render((t or {}).get("body") or "", ctx)

    res = providers.create_doc(title, body)
    external = res.get("external_url") if res.get("mode") == "real" and res.get("ok") else None
    doc_id = db.insert("documents", {
        "title": title, "doc_type": doc_type, "body": body,
        "property_id": prop["id"] if prop else None,
        "customer_id": customer["id"] if customer else None,
        "seller_id": prop.get("seller_id") if prop else None,
        "external_url": external,
    })
    return RedirectResponse(f"/documents/{doc_id}", status_code=303)


@router.post("")
def create_blank(title: str = Form(...), doc_type: str = Form("note"), body: str = Form("")):
    doc_id = db.insert("documents", {"title": title, "doc_type": doc_type, "body": body})
    return RedirectResponse(f"/documents/{doc_id}", status_code=303)


@router.get("/{did}")
def view(request: Request, did: int):
    doc = db.get("documents", did)
    if not doc:
        return RedirectResponse("/documents", status_code=303)
    return templates.page("document_detail.html", request, doc=doc)


@router.post("/{did}/edit")
def edit(did: int, title: str = Form(...), body: str = Form("")):
    db.update("documents", did, {"title": title, "body": body})
    return RedirectResponse(f"/documents/{did}", status_code=303)


@router.post("/{did}/delete")
def delete(did: int):
    db.delete("documents", did)
    return RedirectResponse("/documents", status_code=303)
