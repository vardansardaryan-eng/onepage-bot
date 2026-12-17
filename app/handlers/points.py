"""Ներգրավում (հրավերի հղում, QR), միավորներ, ադմինի կառավարում."""
from urllib.parse import quote

from .. import config, db, tg
from ..texts import BTN
from ..ui import cancel_kb, esc, fmt_date, main_menu, send, skip_kb
from .profile import bot_username


def ref_points() -> int:
    v = db.kv_get("referral_points")
    try:
        return max(0, int(v)) if v is not None else config.REFERRAL_POINTS
    except ValueError:
        return config.REFERRAL_POINTS


def change_points(user_id, delta: int, reason: str, admin_id=None, count_invite=False) -> int | None:
    u = db.get_user(user_id)
    if not u:
        return None
    balance = max(0, (u["points"] or 0) + delta)
    db.ex("UPDATE users SET points=?, invites=invites+? WHERE id=?", balance, 1 if count_invite else 0, int(user_id))
    db.ex("INSERT INTO points_log(created_at,user_id,delta,balance,reason,admin_id) VALUES(?,?,?,?,?,?)",
          db.now_iso(), int(user_id), delta, balance, reason or "", admin_id)
    return balance


async def handle_referral(frm: dict, ref_id: str, is_new: bool):
    """Հաշվում է հրավերը միայն այն դեպքում, երբ օգտատերն իսկապես նոր է."""
    if not is_new or not ref_id.isdigit() or ref_id == str(frm["id"]):
        return
    ref = db.get_user(ref_id)
    if not ref or ref.get("ban"):
        return
    db.ex("UPDATE users SET referred_by=? WHERE id=?", int(ref_id), int(frm["id"]))
    pts = ref_points()
    who = (frm.get("first_name") or "") + (f" (@{frm['username']})" if frm.get("username") else "")
    balance = change_points(ref_id, pts, f"Հրավեր՝ {who} · ID {frm['id']}", None, True)
    await send(ref_id, f"🎉 Ձեր հղումով միացավ նոր օգտատեր՝ <b>{esc(frm.get('first_name') or 'Օգտատեր')}</b>\n\n"
                       f"➕ {pts} միավոր\n💎 Բալանս՝ <b>{balance}</b>\n👥 Հաջողված հրավերներ՝ {(ref['invites'] or 0) + 1}")


async def show_invite(chat_id):
    u = db.get_user(chat_id) or {}
    link = f"https://t.me/{await bot_username()}?start=r{chat_id}"
    caption = ("🎁 <b>Բոնուսներ</b>\n\nՀրավիրեք ընկերներին, վաստակեք միավորներ և փոխանակեք դրանք նվերներով։\n\n"
               f"Յուրաքանչյուր նոր օգտատիրոջ համար, ով կմիանա ձեր հղումով կամ QR կոդով՝ <b>+{ref_points()}</b> միավոր։\n\n"
               f"👥 Հաջողված հրավերներ՝ <b>{u.get('invites') or 0}</b>\n"
               f"💎 Միավորների բալանս՝ <b>{u.get('points') or 0}</b>\n\n"
               f"🔗 Ձեր հղումը (սեղմեք՝ պատճենելու համար)՝\n<code>{link}</code>")
    kb = {"inline_keyboard": [
        [{"text": "🎁 Նվերների խանութ", "callback_data": "gshop:0", "style": "success"}],
        [{"text": "🧾 Իմ նվերի հայտերը", "callback_data": "myreq"}],
        [{"text": "📤 Կիսվել հղումով",
          "url": f"https://t.me/share/url?url={quote(link)}&text={quote('☝️ Միացիր առք ու վաճառքի հարթակին՝ սեղմիր վերևի հղումը')}"}],
        [{"text": "📜 Միավորների պատմություն", "callback_data": "phist"}],
    ]}
    qr = f"https://api.qrserver.com/v1/create-qr-code/?size=600x600&margin=20&data={quote(link)}"
    r = await tg.call("sendPhoto", chat_id=chat_id, photo=qr, caption=caption, parse_mode="HTML", reply_markup=kb)
    if not r.get("ok"):
        return await send(chat_id, caption, kb)
    return r


async def show_history(chat_id, user_id):
    rows = db.q("SELECT * FROM points_log WHERE user_id=? ORDER BY id DESC LIMIT 15", int(user_id))
    if not rows:
        return await send(chat_id, "📜 Միավորների շարժ դեռ չկա։")
    lines = []
    for r in rows:
        sign = f"➕ {r['delta']}" if r["delta"] > 0 else f"➖ {abs(r['delta'])}"
        lines.append(f"{fmt_date(r['created_at'])}  {sign}  →  {r['balance']}\n    <i>{esc(r['reason'])}</i>")
    return await send(chat_id, f"📜 <b>Միավորների պատմություն</b> (վերջին {len(lines)})\n\n" + "\n".join(lines))


# ===================== Ադմին =====================

async def show_points_admin(chat_id):
    if not config.is_admin(chat_id):
        return await main_menu(chat_id, "Այս գործառույթը հասանելի է միայն ադմիններին։")
    return await send(chat_id, f"💎 <b>Միավորների կառավարում</b>\n\nՄեկ հրավերի արժեքը՝ {ref_points()} միավոր "
                               "(փոխելու համար՝ <code>/setpoints 15</code>)։", {"inline_keyboard": [
        [{"text": "🔍 Գտնել օգտատիրոջ ID-ով", "callback_data": "apf"}],
        [{"text": "🏆 Թոփ 10 հրավիրողներ", "callback_data": "aptop"}],
        [{"text": "⛔ Արգելափակվածների ցուցակ", "callback_data": "banlist"}],
        [{"text": "🎁 Նվերներ և հայտեր", "callback_data": "gadm", "style": "success"}],
    ]})


async def ask_user_id(chat_id):
    db.set_state(chat_id, {"step": "ap_userid"})
    return await send(chat_id, "🔍 Գրեք օգտատիրոջ Telegram ID-ն՝", cancel_kb())


async def show_top(chat_id):
    rows = db.q("SELECT * FROM users WHERE points>0 OR invites>0 ORDER BY points DESC, invites DESC LIMIT 10")
    if not rows:
        return await send(chat_id, "Դեռ ոչ ոք միավորներ չունի։")
    lines = [f"{i + 1}. {esc(u['name'])}" + (f" (@{esc(u['username'])})" if u["username"] else "")
             + f"\n    💎 {u['points']} · 👥 {u['invites']} · /pu_{u['id']}" for i, u in enumerate(rows)]
    return await send(chat_id, "🏆 <b>Թոփ 10</b>\n(սեղմեք /pu_… հրամանը՝ օգտատիրոջ քարտը բացելու համար)\n\n" + "\n".join(lines))


async def show_user_card(chat_id, user_id):
    if not config.is_admin(chat_id):
        return await main_menu(chat_id, "Այս գործառույթը հասանելի է միայն ադմիններին։")
    u = db.get_user(str(user_id).strip()) if str(user_id).strip().isdigit() else None
    if not u:
        return await main_menu(chat_id, "Այդ ID-ով օգտատեր չի գտնվել։")
    await main_menu(chat_id, "👤 Օգտատիրոջ քարտ")
    banned = bool(u.get("ban"))
    text = (f"👤 <b>{esc(u['name'])}</b>" + (f" (@{esc(u['username'])})" if u["username"] else "") + "\n"
            f"🆔 {u['id']}\n\n💎 Բալանս՝ <b>{u['points']}</b>\n👥 Հաջողված հրավերներ՝ {u['invites']}\n"
            + (f"↪️ Հրավիրել է՝ /pu_{u['referred_by']}\n" if u.get("referred_by") else "")
            + (("\n⛔ <b>Արգելափակված է</b>" + (f"՝ {esc(u['ban'])}" if u["ban"] != "—" else "")) if banned else ""))
    return await send(chat_id, text, {"inline_keyboard": [
        [{"text": "➖ Պակասեցնել միավորներ", "callback_data": f"apd:{u['id']}"}],
        [{"text": "📜 Պատմություն", "callback_data": f"aph:{u['id']}"}],
        [{"text": "✅ Ապաարգելափակել", "callback_data": f"unban:{u['id']}"} if banned
         else {"text": "⛔ Արգելափակել", "callback_data": f"ban:{u['id']}"}],
    ]})


async def ask_deduct(chat_id, user_id):
    u = db.get_user(user_id)
    if not u:
        return await send(chat_id, "Օգտատերը չի գտնվել։")
    if (u["points"] or 0) <= 0:
        return await send(chat_id, "Օգտատիրոջ բալանսը 0 է։")
    db.set_state(chat_id, {"step": "ap_amount", "target": str(user_id)})
    return await send(chat_id, f"➖ Քանի՞ միավոր հանել (առավելագույնը՝ {u['points']})՝", cancel_kb())


async def got_amount(chat_id, text: str, state: dict):
    u = db.get_user(state["target"])
    if not u:
        db.clear_state(chat_id)
        return await main_menu(chat_id, "Օգտատերը չի գտնվել։")
    if not text.isdigit() or not 0 < int(text) <= (u["points"] or 0):
        return await send(chat_id, f"Գրեք դրական ամբողջ թիվ՝ 1-ից {u['points']}։")
    db.set_state(chat_id, {"step": "ap_reason", "target": state["target"], "amount": int(text)})
    return await send(chat_id, "✍️ Գրեք պատճառը (օգտատերը կտեսնի այն) կամ սեղմեք «Բաց թողնել»՝", skip_kb())


async def got_reason(chat_id, text: str, state: dict):
    db.clear_state(chat_id)
    reason = "" if text == BTN.SKIP else (text or "")[:200]
    amount = int(state["amount"])
    balance = change_points(state["target"], -amount, reason or "Ադմինի կողմից", chat_id)
    if balance is None:
        return await main_menu(chat_id, "Օգտատերը չի գտնվել։")
    r = await send(state["target"], f"➖ Ձեր հաշվից հանվել է <b>{amount}</b> միավոր։"
                   + (f"\n📝 Պատճառ՝ {esc(reason)}" if reason else "") + f"\n\n💎 Նոր բալանս՝ <b>{balance}</b>")
    return await main_menu(chat_id, f"✅ Հանվեց {amount} միավոր (ID {state['target']})։ Նոր բալանս՝ {balance}"
                           + ("\n📨 Օգտատերը ծանուցվել է։" if r.get("ok") else "\n⚠️ Ծանուցումը չհասավ (հնարավոր է՝ արգելափակել է բոտը)։"))
