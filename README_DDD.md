
# DancePro Bot — Class-based DDD-ish Refactor

- Repositories converted to **classes** with DI-friendly `session_factory`.
- `SheetsClient` and `TelegramClient` wrapped into **classes** (with backward-compatible function wrappers).
- Fixed "Мої заняття" not showing items: after any hold (`try_place_hold`) we also **persist `pending` to DB** (wrapper ensures it).
- `list_by_chat` now returns **pending + confirmed** by default.
- Cancel/Move flows use repository class methods; wrappers kept for compatibility.

## Backward compatibility
All previous `from app.services.*` import paths are remapped, and **procedural helpers** still exist and call class methods under the hood.

## Next steps
- Gradually use class instances directly (`repo = EnrollmentsRepo()`, `sheets = SheetsClient(...)`, `tg = TelegramClient()`).
- (Optional) move business rules into `app/domain` services and add ABCs for repos.
