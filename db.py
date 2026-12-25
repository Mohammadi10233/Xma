"""دیتابیس ربات امپراطوری مصر فرعونیان - اتصال دائمی مشترک (V133 + ترمیم خودکار V135)"""
import asyncio
import aiosqlite
import json
import logging
from datetime import datetime, timedelta, timezone
from config import DB_PATH, ADMIN_ID

logger = logging.getLogger(__name__)

# V149-FIX: مرز اعداد ۶۴بیتی SQLite — هیچ int بزرگ‌تر از این نباید به DB برسد
SQLITE_INT_MAX = 9_000_000_000_000_000_000   # 9e18 (کمی پایین‌تر از سقف واقعی 9.223e18)
SQLITE_INT_MIN = -SQLITE_INT_MAX


class SharedConn:
    """V133: پروکسیِ یک اتصال دائمی مشترک — ریشه‌ای‌ترین فیکس بات.

    علت: هر aiosqlite.connect() یک «ترد» جدید می‌سازد؛ قبلاً برای هر دستور/تیک
    یک اتصال جدید باز می‌شد و هر مسیری که بین get_db و db.close() خطا می‌خورد
    تردش برای همیشه لو می‌رفت → انباشت تردها → RuntimeError: can't start new thread
    روی هاست‌های محدود (کانتینر/Pterodactyl) → قفل دیتابیس و کرش کامل بات.

    حالا کل بات فقط «یک» اتصال و «یک» ترد دیتابیس دارد (هیچ‌وقت تمام نمی‌شود).
    close() روی این پروکسی عمداً بی‌اثر است؛ بستن واقعی فقط با close_db().
    همهٔ متدها (execute/commit/executescript/total_changes/row_factory/...) به
    اتصال واقعی پاس داده می‌شوند."""

    def __init__(self, conn):
        object.__setattr__(self, "_conn", conn)

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def __setattr__(self, name, value):
        if name == "_conn":
            object.__setattr__(self, name, value)
        else:
            setattr(self._conn, name, value)

    async def close(self):
        """بی‌اثر — اتصال مشترک باز می‌ماند (بستن واقعی فقط close_db)"""
        pass

    # ---------- V135: ترمیم خودکار اتصال مرده ----------
    # اگر اتصال به هر دلیلی غیرقابل‌استفاده شود (بسته‌شده، خطای disk I/O،...) به‌جای
    # اینکه «همین ارور» برای هر دستور تکرار شود، اتصال تازه ساخته و همان عملیات
    # یک بار دیگر اجرا می‌شود. هیچ هندلری متوجه چیزی نمی‌شود.
    @staticmethod
    def _is_dead_conn_error(e):
        s = str(e).lower()
        # aiosqlite 0.22: «no active connection» / «Connection closed» + sqlite3: «closed database»
        return ("closed" in s or "no active connection" in s or "disk i/o" in s)

    async def _healed_call(self, fname, *args, **kwargs):
        """برای متدهای سادهٔ همبرگشتی (commit/executescript/...) —
        اگر اتصال مرده بود ترمیم و همان عملیات یک بار دیگر اجرا می‌شود."""
        try:
            return await getattr(self._conn, fname)(*args, **kwargs)
        except Exception as e:
            if not self._is_dead_conn_error(e):
                raise
            logger.warning(f"SharedConn: dead connection on {fname} ({e}) → rebuilding shared connection")
            fresh = await heal_shared_conn(self)
            return await getattr(fresh._conn, fname)(*args, **kwargs)

    def execute(self, sql, parameters=None):
        """V135: دقیقاً همان قرارداد aiosqlite — خروجی هم «await db.execute(...)»
        و هم «async with db.execute(...) as cur» را پشتیبانی می‌کند (پروکسیِ نتیجه)
        با این تفاوت که اگر اتصال مرده باشد، ترمیم و دوباره اجرا می‌شود."""
        return _ExecProxy(self, sql, parameters)

    async def executescript(self, sql_script):
        return await self._healed_call("executescript", sql_script)

    async def commit(self):
        return await self._healed_call("commit")


class _ExecProxy:
    """V135: پروکسیِ نتیجهٔ db.execute با ترمیم خودکار.
    aiosqlite خروجی execute را تنبل می‌سازد (هم await و هم async-with)؛
    خطای «اتصال مرده» موقع await/enter بیرون می‌آید، پس پروکسی دقیقاً همان‌جا
    می‌گیردش، اتصال را ترمیم می‌کند و همان کوئری را روی اتصال تازه اجرا می‌کند."""
    __slots__ = ("_shared", "_sql", "_params", "_active")

    def __init__(self, shared, sql, params):
        self._shared = shared
        self._sql = sql
        self._params = params
        self._active = None

    def _is_dead(self, e):
        return SharedConn._is_dead_conn_error(e)

    def __await__(self):
        return self._await_impl().__await__()

    async def _await_impl(self):
        result = self._shared._conn.execute(self._sql, self._params)
        try:
            return await result
        except Exception as e:
            if not self._is_dead(e):
                raise
            logger.warning(f"SharedConn: dead connection on execute → healing and retrying")
            fresh = await heal_shared_conn(self._shared)
            return await fresh._conn.execute(self._sql, self._params)

    async def __aenter__(self):
        self._active = self._shared._conn.execute(self._sql, self._params)
        try:
            return await self._active.__aenter__()
        except Exception as e:
            if not self._is_dead(e):
                raise
            logger.warning(f"SharedConn: dead connection on execute → healing and retrying")
            fresh = await heal_shared_conn(self._shared)
            self._active = fresh._conn.execute(self._sql, self._params)
            return await self._active.__aenter__()

    async def __aexit__(self, *exc):
        if self._active is None:
            return None
        return await self._active.__aexit__(*exc)


_heal_lock = asyncio.Lock()


async def heal_shared_conn(old_shared):
    """V135: ترمیم اتصال مشترک مرده — SharedConn تازه برمی‌گرداند.
    اگه coroutine دیگری همزمان ترمیم کرده باشد همان را برمی‌گردانیم (بدون دوباره‌کاری)."""
    global _shared_conn
    async with _heal_lock:
        if _shared_conn is not None and _shared_conn is not old_shared:
            return _shared_conn  # کسی دیگر ترمیم کرده
        if old_shared is None or not getattr(old_shared._conn, "_running", True):
            # نکتهٔ حیاتی: close() روی اتصالِ ازقبل‌بسته هنگ می‌کند (ترد مرده دیگر
            # صف را نمی‌خواند) — فقط ارجاع سراسری را پاک کن
            _shared_conn = None
        else:
            try:
                await asyncio.wait_for(close_db(), timeout=5)
            except Exception:
                pass
    return await get_db()


_shared_conn = None


async def get_db():
    """اتصال دائمی مشترک — یک اتصال/یک ترد برای کل بات (V133)
    اگه اتصال به هر دلیل بسته شده باشه (close_db) خودکار دوباره ساخته می‌شه."""
    global _shared_conn
    if _shared_conn is None:
        conn = await aiosqlite.connect(DB_PATH, timeout=30)
        conn.row_factory = aiosqlite.Row
        # DELETE mode به جای WAL - روی اندروید مطمئن‌تره
        await conn.execute("PRAGMA journal_mode=DELETE")
        # V133: NORMAL به جای FULL — فشرده‌نویسی کمتر = فلاش‌بکست سنگین‌تر نمی‌شه
        await conn.execute("PRAGMA synchronous=NORMAL")
        await conn.execute("PRAGMA busy_timeout=30000")
        await conn.execute("PRAGMA temp_store=MEMORY")
        _shared_conn = SharedConn(conn)
    return _shared_conn


async def close_db():
    """V133: بستن واقعی اتصال مشترک (فقط برای خاموش‌کردن/تست) —
    فراخوانی بعدی get_db اتصال تازه می‌سازد.
    V135: با تایم‌اوت محافظت می‌شود — close() روی اتصال نیمه‌مرده می‌تواند هنگ کند."""
    global _shared_conn
    if _shared_conn is not None:
        real = _shared_conn._conn
        _shared_conn = None
        try:
            await asyncio.wait_for(real.close(), timeout=5)
        except Exception as e:
            logger.warning(f"close_db: {e}")


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
    gold INTEGER DEFAULT 100, dbn INTEGER DEFAULT 200, wheat INTEGER DEFAULT 50,
    stone INTEGER DEFAULT 50, wood INTEGER DEFAULT 0, credit INTEGER DEFAULT 0,
    wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0, pure_wins INTEGER DEFAULT 0,
    political_rank INTEGER DEFAULT 0, military_rank INTEGER DEFAULT 0,
    is_admin INTEGER DEFAULT 0, is_jailed INTEGER DEFAULT 0, jail_until TEXT,
    is_frozen INTEGER DEFAULT 0, freeze_until TEXT, is_blocked INTEGER DEFAULT 0,
    is_married INTEGER DEFAULT 0, spouse_id INTEGER, last_daily_reward TEXT,
    last_steal TEXT, last_reproduction TEXT, last_hidden_change TEXT,
    shield_count INTEGER DEFAULT 0, shield_type TEXT, shield_until TEXT, sword_count INTEGER DEFAULT 1,
    shield_destroy_type TEXT, shield_destroy_until TEXT,
    shield_attack_type TEXT, shield_attack_until TEXT,
    last_active TEXT, registered_at TEXT, hidden_id TEXT,
    baby_gender TEXT, baby_due_date TEXT, prestige INTEGER DEFAULT 0,
    egg_daily_count INTEGER DEFAULT 0, egg_daily_date TEXT,
    last_slogan TEXT, pyramids_stars INTEGER DEFAULT 0,
    pbox_daily_count INTEGER DEFAULT 0, pbox_daily_date TEXT
);
CREATE TABLE IF NOT EXISTS buildings (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, type TEXT,
    level INTEGER DEFAULT 1, last_collected TEXT, stored INTEGER DEFAULT 0,
    UNIQUE(user_id, type)
);
CREATE TABLE IF NOT EXISTS battles (
    id INTEGER PRIMARY KEY AUTOINCREMENT, attacker_id INTEGER, defender_id INTEGER,
    chat_id INTEGER, status TEXT DEFAULT 'pending', message_id INTEGER,
    started_at TEXT, ended_at TEXT, winner_id INTEGER, gold_looted INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS referrals (
    id INTEGER PRIMARY KEY AUTOINCREMENT, referrer_id INTEGER NOT NULL,
    invited_id INTEGER UNIQUE NOT NULL, at TEXT
);
CREATE TABLE IF NOT EXISTS marriages (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user1_id INTEGER, user2_id INTEGER,
    married_at TEXT, divorced INTEGER DEFAULT 0, divorced_at TEXT
);
CREATE TABLE IF NOT EXISTS children (
    id INTEGER PRIMARY KEY AUTOINCREMENT, parent_id INTEGER, mother_id INTEGER,
    father_id INTEGER, name TEXT, gender TEXT, born_at TEXT, is_twin INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS pets (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, pet_type TEXT,
    acquired_at TEXT, UNIQUE(user_id, pet_type)
);
-- V105: سیستم حیوانات جدید (HP، غذا، ماموریت)
CREATE TABLE IF NOT EXISTS user_pets (
    user_id INTEGER PRIMARY KEY,
    pet_type TEXT NOT NULL,
    hp INTEGER DEFAULT 100,
    max_hp INTEGER DEFAULT 100,
    status TEXT DEFAULT 'rest',  -- 'rest' یا 'mission'
    mission_id TEXT,
    mission_end TEXT,
    mission_start TEXT,
    mission_duration_hours REAL DEFAULT 0,
    mission_hp_cost INTEGER DEFAULT 0,
    last_mission_end TEXT,
    last_quote TEXT,
    last_quote_at TEXT,
    acquired_at TEXT,
    last_fed TEXT
);
-- V105: موجودی غذای حیوانات هر کاربر
CREATE TABLE IF NOT EXISTS pet_food (
    user_id INTEGER PRIMARY KEY,
    chick INTEGER DEFAULT 0,        -- جوجه (گربه)
    pigeon INTEGER DEFAULT 0,       -- کبوتر (شاهین)
    grass INTEGER DEFAULT 0,        -- علف (شتر)
    pharaoh_water INTEGER DEFAULT 0,-- آب فرعون (عقرب)
    dragon_energy INTEGER DEFAULT 0 -- انرژی اژدها (اژدهای نیل)
);
-- V105: وصیت‌نامه فرعونی
CREATE TABLE IF NOT EXISTS wills (
    user_id INTEGER PRIMARY KEY,
    content TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    is_public INTEGER DEFAULT 1,
    password TEXT
);
-- V117: سیستم فرشته‌ها
CREATE TABLE IF NOT EXISTS user_angels (
    user_id INTEGER PRIMARY KEY,
    angel_type TEXT NOT NULL,
    is_active INTEGER DEFAULT 1,
    purchased_at TEXT,
    last_action TEXT,
    last_xp TEXT,
    total_actions INTEGER DEFAULT 0,
    session_started TEXT
);
CREATE TABLE IF NOT EXISTS inventory (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, item_type TEXT,
    item_name TEXT, quantity INTEGER DEFAULT 1,
    UNIQUE(user_id, item_type, item_name)
);
CREATE TABLE IF NOT EXISTS quiz (
    id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT, option1 TEXT, option2 TEXT,
    option3 TEXT, option4 TEXT, correct_answer TEXT, category TEXT,
    used INTEGER DEFAULT 0, asked_at TEXT
);
CREATE TABLE IF NOT EXISTS quiz_answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, quiz_id INTEGER,
    answer TEXT, is_correct INTEGER, answered_at TEXT, UNIQUE(user_id, quiz_id)
);
CREATE TABLE IF NOT EXISTS stickers (
    event_name TEXT PRIMARY KEY, sticker_id TEXT, text TEXT
);
CREATE TABLE IF NOT EXISTS prices (
    item_name TEXT PRIMARY KEY, price INTEGER, inflation INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS groups (
    chat_id INTEGER PRIMARY KEY, title TEXT, registered_at TEXT
);
CREATE TABLE IF NOT EXISTS leagues (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, type TEXT,
    prize TEXT, top_n INTEGER DEFAULT 3, duration_hours INTEGER,
    started_at TEXT, ends_at TEXT, status TEXT DEFAULT 'active',
    winner1_id INTEGER, winner2_id INTEGER, winner3_id INTEGER,
    created_by INTEGER
);
CREATE TABLE IF NOT EXISTS league_progress (
    id INTEGER PRIMARY KEY AUTOINCREMENT, league_id INTEGER, user_id INTEGER,
    score INTEGER DEFAULT 0, UNIQUE(league_id, user_id)
);
CREATE TABLE IF NOT EXISTS league_participants (
    id INTEGER PRIMARY KEY AUTOINCREMENT, league_id INTEGER, user_id INTEGER,
    joined_at TEXT, initial_score INTEGER DEFAULT 0,
    UNIQUE(league_id, user_id)
);
CREATE TABLE IF NOT EXISTS broadcasts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, admin_id INTEGER, target TEXT,
    message TEXT, sent_at TEXT, status TEXT DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT,
    started_at TEXT, ended_at TEXT, payload TEXT
);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, username TEXT, first_name TEXT,
    message TEXT, created_at TEXT,
    status TEXT DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS army_units (
    user_id INTEGER, unit_type TEXT, count INTEGER DEFAULT 0,
    PRIMARY KEY (user_id, unit_type)
);
CREATE TABLE IF NOT EXISTS army_attacks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attacker_id INTEGER, defender_id INTEGER,
    started_at TEXT, ended_at TEXT, status TEXT DEFAULT 'pending',
    winner_id INTEGER, attacker_lost INTEGER DEFAULT 0, defender_lost INTEGER DEFAULT 0,
    looted_gold INTEGER DEFAULT 0, looted_wheat INTEGER DEFAULT 0,
    looted_stone INTEGER DEFAULT 0, looted_wood INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS defense_tower (
    user_id INTEGER, part TEXT, level INTEGER DEFAULT 0,
    PRIMARY KEY (user_id, part)
);
CREATE TABLE IF NOT EXISTS bank_deposits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, amount INTEGER, deposited_at TEXT,
    duration_days INTEGER, withdraw_at TEXT,
    interest_rate REAL DEFAULT 0.1, status TEXT DEFAULT 'active'
);
CREATE TABLE IF NOT EXISTS slogans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, chat_id INTEGER, slogan TEXT,
    said_at TEXT, reward_gold INTEGER DEFAULT 10, reward_wheat INTEGER DEFAULT 50
);
CREATE TABLE IF NOT EXISTS army_food (
    user_id INTEGER PRIMARY KEY,
    meat INTEGER DEFAULT 0, rosary INTEGER DEFAULT 0, chick INTEGER DEFAULT 0,
    last_fed TEXT
);
CREATE TABLE IF NOT EXISTS pyramids_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, chat_id INTEGER, started_at TEXT,
    status TEXT DEFAULT 'active', stage INTEGER DEFAULT 0,
    message_id INTEGER, path_seed INTEGER,
    collected_gold INTEGER DEFAULT 0, collected_wheat INTEGER DEFAULT 0,
    stars_earned INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS pyramids_stars (
    user_id INTEGER PRIMARY KEY,
    stars INTEGER DEFAULT 0, total_runs INTEGER DEFAULT 0,
    successful_runs INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS discounts (
    item_name TEXT PRIMARY KEY,
    discount_percent INTEGER DEFAULT 0,
    ends_at TEXT, created_by INTEGER
);
CREATE TABLE IF NOT EXISTS loans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, amount INTEGER, interest_rate REAL,
    taken_at TEXT, due_at TEXT, total_due INTEGER,
    status TEXT DEFAULT 'active', paid_at TEXT
);
CREATE TABLE IF NOT EXISTS pacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user1_id INTEGER, user2_id INTEGER,
    created_at TEXT, expires_at TEXT,
    status TEXT DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS tournaments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT, created_by INTEGER, created_at TEXT,
    status TEXT DEFAULT 'active', winner_id INTEGER
);
CREATE TABLE IF NOT EXISTS tournament_participants (
    tournament_id INTEGER, user_id INTEGER,
    joined_at TEXT, eliminated INTEGER DEFAULT 0,
    PRIMARY KEY (tournament_id, user_id)
);
-- ==================== سیستم پزشکی V73 ====================
CREATE TABLE IF NOT EXISTS medical_certificates (
    user_id INTEGER PRIMARY KEY,
    level INTEGER DEFAULT 0,
    purchased_at TEXT,
    clinic_level INTEGER DEFAULT 1,
    total_treatments INTEGER DEFAULT 0,
    successful_treatments INTEGER DEFAULT 0,
    total_earned INTEGER DEFAULT 0,
    rating_sum INTEGER DEFAULT 0,
    rating_count INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS diseases (
    id INTEGER PRIMARY KEY,
    name TEXT, level INTEGER, description TEXT,
    debuff_type TEXT, debuff_value INTEGER,
    duration_hours INTEGER, emoji TEXT
);
CREATE TABLE IF NOT EXISTS user_diseases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, disease_id INTEGER,
    infected_at TEXT, expires_at TEXT,
    status TEXT DEFAULT 'active',
    severity INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS medical_treatments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER, doctor_id INTEGER,
    disease_id INTEGER, disease_name TEXT,
    started_at TEXT, ends_at TEXT,
    status TEXT DEFAULT 'pending',
    treatment_type TEXT,
    reward INTEGER DEFAULT 0,
    prescription TEXT,
    chat_id INTEGER,
    message_id INTEGER,
    patient_name TEXT,
    doctor_name TEXT,
    paid_price INTEGER DEFAULT 0,
    paid_at TEXT
);
CREATE TABLE IF NOT EXISTS doctor_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doctor_id INTEGER, patient_id INTEGER,
    rating INTEGER, comment TEXT,
    created_at TEXT,
    treatment_id INTEGER
);
CREATE TABLE IF NOT EXISTS medical_insurance (
    user_id INTEGER PRIMARY KEY,
    expires_at TEXT,
    purchased_at TEXT
);
CREATE TABLE IF NOT EXISTS medical_achievements (
    user_id INTEGER, achievement_id TEXT,
    earned_at TEXT,
    PRIMARY KEY (user_id, achievement_id)
);
CREATE TABLE IF NOT EXISTS medical_epidemics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT, started_at TEXT, ends_at TEXT,
    status TEXT DEFAULT 'active',
    affected_count INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS medical_immunity (
    user_id INTEGER, disease_id INTEGER,
    expires_at TEXT,
    PRIMARY KEY (user_id, disease_id)
);
-- V95: غارتگری
CREATE TABLE IF NOT EXISTS gharatgari (
    user_id INTEGER PRIMARY KEY,
    last_raid TEXT,
    total_raids INTEGER DEFAULT 0,
    successful_raids INTEGER DEFAULT 0
);
-- V95: دستگاه‌های تولید
CREATE TABLE IF NOT EXISTS machines (
    user_id INTEGER, machine_type TEXT,
    level INTEGER DEFAULT 1,
    purchased_at TEXT,
    last_repair TEXT,
    next_repair_needed TEXT,
    PRIMARY KEY (user_id, machine_type)
);
-- V95: خزانه فرعونی
CREATE TABLE IF NOT EXISTS treasury (
    user_id INTEGER PRIMARY KEY,
    gold INTEGER DEFAULT 0,
    wheat INTEGER DEFAULT 0,
    stone INTEGER DEFAULT 0,
    wood INTEGER DEFAULT 0
);
-- V95: معبد
CREATE TABLE IF NOT EXISTS temple_visits (
    user_id INTEGER PRIMARY KEY,
    last_visit TEXT,
    total_visits INTEGER DEFAULT 0
);
-- V95: بازار
CREATE TABLE IF NOT EXISTS market_listings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    seller_id INTEGER, item_type TEXT, item_name TEXT,
    quantity INTEGER, price INTEGER,
    listed_at TEXT, status TEXT DEFAULT 'active'
);
-- V95: برکت
CREATE TABLE IF NOT EXISTS blessings (
    user_id INTEGER PRIMARY KEY,
    last_blessing TEXT,
    total_blessings INTEGER DEFAULT 0
);
-- V95: قرابت
CREATE TABLE IF NOT EXISTS conjugal_visits (
    user_id INTEGER PRIMARY KEY,
    last_visit TEXT,
    total_visits INTEGER DEFAULT 0
);
-- V98: جداول کوچ‌دان برای قابلیت‌های جدید
CREATE TABLE IF NOT EXISTS feat_merchant (user_id INTEGER PRIMARY KEY, last_time TEXT);
CREATE TABLE IF NOT EXISTS feat_scorpion (user_id INTEGER PRIMARY KEY, last_time TEXT);
CREATE TABLE IF NOT EXISTS feat_navigator (user_id INTEGER PRIMARY KEY, last_time TEXT);
CREATE TABLE IF NOT EXISTS feat_treasure (user_id INTEGER PRIMARY KEY, last_time TEXT);
CREATE TABLE IF NOT EXISTS feat_digger (user_id INTEGER PRIMARY KEY, last_time TEXT);
CREATE TABLE IF NOT EXISTS feat_diplomat (user_id INTEGER PRIMARY KEY, last_time TEXT);
CREATE TABLE IF NOT EXISTS feat_council (user_id INTEGER PRIMARY KEY, last_time TEXT);
CREATE TABLE IF NOT EXISTS feat_divine (user_id INTEGER PRIMARY KEY, last_time TEXT);

-- ==================== V126: سیستم قبیله (بازسازی کامل) ====================
CREATE TABLE IF NOT EXISTS clans (
    id TEXT PRIMARY KEY,
    name TEXT, tag TEXT, logo TEXT,
    leader_id INTEGER,
    gold INTEGER DEFAULT 0, wheat INTEGER DEFAULT 0, stone INTEGER DEFAULT 0, wood INTEGER DEFAULT 0,
    credit INTEGER DEFAULT 0,
    level INTEGER DEFAULT 1, xp INTEGER DEFAULT 0, prestige INTEGER DEFAULT 0,
    temple_level INTEGER DEFAULT 0, storage_level INTEGER DEFAULT 0,
    barracks_level INTEGER DEFAULT 0, wall_level INTEGER DEFAULT 0,
    shield_until TEXT, buff_military_until TEXT, buff_potion_until TEXT,
    free_buy INTEGER DEFAULT 0,
    conquests TEXT DEFAULT '[]',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS clan_members (
    clan_id TEXT, user_id INTEGER,
    role TEXT DEFAULT 'member',
    title TEXT, joined_at TEXT,
    last_attack TEXT,
    war_score INTEGER DEFAULT 0, war_attacks INTEGER DEFAULT 0,
    PRIMARY KEY (clan_id, user_id)
);
CREATE TABLE IF NOT EXISTS clan_join_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, user_id INTEGER, requested_at TEXT
);
CREATE TABLE IF NOT EXISTS clan_wars (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attacker_clan TEXT, defender_clan TEXT,
    started_at TEXT, ends_at TEXT,
    status TEXT DEFAULT 'active',
    winner TEXT, mvp INTEGER,
    score_a INTEGER DEFAULT 0, score_b INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS clan_alliances (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_a TEXT, clan_b TEXT,
    status TEXT DEFAULT 'pending',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS clan_transfers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_clan TEXT, to_clan TEXT,
    resource TEXT, amount INTEGER,
    requested_by INTEGER,
    status TEXT DEFAULT 'pending',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS clan_bans (
    user_id INTEGER PRIMARY KEY,
    clan_name TEXT, conquered_by TEXT, date TEXT
);
CREATE TABLE IF NOT EXISTS pharaoh_hell (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER UNIQUE,
    reason TEXT,
    jailed_by TEXT,
    duration_days INTEGER DEFAULT 7,
    jailed_at TEXT,
    until TEXT,
    released_at TEXT
);
"""

# ==================== V136: حکومت در قبیله — اسکیمای کامل ====================
GOV_SCHEMA = """
-- گروه ۱: قدرت و حقوق
CREATE TABLE IF NOT EXISTS clan_pharaoh_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, pharaoh_id INTEGER, action_type TEXT,
    target_user_id INTEGER, details TEXT, performed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_cpa_clan ON clan_pharaoh_actions(clan_id, performed_at);
CREATE TABLE IF NOT EXISTS clan_salary_settings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, target_type TEXT, target_value TEXT,
    amount INTEGER, period_days INTEGER DEFAULT 15,
    set_by INTEGER, set_at TEXT,
    UNIQUE(clan_id, target_type, target_value)
);
CREATE TABLE IF NOT EXISTS clan_salary_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, user_id INTEGER, amount INTEGER,
    paid_at TEXT, period_start TEXT, period_end TEXT
);
CREATE INDEX IF NOT EXISTS idx_csr_clan ON clan_salary_records(clan_id, user_id, paid_at);
CREATE TABLE IF NOT EXISTS clan_position_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, user_id INTEGER, position TEXT,
    elected_at TEXT, ended_at TEXT, reason TEXT
);
CREATE TABLE IF NOT EXISTS clan_leader_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, old_leader_id INTEGER, new_leader_id INTEGER,
    reason TEXT, changed_by INTEGER, changed_at TEXT
);
-- گروه ۲: مالیات
CREATE TABLE IF NOT EXISTS clan_tax_settings (
    clan_id TEXT, class TEXT, percent REAL,
    updated_by INTEGER, updated_at TEXT,
    UNIQUE(clan_id, class)
);
CREATE TABLE IF NOT EXISTS clan_tax_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, user_id INTEGER, class TEXT,
    wealth REAL, tax_percent REAL, tax_amount INTEGER,
    period_start TEXT, period_end TEXT,
    paid INTEGER DEFAULT 0, paid_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_ctr_clan ON clan_tax_records(clan_id, user_id, paid);
-- گروه ۳: فروشگاه
CREATE TABLE IF NOT EXISTS clan_shop_items (
    item_key TEXT PRIMARY KEY, name TEXT, category TEXT,
    description TEXT, price INTEGER, effect_type TEXT,
    effect_value REAL, duration_hours INTEGER, stock_limit INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS clan_shop_purchases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, user_id INTEGER, item_key TEXT,
    price_paid INTEGER, purchased_at TEXT, expires_at TEXT,
    is_active INTEGER DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_csp_user ON clan_shop_purchases(user_id, item_key, is_active);
CREATE TABLE IF NOT EXISTS clan_shop_lock (
    clan_id TEXT PRIMARY KEY, is_locked INTEGER DEFAULT 0,
    locked_by INTEGER, locked_at TEXT
);
-- V139: سپر قبیله‌ای (فروشگاه اصلی → بخش قبیله‌ای) — ۲۴ ساعت محافظت خزانه در جنگ
CREATE TABLE IF NOT EXISTS clan_shields (
    clan_id TEXT PRIMARY KEY, shield_until TEXT NOT NULL,
    activated_by INTEGER, activated_at TEXT
);
-- V139: دستگاه‌های تولید طلا (فروشگاه اصلی) — تولید هر دقیقه به خزانهٔ قبیله
CREATE TABLE IF NOT EXISTS clan_gold_machines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT NOT NULL, owner_id INTEGER NOT NULL,
    machine_key TEXT NOT NULL, rate_per_min INTEGER NOT NULL,
    expires_at TEXT NOT NULL, is_active INTEGER DEFAULT 1,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_cgm_active ON clan_gold_machines(clan_id, is_active, expires_at);
-- گروه ۴: مجازات و دادگاه
CREATE TABLE IF NOT EXISTS clan_bribes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, giver_id INTEGER, taker_id INTEGER,
    amount INTEGER, bribe_type TEXT, given_at TEXT,
    detected INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_cb_taker ON clan_bribes(taker_id, given_at);
CREATE TABLE IF NOT EXISTS clan_slavery (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, slave_id INTEGER, master_id INTEGER,
    debt_amount INTEGER, started_at TEXT, ended_at TEXT,
    status TEXT DEFAULT 'active'
);
CREATE INDEX IF NOT EXISTS idx_cs_slave ON clan_slavery(slave_id, status);
CREATE TABLE IF NOT EXISTS clan_courts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, court_type TEXT, accuser_id INTEGER, accused_id INTEGER,
    charge TEXT, status TEXT DEFAULT 'open', verdict TEXT,
    punishment_type TEXT, punishment_amount INTEGER,
    judge_id INTEGER, opened_at TEXT, closed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_cc_clan ON clan_courts(clan_id, status);
CREATE TABLE IF NOT EXISTS clan_coups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, initiator_id INTEGER, started_at TEXT, ends_at TEXT,
    status TEXT DEFAULT 'voting',
    votes_for INTEGER DEFAULT 0, votes_against INTEGER DEFAULT 0,
    old_pharaoh_id INTEGER, new_pharaoh_id INTEGER
);
CREATE TABLE IF NOT EXISTS clan_coup_votes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    coup_id INTEGER, user_id INTEGER, vote INTEGER,
    vote_weight REAL, voted_at TEXT,
    UNIQUE(coup_id, user_id)
);
-- گروه ۵: آمار و رضایت
CREATE TABLE IF NOT EXISTS clan_satisfaction (
    clan_id TEXT PRIMARY KEY, satisfaction REAL DEFAULT 70, last_updated TEXT
);
CREATE TABLE IF NOT EXISTS clan_loyalty (
    clan_id TEXT, user_id INTEGER, loyalty_score REAL DEFAULT 50, last_updated TEXT,
    PRIMARY KEY (clan_id, user_id)
);
CREATE TABLE IF NOT EXISTS clan_eye_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, report_type TEXT, target_user_id INTEGER,
    content TEXT, created_at TEXT, seen_at TEXT
);
CREATE TABLE IF NOT EXISTS clan_holy_laws (
    clan_id TEXT, law_num INTEGER, is_active INTEGER DEFAULT 0,
    enacted_at TEXT, enacted_by INTEGER,
    PRIMARY KEY (clan_id, law_num)
);
CREATE TABLE IF NOT EXISTS clan_ceremonies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, ceremony_type TEXT, started_at TEXT,
    cost INTEGER, effects TEXT
);
-- گروه ۶: بخشش
CREATE TABLE IF NOT EXISTS forgiveness_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, forgive_type TEXT, base_price INTEGER,
    discount REAL DEFAULT 0, final_price INTEGER,
    status TEXT DEFAULT 'pending',
    requested_at TEXT, paid_at TEXT, approved_by INTEGER
);
CREATE INDEX IF NOT EXISTS idx_fr_user ON forgiveness_requests(user_id, status);
CREATE TABLE IF NOT EXISTS forgiveness_wallet (
    user_id INTEGER PRIMARY KEY, balance INTEGER DEFAULT 0, last_deposit TEXT
);
CREATE TABLE IF NOT EXISTS forgiveness_installments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, forgiveness_id INTEGER, total_amount INTEGER,
    upfront_amount INTEGER, installments_count INTEGER DEFAULT 3,
    paid_count INTEGER DEFAULT 0, next_payment_due TEXT, status TEXT DEFAULT 'active'
);
CREATE TABLE IF NOT EXISTS forgiveness_guarantees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, guarantor_id INTEGER, forgiveness_id INTEGER,
    amount INTEGER, status TEXT DEFAULT 'signed', signed_at TEXT
);
CREATE TABLE IF NOT EXISTS forgiveness_crowdfunding (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_user_id INTEGER, goal_amount INTEGER, collected_amount INTEGER DEFAULT 0,
    contributors TEXT DEFAULT '[]', status TEXT DEFAULT 'open',
    started_at TEXT, ended_at TEXT
);
-- گروه ۷: نظارت ادمین
CREATE TABLE IF NOT EXISTS clan_people_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, reporter_id INTEGER, report_type TEXT, description TEXT,
    reported_at TEXT, status TEXT DEFAULT 'new',
    admin_action TEXT, admin_action_at TEXT, admin_notes TEXT
);
CREATE TABLE IF NOT EXISTS clan_admin_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, admin_id INTEGER, action_type TEXT,
    target_user_id INTEGER, reason TEXT, details TEXT, performed_at TEXT
);
CREATE TABLE IF NOT EXISTS clan_low_satisfaction_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, satisfaction_at_report REAL, reported_at TEXT,
    consecutive_low_count INTEGER DEFAULT 1, action_taken TEXT, action_at TEXT
);
-- گروه ۸: انتخابات
CREATE TABLE IF NOT EXISTS clan_elections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT, election_num INTEGER DEFAULT 1,
    started_at TEXT, candidacy_end TEXT, voting_end TEXT,
    status TEXT DEFAULT 'candidacy',
    winner_id INTEGER, total_votes INTEGER DEFAULT 0,
    total_candidates INTEGER DEFAULT 0, ended_at TEXT,
    live_msg_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_ce_clan ON clan_elections(clan_id, status);
CREATE TABLE IF NOT EXISTS clan_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    election_id INTEGER, user_id INTEGER, program TEXT,
    registered_at TEXT, votes INTEGER DEFAULT 0,
    weighted_votes REAL DEFAULT 0, is_winner INTEGER DEFAULT 0, rank INTEGER
);
CREATE TABLE IF NOT EXISTS clan_election_votes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    election_id INTEGER, voter_id INTEGER, candidate_id INTEGER,
    voted_at TEXT, vote_weight REAL,
    UNIQUE(election_id, voter_id)
);
CREATE TABLE IF NOT EXISTS clan_campaign_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    election_id INTEGER, candidate_id INTEGER, message TEXT,
    sent_at TEXT, cost INTEGER
);
CREATE TABLE IF NOT EXISTS clan_election_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    election_id INTEGER, event_type TEXT, details TEXT, happened_at TEXT
);
-- گروه ۹: قانون سپات
CREATE TABLE IF NOT EXISTS clan_citizenship_law (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER UNIQUE, reached_level_6_at TEXT,
    status TEXT DEFAULT 'active', unlocked_at TEXT, notes TEXT
);
"""

# V136: فروشگاه حکومت — ۱۰ آیتم (قیمت‌ها طبق پرامپت کارفرما)
GOV_SHOP_ITEMS = [
    ("royal_sword", "⚔️ شمشیر سلطنتی", "timed", "قدرت نبرد ×۳ برای ۷ روز", 300000, "battle_power", 3.0, 168),
    ("legend_shield", "🛡️ سپر افسانه‌ای", "timed", "دفاع کامل (۰٪ تلفات) برای ۳ روز", 250000, "full_defense", 1.0, 72),
    ("prod_staff", "💰 عصای تولید", "timed", "تولید همه منابع ×۲.۵ برای ۵ روز", 200000, "prod_mult", 2.5, 120),
    ("roulette", "🎲 رولت فرعون", "consumable", "یه آیتم تصادفی از ۲۰ جا (۵٪ نایاب)", 100000, "roulette", 1.0, 0),
    ("invis_key", "👁️ کلید نامرئی", "timed", "۲۴ ساعت نامرئی در لیست اعضا", 80000, "invisible", 1.0, 24),
    ("purge_decree", "📜 فرمان پاکسازی", "consumable", "پاک کردن همه پرونده‌های دادگاه", 120000, "purge", 1.0, 0),
    ("anon_mask", "🎭 ماسک ناشناس", "timed", "۱۲ ساعت پیام‌های ناشناس", 60000, "anonymous", 1.0, 12),
    ("sacred_ink", "🌟 جوهر مقدس", "consumable", "اعلامیه مهم ۲۴ ساعته در قبیله", 90000, "announce", 1.0, 0),
    ("hell_elixir", "🧪 اکسیر جهنم", "consumable", "فرار از جهنم (۱ بار در ماه)", 200000, "hell_escape", 1.0, 0),
]

INITIAL_STICKERS = {
    "battle_start": ("⚔️", "نبرد شروع شد!"), "battle_win": ("🏆", "پیروزی!"),
    "battle_lose": ("💔", "شکست!"), "battle_destroy": ("💥", "منهدم شد!"),
    "marriage": ("💍", "ازدواج مبارک!"), "divorce": ("💔", "طلاق!"),
    "child_born": ("👶", "تولد مبارک!"), "steal_success": ("🕵️", "دزدی موفق!"),
    "steal_fail": ("🛡️", "دزدی ناموفق!"), "daily_reward": ("🎁", "پاداش روزانه!"),
}

INITIAL_PRICES = {
    # V155 (فرمان مالک): 🌸 گل شاه‌پسند در سپرهای دنیای فانی — 50K طلا + 5K سنگ + 5K چوب + 5K گندم
    "shah_pasand": 50000,
    "shield_straw": 200, "shield_bronze": 390, "shield_silver": 29800,
    "shield_gold_ra": 45000, "shield_diamond": 200000,
    "sword_iron": 30, "sword_gold": 45, "bow": 300, "chariot": 800,
    "war_elephant": 1000, "sword_legendary": 2500,  # V113
    "pet_cat": 500, "pet_falcon": 700, "pet_crocodile": 800, "pet_camel": 600,
    "pet_scorpion": 900, "pet_dragon": 3000, "pet_sphinx": 2500, "pet_wolf": 1500,
    "luxury_crown": 10000, "luxury_staff": 8000, "luxury_throne": 5000,
    "luxury_obelisk": 1000, "luxury_statue": 2000,
    "army_soldier": 20, "army_priest": 100, "army_elephant": 700, "army_wolf": 10,  # V113
    "food_meat": 3, "food_rosary": 3, "food_chick": 0,
    # V139: بخش قبیله‌ای فروشگاه اصلی — سپر + دستگاه‌های تولید طلا (طلا → خزانه قبیله)
    # + ماسک ناشناس/جوهر مقدس (از فروشگاه حذف‌شدهٔ حکومت منتقل شدند)
    "clan_shield": 150000,
    "gold_machine_1": 250000, "gold_machine_2": 444000, "gold_machine_xi": 4900000,
    "anonymous": 60000, "announce": 90000,
}


# V142: سایه‌های نیل — جداول اصلی سایه‌ها (دائمی؛ چت مخفی در shadow_chats.db جداگانه است)
SHADOW_SCHEMA = """
CREATE TABLE IF NOT EXISTS shadow_weeks (
    week_id TEXT PRIMARY KEY,
    week_type TEXT DEFAULT 'auto',
    started_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    reset_by INTEGER,
    status TEXT DEFAULT 'active',
    next_auto_start TEXT
);
CREATE TABLE IF NOT EXISTS shadow_members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    alias TEXT NOT NULL,
    role TEXT DEFAULT 'member',
    joined_at TEXT NOT NULL,
    status TEXT DEFAULT 'active',
    satisfaction INTEGER DEFAULT 100,
    exposed_day INTEGER,
    exposed_by INTEGER,
    revenge_armed INTEGER DEFAULT 0,
    UNIQUE(week_id, user_id)
);
CREATE TABLE IF NOT EXISTS shadow_bags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    week_id TEXT NOT NULL,
    personal_bag INTEGER DEFAULT 0,
    shared_treasury INTEGER DEFAULT 0,
    emergency_fund INTEGER DEFAULT 0,
    updated_at TEXT,
    UNIQUE(user_id, week_id)
);
CREATE TABLE IF NOT EXISTS shadow_daily_rewards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    week_id TEXT NOT NULL,
    day_num INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    paid INTEGER DEFAULT 0,
    paid_at TEXT,
    UNIQUE(user_id, week_id, day_num)
);
CREATE TABLE IF NOT EXISTS shadow_attacks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_id TEXT NOT NULL,
    attacker_user_id INTEGER NOT NULL,
    victim_user_id INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    attacked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shadow_powers_used (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    power_type TEXT NOT NULL,
    cost INTEGER DEFAULT 0,
    used_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shadow_messages_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_id TEXT NOT NULL,
    sender_user_id INTEGER NOT NULL,
    sender_alias TEXT NOT NULL,
    message TEXT NOT NULL,
    sent_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shadow_findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_id TEXT NOT NULL,
    hunter_id INTEGER NOT NULL,
    target_id INTEGER NOT NULL,
    day_num INTEGER NOT NULL,
    reward INTEGER DEFAULT 0,
    found INTEGER DEFAULT 1,
    found_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shadow_penalties (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    day_num INTEGER NOT NULL,
    penalty_data TEXT,
    applied_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shadow_winners (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    rank INTEGER NOT NULL,
    rewards TEXT,
    won_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shadow_settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS user_titles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    icon TEXT,
    category TEXT,
    granted_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    reason TEXT,
    is_active INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS shadow_archive (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_id TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    total_shadows INTEGER DEFAULT 0,
    total_found INTEGER DEFAULT 0,
    winner_id INTEGER,
    summary TEXT
);
CREATE INDEX IF NOT EXISTS idx_smembers_week ON shadow_members(week_id);
CREATE INDEX IF NOT EXISTS idx_sfindings_hunter ON shadow_findings(hunter_id, week_id);
CREATE INDEX IF NOT EXISTS idx_spowers_week ON shadow_powers_used(week_id, user_id);
"""

# ==================== V146→V181: اسکیمای موجودیت/باغ/لیدربورد فانی ====================
V181_SCHEMA = """
-- ==================== V181 موج ۳۰: موجودیت/باغ/شکار/لیدربورد فانی (نام‌های تازه) ====================
CREATE TABLE IF NOT EXISTS entity_users (
    user_id INTEGER PRIMARY KEY,
    race TEXT,
    race_chosen_at TEXT,
    hunt_started_at TEXT,
    hunt_ends_at TEXT,
    hunt_status TEXT DEFAULT 'none',
    hunt_last_start TEXT,
    hunts_total INTEGER DEFAULT 0,
    hunts_won INTEGER DEFAULT 0,
    tattoo_pct REAL DEFAULT 0,          -- V193: خالکوبیِ شکارچی (۰ تا ۱۰۰، بعد تکامل تا ۱۰۰۰)
    hunter_stage INTEGER DEFAULT 0,     -- V193: 0=پیش از تکامل | 1=تکامل‌یافته (سقف ۱۰۰۰) | 2=اسطورهٔ ۱۰۰۰٪
    hunter_cd_min REAL DEFAULT 12.0,    -- V193: کول‌داونِ داینامیک (۵ تا ۱۲ دقیقه)
    hunter_last_hunt_at TEXT,           -- V193: آخرین شروعِ شکار (زوالِ ساعتی بر پایهٔ آن)
    hunt_target_id INTEGER,             -- V193: هدفِ شکارِ در جریان
    hunter_log TEXT DEFAULT '[]'        -- V193: ۵ رویدادِ آخرِ خالکوبی (زوال/برکت) — فقط پنل
);
CREATE TABLE IF NOT EXISTS entity_wizards (
    user_id INTEGER PRIMARY KEY,
    energy REAL DEFAULT 200.0,
    power REAL DEFAULT 200.0,
    last_regen_ts INTEGER DEFAULT 0,
    last_spell_ts INTEGER DEFAULT 0,
    spell_activity INTEGER DEFAULT 0,
    casts_total INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS entity_spells (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    wizard_id INTEGER,
    target_id INTEGER,
    kind TEXT,
    ts INTEGER,
    expires_ts INTEGER
);
CREATE TABLE IF NOT EXISTS entity_race_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    item_key TEXT NOT NULL,
    race TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    acquired_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_eritems_user ON entity_race_items(user_id);
CREATE TABLE IF NOT EXISTS entity_evolutions (
    user_id INTEGER PRIMARY KEY,
    form TEXT NOT NULL,
    evolved_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hunt_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    success INTEGER NOT NULL,
    reward TEXT,
    hunt_date TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hunt_user ON hunt_log(user_id, hunt_date);
CREATE TABLE IF NOT EXISTS mortal_periods (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    status TEXT DEFAULT 'active',
    closed_at TEXT,
    rewards_given TEXT
);
CREATE INDEX IF NOT EXISTS idx_mperiods_kind ON mortal_periods(kind, status);
CREATE TABLE IF NOT EXISTS mortal_scores (
    period_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    score INTEGER DEFAULT 0,
    PRIMARY KEY (period_id, kind, user_id)
);
CREATE INDEX IF NOT EXISTS idx_mscores_rank ON mortal_scores(period_id, kind, score DESC);
-- ==================== باغ فرعون (فانی) ====================
CREATE TABLE IF NOT EXISTS garden (
    user_id INTEGER PRIMARY KEY,
    pond_level INTEGER DEFAULT 1,          -- ۱: ۵۰۰٪ | ۲: ۱۰۰۰٪ (فقط یک بار)
    pond_water REAL DEFAULT 500.0,         -- ٪ آب حوض
    pesticide INTEGER DEFAULT 0,           -- تعداد آفت‌کش انبار
    pesticide_until TEXT,                  -- آفت‌کش فعال تا (۳۰ ساعت)
    seed_wheat INTEGER DEFAULT 0,
    seed_grass INTEGER DEFAULT 0,
    seed_pome INTEGER DEFAULT 0,
    seed_grape INTEGER DEFAULT 0,
    prod_wheat INTEGER DEFAULT 0,
    prod_grass INTEGER DEFAULT 0,
    prod_pome INTEGER DEFAULT 0,
    prod_grape INTEGER DEFAULT 0,
    compost INTEGER DEFAULT 0,             -- چوخ (محصولات مردهٔ کم‌آبی)
    planted_total INTEGER DEFAULT 0,
    harvest_total INTEGER DEFAULT 0,
    death_total INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS garden_plots (
    user_id INTEGER NOT NULL,
    plot_idx INTEGER NOT NULL,
    product TEXT,                          -- NULL = خالی
    planted_at TEXT,
    ready_at TEXT,
    value_penalty REAL DEFAULT 0.0,        -- ٪ افت ارزش از کم‌آبی
    sick INTEGER DEFAULT 0,
    sick_reason TEXT,
    notif INTEGER DEFAULT 0,               -- اطلاع‌رسانی آماده‌شد
    PRIMARY KEY (user_id, plot_idx)
);
CREATE INDEX IF NOT EXISTS idx_garden_plots_active ON garden_plots(product)
    WHERE product IS NOT NULL;
CREATE TABLE IF NOT EXISTS garden_sick (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    product TEXT NOT NULL,
    reason TEXT NOT NULL,
    harvested_at TEXT NOT NULL,
    sprayed INTEGER DEFAULT 0
);
-- دفتر اقتصاد — فیلتر محکم (V152 → V181 ادامه)
CREATE TABLE IF NOT EXISTS economy_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    source TEXT,
    delta TEXT,
    value REAL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_economy_log_time ON economy_log(created_at);
-- ==================== قدرت‌های موجودیت ====================
CREATE TABLE IF NOT EXISTS entity_bites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    biter_id INTEGER NOT NULL,
    victim_id INTEGER NOT NULL,
    race TEXT NOT NULL,
    rewards TEXT,
    at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bites_biter ON entity_bites(biter_id, at);
CREATE TABLE IF NOT EXISTS entity_wolf_wounds (
    user_id INTEGER PRIMARY KEY,
    until TEXT NOT NULL,
    source TEXT,
    at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS entity_sleep (
    user_id INTEGER PRIMARY KEY,
    until TEXT NOT NULL,
    started_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS entity_blood_bank (
    user_id INTEGER PRIMARY KEY,
    units INTEGER DEFAULT 0,
    last_activity TEXT,
    satiated_until TEXT,
    thirsty INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS entity_compulsions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vampire_id INTEGER NOT NULL,
    victim_id INTEGER NOT NULL,
    kind TEXT NOT NULL,                    -- gold | speech | calm
    detail TEXT,
    at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_compel_vampire ON entity_compulsions(vampire_id, at);
CREATE INDEX IF NOT EXISTS idx_compel_victim ON entity_compulsions(victim_id, at);
-- ==================== V181: دفتر مهاجرت جاویدان‌ها (DM عذرخواهی) ====================
CREATE TABLE IF NOT EXISTS mortal_migration_log (
    user_id INTEGER PRIMARY KEY,
    old_eternal_level INTEGER,
    gold_grant INTEGER NOT NULL,
    converted TEXT NOT NULL DEFAULT '{}',
    apology_sent INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS user_settings (
    user_id TEXT NOT NULL,
    key   TEXT NOT NULL,
    value TEXT,
    PRIMARY KEY (user_id, key)
);
"""


# V155: جداول موج دهم (خون/اجبار/عدالت)

# V152: جداول موج باغ فرعون (برای اخراج/پاکسازی)


# V154: جداول موج گاز گرفتن و تجهیزات نبرد


# ==================== V180: خانهٔ فرعونی (دنیای فانی — فرمان مالک) ====================
HOUSE_SCHEMA = """
CREATE TABLE IF NOT EXISTS houses (
    house_id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER UNIQUE NOT NULL,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL DEFAULT 'خانهٔ فرعونی من',
    extra_land INTEGER NOT NULL DEFAULT 0,
    items TEXT NOT NULL DEFAULT '{}',
    warehouse TEXT NOT NULL DEFAULT '{}',
    inside_next_spray TEXT,
    outside_next_spray TEXT,
    inside_vermin INTEGER NOT NULL DEFAULT 0,
    outside_vermin INTEGER NOT NULL DEFAULT 0,
    outside_last_harvest TEXT,
    host_week_score REAL NOT NULL DEFAULT 0,
    house_week_score REAL NOT NULL DEFAULT 0,
    host_total_score REAL NOT NULL DEFAULT 0,
    rating_sum INTEGER NOT NULL DEFAULT 0,
    rating_count INTEGER NOT NULL DEFAULT 0,
    guests_total INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS war_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL, kind TEXT, body TEXT,
    created TEXT, sent INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS map_attacks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attacker_id INTEGER NOT NULL, target_id INTEGER NOT NULL,
    started_at TEXT NOT NULL, ends_at TEXT NOT NULL,
    status TEXT DEFAULT 'flying', result TEXT,
    atk_power REAL DEFAULT 0, def_power REAL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS house_parties (
    party_id INTEGER PRIMARY KEY AUTOINCREMENT,
    house_id INTEGER NOT NULL,
    host_id INTEGER NOT NULL,
    guest_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    invited_at TEXT NOT NULL,
    accepted_at TEXT,
    arrive_at TEXT,
    depart_at TEXT,
    served TEXT NOT NULL DEFAULT '{}',
    served_value REAL NOT NULL DEFAULT 0,
    rating INTEGER,
    rated_at TEXT,
    comment TEXT
);
CREATE INDEX IF NOT EXISTS idx_hparties_guest ON house_parties(guest_id, status);
CREATE INDEX IF NOT EXISTS idx_hparties_host ON house_parties(host_id, status);
CREATE TABLE IF NOT EXISTS house_meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


async def init_db():
    db = await get_db()
    await db.executescript(SCHEMA)
    # V136: اسکیمای حکومت در قبیله
    try:
        await db.executescript(GOV_SCHEMA)
    except Exception as e:
        logger.error(f"GOV_SCHEMA failed: {e}")
    # V142: سایه‌های نیل — جداول اصلی سایه‌ها
    try:
        await db.executescript(SHADOW_SCHEMA)
    except Exception as e:
        logger.error(f"SHADOW_SCHEMA failed: {e}")
    # V181 موج ۳۰: جداول موجودیت/باغ/شکار/لیدربورد فانی
    try:
        await db.executescript(V181_SCHEMA)
    except Exception as e:
        logger.error(f"V181_SCHEMA failed: {e}")
    # V152 MIGRATION — V180 (فرمان مالک): ارز «درخت» به فرمان مالک برگشت (ارزش ۵٪).
    # مهاجرت بالا تک‌بار است و دوباره اجرا نمی‌شود؛ ستون tree دست‌نخورده ماند و از همین نسخه
    # (تاریخی V180 — ارزهای جاویدانی با موج ۳۰ حذف شدند) می‌ریزد. آب هم همان‌جا که بود می‌ماند.
    # V180: سیستم خانهٔ فرعونی — جداول خانه/مهمانی/متادیتای هفتگی
    try:
        await db.executescript(HOUSE_SCHEMA)
    except Exception as e:
        logger.error(f"HOUSE_SCHEMA failed: {e}")
    # V181: مهاجرت یک‌بارِ جاویدان → فانی (سطح ۲۰ + ۲M طلا + تبدیل دارایی + DM عذرخواهی)
    try:
        await migrate_v181(db)
    except Exception as e:
        logger.error(f"V181 migration failed: {e}", exc_info=True)
    await db.execute(
        "INSERT OR IGNORE INTO users (user_id, is_admin, gold, dbn, wheat, stone, wood, credit, political_rank, "
        "registered_at, hidden_id, sword_count, pure_wins) VALUES (?, 1, ?, ?, ?, ?, ?, ?, 8, ?, ?, 999, 999999)",
        (ADMIN_ID, 999999999, 999999999, 999999999, 999999999, 999999999, 999999999,
         datetime.now(timezone.utc).isoformat(), str(ADMIN_ID)[-12:].zfill(12))
    )
    # ادمین موجود رو هم آپدیت کن با منابع زیاد
    await db.execute(
        "UPDATE users SET gold=999999999, dbn=999999999, wheat=999999999, stone=999999999, "
        "wood=999999999, credit=999999999, sword_count=999, pure_wins=999999, is_admin=1 "
        "WHERE user_id = ?",
        (ADMIN_ID,)
    )
    for btype in ("farm", "mine", "woodshop", "goldfactory"):
        await db.execute(
            "INSERT OR IGNORE INTO buildings (user_id, type, level, last_collected, stored) "
            "VALUES (?, ?, 1, ?, 0)", (ADMIN_ID, btype, datetime.now(timezone.utc).isoformat())
        )
    for event, (sticker, text) in INITIAL_STICKERS.items():
        await db.execute(
            "INSERT OR IGNORE INTO stickers (event_name, sticker_id, text) VALUES (?, ?, ?)",
            (event, sticker, text)
        )
    for item, price in INITIAL_PRICES.items():
        # V124-FIX: قبلاً INSERT OR IGNORE بود یعنی تغییر قیمت در کد هرگز به دیتابیس‌های
        # قدیمی اعمال نمی‌شد و فروشگاه قیمت کهنه نشان می‌داد! الان UPSERT شد.
        await db.execute(
            "INSERT INTO prices (item_name, price) VALUES (?, ?) "
            "ON CONFLICT(item_name) DO UPDATE SET price = excluded.price",
            (item, price))
    # V122: آپدیت قیمت سپرها
    shield_updates = {
        "shield_straw": 200, "shield_bronze": 390, "shield_silver": 29800,
        "shield_gold_ra": 45000, "shield_diamond": 200000,
    }
    for item, price in shield_updates.items():
        await db.execute("UPDATE prices SET price = ? WHERE item_name = ?", (price, item))
    # اطمینان از وجود ستون‌های جدید
    for col, coltype in [
        ("shield_until", "TEXT"),
        ("shield_destroy_type", "TEXT"),
        ("shield_destroy_until", "TEXT"),
        ("shield_attack_type", "TEXT"),
        ("shield_attack_until", "TEXT"),
        ("egg_daily_count", "INTEGER DEFAULT 0"),
        ("egg_daily_date", "TEXT"),
        ("last_slogan", "TEXT"),
        ("pyramids_stars", "INTEGER DEFAULT 0"),
        # V82: سیستم سطح بازیکن
        ("player_level", "INTEGER DEFAULT 1"),
        ("level_xp", "INTEGER DEFAULT 0"),
        ("total_quiz_correct", "INTEGER DEFAULT 0"),
        ("total_slogans", "INTEGER DEFAULT 0"),
        # V124: سقف روزانه‌ی جعبه فرعونی (قبلاً فقط حافظه بود و با ریستارت صفر می‌شد)
        ("pbox_daily_count", "INTEGER DEFAULT 0"),
        ("pbox_daily_date", "TEXT"),
    ]:
        try:
            await db.execute(f"ALTER TABLE users ADD COLUMN {col} {coltype}")
        except:
            pass
    # V79: ستون‌های جدید درمان پولی
    for col, coltype in [
        ("paid_price", "INTEGER DEFAULT 0"),
        ("paid_at", "TEXT"),
    ]:
        try:
            await db.execute(f"ALTER TABLE medical_treatments ADD COLUMN {col} {coltype}")
        except:
            pass
    # V106: مهاجرت ستون‌های جدید user_pets (اگه جدول قدیمی موجود است)
    for col, coltype in [
        ("mission_start", "TEXT"),
        ("mission_duration_hours", "REAL DEFAULT 0"),
        ("last_mission_end", "TEXT"),
    ]:
        try:
            await db.execute(f"ALTER TABLE user_pets ADD COLUMN {col} {coltype}")
        except:
            pass
    # V106: جدول جوین کانال (برای جلوگیری از جایزه چندباره)
    try:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS channel_joins (
                user_id INTEGER PRIMARY KEY,
                joined_at TEXT,
                reward_given INTEGER DEFAULT 0
            )
        """)
    except:
        pass
    # V136: ستون‌های حکومت — طبقه/منصب/تعلیق رأی اعضای قبیله
    for tbl, col, coltype in [
        ("clan_members", "gov_class", "TEXT DEFAULT 'peasant'"),
        ("clan_members", "gov_position", "TEXT"),
        ("clan_members", "vote_suspended_until", "TEXT"),
        ("clan_members", "gov_joined_at", "TEXT"),
        ("clans", "announce_chat_id", "INTEGER"),
        ("users", "baby_chat_id", "INTEGER"),
    ]:
        try:
            await db.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {coltype}")
        except Exception:
            pass
    # V136: سید ۱۰ آیتم فروشگاه حکومت (UPSERT مثل prices)
    for (k, name, cat, desc, price, eff_t, eff_v, dur) in GOV_SHOP_ITEMS:
        await db.execute(
            "INSERT INTO clan_shop_items (item_key, name, category, description, price, effect_type, effect_value, duration_hours, stock_limit) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1) "
            "ON CONFLICT(item_key) DO UPDATE SET name=excluded.name, description=excluded.description, price=excluded.price",
            (k, name, cat, desc, price, eff_t, eff_v, dur))
    # V123: migration برای last_xp در user_angels
    try:
        await db.execute("ALTER TABLE user_angels ADD COLUMN last_xp TEXT")
    except:
        pass
    # V235: migration برای session_started در user_angels (قانونِ توقفِ ۲ ساعتهٔ فرشته‌ها)
    try:
        await db.execute("ALTER TABLE user_angels ADD COLUMN session_started TEXT")
    except:
        pass
    # V193: ستون‌های شکارچی در entity_users (برای دیتابیس‌های موجود)
    for _tbl, _col, _typ in [
        ("entity_users", "tattoo_pct", "REAL DEFAULT 0"),
        ("entity_users", "hunter_stage", "INTEGER DEFAULT 0"),
        ("entity_users", "hunter_cd_min", "REAL DEFAULT 12.0"),
        ("entity_users", "hunter_last_hunt_at", "TEXT"),
        ("entity_users", "hunt_target_id", "INTEGER"),
        ("entity_users", "hunter_log", "TEXT DEFAULT '[]'"),
    ]:
        try:
            await db.execute(f"ALTER TABLE {_tbl} ADD COLUMN {_col} {_typ}")
        except Exception:
            pass
    await db.commit()
    try:
        from handlers.medical_db import init_medical_diseases
        await init_medical_diseases(db)
    except Exception as e:
        logger.error(f"init medical diseases failed: {e}")
    await db.close()


async def get_user(db, user_id):
    async with db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
    return None


async def is_user_in_clan(db, user_id):
    """V136: کمکیِ قانون سپات — آیا کاربر عضو هر قبیله‌ای هست؟"""
    async with db.execute(
        "SELECT 1 FROM clan_members WHERE user_id = ?", (user_id,)
    ) as cur:
        return await cur.fetchone() is not None


async def update_user(db, user_id, **fields):
    if not fields:
        return
    # ═══ V206: سقفِ دائمیِ منابع — مازادِ هر فرعون به بیت‌المال می‌رود (ادمین معاف) ═══
    try:
        import config as _cfg
        if int(user_id) != int(getattr(_cfg, "ADMIN_ID", 0) or 0):
            _over = {}
            for _k, _cap in RESOURCE_CAPS.items():
                _v = fields.get(_k)
                if isinstance(_v, int) and _v > _cap:
                    _over[_k] = _v - _cap
                    fields[_k] = _cap
            if _over:
                await _caps_ensure(db)
                await db.execute("INSERT OR IGNORE INTO treasury (user_id) VALUES (0)")
                _tsets = ", ".join(f"{k} = COALESCE({k},0) + ?" for k in _over)
                await db.execute(f"UPDATE treasury SET {_tsets} WHERE user_id = 0", list(_over.values()))
                _names = CAP_FA
                _lines = [f"• {_names.get(k, k)}: {v:,}".replace(",", "٫") for k, v in _over.items()]
                await db.execute(
                    "INSERT INTO cap_notices (user_id, body, created) VALUES (?,?,?)",
                    (int(user_id),
                     "⚖️ <b>قانونِ سقفِ امپراتوری</b>\n"
                     "مازادِ منابعِ تو از سقفِ مجاز بیشتر بود و به <b>بیت‌المالِ فرعون</b> منتقل شد:\n"
                     + "\n".join(_lines) +
                     "\n\n🏛 این قانون دائمی است — مازادِ ذخیره‌ات خرج کن تا به سقف نخوری!",
                     datetime.now(timezone.utc).isoformat()))
    except Exception:
        pass
    sets = ", ".join(f"{k} = ?" for k in fields)
    vals = list(fields.values()) + [user_id]
    await db.execute(f"UPDATE users SET {sets} WHERE user_id = ?", vals)
    await db.commit()


# ═══════════ V206: سقفِ منابع + بیت‌المال (فرمانِ مالک — دائمی) ═══════════
RESOURCE_CAPS = {"gold": 400_000_000, "wheat": 450_000_000, "stone": 100_000_000,
                 "wood": 100_000_000, "credit": 5_000}
CAP_FA = {"gold": "🪙 طلا", "wheat": "🌾 گندم", "stone": "🪨 سنگ",
          "wood": "🪵 چوب", "credit": "⭐ اعتبار"}


async def _caps_ensure(db):
    await db.execute(
        "CREATE TABLE IF NOT EXISTS cap_notices ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, body TEXT, "
        "created TEXT, sent INTEGER DEFAULT 0)")
    await db.execute(
        "CREATE TABLE IF NOT EXISTS treasury (user_id INTEGER PRIMARY KEY, "
        "gold INTEGER DEFAULT 0, wheat INTEGER DEFAULT 0, stone INTEGER DEFAULT 0, "
        "wood INTEGER DEFAULT 0)")
    try:
        await db.execute("ALTER TABLE treasury ADD COLUMN credit INTEGER DEFAULT 0")
    except Exception:
        pass
    await db.commit()


async def enforce_caps(db, admin_id):
    """جاروی سقف — مازادِ همهٔ فرعون‌ها به بیت‌المال (سطرِ user_id=0) می‌رود؛ خروجی: تعدادِ مُخلَّص‌ها"""
    await _caps_ensure(db)
    moved = 0
    async with db.execute(
            "SELECT user_id, gold, wheat, stone, wood, credit FROM users WHERE is_blocked = 0") as cur:
        rows = await cur.fetchall()
    for r in rows:
        uid = r[0]
        if uid == admin_id:
            continue
        over = {}
        for k, cap in RESOURCE_CAPS.items():
            v = r[k] if r[k] is not None else 0
            if v > cap:
                over[k] = v - cap
        if not over:
            continue
        over = {k: min(v, 999_999_999_999_999) for k, v in over.items()}  # V206fix ضدِ سرریز
        sets = ", ".join(f"{k} = ?" for k in over)
        vals = [RESOURCE_CAPS[k] for k in over] + [uid]
        await db.execute(f"UPDATE users SET {sets} WHERE user_id = ?", vals)
        await db.execute("INSERT OR IGNORE INTO treasury (user_id) VALUES (0)")
        tsets = ", ".join(f"{k} = COALESCE({k},0) + ?" for k in over)
        await db.execute(f"UPDATE treasury SET {tsets} WHERE user_id = 0", list(over.values()))
        lines = [f"• {CAP_FA.get(k, k)}: {v:,}".replace(",", "٫") for k, v in over.items()]
        await db.execute(
            "INSERT INTO cap_notices (user_id, body, created) VALUES (?,?,?)",
            (int(uid),
             "⚖️ <b>قانونِ سقفِ امپراتوری</b>\n"
             "مازادِ منابعِ تو به <b>بیت‌المالِ فرعون</b> منتقل شد:\n" + "\n".join(lines) +
             "\n\n🏛 مازادِ ذخیره‌ات خرج کن — این قانون دائمی است!",
             datetime.now(timezone.utc).isoformat()))
        moved += 1
    # V206fix: دفترِ بیت‌المال ضدِ سرریزِ int64 — سقفِ نمایشیِ هر منبع
    await db.execute(
        "UPDATE treasury SET gold = MIN(gold, 999999999999999), wheat = MIN(wheat, 999999999999999), "
        "stone = MIN(stone, 999999999999999), wood = MIN(wood, 999999999999999) WHERE user_id = 0")
    await db.commit()
    return moved


async def pending_cap_notices(db, limit=40):
    await _caps_ensure(db)
    async with db.execute(
            "SELECT id, user_id, body FROM cap_notices WHERE sent = 0 ORDER BY id LIMIT ?",
            (limit,)) as cur:
        return await cur.fetchall()


async def mark_cap_notice_sent(db, nid):
    await db.execute("UPDATE cap_notices SET sent = 1 WHERE id = ?", (nid,))
    await db.commit()


async def ensure_user(db, user_id, username=None, first_name=None):
    user = await get_user(db, user_id)
    if user is None:
        hidden_id = str(user_id)[-12:].zfill(12)
        await db.execute(
            "INSERT OR IGNORE INTO users (user_id, username, first_name, hidden_id, "
            "registered_at, last_active, sword_count) VALUES (?, ?, ?, ?, ?, ?, 1)",
            (user_id, username, first_name, hidden_id, datetime.now(timezone.utc).isoformat(),
             datetime.now(timezone.utc).isoformat())
        )
        await db.commit()
        user = await get_user(db, user_id)
    for btype in ("farm", "mine", "woodshop", "goldfactory"):
        await db.execute(
            "INSERT OR IGNORE INTO buildings (user_id, type, level, last_collected, stored) "
            "VALUES (?, ?, 1, ?, 0)", (user_id, btype, datetime.now(timezone.utc).isoformat())
        )
    # V191 (باگ قفل دیتابیس): این چهار INSERT بدون commit می‌ماندند → روی اتصالِ مشترک یک
    # تراکنشِ نوشتاریِ باز می‌ماند تا commitِ بعدیِ «چیزِ دیگر» = هر پروسهٔ دیگری که به همین
    # فایل می‌نویسد (مینی‌اپ) با «database is locked» رد می‌شد.
    await db.commit()
    # سپر کاهی رایگان فقط برای کاربران جدید
    # کاربران قدیمی اگه سپرشون تموم شه، دیگه خودکار سپر جدید نمی‌گیرن
    # (باید از فروشگاه بخرن)
    if user.get("shield_destroy_type") is None and user.get("shield_count", 0) == 0:
        shield_until = (datetime.now(timezone.utc) + timedelta(hours=15)).isoformat()
        await db.execute(
            "UPDATE users SET shield_count = 1, shield_type = 'کاهی', shield_until = ?, "
            "shield_destroy_type = 'کاهی', shield_destroy_until = ? "
            "WHERE user_id = ?",
            (shield_until, shield_until, user_id)
        )
        await db.commit()
    # دوباره fetch کن تا سپر در user باشد
    user = await get_user(db, user_id)
    return user


async def get_building(db, user_id, btype):
    async with db.execute("SELECT * FROM buildings WHERE user_id = ? AND type = ?", (user_id, btype)) as cur:
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
    return None


async def get_all_buildings(db, user_id):
    buildings = {}
    async with db.execute("SELECT * FROM buildings WHERE user_id = ?", (user_id,)) as cur:
        rows = await cur.fetchall()
        cols = [d[0] for d in cur.description]
        for r in rows:
            b = dict(zip(cols, r))
            buildings[b["type"]] = b
    return buildings


async def add_inventory(db, user_id, item_type, item_name, qty=1):
    await db.execute(
        "INSERT INTO inventory (user_id, item_type, item_name, quantity) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(user_id, item_type, item_name) DO UPDATE SET quantity = quantity + ?",
        (user_id, item_type, item_name, qty, qty)
    )
    await db.commit()


async def get_price(db, item_name):
    async with db.execute("SELECT price, inflation FROM prices WHERE item_name = ?", (item_name,)) as cur:
        row = await cur.fetchone()
        if row:
            return int(row[0] * (1 + (row[1] or 0) / 100))
    return None


async def set_sticker(db, event_name, sticker_id, text):
    await db.execute(
        "INSERT INTO stickers (event_name, sticker_id, text) VALUES (?, ?, ?) "
        "ON CONFLICT(event_name) DO UPDATE SET sticker_id = ?, text = ?",
        (event_name, sticker_id, text, sticker_id, text)
    )
    await db.commit()


async def get_sticker(db, event_name):
    async with db.execute("SELECT sticker_id, text FROM stickers WHERE event_name = ?", (event_name,)) as cur:
        row = await cur.fetchone()
        return (row[0], row[1]) if row else (None, None)


_registered_groups = None  # V144: کش گروه‌های ثبت‌شده — None یعنی هنوز لود نشده


async def register_group_db(chat_id, title=None):
    """V144: با کش درون‌حافظه‌ای — فقط گروه‌های «تازه» یک INSERT می‌گیرند.
    قبلاً برای «هر» پیامِ گروه یک INSERT OR IGNORE + COMMIT اجرا می‌شد
    (ساخت/حذف فایل journal در حالت DELETE روی هر commit = فشار CPU/IO در هر پیام).
    دقت: INSERT OR IGNORE از قبل title را به‌روز نمی‌کرد، پس کش دقیقاً همان
    رفتار قدیمی را دارد — فقط بدون هزینهٔ نوشتن در هر پیام."""
    global _registered_groups
    if _registered_groups is None:
        db = await get_db()
        async with db.execute("SELECT chat_id FROM groups") as cur:
            _registered_groups = {r[0] for r in await cur.fetchall()}
    if chat_id in _registered_groups:
        return
    db = await get_db()
    await db.execute(
        "INSERT OR IGNORE INTO groups (chat_id, title, registered_at) VALUES (?, ?, ?)",
        (chat_id, title, datetime.now(timezone.utc).isoformat())
    )
    await db.commit()
    _registered_groups.add(chat_id)


async def get_all_groups():
    db = await get_db()
    async with db.execute("SELECT chat_id FROM groups") as cur:
        result = [r[0] for r in await cur.fetchall()]
    await db.close()
    return result


async def get_unanswered_quiz(db):
    async with db.execute("SELECT * FROM quiz WHERE used = 0 ORDER BY RANDOM() LIMIT 1") as cur:
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
    await db.execute("UPDATE quiz SET used = 0")
    await db.commit()
    async with db.execute("SELECT * FROM quiz ORDER BY RANDOM() LIMIT 1") as cur:
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
    return None


async def mark_quiz_used(db, quiz_id):
    await db.execute("UPDATE quiz SET used = 1, asked_at = ? WHERE id = ?",
                     (datetime.now(timezone.utc).isoformat(), quiz_id))
    await db.commit()


async def has_answered_quiz(db, user_id, quiz_id):
    async with db.execute("SELECT 1 FROM quiz_answers WHERE user_id = ? AND quiz_id = ?",
                          (user_id, quiz_id)) as cur:
        return await cur.fetchone() is not None


async def record_quiz_answer(db, user_id, quiz_id, answer, is_correct):
    await db.execute(
        "INSERT OR IGNORE INTO quiz_answers (user_id, quiz_id, answer, is_correct, answered_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, quiz_id, answer, 1 if is_correct else 0, datetime.now(timezone.utc).isoformat())
    )
    await db.commit()


POLITICAL_RANKS = [
    (0, "فلاح", 0), (1, "صنعتگر", 50), (2, "کاتب", 200), (3, "سرباز", 500),
    (4, "فرمانده", 1000), (5, "کاهن", 2000), (6, "نجیب‌زاده", 5000),
    (7, "وزیر اعظم", 10000), (8, "فرعون اعظم", 20000),
]
MILITARY_RANKS = [
    (0, "تازه‌کار", 0), (1, "نفرکارع", 100), (2, "منتوهوتپ", 200), (3, "آمنمحات", 300),
    (4, "سوبکنفرو", 400), (5, "احمس اول", 500), (6, "تحوتموس", 600), (7, "حاتشپسوت", 700),
    (8, "آمنهوتپ", 800), (9, "آخناتون", 900), (10, "توتعنخآمون", 1000), (11, "حورمحب", 1250),
    (12, "رامسس اول", 1500), (13, "ستی اول", 1750), (14, "رامسس کبیر", 2000),
    (15, "مرنپتاه", 3000), (16, "ستی دوم", 4000), (17, "رامسس سوم", 5000),
    (18, "پسامتیک", 10000), (19, "آماسیس", 15000), (20, "کلئوپاترا/خوفو", 30000),
]


def get_political_rank(credit):
    idx = 0
    for i, (_, _, req) in enumerate(POLITICAL_RANKS):
        if credit >= req:
            idx = i
    return idx, POLITICAL_RANKS[idx][1]


def get_military_rank(pure_wins):
    idx = 0
    for i, (_, _, req) in enumerate(MILITARY_RANKS):
        if pure_wins >= req:
            idx = i
    return idx, MILITARY_RANKS[idx][1]


BUILDING_MAX_LEVEL = 50  # V113: from 300 to 50


def production_rate(btype, level):
    """V113: double production per level — V205: ضریبِ رویدادِ ماه"""
    base = {"farm": level * 20, "mine": level * 18, "woodshop": level * 18, "goldfactory": level * 2}.get(btype, 0)
    try:
        from handlers.events import event_prod_mult
        return int(base * event_prod_mult())
    except Exception:
        return base


def storage_capacity(level):
    """V113: double storage per level"""
    return min(level * 200, 10000)


def upgrade_cost(btype, current_level):
    base = {"farm": 20, "mine": 24, "woodshop": 24, "goldfactory": 80}.get(btype, 20)  # V113: 60% less
    gold_cost = int(base * (1.5 ** current_level))
    resource_cost = int(gold_cost * 0.5)
    return {
        "gold": gold_cost,
        "stone": resource_cost if btype != "mine" else 0,
        "wood": resource_cost if btype != "woodshop" else 0,
        "wheat": resource_cost if btype == "goldfactory" else 0,
    }


BUILDING_INFO = {
    "farm":        {"name": "🌾 مزرعه"},
    "mine":        {"name": "⛰️ معدن"},
    "woodshop":    {"name": "🪓 کارگاه چوببری"},
    "goldfactory": {"name": "💎 کارخانه طلا"},
}


# ==================== لیگ ====================
async def create_league(db, name, ltype, prize, top_n, duration_hours, created_by):
    started = datetime.now(timezone.utc)
    ends = started + timedelta(hours=duration_hours)
    cur = await db.execute(
        "INSERT INTO leagues (name, type, prize, top_n, duration_hours, started_at, ends_at, created_by) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (name, ltype, prize, top_n, duration_hours,
         started.isoformat(), ends.isoformat(), created_by)
    )
    league_id = cur.lastrowid
    await db.commit()
    return league_id


async def get_active_leagues(db):
    async with db.execute(
        "SELECT * FROM leagues WHERE status = 'active' ORDER BY started_at DESC"
    ) as cur:
        rows = await cur.fetchall()
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in rows]


async def get_league(db, league_id):
    async with db.execute("SELECT * FROM leagues WHERE id = ?", (league_id,)) as cur:
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
    return None


async def delete_league(db, league_id):
    await db.execute("DELETE FROM leagues WHERE id = ?", (league_id,))
    await db.execute("DELETE FROM league_progress WHERE league_id = ?", (league_id,))
    await db.execute("DELETE FROM league_participants WHERE league_id = ?", (league_id,))
    await db.commit()


async def end_league(db, league_id):
    league = await get_league(db, league_id)
    if not league:
        return None
    async with db.execute(
        "SELECT user_id, score FROM league_progress WHERE league_id = ? ORDER BY score DESC LIMIT 3",
        (league_id,)
    ) as cur:
        winners = await cur.fetchall()
    w1 = winners[0][0] if len(winners) > 0 else None
    w2 = winners[1][0] if len(winners) > 1 else None
    w3 = winners[2][0] if len(winners) > 2 else None
    await db.execute(
        "UPDATE leagues SET status = 'ended', winner1_id = ?, winner2_id = ?, winner3_id = ? WHERE id = ?",
        (w1, w2, w3, league_id)
    )
    await db.commit()
    return league


async def join_league(db, league_id, user_id):
    league = await get_league(db, league_id)
    if not league:
        return False, "لیگ یافت نشد"
    async with db.execute(
        "SELECT 1 FROM league_participants WHERE league_id = ? AND user_id = ?",
        (league_id, user_id)
    ) as cur:
        if await cur.fetchone():
            return False, "شما قبلاً ثبت‌نام کرده‌اید"
    u = await get_user(db, user_id)
    if not u:
        return False, "کاربر یافت نشد"
    if league["type"] == "battle":
        initial = u.get("pure_wins", 0)
    elif league["type"] == "credit":
        initial = u.get("credit", 0)
    elif league["type"] == "capital":
        initial = u.get("gold", 0)
    elif league["type"] == "build":
        async with db.execute(
            "SELECT COALESCE(SUM(level), 0) FROM buildings WHERE user_id = ?", (user_id,)
        ) as cur:
            initial = (await cur.fetchone())[0]
    else:
        initial = 0
    await db.execute(
        "INSERT OR IGNORE INTO league_participants (league_id, user_id, joined_at, initial_score) "
        "VALUES (?, ?, ?, ?)",
        (league_id, user_id, datetime.now(timezone.utc).isoformat(), initial)
    )
    await db.execute(
        "INSERT OR IGNORE INTO league_progress (league_id, user_id, score) VALUES (?, ?, 0)",
        (league_id, user_id)
    )
    await db.commit()
    return True, "ثبت‌نام موفق"


async def get_league_participants(db, league_id):
    league = await get_league(db, league_id)
    if not league:
        return []
    participants = []
    async with db.execute(
        "SELECT lp.user_id, lp.initial_score FROM league_participants lp WHERE lp.league_id = ?",
        (league_id,)
    ) as cur:
        rows = await cur.fetchall()
    for row in rows:
        user_id = row[0]
        initial = row[1]
        u = await get_user(db, user_id)
        if not u:
            continue
        if league["type"] == "battle":
            current = u.get("pure_wins", 0)
        elif league["type"] == "credit":
            current = u.get("credit", 0)
        elif league["type"] == "capital":
            current = u.get("gold", 0)
        elif league["type"] == "build":
            async with db.execute(
                "SELECT COALESCE(SUM(level), 0) FROM buildings WHERE user_id = ?", (user_id,)
            ) as cur2:
                current = (await cur2.fetchone())[0]
        else:
            current = 0
        score = current - initial
        name = u.get("first_name") or str(user_id)
        participants.append({"user_id": user_id, "name": name, "score": score})
    participants.sort(key=lambda x: x["score"], reverse=True)
    return participants


def gen_hidden_id():
    import random
    return "".join([str(random.randint(0, 9)) for _ in range(12)])


async def change_hidden_id(db, user_id):
    new_id = gen_hidden_id()
    async with db.execute("SELECT 1 FROM users WHERE hidden_id = ?", (new_id,)) as cur:
        while await cur.fetchone():
            new_id = gen_hidden_id()
            async with db.execute("SELECT 1 FROM users WHERE hidden_id = ?", (new_id,)) as cur2:
                pass
    await update_user(db, user_id, hidden_id=new_id)
    await db.commit()
    return new_id


# ==================== لشکر (Army) ====================
ARMY_UNIT_INFO = {
    "soldier": {"name": "⚔️ سرباز", "emoji": "⚔️", "uses": 1, "power": 1,
                "loot_gold": (2, 10), "loot_wheat": (10, 50), "loot_stone": (1, 5), "loot_wood": (2, 7)},
    "priest":  {"name": "📿 کاهن", "emoji": "📿", "uses": 2, "power": 5,
                "loot_gold": (50, 500), "loot_wheat": (500, 1000), "loot_stone": (50, 300), "loot_wood": (70, 700)},
    "elephant":{"name": "🐘 فیل", "emoji": "🐘", "uses": 1, "power": 50,
                "loot_gold": (1000, 5000), "loot_wheat": (5000, 10000), "loot_stone": (2000, 10000), "loot_wood": (500, 5000)},
    "wolf":    {"name": "🐺 گرگ", "emoji": "🐺", "uses": 1, "power": 1,
                "loot_gold": (1, 5), "loot_wheat": (5, 30), "loot_stone": (0, 3), "loot_wood": (1, 5)},
}

ARMY_PRICES = {
    "soldier":  {"gold": 20, "stone": 3, "wood": 0, "wheat": 0},   # V113
    "priest":   {"gold": 100, "stone": 0, "wood": 2, "wheat": 0},  # V113
    "elephant": {"gold": 700, "stone": 10, "wood": 10, "wheat": 0}, # V113
    "wolf":     {"gold": 10, "stone": 0, "wood": 0, "wheat": 0},   # V113
}


async def get_army_units(db, user_id):
    """دریافت تمام واحدهای لشکر کاربر به صورت dict"""
    async with db.execute("SELECT unit_type, count FROM army_units WHERE user_id = ? AND count > 0",
                          (user_id,)) as cur:
        rows = await cur.fetchall()
    return {row["unit_type"]: row["count"] for row in rows}


async def get_army_unit_count(db, user_id, unit_type):
    async with db.execute("SELECT count FROM army_units WHERE user_id = ? AND unit_type = ?",
                          (user_id, unit_type)) as cur:
        row = await cur.fetchone()
    return row["count"] if row else 0


async def add_army_units(db, user_id, unit_type, qty=1):
    await db.execute(
        "INSERT INTO army_units (user_id, unit_type, count) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id, unit_type) DO UPDATE SET count = count + ?",
        (user_id, unit_type, qty, qty)
    )
    await db.commit()


async def set_army_unit_count(db, user_id, unit_type, count):
    if count <= 0:
        await db.execute("DELETE FROM army_units WHERE user_id = ? AND unit_type = ?",
                         (user_id, unit_type))
    else:
        await db.execute(
            "INSERT INTO army_units (user_id, unit_type, count) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id, unit_type) DO UPDATE SET count = ?",
            (user_id, unit_type, count, count)
        )
    await db.commit()


def army_total_power(units):
    """محاسبه قدرت کل لشکر"""
    total = 0
    for utype, count in units.items():
        info = ARMY_UNIT_INFO.get(utype)
        if info:
            total += info["power"] * count
    return total


# ==================== برج دفاعی (Defense Tower) ====================
# قطعات برج دفاعی: base (پایه)، wall (دیوار)، tower (برج)
DEFENSE_PARTS = {
    "base":  {"name": "🧱 پایه برج",  "emoji": "🧱", "max_level": 15, "power_per_level": 5},
    "wall":  {"name": "🛡️ دیوار دفاعی", "emoji": "🛡️", "max_level": 15, "power_per_level": 3},
    "tower": {"name": "🗼 برج نگهبان", "emoji": "🗼", "max_level": 15, "power_per_level": 8},
}


def defense_upgrade_cost(part, current_level):
    """هزینه ارتقای هر بخش برج دفاعی"""
    base = {"base": 55, "wall": 44, "tower": 82}.get(part, 55)  # V113: 45% less
    multiplier = 1.5 ** current_level
    return {
        "gold":  int(base * multiplier),
        "stone": int(base * 0.8 * multiplier),
        "wood":  int(base * 0.5 * multiplier),
        "wheat": int(base * 0.3 * multiplier),
    }


async def get_defense_tower(db, user_id):
    """دریافت سطح تمام بخش‌های برج دفاعی"""
    async with db.execute("SELECT part, level FROM defense_tower WHERE user_id = ?", (user_id,)) as cur:
        rows = await cur.fetchall()
    return {row["part"]: row["level"] for row in rows}


async def get_defense_part_level(db, user_id, part):
    async with db.execute("SELECT level FROM defense_tower WHERE user_id = ? AND part = ?",
                          (user_id, part)) as cur:
        row = await cur.fetchone()
    return row["level"] if row else 0


async def set_defense_part_level(db, user_id, part, level):
    await db.execute(
        "INSERT INTO defense_tower (user_id, part, level) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id, part) DO UPDATE SET level = ?",
        (user_id, part, level, level)
    )
    await db.commit()


async def upgrade_defense_part(db, user_id, part):
    """ارتقای یک بخش برج دفاعی - برمی‌گرداند (success, msg, new_level)"""
    info = DEFENSE_PARTS.get(part)
    if not info:
        return False, "بخش نامعتبر", 0
    current = await get_defense_part_level(db, user_id, part)
    if current >= info["max_level"]:
        return False, "بیشترین سطح", current
    cost = defense_upgrade_cost(part, current)
    u = await get_user(db, user_id)
    if not u:
        return False, "کاربر یافت نشد", 0
    for res, amt in cost.items():
        if u.get(res, 0) < amt:
            return False, f"منابع کافی نیست (نیاز: {amt} {res})", current
    # کسر منابع
    await update_user(db, user_id,
                      gold=u["gold"] - cost["gold"],
                      stone=u["stone"] - cost["stone"],
                      wood=u["wood"] - cost["wood"],
                      wheat=u["wheat"] - cost["wheat"])
    new_level = current + 1
    await set_defense_part_level(db, user_id, part, new_level)
    return True, "ارتقا موفق", new_level


def defense_total_power(tower):
    """محاسبه قدرت دفاعی کل"""
    total = 0
    for part, level in tower.items():
        info = DEFENSE_PARTS.get(part)
        if info:
            total += info["power_per_level"] * level
    return total


# ==================== بانک ====================
# نرخ سود بر اساس مدت زمان (درصد سود روزانه)
BANK_INTEREST_RATES = {
    1:  0.015,   # 1 روز - 1.5٪ روزانه - برداشت در زمان دلخواه
    7:  0.025,   # 7 روز - 2.5٪ روزانه - برداشت حداقل 2 روز بعد
    14: 0.035,   # 14 روز - 3.5٪ روزانه - برداشت حداقل 9 روز بعد
    30: 0.05,    # 30 روز - 5٪ روزانه - برداشت حداقل 17 روز بعد
}
BANK_WITHDRAW_FEE = 0.002  # V107: 0.2٪ کارمزد برداشت
BANK_MAX_DURATION_DAYS = 30
# حداقل روز قبل از برداشت
BANK_MIN_WITHDRAW_DAYS = {
    1: 0,   # 1 روز - برداشت در زمان دلخواه
    7: 2,   # 7 روز - حداقل 2 روز بعد
    14: 9,  # 14 روز - حداقل 9 روز بعد
    30: 17, # 30 روز - حداقل 17 روز بعد
}


async def create_bank_deposit(db, user_id, amount, duration_days):
    """ایجاد سپرده بانکی"""
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    rate = BANK_INTEREST_RATES.get(duration_days, 0.01)
    withdraw_at = now + timedelta(days=duration_days)
    cur = await db.execute(
        "INSERT INTO bank_deposits (user_id, amount, deposited_at, duration_days, withdraw_at, interest_rate, status) "
        "VALUES (?, ?, ?, ?, ?, ?, 'active')",
        (user_id, amount, now.isoformat(), duration_days, withdraw_at.isoformat(), rate)
    )
    deposit_id = cur.lastrowid
    await db.commit()
    return deposit_id


async def get_user_deposits(db, user_id, active_only=True):
    """دریافت سپرده‌های کاربر"""
    if active_only:
        query = "SELECT * FROM bank_deposits WHERE user_id = ? AND status = 'active' ORDER BY deposited_at DESC"
    else:
        query = "SELECT * FROM bank_deposits WHERE user_id = ? ORDER BY deposited_at DESC"
    async with db.execute(query, (user_id,)) as cur:
        rows = await cur.fetchall()
        cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in rows]


async def withdraw_bank_deposit(db, deposit_id, admin_id):
    """برداشت سپرده - محاسبه سود و کسر کارمزد - با بررسی حداقل زمان برداشت"""
    from datetime import datetime, timezone
    async with db.execute("SELECT * FROM bank_deposits WHERE id = ? AND status = 'active'",
                          (deposit_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        return False, "سپرده یافت نشد", 0, 0, 0
    cols = [d[0] for d in cur.description]
    deposit = dict(zip(cols, row))
    now = datetime.now(timezone.utc)
    deposited_at = datetime.fromisoformat(deposit["deposited_at"])
    days_passed = max(0, (now - deposited_at).days)
    duration_days = deposit["duration_days"]
    # بررسی حداقل زمان برداشت
    min_days = BANK_MIN_WITHDRAW_DAYS.get(duration_days, 0)
    if days_passed < min_days:
        remaining = min_days - days_passed
        return False, f"⏳ هنوز نمی‌تونی برداشت کنی! {remaining} روز دیگه صبر کن.", 0, 0, 0
    # محاسبه سود
    interest = int(deposit["amount"] * deposit["interest_rate"] * days_passed)
    total = deposit["amount"] + interest
    # کارمزد برداشت 5٪
    fee = int(total * BANK_WITHDRAW_FEE)
    payout = total - fee
    # ثبت به ادمین
    admin = await get_user(db, admin_id)
    if admin:
        await update_user(db, admin_id, gold=admin["gold"] + fee)
    # علامت‌گذاری سپرده به عنوان برداشت شده
    await db.execute("UPDATE bank_deposits SET status = 'withdrawn' WHERE id = ?", (deposit_id,))
    await db.commit()
    return True, "برداشت موفق", payout, interest, fee


# ==================== صرافی ====================
# ارزش نسبی منابع (نسبت به طلا)
EXCHANGE_RATES = {
    "gold":  1.0,
    "wheat": 0.1,    # 10 گندم = 1 طلا
    "stone": 0.2,    # 5 سنگ = 1 طلا
    "wood":  0.15,   # ~6.67 چوب = 1 طلا
}
EXCHANGE_FEE = 0.05  # 5٪ کارمزد به بیت‌المال


def convert_amount(from_res, to_res, amount):
    """محاسبه مقدار دریافتی در تبدیل"""
    if from_res not in EXCHANGE_RATES or to_res not in EXCHANGE_RATES:
        return 0, 0
    from_value = amount * EXCHANGE_RATES[from_res]
    fee = int(from_value * EXCHANGE_FEE)
    net_value = from_value - fee
    to_amount = int(net_value / EXCHANGE_RATES[to_res])
    return to_amount, fee


async def do_exchange(db, user_id, from_res, to_res, amount, admin_id):
    """انجام تبدیل - برمی‌گرداند (success, msg, received, fee)"""
    if from_res == to_res:
        return False, "نمی‌توانید یک منبع را به خودش تبدیل کنید", 0, 0
    if amount <= 0:
        return False, "مقدار باید بیشتر از صفر باشد", 0, 0
    u = await get_user(db, user_id)
    if not u:
        return False, "کاربر یافت نشد", 0, 0
    if u.get(from_res, 0) < amount:
        return False, f"موجودی {from_res} کافی نیست", 0, 0
    received, fee = convert_amount(from_res, to_res, amount)
    if received <= 0:
        return False, "مقدار بسیار کم", 0, 0
    # کسر منبع مبدا
    updates = {from_res: u[from_res] - amount}
    # اضافه کردن منبع مقصد
    updates[to_res] = u.get(to_res, 0) + received
    await update_user(db, user_id, **updates)
    # کارمزد به ادمین (به صورت طلا)
    admin = await get_user(db, admin_id)
    if admin:
        # کارمزد به طلا تبدیل می‌شود
        fee_gold = int(fee)  # fee در واحد طلاست
        await update_user(db, admin_id, gold=admin["gold"] + fee_gold)
    await db.commit()
    return True, "تبدیل موفق", received, fee


# ==================== شعارها (Slogans) ====================
VALID_SLOGANS = [
    "فرعون",
    "عشق فقط فرعون",
    "فرعون را دوست می دارم",
    "سلطان فقط فرعون",
    "پادشاه فرعون بهترینه",
    "خاک پای فرعونیم",
    "فرعونی بودن افتخاره",
    # ==================== V138: +۵۰ شعار جدیدِ خیلی خفن و فرعونی ====================
    "زنده باد فرعون",
    "فرعون همیشه پیروزه",
    "نیل به احترام فرعون جاریه",
    "هرم‌ها شاهد عظمت فرعونند",
    "ما سربازان فرعونیم",
    "فرعون تا ابد",
    "تاج فرعون بر سر ماست",
    "قلب من قصر فرعونه",
    "فرعون پادشاه دل‌های ماست",
    "در سایهٔ فرعون زندگی زیباست",
    "فرعون آفتاب مصر است",
    "ای فرعون ما عاشقتم",
    "فرعون اسطوره‌ی تاریخه",
    "مصر بدون فرعون معنا نداره",
    "فرعون که باشی همه سر تعظیم فرود میارن",
    "روح فرعون در هرمی‌ها زنده‌ست",
    "فرعون امپراطور بی‌رقیب",
    "با فرعونیم تا پای جان",
    "فرعون شاه شاهانه",
    "غربالگری فقط برای فرعون",
    "سرزمین ما سرزمین فرعونه",
    "فرعون قهرمان قلعه",
    "به فرعون ایمان داریم",
    "فرعون، نامی که هرگز نمی‌میرد",
    "عظمت از فرعون یاد گرفته",
    "فرعون ستاره‌ی شب‌های نیل",
    "زیر پرچم فرعون می‌جنگیم",
    "فرعون بهترین ربات دنیاست",
    "هر روز با فرعون، هر روز شادی",
    "فرعون تکیه‌گاه ماست",
    "ای کاش همه مثل فرعون بودن",
    "فرعون لقب ماست",
    "امپراطوری فرعونیان جاودانه است",
    "فرعون طلا خالص",
    "پیروزی با فرعون است",
    "فرعون همیشه در قلب ماست",
    "مرگ بر دشمنان فرعون",
    "سپاس فرعون بزرگ",
    "فرعون افسانه‌ی واقعیه",
    "قدم در راه فرعون، قدم در راه افتخار",
    "فرعون که باشه هیچ‌کس غم نداره",
    "عقاب‌ها مال فرعونن",
    "ماسک طلایی فرعون بهترینه",
    "فرعون جهانگشای مصری",
    "ما کودکان فرعونیم",
    "فرعون مثل کوه پابرجاست",
    "به سلامتی فرعون عزیز",
    "فرعون هدیه‌ی خدایان است",
    "شکوه مصر به فرعون است",
    "فرعون پادشاه بی‌تاج و تخت",
    "همیشه فرعونی می‌مانیم",
]
SLOGAN_COOLDOWN_HOURS = 0
SLOGAN_COOLDOWN_MINUTES = 4  # V120: from 10 to 4 minutes
SLOGAN_REWARD_GOLD = 10
SLOGAN_REWARD_WHEAT = 50


# ==================== V139: سپر قبیله‌ای + دستگاه تولید طلا ====================
async def clan_shield_until(db, clan_id):
    """اگر سپر قبیله‌ای فعال باشد تا کی؟ (ISO) وگرنه None"""
    async with db.execute(
        "SELECT shield_until FROM clan_shields WHERE clan_id = ? AND shield_until > ?",
        (str(clan_id), datetime.now(timezone.utc).isoformat())) as cur:
        row = await cur.fetchone()
    return row[0] if row else None


async def activate_clan_shield(db, clan_id, user_id, hours=24):
    """فعال‌سازی سپر قبیله‌ای (۲۴ ساعت) — جایگزینی سپر قبلی"""
    until = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()
    await db.execute(
        "INSERT INTO clan_shields (clan_id, shield_until, activated_by, activated_at) "
        "VALUES (?, ?, ?, ?) "
        "ON CONFLICT(clan_id) DO UPDATE SET shield_until = excluded.shield_until, "
        "activated_by = excluded.activated_by, activated_at = excluded.activated_at",
        (str(clan_id), until, user_id, datetime.now(timezone.utc).isoformat()))
    await db.commit()
    return until


async def clan_gold_machines_tick(db):
    """V139: تولید طلای دستگاه‌ها → خزانهٔ قبیله (هر ۶۰ ثانیه)

    مقیاس‌پذیر برای ۱۰۰ هزار کاربر: «یک» دستور UPDATE تجمیعی برای همهٔ قبیله‌ها —
    بدون حلقهٔ پایتونی، بدون قفل طولانی، فقط ۲ دستور SQL در هر دقیقه.
    """
    now = datetime.now(timezone.utc).isoformat()
    # ۱) دستگاه‌های تمام‌شده غیرفعال شوند
    await db.execute(
        "UPDATE clan_gold_machines SET is_active = 0 "
        "WHERE is_active = 1 AND expires_at <= ?", (now,))
    # ۲) یک UPDATE تجمیعی: مجموع تولید هر قبیله یک‌جا به خزانه‌اش اضافه می‌شود
    await db.execute(
        "UPDATE clans SET gold = COALESCE(gold, 0) + IFNULL(("
        "SELECT SUM(rate_per_min) FROM clan_gold_machines m "
        "WHERE m.clan_id = clans.id AND m.is_active = 1 AND m.expires_at > ?), 0) "
        "WHERE id IN (SELECT DISTINCT clan_id FROM clan_gold_machines "
        "WHERE is_active = 1 AND expires_at > ?)",
        (now, now))
    await db.commit()


async def check_slogan_cooldown(db, user_id):
    """بررسی اینکه آیا کاربر می‌تونه شعار بده - برمی‌گرداند (can_say, remaining_seconds)
    V95: کوچ‌دان 10 دقیقه"""
    u = await get_user(db, user_id)
    if not u:
        return True, 0
    last = u.get("last_slogan")
    if not last:
        return True, 0
    try:
        last_dt = datetime.fromisoformat(last)
        now = datetime.now(timezone.utc)
        elapsed = (now - last_dt).total_seconds()
        cooldown_seconds = SLOGAN_COOLDOWN_MINUTES * 60
        if elapsed >= cooldown_seconds:
            return True, 0
        return False, int(cooldown_seconds - elapsed)
    except:
        return True, 0


async def record_slogan(db, user_id, chat_id, slogan):
    """ثبت شعار و اهدای جایزه"""
    u = await get_user(db, user_id)
    if not u:
        return False, "کاربر یافت نشد"
    await update_user(db, user_id,
                      gold=u["gold"] + SLOGAN_REWARD_GOLD,
                      wheat=u["wheat"] + SLOGAN_REWARD_WHEAT,
                      last_slogan=datetime.now(timezone.utc).isoformat())
    await db.execute(
        "INSERT INTO slogans (user_id, chat_id, slogan, said_at, reward_gold, reward_wheat) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, chat_id, slogan, datetime.now(timezone.utc).isoformat(),
         SLOGAN_REWARD_GOLD, SLOGAN_REWARD_WHEAT)
    )
    await db.commit()
    return True, "شعار ثبت شد"


# ==================== مواد غذایی لشکر ====================
ARMY_FOOD_INFO = {
    "meat":   {"name": "🍖 گوشت", "price_gold": 3, "price_stone": 0, "price_wheat": 0},
    "rosary": {"name": "📿 تسبیح", "price_gold": 3, "price_stone": 5, "price_wheat": 0},
    "chick":  {"name": "🐣 جوجه", "price_gold": 0, "price_stone": 0, "price_wheat": 10},
}

# نرخ مصرف هر واحد لشکر - هر 24 ساعت (V110: از 8 به 24)
ARMY_CONSUMPTION = {
    "soldier": {"food": "meat", "amount": 1, "interval_hours": 24},   # V110: 8 -> 24
    "priest":  {"food": "rosary", "amount": 1, "interval_hours": 24},
    "elephant":{"food": "meat", "amount": 3, "interval_hours": 24},
    "wolf":    {"food": "chick", "amount": 1, "interval_hours": 24},
}


async def get_army_food(db, user_id):
    """دریافت موجودی مواد غذایی کاربر"""
    async with db.execute("SELECT * FROM army_food WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
    if row:
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))
    return {"meat": 0, "rosary": 0, "chick": 0, "last_fed": None}


async def add_army_food(db, user_id, food_type, qty=1):
    """افزودن ماده غذایی"""
    food = await get_army_food(db, user_id)
    new_qty = food.get(food_type, 0) + qty
    if food.get("last_fed") is None:
        await db.execute(
            "INSERT INTO army_food (user_id, meat, rosary, chick, last_fed) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET " + food_type + " = ?",
            (user_id,
             new_qty if food_type == "meat" else 0,
             new_qty if food_type == "rosary" else 0,
             new_qty if food_type == "chick" else 0,
             datetime.now(timezone.utc).isoformat(),
             new_qty)
        )
    else:
        await db.execute(
            f"UPDATE army_food SET {food_type} = ? WHERE user_id = ?",
            (new_qty, user_id)
        )
    await db.commit()


async def consume_army_food(db, user_id):
    """مصرف مواد غذایی لشکر - هر ساعت کنترل می‌شه
    اگه غذا نباشه، لشکر گرسنه می‌شه و بعد 10 دقیقه به صاحب حمله می‌کنه"""
    food = await get_army_food(db, user_id)
    units = await get_army_units(db, user_id)
    if not units:
        return None  # لشکری نداره
    last_fed = food.get("last_fed")
    if not last_fed:
        # اولین بار - تنظیم last_fed
        await db.execute(
            "INSERT INTO army_food (user_id, meat, rosary, chick, last_fed) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET last_fed = ?",
            (user_id, food.get("meat", 0), food.get("rosary", 0), food.get("chick", 0),
             datetime.now(timezone.utc).isoformat(),
             datetime.now(timezone.utc).isoformat())
        )
        await db.commit()
        return None
    try:
        last_fed_dt = datetime.fromisoformat(last_fed)
    except:
        last_fed_dt = datetime.now(timezone.utc) - timedelta(hours=2)
    now = datetime.now(timezone.utc)
    hours_passed = (now - last_fed_dt).total_seconds() / 3600
    if hours_passed < 1:
        return None  # هنوز یک ساعت نگذشته
    # محاسبه مصرف
    needed = {"meat": 0, "rosary": 0, "chick": 0}
    for utype, count in units.items():
        if count <= 0:
            continue
        cons = ARMY_CONSUMPTION.get(utype)
        if not cons:
            continue
        # محاسبه تعداد دفعات مصرف در hours_passed ساعت
        intervals = int(hours_passed // cons["interval_hours"])
        if intervals > 0:
            needed[cons["food"]] += cons["amount"] * count * intervals
    # بررسی موجودی
    hungry = []
    for ftype, amt in needed.items():
        if amt > 0 and food.get(ftype, 0) < amt:
            # کمبود غذا
            units_consuming = [ut for ut, c in units.items() if c > 0
                              and ARMY_CONSUMPTION.get(ut, {}).get("food") == ftype]
            hungry.extend(units_consuming)
    if hungry:
        # لشکر گرسنه است
        return {"hungry": hungry, "needed": needed, "have": {
            "meat": food.get("meat", 0), "rosary": food.get("rosary", 0), "chick": food.get("chick", 0)
        }}
    # مصرف غذا
    new_meat = max(0, food.get("meat", 0) - needed["meat"])
    new_rosary = max(0, food.get("rosary", 0) - needed["rosary"])
    new_chick = max(0, food.get("chick", 0) - needed["chick"])
    await db.execute(
        "UPDATE army_food SET meat = ?, rosary = ?, chick = ?, last_fed = ? WHERE user_id = ?",
        (new_meat, new_rosary, new_chick, now.isoformat(), user_id)
    )
    await db.commit()
    return None


# ==================== تخفیف‌ها ====================
async def set_discount(db, item_name, percent, duration_hours, admin_id):
    """تنظیم تخفیف برای یک آیتم"""
    ends_at = (datetime.now(timezone.utc) + timedelta(hours=duration_hours)).isoformat()
    await db.execute(
        "INSERT INTO discounts (item_name, discount_percent, ends_at, created_by) "
        "VALUES (?, ?, ?, ?) "
        "ON CONFLICT(item_name) DO UPDATE SET discount_percent = ?, ends_at = ?, created_by = ?",
        (item_name, percent, ends_at, admin_id, percent, ends_at, admin_id)
    )
    await db.commit()


async def get_discount(db, item_name):
    """دریافت تخفیف فعلی یک آیتم - برمی‌گرداند (percent, ends_at)"""
    async with db.execute("SELECT discount_percent, ends_at FROM discounts WHERE item_name = ?",
                          (item_name,)) as cur:
        row = await cur.fetchone()
    if not row:
        return 0, None
    percent = row[0]
    ends_at = row[1]
    if ends_at:
        try:
            ends_dt = datetime.fromisoformat(ends_at)
            if datetime.now(timezone.utc) > ends_dt:
                return 0, None  # تخفیف تموم شده
        except:
            pass
    return percent, ends_at


async def get_price_with_discount(db, item_name):
    """دریافت قیمت با اعمال تخفیف"""
    async with db.execute("SELECT price, inflation FROM prices WHERE item_name = ?", (item_name,)) as cur:
        row = await cur.fetchone()
    if not row:
        return None, 0
    base_price = int(row[0] * (1 + (row[1] or 0) / 100))
    percent, _ = await get_discount(db, item_name)
    if percent > 0:
        final_price = int(base_price * (100 - percent) / 100)
        try:
            from handlers.events import event_shop_final
            final_price = event_shop_final(item_name, final_price)
        except Exception:
            pass
        return final_price, percent
    try:
        from handlers.events import event_shop_final
        return event_shop_final(item_name, base_price), 0
    except Exception:
        return base_price, 0


async def get_all_active_discounts(db):
    """دریافت همه تخفیف‌های فعال"""
    now = datetime.now(timezone.utc).isoformat()
    async with db.execute(
        "SELECT item_name, discount_percent, ends_at FROM discounts WHERE ends_at > ?",
        (now,)
    ) as cur:
        rows = await cur.fetchall()
    return [{"item_name": r[0], "percent": r[1], "ends_at": r[2]} for r in rows]


# ==================== اهرام مصر ====================
PYRAMIDS_ENTRY_COST_GOLD = 10000
PYRAMIDS_ENTRY_COST_STONE = 5000


async def get_pyramids_stars(db, user_id):
    """دریافت تعداد ستاره‌های اهرام کاربر"""
    async with db.execute("SELECT stars FROM pyramids_stars WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
    return row[0] if row else 0


async def add_pyramids_star(db, user_id):
    """افزودن یک ستاره به کاربر"""
    stars = await get_pyramids_stars(db, user_id)
    new_stars = stars + 1
    await db.execute(
        "INSERT INTO pyramids_stars (user_id, stars) VALUES (?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET stars = ?",
        (user_id, new_stars, new_stars)
    )
    await db.commit()
    # اگه به 10 ستاره رسید، 5000 پیروزی خالص بده
    if new_stars == 10:
        u = await get_user(db, user_id)
        if u:
            await update_user(db, user_id, pure_wins=u.get("pure_wins", 0) + 5000)
            await db.commit()
    return new_stars


async def create_pyramids_run(db, user_id, chat_id, message_id, path_seed):
    """ایجاد یک اجرای اهرام"""
    cur = await db.execute(
        "INSERT INTO pyramids_runs (user_id, chat_id, started_at, status, stage, message_id, path_seed) "
        "VALUES (?, ?, ?, 'active', 0, ?, ?)",
        (user_id, chat_id, datetime.now(timezone.utc).isoformat(), message_id, path_seed)
    )
    run_id = cur.lastrowid
    await db.commit()
    return run_id


async def get_active_pyramids_run(db, user_id):
    """دریافت اجرای فعال اهرام کاربر"""
    async with db.execute(
        "SELECT * FROM pyramids_runs WHERE user_id = ? AND status = 'active'",
        (user_id,)
    ) as cur:
        row = await cur.fetchone()
    if row:
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))
    return None


async def update_pyramids_run(db, run_id, **fields):
    """به‌روزرسانی اجرای اهرام"""
    if not fields:
        return
    sets = ", ".join(f"{k} = ?" for k in fields)
    vals = list(fields.values()) + [run_id]
    await db.execute(f"UPDATE pyramids_runs SET {sets} WHERE id = ?", vals)
    await db.commit()


async def end_pyramids_run(db, run_id, status, collected_gold=0, collected_wheat=0, stars=0):
    """پایان اجرای اهرام"""
    await db.execute(
        "UPDATE pyramids_runs SET status = ?, collected_gold = ?, collected_wheat = ?, stars_earned = ? "
        "WHERE id = ?",
        (status, collected_gold, collected_wheat, stars, run_id)
    )
    await db.commit()


# ==================== V82: سیستم سطح بازیکن ====================
# 50 سطح - هر سطح سخت‌تر از قبلی
# XP لازم برای سطح N: 100 * N^1.5 (نمایی)
# منابع XP: کوییز درست (50), شعار (20), نبرد پیروزی (30), تولید مثل (10), اهرام ستاره (200)

MAX_PLAYER_LEVEL = 70  # V181 (فرمان مالک): «50 لول اضافه میکنیم یعنی جمعا 70»

# V109: جدول XP سطوح طبق درخواست کاربر
LEVEL_XP_TABLE = {
    1: 100,
    2: 290,
    3: 460,
    4: 725,
    5: 1340,
    6: 1950,
    7: 2300,
    8: 2700,
    9: 3100,
    10: 3450,
    11: 3990,
    12: 4360,
    13: 4650,
    14: 5000,
    15: 5410,
    16: 5941,
    17: 6514,
    18: 7140,
    19: 7690,
    20: 9860,
    # V181 (فرمان مالک): سطوح ۲۱ تا ۷۰ — ادامهٔ منحنی قبلی، گرد به ۱۰
        21: 10410,
        22: 11010,
        23: 11640,
        24: 12330,
        25: 13070,
        26: 13870,
        27: 14730,
        28: 15660,
        29: 16660,
        30: 17740,
        31: 18910,
        32: 20180,
        33: 21550,
        34: 23040,
        35: 24650,
        36: 26400,
        37: 28300,
        38: 30370,
        39: 32610,
        40: 35060,
        41: 37730,
        42: 40630,
        43: 43800,
        44: 47260,
        45: 51040,
        46: 55170,
        47: 59700,
        48: 64650,
        49: 70080,
        50: 76040,
        51: 82580,
        52: 89770,
        53: 97670,
        54: 106360,
        55: 115930,
        56: 126480,
        57: 138120,
        58: 150960,
        59: 165150,
        60: 180840,
        61: 198200,
        62: 217430,
        63: 238730,
        64: 262370,
        65: 288600,
        66: 317750,
        67: 350160,
        68: 386230,
        69: 426400,
        70: 471170,
}


def xp_needed_for_level(level):
    """XP لازم برای رسیدن به سطح بعدی - V109: از جدول دقیق"""
    if level >= MAX_PLAYER_LEVEL:
        return 0
    return LEVEL_XP_TABLE.get(level, 100)


def get_level_progress(xp, level):
    """دریافت پیشرفت سطح - XP فعلی، XP لازم برای سطح بعدی
    V223: ضدِ None — ردیف‌هایِ قدیمیِ DB با level_xp=NULL نباید بترکند"""
    try:
        xp = int(xp or 0)
    except (TypeError, ValueError):
        xp = 0
    try:
        level = int(level or 1)
    except (TypeError, ValueError):
        level = 1
    needed = xp_needed_for_level(level)
    if needed == 0:
        return xp, 0, 100  # حداکثر سطح
    return xp, needed, min(100, int((xp / needed) * 100))


async def add_player_xp(db, user_id, xp_amount):
    """افزودن XP به کاربر و ارتقای سطح در صورت لزوم
    برمی‌گرداند: (new_level, leveled_up, levels_gained)
    V83: ادمین کل همیشه سطح 50 - XP نمی‌گیره
    V84: از XP منفی هم پشتیبانی می‌کنه (کاهش سطح)"""
    u = await get_user(db, user_id)
    if not u:
        return 1, False, 0
    # V83: ادمین کل همیشه سطح 50
    if user_id == ADMIN_ID or u.get("is_admin"):
        return MAX_PLAYER_LEVEL, False, 0
    current_level = u.get("player_level", 1)
    current_xp = u.get("level_xp", 0)
    # V182: منابع XP فانی ×۶ — تا ۵۰ سطحِ تازه واقعاً پیشرفت‌پذیر باشند
    try:
        from config import XP_MULTIPLIER
        if xp_amount > 0:
            xp_amount = int(xp_amount * XP_MULTIPLIER)
    except Exception:
        pass
    if current_level >= MAX_PLAYER_LEVEL and xp_amount > 0:
        return MAX_PLAYER_LEVEL, False, 0
    # V84: اگه XP منفی بود
    if xp_amount < 0:
        new_xp = current_xp + xp_amount
        levels_lost = 0
        # اگه XP منفی شد، سطح کم کن
        while new_xp < 0 and current_level > 1:
            current_level -= 1
            levels_lost += 1
            needed = xp_needed_for_level(current_level)
            new_xp += needed
        new_xp = max(0, new_xp)
        await db.execute(
            "UPDATE users SET player_level = ?, level_xp = ? WHERE user_id = ?",
            (current_level, new_xp, user_id)
        )
        await db.commit()
        return current_level, False, -levels_lost
    # XP مثبت
    new_xp = current_xp + xp_amount
    levels_gained = 0
    while current_level < MAX_PLAYER_LEVEL:
        needed = xp_needed_for_level(current_level)
        if new_xp >= needed:
            new_xp -= needed
            current_level += 1
            levels_gained += 1
            # V179 (فرمان مالک موج ۲۸ — اعداد نهایی): جایزهٔ رسیدن به سطح ۲۰ دنیای فانی:
            # ۲۵M طلا + ۳۰M گندم + ۲۰M سنگ + ۲۰M چوب (جک‌پات قدیمی V175: 200B/500B/400B/400B بود)
            if current_level == 20:
                try:
                    await db.execute(
                        "UPDATE users SET gold = gold + 25000000, "
                        "wheat = wheat + 30000000, "
                        "stone = stone + 20000000, "
                        "wood = wood + 20000000 "
                        "WHERE user_id = ?",
                        (user_id,)
                    )
                except Exception:
                    pass
            # V176 (فرمان مالک): «آنچه که در هر لول میدهد» حذف شد — سطح فقط با XP بالا می‌رود
            # هدیهٔ سطوح دیگر طبق مشخصات جدید مالک اضافه می‌شود
        else:
            break
    await db.execute(
        "UPDATE users SET player_level = ?, level_xp = ? WHERE user_id = ?",
        (current_level, new_xp, user_id)
    )
    await db.commit()
    # V146: قلاب سطح فانی — امتیاز لیدربورد ۳۰ روزه (بدون ایمپورت دایره‌ای؛ bot.py ثبتش می‌کند)
    if levels_gained > 0 and DB_HOOKS.get("on_level_up"):
        try:
            await DB_HOOKS["on_level_up"](db, user_id, levels_gained)
        except Exception as _he:
            logger.debug(f"on_level_up hook skip: {_he}")
    # V148: قلاب رسیدن به مکس‌لول فانی — دعوت‌نامهٔ کامل دنیای جاویدان (فرمان مالک: ۱۰۰٪ پیام بیاید)
    if levels_gained > 0 and current_level >= MAX_PLAYER_LEVEL and DB_HOOKS.get("on_max_level"):
        try:
            await DB_HOOKS["on_max_level"](user_id)
        except Exception as _he:
            logger.debug(f"on_max_level hook skip: {_he}")
    return current_level, levels_gained > 0, levels_gained


# V146: رجیستری قلاب‌های db (bot.py پرش می‌کند — ضد ایمپورت دایره‌ای)
DB_HOOKS = {}


# هر قابلیت در چه سطحی باز می‌شه - V109: سطوح جدید 1-20
FEATURE_LEVEL_REQUIREMENTS = {
    "profile": 1, "shop_menu": 1, "build_menu": 1, "rewards_menu": 1,
    "army_menu": 2, "battle_menu": 1, "med_menu": 1, "help_menu": 1,
    # V124-FIX: army_menu اینجا ۱ بود ولی LOCKED_FEATURES و COMMAND_LEVELS هر دو ۲ ؛ یکسان شد
    # V109: سطوح جدید طبق درخواست کاربر
    "will_menu": 2,         # وصیت‌نامه
    "army_buy": 2,          # لشکر (خرید)
    "lootbox_menu": 99,     # V124-FIX: باکس شانسی حذف شده (V113) — قبلاً اینجا ۲ بود و
                            # در اعلان سطح‌بالا «در سطح ۲ باز میشه» تبلیغ می‌شد!
    "treasure_hunter": 3,   # دستور گنج
    "advanced_menu": 3,     # پیشرفته
    "games_menu": 3,        # بازی‌ها
    "wheat_machine": 4,     # دستور دستگاه گندمی
    "pets_menu": 4,         # حیوانات
    "stone_machine": 5,     # دستور دستگاه سنگی
    "pact_menu": 5,         # پیمان
    "med_pharmacy": 5,      # داروخانه
    "wood_machine": 6,      # دستور دستگاه چوبی
    "med_pharmacy_2": 6,    # داروخانه (تکرار در درخواست)
    "med_immunity": 6,      # ایمنی‌ها
    "scorpion": 7,          # دستور عقرب فرعونی
    "gold_machine": 7,      # دستور دستگاه فرعونی
    "resources": 7,         # دارایی
    "bank_menu": 7,         # بانک
    "med_certificate": 8,   # مدرک
    "med_my_clinic": 8,     # مطب من
    "exchange_menu": 8,     # صرافی
    "treasury": 7,          # خزانه فرعونی - V124: گیت inline بود و تو هیچ جدولی نبود!
    "pharaoh_box": 4,       # جعبه فرعونی - V124: همینطور
    "gharatgari": 9,        # غارتگری
    "med_achievements": 10, # دستاوردها
    "loan_menu": 10,        # قرض
    "market": 11,           # بازار فرعونی - V124-FIX: قبلاً ۳ بود ولی /sell و /buy سطح ۱۱
                            # میخواستن؛ مجموعه بازار یکپارچه شد + فروش/خرید لیست‌محورِ V121
    "steal_menu": 11,       # دزدی
    "merchant": 12,         # تجارت
    "craft_menu": 12,       # ساخت
    "diplomat": 13,         # دیپلمات
    "pharaoh_council": 14,  # شورا
    "navigator": 15,        # ناوبر
    "social_menu": 15,      # اجتماعی (ازدواج و طلاق)
    "temple": 16,           # معبد ایزیس
    "reproduce_menu": 17,   # تولید مثل
    "conjugal": 17,         # قرابت
    "pyramid_digger": 18,   # حفار
    "divine_blessing": 19,  # برکت الهی
    "pyramids_start": 19,   # اهرام مصر
    # V117: فرشته‌ها
    "angels_menu": 1,       # بخش فرشته‌ها
    # V181 (فرمان مالک): سیستم‌های منتقل‌شده از جاویدان به فانی
    "garden_menu": 10,      # 🌱 باغ فرعون — «دیگر»، سطح ۱۰
    "hunt_menu": 30,        # 🏹 شکار — صفحهٔ اصلی، سطح ۳۰
    "entities_menu": 30,    # 🧬 موجودیت — «پیشرفته»، سطح ۳۰
    "evolution_menu": 45,   # 🧬 تکامل موجودیت — سطح ۴۵
}


async def check_feature_access(db, user_id, feature_key):
    """بررسی دسترسی کاربر به قابلیت
    برمی‌گرداند: (has_access, required_level, current_level)
    V83: ادمین کل همیشه دسترسی کامل داره"""
    required_level = FEATURE_LEVEL_REQUIREMENTS.get(feature_key, 1)
    u = await get_user(db, user_id)
    # V83: ادمین کل همیشه سطح 50
    if user_id == ADMIN_ID or (u and u.get("is_admin")):
        return True, required_level, MAX_PLAYER_LEVEL
    current_level = u.get("player_level", 1) if u else 1
    return current_level >= required_level, required_level, current_level


def get_player_level_safe(u, user_id=None):
    """V83: دریافت سطح بازیکن با در نظر گرفتن ادمین کل
    اگه کاربر ادمین کل باشه، همیشه 50 برمی‌گردونه"""
    if user_id is not None and user_id == ADMIN_ID:
        return MAX_PLAYER_LEVEL
    if u and u.get("is_admin"):
        return MAX_PLAYER_LEVEL
    return u.get("player_level", 1) if u else 1


def get_unlocked_features(level):
    """دریافت لیست قابلیت‌های باز شده برای سطح مشخص"""
    unlocked = []
    for feature, req_level in FEATURE_LEVEL_REQUIREMENTS.items():
        if level >= req_level:
            unlocked.append(feature)
    return unlocked


def get_next_unlock(level):
    """دریافت قابلیت بعدی که در سطح بالاتر باز می‌شه"""
    next_features = []
    for feature, req_level in FEATURE_LEVEL_REQUIREMENTS.items():
        if req_level > level:
            next_features.append((feature, req_level))
    if not next_features:
        return None, 0
    next_features.sort(key=lambda x: x[1])
    return next_features[0]


# اطلاعات قابلیت‌ها برای نمایش - V109: سطوح جدید 1-20
FEATURE_INFO = {
    # سطح 2
    "will_menu": ("📜 وصیت‌نامه", "نوشتن وصیت فرعونی"),
    "army_buy": ("🏰 لشکر", "خرید و فرماندهی لشکر"),
    "lootbox_menu": ("🎁 باکس شانسی", "باکس برنزی/نقره‌ای/طلایی/الماسی"),
    # سطح 3
    "treasure_hunter": ("🗺️ شکار گنج", "شکار گنج‌های مخفی صحرا (دستور: گنج)"),
    "advanced_menu": ("🎯 پیشرفته", "باز کردن منوی پیشرفته با قابلیت‌های بیشتر"),
    "games_menu": ("🎲 بازی‌ها", "تاس، چرخ شانس، تخم مرغ و..."),
    # سطح 4
    "wheat_machine": ("🌾 دستگاه گندمی", "دستگاه تولید گندم (دستور: دستگاه گندمی)"),
    "pets_menu": ("🐾 حیوانات", "حیوانات خانگی و ماموریت‌ها (دستور: حیوانات)"),
    # سطح 5
    "stone_machine": ("🪨 دستگاه سنگی", "دستگاه تولید سنگ (دستور: دستگاه سنگی)"),
    "pact_menu": ("🤝 پیمان", "پیمان عدم حمله با دیگران"),
    "med_pharmacy": ("💊 داروخانه", "خرید دارو برای درمان"),
    # سطح 6
    "wood_machine": ("🪵 دستگاه چوبی", "دستگاه تولید چوب (دستور: دستگاه چوبی)"),
    "med_immunity": ("🛡️ ایمنی‌ها", "ایمنی در برابر بیماری‌ها"),
    # سطح 7
    "scorpion": ("🦂 عقرب فرعونی", "حمله با عقرب به دیگران (دستور: عقرب فرعونی)"),
    "gold_machine": ("💎 دستگاه فرعونی", "دستگاه تولید طلا (دستور: دستگاه فرعونی)"),
    "resources": ("💰 دارایی", "مشاهده منابع شما"),
    "bank_menu": ("🏦 بانک", "سپرده‌گذاری و برداشت با سود"),
    # سطح 8
    "med_certificate": ("🩺 مدرک پزشکی", "گرفتن مدرک پزشکی برای درمان"),
    "med_my_clinic": ("🩺 مطب من", "باز کردن مطب پزشکی"),
    "exchange_menu": ("💱 صرافی", "تبدیل منابع"),
    # سطح 9
    "gharatgari": ("⚔️ غارتگری", "غارت منابع از صحرا با لشکر (دستور: غارتگری)"),
    # سطح 10
    "med_achievements": ("🎖️ دستاوردها", "دستاوردهای پزشکی"),
    "loan_menu": ("💵 قرض", "گرفتن وام با سود"),
    # سطح 11
    "market": ("🏪 بازار فرعونی", "خرید و فروش (دستور: /market, /sell, /buy)"),
    "steal_menu": ("🕵️ دزدی", "دزدی از دیگران"),
    # سطح 12
    "merchant": ("🐪 تجارت", "تجارت با کاروان‌ها و سود (دستور: تجارت)"),
    "craft_menu": ("🔨 ساخت", "ساخت آیتم از منابع"),
    # سطح 13
    "diplomat": ("🤵 دیپلمات", "دیپلماسی و معاملات خاص (دستور: دیپلمات)"),
    # سطح 14
    "pharaoh_council": ("👑 شورای فرعون", "شورای مشاوره و پاداش عظیم (دستور: شورا)"),
    # سطح 15
    "navigator": ("⛵ ناوبر نیل", "سفر در نیل و کشف منابع (دستور: ناوبر)"),
    "social_menu": ("👥 اجتماعی", "ازدواج و طلاق"),
    # سطح 16
    "temple": ("🏛️ معبد ایزیس", "معبد برای دعا و پاداش (دستور: معبد)"),
    # سطح 17
    "reproduce_menu": ("👶 تولید مثل", "تولید مثل و فرزندان"),
    "conjugal": ("💕 قرابت", "قرابت با همسر و پاداش ویژه (دستور: قرابت)"),
    # سطح 18
    "pyramid_digger": ("⛏️ حفار اهرام", "حفر اهرام و کشف گنج (دستور: حفار)"),
    # سطح 19
    "divine_blessing": ("✨ برکت الهی", "برکت خدایان و پاداش نهایی (دستور: برکت الهی)"),
    "pyramids_start": ("🔺 اهرام مصر", "ماجراجویی اهرام مصر"),
}





# ==================== کمکی‌های دیتابیس ====================




ENTITY_PURGE_TABLES = [
    # V181: پاکسازی کامل یک کاربر — جدول‌های ناموجود بی‌صدا رد می‌شوند
    # نکتهٔ V149: همهٔ این جدول‌ها ستون user_id دارند
    "entity_users", "entity_wizards", "entity_spells", "entity_race_items",
    "entity_evolutions", "entity_bites", "entity_wolf_wounds", "entity_sleep",
    "entity_blood_bank", "entity_compulsions", "hunt_log",
    "garden", "garden_plots", "garden_sick",
    "clan_members", "user_pets", "pet_food", "buildings", "inventory", "army_units",
    "army_food", "defense_tower", "treasury", "bank_deposits", "loans",
    "league_participants", "user_angels", "machines", "wills", "shadow_members",
    "market_listings", "tournament_participants", "user_diseases",
    "medical_certificates", "medical_insurance", "slogans", "pyramids_runs",
    "pyramids_stars", "user_titles",
]


async def get_entity_user(db, user_id):
    """V181: ردیف موجودیت کاربر (سابقاً eternal_users)"""
    async with db.execute("SELECT * FROM entity_users WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
    return None


async def update_entity_user(db, user_id, **fields):
    if not fields:
        return
    vals = []
    for v in fields.values():
        if isinstance(v, int) and not isinstance(v, bool):
            v = SQLITE_INT_MAX if v > SQLITE_INT_MAX else (SQLITE_INT_MIN if v < SQLITE_INT_MIN else v)
        vals.append(v)
    sets = ", ".join(f"{k} = ?" for k in fields)
    vals.append(user_id)
    await db.execute(f"UPDATE entity_users SET {sets} WHERE user_id = ?", vals)


async def get_all_entity_ids(db):
    """همهٔ صاحبان موجودیت"""
    async with db.execute("SELECT user_id FROM entity_users") as cur:
        return [r[0] for r in await cur.fetchall()]


async def add_activity_score(db, kind, user_id, pts):
    """افزودن امتیاز به دورهٔ فعال لیدربورد فانی (UPSERT اتمی)"""
    if not pts:
        return
    now = datetime.now(timezone.utc).isoformat()
    async with db.execute(
        "SELECT id FROM mortal_periods WHERE kind = ? AND status = 'active' ORDER BY id DESC LIMIT 1",
        (kind,)) as cur:
        row = await cur.fetchone()
    if not row:
        from datetime import timedelta
        await db.execute(
            "INSERT INTO mortal_periods (kind, started_at, ends_at, status) VALUES (?, ?, ?, 'active')",
            (kind, now, (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()))
        await db.commit()
        async with db.execute(
            "SELECT id FROM mortal_periods WHERE kind = ? AND status = 'active' ORDER BY id DESC LIMIT 1",
            (kind,)) as cur:
            row = await cur.fetchone()
    pid = row[0]
    await db.execute(
        "INSERT INTO mortal_scores (period_id, kind, user_id, score) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(period_id, kind, user_id) DO UPDATE SET score = score + excluded.score",
        (pid, kind, user_id, int(pts)))


# ==================== V181: مهاجرت یک‌بارِ دنیای جاویدان → فانی ====================
# فرمان مالک: «کسانی که در دنیای جاویدان بودند خودکار به لول 20 منتقل میشوند و به رسم
# معذرت خواهی 2M طلا هدیه داده شوند با اطلاع عذر خواهی»
V181_LEGACY_MAP = {
    "eternal_wizards":     "entity_wizards",
    "eternal_spells":      "entity_spells",
    "eternal_race_items":  "entity_race_items",
    "eternal_evolutions":  "entity_evolutions",
    "eternal_bites":       "entity_bites",
    "eternal_wolf_wounds": "entity_wolf_wounds",
    "eternal_sleep":       "entity_sleep",
    "eternal_blood_bank":  "entity_blood_bank",
    "eternal_compulsions": "entity_compulsions",
    "eternal_hunt_log":    "hunt_log",
    "eternal_garden":      "garden",
    "eternal_garden_plots": "garden_plots",
    "eternal_garden_sick": "garden_sick",
}
# نگاشت ستون‌های Users جاویدان → ارز فانی (ارزش‌حفظی بر پایهٔ CURRENCY_VALUES قبلی)
V181_CUR_MAP = [
    ("gold", "gold", 1),           # طلا جاویدان → طلا
    ("obsidian", "gold", 990),     # سیاه‌نما ×۹۹۰ طلا
    ("divine_stone", "stone", 14),  # سنگ الهی ×۱۴ سنگ
    ("divine_credit", "credit", 50),  # اعتبار الهی ×۵۰ اعتبار
    ("tree", "wheat", 10),         # درخت ×۱۰ گندم
    ("water", "gold", 112),        # آب ×۱۱۲ طلا
    ("air", "gold", 158),          # هوا ×۱۵۸ طلا
    ("fire", "gold", 192),         # آتش ×۱۹۲ طلا
]


async def migrate_v181(db):
    """مهاجرت یک‌بار: کپی داده‌های جاویدان → جداول فانی + ارتقای سطح ۲۰ + طلا + DM."""
    from config import MIGRATION_LEVEL, MIGRATION_GOLD
    done = None
    async with db.execute("SELECT value FROM settings WHERE key = 'v181_migration_done'") as cur:
        done = await cur.fetchone()
    if done:
        return
    async with db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'eternal%'") as cur:
        legacy = [r[0] for r in await cur.fetchall()]

    migrated_users = 0
    if "eternal_users" in legacy:
        async with db.execute("SELECT * FROM eternal_users") as cur:
            cols = [d[0] for d in cur.description]
            rows = await cur.fetchall()
        for r in rows:
            eu = dict(zip(cols, r))
            uid = eu["user_id"]
            # ردیف موجودیت (نژاد + شکار)
            await db.execute(
                "INSERT OR IGNORE INTO entity_users (user_id, race, race_chosen_at, hunt_started_at, "
                "hunt_ends_at, hunt_status, hunt_last_start, hunts_total, hunts_won) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (uid, eu.get("race"), eu.get("race_chosen_at"), eu.get("hunt_started_at"),
                 eu.get("hunt_ends_at"), eu.get("hunt_status"), eu.get("hunt_last_start"),
                 eu.get("hunts_total") or 0, eu.get("hunts_won") or 0))
            # ارتقای سطح فانی + هدیهٔ عذرخواهی + تبدیل دارایی‌ها
            conv = {}
            total_gold = int(MIGRATION_GOLD)
            await ensure_user(db, uid)
            for old_col, new_col, mult in V181_CUR_MAP:
                amt = int(eu.get(old_col) or 0)
                if amt <= 0:
                    continue
                gain = amt * mult
                gain = min(gain, SQLITE_INT_MAX)
                conv[new_col] = conv.get(new_col, 0) + gain
                if new_col == "gold":
                    total_gold += gain
            total_gold = min(total_gold, SQLITE_INT_MAX)
            await db.execute(
                "UPDATE users SET player_level = MAX(player_level, ?), "
                "gold = CAST(MIN(9223372036854775807, CAST(gold AS INTEGER) + ?) AS INTEGER), "
                "stone = CAST(MIN(9223372036854775807, CAST(stone AS INTEGER) + ?) AS INTEGER), "
                "credit = CAST(MIN(9223372036854775807, CAST(credit AS INTEGER) + ?) AS INTEGER), "
                "wheat = CAST(MIN(9223372036854775807, CAST(wheat AS INTEGER) + ?) AS INTEGER) "
                "WHERE user_id = ?",
                (MIGRATION_LEVEL, total_gold, conv.get("stone", 0),
                 conv.get("credit", 0), conv.get("wheat", 0), uid))
            await db.execute(
                "INSERT OR REPLACE INTO mortal_migration_log "
                "(user_id, old_eternal_level, gold_grant, converted, apology_sent, created_at) "
                "VALUES (?, ?, ?, ?, 0, ?)",
                (uid, eu.get("current_level") or 0, int(MIGRATION_GOLD),
                 json.dumps(conv, ensure_ascii=False), datetime.now(timezone.utc).isoformat()))
            migrated_users += 1
    # کپی جداول دیگر — باغ با نگاشت ستون‌های صریح (جدول قدیمی seed_tree/prod_tree دارد)
    for legacy_tbl, new_tbl in V181_LEGACY_MAP.items():
        if legacy_tbl not in legacy:
            continue
        try:
            if legacy_tbl == "eternal_bites":
                await db.execute(
                    "INSERT OR REPLACE INTO entity_bites (biter_id, victim_id, race, rewards, at) "
                    "SELECT biter_id, victim_id, race, rewards, at FROM eternal_bites")
            elif legacy_tbl == "eternal_garden":
                await db.execute(
                    "INSERT OR REPLACE INTO garden (user_id, pond_level, pond_water, pesticide, "
                    "pesticide_until, seed_wheat, seed_grass, seed_pome, seed_grape, "
                    "prod_wheat, prod_grass, prod_pome, prod_grape, compost, planted_total, "
                    "harvest_total, death_total) "
                    "SELECT user_id, pond_level, pond_water, pesticide, pesticide_until, "
                    "seed_wheat, seed_grass, seed_pome, seed_grape, "
                    "prod_wheat, prod_grass, prod_pome, prod_grape, compost, planted_total, "
                    "harvest_total, death_total FROM eternal_garden")
            else:
                await db.execute(f"INSERT INTO {new_tbl} SELECT * FROM {legacy_tbl}")
        except Exception as e:
            logger.error(f"V181 migrate copy {legacy_tbl} → {new_tbl}: {e}")
    # دوره‌های لیدربورد فانی (فقط دوره‌های kind='mortal')
    if "eternal_periods" in legacy:
        await db.execute(
            "INSERT INTO mortal_periods (id, kind, started_at, ends_at, status, closed_at, rewards_given) "
            "SELECT id, 'mortal', started_at, ends_at, status, closed_at, rewards_given "
            "FROM eternal_periods WHERE kind = 'mortal'")
        await db.execute(
            "INSERT OR IGNORE INTO mortal_scores (period_id, kind, user_id, score) "
            "SELECT s.period_id, 'mortal', s.user_id, s.score FROM eternal_scores s "
            "JOIN eternal_periods p ON p.id = s.period_id WHERE p.kind = 'mortal'")
    # حذف همهٔ جدول‌های جاویدان (فرمان مالک: «از دیسک و همه جا حذفشون»)
    for t in legacy:
        try:
            await db.execute(f"DROP TABLE IF EXISTS {t}")
        except Exception as e:
            logger.error(f"V181 drop {t}: {e}")
    for idx_row in ("idx_ehunt_user", "idx_eduel_winner", "idx_eduel_loser", "idx_eswords_user",
                    "idx_eritems_user", "idx_ebook_user", "idx_eperiods_kind", "idx_escores_rank",
                    "idx_eshweek_status", "idx_bites_biter", "idx_compel_vampire", "idx_compel_victim",
                    "idx_garden_plots_active"):
        try:
            await db.execute(f"DROP INDEX IF EXISTS {idx_row}")
        except Exception:
            pass
    await db.execute(
        "INSERT INTO settings (key, value) VALUES ('v181_migration_done', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (datetime.now(timezone.utc).isoformat(),))
    await db.commit()
    logger.info(f"V181 MIGRATION: {migrated_users} جاویدان به فانی منتقل شد "
                f"(سطح {MIGRATION_LEVEL} + {MIGRATION_GOLD} طلا + تبدیل دارایی) — جدول‌های legacy حذف شدند")


async def settings_get(db, key, default=None):
    async with db.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cur:
        row = await cur.fetchone()
        return row[0] if row else default


async def settings_set(db, key, value):
    await db.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, str(value)))


def hour_key_now():
    """کلید ساعتی YYYYMMDDHH (UTC) برای امتیازهای ساعتی"""
    return datetime.now(timezone.utc).strftime("%Y%m%d%H")


def ensure_miniapp_claims():
    """V167: جدول claimed مینی‌اپ (ادغام‌شده از db V165)"""
    import sqlite3 as _s3, os as _os
    _c = _s3.connect(_os.environ.get("PHARAOH_DB", "pharaoh_empire.db"))
    _c.execute('CREATE TABLE IF NOT EXISTS miniapp_claims (user_id INTEGER PRIMARY KEY, last_ts INTEGER)')
    _c.commit(); _c.close()


# ═══════════ V197 — سیستمِ معرفی ═══════════
async def add_referral(db, referrer_id, invited_id):
    """ثبتِ معرفی — فقط برای کاربرِ تازه‌وارد و فقط بارِ اول؛ False اگر قبلاً ثبت شده"""
    from datetime import datetime, timezone
    if referrer_id == invited_id:
        return False
    try:
        await db.execute(
            "INSERT INTO referrals (referrer_id, invited_id, at) VALUES (?, ?, ?)",
            (referrer_id, invited_id, datetime.now(timezone.utc).isoformat()))
        await db.commit()
        return True
    except Exception:  # UNIQUE — قبلاً با لینکِ دیگری آمده
        return False


async def referral_count(db, uid):
    async with db.execute("SELECT COUNT(*) FROM referrals WHERE referrer_id=?", (uid,)) as cur:
        return (await cur.fetchone())[0]


async def referral_recent(db, uid, limit=5):
    rows = []
    async with db.execute(
        "SELECT r.invited_id, r.at, u.first_name FROM referrals r "
        "LEFT JOIN users u ON u.user_id = r.invited_id "
        "WHERE r.referrer_id=? ORDER BY r.id DESC LIMIT ?", (uid, limit)) as cur:
        async for row in cur:
            rows.append(row)
    return rows
