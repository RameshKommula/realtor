"""Automation engine: outreach, follow-ups, feedback, open-house capture,
inbound triage, and listing monitoring. Respects per-channel feature toggles
and per-customer opt-ins."""
from __future__ import annotations

from .. import database as db, security
from ..ai import assistant
from ..integrations import channels, providers
from . import email_render, templates_service as tpl


def _email_html(body: str, ctx: dict, prop: dict | None,
                image_urls: list[str] | None = None) -> str:
    """Wrap a plain-text body in the attractive HTML email shell with photos."""
    images = image_urls
    if images is None and prop:
        base = tpl.get_base_url()
        rows = db.query("SELECT url FROM property_images WHERE property_id=? "
                        "ORDER BY sort_order,id LIMIT 4", (prop["id"],))
        images = [(u if u.startswith("http") else base + u) for u in (r["url"] for r in rows)]
    images = images or []
    hero = ctx.get("property_image") or (images[0] if images else None)
    cta = ctx.get("slideshow_link") or ctx.get("property_link") if prop else None
    return email_render.render_html(
        body, agency=ctx.get("agency_name", "Your Agency"),
        agent=ctx.get("agent_name", "Your Agent"),
        hero=hero, images=images, cta_url=cta)


# ---------------------------------------------------------------- interaction log
def log_interaction(*, channel, result, customer_id=None, seller_id=None,
                    property_id=None, subject=None, direction="outbound") -> int:
    body = result.get("transcript") or ""
    summary = assistant.summarize(body) if len(body) > 400 else None
    stored_body = body if result.get("ok") else (result.get("error") or body)
    return db.insert("interactions", {
        "channel": channel,
        "direction": direction,
        "customer_id": customer_id,
        "seller_id": seller_id,
        "property_id": property_id,
        "subject": subject,
        "body": security.encrypt(stored_body),       # encrypted at rest
        "summary": security.encrypt(summary),
        "status": result.get("status", "sent"),
        "mode": result.get("mode", "mock"),
    })


# ----------------------------------------------------------- generic dispatch
def _channels_for(customer: dict, wanted: list[str] | None) -> list[str]:
    out = []
    pref = {
        "email": customer.get("opt_in_email", 1),
        "whatsapp": customer.get("opt_in_whatsapp", 0),
        "voice": customer.get("opt_in_voice", 0),
    }
    for ch in (wanted or ["email", "whatsapp", "voice"]):
        if pref.get(ch) and channels.is_enabled(ch):
            out.append(ch)
    return out


def send_templated(customer: dict, purpose: str, *, prop=None, open_house=None,
                   wanted: list[str] | None = None) -> list[dict]:
    """Render the right template per channel and send. Returns result dicts."""
    ctx = tpl.build_context(customer=customer, prop=prop, open_house=open_house)
    results = []
    for ch in _channels_for(customer, wanted):
        t = tpl.get_template(ch, purpose) or tpl.get_template("email", purpose)
        if not t:
            continue
        subject = tpl.render(t.get("subject") or "", ctx)
        body = tpl.render(t.get("body") or "", ctx)
        if ch == "email":
            html = _email_html(body, ctx, prop)
            res = providers.send_email(customer.get("email") or "", subject, body, html=html)
        elif ch == "whatsapp":
            res = providers.send_whatsapp(customer.get("phone") or "", body)
        else:  # voice
            res = providers.place_call(customer.get("phone") or "", body)
        log_interaction(channel=ch, result=res, customer_id=customer.get("id"),
                        property_id=(prop or {}).get("id"), subject=subject or purpose)
        results.append({**res, "channel": ch})
    if results:
        db.update("customers", customer["id"], {"last_contacted_at": db.now_iso()})
    return results


# ------------------------------------------------------ open-house auto capture
def process_signup(signup_id: int) -> dict:
    """Capture an open-house signup → create/link customer → instantly send the
    property details + matching listings (respecting opt-ins)."""
    signup = db.get("openhouse_signups", signup_id)
    if not signup or signup.get("processed"):
        return {"ok": False, "reason": "already processed or missing"}

    oh = db.get("open_houses", signup["open_house_id"]) if signup.get("open_house_id") else None
    prop = db.get("properties", oh["property_id"]) if oh and oh.get("property_id") else None

    # find or create the customer
    existing = None
    if signup.get("email"):
        existing = db.query_one("SELECT * FROM customers WHERE email = ?", (signup["email"],))
    if existing:
        customer_id = existing["id"]
    else:
        customer_id = db.insert("customers", {
            "name": signup.get("name") or "Open House Guest",
            "email": signup.get("email"),
            "phone": signup.get("phone"),
            "interests": signup.get("interests"),
            "preferred_city": (prop or {}).get("city"),
            "source": "open_house",
            "status": "new",
            "opt_in_email": signup.get("opt_in_email", 1),
            "opt_in_whatsapp": signup.get("opt_in_whatsapp", 0),
        })
    customer = db.get("customers", customer_id)

    results = []
    # 1) instant details for the open-house property
    if prop:
        results += send_templated(customer, "property_details", prop=prop)
    # 2) matching listings based on stated interests
    matches = recommend_and_send(customer, exclude_id=(prop or {}).get("id"))

    db.update("openhouse_signups", signup_id, {"processed": 1, "customer_id": customer_id})
    return {"ok": True, "customer_id": customer_id,
            "sent": len(results), "matches": len(matches)}


# --------------------------------------------------------- interest → outreach
def recommend_and_send(customer: dict, exclude_id=None, top: int = 3) -> list[dict]:
    props = db.query("SELECT * FROM properties WHERE status IN ('active','pending')")
    props = [p for p in props if p["id"] != exclude_id]
    ranked = assistant.rank_properties(customer, props, top=top)
    sent = []
    for p in ranked:
        sent += send_templated(customer, "new_listing", prop=p)
    return ranked


# --------------------------------------------------------------- follow-ups
def run_followups() -> int:
    """Send follow-ups to customers who haven't been contacted recently."""
    rows = db.query(
        "SELECT * FROM customers WHERE status IN ('new','contacted','nurturing','touring') "
        "AND (last_contacted_at IS NULL OR last_contacted_at < datetime('now','-2 day'))"
    )
    n = 0
    for c in rows:
        if send_templated(c, "followup"):
            db.update("customers", c["id"], {"status": "nurturing"})
            n += 1
    return n


def request_feedback(customer_id: int) -> list[dict]:
    customer = db.get("customers", customer_id)
    return send_templated(customer, "feedback") if customer else []


# ------------------------------------------------------------- inbound triage
def handle_inbound(channel: str, from_contact: str, text: str,
                   auto_send: bool = True) -> dict:
    """Read an inbound message; only auto-reply if it's real-estate related.

    auto_send=True  → the AI sends the reply itself (IMAP / simulate paths).
    auto_send=False → returns the reply text so the caller delivers it
                      (Twilio webhook returns it as TwiML), still logging it.
    """
    customer = db.query_one(
        "SELECT * FROM customers WHERE email = ? OR phone = ?",
        (from_contact, from_contact),
    )
    # log the inbound message itself
    db.insert("interactions", {
        "channel": channel, "direction": "inbound",
        "customer_id": (customer or {}).get("id"),
        "subject": "Inbound message", "body": security.encrypt(text),
        "summary": security.encrypt(assistant.summarize(text)) if len(text) > 400 else None,
        "status": "received", "mode": channels.mode(channel),
    })

    relevant, reason = assistant.is_real_estate_related(text)
    if not relevant:
        db.insert("interactions", {
            "channel": channel, "direction": "outbound",
            "customer_id": (customer or {}).get("id"),
            "subject": "Ignored (not real-estate)",
            "body": security.encrypt(f"[No reply sent] Reason: {reason}"),
            "status": "ignored", "mode": channels.mode(channel),
        })
        return {"relevant": False, "reason": reason, "replied": False, "reply": None}

    ctx = {"from": from_contact,
           "known_customer": bool(customer),
           "name": (customer or {}).get("name")}
    reply = assistant.draft_reply(text, ctx)

    if auto_send:
        if channel == "email":
            res = providers.send_email(from_contact, "Re: your inquiry", reply)
        elif channel == "whatsapp":
            res = providers.send_whatsapp(from_contact, reply)
        else:
            res = providers.place_call(from_contact, reply)
        log_interaction(channel=channel, result=res,
                        customer_id=(customer or {}).get("id"),
                        subject="Auto-reply", direction="outbound")
        replied = res.get("ok")
    else:
        # caller (webhook) delivers the reply; record it for the library
        db.insert("interactions", {
            "channel": channel, "direction": "outbound",
            "customer_id": (customer or {}).get("id"),
            "subject": "Auto-reply", "body": security.encrypt(reply),
            "status": "sent", "mode": "real",
        })
        replied = True
    return {"relevant": True, "reason": reason, "replied": replied, "reply": reply}


# ----------------------------------------------------------- bulk send / blast
def _slideshow_assets(property_id, base_url, image_ids=None) -> tuple[str, str, list[str]]:
    """Return (slideshow_url, gallery_html, abs_image_urls) for a property.

    If image_ids is given, only those images are included (realtor's selection)."""
    base = (base_url or "").rstrip("/")
    if image_ids:
        marks = ",".join("?" * len(image_ids))
        images = db.query(
            f"SELECT * FROM property_images WHERE property_id = ? AND id IN ({marks}) "
            f"ORDER BY sort_order, id", (property_id, *image_ids))
    else:
        images = db.query(
            "SELECT * FROM property_images WHERE property_id = ? ORDER BY sort_order, id LIMIT 6",
            (property_id,))
    abs_urls = [(u if u.startswith("http") else base + u)
                for u in (im["url"] for im in images)]
    slideshow_url = f"{base}/slideshow/{property_id}"
    gallery = "".join(
        f'<img src="{u}" style="width:180px;height:130px;object-fit:cover;'
        f'border-radius:8px;margin:4px;">' for u in abs_urls)
    return slideshow_url, gallery, abs_urls


def blast(customer_ids: list[int], purpose: str, channels_list: list[str],
          property_id: int | None = None, attach_slideshow: bool = False,
          base_url: str = "", image_ids: list[int] | None = None) -> dict:
    """Send a templated message to many customers on the chosen channel(s).

    This is an explicit realtor-initiated campaign, so it sends on the channels
    the realtor picked (still requiring the channel be enabled and the customer
    to have that contact detail). Optionally attaches a property photo slideshow."""
    prop = db.get("properties", property_id) if property_id else None
    has_photos = property_id and db.count("property_images", "property_id = ?", (property_id,)) > 0
    slideshow_url, gallery_html, _ = (
        _slideshow_assets(property_id, base_url, image_ids)
        if (attach_slideshow and has_photos) else ("", "", []))

    summary = {"sent": 0, "failed": 0, "skipped": 0, "details": []}
    for cid in customer_ids:
        customer = db.get("customers", cid)
        if not customer:
            continue
        ctx = tpl.build_context(customer=customer, prop=prop)
        for ch in channels_list:
            if not channels.is_enabled(ch):
                summary["skipped"] += 1
                summary["details"].append(f"{customer['name']}: {ch} disabled")
                continue
            contact = customer.get("email") if ch == "email" else customer.get("phone")
            if not contact:
                summary["skipped"] += 1
                summary["details"].append(f"{customer['name']}: no {ch} contact")
                continue
            t = tpl.get_template(ch, purpose) or tpl.get_template("email", purpose)
            if not t:
                continue
            subject = tpl.render(t.get("subject") or "", ctx)
            body = tpl.render(t.get("body") or "", ctx)
            if ch == "email":
                _, _, abs_imgs = (_slideshow_assets(property_id, base_url, image_ids)
                                  if (attach_slideshow and has_photos) else ("", "", None))
                html = _email_html(body, ctx, prop, image_urls=abs_imgs)
                if slideshow_url:
                    body += f"\n\n📸 View all photos: {slideshow_url}"
                res = providers.send_email(contact, subject, body, html=html)
            elif ch == "whatsapp":
                if slideshow_url:
                    body += f"\n\n📸 Photos: {slideshow_url}"
                res = providers.send_whatsapp(contact, body)
            else:
                res = providers.place_call(contact, body)
            log_interaction(channel=ch, result=res, customer_id=cid,
                            property_id=property_id, subject=subject or purpose)
            if res.get("ok"):
                summary["sent"] += 1
            else:
                summary["failed"] += 1
                summary["details"].append(f"{customer['name']} ({ch}): {res.get('error')}")
        db.update("customers", cid, {"last_contacted_at": db.now_iso()})
    return summary


# ----------------------------------------------------------- listing monitor
def monitor_listings() -> list[dict]:
    props = db.query("SELECT * FROM properties WHERE status IN ('active','pending')")
    portals = [p for p in ["mls", "zillow", "realtor"] if channels.is_enabled(p)]
    out = []
    for p in props:
        stats = {"property": p, "portals": []}
        for portal in portals:
            stats["portals"].append(providers.fetch_listing_status(portal, p))
        stats["total_views"] = sum(x["views"] for x in stats["portals"])
        stats["total_leads"] = sum(x["leads"] for x in stats["portals"])
        out.append(stats)
    return out


def broadcast_social(social_ids: list[int], purpose: str, property_id=None,
                     base_url: str = "", attach_slideshow: bool = False,
                     image_ids: list[int] | None = None) -> dict:
    """Post the same listing/open-house message to selected social accounts."""
    prop = db.get("properties", property_id) if property_id else None
    ctx = tpl.build_context(prop=prop)
    ctx.setdefault("customer_name", "neighbors")
    t = tpl.get_template("email", purpose)
    message = tpl.render((t or {}).get("body") or "", ctx)
    image_urls = []
    if property_id:
        slideshow_url, _, image_urls = _slideshow_assets(
            property_id, base_url, image_ids) if attach_slideshow else ("", "", [])
        if attach_slideshow and slideshow_url:
            message += f"\n\n📸 Photos: {slideshow_url}"
    summary = {"posted": 0, "failed": 0, "details": []}
    for sid in social_ids:
        acc = db.get("social_accounts", sid)
        if not acc:
            continue
        res = providers.post_social(acc, message, image_urls)
        db.update("social_accounts", sid, {"last_posted_at": db.now_iso(),
                                           "last_status": "ok" if res.get("ok") else "failed"})
        log_interaction(channel="social", result=res, property_id=property_id,
                        subject=f"{acc['platform']} · {acc['name']}")
        if res.get("ok"):
            summary["posted"] += 1
        else:
            summary["failed"] += 1
            summary["details"].append(f"{acc['name']}: {res.get('error')}")
    return summary


def syndicate_open_house(open_house_id: int) -> list[dict]:
    """Push an open-house schedule to every enabled listing portal, so the
    date/time set on our portal appears on MLS/Zillow/realtor.com."""
    oh = db.get("open_houses", open_house_id)
    if not oh:
        return []
    prop = db.get("properties", oh["property_id"]) if oh.get("property_id") else None
    results, synced = [], []
    for portal in ["mls", "zillow", "realtor"]:
        res = providers.sync_open_house(portal, oh, prop)
        results.append({**res, "portal": portal})
        if res.get("ok"):
            synced.append(portal)
    db.update("open_houses", open_house_id, {
        "synced_to": ",".join(synced), "last_synced_at": db.now_iso()})
    return results


def syndicate(property_id: int) -> list[dict]:
    """Push a listing to all enabled portals."""
    prop = db.get("properties", property_id)
    results, listed_on = [], []
    for portal in ["mls", "zillow", "realtor"]:
        res = providers.sync_listing(portal, prop)
        results.append({**res, "portal": portal})
        if res.get("ok"):
            listed_on.append(portal)
    if listed_on:
        db.update("properties", property_id, {
            "listed_on": ",".join(listed_on),
            "status": "active" if prop.get("status") == "draft" else prop.get("status"),
        })
    return results
