import time


_store: dict[int, dict] = {}


def get(chat_id: int) -> dict:
    return _store.setdefault(chat_id, {"ts": time.time()})


def set(chat_id: int, **kwargs):
    st = get(chat_id); st.update(kwargs); st["ts"] = time.time()


def clear(chat_id: int):
    _store.pop(chat_id, None)
