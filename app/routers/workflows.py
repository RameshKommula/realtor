from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse

from .. import database as db
from ..services import workflow_engine
from ..web import templates

router = APIRouter(prefix="/workflows")

# Palette shown in the builder. type -> label/category used by the JS.
NODE_PALETTE = [
    {"type": "trigger_manual", "label": "Manual trigger", "group": "trigger"},
    {"type": "trigger_schedule", "label": "Schedule trigger", "group": "trigger"},
    {"type": "trigger_new_lead", "label": "New lead", "group": "trigger"},
    {"type": "trigger_open_house_signup", "label": "Open-house signup", "group": "trigger"},
    {"type": "trigger_inbound_message", "label": "Inbound message", "group": "trigger"},
    {"type": "match_send", "label": "Match & send listings", "group": "action"},
    {"type": "send_email", "label": "Send email", "group": "action"},
    {"type": "send_whatsapp", "label": "Send WhatsApp", "group": "action"},
    {"type": "send_voice", "label": "Voice call", "group": "action"},
    {"type": "request_feedback", "label": "Request feedback", "group": "action"},
    {"type": "create_task", "label": "Create task", "group": "action"},
    {"type": "syndicate", "label": "Syndicate listings", "group": "action"},
    {"type": "wait", "label": "Wait", "group": "action"},
]


@router.get("")
def list_workflows(request: Request):
    rows = db.query("SELECT * FROM workflows ORDER BY id DESC")
    return templates.page("workflows.html", request, workflows=rows)


@router.get("/new")
def new_workflow(request: Request):
    return templates.page("workflow_builder.html", request, wf=None, palette=NODE_PALETTE)


@router.get("/{wid}")
def edit_workflow(request: Request, wid: int):
    wf = db.get("workflows", wid)
    if not wf:
        return RedirectResponse("/workflows", status_code=303)
    runs = db.query("SELECT * FROM workflow_runs WHERE workflow_id = ? ORDER BY id DESC LIMIT 10",
                    (wid,))
    return templates.page("workflow_builder.html", request, wf=wf,
                          palette=NODE_PALETTE, runs=runs)


@router.post("/save")
async def save_workflow(request: Request):
    """Accept JSON from the builder (so the Drawflow graph round-trips cleanly)."""
    data = await request.json()
    wid = data.get("id")
    payload = {
        "name": data.get("name", "Untitled workflow"),
        "description": data.get("description", ""),
        "trigger_type": data.get("trigger_type", "manual"),
        "schedule": data.get("schedule", ""),
        "definition": data.get("definition", "{}"),
        "enabled": 1 if data.get("enabled", True) else 0,
    }
    if wid:
        db.update("workflows", int(wid), payload)
    else:
        wid = db.insert("workflows", payload)
    return JSONResponse({"ok": True, "id": wid})


@router.post("/{wid}/run")
def run_now(wid: int):
    workflow_engine.run_workflow(wid)
    return RedirectResponse(f"/workflows/{wid}", status_code=303)


@router.post("/{wid}/toggle")
def toggle(wid: int):
    wf = db.get("workflows", wid)
    if wf:
        db.update("workflows", wid, {"enabled": 0 if wf["enabled"] else 1})
    return RedirectResponse("/workflows", status_code=303)


@router.post("/{wid}/delete")
def delete_workflow(wid: int):
    db.delete("workflows", wid)
    return RedirectResponse("/workflows", status_code=303)
