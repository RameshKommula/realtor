"""Inbound webhooks. Twilio POSTs here when someone messages your WhatsApp/SMS
number; we classify relevance and reply via TwiML only if it's real-estate."""
from __future__ import annotations

from xml.sax.saxutils import escape

from fastapi import APIRouter, Request
from fastapi.responses import Response

from ..services import automation

router = APIRouter(prefix="/webhooks")


def _twiml(message: str | None = None) -> Response:
    if message:
        xml = (f"<?xml version='1.0' encoding='UTF-8'?>"
               f"<Response><Message>{escape(message)}</Message></Response>")
    else:
        xml = "<?xml version='1.0' encoding='UTF-8'?><Response></Response>"
    return Response(content=xml, media_type="application/xml")


async def _handle(request: Request, channel: str) -> Response:
    form = await request.form()
    frm = (form.get("From") or "").replace("whatsapp:", "").strip()
    body = (form.get("Body") or "").strip()
    if not frm or not body:
        return _twiml()
    result = automation.handle_inbound(channel, frm, body, auto_send=False)
    # reply via TwiML only when relevant; otherwise stay silent (ignored)
    return _twiml(result.get("reply") if result.get("relevant") else None)


@router.post("/twilio/whatsapp")
async def twilio_whatsapp(request: Request):
    return await _handle(request, "whatsapp")


@router.post("/twilio/sms")
async def twilio_sms(request: Request):
    return await _handle(request, "sms")
