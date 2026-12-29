"""Վեբ սերվեր (Starlette)՝ Telegram webhook, Mini App կատալոգ, նկարներ.

Գործարկում.  uvicorn app.web:app --host 0.0.0.0 --port $PORT
"""
import asyncio
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl
import logging
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

from . import categories as cats
from . import config, db, tg
from .handlers import core, my_ads
from .handlers.profile import bot_username
from .texts import CONDITIONS, TYPES

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("web")
logging.getLogger("httpx").setLevel(logging.WARNING)  # չգրանցել URL-ները (դրանցում token կա)
logging.getLogger("httpcore").setLevel(logging.WARNING)

STATIC = Path(__file__).parent / "static"
_tasks: set[asyncio.Task] = set()
_img_cache: "OrderedDict[str, bytes]" = OrderedDict()
IMG_CACHE_MAX = 300


def _spawn(coro) -> None:
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


async def setup_telegram() -> None:
    """Միացնում է webhook-ը և «Կատալոգ» կոճակը (ամեն գործարկման ժամանակ)."""
    if not config.BOT_TOKEN:
        log.error("BOT_TOKEN is not set")
        return
    if not config.PUBLIC_URL:
        log.warning("PUBLIC_URL / RAILWAY_PUBLIC_DOMAIN is not set — webhook not configured")
        return
    r = await tg.call("setWebhook", url=f"{config.PUBLIC_URL}/webhook", secret_token=config.WEBHOOK_SECRET or None,
                      max_connections=40, allowed_updates=["message", "callback_query"])
    log.info("setWebhook: %s", r)
    await tg.call("setChatMenuButton", menu_button={"type": "web_app", "text": "🗂 Կատալոգ",
                                                    "web_app": {"url": f"{config.PUBLIC_URL}/catalog"}})
    await bot_username()


@asynccontextmanager
async def lifespan(app):
    db.init()
    cats.load_initial()
    await setup_telegram()
    from .backup import backup_loop
    refresher = asyncio.create_task(cats.refresh_loop())
    backups = asyncio.create_task(backup_loop())
    yield
    refresher.cancel()
    backups.cancel()
    await tg.close()


async def health(request: Request):
    return PlainTextResponse("ok")


async def webhook(request: Request):
    if config.WEBHOOK_SECRET:
        got = request.headers.get("x-telegram-bot-api-secret-token", "")
        if not hmac.compare_digest(got, config.WEBHOOK_SECRET):
            return PlainTextResponse("forbidden", status_code=403)
    try:
        update = await request.json()
    except ValueError:
        return PlainTextResponse("bad request", status_code=400)
    _spawn(core.process_update(update))  # պատասխանում ենք անմիջապես, մշակումը՝ հետին պլանում
    return PlainTextResponse("ok")


async def catalog_page(request: Request):
    return FileResponse(STATIC / "catalog.html", headers={"Cache-Control": "no-store, max-age=0"})


async def catalog_api(request: Request):
    data = {
        "bot": await bot_username(),
        "cats": [{"id": c["id"], "name": c["name"], "parent": c["parent"]}
                 for c in cats.all_cats() if cats.is_active(c["id"])],
        "ads": [{
            "id": a["id"], "t": a["title"], "d": (a["description"] or "")[:500], "p": a["price"], "l": a["location"],
            "c": a["category"], "ty": a["type"], "cn": a["condition"], "st": a["seller_type"], "sh": a["shop"],
            "u": str(a["user_id"]), "dt": a["created_at"], "ph": 1 if a["photo"] else 0, "cc": a.get("custom_cat") or "",
            "pn": len(db.ad_photos(a)),
        } for a in db.active_ads()],
        "types": TYPES, "conds": CONDITIONS,
    }
    return JSONResponse(data, headers={"Cache-Control": "no-cache"})


async def ad_image(request: Request):
    """Ապրանքի նկարը Telegram-ից (token-ը չի բացահայտվում)։ ?full=1՝ մեծ չափսը."""
    ad = db.get_ad(request.path_params["ad_id"])
    if not ad or ad["status"] != "active" or db.is_banned(ad["user_id"]):
        return Response(status_code=404)
    try:
        idx = int(request.query_params.get("i", "0"))
    except ValueError:
        idx = 0
    return await _image_response(ad, request.query_params.get("full") == "1", idx)


async def _image_response(ad: dict, full: bool, idx: int = 0):
    photos = db.ad_photos(ad)
    if not 0 <= idx < len(photos):
        return Response(status_code=404)
    file_id = photos[idx]["f"] if full else (photos[idx]["t"] or photos[idx]["f"])
    if not file_id:
        return Response(status_code=404)
    data = _img_cache.get(file_id)
    if data is None:
        data = await tg.download_file(file_id)
        if data is None:
            return Response(status_code=502)
        _img_cache[file_id] = data
        if len(_img_cache) > IMG_CACHE_MAX:
            _img_cache.popitem(last=False)
    else:
        _img_cache.move_to_end(file_id)
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


# ===================== «Իմ հայտարարությունները» (Mini App) =====================

def verify_init_data(init_data: str, max_age: int = 7 * 86400) -> dict | None:
    """Ստուգում է Telegram Web App-ի initData-ի ստորագրությունը և վերադարձնում օգտատիրոջը."""
    if not init_data or not config.BOT_TOKEN:
        return None
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    got = pairs.pop("hash", "")
    if not got:
        return None
    check = "\n".join(f"{k}={pairs[k]}" for k in sorted(pairs))
    secret = hmac.new(b"WebAppData", config.BOT_TOKEN.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc, got):
        return None
    try:
        if time.time() - int(pairs.get("auth_date", "0")) > max_age:
            return None
        user = json.loads(pairs.get("user", "{}"))
    except ValueError:
        return None
    return user if user.get("id") else None


def _auth(request: Request) -> dict | None:
    user = verify_init_data(request.headers.get("x-init-data", ""))
    if not user or db.is_banned(user["id"]):
        return None
    return user


def _my_ad_json(a: dict) -> dict:
    return {"id": a["id"], "t": a["title"], "d": a["description"], "p": a["price"], "l": a["location"],
            "c": a["category"], "ty": a["type"], "cn": a["condition"], "s": a["status"], "n": a["note"] or "",
            "dt": a["created_at"], "ph": 1 if a["photo"] else 0, "cc": a.get("custom_cat") or ""}


async def my_list(request: Request):
    user = _auth(request)
    if not user:
        return JSONResponse({"error": "auth"}, status_code=401)
    db.save_user({"id": user["id"], "first_name": user.get("first_name", ""), "username": user.get("username", "")})
    ads = db.user_ads(user["id"], ("active", "pending", "closed", "rejected"))
    return JSONResponse({"ads": [_my_ad_json(a) for a in ads], "moderation": my_ads.needs_moderation(user["id"])},
                        headers={"Cache-Control": "no-store"})


async def my_edit(request: Request):
    user = _auth(request)
    if not user:
        return JSONResponse({"error": "auth"}, status_code=401)
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "Սխալ հարցում"}, status_code=400)
    ad, err = await my_ads.web_edit(user["id"], request.path_params["ad_id"], body if isinstance(body, dict) else {})
    if err:
        return JSONResponse({"error": err}, status_code=400)
    return JSONResponse({"ad": _my_ad_json(ad)})


async def my_status(request: Request):
    user = _auth(request)
    if not user:
        return JSONResponse({"error": "auth"}, status_code=401)
    try:
        body = await request.json()
    except ValueError:
        body = {}
    ad, err = await my_ads.web_status(user["id"], request.path_params["ad_id"], str((body or {}).get("action", "")))
    if err:
        return JSONResponse({"error": err}, status_code=400)
    return JSONResponse({"ad": _my_ad_json(ad)})


async def my_image(request: Request):
    """Սեփական ապրանքի նկարը (նաև սպասող/փակված)."""
    user = verify_init_data(request.query_params.get("auth", ""))
    ad = db.get_ad(request.path_params["ad_id"])
    if not user or not ad or str(ad["user_id"]) != str(user["id"]):
        return Response(status_code=404)
    return await _image_response(ad, full=False)


routes = [
    Route("/", health),
    Route("/health", health),
    Route("/webhook", webhook, methods=["POST"]),
    Route("/catalog", catalog_page),
    Route("/api/catalog", catalog_api),
    Route("/img/{ad_id}", ad_image),
    Route("/api/my", my_list),
    Route("/api/my/{ad_id}/edit", my_edit, methods=["POST"]),
    Route("/api/my/{ad_id}/status", my_status, methods=["POST"]),
    Route("/my-img/{ad_id}", my_image),
]

app = Starlette(routes=routes, lifespan=lifespan)
