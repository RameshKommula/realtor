from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from .. import database as db
from ..services import automation
from ..web import templates

router = APIRouter(prefix="/automation")


@router.get("")
def automation_center(request: Request):
    monitor = automation.monitor_listings()
    return templates.page("automation.html", request, monitor=monitor)


@router.post("/followups")
def run_followups():
    automation.run_followups()
    return RedirectResponse("/automation", status_code=303)


@router.post("/syndicate-all")
def syndicate_all():
    for p in db.query("SELECT id FROM properties WHERE status IN ('draft','active')"):
        automation.syndicate(p["id"])
    return RedirectResponse("/automation", status_code=303)
