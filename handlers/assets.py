"""
دارایی و تبدیل - بانک و صرافی
"""
import logging
from datetime import datetime, timezone
from telegram import Update
from telegram.ext import ContextTypes
from db import (get_user, ensure_user, update_user, get_db,
                create_bank_deposit, get_user_deposits, withdraw_bank_deposit,
                BANK_INTEREST_RATES, BANK_MAX_DURATION_DAYS, BANK_WITHDRAW_FEE,
                EXCHANGE_RATES, EXCHANGE_FEE, convert_amount, do_exchange)
from utils.keyboards import (bank_menu_kb, bank_deposit_kb, exchange_menu_kb, back_button,
                              safe_edit_or_reply, assets_menu_kb)
from utils.helpers import format_big, touch_user, to_persian_num, esc
from config import ADMIN_ID
from handlers.common import respond
from handlers.admin import ADMIN_OPS

logger = logging.getLogger(__name__)


async def assets_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی دارایی و تبدیل"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        # V195 (فرمان مالک): داراییِ پیشرفته — نمایِ کامل و دقیقِ ثروت با k/m
        from utils.helpers import format_big as _fb
        async with db.execute(
                "SELECT COUNT(*), COALESCE(SUM(amount),0) FROM bank_deposits "
                "WHERE user_id=? AND status='active'", (user.id,)) as cur:
            dep_n, dep_sum = await cur.fetchone()
        machine_lines = ""
        try:
            async with db.execute(
                    "SELECT machine_type, level FROM machines WHERE user_id=?", (user.id,)) as cur:
                mrows = await cur.fetchall()
            names = {"gold": "💎 دستگاه فرعونی", "wheat": "🌾 دستگاه گندمی"}
            machine_lines = " | ".join(
                f"{names.get(mt, mt)} ل{to_persian_num(lv)}" for mt, lv in mrows)
        except Exception:
            machine_lines = ""
        house_n, stars, food_sum, pet_n = 0, 0, 0, 0
        try:
            async with db.execute("SELECT COUNT(*) FROM houses WHERE owner_id=?", (user.id,)) as cur:
                house_n = (await cur.fetchone())[0]
            async with db.execute(
                    "SELECT COALESCE(SUM(stars),0) FROM pyramids_stars WHERE user_id=?", (user.id,)) as cur:
                stars = (await cur.fetchone())[0]
            async with db.execute(
                    "SELECT COALESCE(SUM(count),0) FROM army_food WHERE user_id=?", (user.id,)) as cur:
                food_sum = (await cur.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM pets WHERE user_id=?", (user.id,)) as cur:
                pet_n = (await cur.fetchone())[0]
        except Exception:
            pass
        await db.close()
        text = (
            "💰 <b>دارایی و تبدیل</b> 💰\n\n"
            "═══ 🏛 نمایِ کاملِ دارایی ═══\n\n"
            f"🪙 طلا: <code>{_fb(u['gold'])}</code>\n"
            f"🌾 گندم: <code>{_fb(u['wheat'])}</code>\n"
            f"🪨 سنگ: <code>{_fb(u['stone'])}</code>\n"
            f"🪵 چوب: <code>{_fb(u['wood'])}</code>\n"
            f"💎 اعتبار: <code>{_fb(u['credit'])}</code>\n\n"
            f"🏦 سپرده‌های بانکی: <code>{to_persian_num(dep_n)}</code> قلم = <code>{_fb(dep_sum)}</code> طلا\n"
            + (f"⚙️ دستگاه‌ها: {machine_lines}\n" if machine_lines else "")
            + f"🏠 خانه‌های فرعونی: <code>{to_persian_num(house_n)}</code> | "
              f"⭐ ستاره‌های اهرام: <code>{to_persian_num(stars)}/10</code>\n"
            f"🐾 حیوانات: <code>{to_persian_num(pet_n)}</code> | "
              f"🍖🍲 آذوقهٔ لشکر (کل): <code>{_fb(food_sum)}</code>\n\n"
            "══════════════════\n"
            "💰 <b>منابع</b> - مشاهده منابع فعلی\n"
            "🏦 <b>بانک</b> - سپرده‌گذاری طلا با سود\n"
            "💱 <b>صرافی</b> - تبدیل منابع به یکدیگر\n"
        )
        await respond(update, ctx, text, assets_menu_kb(), is_important=True)
    except Exception as e:
        logger.error(f"assets_menu error: {e}", exc_info=True)


# ==================== بانک ====================
async def bank_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی بانک"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        deposits = await get_user_deposits(db, user.id)
        total_deposited = sum(d["amount"] for d in deposits)
        await db.close()
        text = (
            "🏦 <b>بانک فرعون</b> 🏦\n\n"
            f"💰 طلای نقد شما: <code>{format_big(u['gold'])}</code>\n"
            f"📥 طلا در سپرده: <code>{to_persian_num(total_deposited)}</code>\n"
            f"📊 تعداد سپرده فعال: <code>{to_persian_num(len(deposits))}</code>\n\n"
            "💡 <b>نحوه کار:</b>\n"
            "• طلا را برای مدت 1 تا 30 روز سپرده‌گذاری کن\n"
            "• سود روزانه بر اساس مدت زمان محاسبه میشه\n"
            "• کارمزد برداشت: 0.2٪ به بیت‌المال\n\n"
            "📈 <b>نرخ سود روزانه:</b>\n"
            "• 1 روز: 1.5٪ - برداشت در زمان دلخواه\n"
            "• 7 روز: 2.5٪ - برداشت حداقل 2 روز بعد\n"
            "• 14 روز: 3.5٪ - برداشت حداقل 9 روز بعد\n"
            "• 30 روز: 5٪ - برداشت حداقل 17 روز بعد"
        )
        await respond(update, ctx, text, bank_menu_kb(), is_important=True)
    except Exception as e:
        logger.error(f"bank_menu error: {e}", exc_info=True)


async def bank_deposit_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """انتخاب مدت سپرده‌گذاری - بعد باید مقدار طلا وارد بشه"""
    try:
        text = (
            "💵 <b>سپرده‌گذاری طلا</b>\n\n"
            "⏱ مدت زمان سپرده را انتخاب کن:\n\n"
            "💡 بعد از انتخاب مدت، مقدار طلایی که می‌خوای سپرده‌گذاری کنی را بفرست."
        )
        await respond(update, ctx, text, bank_deposit_kb(), is_important=True)
    except Exception as e:
        logger.error(f"bank_deposit_menu error: {e}", exc_info=True)


async def bank_deposit_select_duration(update: Update, ctx: ContextTypes.DEFAULT_TYPE, duration_days: int):
    """کاربر مدت را انتخاب کرد - حالا مقدار طلا را وارد کنه"""
    try:
        q = update.callback_query
        user = update.effective_user
        rate = BANK_INTEREST_RATES.get(duration_days, 0.01)
        ADMIN_OPS[user.id] = {
            "action": "bank_deposit",
            "duration_days": duration_days,
            "rate": rate,
        }
        await q.answer()
        text = (
            f"💵 <b>سپرده‌گذاری - {to_persian_num(duration_days)} روز</b>\n\n"
            f"📈 نرخ سود روزانه: <b>{to_persian_num(int(rate * 1000) / 10)}٪</b>\n\n"
            f"📝 مقدار طلایی که می‌خوای سپرده‌گذاری کنی را بفرست:"
        )
        _msg = await safe_edit_or_reply(q, text, back_button("bank_deposit_menu"), parse_mode="HTML")
        # V136: الزام ریپلای روی پیام سوال
        from handlers.common import attach_prompt_id
        attach_prompt_id(user.id, "bank_deposit", _msg)
    except Exception as e:
        logger.error(f"bank_deposit_select error: {e}", exc_info=True)


async def bank_deposit_amount_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دریافت مقدار طلا برای سپرده‌گذاری"""
    try:
        user = update.effective_user
        op = ADMIN_OPS.get(user.id)
        if not op or op.get("action") != "bank_deposit":
            return False
        text = (update.message.text or "").strip()
        from utils.helpers import parse_amount
        amount = parse_amount(text)
        if amount is None:
            await update.message.reply_text(
                "❌ مقدار معتبر نیست! مثلاً: <code>250k</code> یا <code>2m</code> یا <code>1000000</code>",
                parse_mode="HTML")
            return True
        if amount <= 0:
            await update.message.reply_text("❌ مقدار باید بیشتر از صفر باشد!")
            return True
        duration_days = op["duration_days"]
        db = await get_db()
        u = await get_user(db, user.id)
        if not u:
            await db.close()
            return True
        if u["gold"] < amount:
            await db.close()
            await update.message.reply_text(f"❌ طلا کافی نیست! موجودی: {format_big(u['gold'])}")
            return True
        # ایجاد سپرده
        await update_user(db, user.id, gold=u["gold"] - amount)
        deposit_id = await create_bank_deposit(db, user.id, amount, duration_days)
        await db.close()
        ADMIN_OPS.pop(user.id, None)
        # محاسبه سود پیش‌بینی شده
        rate = BANK_INTEREST_RATES.get(duration_days, 0.01)
        predicted_interest = int(amount * rate * duration_days)
        total = amount + predicted_interest
        fee = int(total * BANK_WITHDRAW_FEE)
        payout = total - fee
        text = (
            f"✅ <b>سپرده‌گذاری موفق!</b>\n\n"
            f"💰 مقدار: <code>{format_big(amount)}</code> طلا\n"
            f"⏱ مدت: <b>{to_persian_num(duration_days)} روز</b>\n"
            f"📈 نرخ سود: <b>{to_persian_num(int(rate * 1000) / 10)}٪ روزانه</b>\n\n"
            f"📊 <b>پیش‌بینی در پایان مدت:</b>\n"
            f"   💵 سود: +{format_big(predicted_interest)} طلا\n"
            f"   💰 کل: {format_big(total)} طلا\n"
            f"   💸 کارمزد برداشت ({to_persian_num(int(BANK_WITHDRAW_FEE * 1000) / 10)}٪): -{format_big(fee)} طلا\n"
            f"   ✅ دریافتی نهایی: <b>{format_big(payout)} طلا</b>\n\n"
            f"🆔 شناسه سپرده: <code>{to_persian_num(deposit_id)}</code>"
        )
        await update.message.reply_text(text, parse_mode="HTML",
                                         reply_markup=back_button("bank_menu"))
        return True
    except Exception as e:
        logger.error(f"bank_deposit_amount error: {e}", exc_info=True)
        return False


async def bank_list_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش سپرده‌های فعال کاربر"""
    try:
        user = update.effective_user
        db = await get_db()
        deposits = await get_user_deposits(db, user.id)
        await db.close()
        if not deposits:
            text = "📋 <b>شما هیچ سپرده فعالی ندارید</b>"
        else:
            lines = ["📋 <b>سپرده‌های فعال شما</b>\n"]
            for d in deposits:
                now = datetime.now(timezone.utc)
                deposited_at = datetime.fromisoformat(d["deposited_at"])
                days_passed = max(0, (now - deposited_at).days)
                current_interest = int(d["amount"] * d["interest_rate"] * days_passed)
                withdraw_at = datetime.fromisoformat(d["withdraw_at"])
                days_left = max(0, (withdraw_at - now).days)
                lines.append(f"🆔 <code>{to_persian_num(d['id'])}</code> - {to_persian_num(d['amount'])} طلا")
                lines.append(f"   ⏱ مدت: {to_persian_num(d['duration_days'])} روز | گذشت: {to_persian_num(days_passed)} روز | باقی: {to_persian_num(days_left)} روز")
                lines.append(f"   📈 سود فعلی: +{to_persian_num(current_interest)} طلا")
                lines.append(f"   💵 جمع: {to_persian_num(d['amount'] + current_interest)} طلا")
                lines.append("")
            text = "\n".join(lines)
        await respond(update, ctx, text, back_button("bank_menu"), is_important=True)
    except Exception as e:
        logger.error(f"bank_list error: {e}", exc_info=True)


async def bank_withdraw_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی برداشت - کاربر شناسه سپرده را وارد کنه"""
    try:
        user = update.effective_user
        db = await get_db()
        deposits = await get_user_deposits(db, user.id)
        await db.close()
        if not deposits:
            await respond(update, ctx, "📋 شما هیچ سپرده فعالی ندارید!", back_button("bank_menu"))
            return
        ADMIN_OPS[user.id] = {"action": "bank_withdraw"}
        lines = ["📥 <b>برداشت سپرده</b>\n", "📋 <b>سپرده‌های فعال:</b>\n"]
        for d in deposits:
            lines.append(f"🆔 <code>{to_persian_num(d['id'])}</code> - {to_persian_num(d['amount'])} طلا")
        lines.append("\n📝 شناسه سپرده‌ای که می‌خوای برداشت کنی را بفرست:")
        _msg = None
        if update.callback_query:
            from utils.keyboards import safe_edit_or_reply
            _msg = await safe_edit_or_reply(update.callback_query, "\n".join(lines),
                                            back_button("bank_menu"), parse_mode="HTML")
        else:
            _msg = await update.message.reply_text("\n".join(lines), reply_markup=back_button("bank_menu"),
                                                   parse_mode="HTML")
        # V136: الزام ریپلای روی پیام سوال
        from handlers.common import attach_prompt_id
        attach_prompt_id(user.id, "bank_withdraw", _msg)
    except Exception as e:
        logger.error(f"bank_withdraw_menu error: {e}", exc_info=True)


async def bank_withdraw_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دریافت شناسه سپرده برای برداشت"""
    try:
        user = update.effective_user
        op = ADMIN_OPS.get(user.id)
        if not op or op.get("action") != "bank_withdraw":
            return False
        text = (update.message.text or "").strip()
        try:
            deposit_id = int(text)
        except ValueError:
            await update.message.reply_text("❌ شناسه باید عدد باشد!")
            return True
        db = await get_db()
        success, msg, payout, interest, fee = await withdraw_bank_deposit(db, deposit_id, ADMIN_ID)
        if success:
            u = await get_user(db, user.id)
            await update_user(db, user.id, gold=u["gold"] + payout)
            await db.close()
            ADMIN_OPS.pop(user.id, None)
            text = (
                f"✅ <b>برداشت موفق!</b>\n\n"
                f"💰 دریافتی شما: <b>{to_persian_num(payout)} طلا</b>\n"
                f"📈 سود کسب شده: +{to_persian_num(interest)} طلا\n"
                f"💸 کارمزد برداشت ({to_persian_num(int(BANK_WITHDRAW_FEE * 1000) / 10)}٪): -{to_persian_num(fee)} طلا (به بیت‌المال)"
            )
            await update.message.reply_text(text, parse_mode="HTML",
                                             reply_markup=back_button("bank_menu"))
        else:
            await db.close()
            await update.message.reply_text(f"❌ {msg}")
        return True
    except Exception as e:
        logger.error(f"bank_withdraw_received error: {e}", exc_info=True)
        return False


# ==================== صرافی ====================
async def exchange_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی صرافی"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await db.close()
        text = (
            "💱 <b>صرافی فرعون</b> 💱\n\n"
            "💰 <b>موجودی شما:</b>\n"
            f"   🪙 طلا: <code>{format_big(u['gold'])}</code>\n"
            f"   🌾 گندم: <code>{format_big(u['wheat'])}</code>\n"
            f"   🪨 سنگ: <code>{format_big(u['stone'])}</code>\n"
            f"   🪵 چوب: <code>{format_big(u['wood'])}</code>\n\n"
            "📊 <b>نرخ تبدیل (نسبت به طلا):</b>\n"
            f"   🌾 گندم: 10 = 1 طلا\n"
            f"   🪨 سنگ: 5 = 1 طلا\n"
            f"   🪵 چوب: ~6.67 = 1 طلا\n\n"
            "💸 <b>کارمزد:</b> 5٪ به بیت‌المال\n\n"
            "💡 نوع تبدیل را انتخاب کن:"
        )
        await respond(update, ctx, text, exchange_menu_kb(), is_important=True)
    except Exception as e:
        logger.error(f"exchange_menu error: {e}", exc_info=True)


# نگاشت دکمه‌های صرافی به (from_res, to_res)
EXCHANGE_BUTTONS = {
    "ex_gold_wheat": ("gold", "wheat"),
    "ex_gold_stone": ("gold", "stone"),
    "ex_gold_wood": ("gold", "wood"),
    "ex_wheat_gold": ("wheat", "gold"),
    "ex_stone_gold": ("stone", "gold"),
    "ex_wood_gold": ("wood", "gold"),
}

RES_NAMES = {"gold": "🪙 طلا", "wheat": "🌾 گندم", "stone": "🪨 سنگ", "wood": "🪵 چوب"}


async def exchange_select_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, button_key: str):
    """کاربر نوع تبدیل را انتخاب کرد - حالا مقدار را وارد کنه"""
    try:
        q = update.callback_query
        user = update.effective_user
        pair = EXCHANGE_BUTTONS.get(button_key)
        if not pair:
            await q.answer("تبدیل نامعتبر!", show_alert=True)
            return
        from_res, to_res = pair
        ADMIN_OPS[user.id] = {
            "action": "exchange",
            "from_res": from_res,
            "to_res": to_res,
        }
        await q.answer()
        text = (
            f"💱 <b>تبدیل {RES_NAMES[from_res]} ← {RES_NAMES[to_res]}</b>\n\n"
            f"📝 مقدار {RES_NAMES[from_res]} که می‌خوای تبدیل کنی را بفرست:"
        )
        _msg = await safe_edit_or_reply(q, text, back_button("exchange_menu"), parse_mode="HTML")
        # V136: الزام ریپلای روی پیام سوال
        from handlers.common import attach_prompt_id
        attach_prompt_id(user.id, "exchange", _msg)
    except Exception as e:
        logger.error(f"exchange_select error: {e}", exc_info=True)


async def exchange_amount_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دریافت مقدار برای تبدیل"""
    try:
        user = update.effective_user
        op = ADMIN_OPS.get(user.id)
        if not op or op.get("action") != "exchange":
            return False
        text = (update.message.text or "").strip()
        from utils.helpers import parse_amount
        amount = parse_amount(text)
        if amount is None:
            await update.message.reply_text(
                "❌ مقدار معتبر نیست! مثلاً: <code>250k</code> یا <code>2m</code> یا <code>1000000</code>",
                parse_mode="HTML")
            return True
        from_res = op["from_res"]
        to_res = op["to_res"]
        db = await get_db()
        success, msg, received, fee = await do_exchange(db, user.id, from_res, to_res, amount, ADMIN_ID)
        await db.close()
        ADMIN_OPS.pop(user.id, None)
        if success:
            text = (
                f"✅ <b>تبدیل موفق!</b>\n\n"
                f"📊 <b>جزئیات:</b>\n"
                f"   🔸 از: {format_big(amount)} {RES_NAMES[from_res]}\n"
                f"   🔹 به: <b>{format_big(received)} {RES_NAMES[to_res]}</b>\n"
                f"   💸 کارمزد (5٪): {format_big(fee)} طلا (به بیت‌المال)"
            )
            await update.message.reply_text(text, parse_mode="HTML",
                                             reply_markup=back_button("exchange_menu"))
        else:
            await update.message.reply_text(f"❌ {msg}")
        return True
    except Exception as e:
        logger.error(f"exchange_amount error: {e}", exc_info=True)
        return False
