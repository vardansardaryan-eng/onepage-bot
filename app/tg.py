"""Telegram Bot API-ի պարզ ասինխրոն կլիենտ."""
import logging

from . import config

log = logging.getLogger("tg")
_client = None


def _http():
    global _client
    if _client is None:
        import httpx  # ներմուծվում է միայն իրական աշխատանքի ժամանակ
        _client = httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0))
    return _client


async def close():
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


async def call(method: str, **payload) -> dict:
    """Կանչում է Bot API-ի մեթոդը։ Սխալի դեպքում վերադարձնում է {'ok': False, ...}."""
    payload = {k: v for k, v in payload.items() if v is not None}
    if "reply_markup" in payload:
        from .styles import stylize
        stylize(payload["reply_markup"])
    try:
        r = await _http().post(f"{config.API_URL}/{method}", json=payload)
        data = r.json()
    except Exception as e:  # ցանցի սխալ
        log.warning("%s failed: %s", method, e)
        return {"ok": False, "description": str(e)}
    if not data.get("ok"):
        log.warning("%s → %s", method, data.get("description"))
    return data


async def send_document(chat_id, filename: str, content: bytes, caption: str = "", reply_markup: dict | None = None) -> dict:
    data = {"chat_id": str(chat_id), "caption": caption}
    if reply_markup:
        import json
        from .styles import stylize
        data["reply_markup"] = json.dumps(stylize(reply_markup), ensure_ascii=False)
    try:
        r = await _http().post(
            f"{config.API_URL}/sendDocument",
            data=data,
            files={"document": (filename, content)},
        )
        return r.json()
    except Exception as e:
        log.warning("sendDocument failed: %s", e)
        return {"ok": False, "description": str(e)}


async def download_file(file_id: str) -> bytes | None:
    """Ներբեռնում է ֆայլը Telegram-ից (token-ը դուրս չի գալիս սերվերից)."""
    f = await call("getFile", file_id=file_id)
    if not f.get("ok"):
        return None
    try:
        r = await _http().get(f"{config.FILE_URL}/{f['result']['file_path']}")
        return r.content if r.status_code == 200 else None
    except Exception as e:
        log.warning("download failed: %s", e)
        return None


async def fetch_text(url: str) -> str | None:
    try:
        r = await _http().get(url, follow_redirects=True)
        return r.text if r.status_code == 200 else None
    except Exception as e:
        log.warning("fetch %s failed: %s", url, e)
        return None
