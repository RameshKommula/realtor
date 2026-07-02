from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse

from .. import config, database as db
from ..integrations import providers
from ..services import automation
from ..web import templates

router = APIRouter(prefix="/properties")

_UPLOADS = config.BASE_DIR / "data" / "uploads"
_ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp"}


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _thumb(prop_id):
    row = db.query_one(
        "SELECT url FROM property_images WHERE property_id = ? ORDER BY sort_order, id LIMIT 1",
        (prop_id,))
    return row["url"] if row else None


@router.get("")
def list_properties(request: Request):
    props = db.query("SELECT * FROM properties ORDER BY id DESC")
    sellers = db.query("SELECT id, name FROM sellers ORDER BY name")
    latest = db.query("SELECT * FROM properties WHERE status IN ('active','pending') "
                      "ORDER BY id DESC LIMIT 6")
    sold = db.query("SELECT * FROM properties WHERE status = 'sold' "
                    "ORDER BY updated_at DESC LIMIT 6")
    for p in latest + sold:
        p["thumb"] = _thumb(p["id"])
    return templates.page("properties.html", request, properties=props, sellers=sellers,
                          latest=latest, sold=sold)


@router.post("")
def create_property(
    title: str = Form(...), address: str = Form(""), city: str = Form(""),
    state: str = Form(""), zip: str = Form(""), price: str = Form(""),
    bedrooms: str = Form(""), bathrooms: str = Form(""), sqft: str = Form(""),
    property_type: str = Form("house"), status: str = Form("draft"),
    seller_id: str = Form(""), description: str = Form(""),
):
    db.insert("properties", {
        "title": title, "address": address, "city": city, "state": state, "zip": zip,
        "price": _int(price), "bedrooms": _int(bedrooms), "bathrooms": _float(bathrooms),
        "sqft": _int(sqft), "property_type": property_type, "status": status,
        "seller_id": _int(seller_id), "description": description,
    })
    return RedirectResponse("/properties", status_code=303)


@router.get("/{pid}")
def property_detail(request: Request, pid: int):
    prop = db.get("properties", pid)
    if not prop:
        return RedirectResponse("/properties", status_code=303)
    seller = db.get("sellers", prop["seller_id"]) if prop.get("seller_id") else None
    monitor = automation.monitor_listings()
    stats = next((m for m in monitor if m["property"]["id"] == pid), None)
    interactions = db.query(
        "SELECT * FROM interactions WHERE property_id = ? ORDER BY id DESC LIMIT 10", (pid,))
    docs = db.query("SELECT * FROM documents WHERE property_id = ? ORDER BY id DESC", (pid,))
    images = db.query(
        "SELECT * FROM property_images WHERE property_id = ? ORDER BY sort_order, id", (pid,))
    return templates.page("property_detail.html", request, prop=prop, seller=seller,
                          stats=stats, interactions=interactions, docs=docs, images=images)


@router.post("/{pid}/images")
async def add_image(pid: int, file: UploadFile = File(None), url: str = Form(""),
                    caption: str = Form("")):
    stored_url = ""
    if file and file.filename:
        ext = Path(file.filename).suffix.lower()
        if ext in _ALLOWED_EXT:
            _UPLOADS.mkdir(parents=True, exist_ok=True)
            name = f"{uuid.uuid4().hex}{ext}"
            (_UPLOADS / name).write_bytes(await file.read())
            stored_url = f"/uploads/{name}"
    elif url.strip():
        stored_url = url.strip()
    if stored_url:
        db.insert("property_images", {"property_id": pid, "url": stored_url,
                                      "caption": caption.strip(), "sort_order": 0})
    return RedirectResponse(f"/properties/{pid}", status_code=303)


@router.post("/{pid}/pull-photos")
def pull_photos(pid: int):
    prop = db.get("properties", pid)
    if prop:
        address = ", ".join(filter(None, [prop.get("address"), prop.get("city"),
                                           prop.get("state"), prop.get("zip")]))
        for i, img in enumerate(providers.fetch_listing_photos(address)):
            db.insert("property_images", {"property_id": pid, "url": img["url"],
                                          "caption": img.get("caption", ""), "sort_order": i})
    return RedirectResponse(f"/properties/{pid}", status_code=303)


@router.post("/images/{img_id}/delete")
def delete_image(img_id: int):
    img = db.get("property_images", img_id)
    pid = img["property_id"] if img else None
    if img and (img.get("url") or "").startswith("/uploads/"):
        f = _UPLOADS / Path(img["url"]).name
        if f.exists():
            f.unlink()
    db.delete("property_images", img_id)
    return RedirectResponse(f"/properties/{pid}" if pid else "/properties", status_code=303)


@router.post("/{pid}/edit")
def edit_property(
    pid: int, title: str = Form(...), address: str = Form(""), city: str = Form(""),
    state: str = Form(""), zip: str = Form(""), price: str = Form(""),
    bedrooms: str = Form(""), bathrooms: str = Form(""), sqft: str = Form(""),
    property_type: str = Form("house"), status: str = Form("draft"),
    seller_id: str = Form(""), description: str = Form(""),
):
    db.update("properties", pid, {
        "title": title, "address": address, "city": city, "state": state, "zip": zip,
        "price": _int(price), "bedrooms": _int(bedrooms), "bathrooms": _float(bathrooms),
        "sqft": _int(sqft), "property_type": property_type, "status": status,
        "seller_id": _int(seller_id), "description": description,
    })
    return RedirectResponse(f"/properties/{pid}", status_code=303)


@router.post("/{pid}/syndicate")
def syndicate(pid: int):
    automation.syndicate(pid)
    return RedirectResponse(f"/properties/{pid}", status_code=303)


@router.post("/{pid}/delete")
def delete_property(pid: int):
    db.delete("properties", pid)
    return RedirectResponse("/properties", status_code=303)
