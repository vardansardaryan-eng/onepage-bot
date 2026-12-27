"""Դիտում՝ բաժիններ, քարտեր ⬅️ 1/N ➡️, ցուցակ, որոնում, վաճառողի էջ.

ctx — ցուցակի «հասցեն» կոճակներում.
    c.<category>.<type>   բաժին և տեսակ
    s                     վերջին որոնումը (հարցումը պահվում է kv-ում)
    u.<userId>            վաճառողի ապրանքները
"""
import re

from .. import categories as cats
from .. import config, db, tg
from ..texts import BTN, CONDITIONS, TYPE_PLURAL, TYPES, contact_label
from ..ui import cancel_kb, category_kb, catalog_url, cut, esc, format_ad, main_menu, render, send, send_ad
from .profile import get_profile

PAGE = config.PAGE_SIZE


# ===================== Բաժիններ =====================

def browse_category_kb() -> dict:
    counts = {"all": 0}
    for a in db.active_ads():
        counts[a["category"]] = counts.get(a["category"], 0) + 1
        c = cats.get(a["category"])
        if c and c["parent"]:
            counts[c["parent"]] = counts.get(c["parent"], 0) + 1
        counts["all"] += 1
    kb = category_kb("bc", True, counts)
    url = catalog_url()
    if url:
        kb["inline_keyboard"].append([{"text": "🗂 Բացել կատալոգը (Mini App)", "web_app": {"url": url}}])  # ցանկի վերջում
    return kb


async def ask_browse_category(chat_id):
    return await send(chat_id, "Ընտրեք բաժինը՝", browse_category_kb())


def browse_sub_kb(parent: str) -> dict:
    counts, total = {}, 0
    for a in db.active_ads():
        if cats.in_cat(a["category"], parent):
            counts[a["category"]] = counts.get(a["category"], 0) + 1
            total += 1
    kb = category_kb("bc", False, counts, parent)
    kb["inline_keyboard"].append([{"text": f"📂 Ամբողջ բաժինը ({total})", "callback_data": f"bcx:{parent}"}])
    kb["inline_keyboard"].append([{"text": "⬅️ Բաժիններ", "callback_data": "bback"}])
    return kb


async def on_browse_category(chat_id, msg, cid: str):
    if cid != "all" and cats.has_children(cid):
        return await render(chat_id, msg, f"<b>{esc(cats.name(cid))}</b>\n\nԸնտրեք ենթաբաժինը՝", browse_sub_kb(cid))
    return await show_type_menu(chat_id, msg, cid)


async def show_type_menu(chat_id, msg, cid: str):
    lst = [a for a in db.active_ads() if cats.in_cat(a["category"], cid)]
    counts = {t: sum(1 for a in lst if a["type"] == t) for t in TYPES}
    c = cats.get(cid)
    if c and c["parent"]:
        back = {"text": "⬅️ Հետ", "callback_data": f"bc:{c['parent']}"}
    elif cid != "all" and cats.has_children(cid):
        back = {"text": "⬅️ Հետ", "callback_data": f"bc:{cid}"}
    else:
        back = {"text": "⬅️ Բաժիններ", "callback_data": "bback"}
    rows = [[{"text": f"{TYPE_PLURAL[t]} ({counts[t]})", "callback_data": f"bt:{cid}:{t}"}]
            for t in TYPES if counts[t] or t in ("sell", "buy")]  # վարձակալությունը՝ միայն եթե կա
    rows.append([{"text": f"📂 Բոլորը ({len(lst)})", "callback_data": f"bt:{cid}:all"}])
    rows.append([back])
    return await render(chat_id, msg, f"<b>{esc(cats.name(cid))}</b>\n\nԻ՞նչ եք փնտրում՝", {"inline_keyboard": rows})


# ===================== Ցուցակներ ըստ ctx =====================

def normalize(s: str) -> str:
    s = re.sub(r"[.,;:!?«»\"'()\-]", " ", (s or "").lower())
    return re.sub(r"\s+", " ", s)


def search_ads(query: str) -> list[dict]:
    words = [w for w in normalize(query).split(" ") if w]
    out = []
    for a in db.active_ads():
        hay = normalize(" ".join([a["title"] or "", a["description"] or "", a["location"] or "", a["price"] or "",
                                  cats.name(a["category"]), TYPES.get(a["type"], ""),
                                  CONDITIONS.get(a["condition"] or "", ""), a["shop"] or "", a.get("custom_cat") or ""]))
        if all(w in hay for w in words):
            out.append(a)
    return out


def list_by_ctx(chat_id, ctx: str) -> dict:
    p = (ctx or "").split(".")
    if p[0] == "c":
        cat = p[1] if len(p) > 1 else "all"
        typ = p[2] if len(p) > 2 else "all"
        return {
            "ads": [a for a in db.active_ads() if cats.in_cat(a["category"], cat) and (typ == "all" or a["type"] == typ)],
            "header": f"<b>{esc(cats.name(cat))}</b>" + (f" · {TYPES[typ]}" if typ in TYPES else ""),
            "back": {"text": "⬅️ Հետ", "callback_data": f"bcx:{cat}"},
            "empty": "😕 Այստեղ դեռ հայտարարություններ չկան։",
        }
    if p[0] == "s":
        query = db.kv_get(f"q_{chat_id}", "")
        return {"ads": search_ads(query) if query else [], "header": f"🔎 <b>«{esc(query)}»</b>",
                "back": None, "empty": "😕 Ոչինչ չի գտնվել։"}
    if p[0] == "u" and len(p) > 1 and p[1].isdigit():
        prof = get_profile(p[1])
        return {
            "ads": [a for a in db.active_ads() if str(a["user_id"]) == p[1]],
            "header": f"🏪 <b>{esc(prof['shop'])}</b>" if prof["type"] == "shop" else "👤 <b>Վաճառողի հայտարարությունները</b>",
            "back": None, "seller": True, "empty": "Այս վաճառողը դեռ ակտիվ հայտարարություններ չունի։",
        }
    return {"ads": [], "header": "", "back": None, "empty": "Ցուցակը հնացել է։"}


async def show_card(chat_id, ctx: str, index: int, msg=None):
    L = list_by_ctx(chat_id, ctx)
    ads = L["ads"]
    n = len(ads)
    if not n:
        return await render(chat_id, msg, (L["header"] + "\n\n" if L["header"] else "") + L["empty"],
                            {"inline_keyboard": [[L["back"]]] if L["back"] else []})
    index %= n
    ad = ads[index]
    rows = []
    if n > 1:
        rows.append([
            {"text": "⬅️", "callback_data": f"cv:{ctx}:{(index - 1) % n}"},
            {"text": f"{index + 1} / {n}", "callback_data": "noop"},
            {"text": "➡️", "callback_data": f"cv:{ctx}:{(index + 1) % n}"},
        ])
    if str(ad["user_id"]) != str(chat_id):
        rows.append([{"text": contact_label(ad["type"]),
                      "callback_data": f"ct:{ad['id']}"}])
    n_ph = len(db.ad_photos(ad))
    if n_ph > 1:
        rows.append([{"text": f"🖼 Բոլոր լուսանկարները ({n_ph})", "callback_data": f"pics:{ad['id']}"}])
    if not L.get("seller"):
        rows.append([{"text": "🏪 Խանութի բոլոր հայտարարությունները" if ad["seller_type"] == "shop" else "👤 Վաճառողի բոլոր հայտարարությունները",
                      "callback_data": f"sl:{ad['user_id']}"}])
    last = [{"text": "📋 Ցանկով", "callback_data": f"cl:{ctx}:{index // PAGE}"}]
    if L["back"]:
        last.append(L["back"])
    rows.append(last)
    text = (L["header"] + "\n\n" if L["header"] else "") + format_ad(ad)
    return await render(chat_id, msg, text, {"inline_keyboard": rows}, photo=ad["photo"] or "")


async def show_list(chat_id, ctx: str, page: int, msg=None):
    L = list_by_ctx(chat_id, ctx)
    ads = L["ads"]
    if not ads:
        return await show_card(chat_id, ctx, 0, msg)
    pages = max(1, -(-len(ads) // PAGE))
    page = min(max(0, page), pages - 1)
    start = page * PAGE
    items = ads[start:start + PAGE]
    lines = []
    for i, a in enumerate(items):
        extra = " · ".join(x for x in [
            f"🏪 {esc(a['shop'])}" if a["seller_type"] == "shop" and a["shop"] else "",
            f"📍 {esc(cut(a['location'], 25))}" if a["location"] else "",
        ] if x)
        cond = CONDITIONS.get(a["condition"] or "")
        lines.append(f"{start + i + 1}. <b>{esc(cut(a['title'], 60))}</b>" + (" 📷" if a["photo"] else "") + "\n"
                     f"     💵 {esc(cut(a['price'], 30))}" + (f" · {cond}" if cond else "")
                     + (f"\n     {extra}" if extra else ""))
    text = ((L["header"] + "\n") if L["header"] else "") + f"📦 {len(ads)} հայտարարություն" \
        + (f" · էջ {page + 1}/{pages}" if pages > 1 else "") + "\n\n" + "\n\n".join(lines) \
        + "\n\n👇 Սեղմեք հայտարարության վրա՝ քարտը բացելու համար"
    rows = [[{"text": f"{start + i + 1}. {cut(a['title'], 28)} · {cut(a['price'], 14)}",
              "callback_data": f"v:{ctx}:{start + i}"}] for i, a in enumerate(items)]
    if pages > 1:
        rows.append([
            {"text": "⬅️", "callback_data": f"cl:{ctx}:{page - 1}"} if page > 0 else {"text": " ", "callback_data": "noop"},
            {"text": f"{page + 1} / {pages}", "callback_data": "noop"},
            {"text": "➡️", "callback_data": f"cl:{ctx}:{page + 1}"} if page < pages - 1 else {"text": " ", "callback_data": "noop"},
        ])
    last = [{"text": "🖼 Քարտերով", "callback_data": f"cv:{ctx}:{start}"}]
    if L["back"]:
        last.append(L["back"])
    rows.append(last)
    return await render(chat_id, msg, text, {"inline_keyboard": rows})


# ===================== Որոնում =====================

async def ask_search(chat_id):
    db.set_state(chat_id, {"step": "search"})
    return await send(chat_id, "🔎 Գրեք բանալի բառ(եր)ը (օր.՝ «iPhone 13», «դրել», «ականջօղեր արծաթ»)՝", cancel_kb())


async def start_search(chat_id, query: str):
    query = (query or "").strip()
    if not 2 <= len(query) <= 60:
        db.set_state(chat_id, {"step": "search"})
        return await send(chat_id, "Բանալի բառը պետք է լինի 2–60 նիշ։ Փորձեք կրկին՝", cancel_kb())
    db.clear_state(chat_id)
    db.kv_set(f"q_{chat_id}", query)
    found = search_ads(query)
    if not found:
        return await main_menu(chat_id, f"😕 «{esc(query)}» հարցմամբ ոչինչ չի գտնվել։ Փորձեք այլ բառ։")
    await main_menu(chat_id, f"🔎 «{esc(query)}» — գտնվել է {len(found)} հայտարարություն")
    return await show_card(chat_id, "s", 0, None)


# ===================== Մեկ հայտարարություն =====================

def ad_card_kb(ad: dict, viewer_id) -> dict | None:
    rows = []
    n_ph = len(db.ad_photos(ad))
    if n_ph > 1:
        rows.append([{"text": f"🖼 Բոլոր լուսանկարները ({n_ph})", "callback_data": f"pics:{ad['id']}"}])
    if str(ad["user_id"]) != str(viewer_id):
        rows.append([{"text": contact_label(ad["type"]),
                      "callback_data": f"ct:{ad['id']}"}])
    rows.append([{"text": "🏪 Խանութի բոլոր հայտարարությունները" if ad["seller_type"] == "shop" else "👤 Վաճառողի բոլոր հայտարարությունները",
                  "callback_data": f"sl:{ad['user_id']}"}])
    return {"inline_keyboard": rows}


async def show_ad_by_id(chat_id, ad_id: str):
    ad = db.get_ad(ad_id.strip())
    if not ad or ad["status"] != "active" or db.is_banned(ad["user_id"]):
        return await send(chat_id, "Հայտարարությունը չի գտնվել։")
    return await send_ad(chat_id, ad, ad_card_kb(ad, chat_id))


async def show_seller_ads(chat_id, seller_id: str, msg=None):
    if not str(seller_id).isdigit():
        return await send(chat_id, "Վաճառողը չի գտնվել։")
    return await show_card(chat_id, f"u.{seller_id}", 0, msg)


async def send_all_photos(chat_id, ad_id: str):
    ad = db.get_ad(ad_id)
    if not ad or (ad["status"] != "active" and str(ad["user_id"]) != str(chat_id)):
        return await send(chat_id, "Հայտարարությունը չի գտնվել։")
    photos = db.ad_photos(ad)
    if not photos:
        return await send(chat_id, "Այս հայտարարությունը լուսանկարներ չունի։")
    media = [{"type": "photo", "media": p["f"]} for p in photos]
    media[0]["caption"] = f"🖼 {esc(cut(ad['title'], 200))}"
    if len(media) == 1:
        return await tg.call("sendPhoto", chat_id=chat_id, photo=media[0]["media"], caption=media[0]["caption"])
    return await tg.call("sendMediaGroup", chat_id=chat_id, media=media)
