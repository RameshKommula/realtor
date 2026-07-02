from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from .. import database as db
from ..web import templates

router = APIRouter(prefix="/tasks")

CATEGORIES = ["listing", "outreach", "followup", "openhouse", "document", "admin", "general"]


@router.get("")
def board(request: Request):
    cols = {
        "todo": db.query("SELECT * FROM tasks WHERE status='todo' ORDER BY "
                         "CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, id DESC"),
        "in_progress": db.query("SELECT * FROM tasks WHERE status='in_progress' ORDER BY id DESC"),
        "done": db.query("SELECT * FROM tasks WHERE status='done' ORDER BY id DESC LIMIT 30"),
    }
    customers = db.query("SELECT id, name FROM customers ORDER BY name")
    return templates.page("tasks.html", request, cols=cols, categories=CATEGORIES,
                          customers=customers)


@router.post("")
def create_task(title: str = Form(...), detail: str = Form(""),
                category: str = Form("general"), priority: str = Form("normal"),
                assigned_to: str = Form("AI"), due_date: str = Form(""),
                related_customer_id: str = Form("")):
    db.insert("tasks", {
        "title": title, "detail": detail, "category": category, "priority": priority,
        "assigned_to": assigned_to, "due_date": due_date or None,
        "related_customer_id": int(related_customer_id) if related_customer_id else None,
        "created_by": "agent",
    })
    return RedirectResponse("/tasks", status_code=303)


@router.post("/{tid}/status")
def set_status(tid: int, status: str = Form(...)):
    db.update("tasks", tid, {"status": status})
    return RedirectResponse("/tasks", status_code=303)


@router.post("/{tid}/delete")
def delete_task(tid: int):
    db.delete("tasks", tid)
    return RedirectResponse("/tasks", status_code=303)
