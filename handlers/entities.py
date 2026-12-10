# -*- coding: utf-8 -*-
"""V181 موج ۳۰: موجودیت‌های فانی — گرگینه/خون‌آشام/جادوگر + تکامل + شکار انفرادی
فرمان مالک V181: «موجودیت ← در قسمت پیشرفته و در سطح 30 باز بشه و سطح 45 میتونه تکامل بیابه»
• انتخاب موجودیت: دائمی، از سطح ۳۰ (جادوگر از سطح ۱۵)
• تکامل: از سطح ۴۵ فانی — شرط ۲۱۰M طلا + ۲۵ شکار پیروز
• شکار انفرادی: هر ساعت ۳ تا ۷ دقیقه (عین اعداد فرمان مالک V146) — جوایز فانی"""
import logging
import random
from datetime import datetime, timedelta, timezone

from telegram import Update
from telegram.ext import ContextTypes

import config
from config import ADMIN_ID
from db import (get_db, get_user, get_entity_user, update_entity_user,
                add_activity_score, add_player_xp, get_player_level_safe)
from handlers.entity_common import (get_display_name, entity_announce, add_entity_xp,
                                    _add_other_score, entity_level_gate, is_night_now,
                                    grant_mortal_currencies, take_mortal_currency)
from utils.helpers import en_num, esc, format_big, fmt_hms, cn, cbig
from utils.entity_keyboards import (entity_race_menu_kb, entity_race_confirm_kb,
                                    entity_race_shop_kb, entity_evolution_kb)
from handlers.common import safe_edit_send

logger = logging.getLogger(__name__)

# ═══════════ داده‌های نژاد (موج ۳۰ — پورت فانی) ═══════════
RACE_WEREWOLF = "werewolf"
RACE_VAMPIRE = "vampire"
RACE_WIZARD = "wizard"  # V176: جادوگر — انرژی و قدرت هر دو تا ۲۰۰٪ (فرمان مالک)
RACE_HUNTER = "hunter"  # V193: شکارچی — ضدِ خون‌آشام و گرگینه؛ خالکوبی تا ۱۰۰۰٪؛ فقط ۵ نفر در کل بازی
RACE_BALANCE = {
    RACE_WEREWOLF: {"name": "🐺 گرگینه", "pvp": 1.70, "boss": 1.50, "explore": 1.30, "economy": 1.00, "night": 0.30, "day": -0.20, "score": 850},
    RACE_VAMPIRE: {"name": "🦇 خون‌آشام", "pvp": 1.52, "boss": 1.35, "explore": 1.18, "economy": 1.20, "night": 0.37, "day": -0.25, "score": 870},
    RACE_WIZARD: {"name": "🧙 جادوگر", "pvp": 1.00, "boss": 1.00, "explore": 1.00, "economy": 1.00, "night": 0.00, "day": 0.00, "score": 860},
    RACE_HUNTER: {"name": "🏹 شکارچی", "pvp": 1.00, "boss": 1.00, "explore": 1.00, "economy": 1.00, "night": 0.10, "day": 0.00, "score": 880},
}

# V176: جادوگر — انرژی/قدرت/هزینهٔ جادو (اعداد دقیق فرمان مالک)
WIZARD_MAX_PCT = 200.0
WIZARD_POWER_REGEN_PER_MIN = 0.5
WIZARD_SPELL_TEXT = "جادو"

WIZARD_COSTS = {
    "fani":     {"label": "🧍 فانی",       "entry": 1,  "power": 0.2,  "energy": 0.6,  "power_step": 0.05, "energy_step": 0.1},
    "vampire":  {"label": "🦇 خون‌آشام",   "entry": 30, "power": 36.7, "energy": 59.8, "power_step": 9.3,  "energy_step": 14.7},
    "werewolf": {"label": "🐺 گرگینه",     "entry": 30, "power": 33.9, "energy": 55.8, "power_step": 8.2,  "energy_step": 12.8},
}


def wizard_spell_cost(kind, target_level):
    """هزینهٔ جادو روی هدف — (قدرت٪، انرژی٪)؛ فرمول مالک: پایهٔ سطح ورود + پلهٔ هر سطح بالاتر"""
    c = WIZARD_COSTS[kind]
    steps = max(0, int(target_level) - c["entry"])
    return (c["power"] + steps * c["power_step"], c["energy"] + steps * c["energy_step"])


def wizard_cooldown_minutes(activity):
    """کول‌داون بین جادوها: ۱۵ دقیقه؛ با فعالیت جادویی کم می‌شود (هر ۲۰ جادو ۰.۵ دقیقه)؛ حداقل ۱۰"""
    return max(10.0, 15.0 - min(5.0, (activity or 0) / 20.0 * 0.5))


# فروشگاه اختصاصی موجودیت‌ها — V181: فقط آیتم‌های مؤثر در فانی؛ همهٔ قیمت‌ها ارز فانی
# (سنگ ×۱۴ هم‌ارز سنگ الهی قبلی؛ تاج‌های سیاه‌نمایی و آیتم‌های دوئل/تولید جاویدانی حذف شدند)
RACE_SHOP = {
    RACE_WEREWOLF: [
        {"key": "fresh_meat", "name": "🥩 گوشت تازه", "price": 7_000, "effect": "instant_xp", "value": 300, "desc": "XP فوری +۳۰۰"},
        {"key": "hunt_blood", "name": "🩸 خون شکار", "price": 70_000, "effect": "hunt_next_guarantee", "value": 1, "desc": "شکار بعدی قطعاً موفق"},
        {"key": "moon_stone", "name": "🌕 سنگ ماه", "price": 700_000, "effect": "instant_xp", "value": 25_000, "desc": "XP فوری +۲۵٬۰۰۰"},
        {"key": "golden_paw", "name": "🐺 پنجهٔ طلایی", "price_gold": 14_000_000, "effect": "hunt_luck", "value": 0.05, "days": 30, "desc": "+۵٪ شانس شکار برای ۳۰ روز"},
    ],
    RACE_VAMPIRE: [
        {"key": "blood_bag", "name": "🩸 کیسه خون", "price": 7_000, "effect": "instant_xp", "value": 300, "desc": "XP فوری +۳۰۰"},
        {"key": "noble_blood", "name": "🧛 خون اشرافی", "price": 70_000, "effect": "hunt_next_guarantee", "value": 1, "desc": "شکار بعدی قطعاً موفق + درمان زخم گرگی"},
        {"key": "night_stone", "name": "🌙 سنگ شب", "price": 700_000, "effect": "instant_xp", "value": 25_000, "desc": "XP فوری +۲۵٬۰۰۰"},
        {"key": "anti_sun", "name": "🌞 ضد آفتاب", "price_gold": 14_000_000, "effect": "hunt_luck", "value": 0.05, "days": 30, "desc": "+۵٪ شانس شکار برای ۳۰ روز"},
    ],
}


async def hunt_luck_bonus(db, user_id):
    """+۵٪ شانس شکار از آیتم‌های زمان‌دار موجودیت (پنجهٔ طلایی/ضد آفتاب)"""
    try:
        now = datetime.now(timezone.utc).isoformat()
        async with db.execute(
            "SELECT 1 FROM entity_race_items WHERE user_id = ? AND item_key IN ('golden_paw', 'anti_sun') "
            "AND expires_at > ? LIMIT 1", (user_id, now)) as cur:
            return 0.05 if await cur.fetchone() else 0.0
    except Exception:
        return 0.0


def hunt_rewards(level, race):
    """V214 (فرمانِ مالک): جوایزِ دقیقِ شکارِ انفرادی برایِ خون‌آشام و گرگینه —
    طلا ۲۰-۱۵۰K | گندم ۴۰-۲۰۰K | سنگ ۲-۲۰K | چوب ۲٫۵-۲۵K | اعتبار ۱۰-۵۰ | XP ۵۰-۲۰۰ | خون ۱۰-۳۵"""
    r = config.SOLO_HUNT_REWARDS
    rw = {
        "gold": random.randint(*r["gold"]),
        "wheat": random.randint(*r["wheat"]),
        "stone": random.randint(*r["stone"]),
        "wood": random.randint(*r["wood"]),
        "credit": random.randint(*r["credit"]),
        "xp": random.randint(*r["xp"]),
        "blood": random.randint(*r["blood"]),
    }
    return rw


async def _ans(update, q, text, alert=True, show_alert=None, **kw):
    """پاسخ امن: دکمه → q.answer؛ دستور متنی → پیام"""
    if show_alert is not None:
        alert = show_alert
    if q:
        try:
            await q.answer(text, show_alert=alert)
        except Exception:
            pass
    elif update.message:
        try:
            await update.message.reply_text(text, parse_mode="HTML")
        except Exception:
            pass


async def _race_level(db, user_id):
    """سطح موجودیت = سطح فانی (V181)"""
    return get_player_level_safe(await get_user(db, user_id), user_id)


# ═══════════ منوی موجودیت ═══════════

async def entity_race_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        lvl = get_player_level_safe(u, user.id)
        eu = await get_entity_user(db, user.id)
        race = eu.get("race") if eu else None
        if race:
            rb = RACE_BALANCE[race]
            text = (
                f"{rb['name']} <b>— مسیر ابدی تو</b>\n\n"
                f"💰 اقتصاد: <b>{en_num(int(rb['economy'] * 100))}٪</b>\n"
                f"🌙 شب: <b>+{en_num(int(rb['night'] * 100))}٪</b>   ☀️ روز: <b>{en_num(int(rb['day'] * 100))}٪</b>\n\n")
            # V215 (فرمان مالک): انرژیِ ۱۰۰۰٪ در پنلِ موجودیت
            if race in (RACE_VAMPIRE, RACE_WEREWOLF):
                try:
                    from handlers.entity_common import energy_info as _ei
                    _e, _lu, _lk, _rs = await _ei(db, user.id)
                    _line = f"⚡ <b>انرژی: {en_num(int(_e))}٪</b> از {en_num(1000)}"
                    if _lu:
                        _line += " — ⏳ قفلِ شکار فعال است"
                    else:
                        _line += " — زوالِ خودکار فقط ۸ تا ۲۱"
                    text += _line + "\n\n"
                except Exception:
                    pass
            if race == RACE_HUNTER:
                # V193: پنلِ شکارچی — خالکوبی/مرحله/کول‌داون/۵ رویدادِ آخر
                try:
                    from handlers.entity_hunter import hunter_panel_lines
                    text += await hunter_panel_lines(db, user.id, eu)
                    text += ("\n🏹 <b>شکارِ شکارچی:</b> روی پیامِ هدف ریپلای کن و بنویس <code>شکار شکارچی</code>\n\n")
                except Exception:
                    pass
            else:
                text += (
                    f"🏹 <b>شکار انفرادی:</b> هر ساعت یک بار؛ بین 3 تا 7 دقیقه طول می‌کشد؛ موفقیت و شکست دارد.\n"
                    f"⏳ وضعیت: {_hunt_status_line(eu)}\n\n")
            # V155: وضعیت خون/زخم/خواب برای خون‌آشام‌ها
            if race == RACE_VAMPIRE:
                try:
                    from handlers.entity_blood import bb_get, get_wound, is_sleeping
                    row = await bb_get(db, user.id)
                    sleeping, until = await is_sleeping(db, user.id)
                    w_active, w_until = await get_wound(db, user.id)
                    if sleeping:
                        left_h = max(0, int((until - datetime.now(timezone.utc)).total_seconds() // 3600))
                        text += f"💤 <b>در خواب ابدی هستی</b> — {en_num(left_h)} ساعت دیگر بیدار می‌شوی.\n"
                    if w_active:
                        left_h = max(0, int((w_until - datetime.now(timezone.utc)).total_seconds() // 3600))
                        text += (f"🩸 <b>زخم گرگی داری!</b> تولید -{en_num(config.WOLF_WOUND_PROD_PCT)}٪ — "
                                 f"{en_num(left_h)} ساعت مانده (درمان: خون اشرافی)\n")
                    text += f"🩸 انبار خون: <b>{en_num(row['units'])}</b> واحد"
                    if row["thirsty"]:
                        text += f" — 🥵 <b>عطش!</b> تولید -{en_num(config.BLOOD_THIRST_PROD_PCT)}٪"
                    text += "\n\n"
                except Exception:
                    pass
            text += ("💡 انتخابت دائمی است — حتی ادمین کل نمی‌تواند عوضش کند!")
            await safe_edit_send(update, text, entity_race_menu_kb(race))
        elif lvl >= config.ENTITY_LEVEL_REQ:
            text = (
                "🌙 <b>شبِ مرموز</b> 🌙\n\n"
                "موجودی ناشناخته‌ای به تو حمله کرد؛ نجات یافتی اما چیزی در خونت عوض شده...\n"
                "سه مسیر پیش رویت است و <b>این انتخاب دائمی است</b>:\n\n"
                "🐺 <b>گرگینه</b> — تخصص شکار و قدرت\n"
                "🦇 <b>خون‌آشام</b> — همه‌کارهٔ خون‌سرد: گاز گرفتن، اجبار، انبار خون\n"
                "🧙 <b>جادوگر</b> — خداوند جادو: انرژی و قدرت ۲۰۰٪؛ با دستور «جادو» کاربران را جادو می‌کند\n"
                "🏹 <b>شکارچی</b> — ضدِ خون‌آشام و گرگینه؛ خالکوبیِ بدن تا ۱۰۰۰٪؛ فقط ۵ نفر در کل مصر!\n"
                "🐫 <b>مسافر</b> — عضوِ مسافرانِ مصر... به زودی!\n\n"
                "⚖️ انتخاب با توست! 🗿")
            await safe_edit_send(update, text, entity_race_menu_kb(None, lvl))
        else:
            text = (
                f"🎭 <b>موجودیت‌ها</b>\n\n"
                f"در سطح <b>{en_num(config.ENTITY_LEVEL_REQ)}</b> فانی، شبی مرموز می‌رسد و بین <b>🐺 گرگینه</b>، "
                f"<b>🦇 خون‌آشام</b>، <b>🧙 جادوگر</b> و <b>🏹 شکارچی</b> (فقط ۵ نفر!) انتخاب دائمی می‌کنی — "
                f"و خبرِ <b>🐫 مسافر</b> هم به زودی می‌رسد...\n"
                f"سطح فعلی تو: <b>{en_num(lvl)}</b> — {en_num(config.ENTITY_LEVEL_REQ - lvl)} سطح مانده!\n\n"
                "از همان لحظه، <b>شکار انفرادی</b> هم برایت باز می‌شود: هر ساعت یک شکارِ 3 تا 7 دقیقه‌ای با برد و باخت.")
            await safe_edit_send(update, text, entity_race_menu_kb(None, lvl))
    finally:
        await db.close()


async def erace_info(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = (
        "📊 <b>جدول موجودیت‌ها</b>\n\n"
        "🧍 فانی عادی | 🐺 گرگینه | 🦇 خون‌آشام | 🧙 جادوگر\n"
        "💰 اقتصاد: 100٪ | 100٪ | 120٪ | 100٪ — خون‌آشام با نفوذ ثروت می‌سازد\n"
        "🌙 شب (18-6): — | +30٪ شکار | +37٪ شکار | — \n"
        "☀️ روز (6-18): — | -20٪ شکار | -25٪ شکار | —\n"
        "🧙 جادوگر: ضریب شکار ۱۰۰٪ — به‌جایش جادو می‌کند! انرژی و قدرت هر دو ۲۰۰٪؛ هر جادو مصرف دارد، قدرت هر دقیقه ۰٫۵٪ شارژ می‌شود، انرژی از فروشگاه (دستهٔ «موجودیت»).\n"
        "🪄 جادو روی هدف: فانی ارزان‌ترین، خون‌آشام/گرگینه گران‌ترین — هرچه هدف سطح‌بالاتر، گران‌تر! کول‌داون ۱۰-۱۵ دقیقه.\n\n"
        "🧛 قدرت‌های ویژه: گاز گرفتن (ریپلای «گاز گرفتن») • اجبار ذهنی (ریپلای «اجبار») • خواب ابدی • انبار خون • زخم گرگی\n\n"
        "🏹 <b>شکارچی (V193 — فقط ۵ نفر):</b> ضدِ خون‌آشام و گرگینه! ریپلای روی هدف + «شکار شکارچی»؛ "
        "خالکوبیِ بدن با هر شکار بزرگ‌تر می‌شود (فانی ۶۰٪/+۳٪ — موجودیت ۴۵٪/+۷٪ و شکستِ موجودیتی -۳٪)؛ "
        "تکاملِ ۱۰۰٪ با جوایزِ افسانه‌ای، سقفِ نهایی ۱۰۰۰٪؛ کول‌داونِ زندهٔ ۵-۱۲ دقیقه؛ "
        "زوالِ ساعتیِ بی‌شکاری ۱-۲٪ (در پنل)؛ گروهِ کاملِ ۵تایی = +۱۰٪ قدرتِ نبردِ همه!\n\n"
        "🐫 <b>مسافر:</b> به زودی... اولین مُهرِ جاده منتظرِ توست.\n\n"
        f"🎭 انتخاب موجودیت از سطح {en_num(config.ENTITY_LEVEL_REQ)} • تکامل از سطح {en_num(config.ENTITY_EVOLVE_LEVEL)} (V181)\n\n"
        "🏹 گرگینه و خون‌آشام شکار انفرادی دارند: هر ساعت، 3 تا 7 دقیقه، برد/باخت.")
    await safe_edit_send(update, text, entity_race_menu_kb(None, 30))


async def erace_choose(update: Update, ctx: ContextTypes.DEFAULT_TYPE, race: str):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        lvl = get_player_level_safe(u, user.id)
        eu = await get_entity_user(db, user.id)
        if eu and eu.get("race"):
            await q.answer("انتخاب دائمی است! دیگر قابل تغییر نیست 🗿", show_alert=True)
            return
        if lvl < config.ENTITY_LEVEL_REQ:
            await q.answer(f"اول به سطح {en_num(config.ENTITY_LEVEL_REQ)} فانی برس!", show_alert=True)
            return
        if race == RACE_HUNTER:
            # V193: سقفِ ۵ شکارچی در کل بازی
            async with db.execute("SELECT COUNT(*) FROM entity_users WHERE race = 'hunter'") as cur:
                (n_h,) = await cur.fetchone()
            if n_h >= 5:
                await q.answer(f"🏹 ظرفیتِ شکارچی‌ها پُر است ({en_num(n_h)}/5)! جا باز شود خبر می‌رسی.", show_alert=True)
                return
        rb = RACE_BALANCE[race]
        text = (
            f"{rb['name']} <b>— انتخاب نهایی</b>\n\n"
            "⚠️ این انتخاب <b>ابدی</b> است: هیچ دکمه، هیچ دستور، حتی ادمین کل نمی‌تواند برگرداند!\n"
            f"نقش تو: {'قدرت شکار و شب‌گردی' if race == RACE_WEREWOLF else ('اقتصاد و جاسوسی و کنترل — همه‌کارهٔ خون‌سرد' if race == RACE_VAMPIRE else ('خداوند جادو — انرژی و قدرت ۲۰۰٪؛ با «جادو» هر کاربری را جادو می‌کنی' if race == RACE_WIZARD else 'ضدِ خون‌آشام و گرگینه — خالکوبیِ بدن تا ۱۰۰۰٪؛ فقط ۵ نفر در کل مصر!'))}\n\n"
            "امضا می‌کنی؟")
        await safe_edit_send(update, text, entity_race_confirm_kb(race))
    finally:
        await db.close()


async def erace_confirm(update: Update, ctx: ContextTypes.DEFAULT_TYPE, race: str):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        lvl = get_player_level_safe(u, user.id)
        eu = await get_entity_user(db, user.id)
        if eu and eu.get("race"):
            await q.answer("انتخاب دائمی است!", show_alert=True)
            return
        if lvl < config.ENTITY_LEVEL_REQ:
            await q.answer("سطحت کم است!", show_alert=True)
            return
        if race == RACE_HUNTER:
            # V193: سقفِ ۵ شکارچی — دوباره در تأیید نهایی چک می‌شود (مسابقهٔ ظرفیت)
            async with db.execute("SELECT COUNT(*) FROM entity_users WHERE race = 'hunter'") as cur:
                (n_h,) = await cur.fetchone()
            if n_h >= 5:
                await q.answer(f"🏹 ظرفیتِ شکارچی‌ها پُر شد ({en_num(n_h)}/5)!", show_alert=True)
                return
        now = datetime.now(timezone.utc).isoformat()
        await db.execute(
            "INSERT INTO entity_users (user_id, race, race_chosen_at) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET race = ?, race_chosen_at = ?",
            (user.id, race, now, race, now))
        await db.commit()
        await q.answer(f"🎉 تو ابدیاً {RACE_BALANCE[race]['name']} شدی!", show_alert=True)
        if race == RACE_WIZARD:
            # V176: پیام تحول جادوگر (فرمان مالک)
            text = (
                f"🌀 <b>تحول کامل!</b> 🌀\n\n"
                f"جادوی باستانی در رگ‌هایت جاری شد؛ تو از این لحظه <b>🧙 جادوگر</b> هستی — تا ابد.\n\n"
                "✨ <b>انرژی و قدرت:</b> هر دو الان <b>۲۰۰٪</b> هستند (سقف ۲۰۰٪)\n"
                "🔮 هر جادو انرژی و قدرت مصرف می‌کند — هزینه بسته به موجودیتِ هدف:\n"
                "• 🧍 فانی: ۰٫۲٪ قدرت + ۰٫۶٪ انرژی (هر سطح بالاترِ هدف: +۰٫۰۵٪/+۰٫۱٪)\n"
                "• 🦇 خون‌آشام: ۳۶٫۷٪ قدرت + ۵۹٫۸٪ انرژی (هر سطح بالای ۳۰: +۹٫۳٪/+۱۴٫۷٪)\n"
                "• 🐺 گرگینه: ۳۳٫۹٪ قدرت + ۵۵٫۸٪ انرژی (هر سطح بالای ۳۰: +۸٫۲٪/+۱۲٫۸٪)\n\n"
                "⏳ کول‌داون بین جادوها: ۱۰ تا ۱۵ دقیقه — هرچه بیشتر جادو کنی، کوتاه‌تر!\n"
                "🔄 قدرت هر دقیقه خودکار ۰٫۵٪ شارژ می‌شود؛ انرژی فقط از فروشگاه ← دستهٔ «موجودیت»\n\n"
                f"🪄 <b>جادو کردن:</b> روی پیام کاربر ریپلای کن و بنویس <code>جادو</code>")
            await safe_edit_send(update, text, entity_race_menu_kb(race))
            return
        if race == RACE_HUNTER:
            # V193: پیامِ تحولِ شکارچی (فرمانِ مالک)
            text = (
                "🏹 <b>تحول کامل!</b> 🏹\n\n"
                "خالکوبیِ کهن روی بازوی تو نقش بست؛ تو از این لحظه <b>🏹 شکارچی</b> هستی — تا ابد.\n\n"
                "🎯 <b>شکارِ شکارچی:</b> روی پیامِ هدف ریپلای کن و بنویس <code>شکار شکارچی</code>\n"
                "• 🧍 کاربرِ عادی / 🧙 جادوگر: ۶۰٪ موفقیت — خالکوبی <code>+3%</code>\n"
                "• 🦇 خون‌آشام / 🐺 گرگینه: ۴۵٪ موفقیت — خالکوبی <code>+7%</code>؛ شکست: <code>-3%</code>\n"
                "• ⏱ هر شکار <b>۱ دقیقه</b> با نوارِ پیشرفتِ ⊙\n\n"
                "⏳ <b>کول‌داونِ 5 تا 12 دقیقه:</b> هر شکارِ پیزارش کوتاه‌تر می‌کند (تا ۵د)، "
                "هر ساعتِ بی‌شکاری بلندترش (تا ۱۲د)!\n"
                "⚠️ <b>زوالِ بی‌صدا:</b> هر ساعتِ بی‌شکاری <code>1-2%</code> خالکوبی می‌سوزد — در پنلِ موجودیت می‌بینی، پیامی نمی‌رود.\n\n"
                "🧬 <b>تکامل در ۱۰۰٪:</b> جوایزِ افسانه‌ای (تخم انگور، شتر، سرباز، فیل، کاهن، گوشت، جوجه، تسبیح، طلا، گندم، XP) — سقفِ بعدی <b>۱۰۰۰٪</b> با جوایزِ بزرگ‌تر!\n"
                "🔥 <b>گروهِ ۵ شکارچی:</b> وقتی هر ۵ شکارچیِ مصر به ۱۰۰٪ برسند — همه +۱۰٪ قدرت در همهٔ نبردها + برکتِ اقتصادیِ دائمی!\n\n"
                "🛒 به زودی: آیتم‌های اختصاصیِ شکارچی در فروشگاه + جوایزِ بیشتر...\n"
                "برای شکار: ریپلای روی هدف + بنویس <code>شکار شکارچی</code>")
            await safe_edit_send(update, text, entity_race_menu_kb(race))
            return
        # پیام تحول + راهنمای شکار
        text = (
            f"🌕 <b>تحول کامل!</b> 🌕\n\n"
            f"خونت تغییر کرد؛ تو از این لحظه <b>{RACE_BALANCE[race]['name']}</b> هستی — تا ابد.\n\n"
            "🏹 <b>شکار انفرادی باز شد:</b>\n"
            "• هر ساعت یک بار شکار می‌روی\n"
            "• شکار بین <b>3 تا 7 دقیقه</b> طول می‌کشد\n"
            "• <b>موفقیت و شکست</b> دارد؛ شکار موفق = سنگ + طلا + گندم + XP فانی + امتیاز لیدربورد\n"
            "• شب‌ها (18 تا 6) شانس موفقیت بیشتر است!\n\n"
            "برای شکار: صفحهٔ اصلی ← 🏹 شکار یا بنویس «شکار انفرادی»")
        await safe_edit_send(update, text, entity_race_menu_kb(race))
    finally:
        await db.close()


# ═══════════ شکار انفرادی (فرمان مالک) ═══════════

def _hunt_status_line(eu):
    """خط وضعیت شکار — بدون کوئری"""
    now = datetime.now(timezone.utc)
    status = eu.get("hunt_status") or "none"
    if status == "active":
        ends = eu.get("hunt_ends_at")
        try:
            end_dt = datetime.fromisoformat(ends)
            if end_dt > now:
                mins = int((end_dt - now).total_seconds() // 60) + 1
                return f"🎯 در حال شکار — ~{en_num(mins)} دقیقه مانده"
            return "🎯 شکار تمام شده — نتیجه را بگیر!"
        except Exception:
            return "—"
    last = eu.get("hunt_last_start")
    if last:
        try:
            last_dt = datetime.fromisoformat(last)
            elapsed = (now - last_dt).total_seconds()
            if elapsed < config.ENTITY_HUNT_COOLDOWN_SECONDS:
                mins = int((config.ENTITY_HUNT_COOLDOWN_SECONDS - elapsed) // 60) + 1
                return f"⏳ کول‌داون — {en_num(mins)} دقیقه تا شکار بعدی"
        except Exception:
            pass
    return "✅ آمادهٔ شکار"


async def hunt_success_chance(db, user_id, race):
    """شانس موفقیت: پایه + شب/روز + تکامل + آیتم شانس (سقف 15-85٪)"""
    p = config.ENTITY_HUNT_BASE_SUCCESS
    try:
        from handlers.entities import evolution_row
        if await evolution_row(db, user_id):
            p += config.ENTITY_EVOLVE_HUNT_BONUS
    except Exception:
        pass
    p += await hunt_luck_bonus(db, user_id)
    if is_night_now():
        p += config.ENTITY_HUNT_NIGHT_BONUS
    else:
        p += config.ENTITY_HUNT_DAY_PENALTY  # منفی
    return max(config.ENTITY_HUNT_SUCCESS_CAP[0], min(config.ENTITY_HUNT_SUCCESS_CAP[1], p))


async def hunt_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """شکار انفرادی — دکمهٔ صفحهٔ اصلی (گیت سطح ۳۰ فانی — فرمان مالک V181)"""
    user = update.effective_user
    q = update.callback_query
    if not await entity_level_gate(update, ctx, user.id, config.ENTITY_LEVEL_REQ):
        return
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        lvl = get_player_level_safe(u, user.id)
        eu = await get_entity_user(db, user.id)
        if not eu or not eu.get("race"):
            text = (
                f"🏹 <b>شکار انفرادی</b>\n\n"
                f"شکار ویژهٔ صاحبان موجودیت است (گرگینه/خون‌آشام — نه جادوگر).\n"
                f"موجودیت از سطح {en_num(config.ENTITY_LEVEL_REQ)} در منوی «🎯 پیشرفته» انتخاب می‌شود — "
                f"سطح فعلی تو: <b>{en_num(lvl)}</b>.")
            if q:
                await q.answer()
            await safe_edit_send(update, text, KB([[IKB("🧬 موجودیت", "entity_race_menu", COLOR_BLUE)]],
                                                  [[IKB("🔙", "main_menu", COLOR_BLUE)]]))
            return
        race = eu["race"]
        if race == RACE_HUNTER:
            # V193: شکارچی شکارِ هدف‌محور دارد — دستورِ «شکار شکارچی»
            await _ans(update, q, "🏹 شکارچی هدف‌محور شکار می‌کند! روی پیامِ هدف ریپلای کن و بنویس «شکار شکارچی».", show_alert=True)
            return
        if race == RACE_WIZARD:
            await _ans(update, q, "🧙 جادوگر شکار نمی‌رود — جادو می‌کند! از دستور «جادو» استفاده کن.", show_alert=True)
            return
        # ═══ V214: دروازهٔ انرژی — فرسودگیِ شکارچی، شکارِ انفرادی را هم می‌بندد ═══
        from handlers.entity_common import energy_info as _ei
        _e, _lu, _lk, _rs = await _ei(db, user.id)
        if _lu and _lk == "all":
            await _ans(update, q, "🚫 شکارچیان تو را فرسوده‌اند — تا بازگشتِ انرژی (۲-۵ روز) حتی شکارِ انفرادی ممنوع است!", show_alert=True)
            return
        now = datetime.now(timezone.utc)
        status = eu.get("hunt_status") or "none"
        # حالت 1: شکار فعال است
        if status == "active":
            ends = eu.get("hunt_ends_at")
            try:
                end_dt = datetime.fromisoformat(ends)
            except Exception:
                end_dt = now
            if now < end_dt:
                mins = int((end_dt - now).total_seconds() // 60) + 1
                await _ans(update, q, f"🎯 هنوز در شکاری! {fmt_hms((end_dt - now).total_seconds())} دیگر برگرد.", show_alert=True)
                return
            await _resolve_hunt(db, update, ctx, eu)
            return
        # حالت 2: کول‌داون
        last = eu.get("hunt_last_start")
        if last:
            try:
                elapsed = (now - datetime.fromisoformat(last)).total_seconds()
                if elapsed < config.ENTITY_HUNT_COOLDOWN_SECONDS:
                    mins = int((config.ENTITY_HUNT_COOLDOWN_SECONDS - elapsed) // 60) + 1
                    await _ans(update, q, f"⏳ شکار هر ساعت یک بار! {fmt_hms(config.ENTITY_HUNT_COOLDOWN_SECONDS - elapsed)} صبر کن.", show_alert=True)
                    return
            except Exception:
                pass
        # شروع شکار: 3 تا 7 دقیقه تصادفی
        duration = random.randint(config.ENTITY_HUNT_MIN_SECONDS, config.ENTITY_HUNT_MAX_SECONDS)
        starts = now.isoformat()
        ends = (now + timedelta(seconds=duration)).isoformat()
        await update_entity_user(db, user.id, hunt_status="active", hunt_started_at=starts,
                                 hunt_ends_at=ends, hunt_last_start=starts)
        await db.commit()
        await _ans(update, q, "🏹 شکار شروع شد!", show_alert=False)
        p = int(await hunt_success_chance(db, user.id, race) * 100)
        # V153 (فرمان مالک): دکمهٔ «نتیجهٔ شکار» زیر همین پیام
        hunt_result_kb = KB([[IKB("🎯 نتیجهٔ شکار", "hunt_menu", COLOR_GREEN)]])
        try:
            await ctx.bot.send_message(
                user.id,
                f"🏹 <b>شکار انفرادی آغاز شد!</b>\n\n"
                f"{RACE_BALANCE[race]['name']} به تاریکی قدم می‌گذارد...\n"
                f"⏱ طول شکار: <code>{fmt_hms(duration)}</code>\n"
                f"🎲 شانس موفقیت فعلی: ~{en_num(p)}٪\n\n"
                "⏳ وقتی زمان تمام شد، دکمهٔ زیر را بزن تا نتیجه را بگیری!",
                parse_mode="HTML",
                reply_markup=hunt_result_kb)
        except Exception:
            pass
    finally:
        await db.close()


async def _resolve_hunt(db, update, ctx, eu):
    """حل شکار — فقط یک بار (idempotent: status باید active باشد)"""
    user_id = eu["user_id"]
    q = update.callback_query
    now = datetime.now(timezone.utc).isoformat()
    chance = await hunt_success_chance(db, user_id, eu["race"])
    success = random.random() < chance
    u = await get_user(db, user_id)
    lvl = get_player_level_safe(u, user_id)
    race = eu["race"]
    # شکار بعدی قطعاً موفق (آیتم مصرفی: خون شکار / خون اشرافی)
    async with db.execute(
        "SELECT id FROM entity_race_items WHERE user_id = ? AND item_key IN ('hunt_blood', 'noble_blood') LIMIT 1",
        (user_id,)) as cur:
        guaranteed = await cur.fetchone() is not None
    if guaranteed:
        success = True
        await db.execute(
            "DELETE FROM entity_race_items WHERE user_id = ? AND item_key IN ('hunt_blood', 'noble_blood')",
            (user_id,))
    if success:
        rw = hunt_rewards(lvl, race)
        upd = {"hunts_total": (eu["hunts_total"] or 0) + 1, "hunts_won": (eu["hunts_won"] or 0) + 1,
               "hunt_status": "none", "hunt_ends_at": None}
        await update_entity_user(db, user_id, **upd)
        await grant_mortal_currencies(db, user_id, gold=rw.get("gold", 0), wheat=rw.get("wheat", 0),
                                      stone=rw.get("stone", 0), wood=rw.get("wood", 0),
                                      credit=rw.get("credit", 0))  # V214: چوب و اعتبار هم آمد
        await add_entity_xp(db, user_id, rw.get("xp", 0))
        # امتیاز «دیگر موارد»: شکار موفق = +3 (سقف 20/ساعت)
        granted = await _add_other_score(db, user_id, config.ENTITY_SCORE_OTHER["hunt_success"])
        await db.execute(
            "INSERT INTO hunt_log (user_id, success, reward, hunt_date) VALUES (?, 1, ?, ?)",
            (user_id, str(rw.get("stone", 0)), now))
        # V214 (فرمانِ مالک): خونِ ۱۰-۳۵ واحدی برایِ هر دو — خون‌آشام و گرگینه
        blood_units = 0
        try:
            from handlers.entity_blood import bb_earn
            blood_units = await bb_earn(db, user_id, int(rw.get("blood", 0)))
        except Exception:
            blood_units = 0
        await db.commit()
        # غنیمت «زیر هم» — هر ارز یک خط با نام کامل و عدد قابل کپی
        icon_map = {"gold": "💰 طلا", "stone": "🪨 سنگ", "wheat": "🌾 گندم", "wood": "🪵 چوب", "credit": "⭐ اعتبار"}  # V214
        rw_lines = "\n".join(
            f"  {icon_map.get(k, k)}: <code>{format_big(v)}</code>"
            for k, v in rw.items() if k != "xp" and v)
        msg = (
            "═══════════════════\n"
            f"🎉 <b>شکار پیروز!</b> 🎉\n"
            "═══════════════════\n\n"
            f"🏹 شکارچی: {RACE_BALANCE[race]['name']}\n"
            "🎁 <b>غنیمت:</b>\n"
            f"{rw_lines}\n"
            f"✨ XP فانی: <code>+{en_num(rw.get('xp', 0))}</code>"
            + (f"\n🩸 خونِ تازه: <code>+{en_num(blood_units)}</code> واحد به انبار خون" if blood_units else "")
            + (f"\n🏆 امتیاز لیدربورد: <code>+{en_num(granted)}</code>" if granted else "") +
            "\n═══════════════════\n"
            "⏳ شکار بعدی: <code>01:00:00</code> دیگر")
    else:
        xp_gain = 15
        await update_entity_user(db, user_id, hunts_total=(eu["hunts_total"] or 0) + 1,
                                 hunt_status="none", hunt_ends_at=None)
        await add_entity_xp(db, user_id, xp_gain)
        await db.execute(
            "INSERT INTO hunt_log (user_id, success, reward, hunt_date) VALUES (?, 0, NULL, ?)",
            (user_id, now))
        await db.commit()
        msgs_fail = [
            "💔 شکار ناموفق بود... شکارچی، شکار شد! 🗿\n\n✨ فقط کمی تجربهٔ تلخ برداشتی.",
            "🌫 طعمه تورفت و غم بیرون آمد؛ امشب ماه بدشانسی بود...\n\n✨ +15 XP تجربه",
            "🐾 ردپا گم شد؛ باد جهتی برد که نباید...\n\n✨ +15 XP",
        ]
        msg = random.choice(msgs_fail) + "\n═══════════════════\n⏳ شکار بعدی: <code>01:00:00</code> دیگر"
    try:
        if q:
            await q.answer("🎯 نتیجه آماده است!", show_alert=False)
        await ctx.bot.send_message(user_id, msg, parse_mode="HTML",
                                   reply_markup=entity_race_menu_kb(race))
    except Exception:
        pass


# ═══════════ فروشگاه موجودیت ═══════════

async def erace_shop(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = await get_db()
    try:
        eu = await get_entity_user(db, user.id)
        if not eu or not eu.get("race"):
            if update.callback_query:
                await update.callback_query.answer("اول موجودیت انتخاب کن (سطح ۳۰)!", show_alert=True)
            return
        race = eu["race"]
        if race == RACE_WIZARD:
            await safe_edit_send(update,
                "🛒 <b>فروشگاه جادوگر</b>\n\n"
                "پک‌های انرژی تو در فروشگاه فانی ← دستهٔ «🧬 موجودیت» است:\n"
                "• 🪄 پک انرژی ۵۰٪ — شرط: انرژی زیر ۱۵۰٪\n"
                "• 🪄 پک انرژی ۱۰۰٪ — شرط: انرژی زیر ۱۰۰٪\n\n"
                "💡 قدرت خودت هر دقیقه ۰٫۵٪ خودکار شارژ می‌شود!",
                entity_race_menu_kb(race))
            return
        u = await get_user(db, user.id)
        items = RACE_SHOP[race]
        lines = [f"🛒 <b>فروشگاه {RACE_BALANCE[race]['name']}</b>\n",
                 f"🪨 سنگ تو: <b>{format_big(u['stone'])}</b>   💰 طلا: <b>{format_big(u['gold'])}</b>\n"]
        for it in items:
            if it.get("price_gold"):
                lines.append(f"{it['name']} — {format_big(it['price_gold'])}💰 — {esc(it['desc'])}")
            else:
                lines.append(f"{it['name']} — {format_big(it['price'])}🪨 — {esc(it['desc'])}")
        await safe_edit_send(update, "\n".join(lines), entity_race_shop_kb(race, items))
    finally:
        await db.close()


async def erace_buy(update: Update, ctx: ContextTypes.DEFAULT_TYPE, item_key: str):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        eu = await get_entity_user(db, user.id)
        if not eu or not eu.get("race"):
            await _ans(update, q, "اول موجودیت انتخاب کن!", show_alert=True)
            return
        race = eu["race"]
        item = next((i for i in RACE_SHOP[race] if i["key"] == item_key), None)
        if not item:
            await q.answer("آیتم یافت نشد!", show_alert=True)
            return
        # پرداخت فانی (V181): طلا یا سنگ
        if item.get("price_gold"):
            paid = await take_mortal_currency(db, user.id, "gold", item["price_gold"])
            if paid is None:
                await q.answer(f"💰 طلا کافی نیست! ({format_big(item['price_gold'])} لازم است)", show_alert=True)
                return
        else:
            paid = await take_mortal_currency(db, user.id, "stone", item["price"])
            if paid is None:
                await q.answer(f"🪨 سنگ کافی نیست! ({format_big(item['price'])} لازم است)", show_alert=True)
                return
        # اثر
        now = datetime.now(timezone.utc)
        if item["effect"] == "instant_xp":
            await add_entity_xp(db, user.id, item["value"])
            expires = now.isoformat()
        else:
            expires = (now + timedelta(days=item.get("days", 30))).isoformat()
            await db.execute(
                "INSERT INTO entity_race_items (user_id, item_key, race, expires_at, acquired_at) VALUES (?, ?, ?, ?, ?)",
                (user.id, item_key, race, expires, now.isoformat()))
        # V155 (پیشنهاد 2): خون اشرافی زخم گرگی را هم درمان می‌کند (فرمان مالک)
        wound_note = ""
        if item_key == "noble_blood":
            try:
                from handlers.entity_blood import get_wound
                had, _until = await get_wound(db, user.id)
                if had:
                    await db.execute("DELETE FROM entity_wolf_wounds WHERE user_id = ?", (user.id,))
                    wound_note = " — 🩸 زخم گرگی درمان شد!"
            except Exception:
                pass
        await db.commit()
        await q.answer(f"✅ {item['name']} خریداری شد!{wound_note}", show_alert=True)
        await erace_shop(update, ctx)
    finally:
        await db.close()


# ═══════════ تکامل موجودیت (V181: سطح ۴۵ فانی — فرمان مالک) ═══════════

async def evolution_row(db, user_id):
    async with db.execute("SELECT form, evolved_at FROM entity_evolutions WHERE user_id = ?",
                          (user_id,)) as cur:
        return await cur.fetchone()


async def entity_evolution_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        lvl = get_player_level_safe(u, user.id)
        eu = await get_entity_user(db, user.id)
        evo = await evolution_row(db, user.id)
        race = eu.get("race") if eu else None
        if evo:
            form = evo[0]
            cfg = None
            for v in config.ENTITY_EVOLUTIONS.values():
                if v["form"] == form:
                    cfg = v
                    break
            text = (
                f"🧬 <b>تو تکامل یافته‌ای!</b>\n\n"
                f"فرم نهایی: <b>{esc(form)}</b>\n"
                f"📖 {cfg['desc'] if cfg else ''}\n\n"
                f"⚡ پاداش‌های دائمی:\n"
                f"• +{en_num(5)}٪ شانس شکار انفرادی")
            await safe_edit_send(update, text, entity_evolution_kb(race, True, lvl))
            return
        if not race:
            text = ("🧬 <b>تکامل موجودیت</b>\n\n"
                    "هنوز موجودیتی نداری!\n"
                    f"🎭 اول از سطح {en_num(config.ENTITY_LEVEL_REQ)} گرگینه، خون‌آشام یا جادوگر شو.")
            await safe_edit_send(update, text, entity_evolution_kb(race, False, lvl))
            return
        lvl_ok = lvl >= config.ENTITY_EVOLVE_LEVEL
        hunts_ok = (eu["hunts_won"] or 0) >= config.ENTITY_EVOLVE_HUNTS
        gold_ok = u["gold"] >= config.ENTITY_EVOLVE_GOLD
        target = config.ENTITY_EVOLUTIONS[race]
        base = RACE_BALANCE[race]["name"]
        text = (
            "🧬 <b>تکامل موجودیت</b>\n\n"
            f"شکل فعلی تو: {base}\n"
            f"شکل نهایی: <b>{target['form']}</b>\n"
            f"📖 {target['desc']}\n\n"
            "⛓️ <b>شرط‌های تکامل:</b>\n"
            f"{'✅' if lvl_ok else '❌'} سطح فانی {en_num(config.ENTITY_EVOLVE_LEVEL)}+ "
            f"(تو: {en_num(lvl)})\n"
            f"{'✅' if hunts_ok else '❌'} {en_num(config.ENTITY_EVOLVE_HUNTS)} شکار پیروز "
            f"(تو: {en_num(eu['hunts_won'] or 0)})\n"
            f"{'✅' if gold_ok else '❌'} {format_big(config.ENTITY_EVOLVE_GOLD)}💰 "
            f"(تو: {format_big(u['gold'])})\n\n"
            "⚡ پاداش تکامل: فرم نهایی دائمی + 5٪ شانس شکار دائمی")
        await safe_edit_send(update, text, entity_evolution_kb(race, False, lvl))
    finally:
        await db.close()


async def entity_evolve(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        lvl = get_player_level_safe(u, user.id)
        eu = await get_entity_user(db, user.id)
        race = eu.get("race") if eu else None
        if not race:
            await q.answer("اول موجودیت انتخاب کن (سطح ۳۰)!", show_alert=True)
            return
        if await evolution_row(db, user.id):
            await q.answer("تو از قبل تکامل یافته‌ای! 🗿", show_alert=True)
            return
        if lvl < config.ENTITY_EVOLVE_LEVEL:
            await q.answer(f"🔒 سطح فانی {en_num(config.ENTITY_EVOLVE_LEVEL)} لازم است!", show_alert=True)
            return
        if (eu["hunts_won"] or 0) < config.ENTITY_EVOLVE_HUNTS:
            await q.answer(f"🏹 {en_num(config.ENTITY_EVOLVE_HUNTS)} شکار پیروز لازم است!", show_alert=True)
            return
        if u["gold"] < config.ENTITY_EVOLVE_GOLD:
            await q.answer(f"💰 {format_big(config.ENTITY_EVOLVE_GOLD)} طلا لازم است!", show_alert=True)
            return
        target = config.ENTITY_EVOLUTIONS[race]
        if await take_mortal_currency(db, user.id, "gold", config.ENTITY_EVOLVE_GOLD) is None:
            await q.answer("💰 طلا کافی نیست!", show_alert=True)
            return
        await db.execute(
            "INSERT OR REPLACE INTO entity_evolutions (user_id, form, evolved_at) VALUES (?, ?, ?)",
            (user.id, target["form"], datetime.now(timezone.utc).isoformat()))
        await db.commit()
        name = await get_display_name(db, user.id)
        await entity_announce(
            ctx, f"🧬 <b>{name}</b> تکامل یافت! اکنون <b>{esc(target['form'])}</b> است — کائنات لرزید! 🗿", "minor")
        try:
            await ctx.bot.send_message(
                user.id,
                "🧬━━━━━━━━━━━━━━━🧬\n"
                "  <b>تکامل کامل شد!</b>\n"
                "🧬━━━━━━━━━━━━━━━🧬\n\n"
                f"بدنت دگرگون شد. از امروز <b>{esc(target['form'])}</b> هستی.\n"
                f"📖 {target['desc']}\n\n"
                f"🏹 +{en_num(5)}٪ شانس شکار دائمی",
                parse_mode="HTML")
        except Exception:
            pass
        await q.answer("🧬 تکامل انجام شد!", show_alert=True)
        await entity_evolution_menu(update, ctx)
        logger.info(f"ENTITY EVOLVE: user={user.id} form={target['form']}")
    finally:
        await db.close()


async def cmd_entity_evolution_text(update, ctx):
    await entity_evolution_menu(update, ctx)


async def erace_traveler_teaser(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V193 (فرمانِ مالک): تیزرِ «🐫 مسافر» — به زودی... هیجان و جذب، بدونِ تاریخِ دقیق"""
    q = update.callback_query
    try:
        if q:
            await q.answer()
    except Exception:
        pass
    text = (
        "🐫 <b>مسافر</b> — <i>به زودی...</i> 🐫\n\n"
        "در پشتِ تپه‌های شنیِ دور، نقشِ کفِ پایِ هزاران سالی پیدا شده که جایی نمی‌مانند...\n\n"
        "مسافران، قبیلهٔ کوچ‌نشینِ نفرین‌شده‌اند؛ مُهر به مُهر، نفرین به نفرین. "
        "آن‌ها خانه ندارند — چون <b>همهٔ مصر خانهٔ آن‌هاست</b>. "
        "نقشهٔ ۸ شهرِ مصر، کاروان‌های تجاریِ شبانه، «نفرینِ بی‌قراری» و جادوی جاده در انتظار توست...\n\n"
        "🔥 چیزی بینِ موجودیت و افسانه — چیزی که تا حالا در مصر ندیده‌ای.\n"
        " when راهش را باز کند، اولین کسانی که منتظرش مانده‌اند، اولین مُهر را می‌گیرند.\n\n"
        "👀 آماده بمان... <b>به زودی.</b>")
    text = text.replace(" when", "🕓 وقتی")  # محافظِ متن
    await safe_edit_send(update, text, entity_race_menu_kb(None, 30))


# کتابخانهٔ کیبورد پایه
from utils.keyboards import KB, IKB, COLOR_BLUE, COLOR_GREEN  # noqa: E402
