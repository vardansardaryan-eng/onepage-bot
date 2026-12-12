"""Վաճառողի պրոֆիլ (խանութ / մասնավոր անձ) և խանութի էջ."""
import re

from .. import db, tg
from ..texts import BTN
from ..ui import esc, main_menu, remove_keyboard, send


async def bot_username() -> str:
    u = db.kv_get("bot_username")
    if not u:
        me = await tg.call("getMe")
        if me.get("ok"):
            u = me["result"]["username"]
            db.kv_set("bot_username", u)
    return u or ""


def get_profile(user_id) -> dict:
    u = db.get_user(user_id) or {}
    return {"type": u.get("seller_type") or "", "shop": u.get("shop") or ""}


def set_profile(user_id, ptype: str, shop: str) -> None:
    db.ex("UPDATE users SET seller_type=?, shop=? WHERE id=?", ptype, shop, int(user_id))
    # թարմացնել նաև վաճառողի բոլոր հայտարարությունները
    db.ex("UPDATE ads SET seller_type=?, shop=? WHERE user_id=?", ptype, shop, int(user_id))


async def ask_seller_type(chat_id, nxt: str):
    """nxt: 'newad' (հետո շարունակել նոր հայտարարությունը) կամ 'profile'."""
    db.set_state(chat_id, {"step": "profile_type", "next": nxt})
    pre = "Նախքան առաջին հայտարարությունը՝ մի փոքր ձեր մասին։\n\n" if nxt == "newad" else ""
    return await send(chat_id, pre + "Ո՞վ է վաճառողը՝", {"inline_keyboard": [
        [{"text": "🏪 Խանութ / բրենդ", "callback_data": f"pt:shop:{nxt}"}],
        [{"text": "👤 Մասնավոր անձ", "callback_data": f"pt:person:{nxt}"}],
    ]})


async def choose_seller_type(chat_id, frm: dict, ptype: str, nxt: str, message_id):
    await remove_keyboard(chat_id, message_id)
    if ptype == "person":
        set_profile(chat_id, "person", "")
        return await after_profile(chat_id, nxt)
    db.set_state(chat_id, {"step": "profile_name", "next": nxt})
    kb = []
    if frm.get("username"):
        kb.append([{"text": "@" + frm["username"]}])
    kb.append([{"text": BTN.CANCEL}])
    return await send(
        chat_id,
        "🏪 Գրեք խանութի բրենդային անվանումը։\n\n"
        "Կարող եք նշել ձեր կամ խանութի Telegram username-ը (օր.՝ <code>@my_shop</code>)՝ այդ դեպքում "
        "գնորդները կկարողանան անմիջապես սեղմել դրա վրա։"
        + ("\n\nԿամ սեղմեք ներքևի կոճակը՝ ձեր username-ն օգտագործելու համար։" if frm.get("username") else ""),
        {"keyboard": kb, "resize_keyboard": True},
    )


async def save_shop_name(chat_id, text: str, state: dict):
    name = (text or "").strip()
    if not 2 <= len(name) <= 40:
        return await send(chat_id, "Անվանումը պետք է լինի 2–40 նիշ։ Փորձեք կրկին՝")
    if name.startswith("@") and not re.fullmatch(r"@[A-Za-z0-9_]{5,32}", name):
        return await send(chat_id, "Telegram username-ը պետք է լինի 5–32 լատինատառ, թիվ կամ _ (օր.՝ @my_shop)։ Փորձեք կրկին՝")
    set_profile(chat_id, "shop", name)
    return await after_profile(chat_id, state.get("next"))


async def after_profile(chat_id, nxt):
    db.clear_state(chat_id)
    if nxt == "newad":
        from .new_ad import start_new_ad
        return await start_new_ad(chat_id)
    return await show_profile(chat_id)


async def show_profile(chat_id):
    prof = get_profile(chat_id)
    if not prof["type"]:
        return await ask_seller_type(chat_id, "profile")
    count = len(db.user_ads(chat_id, ("active",)))
    link = f"https://t.me/{await bot_username()}?start=s{chat_id}"
    shop = prof["type"] == "shop"
    await main_menu(chat_id,
                    "⚙️ <b>Վաճառողի տվյալներ</b>\n\n"
                    + (f"🏪 Խանութ՝ <b>{esc(prof['shop'])}</b>" if shop else "👤 Մասնավոր անձ") + "\n"
                    f"📦 Ակտիվ հայտարարություններ՝ {count}\n\n"
                    f"🔗 Ձեր {'խանութի' if shop else 'էջի'} հղումը (տարածեք սոցցանցերում)՝\n{link}")
    return await send(chat_id, "Փոխե՞լ տվյալները՝", {"inline_keyboard": [[{"text": "✏️ Փոխել", "callback_data": "profedit"}]]})
