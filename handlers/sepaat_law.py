"""
قانون سپات — V136 (بخش ۱۸ پرامپت حکومت)
=====================================================
از سطح ۶ به بعد، کاربر بی‌قبیله قفل می‌شود:
❌ همه دستورات و دکمه‌های اینلاین (به‌جز clan_*) و هر چیزی که درآمد دارد
✅ پیام‌های متنی عادی، /start /clan /help /commands /rules /ping، callbackهای clan_*
مهلت و جریمه ندارد — قفل مطلق. عضو شد → آزاد؛ خارج شد → دوباره قفل.
ترتیب چک‌ها (بخش ۲۵): مسدودیت → سپات → زندان/فریز → سطح دستور
"""
import asyncio
import logging
from datetime import datetime, timezone
from telegram import Update
from telegram.ext import ContextTypes
from db import get_db, is_user_in_clan
from utils.keyboards import IKB, KB, COLOR_GREEN, COLOR_BLUE
from utils.helpers import to_persian_num, esc

logger = logging.getLogger(__name__)


async def _send_lock_auto_delete(bot, chat_id, text, kb=None, reply_to=None):
    """V148 (فرمان مالک): پیام «قانون سپات فعال شد» ۱ دقیقه بعد خودکار پاک می‌شود —
    تا گروه اسپم نشه."""
    try:
        # V149: reply_to فقط وقتی واقعاً هست فرستاده می‌شود (کوارگ خالی = رفتار ریپلای ناخواسته)
        kw = {"reply_markup": kb, "parse_mode": "HTML"}
        if reply_to:
            kw["reply_to_message_id"] = reply_to
        msg = await bot.send_message(chat_id, text, **kw)
        async def _del():
            await asyncio.sleep(60)
            try:
                await msg.delete()
            except Exception:
                pass
        asyncio.create_task(_del())
    except Exception as e:
        logger.debug(f"sepaat lock send skip: {e}")


def _now():
    return datetime.now(timezone.utc)


# دستورات آزاد در قانون سپات
SEPAAT_ALLOWED_COMMANDS = {"start", "clan", "help", "commands", "rules", "ping",
                           # V142: سایه‌های نیل — بازی جمعی کل امپراتوری، بدون قید سپات
                           "find", "shadow", "shadow_chat", "shadow_admin", "shadow_reset"}
# callbackهای آزاد (clan_* همه آزاد + چند منوی عمومی که درآمد ندارند)
SEPAAT_ALLOWED_CALLBACK_EXACT = {"main_menu", "close_menu", "help", "rules", "commands", "clan_menu",
                                 "shadow_info", "find_panel",
                                 "miniapp_wait"}  # V160: دکمهٔ مینی‌اپ برگشت (فرمان مالک)
SEPAAT_ALLOWED_CALLBACK_PREFIX = ("clan_", "shadow_", "find_", "erace_", "hunt_menu",
                                  "eshop_", "einv", "erd_", "estk_", "estkm_", "eload_", "esh_", "eshadow_", "etl_",
                                  # V149: پیشوندهای موج چهارم
                                  "etitle_", "eevo_",
                                  # V178: eend_/apoc_ (آخر زمان فرعون) با خودش حذف شدند
                                  "eg_", "esh_evt_", "esh_mouth_", "esh_attack", "esh_warn", "esh_tithe",
                                  "esh_fakeclue", "esh_chat_", "esh_powers_menu", "noop_eg", "esh_mask",
                                  # V155: تابوت/انبار خون خون‌آشام + اجبار + وکالت
                                  "esleep_", "eblood_", "ecompel_",
                                  # V163: کارت بانکی امپراتوری
                                  "card_")

SEPAAT_ALLOWED_CALLBACK_PREFIX = ("clan_", "shadow_", "find_", "erace_", "hunt_menu",
                                  # V181: سیستم‌های پورت‌شده از جاویدان (موجودیت/باغ/شکار/خون/اجبار)
                                  "eg_", "noop_eg", "entity_", "mortal_lb",
                                  "esleep_", "eblood_", "ecompel_",
                                  # V163: کارت بانکی امپراتوری
                                  "card_")

# V141-FIX: ضد اسپم پیام قفل — هر کاربر حداکثر هر ۶۰ ثانیه یک پیام قفل در چت
# (قبلاً هر کلیک دکمهٔ مسدود یک پیام جدید می‌ساخت = اسپم)
_LOCK_MSG_COOLDOWN = {}
SEPAAT_LOCK_MSG_COOLDOWN_SEC = 60


def _lock_msg_allowed(user_id):
    now = _now().timestamp()
    last = _LOCK_MSG_COOLDOWN.get(user_id, 0)
    if now - last < SEPAAT_LOCK_MSG_COOLDOWN_SEC:
        return False
    _LOCK_MSG_COOLDOWN[user_id] = now
    # جلوگیری از رشد بی‌نهایت دیکشنری (مقیاس ۱۰۰ هزار کاربر)
    if len(_LOCK_MSG_COOLDOWN) > 20000:
        cutoff = now - SEPAAT_LOCK_MSG_COOLDOWN_SEC * 2
        stale = [k for k, v in _LOCK_MSG_COOLDOWN.items() if v < cutoff]
        for k in stale:
            _LOCK_MSG_COOLDOWN.pop(k, None)
    return True


def sepaat_lock_msg(level):
    return (
        "╔══════════════════════════╗\n"
        "║   📜  قانون سپات فعال شد  📜   ║\n"
        "╚══════════════════════════╝\n\n"
        "𓂀 ای فرعون، تو از سطح ۶ گذشتی.\n"
        "در مصر باستان، هیچ مصری بدون سپات نبود.\n\n"
        "🔒 برای ادامه:\n"
        "🅰️ عضو یه قبیله بشی\n"
        "🅱️ یا خودت بسازی\n\n"
        f"📊 سطح فعلی تو: {to_persian_num(level)}\n"
        "⚖️ این قفل مطلق است — مهلت و جریمه ندارد."
    )


def sepaat_lock_kb():
    # V153 (فرمان مالک): «دیدن قبیله‌ها» = لیست واقعی قبایل (۳۰تایی با آیدی عددی) — عضویت راحت بدون گیج‌شدن
    return KB([
        [IKB("🏰 دیدن قبیله ها", "clan_browse", COLOR_GREEN),
         IKB("🏗️ ساخت قبیله", "clan_create", COLOR_GREEN)],
        [IKB("ℹ️ قانون سپات چیست؟", "clan_info", COLOR_BLUE)],
    ])


async def check_sepaat_user(db, user_id, level):
    """هستهٔ چک سپات: برمی‌گرداند True اگر باید قفل شود"""
    if level is None or level < 6:
        return False
    # V141-FIX: ادمین کل (ADMIN_ID) همیشه آزاد — چک مستقیم + پرچم is_admin
    try:
        from config import ADMIN_ID
        if user_id == ADMIN_ID:
            return False
    except Exception:
        pass
    # ادمین‌ها همیشه آزاد
    try:
        u = None
        from db import get_user
        u = await get_user(db, user_id)
        if u and u.get("is_admin"):
            return False
    except Exception:
        pass
    try:
        return not await is_user_in_clan(db, user_id)
    except Exception as e:
        logger.error(f"sepaat check error: {e}")
        return False


async def get_clanless_level(db, user_id):
    """سطح کاربر بی‌قبیله (برای چک سپات) — None یعنی عضو است/خطا"""
    from db import get_user, is_user_in_clan
    try:
        # V141-FIX: ادمین کل همیشه آزاد (بدون وابستگی به پرچم is_admin در دیتابیس)
        from config import ADMIN_ID
        if user_id == ADMIN_ID:
            return None
        if await is_user_in_clan(db, user_id):
            return None
        u = await get_user(db, user_id)
        if not u:
            return None
        if u.get("is_admin"):
            return None
        from db import get_player_level_safe
        return get_player_level_safe(u, user_id)
    except Exception as e:
        logger.error(f"get_clanless_level error: {e}")
        return None


async def sepaat_gate_callback(update, ctx, user_id):
    """چک سپات برای callbackها — True اگر مسدود شد (پیام قفل هم می‌فرستد)"""
    db = await get_db()
    try:
        level = await get_clanless_level(db, user_id)
        if level is None or level < 6:
            return False
        q = update.callback_query
        # ثبت وضعیت سپات
        await db.execute(
            "INSERT INTO clan_citizenship_law (user_id, reached_level_6_at, status, notes) "
            "VALUES (?, ?, 'locked', 'callback_gate') "
            "ON CONFLICT(user_id) DO UPDATE SET status = 'locked'",
            (user_id, _now().isoformat()))
        await db.commit()
        try:
            await q.answer("📜 قانون سپات: اول عضو قبیله شو!", show_alert=True)
        except Exception:
            pass
        # V141-FIX (باگ «بات به خودش جواب میده»): پیام قفل حالا «مستقل» فرستاده می‌شود.
        # قبلاً q.message.reply_text بود که یعنی ریپلای روی «پیام خودِ بات» (همان پیامی
        # که دکمه رویش بود) — عجیب و اسپمی! حالا پیام مستقل + حداکثر یک بار در ۶۰ ثانیه.
        # V148: + حذف خودکار بعد از ۱ دقیقه (فرمان مالک: گروه اسپم نشود)
        chat = update.effective_chat
        if chat and _lock_msg_allowed(user_id):
            # V149-FIX: نام کیبورد «kb» است نه reply_markup (ریشهٔ TypeError کنسول)
            await _send_lock_auto_delete(ctx.bot, chat.id, sepaat_lock_msg(level),
                                         kb=sepaat_lock_kb())
        return True
    finally:
        await db.close()


async def sepaat_gate_command(update, ctx, user_id, cmd):
    """چک سپات برای دستورات — True اگر مسدود شد"""
    if cmd in SEPAAT_ALLOWED_COMMANDS:
        return False
    db = await get_db()
    try:
        level = await get_clanless_level(db, user_id)
        if level is None or level < 6:
            return False
        await db.execute(
            "INSERT INTO clan_citizenship_law (user_id, reached_level_6_at, status, notes) "
            "VALUES (?, ?, 'locked', 'command_gate') "
            "ON CONFLICT(user_id) DO UPDATE SET status = 'locked'",
            (user_id, _now().isoformat()))
        await db.commit()
        # V148: حذف خودکار بعد از ۱ دقیقه (فرمان مالک)
        await _send_lock_auto_delete(ctx.bot, update.effective_chat.id, sepaat_lock_msg(level),
                                     kb=sepaat_lock_kb(), reply_to=update.message.message_id)
        return True
    finally:
        await db.close()


async def sepaat_unlocked_member(db, user_id):
    """عضو شد → آزاد (ثبت unlock)"""
    try:
        await db.execute(
            "INSERT INTO clan_citizenship_law (user_id, reached_level_6_at, status, unlocked_at, notes) "
            "VALUES (?, ?, 'unlocked', ?, 'joined_clan') "
            "ON CONFLICT(user_id) DO UPDATE SET status = 'unlocked', unlocked_at = ?",
            (user_id, _now().isoformat(), _now().isoformat(), _now().isoformat()))
        await db.commit()
    except Exception as e:
        logger.debug(f"sepaat_unlocked_member: {e}")
