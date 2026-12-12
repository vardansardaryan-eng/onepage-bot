"""«Իմ ապրանքները»՝ դիտում, խմբագրում, փակում, ջնջում."""
from .. import categories as cats
from .. import config, db
from ..texts import BTN, CONDITIONS, status_label
from ..ui import cancel_kb, category_kb, edit_or_send, esc, main_menu, remove_keyboard, send, send_ad, set_markup
from .new_ad import pick_thumb

EDIT_FIELDS = {
    # դաշտ: (կոճակ, կրկին մոդերացիա է պետք)
    "title": ("📝 Անվանում", True),
    "description": ("📄 Նկարագրություն", True),
    "price": ("💵 Գին", False),
    "location": ("📍 Վայր", False),
    "condition": ("🏷 Վիճակ", False),
    "category": ("📂 Բաժին", True),
    "photo": ("📷 Լուսանկար", True),
}


def owner_kb(ad_id: str) -> dict:
    return {"inline_keyboard": [
        [{"text": "✏️ Խմբագրել", "callback_data": f"ed:{ad_id}"}],
        [{"text": "✅ Վաճառված", "callback_data": f"sold:{ad_id}"},
         {"text": "🗑 Ջնջել", "callback_data": f"del:{ad_id}"}],
    ]}


def get_own_ad(ad_id, user_id) -> dict | None:
    ad = db.get_ad(ad_id)
    if not ad or str(ad["user_id"]) != str(user_id) or ad["status"] not in ("active", "pending"):
        return None
    return ad


async def show_my_ads(chat_id):
    mine = db.user_ads(chat_id)
    prof_kb = {"inline_keyboard": [[{"text": "⚙️ Վաճառողի տվյալներ և խանութի հղում", "callback_data": "prof"}]]}
    if not mine:
        return await send(chat_id, "Դուք դեռ ակտիվ հայտարարություններ չունեք։", prof_kb)
    await send(chat_id, f"📋 Ձեր հայտարարությունները ({len(mine)})՝", prof_kb)
    for ad in mine:
        await send_ad(chat_id, ad, owner_kb(ad["id"]), f"<b>{status_label(ad['status'])}</b>")


async def close_or_delete(chat_id, message_id, ad_id: str, action: str):
    ad = get_own_ad(ad_id, chat_id)
    await remove_keyboard(chat_id, message_id)
    if not ad:
        return await send(chat_id, "Չհաջողվեց թարմացնել։")
    db.update_ad(ad_id, status="closed" if action == "sold" else "deleted")
    return await send(chat_id, "✅ Նշված է որպես փակված։" if action == "sold" else "🗑 Հայտարարությունը ջնջված է։")


def edit_menu_kb(ad_id: str) -> dict:
    def b(f):
        return {"text": EDIT_FIELDS[f][0], "callback_data": f"ef:{ad_id}:{f}"}
    return {"inline_keyboard": [
        [b("title"), b("description")], [b("price"), b("location")], [b("condition"), b("category")],
        [b("photo")], [{"text": "⬅️ Հետ", "callback_data": f"edback:{ad_id}"}],
    ]}


async def open_edit_menu(chat_id, message_id, ad_id):
    if not get_own_ad(ad_id, chat_id):
        return await send(chat_id, "Հայտարարությունը չի գտնվել կամ այլևս ակտիվ չէ։")
    return await set_markup(chat_id, message_id, edit_menu_kb(ad_id))


async def edit_back(chat_id, message_id, ad_id):
    db.clear_state(chat_id)
    return await set_markup(chat_id, message_id, owner_kb(ad_id))


async def start_edit_field(chat_id, message_id, ad_id: str, field: str):
    ad = get_own_ad(ad_id, chat_id)
    if not ad or field not in EDIT_FIELDS:
        return await send(chat_id, "Հայտարարությունը չի գտնվել կամ այլևս ակտիվ չէ։")
    await set_markup(chat_id, message_id, owner_kb(ad_id))
    if field == "condition":
        rows = [[{"text": CONDITIONS["new"], "callback_data": f"ec:{ad_id}:new"},
                 {"text": CONDITIONS["used"], "callback_data": f"ec:{ad_id}:used"}]]
        if ad["type"] == "buy":
            rows.append([{"text": CONDITIONS["any"], "callback_data": f"ec:{ad_id}:any"}])
        rows.append([{"text": BTN.SKIP + " (չնշել)", "callback_data": f"ec:{ad_id}:skip"}])
        return await send(chat_id, "🏷 Ընտրեք նոր վիճակը՝", {"inline_keyboard": rows})
    if field == "category":
        return await send(chat_id, "📂 Ընտրեք նոր բաժինը՝", category_kb(f"ecat:{ad_id}"))
    db.set_state(chat_id, {"step": "edit", "ad_id": ad_id, "field": field})
    if field == "photo":
        kb = ([[{"text": BTN.REMOVE_PHOTO}]] if ad["photo"] else []) + [[{"text": BTN.CANCEL}]]
        return await send(chat_id, "📷 Ուղարկեք նոր լուսանկարը" + (" կամ հեռացրեք ներկայիսը" if ad["photo"] else "") + "՝",
                          {"keyboard": kb, "resize_keyboard": True})
    return await send(chat_id, f"{EDIT_FIELDS[field][0]}\n\nՆերկայիս արժեքը՝\n<code>{esc(ad[field])}</code>\n\nԳրեք նոր արժեքը՝",
                      cancel_kb())


async def on_edit_category(chat_id, message_id, ad_id: str, cid: str):
    ad = get_own_ad(ad_id, chat_id)
    if not ad:
        return await send(chat_id, "Հայտարարությունը չի գտնվել։")
    if cid == "root":
        return await edit_or_send(chat_id, message_id, "📂 Ընտրեք նոր բաժինը՝", category_kb(f"ecat:{ad_id}"))
    if cats.has_children(cid):
        kb = category_kb(f"ecat:{ad_id}", parent=cid)
        kb["inline_keyboard"].append([{"text": "⬅️ Հետ", "callback_data": f"ecat:{ad_id}:root"}])
        return await edit_or_send(chat_id, message_id, f"<b>{esc(cats.name(cid))}</b>\n\nԸնտրեք ենթաբաժինը՝", kb)
    if not cats.is_active(cid):
        return await send(chat_id, "Այս բաժինը հասանելի չէ։")
    await remove_keyboard(chat_id, message_id)
    return await save_edit(chat_id, ad, "category", cid)


async def on_edit_condition(chat_id, message_id, ad_id: str, cond: str):
    ad = get_own_ad(ad_id, chat_id)
    if not ad:
        return await send(chat_id, "Հայտարարությունը չի գտնվել։")
    await remove_keyboard(chat_id, message_id)
    return await save_edit(chat_id, ad, "condition", cond if cond in CONDITIONS else "")


async def handle_edit_input(chat_id, msg: dict, state: dict):
    ad = get_own_ad(state["ad_id"], chat_id)
    if not ad:
        db.clear_state(chat_id)
        return await main_menu(chat_id, "Հայտարարությունը չի գտնվել։")
    text = (msg.get("text") or "").strip()
    field, thumb = state["field"], ""
    if field == "title":
        if not 3 <= len(text) <= 100:
            return await send(chat_id, "Անվանումը պետք է լինի 3–100 նիշ։ Փորձեք կրկին՝")
    elif field == "description":
        if not 5 <= len(text) <= 700:
            return await send(chat_id, "Նկարագրությունը պետք է լինի 5–700 նիշ։ Փորձեք կրկին՝")
    elif field == "price":
        if not text or len(text) > 50:
            return await send(chat_id, "Գինը նշեք մինչև 50 նիշով։")
    elif field == "location":
        if not text or len(text) > 60:
            return await send(chat_id, "Վայրը նշեք մինչև 60 նիշով։")
    elif field == "photo":
        if msg.get("photo"):
            text, thumb = msg["photo"][-1]["file_id"], pick_thumb(msg["photo"])
        elif text == BTN.REMOVE_PHOTO:
            text = ""
        else:
            return await send(chat_id, "Ուղարկեք լուսանկար" + (f" կամ սեղմեք «{BTN.REMOVE_PHOTO}»" if ad["photo"] else "") + "։")
    else:
        db.clear_state(chat_id)
        return await main_menu(chat_id, "Ընտրեք գործողություն 👇")
    db.clear_state(chat_id)
    return await save_edit(chat_id, ad, field, text, thumb)


async def save_edit(chat_id, ad: dict, field: str, value: str, thumb: str = ""):
    """Բովանդակության փոփոխությունը (անվանում, նկարագրություն, բաժին, լուսանկար) կրկին
    ուղարկվում է մոդերացիայի, եթե այն միացված է։ Գինը, վայրը և վիճակը փոխվում են անմիջապես։"""
    from .moderation import notify_admins
    fields = {field: value}
    if field == "photo":
        fields["thumb"] = thumb
    needs_mod = EDIT_FIELDS[field][1] and bool(config.ADMIN_IDS) and not config.is_admin(chat_id)
    if needs_mod:
        fields["status"] = "pending"
    db.update_ad(ad["id"], **fields)
    if needs_mod:
        await notify_admins(ad["id"], edited=True)
        await main_menu(chat_id, "✅ Փոփոխությունը պահպանված է։\n"
                                 "⏳ Հայտարարությունը կրկին ուղարկվել է մոդերացիայի և կհրապարակվի հաստատումից հետո։")
    else:
        await main_menu(chat_id, "✅ Փոփոխությունը պահպանված է։")
    updated = db.get_ad(ad["id"])
    return await send_ad(chat_id, updated, owner_kb(updated["id"]))
