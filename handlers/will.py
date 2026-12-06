"""
V105: سیستم وصیت‌نامه فرعونی کامل
- نوشتن وصیت عمومی یا خصوصی با رمز
- ویرایش، حذف، تغییر رمز
- مشاهده وصیت خود و دیگران (با ریپلای)
- پشتیبانی از HTML (با پاک‌سازی)
- تایم‌اوت 1 دقیقه برای وارد کردن رمز
- هش SHA256 رمزها
"""
import logging, hashlib, asyncio
from datetime import datetime, timezone, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import get_db, get_user, ensure_user, update_user
from utils.helpers import touch_user, to_persian_num, esc, send_typing_action
from utils.keyboards import (IKB, COLOR_GREEN, COLOR_BLUE, COLOR_RED, COLOR_YELLOW, COLOR_GRAY,
                              safe_edit_or_reply, back_button)
from config import ADMIN_ID
from handlers.common import respond, safe_reply
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)

# تگ‌های HTML مجاز برای وصیت
# V106: کاربر خواسته همه تگ‌ها پشتیبانی بشن - پس هیچ محدودیتی نمی‌ذاریم
ALLOWED_TAGS = []  # خالی = همه تگ‌ها مجاز
ALLOWED_ATTRS = {}

# وضعیت‌های وارد کردن رمز در حافظه
# شکل: {user_id: {"type": "view_own"/"view_other"/"change_pwd", "target_id": int, "started_at": datetime, "job_name": str, "origin_chat_id": int}}
PASSWORD_PROMPTS = {}


def sanitize_html(text):
    """V124-FIX (امنیت): از V106 این تابع کاملاً no-op شده بود و حتی تگ <script>
    هم از وصیت عبور می‌کرد و بعد با parse_mode="HTML" رندر می‌شد!
    الان فقط تگ‌های امن تلگرام مجازند؛ بقیه‌ی تگ‌ها escape میشن."""
    from utils.helpers import sanitize_user_html
    return sanitize_user_html(text)


def hash_password(password):
    """هش کردن رمز با SHA256"""
    return hashlib.sha256(password.encode('utf-8')).hexdigest()


def validate_password(password):
    """اعتبارسنجی رمز - 4 تا 20 کاراکتر"""
    if not password or len(password) < 4 or len(password) > 20:
        return False
    return True


def validate_content(content):
    """اعتبارسنجی متن وصیت - 5 تا 5000 کاراکتر"""
    if not content or len(content.strip()) < 5 or len(content) > 5000:
        return False
    return True


# ==================== توابع دیتابیس ====================

async def get_will(db, user_id):
    """دریافت وصیت کاربر"""
    async with db.execute("SELECT * FROM wills WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
    if row:
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))
    return None


async def save_will(db, user_id, content, is_public, password=None):
    """ذخیره وصیت (نوشتن یا ویرایش)"""
    now = datetime.now(timezone.utc).isoformat()
    sanitized = sanitize_html(content)
    pwd_hash = hash_password(password) if password else None
    # بررسی وجود وصیت قبلی
    existing = await get_will(db, user_id)
    if existing:
        await db.execute(
            "UPDATE wills SET content = ?, updated_at = ?, is_public = ?, password = ? WHERE user_id = ?",
            (sanitized, now, 1 if is_public else 0, pwd_hash, user_id)
        )
    else:
        await db.execute(
            "INSERT INTO wills (user_id, content, updated_at, is_public, password) VALUES (?, ?, ?, ?, ?)",
            (user_id, sanitized, now, 1 if is_public else 0, pwd_hash)
        )
    await db.commit()


async def delete_will(db, user_id):
    """حذف وصیت"""
    await db.execute("DELETE FROM wills WHERE user_id = ?", (user_id,))
    await db.commit()


# ==================== توابع منو ====================

async def cmd_will_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی اصلی وصیت‌نامه"""
    try:
        user = update.effective_user
        db = await get_db()
        await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        will = await get_will(db, user.id)
        await db.close()
        if will:
            # وصیت دارد
            status_text = "🌐 عمومی" if will["is_public"] else "🔒 خصوصی با رمز"
            from utils.helpers import fa_datetime
            updated = fa_datetime(will["updated_at"])  # V196: شمسیِ تهران
            text = (
                "📜 <b>وصیت‌نامه فرعونی</b>\n\n"
                f"📊 وضعیت: {status_text}\n"
                f"📅 آخرین به‌روزرسانی: <code>{to_persian_num(updated)}</code>\n\n"
                "👇 یکی از گزینه‌ها رو انتخاب کن:"
            )
            # V106: شبکه 2×2
            pwd_btn = IKB("🔑 تغییر رمز", "will_change_pwd", COLOR_BLUE) if not will["is_public"] \
                else IKB("🔒 تبدیل به خصوصی", "will_convert_private", COLOR_BLUE)  # V195: بدونِ بازنویسی
            kb = KB([
                [IKB("👁️ وصیت من", "will_view_own", COLOR_GREEN),
                 IKB("✏️ ویرایش وصیت", "will_write", COLOR_YELLOW)],
                [pwd_btn,
                 IKB("🗑️ حذف وصیت", "will_delete_confirm", COLOR_RED)],
                [IKB("🔙", "main_menu", COLOR_BLUE)],
            ])
        else:
            # وصیت ندارد
            text = (
                "📜 <b>وصیت‌نامه فرعونی</b>\n\n"
                "❌ شما هنوز وصیتی ننوشته‌اید!\n\n"
                "💡 با وصیت‌نامه می‌تونی یک متن شخصی با HTML بنویسی که بعداً بقیه ببینن (عمومی) "
                "یا با رمز محافظت بشه (خصوصی).\n\n"
                "📝 برای شروع، روی «نوشتن وصیت» بزن!"
            )
            kb = KB([
                [IKB("✍️ نوشتن وصیت", "will_write", COLOR_GREEN)],
                [IKB("🔙", "main_menu", COLOR_BLUE)],
            ])
        await respond(update, ctx, text, kb)
    except Exception as e:
        logger.error(f"cmd_will_menu error: {e}", exc_info=True)


async def will_write_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """شروع نوشتن/ویرایش وصیت"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        will = await get_will(db, user_id)
        await db.close()
        # تنظیم ADMIN_OPS برای دریافت متن
        from handlers.admin import ADMIN_OPS
        ADMIN_OPS[user_id] = {
            "action": "will_content",
            "time": datetime.now(timezone.utc).isoformat(),
        }
        if will:
            text = (
                "✏️ <b>ویرایش وصیت‌نامه</b>\n\n"
                "⚠️ وصیت قبلی شما جایگزین می‌شود!\n\n"
                "📝 لطفاً متن جدید وصیت رو بفرست (5 تا 5000 کاراکتر):\n"
                "💡 می‌تونی از HTML استفاده کنی: <code>&lt;b&gt;</code>, <code>&lt;i&gt;</code>, <code>&lt;u&gt;</code>, <code>&lt;code&gt;</code>, <code>&lt;blockquote&gt;</code>\n\n"
                "⏰ 5 دقیقه فرصت داری!"
            )
        else:
            text = (
                "✍️ <b>نوشتن وصیت‌نامه</b>\n\n"
                "📝 لطفاً متن وصیت رو بفرست (5 تا 5000 کاراکتر):\n"
                "💡 می‌تونی از HTML استفاده کنی: <code>&lt;b&gt;</code>, <code>&lt;i&gt;</code>, <code>&lt;u&gt;</code>, <code>&lt;code&gt;</code>, <code>&lt;blockquote&gt;</code>\n\n"
                "⏰ 5 دقیقه فرصت داری!"
            )
        kb = KB([
            [IKB("❌ انصراف", "will_menu", COLOR_RED)],
        ])
        _prompt_msg = await safe_edit_or_reply(q, text, kb)
        from handlers.common import attach_prompt_id
        attach_prompt_id(user_id, "will_content", _prompt_msg)
    except Exception as e:
        logger.error(f"will_write_start error: {e}", exc_info=True)


async def will_content_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دریافت متن وصیت"""
    try:
        user = update.effective_user
        from handlers.admin import ADMIN_OPS
        op = ADMIN_OPS.get(user.id)
        if not op or op.get("action") != "will_content":
            return False
        content = update.message.text or ""
        if not validate_content(content):
            await update.message.reply_text(
                "❌ متن وصیت باید بین 5 تا 5000 کاراکتر باشد!",
                parse_mode="HTML"
            )
            return True
        # ذخیره محتوا موقت
        op["content"] = content
        op["action"] = "will_visibility"
        # انتخاب عمومی یا خصوصی
        kb = KB([
            [IKB("🌐 عمومی - همه ببینن", "will_set_public", COLOR_GREEN)],
            [IKB("🔒 خصوصی با رمز", "will_set_private", COLOR_YELLOW)],
            [IKB("❌ انصراف", "will_menu", COLOR_RED)],
        ])
        await update.message.reply_text(
            "✅ متن دریافت شد!\n\n"
            "👇 حالا انتخاب کن وصیتت عمومی باشه یا خصوصی با رمز:",
            reply_markup=kb,
            parse_mode="HTML"
        )
        return True
    except Exception as e:
        logger.error(f"will_content_received error: {e}", exc_info=True)
        return False


async def will_set_public(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """تنظیم وصیت به صورت عمومی"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        from handlers.admin import ADMIN_OPS
        op = ADMIN_OPS.get(user_id)
        if not op or op.get("action") != "will_visibility":
            await q.answer("خطا! عملیات نامعتبر", show_alert=True)
            return
        content = op.get("content", "")
        db = await get_db()
        await save_will(db, user_id, content, is_public=True, password=None)
        await db.close()
        ADMIN_OPS.pop(user_id, None)
        # V124-FIX: کانکشن اینجا لیک می‌شد؛ الان درست باز/بسته میشه
        db2 = await get_db()
        will = await get_will(db2, user_id)
        await db2.close()
        await q.answer("✅ وصیت عمومی ذخیره شد!", show_alert=False)
        text = (
            "✅ <b>وصیت شما ذخیره شد!</b>\n\n"
            f"📊 وضعیت: 🌐 عمومی\n"
            f"📅 تاریخ: <code>{to_persian_num(datetime.now(timezone.utc).isoformat()[:16])}</code>\n\n"
            "💡 همه می‌تونن با ریپلای روی پیام شما و زدن «وصیت فرعون» وصیتت رو ببینن!"
        )
        kb = KB([
            [IKB("👁️ مشاهده وصیت", "will_view_own", COLOR_GREEN)],
            [IKB("🔙 منوی وصیت", "will_menu", COLOR_BLUE)],
        ])
        await safe_edit_or_reply(q, text, kb)
    except Exception as e:
        logger.error(f"will_set_public error: {e}", exc_info=True)


async def will_convert_private(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V195: تبدیلِ وصیتِ عمومیِ موجود به خصوصی — بدونِ بازنویسیِ متن"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        will = await get_will(db, user_id)
        await db.close()
        if not will:
            await q.answer("اول وصیتی بنویس!", show_alert=True)
            return
        from handlers.admin import ADMIN_OPS
        ADMIN_OPS[user_id] = {
            "action": "will_password",
            "content": will["content"],
            "time": datetime.now(timezone.utc).isoformat(),
        }
        await q.answer()
        text = (
            "🔑 <b>تبدیلِ وصیت به خصوصی</b>\n\n"
            "متنِ فعلی حفظ می‌شود — فقط یک رمز بگذار:\n"
            "🔒 لطفاً یک رمز 4 تا 20 کاراکتری بفرست:\n\n"
            "⚠️ رمز رو فراموش نکن! قابل بازیابی نیست!\n"
            "⏰ 10 دقیقه فرصت داری!"
        )
        kb = KB([[IKB("❌ انصراف", "will_menu", COLOR_RED)]])
        await safe_edit_or_reply(q, text, kb)
        _schedule_password_timeout(ctx, user_id, "will_password")
    except Exception as e:
        logger.error(f"will_convert_private error: {e}", exc_info=True)


async def will_set_private(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """تنظیم وصیت به صورت خصوصی - درخواست رمز"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        from handlers.admin import ADMIN_OPS
        op = ADMIN_OPS.get(user_id)
        if not op or op.get("action") != "will_visibility":
            await q.answer("خطا! عملیات نامعتبر", show_alert=True)
            return
        op["action"] = "will_password"
        text = (
            "🔑 <b>تنظیم رمز وصیت</b>\n\n"
            "🔒 لطفاً یک رمز 4 تا 20 کاراکتری بفرست:\n\n"
            "⚠️ <b>هشدار:</b> رمز رو فراموش نکن! قابل بازیابی نیست!\n"
            "⏰ 10 دقیقه فرصت داری!"
        )
        kb = KB([
            [IKB("❌ انصراف", "will_menu", COLOR_RED)],
        ])
        await safe_edit_or_reply(q, text, kb)
        # زمان‌بندی تایم‌اوت
        _schedule_password_timeout(ctx, user_id, "will_password")
    except Exception as e:
        logger.error(f"will_set_private error: {e}", exc_info=True)


async def will_password_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دریافت رمز برای وصیت خصوصی"""
    try:
        user = update.effective_user
        from handlers.admin import ADMIN_OPS
        op = ADMIN_OPS.get(user.id)
        if not op or op.get("action") != "will_password":
            return False
        password = update.message.text or ""
        if not validate_password(password):
            await update.message.reply_text(
                "❌ رمز باید بین 4 تا 20 کاراکتر باشد!",
                parse_mode="HTML"
            )
            return True
        content = op.get("content", "")
        db = await get_db()
        await save_will(db, user.id, content, is_public=False, password=password)
        await db.close()
        ADMIN_OPS.pop(user.id, None)
        _cancel_password_timeout(user.id)
        await update.message.reply_text(
            "✅ <b>وصیت خصوصی شما ذخیره شد!</b>\n\n"
            "🔒 برای مشاهده وصیت، باید رمز رو وارد کنی.\n"
            "💡 بقیه هم با ریپلای + «وصیت فرعون» می‌تونن رمز رو وارد کنن و ببینن.",
            parse_mode="HTML"
        )
        return True
    except Exception as e:
        logger.error(f"will_password_received error: {e}", exc_info=True)
        return False


async def will_view_own(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """مشاهده وصیت خودش"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        will = await get_will(db, user_id)
        await db.close()
        if not will:
            await q.answer("وصیتی نداری!", show_alert=True)
            return
        if will["is_public"]:
            # عمومی - مستقیم نمایش
            await _show_will(q, will, owner_name="شما")
        else:
            # خصوصی - درخواست رمز
            from handlers.admin import ADMIN_OPS
            ADMIN_OPS[user_id] = {
                "action": "will_view_own_pwd",
                "time": datetime.now(timezone.utc).isoformat(),
            }
            text = (
                "🔒 <b>وصیت خصوصی</b>\n\n"
                "🔑 لطفاً رمز وصیتت رو بفرست:\n"
                "⏰ 10 دقیقه فرصت داری!"
            )
            kb = KB([
                [IKB("❌ انصراف", "will_menu", COLOR_RED)],
            ])
            _prompt_msg = await safe_edit_or_reply(q, text, kb)
            from handlers.common import attach_prompt_id
            attach_prompt_id(user_id, "will_view_own_pwd", _prompt_msg)
            _schedule_password_timeout(ctx, user_id, "will_view_own_pwd")
    except Exception as e:
        logger.error(f"will_view_own error: {e}", exc_info=True)


async def will_view_own_pwd_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دریافت رمز برای مشاهده وصیت خودش"""
    try:
        user = update.effective_user
        from handlers.admin import ADMIN_OPS
        op = ADMIN_OPS.get(user.id)
        if not op or op.get("action") != "will_view_own_pwd":
            return False
        password = update.message.text or ""
        db = await get_db()
        will = await get_will(db, user.id)
        await db.close()
        if not will:
            await update.message.reply_text("❌ وصیتی نداری!", parse_mode="HTML")
            ADMIN_OPS.pop(user.id, None)
            return True
        if hash_password(password) != will.get("password"):
            await update.message.reply_text("❌ رمز اشتباه است!", parse_mode="HTML")
            ADMIN_OPS.pop(user.id, None)
            return True
        ADMIN_OPS.pop(user.id, None)
        _cancel_password_timeout(user.id)
        await _show_will_message(update, will, owner_name="شما")
        return True
    except Exception as e:
        logger.error(f"will_view_own_pwd_received error: {e}", exc_info=True)
        return False


async def will_view_other(update: Update, ctx: ContextTypes.DEFAULT_TYPE, target_id: int):
    """مشاهده وصیت دیگران (با ریپلای) - V107: رمز در همون گپ، نمایش در همون گپ"""
    try:
        user = update.effective_user
        chat = update.effective_chat
        db = await get_db()
        will = await get_will(db, target_id)
        target = await get_user(db, target_id)
        await db.close()
        if not target:
            await update.message.reply_text("❌ کاربر یافت نشد!", parse_mode="HTML")
            return
        if not will:
            await update.message.reply_text(
                f"❌ <b>{esc(target.get('first_name', 'این کاربر'))}</b> هنوز وصیت‌نامه‌ای ننوشته است!",
                parse_mode="HTML"
            )
            return
        if will["is_public"]:
            # عمومی - مستقیم نمایش در همان چت
            await _show_will_message(update, will, owner_name=target.get("first_name", "نامشخص"))
        else:
            # خصوصی - V107: رمز در همون گپ، نمایش در همون گپ
            from handlers.admin import ADMIN_OPS
            origin_chat_id = chat.id if chat else None
            ADMIN_OPS[user.id] = {
                "action": "will_view_other_pwd",
                "target_id": target_id,
                "origin_chat_id": origin_chat_id,
                "time": datetime.now(timezone.utc).isoformat(),
            }
            _prompt_msg = await update.message.reply_text(
                f"🔒 <b>وصیت خصوصی {esc(target.get('first_name', 'کاربر'))}</b>\n\n"
                f"🔑 لطفاً رمز وصیت رو همینجا بفرست:\n"
                f"⏰ 10 دقیقه فرصت داری!\n"
                f"💡 اگه رمز درست باشه، وصیت همینجا نمایش داده می‌شه!",
                parse_mode="HTML"
            )
            from handlers.common import attach_prompt_id
            attach_prompt_id(user.id, "will_view_other_pwd", _prompt_msg)
            _schedule_password_timeout(ctx, user.id, "will_view_other_pwd")
    except Exception as e:
        logger.error(f"will_view_other error: {e}", exc_info=True)


async def will_view_other_pwd_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دریافت رمز برای مشاهده وصیت دیگران - V107: نمایش در همون چت"""
    try:
        user = update.effective_user
        from handlers.admin import ADMIN_OPS
        op = ADMIN_OPS.get(user.id)
        if not op or op.get("action") != "will_view_other_pwd":
            return False
        password = update.message.text or ""
        target_id = op.get("target_id")
        if not target_id:
            ADMIN_OPS.pop(user.id, None)
            return True
        db = await get_db()
        will = await get_will(db, target_id)
        target = await get_user(db, target_id)
        await db.close()
        if not will:
            await update.message.reply_text("❌ وصیت یافت نشد!", parse_mode="HTML")
            ADMIN_OPS.pop(user.id, None)
            return True
        if hash_password(password) != will.get("password"):
            await update.message.reply_text("❌ رمز اشتباه است!", parse_mode="HTML")
            ADMIN_OPS.pop(user.id, None)
            return True
        ADMIN_OPS.pop(user.id, None)
        _cancel_password_timeout(user.id)
        # V107: نمایش وصیت در همون چتی که رمز رو زده
        await _show_will_message(update, will, owner_name=target.get("first_name", "نامشخص"))
        return True
    except Exception as e:
        logger.error(f"will_view_other_pwd_received error: {e}", exc_info=True)
        return False


async def _send_will_to_chat(ctx, chat_id, will, owner_name="نامشخص", viewer_name="نامشخص"):
    """V106: ارسال وصیت به یک چت مشخص"""
    try:
        status = "🌐 عمومی" if will["is_public"] else "🔒 خصوصی"
        updated = will["updated_at"][:16].replace("T", " ")
        text = (
            f"📜 <b>وصیت‌نامه (مشاهده توسط {esc(viewer_name)})</b>\n\n"
            f"👤 <b>صاحب وصیت:</b> {esc(owner_name)}\n"
            f"📊 وضعیت: {status}\n"
            f"📅 آخرین به‌روزرسانی: <code>{to_persian_num(updated)}</code>\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"{will['content']}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━"
        )
        await ctx.bot.send_message(chat_id, text, parse_mode="HTML")
    except Exception as e:
        logger.error(f"_send_will_to_chat error: {e}")


async def will_change_pwd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """شروع تغییر رمز وصیت - V106: فقط در پیوی"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        chat = update.effective_chat
        # V106: فقط در پیوی
        if chat and chat.type != "private":
            await q.answer("🔒 تغییر رمز فقط در پیوی ممکنه! بیا پیوی بزن!", show_alert=True)
            return
        db = await get_db()
        will = await get_will(db, user_id)
        await db.close()
        if not will:
            await q.answer("وصیتی نداری!", show_alert=True)
            return
        if will["is_public"]:
            await q.answer("وصیت شما عمومی است و رمز ندارد!", show_alert=True)
            return
        from handlers.admin import ADMIN_OPS
        ADMIN_OPS[user_id] = {
            "action": "will_change_pwd_old",
            "time": datetime.now(timezone.utc).isoformat(),
        }
        text = (
            "🔑 <b>تغییر رمز وصیت</b>\n\n"
            "🔐 لطفاً رمز فعلی رو بفرست:\n"
            "⏰ 10 دقیقه فرصت داری!"
        )
        kb = KB([
            [IKB("❌ انصراف", "will_menu", COLOR_RED)],
        ])
        _prompt_msg = await safe_edit_or_reply(q, text, kb)
        from handlers.common import attach_prompt_id
        attach_prompt_id(user_id, "will_change_pwd_old", _prompt_msg)
        _schedule_password_timeout(ctx, user_id, "will_change_pwd_old")
    except Exception as e:
        logger.error(f"will_change_pwd_start error: {e}", exc_info=True)


async def will_change_pwd_old_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دریافت رمز فعلی برای تغییر رمز"""
    try:
        user = update.effective_user
        from handlers.admin import ADMIN_OPS
        op = ADMIN_OPS.get(user.id)
        if not op or op.get("action") != "will_change_pwd_old":
            return False
        password = update.message.text or ""
        db = await get_db()
        will = await get_will(db, user.id)
        await db.close()
        if not will:
            await update.message.reply_text("❌ وصیتی نداری!", parse_mode="HTML")
            ADMIN_OPS.pop(user.id, None)
            return True
        if hash_password(password) != will.get("password"):
            await update.message.reply_text("❌ رمز فعلی اشتباه است!", parse_mode="HTML")
            ADMIN_OPS.pop(user.id, None)
            return True
        # رمز درست - درخواست رمز جدید
        op["action"] = "will_change_pwd_new"
        _cancel_password_timeout(user.id)
        await update.message.reply_text(
            "✅ رمز فعلی تأیید شد!\n\n"
            "🔑 حالا رمز جدید رو بفرست (4 تا 20 کاراکتر):\n"
            "⏰ 10 دقیقه فرصت داری!",
            parse_mode="HTML"
        )
        _schedule_password_timeout(ctx, user.id, "will_change_pwd_new")
        return True
    except Exception as e:
        logger.error(f"will_change_pwd_old_received error: {e}", exc_info=True)
        return False


async def will_change_pwd_new_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دریافت رمز جدید"""
    try:
        user = update.effective_user
        from handlers.admin import ADMIN_OPS
        op = ADMIN_OPS.get(user.id)
        if not op or op.get("action") != "will_change_pwd_new":
            return False
        new_password = update.message.text or ""
        if not validate_password(new_password):
            await update.message.reply_text(
                "❌ رمز جدید باید بین 4 تا 20 کاراکتر باشد!",
                parse_mode="HTML"
            )
            return True
        db = await get_db()
        will = await get_will(db, user.id)
        if not will:
            await update.message.reply_text("❌ وصیتی نداری!", parse_mode="HTML")
            ADMIN_OPS.pop(user.id, None)
            await db.close()
            return True
        # به‌روزرسانی رمز
        await db.execute(
            "UPDATE wills SET password = ?, updated_at = ? WHERE user_id = ?",
            (hash_password(new_password), datetime.now(timezone.utc).isoformat(), user.id)
        )
        await db.commit()
        await db.close()
        ADMIN_OPS.pop(user.id, None)
        _cancel_password_timeout(user.id)
        await update.message.reply_text(
            "✅ <b>رمز وصیت‌نامه شما با موفقیت تغییر کرد!</b>\n\n"
            "🔒 رمز جدید شما ثبت شد.",
            parse_mode="HTML"
        )
        return True
    except Exception as e:
        logger.error(f"will_change_pwd_new_received error: {e}", exc_info=True)
        return False


async def will_delete_confirm(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """تأیید حذف وصیت"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        will = await get_will(db, user_id)
        await db.close()
        if not will:
            await q.answer("وصیتی نداری!", show_alert=True)
            return
        text = (
            "🗑️ <b>حذف وصیت‌نامه</b>\n\n"
            "⚠️ آیا مطمئنی که می‌خوای وصیتت رو حذف کنی؟\n"
            "❌ این عمل قابل بازگشت نیست!"
        )
        kb = KB([
            [IKB("✅ بله، حذف کن", "will_delete_do", COLOR_RED)],
            [IKB("❌ انصراف", "will_menu", COLOR_GREEN)],
        ])
        await safe_edit_or_reply(q, text, kb)
    except Exception as e:
        logger.error(f"will_delete_confirm error: {e}", exc_info=True)


async def will_delete_do(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """انجام حذف وصیت"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        await delete_will(db, user_id)
        await db.close()
        await q.answer("✅ وصیت حذف شد!", show_alert=False)
        text = (
            "✅ <b>وصیت‌نامه شما با موفقیت حذف شد.</b>\n\n"
            "💡 می‌تونی هر زمان وصیت جدیدی بنویسی!"
        )
        kb = KB([
            [IKB("✍️ نوشتن وصیت جدید", "will_write", COLOR_GREEN)],
            [IKB("🔙 منوی وصیت", "will_menu", COLOR_BLUE)],
        ])
        await safe_edit_or_reply(q, text, kb)
    except Exception as e:
        logger.error(f"will_delete_do error: {e}", exc_info=True)


# ==================== توابع کمکی نمایش وصیت ====================

async def _show_will(q, will, owner_name="شما"):
    """نمایش وصیت در callback"""
    status = "🌐 عمومی" if will["is_public"] else "🔒 خصوصی"
    updated = will["updated_at"][:16].replace("T", " ")
    text = (
        f"📜 <b>وصیت‌نامه</b>\n\n"
        f"👤 <b>صاحب وصیت:</b> {esc(owner_name)}\n"
        f"📊 وضعیت: {status}\n"
        f"📅 آخرین به‌روزرسانی: <code>{to_persian_num(updated)}</code>\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{will['content']}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━"
    )
    kb = KB([
        [IKB("✏️ ویرایش", "will_write", COLOR_YELLOW),
         IKB("🔑 تغییر رمز", "will_change_pwd", COLOR_BLUE) if not will["is_public"]
         else IKB("👁️ مشاهده", "noop", COLOR_GRAY)],
        [IKB("🗑️ حذف", "will_delete_confirm", COLOR_RED)],
        [IKB("🔙", "will_menu", COLOR_BLUE)],
    ])
    await safe_edit_or_reply(q, text, kb)


async def _show_will_message(update, will, owner_name="نامشخص"):
    """نمایش وصیت در پیام جدید"""
    status = "🌐 عمومی" if will["is_public"] else "🔒 خصوصی"
    updated = will["updated_at"][:16].replace("T", " ")
    text = (
        f"📜 <b>وصیت‌نامه</b>\n\n"
        f"👤 <b>صاحب وصیت:</b> {esc(owner_name)}\n"
        f"📊 وضعیت: {status}\n"
        f"📅 آخرین به‌روزرسانی: <code>{to_persian_num(updated)}</code>\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{will['content']}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━"
    )
    await update.message.reply_text(text, parse_mode="HTML")


# ==================== مدیریت تایم‌اوت رمز ====================

def _schedule_password_timeout(ctx, user_id, prompt_type):
    """زمان‌بندی تایم‌اوت ۱۰ دقیقه‌ای برای وارد کردن رمز (V195)"""
    try:
        # لغو تایم‌اوت قبلی اگر وجود داشت
        _cancel_password_timeout(user_id)
        job_name = f"will_pwd_timeout_{user_id}"
        PASSWORD_PROMPTS[user_id] = {
            "type": prompt_type,
            "started_at": datetime.now(timezone.utc),
            "job_name": job_name,
        }
        # زمان‌بندی job
        if hasattr(ctx, 'job_queue') and ctx.job_queue:
            ctx.job_queue.run_once(
                _password_timeout_job,
                when=600,  # V195: ۱۰ دقیقه — ۶۰ ثانیه خیلی کم بود و «خصوصی‌کردن» می‌شکست
                data={"user_id": user_id},
                name=job_name
            )
    except Exception as e:
        logger.error(f"_schedule_password_timeout error: {e}")


def _cancel_password_timeout(user_id):
    """لغو تایم‌اوت رمز"""
    try:
        prompt = PASSWORD_PROMPTS.pop(user_id, None)
        # لغو job در job_queue (در صورت وجود)
        # این کار در main bot.py انجام می‌شه با get_jobs_by_name
    except:
        pass


async def _password_timeout_job(ctx):
    """اجرای تایم‌اوت رمز"""
    try:
        user_id = ctx.job.data.get("user_id")
        if not user_id:
            return
        prompt = PASSWORD_PROMPTS.pop(user_id, None)
        if not prompt:
            return
        # پاک کردن ADMIN_OPS
        from handlers.admin import ADMIN_OPS
        op = ADMIN_OPS.get(user_id, {})
        action = op.get("action", "")
        # فقط اگر هنوز در حالت انتظار رمز است
        if action in ("will_password", "will_view_own_pwd", "will_view_other_pwd",
                       "will_change_pwd_old", "will_change_pwd_new"):
            ADMIN_OPS.pop(user_id, None)
            try:
                await ctx.bot.send_message(user_id,
                    "⏰ زمان وارد کردن رمز به پایان رسید.\n"
                    "لطفاً دوباره درخواست دهید.",
                    parse_mode="HTML"
                )
            except:
                pass
    except Exception as e:
        logger.error(f"_password_timeout_job error: {e}")


# ==================== هندلر پیام‌های وصیت (برای ریپلای + دستور) ====================

async def will_view_other_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دستور «وصیت فرعون» با ریپلای برای دیدن وصیت دیگران"""
    try:
        user = update.effective_user
        # بررسی ریپلای
        if not update.message or not update.message.reply_to_message:
            await update.message.reply_text(
                "❌ لطفاً روی پیام کاربر مورد نظر ریپلای کنید و سپس این دستور رو بزنید!",
                parse_mode="HTML"
            )
            return
        target = update.message.reply_to_message.from_user
        if target.is_bot:
            await update.message.reply_text("❌ نمی‌تونید وصیت ربات رو ببینید!", parse_mode="HTML")
            return
        if target.id == user.id:
            await update.message.reply_text(
                "💡 برای دیدن وصیت خودتون، از منوی وصیت‌نامه استفاده کنید!",
                parse_mode="HTML"
            )
            return
        await will_view_other(update, ctx, target.id)
    except Exception as e:
        logger.error(f"will_view_other_command error: {e}", exc_info=True)
