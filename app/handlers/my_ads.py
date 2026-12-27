"""«Իմ հայտարարությունները»՝ դիտում, խմբագրում, փակում, ջնջում."""
from .. import categories as cats
from .. import config, db
from ..texts import BTN, CONDITIONS, status_label
from ..ui import cancel_kb, catalog_url, category_kb, edit_or_send, esc, main_menu, remove_keyboard, send, send_ad, set_markup
from .new_ad import add_photo, photos_kb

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


CHAT_LIST_MAX = 5  # սրանից շատ ապրանքի դեպքում չաթում քարտերը ցույց տրվում են միայն խնդրանքով


async def show_my_ads(chat_id, force_chat: bool = False):
    mine = db.user_ads(chat_id)
    rows = []
    url = catalog_url()
    if url:
        rows.append([{"text": "📋 Կառավարել Mini App-ում", "web_app": {"url": url + "?tab=my"}}])
    rows.append([{"text": "⚙️ Վաճառողի տվյալներ և խանութի հղում", "callback_data": "prof"}])
    if not mine:
        return await send(chat_id, "Դուք դեռ ակտիվ հայտարարություններ չունեք։", {"inline_keyboard": rows})
    n_active = sum(1 for a in mine if a["status"] == "active")
    head = (f"📋 <b>Ձեր հայտարարությունները՝ {len(mine)}</b>\n✅ Ակտիվ՝ {n_active} · ⏳ Սպասող՝ {len(mine) - n_active}")
    if len(mine) > CHAT_LIST_MAX and not force_chat:
        rows.insert(1, [{"text": f"💬 Ցույց տալ չաթում ({len(mine)})", "callback_data": "myall"}])
        return await send(chat_id, head + "\n\nՇատ հայտարարություններ ունենալու դեպքում ավելի հարմար է կառավարել Mini App-ում՝ "
                                   "որոնմամբ, ֆիլտրերով և խմբագրմամբ 👇", {"inline_keyboard": rows})
    for ad in mine:
        await send_ad(chat_id, ad, owner_kb(ad["id"]), f"<b>{status_label(ad['status'])}</b>")
    await send(chat_id, head, {"inline_keyboard": rows})  # ամփոփումը և կոճակները՝ ապրանքների տակ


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
    if message_id:
        await set_markup(chat_id, message_id, owner_kb(ad_id))
    if field == "condition":
        rows = [[{"text": CONDITIONS["new"], "callback_data": f"ec:{ad_id}:new"},
                 {"text": CONDITIONS["used"], "callback_data": f"ec:{ad_id}:used"}]]
        if ad["type"] == "buy":
            rows.append([{"text": CONDITIONS["any"], "callback_data": f"ec:{ad_id}:any"}])
        rows.append([{"text": BTN.SKIP + " (չնշել)", "callback_data": f"ec:{ad_id}:skip"}])
        return await send(chat_id, "🏷 Ընտրեք նոր վիճակը՝", {"inline_keyboard": rows})
    if field == "category":
        from .new_ad import pick_kb
        return await send(chat_id, "📂 Ընտրեք նոր բաժինը՝", pick_kb(f"ecat:{ad_id}", custom_cb=f"ecatx:{ad_id}:root"))
    db.set_state(chat_id, {"step": "edit", "ad_id": ad_id, "field": field})
    if field == "photo":
        kb = ([[{"text": BTN.REMOVE_PHOTO}]] if ad["photo"] else []) + [[{"text": BTN.CANCEL}]]
        return await send(chat_id, f"📷 Ուղարկեք նոր լուսանկարները (մինչև {db.MAX_PHOTOS}, կարող եք միանգամից)։ "
                                   "Դրանք կփոխարինեն ներկայիսներին։"
                          + (f"\nԿամ սեղմեք «{BTN.REMOVE_PHOTO}»։" if ad["photo"] else ""),
                          {"keyboard": kb, "resize_keyboard": True})
    return await send(chat_id, f"{EDIT_FIELDS[field][0]}\n\nՆերկայիս արժեքը՝\n<code>{esc(ad[field])}</code>\n\nԳրեք նոր արժեքը՝",
                      cancel_kb())


async def on_edit_category(chat_id, message_id, ad_id: str, cid: str):
    ad = get_own_ad(ad_id, chat_id)
    if not ad:
        return await send(chat_id, "Հայտարարությունը չի գտնվել։")
    from .new_ad import pick_kb
    if cid == "root":
        return await edit_or_send(chat_id, message_id, "📂 Ընտրեք նոր բաժինը՝",
                                  pick_kb(f"ecat:{ad_id}", custom_cb=f"ecatx:{ad_id}:root"))
    if cats.has_children(cid):
        return await edit_or_send(chat_id, message_id, f"<b>{esc(cats.name(cid))}</b>\n\nԸնտրեք ենթաբաժինը՝",
                                  pick_kb(f"ecat:{ad_id}", cid, custom_cb=f"ecatx:{ad_id}:{cid}", back_cb=f"ecat:{ad_id}:root"))
    if not cats.is_active(cid):
        return await send(chat_id, "Այս բաժինը հասանելի չէ։")
    await remove_keyboard(chat_id, message_id)
    return await save_edit(chat_id, ad, "category", cid)


async def on_edit_custom_category(chat_id, message_id, ad_id: str, parent: str):
    ad = get_own_ad(ad_id, chat_id)
    if not ad:
        return await send(chat_id, "Հայտարարությունը չի գտնվել։")
    await remove_keyboard(chat_id, message_id)
    db.set_state(chat_id, {"step": "edit", "ad_id": ad_id, "field": "custom_cat",
                           "parent": parent if parent != "root" and cats.get(parent) else "other"})
    return await send(chat_id, "✍️ Գրեք բաժնի անվանումը (օր.՝ «Ձկնորսական պարագաներ»)՝", cancel_kb())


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
    field = state["field"]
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
    elif field == "custom_cat":
        if not 2 <= len(text) <= 40:
            return await send(chat_id, "Բաժնի անվանումը պետք է լինի 2–40 նիշ։ Փորձեք կրկին՝")
        db.clear_state(chat_id)
        return await save_edit(chat_id, ad, "category", state.get("parent") or "other", custom=text)
    elif field == "photo":
        if msg.get("photo"):
            return await add_photo(chat_id, msg, state, state)
        if text == BTN.REMOVE_PHOTO:
            state["photo_list"] = []
        elif not (text == BTN.DONE and state.get("photo_list")):
            return await send(chat_id, "Ուղարկեք լուսանկար" + (f" կամ սեղմեք «{BTN.REMOVE_PHOTO}»" if ad["photo"] else "") + "։",
                              photos_kb(len(state.get("photo_list") or [])))
        db.clear_state(chat_id)
        return await save_edit(chat_id, ad, "photo", state.get("photo_list") or [])
    else:
        db.clear_state(chat_id)
        return await main_menu(chat_id, "Ընտրեք գործողություն 👇")
    db.clear_state(chat_id)
    return await save_edit(chat_id, ad, field, text)


async def save_edit(chat_id, ad: dict, field: str, value, custom: str = ""):
    """Բովանդակության փոփոխությունը (անվանում, նկարագրություն, բաժին, լուսանկար) կրկին
    ուղարկվում է մոդերացիայի, եթե այն միացված է։ Գինը, վայրը և վիճակը փոխվում են անմիջապես։"""
    from .moderation import notify_admins
    fields = db.photo_fields(value) if field == "photo" else {field: value}
    if field == "category":
        fields["custom_cat"] = custom  # ցանկից ընտրելիս ձեռքով գրվածը մաքրվում է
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


# ===================== Mini App-ի համար =====================

LIMITS = {"title": (3, 100), "description": (5, 700), "price": (1, 50), "location": (1, 60)}


def needs_moderation(user_id) -> bool:
    return bool(config.ADMIN_IDS) and not config.is_admin(user_id)


def web_owned(ad_id, user_id) -> dict | None:
    ad = db.get_ad(ad_id)
    if not ad or str(ad["user_id"]) != str(user_id) or ad["status"] == "deleted":
        return None
    return ad


async def web_edit(user_id, ad_id, changes: dict) -> tuple[dict | None, str]:
    """Խմբագրում Mini App-ից։ Վերադարձնում է (թարմացված հայտարարություն, սխալ)."""
    from .moderation import notify_admins
    ad = web_owned(ad_id, user_id)
    if not ad:
        return None, "Հայտարարությունը չի գտնվել։"
    fields = {}
    for k, (lo, hi) in LIMITS.items():
        if k in changes:
            v = str(changes[k] or "").strip()
            if not lo <= len(v) <= hi:
                names = {"title": "Անվանումը", "description": "Նկարագրությունը", "price": "Գինը", "location": "Վայրը"}
                return None, f"{names[k]} պետք է լինի {lo}–{hi} նիշ։"
            if v != (ad[k] or ""):
                fields[k] = v
    if "condition" in changes:
        v = changes["condition"] if changes["condition"] in CONDITIONS else ""
        if v != (ad["condition"] or ""):
            fields["condition"] = v
    if "category" in changes and changes["category"] != ad["category"]:
        c = str(changes["category"])
        if not cats.is_active(c) or cats.has_children(c):
            return None, "Ընտրեք ակտիվ բաժին (ենթաբաժին)։"
        fields["category"] = c
        fields["custom_cat"] = ""
    if not fields:
        return ad, ""
    remod = any(EDIT_FIELDS[f][1] for f in fields) and needs_moderation(user_id) and ad["status"] in ("active", "pending")
    if remod:
        fields["status"] = "pending"
    db.update_ad(ad_id, **fields)
    if remod:
        await notify_admins(ad_id, edited=True)
    return db.get_ad(ad_id), ""


async def web_status(user_id, ad_id, action: str) -> tuple[dict | None, str]:
    from .moderation import notify_admins
    ad = web_owned(ad_id, user_id)
    if not ad:
        return None, "Հայտարարությունը չի գտնվել։"
    if action == "sold":
        if ad["status"] not in ("active", "pending"):
            return None, "Այս հայտարարությունն արդեն փակված է։"
        db.update_ad(ad_id, status="closed")
    elif action == "delete":
        db.update_ad(ad_id, status="deleted")
    elif action == "reopen":
        if ad["status"] not in ("closed", "rejected"):
            return None, "Հայտարարությունն արդեն ակտիվ է։"
        new = "pending" if needs_moderation(user_id) else "active"
        db.update_ad(ad_id, status=new)
        if new == "pending":
            await notify_admins(ad_id, edited=True)
    else:
        return None, "Անհայտ գործողություն։"
    return db.get_ad(ad_id), ""
