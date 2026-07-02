"""Assistant console: the agent can ask anything or assign work in plain
language. The assistant interprets intent and creates tasks / triggers actions."""
from __future__ import annotations

import json

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from .. import database as db
from ..ai import assistant
from ..routers.dashboard import _dashboard_context
from ..web import templates

router = APIRouter(prefix="/assistant")


@router.get("")
def console(request: Request):
    history = db.query("SELECT * FROM assistant_messages ORDER BY id DESC LIMIT 40")
    history.reverse()
    return templates.page("assistant.html", request, history=history)


@router.post("")
def ask(message: str = Form(...)):
    db.insert("assistant_messages", {"role": "user", "content": message})
    result = assistant.interpret_request(message, _dashboard_context())

    actions = []
    if result.get("intent") == "create_task" and result.get("task"):
        t = result["task"]
        task_id = db.insert("tasks", {
            "title": t.get("title", message)[:160],
            "detail": t.get("detail", message),
            "category": t.get("category", "general"),
            "priority": t.get("priority", "normal"),
            "assigned_to": "AI", "created_by": "assistant",
        })
        actions.append({"type": "task_created", "task_id": task_id})

    db.insert("assistant_messages", {
        "role": "assistant", "content": result.get("reply", "Done."),
        "meta": json.dumps({"intent": result.get("intent"), "actions": actions}),
    })
    return RedirectResponse("/assistant", status_code=303)


@router.post("/clear")
def clear():
    for row in db.query("SELECT id FROM assistant_messages"):
        db.delete("assistant_messages", row["id"])
    return RedirectResponse("/assistant", status_code=303)
