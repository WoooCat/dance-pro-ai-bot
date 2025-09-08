# DancePro AI Bot

FastAPI + Telegram + Google Sheets + SendPulse + Stripe

## Quick start
```bash
cp .env.sample .env
# заповніть локально свої secrets
docker compose up -d --build
curl -X POST "$PUBLIC_BASE_URL/tg/set_webhook"
open http://localhost:8000/docs
```

## Google Sheets
Tabs: `schedule`, `enrollments`, `leads`, `events`  
Див. `app/data/README_SHEETS.md` для назв колонок.

## Dev
```bash
make fmt    # ruff --fix + black
make lint   # ruff + black --check + mypy
make test   # pytest placeholder
```
