"""Ավտոմատ պահուստ (ամեն օր՝ ադմիններին Telegram-ում) և վերականգնում ֆայլից."""
import asyncio
import gzip
import logging
import sqlite3
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config, db, tg

log = logging.getLogger("backup")


def targets() -> list[str]:
    return [config.BACKUP_CHAT_ID] if config.BACKUP_CHAT_ID else sorted(config.ADMIN_IDS)


def _stamp() -> str:
    return datetime.now(ZoneInfo(config.TIMEZONE)).strftime("%Y%m%d-%H%M%S")


def make_backup(stamp: str | None = None) -> tuple[str, bytes]:
    """Բազայի ամբողջական պատճենը՝ սեղմված (gzip)."""
    return f"onepage-backup-{stamp or _stamp()}.db.gz", gzip.compress(db.backup_bytes(), 6)


def list_backups() -> list[dict]:
    """Վերջին պահուստները (նորերը՝ առաջինը)՝ {id, file_id, title, summary}."""
    import json
    try:
        return json.loads(db.kv_get("backups", "[]"))
    except ValueError:
        return []


def _remember(entry: dict) -> None:
    import json
    items = [b for b in list_backups() if b["id"] != entry["id"]]
    items.insert(0, entry)
    db.kv_set("backups", json.dumps(items[:15], ensure_ascii=False))


def get_backup(bid: str) -> dict | None:
    return next((b for b in list_backups() if b["id"] == bid), None)


def label(bid: str) -> str:
    """20261213-121530 → 13.12.2026 12:15"""
    try:
        return datetime.strptime(bid, "%Y%m%d-%H%M%S").strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return bid


def restore_kb(bid: str) -> dict:
    return {"inline_keyboard": [[{"text": "♻️ Վերականգնել այս պահուստից", "callback_data": f"rst:{bid}", "style": "danger"}]]}


def summary() -> str:
    c = db.one("""SELECT (SELECT COUNT(*) FROM users) users,
                         (SELECT COUNT(*) FROM ads WHERE status IN ('active','pending')) ads,
                         (SELECT COUNT(*) FROM ads) ads_all""")
    return f"👥 Օգտատերեր՝ {c['users']} · 📦 Ակտիվ հայտարարություններ՝ {c['ads']} (ընդամենը՝ {c['ads_all']})"


async def send_backup(chat_ids, title: str) -> bool:
    bid = _stamp()
    name, data = make_backup(bid)
    info = summary()
    ok, file_id = False, ""
    for cid in chat_ids:
        r = await tg.send_document(cid, name, data, f"{title}\n{info}\n💾 {max(1, len(data) // 1024)} ԿԲ", restore_kb(bid))
        if r.get("ok"):
            ok = True
            file_id = file_id or ((r.get("result") or {}).get("document") or {}).get("file_id", "")
    if ok:
        db.kv_set("last_backup", str(time.time()))
        if file_id:
            _remember({"id": bid, "file_id": file_id, "title": title, "summary": info})
    return ok


def _seconds_until(hour: int) -> float:
    now = datetime.now(ZoneInfo(config.TIMEZONE))
    nxt = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if nxt <= now:
        nxt += timedelta(days=1)
    return (nxt - now).total_seconds()


async def backup_loop() -> None:
    """Ամեն օր BACKUP_HOUR-ին (Երևանի ժամով) ուղարկում է պահուստը։
    Եթե վերջին պահուստը 25 ժամից հին է (օր.՝ սերվերը վերագործարկվել է), անում է 2 րոպեից։"""
    if not targets():
        return
    try:
        last = float(db.kv_get("last_backup", "0") or 0)
        if time.time() - last > 25 * 3600:
            await asyncio.sleep(120)
            await send_backup(targets(), "🗓 Ավտոմատ պահուստ")
    except Exception:
        log.exception("startup backup failed")
    while True:
        await asyncio.sleep(_seconds_until(config.BACKUP_HOUR))
        try:
            await send_backup(targets(), "🗓 Ամենօրյա ավտոմատ պահուստ")
        except Exception:
            log.exception("daily backup failed")


def restore(data: bytes) -> str:
    """Վերականգնում է բազան ֆայլից (.db կամ .db.gz)։ Վերադարձնում է սխալը կամ ''."""
    if data[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(data)
        except OSError:
            return "Ֆայլը վնասված է (gzip)։"
    if not data.startswith(b"SQLite format 3"):
        return "Սա պահուստի ֆայլ չէ։ Ուղարկեք /backup-ով ստացված .db.gz ֆայլը։"
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        f.write(data)
        tmp = f.name
    try:
        src = sqlite3.connect(tmp)
        if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            return "Ֆայլը վնասված է (integrity check)։"
        tables = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"users", "ads"} <= tables:
            return "Ֆայլում բոտի աղյուսակները չկան։"
        db.restore_from(src)
        src.close()
        return ""
    finally:
        Path(tmp).unlink(missing_ok=True)
