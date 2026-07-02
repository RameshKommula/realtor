"""AI helpers. Uses Claude when ANTHROPIC_API_KEY is set; otherwise falls back
to deterministic templates so the app is fully functional offline."""
from __future__ import annotations

import json
import re

from .. import config


# ----------------------------------------------------------------- Claude call
def _complete(system: str, user: str, max_tokens: int = 1024) -> str | None:
    if not config.ai_enabled():
        return None
    try:
        import httpx

        resp = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": config.secret("ANTHROPIC_API_KEY"),
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": config.secret("ANTHROPIC_MODEL") or config.ANTHROPIC_MODEL,
                "max_tokens": max_tokens,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        return "".join(b.get("text", "") for b in data.get("content", []))
    except Exception:  # noqa: BLE001 — any failure falls back to templates
        return None


def available() -> bool:
    return config.ai_enabled()


# ----------------------------------------------- inbound relevance + auto-reply
_RE_KEYWORDS = [
    "house", "home", "property", "listing", "apartment", "condo", "rent",
    "buy", "sell", "price", "offer", "tour", "showing", "open house", "mortgage",
    "bedroom", "bath", "sqft", "square feet", "realtor", "agent", "viewing",
    "schedule", "available", "address", "neighborhood", "closing", "escrow",
]


def is_real_estate_related(text: str) -> tuple[bool, str]:
    """Decide whether an inbound message is real-estate business.

    Returns (relevant, reason). Used to gate auto-replies: only respond when
    the message concerns the agent's real-estate work; otherwise ignore.
    """
    out = _complete(
        "You triage inbound messages for a real estate agent. Answer ONLY with "
        "JSON {\"relevant\": true|false, \"reason\": short}. relevant=true only if "
        "the message concerns buying/selling/renting property, a listing, showing, "
        "offer, pricing, scheduling a viewing, or other real-estate business. "
        "Spam, newsletters, personal chit-chat, and unrelated solicitations are false.",
        f"Inbound message:\n{text}",
        max_tokens=120,
    )
    if out:
        try:
            data = json.loads(out[out.index("{"): out.rindex("}") + 1])
            return bool(data.get("relevant")), data.get("reason", "")
        except Exception:  # noqa: BLE001
            pass
    # --- Fallback heuristic (used when AI is unavailable) ---
    low = text.lower()
    # Promotional / transactional / automated signals → not a client inquiry.
    negatives = [
        "unsubscribe", "newsletter", "invoice", "receipt", "no-reply", "noreply",
        "mailer-daemon", "verify your", "reset your password", "% off", "sale ends",
        "order #", "order confirmation", "shipping", "promotion", "promo code",
        "view in browser", "manage preferences", "terms apply", "limited time",
    ]
    if any(n in low for n in negatives):
        return False, "looks promotional/transactional"
    # Needs a real-estate keyword AND an inquiry/intent signal to count.
    hits = [k for k in _RE_KEYWORDS if k in low]
    intent = any(w in low for w in [
        "?", "interested", "available", "schedule", "tour", "see", "visit",
        "looking for", "price", "offer", "buy", "sell", "rent", "viewing", "info"])
    if hits and intent:
        return True, f"inquiry mentioning: {', '.join(hits[:4])}"
    return False, "no clear real-estate inquiry"


def draft_reply(inbound_text: str, context: dict) -> str:
    """Draft a reply to a relevant inbound message."""
    out = _complete(
        "You are a real estate agent's assistant. Write a brief, warm, professional "
        "reply to the client's message. Offer a concrete next step (share matching "
        "listings, propose a showing time). 2-5 sentences, sign as 'Your agent'.",
        f"Client message: {inbound_text}\n\nContext: {json.dumps(context)}",
        max_tokens=400,
    )
    if out:
        return out.strip()
    return (
        "Thanks for reaching out! I'd be happy to help. I'll pull together a few "
        "options that match what you're looking for and follow up shortly with "
        "details and some times we could schedule a viewing.\n\n— Your agent"
    )


# ------------------------------------------------------------------- summarize
def _clip_sentences(text: str, max_sentences: int = 5, max_chars: int = 500) -> str:
    text = " ".join((text or "").split())  # collapse whitespace
    sentences = re.split(r"(?<=[.!?])\s+", text)
    out = " ".join(sentences[:max_sentences]).strip()
    if len(out) > max_chars:
        out = out[:max_chars].rsplit(" ", 1)[0] + "…"
    return out


def summarize(text: str) -> str:
    if len(text) < 280:
        return _clip_sentences(text, 5)
    out = _complete(
        "You summarize real-estate client messages for the agent. Be short and "
        "precise: AT MOST 5 sentences (ideally 2-3). Capture intent, key "
        "preferences, and the next step. No preamble, no greeting.",
        f"Summarize this in 5 sentences max:\n\n{text}",
        max_tokens=180,
    )
    if out:
        return _clip_sentences(out, 5)
    # Fallback: lead sentences only, capped.
    return _clip_sentences(text, 3)


# -------------------------------------------------------------------- day plan
def day_plan(context: dict) -> list[dict]:
    """Return a list of {time, title, detail, category} plan items."""
    out = _complete(
        "You are an assistant to a busy real estate agent. Produce a focused, "
        "realistic daily plan as JSON: an array of objects with keys "
        "time, title, detail, category (listing/outreach/followup/openhouse/document/admin). "
        "6-9 items, chronological from 8am. Return ONLY JSON.",
        f"Today's context:\n{json.dumps(context, indent=2)}",
        max_tokens=1200,
    )
    if out:
        try:
            parsed = json.loads(out[out.index("["): out.rindex("]") + 1])
            if isinstance(parsed, list):
                return parsed
        except Exception:  # noqa: BLE001
            pass
    return _fallback_day_plan(context)


def _fallback_day_plan(context: dict) -> list[dict]:
    new_leads = context.get("new_leads", 0)
    pending_followups = context.get("pending_followups", 0)
    active_listings = context.get("active_listings", 0)
    open_today = context.get("open_houses_today", 0)
    plan = [
        {"time": "08:00", "title": "Review overnight leads & messages",
         "detail": f"{new_leads} new lead(s) to triage and respond to.",
         "category": "outreach"},
        {"time": "09:00", "title": "Follow up with warm buyers",
         "detail": f"{pending_followups} follow-up(s) due — send tailored property matches.",
         "category": "followup"},
        {"time": "10:30", "title": "Listing maintenance",
         "detail": f"Check {active_listings} active listing(s): photos, price, portal sync & views.",
         "category": "listing"},
        {"time": "12:00", "title": "Seller check-ins",
         "detail": "Update sellers on activity, feedback, and next steps.",
         "category": "outreach"},
        {"time": "13:30", "title": "Prepare proposals & documents",
         "detail": "Draft any pending listing or sale proposals from templates.",
         "category": "document"},
        {"time": "15:00", "title": "Collect & log feedback",
         "detail": "Reach out to recent showing attendees for feedback.",
         "category": "followup"},
    ]
    if open_today:
        plan.append({"time": "16:00", "title": "Open house prep",
                     "detail": f"{open_today} open house today — confirm signage, sign-in form, collateral.",
                     "category": "openhouse"})
    plan.append({"time": "17:00", "title": "Wrap-up & tomorrow's plan",
                 "detail": "Update CRM statuses, confirm appointments, queue tomorrow's outreach.",
                 "category": "admin"})
    return plan


# ----------------------------------------------------------- interest matching
def match_score(customer: dict, prop: dict) -> tuple[int, list[str]]:
    """Deterministic 0-100 match score + human-readable reasons."""
    score, reasons = 0, []
    price = prop.get("price") or 0
    cmin, cmax = customer.get("min_price"), customer.get("max_price")
    if price and cmax and price <= cmax and (not cmin or price >= cmin):
        score += 35
        reasons.append("within budget")
    elif price and cmax and price <= cmax * 1.1:
        score += 18
        reasons.append("slightly above budget")
    if customer.get("min_bedrooms") and (prop.get("bedrooms") or 0) >= customer["min_bedrooms"]:
        score += 20
        reasons.append(f"{prop.get('bedrooms')}+ bedrooms")
    if customer.get("preferred_city") and prop.get("city"):
        if customer["preferred_city"].strip().lower() in prop["city"].strip().lower():
            score += 25
            reasons.append(f"in {prop['city']}")
    if customer.get("preferred_type") and prop.get("property_type"):
        if customer["preferred_type"].strip().lower() == prop["property_type"].strip().lower():
            score += 15
            reasons.append(prop["property_type"])
    # free-text interest keyword overlap
    interests = (customer.get("interests") or "").lower()
    blob = f"{prop.get('title','')} {prop.get('description','')} {prop.get('city','')}".lower()
    for kw in {w for w in re.findall(r"[a-z]{4,}", interests)}:
        if kw in blob:
            score += 5
            reasons.append(f"matches '{kw}'")
    return min(score, 100), reasons


def rank_properties(customer: dict, properties: list[dict], top: int = 3) -> list[dict]:
    scored = []
    for p in properties:
        if p.get("status") not in (None, "active", "pending"):
            continue
        s, reasons = match_score(customer, p)
        if s > 0:
            scored.append({**p, "match_score": s, "match_reasons": reasons})
    scored.sort(key=lambda x: x["match_score"], reverse=True)
    return scored[:top]


# --------------------------------------------------- assistant intent (console)
INTENT_KEYWORDS = {
    "create_task": ["remind", "todo", "task", "assign", "schedule", "follow up", "followup", "prepare", "draft"],
    "send_outreach": ["email", "message", "whatsapp", "call", "reach out", "contact", "send"],
    "summarize": ["summarize", "summary", "recap"],
}


def interpret_request(text: str, context: dict) -> dict:
    """Classify a free-form agent request into an intent + a friendly reply.

    Returns {intent, reply, task: {...}|None}. Used by the Assistant console so
    the agent can 'ask or assign any work' in plain language.
    """
    out = _complete(
        "You are the operations assistant for a real estate agent. Given the "
        "agent's request, respond with ONLY JSON: {\"intent\": one of "
        "[create_task, send_outreach, summarize, answer], \"reply\": short helpful "
        "message to the agent, \"task\": {\"title\":..., \"detail\":..., "
        "\"category\": one of [listing,outreach,followup,openhouse,document,admin], "
        "\"priority\": one of [low,normal,high]} or null}. "
        "If the agent is asking you to do or remember work, set intent=create_task and fill task.",
        f"Agent request: {text}\n\nContext: {json.dumps(context)}",
        max_tokens=600,
    )
    if out:
        try:
            data = json.loads(out[out.index("{"): out.rindex("}") + 1])
            return {
                "intent": data.get("intent", "answer"),
                "reply": data.get("reply", "Done."),
                "task": data.get("task"),
            }
        except Exception:  # noqa: BLE001
            pass
    return _fallback_interpret(text)


def _ans(reply: str) -> dict:
    return {"intent": "answer", "reply": reply, "task": None}


def _fallback_interpret(text: str) -> dict:
    """Data-aware fallback used when the Claude API isn't available. Answers
    common operational questions from the database instead of a canned line."""
    from .. import database as db

    raw = text.strip()
    low = raw.lower()

    def n(table, where=""):
        return db.count(table, where) if where else db.count(table)

    NEW = "status='new'"
    DUE = ("status IN ('new','contacted','nurturing','touring') AND "
           "(last_contacted_at IS NULL OR last_contacted_at < datetime('now','-2 day'))")
    ACTIVE = "status='active'"
    OPEN = "status!='done'"

    # 1) Explicit work assignment / reminders → create a task
    task_triggers = ["remind", "add task", "todo", "to-do", "assign", "create a task",
                     "prepare", "schedule a", "set up a", "book "]
    if any(k in low for k in task_triggers) or low.startswith(("follow up", "followup")):
        priority = "high" if any(w in low for w in ["urgent", "asap", "today", "now"]) else "normal"
        category = "followup" if "follow" in low else "general"
        return {"intent": "create_task",
                "reply": f"Added to your task board: “{raw[:80]}”. Tracking it under {category}.",
                "task": {"title": raw[:120], "detail": raw, "category": category, "priority": priority}}

    # 2) Counts / status questions
    if any(k in low for k in ["how many", "count", "number of", "do i have"]):
        if "lead" in low:
            return _ans(f"You have {n('customers', NEW)} new lead(s) and {n('customers')} customer(s) total.")
        if "customer" in low or "client" in low or "buyer" in low:
            return _ans(f"You have {n('customers')} customer(s) in your database.")
        if "listing" in low or "propert" in low or "home" in low:
            return _ans(f"You have {n('properties', ACTIVE)} active listing(s) and {n('properties')} total.")
        if "task" in low:
            return _ans(f"You have {n('tasks', OPEN)} open task(s).")
        if "seller" in low:
            return _ans(f"You have {n('sellers')} seller(s).")
        if "open house" in low:
            return _ans(f"You have {n('open_houses')} open house(s) scheduled.")

    # 3) Day plan / today / priorities
    if any(k in low for k in ["today", "my day", "plan my", "schedule", "what should i",
                              "priorit", "focus on", "what's next", "whats next"]):
        return _ans(
            f"Today's focus: {n('customers', NEW)} new lead(s) to triage, "
            f"{n('customers', DUE)} follow-up(s) due, {n('properties', ACTIVE)} active "
            f"listing(s) to monitor, {n('tasks', OPEN)} open task(s). "
            "Say “follow up with new leads” and I'll start the outreach.")

    # 4) Lists — leads / listings / tasks / sellers
    if "lead" in low and any(k in low for k in ["show", "list", "who", "which", "my "]):
        rows = db.query("SELECT name,status FROM customers WHERE status IN "
                        "('new','touring','offer') ORDER BY id DESC LIMIT 6")
        return _ans("Hot leads: " + ", ".join(f"{r['name']} ({r['status']})" for r in rows) + "."
                    if rows else "No hot leads right now.")
    if ("listing" in low or "propert" in low or "home" in low) and \
            any(k in low for k in ["show", "list", "active", "what", "my ", "available"]):
        rows = db.query("SELECT title,price,city FROM properties WHERE status IN "
                        "('active','pending') ORDER BY id DESC LIMIT 6")
        if rows:
            parts = [f"{r['title']} (${r['price']:,} · {r['city']})" if r['price'] else r['title'] for r in rows]
            return _ans("Active listings: " + "; ".join(parts) + ".")
        return _ans("No active listings yet — add one on the Listings page.")
    if "task" in low and any(k in low for k in ["show", "list", "what", "open", "pending", "my "]):
        rows = db.query("SELECT title,priority FROM tasks WHERE status!='done' ORDER BY "
                        "CASE priority WHEN 'high' THEN 0 ELSE 1 END, id DESC LIMIT 8")
        return _ans("Open tasks: " + "; ".join(f"{r['title']} [{r['priority']}]" for r in rows) + "."
                    if rows else "No open tasks — you're all caught up! 🎉")
    if "seller" in low and any(k in low for k in ["show", "list", "who", "my "]):
        rows = db.query("SELECT name,status FROM sellers ORDER BY id DESC LIMIT 8")
        return _ans("Sellers: " + ", ".join(f"{r['name']} ({r['status']})" for r in rows) + "."
                    if rows else "No sellers yet.")

    # 5) Outreach phrasing → queue as a task
    if any(k in low for k in ["email", "message", "whatsapp", "call ", "reach out", "contact", "send "]):
        return {"intent": "create_task",
                "reply": "Queued as an outreach task. Use Campaigns to send to many people, "
                         "or a customer's page to message them individually.",
                "task": {"title": raw[:120], "detail": raw, "category": "outreach", "priority": "normal"}}

    # 6) Help / capabilities
    if any(k in low for k in ["help", "what can you", "who are you", "what do you do", "capab"]):
        return _ans("I can plan your day, send emails/WhatsApp/calls, match buyers to listings, "
                    "run campaigns, build proposals, and track tasks. Try: “what should I do today”, "
                    "“how many new leads”, “show active listings”, or “remind me to call the photographer”.")

    # 7) Default — reflect their input + give real next steps (no canned loop)
    return _ans(
        f"I noted: “{raw[:100]}”. I'm running in template mode — add a Claude API key in "
        "Configuration → AI for full conversational answers. Meanwhile I can do: "
        "“what should I do today”, “how many leads”, “show active listings”, or assign work like "
        "“remind me to prep the Oak St proposal”.")
