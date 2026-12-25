"""V130: 🔥 جهنم فرعون 🔥
- ادمین کل کاربر را به جهنم می‌اندازد (/hell) و آزاد می‌کند (/unhell)
- کاربرِ ۷ روز بی‌فعال به‌صورت خودکار می‌رود جهنم
- هر ۴۸ ساعت در همهٔ گروه‌ها (اگر جهنمی وجود داشته باشد) پیام رأی‌گیری ۲ دقیقه‌ای:
    🔥 شلاق زدن (هر فشار: همهٔ جهنمیان ۵۰ طلا از دست می‌دهند)
    💀 نابودش کن (هر فشار: ۱۰٪ شانسِ ۵۰۰۰ طلای همه)
    🕊️ آزادش کن (رأی — اگر رأی آزادی بیشتر از مجازات باشد همه آزاد می‌شوند)
- هر نفر در هر رویداد فقط یک فشار
- بعد از ۲ دقیقه پیام خلاصهٔ نتیجه می‌شود + ادمین کل گزارش کامل و دکمهٔ آزادسازی می‌گیرد
- «جهنمیان»: لیست همهٔ زندانیان جهنم
- «گزارش جهنمی» (ریپلای روی پیام کاربر): گزارش به ادمین با اطلاعات کامل

V144 (درخواست فرعون اعظم — بحران CPU ۱۷٪ > سقف ۱۵٪):
- گزارش ادمین = فقط «یک» پیام، بدون هیچ دکمهٔ شیشه‌ای، فقط اطلاعات گروه
  (شمارش رأی‌ها + نتیجه) — جزئیات رأیِ تک‌تک کاربران و لیست دکمه‌های
  آزادسازی (۶۰ دکمه!) حذف شد. آزادسازی فقط با /unhell آیدی.
- ریشهٔ فشار CPU: حلقه‌های N+1 (برای هر جهنمی یک SELECT + یک UPDATE + یک
  COMMIT در حالت journal=DELETE!) → همه با SQL تجمیعی (یک statement + یک
  commit) جایگزین شد: جریمهٔ طلا، آزادسازی، پاکسازی منقضی‌ها، زندان خودکار.
- زندان خودکار روزانه با LIMIT (HELL_AUTO_BATCH) و یک INSERT دسته‌ای.
- گزارش جهنمی (ریپلای) هم بدون دکمه شد؛ دکمه‌های قدیمی روی پیام‌های قبلی
  هنوز کار می‌کنند (سازگاری عقب‌رو).
"""
import asyncio
import logging
import random
import time as _time
from datetime import datetime, timedelta, timezone

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from db import (get_db, get_user, update_user, get_all_groups)
from utils.helpers import to_persian_num, esc, now_iso, safe_answer  # V135: safe_answer
from config import ADMIN_ID
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)

HELL_WHIP_GOLD = 50          # هر شلاق
HELL_DESTROY_GOLD = 5000     # هر نابودیِ موفق
HELL_DESTROY_CHANCE = 0.10   # شانس نابودی
HELL_INACTIVE_DAYS = 7       # آستانه بی‌فعالیتی
HELL_AUTO_DURATION = 0       # (V138 منسوط) — جاش HELL_SENTENCE_HOURS آمد
HELL_SENTENCE_HOURS = 1      # V138 (درخواست فرعون اعظم): مهلت عذاب‌دهی جهنمیان = ۱ ساعت
HELL_EVENT_SECONDS = 120     # مدت رأی‌گیری در گروه
HELL_TICK_HOURS = 48         # فاصلهٔ رویدادها

# V135: سقف گزارش ادمین — با صدها جهنمی/رأی، پیام از ۴۰۹۶ کاراکتر تلگرام رد می‌شد
# V144: ثابت‌های گزارشِ جدید — دیگر دکمه/جزئیات کاربر در گزارش ادمین نیست
HELL_REPORT_MAX_VOTES = 80   # (منسوط — فقط برای سازگاری import های قدیمی)
HELL_REPORT_MAX_INMATES = 60 # (منسوط — همان بالا)
HELL_AUTO_BATCH = 300        # سقف زندانی‌کردن خودکار در هر شب (ضد انفجار CPU)
_CHUNK = 400                 # اندازهٔ دستهٔ IN(...) — زیر سقف ۹۹۹ متغیر SQLite


def _chunk_text(text, limit=3800):
    """V135: متن را خط‌به‌خط به تکه‌های ≤ limit می‌شکند (ریشهٔ فیکس «Text is too long»)"""
    text = text or ""
    if len(text) <= limit:
        return [text]
    chunks, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:          # خطِ خیلی بلند خودش شکسته می‌شود
            chunks.append(line[:limit])
            line = line[limit:]
        if not line:
            continue
        if len(cur) + len(line) + 1 > limit:
            chunks.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        chunks.append(cur)
    return chunks or [""]


async def _send_long(bot, chat_id, text, reply_markup=None, parse_mode="HTML"):
    """V135: ارسال پیام‌های بلند در چند بخش — دکمه‌ها فقط به تکهٔ آخر وصل می‌شوند.
    اگر ارسال با فرمت رد شد (تگ HTML خراب و...), بدون فرمت دوباره تلاش می‌کند.
    خروجی: پیام آخر (یا None اگر همه رد شدند)"""
    parts = _chunk_text(text)
    last = len(parts) - 1
    sent = None
    for i, part in enumerate(parts):
        markup = reply_markup if i == last else None
        try:
            sent = await bot.send_message(chat_id, part, parse_mode=parse_mode, reply_markup=markup)
        except Exception:
            try:
                sent = await bot.send_message(chat_id, part, parse_mode=None, reply_markup=markup)
            except Exception as e2:
                logger.error(f"_send_long chunk {i + 1}/{len(parts)} to {chat_id} failed: {e2}")
    return sent

# رویدادهای زنده: {(eid, chat_id): {...}} — در حافظه؛ ری‌استارت وسط رویداد فقط همان رویداد ۲ دقیقه‌ای را می‌کشد
HELLO_EVENTS = {}
_report_cooldown = {}  # ضد اسپم گزارش: {user_id: timestamp}


def _hell_kb(eid):
    return KB([[
        InlineKeyboardButton("🔥 شلاق", callback_data=f"hell_{eid}_whip"),
        InlineKeyboardButton("💀 نابودی", callback_data=f"hell_{eid}_destroy"),
        InlineKeyboardButton("🕊️ آزادی", callback_data=f"hell_{eid}_free"),
    ]])


def _parse_iso(s):
    try:
        return datetime.fromisoformat(s)
    except Exception:
        return None


def _days_left(until_iso):
    dt = _parse_iso(until_iso)
    if not dt:
        return None
    return max(0, (dt - datetime.now(timezone.utc)).total_seconds() / 86400)


# ---------------- DB helpers ----------------

async def hell_add(db, user_id, reason, by, days=0, hours=0):
    """V138: علاوه بر روز، ساعت هم می‌گیرد — مهلت عذاب‌دهی حالا می‌تواند ۱ ساعت باشد"""
    until = (datetime.now(timezone.utc) + timedelta(days=days, hours=hours)).isoformat()
    await db.execute(
        "INSERT INTO pharaoh_hell (user_id, reason, jailed_by, duration_days, jailed_at, until) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET reason=excluded.reason, jailed_by=excluded.jailed_by, "
        "duration_days=excluded.duration_days, jailed_at=excluded.jailed_at, until=excluded.until, "
        "released_at=NULL",
        (user_id, reason, by, days, now_iso(), until))
    await db.commit()
    return until


async def _bulk_release(db, user_ids):
    """V144: آزادسازی دسته‌ای — یک/چند statement با یک commit (به‌جای N کامیت)"""
    if not user_ids:
        return
    ids = list(user_ids)
    stamp = now_iso()
    for i in range(0, len(ids), _CHUNK):
        chunk = ids[i:i + _CHUNK]
        await db.execute(
            f"UPDATE pharaoh_hell SET released_at = ? "
            f"WHERE user_id IN ({','.join('?' * len(chunk))}) AND released_at IS NULL",
            [stamp, *chunk])
    await db.commit()


async def hell_release(db, user_id):
    await _bulk_release(db, [user_id])


async def _bulk_gold_penalty(db, user_ids, amount):
    """V144: جریمهٔ طلای دسته‌ای — معادل gold=max(0,gold-amount) برای همه،
    با SQL تجمیعی و فقط یک commit (ریشه‌درمانی فشار CPU محکمهٔ جهنم)"""
    if not user_ids or amount <= 0:
        return
    ids = list(user_ids)
    for i in range(0, len(ids), _CHUNK):
        chunk = ids[i:i + _CHUNK]
        await db.execute(
            f"UPDATE users SET gold = MAX(0, gold - ?) "
            f"WHERE user_id IN ({','.join('?' * len(chunk))})",
            [amount, *chunk])
    await db.commit()


async def hell_all(db):
    """همهٔ زندانیان فعال + پاکسازی منقضی‌ها"""
    async with db.execute(
            "SELECT h.user_id, h.reason, h.jailed_by, h.duration_days, h.jailed_at, h.until, "
            "u.first_name, u.username FROM pharaoh_hell h "
            "LEFT JOIN users u ON u.user_id = h.user_id "
            "WHERE h.released_at IS NULL ORDER BY h.jailed_at") as cur:
        rows = await cur.fetchall()
    cols = [d[0] for d in cur.description]
    out, now = [], datetime.now(timezone.utc)
    expired = []
    for r in rows:
        d = dict(zip(cols, r))
        dt = _parse_iso(d["until"] or "")
        if dt and dt <= now:
            expired.append(d["user_id"])  # مدت تمام شده → آزادی خودکار
            continue
        out.append(d)
    # V144: پاکسازی دسته‌ای منقضی‌ها — قبلاً برای هر نفر یک UPDATE+COMMIT بود
    if expired:
        await _bulk_release(db, expired)
    return out


# ---------------- ورود/خروج (ادمین) ----------------

async def admin_hell_send(update, ctx, parts):
    """/hell <id> [روزها] — انداختن کاربر به جهنم"""
    try:
        tid = int(parts[1])
        # V138: اگر روزها داده نشد → پیش‌فرض مهلت ۱ ساعته (درخواست فرعون اعظم)
        if len(parts) >= 3 and parts[2].isdigit():
            days, hours = int(parts[2]), 0
        else:
            days, hours = 0, HELL_SENTENCE_HOURS
        db = await get_db()
        u = await get_user(db, tid)
        if not u:
            await db.close()
            await update.message.reply_text("❌ کاربر یافت نشد!")
            return
        until = await hell_add(db, tid, "محکومیت توسط فرعون اعظم", "admin", days, hours=hours)
        await db.close()
        try:
            # V131: احترام به تنظیم «اعلان جهنم فرعون»
            from utils.helpers import user_setting_on
            if await user_setting_on(tid, "notif_hell"):
                await ctx.bot.send_message(
                    tid,
                    "🔥 <b>به جهنم فرعون انداخته شدی!</b> 🔥\n\n"
                    f"⏳ مدت محکومیت: <b>{to_persian_num(days)}</b> روز\n"
                    f"📜 دلیل: {esc('محکومیت توسط فرعون اعظم')}\n\n"
                    "😱 سرنوشتت حالا دست دیگران است: شلاق، نابودی یا آزادی!",
                    parse_mode="HTML")
        except Exception:
            pass
        await update.message.reply_text(
            f"🔥 کاربر <code>{tid}</code> برای <b>{to_persian_num(days)}</b> روز به جهنم فرعون رفت!\n"
            f"⏳ آزادی: {until[:10]}",
            parse_mode="HTML")
    except (ValueError, IndexError):
        await update.message.reply_text("❌ فرمت: /hell آیدی [روزها]")


async def admin_unhell_send(update, ctx, parts):
    """/unhell <id> — آزادسازی از جهنم"""
    try:
        tid = int(parts[1])
        db = await get_db()
        await hell_release(db, tid)
        await db.close()
        try:
            # V131: احترام به تنظیم «اعلان جهنم فرعون»
            from utils.helpers import user_setting_on
            if await user_setting_on(tid, "notif_hell"):
                await ctx.bot.send_message(
                    tid, "🕊️ <b>فرعون اعظم تو را از جهنم آزاد کرد!</b> 🕊️\n\n💪 مواظب باش دوباره نیفی!", parse_mode="HTML")
        except Exception:
            pass
        await update.message.reply_text(f"🕊️ کاربر <code>{tid}</code> از جهنم آزاد شد!", parse_mode="HTML")
    except (ValueError, IndexError):
        await update.message.reply_text("❌ فرمت: /unhell آیدی")


# ---------------- لیست جهنمیان ----------------

async def cmd_hellmates(update, ctx):
    """«جهنمیان» — لیست همهٔ ساکنان جهنم"""
    try:
        db = await get_db()
        inmates = await hell_all(db)
        await db.close()
        if not inmates:
            await update.message.reply_text(
                "🕊️ <b>جهنم فرعون خالی است!</b>\n\n😇 فعلاً کسی لیاقت جهنم را پیدا نکرده!",
                parse_mode="HTML")
            return
        lines = ["🔥 <b>ساکنان جهنم فرعون</b> 🔥\n"]
        for d in inmates[:30]:
            dl = _days_left(d["until"])
            dl_txt = f"{to_persian_num(max(1, int(dl) + 1))} روز" if dl is not None else "؟"
            uname = f" @{d['username']}" if d.get("username") else ""
            lines.append(
                f"• 👤 <b>{esc(d.get('first_name') or 'ناشناس')}</b>{uname} (<code>{d['user_id']}</code>)\n"
                f"   ⏳ باقی‌مانده: {dl_txt} | 📜 {esc(d.get('reason') or '؟')}")
        # V131-FIX: با ۱۱۱۰ نفر، پیام از حد ۴۰۹۶ کاراکتر تلگرام رد می‌شد و
        # exception بی‌صدا قورت داده می‌شد → هیچی نمایش داده نمی‌شد!
        # الان فقط ۳۰ نفر اول + «+x نفر دیگر»
        rest = len(inmates) - 30
        if rest > 0:
            lines.append(f"\n➕ و <b>{to_persian_num(rest)}</b> نفر دیگر...")
        lines.append(f"\n💀 تعداد کل: <b>{to_persian_num(len(inmates))}</b> نفر")
        await update.message.reply_text("\n".join(lines), parse_mode="HTML")
    except Exception as e:
        logger.error(f"cmd_hellmates error: {e}", exc_info=True)


# ---------------- رویداد ۴۸ ساعته گروه‌ها ----------------

async def hell_pageant_tick(ctx):
    """هر ۴۸ ساعت: اگر جهنمی وجود دارد، در همهٔ گروه‌ها رأی‌گیری ۲ دقیقه‌ای برگزار می‌شود"""
    try:
        db = await get_db()
        inmates = await hell_all(db)
        await db.close()
        if not inmates:
            return  # قانون: اگر هیچ جهنمی نبود هیچ پیامی نرو!
        groups = await get_all_groups()
        if not groups:
            return
        eid = now_iso()
        for chat_id in groups:
            try:
                await _start_hell_event(ctx, chat_id, eid, inmates)
                await asyncio.sleep(1.5)  # جلوگیری از فلود تلگرام
            except Exception as e:
                logger.error(f"hell event send error {chat_id}: {e}")
    except Exception as e:
        logger.error(f"hell_pageant_tick error: {e}", exc_info=True)


async def _start_hell_event(ctx, chat_id, eid, inmates):
    names = "\n".join(
        f"• 👤 {esc(d.get('first_name') or 'ناشناس')} (<code>{d['user_id']}</code>)" for d in inmates[:15])
    text = (
        "🔥 <b>محکمهٔ جهنم فرعون!</b> 🔥\n\n"
        f"😈 این‌ها <b>{to_persian_num(len(inmates))}</b> نفر ساکن جهنم‌اند:\n"
        f"{names}\n\n"
        "⚡ <b>سرنوشت‌شان را تو تعیین کن! (۲ دقیقه)</b>\n"
        "⚠️ فقط <b>یک</b> دکمه را می‌توانی بزنی!\n\n"
        "🔥 شلاق: هر فشار = همه ۵۰ طلا می‌بازند\n"
        "💀 نابودی: هر فشار = ۱۰٪ شانسِ ۵۰۰۰ طلای همه\n"
        "🕊️ آزادی: اگر رأی آزادی بیشتر شود، همه آزاد می‌شوند!\n\n"
        "🗳️ فشارها: 🔥۰ | 💀۰ | 🕊️۰"
    )
    msg = await ctx.bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=_hell_kb(eid))
    HELLO_EVENTS[(eid, chat_id)] = {
        "eid": eid, "chat_id": chat_id, "message_id": msg.message_id,
        "votes": {}, "inmates": [d["user_id"] for d in inmates],
        "inmate_rows": inmates,
    }
    asyncio.create_task(
        _finish_hell_event(ctx, eid, chat_id, HELL_EVENT_SECONDS))


async def hell_vote(update, ctx, eid, chat_id, action):
    """فشار یکی از سه دکمه — فقط یک بار در هر رویداد"""
    q = update.callback_query
    try:
        ev = HELLO_EVENTS.get((eid, chat_id))
        if not ev:
            await safe_answer(q, "⌛ این محکمه تمام شده!", True)
            return
        user_id = q.from_user.id
        if user_id in ev["votes"]:
            prev = ev["votes"][user_id]
            labels = {"whip": "🔥 شلاق", "destroy": "💀 نابودی", "free": "🕊️ آزادی"}
            await safe_answer(q, f"⚠️ تو قبلاً «{labels.get(prev, prev)}» را زدی! فقط یک بار!", True)
            return
        ev["votes"][user_id] = action
        await safe_answer(q, "✅ رأی‌ات ثبت شد!")
        w = sum(1 for v in ev["votes"].values() if v == "whip")
        d = sum(1 for v in ev["votes"].values() if v == "destroy")
        f = sum(1 for v in ev["votes"].values() if v == "free")
        try:
            await ctx.bot.edit_message_text(
                chat_id=chat_id, message_id=ev["message_id"],
                text=(f"🔥 <b>محکمهٔ جهنم فرعون!</b> 🔥\n\n"
                      f"⚡ سرنوشت جهنمیان در دستان شماست! (۲ دقیقه)\n"
                      f"⚠️ هر نفر فقط یک فشار!\n\n"
                      f"🗳️ فشارها: 🔥{to_persian_num(w)} | 💀{to_persian_num(d)} | 🕊️{to_persian_num(f)}"),
                parse_mode="HTML", reply_markup=_hell_kb(eid))
        except Exception:
            pass
    except Exception as e:
        logger.error(f"hell_vote error: {e}", exc_info=True)


async def _finish_hell_event(ctx, eid, chat_id, delay):
    """پس از ۲ دقیقه: اعمال نتایج + پیام خلاصه + گزارش کامل برای ادمین"""
    await asyncio.sleep(delay)
    ev = HELLO_EVENTS.pop((eid, chat_id), None)
    if not ev:
        return
    try:
        votes = ev["votes"]
        w = sum(1 for v in votes.values() if v == "whip")
        d = sum(1 for v in votes.values() if v == "destroy")
        f = sum(1 for v in votes.values() if v == "free")
        freed_all = f > (w + d) and len(votes) > 0
        destroyed_times = 0
        gold_loss = 0
        db = await get_db()
        if not freed_all:
            for _ in range(d):
                if random.random() < HELL_DESTROY_CHANCE:
                    destroyed_times += 1
            gold_loss = w * HELL_WHIP_GOLD + destroyed_times * HELL_DESTROY_GOLD
            # V144: یک UPDATE تجمیعی + یک commit — قبلاً برای «هر» جهنمی یک
            # get_user + یک update_user + یک commit بود (N+1 = کُشندهٔ CPU)
            await _bulk_gold_penalty(db, ev["inmates"], gold_loss)
        if freed_all:
            await _bulk_release(db, ev["inmates"])  # V144: دسته‌ای
        await db.close()
        # V138 (درخواست فرعون اعظم): اسم گروه در گزارش ادمین — نه فقط آیدی عددی
        g_title = ""
        try:
            g = await ctx.bot.get_chat(chat_id)
            g_title = g.title or ""
        except Exception:
            pass

        parts = [f"⚖️ <b>نتیجهٔ محکمهٔ جهنم فرعون:</b>\n"]
        if not votes:
            parts.append("😴 هیچ‌کس رأی نداد! جهنمیان از چنین بی‌تفاوتی جان سالم بردند...")
        else:
            parts.append(f"🔥 شلاق‌ها: <b>{to_persian_num(w)}</b> (هر جهنمی {to_persian_num(w * HELL_WHIP_GOLD)} طلا از دست داد)")
            parts.append(f"💀 نابودی‌ها: <b>{to_persian_num(d)}</b> فشار → {to_persian_num(destroyed_times)} بار موفق"
                         + (f" (هر جهنمی {to_persian_num(destroyed_times * HELL_DESTROY_GOLD)} طلا از دست داد!)" if destroyed_times else " (شانس یاری نکرد!)"))
            parts.append(f"🕊️ رأی آزادی: <b>{to_persian_num(f)}</b>")
            if freed_all:
                parts.append("\n🕊️ <b>رأی آزادی برنده شد — همهٔ جهنمیان آزاد شدند!</b> 🎉")
            else:
                parts.append(f"\n🔥 جهنمیان مجموعاً <b>{to_persian_num(gold_loss)}</b> طلا از دست دادند!")
        try:
            await ctx.bot.edit_message_text(
                chat_id=chat_id, message_id=ev["message_id"],
                text="\n".join(parts), parse_mode="HTML")
        except Exception:
            pass

        # گزارش ادمین — V144 (درخواست فرعون اعظم): فقط «یک» پیام، بدون هیچ
        # دکمهٔ شیشه‌ای، فقط اطلاعات گروه. جزئیات رأیِ تک‌تک کاربران (تا ۸۰ خط)
        # و لیست ۶۰ دکمهٔ آزادسازی حذف شد — آزادسازی با /unhell آیدی انجام می‌شود.
        admin_lines = [
            "🔥 <b>گزارش محکمهٔ جهنم</b> 🔥",
            f"📍 گروه: {esc(g_title) + ' — ' if g_title else ''}<code>{chat_id}</code>",
            f"🗳️ شرکت‌کنندگان: {to_persian_num(len(votes))} نفر",
            f"🔥 شلاق: {to_persian_num(w)} | 💀 نابودی: {to_persian_num(d)} (موفق: {to_persian_num(destroyed_times)}) | 🕊️ آزادی: {to_persian_num(f)}",
            f"⛓️ ساکنان جهنم: {to_persian_num(len(ev['inmates']))} نفر",
            f"⚖️ نتیجه: {'آزادی همهٔ جهنمیان' if freed_all else f'جریمهٔ {to_persian_num(gold_loss)} طلا برای هر جهنمی'}",
            "🕊️ آزادسازی: /unhell آیدی",
        ]
        try:
            await ctx.bot.send_message(ADMIN_ID, "\n".join(admin_lines), parse_mode="HTML")
        except Exception as e:
            logger.error(f"hell admin report error: {e}")
    except Exception as e:
        logger.error(f"_finish_hell_event error: {e}", exc_info=True)


async def hell_free_one(update, ctx, user_id):
    """دکمهٔ آزادسازی تکی — فقط ادمین کل"""
    q = update.callback_query
    if q.from_user.id != ADMIN_ID:
        await safe_answer(q, "⛔ فقط فرعون اعظم!", True)
        return
    db = await get_db()
    await hell_release(db, user_id)
    await db.close()
    await safe_answer(q, f"🕊️ کاربر {user_id} آزاد شد!", True)
    try:
        await q.edit_message_reply_markup(reply_markup=None)
    except Exception:
        pass
    try:
        # V131: احترام به تنظیم «اعلان جهنم فرعون»
        from utils.helpers import user_setting_on
        if await user_setting_on(user_id, "notif_hell"):
            await ctx.bot.send_message(user_id, "🕊️ <b>فرعون اعظم تو را از جهنم آزاد کرد!</b>", parse_mode="HTML")
    except Exception:
        pass


# ---------------- چک خودکار بی‌فعال‌ها (روزانه) ----------------

async def hell_auto_check(ctx):
    """کاربرانِ ۷ روز بی‌فعال به جهنم می‌روند
    V144: یک کوئری JOIN (حذف N+1 قبلی: برای هر نفر یک SELECT جدا) + سقف
    HELL_AUTO_BATCH + یک INSERT دسته‌ای + فقط یک commit — ضد انفجار CPU"""
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=HELL_INACTIVE_DAYS)).isoformat()
        until = (datetime.now(timezone.utc) + timedelta(hours=HELL_SENTENCE_HOURS)).isoformat()
        db = await get_db()
        async with db.execute(
                "SELECT u.user_id, u.first_name FROM users u "
                "LEFT JOIN pharaoh_hell h ON h.user_id = u.user_id AND h.released_at IS NULL "
                "WHERE COALESCE(u.last_active, u.registered_at, '') < ? "
                "AND u.user_id != ? AND h.user_id IS NULL LIMIT ?",
                (cutoff, ADMIN_ID, HELL_AUTO_BATCH)) as cur:
            rows = await cur.fetchall()
        added = []
        rows_to_add = []
        now = now_iso()
        for r in rows:
            uid = r[0]
            rows_to_add.append((uid, f"{to_persian_num(HELL_INACTIVE_DAYS)} روز بی‌فعالیتی", "auto",
                                0, now, until))
            added.append((r[1] or str(uid))[:25])
        if rows_to_add:
            # V144: یک INSERT دسته‌ای + یک commit (قبلاً برای هر نفر hell_add با کامیت جدا)
            await db.executemany(
                "INSERT INTO pharaoh_hell (user_id, reason, jailed_by, duration_days, jailed_at, until) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET reason=excluded.reason, jailed_by=excluded.jailed_by, "
                "duration_days=excluded.duration_days, jailed_at=excluded.jailed_at, until=excluded.until, "
                "released_at=NULL", rows_to_add)
            await db.commit()
        await db.close()
        if added:
            logger.info(f"hell_auto_check: {len(added)} users sent to hell")
            try:
                # V144: یک پیام کوتاه، بدون دکمه — فقط شمارش + حداکثر ۱۵ اسم
                extra = len(added) - 15
                names = "، ".join(esc(n) for n in added[:15])
                text = (f"🔥 <b>{to_persian_num(len(added))}</b> نفر به‌خاطر "
                        f"{to_persian_num(HELL_INACTIVE_DAYS)} روز بی‌فعالیتی به جهنم فرعون رفتند:\n"
                        f"{names}")
                if extra > 0:
                    text += f"\n➕ و {to_persian_num(extra)} نفر دیگر..."
                await ctx.bot.send_message(ADMIN_ID, text[:4000], parse_mode="HTML")
            except Exception:
                pass
    except Exception as e:
        logger.error(f"hell_auto_check error: {e}", exc_info=True)


# ---------------- گزارش جهنمی (ریپلای) ----------------

async def hell_report(update, ctx):
    """«گزارش جهنمی» با ریپلای روی پیام کاربر → گزارش کامل برای ادمین"""
    try:
        msg = update.message
        user = update.effective_user
        if not msg or not msg.reply_to_message or not msg.reply_to_message.from_user:
            await msg.reply_text(
                "⚠️ روی <b>پیام کاربری</b> که می‌خواهی گزارش کنی ریپلای کن و بنویس «گزارش جهنمی»",
                parse_mode="HTML")
            return
        # ضد اسپم: حداکثر یک گزارش در دقیقه از هر نفر
        now = _time.time()
        last = _report_cooldown.get(user.id, 0)
        if now - last < 60:
            await msg.reply_text("⏳ کمی صبر کن و دوباره گزارش بده!")
            return
        _report_cooldown[user.id] = now
        target = msg.reply_to_message.from_user
        quoted = (msg.reply_to_message.text or msg.reply_to_message.caption or "")[:300]
        db = await get_db()
        tu = await get_user(db, target.id)
        await db.close()
        report = (
            "🚨 <b>گزارش جهنمی جدید!</b> 🚨\n\n"
            f"👤 <b>گزارش‌دهنده:</b> {esc(user.first_name or '?')} (<code>{user.id}</code>)\n"
            f"😈 <b>گزارش‌شده:</b> {esc(target.first_name or '?')} (<code>{target.id}</code>)"
            + (f" @{target.username}" if target.username else "") + "\n"
            f"🏛️ <b>گروه:</b> {esc(update.effective_chat.title or '?')}\n"
            f"⏰ زمان: {now_iso()[:16].replace('T', ' ')}\n"
            + (f"\n👤 سابقه: طلا {to_persian_num(tu['gold'] or 0)} | سطح {to_persian_num(tu.get('player_level') or 0) if tu else 0}\n" if tu else "")
            + (f"\n💬 <b>پیام گزارش‌شده:</b>\n«{esc(quoted)}»" if quoted else "")
        )
        # V144 (درخواست فرعون اعظم): گزارش بدون دکمهٔ شیشه‌ای — فقط یک پیامِ متنی
        await ctx.bot.send_message(ADMIN_ID, report, parse_mode="HTML")
        await msg.reply_text("🚨 گزارش جهنمی‌ات به فرعون اعظم رسید!")
    except Exception as e:
        logger.error(f"hell_report error: {e}", exc_info=True)


async def hell_admin_quick(update, ctx, user_id):
    """دکمهٔ سریعِ داخل گزارش: انداختن گزارش‌شده به جهنم — فقط ادمین"""
    q = update.callback_query
    if q.from_user.id != ADMIN_ID:
        await safe_answer(q, "⛔ فقط فرعون اعظم!", True)
        return
    db = await get_db()
    u = await get_user(db, user_id)
    if not u:
        await db.close()
        await safe_answer(q, "کاربر یافت نشد!", True)
        return
    await hell_add(db, user_id, "گزارش جهنمی تأییدشده", "admin",
                   hours=HELL_SENTENCE_HOURS)  # V138: مهلت ۱ ساعته
    await db.close()
    await safe_answer(q, f"🔥 کاربر {user_id} به جهنم رفت!", True)
    try:
        # V131: احترام به تنظیم «اعلان جهنم فرعون»
        from utils.helpers import user_setting_on
        if await user_setting_on(user_id, "notif_hell"):
            await ctx.bot.send_message(
                user_id, "🔥 <b>به جهنم فرعون انداخته شدی!</b> 🔥\n\nسرنوشتت حالا دست دیگران است!",
                parse_mode="HTML")
    except Exception:
        pass
