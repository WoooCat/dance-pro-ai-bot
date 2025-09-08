from fastapi import APIRouter


router = APIRouter()


@router.post("/sendpulse/webhook")
async def sp_webhook():
    # TODO: implement via SendPulse; now stub
    return {"ok": True}
