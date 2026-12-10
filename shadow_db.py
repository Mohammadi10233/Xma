"""
V142: سایه‌های نیل — لایهٔ دیتابیس و ثابت‌های بازی
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
دو دیتابیس:
  ۱) pharaoh_empire.db  (اصلی - دائمی) → جداول سایه‌ها در db.py (SHADOW_SCHEMA)
  ۲) shadow_chats.db    (جدید - موقت) → فقط چت‌های مخفی؛ هر هفته خودکار ریست می‌شود

این فایل هیچ‌چیز از تلگرام نمی‌داند (بدون import هندلرها) تا چرخهٔ import نبندد.
"""
import os
import logging
import aiosqlite
from datetime import datetime, timedelta, timezone

from config import SHADOW_DB_PATH, TEST_MODE, ADMIN_ID

logger = logging.getLogger(__name__)

# ═══════════════════════════ زمان ایران ═══════════════════════════
# هفتهٔ بازی: شنبه ۰۰:۰۰ (ایران) شروع می‌شود — جمعه ۲۳:۵۹ تمام
IRAN_TZ = timezone(timedelta(hours=3, minutes=30))


def now_utc():
    return datetime.now(timezone.utc)


def now_iran():
    return now_utc().astimezone(IRAN_TZ)


def parse_iso(s):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d
    except Exception:
        return None


def _saturday_start_iran(dt=None):
    """شنبهٔ ۰۰:۰۰ ایرانِ هفتهٔ جاری (اگر امروز شنبه است، همین امروز ۰۰:۰۰)"""
    dt = (dt or now_iran())
    days_since_sat = (dt.weekday() - 5) % 7  # Monday=0 ... Saturday=5, Sunday=6
    d = dt - timedelta(days=days_since_sat)
    return d.replace(hour=0, minute=0, second=0, microsecond=0)


def next_saturday_midnight_iran(dt=None):
    """شنبهٔ ۰۰:۰۰ بعدی ایران (شروع هفتهٔ بعد)"""
    dt = (dt or now_iran())
    days_ahead = (5 - dt.weekday()) % 7
    if days_ahead == 0 and (dt.hour or dt.minute or dt.second or dt.microsecond):
        days_ahead = 7  # امروز شنبه است ولی از ۰۰:۰۰ گذشته
    d = dt + timedelta(days=days_ahead)
    return d.replace(hour=0, minute=0, second=0, microsecond=0)


def day_num_for_week(week_row):
    """روز جاری هفته: ۱ تا ۷ (بر اساس ۰۰:۰۰ ایران روز شروع)"""
    try:
        started = parse_iso(week_row["started_at"])
        if not started:
            return 1
        started_iran = started.astimezone(IRAN_TZ)
        delta = (now_iran() - started_iran).days
        return max(1, min(7, delta + 1))
    except Exception:
        return 1


# ═══════════════════════════ ثابت‌های بازی ═══════════════════════════
# (کاهش ۳۰٪ روی همهٔ پاداش‌ها توسط فرعون اعظم اعمال شده — اعداد نهایی همین‌هاست)

SHADOW_ALIASES = [
    "عقرب سیاه", "شغال شب", "کبری نیل", "تمساح سرخ", "شاهین سیاه",
    "عقاب کوه", "مار زهرآلود", "گرگ صحرا", "پلنگ نیل", "شیر صحرا",
]

# 💰 بخش ۶: جایزهٔ شکارچی بر اساس روزِ شکار (کاهشی)
SHADOW_HUNTER_REWARDS = {  # V187: نرف اقتصادی ~۶۵٪ — شکار سایه باید «دستاورد» باشد نه ماشین پول
    1: 3_500_000, 2: 2_400_000, 3: 1_700_000, 4: 1_100_000,
    5: 700_000, 6: 350_000, 7: 120_000,
}

# 💎 بخش ۷: پاداش روزانهٔ سایه (افزایشی) — جمع ۷ روز = ۲۱٫۵M
SHADOW_DAILY_REWARDS = {  # V187: نرف ~۵۰٪ — جمع ۷ روز از ۲۱٫۵M به ~۱۰٫۷M
    1: 80_000, 2: 180_000, 3: 350_000, 4: 700_000,
    5: 1_400_000, 6: 2_800_000, 7: 5_000_000,
}

# 💀 بخش ۸: کسر پله‌ای از کیسه وقتی سایه لو برود
SHADOW_EXPOSURE_CUT_PCT = {1: 10, 2: 20, 3: 30, 4: 40, 5: 50, 6: 60, 7: 70}

# ⚔️ بخش ۱۱ قدرت ۱: درصد دزدی + سقف هر حمله بر اساس روز
SHADOW_THEFT = {  # V187: سقف سرقت ~۵۵٪ کمتر — دزدی از زیر دست سایه‌ها منصفانه‌تر شد
    1: (1, 150_000), 2: (2, 300_000), 3: (3, 600_000), 4: (4, 900_000),
    5: (5, 1_500_000), 6: (7, 2_400_000), 7: (10, 4_500_000),
}

# 📢 بخش ۱۵: مجازات روزانهٔ کاربران وقتی «هیچ سایه‌ای لو نرود»
SHADOW_USER_PUNISHMENT = {
    1: {"gold": 1},
    2: {"gold": 2},
    3: {"gold": 3, "wheat": 1},
    4: {"gold": 5, "wheat": 3},
    5: {"gold": 7, "wheat": 5, "stone": 2},
    6: {"gold": 10, "wheat": 7, "stone": 5},
    7: {"gold": 15, "wheat": 10, "stone": 7, "wood": 7},
}

# 🏆 بخش ۲۰: پاداش پله‌ای شکارچی‌های برتر پایان هفته
# (gold, swords, soldiers, wolves, priests, elephants, meat)
SHADOW_RANK_REWARDS = {
    1: (35_000, 350, 140, 210, 70, 18, 35_000),
    2: (21_000, 210, 84, 126, 42, 10, 21_000),
    3: (14_000, 140, 56, 84, 28, 7, 14_000),
    4: (7_000, 70, 28, 42, 14, 3, 7_000),      # رتبه ۴ و ۵
    6: (3_500, 35, 14, 21, 7, 2, 3_500),       # رتبه ۶ تا ۱۰
}

# 🎁 هدیهٔ عمومی پایان هفته (به همهٔ کاربران)
SHADOW_PUBLIC_GIFT = {
    "gold": 35_000, "wheat": 7_000, "stone": 3_500, "wood": 3_500,
    "credit": 35, "meat": 0,
}
SHADOW_GIFT_ITEMS = ["انگشتر فرعونی", "طلسم نیل", "کتیبهٔ طلا", "مُهر سایه‌ها", "شمشیر آیینی"]

# 🎉 بخش ۲۱: جشن پیروزی — هر پیام در ۱ ساعت
SHADOW_CELEBRATION_HOURS = 1
SHADOW_CELEBRATION_MSG_GOLD = 3_500
SHADOW_CELEBRATION_MSG_CAP = 20  # سقف ضداسپم به‌ازای هر کاربر در جشن

# ⚔️ قدرت‌ها: هزینه (از کیسهٔ شخصی) + کول‌داون ساعت + سقف هفتگی
SHADOW_POWERS = {
    "attack":     {"name": "حملهٔ ناشناس",   "icon": "⚔️", "cost": 0,        "cd_hours": 1,   "weekly": None},
    "vote":       {"name": "رأی‌گیری مخفی",  "icon": "🗳️", "cost": 0,        "cd_hours": 6,   "weekly": None},
    "spy":        {"name": "جاسوسی داخلی",   "icon": "🕵️", "cost": 2_000_000,  "cd_hours": 24,  "weekly": None},
    "deal":       {"name": "معامله با شکارچی", "icon": "🤝", "cost": 10_000_000, "cd_hours": 48,  "weekly": None},
    "falseclue":  {"name": "سرنخ دروغ",      "icon": "🌀", "cost": 1_000_000,  "cd_hours": 12,  "weekly": None},
    "revenge":    {"name": "انتقام",         "icon": "🔥", "cost": 0,        "cd_hours": 0,   "weekly": 1},
    "face":       {"name": "تغییر چهره",     "icon": "🎭", "cost": 5_000_000,  "cd_hours": 0,   "weekly": 1},
    "silence":    {"name": "سکوت مطلق",      "icon": "🔇", "cost": 3_000_000,  "cd_hours": 0,   "weekly": 3},
}

SHADOW_ATTACK_COOLDOWN_HOURS = 1
SHADOW_MAX_ATTACKS_PER_DAY = 24
SHADOW_MIN_VICTIM_GOLD = 10_000   # قربانی حداقل این مقدار طلا داشته باشد
SHADOW_HUNT_FAIL_GOLD = 1_000_000      # 💀 جریمهٔ شکار ناموفق
SHADOW_HUNT_FAIL_FINE = 500_000        # جریمهٔ اضافهٔ ۳ اشتباه
SHADOW_HUNT_FAIL_LIMIT = 3             # حداکثر اتهام اشتباه در هفته
SHADOW_HUNT_BAN_HOURS = 24             # محرومیت بعد از ۳ اشتباه
SHADOW_REVENGE_DRAIN = 2_000_000       # انتقام: آن‌قدر از شکارچی می‌گیرد
SHADOW_SILENCE_HOURS = 24              # سکوت مطلق: ۲۴ ساعت از سرنخ حذف می‌شود
SHADOW_MIN_LEVEL = 5
SHADOW_MIN_DAYS_MEMBER = 30
SHADOW_RECENT_SHADOW_DAYS = 30

# تعداد سایه بر اساس تعداد کاربران واجد شرایط (V145 — جدول جدید مالک)
# بیش از ۲۰ → ۷ | ۱۵-۲۰ → ۵ | ۱۰-۱۵ → ۴ | ۵-۱۰ → ۳ | ۲-۵ → ۲ | ۱ → ۱
SHADOW_COUNT_TABLE = [(21, 7), (15, 5), (10, 4), (5, 3), (2, 2), (1, 1)]


def shadow_count_for(eligible_n):
    for threshold, count in SHADOW_COUNT_TABLE:
        if eligible_n >= threshold:
            return count
    return 0  # صفر واجد → سیستم غیرفعال


def fmt_gold(n):
    """قالب‌بندی طلا با جداکنندهٔ هزارگان فارسی: ۱۰٫۵۰۰٫۰۰۰"""
    from utils.helpers import to_persian_num
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 0
    return to_persian_num(f"{n:,}").replace(",", "٫")


# ═══════════════════ shadow_chats.db — دیتابیس موقت چت ═══════════════════
_shadow_conn = None

SHADOW_CHAT_SCHEMA = """
CREATE TABLE IF NOT EXISTS shadow_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_id TEXT NOT NULL,
    sender_alias TEXT NOT NULL,
    sender_user_id INTEGER,
    message TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shadow_meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE INDEX IF NOT EXISTS idx_messages_week ON shadow_messages(week_id);
CREATE INDEX IF NOT EXISTS idx_messages_expires ON shadow_messages(expires_at);
"""


async def get_shadow_db():
    """اتصال اختصاصی shadow_chats.db — کاملاً جدا از دیتابیس اصلی"""
    global _shadow_conn
    if _shadow_conn is None:
        conn = await aiosqlite.connect(SHADOW_DB_PATH, timeout=30)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode=DELETE")
        await conn.execute("PRAGMA synchronous=NORMAL")
        await conn.execute("PRAGMA busy_timeout=30000")
        _shadow_conn = conn
    return _shadow_conn


async def close_shadow_db():
    global _shadow_conn
    if _shadow_conn is not None:
        real = _shadow_conn
        _shadow_conn = None
        try:
            await real.close()
        except Exception as e:
            logger.warning(f"close_shadow_db: {e}")


async def init_shadow_db():
    try:
        sdb = await get_shadow_db()
        await sdb.executescript(SHADOW_CHAT_SCHEMA)
        await sdb.commit()
    except Exception as e:
        logger.error(f"init_shadow_db: {e}")


async def reset_shadow_db():
    """بخش ۱۹: پاکسازی هفتگی — کل فایل دیتابیس چت حذف و از نو ساخته می‌شود"""
    import asyncio as _aio
    global _shadow_conn
    try:
        await close_shadow_db()
    except Exception:
        pass
    try:
        if os.path.exists(SHADOW_DB_PATH):
            os.remove(SHADOW_DB_PATH)
    except Exception as e:
        logger.error(f"reset_shadow_db remove: {e}")
    await init_shadow_db()
    logger.info("✅ Shadow DB reset")


async def add_shadow_message(week_id, sender_alias, sender_user_id, message):
    """پیام مخفی + انقضای ۶ ساعته خودکار"""
    try:
        sdb = await get_shadow_db()
        sent = now_utc()
        expires = sent + timedelta(hours=60)  # V152: ۶۰ ساعت (فرمان مالک)
        await sdb.execute(
            "INSERT INTO shadow_messages (week_id, sender_alias, sender_user_id, message, sent_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (week_id, sender_alias, sender_user_id, message[:500], sent.isoformat(), expires.isoformat())
        )
        await sdb.commit()
        return True
    except Exception as e:
        logger.error(f"add_shadow_message: {e}")
        return False


async def get_shadow_messages(week_id, limit=10):
    try:
        sdb = await get_shadow_db()
        async with sdb.execute(
            "SELECT * FROM shadow_messages WHERE week_id = ? AND expires_at > ? "
            "ORDER BY id DESC LIMIT ?",
            (week_id, now_utc().isoformat(), limit)
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in reversed(rows)]  # قدیمی → جدید
    except Exception as e:
        logger.error(f"get_shadow_messages: {e}")
        return []


async def delete_user_messages(sender_user_id):
    """اگر سایه لو برود، پیام‌هایش می‌سوزد (بخش ۱۲)"""
    try:
        sdb = await get_shadow_db()
        await sdb.execute("DELETE FROM shadow_messages WHERE sender_user_id = ?", (sender_user_id,))
        await sdb.commit()
    except Exception as e:
        logger.error(f"delete_user_messages: {e}")


async def cleanup_expired_messages():
    """تیک ساعتی پاکسازی پیام‌های منقضی‌شده"""
    try:
        sdb = await get_shadow_db()
        await sdb.execute("DELETE FROM shadow_messages WHERE expires_at <= ?", (now_utc().isoformat(),))
        await sdb.commit()
    except Exception as e:
        logger.error(f"cleanup_expired_messages: {e}")


async def set_smeta(key, value):
    try:
        sdb = await get_shadow_db()
        await sdb.execute(
            "INSERT INTO shadow_meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value))
        )
        await sdb.commit()
    except Exception as e:
        logger.error(f"set_smeta: {e}")


async def get_smeta(key, default=None):
    try:
        sdb = await get_shadow_db()
        async with sdb.execute("SELECT value FROM shadow_meta WHERE key = ?", (key,)) as cur:
            row = await cur.fetchone()
        return row["value"] if row else default
    except Exception as e:
        logger.error(f"get_smeta: {e}")
        return default


# ═══════════════════ جداول اصلی: هفته / اعضا / کیسه ═══════════════════

async def get_active_week(db):
    """هفتهٔ فعال (status='active') یا None — sqlite3.Row برمی‌گردد"""
    try:
        async with db.execute(
            "SELECT * FROM shadow_weeks WHERE status = 'active' ORDER BY started_at DESC LIMIT 1"
        ) as cur:
            return await cur.fetchone()
    except Exception as e:
        logger.error(f"get_active_week: {e}")
        return None


async def get_week_members(db, week_id, status="active"):
    """اعضای سایهٔ هفته — لیست dict"""
    try:
        sql = "SELECT * FROM shadow_members WHERE week_id = ?"
        params = [week_id]
        if status:
            sql += " AND status = ?"
            params.append(status)
        async with db.execute(sql, params) as cur:
            return [dict(r) for r in await cur.fetchall()]
    except Exception as e:
        logger.error(f"get_week_members: {e}")
        return []


async def get_shadow_member(db, week_id, user_id):
    try:
        async with db.execute(
            "SELECT * FROM shadow_members WHERE week_id = ? AND user_id = ?",
            (week_id, user_id)
        ) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None
    except Exception as e:
        logger.error(f"get_shadow_member: {e}")
        return None


async def is_active_shadow(db, user_id, week=None):
    """آیا این کاربر همین الان سایهٔ فعالی است؟"""
    try:
        week = week or await get_active_week(db)
        if not week:
            return False
        m = await get_shadow_member(db, week["week_id"], user_id)
        return bool(m and m.get("status") == "active")
    except Exception as e:
        logger.error(f"is_active_shadow: {e}")
        return False


async def get_bag(db, week_id, user_id, create=False, alias_info=None):
    """کیسهٔ شخصی سایه — اگر create=True بسازد"""
    try:
        async with db.execute(
            "SELECT * FROM shadow_bags WHERE week_id = ? AND user_id = ?",
            (week_id, user_id)
        ) as cur:
            row = await cur.fetchone()
        if row:
            return dict(row)
        if create:
            await db.execute(
                "INSERT OR IGNORE INTO shadow_bags (user_id, week_id, personal_bag, shared_treasury, emergency_fund, updated_at) "
                "VALUES (?, ?, 0, 0, 0, ?)",
                (user_id, week_id, now_utc().isoformat())
            )
            await db.commit()
            return {"user_id": user_id, "week_id": week_id, "personal_bag": 0,
                    "shared_treasury": 0, "emergency_fund": 0, "updated_at": None}
        return None
    except Exception as e:
        logger.error(f"get_bag: {e}")
        return None


async def bag_add(db, week_id, user_id, amount):
    """افزودن (یا کسر با عدد منفی) به کیسهٔ شخصی — floor صفر"""
    try:
        await get_bag(db, week_id, user_id, create=True)
        await db.execute(
            "UPDATE shadow_bags SET personal_bag = MAX(0, personal_bag + ?), updated_at = ? "
            "WHERE week_id = ? AND user_id = ?",
            (int(amount), now_utc().isoformat(), week_id, user_id)
        )
        await db.commit()
        return True
    except Exception as e:
        logger.error(f"bag_add: {e}")
        return False


async def treasury_add(db, week_id, amount):
    """خزانهٔ مشترک فرقه — روی ردیف «استاد بزرگ» نگهداری می‌شود"""
    try:
        master = None
        async with db.execute(
            "SELECT user_id FROM shadow_members WHERE week_id = ? AND role = 'master' AND status = 'active' LIMIT 1",
            (week_id,)
        ) as cur:
            row = await cur.fetchone()
        if row:
            master = row["user_id"]
        else:
            async with db.execute(
                "SELECT user_id FROM shadow_members WHERE week_id = ? AND status = 'active' LIMIT 1",
                (week_id,)
            ) as cur:
                row = await cur.fetchone()
                if row:
                    master = row["user_id"]
        if master is None:
            return False
        await get_bag(db, week_id, master, create=True)
        await db.execute(
            "UPDATE shadow_bags SET shared_treasury = MAX(0, shared_treasury + ?), updated_at = ? "
            "WHERE week_id = ? AND user_id = ?",
            (int(amount), now_utc().isoformat(), week_id, master)
        )
        await db.commit()
        return True
    except Exception as e:
        logger.error(f"treasury_add: {e}")
        return False


async def fund_add(db, week_id, amount):
    """صندوق اضطراری — روی ردیف استاد بزرگ؛ اگر فعال نبود، اولین عضو فعال (هرگز پول گم نشود)"""
    try:
        async with db.execute(
            "SELECT user_id FROM shadow_members WHERE week_id = ? AND role = 'master' AND status = 'active' LIMIT 1",
            (week_id,)
        ) as cur:
            row = await cur.fetchone()
        master = row["user_id"] if row else None
        if master is None:
            async with db.execute(
                "SELECT user_id FROM shadow_members WHERE week_id = ? AND status = 'active' LIMIT 1",
                (week_id,)
            ) as cur:
                row = await cur.fetchone()
                if row:
                    master = row["user_id"]
        if master is None:
            return False
        await get_bag(db, week_id, master, create=True)
        await db.execute(
            "UPDATE shadow_bags SET emergency_fund = MAX(0, emergency_fund + ?), updated_at = ? "
            "WHERE week_id = ? AND user_id = ?",
            (int(amount), now_utc().isoformat(), week_id, master)
        )
        await db.commit()
        return True
    except Exception as e:
        logger.error(f"fund_add: {e}")
        return False


async def get_shared_balances(db, week_id):
    """مبالغ خزانه و صندوق اضطراری هفته"""
    try:
        async with db.execute(
            "SELECT MAX(shared_treasury) AS tr, MAX(emergency_fund) AS ef FROM shadow_bags WHERE week_id = ?",
            (week_id,)
        ) as cur:
            row = await cur.fetchone()
        return (row["tr"] or 0 if row else 0, row["ef"] or 0 if row else 0)
    except Exception as e:
        logger.error(f"get_shared_balances: {e}")
        return (0, 0)


# ═══════════════════ تنظیمات هفته (جدول shadow_settings) ═══════════════════

async def set_ssetting(db, key, value):
    try:
        await db.execute(
            "INSERT INTO shadow_settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value))
        )
        await db.commit()
    except Exception as e:
        logger.error(f"set_ssetting: {e}")


async def get_ssetting(db, key, default=None):
    try:
        async with db.execute("SELECT value FROM shadow_settings WHERE key = ?", (key,)) as cur:
            row = await cur.fetchone()
        return row["value"] if row else default
    except Exception as e:
        logger.error(f"get_ssetting: {e}")
        return default


async def del_ssetting(db, key):
    try:
        await db.execute("DELETE FROM shadow_settings WHERE key = ?", (key,))
        await db.commit()
    except Exception as e:
        logger.error(f"del_ssetting: {e}")


async def get_reward_mult(db):
    """ضریب پاداش جهانی (ابزار ادمین: «تنظیم پاداش») — پیش‌فرض ۱.۰"""
    try:
        v = await get_ssetting(db, "reward_mult", "1.0")
        m = float(v)
        if m < 0:
            m = 0.0
        if m > 100:
            m = 100.0
        return m
    except Exception:
        return 1.0


# ═══════════════════ لقب‌های ۷ روزه (بخش ۲۲) ═══════════════════

async def grant_title(db, user_id, title, icon="🎭", days=7, reason=None):
    """اعطای لقب — همه لقب‌ها حداکثر ۷ روزه؛ استثنا: ADMIN_ID (دائمی)"""
    try:
        now = now_utc()
        if user_id == ADMIN_ID:
            expires = now + timedelta(days=36500)  # ادمین: دائمی
        else:
            days = min(7, max(1, int(days)))
            expires = now + timedelta(days=days)
        await db.execute(
            "INSERT INTO user_titles (user_id, title, icon, category, granted_at, expires_at, reason, is_active) "
            "VALUES (?, ?, ?, 'shadow', ?, ?, ?, 1)",
            (user_id, title, icon, now.isoformat(), expires.isoformat(), reason)
        )
        await db.commit()
        return True
    except Exception as e:
        logger.error(f"grant_title: {e}")
        return False


async def get_active_titles(db, user_id):
    try:
        now = now_utc().isoformat()
        async with db.execute(
            "SELECT title, icon, expires_at FROM user_titles "
            "WHERE user_id = ? AND is_active = 1 AND (expires_at IS NULL OR expires_at > ?) "
            "ORDER BY id DESC LIMIT 6",
            (user_id, now)
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        logger.error(f"get_active_titles: {e}")
        return []


async def titles_line(db, user_id):
    """خط لقب‌ها برای پروفایل — V214 (فرمان مالک): فقط ۳ لقبِ آخر تا پروفایل شلوغ نشود"""
    try:
        titles = await get_active_titles(db, user_id)
        if not titles:
            return ""
        shown = titles[-3:]  # V214: ۳ لقبِ آخر
        parts = [f"{t.get('icon') or '🎭'} {t['title']}" for t in shown]
        extra = len(titles) - len(shown)
        tail = f" (+{extra} لقبِ دیگر)" if extra > 0 else ""
        return " |←🎭 لقب‌ها: " + " | ".join(parts) + tail + "\n"
    except Exception as e:
        logger.error(f"titles_line: {e}")
        return ""


async def expire_titles_tick(db):
    """تیک ساعتی انقضای لقب‌ها — ادمین معاف است"""
    try:
        now = now_utc().isoformat()
        cur = await db.execute(
            "UPDATE user_titles SET is_active = 0 "
            "WHERE is_active = 1 AND expires_at <= ? AND user_id != ?",
            (now, ADMIN_ID)
        )
        await db.commit()
        return cur.rowcount if cur else 0
    except Exception as e:
        logger.error(f"expire_titles_tick: {e}")
        return 0


# ═══════════════════ انتخاب سایه‌ها (بخش ۵) ═══════════════════

async def pick_eligible_users_detailed(db):
    """V143: کاربران واجد شرایط + قیف تشخیصی کامل
    (ریشه‌درمانیِ «میگه شروع شد ولی شروع نشده»: ادمین حالا می‌بیند دقیقاً
    چند نفر در هر فیلتر حذف شدند و چرا سیستم فعال نشد)
    خروجی: (eligible_list, stats_dict)
    stats = {total, blocked, no_activity, no_register, active7, old30, lvl5,
             passed_base, by_recent, eligible, test_admin_added}"""
    now = now_utc()
    week_ago = (now - timedelta(days=7)).isoformat()
    month_ago = (now - timedelta(days=SHADOW_MIN_DAYS_MEMBER)).isoformat()
    cutoff_iso = (now - timedelta(days=SHADOW_RECENT_SHADOW_DAYS)).isoformat()
    stats = {"total": 0, "blocked": 0, "no_activity": 0, "no_register": 0,
             "active7": 0, "old30": 0, "lvl5": 0, "passed_base": 0,
             "by_recent": 0, "eligible": 0, "test_admin_added": False}
    try:
        # قیف تشخیصی — ۵ شمارش تجمیعی ارزان (مقیاس‌پذیر تا ۱۰۰ هزار کاربر)
        async with db.execute("SELECT COUNT(*) c FROM users") as cur:
            stats["total"] = (await cur.fetchone())["c"]
        async with db.execute("SELECT COUNT(*) c FROM users WHERE is_blocked != 0") as cur:
            stats["blocked"] = (await cur.fetchone())["c"]
        async with db.execute(
            "SELECT COUNT(*) c FROM users WHERE is_blocked = 0 AND (last_active IS NULL OR last_active < ?)",
            (week_ago,)
        ) as cur:
            stats["no_activity"] = (await cur.fetchone())["c"]
        async with db.execute(
            "SELECT COUNT(*) c FROM users WHERE is_blocked = 0 AND (registered_at IS NULL OR registered_at > ?)",
            (month_ago,)
        ) as cur:
            stats["no_register"] = (await cur.fetchone())["c"]
        async with db.execute(
            "SELECT COUNT(*) c FROM users WHERE is_blocked = 0 AND last_active IS NOT NULL AND last_active >= ?",
            (week_ago,)
        ) as cur:
            stats["active7"] = (await cur.fetchone())["c"]
        async with db.execute(
            "SELECT COUNT(*) c FROM users WHERE is_blocked = 0 AND registered_at IS NOT NULL AND registered_at <= ?",
            (month_ago,)
        ) as cur:
            stats["old30"] = (await cur.fetchone())["c"]
        async with db.execute(
            "SELECT COUNT(*) c FROM users WHERE is_blocked = 0 AND last_active IS NOT NULL AND last_active >= ? "
            "AND registered_at IS NOT NULL AND registered_at <= ? AND COALESCE(player_level,1) >= ?",
            (week_ago, month_ago, SHADOW_MIN_LEVEL)
        ) as cur:
            stats["passed_base"] = (await cur.fetchone())["c"]
        async with db.execute(
            "SELECT COUNT(DISTINCT user_id) c FROM shadow_members WHERE joined_at >= ?", (cutoff_iso,)
        ) as cur:
            stats["by_recent"] = (await cur.fetchone())["c"]

        # سایه‌های ۳۰ روز اخیر (هر وضعیتی) دوباره انتخاب نمی‌شوند
        recent = set()
        async with db.execute(
            "SELECT DISTINCT user_id FROM shadow_members WHERE joined_at >= ?", (cutoff_iso,)
        ) as cur:
            for r in await cur.fetchall():
                recent.add(r["user_id"])
        params = [week_ago, month_ago]
        admin_clause = ""
        if not TEST_MODE:
            admin_clause = " AND user_id != ?"
            params.append(ADMIN_ID)
        sql = (
            "SELECT user_id, first_name, username, COALESCE(player_level,1) AS lvl FROM users "
            "WHERE is_blocked = 0 AND last_active IS NOT NULL AND last_active >= ? "
            "AND registered_at IS NOT NULL AND registered_at <= ?"
            + admin_clause
        )
        eligible = []
        async with db.execute(sql, params) as cur:
            rows = await cur.fetchall()
        for r in rows:
            if r["user_id"] in recent:
                continue
            # شرایط سطح: ادمین در TEST_MODE همیشه واجد است
            if not (TEST_MODE and r["user_id"] == ADMIN_ID) and r["lvl"] < SHADOW_MIN_LEVEL:
                continue
            eligible.append(dict(r))
        # V143: TEST_MODE → ادمین از «همهٔ» فیلترها معاف است (فعالیت، سابقه، سطح، سابقهٔ سایه‌شدن)
        # این همان باگ بود: ادمینِ تازه‌ثبت‌نام‌شده قربانی فیلتر ۳۰ روز می‌شد و هفته بی‌سایه می‌ماند
        if TEST_MODE:
            has_admin = any(u["user_id"] == ADMIN_ID for u in eligible)
            if not has_admin:
                async with db.execute(
                    "SELECT user_id, first_name, username, COALESCE(player_level,1) AS lvl "
                    "FROM users WHERE user_id = ? AND is_blocked = 0", (ADMIN_ID,)
                ) as cur:
                    admin_row = await cur.fetchone()
                if admin_row:
                    eligible.append(dict(admin_row))
                    stats["test_admin_added"] = True
        stats["eligible"] = len(eligible)
        return eligible, stats
    except Exception as e:
        logger.error(f"pick_eligible_users_detailed: {e}", exc_info=True)
        return [], stats


async def pick_eligible_users(db):
    """کاربران واجد شرایط سایه‌شدن (سازگار با V142 — لیست ساده)"""
    eligible, _stats = await pick_eligible_users_detailed(db)
    return eligible


async def start_week(db, week_type="auto", reset_by=None):
    """شروع هفتهٔ جدید + انتخاب سایه‌ها.
    خروجی موفق: (week_dict, selected_list)
    خروجی ناموفق: (None, {"reason": "not_enough"|"duplicate", ...}) — V143: دیکشنری غنی با قیف تشخیصی"""
    import random
    now = now_utc()
    sat = _saturday_start_iran()
    if week_type == "admin":
        week_id = f"W{sat.strftime('%Y%m%d')}R{now.strftime('%H%M%S%f')}"
    else:
        week_id = f"W{sat.strftime('%Y%m%d')}"
    ends_at = now + timedelta(days=7)
    # next_auto_start: بعد از پایان این هفته، هفتهٔ بعد «شنبهٔ ۰۰:۰۰» شروع می‌شود
    next_auto = next_saturday_midnight_iran(ends_at.astimezone(IRAN_TZ)).isoformat()
    try:
        await db.execute(
            "INSERT OR IGNORE INTO shadow_weeks (week_id, week_type, started_at, ends_at, reset_by, status, next_auto_start) "
            "VALUES (?, ?, ?, ?, ?, 'active', ?)",
            (week_id, week_type, now.isoformat(), ends_at.isoformat(), reset_by, next_auto)
        )
        await db.commit()
        async with db.execute("SELECT * FROM shadow_weeks WHERE week_id = ?", (week_id,)) as cur:
            row = await cur.fetchone()
        if not row or row["status"] != "active":
            # V142-FIX: اگر شنبهٔ جاری قبلاً هفته‌ای ساخته/لغو شده (PK تکراری)،
            # هفتهٔ خودکار با پسوند یکتا دوباره تلاش می‌کند — سیستم هیچ‌وقت بی‌هفته نمی‌ماند
            if week_type == "auto":
                week_id = f"W{sat.strftime('%Y%m%d')}R{now.strftime('%H%M%S%f')}"
                await db.execute(
                    "INSERT OR IGNORE INTO shadow_weeks (week_id, week_type, started_at, ends_at, reset_by, status, next_auto_start) "
                    "VALUES (?, ?, ?, ?, ?, 'active', ?)",
                    (week_id, week_type, now.isoformat(), ends_at.isoformat(), reset_by, next_auto)
                )
                await db.commit()
                async with db.execute("SELECT * FROM shadow_weeks WHERE week_id = ?", (week_id,)) as cur:
                    row = await cur.fetchone()
            if not row or row["status"] != "active":
                return None, {"reason": "duplicate"}  # هفته همین الان توسط تیک دیگری شروع شده
        week = dict(row)
        # انتخاب سایه‌ها (V143: با قیف تشخیصی کامل)
        eligible, stats = await pick_eligible_users_detailed(db)
        # V205 (فرمان مالک): همیشه ۷ سایه — مگر کلِ کاربرانِ امپراتوری زیرِ ۱۰ نفر باشد
        n_want = 7
        try:
            async with db.execute("SELECT COUNT(*) FROM users") as _cur_n:
                _total_users = (await _cur_n.fetchone())[0]
            if _total_users < 10:
                n_want = max(1, _total_users - 1)
        except Exception:
            n_want = shadow_count_for(len(eligible))
        # V143: هفتهٔ اجباری ادمین — اگر حداقل ۱ واجد باشد، حتی ۱ سایه هم کافی است
        # (ریشه‌درمانی: ادمین ریست می‌زند، سیستم به‌جای شروعِ واقعی بی‌صدا غیرفعال می‌شد)
        if week_type == "admin" and eligible:
            n_want = max(1, n_want)
        if n_want < 1:
            await db.execute("UPDATE shadow_weeks SET status = 'disabled' WHERE week_id = ?", (week_id,))
            await db.commit()
            await set_ssetting(db, "next_auto_start",
                               next_saturday_midnight_iran().isoformat())
            return None, {"reason": "not_enough", "stats": stats}
        chosen = eligible if len(eligible) <= n_want else random.sample(eligible, n_want)
        aliases = SHADOW_ALIASES[:]
        random.shuffle(aliases)
        selected = []
        master_idx = random.randrange(len(chosen))
        for i, u in enumerate(chosen):
            alias = aliases[i % len(aliases)]
            role = "master" if i == master_idx else "member"
            await db.execute(
                "INSERT OR IGNORE INTO shadow_members (week_id, user_id, alias, role, joined_at, status, satisfaction) "
                "VALUES (?, ?, ?, ?, ?, 'active', 100)",
                (week_id, u["user_id"], alias, role, now.isoformat())
            )
            selected.append({"user_id": u["user_id"], "alias": alias, "role": role})
        await db.commit()
        # پاک‌سازی تنظیمات روزِ قبلی
        await set_ssetting(db, f"clue_done_{week_id}", "")
        await set_ssetting(db, f"punish_done_{week_id}", "")
        return week, selected
    except Exception as e:
        logger.error(f"start_week: {e}", exc_info=True)
        return None, {"reason": "error", "error": str(e)}
