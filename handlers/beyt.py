# -*- coding: utf-8 -*-
"""
V187 (فرمان مالک): خزانهٔ بیت‌المال + مالیات شبانهٔ فرعونی + گزارش تجمعی فرشته‌ها
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
۱) مالیات شبانه — ساعت ۰۰:۰۰ تهران:
   • طلا بالای ۵۰٬۰۰۰ ← مالیات ۵٪
   • سنگ بالای ۵۰٬۰۰۰ ← مالیات ۳٪
   • چوب بالای ۵۰٬۰۰۰ ← مالیات ۳٪
   • وصول‌شده‌ها به «بیت‌المال» می‌روند + به کاربر پیام می‌رود
   • تیک ساعتی با نگهبان روزِ ایرانی — اگر بات روی ۰۰:۰۰ روشن نبود، اولین
     ساعتیِ بعد جبران می‌کند (هر روز دقیقاً یک‌بار)
۲) خزانهٔ بیت‌المال — عدالت فرعونی:
   • کاربرِ زیر ۵۰٬۰۰۰ طلا می‌تواند «درخواست کمک» بدهد
   • درخواست با اطلاعات کامل به ادمین می‌رود
   • ادمین از خزانه به او تخصیص می‌دهد (با سقف موجودی خزانه)
۳) گزارش فرشته‌ها — کارِ ساعتیِ فرشته‌ها سرِ جایش است ولی پیام‌هایش
   تجمعی می‌شوند و روزی یک‌بار ساعت ۱۲:۰۰ تهران در «یک پیام» می‌روند
   (فرمان مالک: «فشار بات کمتر می‌شه»)
"""
import logging
import random
from datetime import datetime, timezone, timedelta, time as dtime

from telegram import Update, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from db import get_db, get_user, update_user
from utils.helpers import to_persian_num, esc, safe_answer
from config import ADMIN_ID

logger = logging.getLogger("beyt")

# ───── تنظیمات مالیات (فرمان مالک — V187) ─────
TAX_THRESHOLD = 50_000            # بالای این موجودی مالیات تعلق می‌گیرد
TAX_GOLD_PCT = 5                  # ٪ مالیات طلا
TAX_STONE_PCT = 3                 # ٪ مالیات سنگ
TAX_WOOD_PCT = 3                  # ٪ مالیات چوب
AID_MIN = 10_000                  # کمترین درخواست کمک
AID_MAX = 300_000                 # بیشترین درخواست کمک (ضد فساد)

IRAN = timezone(timedelta(hours=3, minutes=30))

# وضعیت «در حال نوشتن مبلغِ درخواست» برای کاربران
BEYT_OPS = {}


def _today_iran():
    return datetime.now(IRAN).strftime("%Y-%m-%d")


def _now_iran():
    return datetime.now(IRAN).strftime("%Y-%m-%d %H:%M")


async def ensure_tables(db):
    """جداول بیت‌المال — idempotent"""
    await db.executescript("""
CREATE TABLE IF NOT EXISTS beyt_balance (
    res     TEXT PRIMARY KEY,
    amount  INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tax_log (
    ts      TEXT,
    user_id TEXT,
    gold    INTEGER,
    stone   INTEGER,
    wood    INTEGER
);
CREATE TABLE IF NOT EXISTS beyt_requests (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT,
    amount  INTEGER,
    status  TEXT,
    created TEXT,
    decided TEXT
);
CREATE TABLE IF NOT EXISTS angel_reports (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT,
    body    TEXT,
    ts      TEXT
);
""")


async def treasury_add(db, res, amount):
    await db.execute(
        "INSERT INTO beyt_balance (res, amount) VALUES (?, ?) "
        "ON CONFLICT(res) DO UPDATE SET amount = amount + ?", (res, int(amount), int(amount)))


async def treasury_get(db, res):
    async with db.execute("SELECT amount FROM beyt_balance WHERE res = ?", (res,)) as cur:
        row = await cur.fetchone()
        return int(row[0]) if row else 0


# ═══════════════ مالیات شبانه ═══════════════

async def tax_night(db, bot=None):
    """وصول مالیات — یک‌بار در هر روزِ ایرانی (نگهبان روز).
    bot=None فقط محاسبه و ثبت را می‌کند (برای تست) و پیام‌ها را برمی‌گرداند.
    خروجی: (تعداد مودی، مجموع‌ها، پیام‌ها)"""
    day = _today_iran()
    async with db.execute("SELECT value FROM settings WHERE key = 'last_tax_day'") as cur:
        row = await cur.fetchone()
        if row and row[0] == day:
            return 0, {}, []
    await db.execute(
        "INSERT INTO settings (key, value) VALUES ('last_tax_day', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (day,))

    msgs, n_users, totals = [], 0, {"gold": 0, "stone": 0, "wood": 0}
    await ensure_tables(db)
    async with db.execute(
        "SELECT user_id, gold, stone, wood FROM users "
        "WHERE user_id != ? AND (gold > ? OR stone > ? OR wood > ?)",
        (str(ADMIN_ID), TAX_THRESHOLD, TAX_THRESHOLD, TAX_THRESHOLD)) as cur:
        rows = await cur.fetchall()

    ts = _now_iran()
    for uid, gold, stone, wood in rows:
        tg = int(gold) * TAX_GOLD_PCT // 100 if gold > TAX_THRESHOLD else 0
        tsr = int(stone) * TAX_STONE_PCT // 100 if stone > TAX_THRESHOLD else 0
        tw = int(wood) * TAX_WOOD_PCT // 100 if wood > TAX_THRESHOLD else 0
        if tg <= 0 and tsr <= 0 and tw <= 0:
            continue
        # کسر از کاربر (کف صفر — مالیات فقط از مازادِ آستانه محاسبه شده و همیشه ≤ موجودی است)
        new_g = max(0, int(gold) - tg)
        new_s = max(0, int(stone) - tsr)
        new_w = max(0, int(wood) - tw)
        await db.execute(
            "UPDATE users SET gold = ?, stone = ?, wood = ? WHERE user_id = ?",
            (new_g, new_s, new_w, str(uid)))
        await treasury_add(db, "gold", tg)
        if tsr:
            await treasury_add(db, "stone", tsr)
        if tw:
            await treasury_add(db, "wood", tw)
        await db.execute(
            "INSERT INTO tax_log (ts, user_id, gold, stone, wood) VALUES (?,?,?,?,?)",
            (ts, str(uid), tg, tsr, tw))
        totals["gold"] += tg
        totals["stone"] += tsr
        totals["wood"] += tw
        n_users += 1
        parts = []
        if tg:
            parts.append(f"🪙 طلا: {to_persian_num(tg)} (۵٪)")
        if tsr:
            parts.append(f"🪨 سنگ: {to_persian_num(tsr)} (۳٪)")
        if tw:
            parts.append(f"🪵 چوب: {to_persian_num(tw)} (۳٪)")
        msgs.append((uid, "🏛 <b>مالیات شبانهٔ فرعونی — ۰۰:۰۰</b>\n\n"
                     + "\n".join(parts)
                     + "\n\n💼 همه به <b>بیت‌المال</b> رفت — برای عدالت و برابریِ فرعونیان.\n"
                       "اگر موجودی‌ات زیر ۵۰K شد، از «خزانه بیت‌المال» می‌توانی کمک بخواهی."))
    await db.commit()
    if bot and msgs:
        from utils.helpers import _setting_raw
        for uid, text in msgs:
            try:
                if await _setting_raw(uid, "notif_tax", "on") == "off":
                    continue
            except Exception:
                pass
            try:
                await bot.send_message(uid, text, parse_mode="HTML")
            except Exception:
                pass
    return n_users, totals, msgs


async def beyt_hourly_check(ctx):
    """تیک ساعتی: در ۰۰:۰۰ تهران مالیات را می‌گیرد؛ اگر بات خاموش بود،
    اولین ساعتِ بعد از نیمه‌شب جبران می‌کند (هر روز فقط یک‌بار)."""
    try:
        db = await get_db()
        await ensure_tables(db)
        await tax_night(db, bot=ctx.bot)
        await db.close()
    except Exception as e:
        logger.error(f"beyt_hourly_check: {e}", exc_info=True)


# ═══════════════ گزارش تجمعی فرشته‌ها ═══════════════

async def angel_report_buffer(db, user_id, text):
    """به‌جای ارسال فوری — در بافر روزانه می‌رود (فرمان مالک V187)"""
    await ensure_tables(db)
    await db.execute(
        "INSERT INTO angel_reports (user_id, body, ts) VALUES (?,?,?)",
        (str(user_id), text, _now_iran()))
    await db.commit()


async def angels_digest_tick(ctx):
    """گزارش روزانهٔ فرشته‌ها — ساعت ۱۲:۰۰ تهران، یک پیام برای هر کاربر"""
    try:
        db = await get_db()
        await ensure_tables(db)
        async with db.execute("SELECT id, user_id, body FROM angel_reports ORDER BY id") as cur:
            rows = await cur.fetchall()
        if not rows:
            await db.close()
            return
        by_user = {}
        for _rid, uid, body in rows:
            by_user.setdefault(uid, []).append(body)
        async with db.execute("SELECT user_id, body FROM angel_reports LIMIT 1") as cur:
            pass
        sent_uids = ",".join(by_user.keys())
        for uid, lines in by_user.items():
            try:
                shown = lines[-40:]
                extra = f"\n(+{to_persian_num(len(lines) - 40)} خط دیگر)" if len(lines) > 40 else ""
                await ctx.bot.send_message(
                    uid,
                    "👼 <b>گزارش روزانهٔ فرشته‌ها — ساعت ۱۲:۰۰</b>\n"
                    f"🗓 {_today_iran()}\n\n"
                    + "\n\n".join(shown) + extra
                    + "\n\n🕊 فرشته‌ها تمام روز کار کردند — کارِ ساعتی، گزارشِ شبانه‌روزی!",
                    parse_mode="HTML")
            except Exception:
                pass
        await db.execute("DELETE FROM angel_reports")
        await db.commit()
        await db.close()
        logger.info(f"angels digest sent: users={len(by_user)} rows={len(rows)}")
    except Exception as e:
        logger.error(f"angels_digest_tick: {e}", exc_info=True)


# ═══════════════ خزانهٔ بیت‌المال — کاربر ═══════════════

async def beyt_menu_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    # V191: دکمه‌ها همیشه با callback_data — قبلاً IB("متن", "data") بود که در PTB یعنی url=
    # (تلگرام رد می‌کرد) و kb.rows هم در PTB 22 وجود ندارد (منو برای کاربر عادی می‌ترکید)
    from telegram import InlineKeyboardButton as IB
    db = await get_db()
    await ensure_tables(db)
    u = await get_user(db, q.from_user.id)
    tg = await treasury_get(db, "gold")
    tstr = await treasury_get(db, "stone")
    twd = await treasury_get(db, "wood")
    if int(q.from_user.id) == ADMIN_ID:
        # نمای ادمین: موجودی + آخرین درخواست‌ها
        async with db.execute(
            "SELECT id, user_id, amount, status, created FROM beyt_requests ORDER BY id DESC LIMIT 8") as cur:
            reqs = await cur.fetchall()
        lines = []
        for rid, uid, amt, st, cr in reqs:
            mark = {"pending": "⏳ در انتظار", "granted": "✅ تخصیص", "denied": "❌ رد"}.get(st, st)
            lines.append(f"#{to_persian_num(rid)} — {to_persian_num(amt)} طلا — {mark} — {cr}")
        text = ("🏛 <b>خزانهٔ بیت‌المال — نمای ادمین</b>\n\n"
                f"🪙 طلا: <b>{to_persian_num(tg)}</b>\n"
                f"🪨 سنگ: <b>{to_persian_num(tstr)}</b>\n"
                f"🪵 چوب: <b>{to_persian_num(twd)}</b>\n\n"
                + ("📜 آخرین درخواست‌ها:\n" + "\n".join(lines) if lines else "📜 هنوز درخواستی نیست.")
                + "\n\n💡 درخواست‌های جدید با دکمهٔ تأیید/رد برایتان می‌آید.")
        await db.close()
        await q.message.reply_text(
            text, parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[IB("🔄 به‌روزرسانی", callback_data="beyt_menu"),
                                               IB("🔙 منو", callback_data="main_menu")]]))
        await safe_answer(q, "🏛 نمای ادمین بیت‌المال")
        return
    eligible = u and int(u.get("gold") or 0) < TAX_THRESHOLD
    pending = None
    async with db.execute(
        "SELECT id, amount FROM beyt_requests WHERE user_id = ? AND status = 'pending' LIMIT 1",
        (str(q.from_user.id),)) as cur:
        pending = await cur.fetchone()
    text = ("🏛 <b>خزانهٔ بیت‌المال</b> 🗿\n\n"
            "«عدالت و برابریِ فرعونی» — داراییِ اضافهٔ امپراتوری این‌جا جمع می‌شود\n"
            "و به فرعونیانِ کم‌بضاعت می‌رسد.\n\n"
            f"💰 دارایی فعلی خزانه (طلا): <b>{to_persian_num(tg)}</b>\n"
            f"🪨 سنگ خزانه: {to_persian_num(tstr)} | 🪵 چوب خزانه: {to_persian_num(twd)}\n\n"
            f"🤲 شرط درخواست: موجودی طلا زیر <b>{to_persian_num(TAX_THRESHOLD)}</b>\n")
    rows = []
    if pending:
        text += (f"\n⏳ درخواست #{to_persian_num(pending[0])} به مبلغ {to_persian_num(pending[1])} طلا "
                 "در انتظار بررسی ادمین است — صبر کن.")
    elif eligible:
        text += "\n✅ تو واجدِ شرایطی — می‌توانی درخواست بدهی (از ۱۰K تا ۳۰۰K طلا)."
        rows.append([IB("🤲 درخواست کمک از بیت‌المال", callback_data="beyt_request")])
    else:
        text += ("\n❌ موجودی‌ات بالای آستانه است — خزانه برایِ کم‌بضاعت‌هاست!\n"
                 "فرعونیِ واقعی با تلاش و استراتژی بالا می‌آید 😌")
    rows.append([IB("🔙 بازگشت به منو", callback_data="main_menu")])
    await db.close()
    await q.message.reply_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(rows))
    await safe_answer(q, "🏛 خزانهٔ بیت‌المال")


async def beyt_request_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    db = await get_db()
    await ensure_tables(db)
    u = await get_user(db, q.from_user.id)
    if not u or int(u.get("gold") or 0) >= TAX_THRESHOLD:
        await db.close()
        await safe_answer(q, "❌ موجودی‌ات بالای آستانه است — واجد شرط نیستی!", show_alert=True)
        return
    async with db.execute(
        "SELECT id FROM beyt_requests WHERE user_id = ? AND status = 'pending' LIMIT 1",
        (str(q.from_user.id),)) as cur:
        if await cur.fetchone():
            await db.close()
            await safe_answer(q, "⏳ یک درخواست باز داری — اول همان بررسی شود.", show_alert=True)
            return
    BEYT_OPS[q.from_user.id] = True
    await db.close()
    await safe_answer(q, "🤲 مبلغ را بفرست")
    await q.message.reply_text(
        "🤲 <b>درخواست کمک از بیت‌المال</b>\n\n"
        f"مبلغ موردنیاز را بفرست (فقط عدد، به طلا)\n"
        f"حداقل: {to_persian_num(AID_MIN)} — حداکثر: {to_persian_num(AID_MAX)}\n\n"
        "برای لغو: «انصراف» بفرست.", parse_mode="HTML")


async def beyt_request_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دریافت مبلغ درخواست — True یعنی پیام مصرف شد"""
    user = update.effective_user
    text = (update.message.text or "").strip()
    if text in ("انصراف", "لغو", "cancel"):
        BEYT_OPS.pop(user.id, None)
        await update.message.reply_text("❌ درخواست لغو شد.", parse_mode="HTML")
        return True
    clean = text.replace("٬", "").replace(",", "").replace("،", "").strip()
    if not clean.isdigit():
        await update.message.reply_text("❌ فقط عدد بفرست (مثلاً 50000) یا «انصراف».", parse_mode="HTML")
        return True
    amt = int(clean)
    if not (AID_MIN <= amt <= AID_MAX):
        await update.message.reply_text(
            f"❌ مبلغ باید بین {to_persian_num(AID_MIN)} و {to_persian_num(AID_MAX)} باشد.", parse_mode="HTML")
        return True
    BEYT_OPS.pop(user.id, None)
    db = await get_db()
    await ensure_tables(db)
    u = await get_user(db, user.id)
    if not u or int(u.get("gold") or 0) >= TAX_THRESHOLD:
        await db.close()
        await update.message.reply_text("❌ الان واجد شرط نیستی.", parse_mode="HTML")
        return True
    await db.execute(
        "INSERT INTO beyt_requests (user_id, amount, status, created) VALUES (?,?,'pending',?)",
        (str(user.id), amt, _now_iran()))
    async with db.execute("SELECT last_insert_rowid()") as cur:
        rid = (await cur.fetchone())[0]
    await db.commit()
    await db.close()
    await update.message.reply_text(
        f"✅ درخواست #{to_persian_num(rid)} ثبت شد و برای ادمین فرستاده شد.\n"
        "⏳ منتظر پاسخ بمان — نتیجه بهت پیام می‌آید.", parse_mode="HTML")
    # پیام کامل به ادمین با اطلاعات کامل کاربر
    name = esc(u.get("first_name") or "—")
    uname = ("@" + u["username"]) if u.get("username") else "ندارد"
    from telegram import InlineKeyboardButton as IB, InlineKeyboardMarkup
    kb = InlineKeyboardMarkup([[
        IB("✅ تأیید و تخصیص", callback_data=f"beyt_approve_{rid}"),
        IB("❌ رد", callback_data=f"beyt_deny_{rid}"),
    ]])
    try:
        await ctx.bot.send_message(
            ADMIN_ID,
            "🤲 <b>درخواست جدید از بیت‌المال</b>\n\n"
            f"🆔 درخواست: #{to_persian_num(rid)}\n"
            f"👤 نام: <b>{name}</b>\n"
            f"🔗 یوزرنیم: {esc(uname)}\n"
            f"🔢 آیدی عددی: <code>{user.id}</code>\n"
            f"📊 سطح فانی: {to_persian_num(u.get('player_level') or 1)}\n\n"
            "💼 دارایی کاربر:\n"
            f"🪙 طلا: {to_persian_num(u.get('gold') or 0)} | 🌾 گندم: {to_persian_num(u.get('wheat') or 0)}\n"
            f"🪨 سنگ: {to_persian_num(u.get('stone') or 0)} | 🪵 چوب: {to_persian_num(u.get('wood') or 0)}\n\n"
            f"🤲 مبلغ درخواستی: <b>{to_persian_num(amt)} طلا</b>\n\n"
            "ادمین گرامی — برای تخصیص، «تأیید» را بزن و مبلغ را بفرست.",
            parse_mode="HTML", reply_markup=kb)
    except Exception as e:
        logger.error(f"beyt admin notify: {e}")
    return True


# ═══════════════ خزانهٔ بیت‌المال — ادمین ═══════════════

async def beyt_decide_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if int(q.from_user.id) != ADMIN_ID:
        await safe_answer(q, "⛔ فقط ادمین!", show_alert=True)
        return
    data = q.data
    if data.startswith("beyt_approve_"):
        rid = int(data.split("_")[-1])
        from handlers import admin as _admin
        db = await get_db()
        await ensure_tables(db)
        async with db.execute(
            "SELECT user_id, amount, status FROM beyt_requests WHERE id = ?", (rid,)) as cur:
            row = await cur.fetchone()
        await db.close()
        if not row:
            await safe_answer(q, "❌ درخواست پیدا نشد.", show_alert=True)
            return
        uid, amt, st = row
        if st != "pending":
            await safe_answer(q, f"⚠️ این درخواست قبلاً «{st}» شده.", show_alert=True)
            return
        _admin.ADMIN_OPS[q.from_user.id] = {"action": "beyt_grant", "rid": rid, "uid": str(uid)}
        await safe_answer(q, "✅ مبلغ تخصیصی را بفرست")
        await q.message.reply_text(
            f"💰 <b>تخصیص از بیت‌المال — درخواست #{to_persian_num(rid)}</b>\n\n"
            f"👤 کاربر: <code>{uid}</code>\n"
            f"🤲 درخواستی: {to_persian_num(amt)} طلا\n\n"
            f"مبلغِ تخصیصی را بفرست (فقط عدد — از {to_persian_num(AID_MIN)} تا موجودی خزانه).\n"
            "برای لغو: «انصراف» بفرست.", parse_mode="HTML")
    elif data.startswith("beyt_deny_"):
        rid = int(data.split("_")[-1])
        db = await get_db()
        await ensure_tables(db)
        async with db.execute(
            "SELECT user_id, status FROM beyt_requests WHERE id = ?", (rid,)) as cur:
            row = await cur.fetchone()
        if not row or row[1] != "pending":
            await db.close()
            await safe_answer(q, "⚠️ درخواست قبلاً بررسی شده.", show_alert=True)
            return
        await db.execute(
            "UPDATE beyt_requests SET status = 'denied', decided = ? WHERE id = ?",
            (_now_iran(), rid))
        await db.commit()
        await db.close()
        try:
            await ctx.bot.send_message(
                row[0],
                f"❌ درخواست #{to_persian_num(rid)} بیت‌المال توسط ادمین رد شد.\n"
                "💪 باز هم تلاش کن — فرعونیِ واقعی با استراتژی بالا می‌آید!",
                parse_mode="HTML")
        except Exception:
            pass
        await safe_answer(q, "❌ رد شد")
        try:
            await q.message.reply_text(f"❌ درخواست #{to_persian_num(rid)} رد شد.", parse_mode="HTML")
        except Exception:
            pass


async def beyt_grant_input(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """مبلغ تخصیص از ادمین — از handle_admin_input فراخوانی می‌شود"""
    from handlers.admin import ADMIN_OPS
    user = update.effective_user
    op = ADMIN_OPS.get(user.id) or {}
    text = (update.message.text or "").strip()
    rid = op.get("rid")
    uid = op.get("uid")
    if text in ("انصراف", "لغو", "cancel"):
        ADMIN_OPS.pop(user.id, None)
        await update.message.reply_text("❌ تخصیص لغو شد.", parse_mode="HTML")
        return True
    clean = text.replace("٬", "").replace(",", "").replace("،", "").strip()
    if not clean.isdigit():
        await update.message.reply_text("❌ فقط عدد بفرست یا «انصراف».", parse_mode="HTML")
        return True
    amt = int(clean)
    db = await get_db()
    await ensure_tables(db)
    tg = await treasury_get(db, "gold")
    if amt < AID_MIN or amt > tg:
        await db.close()
        await update.message.reply_text(
            f"❌ مبلغ باید بین {to_persian_num(AID_MIN)} و موجودی خزانه ({to_persian_num(tg)}) باشد.",
            parse_mode="HTML")
        return True
    async with db.execute("SELECT status FROM beyt_requests WHERE id = ?", (rid,)) as cur:
        row = await cur.fetchone()
    if not row or row[0] != "pending":
        await db.close()
        ADMIN_OPS.pop(user.id, None)
        await update.message.reply_text("⚠️ درخواست قبلاً بررسی شده.", parse_mode="HTML")
        return True
    await db.execute(
        "UPDATE beyt_balance SET amount = amount - ? WHERE res = 'gold'", (amt,))
    await db.execute(
        "UPDATE beyt_requests SET status = 'granted', decided = ? WHERE id = ?",
        (_now_iran(), rid))
    tgt = await get_user(db, int(uid)) or {}
    await update_user(db, int(uid), gold=min(
        9223372036854775807, int(tgt.get("gold") or 0) + amt))
    await db.commit()
    new_bal = await treasury_get(db, "gold")
    await db.close()
    ADMIN_OPS.pop(user.id, None)
    await update.message.reply_text(
        f"✅ {to_persian_num(amt)} طلا از بیت‌المال به کاربر <code>{uid}</code> تخصیص یافت.\n"
        f"💰 موجودی جدید خزانه: {to_persian_num(new_bal)}", parse_mode="HTML")
    try:
        await ctx.bot.send_message(
            int(uid),
            f"🏛 <b>بیت‌المال به درخواستت پاسخ داد!</b>\n\n"
            f"💰 {to_persian_num(amt)} طلا از خزانهٔ عدالت فرعونی به تو رسید.\n"
            "🗿 حالا با استراتژی بالا بیا — امپراتوری منتظرت است!",
            parse_mode="HTML")
    except Exception:
        pass
    return True
