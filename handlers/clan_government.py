"""
حکومت در قبیله — V136
=====================================================
سیستم کامل حکومت فرعونی داخل هر قبیله (طبق پرامپت ۲۶ بخشی کارفرما):
- ۵ طبقه اجتماعی: عوام / فرماندهان (۵) / نجبا (۱۰) / دربار اعظم (۵ منصب) / فرعون قبیله
- حقوق پویا (فرعون تعیین می‌کند) + مالیات پله‌ای هر ۱۰ روز
- دادگاه ۳ سطحی + رشوه + بردگی بدهکاران
- رضایت مردم (۰-۱۰۰) + کودتای دموکراتیک ۴۸ ساعته
- ۵ قانون مقدس + مراسم سد و اپت + چشم فرعون
- بخشش با طلا (۵ نوع + قسطی + ضمانت + جمعی) — در همین فایل
- قانون سپات → handlers/sepaat_law.py
- پنل فرعون قبیله → handlers/pharaoh_panel.py
- فروشگاه قبیله → handlers/clan_shop.py
- انتخابات → handlers/clan_elections.py
- نظارت فرعون اعظم → handlers/admin_oversight.py
قانون اساسی این فایل: هیچ اقدام فرعونی بدون ثبت در clan_pharaoh_actions نیست.
"""
import logging, random, json
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest
from telegram.ext import ContextTypes
from db import get_db, get_user, ensure_user, update_user
from utils.keyboards import back_button, safe_edit_or_reply, IKB, KB, COLOR_GREEN, COLOR_BLUE, COLOR_YELLOW, COLOR_RED
from utils.helpers import touch_user, to_persian_num, esc
from handlers.common import respond
from handlers.clan import get_clan_by_id, get_user_clan

logger = logging.getLogger(__name__)


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat()


def _fa2en(s):
    return str(s).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))


def _parse_amount(s):
    try:
        return int(float(_fa2en(str(s)).replace("٬", "").replace(",", "").strip()))
    except Exception:
        return None


def _parse_float(s):
    try:
        return float(_fa2en(str(s)).replace("٬", "").replace(",", "").strip())
    except Exception:
        return None


# ==================== ثابت‌های حکومت ====================
GOV_CLASSES = {
    "peasant": "👷 عوام الناس",
    "commander": "🎖️ فرماندهان",
    "noble": "💠 نجبا",
    "court": "🏛️ دربار اعظم",
    "pharaoh": "👑 فرعون قبیله",
}
COURT_POSITIONS = {
    "vizier": "🧙 صدر اعظم",
    "priest": "🕊️ کاهن اعظم",
    "general": "⚔️ سردار بزرگ",
    "treasurer": "💰 خزانه‌دار",
    "eye": "🕵️ چشم فرعون",
}
# ظرفیت طبقات
CLASS_CAPACITY = {"commander": 5, "noble": 10, "court": 5, "pharaoh": 1}
# حقوق پیش‌فرض (هر ۱۵ روز)
DEFAULT_SALARY = {
    "peasant": 20000, "commander": 75000, "noble": 250000,
    "vizier": 600000, "priest": 500000, "general": 450000,
    "treasurer": 400000, "eye": 400000,
}
# مالیات پیش‌فرض هر طبقه (٪)
DEFAULT_TAX = {"peasant": 5.0, "commander": 3.0, "noble": 2.0, "court": 0.0, "pharaoh": 0.0}
# وزن رأی کودتا بر اساس طبقه
COUP_VOTE_WEIGHT = {"peasant": 1.0, "commander": 2.0, "noble": 3.0, "court": 5.0, "pharaoh": 0.0}
# سقف رشوه و ریسک لو رفتن بر اساس طبقه مقام
BRIBE_LIMITS = {
    "commander": (50000, 0.10), "noble": (100000, 0.20),
    "treasurer": (200000, 0.25), "court": (500000, 0.40),
    "pharaoh": (None, 0.0),
}
# جرائم دادگاه — کلید: (شرح، جریمه پایه ٪، تبعید/زندان ساعت، سطح حداقلی دادگاه)
COURT_CHARGES = {
    "steal_peasant": ("دزدی از عوام", 30, 0, 1),
    "steal_noble": ("دزدی از نجیب", 50, 72, 1),
    "steal_treasury": ("دزدی از خزانه", 100, 0, 2),
    "tax_evade": ("فرار مالیاتی", 50, 0, 1),
    "attack_official": ("حمله به مقام", 100, 168, 2),
    "betrayal": ("خیانت", 50, 720, 2),
    "coup": ("کودتا", 100, 0, 3),
}
SALARY_PERIODS = (5, 10, 15, 30)
SLAVERY_DEBT_THRESHOLD = 500000
COUP_MIN_SATISFACTION = 25
COUP_HOURS = 48
COUP_PASS_PERCENT = 70.0
MAX_SALARY_INPUT = 500000

GOV_MENU_MSG = (
    "═══ 🏛️ <b>حکومت در قبیله</b>  🏛️ ═══\n\n"
    "𓂀 مصر باستان در قبیله تو نفس می‌کشد؛ طبقات، حقوق، مالیات، دادگاه و تاج‌وتخت.\n\n"
    "📌 از منوی زیر وضعیت خودت رو ببین، به دادگاه شکایت ببر، یا اگه لایقه‌ای به تخت برس!"
)


# ==================== کمکی‌های پایه حکومت ====================
async def get_gov_member(db, clan_id, user_id):
    """رکورد عضو + طبقه/منصب حکومتی"""
    async with db.execute(
        "SELECT * FROM clan_members WHERE clan_id = ? AND user_id = ?",
        (str(clan_id), user_id)
    ) as cur:
        row = await cur.fetchone()
    if not row:
        return None
    cols = [d[0] for d in cur.description]
    m = dict(zip(cols, row))
    m.setdefault("gov_class", "peasant") if False else None
    if not m.get("gov_class"):
        m["gov_class"] = "peasant"
    return m


# V139-FIX: sqlite3.Row متد .get() ندارد —
# «'sqlite3.Row' object has no attribute 'get'» وقتی رخ می‌داد که خام‌ترین
# ردیف‌های fetchone/fetchall مستقیم به این هلپرها می‌رسیدند (مثل pharaoh_members).
# حالا dict و Row (و هر شیء شبیه‌نگاشت) هر دو پشتیبانی می‌شوند.
def _row_get(m, key, default=None):
    if m is None:
        return default
    if isinstance(m, dict):
        return m.get(key, default)
    try:
        return m[key]
    except (KeyError, IndexError):
        return default
    except Exception:
        return default


def member_class(m):
    return _row_get(m, "gov_class") or "peasant"


def member_position(m):
    return _row_get(m, "gov_position")


def class_label(m):
    """برچسب کامل طبقه/منصب عضو"""
    if not m:
        return "بدون طبقه"
    cls = member_class(m)
    pos = member_position(m)
    if cls == "court" and pos in COURT_POSITIONS:
        return COURT_POSITIONS[pos]
    if cls == "pharaoh":
        return "👑 فرعون قبیله"
    return GOV_CLASSES.get(cls, "👷 عوام الناس")


def is_gov_pharaoh(clan, m):
    return bool(clan and m and _row_get(clan, "leader_id") == _row_get(m, "user_id"))


async def get_satisfaction(db, clan_id):
    async with db.execute("SELECT satisfaction FROM clan_satisfaction WHERE clan_id = ?",
                          (str(clan_id),)) as cur:
        row = await cur.fetchone()
    if row:
        return float(row[0])
    await db.execute("INSERT OR IGNORE INTO clan_satisfaction (clan_id, satisfaction, last_updated) VALUES (?, 70, ?)",
                     (str(clan_id), _iso(_now())))
    await db.commit()
    return 70.0


async def change_satisfaction(db, clan_id, delta):
    cur_sat = await get_satisfaction(db, clan_id)
    new_sat = max(0.0, min(100.0, cur_sat + float(delta)))
    await db.execute(
        "INSERT INTO clan_satisfaction (clan_id, satisfaction, last_updated) VALUES (?, ?, ?) "
        "ON CONFLICT(clan_id) DO UPDATE SET satisfaction = ?, last_updated = ?",
        (str(clan_id), new_sat, _iso(_now()), new_sat, _iso(_now())))
    await db.commit()
    return new_sat


def satisfaction_status(sat):
    if sat >= 80:
        return "🟢 طلایی (+۱۰٪ تولید فرعون)"
    if sat >= 50:
        return "🟡 عادی"
    if sat >= 30:
        return "🟠 نگران (−۵٪ تولید)"
    if sat >= 10:
        return "🔴 بحران (مالیات گرفته نمی‌شود)"
    return "⚫ کودتا فعال است"


async def get_loyalty(db, clan_id, user_id):
    async with db.execute("SELECT loyalty_score FROM clan_loyalty WHERE clan_id = ? AND user_id = ?",
                          (str(clan_id), user_id)) as cur:
        row = await cur.fetchone()
    if row:
        return float(row[0])
    return 50.0


async def change_loyalty(db, clan_id, user_id, delta):
    # V136-FIX: ردیف وفاداری باید واقعا ساخته شود وگرنه UPDATE بی‌اثر می‌ماند
    await db.execute(
        "INSERT OR IGNORE INTO clan_loyalty (clan_id, user_id, loyalty_score, last_updated) VALUES (?, ?, 50, ?)",
        (str(clan_id), user_id, _iso(_now())))
    await db.execute(
        "UPDATE clan_loyalty SET loyalty_score = MAX(0, MIN(200, loyalty_score + ?)), last_updated = ? "
        "WHERE clan_id = ? AND user_id = ?",
        (float(delta), _iso(_now()), str(clan_id), user_id))
    await db.commit()


async def log_pharaoh_action(db, clan_id, pharaoh_id, action_type, target_user_id=None, details=""):
    """کارنامه فرعون — هر اقدام مطلق اینجا ثبت می‌شود"""
    await db.execute(
        "INSERT INTO clan_pharaoh_actions (clan_id, pharaoh_id, action_type, target_user_id, details, performed_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (str(clan_id), pharaoh_id, action_type, target_user_id, str(details)[:500], _iso(_now())))
    await db.commit()


async def announce_clan(ctx, db, clan, text, kb=None, important=True):
    """اعلام به قبیله: اول گروهِ ثبت‌شدهٔ قبیله، وگرنه پیوی فرعون قبیله"""
    chat_id = clan.get("announce_chat_id")
    if chat_id:
        try:
            await ctx.bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
            return True
        except Exception:
            pass
    leader_id = clan.get("leader_id")
    if leader_id:
        try:
            await ctx.bot.send_message(leader_id, text, reply_markup=kb, parse_mode="HTML")
            return True
        except Exception:
            pass
    return False


def _register_announce_chat(clan_id, chat_id):
    """ثبت گروهی که آخرین بار در آن کار قبیله انجام شد — برای اعلام‌های خودکار"""
    async def _inner(db):
        try:
            await db.execute("UPDATE clans SET announce_chat_id = ? WHERE id = ?",
                             (chat_id, str(clan_id)))
            await db.commit()
        except Exception as e:
            logger.warning(f"announce_chat_id update failed: {e}")
    return _inner


# ==================== تنظیمات حقوق/مالیات (get-or-create) ====================
async def get_salary_setting(db, clan_id, target_type, target_value):
    async with db.execute(
        "SELECT * FROM clan_salary_settings WHERE clan_id = ? AND target_type = ? AND target_value = ?",
        (str(clan_id), target_type, str(target_value))) as cur:
        row = await cur.fetchone()
    return dict(zip([d[0] for d in cur.description], row)) if row else None


async def get_effective_salary(db, clan_id, m):
    """حقوق مؤثر: اول تنظیم شخصی، بعد طبقه، بعد پیش‌فرض"""
    uid = m.get("user_id")
    s = await get_salary_setting(db, clan_id, "user", uid)
    if s:
        return int(s["amount"]), int(s["period_days"] or 15), True
    cls = member_class(m)
    pos = member_position(m) if cls == "court" else None
    if cls == "court" and pos:
        s = await get_salary_setting(db, clan_id, "position", pos)
        if s:
            return int(s["amount"]), int(s["period_days"] or 15), False
        return DEFAULT_SALARY.get(pos, 400000), 15, False
    s = await get_salary_setting(db, clan_id, "class", cls)
    if s:
        return int(s["amount"]), int(s["period_days"] or 15), False
    return DEFAULT_SALARY.get(cls, 20000), 15, False


async def get_tax_percent(db, clan_id, cls):
    async with db.execute("SELECT percent FROM clan_tax_settings WHERE clan_id = ? AND class = ?",
                          (str(clan_id), cls)) as cur:
        row = await cur.fetchone()
    return float(row[0]) if row else DEFAULT_TAX.get(cls, 5.0)


async def set_tax_percent(db, clan_id, cls, percent, by):
    await db.execute(
        "INSERT INTO clan_tax_settings (clan_id, class, percent, updated_by, updated_at) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(clan_id, class) DO UPDATE SET percent = ?, updated_by = ?, updated_at = ?",
        (str(clan_id), cls, float(percent), by, _iso(_now()), float(percent), by, _iso(_now())))
    await db.commit()


def wealth_of(u):
    """ثروت کل = طلا + گندم×۰.۱ + سنگ×۰.۲ + چوب×۰.۱۵"""
    return (u.get("gold") or 0) + (u.get("wheat") or 0) * 0.1 + \
           (u.get("stone") or 0) * 0.2 + (u.get("wood") or 0) * 0.15


async def is_vote_suspended(db, clan_id, user_id):
    async with db.execute(
        "SELECT vote_suspended_until FROM clan_members WHERE clan_id = ? AND user_id = ?",
        (str(clan_id), user_id)) as cur:
        row = await cur.fetchone()
    if not row or not row[0]:
        return False
    try:
        return _now() < datetime.fromisoformat(row[0])
    except Exception:
        return False


async def suspend_vote(db, clan_id, user_id, days):
    until = _iso(_now() + timedelta(days=days))
    await db.execute(
        "UPDATE clan_members SET vote_suspended_until = ? WHERE clan_id = ? AND user_id = ?",
        (until, str(clan_id), user_id))
    await db.commit()


# ==================== جعبهٔ نرخ‌محور (۳ ثانیه) — بخش ۲۴ بند ۱ ====================
_LAST_GOV_CB = {}


def gov_rate_ok(user_id):
    now_ts = _now().timestamp()
    last = _LAST_GOV_CB.get(user_id, 0)
    if now_ts - last < 3:
        return False
    _LAST_GOV_CB[user_id] = now_ts
    if len(_LAST_GOV_CB) > 2000:
        for k in list(_LAST_GOV_CB)[:1000]:
            _LAST_GOV_CB.pop(k, None)
    return True


# ==================== منوی حکومت ====================
def gov_menu_kb(m, clan):
    cls = member_class(m)
    is_ph = is_gov_pharaoh(clan, m)
    rows = [
        [IKB("📊 وضعیت من", "gov_my_status", COLOR_BLUE),
         IKB("💎 حقوق من", "gov_my_salary", COLOR_GREEN)],
        [IKB("📜 قوانین", "gov_rules", COLOR_BLUE),
         IKB("⚖️ دادگاه", "gov_court", COLOR_YELLOW)],
        [IKB("💥 کودتا", "gov_coup", COLOR_RED),
         IKB("💸 رشوه", "gov_bribe", COLOR_RED)],
        # V140: آیتم‌های قبیله (سپر، دستگاه‌های طلا، ماسک، جوهر) فقط در
        # «فروشگاه قبیله» داخل خود قبیله هستند (نه حکومت، نه فروشگاه اصلی)
        [IKB("💰 بخشش با طلا", "gov_forgive", COLOR_GREEN)],
    ]
    if is_ph:
        rows.insert(0, [IKB("👑 پنل فرعون قبیله", "pharaoh_panel", COLOR_YELLOW)])
    else:
        rows.append([IKB("🎭 پیام ناشناس", "gov_anon_menu", COLOR_BLUE),
                     IKB("🌟 اعلامیه مقدس", "gov_ink_menu", COLOR_YELLOW)])
    rows.append([IKB("🗳️ انتخابات", "gov_election_info", COLOR_YELLOW),
                 IKB("📢 گزارش به فرعون اعظم", "gov_report_menu", COLOR_RED)])
    rows.append([IKB("🔙", "clan_info", COLOR_BLUE)])
    return KB(rows)


async def gov_menu(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        await safe_edit_or_reply(q, "🚫 شما عضو هیچ قبیله‌ای نیستید!", back_button("clan_menu"))
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    sat = await get_satisfaction(db, clan["id"])
    txt = GOV_MENU_MSG + (
        f"\n\n🏛️ <b>قبیله:</b> {esc(clan.get('name') or '')} [{esc(clan.get('tag') or '')}]\n"
        f"🎭 <b>طبقه تو:</b> {class_label(gm)}\n"
        f"😊 <b>رضایت مردم:</b> {to_persian_num(int(sat))}٪ — {satisfaction_status(sat)}"
    )
    await safe_edit_or_reply(q, txt, gov_menu_kb(gm, clan))


async def gov_my_status(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        await safe_edit_or_reply(q, "🚫 عضو قبیله نیستی!", back_button("clan_info"))
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    sat = await get_satisfaction(db, clan["id"])
    loyalty = await get_loyalty(db, clan["id"], user.id)
    u = await get_user(db, user.id)
    # بردگی
    async with db.execute(
        "SELECT master_id, debt_amount, started_at FROM clan_slavery WHERE slave_id = ? AND status = 'active'",
        (user.id,)) as cur:
        sl = await cur.fetchone()
    # مالیات پرداخت‌نشده
    async with db.execute(
        "SELECT COALESCE(SUM(tax_amount),0) FROM clan_tax_records WHERE clan_id = ? AND user_id = ? AND paid = 0",
        (clan["id"], user.id)) as cur:
        tax_due = (await cur.fetchone())[0]
    # پرونده باز
    async with db.execute(
        "SELECT COUNT(*) FROM clan_courts WHERE clan_id = ? AND accused_id = ? AND status = 'open'",
        (clan["id"], user.id)) as cur:
        open_cases = (await cur.fetchone())[0]
    is_ph = is_gov_pharaoh(clan, gm)
    txt = (
        "📊 <b>وضعیت من در حکومت</b>\n\n"
        f"🏛️ قبیله: {esc(clan.get('name') or '')}\n"
        f"🎭 طبقه: <b>{class_label(gm)}</b>\n"
        f"⭐ وفاداری: {to_persian_num(int(loyalty))}\n"
        f"😊 رضایت مردم از حکومت: {to_persian_num(int(sat))}٪ {satisfaction_status(sat)}\n"
        f"💰 ثروت کل: {to_persian_num(int(wealth_of(u)))} طلا\n"
    )
    if sl:
        txt += (f"\n⛓️ <b>وضعیت: برده!</b>\n"
                f"👤 ارباب: <code>{to_persian_num(sl[0])}</code>\n"
                f"💸 بدهی: {to_persian_num(sl[1])} طلا\n"
                f"💡 با دکمه «بخشش با طلا» آزاد شو!\n")
    if tax_due > 0:
        txt += f"\n🧾 <b>مالیات پرداخت‌نشده:</b> {to_persian_num(int(tax_due))} طلا (بپرداز تا برده نشی!)\n"
    if open_cases > 0:
        txt += f"\n⚖️ ⚠️ <b>{to_persian_num(open_cases)} پرونده باز در دادگاه داری!</b>\n"
    if is_ph:
        txt += "\n👑 تو فرعون این قبیله‌ای — پنل مطلق بالای منو باز است."
    rows = [
        [IKB("🧾 پرداخت مالیات", "gov_pay_tax", COLOR_GREEN),
         IKB("💰 بخشش", "gov_forgive", COLOR_GREEN)],
        [IKB("🔙", "gov_menu", COLOR_BLUE)],
    ]
    await safe_edit_or_reply(q, txt, KB(rows))


async def gov_my_salary(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        await safe_edit_or_reply(q, "🚫 عضو قبیله نیستی!", back_button("clan_info"))
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    amount, period, personal = await get_effective_salary(db, clan["id"], gm)
    last = None
    async with db.execute(
        "SELECT paid_at, amount FROM clan_salary_records WHERE clan_id = ? AND user_id = ? ORDER BY paid_at DESC LIMIT 1",
        (clan["id"], user.id)) as cur:
        last = await cur.fetchone()
    cls = member_class(gm)
    if cls == "pharaoh":
        sal_txt = "👑 ۱۵٪ کل تولید قبیله (خودکار در هر دوره پرداخت می‌شود)"
    else:
        sal_txt = (f"💎 {to_persian_num(amount)} طلا هر {to_persian_num(period)} روز"
                   + (" (تنظیم شخصی توسط فرعون)" if personal else ""))
    txt = (
        "💎 <b>حقوق من</b>\n\n"
        f"🎭 طبقه: {class_label(gm)}\n"
        f"💰 حقوق: {sal_txt}\n"
    )
    if last:
        txt += f"\n📬 آخرین پرداخت: {to_persian_num(last[1])} طلا\n⏰ {esc(str(last[0])[:16]).replace('T', ' ')}"
    else:
        txt += "\n📭 هنوز حقوقی دریافت نکرده‌ای."
    txt += ("\n\n⚠️ اگر خزانه موقع پرداخت خالی باشد، به ترتیب اولویت پرداخت می‌شود:\n"
            "👑 فرعون ← 🏛️ دربار ← 💠 نجبا ← 🎖️ فرماندهان ← 👷 عوام")
    await safe_edit_or_reply(q, txt, KB([[IKB("🔙", "gov_menu", COLOR_BLUE)]]))


async def gov_rules(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        await safe_edit_or_reply(q, "🚫 عضو قبیله نیستی!", back_button("clan_info"))
        return
    is_ph = is_gov_pharaoh(clan, await get_gov_member(db, clan["id"], user.id))
    LAWS = [
        ("نهر طلا", "۳٪ تولید روزانه اعضا به خزانه می‌ریزد"),
        ("خدمت مقدس", "هر عضو ۵ سرباز اجباری نگه می‌دارد"),
        ("صلح داخلی", "حمله به اعضای همین قبیله ممنوع است"),
        ("برکت ازدواج", "متأهل‌ها ۱۰٪ تولید بیشتر دارند"),
        ("جشنواره ماهانه", "برگزاری جشنواره رضایت +۱۵ می‌دهد"),
    ]
    txt = "📜 <b>قوانین مقدس قبیله</b>\n\n"
    rows = []
    for i, (name, desc) in enumerate(LAWS, 1):
        async with db.execute("SELECT is_active FROM clan_holy_laws WHERE clan_id = ? AND law_num = ?",
                              (clan["id"], i)) as cur:
            row = await cur.fetchone()
        active = bool(row and row[0])
        icon = "🟢" if active else "⚪"
        txt += f"{icon} <b>{to_persian_num(i)}. {name}</b> — {desc}\n"
        if is_ph:
            rows.append([IKB(f"{'🔴 غیرفعال' if active else '🟢 فعال'}سازی: {name}",
                             f"gov_law_toggle_{i}", COLOR_GREEN if not active else COLOR_RED)])
    if is_ph:
        txt += "\n👑 فرعون، قوانین را فعال/غیرفعال کن. (قانون سخت: رضایت −۳)"
    rows.append([IKB("🔙", "gov_menu", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


async def gov_law_toggle(update, ctx, db, law_num):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if not is_gov_pharaoh(clan, gm):
        await q.answer("👑 فقط فرعون قبیله!", show_alert=True)
        return
    async with db.execute("SELECT is_active FROM clan_holy_laws WHERE clan_id = ? AND law_num = ?",
                          (clan["id"], law_num)) as cur:
        row = await cur.fetchone()
    was_active = bool(row and row[0])
    new_state = 0 if was_active else 1
    await db.execute(
        "INSERT INTO clan_holy_laws (clan_id, law_num, is_active, enacted_at, enacted_by) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(clan_id, law_num) DO UPDATE SET is_active = ?, enacted_at = ?, enacted_by = ?",
        (clan["id"], law_num, new_state, _iso(_now()), user.id, new_state, _iso(_now()), user.id))
    await db.commit()
    await log_pharaoh_action(db, clan["id"], user.id, "law_toggle",
                             details=f"law_num={law_num} state={'on' if new_state else 'off'}")
    if not new_state:
        pass  # فعال‌سازی قانون سخت → رضایت −۳ طبق پرامپت (کاهش، نه افزایش)
    await change_satisfaction(db, clan["id"], -3 if new_state else 0)
    await q.answer("✅ ثبت شد", show_alert=False)
    await gov_rules(update, ctx, db)


# ==================== مالیات — پرداخت دستی + تیک خودکار ====================
async def gov_pay_tax(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    async with db.execute(
        "SELECT id, tax_amount FROM clan_tax_records WHERE clan_id = ? AND user_id = ? AND paid = 0 "
        "ORDER BY id DESC LIMIT 1", (clan["id"], user.id)) as cur:
        row = await cur.fetchone()
    if not row:
        await q.answer("✅ مالیات معوقه نداری!", show_alert=True)
        return
    rec_id, amount = row[0], int(row[1])
    u = await get_user(db, user.id)
    if (u.get("gold") or 0) < amount:
        await q.answer(f"🪙 طلا کافی نداری! needed={to_persian_num(amount)}", show_alert=True)
        return
    await update_user(db, user.id, gold=u["gold"] - amount)
    await db.execute("UPDATE clans SET gold = COALESCE(gold,0) + ? WHERE id = ?", (amount, clan["id"]))
    await db.execute("UPDATE clan_tax_records SET paid = 1, paid_at = ? WHERE id = ?",
                     (_iso(_now()), rec_id))
    await db.commit()
    await change_satisfaction(db, clan["id"], -2 if False else 0)  # پرداخت خود مالیات جریمه رضایت ندارد
    await change_loyalty(db, clan["id"], user.id, 2)
    await q.answer(f"✅ مالیات {to_persian_num(amount)} طلا پرداخت شد!", show_alert=True)
    await gov_my_status(update, ctx, db)


async def gov_tax_tick(ctx):
    """بخش ۵: مالیات هر ۱۰ روز — از ثروت، به خزانه قبیله؛ پله‌های جریمه"""
    try:
        db = await get_db()
        now = _now()
        async with db.execute("SELECT id, name, leader_id FROM clans") as cur:
            clans = await cur.fetchall()
        for c in clans:
            clan_id = c["id"]
            sat = await get_satisfaction(db, clan_id)
            if sat < 10:
                continue  # بحران: مالیات گرفته نمی‌شود
            async with db.execute(
                "SELECT user_id, gov_class, gov_position FROM clan_members WHERE clan_id = ?",
                (clan_id,)) as cur:
                members = await cur.fetchall()
            period_start = _iso(now - timedelta(days=10))
            for mem in members:
                uid, cls = mem["user_id"], mem["gov_class"] or "peasant"
                if cls == "pharaoh":
                    continue
                u = await get_user(db, uid)
                if not u:
                    continue
                percent = await get_tax_percent(db, clan_id, cls)
                if percent <= 0:
                    continue
                w = wealth_of(u)
                tax = int(w * percent / 100)
                if tax <= 0:
                    continue
                # کسر: اول طلا، بعد گندم
                gold = u.get("gold") or 0
                paid_gold = min(gold, tax)
                rest = tax - paid_gold
                wheat_taken = 0
                if rest > 0:
                    wheat_taken = min(int(rest * 10), u.get("wheat") or 0)  # گندم ارزش ۰.۱ طلا
                await update_user(db, uid, gold=(u.get("gold") or 0) - paid_gold,
                                  wheat=(u.get("wheat") or 0) - wheat_taken)
                collected = paid_gold + int(wheat_taken * 0.1)
                await db.execute("UPDATE clans SET gold = COALESCE(gold,0) + ? WHERE id = ?",
                                 (collected, clan_id))
                await db.execute(
                    "INSERT INTO clan_tax_records (clan_id, user_id, class, wealth, tax_percent, tax_amount, "
                    "period_start, period_end, paid, paid_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (clan_id, uid, cls, w, percent, tax, period_start, _iso(now),
                     1 if collected >= tax else 0, _iso(_now()) if collected >= tax else None))
                # پیام یادآور مهربون روز ۱۰
                if collected < tax:
                    try:
                        await ctx.bot.send_message(uid,
                            f"🧾 فرعونِ {esc(c['name'])} منتظر مالیات توست!\n"
                            f"💰 بدهی: {to_persian_num(tax - collected)} طلا\n"
                            f"⚠️ روز ۲۰: برده می‌شوی! از منوی حکومت بپرداز.",
                            parse_mode="HTML")
                    except Exception:
                        pass
            await db.commit()
            # پله‌های جریمهٔ بدهی‌های قدیمی
            await _tax_penalty_stages(ctx, db, c)
        await db.close()
    except Exception as e:
        logger.error(f"gov_tax_tick error: {e}", exc_info=True)


async def _tax_penalty_stages(ctx, db, clan_row):
    """روز ۱۲: −۵٪ تولید ۲۴س | روز ۱۵: قطع رأی ۳ روز | روز ۲۰: برده | روز ۳۰: اخراج+ضبط"""
    clan_id = clan_row["id"]
    async with db.execute(
        "SELECT user_id, id, tax_amount, period_end, paid FROM clan_tax_records "
        "WHERE clan_id = ? AND paid = 0 ORDER BY id", (clan_id,)) as cur:
        rows = await cur.fetchall()
    for r in rows:
        uid, rec_id, amount, period_end = r["user_id"], r["id"], r["tax_amount"], r["period_end"]
        try:
            due = datetime.fromisoformat(period_end)
        except Exception:
            continue
        days_over = (_now() - due).days
        if days_over >= 2:
            await db.execute("INSERT OR IGNORE INTO clan_eye_reports (clan_id, report_type, target_user_id, content, created_at) "
                             "VALUES (?, 'tax_overdue', ?, ?, ?)",
                             (clan_id, uid, f"بدهکار مالیاتی روز {days_over}", _iso(_now())))
        if days_over >= 5:
            await suspend_vote(db, clan_id, uid, 3)
        if days_over >= 10:
            # برده شدن توسط فرعون
            async with db.execute("SELECT 1 FROM clan_slavery WHERE slave_id = ? AND status = 'active'", (uid,)) as cur:
                if not await cur.fetchone():
                    leader = clan_row["leader_id"]
                    await db.execute(
                        "INSERT INTO clan_slavery (clan_id, slave_id, master_id, debt_amount, started_at, status) "
                        "VALUES (?, ?, ?, ?, ?, 'active')",
                        (clan_id, uid, leader, max(amount, SLAVERY_DEBT_THRESHOLD), _iso(_now())))
                    try:
                        await ctx.bot.send_message(uid, "⛓️ بخاطر فرار مالیاتی، بردهٔ فرعون قبیله شدی!", parse_mode="HTML")
                    except Exception:
                        pass
        if days_over >= 20:
            u = await get_user(db, uid)
            if u:
                confisc = int((u.get("gold") or 0) * 0.5)
                await update_user(db, uid, gold=(u.get("gold") or 0) - confisc)
                await db.execute("UPDATE clans SET gold = COALESCE(gold,0) + ? WHERE id = ?", (confisc, clan_id))
                await db.execute("DELETE FROM clan_members WHERE clan_id = ? AND user_id = ?", (clan_id, uid))
                try:
                    await ctx.bot.send_message(uid, "🚫 بخاطر ۳۰ روز فرار مالیاتی: اخراج + ضبط ۵۰٪ اموال!", parse_mode="HTML")
                except Exception:
                    pass
    await db.commit()


# ==================== حقوق — تیک ۱۵ روزه ====================
async def gov_salary_tick(ctx):
    """بخش ۶: پرداخت حقوق هر ۱۵ روز — اولویت: فرعون ← دربار ← نجبا ← فرماندهان ← عوام"""
    try:
        db = await get_db()
        now = _now()
        # ═══ V199: نگهبانِ دوره — هر بوتِ بات این تیک را با first=1200 دوباره می‌چیند؛
        # بدونِ این نگهبان بعد از «هر ران» حقوق پرداخت می‌شد! مارکر در user_settings(0). ═══
        try:
            from datetime import datetime as _dt, timezone as _tz
            async with db.execute(
                    "SELECT value FROM user_settings WHERE user_id='0' AND key='gov_salary_last'") as _cur:
                _row = await _cur.fetchone()
            if _row:
                _last = _dt.fromisoformat(_row[0])
                if (_dt.now(_tz.utc) - _last).total_seconds() < 1296000 - 3600:
                    await db.close()
                    return
            await db.execute(
                "INSERT INTO user_settings (user_id,key,value) VALUES ('0','gov_salary_last',?) "
                "ON CONFLICT(user_id,key) DO UPDATE SET value=excluded.value",
                (_dt.now(_tz.utc).isoformat(),))
            await db.commit()
        except Exception as _ge:
            import logging; logging.getLogger(__name__).warning(f"salary guard: {_ge}")
        async with db.execute("SELECT id, name FROM clans") as cur:
            clans = await cur.fetchall()
        for c in clans:
            clan_id = c["id"]
            async with db.execute("SELECT COALESCE(gold,0) FROM clans WHERE id = ?", (clan_id,)) as cur:
                treasury = (await cur.fetchone())[0]
            async with db.execute(
                "SELECT user_id, gov_class, gov_position FROM clan_members WHERE clan_id = ?",
                (clan_id,)) as cur:
                members = await cur.fetchall()
            # مرتب‌سازی بر اساس اولویت
            prio = {"pharaoh": 0, "court": 1, "noble": 2, "commander": 3, "peasant": 4}
            members = sorted(members, key=lambda m: prio.get(m["gov_class"] or "peasant", 9))
            empty_treasury = True
            peasant_paid = 0
            peasant_total = 0
            peasant_amount_sum = 0
            for mem in members:
                uid, cls, pos = mem["user_id"], mem["gov_class"] or "peasant", mem["gov_position"]
                gm = dict(mem)
                amount, period, _ = await get_effective_salary(db, clan_id, gm)
                if cls == "pharaoh":
                    # ۱۵٪ کل تولید قبیله (خزانه به‌عنوان شاخص تولید)
                    amount = max(amount, int(treasury * 0.15)) if treasury > 0 else amount
                if cls == "peasant":
                    peasant_total += 1
                    peasant_amount_sum += amount
                paid = 0
                if treasury >= amount:
                    treasury -= amount
                    paid = amount
                    await db.execute("UPDATE clans SET gold = COALESCE(gold,0) - ? WHERE id = ?",
                                     (amount, clan_id))
                    await update_user(db, uid, gold=(await get_user(db, uid))["gold"] + amount)
                elif treasury > 0:
                    paid = treasury  # هرچی مانده
                    treasury = 0
                    await db.execute("UPDATE clans SET gold = 0 WHERE id = ?", (clan_id,))
                    await update_user(db, uid, gold=(await get_user(db, uid))["gold"] + paid)
                if paid > 0:
                    empty_treasury = False
                    if cls == "peasant":
                        peasant_paid += 1
                    await db.execute(
                        "INSERT INTO clan_salary_records (clan_id, user_id, amount, paid_at, period_start, period_end) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (clan_id, uid, paid, _iso(_now()), _iso(now - timedelta(days=period)), _iso(now)))
                    try:
                        await ctx.bot.send_message(uid,
                            f"💎 حقوق حکومتی پرداخت شد: {to_persian_num(paid)} طلا\n🏛️ خزانهٔ {esc(c['name'])}",
                            parse_mode="HTML")
                    except Exception:
                        pass
            # اثر حقوق بر رضایت (بخش ۶)
            if peasant_total > 0:
                avg = peasant_amount_sum / max(peasant_total, 1)
                if avg == 0:
                    await change_satisfaction(db, clan_id, -20)
                elif avg < 10000:
                    await change_satisfaction(db, clan_id, -10)
                elif avg > 100000:
                    await change_satisfaction(db, clan_id, +10)
                if peasant_paid == peasant_total:
                    await change_satisfaction(db, clan_id, +3)  # پرداخت سر وقت
            if empty_treasury and len(members) > 0:
                await change_satisfaction(db, clan_id, -10)  # خزانه خالی
            await db.commit()
        await db.close()
    except Exception as e:
        logger.error(f"gov_salary_tick error: {e}", exc_info=True)


# ==================== رضایت — تیک ساعتی (اثر طلایی/نگران) ====================
async def gov_satisfaction_tick(ctx):
    """بخش ۹: پایش ساعتی رضایت — اثر وضعیت‌ها روی تولید فرعون اینجا ثبت می‌شود"""
    try:
        db = await get_db()
        async with db.execute("SELECT clan_id, satisfaction FROM clan_satisfaction") as cur:
            rows = await cur.fetchall()
        for r in rows:
            sat = float(r["satisfaction"])
            # گرایش ملایم به ۵۰ — مردم فراموش می‌کنند ولی بخشش‌ها هم رنگ می‌بازند
            if sat > 50:
                await db.execute("UPDATE clan_satisfaction SET satisfaction = MAX(50, satisfaction - 0.5) WHERE clan_id = ?",
                                 (r["clan_id"],))
            elif sat < 50:
                await db.execute("UPDATE clan_satisfaction SET satisfaction = MIN(50, satisfaction + 0.25) WHERE clan_id = ?",
                                 (r["clan_id"],))
        await db.commit()
        await db.close()
    except Exception as e:
        logger.error(f"gov_satisfaction_tick error: {e}", exc_info=True)


# ==================== دادگاه ۳ سطحی — بخش ۱۲ ====================
def _court_level_label(lv):
    return {1: "⚖️ دادگاه کوچک (قاضی: فرمانده)", 2: "🏛️ دادگاه متوسط (قاضی: نجیب)",
            3: "👑 دادگاه بزرگ (قاضی: فرعون)"}.get(lv, "")


def _judge_classes(level):
    if level == 1:
        return ("commander",)
    if level == 2:
        return ("noble",)
    return ("pharaoh",)


def gov_court_kb():
    return KB([
        [IKB("🧾 شکایت جدید", "gov_court_file", COLOR_YELLOW),
         IKB("📂 پرونده‌های من", "gov_court_mine", COLOR_BLUE)],
        [IKB("🔨 قضاوت (قاضی‌ها)", "gov_court_judgelist", COLOR_RED)],
        [IKB("🔙", "gov_menu", COLOR_BLUE)],
    ])


async def gov_court(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        await safe_edit_or_reply(q, "🚫 عضو قبیله نیستی!", back_button("clan_info"))
        return
    txt = (
        "⚖️ <b>دادگاه سلسله‌مراتبی</b>\n\n"
        "🥉 <b>سطح ۱</b> — قاضی: فرمانده | تا ۵۰K طلا یا ۲۴ ساعت محدودیت\n"
        "🥈 <b>سطح ۲</b> — قاضی: نجیب | تا ۲۰۰K طلا یا ۷ روز تبعید\n"
        "🥇 <b>سطح ۳</b> — قاضی: فرعون | حذف از قبیله یا بردهداری\n\n"
        "📌 جرائم: دزدی از عوام +۳۰٪ | از نجیب +۵۰٪ | از خزانه +۱۰۰٪ | "
        "فرار مالیاتی +۵۰٪ | حمله به مقام +۱۰۰٪ | خیانت ضبط ۵۰٪\n\n"
        "👑 فرعون می‌تواند حکم را «کاهش» دهد ولی نه «افزایش»."
    )
    await safe_edit_or_reply(q, txt, gov_court_kb())


async def gov_court_file(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    rows = []
    for key, (name, fine_p, jail_h, level) in COURT_CHARGES.items():
        rows.append([IKB(f"{name} (سطح {to_persian_num(level)})", f"gov_court_charge_{key}", COLOR_YELLOW)])
    rows.append([IKB("🔙", "gov_court", COLOR_BLUE)])
    await safe_edit_or_reply(q, "🧾 <b>انتخاب جرم متهم:</b>\n\nکدام جرم را گزارش می‌کنی؟", KB(rows))


async def gov_court_charge(update, ctx, db, charge_key):
    """شکایت: کاربر باید آیدی عددی متهم را در پاسخ به پیام بات بنویسد"""
    from handlers.common import ask_for_input
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    if charge_key not in COURT_CHARGES:
        await q.answer("❌ جرم نامعتبر!", show_alert=True)
        return
    await ask_for_input(
        update, ctx,
        f"⚖️ <b>شکایت: {COURT_CHARGES[charge_key][0]}</b>\n\n"
        "🆔 <b>آیدی عددی متهم</b> را بفرست:\n"
        "(آیدی تلگرامی عددی، مثال: <code>123456789</code>)",
        action=f"gov_court_accused_{charge_key}")


async def gov_court_accused_received(update, ctx, op, text):
    """دریافت آیدی متهم → ثبت پرونده"""
    user = update.effective_user
    db = await get_db()
    try:
        accused = int(_fa2en(text).strip())
        clan, m = await get_user_clan(db, user.id)
        if not clan:
            await update.message.reply_text("🚫 عضو قبیله نیستی!")
            return True
        acc_m = await get_gov_member(db, clan["id"], accused)
        if not acc_m:
            await update.message.reply_text("🚫 این کاربر عضو قبیله شما نیست!")
            return True
        charge_key = (op.get("action") or "").replace("gov_court_accused_", "")
        name, fine_p, jail_h, level = COURT_CHARGES.get(charge_key, ("مجهول", 30, 0, 1))
        acc_user = await get_user(db, accused)
        await db.execute(
            "INSERT INTO clan_courts (clan_id, court_type, accuser_id, accused_id, charge, status, opened_at) "
            "VALUES (?, ?, ?, ?, ?, 'open', ?)",
            (clan["id"], f"level{level}", user.id, accused, charge_key, _iso(_now())))
        await db.commit()
        await update.message.reply_text(
            f"✅ <b>پرونده ثبت شد!</b>\n\n"
            f"⚖️ سطح: {_court_level_label(level)}\n"
            f"👤 متهم: {esc((acc_user or {}).get('first_name') or accused)}\n"
            f"📋 جرم: {name}\n\n"
            f"⏳ منتظر قضاوت بمان — قاضی‌ها از منوی «قضاوت» می‌رسند.",
            parse_mode="HTML")
        # اطلاع به قاضی‌ها (فرعون)
        try:
            leader = clan.get("leader_id")
            if leader:
                await ctx.bot.send_message(leader,
                    f"⚖️ پرونده جدید در دادگاه {esc(clan.get('name') or '')}!\n"
                    f"👤 متهم: <code>{to_persian_num(accused)}</code>\n"
                    f"📋 جرم: {name}\n\nاز منوی حکومت ← دادگاه ← قضاوت",
                    parse_mode="HTML")
        except Exception:
            pass
        return True
    except ValueError:
        await update.message.reply_text("❌ آیدی باید عدد باشد! مثل: 123456789")
        return True
    except Exception as e:
        logger.error(f"court_accused error: {e}", exc_info=True)
        return False
    finally:
        await db.close()


async def gov_court_mine(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    async with db.execute(
        "SELECT id, charge, status, verdict, punishment_type, punishment_amount, accused_id, accuser_id "
        "FROM clan_courts WHERE clan_id = ? AND (accuser_id = ? OR accused_id = ?) ORDER BY id DESC LIMIT 10",
        (clan["id"], user.id, user.id)) as cur:
        rows = await cur.fetchall()
    txt = "📂 <b>پرونده‌های مرتبط با من</b>\n\n"
    if not rows:
        txt += "🈳 هیچ پرونده‌ای نداری. آفرین!"
    for r in rows:
        cname = COURT_CHARGES.get(r["charge"], ("?",))[0]
        role = "شاکی" if r["accuser_id"] == user.id else "متهم"
        st = {"open": "⏳ باز", "closed": "✅ مختومه", "verdict": "🔨 حکم صادر شد"}.get(r["status"], r["status"])
        txt += f"• {cname} — {role} — {st}\n"
        if r["verdict"]:
            txt += f"  📜 حکم: {esc(r['verdict'])}\n"
    await safe_edit_or_reply(q, txt, KB([[IKB("🔙", "gov_court", COLOR_BLUE)]]))


async def gov_court_judgelist(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    cls = member_class(gm)
    can_judge = cls in ("commander", "noble") or is_gov_pharaoh(clan, gm)
    if not can_judge:
        await q.answer("⚖️ فقط فرماندهان/نجبا/فرعون قاضی‌اند!", show_alert=True)
        return
    async with db.execute(
        "SELECT id, charge, court_type, accuser_id, accused_id, opened_at FROM clan_courts "
        "WHERE clan_id = ? AND status = 'open' ORDER BY id DESC LIMIT 10", (clan["id"],)) as cur:
        cases = await cur.fetchall()
    if not cases:
        await safe_edit_or_reply(q, "🈳 پروندهٔ بازی نیست.", KB([[IKB("🔙", "gov_court", COLOR_BLUE)]]))
        return
    rows = []
    txt = "🔨 <b>پرونده‌های در انتظار قضاوت</b>\n\n"
    for c in cases:
        name = COURT_CHARGES.get(c["charge"], ("?",))[0]
        acc_user = await get_user(db, c["accused_id"])
        aname = (acc_user or {}).get("first_name") or str(c["accused_id"])
        txt += f"• #{to_persian_num(c['id'])} — {name} — متهم: {esc(aname)}\n"
        rows.append([IKB(f"⚖️ قضاوت #{to_persian_num(c['id'])}", f"gov_court_judge_{c['id']}", COLOR_YELLOW)])
    rows.append([IKB("🔙", "gov_court", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


async def gov_court_judge(update, ctx, db, case_id):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    cls = member_class(gm)
    is_ph = is_gov_pharaoh(clan, gm)
    async with db.execute("SELECT * FROM clan_courts WHERE id = ? AND clan_id = ?", (case_id, clan["id"])) as cur:
        case_row = await cur.fetchone()
    if not case_row:
        await q.answer("❌ پرونده پیدا نشد!", show_alert=True)
        return
    cols = [d[0] for d in cur.description]
    case = dict(zip(cols, case_row))
    level = int(str(case["court_type"]).replace("level", "") or 1)
    allowed = (cls in _judge_classes(level)) or is_ph
    if not allowed:
        await q.answer(f"⚖️ این پرونده سطح {to_persian_num(level)} است — قاضی‌اش شامل تو نمی‌شود!", show_alert=True)
        return
    if case["status"] != "open":
        await q.answer("✅ این پرونده مختومه شده!", show_alert=True)
        return
    charge_key = case["charge"]
    name, fine_p, jail_h, _ = COURT_CHARGES.get(charge_key, ("مجهول", 30, 0, 1))
    acc_user = await get_user(db, case["accused_id"])
    wealth = wealth_of(acc_user or {})
    base_fine = int(wealth * fine_p / 100)
    txt = (
        f"⚖️ <b>قضاوت پرونده #{to_persian_num(case_id)}</b>\n\n"
        f"📋 جرم: <b>{name}</b>\n"
        f"👤 متهم: {esc((acc_user or {}).get('first_name') or case['accused_id'])}\n"
        f"💰 جریمه پیشنهادی: {to_persian_num(base_fine)} طلا ({to_persian_num(fine_p)}٪ ثروت)\n"
        f"⛓️ حبس/تبعید پیشنهادی: {to_persian_num(jail_h // 24)} روز\n\n"
        f"👑 فرعون: کاهش مجاز است، افزایش ممنوع!"
    )
    rows = [
        [IKB(f"💰 جریمه {to_persian_num(base_fine)} طلا", f"gov_court_verdict_{case_id}_fine", COLOR_RED)],
    ]
    if jail_h > 0:
        rows.append([IKB(f"⛓️ تبعید {to_persian_num(jail_h // 24)} روز", f"gov_court_verdict_{case_id}_exile", COLOR_RED)])
    rows.append([IKB("✅ تبرئه", f"gov_court_verdict_{case_id}_innocent", COLOR_GREEN)])
    if is_ph:
        rows.append([IKB("👑 کاهش نصف جریمه", f"gov_court_verdict_{case_id}_reduce", COLOR_YELLOW)])
        if level == 3:
            rows.append([IKB("💀 بردهداری دائمی", f"gov_court_verdict_{case_id}_enslave", COLOR_RED),
                         IKB("🚫 حذف از قبیله", f"gov_court_verdict_{case_id}_kick", COLOR_RED)])
    rows.append([IKB("🔙", "gov_court_judgelist", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


async def gov_court_verdict(update, ctx, db, case_id, kind):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    cls = member_class(gm)
    is_ph = is_gov_pharaoh(clan, gm)
    async with db.execute("SELECT * FROM clan_courts WHERE id = ? AND clan_id = ? AND status = 'open'",
                          (case_id, clan["id"])) as cur:
        case_row = await cur.fetchone()
    if not case_row:
        await q.answer("❌ پرونده بازی نیست!", show_alert=True)
        return
    cols = [d[0] for d in cur.description]
    case = dict(zip(cols, case_row))
    level = int(str(case["court_type"]).replace("level", "") or 1)
    allowed = (cls in _judge_classes(level)) or is_ph
    if not allowed:
        await q.answer("⚖️ قاضی این پرونده تو نیستی!", show_alert=True)
        return
    charge_key = case["charge"]
    name, fine_p, jail_h, _ = COURT_CHARGES.get(charge_key, ("مجرم", 30, 0, 1))
    accused_id = case["accused_id"]
    acc_user = await get_user(db, accused_id)
    wealth = wealth_of(acc_user or {})
    base_fine = int(wealth * fine_p / 100)
    verdict_txt, pun_type, pun_amount = "", None, 0
    if kind == "fine":
        pun_type, pun_amount = "fine", base_fine
        verdict_txt = f"جریمه {to_persian_num(base_fine)} طلا"
    elif kind == "reduce":
        pun_type, pun_amount = "fine", base_fine // 2
        verdict_txt = f"کاهش حکم: جریمه {to_persian_num(base_fine // 2)} طلا (فرعون)"
    elif kind == "exile":
        pun_type, pun_amount = "exile", jail_h
        verdict_txt = f"تبعید {to_persian_num(jail_h // 24)} روز از بازی"
    elif kind == "innocent":
        pun_type, pun_amount = "none", 0
        verdict_txt = "تبرئه کامل"
        await change_satisfaction(db, clan["id"], +5)  # عفو زندانی +۵
    elif kind == "enslave":
        pun_type, pun_amount = "enslave", max(SLAVERY_DEBT_THRESHOLD, base_fine)
        verdict_txt = "بردهداری دائمی"
    elif kind == "kick":
        pun_type, pun_amount = "kick", 0
        verdict_txt = "حذف از قبیله"
    # اجرای حکم
    if pun_type == "fine" and pun_amount > 0:
        await update_user(db, accused_id, gold=max(0, (acc_user or {}).get("gold", 0) - pun_amount))
        await db.execute("UPDATE clans SET gold = COALESCE(gold,0) + ? WHERE id = ?", (pun_amount, clan["id"]))
    elif pun_type == "exile":
        jail_until = _iso(_now() + timedelta(hours=pun_amount))
        await update_user(db, accused_id, is_jailed=1, jail_until=jail_until)
    elif pun_type == "enslave":
        await db.execute(
            "INSERT OR IGNORE INTO clan_slavery (clan_id, slave_id, master_id, debt_amount, started_at, status) "
            "VALUES (?, ?, ?, ?, ?, 'active')",
            (clan["id"], accused_id, clan.get("leader_id"), pun_amount, _iso(_now())))
    elif pun_type == "kick":
        await db.execute("DELETE FROM clan_members WHERE clan_id = ? AND user_id = ?", (clan["id"], accused_id))
    await db.execute(
        "UPDATE clan_courts SET status = 'verdict', verdict = ?, punishment_type = ?, punishment_amount = ?, "
        "judge_id = ?, closed_at = ? WHERE id = ?",
        (verdict_txt, pun_type or "none", pun_amount, user.id, _iso(_now()), case_id))
    await db.commit()
    if is_ph:
        await log_pharaoh_action(db, clan["id"], user.id, "court_verdict",
                                 target_user_id=accused_id, details=f"case={case_id} {verdict_txt}")
    # حفاظت از گزارش‌دهنده (بخش ۱۹.۴): اگه متهم، شاکی رو گزارش کرده بود و حالا رهبر انتقام گرفت
    if is_ph and pun_type in ("fine", "exile", "enslave", "kick"):
        await _check_revenge(ctx, db, clan, user.id, case["accuser_id"])
    try:
        await ctx.bot.send_message(accused_id,
            f"⚖️ <b>حکم دادگاه!</b>\n\n📋 جرم: {name}\n📜 حکم: {verdict_txt}\n🏛️ قبیله: {esc(clan.get('name') or '')}",
            parse_mode="HTML")
    except Exception:
        pass
    await q.answer(f"🔨 حکم ثبت شد: {verdict_txt}", show_alert=True)
    await gov_court_judgelist(update, ctx, db)


async def _check_revenge(ctx, db, clan, leader_id, reporter_id):
    """اگر رهبر به کسی که قبلاً او را گزارش کرده حکم بزند → جریمه ۲۰۰K (بخش ۱۹.۴)"""
    async with db.execute(
        "SELECT id FROM clan_people_reports WHERE clan_id = ? AND reporter_id = ? AND reported_at > ?",
        (clan["id"], reporter_id, _iso(_now() - timedelta(days=30)))) as cur:
        row = await cur.fetchone()
    if row:
        lu = await get_user(db, leader_id)
        fine = min(200000, lu.get("gold", 0) if lu else 0)
        if lu:
            await update_user(db, leader_id, gold=lu["gold"] - fine)
        await db.execute("UPDATE clans SET gold = COALESCE(gold,0) + ? WHERE id = ?", (fine, clan["id"]))
        await db.commit()
        await db.execute(
            "INSERT INTO clan_admin_actions (clan_id, admin_id, action_type, target_user_id, reason, details, performed_at) "
            "VALUES (?, ?, 'revenge_penalty', ?, 'انتقام از گزارش‌دهنده', ?, ?)",
            (clan["id"], 0, leader_id, f"fine={fine}", _iso(_now())))
        await db.commit()
        try:
            await ctx.bot.send_message(leader_id,
                "🚨 <b>انتقام از گزارش‌دهنده شناسایی شد!</b>\n"
                f"💸 جریمه: {to_persian_num(fine)} طلا — تکرار یعنی عزل!",
                parse_mode="HTML")
        except Exception:
            pass


# ==================== رشوه — بخش ۱۳ ====================
async def gov_bribe(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    async with db.execute(
        "SELECT user_id, gov_class, gov_position FROM clan_members WHERE clan_id = ? AND user_id != ?",
        (clan["id"], user.id)) as cur:
        officials = await cur.fetchall()
    rows = []
    txt = (
        "💸 <b>سیستم رشوه و فساد</b>\n\n"
        "| مقام | سقف | ریسک لو رفتن |\n"
        "| 🎖️ فرمانده | ۵۰K | ۱۰٪ |\n"
        "| 💠 نجیب | ۱۰۰K | ۲۰٪ |\n"
        "| 💰 خزانه‌دار | ۲۰۰K | ۲۵٪ |\n"
        "| 🏛️ دربار | ۵۰۰K | ۴۰٪ |\n"
        "| 👑 فرعون | نامحدود | ۰٪ |\n\n"
        "⚠️ بعد از ۳ رشوه در ۳۰ روز → ریسک ×۱۰!\n"
        "اگه لو بری: ضبط + جریمه ۱۰۰٪ + عزل مقام!\n\n"
        "🎭 به چه مقامی رشوه می‌دهی؟"
    )
    for o in officials[:20]:
        label = class_label(dict(o))
        rows.append([IKB(f"{label}", f"gov_bribe_to_{o['user_id']}", COLOR_RED)])
    rows.append([IKB("🔙", "gov_menu", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


async def gov_bribe_to(update, ctx, db, taker_id):
    from handlers.common import ask_for_input
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    gm2 = await get_gov_member(db, clan["id"], taker_id)
    await ask_for_input(
        update, ctx,
        f"💸 <b>رشوه به {class_label(gm2)}</b>\n\n"
        f"💰 <b>مبلغ (طلا)</b> را بفرست:\n"
        f"(سقف مجاز: {to_persian_num(BRIBE_LIMITS.get(member_class(gm2), (50000, 0.1))[0] or 1000000)})",
        action=f"gov_bribe_amt_{taker_id}")


async def gov_bribe_amount(update, ctx, op, text):
    user = update.effective_user
    db = await get_db()
    try:
        taker_id = int((op.get("action") or "").replace("gov_bribe_amt_", ""))
        amount = _parse_amount(text)
        if not amount or amount <= 0:
            await update.message.reply_text("❌ عدد نامعتبر!")
            return True
        clan, m = await get_user_clan(db, user.id)
        if not clan:
            return True
        giver = await get_user(db, user.id)
        taker_m = await get_gov_member(db, clan["id"], taker_id)
        if not taker_m:
            await update.message.reply_text("🚫 مقام موردنظر عضو قبیله نیست!")
            return True
        taker_cls = member_class(taker_m)
        limit, risk = BRIBE_LIMITS.get(taker_cls, (50000, 0.10))
        if taker_cls == "pharaoh":
            limit, risk = None, 0.0
        if limit is not None and amount > limit:
            await update.message.reply_text(f"🚫 سقف رشوه برای {class_label(taker_m)}: {to_persian_num(limit)} طلا")
            return True
        if (giver.get("gold") or 0) < amount:
            await update.message.reply_text("🪙 پول کافی نداری! رشوه با پول هوا نمی‌شود 😏")
            return True
        # شمارش رشوه‌های ۳۰ روز اخیر گیرنده → ریسک ×۱۰
        async with db.execute(
            "SELECT COUNT(*) FROM clan_bribes WHERE taker_id = ? AND given_at > ?",
            (taker_id, _iso(_now() - timedelta(days=30)))) as cur:
            recent = (await cur.fetchone())[0]
        eff_risk = risk * (10 if recent >= 3 else 1)
        detected = random.random() < eff_risk
        # انتقال پول
        await update_user(db, user.id, gold=giver["gold"] - amount)
        taker_user = await get_user(db, taker_id)
        await update_user(db, taker_id, gold=(taker_user.get("gold") or 0) + amount)
        await db.execute(
            "INSERT INTO clan_bribes (clan_id, giver_id, taker_id, amount, bribe_type, given_at, detected) "
            "VALUES (?, ?, ?, ?, 'bribe', ?, ?)",
            (clan["id"], user.id, taker_id, amount, _iso(_now()), 1 if detected else 0))
        await db.commit()
        if detected and taker_cls != "pharaoh":
            # لو رفتن: ضبط + جریمه ۱۰۰٪ + عزل مقام
            taker_user = await get_user(db, taker_id)
            confisc = (taker_user.get("gold") or 0)
            await update_user(db, taker_id, gold=0)
            await db.execute("UPDATE clans SET gold = COALESCE(gold,0) + ? WHERE id = ?", (confisc, clan["id"]))
            await db.execute(
                "UPDATE clan_members SET gov_position = NULL, gov_class = 'peasant' WHERE clan_id = ? AND user_id = ?",
                (clan["id"], taker_id))
            await db.commit()
            await update.message.reply_text(
                "🚨 <b>رشوه لو رفت!</b>\n\n"
                f"👁️ چشم فرعون دید! مقام {esc(class_label(taker_m))} عزل شد،\n"
                f"ضبط کامل اموال ({to_persian_num(confisc)} طلا) به خزانه!",
                parse_mode="HTML")
            try:
                await ctx.bot.send_message(taker_id, "🚨 رشوه‌ات لو رفت! عزل + ضبط اموال شدی.", parse_mode="HTML")
            except Exception:
                pass
            # ثبت در چشم فرعون
            await db.execute(
                "INSERT INTO clan_eye_reports (clan_id, report_type, target_user_id, content, created_at) "
                "VALUES (?, 'bribe_detected', ?, ?, ?)",
                (clan["id"], taker_id, f"رشوه {amount} لو رفت", _iso(_now())))
            await db.commit()
        else:
            await update.message.reply_text(
                f"🤫 <b>رشوه در کمال خفیا پرداخت شد!</b>\n\n"
                f"💰 {to_persian_num(amount)} طلا به {esc(class_label(taker_m))}\n"
                + ("👑 فرعون هرگز لو نمی‌رود." if taker_cls == "pharaoh"
                   else f"🎲 ریسک لو رفتن این بار: {to_persian_num(int(eff_risk * 100))}٪ — این بار نرفت!"),
                parse_mode="HTML")
        return True
    except Exception as e:
        logger.error(f"bribe_amount error: {e}", exc_info=True)
        return False
    finally:
        await db.close()


# ==================== بردگی — بخش ۱۴ ====================
async def gov_slavery_view(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    async with db.execute(
        "SELECT id, slave_id, master_id, debt_amount, started_at FROM clan_slavery "
        "WHERE clan_id = ? AND status = 'active' ORDER BY id DESC LIMIT 15", (clan["id"],)) as cur:
        slaves = await cur.fetchall()
    txt = (
        "⛓️ <b>بردگی بدهکاران</b>\n\n"
        "📌 شرط برده شدن: بدهی بالای ۵۰۰K طلا (مالیات/دادگاه)\n"
        "💸 ۸۰٪ درآمد برده (پاداش روزانه) به ارباب می‌رسد\n"
        "🚫 برده: حق رأی، ازدواج و خروج ندارد\n"
        "👑 سقف: نجیب ۳ برده | فرعون ۱۰ برده\n\n"
    )
    if not slaves:
        txt += "🈳 فعلاً هیچ برده‌ای در قبیله نیست. همه آزادند!\n"
    for s in slaves:
        su = await get_user(db, s["slave_id"])
        sname = (su or {}).get("first_name") or str(s["slave_id"])
        txt += f"• ⛓️ {esc(sname)} → ارباب <code>{to_persian_num(s['master_id'])}</code> | بدهی: {to_persian_num(s['debt_amount'])}\n"
    rows = [[IKB("🔙", "gov_menu", COLOR_BLUE)]]
    await safe_edit_or_reply(q, txt, KB(rows))


async def gov_slave_freedom_price(db, slave_row):
    """آزادی: پرداخت بدهی + ۲۰٪"""
    return int(slave_row["debt_amount"] * 1.2)


# ==================== کودتا — بخش ۱۰ ====================
async def gov_coup(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    is_ph = is_gov_pharaoh(clan, gm)
    sat = await get_satisfaction(db, clan["id"])
    async with db.execute(
        "SELECT * FROM clan_coups WHERE clan_id = ? AND status = 'voting' ORDER BY id DESC LIMIT 1",
        (clan["id"],)) as cur:
        active_coup_row = await cur.fetchone()
    txt = "💥 <b>کودتای دموکراتیک</b>\n\n"
    rows = []
    if active_coup_row:
        cols = [d[0] for d in cur.description] if False else ["id", "clan_id", "initiator_id", "started_at", "ends_at",
                                                              "status", "votes_for", "votes_against",
                                                              "old_pharaoh_id", "new_pharaoh_id"]
        coup = dict(zip(cols, active_coup_row))
        ends = datetime.fromisoformat(coup["ends_at"])
        hours_left = max(0, int((ends - _now()).total_seconds() // 3600))
        total_w = coup["votes_for"] + coup["votes_against"]
        pct = (coup["votes_for"] / total_w * 100) if total_w > 0 else 0
        txt += (
            f"🗳️ <b>رأی‌گیری کودتا فعال است!</b>\n\n"
            f"⏰ {to_persian_num(hours_left)} ساعت باقی مانده\n"
            f"⚔️ موافق (وزنی): {to_persian_num(int(coup['votes_for']))}\n"
            f"🛡️ مخالف (وزنی): {to_persian_num(int(coup['votes_against']))}\n"
            f"📊 درصد موافق: {to_persian_num(int(pct))}٪ (عبور: {to_persian_num(int(_coup_pass_percent(db, coup['id']) if False else COUP_PASS_PERCENT))}٪)\n\n"
            f"🧮 وزن رأی: دربار ۵ | نجبا ۳ | فرماندهان ۲ | عوام ۱"
        )
        # رأی
        if not is_ph:
            rows.append([IKB("✅ موافق کودتا", f"gov_coup_vote_{coup['id']}_1", COLOR_RED),
                         IKB("🛡️ مخالفم", f"gov_coup_vote_{coup['id']}_0", COLOR_GREEN)])
        else:
            txt += "\n\n👑 فرعون: تو می‌توانی رهبر کودتا را اعدام کنی (اعتبار می‌رود و عبور به ۴۵٪ می‌رسد!)"
            rows.append([IKB("💀 اعدام رهبر کودتا", f"gov_coup_execute_{coup['id']}", COLOR_RED)])
        rows.append([IKB("🔄 بروزرسانی", "gov_coup", COLOR_BLUE)])
    else:
        can_start = member_class(gm) in ("noble", "court")
        txt += (
            f"😊 رضایت فعلی: {to_persian_num(int(sat))}٪\n\n"
            "📌 <b>شرایط شروع کودتا:</b>\n"
            "• رضایت زیر ۲۵٪\n"
            "• شروع توسط نجیب یا درباری\n"
            "• ۴۸ ساعت رأی‌گیری وزنی\n"
            "• ۷۰٪ موافق = موفق؛ فرعون تبعید + ضبط ۵۰٪\n"
            "• رهبر کودتا → فرعون جدید!\n\n"
            "😈 نکتهٔ ظالمانه: فرعون می‌تواند رهبر کودتا را قبل از رأی اعدام کند؛"
            " ولی عبور از ۷۰٪ به ۴۵٪ می‌رسد!"
        )
        if not can_start:
            txt += "\n\n🚫 فقط نجیب یا درباری می‌تواند رأی‌گیری کودتا را شروع کند."
        elif sat >= COUP_MIN_SATISFACTION:
            txt += f"\n\n😌 رضایت بالای {to_persian_num(COUP_MIN_SATISFACTION)}٪ است — مردم راضی‌اند!"
        else:
            rows.append([IKB("🔥 شروع رأی‌گیری کودتا", "gov_coup_start", COLOR_RED)])
    rows.append([IKB("🔙", "gov_menu", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


def _coup_pass_percent(db, coup_id):
    """اگر فرعون رهبر کودتا را اعدام کرده، عبور ۴۵٪ است (اعتبار رفته = موفقیت ۲ برابر)"""
    return COUP_PASS_PERCENT


async def gov_coup_start(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if member_class(gm) not in ("noble", "court"):
        await q.answer("🚫 فقط نجیب یا درباری!", show_alert=True)
        return
    sat = await get_satisfaction(db, clan["id"])
    if sat >= COUP_MIN_SATISFACTION:
        await q.answer(f"😌 رضایت {to_persian_num(int(sat))}٪ — شرایط کودتا فراهم نیست!", show_alert=True)
        return
    async with db.execute("SELECT 1 FROM clan_coups WHERE clan_id = ? AND status = 'voting'", (clan["id"],)) as cur:
        if await cur.fetchone():
            await q.answer("⚡ کودتای فعالی جریان دارد!", show_alert=True)
            return
    await db.execute(
        "INSERT INTO clan_coups (clan_id, initiator_id, started_at, ends_at, status, old_pharaoh_id) "
        "VALUES (?, ?, ?, ?, 'voting', ?)",
        (clan["id"], user.id, _iso(_now()), _iso(_now() + timedelta(hours=COUP_HOURS)), clan.get("leader_id")))
    await db.commit()
    await announce_clan(ctx, db, clan,
        "═══ 💥  رأی‌گیری کودتا!  💥 ═══\n\n"
        f"🔥 تاج‌وتخت فرعون لرزید! رهبر کودتا: {esc((await get_user(db, user.id))['first_name'] or '')}\n"
        "⏰ ۴۸ ساعت رأی‌گیری وزنی — از منوی حکومت ← کودتا رأی بده!",
        KB([[IKB("🏛️ منوی حکومت", "gov_menu", COLOR_YELLOW)]]))
    await q.answer("🔥 کودتا آغاز شد!", show_alert=True)


async def gov_coup_vote(update, ctx, db, coup_id, vote):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if is_gov_pharaoh(clan, gm):
        await q.answer("👑 فرعون در کودتا رأی نمی‌دهد — وتو مطلق دارد!", show_alert=True)
        return
    if await is_vote_suspended(db, clan["id"], user.id):
        await q.answer("🚫 حق رأی تو موقتاً قطع است!", show_alert=True)
        return
    # برده رأی ندارد (بخش ۱۴)
    async with db.execute("SELECT 1 FROM clan_slavery WHERE slave_id = ? AND status = 'active'", (user.id,)) as cur:
        if await cur.fetchone():
            await q.answer("⛓️ برده حق رأی ندارد!", show_alert=True)
            return
    async with db.execute("SELECT * FROM clan_coups WHERE id = ? AND status = 'voting'", (coup_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        await q.answer("⏰ زمان کودتا تمام شد!", show_alert=True)
        return
    cols = ["id", "clan_id", "initiator_id", "started_at", "ends_at", "status",
            "votes_for", "votes_against", "old_pharaoh_id", "new_pharaoh_id"]
    coup = dict(zip(cols, row))
    ends = datetime.fromisoformat(coup["ends_at"])
    if _now() > ends:
        await db.execute("UPDATE clan_coups SET status = 'failed' WHERE id = ?", (coup_id,))
        await db.commit()
        await q.answer("⏰ رأی‌گیری تمام شد!", show_alert=True)
        return
    # اگه رأی‌دهنده وسط کودتا از قبیله خارج بشه رأیش باطل — اینجا عضو هست پس معتبر
    weight = COUP_VOTE_WEIGHT.get(member_class(gm), 1.0)
    await db.execute(
        "INSERT INTO clan_coup_votes (coup_id, user_id, vote, vote_weight, voted_at) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(coup_id, user_id) DO NOTHING",
        (coup_id, user.id, vote, weight, _iso(_now())))
    # بازمحاسبهٔ زنده (شامل باطل‌سازی رأی خروجی‌ها)
    vf, va = await _recount_coup(db, coup_id, clan["id"])
    await db.commit()
    await q.answer("🗳️ رأیت ثبت شد!", show_alert=False)
    if vote:
        await change_loyalty(db, clan["id"], user.id, -1)
    else:
        await change_loyalty(db, clan["id"], user.id, +1)
    await gov_coup(update, ctx, db)


async def _recount_coup(db, coup_id, clan_id):
    """بازمحاسبهٔ وزنی رأی‌ها — رأی کسانی که از قبیله رفته‌اند باطل می‌شود"""
    async with db.execute(
        "SELECT v.user_id, v.vote, v.vote_weight FROM clan_coup_votes v "
        "JOIN clan_members cm ON cm.clan_id = ? AND cm.user_id = v.user_id "
        "WHERE v.coup_id = ?", (str(clan_id), coup_id)) as cur:
        rows = await cur.fetchall()
    vf = sum(r["vote_weight"] for r in rows if r["vote"])
    va = sum(r["vote_weight"] for r in rows if not r["vote"])
    await db.execute("UPDATE clan_coups SET votes_for = ?, votes_against = ? WHERE id = ?",
                     (vf, va, coup_id))
    return vf, va


async def gov_coup_execute(update, ctx, db, coup_id):
    """فرعون: اعدام رهبر کودتا → عبور از ۷۰٪ به ۴۵٪ (احتمال موفقیت ۲ برابر)"""
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if not is_gov_pharaoh(clan, gm):
        await q.answer("👑 فقط فرعون!", show_alert=True)
        return
    async with db.execute("SELECT initiator_id FROM clan_coups WHERE id = ? AND status = 'voting'", (coup_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        await q.answer("⏰ کودتایی در جریان نیست!", show_alert=True)
        return
    leader_cb = row["initiator_id"]
    # اعدام = اخراج از قبیله + ضبط ۵۰٪
    iu = await get_user(db, leader_cb)
    if iu:
        confisc = int((iu.get("gold") or 0) * 0.5)
        await update_user(db, leader_cb, gold=iu["gold"] - confisc)
        await db.execute("UPDATE clans SET gold = COALESCE(gold,0) + ? WHERE id = ?", (confisc, clan["id"]))
    await db.execute("DELETE FROM clan_members WHERE clan_id = ? AND user_id = ?", (clan["id"], leader_cb))
    await db.execute("UPDATE clan_coups SET status = 'leader_executed' WHERE id = ?", (coup_id,))
    await db.commit()
    await log_pharaoh_action(db, clan["id"], user.id, "coup_leader_executed",
                             target_user_id=leader_cb, details="coup pass threshold now 45%")
    await announce_clan(ctx, db, clan,
        "💀 <b>رهبر کودتا اعدام شد!</b>\n\n"
        "👑 فرعون خشمگین شد و رهبر شورش را از قبیله راند.\n"
        "⚠️ اما اعتبار تاج لرزید: عبور کودتای بعدی از <b>۴۵٪</b>!",
        KB([[IKB("🏛️ منوی حکومت", "gov_menu", COLOR_YELLOW)]]))
    await q.answer("💀 اعدام شد — کودتای بعدی با ۴۵٪ می‌گذرد!", show_alert=True)


async def gov_coup_check_tick(ctx):
    """بخش ۱۰: پایان رأی‌گیری کودتا و اجرای نتیجه"""
    try:
        db = await get_db()
        now = _now()
        async with db.execute("SELECT * FROM clan_coups WHERE status = 'voting'") as cur:
            coups = await cur.fetchall()
        cols = ["id", "clan_id", "initiator_id", "started_at", "ends_at", "status",
                "votes_for", "votes_against", "old_pharaoh_id", "new_pharaoh_id"]
        for row in coups:
            coup = dict(zip(cols, row))
            ends = datetime.fromisoformat(coup["ends_at"])
            if now < ends:
                continue
            clan = await get_clan_by_id(db, coup["clan_id"])
            if not clan:
                await db.execute("UPDATE clan_coups SET status = 'cancelled' WHERE id = ?", (coup["id"],))
                continue
            # فرعون استعفا/حذف شده وسط کودتا → لغو (بخش ۲۴ بند ۷)
            if coup["old_pharaoh_id"] != clan.get("leader_id"):
                await db.execute("UPDATE clan_coups SET status = 'cancelled' WHERE id = ?", (coup["id"],))
                await db.commit()
                continue
            vf, va = await _recount_coup(db, coup["id"], coup["clan_id"])
            total = vf + va
            pct = (vf / total * 100) if total > 0 else 0
            # اگر فرعون قبلاً رهبر کودتا را اعدام کرده بود → عبور ۴۵٪
            threshold = COUP_PASS_PERCENT
            async with db.execute(
                "SELECT 1 FROM clan_pharaoh_actions WHERE clan_id = ? AND pharaoh_id = ? AND action_type = 'coup_leader_executed'",
                (coup["clan_id"], coup["old_pharaoh_id"])) as cur:
                if await cur.fetchone():
                    threshold = 45.0
            if pct >= threshold and total > 0:
                # موفق! فرعون تبعید دائمی + ضبط ۵۰٪؛ رهبر کودتا فرعون جدید
                old_ph = coup["old_pharaoh_id"]
                ou = await get_user(db, old_ph)
                if ou:
                    confisc = int((ou.get("gold") or 0) * 0.5)
                    await update_user(db, old_ph, gold=ou["gold"] - confisc)
                    await db.execute("UPDATE clans SET gold = COALESCE(gold,0) + ? WHERE id = ?",
                                     (confisc, coup["clan_id"]))
                await db.execute("DELETE FROM clan_members WHERE clan_id = ? AND user_id = ?",
                                 (coup["clan_id"], old_ph))
                await db.execute(
                    "UPDATE clan_members SET gov_class = 'pharaoh', gov_position = NULL WHERE clan_id = ? AND user_id = ?",
                    (coup["clan_id"], coup["initiator_id"]))
                await db.execute(
                    "UPDATE clan_members SET gov_class = 'peasant', gov_position = NULL WHERE clan_id = ? AND user_id = ? AND gov_class = 'pharaoh'",
                    (coup["clan_id"], old_ph))
                await db.execute("UPDATE clans SET leader_id = ? WHERE id = ?",
                                 (coup["initiator_id"], coup["clan_id"]))
                await db.execute(
                    "INSERT INTO clan_leader_history (clan_id, old_leader_id, new_leader_id, reason, changed_by, changed_at) "
                    "VALUES (?, ?, ?, 'coup_success', ?, ?)",
                    (coup["clan_id"], old_ph, coup["initiator_id"], coup["initiator_id"], _iso(_now())))
                await db.execute(
                    "UPDATE clan_coups SET status = 'success', new_pharaoh_id = ? WHERE id = ?",
                    (coup["initiator_id"], coup["id"]))
                await change_satisfaction(db, coup["clan_id"], +15)
                await db.commit()
                await announce_clan(ctx, db, clan,
                    "═══ 👑  کودتا موفق شد!  👑 ═══\n\n"
                    f"🔥 فرعون جدید: <b>{esc(((await get_user(db, coup['initiator_id'])) or {}).get('first_name') or '')}</b>\n"
                    "⛓️ فرعون سابق تبعید دائمی + ضبط ۵۰٪ اموال شد!"
                )
            else:
                await db.execute("UPDATE clan_coups SET status = 'failed' WHERE id = ?", (coup["id"],))
                await db.commit()
                # جریمهٔ رهبر کودتای شکست‌خورده
                iu = await get_user(db, coup["initiator_id"])
                if iu:
                    fine = min(50000, iu.get("gold", 0))
                    await update_user(db, coup["initiator_id"], gold=iu["gold"] - fine)
                    await db.execute("UPDATE clans SET gold = COALESCE(gold,0) + ? WHERE id = ?",
                                     (fine, coup["clan_id"]))
                    await db.commit()
        await db.close()
    except Exception as e:
        logger.error(f"gov_coup_check_tick error: {e}", exc_info=True)


# ==================== مراسم مقدس — بخش ۱۷ ====================
async def gov_ceremony_menu(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if not is_gov_pharaoh(clan, gm):
        await q.answer("👑 فقط فرعون قبیله مراسم برگزار می‌کند!", show_alert=True)
        return
    async with db.execute(
        "SELECT ceremony_type, MAX(started_at) FROM clan_ceremonies WHERE clan_id = ? GROUP BY ceremony_type",
        (clan["id"],)) as cur:
        lasts = {r[0]: r[1] for r in await cur.fetchall()}
    def _cool(t):
        last = lasts.get(t)
        if not last:
            return True
        try:
            return _now() >= datetime.fromisoformat(last) + timedelta(days=30)
        except Exception:
            return True
    sed_ok = _cool("sed")
    opet_ok = _cool("opet")
    async with db.execute("SELECT COALESCE(gold,0) FROM clans WHERE id = ?", (clan["id"],)) as cur:
        treasury = (await cur.fetchone())[0]
    txt = (
        "🎭 <b>مراسم مقدس</b>\n\n"
        f"1️⃣ <b>Sed Festival</b> — هزینه ۱۰٪ خزانه | پاداش: فرعون +۲۵٪ قدرت (حقوق بعدی) + رضایت ۱۰\n"
        f"2️⃣ <b>Opet Festival</b> — هزینه ۵٪ خزانه | پاداش: هدیه به همه اعضا + رضایت ۱۵\n\n"
        f"🪙 خزانه فعلی: {to_persian_num(treasury)} طلا\n"
        f"⏳ هر مراسم: هر ۳۰ روز یک بار"
    )
    rows = [
        [IKB("🎪 Sed Festival" + ("" if sed_ok else " (⏳ سرد شده)"), "gov_ceremony_sed",
             COLOR_YELLOW if sed_ok else COLOR_RED),
         IKB("🎶 Opet Festival" + ("" if opet_ok else " (⏳ سرد شده)"), "gov_ceremony_opet",
             COLOR_GREEN if opet_ok else COLOR_RED)],
        [IKB("🔙", "pharaoh_panel", COLOR_BLUE)],
    ]
    await safe_edit_or_reply(q, txt, KB(rows))


async def gov_ceremony(update, ctx, db, ctype):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    gm = await get_gov_member(db, clan["id"], user.id)
    if not is_gov_pharaoh(clan, gm):
        await q.answer("👑 فقط فرعون!", show_alert=True)
        return
    async with db.execute("SELECT COALESCE(gold,0) FROM clans WHERE id = ?", (clan["id"],)) as cur:
        treasury = (await cur.fetchone())[0]
    cost = int(treasury * (0.10 if ctype == "sed" else 0.05))
    if treasury < cost or cost <= 0:
        await q.answer("🪙 خزانه برای این مراسم کافی نیست!", show_alert=True)
        return
    async with db.execute(
        "SELECT 1 FROM clan_ceremonies WHERE clan_id = ? AND ceremony_type = ? AND started_at > ?",
        (clan["id"], ctype, _iso(_now() - timedelta(days=30)))) as cur:
        if await cur.fetchone():
            await q.answer("⏳ این مراسم هر ۳۰ روز یک‌بار است!", show_alert=True)
            return
    await db.execute("UPDATE clans SET gold = COALESCE(gold,0) - ? WHERE id = ?", (cost, clan["id"]))
    await db.execute(
        "INSERT INTO clan_ceremonies (clan_id, ceremony_type, started_at, cost, effects) VALUES (?, ?, ?, ?, ?)",
        (clan["id"], ctype, _iso(_now()), cost,
         "pharaoh_power+25" if ctype == "sed" else "all_gift"))
    await db.commit()
    if ctype == "sed":
        await change_satisfaction(db, clan["id"], +10)
        await log_pharaoh_action(db, clan["id"], user.id, "ceremony_sed", details=f"cost={cost}")
        await announce_clan(ctx, db, clan,
            f"🎪 <b>Sed Festival برگزار شد!</b>\n\n"
            f"👑 قدرت فرعون +۲۵٪ | 😊 رضایت +۱۰\n"
            f"💸 هزینه: {to_persian_num(cost)} طلا از خزانه",
            KB([[IKB("🏛️ منوی حکومت", "gov_menu", COLOR_YELLOW)]]))
    else:
        # هدیه به همه اعضا از خزانه
        gift = min(2000, max(100, cost // 10))
        async with db.execute("SELECT user_id FROM clan_members WHERE clan_id = ?", (clan["id"],)) as cur:
            members = await cur.fetchall()
        total_gift = gift * len(members)
        if total_gift <= treasury - cost:
            for mem in members:
                mu = await get_user(db, mem["user_id"])
                if mu:
                    await update_user(db, mem["user_id"], gold=mu["gold"] + gift)
            await db.execute("UPDATE clans SET gold = COALESCE(gold,0) - ? WHERE id = ?",
                             (total_gift, clan["id"]))
            await db.commit()
        await change_satisfaction(db, clan["id"], +15)
        await log_pharaoh_action(db, clan["id"], user.id, "ceremony_opet", details=f"cost={cost} gift={gift}")
        await announce_clan(ctx, db, clan,
            f"🎶 <b>Opet Festival!</b>\n\n"
            f"🎁 هر عضو {to_persian_num(gift)} طلا هدیه گرفت! 😊 رضایت +۱۵\n"
            f"💸 هزینه مراسم: {to_persian_num(cost)} طلا",
            KB([[IKB("🏛️ منوی حکومت", "gov_menu", COLOR_YELLOW)]]))
    await q.answer("🎉 مراسم برگزار شد!", show_alert=False)
    await gov_ceremony_menu(update, ctx, db)


# ==================== پیام ناشناس + اعلامیه مقدس (آیتم‌های فروشگاه) ====================
async def gov_anon_menu(update, ctx, db):
    from handlers.clan_shop import has_active_item
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    has = await has_active_item(db, user.id, "anonymous")
    txt = ("🎭 <b>پیام ناشناس</b>\n\n" +
           ("✅ ماسک ناشناس فعال است! پیامت را بفرست." if has
            else "🛒 اول «ماسک ناشناس» را از فروشگاه قبیله بخر (قبیله ← 🛒 فروشگاه قبیله) — ۶۰K، ۱۲ ساعت."))
    rows = [[IKB("✍️ نوشتن پیام", "gov_anon_write", COLOR_BLUE)]] if has else []
    rows.append([IKB("🔙", "gov_menu", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


async def gov_ink_menu(update, ctx, db):
    from handlers.clan_shop import has_item_consumable
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    has = await has_item_consumable(db, user.id, "announce")
    txt = ("🌟 <b>اعلامیه مقدس</b>\n\n" +
           ("✅ جوهر مقدس داری! متن اعلامیه را بفرست — با سبک مخصوص در قبیله منتشر می‌شود."
            if has else "🛒 اول «جوهر مقدس» را از فروشگاه قبیله بخر (قبیله ← 🛒 فروشگاه قبیله) — ۹۰K."))
    rows = [[IKB("✍️ نوشتن اعلامیه", "gov_ink_write", COLOR_YELLOW)]] if has else []
    rows.append([IKB("🔙", "gov_menu", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


async def gov_anon_write(update, ctx, db):
    from handlers.common import ask_for_input
    q = update.callback_query
    await ask_for_input(update, ctx,
        "🎭 <b>متن پیام ناشناس</b> را بفرست:\n(در گروه قبیله بدون نام منتشر می‌شود)",
        action="gov_anon_msg")


async def gov_ink_write(update, ctx, db):
    from handlers.common import ask_for_input
    q = update.callback_query
    await ask_for_input(update, ctx,
        "🌟 <b>متن اعلامیه مقدس</b> را بفرست:\n(با قاب مخصوص فرعونی در قبیله منتشر می‌شود)",
        action="gov_ink_msg")


# ==================== بخشش با طلا — بخش ۱۵ ====================
def _hell_price(released_at_days_ago_base=None, jailed_at=None):
    """بخشش از جهنم: پایه ۵۰۰K و هر روز ۵۰K کم می‌شود (کف ۱۰۰K)"""
    if not jailed_at:
        return 500000
    try:
        days = (_now() - datetime.fromisoformat(str(jailed_at))).days
    except Exception:
        days = 0
    return max(100000, 500000 - days * 50000)


async def gov_forgive(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    u = await get_user(db, user.id)
    if not u:
        return
    # وضعیت‌های قابل بخشش
    in_hell = False
    jailed_days = 0
    async with db.execute("SELECT until, jailed_at FROM pharaoh_hell WHERE user_id = ? AND until IS NOT NULL",
                          (user.id,)) as cur:
        hell_row = await cur.fetchone()
        in_hell = hell_row is not None
    if u.get("is_jailed") and u.get("jail_until"):
        try:
            jailed_days = max(0, (datetime.fromisoformat(u["jail_until"]) - _now()).days)
        except Exception:
            jailed_days = 0
    async with db.execute("SELECT debt_amount, id FROM clan_slavery WHERE slave_id = ? AND status = 'active'",
                          (user.id,)) as cur:
        slave_row = await cur.fetchone()
    async with db.execute(
        "SELECT id, punishment_amount FROM clan_courts WHERE accused_id = ? AND status = 'open' LIMIT 1",
        (user.id,)) as cur:
        court_row = await cur.fetchone()
    async with db.execute("SELECT COALESCE(balance,0) FROM forgiveness_wallet WHERE user_id = ?",
                          (user.id,)) as cur:
        wallet = (await cur.fetchone() or [0])[0]
    txt = (
        "💰 <b>بخشش با طلا</b>\n\n"
        f"🎒 کیسهٔ طلای تو (صندوق مشترک): {to_persian_num(wallet)} طلا\n"
        "💎 تخفیف وفاداری: ۱۰٪ تا ۵۰٪ | 🤝 ضمانت ۲ نفر وفاداری+۱۰۰: تخفیف ۵۰٪\n"
        "🧾 قسطی: پیش‌پرداخت ۲۰٪ + ۳ قسط هفتگی\n\n"
        "<b>انواع بخشش:</b>\n"
        "1️⃣ از جهنم: ۵۰۰K (هر روز ۵۰K تخفیف)\n"
        "2️⃣ از بردگی: بدهی + ۲۰٪\n"
        "3️⃣ از زندان: ۱۰K × روزهای باقی\n"
        "4️⃣ از محکومیت: ۵۰٪ جریمه\n"
        "5️⃣ هدیه: طلا برای کاربر دیگر\n\n"
    )
    status = []
    if in_hell:
        status.append("🔥 تو در جهنم فرعونی هستی!")
    if slave_row:
        status.append("⛓️ تو برده هستی!")
    if jailed_days > 0:
        status.append(f"🚔 تو در زندانی! ({to_persian_num(jailed_days)} روز باقی)")
    if court_row:
        status.append("⚖️ پروندهٔ باز داری!")
    if status:
        txt += "⚠️ " + " | ".join(status) + "\n"
    else:
        txt += "😊 تو مشکل قانونی نداری — می‌توانی برای دیگران هدیه بفرستی.\n"
    rows = [
        [IKB("1️⃣ بخشش از جهنم", "gov_forgive_hell", COLOR_RED) if in_hell else IKB("1️⃣ جهنم (نمیدانی چه گرمة)", "noop_gov", COLOR_RED),
         IKB("2️⃣ آزادی از بردگی", "gov_forgive_slavery", COLOR_RED) if slave_row else IKB("2️⃣ بردگی", "noop_gov", COLOR_RED)],
        [IKB("3️⃣ آزادی از زندان", "gov_forgive_jail", COLOR_YELLOW) if jailed_days > 0 else IKB("3️⃣ زندان", "noop_gov", COLOR_RED),
         IKB("4️⃣ پاک‌کردن محکومیت", "gov_forgive_court", COLOR_YELLOW) if court_row else IKB("4️⃣ محکومیت", "noop_gov", COLOR_RED)],
        [IKB("5️⃣ هدیه به دیگران", "gov_forgive_gift", COLOR_GREEN)],
        [IKB("🤝 ضمانت", "gov_guarantee", COLOR_BLUE),
         IKB("🎁 بخشش جمعی", "gov_crowdfunding", COLOR_BLUE)],
        [IKB("🧾 اقساط من", "gov_installments", COLOR_BLUE)],
        [IKB("🔙", "gov_menu", COLOR_BLUE)],
    ]
    await safe_edit_or_reply(q, txt, KB(rows))


async def _loyalty_discount(db, clan_id, user_id):
    loy = await get_loyalty(db, clan_id, user_id)
    return min(0.5, max(0.0, (loy - 50) / 100 * 0.6))  # ۱۰٪ تا ۵۰٪


async def gov_forgive_pay(update, ctx, db, ftype, final_price, meta=None):
    """پرداخت بخشش با احتساب کیسهٔ طلا + تخفیف وفاداری"""
    q = update.callback_query
    user = update.effective_user
    u = await get_user(db, user.id)
    clan, m = await get_user_clan(db, user.id)
    discount = await _loyalty_discount(db, clan["id"], user.id) if clan else 0.0
    price = int(final_price * (1 - discount))
    wallet = 0
    async with db.execute("SELECT balance FROM forgiveness_wallet WHERE user_id = ?", (user.id,)) as cur:
        wrow = await cur.fetchone()
        wallet = wrow[0] if wrow else 0
    from_wallet = min(wallet, price)
    from_gold = price - from_wallet
    if (u.get("gold") or 0) < from_gold:
        await q.answer(f"🪙 {to_persian_num(from_gold)} طلا کم داری! (کیسه: {to_persian_num(wallet)})", show_alert=True)
        return False
    await update_user(db, user.id, gold=u["gold"] - from_gold)
    if from_wallet > 0:
        await db.execute("UPDATE forgiveness_wallet SET balance = balance - ? WHERE user_id = ?",
                         (from_wallet, user.id))
    await db.execute(
        "INSERT INTO forgiveness_requests (user_id, forgive_type, base_price, discount, final_price, status, requested_at, paid_at) "
        "VALUES (?, ?, ?, ?, ?, 'paid', ?, ?)",
        (user.id, ftype, final_price, discount, price, _iso(_now()), _iso(_now())))
    await db.commit()
    return True


async def gov_forgive_hell(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    async with db.execute("SELECT jailed_at FROM pharaoh_hell WHERE user_id = ?", (user.id,)) as cur:
        row = await cur.fetchone()
    if not row:
        await q.answer("🔥 تو در جهنم نیستی!", show_alert=True)
        return
    price = _hell_price(jailed_at=row[0])
    ok = await gov_forgive_pay(update, ctx, db, "hell", price)
    if ok:
        await db.execute("DELETE FROM pharaoh_hell WHERE user_id = ?", (user.id,))
        await update_user(db, user.id, is_jailed=0, jail_until=None)
        await db.commit()
        await q.answer(f"😇 بخشیدی! ({to_persian_num(price)} طلا) — از جهنم آزاد شدی!", show_alert=True)
        await gov_forgive(update, ctx, db)


async def gov_forgive_slavery(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    async with db.execute("SELECT id, debt_amount FROM clan_slavery WHERE slave_id = ? AND status = 'active'",
                          (user.id,)) as cur:
        row = await cur.fetchone()
    if not row:
        await q.answer("⛓️ تو برده نیستی!", show_alert=True)
        return
    price = int(row[1] * 1.2)
    ok = await gov_forgive_pay(update, ctx, db, "slavery", price)
    if ok:
        await db.execute("UPDATE clan_slavery SET status = 'freed', ended_at = ? WHERE id = ?",
                         (_iso(_now()), row[0]))
        await db.commit()
        await q.answer(f"🕊️ آزاد شدی! ({to_persian_num(price)} طلا)", show_alert=True)
        await gov_forgive(update, ctx, db)


async def gov_forgive_jail(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    u = await get_user(db, user.id)
    if not (u.get("is_jailed") and u.get("jail_until")):
        await q.answer("🚔 تو در زندان نیستی!", show_alert=True)
        return
    try:
        days = max(0, (datetime.fromisoformat(u["jail_until"]) - _now()).days)
    except Exception:
        days = 0
    price = 10000 * max(1, days)
    ok = await gov_forgive_pay(update, ctx, db, "jail", price)
    if ok:
        await update_user(db, user.id, is_jailed=0, jail_until=None)
        await db.commit()
        await q.answer(f"🕊️ آزادی خریدی! ({to_persian_num(price)} طلا)", show_alert=True)
        await gov_forgive(update, ctx, db)


async def gov_forgive_court(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    async with db.execute(
        "SELECT id, punishment_amount FROM clan_courts WHERE accused_id = ? AND status = 'open' LIMIT 1",
        (user.id,)) as cur:
        row = await cur.fetchone()
    if not row:
        await q.answer("⚖️ پروندهٔ باز نداری!", show_alert=True)
        return
    price = max(10000, int((row[1] or 0) * 0.5))
    ok = await gov_forgive_pay(update, ctx, db, "court", price)
    if ok:
        await db.execute("UPDATE clan_courts SET status = 'closed', verdict = 'بخشیده شد (پرداخت ۵۰٪)' WHERE id = ?",
                         (row[0],))
        await db.commit()
        await q.answer(f"📜 محکومیت پاک شد! ({to_persian_num(price)} طلا)", show_alert=True)
        await gov_forgive(update, ctx, db)


async def gov_forgive_gift(update, ctx, db):
    from handlers.common import ask_for_input
    q = update.callback_query
    await ask_for_input(update, ctx,
        "🎁 <b>هدیهٔ طلا</b>\n\n🆔 آیدی عددی گیرنده را بفرست:",
        action="gov_gift_to")


async def gov_gift_to_received(update, ctx, op, text):
    user = update.effective_user
    try:
        target = int(_fa2en(text).strip())
    except ValueError:
        await update.message.reply_text("❌ آیدی باید عدد باشد!")
        return True
    from handlers.common import ask_for_input
    await ask_for_input(update, ctx,
        f"🎁 هدیه برای <code>{to_persian_num(target)}</code>\n\n💰 <b>مبلغ (طلا)</b> را بفرست:",
        action=f"gov_gift_amt_{target}",
        prev_action=op.get("action"))
    return True


async def gov_gift_amount(update, ctx, op, text):
    user = update.effective_user
    db = await get_db()
    try:
        target = int((op.get("action") or "").replace("gov_gift_amt_", ""))
        amount = _parse_amount(text)
        if not amount or amount <= 0:
            await update.message.reply_text("❌ عدد نامعتبر!")
            return True
        u = await get_user(db, user.id)
        if (u.get("gold") or 0) < amount:
            await update.message.reply_text("🪙 طلا کافی نداری!")
            return True
        tu = await get_user(db, target)
        if not tu:
            await update.message.reply_text("🚫 گیرنده در بات ثبت نشده!")
            return True
        await update_user(db, user.id, gold=u["gold"] - amount)
        await update_user(db, target, gold=(tu["gold"] or 0) + amount)
        await db.execute(
            "INSERT INTO forgiveness_requests (user_id, forgive_type, base_price, discount, final_price, status, requested_at, paid_at) "
            "VALUES (?, 'gift', ?, 0, ?, 'paid', ?, ?)",
            (user.id, amount, amount, _iso(_now()), _iso(_now())))
        await db.commit()
        await update.message.reply_text(
            f"🎁 هدیهٔ {to_persian_num(amount)} طلایی به {esc(tu.get('first_name') or target)} ارسال شد! 💖",
            parse_mode="HTML")
        try:
            await ctx.bot.send_message(target,
                f"🎁 <b>هدیه دریافت کردی!</b>\n💰 {to_persian_num(amount)} طلا از یک فرعون ناشناس",
                parse_mode="HTML")
        except Exception:
            pass
        return True
    except Exception as e:
        logger.error(f"gift error: {e}")
        return False
    finally:
        await db.close()


async def gov_guarantee(update, ctx, db):
    """ضمانت: ۲ ضامن وفاداری ۱۰۰+ → ۵۰٪ تخفیف بخشش بعدی"""
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        await q.answer("🚫 ضمانت فقط داخل قبیله!", show_alert=True)
        return
    async with db.execute(
        "SELECT COUNT(*) FROM forgiveness_guarantees g "
        "JOIN clan_loyalty l ON l.clan_id = ? AND l.user_id = g.guarantor_id AND l.loyalty_score >= 100 "
        "WHERE g.user_id = ? AND g.status = 'signed' AND g.forgiveness_id = 0",
        (clan["id"], user.id)) as cur:
        signed = (await cur.fetchone())[0]
    txt = (
        "🤝 <b>سیستم ضمانت</b>\n\n"
        "۲ عضو با وفاداری ۱۰۰+ تو را ضمانت کنند → ۵۰٪ تخفیف بخشش بعدی!\n\n"
        f"✅ ضامن‌های فعلی: {to_persian_num(signed)}/۲"
    )
    rows = [
        [IKB("📩 درخواست ضمانت از قبیله", "gov_guarantee_request", COLOR_BLUE)],
        [IKB("🔙", "gov_forgive", COLOR_BLUE)],
    ]
    await safe_edit_or_reply(q, txt, KB(rows))


async def gov_guarantee_request(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    await db.execute(
        "INSERT INTO forgiveness_guarantees (user_id, guarantor_id, forgiveness_id, amount, status, signed_at) "
        "VALUES (?, 0, 0, 0, 'requested', ?)", (user.id, _iso(_now())))
    await db.commit()
    await announce_clan(ctx, db, clan,
        f"🤝 <b>درخواست ضمانت!</b>\n\n"
        f"{esc((await get_user(db, user.id))['first_name'] or '')} دنبال ۲ ضامن وفاداری ۱۰۰+ است.\n"
        "اگه حاضری ضامنش شی، بهش پیام بده!",
        KB([[IKB("🏛️ منوی حکومت", "gov_menu", COLOR_YELLOW)]]))
    await q.answer("📩 درخواست به قبیله اعلام شد!", show_alert=True)


async def gov_crowdfunding(update, ctx, db):
    """بخشش جمعی: کل قبیله کمک می‌کند"""
    q = update.callback_query
    user = update.effective_user
    async with db.execute(
        "SELECT id, goal_amount, collected_amount, status FROM forgiveness_crowdfunding "
        "WHERE target_user_id = ? AND status = 'open' ORDER BY id DESC LIMIT 1", (user.id,)) as cur:
        row = await cur.fetchone()
    if row:
        txt = (f"🎁 <b>بخشش جمعی تو</b>\n\n"
               f"🎯 هدف: {to_persian_num(row[1])} طلا\n"
               f"💰 جمع‌شده: {to_persian_num(row[2])} طلا\n"
               f"🔗 اعضا از منوی حکومت کمک می‌کنند!")
        rows = [[IKB("🔙", "gov_forgive", COLOR_BLUE)]]
    else:
        txt = ("🎁 <b>بخشش جمعی</b>\n\n"
               "یک صندوق برای بخشش خودت باز کن؛ کل قبیله کمک می‌کند!\n"
               "مبلغ هدف = بخشش موردنیاز تو.")
        rows = [
            [IKB("🎯 بازکردن صندوق", "gov_crowd_open", COLOR_GREEN)],
            [IKB("🔙", "gov_forgive", COLOR_BLUE)],
        ]
    await safe_edit_or_reply(q, txt, KB(rows))


async def gov_crowd_open(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    async with db.execute("SELECT debt_amount FROM clan_slavery WHERE slave_id = ? AND status = 'active'",
                          (user.id,)) as cur:
        slave = await cur.fetchone()
    if slave:
        goal = int(slave["debt_amount"] * 1.2)
    else:
        async with db.execute("SELECT jailed_at FROM pharaoh_hell WHERE user_id = ?", (user.id,)) as cur:
            hell = await cur.fetchone()
        goal = _hell_price(jailed_at=hell[0] if hell else None)
    await db.execute(
        "INSERT INTO forgiveness_crowdfunding (target_user_id, goal_amount, collected_amount, status, started_at) "
        "VALUES (?, ?, 0, 'open', ?)", (user.id, goal, _iso(_now())))
    await db.commit()
    clan, m = await get_user_clan(db, user.id)
    if clan:
        await announce_clan(ctx, db, clan,
            f"🎁 <b>صندوق بخشش جمعی باز شد!</b>\n\n"
            f"{esc((await get_user(db, user.id))['first_name'] or '')} به {to_persian_num(goal)} طلا نیاز دارد.\n"
            "از منوی حکومت ← بخشش جمعی کمک کن!",
            KB([[IKB("💰 کمک", "gov_forgive", COLOR_GREEN)]]))
    await q.answer(f"🎯 صندوق {to_persian_num(goal)} طلایی باز شد!", show_alert=True)


async def gov_installments(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    async with db.execute(
        "SELECT id, total_amount, upfront_amount, paid_count, installments_count, next_payment_due, status "
        "FROM forgiveness_installments WHERE user_id = ? AND status = 'active' ORDER BY id DESC LIMIT 5",
        (user.id,)) as cur:
        rows = await cur.fetchall()
    txt = "🧾 <b>اقساط من</b>\n\n"
    if not rows:
        txt += "🈳 قسط فعالی نداری.\n\n💡 برای بخشش‌های سنگین، قسطی: پیش‌پرداخت ۲۰٪ + ۳ قسط هفتگی."
    for r in rows:
        per = (r["total_amount"] - r["upfront_amount"]) // max(1, r["installments_count"])
        txt += (f"• #{to_persian_num(r['id'])}: {to_persian_num(r['total_amount'])} | "
                f"قسط {to_persian_num(r['paid_count'])}/{to_persian_num(r['installments_count'])} "
                f"(هر هفته {to_persian_num(per)})\n")
    await safe_edit_or_reply(q, txt, KB([[IKB("🔙", "gov_forgive", COLOR_BLUE)]]))


# ==================== چشم فرعون — بخش ۱۶ ====================
async def gov_eye_report_tick(ctx):
    """گزارش هفتگی چشم فرعون → پیوی فرعون قبیله"""
    try:
        db = await get_db()
        async with db.execute("SELECT id, name, leader_id FROM clans") as cur:
            clans = await cur.fetchall()
        for c in clans:
            clan_id = c["id"]
            async with db.execute(
                "SELECT COUNT(*) FROM clan_tax_records WHERE clan_id = ? AND paid = 0", (clan_id,)) as cur:
                tax_debtors = (await cur.fetchone())[0]
            async with db.execute(
                "SELECT COUNT(*) FROM clan_bribes WHERE clan_id = ? AND given_at > ?",
                (clan_id, _iso(_now() - timedelta(days=7)))) as cur:
                bribes = (await cur.fetchone())[0]
            sat = await get_satisfaction(db, clan_id)
            async with db.execute(
                "SELECT COUNT(*) FROM clan_courts WHERE clan_id = ? AND status = 'open'", (clan_id,)) as cur:
                open_cases = (await cur.fetchone())[0]
            suggestions = []
            if sat < 50:
                suggestions.append("😊 رضایت پایین است — جشنواره بده یا حقوق عوام را بالا ببر")
            if tax_debtors > 3:
                suggestions.append("🧾 بدهکاران مالیاتی زیادند — مالیات را تعدیل کن")
            if bribes > 3:
                suggestions.append("💸 رشوه‌ها بیداد می‌کند — چشم تیزتر شو!")
            if open_cases > 5:
                suggestions.append("⚖️ دادگاه دارد انبار می‌شود — قضاوت کن!")
            report = (
                f"🕵️ <b>چشم فرعون — گزارش هفتگی</b>\n"
                f"🏛️ {esc(c['name'])}\n\n"
                f"🧾 بدهکاران مالیاتی: {to_persian_num(tax_debtors)}\n"
                f"💸 رشوه‌های این هفته: {to_persian_num(bribes)}\n"
                f"😊 رضایت: {to_persian_num(int(sat))}٪\n"
                f"⚖️ پرونده‌های باز: {to_persian_num(open_cases)}\n\n"
                f"💡 <b>پیشنهادها:</b>\n" + ("\n".join(f"• {s}" for s in suggestions) if suggestions else "• همه‌چیز آرام است، فرعون 😌")
            )
            await db.execute(
                "INSERT INTO clan_eye_reports (clan_id, report_type, target_user_id, content, created_at) "
                "VALUES (?, 'weekly', NULL, ?, ?)",
                (clan_id, report[:2000], _iso(_now())))
            await db.commit()
            try:
                await ctx.bot.send_message(c["leader_id"], report, parse_mode="HTML")
            except Exception:
                pass
        await db.close()
    except Exception as e:
        logger.error(f"gov_eye_report_tick error: {e}", exc_info=True)


# ==================== گزارش مردمی به فرعون اعظم — بخش ۱۹.۳ ====================
REPORT_TYPES = {
    "leader_perf": "👑 عملکرد رهبر",
    "unfair_tax": "🧾 مالیات ناعادلانه",
    "court_injustice": "⚖️ بیعدالتی در دادگاه",
    "corruption": "💸 فساد مقامات",
    "weak_military": "🛡️ ضعف نظامی",
    "other": "📝 موضوع دیگر",
}


async def gov_report_menu(update, ctx, db):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        return
    rows = []
    for key, label in REPORT_TYPES.items():
        rows.append([IKB(label, f"gov_report_type_{key}", COLOR_YELLOW)])
    rows.append([IKB("🔙", "gov_menu", COLOR_BLUE)])
    await safe_edit_or_reply(q,
        "📢 <b>گزارش به فرعون اعظم</b>\n\n"
        "🕵️ <b>هویت تو کاملاً مخفی می‌ماند</b> — فقط فرعون اعظم می‌بیند.\n"
        "اگه رهبر از گزارش‌دهنده انتقام بگیرد: جریمه ۲۰۰K + احتمال عزل!",
        KB(rows))


async def gov_report_type(update, ctx, db, rtype):
    from handlers.common import ask_for_input
    q = update.callback_query
    label = REPORT_TYPES.get(rtype, "گزارش")
    await ask_for_input(update, ctx,
        f"📢 <b>گزارش: {label}</b>\n\n"
        "📝 <b>توضیحات (اختیاری)</b> را بفرست یا «-» بزن:",
        action=f"gov_report_desc_{rtype}")


async def gov_report_desc(update, ctx, op, text):
    """تأیید نهایی و ارسال به ADMIN_ID — هویت مخفی"""
    from config import ADMIN_ID
    user = update.effective_user
    db = await get_db()
    try:
        rtype = (op.get("action") or "").replace("gov_report_desc_", "")
        clan, m = await get_user_clan(db, user.id)
        if not clan:
            return True
        desc = (text or "").strip()
        if desc == "-":
            desc = ""
        label = REPORT_TYPES.get(rtype, "گزارش")
        await db.execute(
            "INSERT INTO clan_people_reports (clan_id, reporter_id, report_type, description, reported_at, status) "
            "VALUES (?, ?, ?, ?, ?, 'new')",
            (clan["id"], user.id, rtype, desc[:1500], _iso(_now())))
        await db.commit()
        # ارسال به فرعون اعظم — هویت فقط برای ادمین
        try:
            await ctx.bot.send_message(ADMIN_ID,
                "═══ 📢  گزارش مردمی جدید  📢 ═══\n\n"
                f"🏛️ قبیله: {esc(clan.get('name') or '')} [{esc(clan.get('tag') or '')}]\n"
                f"👑 رهبر: <code>{to_persian_num(clan.get('leader_id') or 0)}</code>\n"
                f"📋 موضوع: {label}\n"
                f"📝 توضیحات: {esc(desc) or '—'}\n\n"
                f"🪪 گزارش‌دهنده: {esc((await get_user(db, user.id))['first_name'] or '')} <code>{to_persian_num(user.id)}</code>\n"
                f"(هویت فقط برای چشم توست — گزارش‌دهنده محفوظ است)",
                parse_mode="HTML")
        except Exception as e:
            logger.warning(f"people report send failed: {e}")
        await update.message.reply_text(
            "✅ <b>گزارش به فرعون اعظم رسید!</b>\n\n"
            "🤫 هویتت محفوظ است. اگر رهبر انتقام بگیرد، خودش جریمه می‌شود.",
            parse_mode="HTML")
        return True
    except Exception as e:
        logger.error(f"report_desc error: {e}", exc_info=True)
        return False
    finally:
        await db.close()


# ==================== تیک‌های باقی‌مانده ====================
async def gov_slavery_check_tick(ctx):
    """بخش ۱۴: پایش روزانه بردگی"""
    try:
        db = await get_db()
        async with db.execute("SELECT COUNT(*) FROM clan_slavery WHERE status = 'active'") as cur:
            n = (await cur.fetchone())[0]
        logger.debug(f"gov_slavery_check_tick: {n} active slaves")
        await db.close()
    except Exception as e:
        logger.error(f"gov_slavery_check_tick error: {e}")


async def gov_forgive_reminder_tick(ctx):
    """بخش ۱۵: یادآوری روزانه اقساط و صندوق‌های جمعی"""
    try:
        db = await get_db()
        async with db.execute(
            "SELECT user_id, next_payment_due, paid_count, installments_count, total_amount "
            "FROM forgiveness_installments WHERE status = 'active'") as cur:
            rows = await cur.fetchall()
        for r in rows:
            try:
                due = datetime.fromisoformat(r["next_payment_due"])
            except Exception:
                continue
            hours_left = (due - _now()).total_seconds() / 3600
            if 0 < hours_left <= 24:
                try:
                    per = (r["total_amount"]) // max(1, r["installments_count"])
                    await ctx.bot.send_message(r["user_id"],
                        f"🧾 ⏰ قسط بخشش تا {to_persian_num(int(hours_left))} ساعت دیگر سر می‌رسد!\n"
                        f"💰 هر قسط: {to_persian_num(per)} طلا\n\n"
                        "⚠️ دیرکرد: ۱ قسط +۱۰٪ | ۲ قسط برده | ۳ قسط جهنم!",
                        parse_mode="HTML")
                except Exception:
                    pass
        await db.close()
    except Exception as e:
        logger.error(f"gov_forgive_reminder_tick error: {e}")


async def gov_installment_check_tick(ctx):
    """قسط‌های سررسیده: اول +۱۰٪، دوم برده، سوم جهنم"""
    try:
        db = await get_db()
        async with db.execute(
            "SELECT * FROM forgiveness_installments WHERE status = 'active' AND next_payment_due < ?",
            (_iso(_now()),)) as cur:
            overdue = await cur.fetchall()
        cols = [d[0] for d in cur.description]
        for row in overdue:
            inst = dict(zip(cols, row))
            uid = inst["user_id"]
            per = (inst["total_amount"] - inst["upfront_amount"]) // max(1, inst["installments_count"])
            u = await get_user(db, uid)
            if not u:
                continue
            per_late = int(per * 1.1)
            if (u.get("gold") or 0) >= per_late:
                await update_user(db, uid, gold=u["gold"] - per_late)
                paid_count = inst["paid_count"] + 1
                if paid_count >= inst["installments_count"]:
                    await db.execute("UPDATE forgiveness_installments SET status = 'done', paid_count = ? WHERE id = ?",
                                     (paid_count, inst["id"]))
                else:
                    await db.execute(
                        "UPDATE forgiveness_installments SET paid_count = ?, next_payment_due = ? WHERE id = ?",
                        (paid_count, _iso(_now() + timedelta(days=7)), inst["id"]))
                await db.commit()
                try:
                    await ctx.bot.send_message(uid, f"🧾 قسط {to_persian_num(per_late)} طلا خودکار کسر شد ✅", parse_mode="HTML")
                except Exception:
                    pass
            else:
                late_count = inst["paid_count"]  # تعداد دیرکردها
                if late_count == 0:
                    inst_total = int(per * 1.1)
                    try:
                        await ctx.bot.send_message(uid,
                            f"⚠️ قسط دیر شد! جریمه +۱۰٪ → {to_persian_num(inst_total)} طلا. فردا می‌کِشیم!",
                            parse_mode="HTML")
                    except Exception:
                        pass
                    await db.execute(
                        "UPDATE forgiveness_installments SET total_amount = total_amount + ?, next_payment_due = ? WHERE id = ?",
                        (int(per * 0.1), _iso(_now() + timedelta(days=1)), inst["id"]))
                    await db.commit()
                elif late_count == 1:
                    # برده شدن
                    clan, m = await get_user_clan(db, uid)
                    if clan:
                        await db.execute(
                            "INSERT OR IGNORE INTO clan_slavery (clan_id, slave_id, master_id, debt_amount, started_at, status) "
                            "VALUES (?, ?, ?, ?, ?, 'active')",
                            (clan["id"], uid, clan.get("leader_id"), inst["total_amount"], _iso(_now())))
                        await db.execute("UPDATE forgiveness_installments SET status = 'enslaved' WHERE id = ?",
                                         (inst["id"],))
                        await db.commit()
                        try:
                            await ctx.bot.send_message(uid, "⛓️ دو قسط دیر شدی — برده شدی!", parse_mode="HTML")
                        except Exception:
                            pass
                else:
                    # جهنم
                    await db.execute(
                        "INSERT OR IGNORE INTO pharaoh_hell (user_id, reason, jailed_by, duration_days, jailed_at, until) "
                        "VALUES (?, 'غارت قسط بخشش', 'gov', 7, ?, ?)",
                        (uid, _iso(_now()), _iso(_now() + timedelta(days=7))))
                    await update_user(db, uid, is_jailed=1, jail_until=_iso(_now() + timedelta(days=7)))
                    await db.execute("UPDATE forgiveness_installments SET status = 'hell' WHERE id = ?", (inst["id"],))
                    await db.commit()
                    try:
                        await ctx.bot.send_message(uid, "🔥 سه قسط دیر شدی — به جهنم فرعونی افتادی!", parse_mode="HTML")
                    except Exception:
                        pass
        await db.close()
    except Exception as e:
        logger.error(f"gov_installment_check_tick error: {e}", exc_info=True)


async def gov_clan_health_check_tick(ctx):
    """بخش ۱۹: چک سلامت ۱۲ ساعته — آمار برای لاگ و پایش"""
    try:
        db = await get_db()
        async with db.execute(
            "SELECT c.id, c.name, s.satisfaction FROM clans c LEFT JOIN clan_satisfaction s ON s.clan_id = c.id") as cur:
            rows = await cur.fetchall()
        healthy = sum(1 for r in rows if (r["satisfaction"] or 70) >= 50)
        logger.info(f"gov_clan_health: {healthy}/{len(rows)} clans healthy")
        await db.close()
    except Exception as e:
        logger.error(f"gov_clan_health_check error: {e}")


# ==================== مسیریاب مرکزی callbackهای حکومت ====================
async def gov_callback_router(update: Update, ctx: ContextTypes.DEFAULT_TYPE, data: str):
    """همهٔ callbackهای gov_ / pharaoh_ / admin_clan_ / admin_election_ از اینجا رد می‌شوند"""
    q = update.callback_query
    user = update.effective_user
    try:
        # جعبهٔ نرخ ۳ ثانیه (بخش ۲۴ بند ۱)
        if not gov_rate_ok(user.id):
            try:
                await q.answer("😌 آروم فرعون! ۳ ثانیه صبر کن", show_alert=False)
            except Exception:
                pass
            return
        db = await get_db()
        try:
            # ---- منوهای اصلی ----
            if data == "gov_menu":
                await gov_menu(update, ctx, db); return
            if data == "gov_my_status":
                await gov_my_status(update, ctx, db); return
            if data == "gov_my_salary":
                await gov_my_salary(update, ctx, db); return
            if data == "gov_rules":
                await gov_rules(update, ctx, db); return
            if data.startswith("gov_law_toggle_"):
                await gov_law_toggle(update, ctx, db, int(data.rsplit("_", 1)[1])); return
            if data == "gov_pay_tax":
                await gov_pay_tax(update, ctx, db); return

            # ---- دادگاه ----
            if data == "gov_court":
                await gov_court(update, ctx, db); return
            if data == "gov_court_file":
                await gov_court_file(update, ctx, db); return
            if data == "gov_court_mine":
                await gov_court_mine(update, ctx, db); return
            if data == "gov_court_judgelist":
                await gov_court_judgelist(update, ctx, db); return
            if data.startswith("gov_court_charge_"):
                await gov_court_charge(update, ctx, db, data.replace("gov_court_charge_", "")); return
            if data.startswith("gov_court_judge_"):
                await gov_court_judge(update, ctx, db, int(data.rsplit("_", 1)[1])); return
            if data.startswith("gov_court_verdict_"):
                p = data.replace("gov_court_verdict_", "").split("_")
                await gov_court_verdict(update, ctx, db, int(p[0]), p[1]); return

            # ---- رشوه / بردگی / کودتا ----
            if data == "gov_bribe":
                await gov_bribe(update, ctx, db); return
            if data.startswith("gov_bribe_to_"):
                await gov_bribe_to(update, ctx, db, int(data.rsplit("_", 1)[1])); return
            if data == "gov_slavery":
                await gov_slavery_view(update, ctx, db); return
            if data == "gov_coup":
                await gov_coup(update, ctx, db); return
            if data == "gov_coup_start":
                await gov_coup_start(update, ctx, db); return
            if data.startswith("gov_coup_vote_"):
                p = data.replace("gov_coup_vote_", "").split("_")
                await gov_coup_vote(update, ctx, db, int(p[0]), int(p[1])); return
            if data.startswith("gov_coup_execute_"):
                await gov_coup_execute(update, ctx, db, int(data.rsplit("_", 1)[1])); return

            # ---- مراسم / ناشناس / اعلامیه ----
            if data == "gov_ceremony_menu":
                await gov_ceremony_menu(update, ctx, db); return
            if data.startswith("gov_ceremony_"):
                await gov_ceremony(update, ctx, db, data.replace("gov_ceremony_", "")); return
            if data == "gov_anon_menu":
                await gov_anon_menu(update, ctx, db); return
            if data == "gov_anon_write":
                await gov_anon_write(update, ctx, db); return
            if data == "gov_ink_menu":
                await gov_ink_menu(update, ctx, db); return
            if data == "gov_ink_write":
                await gov_ink_write(update, ctx, db); return

            # ---- بخشش ----
            if data == "gov_forgive":
                await gov_forgive(update, ctx, db); return
            if data == "gov_forgive_hell":
                await gov_forgive_hell(update, ctx, db); return
            if data == "gov_forgive_slavery":
                await gov_forgive_slavery(update, ctx, db); return
            if data == "gov_forgive_jail":
                await gov_forgive_jail(update, ctx, db); return
            if data == "gov_forgive_court":
                await gov_forgive_court(update, ctx, db); return
            if data == "gov_forgive_gift":
                await gov_forgive_gift(update, ctx, db); return
            if data == "gov_guarantee":
                await gov_guarantee(update, ctx, db); return
            if data == "gov_guarantee_request":
                await gov_guarantee_request(update, ctx, db); return
            if data == "gov_crowdfunding":
                await gov_crowdfunding(update, ctx, db); return
            if data == "gov_crowd_open":
                await gov_crowd_open(update, ctx, db); return
            if data == "gov_installments":
                await gov_installments(update, ctx, db); return
            if data == "noop_gov":
                await q.answer("😅 این بخش الان برای تو فعال نیست!", show_alert=True); return

            # ---- گزارش مردمی ----
            if data == "gov_report_menu":
                await gov_report_menu(update, ctx, db); return
            if data.startswith("gov_report_type_"):
                await gov_report_type(update, ctx, db, data.replace("gov_report_type_", "")); return

            # ---- V140: فروشگاه قبیله حالا داخل خود قبیله است (قبیله ← 🛒 فروشگاه قبیله) ----
            # حکومت فروشگاه جداگانه ندارد؛ آیتم‌های قبیله در «فروشگاه قبیله» هستند.
            # (مسیرهای gov_shop / gov_shop_buy برداشته شدند)

            # ---- پنل فرعون قبیله ----
            from handlers.pharaoh_panel import route_pharaoh_panel
            if data.startswith("pharaoh_"):
                await route_pharaoh_panel(update, ctx, db, data); return

            # ---- انتخابات ----
            from handlers.clan_elections import route_elections
            if data.startswith("gov_election") or data == "gov_election":
                await route_elections(update, ctx, db, data); return

            # ---- نظارت فرعون اعظم ----
            from handlers.admin_oversight import route_admin_oversight
            if data.startswith("admin_clan_") or data.startswith("admin_election_"):
                await route_admin_oversight(update, ctx, db, data); return

            # ---- پیام ناشناس/اعلامیه (از ask_for_input) ----
            if data == "gov_anon_msg" or data == "gov_ink_msg":
                pass  # اینها از مسیر input می‌آیند
        finally:
            await db.close()
    except BadRequest:
        raise
    except Exception as e:
        logger.error(f"gov_callback_router error on {data}: {e}", exc_info=True)
        try:
            await q.answer("❌ خطایی رخ داد — دوباره تلاش کن", show_alert=True)
        except Exception:
            pass


# ==================== دریافت متن‌های ورودی حکومت (ADMIN_OPS) ====================
async def gov_input_received(update, ctx, op):
    """تمام ورودی‌های متنی حکومت — برمی‌گرداند True اگر هندل شد"""
    action = op.get("action") or ""
    text = (update.message.text or "").strip()
    user = update.effective_user
    try:
        if action.startswith("gov_court_accused_"):
            return await gov_court_accused_received(update, ctx, op, text)
        if action.startswith("gov_bribe_amt_"):
            return await gov_bribe_amount(update, ctx, op, text)
        if action == "gov_gift_to":
            return await gov_gift_to_received(update, ctx, op, text)
        if action.startswith("gov_gift_amt_"):
            return await gov_gift_amount(update, ctx, op, text)
        if action.startswith("gov_report_desc_"):
            return await gov_report_desc(update, ctx, op, text)
        if action == "gov_anon_msg":
            return await _anon_msg_received(update, ctx, text)
        if action == "gov_ink_msg":
            return await _ink_msg_received(update, ctx, text)
        # پنل فرعون
        from handlers.pharaoh_panel import pharaoh_input_received
        if action.startswith("pharaoh_"):
            return await pharaoh_input_received(update, ctx, op, text)
        # انتخابات
        from handlers.clan_elections import election_input_received
        if action.startswith("gov_election_"):
            return await election_input_received(update, ctx, op, text)
        return False
    except Exception as e:
        logger.error(f"gov_input_received error ({action}): {e}", exc_info=True)
        try:
            await update.message.reply_text("❌ خطا در پردازش! دوباره تلاش کن.")
        except Exception:
            pass
        return True


async def _anon_msg_received(update, ctx, text):
    """پیام ناشناس در گروه قبیله (ماسک ناشناس فعال)"""
    from handlers.clan_shop import has_active_item, consume_item
    user = update.effective_user
    db = await get_db()
    try:
        if not await has_active_item(db, user.id, "anonymous"):
            await update.message.reply_text("🎭 ماسک ناشناس فعال نیست! از فروشگاه قبیله بخر (قبیله ← 🛒 فروشگاه قبیله).")
            return True
        clan, m = await get_user_clan(db, user.id)
        if not clan:
            return True
        chat_id = clan.get("announce_chat_id")
        if not chat_id:
            await update.message.reply_text("🚫 گروه قبیله ثبت نشده — اول در گروه از منوی قبیله استفاده کن.")
            return True
        await ctx.bot.send_message(chat_id,
            f"🎭 <b>پیام ناشناس:</b>\n\n{esc(text[:1000])}",
            parse_mode="HTML")
        await consume_item(db, user.id, "anonymous")
        await update.message.reply_text("✅ پیام ناشناس منتشر شد! هیچ‌کس نفهمید 😏", parse_mode="HTML")
        return True
    finally:
        await db.close()


async def _ink_msg_received(update, ctx, text):
    """اعلامیه مقدس با جوهر مقدس"""
    from handlers.clan_shop import has_item_consumable, consume_item
    user = update.effective_user
    db = await get_db()
    try:
        if not await has_item_consumable(db, user.id, "announce"):
            await update.message.reply_text("🌟 جوهر مقدس نداری! از فروشگاه قبیله بخر (قبیله ← 🛒 فروشگاه قبیله).")
            return True
        clan, m = await get_user_clan(db, user.id)
        if not clan:
            return True
        chat_id = clan.get("announce_chat_id")
        if not chat_id:
            await update.message.reply_text("🚫 گروه قبیله ثبت نشده — اول در گروه از منوی قبیله استفاده کن.")
            return True
        name = ((await get_user(db, user.id)) or {}).get("first_name") or ""
        await ctx.bot.send_message(chat_id,
            "═══ 🌟  اعلامیه مقدس  🌟 ═══\n\n"
            f"{esc(text[:800])}\n\n"
            f"𓂀 با جوهر مقدس — امضای {esc(name)}",
            parse_mode="HTML")
        await consume_item(db, user.id, "announce")
        await update.message.reply_text("✅ اعلامیه مقدس منتشر شد!", parse_mode="HTML")
        return True
    finally:
        await db.close()
