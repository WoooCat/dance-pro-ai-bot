import json
import pathlib


CONTENT_PATH = pathlib.Path(__file__).resolve().parents[1] / "data" / "studio_content.json"


def get_content():
    try:
        with open(CONTENT_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {
            "greeting": "Привіт! Я твоя танцювальна помічниця 🤗",
            "branches": [], "styles": [], "what_to_wear": {}, "faq": []
        }
