"""Մոդերացիա և օգտատերերի արգելափակում."""
import re

from .. import config, db
from ..texts import BTN, status_label
from ..ui import esc, main_menu, remove_keyboard, send, send_ad, skip_kb


def author_line(ad: dict) -> str:
    return ((f"🏪 {esc(ad['shop'])} · " if ad.get("seller_type") == "shop" and ad.get("shop") else "")
            + f"👤 {esc(ad['name'])}" + (f" (@{esc(ad['username'])})" if ad.get("username") else "")
            + f" · ID {ad['user_id']}")


def mod_kb(ad: dict) -> dict:
    extra = []
    if ad.get("custom_cat"):
        extra = [[{"text": f"➕ «{ad['custom_cat'][:24]}» դարձնել բաժին", "callback_data": f"addcc:{ad['id']}"}]]
    return {"inline_keyboard": extra + [
        [{"text": "✅ Հաստատել", "callback_data": f"mok:{ad['id']}"},
         {"text": "❌ Մերժել", "callback_data": f"mno:{ad['id']}"}],
        [{"text": "✉️ Գրել հեղինակին", "callback_data": f"msgu:{ad['user_id']}"}],
        [{"text": "👤 Հեղինակի քարտը / արգելափակել", "callback_data": f"ucard:{ad['user_id']}"}],
    ]}


async def notify_admins(ad_id: str, edited: bool = False):
    ad = db.get_ad(ad_id)
    if not ad:
        return
    head = "✏️ <b>Խմբագրված հայտարարություն մոդերացիայի համար</b>\n" if edited \
        else "🛡 <b>Նոր հայտարարություն մոդերացիայի համար</b>\n"
    for admin_id in config.ADMIN_IDS:
        await send(admin_id, head + author_line(ad))
        await send_ad(admin_id, ad, mod_kb(ad))


async def show_pending(chat_id):
    if not config.is_admin(chat_id):
        return await main_menu(chat_id, "Այս գործառույթը հասանելի է միայն ադմիններին։")
    pending = db.q("SELECT * FROM ads WHERE status='pending' ORDER BY created_at ASC")
    if not pending:
        return await main_menu(chat_id, "🛡 Մոդերացիայի սպասող հայտարարություններ չկան ✨")
    await send(chat_id, f"🛡 Սպասում են հաստատման՝ {len(pending)}")
    for ad in pending[:10]:
        await send(chat_id, author_line(ad))
        await send_ad(chat_id, ad, mod_kb(ad))
    if len(pending) > 10:
        await send(chat_id, f"Ցուցադրված է առաջին 10-ը։ Մշակելուց հետո կրկին սեղմեք «{BTN.MOD}»։")


async def approve(chat_id, message_id, ad_id):
    ad = db.get_ad(ad_id)
    await remove_keyboard(chat_id, message_id)
    if not ad:
        return await send(chat_id, "Հայտարարությունը չի գտնվել։")
    if ad["status"] != "pending":
        return await send(chat_id, f"ℹ️ Այս հայտարարությունն արդեն մշակված է ({status_label(ad['status'])})։")
    db.update_ad(ad_id, status="active")
    await send(ad["user_id"], f"✅ Ձեր «{esc(ad['title'])}» հայտարարությունը հաստատվել և հրապարակվել է։\n🆔 {ad['id']}")
    return await send(chat_id, f"✅ Հաստատված է՝ «{esc(ad['title'])}»")


async def ask_reject(chat_id, message_id, ad_id):
    ad = db.get_ad(ad_id)
    await remove_keyboard(chat_id, message_id)
    if not ad:
        return await send(chat_id, "Հայտարարությունը չի գտնվել։")
    if ad["status"] != "pending":
        return await send(chat_id, f"ℹ️ Այս հայտարարությունն արդեն մշակված է ({status_label(ad['status'])})։")
    db.set_state(chat_id, {"step": "reject_reason", "ad_id": ad_id})
    return await send(chat_id, f"❌ «{esc(ad['title'])}»\nԳրեք մերժման պատճառը (հեղինակը կստանա այն) կամ սեղմեք «Բաց թողնել»՝",
                      skip_kb())


async def finish_reject(chat_id, state: dict, text: str):
    db.clear_state(chat_id)
    ad = db.get_ad(state["ad_id"])
    if not ad or ad["status"] != "pending":
        return await main_menu(chat_id, "ℹ️ Հայտարարությունն արդեն մշակված է։")
    reason = "" if text == BTN.SKIP else (text or "")[:300]
    db.update_ad(ad["id"], status="rejected", note=reason)
    await send(ad["user_id"], f"❌ Ձեր «{esc(ad['title'])}» հայտարարությունը մերժվել է։"
               + (f"\n\n<b>Պատճառ՝</b> {esc(reason)}" if reason else "") + "\n\nԿարող եք ուղղել և տեղադրել նորից։")
    return await main_menu(chat_id, f"❌ Մերժված է՝ «{esc(ad['title'])}»")


async def add_custom_category(chat_id, message_id, ad_id: str):
    """Ձեռքով գրված բաժինը ավելացնում է ցանկում և տեղափոխում նույն անվանմամբ բոլոր հայտարարությունները."""
    from .. import categories as cats
    ad = db.get_ad(ad_id)
    if not ad or not ad.get("custom_cat"):
        return await send(chat_id, "ℹ️ Այս հայտարարությունը ձեռքով գրված բաժին չունի։")
    parent = ad["category"] if ad["category"] != "other" and cats.get(ad["category"]) else ""
    if parent and cats.get(parent)["parent"]:
        parent = cats.get(parent)["parent"]
    new = cats.add_category(ad["custom_cat"], parent)
    n = db.ex("UPDATE ads SET category=?, custom_cat='' WHERE lower(custom_cat)=lower(?) AND category=?",
              new["id"], ad["custom_cat"], ad["category"])
    await remove_keyboard(chat_id, message_id)
    await send(chat_id, f"✅ Ավելացված է նոր {'ենթաբաժին' if parent else 'բաժին'}՝ <b>{esc(cats.name(new['id']))}</b>\n"
                        f"🆔 <code>{new['id']}</code> · տեղափոխված հայտարարություններ՝ {n}")
    return await send_ad(chat_id, db.get_ad(ad_id), mod_kb(db.get_ad(ad_id)))


# ===================== Արգելափակում =====================

async def notify_banned(chat_id):
    """Արգելափակված օգտատիրոջը տեղեկացնում է առավելագույնը ժամը մեկ անգամ."""
    import time
    key = f"bannote_{chat_id}"
    last = float(db.kv_get(key, "0") or 0)
    if time.time() - last < 3600:
        return
    db.kv_set(key, str(time.time()))
    u = db.get_user(chat_id) or {}
    reason = u.get("ban") or ""
    return await send(chat_id, "⛔ Ձեր մուտքը բոտ սահմանափակված է ադմինիստրացիայի կողմից։"
                      + (f"\n📝 Պատճառ՝ {esc(reason)}" if reason and reason != "—" else ""), {"remove_keyboard": True})


async def ban_command(admin_id, rest: str):
    m = re.match(r"^(\d+)\s*(.*)$", (rest or "").strip(), re.S)
    if not m:
        return await send(admin_id, "Օգտագործում՝ <code>/ban 123456789 պատճառ</code>")
    return await ban_user(admin_id, m.group(1), m.group(2))


async def ask_ban(chat_id, user_id):
    if config.is_admin(user_id):
        return await send(chat_id, "Ադմինին հնարավոր չէ արգելափակել։")
    db.set_state(chat_id, {"step": "ban_reason", "target": user_id})
    return await send(chat_id, "⛔ Գրեք արգելափակման պատճառը (օգտատերը կտեսնի այն) կամ սեղմեք «Բաց թողնել»՝", skip_kb())


async def ban_user(admin_id, user_id, reason: str):
    if not config.is_admin(admin_id):
        return
    if config.is_admin(user_id):
        return await main_menu(admin_id, "Ադմինին հնարավոր չէ արգելափակել։")
    if not db.get_user(user_id):
        return await main_menu(admin_id, "Այդ ID-ով օգտատեր չի գտնվել։")
    reason = (reason or "").strip()[:200]
    db.ex("UPDATE users SET ban=? WHERE id=?", reason or "—", int(user_id))
    db.clear_state(user_id)
    import time
    db.kv_set(f"bannote_{user_id}", str(time.time()))
    r = await send(user_id, "⛔ Ձեր մուտքը բոտ սահմանափակվել է ադմինիստրացիայի կողմից։"
                   + (f"\n📝 Պատճառ՝ {esc(reason)}" if reason else ""), {"remove_keyboard": True})
    return await main_menu(admin_id, f"⛔ Օգտատերը (ID {user_id}) արգելափակված է։ Նրա հայտարարությունները թաքցված են։"
                           + ("\n📨 Օգտատերը ծանուցվել է։" if r.get("ok") else ""))


async def unban_user(admin_id, user_id):
    if not config.is_admin(admin_id):
        return
    if not db.get_user(user_id):
        return await main_menu(admin_id, "Այդ ID-ով օգտատեր չի գտնվել։")
    db.ex("UPDATE users SET ban='' WHERE id=?", int(user_id))
    db.kv_del(f"bannote_{user_id}")
    await main_menu(user_id, "✅ Ձեր մուտքը բոտ վերականգնված է։ Բարի վերադարձ։")
    return await main_menu(admin_id, f"✅ Օգտատերը (ID {user_id}) ապաարգելափակված է։ Նրա ակտիվ հայտարարությունները կրկին տեսանելի են։")


async def show_banned_list(admin_id):
    if not config.is_admin(admin_id):
        return
    rows = db.q("SELECT id, ban FROM users WHERE COALESCE(ban,'')<>'' ORDER BY id LIMIT 50")
    if not rows:
        return await send(admin_id, "✅ Արգելափակված օգտատերեր չկան։")
    lines = [f"• /pu_{r['id']}" + (f" — {esc(r['ban'])}" if r["ban"] != "—" else "") for r in rows]
    return await send(admin_id, f"⛔ <b>Արգելափակված օգտատերեր ({len(rows)})</b>\n"
                                "(սեղմեք /pu_… ՝ քարտը բացելու և ապաարգելափակելու համար)\n\n" + "\n".join(lines))
