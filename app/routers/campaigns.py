"""Bulk send: pick a property + message template + channel(s), select many
customers, and send to all of them at once."""
from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse

from .. import database as db
from ..services import automation
from ..web import templates

router = APIRouter(prefix="/campaigns")

# Friendly campaign types → template purpose
CAMPAIGN_TYPES = [
    ("new_listing", "New listing announcement"),
    ("property_details", "Property details"),
    ("open_house_invite", "Open house invitation"),
    ("followup", "Follow-up"),
    ("feedback", "Feedback request"),
]


def _page(request: Request, result=None):
    customers = db.query("SELECT * FROM customers WHERE status NOT IN ('closed','lost') ORDER BY name")
    props = db.query("SELECT id, title, address, city, state FROM properties ORDER BY id DESC")
    for p in props:
        p["label"] = ", ".join(filter(None, [p.get("address"), p.get("city"), p.get("state")])) or p["title"]
        p["img_count"] = db.count("property_images", "property_id = ?", (p["id"],))
    tmpls = db.query("SELECT name, kind, purpose FROM templates WHERE active = 1 ORDER BY purpose, kind")
    socials = db.query("SELECT * FROM social_accounts WHERE enabled = 1 ORDER BY platform, name")
    return templates.page("campaigns.html", request, customers=customers,
                          properties=props, campaign_types=CAMPAIGN_TYPES,
                          tmpls=tmpls, socials=socials, result=result)


@router.get("")
def campaigns(request: Request):
    return _page(request)


@router.get("/property-images/{pid}")
def property_images(pid: int):
    rows = db.query(
        "SELECT id, url, caption FROM property_images WHERE property_id = ? ORDER BY sort_order, id",
        (pid,))
    return JSONResponse({"images": rows})


@router.post("/send")
async def send(request: Request):
    form = await request.form()
    purpose = form.get("purpose", "new_listing")
    property_id = form.get("property_id")
    property_id = int(property_id) if property_id and property_id.isdigit() else None
    channels_list = form.getlist("channels")
    customer_ids = [int(c) for c in form.getlist("customer_ids") if c.isdigit()]
    attach_slideshow = form.get("attach_slideshow") == "on"
    image_ids = [int(i) for i in form.getlist("image_ids") if i.isdigit()]
    social_ids = [int(s) for s in form.getlist("social_ids") if s.isdigit()]

    if not channels_list and not social_ids:
        return _page(request, result={"error": "Pick at least one channel or social account."})
    if channels_list and not customer_ids:
        return _page(request, result={"error": "Pick at least one recipient for the chosen channel(s)."})

    base = str(request.base_url)
    summary = automation.blast(customer_ids, purpose, channels_list, property_id,
                               attach_slideshow=attach_slideshow, base_url=base,
                               image_ids=image_ids or None) if channels_list else \
        {"sent": 0, "failed": 0, "skipped": 0, "details": []}

    if social_ids:
        social = automation.broadcast_social(
            social_ids, purpose, property_id, base_url=base,
            attach_slideshow=attach_slideshow, image_ids=image_ids or None)
        summary["social_posted"] = social["posted"]
        summary["social_failed"] = social["failed"]
        summary["details"] += social["details"]
    return _page(request, result=summary)
