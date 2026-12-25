"""
سیستم شعار - فقط در گروه‌ها کار می‌کنه
هر ساعت یک بار می‌تونه شعار بده و 10 طلا + 50 گندم بگیره
"""
import logging
from telegram import Update
from telegram.ext import ContextTypes
from db import (get_db, ensure_user, get_user, update_user, check_slogan_cooldown,
                record_slogan, VALID_SLOGANS, SLOGAN_COOLDOWN_HOURS,
                SLOGAN_COOLDOWN_MINUTES,  # V141-FIX: import جامان بود و هر شعار موفق NameError می‌داد!
                SLOGAN_REWARD_GOLD, SLOGAN_REWARD_WHEAT)
from utils.helpers import touch_user, to_persian_num, esc
from utils.keyboards import back_button
from handlers.common import respond

logger = logging.getLogger(__name__)


def _fmt_hms(seconds):
    """V139: زمان به شکل ساعت:دقیقه:ثانیه با ارقام فارسی — مثال: ۰۰:۰۴:۰۰"""
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    # اول با ارقام لاتین pad می‌کنیم، بعد یکجا به ارقام فارسی ترجمه می‌شود
    raw = f"{h:02d}:{m:02d}:{s:02d}"
    return raw.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


async def slogan_info_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش اطلاعات شعار"""
    user = update.effective_user
    chat = update.effective_chat
    text = (
        "📢 <b>سیستم شعار فرعون</b> 📢\n\n"
        "🏛️ ای فرعون! با گفتن شعار، جایزه بگیر!\n\n"
        "📋 <b>شعارهای مجاز:</b>\n"
    )
    for s in VALID_SLOGANS:
        text += f"• <code>{esc(s)}</code>\n"
    text += (
        f"\n💰 <b>جایزه هر شعار:</b> {to_persian_num(SLOGAN_REWARD_GOLD)} طلا + {to_persian_num(SLOGAN_REWARD_WHEAT)} گندم\n"
        f"⏳ <b>کوچ‌دان:</b> هر {to_persian_num(SLOGAN_COOLDOWN_HOURS)} ساعت یک بار\n"
        f"📍 <b>فقط در گروه:</b> بله\n\n"
        "💡 برای گفتن شعار، مستقیم شعار رو توی گروه بفرست (بدون دستور)."
    )
    await respond(update, ctx, text, back_button("main_menu"), is_important=True)


async def check_slogan_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """بررسی اینکه آیا پیام کاربر یکی از شعارهاست - فقط در گروه"""
    try:
        user = update.effective_user
        chat = update.effective_chat
        if not user or not chat:
            return False
        # فقط در گروه
        if chat.type not in ("group", "supergroup"):
            return False
        # V92: چک update.message
        if not update.message:
            return False
        text = (update.message.text or "").strip()
        if not text:
            return False
        # بررسی اینکه آیا یکی از شعارهاست
        matched = None
        for s in VALID_SLOGANS:
            if text == s or text.replace("‌", "") == s.replace("‌", ""):
                matched = s
                break
        if not matched:
            return False
        # بررسی کوچ‌دان
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        can_say, remaining = await check_slogan_cooldown(db, user.id)
        if not can_say:
            # V95: نمایش زمان باقی‌مانده — V139: فرمت ساعت:دقیقه:ثانیه
            await db.close()
            try:
                await update.message.reply_text(
                    f"⏳ <b>صبر کن رفیق!</b>\n\n"
                    f"📢 شما همین الان شعار دادی!\n"
                    f"⏰ زمان باقی‌مانده: <b>{_fmt_hms(remaining)}</b>",
                    parse_mode="HTML"
                )
            except:
                pass
            return True
        # ثبت شعار و اهدای جایزه
        success, msg = await record_slogan(db, user.id, chat.id, matched)
        await db.close()
        if success:
            # V141-FIX (باگ «بات جواب شعار رو نمی‌ده»): اول جواب ساخته و ارسال می‌شود؛
            # بعد افکت‌ها (XP/شمارنده) در try جدا اجرا می‌شوند — حتی اگر افکت خطا بخورد،
            # کاربر «همیشه» جواب شعارش را می‌بیند. قبلاً NameError کل پاسخ را خاموش می‌کرد.
            import random as _rnd
            name = esc(user.first_name)
            # V139: فرمت دقیق درخواستی مالک — خط خالی قبل از جایزه + شمارش واقعی تا شعار بعدی
            # ⏳ بعدی: ساعت:دقیقه:ثانیه (مثال: ۰۰:۰۴:۰۰)
            next_in = _fmt_hms(SLOGAN_COOLDOWN_MINUTES * 60)
            reward_line = (f"🎉 🪙 +{to_persian_num(SLOGAN_REWARD_GOLD)} طلا | "
                           f"🌾 +{to_persian_num(SLOGAN_REWARD_WHEAT)} گندم")
            responses = [
                f"بنازم {name}! دمت گرم مشتی 🤭\n📢 شعار دادی:\n📝 <code>{esc(matched)}</code>\n\n{reward_line}\n⏳ بعدی: {next_in}",
                f"عشقی {name}! سردار شعاری 😎\n📢 شعار دادی:\n📝 <code>{esc(matched)}</code>\n\n{reward_line}\n⏳ بعدی: {next_in}",
                f"حال فرعون رو خوب کردی {name}! بزرگ مایی 🤙\n📢 شعار دادی:\n📝 <code>{esc(matched)}</code>\n\n{reward_line}\n⏳ بعدی: {next_in}",
                f"مشتی {name}! دمت گرم 🫡\n📢 شعار دادی:\n📝 <code>{esc(matched)}</code>\n\n{reward_line}\n⏳ بعدی: {next_in}",
                f"آفرین {name}! عشقی 😌\n📢 شعار دادی:\n📝 <code>{esc(matched)}</code>\n\n{reward_line}\n⏳ بعدی: {next_in}",
            ]
            reply_text = _rnd.choice(responses)
            try:
                await update.message.reply_text(reply_text, parse_mode="HTML")
            except:
                pass
            # XP و شمارندهٔ شعار — جدا از پاسخ (خطای این بخش دیگر جواب را خاموش نمی‌کند)
            try:
                db2 = await get_db()
                from db import add_player_xp
                # V109: XP شعار = 10 + 5*سطح
                from db import get_player_level_safe
                plevel = get_player_level_safe(u, user.id)
                slogan_xp = 10 + 5 * plevel
                new_level, leveled_up, levels_gained = await add_player_xp(db2, user.id, slogan_xp)
                if leveled_up:
                    # V100: فرمت جدید سطح بالا
                    from handlers.v95_features import send_level_up_notification
                    u_updated = await get_user(db2, user.id)
                    total_xp = u_updated.get("level_xp", 0) if u_updated else 0
                    await send_level_up_notification(ctx, user.id, new_level, total_xp)
                await db2.execute(
                    "UPDATE users SET total_slogans = total_slogans + 1 WHERE user_id = ?",
                    (user.id,)
                )
                await db2.commit()
                await db2.close()
            except Exception as e:
                logger.error(f"XP add for slogan error: {e}")
        return True
    except Exception as e:
        logger.error(f"check_slogan_message error: {e}", exc_info=True)
        return False
