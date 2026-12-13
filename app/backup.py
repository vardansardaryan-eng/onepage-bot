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


def make_backup() -> tuple[str, bytes]:
    """Բազայի ամբողջական պատճենը՝ սեղմված (gzip)."""
    stamp = datetime.now(ZoneInfo(config.TIMEZONE)).strftime("%Y%m%d-%H%M")
    return f"onepage-backup-{stamp}.db.gz", gzip.compress(db.backup_bytes(), 6)


def summary() -> str:
    c = db.one("""SELECT (SELECT COUNT(*) FROM users) users,
                         (SELECT COUNT(*) FROM ads WHERE status IN ('active','pending')) ads,
                         (SELECT COUNT(*) FROM ads) ads_all""")
    return f"👥 Օգտատերեր՝ {c['users']} · 📦 Ակտիվ հայտարարություններ՝ {c['ads']} (ընդամենը՝ {c['ads_all']})"


async def send_backup(chat_ids, title: str) -> bool:
    name, data = make_backup()
    ok = False
    for cid in chat_ids:
        r = await tg.send_document(cid, name, data, f"{title}\n{summary()}\n💾 {len(data) // 1024} ԿԲ")
        ok = ok or bool(r.get("ok"))
    if ok:
        db.kv_set("last_backup", str(time.time()))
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
