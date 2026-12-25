"""
V117: سیستم فرشته‌ها
12 فرشته با قابلیت‌های مختلف
- خرید، ول کردن، شروع/توقف
- کار خودکار هر فرشته
- هر کاربر فقط 1 فرشته
"""
import logging, random, asyncio
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import get_db, get_user, update_user, ensure_user, get_all_groups
from utils.helpers import format_big, touch_user, to_persian_num, esc
from utils.keyboards import (IKB, COLOR_GREEN, COLOR_BLUE, COLOR_RED, COLOR_YELLOW,
                              safe_edit_or_reply, back_button)
from config import ADMIN_ID
from handlers.common import respond
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)

# ==================== تعریف 12 فرشته ====================
ANGELS = {
    "isa": {
        "name": "عیسی", "emoji": "👼",
        "price": 300, "level": 1,
        "desc": "هر 4 دقیقه به یکی از گپ‌ها شعار می‌ده و جایزه می‌گیری",
        "interval_minutes": 4,
        "session_cap_min": 120,   # V235: قانونِ توقف — نوبتِ کارِ پیوسته (دقیقه)
    },
    "eliya": {
        "name": "ایلیا", "emoji": "🦸",
        "price": 1000, "level": 2,
        "desc": "در حملات شرکت می‌کنه و خسارت طرف مقابل 10٪ افزایش می‌یابه",
        "interval_minutes": 0,
        "session_cap_min": 0,   # V235: قانونِ توقف — نوبتِ کارِ پیوسته (دقیقه)  # passive
    },
    "setareh": {
        "name": "ستاره", "emoji": "⭐",
        "price": 1500, "level": 3,
        "desc": "هر 90 دقیقه طلا جمع می‌کنه (200-700 طلا)",
        "interval_minutes": 90,
        "session_cap_min": 120,   # V235: قانونِ توقف — نوبتِ کارِ پیوسته (دقیقه)
    },
    "fatemeh": {
        "name": "فاطمه", "emoji": "🌸",
        "price": 2500, "level": 4,
        "desc": "ساختمان‌های پر رو خودکار جمع‌آوری می‌کنه",
        "interval_minutes": 5,
        "session_cap_min": 120,   # V235: قانونِ توقف — نوبتِ کارِ پیوسته (دقیقه)  # check every 5 min
    },
    "amir": {
        "name": "امیر", "emoji": "🕵️",
        "price": 4000, "level": 6,
        "desc": "هر 7 ساعت اطلاعات 3 نفر رو جمع می‌کنه (100-300 طلا برای هر کاربر)",
        "interval_minutes": 420,
        "session_cap_min": 120,   # V235: قانونِ توقف — نوبتِ کارِ پیوسته (دقیقه)
    },
    "parham": {
        "name": "پرهام", "emoji": "🌿",
        "price": 6000, "level": 7,
        "desc": "هر 5 ساعت 60-500 گندم و 20-200 طلا میاره (V124: ادعای بی‌اساس سرعت ۳برابر حذف شد)",
        "interval_minutes": 300,
        "session_cap_min": 120,   # V235: قانونِ توقف — نوبتِ کارِ پیوسته (دقیقه)
    },
    "taichi": {
        "name": "تایچی", "emoji": "🎭",
        "price": 8500, "level": 8,
        "desc": "هر 9 ساعت یکی رو گمراه می‌کنه (120-1000 طلا + 600-3400 گندم + 300 سنگ)",
        "interval_minutes": 540,
        "session_cap_min": 120,   # V235: قانونِ توقف — نوبتِ کارِ پیوسته (دقیقه)
    },
    "mehdi": {
        "name": "مهدی", "emoji": "🔥",
        "price": 13000, "level": 9,
        "desc": "هر 3 ساعت 2 کاربر رو عذاب می‌ده (30٪ شکست) - تولید اون‌ها 4 برابر کاهش",
        "interval_minutes": 180,
        "session_cap_min": 120,   # V235: قانونِ توقف — نوبتِ کارِ پیوسته (دقیقه)
    },
    "raha": {
        "name": "رها", "emoji": "🕊️",
        "price": 18000, "level": 10,
        "desc": "هر 5 ساعت به کاربران طلا و گندم می‌ده + به مالک 390-2100 طلا",
        "interval_minutes": 300,
        "session_cap_min": 120,   # V235: قانونِ توقف — نوبتِ کارِ پیوسته (دقیقه)
    },
    "artin": {
        "name": "آرتین", "emoji": "☮️",
        "price": 25000, "level": 11,
        "desc": "صلح‌طلب - هر 5 ساعت 450-2600 طلا به مالک",
        "interval_minutes": 300,
        "session_cap_min": 120,   # V235: قانونِ توقف — نوبتِ کارِ پیوسته (دقیقه)
    },
    "jibrail": {
        "name": "جبرائیل", "emoji": "📜",
        "price": 45000, "level": 14,
        "desc": "هر 48 ساعت وحی برای همه + هر 12 ساعت 900-7400 طلا به مالک",
        "interval_minutes": 720,
        "session_cap_min": 120,   # V235: قانونِ توقف — نوبتِ کارِ پیوسته (دقیقه)
    },
    "azrail": {
        "name": "عزرائیل", "emoji": "💀",
        "price": 1000000, "level": 16,
        "desc": "هر 72 ساعت ی کاربر رو ریست می‌کنه (30٪ موفقیت) + 50000-600000 طلا و 60000-1000000 گندم",
        "interval_minutes": 4320,
        "session_cap_min": 120,   # V235: قانونِ توقف — نوبتِ کارِ پیوسته (دقیقه)
    },
}

# پیام‌های وحی جبرائیل
REVELATIONS = [
    "🏛️ فرعون می‌فرماید: صبر کلید پیروزی است!",
    "☀ خورشید بزرگ بر فرعونان مهربان است!",
    "🌊 نیل سخاوتمند است، از او یاد بگیر!",
    "👑 تاج بر سر کسی می‌ماند که صبر کند!",
    "⚔️ جنگ از آخر آغاز می‌شود، نه از اول!",
    "💎 ثروت واقعی، ثروت دانایی است!",
    "🦅 شاهین بال‌هایش را برای پرواز می‌گشاید، تو هم بجنب!",
    "🐪 شتر صبور است، تو هم صبور باش!",
    "🏺 هر کوزه روزی شکسته می‌شود، قدر عمر را بدان!",
    "🌟 ستاره درشب تابان است، تو هم در تاریکی بدرخش!",
]

RELEASE_PENALTY = 200  # طلا


# ==================== توابع دیتابیس ====================

async def get_user_angel(db, user_id):
    """دریافت فرشته کاربر"""
    async with db.execute("SELECT * FROM user_angels WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
    if row:
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))
    return None


# ==================== V235: قانونِ توقفِ ۲ ساعته ====================

SESSION_CAP_DEFAULT = 120  # دقیقه — نوبتِ کارِ پیوستهٔ هر فرشته


def _session_left_min(angel, cap):
    """دقیقه‌هایِ باقی‌ماندهٔ نوبتِ کارِ فعلی؛ None یعنی کپ ندارد/سشنی نیست"""
    try:
        if not cap or cap <= 0:
            return None
        ss = angel.get("session_started")
        if not ss:
            return None
        dt = datetime.fromisoformat(ss)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        left = cap - (datetime.now(timezone.utc) - dt).total_seconds() / 60.0
        return max(0, int(left + 0.999))
    except Exception:
        return None


# ==================== توابع منو ====================

async def cmd_angels_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی فرشته‌ها"""
    try:
        user = update.effective_user
        db = await get_db()
        await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        from db import get_player_level_safe
        u = await get_user(db, user.id)
        plevel = get_player_level_safe(u, user.id)
        angel = await get_user_angel(db, user.id)
        await db.close()
        if angel:
            angel_info = ANGELS.get(angel["angel_type"], {})
            status = "✅ فعال" if angel["is_active"] else "⏸️ متوقف"
            text = (
                f"{angel_info.get('emoji', '👼')} <b>فرشته {angel_info.get('name', 'نامشخص')}</b>\n\n"
                f"📝 {angel_info.get('desc', '')}\n\n"
                f"📊 وضعیت: {status}\n"
                f"🎯 تعداد کارها: {to_persian_num(angel.get('total_actions', 0))}\n"
                f"⏳ نوبتِ کارِ پیوسته: {to_persian_num(angel_info.get('session_cap_min', 120))} دقیقه\n\n"
                f"👇 یک گزینه رو انتخاب کن:"
            )
            if angel["is_active"]:
                _cap = int(angel_info.get("session_cap_min", 120) or 0)
                _left = _session_left_min(angel, _cap)
                if _left is not None:
                    text += f"\n⚠️ {to_persian_num(_left)} دقیقه تا استراحتِ اجباریِ فرشته (قانونِ توقفِ ۲ ساعته) 😌"
            kb_rows = []
            if angel["is_active"]:
                kb_rows.append([IKB("⏸️ متوقف کن", "angel_stop", COLOR_RED)])
            else:
                kb_rows.append([IKB("▶️ شروع کن", "angel_start", COLOR_GREEN)])
            kb_rows.append([IKB(f"❌ ول کن ({to_persian_num(RELEASE_PENALTY)} طلا)", "angel_release_confirm", COLOR_RED)])
            kb_rows.append([IKB("🔙", "more_menu", COLOR_BLUE)])
            kb = KB(kb_rows)
        else:
            text = (
                "👼 <b>فرشته‌ها</b> 👼\n\n"
                "❌ شما هنوز فرشه‌ای ندارید!\n\n"
                "💡 فرشته‌ها کارهای خودکار انجام می‌دن:\n"
                "• طلا جمع می‌کنن\n• ساختمان جمع‌آوری می‌کنن\n• اطلاعات جمع می‌کنن\n"
                "• کاربران رو عذاب می‌دن و...\n\n"
                "🛒 برای خرید، به فروشگاه برو!"
            )
            kb = KB([
                [IKB("🛒 فروشگاه", "shop_menu", COLOR_GREEN)],
                [IKB("🔙", "more_menu", COLOR_BLUE)],
            ])
        await respond(update, ctx, text, kb)
    except Exception as e:
        logger.error(f"cmd_angels_menu error: {e}", exc_info=True)


async def angel_stop(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """توقف فرشته"""
    q = update.callback_query
    try:
        db = await get_db()
        await db.execute("UPDATE user_angels SET is_active = 0, session_started = NULL WHERE user_id = ?", (q.from_user.id,))
        await db.commit()
        await db.close()
        await q.answer("⏸️ فرشته متوقف شد!", show_alert=False)
        await cmd_angels_menu(update, ctx)
    except Exception as e:
        logger.error(f"angel_stop error: {e}")


async def angel_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """شروع فرشته"""
    q = update.callback_query
    try:
        db = await get_db()
        # V235: قانونِ توقفِ ۲ ساعته — هر روشن‌کردن، نوبتِ کارِ تازه است
        await db.execute("UPDATE user_angels SET is_active = 1, session_started = ? WHERE user_id = ?",
                         (datetime.now(timezone.utc).isoformat(), q.from_user.id))
        await db.commit()
        await db.close()
        await q.answer("▶️ فرشته شروع شد!", show_alert=False)
        await cmd_angels_menu(update, ctx)
    except Exception as e:
        logger.error(f"angel_start error: {e}")


async def angel_release_confirm(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """تأیید ول کردن فرشته"""
    q = update.callback_query
    try:
        db = await get_db()
        angel = await get_user_angel(db, q.from_user.id)
        await db.close()
        if not angel:
            await q.answer("فرشه‌ای نداری!", show_alert=True)
            return
        angel_info = ANGELS.get(angel["angel_type"], {})
        text = (
            f"❌ <b>ول کردن فرشته</b>\n\n"
            f"{angel_info.get('emoji', '👼')} <b>{angel_info.get('name', 'نامشخص')}</b>\n\n"
            f"⚠️ جریمه: <b>{to_persian_num(RELEASE_PENALTY)} طلا</b>\n"
            f"آیا مطمئنی؟"
        )
        kb = KB([
            [IKB("✅ بله، ولش کن", "angel_release_do", COLOR_RED)],
            [IKB("❌ خیر", "angels_menu", COLOR_GREEN)],
        ])
        await safe_edit_or_reply(q, text, kb)
    except Exception as e:
        logger.error(f"angel_release_confirm error: {e}")


async def angel_release_do(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """انجام ول کردن"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        u = await get_user(db, user_id)
        if not u or u["gold"] < RELEASE_PENALTY:
            await q.answer("طلا کافی نیست!", show_alert=True)
            await db.close()
            return
        await update_user(db, user_id, gold=u["gold"] - RELEASE_PENALTY)
        await db.execute("DELETE FROM user_angels WHERE user_id = ?", (user_id,))
        await db.commit()
        await db.close()
        await q.answer("✅ فرشته ول شد!", show_alert=False)
        await cmd_angels_menu(update, ctx)
    except Exception as e:
        logger.error(f"angel_release_do error: {e}")


# ==================== فروشگاه فرشته‌ها ====================

async def shop_angels_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """فروشگاه فرشته‌ها"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        u = await get_user(db, user_id)
        from db import get_player_level_safe
        plevel = get_player_level_safe(u, user_id)
        angel = await get_user_angel(db, user_id)
        await db.close()
        lines = ["👼 <b>فروشگاه فرشته‌ها</b> 👼\n"]
        kb_rows = []
        for key, info in ANGELS.items():
            lines.append(f"{info['emoji']} <b>{info['name']}</b> - {to_persian_num(info['price'])} طلا")
            lines.append(f"   <i>{info['desc'][:50]}...</i>")
            lines.append(f"   🔓 سطح {to_persian_num(info['level'])}\n")
            if angel:
                if angel["angel_type"] == key:
                    kb_rows.append([IKB(f"{info['emoji']} {info['name']} ✅ (فعلی)", "angel_already_owned", COLOR_GREEN)])
                else:
                    kb_rows.append([IKB(f"{info['emoji']} {info['name']} (اول قبلی رو ول کن)", "angel_swap_blocked", COLOR_RED)])
            elif plevel < info["level"] and user_id != ADMIN_ID:
                kb_rows.append([IKB(f"{info['emoji']} {info['name']} (سطح {info['level']})", "angel_locked", COLOR_RED)])
            else:
                kb_rows.append([IKB(f"{info['emoji']} {info['name']} - {to_persian_num(info['price'])} طلا",
                                    f"angel_buy_{key}", COLOR_GREEN)])
        if angel:
            lines.append("⚠️ شما فرشته دارید! برای خرید جدید، اول قبلی رو ول کن.")
        kb_rows.append([IKB("🔙", "shop_menu", COLOR_BLUE)])
        await safe_edit_or_reply(q, "\n".join(lines), KB(kb_rows))
    except Exception as e:
        logger.error(f"shop_angels_menu error: {e}")


async def angel_buy(update: Update, ctx: ContextTypes.DEFAULT_TYPE, angel_type: str):
    """خرید فرشته"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        info = ANGELS.get(angel_type)
        if not info:
            await q.answer("فرشته نامعتبر!", show_alert=True)
            return
        db = await get_db()
        u = await get_user(db, user_id)
        from db import get_player_level_safe
        plevel = get_player_level_safe(u, user_id)
        existing = await get_user_angel(db, user_id)
        if existing:
            await q.answer("شما فرشته دارید! اول قبلی رو ول کن!", show_alert=True)
            await db.close()
            return
        if plevel < info["level"] and user_id != ADMIN_ID:
            await q.answer(f"🔒 سطح {info['level']} لازم داره!", show_alert=True)
            await db.close()
            return
        if u["gold"] < info["price"]:
            await q.answer("طلا کافی نیست!", show_alert=True)
            await db.close()
            return
        await update_user(db, user_id, gold=u["gold"] - info["price"])
        now = datetime.now(timezone.utc).isoformat()
        await db.execute(
            "INSERT INTO user_angels (user_id, angel_type, is_active, purchased_at, last_action, total_actions, session_started) "
            "VALUES (?, ?, 1, ?, NULL, 0, ?)",
            (user_id, angel_type, now, now)
        )
        await db.commit()
        await db.close()
        await q.answer(f"🎉 {info['name']} خریداری شد!", show_alert=False)
        await cmd_angels_menu(update, ctx)
    except Exception as e:
        logger.error(f"angel_buy error: {e}")


# ==================== تیک خودکار فرشته‌ها ====================

async def angels_tick(ctx):
    """تیک اصلی فرشته‌ها - هر دقیقه اجرا می‌شه"""
    try:
        db = await get_db()
        # V124-FIX: فرشته‌های مالکان مسدودشده دیگه اجرا نمیشن
        async with db.execute("SELECT a.* FROM user_angels a JOIN users u ON u.user_id = a.user_id "
                              "WHERE a.is_active = 1 AND u.is_blocked = 0") as cur:
            cols = [d[0] for d in cur.description]
            angels = [dict(zip(cols, r)) for r in await cur.fetchall()]
        await db.close()
        now = datetime.now(timezone.utc)
        for angel in angels:
            try:
                info = ANGELS.get(angel["angel_type"])
                if not info or info["interval_minutes"] == 0:
                    continue  # passive angels skip
                # ── V235: قانونِ توقفِ ۲ ساعته — نوبتِ کارِ پیوسته تمام شد؟ ──
                _cap = int(info.get("session_cap_min", SESSION_CAP_DEFAULT) or 0)
                if _cap > 0:
                    _ss = angel.get("session_started")
                    if not _ss:
                        # فرشته‌هایِ قدیمیِ بدونِ سشن: نوبتِ تازه از همین تیک (گذارِ نرم)
                        await db.execute("UPDATE user_angels SET session_started = ? WHERE user_id = ?",
                                         (now.isoformat(), angel["user_id"]))
                        await db.commit()
                        angel["session_started"] = now.isoformat()
                    else:
                        try:
                            _dt = datetime.fromisoformat(_ss)
                            if _dt.tzinfo is None:
                                _dt = _dt.replace(tzinfo=timezone.utc)
                        except Exception:
                            _dt = now
                        if (now - _dt).total_seconds() >= _cap * 60:
                            await db.execute("UPDATE user_angels SET is_active = 0, session_started = NULL WHERE user_id = ?",
                                             (angel["user_id"],))
                            await db.commit()
                            await _notify_stop_law(ctx, angel, info, _cap)
                            continue  # استراحتِ اجباری — تا روشن‌کردنِ دستی کار نمی‌کند
                # بررسی زمان آخرین کار
                last = angel.get("last_action")
                if last:
                    try:
                        last_dt = datetime.fromisoformat(last)
                        elapsed = (now - last_dt).total_seconds() / 60
                        if elapsed < info["interval_minutes"]:
                            continue
                    except:
                        pass
                # اجرای کار فرشته - V118: دیتابیس جدید باز می‌شه
                await _execute_angel_action(ctx, angel, info)
            except Exception as e:
                logger.error(f"angels_tick user {angel['user_id']}: {e}")
    except Exception as e:
        logger.error(f"angels_tick error: {e}", exc_info=True)


async def angels_xp_tick(ctx):
    """V123: تیک XP فرشته‌ها - هر 1 ساعت اجرا می‌شه
    هر فرشته هر ساعت XP می‌ده با احتمال ندادن"""
    try:
        db = await get_db()
        async with db.execute("SELECT * FROM user_angels WHERE is_active = 1") as cur:
            cols = [d[0] for d in cur.description]
            angels = [dict(zip(cols, r)) for r in await cur.fetchall()]
        await db.close()
        for angel in angels:
            try:
                angel_type = angel["angel_type"]
                user_id = angel["user_id"]
                # بررسی زمان آخرین XP
                last_xp = angel.get("last_xp")
                now = datetime.now(timezone.utc)
                if last_xp:
                    try:
                        last_xp_dt = datetime.fromisoformat(last_xp)
                        elapsed_hours = (now - last_xp_dt).total_seconds() / 3600
                        if elapsed_hours < 1:
                            continue  # هنوز 1 ساعت نگذشته
                    except:
                        pass
                # دادن XP
                db2 = await get_db()
                await _try_angel_xp(ctx, db2, user_id, angel_type)
                # به‌روزرسانی last_xp
                await db2.execute("UPDATE user_angels SET last_xp = ? WHERE user_id = ?",
                                  (now.isoformat(), user_id))
                await db2.commit()
                await db2.close()
            except Exception as e:
                logger.error(f"angels_xp_tick user {angel['user_id']}: {e}")
    except Exception as e:
        logger.error(f"angels_xp_tick error: {e}", exc_info=True)


async def _execute_angel_action(ctx, angel, info):
    """اجرای کار هر فرشته - V118: دیتابیس خودش رو باز می‌کنه"""
    user_id = angel["user_id"]
    angel_type = angel["angel_type"]
    now = datetime.now(timezone.utc)
    db = await get_db()  # V118: دیتابیس جدید
    try:
        if angel_type == "setareh":
            # ستاره: 200-700 طلا
            reward = random.randint(200, 700)
            u = await get_user(db, user_id)
            if u:
                await update_user(db, user_id, gold=u["gold"] + reward)
                await db.commit()
                await _notify(ctx, user_id, f"⭐ <b>فرشته ستاره طلا جمع کرد!</b>\n\n💰 +{to_persian_num(reward)} طلا\n💡 ستاره رفت و طلا پیدا کرد!")
        elif angel_type == "fatemeh":
            # فاطمه: جمع‌آوری ساختمان‌های پر
            from db import get_all_buildings, storage_capacity, production_rate
            buildings = await get_all_buildings(db, user_id)
            collected = 0
            resource_map = {"farm": "wheat", "mine": "stone", "woodshop": "wood", "goldfactory": "gold"}
            for btype, b in buildings.items():
                if b and b["stored"] and b["stored"] > 0:
                    cap = storage_capacity(b["level"])
                    if b["stored"] >= cap * 0.8:  # 80% پر
                        u = await get_user(db, user_id)
                        field = resource_map.get(btype, "gold")
                        await update_user(db, user_id, **{field: u[field] + b["stored"]})
                        await db.execute("UPDATE buildings SET stored = 0 WHERE user_id = ? AND type = ?", (user_id, btype))
                        collected += b["stored"]
            if collected > 0:
                await db.commit()
                await _notify(ctx, user_id, f"🌸 <b>فرشته فاطمه جمع‌آوری کرد!</b>\n\n📦 مجموع: {to_persian_num(collected)} منبع\n💡 فاطمه ساختمان‌های پر رو خالی کرد!")
        elif angel_type == "parham":
            # پرهام: 60-500 گندم + 20-200 طلا
            reward_gold = random.randint(20, 200)
            reward_wheat = random.randint(60, 500)
            u = await get_user(db, user_id)
            if u:
                await update_user(db, user_id, gold=u["gold"] + reward_gold, wheat=u["wheat"] + reward_wheat)
                await db.commit()
                await _notify(ctx, user_id, f"🌿 <b>فرشته پرهام منابع آورد!</b>\n\n💰 +{to_persian_num(reward_gold)} طلا\n🌾 +{to_persian_num(reward_wheat)} گندم\n💡 پرهام برایت منابع جمع کرد!")
        elif angel_type == "taichi":
            # تایچی: 120-1000 طلا + 600-3400 گندم + 300 سنگ
            rg = random.randint(120, 1000)
            rw = random.randint(600, 3400)
            rs = 300
            u = await get_user(db, user_id)
            if u:
                await update_user(db, user_id, gold=u["gold"] + rg, wheat=u["wheat"] + rw, stone=u["stone"] + rs)
                await db.commit()
                await _notify(ctx, user_id, f"🎭 <b>فرشته تایچی گمراه کرد!</b>\n\n💰 +{to_persian_num(rg)} طلا\n🌾 +{to_persian_num(rw)} گندم\n🪨 +{to_persian_num(rs)} سنگ\n💡 تایچی یکی رو گمراه کرد و پاداش گرفت!")
        elif angel_type == "mehdi":
            # مهدی: 2 کاربر رو عذاب - 30% شکست
            # V124-FIX: ادمین و فریز شده‌ها هم از قربانی‌ها حذف شدن + جریمه واقعی اعمال میشه
            async with db.execute("SELECT user_id, first_name FROM users WHERE user_id != ? AND user_id != ? AND is_blocked = 0 AND is_frozen = 0 ORDER BY RANDOM() LIMIT 2", (user_id, ADMIN_ID)) as cur:
                victims = await cur.fetchall()
            # V124-FIX: قبلاً پیام «۴ برابر کاهش تولید» صرفاً الکی بود و هیچ داده‌ای تغییر نمیکرد!
            # الان یک بیماری خاص ۷۵٪ تولید ۲ ساعت برای قربانی فعال می‌شود (مکانیزم واقعی بیماری‌ها).
            from handlers.medical_db import get_user_active_diseases as _guad  # noqa (اطمینان از لود ماژول)
            await db.execute(
                "INSERT INTO diseases (id, name, level, description, debuff_type, debuff_value, duration_hours, emoji) "
                "SELECT 9999, 'عذاب فرشته مهدی', 2, 'فرشته مهدی تو را نفرین کرد! تولید 75% کم شده.', "
                "'production_penalty', 75, 2, '🔥' "
                "WHERE NOT EXISTS (SELECT 1 FROM diseases WHERE id = 9999)")
            success_count = 0
            for v in victims:
                if random.random() < 0.70:  # 70% موفقیت (30% شکست)
                    success_count += 1
                    reward = random.randint(50, 300)
                    u = await get_user(db, user_id)
                    if u:
                        await update_user(db, user_id, gold=u["gold"] + reward)
                    await db.execute(
                        "INSERT INTO user_diseases (user_id, disease_id, infected_at, expires_at, status, severity) "
                        "VALUES (?, 9999, ?, ?, 'active', 1)",
                        (v["user_id"], now.isoformat(), (now + timedelta(hours=2)).isoformat()))
                    try:
                        # V193 (فرمان مالک): ضدِ اسپمِ پیوی — قربانیان هم به گزارشِ روزانهٔ ۱۲:۰۰ می‌روند
                        await _notify(ctx, v["user_id"],
                            "🔥 <b>فرشته مهدی تو رو عذاب داد!</b>\n\n"
                            "💀 تولید ساختمان‌هات 4 برابر کاهش پیدا کرد برای 2 ساعت!\n"
                            "😰 یکی فرشته مهدی رو داره و تو رو هدف قرار داد!")
                    except:
                        pass
            if success_count > 0:
                await db.commit()
                await _notify(ctx, user_id, f"🔥 <b>فرشته مهدی عذاب داد!</b>\n\n🎯 تعداد موفق: {to_persian_num(success_count)}\n💰 پاداش: {to_persian_num(success_count * 50)}-{to_persian_num(success_count * 300)} طلا\n💡 مهدی {to_persian_num(success_count)} کاربر رو عذاب داد!")
            else:
                await _notify(ctx, user_id, "🔥 <b>فرشته مهدی گیر افتاد!</b>\n\n😅 هر دو کاربر گیرش زدن!\n💀 مهدی نتوانست کاری کنه!")
        elif angel_type == "raha":
            # رها: به کاربران طلا و گندم + به مالک 390-2100 طلا
            rg = random.randint(390, 2100)
            u = await get_user(db, user_id)
            if u:
                await update_user(db, user_id, gold=u["gold"] + rg)
                await db.commit()
                # به 3 کاربر تصادفی طلا و گندم
                async with db.execute("SELECT user_id FROM users WHERE user_id != ? AND is_blocked = 0 ORDER BY RANDOM() LIMIT 3", (user_id,)) as cur:
                    recipients = await cur.fetchall()
                for r in recipients:
                    g = random.randint(60, 900)
                    w = random.randint(100, 1500)
                    ru = await get_user(db, r["user_id"])
                    if ru:
                        await update_user(db, r["user_id"], gold=ru["gold"] + g, wheat=ru["wheat"] + w)
                    try:
                        # V193 (فرمان مالک): ضدِ اسپمِ پیوی — هدیهٔ رها هم به گزارشِ روزانهٔ ۱۲:۰۰ می‌رود
                        await _notify(ctx, r["user_id"],
                            f"🕊️ <b>فرشته رها به تو هدیه داد!</b>\n\n💰 +{to_persian_num(g)} طلا\n🌾 +{to_persian_num(w)} گندم\n💡 راله مهربون بود!")
                    except:
                        pass
                await db.commit()
                await _notify(ctx, user_id, f"🕊️ <b>فرشته رها بخشش کرد!</b>\n\n💰 +{to_persian_num(rg)} طلا به خودت\n🎁 به 3 کاربر هم طلا و گندم داد!\n💡 رها مهربون بود!")
        elif angel_type == "artin":
            # آرتین: 450-2600 طلا
            rg = random.randint(450, 2600)
            u = await get_user(db, user_id)
            if u:
                await update_user(db, user_id, gold=u["gold"] + rg)
                await db.commit()
                await _notify(ctx, user_id, f"☮️ <b>فرشته آرتین صلح آورد!</b>\n\n💰 +{to_persian_num(rg)} طلا\n💡 آرتین صلح‌طلبه و به تو پاداش داد!")
        elif angel_type == "jibrail":
            # جبرائیل: 900-7400 طلا
            rg = random.randint(900, 7400)
            u = await get_user(db, user_id)
            if u:
                await update_user(db, user_id, gold=u["gold"] + rg)
                await db.commit()
            # V124-FIX: وحی عمومی اعلام میشد ولی هیچوقت ارسال نمیشد؛ الان هر بار
            # که جبرائیل کار میکنه، یک وحی به همه گروهها منتشر میشه.
            try:
                revelation = random.choice(REVELATIONS)
                groups = await get_all_groups()
                import asyncio as _aio
                for g in groups:
                    try:
                        await ctx.bot.send_message(g["chat_id"], f"📜 <b>وحی جبرائیل:</b>\n\n{revelation}", parse_mode="HTML")
                        await _aio.sleep(0.05)
                    except:
                        pass
            except Exception as e:
                logger.debug(f"jibrail broadcast skip: {e}")
            await _notify(ctx, user_id, f"📜 <b>فرشته جبرائیل وحی آورد!</b>\n\n💰 +{to_persian_num(rg)} طلا\n💡 وحی امروزش بین همه گروهها منتشر شد!")
        elif angel_type == "azrail":
            # عزرائیل: ریست ی کاربر - 30% موفقیت
            if random.random() < 0.30:
                async with db.execute("SELECT user_id, first_name FROM users WHERE user_id != ? AND is_blocked = 0 AND user_id != ? ORDER BY RANDOM() LIMIT 1", (user_id, ADMIN_ID)) as cur:
                    victim = await cur.fetchone()
                if victim:
                    # ریست کامل
                    # V124-FIX: ریست کامل بود ولی خیلی چیزها فراموش شده بود!
                    # الان علاوه بر منابع، سطح/XP/رنک نظامیِ ستاره اهرام/سپرها/لشکر/
                    # برج دفاع/دستگاه‌ها/خزانه/بانک/وام/حیوان/فرشته خودش هم پاک میشن.
                    await db.execute("UPDATE users SET gold=100, wheat=200, stone=50, wood=0, credit=0, wins=0, losses=0, pure_wins=0, sword_count=1, "
                                     "player_level=1, level_xp=0, total_quiz_correct=0, total_slogans=0, pyramids_stars=0, "
                                     "egg_daily_count=0, shield_count=0, shield_type=NULL, shield_until=NULL, "
                                     "shield_attack_type=NULL, shield_attack_until=NULL, "
                                     "shield_destroy_type=NULL, shield_destroy_until=NULL "
                                     "WHERE user_id = ?", (victim["user_id"],))
                    for tbl in ("buildings", "inventory", "army_units", "defense_tower", "machines",
                                "treasury", "bank_deposits", "loans", "user_pets", "pet_food",
                                "pyramids_stars", "user_angels", "pet"):
                        try:
                            await db.execute(f"DELETE FROM {tbl} WHERE user_id = ?", (victim["user_id"],))
                        except Exception:
                            pass  # جدول قدیمی ممکنه وجود نداشته باشه
                    await db.commit()
                    rg = random.randint(30000, 200000)   # V187: نرف اقتصادی (قبلاً 50K-600K)
                    rw = random.randint(30000, 400000)  # V187: نرف اقتصادی
                    u = await get_user(db, user_id)
                    if u:
                        await update_user(db, user_id, gold=u["gold"] + rg, wheat=u["wheat"] + rw)
                        await db.commit()
                    try:
                        # V193: ضدِ اسپمِ پیوی — ریستِ عزرائیل هم به گزارشِ روزانه می‌رود
                        await _notify(ctx, victim["user_id"],
                            "💀 <b>عزرائیل تو رو ریست کرد!</b>\n\n"
                            "😥 همه چیزت به صفر رسید! (منابع، سطح، لشکر، دستگاه‌ها، حیوان...)\n"
                            "💀 فرشته مرگ به سراغت اومد!\n\n"
                            "💡 /start بزن و از نو شروع کن!")
                    except:
                        pass
                    await _notify(ctx, user_id, f"💀 <b>عزرائیل ریست کرد!</b>\n\n🎯 کاربر: {esc(victim['first_name'])}\n💰 +{to_persian_num(rg)} طلا\n🌾 +{to_persian_num(rw)} گندم\n💡 عزرائیل ی کاربر رو کامل ریست کرد!")
            else:
                await _notify(ctx, user_id, "💀 <b>عزرائیل نتوانست!</b>\n\n😅 موفق نبود! 30٪ شانس داشت.")
        elif angel_type == "amir":
            # امیر: اطلاعات 3 کاربر
            async with db.execute("SELECT user_id, first_name, gold, wheat, hidden_id FROM users WHERE user_id != ? AND user_id != ? AND is_blocked = 0 AND is_frozen = 0 ORDER BY RANDOM() LIMIT 3", (user_id, ADMIN_ID)) as cur:
                targets = await cur.fetchall()
            total_reward = 0
            info_lines = []
            for t in targets:
                if random.random() < 0.40:  # 40% موفقیت
                    reward = random.randint(100, 300)
                    u = await get_user(db, user_id)
                    if u:
                        await update_user(db, user_id, gold=u["gold"] + reward)
                    total_reward += reward
                    # 5% احتمال آیدی مخفی اشتباه
                    hidden_id = t["hidden_id"] or "نامشخص"
                    if random.random() < 0.05:
                        hidden_id = f"اشتباه: {random.randint(10000, 99999)}"
                    info_lines.append(f"👤 {esc(t['first_name'])} - آیدی: <code>{t['user_id']}</code> - طلا: {format_big(t['gold'])} - مخفی: <code>{hidden_id}</code> - +{to_persian_num(reward)} طلا")
            if total_reward > 0:
                await db.commit()
                await _notify(ctx, user_id, f"🕵️ <b>فرشته امیر اطلاعات جمع کرد!</b>\n\n{''.join(info_lines)}\n\n💰 مجموع: +{to_persian_num(total_reward)} طلا\n💡 امیر 3 نفر رو بررسی کرد!")
            else:
                await _notify(ctx, user_id, "🕵️ <b>فرشته امیر اطلاعات جمع کرد!</b>\n\n😅 هیچ‌کدوم موفق نشد! 40٪ شانس داشت.")
        elif angel_type == "isa":
            # V122: عیسی فقط در پیوی شعار بده + شعارهای اختصاصی
            isa_slogans = [
                "🏛️ فرعون کبیر", "🕌 اللّٰه اکبر", "🕌 لا اله الا اللّٰه",
                "🗽 لا مسیح الا الفرح", "💪🏿 You can just leave",
                "🕍 پاپا و کلیسا معبد ماندگار", "🕊️ از خدا طلب بخشش میخوام",
                "💪🏿 ای مرد بلند شو وقت تلاشه",
            ]
            slogan = random.choice(isa_slogans)
            reward = random.randint(10, 50)
            u = await get_user(db, user_id)
            if u:
                await update_user(db, user_id, gold=u["gold"] + reward)
                await db.commit()
            # V193 (فرمان مالک): شعارِ عیسی دیگر پیویِ زنده نمی‌رود — در گزارشِ روزانهٔ ۱۲:۰۰
            # (قبلاً هر ۴ دقیقه یک پیامِ مستقیم می‌رفت و پیوی را اسپم می‌کرد!)
            await _notify(ctx, user_id,
                f"👼 <b>فرشته عیسی شعار داد:</b>\n\n💬 {slogan}\n💰 جایزه: {to_persian_num(reward)} طلا\n💡 عیسی شعارهایش را روزی یک‌بار گزارش می‌کند!")
        # به‌روزرسانی last_action
        await db.execute("UPDATE user_angels SET last_action = ?, total_actions = total_actions + 1 WHERE user_id = ?",
                         (now.isoformat(), user_id))
        await db.commit()
    except Exception as e:
        logger.error(f"_execute_angel_action error: {e}")
    finally:
        try:
            await db.close()
        except:
            pass


async def _notify_stop_law(ctx, angel, info, cap_min):
    """V235: اعلانِ زندهٔ استراحتِ اجباریِ فرشته — مستقیم و همیشه (مستثنی از «پیام‌هایِ فرشته‌ها»،
    چون کار باید برود دکمهٔ روشن‌کردن را بزند)"""
    user_id = angel["user_id"]
    name = info.get("name", "فرشته")
    emoji = info.get("emoji", "👼")
    text = (
        f"{emoji} <b>فرشته {name} خسته شد — قانونِ توقفِ ۲ ساعته!</b>\n\n"
        f"⏳ {to_persian_num(cap_min)} دقیقهٔ تمام بی‌وقفه کار کرد و طبقِ قانونِ فرعون، "
        f"بال‌هایش را برای استراحت زمین گذاشته 😌\n"
        f"💡 تا وقتی روشنش نکنی، دیگر خودکار کار نمی‌کند!\n"
        f"▶️ بات ← «فرشته» ← «شروع کن»\n\n"
        f"<i>«حتی فرشتگان هم نوبتِ استراحت دارند» — سنگ‌نوشتهٔ تختِ جمشید 🗿</i>"
    )
    try:
        await ctx.bot.send_message(int(user_id), text, parse_mode="HTML")
    except Exception as e:
        logger.debug(f"stop-law notify skip user {user_id}: {e}")


async def _notify(ctx, user_id, text):
    """ارسال پیام به کاربر
    V131: احترام به تنظیم «پیام‌های فرشته‌ها» — خاموش بودن، پیامی نمی‌رود"""
    try:
        from utils.helpers import user_setting_on
        if not await user_setting_on(user_id, "notif_angels"):
            return
    except Exception:
        pass
    try:
        # V187 (فرمان مالک): ارسال فوری حذف شد — گزارش‌ها در بافرِ روزانه می‌روند
        # و ساعت ۱۲:۰۰ در یک پیام تجمعی ارسال می‌شوند (کارِ ساعتی فرشته‌ها سرِ جایش است)
        from handlers.beyt import angel_report_buffer
        db = await get_db()
        await angel_report_buffer(db, user_id, text)
        await db.close()
    except Exception:
        pass


# V122: XP rewards برای هر فرشته
ANGEL_XP_REWARDS = {
    "isa":      {"min": 3,    "max": 9,    "no_xp_chance": 0.15},
    "eliya":    {"min": 9,    "max": 21,   "no_xp_chance": 0.17},
    "setareh":  {"min": 15,   "max": 30,   "no_xp_chance": 0.19},
    "fatemeh":  {"min": 23,   "max": 41,   "no_xp_chance": 0.21},
    "amir":     {"min": 36,   "max": 71,   "no_xp_chance": 0.25},
    "parham":   {"min": 45,   "max": 75,   "no_xp_chance": 0.29},
    "taichi":   {"min": 60,   "max": 145,  "no_xp_chance": 0.33},
    "mehdi":    {"min": 80,   "max": 159,  "no_xp_chance": 0.35},
    "raha":     {"min": 111,  "max": 200,  "no_xp_chance": 0.37},
    "artin":    {"min": 142,  "max": 224,  "no_xp_chance": 0.39},
    "jibrail":  {"min": 300,  "max": 700,  "no_xp_chance": 0.44},
    "azrail":   {"min": 600,  "max": 1500, "no_xp_chance": 0.55},
}


async def _try_angel_xp(ctx, db, user_id, angel_type):
    """V122: تلاش برای دادن XP به مالک فرشته"""
    try:
        xp_info = ANGEL_XP_REWARDS.get(angel_type)
        if not xp_info:
            return
        # بررسی احتمال ندادن XP
        if random.random() < xp_info["no_xp_chance"]:
            return  # XP نمی‌ده
        xp_amount = random.randint(xp_info["min"], xp_info["max"])
        from db import add_player_xp
        new_level, leveled_up, _ = await add_player_xp(db, user_id, xp_amount)
        await db.commit()
        angel_name = ANGELS.get(angel_type, {}).get("name", "فرشته")
        # V193 (فرمان مالک): XPِ فرشته‌ها هم پیویِ زنده نمی‌رود — در گزارشِ روزانهٔ ۱۲:۰۰
        await _notify(ctx, user_id,
            f"⭐ <b>{angel_name} بهت XP داد!</b>\n\n+{to_persian_num(xp_amount)} XP")
        if leveled_up:
            try:
                from handlers.v95_features import send_level_up_notification
                class FakeCtx:
                    def __init__(self, bot):
                        self.bot = bot
                fake_ctx = FakeCtx(ctx.bot)
                await send_level_up_notification(fake_ctx, user_id, new_level, 0)
            except:
                pass
    except Exception as e:
        logger.error(f"_try_angel_xp error: {e}")
