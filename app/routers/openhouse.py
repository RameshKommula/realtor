from __future__ import annotations

import uuid

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from .. import database as db
from ..services import automation
from ..web import templates

router = APIRouter(prefix="/openhouse")


@router.get("")
def list_open_houses(request: Request):
    rows = db.query(
        "SELECT oh.*, p.title AS property_title, p.address AS property_address, "
        "(SELECT COUNT(*) FROM openhouse_signups s WHERE s.open_house_id = oh.id) AS signups "
        "FROM open_houses oh LEFT JOIN properties p ON p.id = oh.property_id ORDER BY oh.id DESC"
    )
    props = db.query("SELECT id, title FROM properties ORDER BY id DESC")
    base = str(request.base_url).rstrip("/")
    return templates.page("openhouse.html", request, open_houses=rows,
                          properties=props, base_url=base)


@router.post("")
def create_open_house(property_id: str = Form(""), title: str = Form(""),
                      scheduled_for: str = Form("")):
    pid = int(property_id) if property_id.strip().isdigit() else None
    prop = db.get("properties", pid) if pid else None
    # Title is optional — derive a sensible one from the property when blank.
    title = title.strip()
    if not title:
        title = f"Open House — {prop['title']}" if prop else "Open House"
    oid = db.insert("open_houses", {
        "property_id": pid,
        "title": title,
        "scheduled_for": scheduled_for.strip(),
        "public_token": uuid.uuid4().hex[:12], "status": "scheduled",
    })
    # Propagate the schedule to all enabled listing portals.
    automation.syndicate_open_house(oid)
    return RedirectResponse(f"/openhouse/{oid}", status_code=303)


@router.post("/{oid}/edit")
def edit_open_house(oid: int, title: str = Form(""), scheduled_for: str = Form("")):
    """Editing date/time on our portal re-pushes to all connected portals."""
    db.update("open_houses", oid, {"title": title.strip(),
                                   "scheduled_for": scheduled_for.strip()})
    automation.syndicate_open_house(oid)
    return RedirectResponse(f"/openhouse/{oid}", status_code=303)


@router.post("/{oid}/resync")
def resync_open_house(oid: int):
    automation.syndicate_open_house(oid)
    return RedirectResponse(f"/openhouse/{oid}", status_code=303)


@router.get("/{oid}")
def open_house_detail(request: Request, oid: int):
    oh = db.get("open_houses", oid)
    if not oh:
        return RedirectResponse("/openhouse", status_code=303)
    prop = db.get("properties", oh["property_id"]) if oh.get("property_id") else None
    signups = db.query(
        "SELECT * FROM openhouse_signups WHERE open_house_id = ? ORDER BY id DESC", (oid,))
    base = str(request.base_url).rstrip("/")
    return templates.page("openhouse_detail.html", request, oh=oh, prop=prop,
                          signups=signups, base_url=base)
