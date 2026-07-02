"""Communication & document templates.

Ships a set of *proposed* defaults the agent can edit, disable, or add to.
Templates use {{placeholder}} tokens rendered with a context dict.
"""
from __future__ import annotations

import re

from .. import config, database as db

TEMPLATES_VERSION = "3"  # bump to push refreshed default copy on next startup


def get_base_url() -> str:
    return (db.get_setting("public_base_url", "").rstrip("/")
            or f"http://{config.APP_HOST}:{config.APP_PORT}")

PLACEHOLDER_HELP = [
    "customer_name", "agent_name", "agency_name", "property_title",
    "property_address", "property_price", "property_beds", "property_baths",
    "property_link", "open_house_time", "open_house_address",
]

DEFAULT_TEMPLATES = [
    # ---------------------------------------------------------------- EMAIL
    {
        "name": "Property details (instant, on open-house signup)",
        "kind": "email", "purpose": "property_details",
        "subject": "The photos & details you asked for — {{property_title}} 🏡",
        "body": (
            "Hi {{customer_name}},\n"
            "It was so lovely to meet you today! As promised, here's everything on "
            "{{property_title}} — I have a feeling it might be a great fit for you.\n"
            "📍 {{property_address}}\n"
            "💰 {{property_price}}   🛏 {{property_beds}} beds   🛁 {{property_baths}} baths\n"
            "Take a look at the photos below and let me know what catches your eye. If it "
            "feels right, I'd be happy to arrange a private showing whenever suits you.\n"
            "I'll also send over a couple of similar homes I think you'll love.\n"
            "Warmly,\n{{agent_name}}"
        ),
    },
    {
        "name": "New matching listing",
        "kind": "email", "purpose": "new_listing",
        "subject": "Just listed & I thought of you — {{property_title}}",
        "body": (
            "Hi {{customer_name}},\n"
            "A home just hit the market that lines up beautifully with what you're "
            "looking for, and I didn't want you to miss it.\n"
            "{{property_title}} — {{property_address}}\n"
            "💰 {{property_price}}   🛏 {{property_beds}} beds   🛁 {{property_baths}} baths\n"
            "Homes like this tend to move quickly. Want me to set up a tour this week? "
            "Just reply and I'll find a time that works for you.\n"
            "Talk soon,\n{{agent_name}}"
        ),
    },
    {
        "name": "Open house invitation",
        "kind": "email", "purpose": "open_house_invite",
        "subject": "You're invited 🎉 Open House at {{property_title}}",
        "body": (
            "Hi {{customer_name}},\n"
            "I'm hosting an open house I think you'll really enjoy — come see it in person!\n"
            "🏡 {{property_title}}\n📍 {{open_house_address}}\n🗓 {{open_house_time}}\n"
            "Swing by, take a look around, and let's chat about whether it's the one. "
            "A quick reply to RSVP helps me make sure I save you some time.\n"
            "Can't wait to see you there,\n{{agent_name}}"
        ),
    },
    {
        "name": "Follow-up after showing",
        "kind": "email", "purpose": "followup",
        "subject": "What did you think of {{property_title}}?",
        "body": (
            "Hi {{customer_name}},\n"
            "Thanks so much for taking the time to see {{property_title}} — I'd love to "
            "hear your honest thoughts. What did you like, and what would you change?\n"
            "Whether it's a yes, a no, or a maybe, it helps me zero in on exactly the "
            "right home for you. I've got a couple of similar options ready if you'd "
            "like to compare.\n"
            "Always here for your questions,\n{{agent_name}}"
        ),
    },
    {
        "name": "Feedback request",
        "kind": "email", "purpose": "feedback",
        "subject": "Mind sharing a quick thought? 😊",
        "body": (
            "Hi {{customer_name}},\n"
            "It's been a pleasure helping with your search! Could you share a quick "
            "thought on the homes you've seen so far? Even one line — what you loved or "
            "what was missing — helps me find your perfect fit that much faster.\n"
            "Thank you so much,\n{{agent_name}}"
        ),
    },
    # ------------------------------------------------------------- WHATSAPP
    {
        "name": "WhatsApp — instant property details",
        "kind": "whatsapp", "purpose": "property_details",
        "subject": "",
        "body": (
            "Hi {{customer_name}}! 👋 Here are the details for {{property_title}} "
            "({{property_price}}, {{property_beds}}bd/{{property_baths}}ba): "
            "{{property_link}}. Want a private showing? — {{agent_name}}"
        ),
    },
    {
        "name": "WhatsApp — follow-up",
        "kind": "whatsapp", "purpose": "followup",
        "subject": "",
        "body": (
            "Hi {{customer_name}}, it's {{agent_name}}. Just checking in on your home "
            "search — want me to send a few new matches that came on the market?"
        ),
    },
    # ---------------------------------------------------------------- VOICE
    {
        "name": "Voice — warm follow-up script",
        "kind": "voice", "purpose": "followup",
        "subject": "",
        "body": (
            "Hi {{customer_name}}, this is {{agent_name}} from {{agency_name}}. I'm "
            "calling to follow up on your home search. I found a few properties I "
            "think you'll love and wanted to see if you'd like me to send the details "
            "and set up a time to view them."
        ),
    },
    # ------------------------------------------------------------ DOCUMENTS
    {
        "name": "Listing proposal",
        "kind": "listing_proposal", "purpose": "proposal",
        "subject": "Listing Proposal — {{property_address}}",
        "body": (
            "LISTING PROPOSAL\n"
            "Prepared for: {{customer_name}}\n"
            "Property: {{property_title}}, {{property_address}}\n"
            "Prepared by: {{agent_name}}, {{agency_name}}\n"
            "================================================\n\n"
            "1. PROPERTY OVERVIEW\n"
            "{{property_title}} — {{property_beds}} bed / {{property_baths}} bath.\n\n"
            "2. RECOMMENDED LIST PRICE\n"
            "Suggested list price: {{property_price}} (based on comparable sales).\n\n"
            "3. MARKETING PLAN\n"
            "• Professional photography & 3D tour\n"
            "• MLS, Zillow & realtor.com syndication\n"
            "• Email & social campaign to buyer database\n"
            "• Open house within first 10 days\n\n"
            "4. ESTIMATED TIMELINE\n"
            "List → offer in 21-35 days at recommended price.\n\n"
            "5. NEXT STEPS\n"
            "Sign the listing agreement and we go live within 48 hours.\n\n"
            "Sincerely,\n{{agent_name}}"
        ),
    },
    {
        "name": "Sale proposal / offer summary",
        "kind": "sale_proposal", "purpose": "proposal",
        "subject": "Sale Proposal — {{property_address}}",
        "body": (
            "SALE PROPOSAL\n"
            "Buyer: {{customer_name}}\n"
            "Property: {{property_title}}, {{property_address}}\n"
            "Prepared by: {{agent_name}}, {{agency_name}}\n"
            "================================================\n\n"
            "1. OFFER SUMMARY\n"
            "Proposed price: {{property_price}}\n"
            "Property: {{property_beds}} bd / {{property_baths}} ba\n\n"
            "2. TERMS\n"
            "• Financing: pre-approved\n"
            "• Earnest money: 1-3% of offer\n"
            "• Inspection & appraisal contingencies included\n\n"
            "3. CLOSING\n"
            "Target close: 30-45 days from acceptance.\n\n"
            "4. WHY THIS HOME\n"
            "Matches the buyer's priorities and represents strong value.\n\n"
            "Prepared by {{agent_name}}"
        ),
    },
]


def seed_defaults() -> None:
    if db.count("templates") == 0:
        for t in DEFAULT_TEMPLATES:
            db.insert("templates", {**t, "is_default": 1, "active": 1})
        db.set_setting("templates_version", TEMPLATES_VERSION)
        return
    # Refresh default (system) templates when the version bumps; user-made
    # templates (is_default=0) are never touched.
    if db.get_setting("templates_version", "1") != TEMPLATES_VERSION:
        for t in DEFAULT_TEMPLATES:
            existing = db.query_one(
                "SELECT id FROM templates WHERE kind=? AND purpose=? AND is_default=1",
                (t["kind"], t["purpose"]))
            if existing:
                db.update("templates", existing["id"],
                          {"name": t["name"], "subject": t["subject"], "body": t["body"]})
            else:
                db.insert("templates", {**t, "is_default": 1, "active": 1})
        db.set_setting("templates_version", TEMPLATES_VERSION)


_TOKEN = re.compile(r"\{\{\s*(\w+)\s*\}\}")


def render(text: str, ctx: dict) -> str:
    if not text:
        return ""
    return _TOKEN.sub(lambda m: str(ctx.get(m.group(1), m.group(0))), text)


def get_template(kind: str, purpose: str) -> dict | None:
    return db.query_one(
        "SELECT * FROM templates WHERE kind = ? AND purpose = ? AND active = 1 "
        "ORDER BY is_default ASC LIMIT 1",
        (kind, purpose),
    )


def build_context(*, customer=None, prop=None, open_house=None) -> dict:
    agency = db.get_setting("agency_name", "Your Agency")
    agent = db.get_setting("agent_name", "Your Agent")
    ctx = {"agent_name": agent, "agency_name": agency}
    if customer:
        ctx["customer_name"] = customer.get("name", "there")
    if prop:
        base = get_base_url()
        first_img = db.query_one(
            "SELECT url FROM property_images WHERE property_id = ? ORDER BY sort_order, id LIMIT 1",
            (prop.get("id"),))
        img_url = first_img["url"] if first_img else None
        if img_url and img_url.startswith("/"):
            img_url = base + img_url
        ctx.update(
            property_title=prop.get("title", ""),
            property_address=", ".join(
                filter(None, [prop.get("address"), prop.get("city"), prop.get("state")])
            ),
            property_price=f"${prop.get('price'):,}" if prop.get("price") else "—",
            property_beds=prop.get("bedrooms", "—"),
            property_baths=prop.get("bathrooms", "—"),
            property_link=f"{base}/properties/{prop.get('id')}",
            property_image=img_url or "",
            slideshow_link=f"{base}/slideshow/{prop.get('id')}",
        )
    if open_house:
        ctx.update(
            open_house_time=open_house.get("scheduled_for", ""),
            open_house_address=open_house.get("title", ""),
        )
    return ctx
