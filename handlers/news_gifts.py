# -*- coding: utf-8 -*-
"""V195: 📰 فرعون‌نشنال (اخبارِ رسمیِ امپراتوری) + 🎁 گیفت‌کدِ حرفه‌ای
────────────────────────────────────────────────────────
کاربر:
  • «فرعون‌نشنال» یا دکمهٔ 📰 در «📂 دیگر» → ۱۰ خبرِ آخر
  • «کد فرعون [کد]» → دریافتِ هدیه (تکی/ترکیبی، مصرفی/زمانی/سطحی)
ادمین:
  • «خبر فرعون: متنِ خبر» → ثبتِ خبر؛ درجا در فرعون‌نشنال می‌نشیند
  • «کدساز فرعون نام | آیتم‌ها | گزینه‌ها» → ساختِ کد
      آیتم‌ها:  طلا:50k,گندم:20k,سنگ:10k,چوب:5k,اعتبار:100,سرباز:50,فیل:10,کاهن:20,گوشت:1k,جوجه:2k,تسبیح:500
      گزینه‌ها: حداکثر:100 (مصرفِ کل) | سطح:5 (حداقلِ سطح) | انقضا:3روز | هرکسی:1 (تعداد برای هر نفر)
پنل ادمین: دکمه‌های «📰 خبررسانی» و «🎁 گیفت‌کد» با راهنمای کامل
امنیت: BEGIN IMMEDIATE کوتاه + کد فقط با فرمانِ ادمین + لاگِ مصرف"""
import json
import logging
from datetime import datetime, timedelta, timezone

from telegram import Update
from telegram.ext import ContextTypes

from config import ADMIN_ID
from db import get_db, get_user
from utils.helpers import en_num, esc, format_big, parse_amount, now_iso
from utils.keyboards import IKB, back_button, COLOR_BLUE, COLOR_GREEN, COLOR_RED, COLOR_YELLOW

logger = logging.getLogger(__name__)

ITEM_LABELS = {
    "gold": "🪙 طلا", "wheat": "🌾 گندم", "stone": "🪨 سنگ", "wood": "🪵 چوب",
    "credit": "💎 اعتبار", "soldier": "⚔️ سرباز", "elephant": "🐘 فیل",
    "priest": "📿 کاهن", "meat": "🥩 گوشت", "chick": "🐣 جوجه",
    "rosary": "📿 تسبیح",
}
ALIASES = {
    "طلا": "gold", "گندم": "wheat", "سنگ": "stone", "چوب": "wood",
    "اعتبار": "credit", "کریستال": "credit",
    "سرباز": "soldier", "فیل": "elephant", "کاهن": "priest",
    "گوشت": "meat", "جوجه": "chick", "تسبیح": "rosary",
    "gold": "gold", "wheat": "wheat", "stone": "stone", "wood": "wood",
    "credit": "credit", "soldier": "soldier", "elephant": "elephant",
    "priest": "priest", "meat": "meat", "chick": "chick", "rosary": "rosary",
}

SEP = "═══════════════════"


def _fa_date(iso):
    """V196: تاریخِ شمسیِ تهران"""
    from utils.helpers import fa_datetime
    return fa_datetime(iso)


async def ensure_tables(db):
    await db.execute(
        "CREATE TABLE IF NOT EXISTS pharaoh_news ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT, at TEXT)")
    await db.execute(
        "CREATE TABLE IF NOT EXISTS gift_codes ("
        "code TEXT PRIMARY KEY, items TEXT, max_uses INTEGER DEFAULT 0,"
        "per_user INTEGER DEFAULT 1, min_level INTEGER DEFAULT 0,"
        "expires_at TEXT, active INTEGER DEFAULT 1, uses INTEGER DEFAULT 0,"
        "created_by INTEGER, created_at TEXT)")
    await db.execute(
        "CREATE TABLE IF NOT EXISTS gift_code_log ("
        "code TEXT, user_id INTEGER, at TEXT,"
        "PRIMARY KEY (code, user_id))")
    await db.commit()


# ═══════════ 📰 فرعون‌نشنال ═══════════

async def news_feed_text(db):
    await ensure_tables(db)
    async with db.execute(
            "SELECT id, text, at FROM pharaoh_news ORDER BY id DESC LIMIT 10") as cur:
        rows = await cur.fetchall()
    if not rows:
        return ("📰 <b>فرعون‌نشنال</b> 𓂀\n" + SEP + "\n\n"
                "هنوز خبری از دربار نرسیده است! کاتب‌ها دارند با جوهرِ طلا می‌نویسند… 🖋️\n"
                "اولین خبرِ رسمی به‌زودی اینجا می‌درخشد 🌟")
    lines = [f"📰 <b>فرعون‌نشنال</b> 𓂀 — تابلوی اخبارِ امپراتوری",
             f"(۱۰ خبرِ آخر — از تازه به قدیم)\n{SEP}"]
    from utils.helpers import md_inline
    for i, (nid, text, at) in enumerate(rows, 1):
        # V196: تاریخ نقل‌قولیِ جمع + متنِ عینِ ادمین با مارک‌داونِ رندرشده
        lines.append(f"\n🗞 <b>خبرِ {en_num(i)}</b>\n<blockquote>🗓 {_fa_date(at)}</blockquote>\n{md_inline(text.strip()[:1200])}")
    lines.append(f"\n{SEP}\n🗣 از اخبار غافل نشو — قدرت یعنی خبرداری!")
    return "\n".join(lines)


async def cmd_national(update, ctx):
    """نمایشِ فرعون‌نشنال (کب‌بکِ منوی دیگر + فرمانِ متنی)"""
    q = getattr(update, "callback_query", None)
    db = await get_db()
    try:
        text = await news_feed_text(db)
    finally:
        await db.close()
    kb = [[IKB("🔙", "more_menu", COLOR_BLUE)]] if q else back_button("more_menu")
    if q:
        try:
            await q.edit_message_text(text, parse_mode="HTML", reply_markup=kb,
                                      disable_web_page_preview=True)
        except Exception:
            await q.message.reply_text(text, parse_mode="HTML")
        await q.answer()
    else:
        # V205 (فرمان مالک): فرعون‌نشنال با عکسِ سینماییِ اختصاصی
        try:
            from pathlib import Path as _P
            _img = _P(__file__).resolve().parent.parent / "miniapp" / "img" / "national.jpg"
            if _img.exists():
                with open(_img, "rb") as _fh:
                    await update.message.reply_photo(_fh, caption=text[:1000], parse_mode="HTML",
                                                     disable_web_page_preview=True)
            else:
                await update.message.reply_text(text, parse_mode="HTML",
                                                disable_web_page_preview=True)
        except Exception:
            await update.message.reply_text(text, parse_mode="HTML",
                                            disable_web_page_preview=True)


async def news_add(update: Update, ctx, raw):
    """ادمین: «خبر فرعون: متن» — درجا در فرعون‌نشنال"""
    user = update.effective_user
    if user.id != ADMIN_ID:
        await update.message.reply_text("📰 خبررسانی فقط از سوی دربار است!")
        return
    body = raw.split(":", 1)[1].strip() if ":" in raw else ""
    if not body:
        await update.message.reply_text("فرمت: <code>خبر فرعون: متنِ خبر</code>", parse_mode="HTML")
        return
    db = await get_db()
    try:
        await ensure_tables(db)
        await db.execute("INSERT INTO pharaoh_news (text, at) VALUES (?, ?)",
                         (body[:1200], now_iso()))
        # سقفِ آرشیو: ۲۰۰ خبر — قدیمی‌ها حذف
        await db.execute(
            "DELETE FROM pharaoh_news WHERE id NOT IN "
            "(SELECT id FROM pharaoh_news ORDER BY id DESC LIMIT 200)")
        await db.commit()
        async with db.execute("SELECT COUNT(*) FROM pharaoh_news") as cur:
            n = (await cur.fetchone())[0]
    finally:
        await db.close()
    await update.message.reply_text(
        f"📰 <b>خبر ثبت شد — درجا در فرعون‌نشنال!</b> 𓂀\n{SEP}\n\n{esc(body[:800])}\n\n"
        f"🗄 کلِ اخبارِ آرشیو: <code>{en_num(n)}</code> | کاربران با «فرعون‌نشنال» می‌بینند",
        parse_mode="HTML")


async def news_admin_guide(update, ctx):
    """کب‌بکِ پنل ادمین — راهنمای خبررسانی"""
    from utils.keyboards import IKB as _IKB
    q = getattr(update, "callback_query", None)
    if not q or q.from_user.id != ADMIN_ID:
        if q: await q.answer("فقط دربار!", show_alert=True)
        return
    text = (
        "📰 <b>خبررسانیِ فرعون‌نشنال</b> 𓂀\n" + SEP + "\n\n"
        "هر خبری که اینجا ثبت کنی <b>درجا</b> در تابلوی «📰 فرعون‌نشنال» (منوی «📂 دیگر») "
        "برای همهٔ مصری‌ها می‌نشیند.\n\n"
        "✍️ <b>فرمت:</b>\n<code>خبر فرعون: متنِ خبرِ تو (می‌تواند چند خط باشد)</code>\n\n"
        "💡 <b>نمونه‌ها:</b>\n"
        "<code>خبر فرعون: از امشب غنیمتِ شکار دو برابر شد — تا ۴۸ ساعت! ⚔️</code>\n"
        "<code>خبر فرعون: تورنمنتِ قبیله‌ای فصلِ جدید آغاز شد — قبیله‌ات را آماده کن!</code>\n\n"
        "🗄 آخرین ۱۰ خبر در تابلو می‌ماند (آرشیو تا ۲۰۰ عدد).")
    if q:
        try:
            await q.edit_message_text(text, parse_mode="HTML",
                                      reply_markup=[[IKB("🔙", "admin_panel", COLOR_BLUE)]])
        except Exception:
            await q.message.reply_text(text, parse_mode="HTML")
        await q.answer()
    else:
        await update.message.reply_text(text, parse_mode="HTML")


# ═══════════ 🎁 گیفت‌کد ═══════════

def _parse_items(s):
    """«طلا:50k,گندم:20k,سرباز:10» → {gold:50000,...} — مقدارها با k/m هم اوکی"""
    items = {}
    for part in (s or "").replace("،", ",").split(","):
        part = part.strip()
        if not part or ":" not in part:
            continue
        name, _, val = part.partition(":")
        key = ALIASES.get(name.strip().lower()) or ALIASES.get(name.strip())
        amt = parse_amount(val)
        if key and amt and amt > 0:
            items[key] = items.get(key, 0) + amt
    return items


def _items_lines(items):
    out = []
    for k, v in items.items():
        out.append(f"  {ITEM_LABELS.get(k, k)}: <code>{format_big(v)}</code>")
    return "\n".join(out)


async def gift_guide(update, ctx):
    """کب‌بکِ پنل ادمین — راهنمای کاملِ گیفت‌کد"""
    q = getattr(update, "callback_query", None)
    if not q or q.from_user.id != ADMIN_ID:
        if q: await q.answer("فقط دربار!", show_alert=True)
        return
    text = (
        "🎁 <b>گیفت‌کدِ فرعون — راهنمای کامل</b> 𓂀\n" + SEP + "\n\n"
        "✍️ <b>ساختِ کد (یک خط):</b>\n"
        "<code>کدساز فرعون نامِ‌کد | آیتم‌ها | گزینه‌ها</code>\n\n"
        "📦 <b>آیتم‌ها</b> (ترکیبی — هر چندتا که بخواهی):\n"
        "<code>طلا:50k,گندم:20k,سنگ:10k,چوب:5k,اعتبار:100,سرباز:50,فیل:10,کاهن:20,گوشت:1k,جوجه:2k,تسبیح:500</code>\n"
        "💡 اعداد با k/m هم خوانده می‌شوند (50k = 50,000).\n\n"
        "⚙️ <b>گزینه‌ها</b> (اختیاری — با ویرگول جدا):\n"
        "• <code>حداکثر:100</code> → مصرفی: کلِ کد فقط ۱۰۰ بار مصرف می‌شود (0 = بی‌نهایت)\n"
        "• <code>سطح:5</code> → سطحی: فقط بازیکنانِ سطحِ ۵ به بالا\n"
        "• <code>انقضا:3روز</code> → زمانی: بعدِ ۳ روز منقضی می‌شود (انقضا:24ساعت هم اوکی)\n"
        "• <code>هرکسی:1</code> → هر نفر چند بار می‌تواند (پیش‌فرض ۱)\n\n"
        "🌟 <b>نمونه‌ها:</b>\n"
        "<code>کدساز فرعون NOWRUZ | طلا:100k,گندم:50k | انقضا:7روز,سطح:3</code>\n"
        "<code>کدساز فرعون ARMY100 | سرباز:100,گوشت:2k,جوجه:3k | حداکثر:50</code>\n"
        "<code>کدساز فرعون VIP | طلا:1m,فیل:20 | حداکثر:5,سطح:30,هرکسی:1</code>\n\n"
        "🎯 <b>مصرفِ توسطِ کاربران:</b> کافیست بنویسند <code>کد فرعون نامِ‌کد</code>\n\n"
        "📋 مدیریت: کدِ تکراری = به‌روزرسانی | غیرفعال‌سازی: <code>کدساز فرعون نام | خاموش</code>"
        " | روشن: <code>کدساز فرعون نام | روشن</code>")
    if q:
        try:
            await q.edit_message_text(text, parse_mode="HTML",
                                      reply_markup=[[IKB("🔙", "admin_panel", COLOR_BLUE)]])
        except Exception:
            await q.message.reply_text(text, parse_mode="HTML")
        await q.answer()
    else:
        await update.message.reply_text(text, parse_mode="HTML")


def _parse_expiry(v):
    import re as _re
    v = (v or "").strip().lower()
    num = _re.sub(r"[^0-9]", "", v)
    if v.endswith("روز") or v.endswith("day") or v.endswith("days"):
        return timedelta(days=int(num or 0))
    if v.endswith("ساعت") or v.endswith("hour") or v.endswith("hours"):
        return timedelta(hours=int(num or 0))
    d = parse_amount(num)
    if d:
        return timedelta(days=d)  # عددِ خالی = روز
    return None


async def gift_create(update: Update, ctx, raw):
    """ادمین: «کدساز فرعون نام | آیتم‌ها | گزینه‌ها» — تکی/ترکیبی، مصرفی/زمانی/سطحی"""
    user = update.effective_user
    if user.id != ADMIN_ID:
        return
    body = raw[len("کدساز فرعون"):].strip()
    parts = [p.strip() for p in body.replace("｜", "|").split("|")]
    if not parts or not parts[0]:
        await gift_guide(update, ctx)
        return
    code = parts[0].replace(" ", "_").upper()[:40]
    if len(parts) == 2 and parts[1].lower() in ("خاموش", "off", "روشن", "on"):
        db = await get_db()
        try:
            await ensure_tables(db)
            act = 1 if parts[1].lower() in ("روشن", "on") else 0
            cur = await db.execute("UPDATE gift_codes SET active=? WHERE code=?", (act, code))
            await db.commit()
            if cur.rowcount:
                await update.message.reply_text(
                    f"🎁 کد <code>{esc(code)}</code> «{'فعال' if act else 'غیرفعال'}» شد.",
                    parse_mode="HTML")
            else:
                await update.message.reply_text("کدی با این نام نیست.", parse_mode="HTML")
            return
        finally:
            await db.close()
    items = _parse_items(parts[1] if len(parts) > 1 else "")
    if not items:
        await update.message.reply_text(
            "❌ آیتم‌ها را درست بنویس: <code>طلا:50k,گندم:20k,سرباز:10</code>", parse_mode="HTML")
        return
    max_uses, per_user, min_level, expires_at = 0, 1, 0, None
    if len(parts) > 2:
        for opt in parts[2].replace("،", ",").split(","):
            opt = opt.strip()
            if ":" not in opt:
                continue
            k, _, v = opt.partition(":")
            k, v = k.strip().lower(), v.strip()
            if k in ("حداکثر", "max"):
                max_uses = parse_amount(v) or 0
            elif k in ("سطح", "level"):
                min_level = parse_amount(v) or 0
            elif k in ("هرکسی", "هر_کسی", "per_user"):
                per_user = max(1, parse_amount(v) or 1)
            elif k in ("انقضا", "expire", "expires"):
                td = _parse_expiry(v)
                if td is not None:
                    expires_at = (datetime.now(timezone.utc) + td).isoformat()
    db = await get_db()
    try:
        await ensure_tables(db)
        await db.execute(
            "INSERT INTO gift_codes (code, items, max_uses, per_user, min_level, expires_at,"
            " active, uses, created_by, created_at) VALUES (?,?,?,?,?,?,1,0,?,?) "
            "ON CONFLICT(code) DO UPDATE SET items=excluded.items, max_uses=excluded.max_uses,"
            " per_user=excluded.per_user, min_level=excluded.min_level,"
            " expires_at=excluded.expires_at, active=1",
            (code, json.dumps(items, ensure_ascii=False), max_uses, per_user,
             min_level, expires_at, user.id, now_iso()))
        await db.commit()
    finally:
        await db.close()
    cond = []
    if max_uses:
        cond.append(f"مصرفی: کل <code>{en_num(max_uses)}</code> بار")
    if min_level:
        cond.append(f"سطحی: از <code>{en_num(min_level)}</code>")
    if expires_at:
        cond.append(f"زمانی: تا <code>{_fa_date(expires_at)}</code>")
    await update.message.reply_text(
        f"🎁 <b>گیفت‌کد ساخته شد!</b> 𓂀\n{SEP}\n\n"
        f"🔖 کد: <code>{esc(code)}</code>\n"
        f"📦 محتوا (ترکیبی):\n{_items_lines(items)}\n\n"
        f"⚙️ قواعد: {' | '.join(cond) if cond else 'بدونِ محدودیت (همه، همیشه)'} | "
        f"هر نفر: <code>{en_num(per_user)}</code> بار\n"
        f"🎯 کاربران می‌نویسند: <code>کد فرعون {esc(code)}</code>",
        parse_mode="HTML")


async def gift_redeem(update: Update, ctx, raw):
    """کاربر: «کد فرعون [کد]» — بررسیِ کامل + اهدای محتوا"""
    user = update.effective_user
    code = raw[len("کد فرعون"):].strip().replace(" ", "_").upper()[:40]
    if not code:
        await update.message.reply_text("فرمت: <code>کد فرعون نامِ‌کد</code>", parse_mode="HTML")
        return
    db = await get_db()
    try:
        await ensure_tables(db)
        async with db.execute("SELECT * FROM gift_codes WHERE code=?", (code,)) as cur:
            row = await cur.fetchone()
        if not row:
            await update.message.reply_text(
                f"🕵️ کدِ <code>{esc(code)}</code> در دربار شنیده نشد — املای کد را چک کن!",
                parse_mode="HTML")
            return
        r = dict(zip(["code", "items", "max_uses", "per_user", "min_level",
                      "expires_at", "active", "uses", "created_by", "created_at"], row))
        if not r["active"]:
            await update.message.reply_text("💤 این کد خاموش شده است.", parse_mode="HTML")
            return
        if r["expires_at"]:
            try:
                if datetime.now(timezone.utc) > datetime.fromisoformat(r["expires_at"]):
                    await update.message.reply_text("⌛️ این کد منقضی شده است (کدِ زمانی).",
                                                    parse_mode="HTML")
                    return
            except Exception:
                pass
        if r["max_uses"] and (r["uses"] or 0) >= r["max_uses"]:
            await update.message.reply_text(
                "🧾 این کدِ مصرفی تمام شده — همهٔ نوبت‌ها گرفته شد!",
                parse_mode="HTML")
            return
        u = await get_user(db, user.id)
        if not u:
            await update.message.reply_text("👁 اول از ربات /start کن.")
            return
        lvl = int(u.get("player_level") or 1)
        if r["min_level"] and lvl < r["min_level"]:
            await update.message.reply_text(
                f"⛔ این کدِ سطحی است — حداقلِ سطح: <code>{en_num(r['min_level'])}</code> | سطحِ تو: <code>{en_num(lvl)}</code>",
                parse_mode="HTML")
            return
        async with db.execute("SELECT COUNT(*) FROM gift_code_log WHERE code=? AND user_id=?",
                              (code, user.id)) as cur:
            mine = (await cur.fetchone())[0]
        if mine >= (r["per_user"] or 1):
            await update.message.reply_text("😏 تو قبلاً سهمِ خودت را از این کد برده‌ای!",
                                            parse_mode="HTML")
            return
        items = json.loads(r["items"] or "{}")
        # اهدای اتمی
        cur_map = {"gold": "gold", "wheat": "wheat", "stone": "stone",
                   "wood": "wood", "credit": "credit"}
        for key, val in items.items():
            if key in cur_map:
                await db.execute(f"UPDATE users SET {cur_map[key]} = MAX(0, {cur_map[key]} + ?) "
                                 "WHERE user_id = ?", (val, user.id))
        await db.execute("UPDATE gift_codes SET uses = uses + 1 WHERE code=?", (code,))
        await db.execute("INSERT OR IGNORE INTO gift_code_log (code, user_id, at) VALUES (?,?,?)",
                         (code, user.id, now_iso()))
        await db.commit()
        async with db.execute("SELECT gold, wheat, stone, wood, credit FROM users WHERE user_id=?",
                              (user.id,)) as cur:
            bal = await cur.fetchone()
        units = {k: v for k, v in items.items()
                 if k in ("soldier", "elephant", "priest", "meat", "chick", "rosary")}
        if units:
            from db import add_army_units, add_army_food
            for k, v in units.items():
                if k in ("meat", "chick", "rosary"):
                    await add_army_food(db, user.id, k, v)
                else:
                    await add_army_units(db, user.id, k, v)
        await update.message.reply_text(
            f"🎉 <b>هدیهٔ گیفت‌کد دریافت شد!</b> 𓂀\n{SEP}\n\n"
            f"🔖 کد: <code>{esc(code)}</code>\n📦 {_items_lines(items).replace(chr(10), chr(10))}\n\n"
            f"💎 موجودیِ جدید: طلا <code>{format_big(bal[0] if bal else 0)}</code> | "
            f"گندم <code>{format_big(bal[1] if bal else 0)}</code> | "
            f"سنگ <code>{format_big(bal[2] if bal else 0)}</code>" +
            (f"\n⚔️ آیتم‌های لشکر هم به انبار رفت!" if units else ""),
            parse_mode="HTML")
        logger.info(f"GIFT CODE REDEEM: {user.id} code={code}")
    except Exception as e:
        logger.error(f"gift_redeem: {e}", exc_info=True)
        await update.message.reply_text("💥 خطا در پردازشِ کد — دوباره تلاش کن.")
    finally:
        await db.close()
