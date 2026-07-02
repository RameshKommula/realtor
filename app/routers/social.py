"""Social media accounts the realtor connects (Facebook page, Instagram,
WhatsApp group/channel, etc.) for broadcasting listings/open houses."""
from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse

from .. import database as db, security
from ..integrations import providers
from ..web import templates

router = APIRouter(prefix="/social")

PLATFORMS = [
    ("facebook", "Facebook page"),
    ("instagram", "Instagram account"),
    ("whatsapp_group", "WhatsApp group / channel"),
    ("twitter", "X / Twitter"),
    ("linkedin", "LinkedIn"),
]


@router.get("")
def list_social(request: Request):
    # Social management now lives on the Configuration page.
    return RedirectResponse("/config#social", status_code=303)


@router.post("")
def create_social(platform: str = Form(...), name: str = Form(...),
                  target: str = Form(""), access_token: str = Form(""),
                  mode: str = Form("mock")):
    db.insert("social_accounts", {
        "platform": platform, "name": name, "target": target.strip(),
        "access_token": security.encrypt(access_token.strip()) if access_token.strip() else "",
        "mode": mode if mode in ("mock", "real") else "mock", "enabled": 1,
    })
    return RedirectResponse("/config#social", status_code=303)


@router.post("/{sid}/edit")
def edit_social(sid: int, platform: str = Form(...), name: str = Form(...),
                target: str = Form(""), access_token: str = Form(""),
                mode: str = Form("mock"), enabled: str = Form("")):
    data = {"platform": platform, "name": name, "target": target.strip(),
            "mode": mode if mode in ("mock", "real") else "mock",
            "enabled": 1 if enabled else 0}
    if access_token.strip():
        data["access_token"] = security.encrypt(access_token.strip())
    db.update("social_accounts", sid, data)
    return RedirectResponse("/config#social", status_code=303)


@router.post("/{sid}/test")
def test_social(sid: int):
    acc = db.get("social_accounts", sid)
    if not acc:
        return JSONResponse({"ok": False, "message": "Account not found."})
    res = providers.post_social(acc, "✅ EstateAI test post — your connection works!")
    db.update("social_accounts", sid, {"last_posted_at": db.now_iso(),
                                       "last_status": "ok" if res.get("ok") else "failed"})
    return JSONResponse({"ok": res.get("ok"),
                         "message": res.get("error") or f"Posted ({res.get('mode')} mode)."})


@router.post("/{sid}/delete")
def delete_social(sid: int):
    db.delete("social_accounts", sid)
    return RedirectResponse("/config#social", status_code=303)
