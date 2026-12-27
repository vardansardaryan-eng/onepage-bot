"""Ընդհանուր օգնականներ՝ հաղորդագրություններ, ստեղնաշարեր, հայտարարության տեքստ."""
import html
from datetime import datetime
from zoneinfo import ZoneInfo

from . import categories as cats
from . import config, tg
from .texts import BTN, CONDITIONS, TYPES


def esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=False)


def cut(s, n: int) -> str:
    s = "" if s is None else str(s)
    return s[: n - 1] + "…" if len(s) > n else s


def fmt_date(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone(ZoneInfo(config.TIMEZONE)).strftime("%d.%m.%Y")
    except Exception:
        return ""


# ===================== Ուղարկում =====================

async def send(chat_id, text: str, kb: dict | None = None) -> dict:
    return await tg.call("sendMessage", chat_id=chat_id, text=text, parse_mode="HTML",
                         disable_web_page_preview=True, reply_markup=kb)


async def edit_or_send(chat_id, message_id, text: str, kb: dict | None = None) -> dict:
    if not message_id:
        return await send(chat_id, text, kb)
    r = await tg.call("editMessageText", chat_id=chat_id, message_id=message_id, text=text,
                      parse_mode="HTML", disable_web_page_preview=True, reply_markup=kb)
    if r.get("ok") or "not modified" in str(r.get("description", "")):
        return r
    return await send(chat_id, text, kb)


async def remove_keyboard(chat_id, message_id) -> None:
    await tg.call("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
                  reply_markup={"inline_keyboard": []})


async def set_markup(chat_id, message_id, kb: dict) -> None:
    await tg.call("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id, reply_markup=kb)


async def render(chat_id, msg: dict | None, text: str, kb: dict | None = None, photo: str = "") -> dict:
    """Փոխարինում է հաղորդագրությունը. նույն տիպի դեպքում խմբագրում է, այլապես ջնջում և ուղարկում նորը."""
    kb = kb or {"inline_keyboard": []}
    if msg and msg.get("message_id"):
        is_photo = bool(msg.get("photo"))
        r = None
        if is_photo and photo:
            r = await tg.call("editMessageMedia", chat_id=chat_id, message_id=msg["message_id"], reply_markup=kb,
                              media={"type": "photo", "media": photo, "caption": text, "parse_mode": "HTML"})
        elif not is_photo and not photo:
            r = await tg.call("editMessageText", chat_id=chat_id, message_id=msg["message_id"], text=text,
                              parse_mode="HTML", disable_web_page_preview=True, reply_markup=kb)
        if r and (r.get("ok") or "not modified" in str(r.get("description", ""))):
            return r
        await tg.call("deleteMessage", chat_id=chat_id, message_id=msg["message_id"])
    if photo:
        return await tg.call("sendPhoto", chat_id=chat_id, photo=photo, caption=text, parse_mode="HTML", reply_markup=kb)
    return await send(chat_id, text, kb)


# ===================== Հայտարարություն =====================

def cat_label(ad: dict) -> str:
    """Բաժնի անվանումը՝ ներառյալ ձեռքով գրված ենթաբաժինը."""
    base = cats.name(ad.get("category"))
    return f"{base} › ✍️ {esc(ad['custom_cat'])}" if ad.get("custom_cat") else base


def seller_line(ad: dict) -> str:
    if ad.get("seller_type") == "shop" and ad.get("shop"):
        return f"🏪 <b>{esc(ad['shop'])}</b>\n"
    if ad.get("seller_type") == "person":
        return "👤 Մասնավոր անձ\n"
    return ""


def format_ad(ad: dict) -> str:
    from . import db
    date = fmt_date(ad.get("created_at") or "")
    cond = CONDITIONS.get(ad.get("condition") or "")
    n_photos = len(db.ad_photos(ad))
    return (
        f"{TYPES.get(ad.get('type'), '')} · {cat_label(ad)}\n"
        f"{seller_line(ad)}\n"
        f"<b>{esc(ad.get('title'))}</b>\n\n"
        f"{esc(cut(ad.get('description'), 600))}\n\n"
        + (f"🏷 <b>Վիճակ՝</b> {cond}\n" if cond else "")
        + f"💵 <b>Գին՝</b> {esc(ad.get('price'))}\n"
        + (f"🖼 {n_photos} լուսանկար\n" if n_photos > 1 else "")
        + f"📍 {esc(ad.get('location'))}\n"
        f"🆔 {ad.get('id', '—')}" + (f" · 📅 {date}" if date else "")
    )


async def send_ad(chat_id, ad: dict, kb: dict | None = None, prefix: str = "") -> dict:
    text = (prefix + "\n\n" if prefix else "") + format_ad(ad)
    if ad.get("photo"):
        return await tg.call("sendPhoto", chat_id=chat_id, photo=ad["photo"], caption=text,
                             parse_mode="HTML", reply_markup=kb)
    return await send(chat_id, text, kb)


# ===================== Ստեղնաշարեր =====================

def main_menu_kb(chat_id) -> dict:
    kb = [
        [{"text": BTN.NEW}],
        [{"text": BTN.BROWSE}, {"text": BTN.SEARCH}],
        [{"text": BTN.MY}],                       # երկար անվանում՝ ամբողջ տողով
        [{"text": BTN.INVITE}, {"text": BTN.HELP}],   # 🎁 Բոնուսներ՝ հրավեր, միավորներ, նվերներ
    ]
    if config.is_admin(chat_id):
        kb.append([{"text": BTN.ADMIN}])  # ադմինի բոլոր գործիքները՝ առանձին էջում
    return {"keyboard": kb, "resize_keyboard": True}


def admin_menu_kb() -> dict:
    return {"keyboard": [
        [{"text": BTN.MOD}, {"text": BTN.BROADCAST}],
        [{"text": BTN.GIFTS_ADMIN}, {"text": BTN.POINTS_ADMIN}],
        [{"text": BTN.FIND_USER}, {"text": BTN.CATS_ADMIN}],
        [{"text": BTN.BACKUPS}, {"text": BTN.ADMIN_HELP}],
        [{"text": BTN.BACK}],
    ], "resize_keyboard": True}


async def main_menu(chat_id, text: str) -> dict:
    return await send(chat_id, text, main_menu_kb(chat_id))


def cancel_kb() -> dict:
    return {"keyboard": [[{"text": BTN.CANCEL}]], "resize_keyboard": True}


def skip_kb(extra: list | None = None) -> dict:
    rows = [[{"text": t}] for t in (extra or [])]
    return {"keyboard": rows + [[{"text": BTN.SKIP}], [{"text": BTN.CANCEL}]], "resize_keyboard": True}


def category_kb(prefix: str, with_all: bool = False, counts: dict | None = None, parent: str | None = None) -> dict:
    def cnt(cid):
        return f" ({counts.get(cid, 0)})" if counts is not None else ""

    items = cats.children(parent) if parent else cats.top_level()
    rows = []
    for c in items:
        more = " ›" if not parent and cats.has_children(c["id"]) else ""
        rows.append([{"text": c["name"] + cnt(c["id"]) + more, "callback_data": f"{prefix}:{c['id']}"}])
    if with_all:
        rows.append([{"text": "📂 Բոլոր բաժինները" + cnt("all"), "callback_data": f"{prefix}:all"}])
    return {"inline_keyboard": rows}


def catalog_url() -> str:
    return f"{config.PUBLIC_URL}/catalog" if config.PUBLIC_URL else ""
