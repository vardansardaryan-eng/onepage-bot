"""Գնորդի և վաճառողի նամակագրությունը բոտի միջոցով."""
from .. import db, tg
from ..ui import cancel_kb, esc, main_menu, send


def _who(frm: dict) -> str:
    return esc(frm.get("first_name") or "") + (f" (@{esc(frm['username'])})" if frm.get("username") else "")


async def start_contact(chat_id, ad_id: str):
    ad = db.get_ad(ad_id)
    if not ad or ad["status"] != "active" or db.is_banned(ad["user_id"]):
        return await send(chat_id, "Հայտարարությունն այլևս ակտիվ չէ։")
    if str(ad["user_id"]) == str(chat_id):
        return await send(chat_id, "Սա ձեր սեփական հայտարարությունն է 🙂")
    db.set_state(chat_id, {"step": "contact", "ad_id": ad["id"]})
    return await send(chat_id,
                      f"✉️ Գրեք ձեր հաղորդագրությունը «{esc(ad['title'])}» հայտարարության հեղինակին։\n"
                      "Բոտը այն կփոխանցի, իսկ պատասխանը կստանաք այստեղ։", cancel_kb())


async def start_reply(chat_id, to_id: str, ad_id: str):
    db.set_state(chat_id, {"step": "reply", "to": to_id, "ad_id": ad_id})
    return await send(chat_id, "↩️ Գրեք ձեր պատասխանը՝", cancel_kb())


async def relay_to_seller(chat_id, msg: dict, state: dict):
    text = (msg.get("text") or "").strip()
    if not text:
        return await send(chat_id, "Խնդրում ենք գրել տեքստային հաղորդագրություն։")
    ad = db.get_ad(state["ad_id"])
    db.clear_state(chat_id)
    if not ad or ad["status"] != "active":
        return await main_menu(chat_id, "Հայտարարությունն այլևս ակտիվ չէ։")
    r = await tg.call("sendMessage", chat_id=ad["user_id"], parse_mode="HTML",
                      text=f"📩 <b>Նոր հաղորդագրություն</b> ձեր հայտարարության վերաբերյալ՝\n"
                           f"«{esc(ad['title'])}» (/ad_{ad['id']})\n\n👤 {_who(msg['from'])}\n\n{esc(text)}",
                      reply_markup={"inline_keyboard": [[{"text": "↩️ Պատասխանել", "callback_data": f"rp:{chat_id}:{ad['id']}"}]]})
    if r.get("ok"):
        return await main_menu(chat_id, "✅ Հաղորդագրությունն ուղարկված է։ Պատասխանը կստանաք այստեղ։")
    return await main_menu(chat_id, "⚠️ Չհաջողվեց ուղարկել (հնարավոր է՝ հեղինակը արգելափակել է բոտը)։")


async def relay_reply(chat_id, msg: dict, state: dict):
    text = (msg.get("text") or "").strip()
    if not text:
        return await send(chat_id, "Խնդրում ենք գրել տեքստային հաղորդագրություն։")
    db.clear_state(chat_id)
    if db.is_banned(state["to"]):
        return await main_menu(chat_id, "⚠️ Չհաջողվեց ուղարկել։")
    ad = db.get_ad(state["ad_id"])
    r = await tg.call("sendMessage", chat_id=state["to"], parse_mode="HTML",
                      text="💬 <b>Պատասխան</b>" + (f" «{esc(ad['title'])}» հայտարարության վերաբերյալ" if ad else "")
                           + f"\n\n👤 {_who(msg['from'])}\n\n{esc(text)}",
                      reply_markup={"inline_keyboard": [[{"text": "↩️ Պատասխանել", "callback_data": f"rp:{chat_id}:{state['ad_id']}"}]]})
    return await main_menu(chat_id, "✅ Պատասխանն ուղարկված է։" if r.get("ok") else "⚠️ Չհաջողվեց ուղարկել։")
