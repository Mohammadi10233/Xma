"""
V95: قابلیت‌های جدید فرعونی
V124-FIX: سطوح این docstring قدیمی و غلط بودن؛ با گیت‌های واقعی کد هماهنگ شد:
- غارتگری (سطح 9)
- دستگاه فرعونی طلا (سطح 7)
- خزانه فرعونی (سطح 7)
- دستگاه گندمی (سطح 4)
- دستگاه سنگی + چوبی (سطح 5/6)
- قرابت (سطح 17)
- برکت رع (سطح 16)
- بازار فرعونی / فروش / خرید (سطح 11)
- معبد ایزیس (سطح 16)
"""
import logging, random
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import get_db, get_user, update_user, ensure_user
from utils.helpers import format_big, touch_user, to_persian_num, esc
from handlers.common import respond
from config import ADMIN_ID
from utils.keyboards import IKB, COLOR_GREEN, COLOR_BLUE, COLOR_RED, COLOR_YELLOW, COLOR_GRAY
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)


# V109: راهنمای دقیق قابلیت‌ها - سطوح 1-20
FEATURE_GUIDES = {
    2: "📜 وصیت‌نامه باز شد! در منوی اصلی بزن!\n🏰 لشکر باز شد! از فروشگاه لشکر بخر!\n🎁 باکس شانسی باز شد! در منوی جایزه بزن!",
    3: "🗺️ دستور گنج باز شد! بنویس «گنج» و صحرا رو بگرد!\n🎯 پیشرفته باز شد! کلی قابلیت جدید منتظرته!\n🎲 بازی‌ها باز شد! تاس، چرخ شانس و...",
    4: "🌾 دستگاه گندمی! بنویس «دستگاه گندمی» و گندم تولید کن!\n🐾 حیوانات باز شد! در پیشرفته بزن و حیوان بخر!",
    5: "🪨 دستگاه سنگی! بنویس «دستگاه سنگی» و سنگ تولید کن!\n🤝 پیمان باز شد! در پیشرفته بزن!\n💊 داروخانه باز شد! در پزشکی بزن!",
    6: "🪵 دستگاه چوبی! بنویس «دستگاه چوبی» و چوب تولید کن!\n🛡️ ایمنی‌ها باز شد! در پزشکی بزن!",
    7: "🦂 عقرب فرعونی! بنویس «عقرب فرعونی» و به بقیه حمله کن!\n💎 دستگاه فرعونی! بنویس «دستگاه فرعونی» و طلا تولید کن!\n💰 دارایی باز شد! منابنت رو ببین!\n🏦 بانک باز شد! سپرده‌گذاری کن!",
    8: "🩺 مدرک پزشکی و مطب من باز شد! برو قسمت پزشکی!\n💱 صرافی باز شد! در پیشرفته بزن!",
    9: "⚔️ غارتگری! بنویس «غارتگری» و با لشکر غارت کن!",
    10: "🎖️ دستاوردهای پزشکی باز شد! در پزشکی بزن!\n💵 قرض باز شد! در پیشرفته بزن!",
    11: "🏪 بازار فرعونی! /market بزن و /sell /buy کن!\n🕵️ دزدی باز شد! در پیشرفته بزن!",
    12: "🐪 تجارت! بنویس «تجارت» و کاروان بفرست!\n🔨 ساخت باز شد! در پیشرفته بزن!",
    13: "🤵 دیپلمات! بنویس «دیپلمات» و مذاکره کن!",
    14: "👑 شورای فرعون! بنویس «شورا» و مشاوره بده!",
    15: "⛵ ناوبر نیل! بنویس «ناوبر» و سفر کن!\n👥 اجتماعی باز شد! ازدواج و طلاق!",
    16: "🏛️ معبد ایزیس! بنویس «معبد» و دعا کن!",
    17: "👶 تولید مثل باز شد!\n💕 قرابت باز شد! بنویس «قرابت» (اگه متأهلی)!",
    18: "⛏️ حفار اهرام! بنویس «حفار» و اهرام رو حفر کن!",
    19: "✨ برکت الهی! بنویس «برکت الهی» و پاداش عظیم بگیر!\n🔺 اهرام مصر! ماجراجویی اهرام باز شد!",
    20: "👑 تبریک! جایزهٔ بزرگ سطح ۲۰ رسید!\n🎁 جایزهٔ سطح ۲۰: ۲۵M طلا + ۳۰M گندم + ۲۰M سنگ + ۲۰M چوب (V179 — فرمان مالک)\n🌱 باغ فرعون از سطح ۱۰ در «دیگر» باز است • 🧬 موجودیت و 🏹 شکار از سطح ۳۰! (V181)",
    30: "🧬🏹 تبریک! موجودیت و شکار باز شد!\nاز «🎯 پیشرفته ← 🧬 موجودیت» خون‌آشام/گرگینه/جادوگر شو (دائمی!) و شکار انفرادی هر ساعت برو — تکامل از سطح ۴۵! (V181)",
    45: "🧬 تبریک! تکامل موجودیت باز شد!\nشرط: ۲۱۰M طلا + ۲۵ شکار پیروز — فرم نهایی ابدی + ۵٪ شانس شکار دائمی! (V181)",
    60: "🌾 تبریک! باغ فرعونت به ۱۵ کرت رسید — بیشترین ظرفیت کاشت!",
    70: "👑👑👑 تبریک فرعون اعظم! به بیشینهٔ سطح ۷۰ رسیدی — اوج امپراطوری فانی! 👑👑👑",
}


async def send_level_up_notification(ctx, user_id, new_level, total_xp):
    """V176: پیام سطح تمیز — «آنچه که در هر لول میدهد» حذف شد (فرمان مالک موج ۲۵)؛
    سطح فقط با XP بالا می‌رود و هدیهٔ هر سطح به زودی طبق مشخصات جدید مالک می‌آید"""
    try:
        from db import FEATURE_LEVEL_REQUIREMENTS, FEATURE_INFO, MAX_PLAYER_LEVEL, xp_needed_for_level
        # قابلیت‌های باز شده در این سطح (گیت‌ها سر جایشان‌اند)
        unlocked = []
        for feat, req_lvl in FEATURE_LEVEL_REQUIREMENTS.items():
            if req_lvl == new_level and feat in FEATURE_INFO:
                info = FEATURE_INFO[feat]
                unlocked.append(f"← {info[0]}: {info[1]}")
        unlocked_text = "\n".join(unlocked) if unlocked else "← قابلیت جدیدی در این سطح باز نشد!"
        # V179: جایزهٔ سطح ۲۰ دنیای فانی (۲۵M طلا + ۳۰M گندم + ۲۰M سنگ + ۲۰M چوب — فرمان مالک) — در پیام تبریک دیده شود
        if new_level == 20:
            unlocked_text += ("\n\n🎁 <b>جایزهٔ سطح ۲۰:</b> ۲۵ میلیون طلا + ۳۰ میلیون گندم + "
                              "۲۰ میلیون سنگ + ۲۰ میلیون چوب — به خزانه‌ات ریخته شد! 👑")
        # XP برای سطح بعدی
        next_level = new_level + 1
        next_xp = xp_needed_for_level(new_level) if new_level < MAX_PLAYER_LEVEL else 0
        next_text = ""
        if next_xp > 0:
            next_text = f"\n📊 XP لازم برای سطح {to_persian_num(next_level)}: <code>{to_persian_num(next_xp)}</code>"
        # V131: احترام به تنظیم «اعلان ارتقا سطح»
        try:
            from utils.helpers import user_setting_on
            if not await user_setting_on(user_id, "notif_levelup"):
                return
        except Exception:
            pass
        await ctx.bot.send_message(
            user_id,
            f"🕊️ <b>تبریک ای فرعون بزرگ!</b> 🕊️\n\n"
            f"⭐ سطحت بالا رفت: سطح {to_persian_num(new_level)}/{to_persian_num(MAX_PLAYER_LEVEL)}\n\n"
            f"| 😍 <b>قابلیت‌های باز شده:</b>\n{unlocked_text}"
            f"{next_text}\n\n"
            "💡 XP بگیر: برد نبرد +۲۰، آزمون +۵۰، غارتگری +۱۰، پزشکی +۵۰... (ببین «چگونه پیشرفت کنیم؟»)",
            parse_mode="HTML")
    except Exception as e:
        logger.error(f"send_level_up_notification error: {e}")


# ==================== غارتگری (سطح 9) ===================='


# ==================== غارتگری (سطح 9) ====================
GHARATGARI_COOLDOWN_HOURS = 4
GHARATGARI_SOLDIERS_NEEDED = 25
GHARATGARI_WOLVES_NEEDED = 50
GHARATGARI_WIN_CHANCE = 0.60
GHARATGARI_GOLD_REWARD = 1500
GHARATGARI_WHEAT_REWARD = 2500


async def cmd_gharatgari(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """غارتگری - سطح 9"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        from db import get_player_level_safe, get_army_units
        plevel = get_player_level_safe(u, user.id)
        if plevel < 9 and user.id != ADMIN_ID:
            await db.close()
            await update.message.reply_text(
                f"🔒 <b>عشق داش!</b>\n\n"
                f"غارتگری در سطح <b>{to_persian_num(9)}</b> باز می‌شه!\n"
                f"📊 سطح فعلی شما: <b>{to_persian_num(plevel)}</b>",
                parse_mode="HTML")
            return
        # بررسی کوچ‌دان
        async with db.execute("SELECT last_raid FROM gharatgari WHERE user_id = ?", (user.id,)) as cur:
            row = await cur.fetchone()
        if row and row["last_raid"]:
            last_raid = datetime.fromisoformat(row["last_raid"])
            elapsed = (datetime.now(timezone.utc) - last_raid).total_seconds()
            cooldown = GHARATGARI_COOLDOWN_HOURS * 3600
            if elapsed < cooldown:
                remaining = int(cooldown - elapsed)
                mins = remaining // 60
                secs = remaining % 60
                await db.close()
                await update.message.reply_text(
                    f"⏳ <b>صبر کن رفیق!</b>\n\n"
                    f"⚔️ لشکرات هنوز خسته‌ست!\n"
                    f"⏰ زمان باقی‌مانده: <b>{to_persian_num(mins)} دقیقه و {to_persian_num(secs)} ثانیه</b>",
                    parse_mode="HTML")
                return
        # بررسی سرباز و گرگ
        units = await get_army_units(db, user.id)
        soldiers = units.get("soldier", 0)
        wolves = units.get("wolf", 0)
        if soldiers < GHARATGARI_SOLDIERS_NEEDED or wolves < GHARATGARI_WOLVES_NEEDED:
            await db.close()
            await update.message.reply_text(
                f"⚔️ <b>لشکر کافی نداری!</b>\n\n"
                f"📊 برای غارتگری نیاز داری:\n"
                f"   🗡️ سرباز: <b>{to_persian_num(GHARATGARI_SOLDIERS_NEEDED)}</b> (شما: {to_persian_num(soldiers)})\n"
                f"   🐺 گرگ: <b>{to_persian_num(GHARATGARI_WOLVES_NEEDED)}</b> (شما: {to_persian_num(wolves)})\n\n"
                f"🛒 از فروشگاه لشکر بخر!",
                parse_mode="HTML")
            return
        # شروع غارتگری
        now = datetime.now(timezone.utc)
        await db.execute(
            "INSERT OR REPLACE INTO gharatgari (user_id, last_raid, total_raids, successful_raids) "
            "VALUES (?, ?, COALESCE((SELECT total_raids FROM gharatgari WHERE user_id=?), 0)+1, "
            "COALESCE((SELECT successful_raids FROM gharatgari WHERE user_id=?), 0))",
            (user.id, now.isoformat(), user.id, user.id)
        )
        await db.commit()
        await db.close()
        await update.message.reply_text(
            f"⚔️ <b>غارتگری شروع شد!</b>\n\n"
            f"🗡️ {to_persian_num(GHARATGARI_SOLDIERS_NEEDED)} سرباز + 🐺 {to_persian_num(GHARATGARI_WOLVES_NEEDED)} گرگ رفته‌ن غارت کنن!\n"
            f"⏰ مدت: <b>4 ساعت</b>\n"
            f"📊 احتمال موفقیت: <b>{to_persian_num(60)}٪</b>\n\n"
            f"💡 بعد از 4 ساعت نتیجه رو بهت میگم!",
            parse_mode="HTML")
        # V96: نتیجه بعد از 4 ساعت با job_queue
        ctx.job_queue.run_once(
            _gharatgari_result_job,
            GHARATGARI_COOLDOWN_HOURS * 3600,
            data={"user_id": user.id},
            name=f"gharatgari_{user.id}_{now.isoformat()}"
        )
    except Exception as e:
        logger.error(f"cmd_gharatgari error: {e}", exc_info=True)


async def _gharatgari_result_job(ctx):
    """V96: نتیجه غارتگری بعد از 4 ساعت"""
    try:
        data = ctx.job.data
        user_id = data["user_id"]
        success = random.random() < GHARATGARI_WIN_CHANCE
        db = await get_db()
        if success:
            u = await get_user(db, user_id)
            if u:
                await update_user(db, user_id,
                    gold=u["gold"] + GHARATGARI_GOLD_REWARD,
                    wheat=u["wheat"] + GHARATGARI_WHEAT_REWARD)
            await db.execute(
                "UPDATE gharatgari SET successful_raids = successful_raids + 1 WHERE user_id = ?",
                (user_id,))
            await db.commit()
            await db.close()
            try:
                await ctx.bot.send_message(user_id,
                    f"🎉 <b>غارت موفق!</b> 🎉\n\n"
                    f"⚔️ لشکرات با غنیمت برگشتن!\n"
                    f"💰 پاداش: <b>{to_persian_num(GHARATGARI_GOLD_REWARD)} طلا</b>\n"
                    f"🌾 پاداش: <b>{to_persian_num(GHARATGARI_WHEAT_REWARD)} گندم</b>\n\n"
                    f"💪 آفرین قهرمان!",
                    parse_mode="HTML")
            except:
                pass
        else:
            await db.commit()
            await db.close()
            try:
                await ctx.bot.send_message(user_id,
                    f"💀 <b>غارت ناموفق!</b> 💀\n\n"
                    f"⚔️ لشکرات دست خورد برگشتن!\n"
                    f"💸 هیچی نگرفتن!\n\n"
                    f"🤭 دفعه بعد موفق میشی!",
                    parse_mode="HTML")
            except:
                pass
    except Exception as e:
        logger.error(f"gharatgari_result_job error: {e}")


# ==================== دستگاه فرعونی طلا (سطح 10) ====================
MACHINE_PRICES = {
    "gold":  50000,   # V113: 50000 gold
    "wheat": 50000,   # V113: 50000 wheat
    "stone": 45000,   # V113: 45000 stone
    "wood":  35000,   # V113: 35000 wood
}
MACHINE_UPGRADE_BASE = 50000  # V113: هزینه پایه ارتقا - خطی: int(50,000 × سطح فعلی) به طلا
                              # V124-FIX: کامنت قدیمی میگفت «2x per level» که اشتباه بود!
MACHINE_MAX_LEVEL = 10        # V115: دستگاه‌ها حداکثر سطح 10
MACHINE_REPAIR_DAYS = 7


async def cmd_gold_machine(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دستگاه فرعونی طلا - سطح 7"""
    await _cmd_machine(update, ctx, "gold", "💎 دستگاه فرعونی", 3, 5)


async def cmd_wheat_machine(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دستگاه گندمی - سطح 4"""
    await _cmd_machine(update, ctx, "wheat", "🌾 دستگاه گندمی", 50, 50)


async def cmd_stone_machine(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دستگاه سنگی - سطح 5"""
    await _cmd_machine(update, ctx, "stone", "🪨 دستگاه سنگی", 5, 7)


async def cmd_wood_machine(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دستگاه چوبی - سطح 6"""
    await _cmd_machine(update, ctx, "wood", "🪵 دستگاه چوبی", 6, 8)


async def _cmd_machine(update, ctx, machine_type, display_name, base_production, upgrade_bonus):
    """هندلر مشترک دستگاه‌ها"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        from db import get_player_level_safe
        plevel = get_player_level_safe(u, user.id)
        # V113: سطوح مورد نیاز دستگاه‌ها طبق درخواست کاربر
        level_req = {"gold": 7, "wheat": 4, "stone": 5, "wood": 6}
        req = level_req.get(machine_type, 10)
        if plevel < req and user.id != ADMIN_ID:
            await db.close()
            await update.message.reply_text(
                f"🔒 <b>عشق داش!</b>\n\n"
                f"{display_name} در سطح <b>{to_persian_num(req)}</b> باز می‌شه!\n"
                f"📊 سطح فعلی شما: <b>{to_persian_num(plevel)}</b>",
                parse_mode="HTML")
            return
        # دریافت دستگاه
        async with db.execute(
            "SELECT * FROM machines WHERE user_id = ? AND machine_type = ?",
            (user.id, machine_type)
        ) as cur:
            machine = await cur.fetchone()
        if not machine:
            # دستگاه ندارد - خرید - V113: با منبع مناسب هر دستگاه
            price = MACHINE_PRICES.get(machine_type, 50000)
            # V113: تعیین منبع پرداخت
            payment_fields = {"gold": "gold", "wheat": "wheat", "stone": "stone", "wood": "wood"}
            pay_field = payment_fields.get(machine_type, "gold")
            resource_names = {"gold": "طلا", "wheat": "گندم", "stone": "سنگ", "wood": "چوب"}
            resource_emojis = {"gold": "🪙", "wheat": "🌾", "stone": "🪨", "wood": "🪵"}
            if u[pay_field] < price:
                await db.close()
                await update.message.reply_text(
                    f"💸 <b>{resource_names.get(pay_field, 'منبع')} کافی نداری!</b>\n\n"
                    f"{resource_emojis.get(pay_field, '🪙')} قیمت {display_name}: <b>{to_persian_num(price)} {resource_names.get(pay_field, 'طلا')}</b>\n"
                    f"💵 موجودی شما: <b>{to_persian_num(u[pay_field])} {resource_names.get(pay_field, 'طلا')}</b>",
                    parse_mode="HTML")
                return
            await update_user(db, user.id, **{pay_field: u[pay_field] - price})
            now = datetime.now(timezone.utc)
            repair_due = now + timedelta(days=MACHINE_REPAIR_DAYS)
            await db.execute(
                "INSERT INTO machines (user_id, machine_type, level, purchased_at, last_repair, next_repair_needed) "
                "VALUES (?, ?, 1, ?, ?, ?)",
                (user.id, machine_type, now.isoformat(), now.isoformat(), repair_due.isoformat())
            )
            await db.commit()
            await db.close()
            await update.message.reply_text(
                f"🎉 <b>خرید موفق!</b> 🎉\n\n"
                f"{display_name} خریدیدی!\n"
                f"📊 سطح: 1\n"
                f"⚡ تولید: <b>{to_persian_num(base_production)} در دقیقه</b>\n"
                f"🔧 تعمیر بعدی: <b>7 روز دیگه</b>\n\n"
                f"💡 هر هفته یادت باشه تعمیرش کنی!",
                parse_mode="HTML")
            return
        # دستگاه دارد - نمایش وضعیت + ارتقا + تعمیر
        cols = [d[0] for d in cur.description]
        m = dict(zip(cols, machine))
        level = m["level"]
        production = base_production + (level - 1) * upgrade_bonus
        # چک تعمیر
        needs_repair = False
        repair_text = ""
        try:
            next_repair = datetime.fromisoformat(m["next_repair_needed"])
            now = datetime.now(timezone.utc)
            if now >= next_repair:
                needs_repair = True
                repair_text = "⚠️ <b>دستگاه نیاز به تعمیر داره! تولید متوقف شده!</b>\n"
            else:
                days_left = (next_repair - now).days
                hours_left = ((next_repair - now).seconds) // 3600
                repair_text = f"🔧 تعمیر بعدی: <b>{to_persian_num(days_left)} روز و {to_persian_num(hours_left)} ساعت</b>\n"
        except:
            repair_text = "🔧 تعمیر بعدی: نامشخص\n"
        upgrade_cost = MACHINE_UPGRADE_BASE * level
        # کیبورد
        kb_rows = []
        if level < MACHINE_MAX_LEVEL:
            kb_rows.append([IKB(f"⬆️ ارتقا ({to_persian_num(upgrade_cost)}🪙)", f"machine_upgrade_{machine_type}", COLOR_GREEN)])
        else:
            kb_rows.append([IKB("✅ حداکثر سطح", "noop", COLOR_GRAY)])
        if needs_repair:
            # V113: تعمیر با منبع مناسب هر دستگاه
            repair_costs = {"gold": ("🪙", "gold", 300), "wheat": ("🌾", "wheat", 300),
                            "stone": ("🪨", "stone", 300), "wood": ("🪵", "wood", 300)}
            rc_emoji, rc_field, rc_amount = repair_costs.get(machine_type, ("🪙", "gold", 300))
            kb_rows.append([IKB(f"🔧 تعمیر ({to_persian_num(rc_amount)}{rc_emoji})", f"machine_repair_{machine_type}", COLOR_YELLOW)])
        kb_rows.append([IKB("🔙", "main_menu", COLOR_BLUE)])
        kb = KB(kb_rows)
        await db.close()
        await respond(update, ctx,
            f"{display_name}\n\n"
            f"📊 سطح: <b>{to_persian_num(level)}</b>/{to_persian_num(MACHINE_MAX_LEVEL)}\n"
            f"⚡ تولید: <b>{to_persian_num(production)} در دقیقه</b>\n"
            f"{repair_text}",
            kb, is_important=True)
    except Exception as e:
        logger.error(f"cmd_machine error: {e}", exc_info=True)


async def machine_upgrade_callback(update, ctx, machine_type):
    """ارتقای دستگاه"""
    try:
        q = update.callback_query
        user = update.effective_user
        await q.answer()
        db = await get_db()
        u = await get_user(db, user.id)
        async with db.execute(
            "SELECT * FROM machines WHERE user_id = ? AND machine_type = ?",
            (user.id, machine_type)
        ) as cur:
            machine = await cur.fetchone()
        if not machine:
            await db.close()
            await q.answer("دستگاه یافت نشد!", show_alert=True)
            return
        cols = [d[0] for d in cur.description]
        m = dict(zip(cols, machine))
        level = m["level"]
        if level >= MACHINE_MAX_LEVEL:
            await db.close()
            await q.answer("حداکثر سطح!", show_alert=True)
            return
        upgrade_cost = MACHINE_UPGRADE_BASE * level
        if u["gold"] < upgrade_cost:
            await db.close()
            await q.answer(f"طلا کافی نیست! نیاز: {upgrade_cost}", show_alert=True)
            return
        await update_user(db, user.id, gold=u["gold"] - upgrade_cost)
        await db.execute(
            "UPDATE machines SET level = level + 1 WHERE user_id = ? AND machine_type = ?",
            (user.id, machine_type))
        await db.commit()
        await db.close()
        await q.answer(f"⬆️ ارتقا به سطح {level+1}!", show_alert=False)
        # V115: ویرایش پیام درجا
        from utils.keyboards import IKB, COLOR_GREEN, COLOR_YELLOW, COLOR_GRAY, COLOR_BLUE
        from utils.helpers import to_persian_num
        new_level = level + 1
        # گرفتن base و bonus از MACHINE_CONFIG
        machine_cfg = MACHINE_CONFIG.get(machine_type, {"base": 1, "bonus": 1})
        new_production = machine_cfg["base"] + (new_level - 1) * machine_cfg["bonus"]
        machine_names = {"gold": "💎 دستگاه فرعونی", "wheat": "🌾 دستگاه گندمی",
                         "stone": "🪨 دستگاه سنگی", "wood": "🪵 دستگاه چوبی"}
        display_name = machine_names.get(machine_type, "دستگاه")
        text = (
            f"✅ <b>ارتقا موفق!</b>\n\n"
            f"{display_name}\n\n"
            f"📊 سطح: <b>{to_persian_num(new_level)}</b>/{to_persian_num(MACHINE_MAX_LEVEL)}\n"
            f"⚡ تولید: <b>{to_persian_num(new_production)} در دقیقه</b>\n\n"
            f"🎉 دستگاه ارتقا پیدا کرد!"
        )
        kb_rows = []
        if new_level < MACHINE_MAX_LEVEL:
            next_cost = MACHINE_UPGRADE_BASE * new_level
            kb_rows.append([IKB(f"⬆️ ارتقا ({to_persian_num(next_cost)}🪙)", f"machine_upgrade_{machine_type}", COLOR_GREEN)])
        else:
            kb_rows.append([IKB("✅ حداکثر سطح", "noop", COLOR_GRAY)])
        kb_rows.append([IKB("🔙", "main_menu", COLOR_BLUE)])
        kb = KB(kb_rows)
        try:
            await q.edit_message_text(text, reply_markup=kb, parse_mode="HTML")
        except:
            pass
    except Exception as e:
        logger.error(f"machine_upgrade error: {e}")


async def machine_repair_callback(update, ctx, machine_type):
    """تعمیر دستگاه - V113: با منبع مناسب هر دستگاه"""
    try:
        q = update.callback_query
        user = update.effective_user
        await q.answer()
        db = await get_db()
        u = await get_user(db, user.id)
        # V113: تعمیر با منبع مناسب
        repair_costs = {"gold": ("gold", 300), "wheat": ("wheat", 300),
                        "stone": ("stone", 300), "wood": ("wood", 300)}
        rc_field, rc_amount = repair_costs.get(machine_type, ("gold", 300))
        if u[rc_field] < rc_amount:
            await db.close()
            resource_names = {"gold": "طلا", "wheat": "گندم", "stone": "سنگ", "wood": "چوب"}
            await q.answer(f"{resource_names.get(rc_field, 'منبع')} کافی نیست! نیاز: {rc_amount}", show_alert=True)
            return
        await update_user(db, user.id, **{rc_field: u[rc_field] - rc_amount})
        now = datetime.now(timezone.utc)
        repair_due = now + timedelta(days=MACHINE_REPAIR_DAYS)
        await db.execute(
            "UPDATE machines SET last_repair = ?, next_repair_needed = ? WHERE user_id = ? AND machine_type = ?",
            (now.isoformat(), repair_due.isoformat(), user.id, machine_type))
        await db.commit()
        await db.close()
        await q.answer("🔧 تعمیر شد! 7 روز دیگه دوباره تعمیر کن!", show_alert=False)
        # V115: ویرایش پیام درجا
        from utils.keyboards import IKB, COLOR_GREEN, COLOR_BLUE, COLOR_GRAY
        from utils.helpers import to_persian_num
        machine_names = {"gold": "💎 دستگاه فرعونی", "wheat": "🌾 دستگاه گندمی",
                         "stone": "🪨 دستگاه سنگی", "wood": "🪵 دستگاه چوبی"}
        display_name = machine_names.get(machine_type, "دستگاه")
        text = (
            f"✅ <b>تعمیر موفق!</b>\n\n"
            f"{display_name}\n\n"
            f"🔧 دستگاه تعمیر شد!\n"
            f"⏰ تعمیر بعدی: <b>7 روز دیگه</b>\n\n"
            f"💡 دستگاه در حال تولید هست!"
        )
        kb_rows = []
        kb_rows.append([IKB("🔙", "main_menu", COLOR_BLUE)])
        kb = KB(kb_rows)
        try:
            await q.edit_message_text(text, reply_markup=kb, parse_mode="HTML")
        except:
            pass
    except Exception as e:
        logger.error(f"machine_repair error: {e}")


# ==================== تیک تولید دستگاه‌ها ====================
MACHINE_CONFIG = {
    "gold": {"base": 3, "bonus": 5, "field": "gold"},
    "wheat": {"base": 50, "bonus": 50, "field": "wheat"},
    "stone": {"base": 5, "bonus": 7, "field": "stone"},
    "wood": {"base": 6, "bonus": 8, "field": "wood"},
}


async def machine_production_tick(ctx):
    """تیک تولید دستگاه‌ها - هر 60 ثانیه"""
    try:
        db = await get_db()
        now = datetime.now(timezone.utc)
        # دریافت همه دستگاه‌های فعال
        async with db.execute("SELECT * FROM machines", ()) as cur:
            machines = await cur.fetchall()
        for m in machines:
            try:
                cols = [d[0] for d in cur.description]
                machine = dict(zip(cols, m))
                # چک تعمیر
                next_repair = datetime.fromisoformat(machine["next_repair_needed"])
                if now >= next_repair:
                    continue  # دستگاه متوقف شده
                # محاسبه تولید
                config = MACHINE_CONFIG.get(machine["machine_type"])
                if not config:
                    continue
                level = machine["level"]
                production = config["base"] + (level - 1) * config["bonus"]
                field = config["field"]
                # افزودن به منابع کاربر
                u = await get_user(db, machine["user_id"])
                if u:
                    current = u.get(field, 0)
                    await update_user(db, machine["user_id"], **{field: current + production})
            except Exception as e:
                logger.error(f"machine tick error: {e}")
        await db.commit()
        await db.close()
    except Exception as e:
        logger.error(f"machine_production_tick error: {e}")


# ==================== خزانه فرعونی (سطح 7) ====================

async def cmd_treasury(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """خزانه فرعونی - سطح 7
    V97: دستور انگلیسی با مقدار دلخواه
    /treasury - نمایش
    /treasury deposit gold 5000
    /treasury withdraw gold 3000"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        from db import get_player_level_safe
        plevel = get_player_level_safe(u, user.id)
        if plevel < 7 and user.id != ADMIN_ID:
            await db.close()
            await update.message.reply_text(
                f"🔒 خزانه فرعونی در سطح <b>{to_persian_num(7)}</b> باز می‌شه!",
                parse_mode="HTML")
            return
        await db.close()
        # V97: بررسی آرگومان‌ها
        if not ctx.args:
            await _show_treasury(update, ctx, user.id)
            return
        action = ctx.args[0].lower()
        if action not in ("deposit", "withdraw", "d", "w", "واریز", "برداشت"):
            await update.message.reply_text(
                "📋 <b>روش استفاده:</b>\n\n"
                "<code>/treasury</code> - نمایش خزانه\n"
                "<code>/treasury deposit gold 5000</code> - واریز 5000 طلا\n"
                "<code>/treasury withdraw wheat 3000</code> - برداشت 3000 گندم\n\n"
                "نوع‌ها: <code>gold</code>, <code>wheat</code>, <code>stone</code>, <code>wood</code>",
                parse_mode="HTML")
            return
        if len(ctx.args) < 3:
            await update.message.reply_text(
                "❌ دستور ناقص!\n\nمثال: <code>/treasury deposit gold 5000</code>",
                parse_mode="HTML")
            return
        resource = ctx.args[1].lower()
        if resource not in ("gold", "wheat", "stone", "wood"):
            await update.message.reply_text("❌ نوع باید gold, wheat, stone یا wood باشد!", parse_mode="HTML")
            return
        # تبدیل اعداد فارسی
        persian_to_english = str.maketrans("0123456789", "0123456789")
        amount_str = ctx.args[2].translate(persian_to_english)
        try:
            amount = int(amount_str)
        except:
            await update.message.reply_text("❌ مقدار باید عدد باشد!", parse_mode="HTML")
            return
        if amount <= 0:
            await update.message.reply_text("❌ مقدار باید بیشتر از صفر باشد!", parse_mode="HTML")
            return
        is_deposit = action in ("deposit", "d", "واریز")
        db = await get_db()
        u = await get_user(db, user.id)
        if not u:
            await db.close()
            return
        # دریافت خزانه
        async with db.execute("SELECT * FROM treasury WHERE user_id = ?", (user.id,)) as cur:
            t = await cur.fetchone()
        if t:
            cols = [d[0] for d in cur.description]
            treasury = dict(zip(cols, t))
        else:
            treasury = {"gold": 0, "wheat": 0, "stone": 0, "wood": 0}
            await db.execute("INSERT OR IGNORE INTO treasury (user_id, gold, wheat, stone, wood) VALUES (?, 0, 0, 0, 0)", (user.id,))
            await db.commit()
        item_names = {"gold": "🪙 طلا", "wheat": "🌾 گندم", "stone": "🪨 سنگ", "wood": "🪵 چوب"}
        if is_deposit:
            user_amount = u.get(resource, 0)
            if user_amount < amount:
                await db.close()
                await update.message.reply_text(f"💸 {item_names[resource]} کافی نداری! موجودی: {to_persian_num(user_amount)}", parse_mode="HTML")
                return
            await update_user(db, user.id, **{resource: user_amount - amount})
            new_treasury = treasury[resource] + amount
            await db.execute(f"UPDATE treasury SET {resource} = ? WHERE user_id = ?", (new_treasury, user.id))
            await db.commit()
            await db.close()
            await update.message.reply_text(
                f"✅ <b>واریز شد!</b>\n\n"
                f"{item_names[resource]} x{to_persian_num(amount)} به خزانه واریز شد!\n"
                f"🏛️ موجودی خزانه: {to_persian_num(new_treasury)}",
                parse_mode="HTML")
        else:
            if treasury[resource] < amount:
                await db.close()
                await update.message.reply_text(f"💸 خزانه کافی نداره! موجود: {to_persian_num(treasury[resource])}", parse_mode="HTML")
                return
            user_amount = u.get(resource, 0)
            await update_user(db, user.id, **{resource: user_amount + amount})
            new_treasury = treasury[resource] - amount
            await db.execute(f"UPDATE treasury SET {resource} = ? WHERE user_id = ?", (new_treasury, user.id))
            await db.commit()
            await db.close()
            await update.message.reply_text(
                f"✅ <b>برداشت شد!</b>\n\n"
                f"{item_names[resource]} x{to_persian_num(amount)} از خزانه برداشت شد!\n"
                f"🏛️ موجودی خزانه: {to_persian_num(new_treasury)}",
                parse_mode="HTML")
    except Exception as e:
        logger.error(f"cmd_treasury error: {e}")


async def _show_treasury(update, ctx, user_id):
    """نمایش خزانه"""
    db = await get_db()
    async with db.execute("SELECT * FROM treasury WHERE user_id = ?", (user_id,)) as cur:
        t = await cur.fetchone()
    if t:
        cols = [d[0] for d in cur.description]
        t = dict(zip(cols, t))
    else:
        t = {"gold": 0, "wheat": 0, "stone": 0, "wood": 0}
    await db.close()
    kb = KB([
        [IKB("🪙 طلا +", "treasury_add_gold", COLOR_GREEN),
         IKB("🪙 طلا -", "treasury_take_gold", COLOR_RED)],
        [IKB("🌾 گندم +", "treasury_add_wheat", COLOR_GREEN),
         IKB("🌾 گندم -", "treasury_take_wheat", COLOR_RED)],
        [IKB("🪨 سنگ +", "treasury_add_stone", COLOR_GREEN),
         IKB("🪨 سنگ -", "treasury_take_stone", COLOR_RED)],
        [IKB("🪵 چوب +", "treasury_add_wood", COLOR_GREEN),
         IKB("🪵 چوب -", "treasury_take_wood", COLOR_RED)],
        [IKB("🔙", "main_menu", COLOR_BLUE)],
    ])
    await respond(update, ctx,
        f"🏛️ <b>خزانه فرعونی</b> 🏛️\n\n"
        f"🪙 طلا: <code>{format_big(t['gold'])}</code>\n"
        f"🌾 گندم: <code>{format_big(t['wheat'])}</code>\n"
        f"🪨 سنگ: <code>{format_big(t['stone'])}</code>\n"
        f"🪵 چوب: <code>{format_big(t['wood'])}</code>\n\n"
        f"💡 برای ذخیره یا برداشت، دکمه مربوطه رو بزن:\n"
        f"➕ = از کیف به خزانه\n"
        f"➖ = از خزانه به کیف",
        kb, is_important=True)


async def treasury_callback(update, ctx, data):
    """V96: واریز/برداشت خزانه"""
    try:
        q = update.callback_query
        user = update.effective_user
        await q.answer()
        # پارس کردن دستور
        parts = data.split("_")  # treasury_add_gold یا treasury_take_gold
        action = parts[1]  # add یا take
        resource = parts[2]  # gold, wheat, stone, wood
        db = await get_db()
        u = await get_user(db, user.id)
        if not u:
            await db.close()
            return
        # دریافت خزانه
        async with db.execute("SELECT * FROM treasury WHERE user_id = ?", (user.id,)) as cur:
            t = await cur.fetchone()
        if t:
            cols = [d[0] for d in cur.description]
            treasury = dict(zip(cols, t))
        else:
            treasury = {"gold": 0, "wheat": 0, "stone": 0, "wood": 0}
            await db.execute(
                "INSERT OR IGNORE INTO treasury (user_id, gold, wheat, stone, wood) VALUES (?, 0, 0, 0, 0)",
                (user.id,))
            await db.commit()
        AMOUNT = 1000  # مبلغ ثابت برای هر بار
        if action == "add":
            # از کیف به خزانه
            user_amount = u.get(resource, 0)
            if user_amount < AMOUNT:
                await db.close()
                await q.answer(f"💸 {resource} کافی نداری! نیاز: {to_persian_num(AMOUNT)}", show_alert=True)
                return
            await update_user(db, user.id, **{resource: user_amount - AMOUNT})
            new_treasury = treasury[resource] + AMOUNT
            await db.execute(
                f"UPDATE treasury SET {resource} = ? WHERE user_id = ?",
                (new_treasury, user.id))
            await db.commit()
            await db.close()
            await q.answer(f"✅ {to_persian_num(AMOUNT)} {resource} به خزانه واریز شد!", show_alert=False)
        elif action == "take":
            # از خزانه به کیف
            if treasury[resource] < AMOUNT:
                await db.close()
                await q.answer(f"💸 خزانه {resource} کافی نداره! موجود: {to_persian_num(treasury[resource])}", show_alert=True)
                return
            user_amount = u.get(resource, 0)
            await update_user(db, user.id, **{resource: user_amount + AMOUNT})
            new_treasury = treasury[resource] - AMOUNT
            await db.execute(
                f"UPDATE treasury SET {resource} = ? WHERE user_id = ?",
                (new_treasury, user.id))
            await db.commit()
            await db.close()
            await q.answer(f"✅ {to_persian_num(AMOUNT)} {resource} از خزانه برداشت شد!", show_alert=False)
        # آپدیت نمایش
        await _show_treasury(update, ctx, user.id)
    except Exception as e:
        logger.error(f"treasury_callback error: {e}")


# ==================== قرابت (سطح 16) ====================

async def cmd_conjugal(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """قرابت با همسر - سطح 16"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        from db import get_player_level_safe
        plevel = get_player_level_safe(u, user.id)
        if plevel < 17 and user.id != ADMIN_ID:
            await db.close()
            await update.message.reply_text(
                f"🔒 قرابت در سطح <b>{to_persian_num(17)}</b> باز می‌شه!",
                parse_mode="HTML")
            return
        if not u.get("is_married"):
            await db.close()
            await update.message.reply_text(
                "💔 <b>شما ازدواج نکرده‌اید!</b>\n\n💕 برای قرابت باید اول ازدواج کنید!",
                parse_mode="HTML")
            return
        # بررسی کوچ‌دان (24 ساعت)
        async with db.execute("SELECT last_visit FROM conjugal_visits WHERE user_id = ?", (user.id,)) as cur:
            row = await cur.fetchone()
        if row and row["last_visit"]:
            last = datetime.fromisoformat(row["last_visit"])
            if (datetime.now(timezone.utc) - last).total_seconds() < 86400:
                remaining = int(86400 - (datetime.now(timezone.utc) - last).total_seconds())
                hrs = remaining // 3600
                mins = (remaining % 3600) // 60
                await db.close()
                await update.message.reply_text(
                    f"⏳ <b>صبر کن!</b>\n\n"
                    f"💕 قرابت هر 24 ساعت یک بار!\n"
                    f"⏰ زمان باقی‌مانده: <b>{to_persian_num(hrs)} ساعت و {to_persian_num(mins)} دقیقه</b>",
                    parse_mode="HTML")
                return
        # پاداش قرابت
        reward_gold = random.randint(500, 2000)
        reward_xp = 40  # V109: 30 -> 40
        u2 = await get_user(db, user.id)
        await update_user(db, user.id, gold=u2["gold"] + reward_gold)
        now = datetime.now(timezone.utc)
        await db.execute(
            "INSERT OR REPLACE INTO conjugal_visits (user_id, last_visit, total_visits) "
            "VALUES (?, ?, COALESCE((SELECT total_visits FROM conjugal_visits WHERE user_id=?), 0)+1)",
            (user.id, now.isoformat(), user.id))
        await db.commit()
        await db.close()
        # XP
        try:
            db2 = await get_db()
            from db import add_player_xp
            await add_player_xp(db2, user.id, reward_xp)
            await db2.close()
        except:
            pass
        await update.message.reply_text(
            f"💕 <b>قرابت با همسر!</b> 💕\n\n"
            f"🌹 زمانی عاشقانه با همسرت گذروندی!\n"
            f"💰 پاداش: <b>{to_persian_num(reward_gold)} طلا</b>\n"
            f"⭐ پاداش: <b>{to_persian_num(reward_xp)} XP</b>\n\n"
            f"💓 عشق فرعونی جاودانه است!",
            parse_mode="HTML")
    except Exception as e:
        logger.error(f"cmd_conjugal error: {e}")


# ==================== برکت رع (سطح 17) ====================

async def cmd_blessing(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """برکت رع - سطح 16 (V119)"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        from db import get_player_level_safe
        plevel = get_player_level_safe(u, user.id)
        if plevel < 16 and user.id != ADMIN_ID:
            await db.close()
            await update.message.reply_text(
                f"🔒 برکت رع در سطح <b>{to_persian_num(16)}</b> باز می‌شه!",
                parse_mode="HTML")
            return
        # بررسی کوچ‌دان (12 ساعت)
        async with db.execute("SELECT last_blessing FROM blessings WHERE user_id = ?", (user.id,)) as cur:
            row = await cur.fetchone()
        if row and row["last_blessing"]:
            last = datetime.fromisoformat(row["last_blessing"])
            if (datetime.now(timezone.utc) - last).total_seconds() < 43200:
                remaining = int(43200 - (datetime.now(timezone.utc) - last).total_seconds())
                hrs = remaining // 3600
                mins = (remaining % 3600) // 60
                await db.close()
                await update.message.reply_text(
                    f"⏳ <b>صبر کن!</b>\n\n"
                    f"🌟 برکت رع هر 12 ساعت یک بار!\n"
                    f"⏰ زمان باقی‌مانده: <b>{to_persian_num(hrs)} ساعت و {to_persian_num(mins)} دقیقه</b>",
                    parse_mode="HTML")
                return
        # پاداش برکت
        reward_gold = random.randint(1000, 5000)
        reward_wheat = random.randint(500, 2000)
        u2 = await get_user(db, user.id)
        await update_user(db, user.id, gold=u2["gold"] + reward_gold, wheat=u2["wheat"] + reward_wheat)
        now = datetime.now(timezone.utc)
        await db.execute(
            "INSERT OR REPLACE INTO blessings (user_id, last_blessing, total_blessings) "
            "VALUES (?, ?, COALESCE((SELECT total_blessings FROM blessings WHERE user_id=?), 0)+1)",
            (user.id, now.isoformat(), user.id))
        await db.commit()
        await db.close()
        await update.message.reply_text(
            f"🌟 <b>برکت رع!</b> 🌟\n\n"
            f"☀ خورشید بر تو تابید و برکت داد!\n"
            f"💰 پاداش: <b>{to_persian_num(reward_gold)} طلا</b>\n"
            f"🌾 پاداش: <b>{to_persian_num(reward_wheat)} گندم</b>\n\n"
            f"🌅 رع با توست!",
            parse_mode="HTML")
    except Exception as e:
        logger.error(f"cmd_blessing error: {e}")


# ==================== بازار فرعونی (سطح 3) ====================

async def cmd_market(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """بازار فرعونی - سطح 3"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        from db import get_player_level_safe
        plevel = get_player_level_safe(u, user.id)
        if plevel < 3 and user.id != ADMIN_ID:
            await db.close()
            await update.message.reply_text(
                f"🔒 بازار فرعونی در سطح <b>{to_persian_num(3)}</b> باز می‌شه!",
                parse_mode="HTML")
            return
        # نمایش آیتم‌های موجود در بازار
        async with db.execute(
            "SELECT m.*, u.first_name FROM market_listings m JOIN users u ON m.seller_id = u.user_id "
            "WHERE m.status = 'active' ORDER BY m.listed_at DESC LIMIT 10"
        ) as cur:
            listings = await cur.fetchall()
        await db.close()
        lines = ["🏪 <b>بازار فرعونی</b> 🏪\n"]
        if listings:
            lines.append("📋 <b>آیتم‌های موجود:</b>\n")
            for l in listings:
                cols = [d[0] for d in cur.description]
                item = dict(zip(cols, l))
                lines.append(f"• #{to_persian_num(item['id'])} {esc(item['item_name'])} x{to_persian_num(item['quantity'])} - <b>{to_persian_num(item['price'])}🪙</b> (فروشنده: {esc(item['first_name'])})")
        else:
            lines.append("📭 هیچ آیتمی در بازار نیست!\n")
        lines.append(f"\n💡 <b>دستورات:</b>\n")
        lines.append(f"• <code>/sell wheat 1000 5000</code> - فروش 1000 گندم به قیمت 5000")
        lines.append(f"• <code>/sell sword_iron 1 100</code> - فروش 1 شمشیر آهنی")
        lines.append(f"• <code>/buy 1</code> - خرید آیتم شماره 1\n")
        lines.append(f"📋 <b>انواع قابل فروش:</b> wheat, stone, wood, sword_iron, sword_gold, bow, chariot, war_elephant, sword_legendary, shield_straw, shield_bronze, shield_silver, shield_gold_ra, shield_diamond, army_soldier, army_priest, army_elephant, army_wolf, food_meat, food_rosary, food_chick\n")
        lines.append(f"⚠️ طلا قابل فروش نیست - ارز اصلی است!")
        await update.message.reply_text("\n".join(lines), parse_mode="HTML")
    except Exception as e:
        logger.error(f"cmd_market error: {e}")


async def cmd_sell(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """فروش در بازار - V121: همه آیتم‌ها (جز طلا)"""
    try:
        user = update.effective_user
        # V121: انواع قابل فروش - همه به جز طلا
        SELLABLE_TYPES = {
            "wheat": "🌾 گندم", "stone": "🪨 سنگ", "wood": "🪵 چوب",
            "sword_iron": "⚔️ شمشیر آهنی", "sword_gold": "⚔️ شمشیر طلایی",
            "bow": "🏹 تیروکمان", "chariot": "🛞 ارابه",
            "war_elephant": "🐘 فیل جنگی", "sword_legendary": "⚔️ شمشیر افسانه‌ای",
            "shield_straw": "🛡️ سپر کاهی", "shield_bronze": "🛡️ سپر برنزی",
            "shield_silver": "🛡️ سپر نقره‌ای", "shield_gold_ra": "🛡️ سپر طلایی رع",
            "shield_diamond": "💎 سپر الماسی",
            "army_soldier": "⚔️ سرباز", "army_priest": "📿 کاهن",
            "army_elephant": "🐘 فیل", "army_wolf": "🐺 گرگ",
            "food_meat": "🍖 گوشت", "food_rosary": "📿 تسبیح", "food_chick": "🐣 جوجه",
        }
        if not ctx.args or len(ctx.args) < 3:
            types_text = ", ".join(f"<code>{k}</code>" for k in SELLABLE_TYPES.keys())
            await update.message.reply_text(
                "📋 <b>روش استفاده:</b>\n\n"
                "<code>/sell [نوع] [تعداد] [قیمت]</code>\n\n"
                f"نوع‌های مجاز:\n{types_text}\n\n"
                "⚠️ طلا قابل فروش نیست - ارز اصلی است!\n"
                "مثال: <code>/sell wheat 1000 5000</code>",
                parse_mode="HTML")
            return
        item_type = ctx.args[0].lower()
        quantity = int(ctx.args[1])
        price = int(ctx.args[2])
        if item_type not in SELLABLE_TYPES:
            await update.message.reply_text(
                f"❌ نوع نامعتبر! طلا قابل فروش نیست.\n"
                f"انواع مجاز: {', '.join(SELLABLE_TYPES.keys())}",
                parse_mode="HTML")
            return
        if quantity <= 0 or price <= 0:
            await update.message.reply_text("❌ تعداد و قیمت باید بیشتر از صفر باشد!", parse_mode="HTML")
            return
        db = await get_db()
        u = await get_user(db, user.id)
        # بررسی موجودی - برای منابع (wheat, stone, wood) از فیلد مستقیم، برای بقیه از inventory
        if item_type in ("wheat", "stone", "wood"):
            if u.get(item_type, 0) < quantity:
                await db.close()
                await update.message.reply_text(f"💸 {SELLABLE_TYPES[item_type]} کافی نداری!", parse_mode="HTML")
                return
            await update_user(db, user.id, **{item_type: u[item_type] - quantity})
        else:
            # بررسی از inventory
            async with db.execute(
                "SELECT quantity FROM inventory WHERE user_id = ? AND item_type = ? AND item_name = ?",
                (user.id, item_type, SELLABLE_TYPES[item_type])
            ) as cur:
                inv = await cur.fetchone()
            if not inv or inv["quantity"] < quantity:
                await db.close()
                await update.message.reply_text(f"💸 {SELLABLE_TYPES[item_type]} کافی نداری!", parse_mode="HTML")
                return
            # کسر از inventory
            new_qty = inv["quantity"] - quantity
            if new_qty <= 0:
                await db.execute("DELETE FROM inventory WHERE user_id = ? AND item_type = ? AND item_name = ?",
                                 (user.id, item_type, SELLABLE_TYPES[item_type]))
            else:
                await db.execute("UPDATE inventory SET quantity = ? WHERE user_id = ? AND item_type = ? AND item_name = ?",
                                 (new_qty, user.id, item_type, SELLABLE_TYPES[item_type]))
        # ثبت در بازار
        await db.execute(
            "INSERT INTO market_listings (seller_id, item_type, item_name, quantity, price, listed_at, status) "
            "VALUES (?, ?, ?, ?, ?, ?, 'active')",
            (user.id, item_type, SELLABLE_TYPES[item_type], quantity, price, datetime.now(timezone.utc).isoformat())
        )
        await db.commit()
        await db.close()
        await update.message.reply_text(
            f"✅ <b>فروش ثبت شد!</b>\n\n"
            f"📦 {SELLABLE_TYPES[item_type]} x{to_persian_num(quantity)}\n"
            f"💰 قیمت: <b>{to_persian_num(price)} طلا</b>\n\n"
            f"💡 وقتی کسی بخره، طلا بهت داده می‌شه!",
            parse_mode="HTML")
    except Exception as e:
        logger.error(f"cmd_sell error: {e}")


async def cmd_buy(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """خرید از بازار"""
    try:
        user = update.effective_user
        if not ctx.args:
            await update.message.reply_text(
                "📋 <b>روش استفاده:</b>\n\n<code>/buy [شماره]</code>\n\nمثال: <code>/buy 1</code>",
                parse_mode="HTML")
            return
        listing_id = int(ctx.args[0])
    except ValueError:
        # V124-FIX: قبلاً ورودی غیرعددی exception میداد که بی‌صدا خورده می‌شد و کاربر جواب نمیگرفت!
        await update.message.reply_text("❌ شماره آیتم معتبر نیست! مثال: <code>/buy 1</code>", parse_mode="HTML")
        return
    try:
        db = await get_db()
        # V124-FIX (race condition): دو خریدار همزمان قبلاً هر دو می‌تونستن بخرن و پول/کالا دوباره جابجا شه!
        # الان رزرو اتمیک با rowcount انجام میشه: فقط اولین خریدار رزرو میکنه.
        cur = await db.execute("UPDATE market_listings SET status = 'reserved' WHERE id = ? AND status = 'active'", (listing_id,))
        if cur.rowcount != 1:
            await db.close()
            await update.message.reply_text("❌ آیتم یافت نشد یا همین الان فروخته شد!", parse_mode="HTML")
            return
        async with db.execute("SELECT * FROM market_listings WHERE id = ?", (listing_id,)) as cur2:
            listing = await cur2.fetchone()
        if not listing:
            await db.close()
            await update.message.reply_text("❌ آیتم یافت نشد یا فروخته شده!", parse_mode="HTML")
            return
        cols = [d[0] for d in cur2.description]
        item = dict(zip(cols, listing))
        u = await get_user(db, user.id)
        if not u or u["gold"] < item["price"]:
            # V124-FIX: رزرو رو برگردون تا آیتم برای بقیه در دسترس بمونه
            await db.execute("UPDATE market_listings SET status = 'active' WHERE id = ?", (listing_id,))
            await db.commit()
            await db.close()
            await update.message.reply_text(f"💸 طلا کافی نداری! نیاز: {to_persian_num(item['price'])}", parse_mode="HTML")
            return
        if item["seller_id"] == user.id:
            await db.execute("UPDATE market_listings SET status = 'active' WHERE id = ?", (listing_id,))
            await db.commit()
            await db.close()
            await update.message.reply_text("🤭 نمی‌تونی آیتم خودت رو بخری!", parse_mode="HTML")
            return
        # پرداخت
        await update_user(db, user.id, gold=u["gold"] - item["price"])
        # دریافت آیتم
        seller = await get_user(db, item["seller_id"])
        if seller:
            await update_user(db, item["seller_id"], gold=seller["gold"] + item["price"])
        # افزودن آیتم به خریدار - V121: بررسی نوع آیتم
        if item["item_type"] in ("wheat", "stone", "wood"):
            # منابع - مستقیم به کاربر
            await update_user(db, user.id, **{item["item_type"]: u.get(item["item_type"], 0) + item["quantity"]})
        else:
            # آیتم‌های inventory - اضافه به inventory
            from db import add_inventory
            await add_inventory(db, user.id, item["item_type"], item["item_name"], item["quantity"])
        # بستن لیستینگ (از reserved به sold)
        await db.execute("UPDATE market_listings SET status = 'sold' WHERE id = ?", (listing_id,))
        await db.commit()
        await db.close()
        await update.message.reply_text(
            f"✅ <b>خرید موفق!</b>\n\n"
            f"📦 {item['item_name']} x{to_persian_num(item['quantity'])}\n"
            f"💰 پرداختی: <b>{to_persian_num(item['price'])} طلا</b>",
            parse_mode="HTML")
        # اطلاع به فروشنده
        try:
            await ctx.bot.send_message(item["seller_id"],
                f"🎉 <b>آیتمت فروخته شد!</b>\n\n"
                f"📦 {item['item_name']} x{to_persian_num(item['quantity'])}\n"
                f"💰 <b>{to_persian_num(item['price'])} طلا</b> به حسابت اضافه شد!",
                parse_mode="HTML")
        except:
            pass
    except Exception as e:
        logger.error(f"cmd_buy error: {e}")
        # V124-FIX: اگر وسط خرید خطا پیش آمد، رزرو رو آزاد کن تا آیتم گیر نکنه
        try:
            db_r = await get_db()
            await db_r.execute("UPDATE market_listings SET status = 'active' WHERE id = ? AND status = 'reserved'", (listing_id,))
            await db_r.commit()
            await db_r.close()
        except Exception:
            pass


# ==================== معبد ایزیس (سطح 16) ====================

async def cmd_temple(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """معبد ایزیس - سطح 16"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        from db import get_player_level_safe
        plevel = get_player_level_safe(u, user.id)
        if plevel < 16 and user.id != ADMIN_ID:
            await db.close()
            await update.message.reply_text(
                f"🔒 معبد ایزیس در سطح <b>{to_persian_num(16)}</b> باز می‌شه!",
                parse_mode="HTML")
            return
        # بررسی کوچ‌دان (6 ساعت)
        async with db.execute("SELECT last_visit FROM temple_visits WHERE user_id = ?", (user.id,)) as cur:
            row = await cur.fetchone()
        if row and row["last_visit"]:
            last = datetime.fromisoformat(row["last_visit"])
            if (datetime.now(timezone.utc) - last).total_seconds() < 21600:
                remaining = int(21600 - (datetime.now(timezone.utc) - last).total_seconds())
                hrs = remaining // 3600
                mins = (remaining % 3600) // 60
                await db.close()
                await update.message.reply_text(
                    f"⏳ <b>صبر کن!</b>\n\n"
                    f"🏛️ معبد هر 6 ساعت یک بار!\n"
                    f"⏰ زمان باقی‌مانده: <b>{to_persian_num(hrs)} ساعت و {to_persian_num(mins)} دقیقه</b>",
                    parse_mode="HTML")
                return
        # دعا و پاداش
        prayer_types = [
            ("💰 طلا", "gold", random.randint(2000, 8000)),
            ("🌾 گندم", "wheat", random.randint(1000, 5000)),
            ("⭐ XP", "xp", random.randint(30, 50)),  # V109: معبد 30-50 XP
            ("🛡️ شمشیر", "sword", 1),
        ]
        prayer = random.choice(prayer_types)
        u2 = await get_user(db, user.id)
        if prayer[1] == "gold":
            await update_user(db, user.id, gold=u2["gold"] + prayer[2])
        elif prayer[1] == "wheat":
            await update_user(db, user.id, wheat=u2["wheat"] + prayer[2])
        elif prayer[1] == "xp":
            from db import add_player_xp
            await add_player_xp(db, user.id, prayer[2])
        elif prayer[1] == "sword":
            await update_user(db, user.id, sword_count=u2["sword_count"] + 1)
        now = datetime.now(timezone.utc)
        await db.execute(
            "INSERT OR REPLACE INTO temple_visits (user_id, last_visit, total_visits) "
            "VALUES (?, ?, COALESCE((SELECT total_visits FROM temple_visits WHERE user_id=?), 0)+1)",
            (user.id, now.isoformat(), user.id))
        await db.commit()
        await db.close()
        await update.message.reply_text(
            f"🏛️ <b>معبد ایزیس</b> 🏛️\n\n"
            f"🙏 دعا کردی و ایزیس پاداشت رو داد!\n"
            f"🎁 پاداش: <b>{prayer[0]}</b> x{to_persian_num(prayer[2])}\n\n"
            f"✨ خدایان با توست!",
            parse_mode="HTML")
    except Exception as e:
        logger.error(f"cmd_temple error: {e}")


# ==================== V98: قابلیت‌های فارسی با کوچ‌دان و نتیجه تاخیری ====================

# تنظیمات کوچ‌دان و تاخیر نتیجه (ساعت)
FEATURE_CONFIG = {
    "merchant":  {"cooldown": 48, "delay": 14,    "level": 12},
    "scorpion":  {"cooldown": 6,  "delay": 5/60,  "level": 7},
    "navigator": {"cooldown": 6,  "delay": 5,     "level": 15},
    "treasure":  {"cooldown": 2,  "delay": 1.5,   "level": 3},
    "digger":    {"cooldown": 8,  "delay": 7,     "level": 18},
    "diplomat":  {"cooldown": 20, "delay": 12,    "level": 13},
    "council":   {"cooldown": 12, "delay": 0,     "level": 14},
    "divine":    {"cooldown": 16, "delay": 0,     "level": 19},
}


async def _check_level_and_cooldown(update, user_id, feature_key):
    """بررسی سطح و کوچ‌دان - برمی‌گرداند (ok, remaining_seconds, config)"""
    config = FEATURE_CONFIG.get(feature_key)
    if not config:
        return False, 0, None
    db = await get_db()
    u = await get_user(db, user_id)
    from db import get_player_level_safe
    plevel = get_player_level_safe(u, user_id)
    if plevel < config["level"] and user_id != ADMIN_ID:
        await db.close()
        await update.message.reply_text(
            f"🔒 <b>عشق داش!</b>\n\n"
            f"این قابلیت در سطح <b>{to_persian_num(config['level'])}</b> باز می‌شه!\n"
            f"📊 سطح فعلی شما: <b>{to_persian_num(plevel)}</b>",
            parse_mode="HTML")
        return False, 0, None
    # بررسی کوچ‌دان
    table = f"feat_{feature_key}"
    async with db.execute(f"SELECT last_time FROM {table} WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
    if row and row[0]:
        last = datetime.fromisoformat(row[0])
        elapsed = (datetime.now(timezone.utc) - last).total_seconds()
        cooldown_sec = config["cooldown"] * 3600
        if elapsed < cooldown_sec:
            remaining = int(cooldown_sec - elapsed)
            hrs = remaining // 3600
            mins = (remaining % 3600) // 60
            secs = remaining % 60
            await db.close()
            await update.message.reply_text(
                f"⏳ <b>صبر کن رفیق! 🤭</b>\n\n"
                f"⏰ زمان باقی‌مانده: <b>{to_persian_num(hrs)} ساعت و {to_persian_num(mins)} دقیقه و {to_persian_num(secs)} ثانیه</b>\n\n"
                f"💡 زود زود نزن که اذیت بشن! 😎",
                parse_mode="HTML")
            return False, 0, None
    # ثبت زمان
    now = datetime.now(timezone.utc)
    await db.execute(
        f"INSERT OR REPLACE INTO {table} (user_id, last_time) VALUES (?, ?)",
        (user_id, now.isoformat()))
    await db.commit()
    await db.close()
    return True, 0, config


async def _schedule_result(ctx, user_id, delay_hours, feature_key, result_func):
    """V99: زمان‌بندی نتیجه تاخیری - توابع نتیجه فقط ctx می‌گیرن"""
    delay_seconds = int(delay_hours * 3600)
    if delay_seconds <= 0:
        # نتیجه فوری - مستقیم صدا بزن
        try:
            # ساخت یه context موقت
            class FakeJob:
                def __init__(self, uid):
                    self.data = {"user_id": uid}
            class FakeCtx:
                def __init__(self, ctx, uid):
                    self.bot = ctx.bot
                    self.job = FakeJob(uid)
            fake_ctx = FakeCtx(ctx, user_id)
            await result_func(fake_ctx)
        except Exception as e:
            logger.error(f"V99 immediate result error: {e}")
        return
    try:
        ctx.job_queue.run_once(
            result_func,
            delay_seconds,
            data={"user_id": user_id},
            name=f"{feature_key}_{user_id}_{datetime.now(timezone.utc).timestamp()}"
        )
        logger.info(f"V99 scheduled {feature_key} for user {user_id} in {delay_seconds}s")
    except Exception as e:
        logger.error(f"V99 schedule_result error: {e}")



# ===== توابع نتیجه - V99: ctx.job.data براي user_id =====

async def _merchant_result(ctx):
    try:
        user_id = ctx.job.data["user_id"]
        success = random.random() < 0.60
        db = await get_db()
        u = await get_user(db, user_id)
        if success:
            await update_user(db, user_id, gold=u["gold"]+800)
            await ctx.bot.send_message(user_id,
                "\U0001f402 <b>\u06a9\u0627\u0631\u0648\u0627\u0646 \u0631\u0633\u06cc\u062f!</b>\n\n\U0001f4b0 \u062a\u062c\u0627\u0631\u062a \u0645\u0648\u0641\u0642! +\u06f3\u06f0\u06f0 \u0637\u0644\u0627 \u0633\u0648\u062f!\n\U0001f389 \u06a9\u0627\u0631\u0648\u0627\u0646 \u0628\u0627 \u063a\u0646\u06cc\u0645\u062a \u0628\u0631\u06af\u0634\u062a!",
                parse_mode="HTML")
        else:
            await ctx.bot.send_message(user_id,
                "\U0001f480 <b>\u06a9\u0627\u0631\u0648\u0627\u0646 \u063a\u0627\u0631\u062a \u0634\u062f!</b>\n\n\U0001f4b8 سرمایه اولیه (۵۰۰ طلا) سوخت! خرج دیگه‌ای نداری.\n\U0001f92d \u062f\u0632\u062f\u0647\u0627\u06cc \u0635\u062d\u0631\u0627 \u0641\u0639\u0627\u0644\u0646!",
                parse_mode="HTML")
        await db.close()
    except Exception as e:
        logger.error(f"merchant_result error: {e}")


async def _scorpion_result(ctx):
    try:
        user_id = ctx.job.data["user_id"]
        db = await get_db()
        async with db.execute("SELECT user_id FROM users WHERE user_id != ? AND is_blocked = 0 ORDER BY RANDOM() LIMIT 1", (user_id,)) as cur:
            row = await cur.fetchone()
        if row:
            victim_id = row[0]
            victim = await get_user(db, victim_id)
            if victim:
                stolen = random.randint(100, 10000)
                actual = min(stolen, victim["gold"])
                await update_user(db, victim_id, gold=victim["gold"]-actual)
                attacker = await get_user(db, user_id)
                if attacker:
                    await update_user(db, user_id, gold=attacker["gold"]+actual)
                await ctx.bot.send_message(user_id,
                    f"\U0001f982 <b>\u0639\u0642\u0631\u0628 \u062d\u0645\u0644\u0647 \u06a9\u0631\u062f!</b>\n\n\U0001f480 \u0639\u0642\u0631\u0628 \u0628\u0647 \u06cc\u0647 \u0641\u0631\u0639\u0648\u0646 \u062f\u06cc\u06af\u0647 \u062d\u0645\u0644\u0647 \u06a9\u0631\u062f!\n\U0001f4b0 \u063a\u0646\u06cc\u0645\u062a: <b>{to_persian_num(actual)} \u0637\u0644\u0627</b>\n\U0001f92d \u0622\u0633\u06cc\u0627 \u0628\u0647 \u0633\u0645\u062a\u062a!",
                    parse_mode="HTML")
                try:
                    await ctx.bot.send_message(victim_id,
                        f"\U0001f982 <b>\u0639\u0642\u0631\u0628 \u0641\u0631\u0639\u0648\u0646\u06cc \u062d\u0645\u0644\u0647 \u06a9\u0631\u062f!</b>\n\n\U0001f480 \u06cc\u0647 \u0639\u0642\u0631\u0628 \u0628\u0647\u062a \u062d\u0645\u0644\u0647 \u06a9\u0631\u062f!\n\U0001f4b8 -{to_persian_num(actual)} \u0637\u0644\u0627\n\U0001f92d \u0645\u0642\u0627\u0628\u0644\u0647 \u06a9\u0646 \u06cc\u0627 \u0639\u0642\u0631\u0628 \u0628\u06cc\u0627\u0631!",
                        parse_mode="HTML")
                except: pass
        else:
            await ctx.bot.send_message(user_id, "\U0001f982 \u0639\u0642\u0631\u0628 \u06a9\u0633\u06cc \u0631\u0648 \u067e\u06cc\u062f\u0627 \u0646\u06a9\u0631\u062f! \U0001f92d", parse_mode="HTML")
        await db.close()
    except Exception as e:
        logger.error(f"scorpion_result error: {e}")


async def _navigator_result(ctx):
    try:
        user_id = ctx.job.data["user_id"]
        reward = random.randint(400, 800)
        db = await get_db()
        u = await get_user(db, user_id)
        await update_user(db, user_id, gold=u["gold"]+reward)
        await db.close()
        await ctx.bot.send_message(user_id,
            f"\u26f5 <b>\u0633\u0641\u0631 \u062a\u0645\u0648\u0645 \u0634\u062f!</b>\n\n\U0001f30a \u06a9\u0634\u062a\u06cc \u062a\u0648 \u0627\u0632 \u0646\u06cc\u0644 \u0628\u0631\u06af\u0634\u062a!\n\U0001f4b0 \u067e\u0627\u062f\u0627\u0634: <b>{to_persian_num(reward)} \u0637\u0644\u0627</b>\n\U0001f41f \u0645\u0627\u0647\u06cc \u0647\u0645 \u06af\u0631\u0641\u062a\u06cc\u0645!",
            parse_mode="HTML")
    except Exception as e:
        logger.error(f"navigator_result error: {e}")


async def _treasure_result(ctx):
    try:
        user_id = ctx.job.data["user_id"]
        if random.random() < 0.50:
            reward = random.randint(1000, 5000)
            db = await get_db()
            u = await get_user(db, user_id)
            await update_user(db, user_id, gold=u["gold"]+reward)
            await db.close()
            await ctx.bot.send_message(user_id,
                f"\U0001f5fa\ufe0f <b>\u06af\u0646\u062c \u067e\u06cc\u062f\u0627 \u0634\u062f!</b>\n\n\U0001f4b0 +{to_persian_num(reward)} \u0637\u0644\u0627\n\U0001f389 \u062f\u0641\u06cc\u0646\u0647 \u06a9\u0634\u0641 \u0634\u062f!",
                parse_mode="HTML")
        else:
            await ctx.bot.send_message(user_id,
                "\U0001f5fa\ufe0f <b>\u06af\u0646\u062c\u06cc \u067e\u06cc\u062f\u0627 \u0646\u0634\u062f!</b>\n\n\U0001f92d \u0635\u062d\u0631\u0627 \u062e\u0627\u0644\u06cc \u0628\u0648\u062f! \u062f\u0641\u0639\u0647 \u0628\u0639\u062f!",
                parse_mode="HTML")
    except Exception as e:
        logger.error(f"treasure_result error: {e}")


async def _digger_result(ctx):
    try:
        user_id = ctx.job.data["user_id"]
        reward = random.randint(2000, 6000)
        db = await get_db()
        u = await get_user(db, user_id)
        await update_user(db, user_id, gold=u["gold"]+reward)
        await db.close()
        await ctx.bot.send_message(user_id,
            f"\u26cf\ufe0f <b>\u062d\u0641\u0627\u0631\u06cc \u062a\u0645\u0648\u0645 \u0634\u062f!</b>\n\n\U0001f4b0 +{to_persian_num(reward)} \u0637\u0644\u0627 \u0627\u0632 \u0627\u0639\u0645\u0627\u0642 \u0647\u0631\u0645!\n\U0001f3db\ufe0f \u0645\u0648\u0645\u06cc\u0627\u06cc\u06cc \u0647\u0645 \u062f\u06cc\u062f\u06cc\u0645! \U0001f631",
            parse_mode="HTML")
    except Exception as e:
        logger.error(f"digger_result error: {e}")


async def _diplomat_result(ctx):
    try:
        user_id = ctx.job.data["user_id"]
        reward = 3000
        db = await get_db()
        u = await get_user(db, user_id)
        await update_user(db, user_id, gold=u["gold"]+reward)
        from db import add_player_xp
        await add_player_xp(db, user_id, 50)
        await db.close()
        await ctx.bot.send_message(user_id,
            f"\U0001f935 <b>\u062f\u06cc\u067e\u0644\u0645\u0627\u0633\u06cc \u0645\u0648\u0641\u0642!</b>\n\n\U0001f4b0 +{to_persian_num(reward)} \u0637\u0644\u0627\n\u2b50 +\u06f5\u06f0 XP\n\U0001f91d \u067e\u06cc\u0645\u0627\u0646 \u0627\u0645\u0636\u0627 \u0634\u062f!",
            parse_mode="HTML")
    except Exception as e:
        logger.error(f"diplomat_result error: {e}")


# ===== توابع دستور =====

async def cmd_merchant(update, ctx):
    try:
        user = update.effective_user
        ok, _, config = await _check_level_and_cooldown(update, user.id, "merchant")
        if not ok: return
        db = await get_db()
        u = await get_user(db, user.id)
        if u["gold"] < 500:
            await db.close()
            await update.message.reply_text("💸 نیاز: 500 طلا", parse_mode="HTML")
            return
        await update_user(db, user.id, gold=u["gold"]-500)
        await db.close()
        await update.message.reply_text(
            "🐪 <b>کاروان راه افتاد!</b>\n\n"
            "💰 500 طلا سرمایه‌گذاری شد\n"
            "⏳ نتیجه: 14 ساعت دیگه در پیوی!",
            parse_mode="HTML")
        await _schedule_result(ctx, user.id, 14, "merchant", _merchant_result)
    except Exception as e:
        logger.error(f"cmd_merchant error: {e}")

async def cmd_scorpion(update, ctx):
    """عقرب فرعونی - سطح 7"""  # V124-FIX: docstring قدیمی سطح 25 را مینوشت!
    try:
        user = update.effective_user
        ok, _, config = await _check_level_and_cooldown(update, user.id, "scorpion")
        if not ok: return
        await update.message.reply_text(
            "🦂 <b>عقرب فرعونی فرستاده شد!</b>\n\n"
            "💀 عقرب میره دنبال یه قربانی!\n"
            "⏳ نتیجه: 5 دقیقه دیگه!",
            parse_mode="HTML")
        await _schedule_result(ctx, user.id, 5/60, "scorpion", _scorpion_result)
    except Exception as e:
        logger.error(f"cmd_scorpion error: {e}")

async def cmd_navigator(update, ctx):
    try:
        user = update.effective_user
        ok, _, config = await _check_level_and_cooldown(update, user.id, "navigator")
        if not ok: return
        db = await get_db()
        u = await get_user(db, user.id)
        if u["wheat"] < 200:
            await db.close()
            await update.message.reply_text("💸 نیاز: 200 گندم", parse_mode="HTML")
            return
        await update_user(db, user.id, wheat=u["wheat"]-200)
        await db.close()
        await update.message.reply_text(
            "⛵ <b>کشتی راه افتاد!</b>\n\n"
            "🌾 200 گندم سرمایه‌گذاری شد\n"
            "⏳ نتیجه: 5 ساعت دیگه در پیوی!",
            parse_mode="HTML")
        await _schedule_result(ctx, user.id, 5, "navigator", _navigator_result)
    except Exception as e:
        logger.error(f"cmd_navigator error: {e}")

async def cmd_treasure_hunter(update, ctx):
    try:
        user = update.effective_user
        ok, _, config = await _check_level_and_cooldown(update, user.id, "treasure")
        if not ok: return
        await update.message.reply_text(
            "🗺️ <b>شکار گنج شروع شد!</b>\n\n"
            "🐪 رفته‌ی صحرا گنج بگردی!\n"
            "⏳ نتیجه: 1.5 ساعت دیگه!",
            parse_mode="HTML")
        await _schedule_result(ctx, user.id, 1.5, "treasure", _treasure_result)
    except Exception as e:
        logger.error(f"cmd_treasure_hunter error: {e}")

async def cmd_pyramid_digger(update, ctx):
    try:
        user = update.effective_user
        ok, _, config = await _check_level_and_cooldown(update, user.id, "digger")
        if not ok: return
        db = await get_db()
        u = await get_user(db, user.id)
        if u["stone"] < 100:
            await db.close()
            await update.message.reply_text("💸 نیاز: 100 سنگ", parse_mode="HTML")
            return
        await update_user(db, user.id, stone=u["stone"]-100)
        await db.close()
        await update.message.reply_text(
            "⛏️ <b>حفاری شروع شد!</b>\n\n"
            "🪨 100 سنگ مصرف شد\n"
            "⏳ نتیجه: 7 ساعت دیگه!",
            parse_mode="HTML")
        await _schedule_result(ctx, user.id, 7, "digger", _digger_result)
    except Exception as e:
        logger.error(f"cmd_pyramid_digger error: {e}")

async def cmd_diplomat(update, ctx):
    try:
        user = update.effective_user
        ok, _, config = await _check_level_and_cooldown(update, user.id, "diplomat")
        if not ok: return
        await update.message.reply_text(
            "🤵 <b>دیپلمات فرستاده شد!</b>\n\n"
            "🤝 مذاکرات شروع شد!\n"
            "⏳ نتیجه: 12 ساعت دیگه!",
            parse_mode="HTML")
        await _schedule_result(ctx, user.id, 12, "diplomat", _diplomat_result)
    except Exception as e:
        logger.error(f"cmd_diplomat error: {e}")

async def cmd_pharaoh_council(update, ctx):
    """شورای فرعون - نتیجه فوری"""
    try:
        user = update.effective_user
        ok, _, config = await _check_level_and_cooldown(update, user.id, "council")
        if not ok: return
        db = await get_db()
        u = await get_user(db, user.id)
        reward_gold = random.randint(10000, 30000)
        reward_wheat = random.randint(5000, 15000)
        await update_user(db, user.id, gold=u["gold"]+reward_gold, wheat=u["wheat"]+reward_wheat)
        await db.close()
        await update.message.reply_text(
            f"👑 <b>شورای فرعون!</b>\n\n"
            f"💰 +{to_persian_num(reward_gold)} طلا\n"
            f"🌾 +{to_persian_num(reward_wheat)} گندم\n"
            f"🏛️ فرعون از مشاوره‌ات راضی بود!",
            parse_mode="HTML")
    except Exception as e:
        logger.error(f"cmd_pharaoh_council error: {e}")

async def cmd_divine_blessing(update, ctx):
    """برکت الهی - نتیجه فوری"""
    try:
        user = update.effective_user
        ok, _, config = await _check_level_and_cooldown(update, user.id, "divine")
        if not ok: return
        db = await get_db()
        u = await get_user(db, user.id)
        reward_gold = random.randint(50000, 100000)
        reward_wheat = random.randint(30000, 60000)
        reward_stone = random.randint(20000, 40000)
        reward_wood = random.randint(20000, 40000)
        await update_user(db, user.id,
            gold=u["gold"]+reward_gold, wheat=u["wheat"]+reward_wheat,
            stone=u["stone"]+reward_stone, wood=u["wood"]+reward_wood)
        await db.close()
        await update.message.reply_text(
            f"✨ <b>برکت خدایان!</b> ✨\n\n"
            f"💰 +{to_persian_num(reward_gold)} طلا\n"
            f"🌾 +{to_persian_num(reward_wheat)} گندم\n"
            f"🪨 +{to_persian_num(reward_stone)} سنگ\n"
            f"🪵 +{to_persian_num(reward_wood)} چوب\n\n"
            f"🌟 خدایان بر تو خوشنودند!",
            parse_mode="HTML")
    except Exception as e:
        logger.error(f"cmd_divine_blessing error: {e}")
