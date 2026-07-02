"""Public, unauthenticated open-house sign-in form + capture.

This is the page you'd display on a tablet at an open house (or share as a
link / QR code). On submit, the AI agent instantly captures the contact and
sends property details + matches (respecting their opt-ins)."""
from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse

from .. import database as db
from ..services import automation
from ..web import templates

router = APIRouter()


@router.get("/slideshow/{pid}", response_class=HTMLResponse)
def slideshow(request: Request, pid: int):
    prop = db.get("properties", pid)
    if not prop:
        return HTMLResponse(templates.render("404.html", request, {}), status_code=404)
    images = db.query(
        "SELECT * FROM property_images WHERE property_id = ? ORDER BY sort_order, id", (pid,))
    return HTMLResponse(templates.render(
        "public_slideshow.html", request, {"prop": prop, "images": images}))


@router.get("/oh/{token}", response_class=HTMLResponse)
def public_signin(request: Request, token: str):
    oh = db.query_one("SELECT * FROM open_houses WHERE public_token = ?", (token,))
    if not oh:
        return HTMLResponse(templates.render("404.html", request, {}), status_code=404)
    prop = db.get("properties", oh["property_id"]) if oh.get("property_id") else None
    return HTMLResponse(templates.render(
        "public_signin.html", request, {"oh": oh, "prop": prop, "token": token}))


@router.post("/oh/{token}", response_class=HTMLResponse)
def public_submit(
    request: Request, token: str,
    name: str = Form(...), email: str = Form(""), phone: str = Form(""),
    interests: str = Form(""), opt_in_email: str = Form("on"),
    opt_in_whatsapp: str = Form(""),
):
    oh = db.query_one("SELECT * FROM open_houses WHERE public_token = ?", (token,))
    if not oh:
        return HTMLResponse(templates.render("404.html", request, {}), status_code=404)
    signup_id = db.insert("openhouse_signups", {
        "open_house_id": oh["id"], "name": name, "email": email, "phone": phone,
        "interests": interests,
        "opt_in_email": 1 if opt_in_email else 0,
        "opt_in_whatsapp": 1 if opt_in_whatsapp else 0,
    })
    # Instant capture + auto-send by the AI agent.
    result = automation.process_signup(signup_id)
    prop = db.get("properties", oh["property_id"]) if oh.get("property_id") else None
    return HTMLResponse(templates.render(
        "public_thanks.html", request,
        {"oh": oh, "prop": prop, "name": name, "result": result}))
