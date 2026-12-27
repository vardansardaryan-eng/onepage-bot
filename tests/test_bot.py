"""Ամբողջական սցենարների թեստեր՝ կեղծ Telegram API-ով (ցանց չի օգտագործվում).

Գործարկում.  python -m pytest -q
"""
import asyncio
import json
import os

os.environ.setdefault("BOT_TOKEN", "TEST:TOKEN")
os.environ.setdefault("ADMIN_IDS", "1")
os.environ.setdefault("PUBLIC_URL", "https://bot.example.com")

import pytest  # noqa: E402

from app import categories as cats  # noqa: E402
from app import db, tg  # noqa: E402
from app.handlers import broadcast, core  # noqa: E402
from app.handlers.admin_tools import import_csv  # noqa: E402

ADMIN, ALICE, BOB = 1, 5, 7


class FakeTG:
    def __init__(self):
        self.calls = []

    async def call(self, method, **p):
        self.calls.append((method, p))
        if method == "getMe":
            return {"ok": True, "result": {"username": "OnePageAm_Bot"}}
        return {"ok": True, "result": {"message_id": 100}}

    def sent(self, chat_id=None, method=None):
        return [p for m, p in self.calls
                if m != "answerCallbackQuery" and (method is None or m == method)
                and (chat_id is None or str(p.get("chat_id")) == str(chat_id))]

    def last_text(self, chat_id):
        for m, p in reversed(self.calls):
            if str(p.get("chat_id")) == str(chat_id) and (p.get("text") or p.get("caption") or (p.get("media") or {}).get("caption")):
                return p.get("text") or p.get("caption") or p["media"]["caption"]
        return ""

    def last_kb(self, chat_id):
        for m, p in reversed(self.calls):
            if str(p.get("chat_id")) == str(chat_id) and p.get("reply_markup"):
                return p["reply_markup"]
        return {}


@pytest.fixture()
def fake(monkeypatch):
    db.init(":memory:")
    cats.load_initial()
    f = FakeTG()
    monkeypatch.setattr(tg, "call", f.call)
    return f


_uid = [0]


def msg(uid, text="", **extra):
    _uid[0] += 1
    m = {"message_id": _uid[0], "chat": {"id": uid, "type": "private"},
         "from": {"id": uid, "first_name": f"U{uid}", "username": f"user{uid}"}, "text": text}
    m.update(extra)
    asyncio.run(core.process_update({"update_id": _uid[0], "message": m}))


def cb(uid, data, photo=False):
    _uid[0] += 1
    message = {"message_id": 50, "chat": {"id": uid}}
    if photo:
        message["photo"] = [{"file_id": "x"}]

    async def go():
        await core.process_update({"update_id": _uid[0], "callback_query": {
            "id": "q", "data": data, "from": {"id": uid, "first_name": f"U{uid}"}, "message": message}})
        await asyncio.sleep(0)  # answerCallbackQuery task
    asyncio.run(go())


def buttons(kb):
    return [b.get("callback_data") or b.get("text") for row in kb.get("inline_keyboard", []) for b in row]


def create_ad(uid, title="iPhone 13 Pro", cat="phones_mobile", photo=True):
    msg(uid, "➕ Տեղադրել հայտարարություն")
    if db.get_user(uid)["seller_type"] == "":
        cb(uid, "pt:shop:newad")
        msg(uid, "@techshop")
    cb(uid, "nt:sell")
    cb(uid, f"nc:{cat}")
    cb(uid, "nd:used")
    msg(uid, title)
    msg(uid, "Լավ վիճակում, 128GB")
    msg(uid, "420 000 ֏")
    msg(uid, "Երևան")
    if photo:
        msg(uid, "", photo=[{"file_id": "S", "width": 90}, {"file_id": "M", "width": 320}, {"file_id": "L", "width": 1280}])
        msg(uid, "✅ Պատրաստ է")
    else:
        msg(uid, "⏭ Բաց թողնել")
    cb(uid, "publish")
    return db.q("SELECT * FROM ads WHERE user_id=? ORDER BY rowid DESC LIMIT 1", uid)[0]


def test_new_ad_moderation_and_browse(fake):
    msg(ALICE, "/start")
    assert "Բարի գալուստ" in fake.last_text(ALICE)
    ad = create_ad(ALICE)
    assert ad["status"] == "pending" and ad["photo"] == "L" and ad["thumb"] == "M"
    assert ad["seller_type"] == "shop" and ad["shop"] == "@techshop" and ad["condition"] == "used"
    assert any("մոդերացիայի" in (p.get("text") or "") for p in fake.sent(ADMIN))
    cb(ADMIN, f"mok:{ad['id']}")
    assert db.get_ad(ad["id"])["status"] == "active"
    assert "հաստատվել" in fake.last_text(ALICE)

    # դիտում՝ բաժիններ քանակներով, ապա քարտ
    msg(BOB, "🛍 Ապրանքներ")
    kb = fake.last_kb(BOB)
    assert any("(1)" in b["text"] for row in kb["inline_keyboard"] for b in row if b.get("callback_data") == "bc:phones")
    assert kb["inline_keyboard"][-1][0].get("web_app")  # Mini App կոճակը՝ ցանկի վերջում
    cb(BOB, "bc:phones")
    cb(BOB, "bt:phones:sell")
    assert "iPhone 13 Pro" in fake.last_text(BOB)
    assert f"ct:{ad['id']}" in buttons(fake.last_kb(BOB))

    # կապ վաճառողի հետ և պատասխան
    cb(BOB, f"ct:{ad['id']}")
    msg(BOB, "Բարև, դեռ վաճառվու՞մ է")
    assert "Նոր հաղորդագրություն" in fake.last_text(ALICE)
    cb(ALICE, f"rp:{BOB}:{ad['id']}")
    msg(ALICE, "Այո")
    assert "Պատասխան" in fake.last_text(BOB)


def test_subcategories_search_and_list(fake):
    msg(ADMIN, "/start")
    create_ad(ADMIN, "Հյուրատուն Դիլիջանում", "sport_hotels", photo=False)
    create_ad(ADMIN, "Samsung S23", "phones_mobile", photo=False)
    assert all(a["status"] == "active" for a in db.active_ads())  # ադմինը՝ առանց մոդերացիայի
    cb(BOB, "bc:sport")
    assert "bcx:sport" in buttons(fake.last_kb(BOB))
    cb(BOB, "bcx:sport")
    cb(BOB, "bt:sport:all")
    assert "Դիլիջան" in fake.last_text(BOB)
    msg(BOB, "/search samsung")
    assert "Samsung" in fake.last_text(BOB)
    cb(BOB, "cl:s:0")
    assert "1 հայտարարություն" in fake.last_text(BOB)


def test_edit_sold_and_owner_checks(fake):
    ad = create_ad(ADMIN, "Ականջօղ", "jewelry_silver", photo=False)
    cb(ADMIN, f"ef:{ad['id']}:price")
    msg(ADMIN, "9000 ֏")
    assert db.get_ad(ad["id"])["price"] == "9000 ֏"
    cb(BOB, f"sold:{ad['id']}")  # ուրիշի հայտարարություն
    assert db.get_ad(ad["id"])["status"] == "active"
    cb(ADMIN, f"sold:{ad['id']}")
    assert db.get_ad(ad["id"])["status"] == "closed"


def test_referral_points_and_ban(fake):
    msg(ALICE, "/start")
    msg(BOB, f"/start r{ALICE}")      # նոր օգտատեր՝ +10
    msg(BOB, f"/start r{ALICE}")      # կրկնակի՝ չի հաշվվում
    msg(ALICE, f"/start r{ALICE}")    # ինքն իրեն՝ չի հաշվվում
    u = db.get_user(ALICE)
    assert u["points"] == 10 and u["invites"] == 1
    cb(ADMIN, f"apd:{ALICE}")
    msg(ADMIN, "3")
    msg(ADMIN, "Կեղծ հաշիվ")
    assert db.get_user(ALICE)["points"] == 7
    assert "հանվել է <b>3</b>" in fake.last_text(ALICE)

    msg(ADMIN, f"/ban {BOB} Սպամ")
    assert db.is_banned(BOB)
    n = len(fake.sent(BOB))
    msg(BOB, "🛍 Ապրանքներ")
    assert len(fake.sent(BOB)) == n  # ծանուցումը արդեն ստացել է, այլևս չի պատասխանում
    msg(ADMIN, f"/unban {BOB}")
    assert not db.is_banned(BOB)


def test_broadcast(fake):
    for u in (ALICE, BOB, ADMIN):
        msg(u, "/start")
    cb(ADMIN, "bca")
    msg(ADMIN, "Բարև բոլորին")

    async def go():
        await core.process_update({"update_id": 999, "callback_query": {
            "id": "q", "data": "bcgo", "from": {"id": ADMIN, "first_name": "A"},
            "message": {"message_id": 50, "chat": {"id": ADMIN}}}})
        for _ in range(200):  # սպասել, մինչև ուղարկումն ավարտվի
            if broadcast.JOB is None:
                return
            await asyncio.sleep(0.02)
    asyncio.run(go())
    assert len([p for m, p in fake.calls if m == "copyMessage"]) == 3


def test_categories_csv():
    rows = cats.parse_csv("ID,Անվանում,Ակտիվ,Ծնող (ID)\nphones,📱 Հեռ,TRUE,\nsport,⚽ Սպորտ,TRUE,\n"
                          "sport_h,🏨 Հյուր,TRUE,sport\nbad,Չկա ծնող,TRUE,nope\n,Առանց ID,FALSE,\n")
    ids = {c["id"]: c for c in rows}
    assert ids["sport_h"]["parent"] == "sport" and ids["bad"]["parent"] == ""
    assert any(c["name"] == "Առանց ID" and not c["active"] for c in rows)


def test_import_from_sheets(fake):
    users = "UserID,Username,Անուն,Գրանցման ամսաթիվ,Կարգավիճակ,Վաճառողի տեսակ,Խանութի անուն,Հրավիրող,Միավորներ,Հրավերներ,Արգելափակում (ադմին)\n" \
            "5,ani,Ani,28.11.2026 18:25:40,,shop,@techshop,,20,2,\n7,,Bob,29.11.2026,blocked,,,5,0,0,\n"
    ads = "ID,Ամսաթիվ,UserID,Username,Անուն,Տեսակ,Բաժին,Վերնագիր,Նկարագրություն,Գին,Վայր,PhotoID,Կարգավիճակ,Մերժման պատճառ,Վիճակ,Վաճառող,Խանութ,ThumbID\n" \
          "bca604b9,29.11.2026 16:29:00,5,ani,Ani,sell,sport_hotels,Քոթեջներ Լոռիում,Նկար,35.000֏,Լոռի,PH,active,,new,shop,@techshop,TH\n"
    assert "2 օգտատեր" in import_csv(users)
    assert "1 հայտարարություն" in import_csv(ads)
    assert db.get_user(5)["points"] == 20 and db.get_user(7)["blocked_bot"] == 1
    ad = db.get_ad("bca604b9")
    assert ad["thumb"] == "TH" and ad["created_at"].startswith("2026-11-29T16:29")


def test_web_endpoints(fake, monkeypatch):
    from app import web
    create_ad(ADMIN, "Նվերների տուփ", "gifts_sets")

    async def fake_download(file_id):
        return b"\xff\xd8JPEG" + file_id.encode()
    monkeypatch.setattr(tg, "download_file", fake_download)

    async def asgi(method, path, body=b"", headers=None, query=b""):
        sent = []
        scope = {"type": "http", "method": method, "path": path, "query_string": query, "root_path": "",
                 "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
                 "scheme": "https", "server": ("t", 443), "client": ("c", 1), "http_version": "1.1"}

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        async def send(m):
            sent.append(m)
        await web.app.router(scope, receive, send)
        status = sent[0]["status"]
        data = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
        return status, data

    st, data = asyncio.run(asgi("GET", "/api/catalog"))
    j = json.loads(data)
    assert st == 200 and j["bot"] == "OnePageAm_Bot" and j["ads"][0]["t"] == "Նվերների տուփ"
    ad_id = j["ads"][0]["id"]
    st, data = asyncio.run(asgi("GET", f"/img/{ad_id}"))
    assert st == 200 and data.endswith(b"M")
    st, data = asyncio.run(asgi("GET", f"/img/{ad_id}", query=b"full=1"))
    assert data.endswith(b"L")
    st, _ = asyncio.run(asgi("GET", "/catalog"))
    assert st == 200
    # webhook՝ առանց գաղտնի բանալու → 403
    st, _ = asyncio.run(asgi("POST", "/webhook", b"{}"))
    assert st == 403
    from app import config
    st, _ = asyncio.run(asgi("POST", "/webhook", b'{"update_id":1}',
                             {"X-Telegram-Bot-Api-Secret-Token": config.WEBHOOK_SECRET}))
    assert st == 200


def test_button_styles():
    from app.styles import stylize
    kb = stylize({"inline_keyboard": [[{"text": "✅ Հրապարակել", "callback_data": "publish"},
                                       {"text": "❌ Չեղարկել", "callback_data": "discard"}],
                                      [{"text": "🗂 Կատալոգ", "web_app": {"url": "https://x"}}],
                                      [{"text": "📱 Հեռախոսներ", "callback_data": "bc:phones"}]]})
    styles = [b.get("style") for row in kb["inline_keyboard"] for b in row]
    assert styles == ["success", "danger", "primary", None]
    menu = stylize({"keyboard": [[{"text": "➕ Տեղադրել հայտարարություն"}], [{"text": "❌ Չեղարկել"}]]})
    assert [r[0]["style"] for r in menu["keyboard"]] == ["success", "danger"]


def _signed_init(user_id, token="TEST:TOKEN"):
    import hashlib
    import hmac
    import time
    from urllib.parse import urlencode
    fields = {"auth_date": str(int(time.time())), "query_id": "AAA",
              "user": json.dumps({"id": user_id, "first_name": "Ani"}, separators=(",", ":"))}
    check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def test_my_ads_api(fake):
    from app import web
    a1 = create_ad(ALICE, "Ականջօղ արծաթ", "jewelry_silver", photo=False)
    cb(ADMIN, f"mok:{a1['id']}")
    create_ad(BOB, "Ուրիշի ապրանք", "gifts_sets", photo=False)

    async def call(method, path, body=None, init=None):
        sent = []
        headers = [(b"content-type", b"application/json")]
        if init:
            headers.append((b"x-init-data", init.encode()))
        scope = {"type": "http", "method": method, "path": path, "query_string": b"", "root_path": "",
                 "headers": headers, "scheme": "https", "server": ("t", 443), "client": ("c", 1), "http_version": "1.1"}

        async def receive():
            return {"type": "http.request", "body": json.dumps(body or {}).encode(), "more_body": False}

        async def send(m):
            sent.append(m)
        await web.app.router(scope, receive, send)
        return sent[0]["status"], json.loads(b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body") or b"{}")

    init = _signed_init(ALICE)
    assert web.verify_init_data(init)["id"] == ALICE
    assert web.verify_init_data(init.replace("Ani", "Eve")) is None          # կեղծված տվյալներ
    st, _ = asyncio.run(call("GET", "/api/my"))
    assert st == 401
    st, j = asyncio.run(call("GET", "/api/my", init=init))
    assert st == 200 and [a["t"] for a in j["ads"]] == ["Ականջօղ արծաթ"] and j["moderation"] is True

    # գինը՝ առանց մոդերացիայի, անվանումը՝ կրկին մոդերացիա
    st, j = asyncio.run(call("POST", f"/api/my/{a1['id']}/edit", {"price": "8000 ֏"}, init))
    assert st == 200 and j["ad"]["p"] == "8000 ֏" and j["ad"]["s"] == "active"
    st, j = asyncio.run(call("POST", f"/api/my/{a1['id']}/edit", {"title": "Ականջօղեր արծաթե"}, init))
    assert j["ad"]["s"] == "pending"
    st, j = asyncio.run(call("POST", f"/api/my/{a1['id']}/edit", {"title": "x"}, init))
    assert st == 400
    # ուրիշի ապրանք
    bob_ad = db.q("SELECT id FROM ads WHERE user_id=?", BOB)[0]["id"]
    st, _ = asyncio.run(call("POST", f"/api/my/{bob_ad}/status", {"action": "delete"}, init))
    assert st == 400 and db.get_ad(bob_ad)["status"] != "deleted"
    # վաճառված → վերաակտիվացում → ջնջում
    st, j = asyncio.run(call("POST", f"/api/my/{a1['id']}/status", {"action": "sold"}, init))
    assert j["ad"]["s"] == "closed"
    st, j = asyncio.run(call("POST", f"/api/my/{a1['id']}/status", {"action": "reopen"}, init))
    assert j["ad"]["s"] == "pending"
    st, j = asyncio.run(call("POST", f"/api/my/{a1['id']}/status", {"action": "delete"}, init))
    assert db.get_ad(a1["id"])["status"] == "deleted"


def test_my_ads_bot_many(fake):
    for i in range(7):
        create_ad(ADMIN, f"Ապրանք {i}", "gifts_sets", photo=False)
    n = len(fake.sent(ADMIN, "sendPhoto")) + len(fake.sent(ADMIN, "sendMessage"))
    msg(ADMIN, "📋 Իմ ապրանքները")
    kb = fake.last_kb(ADMIN)
    assert kb["inline_keyboard"][0][0]["web_app"]["url"].endswith("/catalog?tab=my")
    assert "myall" in buttons(kb)
    assert len(fake.sent(ADMIN, "sendPhoto")) + len(fake.sent(ADMIN, "sendMessage")) == n + 1  # միայն ամփոփում
    start = len(fake.calls)
    cb(ADMIN, "myall")
    assert any("Ապրանք 0" in (p.get("text") or "") for m, p in fake.calls[start:])


def test_my_ads_buttons_after_cards(fake):
    create_ad(ADMIN, "Ապրանք Ա", "gifts_sets", photo=False)
    start = len(fake.calls)
    msg(ADMIN, "📋 Իմ ապրանքները")
    out = [p for m, p in fake.calls[start:] if m in ("sendMessage", "sendPhoto")]
    assert "Ապրանք Ա" in out[0]["text"]                       # նախ ապրանքը
    assert "web_app" in out[-1]["reply_markup"]["inline_keyboard"][0][0]  # կոճակները՝ վերջում


def test_backup_and_restore(fake, monkeypatch):
    from app import backup
    docs = []

    async def fake_doc(chat_id, name, content, caption="", reply_markup=None):
        docs.append((chat_id, name, content, caption))
        return {"ok": True, "result": {"document": {"file_id": "F0"}}}
    monkeypatch.setattr(tg, "send_document", fake_doc)

    create_ad(ADMIN, "Պահպանվող ապրանք", "gifts_sets", photo=False)
    msg(ADMIN, "/backup")
    chat, name, data, caption = docs[-1]
    assert chat == ADMIN and name.endswith(".db.gz") and "Օգտատերեր" in caption
    assert db.kv_get("last_backup")

    # տվյալները «կորչում են», ապա վերականգնվում են ֆայլից
    db.ex("DELETE FROM ads")
    assert not db.active_ads()

    async def fake_download(file_id):
        return data
    monkeypatch.setattr(tg, "download_file", fake_download)
    msg(ADMIN, "/restore")
    msg(ADMIN, "", document={"file_id": "F", "file_name": name})
    assert [a["title"] for a in db.active_ads()] == ["Պահպանվող ապրանք"]
    assert "վերականգնված" in fake.last_text(ADMIN)
    assert len(docs) == 2  # վերականգնումից առաջ՝ անվտանգության պահուստ

    assert backup.restore(b"not a db").startswith("Սա պահուստի ֆայլ չէ")
    # ոչ ադմինը չի կարող
    msg(ALICE, "/restore")
    assert db.get_state(ALICE) is None


def test_restore_by_button(fake, monkeypatch):
    files = {}

    async def fake_doc(chat_id, name, content, caption="", reply_markup=None):
        fid = f"file{len(files)}"
        files[fid] = content
        fake.calls.append(("sendDocument", {"chat_id": chat_id, "caption": caption, "reply_markup": reply_markup}))
        return {"ok": True, "result": {"document": {"file_id": fid}}}

    async def fake_download(file_id):
        return files.get(file_id)
    monkeypatch.setattr(tg, "send_document", fake_doc)
    monkeypatch.setattr(tg, "download_file", fake_download)

    create_ad(ADMIN, "Առաջին ապրանք", "gifts_sets", photo=False)
    msg(ADMIN, "💾 Պահուստներ")
    cb(ADMIN, "bkpnow")
    kb = fake.last_kb(ADMIN)
    bid = kb["inline_keyboard"][0][0]["callback_data"].split(":")[1]
    assert kb["inline_keyboard"][0][0]["style"] == "danger"

    create_ad(ADMIN, "Երկրորդ ապրանք", "gifts_sets", photo=False)
    assert len(db.active_ads()) == 2
    msg(ADMIN, "💾 Պահուստներ")
    assert f"rst:{bid}" in buttons(fake.last_kb(ADMIN))
    cb(ADMIN, f"rst:{bid}")
    assert "Վերականգնե՞լ" in fake.last_text(ADMIN) and f"rsty:{bid}" in buttons(fake.last_kb(ADMIN))
    cb(ALICE, f"rsty:{bid}")             # ոչ ադմին՝ ոչինչ
    assert len(db.active_ads()) == 2
    cb(ADMIN, f"rsty:{bid}")
    assert [a["title"] for a in db.active_ads()] == ["Առաջին ապրանք"]
    assert "վերականգնված" in fake.last_text(ADMIN)


def test_rent_ad_without_condition(fake):
    msg(ALICE, "➕ Տեղադրել հայտարարություն")
    cb(ALICE, "pt:person:newad")
    start_kb = fake.last_kb(ALICE)
    assert {"nt:sell", "nt:buy", "nt:rent", "nt:rentw"} <= set(buttons(start_kb))
    cb(ALICE, "nt:rent")
    cb(ALICE, "nc:realty")                      # ունի ենթաբաժիններ
    assert "nc:realty_apart" in buttons(fake.last_kb(ALICE))
    cb(ALICE, "nc:realty_apart")
    assert db.get_state(ALICE)["step"] == "title"   # վիճակը չի հարցվում
    msg(ALICE, "2 սենյականոց բնակարան Կենտրոնում")
    msg(ALICE, "Վերանորոգված, կահավորված")
    assert "վարձավճարը" in fake.last_text(ALICE)
    msg(ALICE, "ամսական 300 000 ֏")
    msg(ALICE, "Երևան, Կենտրոն")
    msg(ALICE, "⏭ Բաց թողնել")
    cb(ALICE, "publish")
    ad = db.q("SELECT * FROM ads WHERE user_id=?", ALICE)[0]
    assert ad["type"] == "rent" and ad["category"] == "realty_apart" and ad["condition"] == ""
    cb(ADMIN, f"mok:{ad['id']}")
    cb(BOB, "bcx:realty")
    kb = fake.last_kb(BOB)
    assert any(b["text"].startswith("🔑 Վարձով տրվողներ (1)") for row in kb["inline_keyboard"] for b in row)
    cb(BOB, "bt:realty:rent")
    assert "Կապվել վարձատուի հետ" in str(fake.last_kb(BOB))


def test_custom_category_and_admin_promote(fake):
    msg(ALICE, "➕ Տեղադրել հայտարարություն")
    cb(ALICE, "pt:person:newad")
    cb(ALICE, "nt:sell")
    assert "ncx:root" in buttons(fake.last_kb(ALICE))
    cb(ALICE, "nc:sport")
    assert "ncx:sport" in buttons(fake.last_kb(ALICE))
    cb(ALICE, "ncx:sport")
    msg(ALICE, "Ձկնորսական կարթեր")
    cb(ALICE, "nd:new")
    for t in ("Կարթերի հավաքածու", "50 հատ, տարբեր չափսերի", "5000 ֏", "Երևան", "⏭ Բաց թողնել"):
        msg(ALICE, t)
    cb(ALICE, "publish")
    ad = db.q("SELECT * FROM ads WHERE user_id=?", ALICE)[0]
    assert ad["category"] == "sport" and ad["custom_cat"] == "Ձկնորսական կարթեր"
    mod_kb = fake.last_kb(ADMIN)
    assert f"addcc:{ad['id']}" in buttons(mod_kb)
    assert "✍️ Ձկնորսական կարթեր" in fake.last_text(ADMIN)

    cb(ADMIN, f"addcc:{ad['id']}")
    ad = db.get_ad(ad["id"])
    assert ad["custom_cat"] == "" and cats.get(ad["category"])["parent"] == "sport"
    assert cats.name(ad["category"]).endswith("Ձկնորսական կարթեր")
    assert db.kv_get("extra_categories")       # պահված է բազայում


def test_admin_category_commands(fake):
    msg(ADMIN, "/addcat auto Էլեկտրոմոբիլներ")
    new = [c for c in cats.children("auto") if c["name"] == "Էլեկտրոմոբիլներ"]
    assert new
    msg(ADMIN, "/hidecat realty_abroad")
    assert not cats.is_active("realty_abroad")
    msg(ADMIN, "/showcat realty_abroad")
    assert cats.is_active("realty_abroad")
    msg(ALICE, "/addcat Չպետք է")              # ոչ ադմին
    assert not [c for c in cats.all_cats() if c["name"] == "Չպետք է"]
    msg(ADMIN, "/cats")
    assert "realty_apart" in fake.last_text(ADMIN) or any("realty_apart" in (p.get("text") or "") for p in fake.sent(ADMIN))


def test_old_database_migration(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE ads (id TEXT PRIMARY KEY, created_at TEXT, user_id INTEGER, username TEXT, name TEXT, type TEXT,"
              " category TEXT, title TEXT, description TEXT, price TEXT, location TEXT, photo TEXT DEFAULT '', thumb TEXT DEFAULT '',"
              " status TEXT DEFAULT 'active', note TEXT DEFAULT '', condition TEXT DEFAULT '', seller_type TEXT DEFAULT '', shop TEXT DEFAULT '')")
    c.execute("INSERT INTO ads(id,user_id,type,category,title,description,price,location) VALUES('a',1,'sell','gifts','t','dddddd','1','l')")
    c.commit(); c.close()
    db.init(str(path))
    assert db.get_ad("a")["custom_cat"] == ""


def test_gift_shop_flow(fake):
    # ադմինը ավելացնում է նվեր
    msg(ADMIN, "/start")
    cb(ADMIN, "gadd")
    for t in ("Սուրճի բաժակ", "Կերամիկական, 1PAGE լոգոյով", "15", "2", "⏭ Բաց թողնել"):
        msg(ADMIN, t)
    g = db.one("SELECT * FROM gifts")
    assert g["title"] == "Սուրճի բաժակ" and g["cost"] == 15 and g["stock"] == 2

    # Alice-ը միավորներ չունի
    msg(ALICE, "/start")
    cb(ALICE, "gshop:0")
    assert "gneed" in buttons(fake.last_kb(ALICE))
    # հրավերներից ստանում է 20 միավոր
    from app.handlers.points import change_points
    change_points(ALICE, 20, "test")
    cb(ALICE, "gshop:0")
    assert f"gget:{g['id']}" in buttons(fake.last_kb(ALICE))
    cb(ALICE, f"gget:{g['id']}")
    cb(ALICE, f"ggo:{g['id']}")
    assert db.get_state(ALICE)["step"] == "gift_contact"
    msg(ALICE, "", contact={"phone_number": "37499123456", "first_name": "Ani"})
    r = db.one("SELECT * FROM redemptions")
    assert r["status"] == "pending" and r["contact"].startswith("+37499123456")
    assert db.get_user(ALICE)["points"] == 5 and db.one("SELECT stock FROM gifts")["stock"] == 1
    assert "Նվերի հայտ" in fake.last_text(ADMIN)

    # մերժում → վերադարձ
    cb(ADMIN, f"gar:{r['id']}")
    msg(ADMIN, "Ժամանակավորապես չկա")
    assert db.get_user(ALICE)["points"] == 20 and db.one("SELECT stock FROM gifts")["stock"] == 2
    assert "վերադարձվել" in fake.last_text(ALICE)

    # նոր հայտ → հաստատում → հանձնված
    cb(ALICE, f"ggo:{g['id']}")
    msg(ALICE, "+374 99 123456, Երևան")
    r2 = db.one("SELECT * FROM redemptions WHERE status='pending'")
    cb(ALICE, f"gaa:{r2['id']}")                       # ոչ ադմին
    assert db.one("SELECT status FROM redemptions WHERE id=?", r2["id"])["status"] == "pending"
    cb(ADMIN, f"gaa:{r2['id']}")
    cb(ADMIN, f"gad:{r2['id']}")
    assert db.one("SELECT status FROM redemptions WHERE id=?", r2["id"])["status"] == "delivered"
    cb(ALICE, "myreq")
    assert "Հանձնված" in fake.last_text(ALICE) and "Մերժված" in fake.last_text(ALICE)


def test_admin_panel(fake):
    msg(ADMIN, "/start")
    rows = [b["text"] for r in fake.last_kb(ADMIN)["keyboard"] for b in r]
    assert "🛠 Ադմին" in rows and "🛡 Մոդերացիա" not in rows
    msg(ALICE, "/start")
    assert "🛠 Ադմին" not in [b["text"] for r in fake.last_kb(ALICE)["keyboard"] for b in r]
    msg(ADMIN, "🛠 Ադմին")
    assert "Ադմինի վահանակ" in fake.last_text(ADMIN)
    panel = [b["text"] for r in fake.last_kb(ADMIN)["keyboard"] for b in r]
    assert {"🛡 Մոդերացիա", "🎁 Նվերներ", "💾 Պահուստներ", "⬅️ Գլխավոր մենյու"} <= set(panel)
    msg(ADMIN, "🎁 Նվերներ")
    assert "gadd" in buttons(fake.last_kb(ADMIN))
    msg(ALICE, "🛠 Ադմին")                      # ոչ ադմին
    assert "Ադմինի վահանակ" not in fake.last_text(ALICE)
    msg(ADMIN, "⬅️ Գլխավոր մենյու")
    assert "🛠 Ադմին" in [b["text"] for r in fake.last_kb(ADMIN)["keyboard"] for b in r]



def test_album_photos_do_not_break_session(fake):
    """Ալբոմով մի քանի լուսանկար՝ սեսիան չպետք է ընդհատվի (սխալ #album)."""
    msg(ALICE, "➕ Տեղադրել հայտարարություն")
    cb(ALICE, "pt:person:newad")
    cb(ALICE, "nt:rent")
    cb(ALICE, "nc:realty_apart")
    for t in ("3 սենյականոց բնակարան", "Արևկող, կահավորված", "ամսական 400 000 ֏", "Երևան"):
        msg(ALICE, t)
    start = len(fake.calls)
    for i in range(6):  # ալբոմ՝ 6 լուսանկար
        msg(ALICE, "", photo=[{"file_id": f"s{i}", "width": 90}, {"file_id": f"m{i}", "width": 320},
                              {"file_id": f"L{i}", "width": 1280}], media_group_id="G1")
    replies = [p for m, p in fake.calls[start:] if m == "sendMessage" and str(p.get("chat_id")) == str(ALICE)]
    assert len(replies) == 1 and "ստացվեցին" in replies[0]["text"]     # մեկ պատասխան ամբողջ ալբոմի համար
    msg(ALICE, "✅ Պատրաստ է")
    msg(ALICE, "", photo=[{"file_id": "late", "width": 1280}], media_group_id="G1")   # ուշացած
    msg(ALICE, "ինչ-որ տեքստ")
    assert db.get_state(ALICE)["step"] == "confirm"                     # սեսիան պահպանված է
    cb(ALICE, "publish")
    ad = db.q("SELECT * FROM ads WHERE user_id=?", ALICE)[0]
    assert ad["photo"] == "L0" and ad["thumb"] == "m0" and len(db.ad_photos(ad)) == 6
    assert "6 լուսանկար" in fake.last_text(ADMIN) or any("6 լուսանկար" in (p.get("caption") or "") for p in fake.sent(ADMIN))

    cb(ADMIN, f"mok:{ad['id']}")
    cb(BOB, "bt:realty:rent")
    assert f"pics:{ad['id']}" in buttons(fake.last_kb(BOB))
    cb(BOB, f"pics:{ad['id']}")
    group = [p for m, p in fake.calls if m == "sendMediaGroup"][-1]
    assert len(group["media"]) == 6

    # լուսանկարների փոխարինում խմբագրմամբ
    cb(ALICE, f"ef:{ad['id']}:photo")
    msg(ALICE, "", photo=[{"file_id": "N1", "width": 1280}])
    msg(ALICE, "", photo=[{"file_id": "N2", "width": 1280}])
    msg(ALICE, "✅ Պատրաստ է")
    ad = db.get_ad(ad["id"])
    assert [p["f"] for p in db.ad_photos(ad)] == ["N1", "N2"] and ad["photo"] == "N1"


def test_contact_deep_link_from_mini_app(fake):
    ad = create_ad(ADMIN, "Քոթեջ Լոռիում", "realty_house", photo=False)
    msg(BOB, f"/start c_{ad['id']}")
    assert db.get_state(BOB) == {"step": "contact", "ad_id": ad["id"]}
    assert "Գրեք ձեր հաղորդագրությունը" in fake.last_text(BOB)
    msg(BOB, "Բարև, ազատ է՞ հունվարի 5-ին")
    assert "Նոր հաղորդագրություն" in fake.last_text(ADMIN)
