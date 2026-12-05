"""
لیگ و پیام همگانی
"""
import logging, aiosqlite, asyncio
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import (get_user, ensure_user, update_user, get_all_groups, get_active_leagues, get_db,
                create_league, get_league, delete_league, end_league, register_group_db,
                join_league, get_league_participants)
from utils.keyboards import (admin_league_kb, league_type_kb, league_prize_kb,
                              league_duration_kb, league_confirm_kb, league_list_kb,
                              admin_broadcast_kb, broadcast_confirm_kb, back_button,
                              IKB, COLOR_GREEN, COLOR_BLUE, COLOR_RED, COLOR_YELLOW,
                              safe_edit_or_reply, is_style_error, strip_styles, disable_button_styles)
from utils.helpers import to_persian_num, esc
from utils.messages import (LEAGUE_MENU_MSG, LEAGUE_CREATE_NAME, LEAGUE_CREATE_TYPE,
                            LEAGUE_CREATE_PRIZE, LEAGUE_CREATE_DURATION, LEAGUE_CONFIRM,
                            LEAGUE_CREATED, LEAGUE_LIST, LEAGUE_ANNOUNCE,
                            BROADCAST_MENU_MSG, BROADCAST_CONFIRM, BROADCAST_SENT)
from config import ADMIN_ID
from handlers.common import respond
from handlers.admin import is_admin, ADMIN_OPS, admin_send
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)

# V124-FIX: جدول جوایز واقعی به سطح ماژول اومد تا تبلیغ و پرداخت همیشه یکی باشن؛
# قبلاً ویزارد وعده‌ی «10000/7000/5000 طلا» می‌داد ولی واقعاً 3000/2000/1000 (و مشابه) پرداخت می‌شد!
LEAGUE_PRIZES = {
    "battle": (3000, 2000, 1000),     # نبردی
    "credit": (3000, 2000, 1000),     # اعتباری
    "build": (4000, 2500, 1500),      # ساخت‌وسازی
    "capital": (5000, 3000, 2000),    # سرمایه‌ای
}


def league_prize_desc(ltype):
    """V124: توضیح جایزه بر اساس پرداخت واقعی (دیگه token خام single/combo ذخیره نمیشه)"""
    p = LEAGUE_PRIZES.get(ltype, (3000, 2000, 1000))
    return f"{to_persian_num(p[0])}/{to_persian_num(p[1])}/{to_persian_num(p[2])} طلا به نفرات اول تا سوم"

# نگاشت نام‌های فارسی نوع لیگ
LEAGUE_TYPE_NAMES = {
    "battle": "⚔️ نبردی",
    "credit": "⭐ اعتباری",
    "build": "🏗️ ساخت‌وسازی",
    "capital": "💰 سرمایه‌ای",
}

LEAGUE_PRIZE_NAMES = {
    "single": "🎁 تکی",
    "combo": "📦 ترکیبی",
}


# ==================== لیگ ====================
async def admin_league_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی لیگ ادمین"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    await safe_edit_or_reply(q, LEAGUE_MENU_MSG, admin_league_kb(), parse_mode="HTML")


async def league_create_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """شروع ساخت لیگ - درخواست نام"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "league_name"}
    _prompt_msg = await safe_edit_or_reply(q, LEAGUE_CREATE_NAME, back_button("admin_league"), parse_mode="HTML")
    from handlers.common import attach_prompt_id
    attach_prompt_id(q.from_user.id, "league_name", _prompt_msg)


async def league_name_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دریافت نام لیگ"""
    user = update.effective_user
    if not is_admin(user.id):
        return False
    op = ADMIN_OPS.get(user.id)
    if not op or op.get("action") != "league_name":
        return False
    name = (update.message.text or "").strip()
    if not name or len(name) > 50:
        await update.message.reply_text("❌ نام نامعتبر! (1 تا 50 کاراکتر)")
        return True
    op["action"] = "league_pending"
    op["name"] = name
    q = None
    text = LEAGUE_CREATE_TYPE.format(name=esc(name))
    kb = league_type_kb(name)
    await update.message.reply_text(text, reply_markup=kb, parse_mode="HTML")
    return True


async def league_type_selected(update: Update, ctx: ContextTypes.DEFAULT_TYPE, ltype: str, name: str):
    """انتخاب نوع لیگ"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    text = LEAGUE_CREATE_PRIZE.format(name=esc(name), type=LEAGUE_TYPE_NAMES.get(ltype, ltype))
    kb = league_prize_kb(name, ltype)
    await safe_edit_or_reply(q, text, kb)


async def league_prize_selected(update: Update, ctx: ContextTypes.DEFAULT_TYPE, prize: str, name: str, ltype: str):
    """انتخاب جایزه - خودکار، مستقیم به انتخاب مدت"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    # جایزه خودکار - بدون ورودی ادمین
    # V124-FIX: متن جایزه الان از جدول واقعی پرداخت میاد، نه اعداد خیالی!
    prize_text = league_prize_desc(ltype)
    # مستقیم به انتخاب مدت
    text = LEAGUE_CREATE_DURATION.format(
        name=esc(name), type=LEAGUE_TYPE_NAMES.get(ltype, ltype),
        prize=esc(prize_text)
    )
    kb = league_duration_kb(name, ltype, prize)
    await safe_edit_or_reply(q, text, kb)


async def league_prize_input_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دریافت متن جایزه از ادمین"""
    user = update.effective_user
    if not is_admin(user.id):
        return False
    op = ADMIN_OPS.get(user.id)
    if not op or op.get("action") != "league_prize_input":
        return False
    text = (update.message.text or "").strip()
    if not text:
        await update.message.reply_text("❌ متن جایزه خالی است!")
        return True
    op["prize"] = text
    op["action"] = "league_pending"
    name = op["name"]
    ltype = op["ltype"]
    prize = text
    # نمایش انتخاب مدت
    text_msg = LEAGUE_CREATE_DURATION.format(
        name=esc(name), type=LEAGUE_TYPE_NAMES.get(ltype, ltype),
        prize=esc(prize)
    )
    kb = league_duration_kb(name, ltype, "custom")
    await update.message.reply_text(text_msg, reply_markup=kb, parse_mode="HTML")
    return True


async def league_duration_selected(update: Update, ctx: ContextTypes.DEFAULT_TYPE, duration: int, name: str, ltype: str, prize: str):
    """انتخاب مدت زمان - نمایش تأییدیه"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    text = LEAGUE_CONFIRM.format(
        name=esc(name),
        type=LEAGUE_TYPE_NAMES.get(ltype, ltype),
        prize=esc(prize),
        duration=to_persian_num(duration)
    )
    kb = league_confirm_kb(name, ltype, prize, duration)
    await safe_edit_or_reply(q, text, kb)


async def league_do_create(update: Update, ctx: ContextTypes.DEFAULT_TYPE, name: str, ltype: str, prize: str, duration: int):
    """ساخت لیگ نهایی - ارسال به همه گپ‌ها و پین"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer("🏆 در حال ساخت لیگ...", show_alert=False)
    db = await get_db()
    # V124-FIX: اگر preset بود، توضیح واقعی ذخیره کن نه token خام (قبلاً توی اعلامیه
    # گروهها تحت‌اللفظی نوشته می‌شد «جایزه: single»!)
    prize_stored = league_prize_desc(ltype) if prize in ("single", "combo") else prize
    league_id = await create_league(db, name, ltype, prize_stored, 3, duration, q.from_user.id)
    await db.close()
    # ارسال به همه گپ‌ها و پین - با دکمه شرکت می‌کنم
    groups = await get_all_groups()
    announce = LEAGUE_ANNOUNCE.format(
        name=esc(name),
        type=LEAGUE_TYPE_NAMES.get(ltype, ltype),
        prize=esc(prize_stored),
        duration=to_persian_num(duration),
        participants="<i>هنوز کسی ثبت‌نام نکرده است</i>"
    )
    from utils.keyboards import league_join_kb
    kb = league_join_kb(league_id)
    pinned_count = 0
    for chat_id in groups:
        try:
            # V136: طبق قانون دائمی صاحب ربات — هیچ پیامی سنجاق نمی‌شود
            await ctx.bot.send_message(chat_id, announce, reply_markup=kb, parse_mode="HTML")
            pinned_count += 1
            await asyncio.sleep(0.05)
        except:
            pass
    # زمان‌بندی پایان لیگ
    ctx.job_queue.run_once(
        league_end_job, duration * 3600,
        data={"league_id": league_id},
        name=f"league_end_{league_id}"
    )
    text = LEAGUE_CREATED.format(
        name=esc(name),
        type=LEAGUE_TYPE_NAMES.get(ltype, ltype),
        prize=esc(prize),
        duration=to_persian_num(duration)
    )
    text += f"\n📌 پین شد: {to_persian_num(pinned_count)} گپ"
    await safe_edit_or_reply(q, text, admin_league_kb(), parse_mode="HTML")
    await db.close()


async def league_list_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """لیست لیگ‌های فعال برای ادمین"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    db = await get_db()
    leagues = await get_active_leagues(db)
    await db.close()
    if not leagues:
        text = "🏆 <b>هیچ لیگ فعالی وجود ندارد</b>"
        kb = back_button("admin_league")
    else:
        lines = [LEAGUE_LIST]
        for lg in leagues:
            lines.append(f"🏆 <b>{esc(lg['name'])}</b>")
            lines.append(f"   📊 نوع: {LEAGUE_TYPE_NAMES.get(lg['type'], lg['type'])}")
            lines.append(f"   🎁 جایزه: {esc(lg['prize'])}")
            ends = lg.get("ends_at", "")[:16].replace("T", " ") if lg.get("ends_at") else "نامشخص"
            lines.append(f"   ⏱ پایان: {ends}\n")
        text = "\n".join(lines)
        kb = league_list_kb(leagues)
    await safe_edit_or_reply(q, text, kb)
    await db.close()


async def league_delete_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE, league_id: int):
    """حذف لیگ با تأییدیه"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    db = await get_db()
    lg = await get_league(db, league_id)
    if not lg:
        await q.answer("لیگ یافت نشد!", show_alert=True)
        await db.close()
        return
    # تأییدیه
    text = (
        f"⚠️ <b>تأیید حذف لیگ</b>\n\n"
        f"🏆 نام: <b>{esc(lg['name'])}</b>\n"
        f"📊 نوع: {LEAGUE_TYPE_NAMES.get(lg['type'], lg['type'])}\n\n"
        f"❌ آیا از حذف این لیگ مطمئنی؟"
    )
    kb = KB([
        [IKB("✅ بله، حذف کن", f"league_do_delete_{league_id}", COLOR_GREEN),
         IKB("❌ خیر", "league_list", COLOR_RED)],
    ])
    await safe_edit_or_reply(q, text, kb)
    await db.close()


async def league_do_delete_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE, league_id: int):
    """انجام حذف لیگ"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer("🗑️ لیگ حذف شد!", show_alert=False)
    db = await get_db()
    await delete_league(db, league_id)
    await db.close()
    await league_list_admin(update, ctx)


async def league_end_job(ctx):
    """پایان لیگ - تعیین 3 برنده و اهدای جوایز"""
    try:
        data = ctx.job.data
        league_id = data["league_id"]
        db = await get_db()
        league = await get_league(db, league_id)
        if not league:
            await db.close()
            return
        # اگه لیگ قبلاً تموم شده، چیزی نکن
        if league.get("status") == "ended":
            await db.close()
            return
        # دریافت 3 برتر
        participants = await get_league_participants(db, league_id)
        if not participants:
            # هیچ شرکت‌کننده‌ای نیست - فقط لیگ رو ببند
            await db.execute(
                "UPDATE leagues SET status = 'ended', ended_at = ? WHERE id = ?",
                (datetime.now(timezone.utc).isoformat(), league_id)
            )
            await db.commit()
            await db.close()
            return
        # 3 برتر
        winner1 = participants[0] if len(participants) > 0 else None
        winner2 = participants[1] if len(participants) > 1 else None
        winner3 = participants[2] if len(participants) > 2 else None
        w1_id = winner1["user_id"] if winner1 else None
        w2_id = winner2["user_id"] if winner2 else None
        w3_id = winner3["user_id"] if winner3 else None
        # تعیین جوایز طلایی بر اساس نوع لیگ — V124-FIX: از ثابت ماژول استفاده میشه (تک منبع حقیقت)
        prizes = LEAGUE_PRIZES.get(league["type"], (3000, 2000, 1000))
        prize1_gold, prize2_gold, prize3_gold = prizes
        # اهدای جوایز
        if w1_id:
            u1 = await get_user(db, w1_id)
            if u1:
                await update_user(db, w1_id, gold=u1["gold"] + prize1_gold)
        if w2_id:
            u2 = await get_user(db, w2_id)
            if u2:
                await update_user(db, w2_id, gold=u2["gold"] + prize2_gold)
        if w3_id:
            u3 = await get_user(db, w3_id)
            if u3:
                await update_user(db, w3_id, gold=u3["gold"] + prize3_gold)
        # ثبت برندگان و پایان لیگ
        await db.execute(
            "UPDATE leagues SET status = 'ended', winner1_id = ?, winner2_id = ?, winner3_id = ?, "
            "ended_at = ? WHERE id = ?",
            (w1_id, w2_id, w3_id, datetime.now(timezone.utc).isoformat(), league_id)
        )
        await db.commit()
        await db.close()
        # گرفتن نام برندگان
        w1_name = await get_user_name_safe(w1_id)
        w2_name = await get_user_name_safe(w2_id)
        w3_name = await get_user_name_safe(w3_id)
        # امتیازها
        w1_score = winner1["score"] if winner1 else 0
        w2_score = winner2["score"] if winner2 else 0
        w3_score = winner3["score"] if winner3 else 0
        # ساخت متن نتایج
        text = (
            f"🏆 <b>پایان لیگ: {esc(league['name'])}</b> 🏆\n\n"
            f"📊 <b>نوع:</b> {LEAGUE_TYPE_NAMES.get(league['type'], league['type'])}\n"
            f"🎁 <b>جایزه اصلی:</b> {esc(league.get('prize', 'نامشخص'))}\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🥇 <b>نفر اول:</b> {w1_name}\n"
            f"   📊 امتیاز: <code>{to_persian_num(w1_score)}</code>\n"
            f"   💰 جایزه: <b>{to_persian_num(prize1_gold)} طلا</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
        )
        if w2_id:
            text += (
                f"🥈 <b>نفر دوم:</b> {w2_name}\n"
                f"   📊 امتیاز: <code>{to_persian_num(w2_score)}</code>\n"
                f"   💰 جایزه: <b>{to_persian_num(prize2_gold)} طلا</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
            )
        if w3_id:
            text += (
                f"🥉 <b>نفر سوم:</b> {w3_name}\n"
                f"   📊 امتیاز: <code>{to_persian_num(w3_score)}</code>\n"
                f"   💰 جایزه: <b>{to_persian_num(prize3_gold)} طلا</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
            )
        text += f"\n🎉 تبریک به برندگان! 🎉"
        # ارسال به همه گپ‌ها و پین
        groups = await get_all_groups()
        for chat_id in groups:
            try:
                # V136: هیچ پیامی سنجاق نمی‌شود
                await ctx.bot.send_message(chat_id, text, parse_mode="HTML")
                await asyncio.sleep(0.05)
            except:
                pass
        # اطلاع شخصی به برندگان
        if w1_id:
            try:
                await ctx.bot.send_message(
                    w1_id,
                    f"🥇 <b>تبریک! شما نفر اول شدید!</b>\n\n"
                    f"🏆 لیگ: {esc(league['name'])}\n"
                    f"📊 امتیاز شما: <code>{to_persian_num(w1_score)}</code>\n"
                    f"💰 جایزه: <b>{to_persian_num(prize1_gold)} طلا</b> به حسابتون اضافه شد!\n\n"
                    f"🎉 آفرین قهرمان!",
                    parse_mode="HTML"
                )
            except:
                pass
        if w2_id:
            try:
                await ctx.bot.send_message(
                    w2_id,
                    f"🥈 <b>تبریک! شما نفر دوم شدید!</b>\n\n"
                    f"🏆 لیگ: {esc(league['name'])}\n"
                    f"📊 امتیاز شما: <code>{to_persian_num(w2_score)}</code>\n"
                    f"💰 جایزه: <b>{to_persian_num(prize2_gold)} طلا</b> به حسابتون اضافه شد!\n\n"
                    f"🎉 آفرین!",
                    parse_mode="HTML"
                )
            except:
                pass
        if w3_id:
            try:
                await ctx.bot.send_message(
                    w3_id,
                    f"🥉 <b>تبریک! شما نفر سوم شدید!</b>\n\n"
                    f"🏆 لیگ: {esc(league['name'])}\n"
                    f"📊 امتیاز شما: <code>{to_persian_num(w3_score)}</code>\n"
                    f"💰 جایزه: <b>{to_persian_num(prize3_gold)} طلا</b> به حسابتون اضافه شد!\n\n"
                    f"🎉 آفرین!",
                    parse_mode="HTML"
                )
            except:
                pass
    except Exception as e:
        logger.error(f"league_end_job error: {e}", exc_info=True)


async def get_user_name_safe(user_id):
    """گرفتن نام کاربر"""
    if not user_id:
        return "نامشخص"
    db = await get_db()
    u = await get_user(db, user_id)
    await db.close()
    if u:
        return esc(u.get("first_name") or str(user_id))
    return str(user_id)


async def leagues_view_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش لیگ‌های فعال برای کاربران عادی در گروه"""
    is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
    if is_command:
        from utils.helpers import send_typing_action, send_command_sticker
        await send_typing_action(update, ctx)
        await send_command_sticker(update, "league")
    q = update.callback_query
    if q:
        await q.answer()
    db = await get_db()
    leagues = await get_active_leagues(db)
    await db.close()
    if not leagues:
        text = "🏆 <b>هیچ لیگ فعالی وجود ندارد</b>"
    else:
        lines = ["🏆 <b>لیگ‌های فعال امپراطوری</b> 🏆\n"]
        for lg in leagues:
            lines.append(f"🏆 <b>{esc(lg['name'])}</b>")
            lines.append(f"   📊 نوع: {LEAGUE_TYPE_NAMES.get(lg['type'], lg['type'])}")
            lines.append(f"   🎁 جایزه: {esc(lg['prize'])}")
            ends = lg.get("ends_at", "")[:16].replace("T", " ") if lg.get("ends_at") else "نامشخص"
            lines.append(f"   ⏱ پایان: {ends}\n")
        text = "\n".join(lines)
    kb = back_button("main_menu")
    if q is None:
        # V191: /league به‌صورت «دستور» قبلاً هیچ پیامی نمی‌داد — safe_edit_or_reply با q=None
        # ساکت None برمی‌گرداند و کاربر فقط استیکر می‌دید
        from handlers.common import respond
        await respond(update, ctx, text, kb, is_important=True)
        return
    await safe_edit_or_reply(q, text, kb)


async def league_join_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE, league_id: int):
    """کاربر به لیگ ملحق می‌شود"""
    try:
        q = update.callback_query
        user = update.effective_user
        db = await get_db()
        league = await get_league(db, league_id)
        if not league or league.get("status") != "active":
            await db.close()
            await q.answer("❌ این لیگ به پایان رسیده است!", show_alert=True)
            # آپدیت پیام به نتایج نهایی
            await update_league_message(update, ctx, league_id)
            return
        await ensure_user(db, user.id, user.username, user.first_name)
        success, msg = await join_league(db, league_id, user.id)
        await db.close()
        if success:
            await q.answer(f"✅ ثبت‌نام موفق!\n🏆 لیگ: {league['name']}\n📊 پیشرفت از این لحظه محاسبه می‌شود!", show_alert=True)
        else:
            await q.answer(f"⚠️ {msg}", show_alert=True)
        await update_league_message(update, ctx, league_id)
    except Exception as e:
        logger.error(f"league_join error: {e}", exc_info=True)
        try:
            await update.callback_query.answer("❌ خطا!", show_alert=True)
        except:
            pass


async def league_update_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE, league_id: int):
    """بروزرسانی دستی لیست شرکت‌کنندگان"""
    try:
        q = update.callback_query
        db = await get_db()
        league = await get_league(db, league_id)
        await db.close()
        if not league:
            await q.answer("❌ لیگ یافت نشد!", show_alert=True)
            return
        if league.get("status") == "ended":
            await q.answer("❌ این لیگ به پایان رسیده است!", show_alert=True)
            # آپدیت پیام به نتایج نهایی
            await update_league_message(update, ctx, league_id)
            return
        await q.answer("🔄 بروزرسانی شد!")
        await update_league_message(update, ctx, league_id)
    except Exception as e:
        logger.error(f"league_update error: {e}", exc_info=True)


async def update_league_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE, league_id: int):
    """بروزرسانی پیام لیگ با لیست شرکت‌کنندگان
    اگه لیگ تموم شده، فقط نتایج و برندگان رو نشون می‌ده بدون دکمه شرکت/بروزرسانی"""
    try:
        q = update.callback_query
        db = await get_db()
        league = await get_league(db, league_id)
        if not league:
            await db.close()
            return
        # V81: اگه لیگ تموم شده، فقط نتایج رو نشون بده
        if league.get("status") == "ended":
            # دریافت برندگان
            w1_id = league.get("winner1_id")
            w2_id = league.get("winner2_id")
            w3_id = league.get("winner3_id")
            w1_name = await get_user_name_safe(w1_id)
            w2_name = await get_user_name_safe(w2_id)
            w3_name = await get_user_name_safe(w3_id)
            # دریافت امتیازها
            participants = await get_league_participants(db, league_id)
            w1_score = 0
            w2_score = 0
            w3_score = 0
            if participants:
                if len(participants) > 0:
                    w1_score = participants[0]["score"]
                if len(participants) > 1:
                    w2_score = participants[1]["score"]
                if len(participants) > 2:
                    w3_score = participants[2]["score"]
            # متن نتایج نهایی
            text = (
                f"🏆 <b>لیگ به پایان رسید: {esc(league['name'])}</b> 🏆\n\n"
                f"📊 <b>نوع:</b> {LEAGUE_TYPE_NAMES.get(league['type'], league['type'])}\n"
                f"🎁 <b>جایزه اصلی:</b> {esc(league.get('prize', 'نامشخص'))}\n\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🥇 <b>نفر اول:</b> {w1_name}\n"
                f"   📊 امتیاز: <code>{to_persian_num(w1_score)}</code>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
            )
            if w2_id:
                text += (
                    f"🥈 <b>نفر دوم:</b> {w2_name}\n"
                    f"   📊 امتیاز: <code>{to_persian_num(w2_score)}</code>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━\n"
                )
            if w3_id:
                text += (
                    f"🥉 <b>نفر سوم:</b> {w3_name}\n"
                    f"   📊 امتیاز: <code>{to_persian_num(w3_score)}</code>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━\n"
                )
            text += f"\n🎉 تبریک به برندگان!"
            await db.close()
            # فقط دکمه بستن
            from utils.keyboards import back_button
            await safe_edit_or_reply(q, text, back_button("main_menu"), parse_mode="HTML")
            return
        # لیگ هنوز فعاله - نمایش معمولی
        participants = await get_league_participants(db, league_id)
        # ساخت متن لیست شرکت‌کنندگان
        if not participants:
            participants_text = "<i>هنوز کسی ثبت‌نام نکرده است</i>"
        else:
            lines = []
            medals = ["🥇", "🥈", "🥉"] + ["🔹"] * 100
            for i, p in enumerate(participants):
                lines.append(f"{medals[i]} {esc(p['name'])} - <code>{to_persian_num(p['score'])}</code>")
            participants_text = "\n".join(lines)
        # ساخت متن کامل
        announce = LEAGUE_ANNOUNCE.format(
            name=esc(league["name"]),
            type=LEAGUE_TYPE_NAMES.get(league["type"], league["type"]),
            prize=esc(league["prize"]),
            duration=to_persian_num(league["duration_hours"]),
            participants=participants_text
        )
        from utils.keyboards import league_join_kb
        kb = league_join_kb(league_id)
        await db.close()
        await safe_edit_or_reply(q, announce, kb, parse_mode="HTML")
    except Exception as e:
        logger.error(f"update_league_message error: {e}", exc_info=True)


async def league_update_tick(ctx):
    """V81: تیک پایان لیگ - چک لیگ‌های منقضی شده و اجرای پایان"""
    try:
        db = await get_db()
        # پیدا کردن لیگ‌های فعالی که زمانشون تموم شده
        now = datetime.now(timezone.utc).isoformat()
        async with db.execute(
            "SELECT id FROM leagues WHERE status = 'active' AND ends_at <= ?",
            (now,)
        ) as cur:
            expired_leagues = await cur.fetchall()
        await db.close()
        # اجرای league_end_job برای هر لیگ منقضی شده
        for row in expired_leagues:
            league_id = row["id"]
            try:
                # ساخت یک ctx موقت برای فراخوانی league_end_job
                ctx.job_queue.run_once(
                    league_end_job, 1,
                    data={"league_id": league_id},
                    name=f"league_end_recovery_{league_id}"
                )
            except Exception as e:
                logger.error(f"league_end_recovery {league_id}: {e}")
    except Exception as e:
        logger.error(f"league_update_tick error: {e}", exc_info=True)


async def league_end_check_tick(ctx):
    """V81: چک لیگ‌های منقضی شده و اجرای پایان - مستقل از job_queue"""
    try:
        db = await get_db()
        now = datetime.now(timezone.utc).isoformat()
        async with db.execute(
            "SELECT id FROM leagues WHERE status = 'active' AND ends_at <= ?",
            (now,)
        ) as cur:
            expired_leagues = await cur.fetchall()
        await db.close()
        for row in expired_leagues:
            league_id = row["id"]
            logger.info(f"League {league_id} expired, scheduling end_job")
            # زمان‌بندی فوری
            try:
                ctx.job_queue.run_once(
                    league_end_job, 1,
                    data={"league_id": league_id},
                    name=f"league_end_check_{league_id}_{datetime.now(timezone.utc).timestamp()}"
                )
            except Exception as e:
                logger.error(f"Failed to schedule league_end for {league_id}: {e}")
    except Exception as e:
        logger.error(f"league_end_check_tick error: {e}", exc_info=True)


# ==================== پیام همگانی ====================
async def admin_broadcast_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی پیام همگانی"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    await safe_edit_or_reply(q, BROADCAST_MENU_MSG, admin_broadcast_kb(), parse_mode="HTML")


async def broadcast_target_selected(update: Update, ctx: ContextTypes.DEFAULT_TYPE, target: str):
    """انتخاب مخاطب - درخواست پیام"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "broadcast_message", "target": target}
    target_names = {"pm": "📩 پیویها", "group": "👥 گپ‌ها", "both": "🌐 مشترک"}
    text = (
        f"📢 <b>پیام همگانی</b>\n\n"
        f"🎯 مخاطب: {target_names.get(target, target)}\n\n"
        f"📝 پیام خود را بفرست (HTML پشتیبانی می‌شود):"
    )
    _prompt_msg = await safe_edit_or_reply(q, text, back_button("admin_broadcast"), parse_mode="HTML")
    from handlers.common import attach_prompt_id
    attach_prompt_id(q.from_user.id, "broadcast_message", _prompt_msg)


async def broadcast_message_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دریافت پیام همگانی - نمایش تأییدیه"""
    user = update.effective_user
    if not is_admin(user.id):
        return False
    op = ADMIN_OPS.get(user.id)
    if not op or op.get("action") != "broadcast_message":
        return False
    message = update.message.text or ""
    if not message:
        await update.message.reply_text("❌ پیام خالی است!")
        return True
    target = op["target"]
    target_names = {"pm": "📩 پیویها", "group": "👥 گپ‌ها", "both": "🌐 مشترک"}
    # شمارش
    db = await get_db()
    if target in ("pm", "both"):
        async with db.execute("SELECT COUNT(*) FROM users") as cur:
            pm_count = (await cur.fetchone())[0]
    if target in ("group", "both"):
        groups = await get_all_groups()
        group_count = len(groups)
    count = 0
    if target == "pm":
        count = pm_count
    elif target == "group":
        count = group_count
    else:
        count = pm_count + group_count
    text = BROADCAST_CONFIRM.format(
        target=target_names.get(target, target),
        message=message,
        count=to_persian_num(count)
    )
    op["message"] = message
    kb = broadcast_confirm_kb(target, message)
    await update.message.reply_text(text, reply_markup=kb, parse_mode="HTML")
    return True


async def broadcast_do_send(update: Update, ctx: ContextTypes.DEFAULT_TYPE, target: str):
    """ارسال پیام همگانی"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer("📢 در حال ارسال...", show_alert=False)
    op = ADMIN_OPS.get(q.from_user.id)
    if not op or op.get("action") != "broadcast_message":
        await q.answer("خطا! عملیات نامعتبر", show_alert=True)
        return
    message = op.get("message", "")
    ADMIN_OPS.pop(q.from_user.id, None)
    sent = 0
    pinned = 0
    # ارسال به پیوی‌ها
    if target in ("pm", "both"):
        db = await get_db()
        async with db.execute("SELECT user_id FROM users") as cur:
            rows = await cur.fetchall()
        for row in rows:
            try:
                await ctx.bot.send_message(row["user_id"], message, parse_mode="HTML")
                sent += 1
                await asyncio.sleep(0.05)
            except:
                pass
        await db.close()
    # ارسال به گپ‌ها و پین
    if target in ("group", "both"):
        groups = await get_all_groups()
        for chat_id in groups:
            try:
                # V136: هیچ پیامی سنجاق نمی‌شود
                await ctx.bot.send_message(chat_id, message, parse_mode="HTML")
                sent += 1
                await asyncio.sleep(0.05)
            except:
                pass
    target_names = {"pm": "📩 پیویها", "group": "👥 گپ‌ها", "both": "🌐 مشترک"}
    text = BROADCAST_SENT.format(
        target=target_names.get(target, target),
        count=to_persian_num(sent),
        pinned=to_persian_num(pinned)
    )
    await safe_edit_or_reply(q, text, back_button("admin_panel"), parse_mode="HTML")
