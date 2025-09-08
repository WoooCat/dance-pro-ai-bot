from fastapi import APIRouter, Request
import logging


router = APIRouter()
log = logging.getLogger(__name__)


@router.post("/stripe/webhook")
async def stripe_webhook(request: Request):
    raw = await request.body()
    log.info("stripe.webhook", extra={"raw": raw[:200].decode(errors="ignore")})
    # TODO: verify signature + update DB; now stub
    return {"ok": True}
