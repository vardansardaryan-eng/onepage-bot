"""SQLite տվյալների բազա (Railway Volume-ում՝ /data/bot.db)."""
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import config

_conn: sqlite3.Connection | None = None
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id           INTEGER PRIMARY KEY,
    username     TEXT DEFAULT '',
    name         TEXT DEFAULT '',
    created_at   TEXT,
    blocked_bot  INTEGER DEFAULT 0,      -- օգտատերն ինքն է արգելափակել բոտը
    seller_type  TEXT DEFAULT '',        -- shop | person
    shop         TEXT DEFAULT '',
    referred_by  INTEGER,
    points       INTEGER DEFAULT 0,
    invites      INTEGER DEFAULT 0,
    ban          TEXT DEFAULT ''         -- ադմինի արգելափակում (պատճառ կամ «—»)
);
CREATE TABLE IF NOT EXISTS ads (
    id           TEXT PRIMARY KEY,
    created_at   TEXT,
    user_id      INTEGER,
    username     TEXT DEFAULT '',
    name         TEXT DEFAULT '',
    type         TEXT,
    category     TEXT,
    title        TEXT,
    description  TEXT,
    price        TEXT,
    location     TEXT,
    photo        TEXT DEFAULT '',
    thumb        TEXT DEFAULT '',
    status       TEXT DEFAULT 'active',
    note         TEXT DEFAULT '',
    condition    TEXT DEFAULT '',
    seller_type  TEXT DEFAULT '',
    shop         TEXT DEFAULT '',
    custom_cat   TEXT DEFAULT '',        -- օգտատիրոջ գրած բաժինը, երբ ցանկում չկա
    photos       TEXT DEFAULT ''         -- JSON՝ [{"f": file_id, "t": thumb_id}, …] (մինչև 10)
);
CREATE INDEX IF NOT EXISTS ads_status ON ads(status);
CREATE INDEX IF NOT EXISTS ads_user ON ads(user_id);
CREATE TABLE IF NOT EXISTS points_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at  TEXT,
    user_id     INTEGER,
    delta       INTEGER,
    balance     INTEGER,
    reason      TEXT,
    admin_id    INTEGER
);
CREATE INDEX IF NOT EXISTS points_user ON points_log(user_id);
CREATE TABLE IF NOT EXISTS states (
    chat_id  INTEGER PRIMARY KEY,
    data     TEXT
);
CREATE TABLE IF NOT EXISTS gifts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT,
    description TEXT DEFAULT '',
    cost        INTEGER,
    stock       INTEGER DEFAULT -1,     -- -1՝ անսահմանափակ
    photo       TEXT DEFAULT '',
    active      INTEGER DEFAULT 1,
    deleted     INTEGER DEFAULT 0,
    created_at  TEXT
);
CREATE TABLE IF NOT EXISTS redemptions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at  TEXT,
    user_id     INTEGER,
    gift_id     INTEGER,
    gift_title  TEXT,
    cost        INTEGER,
    contact     TEXT DEFAULT '',
    status      TEXT DEFAULT 'pending', -- pending | approved | delivered | rejected
    note        TEXT DEFAULT '',
    admin_id    INTEGER
);
CREATE INDEX IF NOT EXISTS redemptions_user ON redemptions(user_id);
CREATE TABLE IF NOT EXISTS kv (
    key    TEXT PRIMARY KEY,
    value  TEXT
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init(path: str | None = None) -> None:
    global _conn
    path = path or config.DB_PATH
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    _conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    _conn.row_factory = sqlite3.Row
    _conn.execute("PRAGMA journal_mode=WAL")
    _conn.execute("PRAGMA busy_timeout=5000")
    _conn.executescript(SCHEMA)
    _migrate()


def _migrate() -> None:
    """Ավելացնում է նոր սյուները հին բազաներում."""
    cols = {r[1] for r in _conn.execute("PRAGMA table_info(ads)")}
    if "custom_cat" not in cols:
        _conn.execute("ALTER TABLE ads ADD COLUMN custom_cat TEXT DEFAULT ''")
    if "photos" not in cols:
        _conn.execute("ALTER TABLE ads ADD COLUMN photos TEXT DEFAULT ''")


def q(sql: str, *args) -> list[dict]:
    with _lock:
        return [dict(r) for r in _conn.execute(sql, args).fetchall()]


def one(sql: str, *args) -> dict | None:
    rows = q(sql, *args)
    return rows[0] if rows else None


def ex(sql: str, *args) -> int:
    with _lock:
        cur = _conn.execute(sql, args)
        return cur.rowcount


def backup_bytes() -> bytes:
    """Բազայի ամբողջական պատճեն (ադմինի /backup հրամանի համար)."""
    import tempfile
    import os
    with _lock:
        fd, tmp = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        dst = sqlite3.connect(tmp)
        _conn.backup(dst)
        dst.close()
    data = Path(tmp).read_bytes()
    Path(tmp).unlink(missing_ok=True)
    return data


def restore_from(src: sqlite3.Connection) -> None:
    """Փոխարինում է ընթացիկ բազայի պարունակությունը src-ով (SQLite backup API)."""
    with _lock:
        src.backup(_conn)
        _conn.executescript(SCHEMA)  # նոր սյուներ/ինդեքսներ, եթե պահուստը հին է
        _migrate()


# ===================== KV =====================

def kv_get(key: str, default=None):
    r = one("SELECT value FROM kv WHERE key=?", key)
    return r["value"] if r else default


def kv_set(key: str, value) -> None:
    ex("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", key, value)


def kv_del(key: str) -> None:
    ex("DELETE FROM kv WHERE key=?", key)


# ===================== STATE =====================

def get_state(chat_id) -> dict | None:
    r = one("SELECT data FROM states WHERE chat_id=?", int(chat_id))
    return json.loads(r["data"]) if r else None


def set_state(chat_id, state: dict) -> None:
    ex("INSERT INTO states(chat_id,data) VALUES(?,?) ON CONFLICT(chat_id) DO UPDATE SET data=excluded.data",
       int(chat_id), json.dumps(state, ensure_ascii=False))


def clear_state(chat_id) -> None:
    ex("DELETE FROM states WHERE chat_id=?", int(chat_id))


# ===================== USERS =====================

def get_user(user_id) -> dict | None:
    try:
        return one("SELECT * FROM users WHERE id=?", int(user_id))
    except (TypeError, ValueError):
        return None


def save_user(frm: dict, reset_blocked: bool = False) -> bool:
    """Պահում/թարմացնում է օգտատիրոջը։ Վերադարձնում է True, եթե նոր օգտատեր է."""
    if not frm:
        return False
    uid = int(frm["id"])
    existing = get_user(uid)
    if existing is None:
        ex("INSERT INTO users(id,username,name,created_at) VALUES(?,?,?,?)",
           uid, frm.get("username") or "", frm.get("first_name") or "", now_iso())
        return True
    if (existing["username"] != (frm.get("username") or "")) or (existing["name"] != (frm.get("first_name") or "")):
        ex("UPDATE users SET username=?, name=? WHERE id=?", frm.get("username") or "", frm.get("first_name") or "", uid)
    if reset_blocked and existing["blocked_bot"]:
        ex("UPDATE users SET blocked_bot=0 WHERE id=?", uid)
    return False


def banned_ids() -> set[int]:
    return {r["id"] for r in q("SELECT id FROM users WHERE COALESCE(ban,'')<>''")}


def is_banned(user_id) -> bool:
    u = get_user(user_id)
    return bool(u and u.get("ban"))


# ===================== ADS =====================

def new_ad_id() -> str:
    return uuid.uuid4().hex[:8]


def get_ad(ad_id) -> dict | None:
    return one("SELECT * FROM ads WHERE id=?", str(ad_id))


def active_ads() -> list[dict]:
    """Ակտիվ հայտարարություններ (առանց արգելափակված օգտատերերի), նորերը՝ առաջինը."""
    return q("""SELECT a.* FROM ads a LEFT JOIN users u ON u.id=a.user_id
                WHERE a.status='active' AND COALESCE(u.ban,'')=''
                ORDER BY a.created_at DESC, a.rowid DESC""")


def user_ads(user_id, statuses=("active", "pending")) -> list[dict]:
    marks = ",".join("?" * len(statuses))
    return q(f"SELECT * FROM ads WHERE user_id=? AND status IN ({marks}) ORDER BY created_at DESC, rowid DESC",
             int(user_id), *statuses)


def insert_ad(ad: dict) -> str:
    ad_id = new_ad_id()
    ex("""INSERT INTO ads(id,created_at,user_id,username,name,type,category,title,description,price,location,
                          photo,thumb,status,note,condition,seller_type,shop,custom_cat,photos)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
       ad_id, now_iso(), int(ad["user_id"]), ad.get("username", ""), ad.get("name", ""), ad["type"],
       ad["category"], ad["title"], ad["description"], ad["price"], ad["location"], ad.get("photo", ""),
       ad.get("thumb", ""), ad.get("status", "active"), "", ad.get("condition", ""),
       ad.get("seller_type", ""), ad.get("shop", ""), ad.get("custom_cat", ""), ad.get("photos", ""))
    return ad_id


ALLOWED_AD_FIELDS = {"title", "description", "price", "location", "photo", "thumb", "status", "note",
                     "condition", "category", "seller_type", "shop", "custom_cat", "photos"}


MAX_PHOTOS = 10


def ad_photos(ad: dict) -> list[dict]:
    """Հայտարարության բոլոր լուսանկարները՝ [{"f": file_id, "t": thumb_id}]."""
    if ad.get("photos"):
        try:
            return json.loads(ad["photos"])[:MAX_PHOTOS]
        except ValueError:
            pass
    return [{"f": ad["photo"], "t": ad.get("thumb") or ad["photo"]}] if ad.get("photo") else []


def photo_fields(photos: list[dict]) -> dict:
    """photo/thumb/photos դաշտերը՝ լուսանկարների ցուցակից."""
    photos = photos[:MAX_PHOTOS]
    return {"photo": photos[0]["f"] if photos else "", "thumb": photos[0]["t"] if photos else "",
            "photos": json.dumps(photos) if photos else ""}


def update_ad(ad_id, **fields) -> None:
    fields = {k: v for k, v in fields.items() if k in ALLOWED_AD_FIELDS}
    if not fields:
        return
    sets = ", ".join(f"{k}=?" for k in fields)
    ex(f"UPDATE ads SET {sets} WHERE id=?", *fields.values(), str(ad_id))
