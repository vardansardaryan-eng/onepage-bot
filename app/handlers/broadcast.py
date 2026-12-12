"""Ադմինի ծանուցումներ՝ բոլորին կամ մեկ օգտատիրոջ."""
import asyncio
import logging
import time

from .. import config, db, tg
from ..ui import cancel_kb, main_menu, send

log = logging.getLogger("broadcast")
JOB: dict | None = None      # ընթացիկ ուղարկումը (միայն մեկ միաժամանակ)
_task: asyncio.Task | None = None


def stats() -> dict:
    r = db.one("""SELECT COUNT(*) total,
                         SUM(CASE WHEN blocked_bot=1 THEN 1 ELSE 0 END) blocked,
                         SUM(CASE WHEN COALESCE(ban,'')<>'' THEN 1 ELSE 0 END) banned
                  FROM users""")
    total, blocked, banned = r["total"] or 0, r["blocked"] or 0, r["banned"] or 0
    return {"total": total, "blocked": blocked, "banned": banned, "active": total - blocked - banned}


async def show_menu(chat_id):
    if not config.is_admin(chat_id):
        return await main_menu(chat_id, "Այս գործառույթը հասանելի է միայն ադմիններին։")
    s = stats()
    text = (f"📢 <b>Ծանուցումներ</b>\n\n👥 Օգտատերեր՝ {s['total']}\n✅ Ակտիվ՝ {s['active']}\n"
            f"🚫 Արգելափակել են բոտը՝ {s['blocked']}\n⛔ Արգելափակված (ադմին)՝ {s['banned']}\n\nՈւմ ուղարկե՞լ՝")
    kb = [[{"text": "👥 Բոլոր օգտատերերին", "callback_data": "bca"}],
          [{"text": "👤 Մեկ օգտատիրոջ (ID-ով)", "callback_data": "bcu"}]]
    if JOB:
        text += f"\n\n⏳ <b>Ընթացքում է ծանուցում</b>՝ ուղարկված {JOB['sent']}"
        kb.append([{"text": "⛔ Դադարեցնել ընթացիկը", "callback_data": "bcstop"}])
    return await send(chat_id, text, {"inline_keyboard": kb})


async def ask_all(chat_id):
    if JOB:
        return await send(chat_id, "⏳ Արդեն ընթանում է մեկ այլ ծանուցում։ Սպասեք դրա ավարտին կամ դադարեցրեք այն։")
    db.set_state(chat_id, {"step": "bc_msg", "target": "all"})
    return await send(chat_id, "📢 Ուղարկեք հաղորդագրությունը, որը կստանան <b>բոլոր օգտատերերը</b>։\n\n"
                               "Կարող եք ուղարկել տեքստ (ձևաչափմամբ), նկար, տեսանյութ կամ ֆայլ։ "
                               "Ուղարկելուց առաջ կխնդրեմ հաստատել։", cancel_kb())


async def ask_user(chat_id):
    db.set_state(chat_id, {"step": "bc_userid"})
    return await send(chat_id, "👤 Գրեք օգտատիրոջ Telegram ID-ն՝", cancel_kb())


async def ask_message_to(chat_id, user_id):
    db.set_state(chat_id, {"step": "bc_msg", "target": str(user_id)})
    return await send(chat_id, f"✉️ Գրեք հաղորդագրությունը օգտատիրոջը (ID {user_id})՝", cancel_kb())


async def got_user_id(chat_id, text: str):
    if not text.isdigit() or not 3 <= len(text) <= 15:
        return await send(chat_id, "ID-ն պետք է բաղկացած լինի միայն թվերից։ Փորձեք կրկին՝")
    return await ask_message_to(chat_id, text)


async def got_message(chat_id, msg: dict, state: dict):
    if state["target"] == "all":
        db.set_state(chat_id, {"step": "bc_confirm", "from_chat": chat_id, "msg_id": msg["message_id"]})
        return await tg.call("sendMessage", chat_id=chat_id, reply_to_message_id=msg["message_id"],
                             text=f"☝️ Այս հաղորդագրությունը կուղարկվի {stats()['active']} օգտատիրոջ։ Հաստատե՞լ",
                             reply_markup={"inline_keyboard": [[{"text": "✅ Ուղարկել", "callback_data": "bcgo"},
                                                                {"text": "❌ Չեղարկել", "callback_data": "bcno"}]]})
    db.clear_state(chat_id)
    head = await tg.call("sendMessage", chat_id=state["target"], text="📢 Հաղորդագրություն ադմինիստրացիայից՝")
    r = await tg.call("copyMessage", chat_id=state["target"], from_chat_id=chat_id,
                      message_id=msg["message_id"]) if head.get("ok") else head
    return await main_menu(chat_id, "✅ Հաղորդագրությունն ուղարկված է։" if r.get("ok") else
                           "⚠️ Չհաջողվեց ուղարկել։ Հնարավոր է՝ օգտատերը երբեք չի սկսել բոտը կամ արգելափակել է այն։")


async def confirm(chat_id):
    global JOB, _task
    st = db.get_state(chat_id)
    if not st or st.get("step") != "bc_confirm":
        return await main_menu(chat_id, "Սեսիան ավարտվել է, սկսեք նորից։")
    db.clear_state(chat_id)
    if JOB:
        return await main_menu(chat_id, "⏳ Արդեն ընթանում է մեկ այլ ծանուցում։")
    JOB = {"admin": chat_id, "from_chat": st["from_chat"], "msg_id": st["msg_id"],
           "sent": 0, "blocked": 0, "failed": 0, "started": time.time(), "stop": False}
    _task = asyncio.create_task(_run(JOB))
    await main_menu(chat_id, "🚀 Ուղարկումը սկսված է։ Ավարտին կստանաք հաշվետվություն։")
    return await send(chat_id, "Անհրաժեշտության դեպքում կարող եք դադարեցնել՝",
                      {"inline_keyboard": [[{"text": "⛔ Դադարեցնել ուղարկումը", "callback_data": "bcstop"}]]})


async def stop(chat_id):
    if not JOB:
        return await send(chat_id, "Ընթացիկ ծանուցում չկա։")
    JOB["stop"] = True
    return await send(chat_id, f"⛔ Ուղարկումը դադարեցվում է։ Արդեն ուղարկված է՝ {JOB['sent']}")


async def _run(job: dict):
    global JOB
    try:
        ids = [r["id"] for r in db.q("SELECT id FROM users WHERE blocked_bot=0 AND COALESCE(ban,'')='' ORDER BY id")]
        for uid in ids:
            if job["stop"]:
                break
            while True:
                r = await tg.call("copyMessage", chat_id=uid, from_chat_id=job["from_chat"], message_id=job["msg_id"])
                if r.get("ok"):
                    job["sent"] += 1
                elif r.get("error_code") == 429:  # Telegram-ը խնդրում է սպասել
                    await asyncio.sleep((r.get("parameters") or {}).get("retry_after", 5))
                    continue
                elif r.get("error_code") == 403:
                    job["blocked"] += 1
                    db.ex("UPDATE users SET blocked_bot=1 WHERE id=?", uid)
                else:
                    job["failed"] += 1
                break
            await asyncio.sleep(0.04)  # ~25 հաղորդագրություն/վրկ
        mins = max(1, round((time.time() - job["started"]) / 60))
        await send(job["admin"], ("⛔ <b>Ծանուցումը դադարեցված է</b>" if job["stop"] else "📢 <b>Ծանուցումն ավարտված է</b>")
                   + f"\n\n✅ Ուղարկված՝ {job['sent']}\n🚫 Արգելափակել են բոտը՝ {job['blocked']}\n"
                     f"⚠️ Այլ սխալներ՝ {job['failed']}\n⏱ Տևողություն՝ ~{mins} րոպե")
    except Exception:  # pragma: no cover
        log.exception("broadcast failed")
    finally:
        JOB = None
