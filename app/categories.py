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
    ("realty", "🏠 Անշարժ գույք", True, ""),
    ("realty_apart", "🏢 Բնակարաններ", True, "realty"),
    ("realty_house", "🏡 Առանձնատներ և տներ", True, "realty"),
    ("realty_dacha", "🌳 Ամառանոցներ", True, "realty"),
    ("realty_land", "🗺 Հողատարածքներ", True, "realty"),
    ("realty_comm", "🏬 Կոմերցիոն տարածքներ", True, "realty"),
    ("realty_office", "💼 Գրասենյակներ", True, "realty"),
    ("realty_garage", "🅿️ Ավտոտնակներ և կայանատեղեր", True, "realty"),
    ("realty_daily", "🛏 Օրավարձով բնակարաններ", True, "realty"),
    ("realty_new", "🏗 Նորակառույցներ", True, "realty"),
    ("realty_abroad", "🌍 Անշարժ գույք արտերկրում", True, "realty"),
    ("auto", "🚗 Տրանսպորտ", True, ""),
    ("auto_cars", "🚗 Մարդատար մեքենաներ", True, "auto"),
    ("auto_moto", "🏍 Մոտոցիկլներ և սկուտերներ", True, "auto"),
    ("auto_trucks", "🚚 Բեռնատարներ և ավտոբուսներ", True, "auto"),
    ("auto_special", "🚜 Հատուկ տեխնիկա", True, "auto"),
    ("auto_parts", "🔧 Պահեստամասեր", True, "auto"),
    ("auto_tires", "🛞 Անվադողեր և անվահեծեր", True, "auto"),
    ("auto_acc", "🎛 Ավտոաքսեսուարներ", True, "auto"),
    ("auto_water", "🚤 Ջրային տրանսպորտ", True, "auto"),
    ("phones", "📱 Հեռախոսներ և աքսեսուարներ", True, ""),
    ("phones_mobile", "📱 Բջջային հեռախոսներ", True, "phones"),
    ("phones_acc", "🎧 Աքսեսուարներ", True, "phones"),
    ("phones_watch", "⌚ Խելացի ժամացույցներ", True, "phones"),
    ("phones_parts", "🔩 Պահեստամասեր", True, "phones"),
    ("electronics", "💻 Էլեկտրոնիկա և տեխնիկա", True, ""),
    ("el_laptops", "💻 Նոութբուքեր", True, "electronics"),
    ("el_pc", "🖥 Համակարգիչներ և բաղադրիչներ", True, "electronics"),
    ("el_tablets", "📲 Պլանշետներ", True, "electronics"),
    ("el_tv", "📺 Հեռուստացույցներ և աուդիո", True, "electronics"),
    ("el_photo", "📷 Ֆոտո և վիդեո", True, "electronics"),
    ("el_games", "🎮 Խաղային կոնսոլներ", True, "electronics"),
    ("el_appliances", "🧺 Կենցաղային տեխնիկա", True, "electronics"),
    ("el_kitchen", "🍳 Խոհանոցային տեխնիկա", True, "electronics"),
    ("el_climate", "❄️ Կլիմայական տեխնիկա", True, "electronics"),
    ("el_network", "📡 Ցանցային սարքավորումներ", True, "electronics"),
    ("home", "🏡 Տուն և այգի", True, ""),
    ("home_furniture", "🛋 Կահույք", True, "home"),
    ("home_decor", "🖼 Ինտերիեր և դեկոր", True, "home"),
    ("home_kitchen", "🍽 Սպասք և խոհանոց", True, "home"),
    ("home_textile", "🛏 Տեքստիլ", True, "home"),
    ("home_garden", "🌱 Այգի և բանջարանոց", True, "home"),
    ("home_plants", "🪴 Բույսեր", True, "home"),
    ("home_build", "🧱 Շինանյութեր", True, "home"),
    ("home_plumbing", "🚿 Սանտեխնիկա", True, "home"),
    ("home_light", "💡 Լուսավորություն", True, "home"),
    ("tools", "🛠 Սարքավորումներ և գործիքներ", True, ""),
    ("tools_power", "🔌 Էլեկտրագործիքներ", True, "tools"),
    ("tools_hand", "🔨 Ձեռքի գործիքներ", True, "tools"),
    ("tools_business", "🏭 Բիզնեսի սարքավորումներ", True, "tools"),
    ("tools_agro", "🚜 Գյուղտեխնիկա", True, "tools"),
    ("tools_medical", "🩺 Բժշկական սարքավորումներ", True, "tools"),
    ("clothes", "👗 Հագուստ և կոշիկ", True, ""),
    ("clothes_women", "👗 Կանացի հագուստ", True, "clothes"),
    ("clothes_men", "👔 Տղամարդու հագուստ", True, "clothes"),
    ("clothes_shoes", "👟 Կոշիկ", True, "clothes"),
    ("clothes_bags", "👜 Պայուսակներ և աքսեսուարներ", True, "clothes"),
    ("clothes_watches", "⌚ Ժամացույցներ", True, "clothes"),
    ("jewelry", "💍 Բիժուտերիա և զարդեր", True, ""),
    ("jewelry_gold", "🥇 Ոսկյա զարդեր", True, "jewelry"),
    ("jewelry_silver", "🥈 Արծաթյա զարդեր", True, "jewelry"),
    ("jewelry_bij", "📿 Բիժուտերիա", True, "jewelry"),
    ("jewelry_hand", "✨ Ձեռագործ զարդեր", True, "jewelry"),
    ("beauty", "💄 Գեղեցկություն և առողջություն", True, ""),
    ("beauty_cosm", "💄 Կոսմետիկա", True, "beauty"),
    ("beauty_perfume", "🌸 Օծանելիք", True, "beauty"),
    ("beauty_care", "🧴 Խնամքի միջոցներ", True, "beauty"),
    ("beauty_health", "💊 Առողջություն", True, "beauty"),
    ("beauty_services", "💅 Գեղեցկության ծառայություններ", True, "beauty"),
    ("kids", "🧸 Մանկական ապրանքներ", True, ""),
    ("kids_clothes", "👶 Մանկական հագուստ", True, "kids"),
    ("kids_toys", "🧸 Խաղալիքներ", True, "kids"),
    ("kids_strollers", "🚼 Մանկասայլակներ", True, "kids"),
    ("kids_furniture", "🛏 Մանկական կահույք", True, "kids"),
    ("kids_school", "🎒 Դպրոցական պարագաներ", True, "kids"),
    ("sport", "⚽ Սպորտ և հանգիստ", True, ""),
    ("sport_goods", "🏋️ Սպորտային ապրանքներ", True, "sport"),
    ("sport_bikes", "🚲 Հեծանիվներ", True, "sport"),
    ("sport_tourism", "🏕 Տուրիզմ և ճամբարային", True, "sport"),
    ("sport_fishing", "🎣 Որս և ձկնորսություն", True, "sport"),
    ("sport_hotels", "🏨 Հյուրանոցներ և հյուրատներ", True, "sport"),
    ("sport_tours", "✈️ Տուրիստական գործակալություններ", True, "sport"),
    ("sport_tickets", "🎟 Տոմսեր և միջոցառումներ", True, "sport"),
    ("hobby", "🎨 Հոբբի և ժամանց", True, ""),
    ("hobby_books", "📚 Գրքեր", True, "hobby"),
    ("hobby_music", "🎸 Երաժշտական գործիքներ", True, "hobby"),
    ("hobby_art", "🎨 Արվեստ և ձեռարվեստ", True, "hobby"),
    ("hobby_collect", "🪙 Կոլեկցիաներ", True, "hobby"),
    ("hobby_games", "🎲 Սեղանի խաղեր", True, "hobby"),
    ("animals", "🐾 Կենդանիներ", True, ""),
    ("animals_dogs", "🐕 Շներ", True, "animals"),
    ("animals_cats", "🐈 Կատուներ", True, "animals"),
    ("animals_birds", "🦜 Թռչուններ", True, "animals"),
    ("animals_fish", "🐠 Ակվարիում", True, "animals"),
    ("animals_farm", "🐄 Գյուղատնտեսական կենդանիներ", True, "animals"),
    ("animals_goods", "🦴 Կենդանիների ապրանքներ", True, "animals"),
    ("food", "🍎 Սնունդ և խմիչք", True, ""),
    ("food_home", "🥧 Տնական սնունդ", True, "food"),
    ("food_farm", "🥕 Մրգեր և բանջարեղեն", True, "food"),
    ("food_drinks", "🍷 Խմիչքներ", True, "food"),
    ("food_sweets", "🍰 Քաղցրավենիք", True, "food"),
    ("gifts", "🎁 Նվերներ", True, ""),
    ("gifts_sets", "🎁 Նվերների հավաքածուներ", True, "gifts"),
    ("gifts_flowers", "💐 Ծաղիկներ", True, "gifts"),
    ("gifts_cert", "🎫 Նվեր-քարտեր", True, "gifts"),
    ("gifts_hand", "🧶 Ձեռագործ նվերներ", True, "gifts"),
    ("services", "🛎 Ծառայություններ", True, ""),
    ("serv_repair", "🔧 Վերանորոգում և շինարարություն", True, "services"),
    ("serv_clean", "🧹 Մաքրման ծառայություններ", True, "services"),
    ("serv_transport", "🚛 Բեռնափոխադրում և տեղափոխություն", True, "services"),
    ("serv_edu", "🎓 Կրթություն և դասընթացներ", True, "services"),
    ("serv_it", "💻 IT և դիզայն", True, "services"),
    ("serv_events", "🎉 Միջոցառումների կազմակերպում", True, "services"),
    ("serv_legal", "⚖️ Իրավաբանական և հաշվապահական", True, "services"),
    ("serv_auto", "🚗 Ավտոծառայություններ", True, "services"),
    ("serv_other", "🛠 Այլ ծառայություններ", True, "services"),
    ("jobs", "💼 Աշխատանք", True, ""),
    ("jobs_vacancy", "📢 Թափուր աշխատատեղեր", True, "jobs"),
    ("jobs_resume", "📄 Ռեզյումեներ", True, "jobs"),
    ("jobs_parttime", "⏱ Կես դրույք և առցանց", True, "jobs"),
    ("business", "🏭 Բիզնես", True, ""),
    ("biz_sale", "🏪 Պատրաստի բիզնես", True, "business"),
    ("biz_partner", "🤝 Գործընկերություն և ներդրումներ", True, "business"),
    ("biz_wholesale", "📦 Մեծածախ", True, "business"),
    ("other", "📦 Այլ", True, ""),
]

_cats: list[dict] = []
_by_id: dict[str, dict] = {}
_base: list[dict] = []   # Sheet-ից կամ լռելյայն ցուցակից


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


# ---- Ադմինի ավելացրած կատեգորիաներ և թաքցվածներ (պահվում են բազայում) ----

def _extras() -> list[dict]:
    try:
        return json.loads(db.kv_get("extra_categories", "[]"))
    except ValueError:
        return []


def _hidden() -> set[str]:
    try:
        return set(json.loads(db.kv_get("hidden_categories", "[]")))
    except ValueError:
        return set()


def _apply(base: list[dict]) -> None:
    """Միավորում է հիմնական ցուցակը, ադմինի ավելացրածները և թաքցվածները."""
    global _cats, _by_id, _base
    _base = base
    ids = {c["id"] for c in base}
    merged = [dict(c) for c in base] + [dict(c) for c in _extras() if c["id"] not in ids]
    hidden = _hidden()
    by_id = {c["id"]: c for c in merged}
    for c in merged:
        if c["id"] in hidden:
            c["active"] = False
        p = by_id.get(c["parent"])
        if c["parent"] and (not p or p["parent"]):
            c["parent"] = ""
    # ենթաբաժինները՝ իրենց ծնողի հետևից (ավելացվածներն էլ)
    order = []
    for c in merged:
        if not c["parent"]:
            order.append(c)
            order += [k for k in merged if k["parent"] == c["id"]]
    _cats = order
    _by_id = {c["id"]: c for c in order}


def _reapply() -> None:
    _apply(_base)


def add_category(name: str, parent: str = "") -> dict:
    """Ադմինը ավելացնում է բաժին կամ ենթաբաժին (Sheet-ից անկախ)."""
    name = name.strip()[:40]
    parent = parent if parent and get(parent) and not get(parent)["parent"] else ""
    cid = "x" + hashlib.md5(f"{parent}/{name}".encode()).hexdigest()[:7]
    extras = [c for c in _extras() if c["id"] != cid]
    extras.append({"id": cid, "name": name, "active": True, "parent": parent})
    db.kv_set("extra_categories", json.dumps(extras, ensure_ascii=False))
    hidden = _hidden() - {cid}
    db.kv_set("hidden_categories", json.dumps(sorted(hidden)))
    _reapply()
    return get(cid)


def set_hidden(cid: str, hide: bool) -> bool:
    if cid not in {c["id"] for c in _cats}:
        return False
    hidden = _hidden()
    hidden = hidden | {cid} if hide else hidden - {cid}
    db.kv_set("hidden_categories", json.dumps(sorted(hidden)))
    _reapply()
    return True


def parse_csv(text: str) -> list[dict]:
    rows = list(csv.reader(io.StringIO(text)))
    if rows and rows[0] and rows[0][0].strip().upper() == "ID":
        rows = rows[1:]
    return _build(rows)


def load_initial() -> None:
    """Գործարկման ժամանակ՝ վերջին պահված տարբերակը կամ լռելյայնը."""
    saved = db.kv_get("categories_json") if config.CATEGORIES_CSV_URL else None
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
