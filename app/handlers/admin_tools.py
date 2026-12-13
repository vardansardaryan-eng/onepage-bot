"""Ադմինի գործիքներ՝ պահուստ, տվյալների ներմուծում Google Sheets-ից, կատեգորիաների թարմացում."""
import csv
import io
from datetime import datetime
from zoneinfo import ZoneInfo

from .. import categories as cats
from .. import config, db, tg
from ..ui import cancel_kb, main_menu, send

DATE_FORMATS = ["%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%d.%m.%Y", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M",
                "%m/%d/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d"]


def parse_date(s: str) -> str:
    s = (s or "").strip()
    for f in DATE_FORMATS:
        try:
            d = datetime.strptime(s, f)
            if d.tzinfo is None:
                d = d.replace(tzinfo=ZoneInfo("UTC") if s.endswith("Z") else ZoneInfo(config.TIMEZONE))
            return d.isoformat(timespec="seconds")
        except ValueError:
            continue
    return db.now_iso()


def _int(v, default=0):
    try:
        return int(float(str(v).strip()))
    except (TypeError, ValueError):
        return default


def _col(row, i):
    return row[i].strip() if i < len(row) and row[i] is not None else ""


def import_csv(text: str) -> str:
    """Ճանաչում է թերթը վերնագրից (Ads / Users / Points) և ներմուծում։"""
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    if not rows:
        return "Ֆայլը դատարկ է։"
    head = [h.strip() for h in rows[0]]
    data = [r for r in rows[1:] if any(c.strip() for c in r)]

    if head and head[0] == "ID" and "PhotoID" in head:  # Ads
        n = 0
        for r in data:
            if not _col(r, 0):
                continue
            db.ex("""INSERT OR REPLACE INTO ads(id,created_at,user_id,username,name,type,category,title,description,
                     price,location,photo,status,note,condition,seller_type,shop,thumb)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  _col(r, 0), parse_date(_col(r, 1)), _int(_col(r, 2)), _col(r, 3), _col(r, 4), _col(r, 5) or "sell",
                  _col(r, 6), _col(r, 7), _col(r, 8), _col(r, 9), _col(r, 10), _col(r, 11), _col(r, 12) or "active",
                  _col(r, 13), _col(r, 14), _col(r, 15), _col(r, 16), _col(r, 17))
            n += 1
        return f"✅ Ads՝ ներմուծված է {n} հայտարարություն։"

    if head and head[0] == "UserID":  # Users
        n = 0
        for r in data:
            uid = _int(_col(r, 0), None)
            if not uid:
                continue
            db.ex("""INSERT INTO users(id,username,name,created_at,blocked_bot,seller_type,shop,referred_by,points,invites,ban)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?)
                     ON CONFLICT(id) DO UPDATE SET username=excluded.username, name=excluded.name,
                       created_at=excluded.created_at, blocked_bot=excluded.blocked_bot, seller_type=excluded.seller_type,
                       shop=excluded.shop, referred_by=excluded.referred_by, points=excluded.points,
                       invites=excluded.invites, ban=excluded.ban""",
                  uid, _col(r, 1), _col(r, 2), parse_date(_col(r, 3)), 1 if _col(r, 4) == "blocked" else 0,
                  _col(r, 5), _col(r, 6), _int(_col(r, 7), None) or None, _int(_col(r, 8)), _int(_col(r, 9)), _col(r, 10))
            n += 1
        return f"✅ Users՝ ներմուծված է {n} օգտատեր։"

    if len(head) > 2 and head[1] == "UserID" and head[2] == "Փոփոխություն":  # Points
        n = 0
        for r in data:
            created, uid, delta = parse_date(_col(r, 0)), _int(_col(r, 1), None), _int(_col(r, 2))
            if not uid:
                continue
            if db.one("SELECT 1 FROM points_log WHERE created_at=? AND user_id=? AND delta=? AND reason=?",
                      created, uid, delta, _col(r, 4)):
                continue  # արդեն ներմուծված է
            db.ex("INSERT INTO points_log(created_at,user_id,delta,balance,reason,admin_id) VALUES(?,?,?,?,?,?)",
                  created, uid, delta, _int(_col(r, 3)), _col(r, 4), _int(_col(r, 5), None) or None)
            n += 1
        return f"✅ Points՝ ներմուծված է {n} գրառում։"

    return "⚠️ Չճանաչված ֆայլ։ Ուղարկեք Ads, Users կամ Points թերթը CSV ձևաչափով։"


async def ask_import(chat_id):
    db.set_state(chat_id, {"step": "import"})
    return await send(chat_id,
                      "📥 <b>Տվյալների ներմուծում Google Sheets-ից</b>\n\n"
                      "Google Sheet-ում բացեք յուրաքանչյուր թերթը (Users, Ads, Points) և ընտրեք "
                      "<b>File → Download → Comma-separated values (.csv)</b>։\n"
                      "Ապա ուղարկեք ֆայլերն այստեղ՝ մեկ առ մեկ, <b>սկզբում Users-ը</b>։\n\n"
                      "Ավարտելուց հետո սեղմեք «Չեղարկել»։", cancel_kb())


async def on_import_document(chat_id, msg: dict):
    doc = msg.get("document")
    if not doc:
        return await send(chat_id, "Ուղարկեք CSV ֆայլը որպես փաստաթուղթ (📎)։")
    content = await tg.download_file(doc["file_id"])
    if content is None:
        return await send(chat_id, "⚠️ Չհաջողվեց ներբեռնել ֆայլը։")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return await send(chat_id, "⚠️ Ֆայլը պետք է լինի UTF-8 CSV։")
    return await send(chat_id, import_csv(text) + "\n\nՈւղարկեք հաջորդ ֆայլը կամ սեղմեք «Չեղարկել»։")


async def backup(chat_id):
    from ..backup import send_backup
    if not await send_backup([chat_id], "💾 Պահուստ (ձեռքով)"):
        await send(chat_id, "⚠️ Չհաջողվեց ուղարկել պահուստը։")


async def show_backups(chat_id):
    from ..backup import label, list_backups
    import time
    items = list_backups()[:8]
    last = float(db.kv_get("last_backup", "0") or 0)
    ago = f"{int((time.time() - last) // 3600)} ժամ առաջ" if last else "դեռ չի արվել"
    rows = [[{"text": "💾 Ստանալ պահուստ հիմա", "callback_data": "bkpnow", "style": "success"}]]
    rows += [[{"text": f"♻️ {label(b['id'])}", "callback_data": f"rst:{b['id']}"}] for b in items]
    rows.append([{"text": "📎 Վերականգնել ֆայլից", "callback_data": "rstfile"}])
    return await send(chat_id,
                      f"💾 <b>Պահուստներ</b>\n\nՎերջին պահուստը՝ {ago}։\n"
                      f"Ավտոմատ պահուստ՝ ամեն օր ժամը {config.BACKUP_HOUR:02d}:00-ին։\n\n"
                      + ("Վերականգնելու համար ընտրեք պահուստը 👇" if items else "Պահուստներ դեռ չկան։"),
                      {"inline_keyboard": rows})


async def confirm_restore(chat_id, bid: str):
    from ..backup import get_backup, label
    b = get_backup(bid)
    if not b:
        return await send(chat_id, "⚠️ Այս պահուստը չի գտնվել ցուցակում։ Օգտագործեք «📎 Վերականգնել ֆայլից»։")
    return await send(chat_id,
                      f"⚠️ <b>Վերականգնե՞լ բազան {label(bid)}-ի պահուստից։</b>\n\n{b.get('summary', '')}\n\n"
                      "Ներկայիս բոլոր տվյալները կփոխարինվեն այս պահուստի տվյալներով։ "
                      "Մինչ այդ ձեզ կուղարկվի ներկայիս վիճակի պահուստը։",
                      {"inline_keyboard": [[{"text": "♻️ Այո, վերականգնել", "callback_data": f"rsty:{bid}", "style": "danger"},
                                            {"text": "Ոչ", "callback_data": "rstn", "style": "primary"}]]})


async def do_restore(chat_id, message_id, bid: str):
    from ..backup import get_backup, label, restore, send_backup, summary
    from ..ui import remove_keyboard
    await remove_keyboard(chat_id, message_id)
    b = get_backup(bid)
    if not b:
        return await send(chat_id, "⚠️ Պահուստը չի գտնվել։")
    await send(chat_id, "⏳ Վերականգնում…")
    content = await tg.download_file(b["file_id"])
    if content is None:
        return await send(chat_id, "⚠️ Չհաջողվեց ներբեռնել պահուստը Telegram-ից։ Փորձեք «📎 Վերականգնել ֆայլից»։")
    await send_backup([chat_id], "🛟 Ներկայիս վիճակը՝ վերականգնումից առաջ")
    err = restore(content)
    if err:
        return await send(chat_id, "⚠️ " + err)
    return await main_menu(chat_id, f"✅ Բազան վերականգնված է {label(bid)}-ի պահուստից։\n" + summary())


async def ask_restore(chat_id):
    db.set_state(chat_id, {"step": "restore"})
    return await send(chat_id,
                      "♻️ <b>Վերականգնում պահուստից</b>\n\n"
                      "Ուղարկեք պահուստի ֆայլը (<code>onepage-backup-….db.gz</code>) որպես փաստաթուղթ։\n\n"
                      "⚠️ Բազայի ներկայիս բոլոր տվյալները կփոխարինվեն ֆայլի տվյալներով։ "
                      "Մինչ այդ ձեզ կուղարկվի ներկայիս վիճակի պահուստը։", cancel_kb())


async def on_restore_document(chat_id, msg: dict):
    from ..backup import restore, send_backup, summary
    doc = msg.get("document")
    if not doc:
        return await send(chat_id, "Ուղարկեք պահուստի ֆայլը որպես փաստաթուղթ (📎) կամ սեղմեք «Չեղարկել»։")
    content = await tg.download_file(doc["file_id"])
    if content is None:
        return await send(chat_id, "⚠️ Չհաջողվեց ներբեռնել ֆայլը (Telegram-ը թույլ է տալիս մինչև 20 ՄԲ)։")
    await send_backup([chat_id], "🛟 Ներկայիս վիճակը՝ վերականգնումից առաջ")
    err = restore(content)
    if err:
        return await send(chat_id, "⚠️ " + err)
    db.clear_state(chat_id)
    return await main_menu(chat_id, "✅ Բազան վերականգնված է պահուստից։\n" + summary())


async def reload_categories(chat_id):
    ok, info = await cats.refresh()
    return await send(chat_id, ("🔄 " if ok else "⚠️ ") + info)


async def set_points(chat_id, value: str):
    if not value.strip().isdigit():
        return await send(chat_id, "Օգտագործում՝ <code>/setpoints 15</code>")
    db.kv_set("referral_points", value.strip())
    return await main_menu(chat_id, f"✅ Մեկ հրավերի արժեքը այժմ {int(value)} միավոր է։")
