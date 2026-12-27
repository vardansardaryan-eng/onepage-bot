"""Կոճակների գույներ (Telegram Bot API 9.4+).

danger  → կարմիր   (չեղարկել, ջնջել, մերժել, արգելափակել)
success → կանաչ    (հաստատել, հրապարակել, կապվել, նոր հայտարարություն)
primary → կապույտ  (դիտում, որոնում, կատալոգ, գլխավոր գործողություններ)
Հին Telegram հավելվածները կոճակները ցույց կտան առանց գույնի։
"""
from .texts import BTN

DANGER_DATA = ("del:", "mno:", "discard", "bcno", "ban:", "bcstop", "apd:", "gdel:", "gar:", "gno")
SUCCESS_DATA = ("publish", "mok:", "bcgo", "sold:", "unban:", "ct:", "rp:", "nt:", "addcc:", "gaa:", "ggo:", "gget:")
PRIMARY_DATA = ("ed:", "prof", "phist", "cl:", "sl:", "bca", "bcu", "apf", "aptop", "ucard:", "msgu:", "bcx:", "bt:")

DANGER_TEXT = {BTN.CANCEL, BTN.REMOVE_PHOTO}
SUCCESS_TEXT = {BTN.NEW, BTN.INVITE, BTN.DONE}
PRIMARY_TEXT = {BTN.BROWSE, BTN.SEARCH, BTN.MY, BTN.MOD, BTN.BROADCAST, BTN.POINTS_ADMIN, BTN.BACKUPS,
                BTN.ADMIN, BTN.GIFTS_ADMIN, BTN.CATS_ADMIN, BTN.FIND_USER}


def _style_for(btn: dict) -> str | None:
    text = btn.get("text", "")
    data = btn.get("callback_data", "")
    if text in DANGER_TEXT or text.startswith(("❌", "🗑", "⛔")) or data.startswith(DANGER_DATA):
        return "danger"
    if text in SUCCESS_TEXT or text.startswith(("✅", "📞", "📩", "➕")) or data.startswith(SUCCESS_DATA):
        return "success"
    if text in PRIMARY_TEXT or btn.get("web_app") or text.startswith(("🗂", "✏️")) or data.startswith(PRIMARY_DATA):
        return "primary"
    return None


def stylize(markup):
    """Ավելացնում է «style» դաշտը ստեղնաշարի կոճակներին (եթե արդեն նշված չէ)."""
    if not isinstance(markup, dict):
        return markup
    for key in ("inline_keyboard", "keyboard"):
        for row in markup.get(key) or []:
            for btn in row:
                if isinstance(btn, dict) and "style" not in btn:
                    st = _style_for(btn)
                    if st:
                        btn["style"] = st
    return markup
