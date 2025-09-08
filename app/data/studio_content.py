import json
import pathlib

_PATH = pathlib.Path(__file__).with_name("studio_content.json")


def get_content() -> dict:
    try:
        return json.loads(_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
