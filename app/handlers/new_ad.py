"""Նոր հայտարարության տեղադրում."""
from .. import categories as cats
from .. import config, db
from ..texts import BTN, CONDITIONS, RENT_TYPES, TYPE_ACTIONS, TYPES
from ..ui import cancel_kb, category_kb, edit_or_send, esc, main_menu, remove_keyboard, send, send_ad
from .profile import ask_seller_type, get_profile


def photos_kb(n: int) -> dict:
    first = [{"text": BTN.DONE}] if n else [{"text": BTN.SKIP}]
    return {"keyboard": [first, [{"text": BTN.CANCEL}]], "resize_keyboard": True}


async def add_photo(chat_id, msg: dict, state: dict, holder: dict):
    """Ավելացնում է լուսանկարը holder["photo_list"]-ում։ Ալբոմի դեպքում պատասխանում է միայն մեկ անգամ."""
    photos = holder.setdefault("photo_list", [])
    if len(photos) < db.MAX_PHOTOS:
        photos.append({"f": msg["photo"][-1]["file_id"], "t": pick_thumb(msg["photo"])})
    gid = msg.get("media_group_id") or ""
    first_of_album = not gid or state.get("album") != gid
    state["album"] = gid
    db.set_state(chat_id, state)
    if not first_of_album:
        return None
    if len(photos) >= db.MAX_PHOTOS:
        note = f"📷 Ավելացված է առավելագույնը՝ {db.MAX_PHOTOS} լուսանկար։ Սեղմեք «{BTN.DONE}»։"
    elif gid:
        note = f"📷 Լուսանկարները ստացվեցին։ Կարող եք ուղարկել ևս (մինչև {db.MAX_PHOTOS}) կամ սեղմել «{BTN.DONE}»։"
    else:
        note = f"📷 Ավելացված է՝ {len(photos)}։ Ուղարկեք ևս (մինչև {db.MAX_PHOTOS}) կամ սեղմեք «{BTN.DONE}»։"
    return await send(chat_id, note, photos_kb(len(photos)))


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
        [{"text": TYPE_ACTIONS["sell"], "callback_data": "nt:sell"}, {"text": TYPE_ACTIONS["buy"], "callback_data": "nt:buy"}],
        [{"text": TYPE_ACTIONS["rent"], "callback_data": "nt:rent"}, {"text": TYPE_ACTIONS["rentw"], "callback_data": "nt:rentw"}],
    ]})


CUSTOM_BTN = "✍️ Իմ բաժինը չկա՝ գրել ձեռքով"
CUSTOM_SUB_BTN = "✍️ Այլ՝ գրել ձեռքով"


def pick_kb(prefix: str, parent: str | None = None, custom_cb: str | None = None, back_cb: str | None = None) -> dict:
    """Բաժնի ընտրություն + «գրել ձեռքով» + «հետ»."""
    kb = category_kb(prefix, parent=parent)
    if custom_cb:
        kb["inline_keyboard"].append([{"text": CUSTOM_SUB_BTN if parent else CUSTOM_BTN, "callback_data": custom_cb}])
    if back_cb:
        kb["inline_keyboard"].append([{"text": "⬅️ Հետ", "callback_data": back_cb}])
    return kb


async def on_type(chat_id, message_id, ad_type: str):
    if ad_type not in TYPES:
        return
    db.set_state(chat_id, {"step": "category", "data": {"type": ad_type}})
    return await edit_or_send(chat_id, message_id, f"{TYPES[ad_type]}\n\nԸնտրեք բաժինը՝", pick_kb("nc", custom_cb="ncx:root"))


async def on_category(chat_id, message_id, cid: str):
    st = db.get_state(chat_id)
    if not st or "data" not in st:
        return await start_new_ad(chat_id)
    if cid == "root":
        return await edit_or_send(chat_id, message_id, "Ընտրեք բաժինը՝", pick_kb("nc", custom_cb="ncx:root"))
    if cats.has_children(cid):
        return await edit_or_send(chat_id, message_id, f"<b>{esc(cats.name(cid))}</b>\n\nԸնտրեք ենթաբաժինը՝",
                                  pick_kb("nc", cid, custom_cb=f"ncx:{cid}", back_cb="nc:root"))
    if not cats.is_active(cid):
        return await edit_or_send(chat_id, message_id, "Այս բաժինն այլևս հասանելի չէ։ Ընտրեք այլ բաժին՝",
                                  pick_kb("nc", custom_cb="ncx:root"))
    st["data"]["category"] = cid
    st["data"]["custom_cat"] = ""
    return await ask_condition(chat_id, message_id, st)


async def on_custom_category(chat_id, message_id, parent: str):
    """«Գրել ձեռքով»՝ երբ ցանկում չկա համապատասխան բաժին/ենթաբաժին."""
    st = db.get_state(chat_id)
    if not st or "data" not in st:
        return await start_new_ad(chat_id)
    st["data"]["category"] = parent if parent != "root" and cats.get(parent) else "other"
    st["step"] = "custom_cat"
    db.set_state(chat_id, st)
    where = f" «{cats.name(parent)}» բաժնում" if parent != "root" and cats.get(parent) else ""
    await edit_or_send(chat_id, message_id, f"✍️ Ձեռքով բաժին{where}")
    return await send(chat_id, "Գրեք, թե ինչ բաժնի է վերաբերում ձեր հայտարարությունը "
                               "(օր.՝ «Ձկնորսական պարագաներ», «Ծննդյան տորթեր»)՝\n\n"
                               "ℹ️ Ադմինը կարող է այն ավելացնել որպես նոր բաժին բոլորի համար։", cancel_kb())


async def on_custom_text(chat_id, text: str, state: dict):
    name = (text or "").strip()
    if not 2 <= len(name) <= 40:
        return await send(chat_id, "Բաժնի անվանումը պետք է լինի 2–40 նիշ։ Փորձեք կրկին՝")
    state["data"]["custom_cat"] = name
    return await ask_condition(chat_id, None, state)


async def ask_condition(chat_id, message_id, st: dict):
    d = st["data"]
    label = cats.name(d["category"]) + (f" › ✍️ {esc(d['custom_cat'])}" if d.get("custom_cat") else "")
    if d["type"] in RENT_TYPES:  # վարձակալության դեպքում վիճակը չենք հարցնում
        d["condition"] = ""
        st["step"] = "title"
        db.set_state(chat_id, st)
        await edit_or_send(chat_id, message_id, f"{TYPES[d['type']]} · {label}")
        return await send(chat_id, "✏️ Գրեք վերնագիրը (օր.՝ «2 սենյականոց բնակարան Կենտրոնում» կամ «Toyota Camry, 2018»)՝",
                          cancel_kb())
    st["step"] = "condition"
    db.set_state(chat_id, st)
    rows = [[{"text": CONDITIONS["new"], "callback_data": "nd:new"},
             {"text": CONDITIONS["used"], "callback_data": "nd:used"}]]
    if st["data"]["type"] == "buy":
        rows.append([{"text": CONDITIONS["any"], "callback_data": "nd:any"}])
    rows.append([{"text": BTN.SKIP, "callback_data": "nd:skip"}])
    q = "Ցանկալի վիճակը՝" if d["type"] == "buy" else "Նո՞ր է, թե՞ օգտագործված (կարող եք բաց թողնել)՝"
    return await edit_or_send(chat_id, message_id, f"{TYPES[d['type']]} · {label}\n\n{q}", {"inline_keyboard": rows})


async def on_condition(chat_id, message_id, cond: str):
    st = db.get_state(chat_id)
    if not st or not st.get("data", {}).get("category"):
        return await start_new_ad(chat_id)
    st["data"]["condition"] = cond if cond in CONDITIONS else ""
    st["step"] = "title"
    db.set_state(chat_id, st)
    d = st["data"]
    label = cats.name(d["category"]) + (f" › ✍️ {esc(d['custom_cat'])}" if d.get("custom_cat") else "")
    await edit_or_send(chat_id, message_id, f"{TYPES[d['type']]} · {label}"
                       + (f" · {CONDITIONS[d['condition']]}" if d["condition"] else ""))
    return await send(chat_id, "✏️ Գրեք վերնագիրը (օր.՝ «iPhone 13, 128GB», «Արծաթե ականջօղեր», «Էլեկտրիկի ծառայություններ»)՝", cancel_kb())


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
        prompt = {
            "rent": "💵 Նշեք վարձավճարը (օր.՝ «ամսական 250 000 ֏», «օրական 20 000 ֏»)՝",
            "rentw": "💵 Նշեք ձեր բյուջեն (օր.՝ «մինչև 200 000 ֏ ամսական»)՝",
            "buy": "💵 Նշեք ձեր բյուջեն (օր.՝ «մինչև 300 000 ֏» կամ «Պայմանագրային»)՝",
        }.get(d["type"], "💵 Նշեք գինը (օր.՝ 45 000 ֏ կամ «Պայմանագրային»)՝")
        return await send(chat_id, prompt, cancel_kb())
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
        return await send(chat_id, f"📷 Ուղարկեք լուսանկարներ (մինչև {db.MAX_PHOTOS}, կարող եք միանգամից մի քանիսը) "
                                   "կամ սեղմեք «Բաց թողնել»։", photos_kb(0))
    if step == "photo":
        if msg.get("photo"):
            return await add_photo(chat_id, msg, state, d)
        if text == BTN.SKIP:
            d["photo_list"] = []
        elif text == BTN.DONE and d.get("photo_list"):
            pass
        else:
            return await send(chat_id, f"Ուղարկեք լուսանկար, ապա սեղմեք «{BTN.DONE}», կամ «Բաց թողնել»։",
                              photos_kb(len(d.get("photo_list") or [])))
        d.update(db.photo_fields(d.get("photo_list") or []))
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
        "price": d["price"], "location": d["location"], **db.photo_fields(d.get("photo_list") or []),
        "condition": d.get("condition", ""), "status": "pending" if needs_mod else "active",
        "custom_cat": d.get("custom_cat", ""),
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
