"""
پنل فرعون قبیله — V136 (بخش ۴ پرامپت حکومت)
=====================================================
قدرت مطلق فرعون قبیله: خزانه، حقوق، مالیات، طبقات، دادگاه، قوانین،
اطلاعات چشم فرعون، اخراج، مراسم، انتخابات. هر اقدام در clan_pharaoh_actions ثبت می‌شود.
"""
import logging
from datetime import datetime, timedelta, timezone
from telegram import Update
from telegram.error import BadRequest
from telegram.ext import ContextTypes
from db import get_db, get_user, update_user
from utils.keyboards import back_button, safe_edit_or_reply, IKB, KB, COLOR_GREEN, COLOR_BLUE, COLOR_YELLOW, COLOR_RED
from utils.helpers import to_persian_num, esc
from handlers.clan import get_clan_by_id, get_user_clan
from handlers.clan_government import (
    _now, _iso, _fa2en, _parse_amount, _parse_float,
    GOV_CLASSES, COURT_POSITIONS, CLASS_CAPACITY, DEFAULT_SALARY, SALARY_PERIODS, MAX_SALARY_INPUT,
    get_gov_member, member_class, member_position, class_label, is_gov_pharaoh,
    get_satisfaction, change_satisfaction, get_loyalty, change_loyalty,
    log_pharaoh_action, get_effective_salary, get_tax_percent, set_tax_percent,
    get_salary_setting, announce_clan, gov_rate_ok,
)

logger = logging.getLogger(__name__)


# ==================== پنل اصلی ====================
def pharaoh_panel_kb():
    return KB([
        [IKB("🪙 خزانه", "pharaoh_treasury", COLOR_GREEN),
         IKB("💎 حقوق", "pharaoh_salaries", COLOR_GREEN)],
        [IKB("🧾 مالیات", "pharaoh_taxes", COLOR_YELLOW),
         IKB("🏛️ طبقات", "pharaoh_promote", COLOR_BLUE)],
        [IKB("🔒 قفل فروشگاه", "pharaoh_lock_shop", COLOR_RED),
         IKB("📊 آمار اعضا", "pharaoh_members", COLOR_BLUE)],
        [IKB("🕵️ چشم فرعون", "pharaoh_eye", COLOR_YELLOW),
         IKB("🎭 مراسم مقدس", "gov_ceremony_menu", COLOR_YELLOW)],
        [IKB("📜 کارنامه من", "pharaoh_log", COLOR_BLUE),
         IKB("🚫 اخراج", "pharaoh_fire", COLOR_RED)],
        [IKB("🔙", "gov_menu", COLOR_BLUE)],
    ])


async def pharaoh_panel(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if not is_gov_pharaoh(clan, gm):
        await q.answer("👑 فقط فرعون قبیله وارد پنل می‌شود!", show_alert=True)
        return
    sat = await get_satisfaction(db, clan["id"])
    async with db.execute("SELECT COUNT(*) FROM clan_members WHERE clan_id = ?", (clan["id"],)) as cur:
        n_members = (await cur.fetchone())[0]
    async with db.execute(
        "SELECT COUNT(*) FROM clan_pharaoh_actions WHERE clan_id = ? AND pharaoh_id = ?",
        (clan["id"], user.id)) as cur:
        n_actions = (await cur.fetchone())[0]
    txt = (
        "╔══════════════════════════╗\n"
        "║  👑  پنل فرعون قبیله  👑  ║\n"
        "╚══════════════════════════╝\n\n"
        f"🏛️ {esc(clan.get('name') or '')} | 👥 {to_persian_num(n_members)} عضو\n"
        f"😊 رضایت: {to_persian_num(int(sat))}٪\n"
        f"📜 اقدامات ثبت‌شده تو: {to_persian_num(n_actions)}\n\n"
        "⚠️ <b>قدرت مطلق داری — هر اقدام در کارنامه ثبت می‌شود!</b>"
    )
    await safe_edit_or_reply(q, txt, pharaoh_panel_kb())


async def pharaoh_treasury(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if not is_gov_pharaoh(clan, gm):
        await q.answer("👑 فقط فرعون!", show_alert=True)
        return
    txt = (
        "🪙 <b>خزانهٔ قبیله — دسترسی مطلق</b>\n\n"
        f"🪙 طلا: {to_persian_num(clan.get('gold') or 0)}\n"
        f"🌾 گندم: {to_persian_num(clan.get('wheat') or 0)}\n"
        f"🪨 سنگ: {to_persian_num(clan.get('stone') or 0)}\n"
        f"🪵 چوب: {to_persian_num(clan.get('wood') or 0)}\n"
        f"🌟 اعتبار: {to_persian_num(clan.get('credit') or 0)}\n\n"
        "💡 برداشت/واریز: از منوی خزانهٔ قبیله (اهدا) استفاده کن — بدون محدودیت."
    )
    await safe_edit_or_reply(q, txt, KB([[IKB("🔙", "pharaoh_panel", COLOR_BLUE)]]))


# ==================== حقوق ====================
async def pharaoh_salaries(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if not is_gov_pharaoh(clan, gm):
        await q.answer("👑 فقط فرعون!", show_alert=True)
        return
    txt = (
        "💎 <b>تعیین حقوق</b>\n\n"
        "🅰️ برای کل یک طبقه | 🅱️ برای یک نفر خاص\n"
        f"🔢 مقدار: ۰ تا {to_persian_num(MAX_SALARY_INPUT)} طلا\n"
        "📅 دوره: ۵ / ۱۰ / ۱۵ / ۳۰ روز\n\n"
        "<b>حقوق فعلی طبقات:</b>\n"
    )
    rows = []
    for cls in ("peasant", "commander", "noble"):
        s = await get_salary_setting(db, clan["id"], "class", cls)
        cur_amt = int(s["amount"]) if s else DEFAULT_SALARY[cls]
        per = int(s["period_days"]) if s else 15
        txt += f"• {GOV_CLASSES[cls]}: {to_persian_num(cur_amt)} / {to_persian_num(per)} روز\n"
        rows.append([IKB(f"🅰️ {GOV_CLASSES[cls]}", f"pharaoh_set_salary_{cls}", COLOR_GREEN)])
    for pos, label in COURT_POSITIONS.items():
        s = await get_salary_setting(db, clan["id"], "position", pos)
        cur_amt = int(s["amount"]) if s else DEFAULT_SALARY[pos]
        per = int(s["period_days"]) if s else 15
        txt += f"• {label}: {to_persian_num(cur_amt)} / {to_persian_num(per)} روز\n"
        rows.append([IKB(f"🅰️ {label}", f"pharaoh_set_salary_{pos}", COLOR_GREEN)])
    txt += "• 👑 فرعون (خودت): ۱۵٪ کل تولید — غیرقابل تغییر\n"
    rows.append([IKB("🅱️ حقوق فردی", "pharaoh_set_user_salary", COLOR_YELLOW)])
    rows.append([IKB("🔙", "pharaoh_panel", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


async def pharaoh_set_salary(update, ctx, db, target):
    """تنظیم حقوق طبقه/منصب — با ورودی عددی + دکمه‌های دوره"""
    from handlers.common import ask_for_input
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    label = GOV_CLASSES.get(target) or COURT_POSITIONS.get(target, target)
    await ask_for_input(update, ctx,
        f"💎 <b>حقوق {label}</b>\n\n"
        f"🔢 مقدار (۰ تا {to_persian_num(MAX_SALARY_INPUT)} طلا) را بفرست:",
        action=f"pharaoh_salary_amt_{target}")


async def pharaoh_set_user_salary(update, ctx, db):
    from handlers.common import ask_for_input
    q = update.callback_query
    await ask_for_input(update, ctx,
        "🅱️ <b>حقوق فردی</b>\n\n🆔 آیدی عددی عضو را بفرست:",
        action="pharaoh_salary_user_id")


# ==================== مالیات ====================
async def pharaoh_taxes(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if not is_gov_pharaoh(clan, gm):
        await q.answer("👑 فقط فرعون!", show_alert=True)
        return
    txt = "🧾 <b>مالیات پله‌ای (هر ۱۰ روز)</b>\n\n<b>درصد فعلی هر طبقه:</b>\n"
    rows = []
    for cls in ("peasant", "commander", "noble", "court", "pharaoh"):
        p = await get_tax_percent(db, clan["id"], cls)
        txt += f"• {GOV_CLASSES[cls]}: {to_persian_num(int(p))}٪\n"
        if cls not in ("pharaoh",):
            rows.append([IKB(f"⚙️ {GOV_CLASSES[cls]} ({to_persian_num(int(p))}٪)",
                             f"pharaoh_set_tax_{cls}", COLOR_YELLOW)])
    txt += ("\n\n💡 مالیات از ثروت (طلا+گندم×۰.۱+سنگ×۰.۲+چوب×۰.۱۵) گرفته می‌شود\n"
            "⚠️ مالیات بالای ۷٪ برای عوام: رضایت −۱۰\n"
            "🔴 رضایت زیر ۱۰٪: مالیات گرفته نمی‌شود!")
    rows.append([IKB("🔙", "pharaoh_panel", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


async def pharaoh_set_tax(update, ctx, db, cls):
    from handlers.common import ask_for_input
    q = update.callback_query
    await ask_for_input(update, ctx,
        f"🧾 <b>درصد مالیات {GOV_CLASSES.get(cls, cls)}</b>\n\n"
        "🔢 عدد درصد (۰ تا ۵۰) را بفرست:",
        action=f"pharaoh_tax_pct_{cls}")


# ==================== طبقات ====================
async def pharaoh_promote(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if not is_gov_pharaoh(clan, gm):
        await q.answer("👑 فقط فرعون!", show_alert=True)
        return
    # V139-FIX: ambiguous column name: user_id — هر دو جدول user_id دارند؛
    # ستون‌ها باید با نام مستعار جدول (cm./u.) صریح شوند
    async with db.execute(
        "SELECT cm.user_id, cm.gov_class, cm.gov_position, u.first_name FROM clan_members cm "
        "JOIN users u ON u.user_id = cm.user_id WHERE cm.clan_id = ? ORDER BY u.first_name LIMIT 25",
        (clan["id"],)) as cur:
        members = await cur.fetchall()
    txt = ("🏛️ <b>تغییر طبقه اعضا</b>\n\n"
           "ظرفیت: ۵ فرمانده | ۱۰ نجیب | ۵ منصب دربار | ۱ فرعون\n\n"
           "برای تغییر، آیدی عددی عضو و طبقهٔ جدید را در بخش «فردی» وارد کن:")
    rows = [
        [IKB("🎯 تغییر طبقه فردی", "pharaoh_promote_user", COLOR_YELLOW)],
        [IKB("🔙", "pharaoh_panel", COLOR_BLUE)],
    ]
    await safe_edit_or_reply(q, txt, KB(rows))


async def pharaoh_promote_user(update, ctx, db):
    from handlers.common import ask_for_input
    q = update.callback_query
    await ask_for_input(update, ctx,
        "🏛️ <b>تغییر طبقه فردی</b>\n\n"
        "🆔 آیدی عددی عضو را بفرست:",
        action="pharaoh_promote_id")


async def pharaoh_fire(update, ctx, db):
    """اخراج — حتی دربار"""
    from handlers.common import ask_for_input
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    await ask_for_input(update, ctx,
        "🚫 <b>اخراج عضو (حتی دربار)</b>\n\n"
        "🆔 آیدی عددی عضو را بفرست:",
        action="pharaoh_fire_id")


# ==================== قفل فروشگاه اصلی ====================
async def pharaoh_lock_shop(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if not is_gov_pharaoh(clan, gm):
        await q.answer("👑 فقط فرعون!", show_alert=True)
        return
    async with db.execute("SELECT is_locked FROM clan_shop_lock WHERE clan_id = ?", (clan["id"],)) as cur:
        row = await cur.fetchone()
    cur_locked = bool(row and row[0])
    new_state = 0 if cur_locked else 1
    await db.execute(
        "INSERT INTO clan_shop_lock (clan_id, is_locked, locked_by, locked_at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(clan_id) DO UPDATE SET is_locked = ?, locked_by = ?, locked_at = ?",
        (clan["id"], new_state, user.id, _iso(_now()), new_state, user.id, _iso(_now())))
    await db.commit()
    await log_pharaoh_action(db, clan["id"], user.id, "shop_lock" if new_state else "shop_unlock")
    state_txt = "🔒 قفل شد! عوام و فرماندهان از فروشگاه اصلی محروم شدند (نجبا/دربار آزادند)." \
        if new_state else "🔓 فروشگاه اصلی باز شد!"
    await q.answer(state_txt, show_alert=True)
    await pharaoh_panel(update, ctx, db)


# ==================== آمار اعضا ====================
async def pharaoh_members(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if not is_gov_pharaoh(clan, gm):
        await q.answer("👑 فقط فرعون!", show_alert=True)
        return
    from handlers.clan_government import member_class as _mc
    async with db.execute(
        "SELECT user_id, gov_class, gov_position FROM clan_members WHERE clan_id = ?", (clan["id"],)) as cur:
        members = await cur.fetchall()
    stats = {}
    for mem in members:
        c = _mc(mem)
        stats[c] = stats.get(c, 0) + 1
    txt = "📊 <b>آمار اعضا بر اساس طبقه</b>\n\n"
    for cls in ("pharaoh", "court", "noble", "commander", "peasant"):
        n = stats.get(cls, 0)
        cap = CLASS_CAPACITY.get(cls, "∞")
        cap_txt = f"/{to_persian_num(cap)}" if isinstance(cap, int) else ""
        txt += f"• {GOV_CLASSES[cls]}: {to_persian_num(n)}{cap_txt}\n"
    invisible_note = "\n👁️ ماسک‌داران نامرئی در لیست عمومی هستند ولی اینجا همه را می‌بینی!"
    await safe_edit_or_reply(q, txt + invisible_note,
                             KB([[IKB("🔙", "pharaoh_panel", COLOR_BLUE)]]))


# ==================== چشم فرعون ====================
async def pharaoh_eye(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if not is_gov_pharaoh(clan, gm):
        await q.answer("👑 فقط فرعون!", show_alert=True)
        return
    async with db.execute(
        "SELECT content, created_at FROM clan_eye_reports WHERE clan_id = ? ORDER BY id DESC LIMIT 1",
        (clan["id"],)) as cur:
        row = await cur.fetchone()
    if row:
        txt = f"🕵️ <b>آخرین گزارش چشم فرعون</b>\n\n{esc(row[0])[:2500]}"
    else:
        txt = "🕵️ هنوز گزارشی ثبت نشده — هفته‌ای یک گزارش خودکار می‌رسد."
    await safe_edit_or_reply(q, txt, KB([[IKB("🔙", "pharaoh_panel", COLOR_BLUE)]]))


# ==================== کارنامه ====================
async def pharaoh_log(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    async with db.execute(
        "SELECT action_type, target_user_id, details, performed_at FROM clan_pharaoh_actions "
        "WHERE clan_id = ? AND pharaoh_id = ? ORDER BY id DESC LIMIT 20",
        (clan["id"], user.id)) as cur:
        rows_ = await cur.fetchall()
    txt = "📜 <b>کارنامه فرعون (۲۰ اقدام آخر)</b>\n\n"
    if not rows_:
        txt += "هنوز اقدامی ثبت نشده."
    for r in rows_:
        target = f"→ {to_persian_num(r['target_user_id'])}" if r["target_user_id"] else ""
        txt += f"• {esc(r['action_type'])} {target} — {esc(str(r['details'])[:40])}\n"
    await safe_edit_or_reply(q, txt, KB([[IKB("🔙", "pharaoh_panel", COLOR_BLUE)]]))


# ==================== ورودی‌های متنی پنل ====================
async def pharaoh_input_received(update, ctx, op, text):
    action = op.get("action") or ""
    user = update.effective_user
    db = await get_db()
    try:
        clan, m = await get_user_clan(db, user.id)
        if not clan:
            await update.message.reply_text("🚫 عضو قبیله نیستی!")
            return True
        gm = await get_gov_member(db, clan["id"], user.id)
        if not is_gov_pharaoh(clan, gm):
            await update.message.reply_text("👑 فقط فرعون قبیله!")
            return True
        if action.startswith("pharaoh_salary_amt_"):
            target = action.replace("pharaoh_salary_amt_", "")
            amount = _parse_amount(text)
            if amount is None or amount < 0 or amount > MAX_SALARY_INPUT:
                await update.message.reply_text(
                    f"❌ مقدار باید ۰ تا {to_persian_num(MAX_SALARY_INPUT)} باشد!"
                    + (" ⚠️ (حقوق غیرمعقول قبول شد ولی هشدار: خزانه می‌سوزد!)" if amount and amount > MAX_SALARY_INPUT else ""))
                if amount is None or amount < 0:
                    return True
                amount = MAX_SALARY_INPUT
            ttype = "position" if target in COURT_POSITIONS else "class"
            await db.execute(
                "INSERT INTO clan_salary_settings (clan_id, target_type, target_value, amount, period_days, set_by, set_at) "
                "VALUES (?, ?, ?, ?, 15, ?, ?) "
                "ON CONFLICT(clan_id, target_type, target_value) DO UPDATE SET amount = ?, period_days = 15, set_by = ?, set_at = ?",
                (clan["id"], ttype, target, amount, user.id, _iso(_now()), amount, user.id, _iso(_now())))
            await db.commit()
            await log_pharaoh_action(db, clan["id"], user.id, "salary_set",
                                     details=f"{ttype}:{target}={amount}")
            label = GOV_CLASSES.get(target) or COURT_POSITIONS.get(target, target)
            await update.message.reply_text(
                f"✅ حقوق {label} → {to_persian_num(amount)} طلا هر ۱۵ روز ثبت شد!",
                parse_mode="HTML")
            return True
        if action == "pharaoh_salary_user_id":
            try:
                uid = int(_fa2en(text))
            except ValueError:
                await update.message.reply_text("❌ آیدی باید عدد باشد!")
                return True
            tm = await get_gov_member(db, clan["id"], uid)
            if not tm:
                await update.message.reply_text("🚫 این کاربر عضو قبیله نیست!")
                return True
            from handlers.common import ask_for_input
            await ask_for_input(update, ctx,
                f"💎 حقوق فردی برای {esc(class_label(tm))} <code>{to_persian_num(uid)}</code>\n\n"
                "🔢 مقدار (طلا) را بفرست:", action=f"pharaoh_salary_user_amt_{uid}")
            return True
        if action.startswith("pharaoh_salary_user_amt_"):
            uid = int(action.replace("pharaoh_salary_user_amt_", ""))
            amount = _parse_amount(text)
            if amount is None or amount < 0:
                await update.message.reply_text("❌ عدد نامعتبر!")
                return True
            await db.execute(
                "INSERT INTO clan_salary_settings (clan_id, target_type, target_value, amount, period_days, set_by, set_at) "
                "VALUES (?, 'user', ?, ?, 15, ?, ?) "
                "ON CONFLICT(clan_id, target_type, target_value) DO UPDATE SET amount = ?, period_days = 15, set_by = ?, set_at = ?",
                (clan["id"], uid, amount, user.id, _iso(_now()), amount, user.id, _iso(_now())))
            await db.commit()
            await log_pharaoh_action(db, clan["id"], user.id, "salary_set",
                                     target_user_id=uid, details=f"user_salary={amount}")
            await update.message.reply_text(f"✅ حقوق فردی {to_persian_num(amount)} طلا ثبت شد!", parse_mode="HTML")
            return True
        if action.startswith("pharaoh_tax_pct_"):
            cls = action.replace("pharaoh_tax_pct_", "")
            pct = _parse_float(text)
            if pct is None or pct < 0 or pct > 50:
                await update.message.reply_text("❌ درصد باید ۰ تا ۵۰ باشد!")
                return True
            await set_tax_percent(db, clan["id"], cls, pct, user.id)
            await log_pharaoh_action(db, clan["id"], user.id, "tax_set",
                                     details=f"{cls}={pct}%")
            if cls == "peasant" and pct > 7:
                await change_satisfaction(db, clan["id"], -10)
            await update.message.reply_text(
                f"✅ مالیات {GOV_CLASSES.get(cls, cls)} → {to_persian_num(int(pct))}٪ ثبت شد!",
                parse_mode="HTML")
            return True
        if action == "pharaoh_promote_id":
            try:
                uid = int(_fa2en(text))
            except ValueError:
                await update.message.reply_text("❌ آیدی باید عدد باشد!")
                return True
            tm = await get_gov_member(db, clan["id"], uid)
            if not tm:
                await update.message.reply_text("🚫 این کاربر عضو قبیله نیست!")
                return True
            kb = KB([[IKB(f"{lbl}", f"pharaoh_promote_to_{uid}_{cls}", COLOR_BLUE)]
                     for cls, lbl in GOV_CLASSES.items() if cls != "pharaoh"] +
                    [[IKB("🔙", "pharaoh_promote", COLOR_BLUE)]])
            await update.message.reply_text(
                f"🏛️ عضو: {esc(class_label(tm))} <code>{to_persian_num(uid)}</code>\n\nطبقهٔ جدید را انتخاب کن:",
                reply_markup=kb, parse_mode="HTML")
            return True
        if action == "pharaoh_fire_id":
            try:
                uid = int(_fa2en(text))
            except ValueError:
                await update.message.reply_text("❌ آیدی باید عدد باشد!")
                return True
            if uid == user.id:
                await update.message.reply_text("😅 نمی‌توانی خودت را اخراج کنی — استعفا بده!")
                return True
            tm = await get_gov_member(db, clan["id"], uid)
            if not tm:
                await update.message.reply_text("🚫 این کاربر عضو قبیله نیست!")
                return True
            await db.execute("DELETE FROM clan_members WHERE clan_id = ? AND user_id = ?", (clan["id"], uid))
            await db.commit()
            await log_pharaoh_action(db, clan["id"], user.id, "fire",
                                     target_user_id=uid, details=class_label(tm))
            await update.message.reply_text(
                f"🚫 {esc(class_label(tm))} <code>{to_persian_num(uid)}</code> اخراج شد!",
                parse_mode="HTML")
            try:
                await ctx.bot.send_message(uid, f"🚫 از قبیلهٔ {esc(clan.get('name') or '')} اخراج شدی!", parse_mode="HTML")
            except Exception:
                pass
            return True
        return False
    except Exception as e:
        logger.error(f"pharaoh_input error ({action}): {e}", exc_info=True)
        try:
            await update.message.reply_text("❌ خطا در پردازش!")
        except Exception:
            pass
        return True
    finally:
        await db.close()


async def pharaoh_promote_to(update, ctx, db, uid, new_cls):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if not is_gov_pharaoh(clan, gm):
        await q.answer("👑 فقط فرعون!", show_alert=True)
        return
    tm = await get_gov_member(db, clan["id"], uid)
    if not tm:
        await q.answer("🚫 عضو نیست!", show_alert=True)
        return
    # ظرفیت‌ها
    if new_cls in CLASS_CAPACITY:
        async with db.execute(
            "SELECT COUNT(*) FROM clan_members WHERE clan_id = ? AND gov_class = ? AND user_id != ?",
            (clan["id"], new_cls, uid)) as cur:
            n = (await cur.fetchone())[0]
        if n >= CLASS_CAPACITY[new_cls]:
            await q.answer(f"🚫 ظرفیت {GOV_CLASSES[new_cls]} پر است ({to_persian_num(CLASS_CAPACITY[new_cls])})!",
                           show_alert=True)
            return
    if new_cls == "court":
        await q.answer("🏛️ برای دربار، منصب خاص لازم است — از انتخابات یا تغییر فردی منصب استفاده کن!",
                       show_alert=True)
        return
    old_cls = class_label(tm)
    await db.execute(
        "UPDATE clan_members SET gov_class = ?, gov_position = NULL WHERE clan_id = ? AND user_id = ?",
        (new_cls, clan["id"], uid))
    await db.execute(
        "INSERT INTO clan_position_history (clan_id, user_id, position, elected_at, ended_at, reason) "
        "VALUES (?, ?, ?, ?, ?, 'promoted_by_pharaoh')",
        (clan["id"], uid, new_cls, _iso(_now()), None))
    await db.commit()
    await log_pharaoh_action(db, clan["id"], user.id, "promote",
                             target_user_id=uid, details=f"{old_cls} → {GOV_CLASSES[new_cls]}")
    await change_loyalty(db, clan["id"], uid, +3)
    await q.answer(f"✅ {GOV_CLASSES[new_cls]} شد!", show_alert=True)
    try:
        await ctx.bot.send_message(uid,
            f"🏛️ <b>تغییر طبقه!</b>\n{old_cls} → <b>{GOV_CLASSES[new_cls]}</b>", parse_mode="HTML")
    except Exception:
        pass


# ==================== مسیریاب پنل ====================
async def route_pharaoh_panel(update, ctx, db, data):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        await safe_edit_or_reply(q, "🚫 عضو قبیله نیستی!", back_button("clan_info"))
        return
    if data == "pharaoh_panel":
        await pharaoh_panel(update, ctx, db); return
    if data == "pharaoh_treasury":
        await pharaoh_treasury(update, ctx, db); return
    if data == "pharaoh_salaries":
        await pharaoh_salaries(update, ctx, db); return
    if data.startswith("pharaoh_set_salary_"):
        await pharaoh_set_salary(update, ctx, db, data.replace("pharaoh_set_salary_", "")); return
    if data == "pharaoh_set_user_salary":
        await pharaoh_set_user_salary(update, ctx, db); return
    if data == "pharaoh_taxes":
        await pharaoh_taxes(update, ctx, db); return
    if data.startswith("pharaoh_set_tax_"):
        await pharaoh_set_tax(update, ctx, db, data.replace("pharaoh_set_tax_", "")); return
    if data == "pharaoh_promote":
        await pharaoh_promote(update, ctx, db); return
    if data == "pharaoh_promote_user":
        await pharaoh_promote_user(update, ctx, db); return
    if data.startswith("pharaoh_promote_to_"):
        p = data.replace("pharaoh_promote_to_", "").split("_")
        await pharaoh_promote_to(update, ctx, db, int(p[0]), p[1]); return
    if data == "pharaoh_fire":
        await pharaoh_fire(update, ctx, db); return
    if data == "pharaoh_lock_shop":
        await pharaoh_lock_shop(update, ctx, db); return
    if data == "pharaoh_members":
        await pharaoh_members(update, ctx, db); return
    if data == "pharaoh_eye":
        await pharaoh_eye(update, ctx, db); return
    if data == "pharaoh_log":
        await pharaoh_log(update, ctx, db); return
