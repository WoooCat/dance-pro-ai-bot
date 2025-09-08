# app/presentation/telegram/handlers.py

import logging
import re
from enum import Enum, auto
from typing import Dict, List

# ---------- TG клієнт ----------
from app.infrastructure.telegram.client import (
    send_message,
    answer_callback_query,  # для тостів у callback (може знадобитись)
    ikb_my_lessons,
    ikb_move_targets,       # клавіатура для перенесення
)

# ---------- Розклад/рендер ----------
from app.presentation.content.ai_router import (
    render_schedule,
    list_schedule_facets,
)

# ---------- Google Sheets ----------
from app.infrastructure.sheets.client import (
    try_place_hold,
    release_hold,
    confirm_hold,
    read_enrollments,
    append_lead_to_sheets,
    get_schedule_from_sheets,   # NEW: беремо розклад напряму з Sheets для підбору альтернатив
)

# ---------- БД: репозиторій записів ----------
from app.infrastructure.db.repositories.enrollments_repo import (
    EnrollmentsRepo,
    list_by_chat,
    create_pending,
    cancel_enrollment,
    change_slot,
    get_enrollment,
)

# ---------- БД: слоти (для відображення списку "Мої заняття") ----------
from app.infrastructure.db.repositories.slots_repo import (
    get_slots_map_by_ext_id,  # лишаємо для рендера карток "Мої заняття"
)

from app.data.studio_content import get_content
from app.infrastructure.config.settings import settings

# ---------- AI: вільний текст ----------
from app.presentation.telegram.ai_text_handler import handle_free_text  # NEW

log = logging.getLogger(__name__)


# ---------- ГОЛОВНЕ МЕНЮ ----------
MAIN_MENU = [
    ["🎟 Запис на пробне", "📅 Розклад"],
    ["🧾 Ціни", "📍 Адреси/філії"],
    ["🧑‍🏫 Педагоги", "🎉 Події/Майстер-класи"],
    ["🗓️ Мої заняття", "👤 Менеджер"],
    ["ℹ️ FAQ"],
]


def main_menu_markup():
    return {"keyboard": [[{"text": t} for t in row] for row in MAIN_MENU], "resize_keyboard": True}


# ---------- FSM для анкети ----------
class LeadStep(Enum):
    idle = auto()
    name = auto()
    age = auto()
    style = auto()
    branch = auto()
    teacher = auto()
    slot = auto()
    phone = auto()
    confirm = auto()


SESS: Dict[int, dict] = {}


def fsm_reset(chat_id: int):
    SESS[chat_id] = {"step": LeadStep.idle, "data": {}}


def fsm_get(chat_id: int):
    if chat_id not in SESS:
        fsm_reset(chat_id)
    return SESS[chat_id]


# ---------- Допоміжні функції для альтернатив переносу (SHEETS) ----------
def _norm(s):
    return str(s or "").strip().lower()


def _to_int(x) -> int:
    x = str(x or "").strip()
    try:
        return int(x) if x else 0
    except ValueError:
        return 0


def _free_places(row: dict) -> int:
    cap = _to_int(row.get("capacity"))
    booked = _to_int(row.get("booked"))
    holds = _to_int(row.get("holds"))
    return cap - booked - holds


def find_move_alternatives(slot_ext_id: str) -> list[dict]:
    """
    Повертає альтернативи для переносу в тій самій категорії (style+level+branch),
    ігноруючи teacher, якщо у поточному слоті він порожній/відсутній.
    """
    schedule = get_schedule_from_sheets()
    cur = next((r for r in schedule if str(r.get("ext_id")) == str(slot_ext_id)), None)
    if not cur:
        return []

    style = _norm(cur.get("style"))
    level = _norm(cur.get("level"))
    branch = _norm(cur.get("branch"))
    teacher_cur = _norm(cur.get("teacher"))  # може бути пусто; у твоєму schedule колонки може не бути

    alts = []
    for row in schedule:
        if str(row.get("ext_id")) == str(slot_ext_id):
            continue
        if _norm(row.get("style")) != style:
            continue
        if _norm(row.get("level")) != level:
            continue
        if _norm(row.get("branch")) != branch:
            continue
        # Якщо у поточному слоті вказано викладача — фільтруємо і за викладачем
        if teacher_cur and _norm(row.get("teacher")) != teacher_cur:
            continue
        if _free_places(row) <= 0:
            continue
        alts.append(row)

    # Сортуємо ISO-датою/часом (у тебе саме такі формати у schedule)
    alts.sort(key=lambda r: (str(r.get("date") or ""), str(r.get("time") or ""), str(r.get("ext_id") or "")))
    return alts


# ---------- UPDATE HANDLER ----------
async def process_update(update: dict):
    # текстові повідомлення
    if "message" in update:
        msg = update["message"]
        chat = msg["chat"]["id"]
        text = msg.get("text", "") or ""

        if text in ("/start", "Меню", "Головне меню"):
            fsm_reset(chat)
            await send_message(chat, "Вітаю в DancePro! Оберіть розділ 👇", reply_markup=main_menu_markup())
            return

        # --------- Меню: прості гілки ---------
        if text == "🧾 Ціни":
            c = get_content()
            await send_message(chat, c.get("prices_md", "Ціни ще уточнюються 🤝"), parse_mode="Markdown")
            return

        if text == "📍 Адреси/філії":
            parts = []
            for b in get_content().get("branches", []):
                parts.append(f"• *{b['title']}* — {b['address']}")
            await send_message(
                chat,
                "📍 *Наші філії:*\n" + ("\n".join(parts) or "_інформація уточнюється_"),
                parse_mode="Markdown",
            )
            return

        if text == "🧑‍🏫 Педагоги":
            parts = []
            for t in get_content().get("teachers", []):
                parts.append(f"• *{t['name']}* — {', '.join(t.get('styles', []))}")
            await send_message(
                chat, "🧑‍🏫 *Викладачі:*\n" + ("\n".join(parts) or "_інформація уточнюється_"), parse_mode="Markdown"
            )
            return

        if text == "🎉 Події/Майстер-класи":
            await send_message(chat, get_content().get("events_stub_md", "Події зʼявляться найближчим часом."), parse_mode="Markdown")
            return

        if text == "ℹ️ FAQ":
            await send_message(chat, "Напишіть своє питання. (Поки що відповіді — ручні/стаб)")
            return

        if text == "👤 Менеджер":
            await send_message(chat, "Передаю розмову менеджеру… (handover-стаб)")
            return

        if text in ("🗓️ Мої заняття", "Мої заняття"):
            enrolls = await list_by_chat(chat)  # активні: pending+confirmed
            slots_map = await get_slots_map_by_ext_id()
            view: List[dict] = []
            for e in enrolls:
                sl = slots_map.get(e.slot_ext_id)
                if sl:
                    dt = f"{sl.date} {sl.time}".strip()
                    title = f"{sl.style}{' (' + sl.level + ')' if getattr(sl, 'level', None) else ''}".strip()
                else:
                    dt = "—"
                    title = e.slot_ext_id
                view.append({"id": e.id, "ext_id": e.slot_ext_id, "dt": dt, "title": title})
            await send_message(chat, "Ваші активні записи:", reply_markup=ikb_my_lessons(view))
            return

        # --------- Розклад з фільтрами ---------
        if text == "📅 Розклад":
            facets = list_schedule_facets(
                settings.google_application_credentials,
                settings.google_sheets_spreadsheet_id,
                settings.sheet_tab_schedule,
            )
            kb = [
                [{"text": "Показати без фільтрів", "callback_data": "sch_all"}],
                [{"text": "Фільтр: стиль", "callback_data": "sch_filter:style"}],
                [{"text": "Фільтр: філія", "callback_data": "sch_filter:branch"}],
                [{"text": "Фільтр: рівень", "callback_data": "sch_filter:level"}],
            ]
            await send_message(chat, "Як показати розклад?", reply_markup={"inline_keyboard": kb})
            return

        # --------- Запис на пробне: старт анкети ---------
        if text == "🎟 Запис на пробне":
            fsm_reset(chat)
            SESS[chat]["step"] = LeadStep.name
            await send_message(chat, "Як до вас звертатися? (Імʼя)")
            return

        # --------- Ввід користувача у кроці анкети ---------
        st = fsm_get(chat)["step"]
        dat = fsm_get(chat)["data"]

        if st == LeadStep.name:
            dat["name"] = text.strip()
            SESS[chat]["step"] = LeadStep.age
            await send_message(chat, "Скільки вам років?")
            return

        if st == LeadStep.age:
            if not text.isdigit():
                await send_message(chat, "Будь ласка, цифрами. Скільки років?")
                return
            dat["age"] = text
            # вибір стилю
            facets = list_schedule_facets(
                settings.google_application_credentials,
                settings.google_sheets_spreadsheet_id,
                settings.sheet_tab_schedule,
            )
            rows = [[{"text": s, "callback_data": f"lead_style:{s}"}] for s in sorted(facets["style"])] or [
                [{"text": "Salsa", "callback_data": "lead_style:Salsa"}]
            ]
            SESS[chat]["step"] = LeadStep.style
            await send_message(chat, "Оберіть стиль:", reply_markup={"inline_keyboard": rows})
            return

        if st == LeadStep.phone and msg.get("contact"):
            phone = msg["contact"].get("phone_number", "").strip()
            dat["phone"] = phone
            SESS[chat]["step"] = LeadStep.confirm
            await _lead_confirm(chat)
            return

        if st == LeadStep.phone and text:
            if not re.findall(r"[+\d][\d\s\-()]{6,}", text):
                await send_message(chat, "Вкажіть номер телефону (у форматі +380… або 0…):")
                return
            dat["phone"] = text.strip()
            SESS[chat]["step"] = LeadStep.confirm
            await _lead_confirm(chat)
            return

        # --------- AI Fallback для вільного тексту ---------
        # Якщо НЕ в середині кроку, де очікуються кнопки/контакт,
        # і це не команда/меню — передаємо текст у AI-рівень.
        if fsm_get(chat)["step"] == LeadStep.idle and text and not text.startswith("/"):
            await handle_free_text(chat_id=chat, text=text)
            return

        # Якщо користувач друкує текст у кроках, де очікуються кнопки — нагадаємо про формат
        if fsm_get(chat)["step"] in (LeadStep.style, LeadStep.branch, LeadStep.teacher, LeadStep.slot):
            await send_message(chat, "Будь ласка, оберіть варіант кнопкою нижче 🙏")
            return

    # ---------- callback-кнопки ----------
    if "callback_query" in update:
        cq = update["callback_query"]
        chat = cq["message"]["chat"]["id"]
        data = cq.get("data", "")

        # ---- РОЗКЛАД (фільтри) ----
        if data == "sch_all":
            msg, rows = render_schedule()
            await send_message(
                chat,
                msg,
                reply_markup={"inline_keyboard": [[{"text": r[0]["text"], "callback_data": r[0]["callback_data"]}] for r in rows]},
            )
            return

        if data.startswith("sch_filter:"):
            kind = data.split(":", 1)[1]
            facets = list_schedule_facets(
                settings.google_application_credentials,
                settings.google_sheets_spreadsheet_id,
                settings.sheet_tab_schedule,
            )
            opts = sorted(list(facets.get(kind, [])))[:12]
            kb = [[{"text": o, "callback_data": f"sch_show:{kind}:{o}"}] for o in opts] or [
                [{"text": "Немає варіантів", "callback_data": "noop"}]
            ]
            human = "стиль" if kind == "style" else ("філію" if kind == "branch" else "рівень")
            await send_message(chat, f"Оберіть {human}:", reply_markup={"inline_keyboard": kb})
            return

        if data.startswith("sch_show:"):
            _, kind, value = data.split(":", 2)
            kwargs = {"style": None, "branch": None, "level": None}
            kwargs[kind] = value
            msg, rows = render_schedule(**kwargs)
            await send_message(
                chat,
                msg,
                reply_markup={"inline_keyboard": [[{"text": r[0]["text"], "callback_data": r[0]["callback_data"]}] for r in rows]},
            )
            return

        # ---- ЗАПИС (клік по слоту зі списку) ----
        if data.startswith("slot:"):
            data = data.replace("slot:", "enroll:")

        if data.startswith("enroll:"):
            slot_id = data.split(":", 1)[1]
            ok = try_place_hold(
                settings.google_application_credentials,
                settings.google_sheets_spreadsheet_id,
                settings.sheet_tab_schedule,
                settings.sheet_tab_enrollments,
                slot_id,
                chat,
            )
            if ok:
                await send_message(
                    chat,
                    "✅ Тимчасову бронь створено. Менеджер звʼяжеться або завершіть анкету *Запис на пробне*.",
                    parse_mode="Markdown",
                )
            else:
                await send_message(chat, "На жаль, вільних місць вже немає.")
            return

        if data.startswith("wait:"):
            slot_id = data.split(":", 1)[1]
            await send_message(chat, f"Додано до листа очікування для слоту {slot_id} (стаб).")
            return

        # ---- Анкета: стиль/філія/викладач/слот/підтвердження ----
        st = fsm_get(chat)["step"]
        dat = fsm_get(chat)["data"]

        if data.startswith("lead_style:") and st in (LeadStep.style, LeadStep.branch):
            dat["style"] = data.split(":", 1)[1]
            SESS[chat]["step"] = LeadStep.branch
            facets = list_schedule_facets(
                settings.google_application_credentials,
                settings.google_sheets_spreadsheet_id,
                settings.sheet_tab_schedule,
            )
            rows = [[{"text": b, "callback_data": f"lead_branch:{b}"}] for b in sorted(facets["branch"])] or [
                [{"text": "Центр", "callback_data": "lead_branch:Центр"}]
            ]
            await send_message(chat, "Оберіть філію:", reply_markup={"inline_keyboard": rows})
            return

        if data.startswith("lead_branch:") and st in (LeadStep.branch, LeadStep.teacher):
            dat["branch"] = data.split(":", 1)[1]
            SESS[chat]["step"] = LeadStep.teacher
            rows = [[{"text": t["name"], "callback_data": f"lead_teacher:{t['code']}"}] for t in get_content().get("teachers", [])] or [
                [{"text": "Неважливо", "callback_data": "lead_teacher:_"}]
            ]
            await send_message(chat, "Обрати викладача?", reply_markup={"inline_keyboard": rows})
            return

        if data.startswith("lead_teacher:") and st in (LeadStep.teacher, LeadStep.slot):
            code = data.split(":", 1)[1]
            dat["teacher"] = code
            SESS[chat]["step"] = LeadStep.slot
            msg, rows = render_schedule(branch=dat.get("branch"), style=dat.get("style"), capacity_limit=5)
            if not rows:
                await send_message(chat, "Немає доступних слотів, спробуйте інші фільтри.")
                return
            kb = [
                [
                    {
                        "text": r[0]["text"],
                        "callback_data": r[0]["callback_data"].replace("enroll:", "lead_slot:"),
                    }
                ]
                for r in rows
            ]
            await send_message(chat, "Оберіть зручний слот:", reply_markup={"inline_keyboard": kb})
            return

        if data.startswith("lead_slot:") and st == LeadStep.slot:
            dat["slot_ext_id"] = data.split(":", 1)[1]
            SESS[chat]["step"] = LeadStep.phone
            rm = {
                "keyboard": [
                    [{"text": "📞 Поділитися телефоном", "request_contact": True}],
                    [{"text": "Пропустити"}],
                ],
                "resize_keyboard": True,
                "one_time_keyboard": True,
            }
            await send_message(chat, "Залиште номер телефону для підтвердження (або натисніть кнопку):", reply_markup=rm)
            return

        # ---- МОЇ ЗАНЯТТЯ: скасувати ----
        if data.startswith("cancel:"):
            eid = int(data.split(":", 1)[1])
            old_ext = await cancel_enrollment(eid, by_chat_id=chat)
            if old_ext:
                try:
                    release_hold(
                        settings.google_application_credentials,
                        settings.google_sheets_spreadsheet_id,
                        settings.sheet_tab_schedule,
                        old_ext,
                    )
                except Exception:
                    log.exception("release_hold_failed", extra={"ext_id": old_ext, "eid": eid})
                await send_message(chat, "❌ Запис скасовано.")
            else:
                await send_message(chat, "Не вдалося скасувати запис (можливо, вже скасовано або не ваш).")
            await process_update({"message": {"chat": {"id": chat}, "text": "🗓️ Мої заняття"}})
            return

        # ---- МОЇ ЗАНЯТТЯ: обрати перенесення (показати варіанти) ----
        if data.startswith("move:"):
            eid = int(data.split(":", 1)[1])
            e = await get_enrollment(eid)
            if not e or e.chat_id != chat:
                await send_message(chat, "Запис не знайдено.")
                return

            # Альтернативи шукаємо прямо в аркуші schedule
            alts = find_move_alternatives(e.slot_ext_id)
            options = [{
                "ext_id": r.get("ext_id"),
                "dt": f"{r.get('date', '')} {r.get('time', '')}".strip(),
                "title": f"{r.get('style', '')}{' (' + r.get('level','') + ')' if r.get('level') else ''}".strip(),
            } for r in alts]

            if not options:
                await send_message(chat, "Наразі немає альтернатив для переносу в цій категорії.")
                return

            await send_message(chat, "Оберіть новий слот:", reply_markup=ikb_move_targets(eid, options))
            return

        # ---- МОЇ ЗАНЯТТЯ: підтвердити перенесення ----
        if data.startswith("move_to:"):
            _, eid_str, new_ext = data.split(":", 2)
            eid = int(eid_str)
            e = await get_enrollment(eid)
            if not e or e.chat_id != chat:
                await send_message(chat, "Запис не знайдено.")
                return

            # 1) спробувати забронювати новий слот (hold)
            ok = try_place_hold(
                settings.google_application_credentials,
                settings.google_sheets_spreadsheet_id,
                settings.sheet_tab_schedule,
                settings.sheet_tab_enrollments,
                new_ext,
                chat,
            )
            if not ok:
                await send_message(chat, "На жаль, новий слот уже заповнений. Спробуйте інший.")
                return

            # 2) поміняти ext_id у записі (у БД)
            old_ext = await change_slot(eid, new_ext, by_chat_id=chat)
            if not old_ext:
                await send_message(chat, "Не вдалося оновити запис.")
                return

            # 3) звільнити hold у старому слоті
            try:
                release_hold(
                    settings.google_application_credentials,
                    settings.google_sheets_spreadsheet_id,
                    settings.sheet_tab_schedule,
                    old_ext,
                )
            except Exception:
                log.exception("release_hold_failed_after_move", extra={"from": old_ext, "to": new_ext, "eid": eid})

            await send_message(chat, "✅ Перенесено!")
            await process_update({"message": {"chat": {"id": chat}, "text": "🗓️ Мої заняття"}})
            return

        # ---- МОЇ ЗАНЯТТЯ: назад до списку ----
        if data == "back:my_lessons":
            await process_update({"message": {"chat": {"id": chat}, "text": "🗓️ Мої заняття"}})
            return

        # ---- Підтвердження заявки в анкеті ----
        if data.startswith("lead_confirm:") and fsm_get(chat)["step"] == LeadStep.confirm:
            action = data.split(":", 1)[1]
            if action == "ok":
                dat = fsm_get(chat)["data"]
                dat["chat_id"] = chat
                append_lead_to_sheets(
                    settings.google_application_credentials,
                    settings.google_sheets_spreadsheet_id,
                    settings.sheet_tab_leads,
                    dat,
                )
                # дублюємо hold, якщо ще не робили
                try_place_hold(
                    settings.google_application_credentials,
                    settings.google_sheets_spreadsheet_id,
                    settings.sheet_tab_schedule,
                    settings.sheet_tab_enrollments,
                    dat.get("slot_ext_id", ""),
                    chat,
                )
                fsm_reset(chat)
                await send_message(
                    chat, "✅ Заявку на пробне прийнято! Менеджер звʼяжеться з вами найближчим часом.", reply_markup=main_menu_markup()
                )
            else:
                fsm_reset(chat)
                await send_message(chat, "Гаразд, скасовано. Повертаю у меню.", reply_markup=main_menu_markup())
            return

        if data == "noop":
            return


async def _lead_confirm(chat_id: int):
    dat = fsm_get(chat_id)["data"]
    lines = [
        "Перевірте дані заявки:",
        f"• Імʼя: *{dat.get('name','')}*",
        f"• Вік: *{dat.get('age','')}*",
        f"• Стиль: *{dat.get('style','')}*",
        f"• Філія: *{dat.get('branch','')}*",
        f"• Викладач: *{dat.get('teacher','Неважливо')}*",
        f"• Слот: *{dat.get('slot_ext_id','')}*",
        f"• Телефон: *{dat.get('phone','')}*",
    ]
    kb = [
        [{"text": "Підтвердити", "callback_data": "lead_confirm:ok"}],
        [{"text": "Скасувати", "callback_data": "lead_confirm:cancel"}],
    ]
    await send_message(chat_id, "\n".join(lines), parse_mode="Markdown", reply_markup={"inline_keyboard": kb})
