"""
فروشگاه - خرید 100٪ کار میکند
"""
import logging, aiosqlite
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import get_user, ensure_user, update_user, get_price, add_inventory, get_db
from utils.keyboards import shop_menu_kb, category_kb, back_button, IKB, COLOR_GREEN, COLOR_BLUE, safe_edit_or_reply, is_style_error, strip_styles, disable_button_styles
from utils.helpers import format_big, touch_user, to_persian_num
from utils.messages import SHOP_MENU_MSG
from handlers.common import respond
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)

SHOP_ITEMS = {
    "shields": [
        ("shield_straw", "🛡️ سپر کاهی", "10 ساعت - منهدم"),  # V121
        ("shield_bronze", "🛡️ سپر برنزی", "20 ساعت - منهدم"),  # V121
        ("shield_silver", "🛡️ سپر نقره‌ای", "24 ساعت - ضد حمله"),  # V121
        ("shield_gold_ra", "🛡️ سپر طلایی رع", "30 ساعت - ضد حمله"),  # V121
        ("shield_diamond", "💎 سپر الماسی", "60 ساعت - ضد حمله"),  # V121
        # V155 (فرمان مالک): 🌸 گل شاه‌پسند — سپر گاز گرفتن/اجبار با قیمت چندارزی
        ("shah_pasand", "🌸 گل شاه پسند", "سپر گاز گرفتن + ضد اجبار خون‌آشام"),
    ],
    "weapons": [
        ("sword_iron", "⚔️ شمشیر آهنی", "3 بار +5"),
        ("sword_gold", "⚔️ شمشیر طلایی", "5 بار +10"),
        ("bow", "🏹 تیروکمان", "4 بار +7"),
        ("chariot", "🐎 ارابه", "6 بار +15"),
        ("war_elephant", "🐘 فیل جنگی", "8 بار +25"),
        ("sword_legendary", "🌟 شمشیر افسانه‌ای", "10 بار +50"),
    ],
    "pets": [
        ("pet_cat", "🐈 گربهٔ باستت", "+5٪ گنج"),
        ("pet_falcon", "🦅 شاهین", "لو رفتن حریف"),
        ("pet_crocodile", "🐊 بچه تمساح", "-3٪ قدرت حریف"),
        ("pet_camel", "🐪 شتر", "+10٪ سرعت"),
        ("pet_scorpion", "🦂 عقرب", "10٪ مسموم"),
        ("pet_dragon", "🐉 اژدهای نیل", "+20٪ پیروزی"),
        ("pet_sphinx", "🦁 ابوالهول", "محافظت 50٪"),
        ("pet_wolf", "🐺 گرگ صحرا", "+15٪ غارت"),
    ],
    "luxury": [
        ("luxury_crown", "👑 تاج فرعون", "+10٪ اعتبار"),
        ("luxury_staff", "📿 عصای سلطنتی", "+5٪ نبرد"),
        ("luxury_throne", "🪑 تخت طلایی", "+10٪ پرستیژ"),
        ("luxury_obelisk", "🗿 ابلیسک", "نمایش پروفایل"),
        ("luxury_statue", "🏺 مجسمه", "+5٪ اعتبار"),
    ],
    "army": [
        # V124-FIX: قیمت‌های این لیبل‌ها دروغ می‌گفتند! الان با ARMY_PRICES واقعی هماهنگ شد
        ("army_soldier", "⚔️ سرباز", "20 طلا + 3 سنگ"),
        ("army_priest", "📿 کاهن", "100 طلا + 2 چوب"),
        ("army_elephant", "🐘 فیل", "700 طلا + 10 سنگ + 10 چوب"),
        ("army_wolf", "🐺 گرگ", "10 طلا"),
    ],
    "food": [
        ("food_meat", "🍖 گوشت", "3 طلا - برای سرباز/فیل"),
        ("food_rosary", "📿 تسبیح", "3 طلا + 5 سنگ - برای کاهن"),
        ("food_chick", "🐣 جوجه", "10 گندم - برای گرگ"),
    ],
    # V188 (فرمان مالک): دستهٔ موجودیت — پک‌های انرژی جادوگر + کتاب آیین (قبلاً فقط در متن‌ها بود!)
    "entity": [
        ("pack_energy_50", "🪄 پک انرژی ۵۰٪",
         "۲۰K طلا + ۶۰K گندم — انرژی جادوگر +۵۰٪ (شرط: زیر ۱۵۰٪)"),
        ("pack_energy_100", "🪄 پک انرژی ۱۰۰٪",
         "۴۰K طلا + ۱۲۰K گندم — انرژی جادوگر +۱۰۰٪ (شرط: زیر ۱۰۰٪)"),
        ("book_magic", "📖 کتاب آیین جادو",
         "۱۵۰K طلا + ۵۰K سنگ + ۳۰K چوب — قدرت جادوگر +۲۵ (سقف ۲۰۰)"),
    ],
    # V140: آیتم‌های قبیله‌ای از فروشگاه اصلی حذف شدند — فقط در «فروشگاه قبیله» داخل خود قبیله هستند
}

CATEGORY_TITLES = {
    "shields": "🛡️ <b>سپرهای جنگی</b>",
    "weapons": "⚔️ <b>سلاح‌های فرعونی</b>",
    "pets": "🐾 <b>حیوانات خانگی</b>",
    "luxury": "👑 <b>آیتم‌های لوکس</b>",
    "army": "🏰 <b>لشکر فرعون</b>",
    "food": "🍖 <b>مواد غذایی لشکر</b>",
    "entity": "🧬 <b>موجودیت و جادوگر</b>",
}

ITEM_INFO_MAP = {
    "shield_straw": ("shield", "کاهی", 1), "shield_bronze": ("shield", "برنزی", 2),
    "shield_silver": ("shield", "نقره‌ای", 3), "shield_gold_ra": ("shield", "طلایی رع", 5),
    "shield_diamond": ("shield", "الماسی", 10),
    "sword_iron": ("weapon", "آهنی", 3), "sword_gold": ("weapon", "طلایی", 5),
    "bow": ("weapon", "تیروکمان", 4), "chariot": ("weapon", "ارابه", 6),
    "war_elephant": ("weapon", "فیل جنگی", 8), "sword_legendary": ("weapon", "افسانه‌ای", 10),
    "pet_cat": ("pet", "گربهٔ باستت", 0), "pet_falcon": ("pet", "شاهین", 0),
    "pet_crocodile": ("pet", "بچه تمساح", 0), "pet_camel": ("pet", "شتر", 0),
    "pet_scorpion": ("pet", "عقرب", 0), "pet_dragon": ("pet", "اژدهای نیل", 0),
    "pet_sphinx": ("pet", "ابوالهول", 0), "pet_wolf": ("pet", "گرگ صحرا", 0),
    "luxury_crown": ("luxury", "تاج فرعون", 0), "luxury_staff": ("luxury", "عصای سلطنتی", 0),
    "luxury_throne": ("luxury", "تخت طلایی", 0), "luxury_obelisk": ("luxury", "ابلیسک شخصی", 0),
    "luxury_statue": ("luxury", "مجسمه فرعون", 0),
    "army_soldier": ("army", "soldier", 1), "army_priest": ("army", "priest", 1),
    "army_elephant": ("army", "elephant", 1), "army_wolf": ("army", "wolf", 1),
    "food_meat": ("food", "meat", 1), "food_rosary": ("food", "rosary", 1),
    "food_chick": ("food", "chick", 1),
    "pack_energy_50": ("wizard_item", "پک انرژی ۵۰٪", 0),
    "pack_energy_100": ("wizard_item", "پک انرژی ۱۰۰٪", 0),
    "book_magic": ("wizard_item", "کتاب آیین جادو", 0),
    # V155: 🌸 گل شاه‌پسند — نوع flower (قیمت چندارزی؛ کسر از طلا+سنگ+چوب+گندم)
    "shah_pasand": ("flower", "شاه پسند", 0),
}

CATEGORY_BACK = {
    "shields": "shop_shields", "weapons": "shop_weapons", "potions": "shop_potions",
    "pets": "shop_pets", "luxury": "shop_luxury", "army": "shop_army", "food": "shop_food", "entity": "shop_entity",
}


def find_item_category(item_key):
    for cat, items in SHOP_ITEMS.items():
        for k, _, _ in items:
            if k == item_key:
                return cat
    return None


def find_item_name(item_key):
    for items in SHOP_ITEMS.values():
        for k, n, _ in items:
            if k == item_key:
                return n
    return item_key


def find_item_desc(item_key):
    for items in SHOP_ITEMS.values():
        for k, _, d in items:
            if k == item_key:
                return d
    return ""


# V155: قیمت چندارزی گل شاه‌پسند (فرمان مالک): 50K طلا + 5K سنگ + 5K چوب + 5K گندم
SHAHPASAND_PRICE = {"gold": 50000, "stone": 5000, "wood": 5000, "wheat": 5000}
SHAHPASAND_PRICE_TEXT = "50000 طلا + 5000 سنگ + 5000 چوب + 5000 گندم"


def _is_flower(item_key):
    return item_key == "shah_pasand"


async def cmd_shop(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
        if is_command:
            from utils.helpers import send_typing_action, send_command_sticker
            await send_typing_action(update, ctx)
            await send_command_sticker(update, "shop")
        db = await get_db()
        await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        await respond(update, ctx, SHOP_MENU_MSG, shop_menu_kb(), is_important=True)
        await db.close()
    except Exception as e:
        logger.error(f"cmd_shop error: {e}", exc_info=True)


async def show_category(update: Update, ctx: ContextTypes.DEFAULT_TYPE, category: str):
    try:
        q = update.callback_query
        await q.answer()
        items = SHOP_ITEMS.get(category, [])
        title = CATEGORY_TITLES.get(category, "🛒 فروشگاه")
        lines = [f"{title}\n"]
        item_list = []
        db = await get_db()
        from db import get_price_with_discount
        for key, name, desc in items:
            final_price, discount_percent = await get_price_with_discount(db, key)
            base_price = await get_price(db, key)
            if _is_flower(key):
                # V155: نمایش قیمت چندارزی گل شاه‌پسند
                lines.append(f"{name} - {desc}")
                lines.append(f"   🪙 {SHAHPASAND_PRICE_TEXT}\n")
                item_list.append((key, name, final_price))
                continue
            if discount_percent > 0:
                lines.append(f"{name} - {desc}")
                lines.append(f"   🪙 <s>{to_persian_num(base_price)}</s> → <b>{to_persian_num(final_price)}</b> (🏷️ {to_persian_num(discount_percent)}٪ تخفیف!)\n")
                price_for_button = final_price
            else:
                lines.append(f"{name} - {desc}")
                lines.append(f"   🪙 {to_persian_num(final_price)}\n")
                price_for_button = final_price
            item_list.append((key, name, price_for_button))
        text = "\n".join(lines)
        kb = category_kb(item_list)
        msg = await safe_edit_or_reply(q, text, kb)
        # ثبت مالکیت پیام جدید در گروه
        from handlers.common import _register_group_owner
        chat = update.effective_chat
        if chat and chat.type != "private" and msg:
            await _register_group_owner(msg, update.effective_user.id)
        await db.close()
    except Exception as e:
        logger.error(f"show_category error: {e}", exc_info=True)


async def view_item(update: Update, ctx: ContextTypes.DEFAULT_TYPE, item_key: str):
    try:
        q = update.callback_query
        await q.answer()
        item_info = ITEM_INFO_MAP.get(item_key)
        if not item_info:
            await q.answer("آیتم یافت نشد!", show_alert=True)
            return
        item_name = find_item_name(item_key)
        item_desc = find_item_desc(item_key)
        item_type = item_info[0]  # نوع آیتم
        db = await get_db()
        from db import get_price_with_discount
        final_price, discount_percent = await get_price_with_discount(db, item_key)
        base_price = await get_price(db, item_key)
        u = await get_user(db, update.effective_user.id)
        if not u:
            await db.close()
            await q.answer("ابتدا /start بزن!", show_alert=True)
            return
        affordable = "✅" if u["gold"] >= final_price else "❌"
        if _is_flower(item_key):
            # V155: قیمت چندارزی + نمایش موجودی هر چهار منبع
            ok4 = "✅" if (u["gold"] >= SHAHPASAND_PRICE["gold"] and u.get("stone", 0) >= SHAHPASAND_PRICE["stone"]
                          and u.get("wood", 0) >= SHAHPASAND_PRICE["wood"] and u.get("wheat", 0) >= SHAHPASAND_PRICE["wheat"]) else "❌"
            price_text = (
                f"🪙 <b>قیمت:</b> {SHAHPASAND_PRICE_TEXT} {ok4}\n"
                f"💰 طلای شما: {format_big(u['gold'])} | 🪨 سنگ: {to_persian_num(u.get('stone', 0))}\n"
                f"🪵 چوب: {to_persian_num(u.get('wood', 0))} | 🌾 گندم: {to_persian_num(u.get('wheat', 0))}")
        elif discount_percent > 0:
            price_text = f"🪙 <s>{to_persian_num(base_price)}</s> → <b>{to_persian_num(final_price)}</b> (🏷️ {to_persian_num(discount_percent)}٪ تخفیف!)"
        else:
            price_text = f"🪙 <b>قیمت:</b> {to_persian_num(final_price)} طلا"
        text = (
            f"{item_name}\n\n"
            f"📊 <b>توضیحات:</b> {item_desc}\n"
            f"{price_text}\n"
            f"💰 <b>طلای شما:</b> {format_big(u['gold'])} {affordable}\n"
        )
        cat = find_item_category(item_key)
        back_cd = CATEGORY_BACK.get(cat, "shop_menu")
        # همه آیتم‌ها (جز سپر و حیوانات) گزینه‌های تعداد دارن
        if item_type in ("food", "army", "weapon"):
            kb = KB([
                [IKB(f"🛒 خرید 1 عدد ({to_persian_num(final_price)}🪙)", f"buy_{item_key}_1", COLOR_GREEN),
                 IKB(f"🛒 خرید 10 عدد ({to_persian_num(final_price * 10)}🪙)", f"buy_{item_key}_10", COLOR_GREEN)],
                [IKB(f"🛒 خرید 100 عدد ({to_persian_num(final_price * 100)}🪙)", f"buy_{item_key}_100", COLOR_GREEN)],
                [IKB("🔢 خرید با تعداد دلخواه", f"buyq_{item_key}", COLOR_GREEN)],
                [IKB("🔙 برگشت", back_cd, COLOR_BLUE)],
            ])
        else:
            kb = KB([
                [IKB(f"🛒 خرید ({to_persian_num(final_price)}🪙)", f"buy_{item_key}_1", COLOR_GREEN)],
                [IKB("🔙 برگشت", back_cd, COLOR_BLUE)],
            ])
        msg = await safe_edit_or_reply(q, text, kb)
        # ثبت مالکیت پیام جدید در گروه
        from handlers.common import _register_group_owner
        chat = update.effective_chat
        if chat and chat.type != "private" and msg:
            await _register_group_owner(msg, update.effective_user.id)
        await db.close()
    except Exception as e:
        logger.error(f"view_item error: {e}", exc_info=True)


async def buy_item(update: Update, ctx: ContextTypes.DEFAULT_TYPE, item_key: str, buy_qty=1):
    try:
        q = update.callback_query
        user = update.effective_user
        item_info = ITEM_INFO_MAP.get(item_key)
        if not item_info:
            await q.answer("آیتم یافت نشد!", show_alert=True)
            return
        item_type, item_name, _ = item_info
        db = await get_db()
        u = await get_user(db, user.id)
        if not u:
            await db.close()  # V124-FIX
            await q.answer("ابتدا /start بزن!", show_alert=True)
            return
        from db import get_price_with_discount
        unit_price, discount_percent = await get_price_with_discount(db, item_key)
        if unit_price is None:  # V188: آیتم‌های تازه‌نفس — قیمت چندارزی در شاخهٔ خودشان
            unit_price, discount_percent = 0, 0
        total_price = unit_price * buy_qty
        # V136: قفل فروشگاه اصلی توسط فرعون قبیله (بخش ۸ پرامپت حکومت) —
        # عوام و فرماندهان قبیله‌ای که فروشگاه‌اش قفل است نمی‌توانند بخرند (نجبا/دربار آزادند)
        try:
            from handlers.clan_shop import is_shop_locked
            from handlers.clan_government import get_gov_member, member_class
            from handlers.clan import get_user_clan as _guc
            _clan, _m = await _guc(db, user.id)
            if _clan and await is_shop_locked(db, _clan["id"]):
                _gm = await get_gov_member(db, _clan["id"], user.id)
                if member_class(_gm) in ("peasant", "commander"):
                    await db.close()
                    await q.answer(
                        "🔒 فرعون قبیله‌ات فروشگاه اصلی را قفل کرده!\n"
                        "نجبا و دربار آزادند — رتبه بگیر!",
                        show_alert=True)
                    return
        except Exception as lock_e:
            logger.debug(f"gov shop lock check: {lock_e}")
        if u["gold"] < total_price:
            await db.close()  # V124-FIX
            await q.answer(f"🪙 طلا کافی نیست! نیاز: {to_persian_num(total_price)}", show_alert=True)
            return
        # بررسی قوانین سپر: هر کاربر فقط یک سپر از هر دسته می‌تواند داشته باشد
        if item_type == "shield":
            from utils.helpers import get_destroy_shield_status, get_attack_shield_status, SHIELD_INFO, shield_category
            cat = shield_category(item_name)
            if cat == "destroy":
                # دسته منهدم‌کننده (کاهی/برنزی) - فقط یکی همزمان
                active, current_type, hours_left, _ = get_destroy_shield_status(u)
                if active:
                    await db.close()  # V124-FIX
                    await q.answer(
                        f"🛡️ شما سپر منهدم‌کننده «{current_type}» فعال دارید ({to_persian_num(hours_left)} ساعت باقی‌مانده)!\n"
                        f"⏳ اول باید سپر فعلی تمام شود.",
                        show_alert=True
                    )
                    return
            elif cat == "attack":
                # دسته حمله‌ای (نقره‌ای/طلایی رع/الماسی) - فقط یکی همزمان
                active, current_type, hours_left, _ = get_attack_shield_status(u)
                if active:
                    await db.close()  # V124-FIX
                    await q.answer(
                        f"🛡️ شما سپر حمله‌ای «{current_type}» فعال دارید ({to_persian_num(hours_left)} ساعت باقی‌مانده)!\n"
                        f"⏳ اول باید سپر فعلی تمام شود.",
                        show_alert=True
                    )
                    return
        # V155 (فرمان مالک): 🌸 گل شاه پسند — قیمت چندارزی 50K طلا + 5K سنگ + 5K چوب + 5K گندم
        if _is_flower(item_key):
            need_g = SHAHPASAND_PRICE["gold"] * buy_qty
            need_s = SHAHPASAND_PRICE["stone"] * buy_qty
            need_w = SHAHPASAND_PRICE["wood"] * buy_qty
            need_wh = SHAHPASAND_PRICE["wheat"] * buy_qty
            if (u["gold"] < need_g or u.get("stone", 0) < need_s
                    or u.get("wood", 0) < need_w or u.get("wheat", 0) < need_wh):
                await db.close()
                await q.answer(
                    f"🌸 منابع کافی نیست! نیاز: {SHAHPASAND_PRICE_TEXT}",
                    show_alert=True)
                return
            u2 = await get_user(db, user.id)
            await update_user(db, user.id,
                              gold=max(0, u2["gold"] - need_g),
                              stone=max(0, u2.get("stone", 0) - need_s),
                              wood=max(0, u2.get("wood", 0) - need_w),
                              wheat=max(0, u2.get("wheat", 0) - need_wh))
            await add_inventory(db, user.id, "protect", "shah_pasand", buy_qty)
            await db.commit()
            await db.close()
            await q.answer("🌸 گل شاه پسند خریدی! خون‌آشام‌ها و اجبار از تو دورند!", show_alert=True)
            cat = find_item_category(item_key)
            if cat:
                await show_category(update, ctx, cat)
            return
        # ═══ V188 (فرمان مالک): آیتم‌های موجودیت — پک انرژی + کتاب آیین جادوگر ═══
        if item_type == "wizard_item":
            await db.execute(
                "INSERT INTO entity_wizards (user_id) VALUES (?) "
                "ON CONFLICT(user_id) DO NOTHING", (int(user.id),))
            async with db.execute("SELECT energy, power FROM entity_wizards WHERE user_id=?",
                                  (int(user.id),)) as cur:
                _ew = await cur.fetchone()
            energy = int((_ew[0] if _ew else 200) or 0)
            power = int((_ew[1] if _ew else 200) or 0)
            if item_key == "pack_energy_50":
                if energy >= 150:
                    await db.close()
                    await q.answer("🪄 انرژی جادوگرت بالای ۱۵۰٪ است — فعلاً لازم نیست!", show_alert=True)
                    return
                need_g, need_wh, add_e = 20_000 * buy_qty, 60_000 * buy_qty, 50 * buy_qty
            elif item_key == "pack_energy_100":
                if energy >= 100:
                    await db.close()
                    await q.answer("🪄 انرژی جادوگرت بالای ۱۰۰٪ است — پک ۱۰۰٪ فعلاً قفل است!", show_alert=True)
                    return
                need_g, need_wh, add_e = 40_000 * buy_qty, 120_000 * buy_qty, 100 * buy_qty
            else:  # book_magic
                if power >= 200:
                    await db.close()
                    await q.answer("📖 قدرت جادوگرت در سقف ۲۰۰ است!", show_alert=True)
                    return
                need_g, need_wh, add_e = 150_000 * buy_qty, 0, 0
                need_s, need_w = 50_000 * buy_qty, 30_000 * buy_qty
            if item_key == "book_magic":
                if u["gold"] < need_g or u.get("stone", 0) < need_s or u.get("wood", 0) < need_w:
                    await db.close()
                    await q.answer("📖 منابع کافی نیست! نیاز: ۱۵۰K طلا + ۵۰K سنگ + ۳۰K چوب", show_alert=True)
                    return
                u2 = await get_user(db, user.id)
                await update_user(db, user.id,
                                  gold=max(0, u2["gold"] - need_g),
                                  stone=max(0, u2.get("stone", 0) - need_s),
                                  wood=max(0, u2.get("wood", 0) - need_w))
                await db.execute("UPDATE entity_wizards SET power = MIN(200, power + ?) WHERE user_id = ?",
                                 (25 * buy_qty, int(user.id)))
                await db.commit()
                await db.close()
                await q.answer("📖 کتاب آیین جادو خریدی — قدرت جادوگر +۲۵!", show_alert=True)
            else:
                if u["gold"] < need_g or u.get("wheat", 0) < need_wh:
                    await db.close()
                    await q.answer(f"🪄 منابع کافی نیست! نیاز: {to_persian_num(need_g)} طلا + {to_persian_num(need_wh)} گندم",
                                   show_alert=True)
                    return
                u2 = await get_user(db, user.id)
                await update_user(db, user.id,
                                  gold=max(0, u2["gold"] - need_g),
                                  wheat=max(0, u2.get("wheat", 0) - need_wh))
                await db.execute("UPDATE entity_wizards SET energy = MIN(200, energy + ?) WHERE user_id = ?",
                                 (add_e, int(user.id)))
                await db.commit()
                await db.close()
                await q.answer("🪄 پک انرژی مصرف شد — انرژی جادوگر شارژ شد!", show_alert=True)
            cat = find_item_category(item_key)
            if cat:
                await show_category(update, ctx, cat)
            return
        # بررسی منابع برای آیتم‌های لشکر (سرباز/کاهن/فیل/گرگ)
        if item_type == "army":
            from db import ARMY_PRICES, ARMY_UNIT_INFO
            unit_prices = ARMY_PRICES.get(item_name, {})
            need_stone = unit_prices.get("stone", 0) * buy_qty
            need_wheat = unit_prices.get("wheat", 0) * buy_qty
            if need_stone > 0 and u.get("stone", 0) < need_stone:
                await q.answer(f"🪨 {to_persian_num(need_stone)} سنگ لازم داری!", show_alert=True)
                return
            if need_wheat > 0 and u.get("wheat", 0) < need_wheat:
                await q.answer(f"🌾 {to_persian_num(need_wheat)} گندم لازم داری!", show_alert=True)
                return
        # بررسی منابع برای مواد غذایی
        if item_type == "food":
            from db import ARMY_FOOD_INFO
            food_info = ARMY_FOOD_INFO.get(item_name, {})
            need_stone = food_info.get("price_stone", 0) * buy_qty
            need_wheat = food_info.get("price_wheat", 0) * buy_qty
            if need_stone > 0 and u.get("stone", 0) < need_stone:
                await q.answer(f"🪨 {to_persian_num(need_stone)} سنگ لازم داری!", show_alert=True)
                return
            if need_wheat > 0 and u.get("wheat", 0) < need_wheat:
                await q.answer(f"🌾 {to_persian_num(need_wheat)} گندم لازم داری!", show_alert=True)
                return
        # خرید موفق - دوباره کاربر رو بخون
        u = await get_user(db, user.id)
        # V124-FIX: TOCTOU - بین چک اولیه و اینجا کاربر ممکنه خرج کرده باشه؛
        # بدون floor، طلا منفی می‌شد!
        await update_user(db, user.id, gold=max(0, u["gold"] - total_price))
        if item_type == "shield":
            from utils.helpers import SHIELD_INFO, shield_category
            info = SHIELD_INFO.get(item_name)
            cat = shield_category(item_name)
            hours = info["hours"] if info else 15
            # V140-FIX: import محلی اینجا کل تابع را خراب می‌کرد (timedelta محلی می‌شد و
            # شاخه‌های دیگر UnboundLocalError می‌دادند — خطای «خرید خطا میده»)؛
            # حالا از import بالای ماژول استفاده می‌شود.
            shield_until = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()
            if cat == "destroy":
                await update_user(db, user.id,
                                  shield_count=1, shield_type=item_name, shield_until=shield_until,
                                  shield_destroy_type=item_name, shield_destroy_until=shield_until)
            elif cat == "attack":
                await update_user(db, user.id,
                                  shield_count=1, shield_type=item_name, shield_until=shield_until,
                                  shield_attack_type=item_name, shield_attack_until=shield_until)
            else:
                await update_user(db, user.id,
                                  shield_count=1, shield_type=item_name, shield_until=shield_until)
        elif item_type == "weapon":
            if "sword" in item_key:
                await update_user(db, user.id, sword_count=(u.get("sword_count") or 0) + buy_qty)
            else:
                await add_inventory(db, user.id, "weapon", item_name, buy_qty)
        elif item_type == "pet":
            await db.execute(
                "INSERT OR IGNORE INTO pets (user_id, pet_type, acquired_at) VALUES (?, ?, ?)",
                (user.id, item_name, datetime.now(timezone.utc).isoformat())
            )
        elif item_type == "army":
            # کسر سنگ و گندم و افزودن واحد لشکر
            from db import ARMY_PRICES, add_army_units
            unit_prices = ARMY_PRICES.get(item_name, {})
            new_stone = max(0, u.get("stone", 0) - unit_prices.get("stone", 0) * buy_qty)
            new_wheat = max(0, u.get("wheat", 0) - unit_prices.get("wheat", 0) * buy_qty)
            await update_user(db, user.id, stone=new_stone, wheat=new_wheat)
            await add_army_units(db, user.id, item_name, buy_qty)
        elif item_type == "food":
            # کسر سنگ و گندم و افزودن ماده غذایی
            from db import ARMY_FOOD_INFO, add_army_food
            food_info = ARMY_FOOD_INFO.get(item_name, {})
            new_stone = max(0, u.get("stone", 0) - food_info.get("price_stone", 0) * buy_qty)
            new_wheat = max(0, u.get("wheat", 0) - food_info.get("price_wheat", 0) * buy_qty)
            await update_user(db, user.id, stone=new_stone, wheat=new_wheat)
            await add_army_food(db, user.id, item_name, buy_qty)
        else:
            await add_inventory(db, user.id, item_type, item_name, buy_qty)

        if discount_percent > 0:
            await q.answer(f"🎉 خرید موفق! {item_name} (🏷️ {to_persian_num(discount_percent)}٪ تخفیف)", show_alert=True)
        else:
            await q.answer(f"🎉 خرید موفق! {item_name}", show_alert=True)
        await db.close()
        # برگشت به دسته
        cat = find_item_category(item_key)
        if cat:
            await show_category(update, ctx, cat)
    except Exception as e:
        logger.error(f"buy_item error: {e}", exc_info=True)
        try:
            await update.callback_query.answer("❌ خطا در خرید!", show_alert=True)
        except:
            pass


# ═══════════ V205: 🔢 خریدِ تعداد دلخواه (لشکر/سلاح/غذاها) ═══════════
from datetime import datetime as _dt, timezone as _tz
from utils.helpers import esc as _esc, format_big as _fbig
_SEP_EV = "⎯" * 22
PET_FOOD_COLS = {"chick", "pigeon", "grass", "pharaoh_water", "dragon_energy"}


async def _ensure_pending_table(db):
    await db.execute(
        "CREATE TABLE IF NOT EXISTS shop_pending_buy ("
        "user_id INTEGER PRIMARY KEY, item_key TEXT, created_at TEXT)")
    await db.commit()


async def buy_custom_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE, item_key: str):
    """دکمهٔ «تعداد دلخواه» — ثبتِ درخواست و پرسیدنِ عدد"""
    q = update.callback_query
    try:
        await q.answer()
    except Exception:
        pass
    item_info = ITEM_INFO_MAP.get(item_key)
    if not item_info:
        await q.answer("آیتم یافت نشد!", show_alert=True)
        return
    item_type, _, _ = item_info
    item_name = find_item_name(item_key)
    db = await get_db()
    try:
        await _ensure_pending_table(db)
        from db import get_price_with_discount
        unit_price, _dp = await get_price_with_discount(db, item_key)
        await db.execute(
            "INSERT INTO shop_pending_buy (user_id, item_key, created_at) VALUES (?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET item_key=excluded.item_key, created_at=excluded.created_at",
            (update.effective_user.id, item_key, _dt.now(_tz.utc).isoformat()))
        await db.commit()
    finally:
        await db.close()
    await q.message.reply_text(
        f"🔢 <b>خریدِ تعداد دلخواه</b>\n"
        f"{_SEP_EV}\n"
        f"📦 آیتم: <b>{_esc(item_name)}</b>\n"
        f"🪙 قیمتِ واحد: <code>{to_persian_num(unit_price)}</code> طلا\n"
        f"{_SEP_EV}\n"
        "✍️ حالا <b>فقط عددِ دلخواه</b> را بفرست (۱ تا ۱٫۰۰۰٫۰۰۰):\n"
        "مثال: <code>250</code>\n\n"
        "❌ انصراف: /cancel_buy",
        parse_mode="HTML")


async def purchase_core(db, user_id, item_key, qty):
    """خریدِ خام برای جریانِ تعدادِ دلخواه — همان قواعدِ فروشگاه (قیمت/تخفیف/رویداد/قفل)"""
    item_info = ITEM_INFO_MAP.get(item_key)
    if not item_info:
        return False, "آیتم یافت نشد!"
    item_type, item_name, _ = item_info
    if item_type not in ("weapon", "potion", "pet", "army", "food", "luxury"):
        return False, "این آیتم با تعدادِ دلخواه قابلِ خرید نیست!"
    from db import get_price_with_discount, ARMY_PRICES, ARMY_FOOD_INFO
    unit_price, _dp = await get_price_with_discount(db, item_key)
    if unit_price is None:
        return False, "قیمتِ این آیتم ثبت نشده!"
    u = await get_user(db, user_id)
    if not u:
        return False, "ابتدا /start بزن!"
    # قفلِ فروشگاهِ قبیله (V136)
    try:
        from handlers.clan_shop import is_shop_locked
        from handlers.clan_government import get_gov_member, member_class
        from handlers.clan import get_user_clan as _guc
        _clan, _m = await _guc(db, user_id)
        if _clan and await is_shop_locked(db, _clan["id"]):
            _gm = await get_gov_member(db, _clan["id"], user_id)
            if member_class(_gm) in ("peasant", "commander"):
                return False, "🔒 فرعون قبیله‌ات فروشگاه اصلی را قفل کرده!"
    except Exception:
        pass
    need_gold = unit_price * qty
    need_stone = need_wheat = 0
    if item_type == "army" and item_name in ARMY_PRICES:
        need_stone = ARMY_PRICES[item_name].get("stone", 0) * qty
        need_wheat = ARMY_PRICES[item_name].get("wheat", 0) * qty
    if item_type == "food" and item_name in ARMY_FOOD_INFO:
        fi = ARMY_FOOD_INFO[item_name]
        need_stone = int((fi.get("price_stone", 0) if isinstance(fi, dict) else getattr(fi, "price_stone", 0))) * qty
        need_wheat = int((fi.get("price_wheat", 0) if isinstance(fi, dict) else getattr(fi, "price_wheat", 0))) * qty
    if (u["gold"] < need_gold or u.get("stone", 0) < need_stone or u.get("wheat", 0) < need_wheat):
        return False, (f"🪙 منابع کافی نیست!\nنیاز: {_fbig(need_gold)} طلا"
                       + (f" + {to_persian_num(need_stone)} سنگ" if need_stone else "")
                       + (f" + {to_persian_num(need_wheat)} گندم" if need_wheat else ""))
    u2 = await get_user(db, user_id)
    await update_user(db, user_id,
                      gold=max(0, u2["gold"] - need_gold),
                      stone=max(0, u2.get("stone", 0) - need_stone),
                      wheat=max(0, u2.get("wheat", 0) - need_wheat))
    # تحویل
    if item_type == "weapon" and "sword" in item_key:
        await update_user(db, user_id, sword_count=u2.get("sword_count", 0) + qty)
    elif item_type in ("weapon", "potion", "luxury"):
        from db import add_inventory
        await add_inventory(db, user_id, item_type, item_name, qty)
    elif item_type == "pet":
        await db.execute(
            "INSERT OR IGNORE INTO pets (user_id, pet_type, acquired_at) VALUES (?,?,?)",
            (user_id, item_name, _dt.now(_tz.utc).isoformat()))
        await db.commit()
    elif item_type == "army":
        await db.execute(
            "INSERT INTO army_units (user_id, unit_type, count) VALUES (?,?,?) "
            "ON CONFLICT(user_id, unit_type) DO UPDATE SET count=count+?",
            (user_id, item_name, qty, qty))
        await db.commit()
    elif item_type == "food":
        if item_name in ARMY_FOOD_INFO:
            cur = await db.execute(
                f"UPDATE army_food SET {item_name}={item_name}+? WHERE user_id=?", (qty, user_id))
            if cur.rowcount == 0:
                await db.execute(
                    "INSERT INTO army_food (user_id, meat, rosary, chick, last_fed) VALUES (?,?,?,?,?)",
                    (user_id, qty if item_name == "meat" else 0,
                     qty if item_name == "rosary" else 0,
                     qty if item_name == "chick" else 0,
                     _dt.now(_tz.utc).isoformat()))
                await db.commit()
        elif item_name in PET_FOOD_COLS:
            cur = await db.execute(
                f"UPDATE pet_food SET {item_name}={item_name}+? WHERE user_id=?", (qty, user_id))
            if cur.rowcount == 0:
                await db.execute(
                    f"INSERT INTO pet_food (user_id, {item_name}) VALUES (?,?)", (user_id, qty))
                await db.commit()
        else:
            await update_user(db, user_id, gold=u2["gold"] + need_gold)
            return False, "این غذا تحویل‌پذیر نیست — طلا پس داده شد!"
    item_name = find_item_name(item_key)
    return True, (f"✅ <b>خرید شد!</b>\n"
                  f"📦 {_esc(item_name)} × <b>{to_persian_num(qty)}</b>\n"
                  f"🪙 کسرِ طلا: <b>{_fbig(need_gold)}</b>"
                  + (f" | 🪨 {to_persian_num(need_stone)}" if need_stone else "")
                  + (f" | 🌾 {to_persian_num(need_wheat)}" if need_wheat else ""))


async def maybe_pending_buy(update: Update, ctx: ContextTypes.DEFAULT_TYPE, db, text) -> bool:
    """هوکِ مسیریابِ متن: اگر درخواستِ تعدادِ دلخواهِ درِ انتظار دارد، عدد را پردازش کن"""
    t = (text or "").strip()
    try:
        await _ensure_pending_table(db)
        async with db.execute(
                "SELECT item_key FROM shop_pending_buy WHERE user_id = ?",
                (update.effective_user.id,)) as cur:
            row = await cur.fetchone()
    except Exception:
        return False
    if not row:
        return False
    item_key = row[0]
    if t == "/cancel_buy":
        await db.execute("DELETE FROM shop_pending_buy WHERE user_id = ?", (update.effective_user.id,))
        await db.commit()
        await update.message.reply_text("❌ خریدِ تعدادِ دلخواه لغو شد.", parse_mode="HTML")
        return True
    digits = t.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    clean = "".join(ch for ch in digits if ch.isdigit())
    if not clean:
        return False
    qty = int(clean)
    if qty < 1 or qty > 1_000_000:
        await update.message.reply_text("🔢 عدد باید بین ۱ تا ۱٫۰۰۰٫۰۰۰ باشد — دوباره بفرست یا /cancel_buy",
                                        parse_mode="HTML")
        return True
    ok, msg = await purchase_core(db, update.effective_user.id, item_key, qty)
    await db.execute("DELETE FROM shop_pending_buy WHERE user_id = ?", (update.effective_user.id,))
    await db.commit()
    await update.message.reply_text(msg, parse_mode="HTML")
    return True
