"""
V142: سایه‌های نیل — سیستم شکار (بخش ۱۳)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
/find <آیدی عددی>
✅ موفق: جایزهٔ بر اساس روز + لقب «شکارچی» (۷ روز) + اعلام عمومی
❌ ناموفق: -۱M طلا + لقب «خرسوار» (۳ روز) + حداکثر ۳ اتهام در هفته
۳ اشتباه: ۲۴ ساعت محرومیت + ۵۰۰K جریمهٔ اضافه
"""
import logging
from datetime import timedelta

from telegram import Update
from telegram.ext import ContextTypes

import shadow_db as sdb
from shadow_db import (fmt_gold, now_utc, parse_iso, day_num_for_week,
                       SHADOW_HUNTER_REWARDS, SHADOW_HUNT_FAIL_GOLD,
                       SHADOW_HUNT_FAIL_FINE, SHADOW_HUNT_FAIL_LIMIT,
                       SHADOW_HUNT_BAN_HOURS)
from config import ADMIN_ID
from db import get_db, get_user, update_user
from utils.helpers import to_persian_num, esc
from utils.keyboards import KB, IKB, back_button, COLOR_BLUE, COLOR_GREEN, COLOR_RED
from handlers.common import respond
from handlers.shadows import expose_shadow, announce_all_groups, rw

logger = logging.getLogger(__name__)


async def _ban_until(db, user_id):
    raw = await sdb.get_ssetting(db, f"findban_{user_id}")
    return parse_iso(raw) if raw else None


async def _wrong_count(db, week_id, hunter_id):
    try:
        async with db.execute(
            "SELECT COUNT(*) c FROM shadow_findings WHERE week_id = ? AND hunter_id = ? AND found = 0",
            (week_id, hunter_id)
        ) as cur:
            return (await cur.fetchone())["c"]
    except Exception as e:
        logger.error(f"wrong_count: {e}")
        return 0


async def cmd_find(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/find آیدی_عددی — اتهام زدن به یک کاربر"""
    user = update.effective_user
    args = (ctx.args or []) if hasattr(ctx, "args") else []
    db = await get_db()
    try:
        week = await sdb.get_active_week(db)
        if not week:
            await respond(update, ctx,
                          "🌙 <b>سایه‌های نیل</b>\n\nفعلاً هفتهٔ شکار فعال نیست!\n"
                          "هر شنبه ۰۰:۰۰ سایه‌های جدید انتخاب می‌شوند.", None)
            return
        # محرومیت؟
        ban = await _ban_until(db, user.id)
        if ban and now_utc() < ban:
            hours = max(1, int((ban - now_utc()).total_seconds() // 3600))
            await respond(update, ctx,
                          f"⛔ <b>تو محرومی!</b>\n\n{to_persian_num(hours)} ساعت دیگر آزاد می‌شوی.\n"
                          "💀 سه اتهام اشتباه در یک هفته = محرومیت!", None)
            return
        # سایه‌ها نمی‌توانند شکار کنند (تضاد منافع!)
        member = await sdb.get_shadow_member(db, week["week_id"], user.id)
        if member and member.get("status") == "active":
            await respond(update, ctx,
                          "🎭 <b>خودت سایه‌ای!</b>\n\n"
                          "سایه‌ها نمی‌توانند شکارچی باشند — تضاد منافع است 😏", None)
            return
        if not args:
            await respond(update, ctx, _find_guide(db, week), _find_kb(), is_important=True)
            return
        # چک معتبر بودن آیدی
        raw = args[0].strip().lstrip("@")
        try:
            target_id = int(raw)
        except ValueError:
            await respond(update, ctx,
                          "❌ <b>آیدی نامعتبر!</b>\n\nفرمت درست: <code>/find 123456789</code>\n"
                          "(آیدی عددی تلگرام — نه یوزرنیم)", None)
            return
        if target_id == user.id:
            await respond(update, ctx,
                          "🤭 <b>به خودت اتهام نمی‌زنی!</b>\n"
                          "(مگر اینکه شب‌ها جلوی آینه حرف بزنی)", None)
            return
        if target_id == ADMIN_ID:
            await respond(update, ctx,
                          "👑 <b>فرعون اعظم سایه نیست!</b>\n"
                          "او فقط ناظر است... فکر می‌کنم 😏", None)
            return
        target = await get_user(db, target_id)
        if not target:
            await respond(update, ctx,
                          "❌ <b>این کاربر در امپراتوری ثبت نشده!</b>\n\n"
                          "💡 آیدی عددی را از پروفایلش بگیر: ریپلای روی پیامش با «پروفایل فرعون»", None)
            return
        # 🎯 چک اتهام — آیا واقعاً سایه است؟
        t_member = await sdb.get_shadow_member(db, week["week_id"], target_id)
        if t_member and t_member.get("status") == "active":
            await _hunt_success(update, ctx, db, week, user, target, t_member)
        else:
            await _hunt_fail(update, ctx, db, week, user, target)
    finally:
        await db.close()


def _find_guide(db, week):
    day = day_num_for_week(week)
    try:
        reward = fmt_gold(SHADOW_HUNTER_REWARDS.get(day, SHADOW_HUNTER_REWARDS[7]))
    except Exception:
        reward = "؟"
    return (
        "🎯 <b>شکار سایه‌ها</b> 🌙\n\n"
        f"📌 دستور: <code>/find آیدی_عددی</code>\n"
        f"📅 روز {to_persian_num(day)} — جایزهٔ امروز: <b>{reward}</b> طلا\n\n"
        f"✅ درست → جایزه + لقب «شکارچی» (۷ روز)\n"
        f"❌ اشتباه → {fmt_gold(SHADOW_HUNT_FAIL_GOLD)} طلا جریمه + لقب «خرسوار»\n"
        f"💀 ۳ اشتباه → {to_persian_num(SHADOW_HUNT_BAN_HOURS)} ساعت محرومیت + "
        f"{fmt_gold(SHADOW_HUNT_FAIL_FINE)} جریمهٔ اضافه\n\n"
        "💡 سرنخ‌های روزانه (ساعت ۱۲:۰۰ در گروه‌ها) را دنبال کن!\n"
        "🔍 پروفایل مشکوک‌ها را با ریپلای «پروفایل فرعون» ببین."
    )


def _find_kb():
    return KB([
        [IKB("ℹ️ راهنمای کامل بازی", "shadow_info", COLOR_BLUE)],
        [IKB("🔙 بستن", "close_menu", None)],
    ])


async def _hunt_success(update, ctx, db, week, hunter_user, target_user, t_member):
    week_id = week["week_id"]
    day = day_num_for_week(week)
    hunter_id = hunter_user.id
    reward = await rw(db, SHADOW_HUNTER_REWARDS.get(day, SHADOW_HUNTER_REWARDS[7]))
    try:
        await db.execute("UPDATE users SET gold = gold + ? WHERE user_id = ?", (reward, hunter_id))
        await db.execute(
            "INSERT INTO shadow_findings (week_id, hunter_id, target_id, day_num, reward, found, found_at) "
            "VALUES (?, ?, ?, ?, ?, 1, ?)",
            (week_id, hunter_id, target_user["user_id"], day, reward, now_utc().isoformat())
        )
        await db.commit()
    except Exception as e:
        logger.error(f"hunt success db: {e}", exc_info=True)
        await respond(update, ctx, "❌ خطا در ثبت شکار!", None)
        return
    await sdb.grant_title(db, hunter_id, "شکارچی", "🎯", 7, f"شکار سایه در روز {day}")
    # اعلام عمومی + تسویه سایه (کسر کیسه و ...)
    await expose_shadow(
        ctx, db, week, t_member,
        hunter_id=hunter_id,
        hunter_name=hunter_user.first_name or "",
        via_admin=False,
    )
    # پاسخ شخصی به شکارچی
    text = (
        "🎉🩸 <b>شکار موفق!</b> 🩸🎉\n\n"
        f"🎭 حدست درست بود! «{esc(t_member['alias'])}» واقعاً سایه بود!\n"
        f"💰 جایزهٔ روز {to_persian_num(day)}: <b>+{fmt_gold(reward)} طلا</b>\n"
        "🎯 لقب «شکارچی» (۷ روز) گرفتی!\n\n"
        "👏 فرعون اعظم به تو افتخار می‌کند!"
    )
    await respond(update, ctx, text, None, is_important=True)
    logger.info(f"SHADOW HUNT: hunter={hunter_id} caught shadow {target_user['user_id']} "
                f"({t_member['alias']}) day={day} reward={reward}")


async def _hunt_fail(update, ctx, db, week, hunter_user, target_user):
    week_id = week["week_id"]
    day = day_num_for_week(week)
    hunter_id = hunter_user.id
    try:
        await db.execute("UPDATE users SET gold = MAX(0, gold - ?) WHERE user_id = ?",
                         (SHADOW_HUNT_FAIL_GOLD, hunter_id))
        await db.execute(
            "INSERT INTO shadow_findings (week_id, hunter_id, target_id, day_num, reward, found, found_at) "
            "VALUES (?, ?, ?, ?, ?, 0, ?)",
            (week_id, hunter_id, target_user["user_id"], day, -SHADOW_HUNT_FAIL_GOLD,
             now_utc().isoformat())
        )
        await db.commit()
    except Exception as e:
        logger.error(f"hunt fail db: {e}", exc_info=True)
    wrong = await _wrong_count(db, week_id, hunter_id)
    await sdb.grant_title(db, hunter_id, "خرسوار", "🐻", 3, "اتهام اشتباه")
    extra = ""
    if wrong >= SHADOW_HUNT_FAIL_LIMIT and (wrong % SHADOW_HUNT_FAIL_LIMIT == 0):
        # ۳مین (و هر ۳ اشتباه بعدی): محرومیت + جریمهٔ اضافه
        ban_until = now_utc() + timedelta(hours=SHADOW_HUNT_BAN_HOURS)
        await sdb.set_ssetting(db, f"findban_{hunter_id}", ban_until.isoformat())
        try:
            await db.execute("UPDATE users SET gold = MAX(0, gold - ?) WHERE user_id = ?",
                             (SHADOW_HUNT_FAIL_FINE, hunter_id))
            await db.commit()
        except Exception:
            pass
        extra = (
            f"\n\n💀 <b>۳ اتهام اشتباه!</b>\n"
            f"⛔ {to_persian_num(SHADOW_HUNT_BAN_HOURS)} ساعت محرومیت + "
            f"{fmt_gold(SHADOW_HUNT_FAIL_FINE)} طلا جریمهٔ اضافه!"
        )
    remain = SHADOW_HUNT_FAIL_LIMIT - (wrong % SHADOW_HUNT_FAIL_LIMIT)
    text = (
        "🐻❌ <b>اتهام اشتباه!</b>\n\n"
        f"«{esc(target_user.get('first_name') or 'او')}» سایه نبود!\n"
        f"💸 جریمه: <b>-{fmt_gold(SHADOW_HUNT_FAIL_GOLD)} طلا</b>\n"
        "🎭 لقب «خرسوار» (۳ روز) گرفتی!\n"
        f"⚠️ اتهام‌های باقی‌مانده تا محرومیت: {to_persian_num(remain)}"
        + extra
    )
    await respond(update, ctx, text, None, is_important=True)


async def find_panel_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    db = await get_db()
    try:
        week = await sdb.get_active_week(db)
        if not week:
            await respond(update, ctx, "🌙 فعلاً هفتهٔ شکار فعال نیست.", None)
            return
        await respond(update, ctx, _find_guide(db, week), _find_kb(), is_important=True)
    finally:
        await db.close()


async def find_confirm_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """برای سازگاری — همان راهنما"""
    await find_panel_callback(update, ctx)


async def find_cancel_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await respond(update, ctx, "🎯 شکار لغو شد.", None)
