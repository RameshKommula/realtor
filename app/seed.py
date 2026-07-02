"""Seed demo data so the MVP is explorable immediately. Idempotent."""
from __future__ import annotations

import json

from . import database as db
from .integrations import channels
from .services import templates_service


def seed() -> None:
    db.init_db()
    channels.ensure_defaults()
    templates_service.seed_defaults()

    # agency identity defaults
    if not db.get_setting("agent_name"):
        db.set_setting("agent_name", "Alex Rivera")
    if not db.get_setting("agency_name"):
        db.set_setting("agency_name", "Skyline Realty")

    if db.count("properties") == 0:
        _seed_properties_and_sellers()
    if db.count("customers") == 0:
        _seed_customers()
    if db.count("tasks") == 0:
        _seed_tasks()
    if db.count("open_houses") == 0:
        _seed_open_house()
    if db.count("workflows") == 0:
        _seed_workflow()


def _seed_properties_and_sellers() -> None:
    s1 = db.insert("sellers", {"name": "Margaret Lee", "email": "margaret@example.com",
                               "phone": "+15550111", "status": "signed",
                               "notes": "Relocating; motivated."})
    s2 = db.insert("sellers", {"name": "David Okafor", "email": "david@example.com",
                               "phone": "+15550112", "status": "active"})
    props = [
        {"title": "Sunlit 3BR Craftsman", "address": "12 Oak Street", "city": "Austin",
         "state": "TX", "zip": "78704", "price": 685000, "bedrooms": 3, "bathrooms": 2,
         "sqft": 1850, "property_type": "house", "status": "active", "seller_id": s1,
         "description": "Renovated craftsman with chef's kitchen, big backyard, near downtown."},
        {"title": "Modern Downtown Condo", "address": "500 Congress Ave #1204", "city": "Austin",
         "state": "TX", "zip": "78701", "price": 459000, "bedrooms": 2, "bathrooms": 2,
         "sqft": 1100, "property_type": "condo", "status": "active", "seller_id": s2,
         "description": "High-rise condo, skyline views, pool, walkable to everything."},
        {"title": "Family Home with Pool", "address": "88 Maple Court", "city": "Round Rock",
         "state": "TX", "zip": "78664", "price": 540000, "bedrooms": 4, "bathrooms": 3,
         "sqft": 2400, "property_type": "house", "status": "active", "seller_id": s1,
         "description": "Spacious 4BR in great school district, pool, 3-car garage."},
        {"title": "Cozy Starter Townhouse", "address": "9 Birch Lane", "city": "Austin",
         "state": "TX", "zip": "78745", "price": 339000, "bedrooms": 2, "bathrooms": 1.5,
         "sqft": 980, "property_type": "townhouse", "status": "pending", "seller_id": s2,
         "description": "Affordable townhome, updated, low HOA, perfect first home."},
    ]
    for p in props:
        db.insert("properties", p)


def _seed_customers() -> None:
    customers = [
        {"name": "Priya Sharma", "email": "priya@example.com", "phone": "+15550201",
         "min_price": 400000, "max_price": 500000, "min_bedrooms": 2,
         "preferred_city": "Austin", "preferred_type": "condo",
         "interests": "downtown, walkable, skyline views", "source": "portal",
         "status": "new", "opt_in_email": 1, "opt_in_whatsapp": 1},
        {"name": "Tom & Rita Bennett", "email": "bennett@example.com", "phone": "+15550202",
         "min_price": 450000, "max_price": 600000, "min_bedrooms": 4,
         "preferred_city": "Round Rock", "preferred_type": "house",
         "interests": "good schools, pool, big yard", "source": "referral",
         "status": "touring", "opt_in_email": 1},
        {"name": "Jordan Kim", "email": "jordan@example.com", "phone": "+15550203",
         "min_price": 300000, "max_price": 360000, "min_bedrooms": 2,
         "preferred_city": "Austin", "preferred_type": "townhouse",
         "interests": "first home, low maintenance, budget", "source": "open_house",
         "status": "nurturing", "opt_in_email": 1, "opt_in_whatsapp": 1},
    ]
    for c in customers:
        db.insert("customers", c)


def _seed_tasks() -> None:
    tasks = [
        {"title": "Call back Priya about downtown condos", "category": "followup",
         "priority": "high", "assigned_to": "AI", "status": "todo", "created_by": "agent"},
        {"title": "Prepare listing proposal for 88 Maple Court", "category": "document",
         "priority": "normal", "assigned_to": "agent", "status": "todo", "created_by": "agent"},
        {"title": "Confirm photographer for Oak Street", "category": "listing",
         "priority": "normal", "assigned_to": "agent", "status": "in_progress"},
    ]
    for t in tasks:
        db.insert("tasks", t)


def _seed_open_house() -> None:
    import uuid
    prop = db.query_one("SELECT id FROM properties WHERE status='active' LIMIT 1")
    if not prop:
        return
    db.insert("open_houses", {
        "property_id": prop["id"],
        "title": "Open House — Sunlit 3BR Craftsman",
        "scheduled_for": "2026-06-28 13:00",
        "public_token": uuid.uuid4().hex[:12],
        "status": "scheduled",
    })


def _seed_workflow() -> None:
    """A starter scheduled workflow: nurture new leads with matches + follow-up."""
    definition = {
        "drawflow": {"Home": {"data": {
            "1": {"id": 1, "name": "trigger_new_lead", "data": {"audience": "new_lead"},
                  "class": "trigger", "inputs": {}, "pos_x": 40, "pos_y": 80,
                  "outputs": {"output_1": {"connections": [{"node": "2", "output": "input_1"}]}}},
            "2": {"id": 2, "name": "match_send", "data": {}, "class": "action",
                  "pos_x": 340, "pos_y": 80,
                  "inputs": {"input_1": {"connections": [{"node": "1", "input": "output_1"}]}},
                  "outputs": {"output_1": {"connections": [{"node": "3", "output": "input_1"}]}}},
            "3": {"id": 3, "name": "send_email", "data": {"purpose": "followup"}, "class": "action",
                  "pos_x": 640, "pos_y": 80,
                  "inputs": {"input_1": {"connections": [{"node": "2", "input": "output_1"}]}},
                  "outputs": {"output_1": {"connections": []}}},
        }}}
    }
    db.insert("workflows", {
        "name": "Nurture new leads",
        "description": "When a new lead appears, send matching listings then a follow-up email.",
        "trigger_type": "schedule", "schedule": "every 30m",
        "definition": json.dumps(definition), "enabled": 1,
    })


if __name__ == "__main__":
    seed()
    print("Seeded demo data at", db.config.DATABASE_PATH if hasattr(db, "config") else "")
