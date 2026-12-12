"""Նոր հայտարարության տեղադրում."""
from .. import categories as cats
from .. import config, db
from ..texts import BTN, CONDITIONS, TYPES
from ..ui import cancel_kb, category_kb, edit_or_send, esc, main_menu, remove_keyboard, send, send_ad
from .profile import ask_seller_type, get_profile


def pick_thumb(sizes: list) -> str:
    """Ամենափոքր նկարը, որի լայնությունը ≥ 320px (կատալոգի համար)."""
    for s in sizes or []:
        if s.get("width", 0) >= 320:
            return s["file_id"]
    return sizes[-1]["file_id"] if sizes else ""


async def start_new_ad(chat_id):
    if not get_profile(chat_id)["type"]:
        return await ask_seller_type(chat_id, "newad")
    db.set_state(chat_id, {"step": "type", "data": {}})
    await send(chat_id, "Նոր հայտարարություն 📝", cancel_kb())
    return await send(chat_id, "Ի՞նչ եք ուզում անել՝", {"inline_keyboard": [
        [{"text": "💰 Վաճառել", "callback_data": "nt:sell"}],
        [{"text": "🛒 Գնել (գնման հայտ)", "callback_data": "nt:buy"}],
    ]})


async def on_type(chat_id, message_id, ad_type: str):
    if ad_type not in TYPES:
        return
    db.set_state(chat_id, {"step": "category", "data": {"type": ad_type}})
    return await edit_or_send(chat_id, message_id, "Ընտրեք բաժինը՝", category_kb("nc"))


async def on_category(chat_id, message_id, cid: str):
    st = db.get_state(chat_id)
    if not st or "data" not in st:
        return await start_new_ad(chat_id)
    if cid == "root":
        return await edit_or_send(chat_id, message_id, "Ընտրեք բաժինը՝", category_kb("nc"))
    if cats.has_children(cid):
        kb = category_kb("nc", parent=cid)
        kb["inline_keyboard"].append([{"text": "⬅️ Հետ", "callback_data": "nc:root"}])
        return await edit_or_send(chat_id, message_id, f"<b>{esc(cats.name(cid))}</b>\n\nԸնտրեք ենթաբաժինը՝", kb)
    if not cats.is_active(cid):
        return await edit_or_send(chat_id, message_id, "Այս բաժինն այլևս հասանելի չէ։ Ընտրեք այլ բաժին՝", category_kb("nc"))
    st["data"]["category"] = cid
    st["step"] = "condition"
    db.set_state(chat_id, st)
    rows = [[{"text": CONDITIONS["new"], "callback_data": "nd:new"},
             {"text": CONDITIONS["used"], "callback_data": "nd:used"}]]
    if st["data"]["type"] == "buy":
        rows.append([{"text": CONDITIONS["any"], "callback_data": "nd:any"}])
    rows.append([{"text": BTN.SKIP, "callback_data": "nd:skip"}])
    q = "Ապրանքի ցանկալի վիճակը՝" if st["data"]["type"] == "buy" else "Ապրանքի վիճակը՝"
    return await edit_or_send(chat_id, message_id, f"{TYPES[st['data']['type']]} · {cats.name(cid)}\n\n{q}",
                              {"inline_keyboard": rows})


async def on_condition(chat_id, message_id, cond: str):
    st = db.get_state(chat_id)
    if not st or not st.get("data", {}).get("category"):
        return await start_new_ad(chat_id)
    st["data"]["condition"] = cond if cond in CONDITIONS else ""
    st["step"] = "title"
    db.set_state(chat_id, st)
    d = st["data"]
    await edit_or_send(chat_id, message_id, f"{TYPES[d['type']]} · {cats.name(d['category'])}"
                       + (f" · {CONDITIONS[d['condition']]}" if d["condition"] else ""))
    return await send(chat_id, "✏️ Գրեք ապրանքի անվանումը (օր.՝ «iPhone 13, 128GB» կամ «Արծաթե ականջօղեր»)՝", cancel_kb())


async def on_text_step(chat_id, msg: dict, state: dict):
    """Տեքստային քայլեր՝ անվանում, նկարագրություն, գին, վայր, լուսանկար."""
    text = (msg.get("text") or "").strip()
    step, d = state["step"], state["data"]
    if step == "title":
        if not 3 <= len(text) <= 100:
            return await send(chat_id, "Վերնագիրը պետք է լինի 3–100 նիշ։ Փորձեք կրկին։")
        d["title"], state["step"] = text, "desc"
        db.set_state(chat_id, state)
        return await send(chat_id, "📝 Գրեք նկարագրություն (բնութագրեր, չափս, գույն, երաշխիք, առաքում և այլն)՝", cancel_kb())
    if step == "desc":
        if not 5 <= len(text) <= 700:
            return await send(chat_id, "Նկարագրությունը պետք է լինի 5–700 նիշ։ Փորձեք կրկին։")
        d["description"], state["step"] = text, "price"
        db.set_state(chat_id, state)
        return await send(chat_id, "💵 Նշեք գինը (օր.՝ 45 000 ֏ կամ «Պայմանագրային»)՝", cancel_kb())
    if step == "price":
        if not text or len(text) > 50:
            return await send(chat_id, "Գինը նշեք մինչև 50 նիշով։")
        d["price"], state["step"] = text, "location"
        db.set_state(chat_id, state)
        return await send(chat_id, "📍 Նշեք քաղաքը / թաղամասը՝", cancel_kb())
    if step == "location":
        if not text or len(text) > 60:
            return await send(chat_id, "Վայրը նշեք մինչև 60 նիշով։")
        d["location"], state["step"] = text, "photo"
        db.set_state(chat_id, state)
        return await send(chat_id, "📷 Ուղարկեք մեկ լուսանկար կամ սեղմեք «Բաց թողնել»։",
                          {"keyboard": [[{"text": BTN.SKIP}], [{"text": BTN.CANCEL}]], "resize_keyboard": True})
    if step == "photo":
        if msg.get("photo"):
            d["photo"] = msg["photo"][-1]["file_id"]
            d["thumb"] = pick_thumb(msg["photo"])
        elif text == BTN.SKIP:
            d["photo"] = d["thumb"] = ""
        else:
            return await send(chat_id, "Ուղարկեք լուսանկար կամ սեղմեք «Բաց թողնել»։")
        state["step"] = "confirm"
        db.set_state(chat_id, state)
        return await show_preview(chat_id, d)


async def show_preview(chat_id, d: dict):
    prof = get_profile(chat_id)
    ad = dict(d, id="—", created_at=db.now_iso(), seller_type=prof["type"], shop=prof["shop"])
    await send(chat_id, "👀 Ահա թե ինչպես կերևա ձեր հայտարարությունը՝", {"remove_keyboard": True})
    return await send_ad(chat_id, ad, {"inline_keyboard": [[
        {"text": "✅ Հրապարակել", "callback_data": "publish"},
        {"text": "❌ Չեղարկել", "callback_data": "discard"},
    ]]})


async def publish(chat_id, frm: dict, message_id):
    from .moderation import notify_admins
    st = db.get_state(chat_id)
    if not st or st.get("step") != "confirm":
        return await send(chat_id, "Սեսիան ավարտվել է, սկսեք նորից։")
    d = st["data"]
    prof = get_profile(chat_id)
    needs_mod = bool(config.ADMIN_IDS) and not config.is_admin(chat_id)
    ad_id = db.insert_ad({
        "user_id": chat_id, "username": frm.get("username") or "", "name": frm.get("first_name") or "",
        "type": d["type"], "category": d["category"], "title": d["title"], "description": d["description"],
        "price": d["price"], "location": d["location"], "photo": d.get("photo", ""), "thumb": d.get("thumb", ""),
        "condition": d.get("condition", ""), "status": "pending" if needs_mod else "active",
        "seller_type": prof["type"], "shop": prof["shop"],
    })
    db.clear_state(chat_id)
    await remove_keyboard(chat_id, message_id)
    if needs_mod:
        await notify_admins(ad_id)
        return await main_menu(chat_id, "⏳ Հայտարարությունն ուղարկված է մոդերացիայի։\n"
                                        "Հաստատվելուց հետո այն կհրապարակվի, և դուք ծանուցում կստանաք։\n🆔 " + ad_id)
    return await main_menu(chat_id, "✅ Հայտարարությունը հրապարակված է։\n🆔 " + ad_id)


async def discard(chat_id, message_id):
    db.clear_state(chat_id)
    await remove_keyboard(chat_id, message_id)
    return await main_menu(chat_id, "Հայտարարությունը չեղարկված է։")
