"""
شعر نویسی فرعونی — V214 (فرمان مالک)
مسیر: دیگر ← رسانه ← شعر نویسی
• هر فرعون روزانه ۲ شعر، سقفِ هر شعر ۴۰۰ کاراکتر
• فیلترِ فحشِ سخت‌گیرانه با پیامِ واضح و کلمهٔ ستاره‌دار
• مارک‌داونِ HTML پشتیبانی می‌شود (راهنمای کپی‌شدنی در نقل‌قولِ جمع‌شونده)
• شعرها: ۲۵ شعرِ آخر در ۲۵ صفحه + نمره‌دهیِ ۱ تا ۵ با ایموجیِ عددی
• برترینِ شاعران + جوایزِ ماهانه (طلا/گندم/سنگ/چوب/سرباز/گوشت/خون)
جدولِ poems با مینی‌اپ مشترک است (همان DB).
"""
import json, re, logging
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import get_db, ensure_user
from utils.keyboards import IKB, KB, safe_edit_or_reply, back_button, COLOR_GREEN, COLOR_BLUE, COLOR_RED, COLOR_YELLOW
from utils.helpers import touch_user, to_persian_num, esc
from handlers.common import respond
from config import ADMIN_ID

logger = logging.getLogger(__name__)

TEHRAN = timezone(timedelta(hours=3, minutes=30))
POEM_MAX_LEN = 400
POEM_DAILY_LIMIT = 2
LIST_PAGES = 25          # ۲۵ شعرِ آخر، هر صفحه یک شعر
MINI_LIST_N = 50         # مینی‌اپ ۵۰ شعرِ آخر

POEM_WAIT = set()        # uidهایی که منتظرِ متنِ شعرند
PENDING_POEMS = {}       # uid → {"text":..., "chat": chat_id, "mid": msg_id}
POEM_PAGE = {}           # uid → صفحهٔ فعلیِ تالارِ شعر


# ═══════════ جدول‌ها ═══════════
async def ensure_poem_tables(db):
    await db.execute("""CREATE TABLE IF NOT EXISTS poems (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uid INTEGER NOT NULL, name TEXT DEFAULT '', text TEXT NOT NULL,
        html TEXT DEFAULT '', created_at TEXT NOT NULL, month TEXT NOT NULL)""")
    await db.execute("""CREATE TABLE IF NOT EXISTS poem_ratings (
        poem_id INTEGER NOT NULL, voter INTEGER NOT NULL, score INTEGER NOT NULL,
        voted_at TEXT, PRIMARY KEY (poem_id, voter))""")
    await db.execute("""CREATE TABLE IF NOT EXISTS poem_winners (
        month TEXT NOT NULL, rank INTEGER NOT NULL, uid INTEGER NOT NULL,
        poem_id INTEGER, score INTEGER DEFAULT 0, paid INTEGER DEFAULT 0,
        PRIMARY KEY (month, rank))""")
    await db.commit()


# ═══════════ فیلترِ فحش — سخت‌گیرانه ═══════════
_BAD = [
    # ریشه‌هایِ رایجِ دشنام فارسی (نرمال‌سازی روی متن اعمال می‌شود؛ هدف: مانعِ انتشار)
    "جنده", "کسکش", "کسخر", "کصکش", "کون", "کوس", "کیر", "جق", "جلق", "هیز", "تزری",
    "لبو", "پوده", "گایید", "گاید", "خایید", "خارکوسه", "کسده", "سیکتیر",
    "مزدور", "عوضی", "کثافت", "لاشت", "منحرف",
    "بیشعور", "مغزهای", "مغزه",
    "حرومزاده", "حرامزاده", "حرامزه", "دجال", "شیطان_پرست",
    "نژادپرست", "ابله",
    "fuck", "shit", "bitch", "asshole", "dick", "cunt", "whore", "slut", "nigg",
    "bastard", "motherf", "wanker", "bollocks", "pussy", "dildo", "rape",
]
# واژه‌هایِ بالا که ممکن است در شعرِ سالم بیایند — اجازهٔ شاعرانه:
_WHITELIST = {"خار", "انگل", "گه", "خنگ", "شقی", "ترکیدم", "کورد", "دوزد"}
_BAD = [w for w in _BAD if w not in _WHITELIST]


def _norm(t: str) -> str:
    t = (t or "").lower()
    for a, b in (("ي", "ی"), ("ك", "ک"), ("ة", "ه"), ("أ", "ا"), ("إ", "ا"), ("آ", "ا"),
                 ("ؤ", "و"), ("ئ", "ی"), ("ٔ", ""), ("٠", "0"), ("۴", "4")):
        t = t.replace(a, b)
    t = re.sub(r"[\u200b\u200c\u200e\u200f\u00ad\s\d\W_]+", "", t)
    return t


def profanity_check(text: str):
    """برمی‌گرداند: (پاک؟، کلمهٔ ستاره‌دارِ نخستینِ گناه)"""
    n = _norm(text)
    for w in _BAD:
        wn = _norm(w)
        if wn and wn in n:
            shown = (w[:1] + "*" * max(2, len(w) - 1)) if w else "***"
            return False, shown
    return True, ""


# ═══════════ HTML پشتیبانی‌شده ═══════════
_ALLOWED_TAGS = ("b", "i", "u", "s", "code", "pre", "blockquote", "tg-spoiler")  # V215: a حذف — لینک ممنوع
_LINK_RE = None


def has_link(text: str) -> bool:
    """V215 (فرمانِ مالک): لینک/آیدیِ خارجی در شعر ممنوع"""
    global _LINK_RE
    import re as _re
    if _LINK_RE is None:
        _LINK_RE = _re.compile(r"https?://|www\.|t\.me/|@[A-Za-z0-9_]{5,}|\.com|\.ir|\.org|\.net", _re.I)
    return bool(_LINK_RE.search(text or ""))


def sanitize_poem_html(raw: str):
    """متنِ خام کاربر → HTML امن: escape کامل، بعد فقط تگ‌هایِ سفیدفهرست باز می‌شوند.
    برمی‌گرداند (html_amn, ok_balanced)"""
    t = (raw or "").replace("\r\n", "\n").strip()
    t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    for tag in _ALLOWED_TAGS:
        t = t.replace(f"&lt;{tag}&gt;", f"<{tag}>").replace(f"&lt;/{tag}&gt;", f"</{tag}>")
    # V215: لینک در شعر ممنوع — هیچ تگِ a باز نمی‌شود
    def _link(m):
        url = m.group(1).replace("&amp;", "&")
        if re.match(r"^https?://[^\s\"'<>&]+$", url, re.I):
            return f'<a href="{url}">'
        return "&lt;a href&gt;"
    t = re.sub(r'&lt;a\s+href=&quot;([^&]+)&quot;&gt;', _link, t)
    t = re.sub(r'&lt;a\s+href=(https?://[^\s&<>]+)&gt;', _link, t)
    # توازنِ تگ‌ها
    stack = []
    for m in re.finditer(r"<(/?)([a-z-]+)[^>]*>", t):
        close, name = m.group(1) == "/", m.group(2)
        if name not in _ALLOWED_TAGS and name != "a":
            continue
        if not close:
            stack.append(name)
        else:
            if stack and stack[-1] == name:
                stack.pop()
            else:
                return esc((raw or "")), False   # نامتوازن → متنِ سادهٔ امن
    if stack:
        return esc((raw or "")), False
    return t, True


def _stars(avg: float) -> str:
    full = int(round(avg))
    return "⭐" * max(1, min(5, full)) + f" {to_persian_num(round(avg, 1))} از ۵"


def _tg_html(h: str) -> str:
    """مینی‌اپ spanِ رنگی می‌سازد؛ تلگرام span را نمی‌فهمد — پیش از ارسال برهنه می‌شود (V214)"""
    return re.sub(r"</?span[^>]*>", "", h or "")


# ═══════════ متن‌ها ═══════════
def _guide_html() -> str:
    return (
        "✍️ <b>قلمِ فرعونی — HTMLهایِ پشتیبانی‌شده</b>\n"
        "<blockquote expandable>شعرت را با این قلم‌ها آراسته کن؛ هر نمونه داخلِ <code>…</code> است —"
        " روی آن بزن تا کپی شود، بعد در متنِ شعرت بچسبان:\n\n"
        "• ضخیم: <code>&lt;b&gt;نیل&lt;/b&gt;</code> ← <b>نیل</b>\n"
        "• ایتالیک: <code>&lt;i&gt;نیل&lt;/i&gt;</code> ← <i>نیل</i>\n"
        "• زیرخط: <code>&lt;u&gt;نیل&lt;/u&gt;</code> ← <u>نیل</u>\n"
        "• خط‌خورده: <code>&lt;s&gt;نیل&lt;/s&gt;</code> ← <s>نیل</s>\n"
        "• کدِ یک‌خطی (کپی‌شدنی): <code>نیلِ طلایی</code>\n"
        "• بلوکِ کد چندخطی:\n<code>مصر، مادرِ تاریخ\nایستاده بر ابر</code>\n"
        "• ⛔ لینک و آیدیِ خارجی در شعر ممنوع است 🗿\n"
        "• نقل‌قول: <code>&lt;blockquote&gt;مصر&lt;/blockquote&gt;</code>\n"
        "• مخفی (اسپویلر): <code>&lt;tg-spoiler&gt;رازِ هرم&lt;/tg-spoiler&gt;</code> ← <tg-spoiler>رازِ هرم</tg-spoiler>\n\n"
        "⚠️ تگ‌هایِ دیگر و کدِ خطرناک خودکار خنثی می‌شوند.</blockquote>"
    )


POEM_ABOUT_TXT = (
    "📖 <b>دربارهٔ شعر نویسیِ فرعونی — V214</b>\n\n"
    "🏛 در امپراتوری، شعر سلاحِ دل‌هاست. این تالار، مجلسِ شاعرانِ نیل است:\n\n"
    f"• روزانه <b>{to_persian_num(POEM_DAILY_LIMIT)} شعر</b> می‌توانی بسرایی؛ هر شعر تا <b>{to_persian_num(POEM_MAX_LEN)} کاراکتر</b>.\n"
    "• قلمِ HTML (ضخیم، ایتالیک، اسپویلر، لینک و…) پشتیبانی می‌شود — راهنما هنگامِ نوشتن.\n"
    "• <b>فحش در شعرِ فرعونی جای ندارد:</b> شعرِ آلوده منتشر نمی‌شود و کلمهٔ آلوده با ستاره نشان داده می‌شود 🗿\n"
    "• شعرهایِ تازه در «شعرها» می‌آیند (۲۵ شعرِ آخر، هر صفحه یک شعر) و همه می‌توانند با ۱️⃣ تا ۵️⃣ نمره بدهند.\n"
    "• خودت نمی‌توانی به شعرِ خودت نمره بدهی.\n"
    "• <b>برترینِ شاعران:</b> هر ماه ۳ شاعرِ اول با جمعِ ستاره‌ها و تعدادِ شعر جایزه می‌گیرند:\n"
    "🥇 ۱۰۰K طلا + ۱۰۰K گندم + ۳۰K سنگ + ۳۰K چوب + ۱K سرباز + ۵K گوشت + ۱K خون\n"
    "🥈 ۷۵K طلا + ۷۵K گندم + ۲۰K سنگ + ۲۰K چوب + ۷۰۰ سرباز + ۳K گوشت + ۶۵۰ خون\n"
    "🥉 ۴۰K طلا + ۴۰K گندم + ۵K سنگ + ۵K چوب + ۴۵۰ سرباز + ۱K گوشت + ۲۷۵ خون\n"
    "• در مینی‌اپ (خانه ← مشاعرهٔ نیل) با <b>رنگِ دلخواهِ هر کلمه</b> شعرت را نقاشی کن — ۵۰ شعرِ آخر آنجاست!\n"
    "• لینک و آیدیِ خارجی ممنوع؛ ادمینِ کل می‌تواند هر شعری را حذف کند 🗿\n\n"
    "«هر که از نیل شعر بگیرد، بر تختِ ستاره‌ها می‌نشیند» 🌙"
)


def _menu_kb():
    return KB([
        [IKB("✍️ شعر نویسی", "poem_write", COLOR_GREEN), IKB("📜 شعرها", "poem_list", COLOR_BLUE)],
        [IKB("🏆 برترینِ شاعرانِ فراعنه", "poem_top", COLOR_YELLOW), IKB("📖 دربارهٔ شعر نویسی", "poem_about", COLOR_BLUE)],
        [IKB("🔙", "more_media", COLOR_RED)],
    ])


# ═══════════ پنل ═══════════
async def poem_menu_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    u = q.from_user
    db = await get_db()
    try:
        await ensure_user(db, u.id, u.username, u.first_name)
        await touch_user(db, u.id)
        await ensure_poem_tables(db)
        async with db.execute("SELECT COUNT(*) FROM poems WHERE uid=? AND date(created_at)=date('now','localtime')",
                              (u.id,)) as cur:
            _n = (await cur.fetchone())[0]
        await db.commit()
    finally:
        await db.close()
    txt = ("✍️ <b>تالارِ شعرِ نیل</b> ✍️\n\n"
           f"«هر مصرعِ تو، آجری در هرمِ جاودانگی است»\n\n"
           f"🌤 امروز <b>{to_persian_num(_n)}</b> از {to_persian_num(POEM_DAILY_LIMIT)} شعرِ مجاز را سروده‌ای.\n"
           "کدام پرده؟ 🗿")
    await safe_edit_or_reply(q, txt, _menu_kb())


async def poem_write_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    u = q.from_user
    db = await get_db()
    try:
        await ensure_poem_tables(db)
        async with db.execute("SELECT COUNT(*) FROM poems WHERE uid=? AND date(created_at)=date('now','localtime')",
                              (u.id,)) as cur:
            n = (await cur.fetchone())[0]
        await db.commit()
    finally:
        await db.close()
    if n >= POEM_DAILY_LIMIT and q.from_user.id != ADMIN_ID:
        await safe_edit_or_reply(q, "🕳 سهمیهٔ امروزت پر شد — فردا با قلمِ تازه بازگرد، شاعر! 🌙", _menu_kb())
        return
    POEM_WAIT.add(u.id)
    PENDING_POEMS.pop(u.id, None)
    txt = ("✍️ <b>شعرت را بسرا…</b>\n\n"
           f"• سقف: <b>{to_persian_num(POEM_MAX_LEN)} کاراکتر</b> — همین پیامِ بعدیِ تو شعر است.\n"
           f"• امروز {to_persian_num(POEM_DAILY_LIMIT - n)} شعرِ دیگر در سهمیه‌ات مانده.\n"
           "• <b>فحش در شعرِ فرعونی ممنوع:</b> شعرِ آلوده رد می‌شود و کلمه‌اش ستاره‌دار اعلام می‌گردد 🗿\n"
           "• بعد از فرستادن، «تأیید و انتشار» یا «انصراف» می‌بینی.\n"
           + _guide_html())
    await safe_edit_or_reply(q, txt, KB([[IKB("✖️ انصراف", "poem_cancel", COLOR_RED)], [IKB("🔙", "poem_menu", COLOR_BLUE)]]))


async def poem_cancel_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    POEM_WAIT.discard(update.callback_query.from_user.id)
    PENDING_POEMS.pop(update.callback_query.from_user.id, None)
    await poem_menu_cb(update, ctx)


async def handle_poem_input(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """متنِ شعرِ در انتظار — از روترِ پیامِ bot.py صدا زده می‌شود"""
    u = update.effective_user
    raw = (update.message.text or "").strip()
    if not raw or raw.startswith("/"):
        return False
    if len(raw) > POEM_MAX_LEN:
        await update.message.reply_text(
            f"📏 شعرت {to_persian_num(len(raw))} کاراکتر است — سقفِ {to_persian_num(POEM_MAX_LEN)}! کوتاهش کن، شاعر 🗿",
            parse_mode="HTML", reply_markup=KB([[IKB("✖️ انصراف", "poem_cancel", COLOR_RED)]]))
        return True
    if has_link(raw):
        await update.message.reply_text(
            "🔗 <b>لینک در شعر نویسی ممنوع است!</b> 🗿\n"
            "آدرسِ سایت/تلگرام و آیدیِ خارجی بردار و فقط شعر بسرا.",
            parse_mode="HTML", reply_markup=KB([[IKB("✖️ انصراف", "poem_cancel", COLOR_RED)]]))
        return True
    clean, bad = profanity_check(raw)
    if not clean:
        POEM_WAIT.discard(u.id)
        await update.message.reply_text(
            "🗿 <b>شعرِ فرعونی پاک است یا نیست!</b>\n\n"
            f"❌ شعرت رد شد — واژهٔ نامناسب: <code>{esc(bad)}</code>\n"
            "دشنام در تالارِ نیل جایی ندارد؛ آن واژه را بردار و دوباره بسرا. 🌙",
            parse_mode="HTML", reply_markup=_menu_kb())
        return True
    html, balanced = sanitize_poem_html(raw)
    PENDING_POEMS[u.id] = {"text": raw, "html": html if balanced else esc(raw), "chat": update.effective_chat.id}
    preview = f"🖋 <b>پیش‌نمایشِ شعر:</b>\n\n{html if balanced else esc(raw)}\n\n«انتشار؟»"
    await update.message.reply_text(preview, parse_mode="HTML", disable_web_page_preview=True,
                                    reply_markup=KB([[IKB("📜 تأیید و انتشار", "poem_yes"),
                                                      IKB("✖️ انصراف", "poem_no")]]))
    return True


async def poem_decide_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, ok: bool):
    q = update.callback_query
    u = q.from_user
    p = PENDING_POEMS.pop(u.id, None)
    POEM_WAIT.discard(u.id)
    if not p:
        await safe_edit_or_reply(q, "⏳ این پیش‌نمایش کهنه است — دوباره بسرا.", _menu_kb())
        return
    if not ok:
        await safe_edit_or_reply(q, "🚮 شعر به خواهشِ تو به نیل سپرده شد — هرگز گم نمی‌شود، فقط منتظرِ نسخهٔ بهتر است.", _menu_kb())
        return
    db = await get_db()
    try:
        await ensure_poem_tables(db)
        async with db.execute("SELECT COUNT(*) FROM poems WHERE uid=? AND date(created_at)=date('now','localtime')",
                              (u.id,)) as cur:
            n = (await cur.fetchone())[0]
        if n >= POEM_DAILY_LIMIT and u.id != ADMIN_ID:
            await db.commit()
            await safe_edit_or_reply(q, "🕳 سهمیهٔ امروزت بین پیش‌نمایش و تأیید پر شد!", _menu_kb())
            return
        now = datetime.now(TEHRAN)
        clean, bad = profanity_check(p["text"])
        if not clean:
            await db.commit()
            await safe_edit_or_reply(q, f"🗿 در لحظهٔ آخر فحش دیدیم: <code>{esc(bad)}</code> — رد شد!", _menu_kb())
            return
        await db.execute("INSERT INTO poems (uid, name, text, html, created_at, month) VALUES (?,?,?,?,?,?)",
                         (u.id, u.first_name or "شاعرانِ گمنام", p["text"], p["html"],
                          now.isoformat(), now.strftime("%Y-%m")))
        await db.commit()
    except Exception as e:
        logger.error(f"poem insert: {e}")
        try:
            await db.commit()
        except Exception:
            pass
        await db.close()
        await safe_edit_or_reply(q, "💥 بهنگامِ ثبتِ شعر خطا خورد — یک‌بارِ دیگر بسرا.", _menu_kb())
        return
    await db.close()
    await safe_edit_or_reply(q, "📜 <b>شعرت در تالارِ نیل درخشید!</b> ✨\nهمه می‌توانند در «شعرها» نمره‌اش بدهند — برترین‌ها ماهانه جایزهٔ سلطنتی می‌گیرند 🏆",
                             _menu_kb())


# ═══════════ تالارِ شعرها — ۲۵ صفحه ═══════════
async def _poem_page_text(uid: int, page: int):
    db = await get_db()
    try:
        await ensure_poem_tables(db)
        async with db.execute("SELECT id, uid, name, html, text, created_at FROM poems ORDER BY id DESC LIMIT ?",
                              (LIST_PAGES,)) as cur:
            rows = await cur.fetchall()
        total = len(rows)
        if not rows:
            await db.commit()
            return "🌙 هنوز شعری در تالار نیست — نخستینِ باش!", None, 0
        page = max(0, min(page, total - 1))
        pid, puid, pname, phtml, ptext, created = rows[page]
        async with db.execute("SELECT COALESCE(AVG(score),0), COUNT(*) FROM poem_ratings WHERE poem_id=?",
                              (pid,)) as cur:
            avg, votes = await cur.fetchone()
        _mc = await db.execute("SELECT score FROM poem_ratings WHERE poem_id=? AND voter=?", (pid, uid))
        mine = await _mc.fetchone()
        await db.commit()
        body = _tg_html(phtml) if phtml else esc(ptext)
        when = ""
        try:
            when = datetime.fromisoformat(created).strftime("%Y-%m-%d")
        except Exception:
            pass
        txt = (f"📜 <b>شعرِ {to_persian_num(page + 1)} از {to_persian_num(total)}</b>\n\n"
               f"{body}\n\n"
               f"🖋 شاعر: <b>{esc((pname or 'گمنام')[:32])}</b>"
               f"{' (تو!)' if int(puid) == int(uid) else ''} — {when}\n"
               f"{_stars(avg)} ({to_persian_num(votes)} رأی)"
               + (f"\nنمرهٔ تو: {to_persian_num(mine[0])} ⭐" if mine else "\nهنوز نمره نداده‌ای — قضاوت کن!"))
        return txt, int(pid), total
    finally:
        await db.close()


def _poem_kb(page: int, total: int, pid, uid=None):
    rate = [IKB(n, f"poem_rate_{pid}_{i}", COLOR_YELLOW) for i, n in
            ((1, "1️⃣"), (2, "2️⃣"), (3, "3️⃣"), (4, "4️⃣"), (5, "5️⃣"))] if pid else []
    rows = []
    if rate:
        rows.append(rate)
    nav = []
    if page > 0:
        nav.append(IKB("⬅️ قبلی", f"poem_pg_{page - 1}", COLOR_BLUE))
    if page < total - 1:
        nav.append(IKB("بعدی ➡️", f"poem_pg_{page + 1}", COLOR_BLUE))
    if nav:
        rows.append(nav)
    if pid and uid == ADMIN_ID:  # V215: ادمینِ کل — حذفِ هر شعر
        rows.append([IKB("🗑 حذفِ این شعر (فرمانِ اعظم)", f"poem_del_{pid}", COLOR_RED)])
    rows.append([IKB("🔙", "poem_menu", COLOR_RED)])
    return KB(rows)


async def poem_list_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    page = POEM_PAGE.get(uid, 0)
    txt, pid, total = await _poem_page_text(uid, page)
    await safe_edit_or_reply(q, txt, _poem_kb(page, total, pid, uid))


async def poem_page_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, page: int):
    uid = update.callback_query.from_user.id
    POEM_PAGE[uid] = page
    txt, pid, total = await _poem_page_text(uid, page)
    await update.callback_query.answer()
    try:
        await update.callback_query.edit_message_text(txt, parse_mode="HTML",
                                                      disable_web_page_preview=True,
                                                      reply_markup=_poem_kb(page, total, pid, uid))
    except Exception:
        await safe_edit_or_reply(update.callback_query, txt, _poem_kb(page, total, pid, uid))


async def poem_rate_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, pid: int, score: int):
    q = update.callback_query
    uid = q.from_user.id
    score = max(1, min(5, score))
    db = await get_db()
    try:
        await ensure_poem_tables(db)
        _cur = await db.execute("SELECT uid FROM poems WHERE id=?", (pid,))
        row = await _cur.fetchone()  # V217fix: ExecProxy فاقدِ fetchone است (ریشهٔ «امتیازِ اشعار خرابه»)
        if not row:
            await db.commit()
            await q.answer("شعر پیدا نشد!", show_alert=True)
            await db.close()
            return
        if int(row[0]) == int(uid) and uid != ADMIN_ID:  # V215: ادمینِ کل آزاد است
            await db.commit()
            await db.close()
            await q.answer("🗿 روی شعرِ خودت نمره نمی‌گذارند!", show_alert=True)
            return
        await db.execute("""INSERT INTO poem_ratings (poem_id, voter, score, voted_at)
                            VALUES (?,?,?,?)
                            ON CONFLICT(poem_id, voter) DO UPDATE SET score=excluded.score,
                            voted_at=excluded.voted_at""",
                         (pid, uid, score, datetime.now(TEHRAN).isoformat()))
        await db.commit()
    finally:
        try:
            await db.close()
        except Exception:
            pass
    await q.answer(f"⭐ نمرهٔ {score} ثبت شد — سلیقهٔ فرعونی!")
    page = POEM_PAGE.get(uid, 0)
    txt, pid2, total = await _poem_page_text(uid, page)
    try:
        await q.edit_message_text(txt, parse_mode="HTML", disable_web_page_preview=True,
                                  reply_markup=_poem_kb(page, total, pid2, uid))
    except Exception:
        pass


# ═══════════ برترینِ شاعران ═══════════
async def poem_top_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    db = await get_db()
    try:
        await ensure_poem_tables(db)
        async with db.execute("""SELECT p.uid, COALESCE(p.name,'شاعرانِ گمنام') AS nm,
                COUNT(*) AS np, SUM(COALESCE(r.s,0)) AS stars
                FROM poems p LEFT JOIN (SELECT poem_id, SUM(score) s FROM poem_ratings GROUP BY poem_id) r
                ON r.poem_id = p.id
                GROUP BY p.uid ORDER BY stars DESC, np DESC LIMIT 10""") as cur:
            rows = await cur.fetchall()
        await db.commit()
    finally:
        await db.close()
    medals = ["🥇", "🥈", "🥉"] + ["𓂀"] * 7
    if not rows:
        txt = "🏆 <b>برترینِ شاعرانِ فراعنه</b>\n\nتختهٔ افتخار هنوز خالی است — قلم بردار و نخستینِ باش!"
    else:
        lines = ["🏆 <b>برترینِ شاعرانِ فراعنه</b>\n"]
        for i, (puid, nm, np, stars) in enumerate(rows):
            lines.append(f"{medals[i]} <b>{esc((nm or 'گمنام')[:24])}</b> — {to_persian_num(np)} شعر — {to_persian_num(stars or 0)} ستاره ⭐")
        lines.append("\n🎁 <b>جوایزِ ماهانه (اولِ هر ماه):</b>\n"
                     "🥇 ۱۰۰K طلا+گندم، ۳۰K سنگ+چوب، ۱K سرباز، ۵K گوشت، ۱K خون\n"
                     "🥈 ۷۵K طلا+گندم، ۲۰K سنگ+چوب، ۷۰۰ سرباز، ۳K گوشت، ۶۵۰ خون\n"
                     "🥉 ۴۰K طلا+گندم، ۵K سنگ+چوب، ۴۵۰ سرباز، ۱K گوشت، ۲۷۵ خون")
        txt = "\n".join(lines)
    await safe_edit_or_reply(q, txt, KB([[IKB("🔙", "poem_menu")]]))


async def poem_del_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, pid: int):
    """V215: ادمینِ کل — حذفِ شعر با همهٔ نمره‌ها"""
    q = update.callback_query
    if q.from_user.id != ADMIN_ID:
        await q.answer("🔒 فقط فرعونِ اعظم!", show_alert=True)
        return
    db = await get_db()
    try:
        await ensure_poem_tables(db)
        await db.execute("DELETE FROM poems WHERE id=?", (pid,))
        await db.execute("DELETE FROM poem_ratings WHERE poem_id=?", (pid,))
        await db.commit()
    finally:
        try:
            await db.close()
        except Exception:
            pass
    await q.answer(f"🗑 شعرِ #{pid} با همهٔ نمره‌ها حذف شد")
    POEM_PAGE[q.from_user.id] = 0
    txt, pid2, total = await _poem_page_text(q.from_user.id, 0)
    try:
        await q.edit_message_text(txt, parse_mode="HTML", disable_web_page_preview=True,
                                  reply_markup=_poem_kb(0, total, pid2, q.from_user.id))
    except Exception:
        pass


async def poem_about_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await safe_edit_or_reply(update.callback_query, POEM_ABOUT_TXT, KB([[IKB("🔙", "poem_menu")]]))


# ═══════════ جوایزِ ماهانه ═══════════
POEM_MONTHLY_PRIZES = {
    1: {"gold": 100_000, "wheat": 100_000, "stone": 30_000, "wood": 30_000,
        "soldier": 1_000, "meat": 5_000, "blood": 1_000},
    2: {"gold": 75_000, "wheat": 75_000, "stone": 20_000, "wood": 20_000,
        "soldier": 700, "meat": 3_000, "blood": 650},
    3: {"gold": 40_000, "wheat": 40_000, "stone": 5_000, "wood": 5_000,
        "soldier": 450, "meat": 1_000, "blood": 275},
}


async def poem_monthly_job(context: ContextTypes.DEFAULT_TYPE):
    """اولِ هر ماه ساعتِ ۰۰:۰۵ تهران — پرداختِ جوایزِ ماهِ گذشته"""
    now = datetime.now(TEHRAN)
    if now.day != 1:
        return
    prev = (now.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    db = await get_db()
    try:
        await ensure_poem_tables(db)
        _cur2 = await db.execute("SELECT COUNT(*) FROM poem_winners WHERE month=? AND paid=1", (prev,))
        done = await _cur2.fetchone()  # V217fix: همان الگویِ خراب
        if done and done[0]:
            await db.commit()
            await db.close()
            return
        async with db.execute("""SELECT p.uid, COALESCE(p.name,'گمنام') AS nm, COUNT(*) AS np,
                SUM(COALESCE(r.s,0)) AS stars, MAX(p.id) AS last_pid
                FROM poems p LEFT JOIN (SELECT poem_id, SUM(score) s FROM poem_ratings GROUP BY poem_id) r
                ON r.poem_id = p.id
                WHERE p.month=? GROUP BY p.uid ORDER BY stars DESC, np DESC LIMIT 3""", (prev,)) as cur:
            rows = await cur.fetchall()
        if not rows:
            await db.commit()
            await db.close()
            return
        from handlers.entity_common import grant_mortal_currencies
        medals = ["🥇", "🥈", "🥉"]
        names = []
        for i, (uid, nm, np, stars, last_pid) in enumerate(rows):
            pr = POEM_MONTHLY_PRIZES.get(i + 1)
            if not pr:
                continue
            try:
                await grant_mortal_currencies(db, uid, gold=pr["gold"], wheat=pr["wheat"],
                                              stone=pr["stone"], wood=pr["wood"])
                await db.execute("""INSERT INTO army_units (user_id, unit_type, count) VALUES (?, 'soldier', ?)
                                    ON CONFLICT(user_id, unit_type) DO UPDATE SET count=count+excluded.count""",
                                 (uid, pr["soldier"]))
                await db.execute("""INSERT INTO army_food (user_id, meat) VALUES (?, ?)
                                    ON CONFLICT(user_id) DO UPDATE SET meat=meat+excluded.meat""",
                                 (uid, pr["meat"]))
                await db.execute("""INSERT INTO entity_blood_bank (user_id, units, last_activity) VALUES (?,?,?)
                                    ON CONFLICT(user_id) DO UPDATE SET units=units+excluded.units""",
                                 (uid, pr["blood"], now.isoformat()))
            except Exception as e:
                logger.error(f"poem prize grant uid={uid}: {e}")
            await db.execute("""INSERT INTO poem_winners (month, rank, uid, poem_id, score, paid)
                                VALUES (?,?,?,?,?,1) ON CONFLICT(month, rank) DO UPDATE SET paid=1""",
                             (prev, i + 1, uid, last_pid, stars or 0))
            names.append((i, uid, nm, np, stars))
        await db.commit()
        await db.close()
        for i, uid, nm, np, stars in names:
            try:
                pr = POEM_MONTHLY_PRIZES[i + 1]
                await context.bot.send_message(
                    uid, f"{medals[i]} <b>شاعرِ برترِ ماهِ {prev}!</b>\n\n"
                         f"جایزهٔ سلطنتی‌ات واریز شد:\n"
                         f"💰 {to_persian_num(pr['gold'])} طلا + 🌾 {to_persian_num(pr['wheat'])} گندم\n"
                         f"🪨 {to_persian_num(pr['stone'])} سنگ + 🪵 {to_persian_num(pr['wood'])} چوب\n"
                         f"⚔️ {to_persian_num(pr['soldier'])} سرباز + 🍖 {to_persian_num(pr['meat'])} گوشت + 🩸 {to_persian_num(pr['blood'])} خون\n\n"
                         "قلمت جاودانه است، شاعرِ نیل! ✍️", parse_mode="HTML")
            except Exception:
                pass
        try:
            from config import MAIN_GROUP_ID
            gid = int(MAIN_GROUP_ID)
            lines = [f"🏆 <b>مراسمِ شاعرانِ نیل — ماهِ {prev}</b>\n"]
            for i, uid, nm, np, stars in names:
                lines.append(f"{medals[i]} <b>{esc((nm or 'گمنام')[:24])}</b> — {to_persian_num(np)} شعر، {to_persian_num(stars or 0)} ستاره")
            lines.append("\n«هر ماه، نیل شاعرانِ خودش را می‌ستاید» ✍️")
            await context.bot.send_message(gid, "\n".join(lines), parse_mode="HTML")
        except Exception:
            pass
    except Exception as e:
        logger.error(f"poem_monthly_job: {e}")
        try:
            await db.commit()
            await db.close()
        except Exception:
            pass
