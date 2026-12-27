"""Update-ների բաշխում ըստ հրամանների, կոճակների և վիճակի."""
import asyncio
import logging
from collections import defaultdict

from .. import config, db, tg
from ..texts import BTN, LEGACY_BTN, WELCOME_TEXT
from ..ui import main_menu, send
from . import admin_tools, broadcast, browse, gifts, moderation, my_ads, new_ad, points, profile, relay

log = logging.getLogger("bot")
_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)


async def process_update(update: dict) -> None:
    """Մեկ update-ի մշակում. նույն օգտատիրոջ update-ները մշակվում են հերթով."""
    try:
        if "message" in update:
            chat_id = update["message"]["chat"]["id"]
            async with _locks[chat_id]:
                await handle_message(update["message"])
        elif "callback_query" in update:
            cq = update["callback_query"]
            if not cq.get("message"):
                return
            async with _locks[cq["message"]["chat"]["id"]]:
                await handle_callback(cq)
    except Exception:
        log.exception("update failed: %s", update.get("update_id"))


def help_text() -> str:
    return ("<b>Ինչպես օգտվել բոտից</b>\n\n"
            "➕ <b>Տեղադրել հայտարարություն</b> — ընտրեք՝ վաճառե՞լ եք ուզում, թե՞ գնել, ապա բաժինը, վերնագիրը, "
            "նկարագրությունը, գինը, վայրը և լուսանկարը։\n\n"
            "📰 <b>Դիտել</b> — թերթեք հայտարարություններն ըստ բաժնի կամ բացեք 🗂 կատալոգը։ «📩 Կապվել» կոճակով "
            "գրեք հեղինակին․ բոտը կփոխանցի ձեր հաղորդագրությունը։\n\n"
            "🔎 <b>Որոնել</b> — գտեք ըստ բանալի բառի (վերնագիր, նկարագրություն, վայր)։ Կարող եք նաև գրել՝ "
            "<code>/search iPhone 13</code>\n\n"
            + ("🛡 Նոր հայտարարությունները հրապարակվում են ադմինի հաստատումից հետո։\n\n" if config.ADMIN_IDS else "")
            + "📋 <b>Իմ հայտարարությունները</b> — խմբագրեք, փակեք կամ ջնջեք ձեր հայտարարությունները, փոխեք վաճառողի տվյալները "
            "և ստացեք ձեր խանութի հղումը։\n\n"
            "🏪 <b>Խանութների համար</b> — առաջին հայտարարությունից առաջ նշեք խանութի անվանումը (օր.՝ ձեր Telegram "
            "@username-ը)։ Ձեր բոլոր հայտարարությունները կհավաքվեն մեկ էջում, որի հղումը կարող եք տարածել։\n\n"
            f"🎁 <b>Բոնուսներ</b> — ձեր անձնական հրավերի հղումը և QR կոդը։ Յուրաքանչյուր նոր օգտատիրոջ համար՝ "
            f"{points.ref_points()} միավոր, որոնք կարող եք փոխանակել նվերներով «🎁 Նվերների խանութ»-ում։\n\n"
            "❌ Ցանկացած պահի «Չեղարկել» կամ /cancel։")


ADMIN_HELP = ("🛠 <b>Ադմինի հրամաններ</b>\n\n"
              "/pending — մոդերացիայի սպասողներ\n/gifts — նվերներ և նվերի հայտեր\n/broadcast — ծանուցում\n/points — միավորներ\n"
              "/pu_ID — օգտատիրոջ քարտ\n/ban ID պատճառ · /unban ID · /banned\n"
              "/setpoints 15 — մեկ հրավերի միավորները\n/reload — թարմացնել կատեգորիաները Sheet-ից\n"
              "/cats — բաժինների ցուցակ · /addcat · /hidecat · /showcat · /customcats\n"
              "/import — ներմուծել տվյալները Google Sheets-ից (CSV)\n/backup — բազայի պահուստը ֆայլով "
              "(ավտոմատ՝ ամեն օր)\n/backups — պահուստների ցուցակ և վերականգնում կոճակով\n/restore — վերականգնել ֆայլից")


async def show_admin_panel(chat_id):
    """Ադմինի էջ՝ ամփոփ վիճակագրություն և բոլոր գործիքների կոճակները."""
    from ..ui import admin_menu_kb
    s = db.one("""SELECT (SELECT COUNT(*) FROM users) users,
                         (SELECT COUNT(*) FROM ads WHERE status='active') active,
                         (SELECT COUNT(*) FROM ads WHERE status='pending') pending,
                         (SELECT COUNT(*) FROM redemptions WHERE status IN ('pending','approved')) gifts,
                         (SELECT COUNT(*) FROM users WHERE COALESCE(ban,'')<>'') banned""")
    return await send(chat_id,
                      "🛠 <b>Ադմինի վահանակ</b>\n\n"
                      f"👥 Օգտատերեր՝ {s['users']}\n"
                      f"📦 Ակտիվ հայտարարություններ՝ {s['active']}\n"
                      f"🛡 Սպասում են մոդերացիայի՝ <b>{s['pending']}</b>\n"
                      f"🎁 Չավարտված նվերի հայտեր՝ <b>{s['gifts']}</b>\n"
                      f"⛔ Արգելափակված՝ {s['banned']}\n\n"
                      "Ընտրեք գործիքը ներքևի կոճակներից 👇", admin_menu_kb())


async def handle_message(msg: dict) -> None:
    chat_id = msg["chat"]["id"]
    if msg["chat"].get("type") != "private":
        return
    raw = (msg.get("text") or "").strip()
    text = LEGACY_BTN.get(raw, raw)
    is_new = db.save_user(msg["from"], reset_blocked=text.startswith("/start"))
    admin = config.is_admin(chat_id)

    if db.is_banned(chat_id) and not admin:
        await moderation.notify_banned(chat_id)
        return

    # ---- Ադմինի հրամաններ ----
    if admin:
        if text in (BTN.ADMIN, "/admin"):
            db.clear_state(chat_id); return await show_admin_panel(chat_id)
        if text == BTN.BACK:
            db.clear_state(chat_id); return await main_menu(chat_id, "🏠 Գլխավոր մենյու")
        if text in (BTN.ADMIN_HELP, "/commands"):
            return await send(chat_id, ADMIN_HELP)
        if text == BTN.GIFTS_ADMIN:
            db.clear_state(chat_id); return await gifts.admin_menu(chat_id)
        if text == BTN.CATS_ADMIN:
            db.clear_state(chat_id); return await admin_tools.show_categories(chat_id)
        if text == BTN.FIND_USER:
            return await points.ask_user_id(chat_id)
        if text.startswith("/ban "):
            db.clear_state(chat_id); return await moderation.ban_command(chat_id, text[5:])
        if text.startswith("/unban "):
            db.clear_state(chat_id); return await moderation.unban_user(chat_id, text[7:].strip())
        if text == "/banned":
            return await moderation.show_banned_list(chat_id)
        if text == "/backup":
            return await admin_tools.backup(chat_id)
        if text in (BTN.BACKUPS, "/backups"):
            db.clear_state(chat_id); return await admin_tools.show_backups(chat_id)
        if text == "/restore":
            return await admin_tools.ask_restore(chat_id)
        if text == "/import":
            return await admin_tools.ask_import(chat_id)
        if text == "/reload":
            return await admin_tools.reload_categories(chat_id)
        if text.startswith("/setpoints"):
            return await admin_tools.set_points(chat_id, text[10:])
        if text == "/gifts":
            return await gifts.admin_menu(chat_id)
        if text == "/cats":
            return await admin_tools.show_categories(chat_id)
        if text.startswith("/addcat"):
            return await admin_tools.add_category_cmd(chat_id, text[7:])
        if text.startswith("/hidecat "):
            return await admin_tools.hide_category_cmd(chat_id, text[9:], True)
        if text.startswith("/showcat "):
            return await admin_tools.hide_category_cmd(chat_id, text[9:], False)
        if text == "/customcats":
            return await admin_tools.custom_categories(chat_id)
        if text in (BTN.MOD, "/pending"):
            db.clear_state(chat_id); return await moderation.show_pending(chat_id)
        if text in (BTN.BROADCAST, "/broadcast"):
            db.clear_state(chat_id); return await broadcast.show_menu(chat_id)
        if text in (BTN.POINTS_ADMIN, "/points"):
            db.clear_state(chat_id); return await points.show_points_admin(chat_id)
        if text.startswith("/pu_"):
            db.clear_state(chat_id); return await points.show_user_card(chat_id, text[4:])

    # ---- Խորը հղումներ ----
    if text.startswith("/start r"):
        db.clear_state(chat_id)
        await points.handle_referral(msg["from"], text[8:].strip(), is_new)
        return await main_menu(chat_id, WELCOME_TEXT)
    if text.startswith("/start c_"):  # Mini App-ից՝ անմիջապես կապ հեղինակի հետ
        db.clear_state(chat_id)
        return await relay.start_contact(chat_id, text[9:].strip())
    if text.startswith("/start ad_"):
        db.clear_state(chat_id)
        await main_menu(chat_id, "🗂 Կատալոգից ընտրված հայտարարությունը՝")
        return await browse.show_ad_by_id(chat_id, text[10:])
    if text.startswith("/start ep_"):  # Mini App-ից՝ լուսանկարի փոփոխություն
        db.clear_state(chat_id)
        return await my_ads.start_edit_field(chat_id, None, text[10:].strip(), "photo")
    if text.startswith("/start s"):
        db.clear_state(chat_id)
        await main_menu(chat_id, "👋 Բարի գալուստ։")
        return await browse.show_seller_ads(chat_id, text[8:].strip())

    # ---- Գլխավոր հրամաններ ----
    if text in ("/start", BTN.CANCEL, "/cancel"):
        db.clear_state(chat_id)
        return await main_menu(chat_id, WELCOME_TEXT if text == "/start" else "Գործողությունը չեղարկված է։")
    if text == BTN.NEW:
        db.clear_state(chat_id); return await new_ad.start_new_ad(chat_id)
    if text == BTN.BROWSE:
        db.clear_state(chat_id); return await browse.ask_browse_category(chat_id)
    if text == BTN.MY:
        db.clear_state(chat_id); return await my_ads.show_my_ads(chat_id)
    if text in (BTN.INVITE, "/invite"):
        db.clear_state(chat_id); return await points.show_invite(chat_id)
    if text in (BTN.HELP, "/help"):
        db.clear_state(chat_id); return await main_menu(chat_id, help_text())
    if text.startswith("/ad_"):
        return await browse.show_ad_by_id(chat_id, text[4:])
    if text in (BTN.SEARCH, "/search"):
        return await browse.ask_search(chat_id)
    if text.startswith("/search "):
        return await browse.start_search(chat_id, text[8:])

    # ---- Քայլեր՝ ըստ վիճակի ----
    state = db.get_state(chat_id)
    if not state:
        return await main_menu(chat_id, "Ընտրեք գործողություն ներքևի ընտրացանկից 👇")
    step = state.get("step")

    if step == "gift_contact":
        return await gifts.on_contact(chat_id, msg, state)
    if step == "custom_cat":
        return await new_ad.on_custom_text(chat_id, text, state)
    if step in ("title", "desc", "price", "location", "photo"):
        return await new_ad.on_text_step(chat_id, msg, state)
    if step == "confirm":
        if msg.get("photo"):
            return  # ալբոմի ուշացած լուսանկար՝ անտեսել, սեսիան չընդհատել
        return await send(chat_id, "☝️ Սեղմեք «✅ Հրապարակել» կամ «❌ Չեղարկել» վերևի նախադիտման տակ։")
    if step in ("type", "category", "condition", "profile_type"):
        if msg.get("photo"):
            return
        return await send(chat_id, "☝️ Ընտրեք վերևի կոճակներից մեկը կամ սեղմեք «❌ Չեղարկել»։")
    if step == "contact":
        return await relay.relay_to_seller(chat_id, msg, state)
    if step == "reply":
        return await relay.relay_reply(chat_id, msg, state)
    if step == "search":
        return await browse.start_search(chat_id, text)
    if step == "edit":
        return await my_ads.handle_edit_input(chat_id, msg, state)
    if step == "profile_name":
        return await profile.save_shop_name(chat_id, text, state)
    if admin:
        if step == "reject_reason":
            return await moderation.finish_reject(chat_id, state, text)
        if step == "ban_reason":
            db.clear_state(chat_id)
            return await moderation.ban_user(chat_id, state["target"], "" if text == BTN.SKIP else text)
        if step == "ap_userid":
            db.clear_state(chat_id); return await points.show_user_card(chat_id, text)
        if step == "ap_amount":
            return await points.got_amount(chat_id, text, state)
        if step == "ap_reason":
            return await points.got_reason(chat_id, text, state)
        if step == "bc_userid":
            return await broadcast.got_user_id(chat_id, text)
        if step == "bc_msg":
            return await broadcast.got_message(chat_id, msg, state)
        if step == "bc_confirm":
            return await send(chat_id, "Սեղմեք «✅ Ուղարկել» կամ «❌ Չեղարկել» կոճակը։")
        if step == "restore":
            return await admin_tools.on_restore_document(chat_id, msg)
        if step == "gift_new":
            return await gifts.on_add_step(chat_id, msg, state)
        if step == "gift_set":
            return await gifts.on_set(chat_id, text, state)
        if step == "gift_reject":
            return await gifts.finish_reject(chat_id, text, state)
        if step == "import":
            return await admin_tools.on_import_document(chat_id, msg)
    db.clear_state(chat_id)
    return await main_menu(chat_id, "Ընտրեք գործողություն 👇")


async def handle_callback(cq: dict) -> None:
    chat_id = cq["message"]["chat"]["id"]
    msg = cq["message"]
    mid = msg["message_id"]
    parts = (cq.get("data") or "").split(":")
    action, arg = parts[0], parts[1:]
    a1 = arg[0] if arg else ""
    a2 = arg[1] if len(arg) > 1 else ""
    db.save_user(cq["from"])
    admin = config.is_admin(cq["from"]["id"])

    # պատասխանը կոճակին՝ զուգահեռ, որ «ժամացույցը» անմիջապես անհետանա
    asyncio.create_task(tg.call("answerCallbackQuery", callback_query_id=cq["id"]))

    if db.is_banned(chat_id) and not admin:
        await moderation.notify_banned(chat_id)
        return

    # ---- Նոր հայտարարություն ----
    if action == "nt":
        return await new_ad.on_type(chat_id, mid, a1)
    if action == "nc":
        return await new_ad.on_category(chat_id, mid, a1)
    if action == "ncx":
        return await new_ad.on_custom_category(chat_id, mid, a1)
    if action == "nd":
        return await new_ad.on_condition(chat_id, mid, a1)
    if action == "publish":
        return await new_ad.publish(chat_id, cq["from"], mid)
    if action == "discard":
        return await new_ad.discard(chat_id, mid)

    # ---- Պրոֆիլ ----
    if action == "pt":
        return await profile.choose_seller_type(chat_id, cq["from"], a1, a2, mid)
    if action == "prof":
        return await profile.show_profile(chat_id)
    if action == "profedit":
        return await profile.ask_seller_type(chat_id, "profile")

    # ---- Դիտում ----
    if action == "bc":
        return await browse.on_browse_category(chat_id, msg, a1)
    if action == "bcx":
        return await browse.show_type_menu(chat_id, msg, a1)
    if action == "bback":
        return await browse.render(chat_id, msg, "Ընտրեք բաժինը՝", browse.browse_category_kb())
    if action == "bt":
        return await browse.show_card(chat_id, f"c.{a1}.{a2}", 0, msg)
    if action in ("cv", "v"):
        return await browse.show_card(chat_id, a1, int(a2) if a2.lstrip("-").isdigit() else 0, msg)
    if action == "cl":
        return await browse.show_list(chat_id, a1, int(a2) if a2.isdigit() else 0, msg)
    if action == "sl":
        return await browse.show_seller_ads(chat_id, a1)
    if action == "noop":
        return
    if action == "pics":
        return await browse.send_all_photos(chat_id, a1)

    # ---- Կապ ----
    if action == "ct":
        return await relay.start_contact(chat_id, a1)
    if action == "rp":
        return await relay.start_reply(chat_id, a1, a2)

    # ---- Իմ հայտարարությունները ----
    if action == "ed":
        return await my_ads.open_edit_menu(chat_id, mid, a1)
    if action == "edback":
        return await my_ads.edit_back(chat_id, mid, a1)
    if action == "ef":
        return await my_ads.start_edit_field(chat_id, mid, a1, a2)
    if action == "ec":
        return await my_ads.on_edit_condition(chat_id, mid, a1, a2)
    if action == "ecatx":
        return await my_ads.on_edit_custom_category(chat_id, mid, a1, a2)
    if action == "ecat":
        return await my_ads.on_edit_category(chat_id, mid, a1, a2)
    if action in ("sold", "del"):
        return await my_ads.close_or_delete(chat_id, mid, a1, action)

    # ---- Միավորներ (օգտատեր) ----
    if action == "myall":
        return await my_ads.show_my_ads(chat_id, force_chat=True)
    # ---- Բոնուսներ և նվերներ ----
    if action == "bonus":
        return await points.show_invite(chat_id)
    if action == "gshop":
        return await gifts.show_shop(chat_id, int(a1) if a1.isdigit() else 0, msg)
    if action == "gget":
        return await gifts.confirm_get(chat_id, a1)
    if action == "ggo":
        return await gifts.ask_contact(chat_id, mid, a1)
    if action == "gno":
        from ..ui import remove_keyboard
        return await remove_keyboard(chat_id, mid)
    if action == "gneed":
        return await send(chat_id, "🔒 Բավարար միավորներ չկան։ Հրավիրեք ընկերներին «🎁 Բոնուսներ» բաժնի հղումով՝ "
                                   f"յուրաքանչյուր նոր օգտատիրոջ համար +{points.ref_points()} միավոր։")
    if action == "myreq":
        return await gifts.my_requests(chat_id)
    if action == "phist":
        return await points.show_history(chat_id, chat_id)

    # ---- Ադմին ----
    if not admin:
        return
    if action == "mok":
        return await moderation.approve(chat_id, mid, a1)
    if action == "mno":
        return await moderation.ask_reject(chat_id, mid, a1)
    if action == "addcc":
        return await moderation.add_custom_category(chat_id, mid, a1)
    if action == "ucard":
        return await points.show_user_card(chat_id, a1)
    if action == "ban":
        return await moderation.ask_ban(chat_id, a1)
    if action == "unban":
        return await moderation.unban_user(chat_id, a1)
    if action == "banlist":
        return await moderation.show_banned_list(chat_id)
    if action == "msgu":
        return await broadcast.ask_message_to(chat_id, a1)
    if action == "bca":
        return await broadcast.ask_all(chat_id)
    if action == "bcu":
        return await broadcast.ask_user(chat_id)
    if action == "bcgo":
        from ..ui import remove_keyboard
        await remove_keyboard(chat_id, mid)
        return await broadcast.confirm(chat_id)
    if action == "bcno":
        from ..ui import remove_keyboard
        db.clear_state(chat_id)
        await remove_keyboard(chat_id, mid)
        return await main_menu(chat_id, "Ծանուցումը չեղարկված է։")
    if action == "bcstop":
        return await broadcast.stop(chat_id)
    if action == "gadm":
        return await gifts.admin_menu(chat_id)
    if action == "gadd":
        return await gifts.start_add(chat_id)
    if action == "glist":
        return await gifts.admin_list(chat_id)
    if action == "greqs":
        return await gifts.admin_requests(chat_id)
    if action == "gaa":
        return await gifts.approve(chat_id, mid, a1)
    if action == "gar":
        return await gifts.ask_reject(chat_id, mid, a1)
    if action == "gad":
        return await gifts.delivered(chat_id, mid, a1)
    if action == "gset":
        return await gifts.ask_set(chat_id, a1, a2)
    if action == "gtog":
        return await gifts.toggle(chat_id, mid, a1)
    if action == "gdel":
        return await gifts.delete(chat_id, mid, a1)
    if action == "bkpnow":
        return await admin_tools.backup(chat_id)
    if action == "rst":
        return await admin_tools.confirm_restore(chat_id, a1)
    if action == "rsty":
        return await admin_tools.do_restore(chat_id, mid, a1)
    if action == "rstn":
        from ..ui import remove_keyboard
        await remove_keyboard(chat_id, mid)
        return await send(chat_id, "Վերականգնումը չեղարկված է։")
    if action == "rstfile":
        return await admin_tools.ask_restore(chat_id)
    if action == "apf":
        return await points.ask_user_id(chat_id)
    if action == "aptop":
        return await points.show_top(chat_id)
    if action == "aph":
        return await points.show_history(chat_id, a1)
    if action == "apd":
        return await points.ask_deduct(chat_id, a1)
