"""
ویژگی‌های جدید V66:
- قرض/وام با جریمه سنگین
- باکس شانسی
- سیستم ساخت
- خبرنامه فرعون
- پیمان عدم حمله
- جام جهانی فرعون
"""
import logging, random, asyncio
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import (get_db, ensure_user, get_user, update_user, get_all_buildings,
                production_rate, storage_capacity, BUILDING_INFO,
                get_army_units, army_total_power, get_defense_tower, defense_total_power,
                add_army_units, add_inventory, get_all_groups, get_active_leagues,
                get_army_food)
from utils.helpers import format_big, touch_user, to_persian_num, esc, progress_bar_unified, send_typing_action
from utils.keyboards import back_button, IKB, COLOR_GREEN, COLOR_BLUE, COLOR_RED, COLOR_YELLOW


# V84: helper برای دکمه برگشت صحیح
async def _get_back_target(update, ctx):
    """دریافت target صحیح برای دکمه برگشت بر اساس منوی فعلی کاربر"""
    try:
        from db import get_player_level_safe
        from db import get_db, get_user
        db = await get_db()
        u = await get_user(db, update.effective_user.id)
        await db.close()
        level = get_player_level_safe(u, update.effective_user.id)
        if level >= 3:
            return "advanced_menu"
    except:
        pass
    return "main_menu"


from config import ADMIN_ID
from handlers.common import respond
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)


# ==================== 1. سیستم قرض/وام ====================
LOAN_INTEREST_RATE = 0.15  # 15٪ سود
LOAN_MAX_AMOUNT = 50000
LOAN_DURATION_DAYS = 7
LOAN_PENALTY_PER_DAY = 0.05  # 5٪ جریمه برای هر روز تاخیر
LOAN_DEFAULT_DAYS = 3  # بعد از 3 روز تاخیر، 80٪ منابع غارت می‌شه
LOAN_DEFAULT_PENALTY = 0.80  # 80٪ از منابع
LOAN_BAN_DAYS = 15  # 15 روز ممنوعیت قرض بعد از عدم پرداخت


async def cmd_loan(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """سیستم قرض با جریمه سنگین"""
    try:
        user = update.effective_user
        await send_typing_action(update, ctx)
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        # بررسی ممنوعیت قرض
        async with db.execute("SELECT * FROM loans WHERE user_id = ? AND status = 'defaulted' ORDER BY paid_at DESC LIMIT 1", (user.id,)) as cur:
            defaulted = await cur.fetchone()
        ban_until = None
        if defaulted:
            cols = [d[0] for d in cur.description]
            d_loan = dict(zip(cols, defaulted))
            if d_loan.get("paid_at"):
                paid_at = datetime.fromisoformat(d_loan["paid_at"])
                ban_until = paid_at + timedelta(days=LOAN_BAN_DAYS)
                if datetime.now(timezone.utc) < ban_until:
                    days_left = (ban_until - datetime.now(timezone.utc)).days
                    await db.close()
                    await respond(update, ctx,
                        f"🚫 <b>شما نمی‌تونی قرض بگیری!</b>\n\n"
                        f"💀 وام قبلی‌ت رو دیر پرداخت کردی!\n"
                        f"⏰ {to_persian_num(days_left)} روز دیگه می‌تونی قرض بگیری.",
                        back_button("advanced_menu"))
                    return
        # بررسی وام‌های فعال
        async with db.execute("SELECT * FROM loans WHERE user_id = ? AND status = 'active'", (user.id,)) as cur:
            active_loans = [dict(zip([d[0] for d in cur.description], r)) for r in await cur.fetchall()]
        # چک کردن وام‌های تاخیری
        async with db.execute("SELECT * FROM loans WHERE user_id = ? AND status = 'overdue'", (user.id,)) as cur:
            overdue_loans = [dict(zip([d[0] for d in cur.description], r)) for r in await cur.fetchall()]
        await db.close()
        
        if active_loans or overdue_loans:
            all_loans = active_loans + overdue_loans
            lines = ["💰 <b>وام‌های فعال شما</b>\n"]
            for loan in all_loans:
                now = datetime.now(timezone.utc)
                due_at = datetime.fromisoformat(loan["due_at"])
                days_left = (due_at - now).days
                total_due = loan["total_due"]
                if days_left < 0:
                    penalty = int(total_due * LOAN_PENALTY_PER_DAY * abs(days_left))
                    total_due += penalty
                    if abs(days_left) >= LOAN_DEFAULT_DAYS:
                        lines.append(f"🆔 <code>{loan['id']}</code> - {to_persian_num(loan['amount'])} طلا")
                        lines.append(f"   🚨 <b>تاخیر {to_persian_num(abs(days_left))} روز!</b>")
                        lines.append(f"   💀 <b>هشدار: 80٪ منابع شما غارت خواهد شد!</b>")
                        lines.append(f"   💰 مجموع: <b>{to_persian_num(total_due)} طلا</b>\n")
                    else:
                        lines.append(f"🆔 <code>{loan['id']}</code> - {to_persian_num(loan['amount'])} طلا")
                        lines.append(f"   ⏰ <b>تاخیر {to_persian_num(abs(days_left))} روز!</b>")
                        lines.append(f"   💸 جریمه: +{to_persian_num(penalty)} طلا")
                        lines.append(f"   💰 مجموع: <b>{to_persian_num(total_due)} طلا</b>")
                        lines.append(f"   ⚠️ <b>{to_persian_num(LOAN_DEFAULT_DAYS - abs(days_left))} روز تا غارت 80٪!</b>\n")
                else:
                    lines.append(f"🆔 <code>{loan['id']}</code> - {to_persian_num(loan['amount'])} طلا")
                    lines.append(f"   ⏰ {to_persian_num(days_left)} روز مهلت")
                    lines.append(f"   💰 مجموع: {to_persian_num(total_due)} طلا\n")
            lines.append("💡 برای پرداخت: <code>/repay</code>")
            kb = KB([
                [IKB("💳 پرداخت وام", "loan_repay_menu", COLOR_GREEN)],
                [IKB("🔙 برگشت", "main_menu", COLOR_BLUE)],
            ])
        else:
            lines = [
                "💰 <b>بانک قرض فرعون</b>\n\n",
                "💸 تا 50000 طلا قرض بگیر!\n",
                f"📊 سود: {to_persian_num(int(LOAN_INTEREST_RATE * 100))}٪\n",
                f"⏰ مهلت: {to_persian_num(LOAN_DURATION_DAYS)} روز\n",
                f"⚠️ جریمه تاخیر: {to_persian_num(int(LOAN_PENALTY_PER_DAY * 100))}٪ در روز\n",
                f"💀 بعد از {to_persian_num(LOAN_DEFAULT_DAYS)} روز تاخیر: 80٪ منابع غارت می‌شه!\n",
                f"🚫 بعد از غارت: {to_persian_num(LOAN_BAN_DAYS)} روز قرض ممنوع!\n\n",
                "💡 برای قرض: <code>/loan &lt;مقدار&gt;</code>\n",
                "مثال: <code>/loan 10000</code>",
            ]
            kb = back_button("advanced_menu")
        await respond(update, ctx, "\n".join(lines), kb, is_important=True)
    except Exception as e:
        logger.error(f"cmd_loan error: {e}", exc_info=True)


async def cmd_take_loan(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/loan <amount> - گرفتن وام"""
    try:
        user = update.effective_user
        args = ctx.args if ctx.args else []
        if not args:
            await cmd_loan(update, ctx)
            return
        try:
            amount = int(args[0])
        except ValueError:
            await update.message.reply_text("❌ مقدار باید عدد باشد!", parse_mode="HTML")
            return
        if amount <= 0 or amount > LOAN_MAX_AMOUNT:
            await update.message.reply_text(f"❌ مقدار باید بین 1 و {to_persian_num(LOAN_MAX_AMOUNT)} باشد!", parse_mode="HTML")
            return
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        # بررسی ممنوعیت
        async with db.execute("SELECT * FROM loans WHERE user_id = ? AND status = 'defaulted' ORDER BY paid_at DESC LIMIT 1", (user.id,)) as cur:
            defaulted = await cur.fetchone()
        if defaulted:
            cols = [d[0] for d in cur.description]
            d_loan = dict(zip(cols, defaulted))
            if d_loan.get("paid_at"):
                paid_at = datetime.fromisoformat(d_loan["paid_at"])
                ban_until = paid_at + timedelta(days=LOAN_BAN_DAYS)
                if datetime.now(timezone.utc) < ban_until:
                    days_left = (ban_until - datetime.now(timezone.utc)).days
                    await db.close()
                    await update.message.reply_text(
                        f"🚫 نمی‌تونی قرض بگیری!\n⏰ {to_persian_num(days_left)} روز دیگه!",
                        parse_mode="HTML")
                    return
        # بررسی وام فعال
        async with db.execute("SELECT COUNT(*) FROM loans WHERE user_id = ? AND status IN ('active', 'overdue')", (user.id,)) as cur:
            active_count = (await cur.fetchone())[0]
        if active_count > 0:
            await db.close()
            await update.message.reply_text("❌ وام فعال داری! اول پرداخت کن.", parse_mode="HTML")
            return
        # محاسبه سود
        interest = int(amount * LOAN_INTEREST_RATE)
        total_due = amount + interest
        due_at = (datetime.now(timezone.utc) + timedelta(days=LOAN_DURATION_DAYS)).isoformat()
        await db.execute(
            "INSERT INTO loans (user_id, amount, interest_rate, taken_at, due_at, total_due, status) "
            "VALUES (?, ?, ?, ?, ?, ?, 'active')",
            (user.id, amount, LOAN_INTEREST_RATE, datetime.now(timezone.utc).isoformat(), due_at, total_due)
        )
        await update_user(db, user.id, gold=u["gold"] + amount)
        await db.commit()
        await db.close()
        await update.message.reply_text(
            f"✅ <b>وام گرفته شد!</b>\n\n"
            f"💰 مقدار: {to_persian_num(amount)} طلا\n"
            f"📊 سود: {to_persian_num(interest)} طلا\n"
            f"💳 مجموع: <b>{to_persian_num(total_due)} طلا</b>\n"
            f"⏰ مهلت: {to_persian_num(LOAN_DURATION_DAYS)} روز\n"
            f"💀 بعد از {to_persian_num(LOAN_DEFAULT_DAYS)} روز تاخیر: 80٪ غارت!\n\n"
            f"💡 پرداخت: <code>/repay</code>",
            parse_mode="HTML")
    except Exception as e:
        logger.error(f"cmd_take_loan error: {e}", exc_info=True)


async def cmd_repay(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/repay - پرداخت وام — V232 فیکس: با respond به‌جای message.reply_text
    (قبلاً وقتی از دکمهٔ «💳 پرداخت وام» می‌آمد update.message=None بود و
    کاربر هیچ پاسخی نمی‌گرفت)"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        async with db.execute("SELECT * FROM loans WHERE user_id = ? AND status = 'active'", (user.id,)) as cur:
            loans = [dict(zip([d[0] for d in cur.description], r)) for r in await cur.fetchall()]
        if not loans:
            await db.close()
            await respond(update, ctx, "✅ شما وام فعالی ندارید!")
            return
        total_owed = 0
        for loan in loans:
            now = datetime.now(timezone.utc)
            due_at = datetime.fromisoformat(loan["due_at"])
            days_overdue = max(0, (now - due_at).days)
            penalty = int(loan["total_due"] * LOAN_PENALTY_PER_DAY * days_overdue)
            total_owed = total_owed + loan["total_due"] + penalty
        if u["gold"] < total_owed:
            await db.close()
            await respond(update, ctx,
                f"💸 طلا کافی نیست!\n💰 نیاز: {to_persian_num(total_owed)} طلا\n💎 موجودی: {format_big(u['gold'])} طلا")
            return
        # پرداخت
        await update_user(db, user.id, gold=u["gold"] - total_owed)
        for loan in loans:
            await db.execute("UPDATE loans SET status = 'paid', paid_at = ? WHERE id = ?",
                           (datetime.now(timezone.utc).isoformat(), loan["id"]))
        await db.commit()
        await db.close()
        await respond(update, ctx,
            f"✅ <b>وام پرداخت شد!</b>\n💸 مجموع: {to_persian_num(total_owed)} طلا")
    except Exception as e:
        logger.error(f"cmd_repay error: {e}", exc_info=True)


# ==================== 3. باکس شانسی ====================
# V113: باکس شانسی حذف شد


# ==================== 5. سیستم ساخت ====================
CRAFT_RECIPES = {
    "meat_from_wheat": {"name": "🍖 گوشت از گندم", "inputs": {"wheat": 40, "stone": 20}, "output": ("food", "meat", 1), "minutes": 5},   # V113: 60% less
    "sword_from_wood": {"name": "⚔️ شمشیر از چوب", "inputs": {"wood": 40, "stone": 20}, "output": ("weapon", "آهنی", 1), "minutes": 10},  # V113: 60% less
    "soldier_from_resources": {"name": "⚔️ سرباز از منابع", "inputs": {"wheat": 200, "wood": 80, "stone": 80}, "output": ("army", "soldier", 1), "minutes": 15},  # V113: 60% less
    "wolf_from_resources": {"name": "🐺 گرگ از منابع", "inputs": {"wheat": 40, "wood": 20}, "output": ("army", "wolf", 1), "minutes": 6},  # V113: 60% less
}


async def _crafts_ensure(db):
    await db.execute("""CREATE TABLE IF NOT EXISTS crafts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
        recipe TEXT NOT NULL, qty INTEGER NOT NULL DEFAULT 1,
        ready_at TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0)""")


async def _crafts_deliver(db, uid, ctx=None):
    """ساخته‌هایِ آماده را تحویل می‌دهد — خروجی: [(نام, تعداد)]"""
    await _crafts_ensure(db)
    now_iso = datetime.now(timezone.utc).isoformat()
    async with db.execute("SELECT id, recipe, qty FROM crafts WHERE user_id=? AND done=0 AND ready_at<=?",
                          (int(uid), now_iso)) as cur:
        rows = await cur.fetchall()
    out = []
    for rid, rkey, qty in rows:
        recipe = CRAFT_RECIPES.get(rkey)
        if not recipe:
            continue
        out_type, out_name, out_qty = recipe["output"]
        total = int(out_qty) * int(qty)
        if out_type == "army":
            await add_army_units(db, uid, out_name, total)
        elif out_type == "food":
            from db import add_army_food
            await add_army_food(db, uid, out_name, total)
        else:
            await add_inventory(db, uid, out_type, out_name, total)
        await db.execute("UPDATE crafts SET done=1 WHERE id=?", (rid,))
        out.append((recipe["name"], total))
    return out


async def cmd_craft(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """سیستم ساخت"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        # V218: تحویلِ ساخته‌هایِ آماده + فهرستِ در-راه
        ready = await _crafts_deliver(db, user.id)
        now = datetime.now(timezone.utc)
        async with db.execute("SELECT recipe, qty, ready_at FROM crafts WHERE user_id=? AND done=0 ORDER BY ready_at",
                              (user.id,)) as cur:
            pend = await cur.fetchall()
        await db.commit()
        await db.close()
        lines = ["🔨 <b>کارگاهِ ساختِ امپراتوری</b> — V218\n"]
        if ready:
            for nm, tq in ready:
                lines.append(f"🎉 تحویل شد: <b>{nm} ×{to_persian_num(tq)}</b>")
            lines.append("")
        if pend:
            lines.append("⏳ <b>در راهِ کارگاه:</b>")
            for rkey, pqty, rat in pend:
                rc = CRAFT_RECIPES.get(rkey, {})
                try:
                    ra = datetime.fromisoformat(rat)
                    left = max(0, int((ra - now).total_seconds() // 60)) + 1
                except Exception:
                    left = int(rc.get("minutes", 5))
                lines.append(f"   • {rc.get('name', rkey)} ×{to_persian_num(pqty)} — {to_persian_num(left)} دقیقه مانده")
            lines.append("")
        lines.append("⏱ هر ساخته بینِ <b>۵ تا ۱۵ دقیقه</b> زمان می‌برد و می‌توانی چندتاییِ یکجا بسازی 🗿\n")
        kb_rows = []
        for key, recipe in CRAFT_RECIPES.items():
            inputs_text = " + ".join(f"{to_persian_num(v)} {k}" for k, v in recipe["inputs"].items())
            lines.append(f"{recipe['name']} — ⏱ {to_persian_num(recipe['minutes'])} دقیقه")
            lines.append(f"   نیازِ هر واحد: {inputs_text}\n")
            kb_rows.append([IKB(f"🔨×۱ ({to_persian_num(recipe['minutes'])}د)", f"craft_{key}_1", COLOR_GREEN),
                            IKB("×۵", f"craft_{key}_5", COLOR_YELLOW),
                            IKB("×۱۰", f"craft_{key}_10", COLOR_YELLOW)])
        kb_rows.append([IKB("🔙 برگشت", "main_menu", COLOR_BLUE)])
        await respond(update, ctx, "\n".join(lines), KB(kb_rows), is_important=True)
    except Exception as e:
        logger.error(f"cmd_craft error: {e}", exc_info=True)


async def do_craft(update: Update, ctx: ContextTypes.DEFAULT_TYPE, recipe_key: str, qty: int = 1):
    """انجام ساخت — V218: چندتایی + زمانِ ۵ تا ۱۵ دقیقه"""
    try:
        q = update.callback_query
        user = update.effective_user
        recipe = CRAFT_RECIPES.get(recipe_key)
        if not recipe:
            await q.answer("دستور یافت نشد!", show_alert=True)
            return
        qty = max(1, min(10_000, int(qty or 1)))
        db = await get_db()
        u = await get_user(db, user.id)
        if not u:
            await db.close()
            return
        # بررسی منابع × تعداد
        for res, amt in recipe["inputs"].items():
            if u.get(res, 0) < amt * qty:
                await db.close()
                await q.answer(f"❌ {res} کافی نیست! نیاز: {to_persian_num(amt * qty)}", show_alert=True)
                return
        # کسر منابع × تعداد
        updates = {}
        for res, amt in recipe["inputs"].items():
            updates[res] = u[res] - amt * qty
        await update_user(db, user.id, **updates)
        # V218: صفِ ساخت — بعد از minutes دقیقه آماده می‌شود
        await _crafts_ensure(db)
        ready_at = (datetime.now(timezone.utc) + timedelta(minutes=int(recipe["minutes"]))).isoformat()
        await db.execute("INSERT INTO crafts (user_id, recipe, qty, ready_at, done) VALUES (?,?,?,?,0)",
                         (user.id, recipe_key, qty, ready_at))
        await db.commit()
        await db.close()
        await q.answer(f"🔨 {recipe['name']} ×{to_persian_num(qty)} واردِ کارگاه شد — {to_persian_num(recipe['minutes'])} دقیقه دیگر آماده است!", show_alert=True)
        try:
            await cmd_craft(update, ctx)
        except Exception:
            pass
        return
        # افزودن خروجی
        out_type, out_name, out_qty = recipe["output"]
        if out_type == "army":
            await add_army_units(db, user.id, out_name, out_qty)
        elif out_type == "food":
            from db import add_army_food
            await add_army_food(db, user.id, out_name, out_qty)
        else:
            await add_inventory(db, user.id, out_type, out_name, out_qty)
        await db.close()
        # پیام جذاب
        await q.answer(f"✅ ساخته شد! +{to_persian_num(out_qty)} {recipe['name']}", show_alert=True)
    except Exception as e:
        logger.error(f"do_craft error: {e}", exc_info=True)


# ==================== 7. تیکِ روزانهٔ پیمان‌های منقضی ====================
async def daily_news_tick(ctx):
    """بررسی پیمان‌های منقضی - هر 24 ساعت (V203: خبرنامهٔ فرعون به‌کلی حذف شد — فرمان مالک)"""
    try:
        # بررسی پیمان‌های منقضی
        db = await get_db()
        now_iso = datetime.now(timezone.utc).isoformat()
        async with db.execute(
            "SELECT * FROM pacts WHERE status = 'active' AND expires_at < ?", (now_iso,)
        ) as cur:
            expired_pacts = [dict(zip([d[0] for d in cur.description], r)) for r in await cur.fetchall()]
        for pact in expired_pacts:
            # پیمان بدون شکستن منقضی شده - جایزه 500 طلا به هر دو طرف
            await db.execute("UPDATE pacts SET status = 'expired' WHERE id = ?", (pact["id"],))
            u1 = await get_user(db, pact["user1_id"])
            u2 = await get_user(db, pact["user2_id"])
            if u1:
                await update_user(db, pact["user1_id"], gold=u1["gold"] + 500)
            if u2:
                await update_user(db, pact["user2_id"], gold=u2["gold"] + 500)
            # پیام به هر دو طرف
            try:
                await ctx.bot.send_message(pact["user1_id"],
                    "🤝 <b>پیمان شما به پایان رسید!</b>\n"
                    "🎉 شما پیمان رو نگه داشتید!\n"
                    "🎁 جایزه: 500 طلا",
                    parse_mode="HTML")
            except:
                pass
            try:
                await ctx.bot.send_message(pact["user2_id"],
                    "🤝 <b>پیمان شما به پایان رسید!</b>\n"
                    "🎉 شما پیمان رو نگه داشتید!\n"
                    "🎁 جایزه: 500 طلا",
                    parse_mode="HTML")
            except:
                pass
        await db.commit()
        await db.close()

    except Exception as e:
        logger.error(f"daily_news_tick error: {e}")


# ==================== 8. پیمان عدم حمله ====================
PACT_DURATION_DAYS = 7
PACT_BREAK_PENALTY = 1000


async def cmd_pact(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """پیمان عدم حمله"""
    try:
        user = update.effective_user
        chat = update.effective_chat
        await send_typing_action(update, ctx)
        # فقط با ریپلای کار می‌کنه
        if not update.message or not update.message.reply_to_message:
            await update.message.reply_text(
                "🤝 <b>پیمان عدم حمله</b>\n\n"
                "📌 برای پیشنهاد پیمان، روی پیام طرف ریپلای کن و <code>/pact</code> بزن.\n"
                f"⏰ مدت پیمان: {to_persian_num(PACT_DURATION_DAYS)} روز\n"
                f"💀 جریمه شکستن: {to_persian_num(PACT_BREAK_PENALTY)} طلا",
                parse_mode="HTML"
            )
            return
        target = update.message.reply_to_message.from_user
        if target.id == user.id:
            await update.message.reply_text("🤣 نمی‌تونی با خودت پیمان ببندی!", parse_mode="HTML")
            return
        if target.is_bot:
            await update.message.reply_text("🤖 با ربات نمی‌تونی پیمان ببندی!", parse_mode="HTML")
            return
        db = await get_db()
        # بررسی پیمان فعال
        async with db.execute(
            "SELECT * FROM pacts WHERE (user1_id = ? AND user2_id = ? OR user1_id = ? AND user2_id = ?) AND status = 'active'",
            (user.id, target.id, target.id, user.id)
        ) as cur:
            existing = await cur.fetchone()
        if existing:
            await db.close()
            await update.message.reply_text("🤝 شما قبلاً پیمان دارید!", parse_mode="HTML")
            return
        # ثبت پیشنهاد
        expires_at = (datetime.now(timezone.utc) + timedelta(days=PACT_DURATION_DAYS)).isoformat()
        await db.execute(
            "INSERT INTO pacts (user1_id, user2_id, created_at, expires_at, status) VALUES (?, ?, ?, ?, 'pending')",
            (user.id, target.id, datetime.now(timezone.utc).isoformat(), expires_at)
        )
        await db.commit()
        await db.close()
        name = esc(user.first_name)
        target_name = esc(target.first_name)
        kb = KB([
            [IKB("✅ قبول پیمان", f"pact_accept_{user.id}_{target.id}", COLOR_GREEN)],
            [IKB("❌ رد", "pact_reject", COLOR_RED)],
        ])
        await update.message.reply_text(
            f"🤝 <b>{name}</b> به <b>{target_name}</b> پیشنهاد پیمان عدم حمله داد!\n"
            f"⏰ مدت: {to_persian_num(PACT_DURATION_DAYS)} روز\n"
            f"💀 جریمه شکستن: {to_persian_num(PACT_BREAK_PENALTY)} طلا",
            reply_markup=kb, parse_mode="HTML"
        )
    except Exception as e:
        logger.error(f"cmd_pact error: {e}", exc_info=True)


async def pact_accept_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE, user1_id: int, user2_id: int):
    """قبول پیمان"""
    try:
        q = update.callback_query
        user = update.effective_user
        if user.id != user2_id:
            await q.answer("این پیمان برای شما نیست!", show_alert=True)
            return
        db = await get_db()
        await db.execute(
            "UPDATE pacts SET status = 'active' WHERE user1_id = ? AND user2_id = ? AND status = 'pending'",
            (user1_id, user2_id)
        )
        await db.commit()
        await db.close()
        await q.answer("✅ پیمان قبول شد!", show_alert=False)
        try:
            await q.edit_message_text("✅ <b>پیمان ثبت شد!</b>\n🤝 7 روز عدم حمله متقابل.", parse_mode="HTML")
        except:
            pass
    except Exception as e:
        logger.error(f"pact_accept error: {e}", exc_info=True)


# ==================== 9. جام جهانی فرعون ====================
async def cmd_tournament(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """ساخت تورنمنت - فقط ادمین"""
    try:
        user = update.effective_user
        if user.id != ADMIN_ID:
            # V191: قبلاً ساکت برمی‌گشت و کاربر فکر می‌کرد بات هنگ کرده
            await update.message.reply_text(
                "⛔ <b>ساخت تورنمنت فقط کارِ فرعونِ بزرگ است!</b>\n"
                "🏆 وقتی جام جهانی فرعون آغاز شود، خودم خبرت می‌کنم 😌",
                parse_mode="HTML")
            return
        await send_typing_action(update, ctx)
        db = await get_db()
        # بررسی تورنمنت فعال
        async with db.execute("SELECT * FROM tournaments WHERE status = 'active'") as cur:
            active = await cur.fetchone()
        if active:
            await db.close()
            await update.message.reply_text("🏆 تورنومنت فعالی وجود دارد!", parse_mode="HTML")
            return
        # ساخت تورنمنت
        await db.execute(
            "INSERT INTO tournaments (name, created_by, created_at, status) VALUES (?, ?, ?, 'active')",
            ("جام جهانی فرعون", user.id, datetime.now(timezone.utc).isoformat())
        )
        await db.commit()
        # ثبت 32 بازیکن برتر
        async with db.execute(
            "SELECT user_id FROM users WHERE is_blocked = 0 AND user_id != ? ORDER BY pure_wins DESC LIMIT 32",
            (ADMIN_ID,)
        ) as cur:
            top_players = [r[0] for r in await cur.fetchall()]
        await db.close()
        # ارسال دعوت
        for pid in top_players:
            try:
                await ctx.bot.send_message(pid,
                    "🏆 <b>جام جهانی فرعون!</b>\n\n"
                    "🎉 شما برای تورنمنت انتخاب شدید!\n"
                    "💡 برای شرکت: روی دکمه بزنید",
                    reply_markup=KB([
                        [IKB("✅ شرکت می‌کنم", "tour_join", COLOR_GREEN)],
                    ]),
                    parse_mode="HTML")
                await asyncio.sleep(0.3)
            except:
                pass
        await update.message.reply_text(
            f"✅ تورنمنت ساخته شد!\n📊 دعوت به {to_persian_num(len(top_players))} نفر ارسال شد.",
            parse_mode="HTML"
        )
    except Exception as e:
        logger.error(f"cmd_tournament error: {e}", exc_info=True)
