"""Կարգավորումներ՝ միջավայրի փոփոխականներից (Railway → Variables)."""
import os
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


BOT_TOKEN = _env("BOT_TOKEN")
API_URL = f"https://api.telegram.org/bot{BOT_TOKEN}"
FILE_URL = f"https://api.telegram.org/file/bot{BOT_TOKEN}"

# Ադմինների Telegram ID-ները՝ ստորակետով
ADMIN_IDS = {x.strip() for x in _env("ADMIN_IDS").split(",") if x.strip()}

# Webhook-ի գաղտնի բանալին (Telegram-ը այն ուղարկում է ամեն հարցման վերնագրում)
WEBHOOK_SECRET = _env("WEBHOOK_SECRET")
if not WEBHOOK_SECRET and BOT_TOKEN:  # լռելյայն՝ token-ից ստացված, որպեսզի առանձին նշել պետք չլինի
    import hashlib
    WEBHOOK_SECRET = hashlib.sha256(("webhook:" + BOT_TOKEN).encode()).hexdigest()[:48]

# Հանրային հասցեն. Railway-ը ինքն է տալիս RAILWAY_PUBLIC_DOMAIN-ը
_domain = _env("PUBLIC_URL") or _env("RAILWAY_PUBLIC_DOMAIN")
if _domain and not _domain.startswith("http"):
    _domain = "https://" + _domain
PUBLIC_URL = _domain.rstrip("/")

# Տվյալների բազա. Railway Volume-ը միացրեք /data թղթապանակին
_default_db = "/data/bot.db" if Path("/data").is_dir() else str(Path(__file__).resolve().parent.parent / "data" / "bot.db")
DB_PATH = _env("DB_PATH", _default_db)

# Google Sheet-ի «Categories» թերթը՝ հրապարակված որպես CSV (File → Share → Publish to web)
CATEGORIES_CSV_URL = _env("CATEGORIES_CSV_URL")
CATEGORIES_REFRESH_SEC = int(_env("CATEGORIES_REFRESH_SEC", "300"))

# Ավտոմատ պահուստ. ժամը (Երևանի ժամով) և ում ուղարկել (լռելյայն՝ բոլոր ադմիններին)
BACKUP_HOUR = int(_env("BACKUP_HOUR", "3") or 3) % 24
BACKUP_CHAT_ID = _env("BACKUP_CHAT_ID")

REFERRAL_POINTS = int(_env("REFERRAL_POINTS", "10") or 10)
PAGE_SIZE = 8
TIMEZONE = _env("TZ_NAME", "Asia/Yerevan")


def is_admin(user_id) -> bool:
    return str(user_id) in ADMIN_IDS
