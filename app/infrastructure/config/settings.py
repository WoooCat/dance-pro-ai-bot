from pydantic_settings import BaseSettings
from pydantic import Field
from typing import List


class Settings(BaseSettings):
    app_env: str = Field(default="dev")
    app_host: str = Field(default="0.0.0.0")
    app_port: int = Field(default=8000)
    app_secret: str = Field(default="changeme")
    cors_origins: str = Field(default="*")

    # DB
    postgres_host: str = "db"
    postgres_port: int = 5432
    postgres_db: str = "dancebot"
    postgres_user: str = "bot"
    postgres_password: str = "botpass"
    auto_create_db: bool = True

    # Telegram
    tg_bot_token: str = ""
    tg_webhook_secret: str = ""  # used as 'X-Telegram-Bot-Api-Secret-Token'
    public_base_url: str = ""    # e.g. https://<ngrok|domain>

    # Stripe (stubs)
    stripe_api_key: str = ""
    stripe_webhook_secret: str = ""

    # SendPulse (stubs)
    sendpulse_id: str = ""
    sendpulse_secret: str = ""
    sendpulse_from_email: str = ""

    # Google Sheets
    google_application_credentials: str = "/app/credentials/service_account.json"
    google_sheets_spreadsheet_id: str = ""  # if empty, sheets_client will act as stub
    sheet_tab_schedule: str = "schedule"
    sheet_tab_enrollments: str = "enrollments"
    sheet_tab_leads: str = "leads"
    sheet_tab_events: str = "events"

    # local xlsx script
    script_xlsx_path: str = "app/data/script.xlsx"
    script_sheet_candidates: list[str] = ["script", "Скрипт", "скрипт", "Лист1"]

    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()
