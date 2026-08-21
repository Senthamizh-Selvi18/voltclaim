"""
QR code generation — Week 7+ addition.

Generates a scannable QR code that pre-fills a WhatsApp or SMS message,
so a consumer can register (or report an outage) by scanning a poster/
slide instead of typing a keyword command by hand. This is genuinely
useful beyond the demo too: a printed QR code at a ration shop or
electricity office is a realistic real-world onboarding path for the
"consumer-association partnerships" strategy mentioned in the deck's
Feasibility slide.

One endpoint, reused for every keyword (REG, OUT, BACK, or the WhatsApp
Sandbox "join" message itself) — the only thing that changes is the
`text` query parameter.
"""

import os
from io import BytesIO
from urllib.parse import quote

import qrcode
from fastapi import APIRouter, Query
from fastapi.responses import Response

router = APIRouter(prefix="/api/qr", tags=["qr"])


@router.get("")
def generate_qr(
    text: str = Query(..., description="Message to pre-fill, e.g. 'REG URBAN CBE-URB-02' or 'join happy-tiger'"),
    channel: str = Query("whatsapp", pattern="^(whatsapp|sms)$"),
    to: str | None = Query(None, description="Destination number. Defaults to WHATSAPP_SANDBOX_NUMBER (whatsapp) or TWILIO_FROM_NUMBER (sms) from .env"),
):
    """
    Returns a PNG QR code. Scanning it opens the consumer's WhatsApp or
    SMS app with `text` pre-filled, addressed to `to` (or the configured
    default number) — one tap to send from there.
    """
    if channel == "whatsapp":
        number = (to or os.getenv("WHATSAPP_SANDBOX_NUMBER", "+14155238886")).lstrip("+")
        link = f"https://wa.me/{number}?text={quote(text)}"
    else:
        number = to or os.getenv("TWILIO_FROM_NUMBER", "")
        link = f"sms:{number}?body={quote(text)}" if number else f"sms:?body={quote(text)}"

    img = qrcode.make(link)
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)

    return Response(content=buf.getvalue(), media_type="image/png")
