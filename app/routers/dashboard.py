from __future__ import annotations

from fastapi import APIRouter, Request

from .. import database as db
from ..ai import assistant
from ..web import templates

router = APIRouter()


def _dashboard_context() -> dict:
    return {
        "new_leads": db.count("customers", "status = 'new'"),
        "pending_followups": db.count(
            "customers",
            "status IN ('new','contacted','nurturing','touring') AND "
            "(last_contacted_at IS NULL OR last_contacted_at < datetime('now','-2 day'))",
        ),
        "active_listings": db.count("properties", "status = 'active'"),
        "open_houses_today": db.count("open_houses", "date(scheduled_for) = date('now')"),
    }


@router.get("/")
def dashboard(request: Request):
    ctx = _dashboard_context()
    plan = assistant.day_plan(ctx)
    kpis = {
        "active_listings": db.count("properties", "status = 'active'"),
        "pending": db.count("properties", "status = 'pending'"),
        "customers": db.count("customers"),
        "new_leads": ctx["new_leads"],
        "open_tasks": db.count("tasks", "status != 'done'"),
        "interactions": db.count("interactions"),
    }
    tasks_today = db.query(
        "SELECT * FROM tasks WHERE status != 'done' ORDER BY "
        "CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, id DESC LIMIT 8"
    )
    recent = db.query(
        "SELECT i.*, c.name AS customer_name FROM interactions i "
        "LEFT JOIN customers c ON c.id = i.customer_id ORDER BY i.id DESC LIMIT 8"
    )
    hot = db.query(
        "SELECT * FROM customers WHERE status IN ('new','touring','offer') ORDER BY id DESC LIMIT 5"
    )
    # Business communications summary (emails + WhatsApp/SMS), excluding ignored spam
    comms = db.query(
        "SELECT i.*, c.name AS customer_name FROM interactions i "
        "LEFT JOIN customers c ON c.id = i.customer_id "
        "WHERE i.channel IN ('email','whatsapp','sms') AND i.status != 'ignored' "
        "ORDER BY i.id DESC LIMIT 8"
    )
    comms_stats = {
        "email_today": db.count("interactions", "channel='email' AND status!='ignored' AND date(created_at)=date('now')"),
        "whatsapp_today": db.count("interactions", "channel IN ('whatsapp','sms') AND status!='ignored' AND date(created_at)=date('now')"),
        "inbound_today": db.count("interactions", "direction='inbound' AND status!='ignored' AND date(created_at)=date('now')"),
        "autoreplies_today": db.count("interactions", "subject='Auto-reply' AND date(created_at)=date('now')"),
    }
    return templates.page(
        "dashboard.html", request, plan=plan, kpis=kpis,
        tasks_today=tasks_today, recent=recent, hot=hot, ai_context=ctx,
        comms=comms, comms_stats=comms_stats,
    )
