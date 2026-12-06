"""توابع کمکی"""
import asyncio
import os
import logging
import re
import time as _time  # V144: برای ضداسپم touch_user
from html import escape
from datetime import datetime, timedelta, timezone
from db import get_political_rank, get_military_rank, POLITICAL_RANKS, MILITARY_RANKS

logger = logging.getLogger(__name__)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


# ═══════════ V195 — پارسِ مقدار (ورودیِ k/m بدونِ استثنا) ═══════════
_PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_AMOUNT_WORDS = (("میلیارد", 1_000_000_000), ("میلیون", 1_000_000),
                 ("هزار", 1_000), ("b", 1_000_000_000), ("B", 1_000_000_000),
                 ("m", 1_000_000), ("M", 1_000_000), ("م", 1_000_000),
                 ("k", 1_000), ("K", 1_000), ("ک", 1_000))


def parse_amount(s):
    """ورودیِ آزادِ مقدار → int یا None. «250k»=250000، «2.5M»=2,500,000،
    «۱٬۰۰۰٬۰۰۰»=1000000، «5 هزار»=5000. هیچ استثنایی ندارد."""
    if s is None:
        return None
    t = str(s).strip().translate(_PERSIAN_DIGITS)
    t = t.replace("٬", "").replace("،", "").replace(",", "").replace(" ", "").replace("_", "")
    if not t:
        return None
    mult = 1
    changed = True
    while changed:
        changed = False
        for w, m in _AMOUNT_WORDS:
            if t.endswith(w):
                t = t[:-len(w)]
                mult *= m
                changed = True
                break
    if t.count(".") > 1:
        t = t.replace(".", "")  # جداکنندهٔ اروپاییِ هزارگان: 1.000.000
    if "." in t:
        pre, _, post = t.partition(".")
        if not (pre.isdigit() and post.isdigit() and pre):
            return None
        if len(post) == 3 and mult == 1:
            t = pre + post  # «1.500» = ۱۵۰۰
        else:
            try:
                return int(float(t) * mult)  # اعشاری: «2.5M» = 2,500,000
            except Exception:
                return None
    if not t.isdigit():
        return None
    try:
        return int(t) * mult
    except Exception:
        return None


async def user_setting_on(user_id, key):
    """V188 (فرمان مالک): تنظیمات واقعی برگشت — جدول user_settings؛ پیش‌فرض همه «روشن».
    کلیدها: notif_angels / notif_tax / notif_war / stickers"""
    v = await _setting_raw(user_id, key, "on")
    return v != "off"


async def safe_answer(q, text="", show_alert=False):
    """V135: answerCallbackQuery امن — ریشه‌کن‌کردن ارور «Query is too old and
    response timeout expired or query id is invalid».

    وقتی کاربر روی دکمهٔ یک پیام قدیمی می‌زند (یا بات مدتی قفل بوده و بعداً
    آپدیت‌های عقب‌افتاده را می‌خواند)، تلگرام جواب دادن به آن کوئری را رد می‌کند.
    قبلاً این خطا traceback کامل در لاگ می‌گذاشت. الان هر خطای answer بی‌صدا
    بلعیده می‌شود — این خطا هیچ تاثیری روی بازی ندارد.
    (در سروش هم شکل خطا تلگرام‌سازگار است، پس همین‌جا هندل می‌شود.)"""
    try:
        return await q.answer(text, show_alert=show_alert)
    except Exception as e:
        logger.debug(f"safe_answer ignored: {e}")
        return None


def parse_iso(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except:
        return None


def is_online(user, minutes=5):
    last = parse_iso(user.get("last_active")) if user else None
    return bool(last) and (datetime.now(timezone.utc) - last) <= timedelta(minutes=minutes)


def is_jailed(user):
    if not user or not user.get("is_jailed"):
        return False
    until = parse_iso(user.get("jail_until"))
    return bool(until) and datetime.now(timezone.utc) <= until


def is_frozen(user):
    if not user or not user.get("is_frozen"):
        return False
    until = parse_iso(user.get("freeze_until"))
    return bool(until) and datetime.now(timezone.utc) <= until


def is_blocked(user):
    """بررسی مسدودیت کامل کاربر"""
    return bool(user and user.get("is_blocked"))


# V144: ضداسپم touch — هر کاربر حداکثر هر ۶۰ ثانیه یک UPDATE+COMMIT
# (قبلاً برای «هر» پیام یک UPDATE+COMMIT بود = فشار CPU/IO در گروه‌های شلوغ؛
#  دقت ۶۰ ثانیه برای last_active که با دقت روز/ساعت مصرف می‌شود کاملاً کافی است)
_touch_last = {}


async def touch_user(db, user_id):
    now = _time.monotonic()
    if now - _touch_last.get(user_id, 0) < 60:
        return
    _touch_last[user_id] = now
    if len(_touch_last) > 20000:  # ضد نشت حافظه در مقیاس ۱۰۰ هزار کاربر
        _touch_last.clear()
        _touch_last[user_id] = now
    await db.execute("UPDATE users SET last_active = ? WHERE user_id = ?", (now_iso(), user_id))
    await db.commit()


# V124-FIX: قبلاً رشته‌ی ارقام فارسی اشتباهاً "0123456789" بود یعنی تابع عملاً no-op بود
# و همه اعداد UI لاتین می‌موندن! الان درست شد.
PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"

def to_persian_num(n):
    """V196 (فرمان مالک): همهٔ اعداد انگلیسی‌اند با قابلیتِ کپی — دیگر به فارسی ترجمه نمی‌شود.
    (تابع برای سازگاریِ کاملِ صداها حفظ شده)"""
    return str(n)


# ═══════════ V196 — تاریخ/ساعتِ شمسیِ تهران (همه‌جا) ═══════════
TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))  # ایران از ۱۴۰۱ دِست‌آفتابی ندارد


def gregorian_to_jalali(gy, gm, gd):
    """الگوریتمِ استانداردِ بورکوفسکی — دقیق برای ۱۷۹۹ تا ۲۲۵۴ میلادی"""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100) + ((gy2 + 399) // 400) \
        + gd + g_d_m[gm - 1]
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


def fa_datetime(iso=None):
    """«1405/09/17 - 11:00» — تاریخِ شمسی + ساعتِ تهران، ارقامِ انگلیسیِ قابلِ کپی"""
    try:
        if iso is None:
            dt = datetime.now(TEHRAN_TZ)
        else:
            dt = datetime.fromisoformat(str(iso))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            dt = dt.astimezone(TEHRAN_TZ)
        jy, jm, jd = gregorian_to_jalali(dt.year, dt.month, dt.day)
        return f"{jy}/{jm:02d}/{jd:02d} - {dt.hour:02d}:{dt.minute:02d}"
    except Exception:
        return ""


def fa_date(iso=None):
    """فقط تاریخِ شمسیِ تهران: «1405/09/17»"""
    try:
        s = fa_datetime(iso)
        return s.split(" - ")[0] if s else ""
    except Exception:
        return ""


# ═══════════ V196 — مارک‌داون → HTML ═══════════
def md_to_html(s):
    """متنِ مدل (مارک‌داون) → HTML امن تلگرام. اول escape، بعد تبدیلِ علائم."""
    t = escape(str(s))
    t = re.sub(r"```[a-zA-Z]*\n?(.*?)```", r"<pre>\1</pre>", t, flags=re.S)
    t = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*\*(.+?)\*\*\*", r"<b><i>\1</i></b>", t, flags=re.S)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t, flags=re.S)
    t = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", t)
    t = re.sub(r"__(.+?)__", r"<b>\1</b>", t, flags=re.S)
    t = re.sub(r"^#{1,4}\s*(.+)$", r"<b>\1</b>", t, flags=re.M)
    return t


def md_inline(s):
    """متنِ مورد اعتماد (ادمین) — مارک‌داون → HTML بدونِ escape؛ تگ‌های HTML ادمین دست‌نخورده می‌مانند"""
    t = str(s)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t, flags=re.S)
    t = re.sub(r"__(.+?)__", r"<b>\1</b>", t, flags=re.S)
    t = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", t)
    t = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", t)
    return t


# V124-FIX: سقف امن SQLite INTEGER برای جلوگیری از OverflowError
SQLITE_INT_MAX = 9223372036854775807  # 2**63 - 1

def clamp_db_int(value):
    """محدود کردن مقدار به بازه مجاز SQLite تا عملیات نقدی بزرگ کرش نکنه"""
    try:
        value = int(value)
    except (TypeError, ValueError):
        return 0
    if value > SQLITE_INT_MAX:
        return SQLITE_INT_MAX
    if value < 0:
        return 0
    return value


def get_marital_status(user):
    return "💍 متأهل" if user and user.get("is_married") else "🌱 مجرد"


def get_political_progress(credit):
    idx, name = get_political_rank(credit)
    if idx < len(POLITICAL_RANKS) - 1:
        return name, POLITICAL_RANKS[idx + 1][1], POLITICAL_RANKS[idx + 1][2]
    return name, "نهایت", 0


def get_military_progress(pure_wins):
    idx, name = get_military_rank(pure_wins)
    if idx < len(MILITARY_RANKS) - 1:
        return name, MILITARY_RANKS[idx + 1][1], MILITARY_RANKS[idx + 1][2]
    return name, "نهایت", 0


def esc(text):
    """HTML escape برای متن پویا"""
    return escape(str(text if text is not None else ""))


# اطلاعات سپرها
# category: "destroy" = سپر منهدم‌کننده (کاهی/برنزی) - اجازه منهدم کردن مهاجم
#           "attack"  = سپر حمله‌ای (نقره‌ای/طلایی رع/الماسی) - جلوگیری از حمله به کاربر
SHIELD_INFO = {
    "کاهی":      {"hours": 10,  "level": 1, "can_destroy": True,  "category": "destroy"},   # V121
    "برنزی":     {"hours": 20,  "level": 2, "can_destroy": True,  "category": "destroy"},   # V121
    "نقره‌ای":   {"hours": 24,  "level": 3, "can_destroy": False, "category": "attack"},    # V121
    "طلایی رع":  {"hours": 30,  "level": 4, "can_destroy": False, "category": "attack"},    # V121
    "الماسی":    {"hours": 60,  "level": 5, "can_destroy": False, "category": "attack"},    # V121
}


def _check_shield(shield_type, shield_until):
    """بررسی داخلی: آیا سپر فعال است؟"""
    if not shield_type or not shield_until:
        return False, 0
    try:
        until = datetime.fromisoformat(shield_until)
        now = datetime.now(timezone.utc)
        if now > until:
            return False, 0
        remaining = until - now
        # V124-FIX: قبلاً int() (floor) بود و موقع کمتر از ۱ ساعت باقی‌مانده،
        # پیام «۰ ساعت باقی‌مانده» نمایش داده می‌شد در حالی که سپر هنوز فعاله!
        hours = max(1, int(-(-remaining.total_seconds() // 3600)))  # ceil بدون import math
        return True, hours
    except:
        return False, 0


def get_destroy_shield_status(user):
    """وضعیت سپر منهدم‌کننده (کاهی/برنزی) - برای منهدم کردن مهاجم"""
    if not user:
        return False, None, 0, False
    shield_type = user.get("shield_destroy_type")
    shield_until = user.get("shield_destroy_until")
    active, hours = _check_shield(shield_type, shield_until)
    if not active:
        return False, None, 0, False
    info = SHIELD_INFO.get(shield_type, {"can_destroy": True})
    return True, shield_type, hours, info.get("can_destroy", True)


def get_attack_shield_status(user):
    """وضعیت سپر حمله‌ای (نقره‌ای/طلایی رع/الماسی) - جلوگیری از حمله"""
    if not user:
        return False, None, 0, False
    shield_type = user.get("shield_attack_type")
    shield_until = user.get("shield_attack_until")
    active, hours = _check_shield(shield_type, shield_until)
    if not active:
        return False, None, 0, False
    info = SHIELD_INFO.get(shield_type, {"can_destroy": False})
    return True, shield_type, hours, info.get("can_destroy", False)


def get_shield_status(user):
    """بررسی وضعیت سپر کاربر (backward compatible - قدیمی)"""
    if not user or not user.get("shield_count") or user.get("shield_count", 0) <= 0:
        return False, None, 0, False
    shield_type = user.get("shield_type")
    shield_until = user.get("shield_until")
    active, hours = _check_shield(shield_type, shield_until)
    if not active:
        return False, None, 0, False
    info = SHIELD_INFO.get(shield_type, {"can_destroy": False})
    return True, shield_type, hours, info.get("can_destroy", False)


def sanitize_user_html(text):
    """V124-FIX: پاکسازی HTML متن کاربر - قبلاً از V106 این تابع no-op بود و حتی
    تگ <script> هم عبور می‌کرد! فقط تگ‌های امن تلگرام اجازه عبور دارن."""
    if not text:
        return text or ""
    # اول کل متن escape میشه بعد فقط تگ‌های مجاز برگردونده میشن
    escaped = esc(text)
    # جایگزینی مجدد تگ‌های امن که escape شدن
    for tag in ("b", "i", "u", "s", "code", "pre", "blockquote"):
        escaped = escaped.replace(f"&lt;{tag}&gt;", f"<{tag}>").replace(f"&lt;/{tag}&gt;", f"</{tag}>")
        escaped = escaped.replace(f"&lt;{tag}&gt", f"<{tag}")  # نسخه بدون اسلش بسته شروع‌کننده (خیلی بعید)
    return escaped


def shield_category(shield_type):
    """دریافت دسته‌بندی سپر: destroy یا attack"""
    info = SHIELD_INFO.get(shield_type)
    return info["category"] if info else None


import random as _random

# استایل‌های مختلف نوار پیشرفت
PROGRESS_BAR_STYLES = [
    ("}", "-"),        # [}}}}}}----]
    ("{", "-"),        # [{{{{{{----]
    ("×", "-"),        # [××××××----]
    (":", "-"),        # [::::::::::----]
    ("|", "-"),        # [||||------]
    ("»", "-"),        # [»»»»»»----]
    ("=", "-"),        # [====------]
    ("+", "-"),        # [++++------]
    ("🚀", "•"),       # [🚀🚀🚀••••]
    ("✨", "•"),       # [✨✨✨••••]
    ("⭐", "•"),       # [⭐⭐⭐••••]
    ("🔥", "•"),       # [🔥🔥🔥••••]
    ("💎", "•"),       # [💎💎💎••••]
    ("█", "░"),        # [████░░░░]
    ("▓", "░"),        # [▓▓▓▓░░░░]
    ("▮", "▯"),        # [▮▮▮▮▯▯▯▯]
    ("●", "○"),        # [●●●●○○○○]
    ("◆", "◇"),        # [◆◆◆◆◇◇◇◇]
    ("►", "·"),        # [►►►►····]
    ("★", "·"),        # [★★★★····]
    ("⬢", "⬡"),        # [⬢⬢⬢⬢⬡⬡⬡⬡]
    ("▰", "▱"),        # [▰▰▰▰▱▱▱▱]
    ("■", "□"),        # [■■■■□□□□]
    ("❚", "❘"),        # [❚❚❚❚❘❘❘❘]
    ("▌", "▌"),        # special - filled/unfilled same char but different
]


def progress_bar(current, total, width=30, style_index=None):
    """ساخت نوار پیشرفت بصری - استایل هر روز ساعت 00:00 عوض می‌شه"""
    if total <= 0:
        percent = 0
    else:
        percent = min(100, max(0, int((current / total) * 100)))
    filled = int(width * percent / 100)
    empty = width - filled
    # استایل بر اساس تاریخ امروز - هر روز یکی جدید
    if style_index is not None and 0 <= style_index < len(PROGRESS_BAR_STYLES):
        fill_char, empty_char = PROGRESS_BAR_STYLES[style_index]
    else:
        # استفاده از تاریخ برای انتخاب استایل ثابت در طول روز
        from datetime import datetime, timezone
        day_seed = int(datetime.now(timezone.utc).strftime("%Y%m%d"))
        style_index = day_seed % len(PROGRESS_BAR_STYLES)
        fill_char, empty_char = PROGRESS_BAR_STYLES[style_index]
    bar = fill_char * filled + empty_char * empty
    return f"[{bar}] {to_persian_num(percent)}٪"


def progress_bar_random(current, total, width=30):
    """نوار پیشرفت - هر روز استایل ثابت"""
    return progress_bar(current, total, width, style_index=None)


def progress_bar_unified(current, total, width=20):
    """V115: نوار پیشرفت یکپارچه - همیشه ▓ و ░
    مثال: [▓▓▓▓▓▓▓▓▓▓▓▓▓▓░░░░░░░] 70٪"""
    if total <= 0:
        percent = 0
    else:
        percent = min(100, max(0, int((current / total) * 100)))
    filled = int(width * percent / 100)
    empty = width - filled
    bar = "▓" * filled + "░" * empty
    return f"[{bar}] {percent}٪"


async def _setting_raw(uid, key, default=None):
    """V188: خواندن تنظیمِ کاربر با اتصال کوتاه مستقل (بدون دست‌زدن به اتصال مشترک)"""
    try:
        import aiosqlite as _ai
        from config import DB_PATH as _p
        con = await _ai.connect(_p, timeout=5)
        try:
            async with con.execute("SELECT value FROM user_settings WHERE user_id=? AND key=?",
                                   (str(uid), key)) as cur:
                row = await cur.fetchone()
                return row[0] if row else default
        finally:
            await con.close()
    except Exception:
        return default


async def media_style(uid):
    """V195 (فرمان مالک): «sticker» پیش‌فرض — استیکرها باید بیایند!
    «photo» فقط با تنظیمِ دستیِ کاربر (گوشیِ ضعیف)"""
    v = await _setting_raw(uid, "media_style", "sticker")
    return v if v in ("photo", "sticker") else "sticker"


async def send_command_sticker(update, sticker_key):
    """ارسال استیکر برای دستور - بعد از 40 ثانیه خودکار پاک می‌شه
    V188: پیش‌فرض «عکس سبک» است — استیکر فقط با تنظیماتِ کاربر («استیکر کامل») می‌آید"""
    from config import COMMAND_STICKERS
    sticker_id = COMMAND_STICKERS.get(sticker_key)
    if not sticker_id:
        return None
    if not update.message:
        return None
    # V131: تنظیمات کاربر — استیکر خاموش؟ (ادمین کل همیشه استیکر می‌بیند)
    try:
        from config import ADMIN_ID
        uid = update.effective_user.id if update.effective_user else None
        if uid and uid != ADMIN_ID:
            if not await user_setting_on(uid, "stickers"):
                return None
            # V188: حالت عکس سبک — استیکرِ تزئینی دستور فرستاده نمی‌شود
            if await media_style(uid) != "sticker":
                return None
    except Exception:
        pass
    try:
        # V128: ضد hang - اگه ارسال استیکر تا ۶ ثانیه جواب نداد، ولش کن و ادامه بده
        # (دستور هیچ‌وقت نباید پشت استیکر گیر کنه — علت سکوت مطلق دستورها روی Termux)
        msg = await asyncio.wait_for(update.message.reply_sticker(sticker_id), timeout=6)
        # پاکسازی بعد از 40 ثانیه — V126.1: asyncio در سطح ماژول import شد
        # (قبلاً import لوکال بود و _delete_after_delay به asyncio دسترسی نداشت
        #  و NameError بی‌صدا پاکسازی استیکر را خراب می‌کرد)
        asyncio.create_task(_delete_after_delay(msg, 40))
        return msg
    except Exception:
        return None


async def _delete_after_delay(msg, delay):
    """پاک کردن پیام بعد از تاخیر"""
    try:
        await asyncio.sleep(delay)
        try:
            await msg.delete()
        except:
            pass
    except:
        pass


async def send_typing_action(update, ctx=None):
    """نشان دادن 'در حال نوشتن...' در بالای چت
    باید در ابتدای هر دستور صدا زده بشه."""
    try:
        chat = update.effective_chat
        if chat:
            from telegram.constants import ChatAction
            if ctx and hasattr(ctx, 'bot'):
                # V128: ضد hang — حداکثر ۳ ثانیه
                await asyncio.wait_for(
                    ctx.bot.send_chat_action(chat_id=chat.id, action=ChatAction.TYPING),
                    timeout=3)
            elif hasattr(update, 'get_bot'):
                await asyncio.wait_for(
                    update.get_bot().send_chat_action(chat_id=chat.id, action=ChatAction.TYPING),
                    timeout=3)
    except Exception:
        pass


MEDIA_PHOTOS = {
    "win": os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "media", "win.jpg"),
    "lose": os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "media", "lose.jpg"),
    "attack": os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "media", "attack.jpg"),
}

_PHOTO_ALIAS = {
    "battle_win": "win", "battle_lose": "lose",
    "attack_win": "attack", "attack_lose": "attack",
    "win": "win", "lose": "lose", "attack": "attack",
}


async def send_battle_media(ctx, chat_id, kind, sticker_id=None, reply_msg=None):
    """V188 (فرمان مالک): رسانهٔ نبرد — پیش‌فرض عکس سبک؛ استیکر فقط با تنظیم کاربر.
    kind: win / lose / attack"""
    use_sticker = False
    try:
        if sticker_id and await media_style(chat_id) == "sticker":
            use_sticker = True
    except Exception:
        use_sticker = False
    try:
        if use_sticker and sticker_id:
            try:
                if reply_msg:
                    await reply_msg.reply_sticker(sticker_id)
                else:
                    await ctx.bot.send_sticker(chat_id, sticker_id)
                return
            except Exception as _se:
                # V195: استیکر رد شد؟ عکسِ سبک جایگزین می‌شود (هیچ‌وقت بی‌رسنا نمی‌ماند)
                logger.debug(f"sticker send failed → photo fallback: {_se}")
        p = MEDIA_PHOTOS.get(kind)
        if p and os.path.exists(p):
            with open(p, "rb") as fh:  # V188: بدون FSInputFile — سازگار با همهٔ نسخه‌های PTB
                if reply_msg:
                    await reply_msg.reply_photo(fh)
                else:
                    await ctx.bot.send_photo(chat_id, fh)
    except Exception:
        pass


async def send_result_sticker(update, ctx, sticker_key, reply_to=None):
    """ارسال رسانهٔ نتیجهٔ نبرد به صورت ریپلای روی پیام نتیجه.
    V188: پیش‌فرض عکس هنری سبک (گوشی ضعیف) — استیکر فقط با تنظیم کاربر."""
    from config import RESULT_STICKERS
    sticker_id = RESULT_STICKERS.get(sticker_key)
    if not sticker_id:
        return
    chat = update.effective_chat if update else None
    use_sticker = False
    if chat and chat.type == "private":
        try:
            from config import ADMIN_ID
            uid = chat.id
            if uid == ADMIN_ID:
                use_sticker = True
            else:
                use_sticker = await media_style(uid) == "sticker"
        except Exception:
            use_sticker = False
    try:
        if use_sticker:
            if reply_to:
                await reply_to.reply_sticker(sticker_id)
            elif chat:
                await ctx.bot.send_sticker(chat.id, sticker_id)
            return
        p = MEDIA_PHOTOS.get(_PHOTO_ALIAS.get(sticker_key, sticker_key))
        if p and os.path.exists(p):
            with open(p, "rb") as fh:  # V188: بدون FSInputFile — سازگار با همهٔ نسخه‌های PTB
                if reply_to:
                    await reply_to.reply_photo(fh)
                elif chat:
                    await ctx.bot.send_photo(chat.id, fh)
    except Exception:
        pass


def pmsg(text):
    """اعمال خودکار ایموجی‌های پریمیوم روی متن قبل از ارسال.
    این تابع باید روی همه متن‌های HTML قبل از ارسال اعمال بشه."""
    from config import premium_text
    return premium_text(text)


async def preply(update, text, reply_markup=None, parse_mode="HTML"):
    """ارسال پیام با ایموجی پریمیوم - جایگزین reply_text"""
    from config import premium_text
    try:
        return await update.message.reply_text(
            premium_text(text), reply_markup=reply_markup, parse_mode=parse_mode)
    except Exception:
        try:
            return await update.message.reply_text(text, reply_markup=reply_markup)
        except:
            return None


async def psend(bot, chat_id, text, reply_markup=None, parse_mode="HTML"):
    """ارسال پیام با ایموجی پریمیوم - جایگزین bot.send_message"""
    from config import premium_text
    try:
        return await bot.send_message(
            chat_id, premium_text(text), reply_markup=reply_markup, parse_mode=parse_mode)
    except Exception:
        try:
            return await bot.send_message(chat_id, text, reply_markup=reply_markup)
        except:
            return None


async def pedit(bot_or_query, text, chat_id=None, message_id=None, reply_markup=None, parse_mode="HTML"):
    """ویرایش پیام با ایموجی پریمیوم - جایگزین edit_message_text
    می‌تونه با callback_query یا bot + chat_id + message_id فراخوانی بشه"""
    from config import premium_text
    premium = premium_text(text)
    try:
        if hasattr(bot_or_query, 'edit_message_text'):
            # callback_query
            return await bot_or_query.edit_message_text(
                premium, reply_markup=reply_markup, parse_mode=parse_mode)
        elif chat_id and message_id:
            # bot
            return await bot_or_query.edit_message_text(
                premium, chat_id=chat_id, message_id=message_id,
                reply_markup=reply_markup, parse_mode=parse_mode)
    except Exception:
        pass
    return None


# ==================== V146+: کمکی‌های اعداد و زمان (عمومی — موج ۳۰ تمیز شد) ====================

def format_big(n):
    """نمایش اعداد بزرگ با پسوند K/M/B/T/Q (اعداد خام هرگز)
    V153 (فرمان مالک): همهٔ اعداد انگلیسی‌اند — 500K نه ۵۰۰K؛ جداکنندهٔ لاتین"""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "0"
    neg = n < 0
    n = abs(n)
    suffix = "Q" if n >= 1e15 else "T" if n >= 1e12 else "B" if n >= 1e9 else "M" if n >= 1e6 else "K" if n >= 1e3 else ""
    if suffix:
        div = {"Q": 1e15, "T": 1e12, "B": 1e9, "M": 1e6, "K": 1e3}[suffix]
        s = f"{n / div:.1f}".rstrip("0").rstrip(".") + suffix
    else:
        s = f"{int(n):,}"
    return ("-" + s) if neg else s


# ==================== V153: اعداد انگلیسی + قابل کپی + زمان استاندارد (فرمان مالک) ====================
# «همه اعداد به انگلیسی باشند (فقط اعداد) و همه اعداد قابل کپی باشند»
EN_DIGIT_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def en_num(n):
    """V153: هر عددی → ارقام انگلیسی (لاتین). None/نامعتبر → "0". رشته‌ها فقط ترجمهٔ رقم می‌شوند (بقیه دست‌نخورده)."""
    if n is None:
        return "0"
    return str(n).translate(EN_DIGIT_MAP)


def cn(x):
    """V153: عدد قابل کپی — داخل تگ <code> مونواسپیس تلگرام (با لمس، کپی می‌شود).
    فقط در پیام‌های HTML استفاده شود؛ برای alert/دکمه از en_num استفاده کنید."""
    return "<code>" + en_num(x) + "</code>"


def cbig(x):
    """V153: عدد بزرگ قابل کپی — <code>1.2M</code> (فقط HTML)"""
    return "<code>" + format_big(x) + "</code>"


def fmt_hms(seconds):
    """V153: زمان استاندارد قابل کپی — HH:MM:SS (۲ رقمی انگلیسی).
    فرمان مالک: «تمام زمان‌ها اینجوری باشند: xx:xx:xx»"""
    try:
        seconds = max(0, int(float(seconds)))
    except (TypeError, ValueError):
        return "00:00:00"
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def fmt_hm(seconds):
    """V153: زمان استاندارد قابل کپی — HH:MM (برای بازه‌های کوتاه)"""
    try:
        seconds = max(0, int(float(seconds)))
    except (TypeError, ValueError):
        return "00:00"
    h, rem = divmod(seconds, 3600)
    m = rem // 60
    return f"{h:02d}:{m:02d}"


async def send_with_auto_delete(bot, chat_id, text, priority="normal", parse_mode="HTML"):
    """اعلام گروهی با حذف خودکار (هیچ پیام گروهی بدون این تابع).
    priority: important (هرگز حذف نمی‌شود مگر پین ادمین) / normal (۵ دقیقه) / minor (۱ دقیقه)"""
    seconds = {"important": 0, "normal": 300, "minor": 60}.get(priority, 300)
    msg = await bot.send_message(chat_id, text, parse_mode=parse_mode)
    if seconds > 0:
        async def _del():
            await asyncio.sleep(seconds)
            try:
                await msg.delete()
            except Exception:
                pass
        asyncio.create_task(_del())
    return msg


def cur_block(resources, exclude=None):
    """V153 (فرمان مالک): ارزها «زیر هم» — هر ارز یک خط تمیز؛ عدد انگلیسی قابل کپی.
    resources: dict مثل {"gold": 123, "obsidian": 2} — ترتیب ثابت خوانا"""
    from config import CURRENCY_ICONS, CURRENCY_NAMES
    order = ("gold", "divine_credit", "divine_stone", "obsidian", "tree", "water", "air", "fire")
    lines = []
    for k in order:
        if k in resources and resources[k] and k != exclude:
            lines.append(f"{CURRENCY_ICONS.get(k, '')} {CURRENCY_NAMES.get(k, k)}: <b>{cbig(resources[k])}</b>")
    return "\n".join(lines)


