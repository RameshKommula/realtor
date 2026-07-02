"""Interprets a drag-and-drop workflow (Drawflow JSON) and executes it.

A workflow = one trigger node wired to a chain of action nodes. Each node has
a `name` (its type) and a `data` config dict. Execution resolves a working set
of customers from the trigger, then runs each downstream action over that set.
"""
from __future__ import annotations

import json

from .. import database as db
from . import automation


# ----------------------------------------------------- definition parsing
def _nodes(definition: dict) -> dict:
    try:
        return definition["drawflow"]["Home"]["data"]
    except (KeyError, TypeError):
        return {}


def _successors(node: dict) -> list[str]:
    out = []
    for output in (node.get("outputs") or {}).values():
        for conn in output.get("connections", []):
            out.append(str(conn.get("node")))
    return out


def _order(nodes: dict) -> list[dict]:
    """Return nodes in execution order starting from trigger/no-input nodes."""
    if not nodes:
        return []
    # find starting nodes: those that are no one's successor
    referenced = set()
    for n in nodes.values():
        referenced.update(_successors(n))
    starts = [nid for nid in nodes if nid not in referenced] or list(nodes.keys())
    ordered, seen = [], set()
    queue = list(starts)
    while queue:
        nid = str(queue.pop(0))
        if nid in seen or nid not in nodes:
            continue
        seen.add(nid)
        ordered.append(nodes[nid])
        queue.extend(_successors(nodes[nid]))
    return ordered


# ----------------------------------------------------------- working set
def _audience(kind: str, payload: dict) -> list[dict]:
    if payload and payload.get("customer_id"):
        c = db.get("customers", payload["customer_id"])
        return [c] if c else []
    if kind == "new_lead":
        return db.query("SELECT * FROM customers WHERE status = 'new'")
    if kind == "nurturing":
        return db.query("SELECT * FROM customers WHERE status = 'nurturing'")
    return db.query("SELECT * FROM customers WHERE status NOT IN ('closed','lost')")


# ------------------------------------------------------------- execution
def run_workflow(workflow_id: int, payload: dict | None = None) -> dict:
    wf = db.get("workflows", workflow_id)
    if not wf:
        return {"ok": False, "log": "workflow not found"}
    try:
        definition = json.loads(wf.get("definition") or "{}")
    except json.JSONDecodeError:
        definition = {}
    nodes = _nodes(definition)
    ordered = _order(nodes)
    log: list[str] = []
    working_set: list[dict] = _audience("all", payload or {})

    for node in ordered:
        ntype = (node.get("name") or "").strip()
        cfg = node.get("data") or {}
        if ntype.startswith("trigger"):
            kind = cfg.get("audience") or ntype.replace("trigger_", "")
            working_set = _audience(kind, payload or {})
            log.append(f"trigger '{ntype}' → {len(working_set)} customer(s)")
            continue
        log.append(_run_action(ntype, cfg, working_set))

    status = "success"
    db.update("workflows", workflow_id, {
        "last_run_at": db.now_iso(), "last_run_status": status})
    db.insert("workflow_runs", {
        "workflow_id": workflow_id, "status": status, "log": "\n".join(log)})
    return {"ok": True, "log": "\n".join(log)}


def _run_action(ntype: str, cfg: dict, customers: list[dict]) -> str:
    purpose = cfg.get("purpose", "followup")
    if ntype in ("send_email", "send_whatsapp", "send_voice"):
        ch = ntype.replace("send_", "")
        n = 0
        for c in customers:
            if automation.send_templated(c, purpose, wanted=[ch]):
                n += 1
        return f"{ntype} ({purpose}) → sent to {n}"
    if ntype == "match_send":
        n = sum(1 for c in customers if automation.recommend_and_send(c))
        return f"match_send → recommended listings to {n}"
    if ntype == "request_feedback":
        for c in customers:
            automation.request_feedback(c["id"])
        return f"request_feedback → {len(customers)} customer(s)"
    if ntype == "create_task":
        db.insert("tasks", {
            "title": cfg.get("title", "Workflow task"),
            "detail": cfg.get("detail", ""),
            "category": cfg.get("category", "general"),
            "priority": cfg.get("priority", "normal"),
            "created_by": "automation",
        })
        return "create_task → 1 task created"
    if ntype == "syndicate":
        props = db.query("SELECT id FROM properties WHERE status IN ('draft','active')")
        for p in props:
            automation.syndicate(p["id"])
        return f"syndicate → {len(props)} listing(s) pushed"
    if ntype == "wait":
        return f"wait → {cfg.get('hours','0')}h (noted)"
    return f"{ntype} → (no-op)"


# ------------------------------------------------------------- scheduling
def parse_schedule(schedule: str) -> dict:
    """Parse 'every 15m' / 'every 2h' / 'daily 09:00' into a spec."""
    s = (schedule or "").strip().lower()
    if s.startswith("every"):
        parts = s.split()
        if len(parts) >= 2:
            num = "".join(ch for ch in parts[1] if ch.isdigit()) or "60"
            unit = "m" if parts[1].endswith("m") else "h"
            mins = int(num) * (60 if unit == "h" else 1)
            return {"kind": "interval", "minutes": max(1, mins)}
    if s.startswith("daily"):
        parts = s.split()
        hhmm = parts[1] if len(parts) > 1 else "09:00"
        return {"kind": "daily", "at": hhmm}
    return {"kind": "none"}


def due_workflows(now) -> list[dict]:
    """Return scheduled, enabled workflows that should run at `now` (datetime)."""
    rows = db.query("SELECT * FROM workflows WHERE enabled = 1 AND trigger_type = 'schedule'")
    due = []
    for wf in rows:
        spec = parse_schedule(wf.get("schedule") or "")
        last = wf.get("last_run_at")
        if spec["kind"] == "interval":
            if not last:
                due.append(wf)
            else:
                from datetime import datetime
                try:
                    last_dt = datetime.fromisoformat(last)
                    if (now - last_dt).total_seconds() >= spec["minutes"] * 60:
                        due.append(wf)
                except ValueError:
                    due.append(wf)
        elif spec["kind"] == "daily":
            hh, _, mm = spec["at"].partition(":")
            if now.strftime("%H:%M") == f"{int(hh):02d}:{int(mm or 0):02d}":
                if not last or last[:10] != now.date().isoformat():
                    due.append(wf)
    return due
