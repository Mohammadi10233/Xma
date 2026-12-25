"""
V142: سایه‌های نیل — چت مخفی فرقه (فقط پیوی بات)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- هر سایه با «اسم مستعار» پیام می‌فرستد
- پیام‌ها بعد از ۶۰ ساعت خودکار پاک می‌شوند (shadow_chats.db)
- اگر سایه لو برود پیام‌هایش می‌سوزد (expose → delete_user_messages)
"""
import logging

from telegram import Update
from telegram.ext import ContextTypes

import shadow_db as sdb
from shadow_db import fmt_gold, now_utc, parse_iso
from db import get_db, get_user
from utils.helpers import to_persian_num, esc
from utils.keyboards import KB, IKB, COLOR_BLUE, COLOR_GREEN, COLOR_YELLOW
from handlers.common import respond, ask_for_input

logger = logging.getLogger(__name__)


async def _chat_context(update, ctx, db):
    """بررسی سایهٔ فعال + پیوی بودن — (week, member) یا (None, None)"""
    chat = update.effective_chat
    if chat and chat.type != "private":
        await respond(update, ctx,
                      "🔒 چت مخفی <b>فقط در پیوی بات</b> باز می‌شود (امنیت هویت)!", None)
        return None, None
    user = update.effective_user
    week = await sdb.get_active_week(db)
    if not week:
        await respond(update, ctx, "🌙 فعلاً هفتهٔ سایه‌ها فعال نیست.", None)
        return None, None
    member = await sdb.get_shadow_member(db, week["week_id"], user.id)
    if not member or member.get("status") != "active":
        await respond(update, ctx,
                      "🎭 <b>تو سایهٔ فعالی نیستی!</b>\nچت مخفی فقط مال فرقه است 🤫", None)
        return week, None
    return week, member


def _fmt_hhmm(iso_str):
    d = parse_iso(iso_str)
    if not d:
        return "--:--"
    iran = d.astimezone(sdb.IRAN_TZ)
    return f"{to_persian_num(f'{iran.hour:02d}')}:{to_persian_num(f'{iran.minute:02d}')}"


async def render_chat(update, ctx, db, week, member):
    """صندوق ورودی چت مخفی — ۱۰ پیام آخر"""
    week_id = week["week_id"]
    msgs = await sdb.get_shadow_messages(week_id, limit=10)
    n_members = len(await sdb.get_week_members(db, week_id, status="active"))
    if msgs:
        lines = []
        for m in msgs:
            burn = " 💀" if (m.get("sender_user_id") == member["user_id"]) else ""
            lines.append(
                f"[{_fmt_hhmm(m['sent_at'])}] 🎭 <b>{esc(m['sender_alias'])}</b>{burn}:\n"
                f"«{esc(m['message'])}»"
            )
        recent = "\n\n".join(lines)
    else:
        recent = "هنوز هیچ پیامی نیست... اولین نفر باش! 😏"
    text = (
        "╔══════════════════════════╗\n"
        "║   🎭 چت مخفی سایه‌ها      ║\n"
        "╚══════════════════════════╝\n\n"
        f"🔒 اعضا: {to_persian_num(n_members)} سایه\n"
        "🔐 رمزگذاری: کامل\n"
        "👁️ ناظر: هیچ‌کس!\n"
        "📱 محیط: فقط پیوی ربات\n"
        f"⏳ پیام‌ها بعد از ۶۰ ساعت خودکار می‌سوزند\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"{recent}\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💬 تو با اسم «<b>{esc(member['alias'])}</b>» دیده می‌شوی."
    )
    kb = KB([
        [IKB("📤 ارسال پیام", "shadow_send_message", COLOR_GREEN)],
        [IKB("📋 لیست سایه‌ها", "shadow_view_members", COLOR_BLUE),
         IKB("🔄 بروزرسانی", "shadow_chat_menu", COLOR_YELLOW)],
        [IKB("🔙 پنل سایه", "shadow_panel", COLOR_BLUE)],
    ])
    await respond(update, ctx, text, kb, is_important=True)


async def cmd_shadow_chat(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/shadow_chat"""
    db = await get_db()
    try:
        week, member = await _chat_context(update, ctx, db)
        if not week or member is None:
            return
        await render_chat(update, ctx, db, week, member)
    finally:
        await db.close()


async def shadow_chat_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    db = await get_db()
    try:
        week, member = await _chat_context(update, ctx, db)
        if not week or member is None:
            return
        await render_chat(update, ctx, db, week, member)
    finally:
        await db.close()


async def shadow_send_message_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """شروع جریان ارسال پیام (ریپلای روی سوال بات)"""
    db = await get_db()
    try:
        week, member = await _chat_context(update, ctx, db)
        if not week or member is None:
            return
        await ask_for_input(
            update, ctx,
            "📤 <b>پیام مخفی‌ات را بنویس</b> (حداکثر ۳۰۰ کاراکتر):\n\n"
            f"🎭 با اسم «{esc(member['alias'])}» منتشر می‌شود.\n"
            "🔥 بعد از ۶۰ ساعت خودکار می‌سوزد.",
            "shadow_msg",
            kb=None,
            week_id=week["week_id"],
        )
    finally:
        await db.close()


async def handle_msg_input(update, ctx, op):
    """دریافت متن پیام مخفی (از message_router)"""
    user = update.effective_user
    text = (update.message.text or "").strip() if update.message else ""
    if not text:
        return False
    week_id = op.get("week_id")
    db = await get_db()
    try:
        week = await sdb.get_active_week(db)
        if not week or week["week_id"] != week_id:
            await update.message.reply_text("🌙 هفته عوض شد! دوباره از پنل تلاش کن.", parse_mode="HTML")
            return True
        member = await sdb.get_shadow_member(db, week_id, user.id)
        if not member or member.get("status") != "active":
            await update.message.reply_text("🎭 تو دیگر سایهٔ فعالی نیستی!", parse_mode="HTML")
            return True
        msg = text[:300]
        ok = await sdb.add_shadow_message(week_id, member["alias"], user.id, msg)
        # ثبت در لاگ اصلی (برای نظارت ادمین + رضایت)
        await db.execute(
            "INSERT INTO shadow_messages_log (week_id, sender_user_id, sender_alias, message, sent_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (week_id, user.id, member["alias"], msg, now_utc().isoformat())
        )
        await db.commit()
        if not ok:
            await update.message.reply_text("❌ خطا در ثبت پیام! دوباره تلاش کن.", parse_mode="HTML")
            return True
        await update.message.reply_text(
            "✅ <b>پیام مخفی‌ات در چت فرقه منتشر شد!</b>\n"
            f"🎭 با اسم «{esc(member['alias'])}»\n"
            "🔥 بعد از ۶۰ ساعت خودکار می‌سوزد.", parse_mode="HTML")
        # اطلاع مخفی به بقیهٔ سایه‌ها
        others = [m for m in await sdb.get_week_members(db, week_id, status="active")
                  if m["user_id"] != user.id]
        for m in others:
            try:
                await ctx.bot.send_message(
                    m["user_id"],
                    f"🎭 <b>پیام جدید در چت مخفی!</b>\n"
                    f"از: «{esc(member['alias'])}»\n\n"
                    "📤 بخوانش: <code>/shadow_chat</code>",
                    parse_mode="HTML")
            except Exception:
                pass
        return True
    except Exception as e:
        logger.error(f"shadow chat input: {e}", exc_info=True)
        return False
    finally:
        await db.close()


async def shadow_view_members_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """لیست سایه‌ها (فقط اسم مستعار — هویت واقعی مخفی)"""
    db = await get_db()
    try:
        week, member = await _chat_context(update, ctx, db)
        if not week or member is None:
            return
        members = await sdb.get_week_members(db, week["week_id"], status=None)
        lines = []
        for m in members:
            if m.get("status") == "exposed":
                icon, state = "💀", "لو رفت!"
            elif m.get("status") == "surrendered":
                icon, state = "🏳️", "فرار کرد"
            elif m.get("status") == "survived":
                icon, state = "🌙", "زنده ماند"
            else:
                icon, state = "🎭", "مخفی"
            role = " 👑" if m.get("role") == "master" else ""
            bag = await sdb.get_bag(db, week["week_id"], m["user_id"], create=True)
            lines.append(
                f"{icon} <b>{esc(m['alias'])}</b>{role} — {state}\n"
                f"     💰 کیسه: {fmt_gold(bag.get('personal_bag') or 0)} طلا"
            )
        kb = KB([
            [IKB("🔙 چت مخفی", "shadow_chat_menu", COLOR_BLUE)],
        ])
        await respond(update, ctx,
                      "📋 <b>اعضای فرقهٔ سایه‌های نیل</b>\n\n"
                      + "\n\n".join(lines) +
                      "\n\n🤫 هویت واقعی هیچ‌کس معلوم نیست!",
                      kb, is_important=True)
    finally:
        await db.close()
