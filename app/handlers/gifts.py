"""Նվերների խանութ՝ միավորների փոխանակում ֆիզիկական նվերներով.

Ընթացք.  օգտատերը ընտրում է նվերը → հաստատում → թողնում կոնտակտը →
միավորները «սառեցվում» են (հանվում են) → ադմինը հաստատում կամ մերժում է
(մերժելիս միավորները և քանակը վերադարձվում են) → «📦 Հանձնված է»։
"""
from .. import config, db, tg
from ..texts import BTN
from ..ui import cancel_kb, esc, fmt_date, main_menu, remove_keyboard, render, send, skip_kb
from .points import change_points

STATUS = {"pending": "⏳ Սպասում է հաստատման", "approved": "✅ Հաստատված է", "delivered": "📦 Հանձնված է",
          "rejected": "❌ Մերժված է"}


def active_gifts() -> list[dict]:
    return db.q("SELECT * FROM gifts WHERE active=1 AND deleted=0 AND stock<>0 ORDER BY cost, id")


def get_gift(gid) -> dict | None:
    try:
        return db.one("SELECT * FROM gifts WHERE id=? AND deleted=0", int(gid))
    except (TypeError, ValueError):
        return None


def balance(user_id) -> int:
    u = db.get_user(user_id) or {}
    return u.get("points") or 0


def gift_text(g: dict, header: str = "") -> str:
    stock = "" if g["stock"] < 0 else f"\n📦 Մնացել է՝ {g['stock']} հատ"
    return (header + "\n\n" if header else "") + f"🎁 <b>{esc(g['title'])}</b>\n\n" \
        + (esc(g["description"]) + "\n\n" if g["description"] else "") + f"💎 Արժեքը՝ <b>{g['cost']}</b> միավոր{stock}"


# ===================== Օգտատեր =====================

async def show_shop(chat_id, index: int = 0, msg=None):
    gifts = active_gifts()
    bal = balance(chat_id)
    if not gifts:
        return await render(chat_id, msg, f"🎁 <b>Նվերների խանութ</b>\n\n💎 Ձեր բալանսը՝ <b>{bal}</b>\n\n"
                                          "Նվերներ դեռ չկան։ Շուտով կավելացվեն 🙂",
                            {"inline_keyboard": [[{"text": "⬅️ Բոնուսներ", "callback_data": "bonus"}]]})
    n = len(gifts)
    index %= n
    g = gifts[index]
    rows = []
    if n > 1:
        rows.append([{"text": "⬅️", "callback_data": f"gshop:{(index - 1) % n}"},
                     {"text": f"{index + 1} / {n}", "callback_data": "noop"},
                     {"text": "➡️", "callback_data": f"gshop:{(index + 1) % n}"}])
    if bal >= g["cost"]:
        rows.append([{"text": f"🎁 Ստանալ {g['cost']} միավորով", "callback_data": f"gget:{g['id']}", "style": "success"}])
    else:
        rows.append([{"text": f"🔒 Պակասում է {g['cost'] - bal} միավոր", "callback_data": "gneed"}])
    rows.append([{"text": "🧾 Իմ նվերի հայտերը", "callback_data": "myreq"},
                 {"text": "⬅️ Բոնուսներ", "callback_data": "bonus"}])
    header = f"🎁 <b>Նվերների խանութ</b> · 💎 Ձեր բալանսը՝ <b>{bal}</b>"
    return await render(chat_id, msg, gift_text(g, header), {"inline_keyboard": rows}, photo=g["photo"] or "")


async def confirm_get(chat_id, gid):
    g = get_gift(gid)
    if not g or not g["active"] or g["stock"] == 0:
        return await send(chat_id, "Այս նվերն այլևս հասանելի չէ։")
    bal = balance(chat_id)
    if bal < g["cost"]:
        return await send(chat_id, f"🔒 Ձեզ պակասում է {g['cost'] - bal} միավոր։ Հրավիրեք ընկերներին՝ միավորներ վաստակելու համար։")
    return await send(chat_id, f"🎁 Փոխանակե՞լ <b>{g['cost']}</b> միավորը «{esc(g['title'])}» նվերի հետ։\n\n"
                               f"💎 Բալանսը հետո՝ {bal - g['cost']}\n"
                               "Միավորները կհանվեն հիմա և կվերադարձվեն, եթե հայտը մերժվի։",
                      {"inline_keyboard": [[{"text": "✅ Այո", "callback_data": f"ggo:{g['id']}"},
                                            {"text": "❌ Ոչ", "callback_data": "gno"}]]})


async def ask_contact(chat_id, message_id, gid):
    await remove_keyboard(chat_id, message_id)
    g = get_gift(gid)
    if not g:
        return await send(chat_id, "Այս նվերն այլևս հասանելի չէ։")
    db.set_state(chat_id, {"step": "gift_contact", "gift_id": g["id"]})
    return await send(chat_id, "📱 Ինչպե՞ս կապվենք ձեզ հետ նվերը հանձնելու համար։\n\n"
                               "Սեղմեք ներքևի կոճակը՝ հեռախոսահամարն ուղարկելու համար, կամ գրեք համարը/հասցեն։",
                      {"keyboard": [[{"text": "📱 Ուղարկել հեռախոսահամարը", "request_contact": True}],
                                    [{"text": BTN.CANCEL}]], "resize_keyboard": True})


async def on_contact(chat_id, msg: dict, state: dict):
    if msg.get("contact"):
        c = msg["contact"]
        contact = ("+" + c["phone_number"].lstrip("+")) + (f" ({c.get('first_name', '')})" if c.get("first_name") else "")
    else:
        contact = (msg.get("text") or "").strip()
        if not 5 <= len(contact) <= 120:
            return await send(chat_id, "Գրեք հեռախոսահամարը կամ կապի այլ տվյալներ (5–120 նիշ)։")
    db.clear_state(chat_id)
    g = get_gift(state["gift_id"])
    if not g or not g["active"] or g["stock"] == 0:
        return await main_menu(chat_id, "Ցավոք, այս նվերն այլևս հասանելի չէ։")
    if balance(chat_id) < g["cost"]:
        return await main_menu(chat_id, "🔒 Բավարար միավորներ չկան։")
    # միավորների «սառեցում» և քանակի նվազեցում
    if g["stock"] > 0:
        db.ex("UPDATE gifts SET stock=stock-1 WHERE id=? AND stock>0", g["id"])
    db.ex("INSERT INTO redemptions(created_at,user_id,gift_id,gift_title,cost,contact) VALUES(?,?,?,?,?,?)",
          db.now_iso(), int(chat_id), g["id"], g["title"], g["cost"], contact)
    rid = db.one("SELECT MAX(id) id FROM redemptions WHERE user_id=?", int(chat_id))["id"]
    bal = change_points(chat_id, -g["cost"], f"Նվեր՝ {g['title']} (հայտ #{rid})")
    await main_menu(chat_id, f"✅ Հայտն ընդունված է (#{rid})։\n🎁 {esc(g['title'])}\n💎 Նոր բալանս՝ {bal}\n\n"
                             "Ադմինը կհաստատի հայտը և կկապվի ձեզ հետ նվերը հանձնելու համար։")
    await notify_admins(rid)


async def my_requests(chat_id):
    rows = db.q("SELECT * FROM redemptions WHERE user_id=? ORDER BY id DESC LIMIT 15", int(chat_id))
    if not rows:
        return await send(chat_id, "🧾 Դուք դեռ նվերի հայտեր չունեք։",
                          {"inline_keyboard": [[{"text": "🎁 Նվերների խանութ", "callback_data": "gshop:0"}]]})
    lines = [f"#{r['id']} · {fmt_date(r['created_at'])} · 🎁 {esc(r['gift_title'])} · 💎 {r['cost']}\n    {STATUS.get(r['status'], r['status'])}"
             + (f" — {esc(r['note'])}" if r["note"] else "") for r in rows]
    return await send(chat_id, "🧾 <b>Իմ նվերի հայտերը</b>\n\n" + "\n".join(lines),
                      {"inline_keyboard": [[{"text": "🎁 Նվերների խանութ", "callback_data": "gshop:0"}]]})


# ===================== Ադմին =====================

def req_text(r: dict) -> str:
    u = db.get_user(r["user_id"]) or {}
    who = esc(u.get("name") or "") + (f" (@{esc(u['username'])})" if u.get("username") else "")
    return (f"🎁 <b>Նվերի հայտ #{r['id']}</b> · {STATUS.get(r['status'], r['status'])}\n\n"
            f"Նվեր՝ <b>{esc(r['gift_title'])}</b> · 💎 {r['cost']}\n"
            f"👤 {who} · /pu_{r['user_id']}\n📱 Կապ՝ {esc(r['contact'])}\n📅 {fmt_date(r['created_at'])}")


def req_kb(r: dict) -> dict:
    if r["status"] == "pending":
        return {"inline_keyboard": [[{"text": "✅ Հաստատել", "callback_data": f"gaa:{r['id']}"},
                                     {"text": "❌ Մերժել", "callback_data": f"gar:{r['id']}"}]]}
    if r["status"] == "approved":
        return {"inline_keyboard": [[{"text": "📦 Հանձնված է", "callback_data": f"gad:{r['id']}", "style": "success"}]]}
    return {"inline_keyboard": []}


async def notify_admins(rid):
    r = db.one("SELECT * FROM redemptions WHERE id=?", int(rid))
    for admin_id in config.ADMIN_IDS:
        await send(admin_id, req_text(r), req_kb(r))


async def admin_menu(chat_id):
    pending = db.one("SELECT COUNT(*) n FROM redemptions WHERE status IN ('pending','approved')")["n"]
    n = db.one("SELECT COUNT(*) n FROM gifts WHERE deleted=0")["n"]
    return await send(chat_id, f"🎁 <b>Նվերների կառավարում</b>\n\nՆվերներ՝ {n}\nՉավարտված հայտեր՝ {pending}",
                      {"inline_keyboard": [
                          [{"text": "➕ Ավելացնել նվեր", "callback_data": "gadd", "style": "success"}],
                          [{"text": f"📋 Նվերների ցուցակ ({n})", "callback_data": "glist"}],
                          [{"text": f"🧾 Հայտեր ({pending})", "callback_data": "greqs"}],
                      ]})


async def admin_requests(chat_id):
    rows = db.q("SELECT * FROM redemptions WHERE status IN ('pending','approved') ORDER BY id LIMIT 15")
    if not rows:
        return await send(chat_id, "🧾 Չավարտված հայտեր չկան ✨")
    for r in rows:
        await send(chat_id, req_text(r), req_kb(r))


async def approve(chat_id, message_id, rid):
    r = db.one("SELECT * FROM redemptions WHERE id=?", int(rid))
    if not r or r["status"] != "pending":
        return await send(chat_id, "ℹ️ Հայտն արդեն մշակված է։")
    db.ex("UPDATE redemptions SET status='approved', admin_id=? WHERE id=?", int(chat_id), r["id"])
    r = db.one("SELECT * FROM redemptions WHERE id=?", r["id"])
    await tg.call("editMessageText", chat_id=chat_id, message_id=message_id, text=req_text(r), parse_mode="HTML",
                  reply_markup=req_kb(r))
    await send(r["user_id"], f"✅ Ձեր «{esc(r['gift_title'])}» նվերի հայտը (#{r['id']}) հաստատված է։\n"
                             "Շուտով կկապվենք ձեզ հետ՝ նվերը հանձնելու համար 🎁")


async def ask_reject(chat_id, message_id, rid):
    r = db.one("SELECT * FROM redemptions WHERE id=?", int(rid))
    if not r or r["status"] not in ("pending", "approved"):
        return await send(chat_id, "ℹ️ Հայտն արդեն մշակված է։")
    await remove_keyboard(chat_id, message_id)
    db.set_state(chat_id, {"step": "gift_reject", "rid": r["id"]})
    return await send(chat_id, f"❌ Հայտ #{r['id']}։ Գրեք մերժման պատճառը կամ սեղմեք «Բաց թողնել»՝", skip_kb())


async def finish_reject(chat_id, text: str, state: dict):
    db.clear_state(chat_id)
    r = db.one("SELECT * FROM redemptions WHERE id=?", int(state["rid"]))
    if not r or r["status"] not in ("pending", "approved"):
        return await main_menu(chat_id, "ℹ️ Հայտն արդեն մշակված է։")
    reason = "" if text == BTN.SKIP else (text or "")[:200]
    db.ex("UPDATE redemptions SET status='rejected', note=?, admin_id=? WHERE id=?", reason, int(chat_id), r["id"])
    db.ex("UPDATE gifts SET stock=stock+1 WHERE id=? AND stock>=0", r["gift_id"])
    bal = change_points(r["user_id"], r["cost"], f"Վերադարձ՝ մերժված նվերի հայտ #{r['id']}", chat_id)
    await send(r["user_id"], f"❌ Ձեր «{esc(r['gift_title'])}» նվերի հայտը (#{r['id']}) մերժվել է։"
               + (f"\n📝 Պատճառ՝ {esc(reason)}" if reason else "")
               + f"\n\n💎 {r['cost']} միավորը վերադարձվել է։ Բալանս՝ {bal}")
    return await main_menu(chat_id, f"❌ Հայտ #{r['id']} մերժված է, միավորները վերադարձվել են։")


async def delivered(chat_id, message_id, rid):
    r = db.one("SELECT * FROM redemptions WHERE id=?", int(rid))
    if not r or r["status"] != "approved":
        return await send(chat_id, "ℹ️ Հայտը հաստատված վիճակում չէ։")
    db.ex("UPDATE redemptions SET status='delivered' WHERE id=?", r["id"])
    r = db.one("SELECT * FROM redemptions WHERE id=?", r["id"])
    await tg.call("editMessageText", chat_id=chat_id, message_id=message_id, text=req_text(r), parse_mode="HTML",
                  reply_markup={"inline_keyboard": []})
    await send(r["user_id"], f"📦 «{esc(r['gift_title'])}» նվերը նշված է որպես հանձնված։ Շնորհակալություն 🎉")


# ---- Նվերի ավելացում և խմբագրում ----

async def start_add(chat_id):
    db.set_state(chat_id, {"step": "gift_new", "f": "title", "g": {}})
    return await send(chat_id, "➕ <b>Նոր նվեր</b>\n\n1/5 · Գրեք նվերի անվանումը՝", cancel_kb())


async def on_add_step(chat_id, msg: dict, state: dict):
    text = (msg.get("text") or "").strip()
    g, f = state["g"], state["f"]
    if f == "title":
        if not 2 <= len(text) <= 80:
            return await send(chat_id, "Անվանումը՝ 2–80 նիշ։")
        g["title"], state["f"] = text, "desc"
        db.set_state(chat_id, state)
        return await send(chat_id, "2/5 · Նկարագրություն (կամ «Բաց թողնել»)՝", skip_kb())
    if f == "desc":
        g["description"] = "" if text == BTN.SKIP else text[:500]
        state["f"] = "cost"
        db.set_state(chat_id, state)
        return await send(chat_id, "3/5 · Արժեքը միավորներով (օր.՝ 100)՝", cancel_kb())
    if f == "cost":
        if not text.isdigit() or int(text) <= 0:
            return await send(chat_id, "Գրեք դրական ամբողջ թիվ։")
        g["cost"], state["f"] = int(text), "stock"
        db.set_state(chat_id, state)
        return await send(chat_id, "4/5 · Քանակը (օր.՝ 10) կամ «Բաց թողնել»՝ անսահմանափակ՝", skip_kb())
    if f == "stock":
        if text == BTN.SKIP:
            g["stock"] = -1
        elif text.isdigit():
            g["stock"] = int(text)
        else:
            return await send(chat_id, "Գրեք թիվ կամ սեղմեք «Բաց թողնել»։")
        state["f"] = "photo"
        db.set_state(chat_id, state)
        return await send(chat_id, "5/5 · Ուղարկեք նվերի լուսանկարը կամ «Բաց թողնել»՝", skip_kb())
    if f == "photo":
        if msg.get("photo"):
            g["photo"] = msg["photo"][-1]["file_id"]
        elif text == BTN.SKIP:
            g["photo"] = ""
        else:
            return await send(chat_id, "Ուղարկեք լուսանկար կամ սեղմեք «Բաց թողնել»։")
        db.clear_state(chat_id)
        db.ex("INSERT INTO gifts(title,description,cost,stock,photo,created_at) VALUES(?,?,?,?,?,?)",
              g["title"], g["description"], g["cost"], g["stock"], g["photo"], db.now_iso())
        await main_menu(chat_id, "✅ Նվերը ավելացված է և արդեն երևում է խանութում։")
        return await admin_list(chat_id)


def admin_gift_kb(g: dict) -> dict:
    return {"inline_keyboard": [
        [{"text": "💎 Գին", "callback_data": f"gset:{g['id']}:cost"},
         {"text": "📦 Քանակ", "callback_data": f"gset:{g['id']}:stock"}],
        [{"text": "🙈 Թաքցնել" if g["active"] else "👁 Ցուցադրել", "callback_data": f"gtog:{g['id']}"},
         {"text": "🗑 Ջնջել", "callback_data": f"gdel:{g['id']}"}],
    ]}


async def admin_list(chat_id):
    gifts = db.q("SELECT * FROM gifts WHERE deleted=0 ORDER BY cost, id")
    if not gifts:
        return await send(chat_id, "Նվերներ դեռ չկան։", {"inline_keyboard": [[{"text": "➕ Ավելացնել նվեր", "callback_data": "gadd"}]]})
    for g in gifts:
        head = "" if g["active"] else "🙈 <i>Թաքցված է</i>"
        if g["photo"]:
            await tg.call("sendPhoto", chat_id=chat_id, photo=g["photo"], caption=gift_text(g, head), parse_mode="HTML",
                          reply_markup=admin_gift_kb(g))
        else:
            await send(chat_id, gift_text(g, head), admin_gift_kb(g))


async def ask_set(chat_id, gid, field):
    g = get_gift(gid)
    if not g or field not in ("cost", "stock"):
        return await send(chat_id, "Նվերը չի գտնվել։")
    db.set_state(chat_id, {"step": "gift_set", "gid": g["id"], "field": field})
    hint = "Նոր արժեքը միավորներով՝" if field == "cost" else "Նոր քանակը (թիվ) կամ «Բաց թողնել»՝ անսահմանափակ՝"
    return await send(chat_id, f"🎁 {esc(g['title'])}\n\n{hint}", skip_kb() if field == "stock" else cancel_kb())


async def on_set(chat_id, text: str, state: dict):
    field = state["field"]
    if field == "stock" and text == BTN.SKIP:
        value = -1
    elif text.isdigit() and (int(text) > 0 or field == "stock"):
        value = int(text)
    else:
        return await send(chat_id, "Գրեք ամբողջ թիվ։")
    db.clear_state(chat_id)
    db.ex(f"UPDATE gifts SET {field}=? WHERE id=?", value, int(state["gid"]))
    return await main_menu(chat_id, "✅ Պահպանված է։")


async def toggle(chat_id, message_id, gid):
    g = get_gift(gid)
    if not g:
        return
    db.ex("UPDATE gifts SET active=? WHERE id=?", 0 if g["active"] else 1, g["id"])
    g = get_gift(gid)
    await tg.call("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id, reply_markup=admin_gift_kb(g))
    return await send(chat_id, ("👁 Ցուցադրվում է՝ " if g["active"] else "🙈 Թաքցված է՝ ") + esc(g["title"]))


async def delete(chat_id, message_id, gid):
    g = get_gift(gid)
    if not g:
        return
    db.ex("UPDATE gifts SET deleted=1, active=0 WHERE id=?", g["id"])
    await remove_keyboard(chat_id, message_id)
    return await send(chat_id, f"🗑 Ջնջված է՝ {esc(g['title'])}")
