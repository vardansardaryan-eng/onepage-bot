"""Կատեգորիաներ՝ Google Sheet-ից (հրապարակված CSV) կամ լռելյայն ցուցակից.

Sheet-ի սյուները (ինչպես նախկին տարբերակում).
    A: ID   B: Անվանում   C: Ակտիվ (TRUE/FALSE)   D: Ծնող (ID) — ենթաբաժնի համար
"""
import asyncio
import csv
import hashlib
import io
import json
import logging
import re

from . import config, db, tg

log = logging.getLogger("categories")

DEFAULT_CATEGORIES = [
    ("phones", "📱 Հեռախոսներ և աքսեսուարներ", True, ""),
    ("electronics", "💻 Էլեկտրոնիկա և տեխնիկա", True, ""),
    ("tools", "🛠 Սարքավորումներ և գործիքներ", True, ""),
    ("gifts", "🎁 Նվերներ", True, ""),
    ("jewelry", "💍 Բիժուտերիա և զարդեր", True, ""),
    ("home", "🏡 Տան և ամառանոցի համար", True, ""),
    ("clothes", "👗 Հագուստ և կոշիկ", True, ""),
    ("beauty", "💄 Գեղեցկություն և առողջություն", True, ""),
    ("kids", "🧸 Մանկական ապրանքներ", True, ""),
    ("sport", "⚽ Սպորտ և հանգիստ", True, ""),
    ("sport_hotels", "🏨 Հյուրանոցներ և հյուրատներ", True, "sport"),
    ("sport_tours", "✈️ Տուրիստական գործակալություններ", True, "sport"),
    ("other", "📦 Այլ", True, ""),
]

_cats: list[dict] = []
_by_id: dict[str, dict] = {}


def _build(rows) -> list[dict]:
    out, seen = [], set()
    for r in rows:
        rid = str(r[0] if len(r) > 0 else "").strip()
        name = str(r[1] if len(r) > 1 else "").strip()
        active_raw = str(r[2] if len(r) > 2 else "").strip().upper()
        parent = str(r[3] if len(r) > 3 else "").strip()
        if not name:
            continue
        cid = re.sub(r"[^A-Za-z0-9_]", "", rid)[:20]
        if not cid or cid == "all":
            # ID չկա → կայուն ID անվանումից (անվանումը փոխելիս կփոխվի, ուստի լավ է լրացնել ID-ն)
            cid = "c" + hashlib.md5(name.encode()).hexdigest()[:6]
        if cid in seen:
            continue
        seen.add(cid)
        active = active_raw not in ("FALSE", "0", "NO", "ՈՉ")
        out.append({"id": cid, "name": name[:40], "active": active, "parent": parent})
    by_id = {c["id"]: c for c in out}
    for c in out:  # ծնողը պետք է լինի գլխավոր բաժին (2 մակարդակ)
        p = by_id.get(c["parent"])
        if not p or p["parent"] or p["id"] == c["id"]:
            c["parent"] = ""
    return out


def _apply(cats: list[dict]) -> None:
    global _cats, _by_id
    _cats = cats
    _by_id = {c["id"]: c for c in cats}


def parse_csv(text: str) -> list[dict]:
    rows = list(csv.reader(io.StringIO(text)))
    if rows and rows[0] and rows[0][0].strip().upper() == "ID":
        rows = rows[1:]
    return _build(rows)


def load_initial() -> None:
    """Գործարկման ժամանակ՝ վերջին պահված տարբերակը կամ լռելյայնը."""
    saved = db.kv_get("categories_json")
    if saved:
        try:
            _apply(json.loads(saved))
            return
        except ValueError:
            pass
    _apply(_build(DEFAULT_CATEGORIES))


async def refresh() -> tuple[bool, str]:
    """Կարդում է Google Sheet-ը։ Վերադարձնում է (հաջողվեց, նկարագրություն)."""
    if not config.CATEGORIES_CSV_URL:
        return False, "CATEGORIES_CSV_URL-ը նշված չէ, օգտագործվում են լռելյայն կատեգորիաները։"
    text = await tg.fetch_text(config.CATEGORIES_CSV_URL)
    if not text or "<html" in text[:200].lower():
        return False, "Չհաջողվեց կարդալ Google Sheet-ը (ստուգեք, որ թերթը հրապարակված է որպես CSV)։"
    cats = parse_csv(text)
    if not cats:
        return False, "Sheet-ում կատեգորիաներ չգտնվեցին։"
    _apply(cats)
    db.kv_set("categories_json", json.dumps(cats, ensure_ascii=False))
    active = sum(1 for c in cats if is_active(c["id"]))
    return True, f"Կատեգորիաները թարմացված են՝ {active} ակտիվ / {len(cats)}։"


async def refresh_loop() -> None:
    while True:
        try:
            await refresh()
        except Exception as e:  # pragma: no cover
            log.warning("refresh failed: %s", e)
        await asyncio.sleep(max(60, config.CATEGORIES_REFRESH_SEC))


# ===================== Օգնականներ =====================

def all_cats() -> list[dict]:
    return _cats


def get(cid) -> dict | None:
    return _by_id.get(str(cid))


def name(cid) -> str:
    """Լրիվ անվանում՝ «⚽ Սպորտ և հանգիստ › 🏨 Հյուրանոցներ»."""
    if cid == "all":
        return "📂 Բոլոր բաժինները"
    c = get(cid)
    if not c:
        return "📦 Այլ"
    p = get(c["parent"]) if c["parent"] else None
    return f"{p['name']} › {c['name']}" if p else c["name"]


def is_active(cid) -> bool:
    c = get(cid)
    if not c or not c["active"]:
        return False
    if c["parent"]:
        p = get(c["parent"])
        return bool(p and p["active"])
    return True


def top_level() -> list[dict]:
    return [c for c in _cats if c["active"] and not c["parent"]]


def children(cid) -> list[dict]:
    return [c for c in _cats if c["parent"] == str(cid) and c["active"]]


def has_children(cid) -> bool:
    return bool(children(cid))


def in_cat(ad_cat, selected) -> bool:
    if selected == "all" or ad_cat == selected:
        return True
    c = get(ad_cat)
    return bool(c and c["parent"] == selected)
