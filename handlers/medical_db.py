"""
توابع دیتابیس سیستم پزشکی V73
این فایل فقط توابع پزشکی رو نگه می‌داره و از db.py برای توابع پایه استفاده می‌کنه
"""
import random
from datetime import datetime, timedelta, timezone
from db import get_user, get_all_buildings


# ==================== 75 بیماری ====================
# 50 بیماری سطح 1 (رایج و خفیف)
# 15 بیماری سطح 2 (کمتر رایج)
# 7 بیماری سطح 3 (نادر)
# 3 بیماری سطح 4 (خیلی نادر)

DISEASES_DATA = [
    # ---- سطح 1 (50 بیماری رایج) ----
    (1, "سرماخوردگی کاهی", 1, "آخ جونم، یه سرماخوردگی ساده ولی آزاردهنده!", "production_penalty", 10, 12, "🤧"),
    (2, "سردرد گندم", 1, "سرت داره میترکه، انگار یه سنگ روشه!", "production_penalty", 15, 12, "😵"),
    (3, "معده‌درد نیل", 1, "معدهت هول میده، انگار نیل توش موج میزنه!", "production_penalty", 20, 12, "🤢"),
    (4, "تب خفیف صحرا", 1, "بدنت یه کم داغه، صحرا اتش گرفته!", "build_penalty", 10, 12, "🌡️"),
    (5, "سرفه خشک", 1, "سرفه‌هات همه رو بیدار میکنه!", "production_penalty", 10, 12, "😷"),
    (6, "گلودرد ملایم", 1, "گلت یه کم میسوزه، حرف زدن سخته!", "build_penalty", 10, 12, "🔥"),
    (7, "خارش پوست", 1, "همش میخوای بخاری، دیوونه میشی!", "production_penalty", 10, 12, "😖"),
    (8, "دل‌درد پیشانی", 1, "دلت هول میده، نمی‌دونی چرا!", "production_penalty", 15, 12, "🤕"),
    (9, "خستگی مفرط", 1, "هیچ حالی نداری، فقط میخوای بخوابی!", "production_penalty", 25, 12, "😴"),
    (10, "بی‌خوابی شنی", 1, "خواب نمیاد، شنا توی سرت!", "production_penalty", 15, 12, "🌙"),
    (11, "ریزش مو", 1, "موهات میرن، تاجت داره طاس میشه!", "build_penalty", 5, 12, "👨‍🦲"),
    (12, "پف چشم", 1, "چشما پف کرده، انگار گریه کردی!", "production_penalty", 10, 12, "🥱"),
    (13, "آبریزش بینی", 1, "همش آبریزشه، دستمال لازم داری!", "production_penalty", 15, 12, "🤧"),
    (14, "عطسه مداوم", 1, "هر 5 ثانیه یه عطسه!", "build_penalty", 10, 12, "🤧"),
    (15, "خشکی پوست", 1, "پوستت مثل خشک صحراست!", "production_penalty", 5, 12, "🏜️"),
    (16, "ترک لب", 1, "لبات ترک خورده، خندیدن درده!", "production_penalty", 5, 12, "👄"),
    (17, "سوزش سردل", 1, "سردلت میسوزه، نمی‌تونی درست بخوری!", "production_penalty", 15, 12, "💔"),
    (18, "تب داخلی", 1, "از درون داغه، بیرون سرد!", "build_penalty", 15, 12, "🔥"),
    (19, "ضعف عمومی", 1, "همش ضعف داری، قدرت نداری!", "production_penalty", 20, 12, "😰"),
    (20, "گیجی موقت", 1, "گیج شدی، نمی‌دونی کجایی!", "build_penalty", 15, 12, "🌀"),
    (21, "تاری دید", 1, "چشمت تار میبینه، هاله دور چراغا!", "build_penalty", 15, 12, "👁️"),
    (22, "وز گوش", 1, "گوشت وز میکنه، زنگ میخوره!", "production_penalty", 10, 12, "👂"),
    (23, "بویایی ضعیف", 1, "هیچ چیزی رو حس نمیکنی!", "production_penalty", 5, 12, "👃"),
    (24, "چشک‌چشک", 1, "چشمت همش چشک میزنه!", "production_penalty", 10, 12, "👁️"),
    (25, "لرزش دست", 1, "دستات میلرزه، نمی‌تونی درست بگیری!", "build_penalty", 20, 12, "✋"),
    (26, "یخ‌زدگی خفیف", 1, "انگشتات یخ زده، بی‌حس شدن!", "production_penalty", 15, 12, "🥶"),
    (27, "سوءهاضمه", 1, "زیاد خوردی، حالت بد شده!", "production_penalty", 20, 12, "🤮"),
    (28, "یبوست شنی", 1, "شنا توی شکمت گیر کرده!", "production_penalty", 15, 12, "😬"),
    (29, "اسهال سبک", 1, "نمی‌تونی از دستشویی بلند شی!", "production_penalty", 20, 12, "🚽"),
    (30, "نفخ شکم", 1, "شکمت مثل بادکنک پر از گاز!", "production_penalty", 10, 12, "🎈"),
    (31, "ترش کردن", 1, "ترش میکنی، آبروریزون!", "production_penalty", 5, 12, "💦"),
    (32, "سردرد پیشانی", 1, "جلوی سرت درد میکنه، مثل میخ!", "build_penalty", 20, 12, "📌"),
    (33, "کمردرد خفیف", 1, "کمرت داد میزنه، خم نمیشی!", "build_penalty", 15, 12, "🔙"),
    (34, "درد پا", 1, "پات داره میسوزه، راه رفتن سخته!", "build_penalty", 15, 12, "🦵"),
    (35, "درد مفاصل", 1, "مفصلاتت صدا میدن، شاید زنگ دارن!", "build_penalty", 20, 12, "🦴"),
    (36, "گرفتگی عضله", 1, "عضلت گرفت، نمی‌تونی تکون بدی!", "build_penalty", 15, 12, "💪"),
    (37, "کشیدگی کمر", 1, "کمرت کشیده، قوز کردی!", "build_penalty", 20, 12, "🙇"),
    (38, "خارش گلو", 1, "گلت خارش داره، سرفه میکنی!", "production_penalty", 10, 12, "🐉"),
    (39, "بدنبینی", 1, "همه چی رو بد میبینی، بدبین شدی!", "production_penalty", 10, 12, "😐"),
    (40, "بی‌حوصلگی", 1, "از همه چی بی‌حوصله‌ای!", "production_penalty", 15, 12, "😒"),
    (41, "افسردگی خفیف", 1, "غصه خوردی، دلتنگ شدی!", "production_penalty", 20, 12, "😢"),
    (42, "اضطراب موقت", 1, "نگرانی، دلت میلرزه!", "build_penalty", 15, 12, "😰"),
    (43, "بی‌اشتهایی", 1, "هیچی نمیخوری، لاغر شدی!", "production_penalty", 15, 12, "🥗"),
    (44, "پراشتهایی", 1, "همش گرسنه‌ای، چاق میشی!", "production_penalty", 10, 12, "🍔"),
    (45, "تشنگی مفرط", 1, "همش تشنه‌ای، آب کافی نیست!", "production_penalty", 10, 12, "💧"),
    (46, "گرسنگی کاذب", 1, "گرسنه نیستی ولی میخوای بخوری!", "production_penalty", 5, 12, "🍪"),
    (47, "تعریق شبانه", 1, "شب‌ها عرق میکنی، رخت خیس!", "production_penalty", 10, 12, "💦"),
    (48, "لرزش صدا", 1, "صدات میلرزه، حرف نمیزنه درست!", "build_penalty", 10, 12, "🗣️"),
    (49, "خشکی دهان", 1, "دهنت خشکه، آب زیاد بخور!", "production_penalty", 5, 12, "🌵"),
    (50, "بوی بد دهان", 1, "دهنت بوی بد میده، کسی نمیاد کنارت!", "production_penalty", 5, 12, "🤢"),

    # ---- سطح 2 (15 بیماری کمتر رایج) ----
    (51, "تب رع خفیف", 2, "خدای خورشید خشمگینه، تب بالایی!", "production_penalty", 35, 24, "☀"),
    (52, "آنفولانزای فرعون", 2, "آنفولانزای سلطنتی، بدنت تکون میخوره!", "production_penalty", 40, 24, "🤒"),
    (53, "اسهال خونی", 2, "اسهال خونی، خطرناکه!", "production_penalty", 50, 24, "🩸"),
    (54, "ذات‌الجان خفیف", 2, "ریه‌هات ملتهبه، نفست تنگ!", "build_penalty", 45, 24, "🫁"),
    (55, "عفونت مجاری ادراری", 2, "عفونت ادراری، درد زیاد!", "production_penalty", 40, 24, "🚽"),
    (56, "سنگ کلیه کوچک", 2, "سنگ کلیه، درد غیرقابل تحمل!", "build_penalty", 50, 24, "🪨"),
    (57, "میگرن شدید", 2, "میگرن کوبنده، نور حساس!", "build_penalty", 45, 24, "🧠"),
    (58, "آرتروز پیشانی", 2, "مفصلاتت سخت شده، صدا میدن!", "build_penalty", 40, 24, "🦴"),
    (59, "اگزما پخش‌شده", 2, "اگزما سراسری، خارش وحشتناک!", "production_penalty", 35, 24, "🔴"),
    (60, "آلرژی فصلی", 2, "آلرژی فصلی، عطسه و چشم آبدار!", "production_penalty", 30, 24, "🌸"),
    (61, "تیفویید خفیف", 2, "تب تیفویید، لکه‌های صورتی!", "production_penalty", 45, 24, "🌡️"),
    (62, "مالاریا خفیف", 2, "مالاریا، تب و لرز متناوب!", "production_penalty", 50, 24, "🦟"),
    (63, "هپاتیت خفیف", 2, "کبدت ملتهبه، زردی!", "build_penalty", 50, 24, "🟡"),
    (64, "زخم معده", 2, "زخم معده، درد بعد از غذا!", "production_penalty", 45, 24, "🩹"),
    (65, "تنگی نفس خفیف", 2, "نفست بند میاد، نگران نباش!", "build_penalty", 40, 24, "😮‍💨"),

    # ---- سطح 3 (7 بیماری نادر) ----
    (66, "طاعون طلایی صحرا", 3, "طاعون طلایی، تب کردی و سرگیجه!", "production_penalty", 70, 48, "💛"),
    (67, "تب حصبه", 3, "حصبه، تب بالا و ضعف شدید!", "production_penalty", 75, 48, "🔥"),
    (68, "بیماری نیل (بیل‌هارزیا)", 3, "بیل‌هارزیا، انگل در خون!", "build_penalty", 70, 48, "🌊"),
    (69, "جذام خفیف", 3, "جذام، پوست ریختن!", "build_penalty", 80, 48, "🤍"),
    (70, "فلج اطفال خفیف", 3, "فلج موقت، راه رفتن سخته!", "build_penalty", 85, 48, "🦽"),
    (71, "مننژیت باکتریایی", 3, "مننژیت، گردن سفت!", "production_penalty", 80, 48, "🧠"),
    (72, "وبا", 3, "وبا، اسهال شدید و کم‌آبی!", "production_penalty", 90, 48, "💧"),

    # ---- سطح 4 (3 بیماری خیلی نادر) ----
    (73, "طاعون سیاه فرعون", 4, "طاعون سیاه، مرگ در کمینه!", "production_penalty", 95, 96, "💀"),
    (74, "تب خونریزی‌دهنده ایزیس", 4, "تب خونریزی‌دهنده، خون از همه جا!", "build_penalty", 95, 96, "🩸"),
    (75, "مومیایی‌کننده اوزیریس", 4, "مومیایی‌کننده، بدنت داره خشک میشه!", "build_penalty", 100, 96, "⚰️"),
]


# ==================== تنظیمات مدرک پزشکی ====================
MEDICAL_CERTIFICATE_LEVELS = {
    1: {
        "name": "مدرک پزشکی مبتدی",
        "price": 8_000,  # V113  # V113
        "treats_levels": [1],
        "success_rate": 0.65,
        "reward_min": 5_000,  # V113
        "reward_max": 20_000,
        "description": "مدرک پایه - درمان بیماری‌های سطح 1",
        "emoji": "📜",
    },
    2: {
        "name": "مدرک پزشکی پیشرفته",
        "price": 31_000,  # V113  # V113
        "treats_levels": [1, 2],
        "success_rate": 0.72,
        "reward_min": 40_000,
        "reward_max": 70_000,
        "description": "درمان بیماری‌های سطح 1 و 2",
        "emoji": "📋",
    },
    3: {
        "name": "مدرک پزشکی متخصص",
        "price": 450_000,  # V113
        "treats_levels": [1, 2, 3],
        "success_rate": 0.80,
        "reward_min": 70_000,
        "reward_max": 120_000,
        "description": "درمان بیماری‌های سطح 1 تا 3",
        "emoji": "🎓",
    },
    4: {
        "name": "مدرک پزشکی استاد",
        "price": 1_950_000,  # V113
        "treats_levels": [1, 2, 3, 4],
        "success_rate": 0.88,
        "reward_min": 60_000,  # V113
        "reward_max": 100_000,
        "description": "درمان همه بیماری‌ها حتی سخت‌ترین‌ها",
        "emoji": "🏆",
    },
    5: {
        "name": "مدرک پزشکی افسانه‌ای",
        "price": 4_100_000,  # V113
        "treats_levels": [1, 2, 3, 4],
        "success_rate": 0.96,
        "reward_min": 120_000,  # V113
        "reward_max": 200_000,
        "description": "عالی‌ترین مدرک - درمان با نرخ موفقیت 96٪",
        "emoji": "👑",
    },
}


# شرایط خرید مدرک
MEDICAL_CERTIFICATE_REQUIREMENTS = {
    "min_credit": 100,         # حداقل اعتبار
    "min_building_level": 10,  # همه ساختمان‌ها سطح 10+
    "min_wins": 10,            # حداقل پیروزی
}


# ==================== دستاوردهای پزشکی ====================
MEDICAL_ACHIEVEMENTS = {
    "kind_doctor": {
        "name": "دکتر مهربون",
        "description": "10 بیمار رو رایگان درمان کن",
        "emoji": "❤",
        "requirement": {"type": "free_treatments", "value": 10},
    },
    "plague_survivor": {
        "name": "بازمانده طاعون",
        "description": "از طاعون سیاه جان سالم به در ببر",
        "emoji": "💀",
        "requirement": {"type": "survive_disease", "value": 73},
    },
    "empire_savior": {
        "name": "نجات‌دهنده امپراتوری",
        "description": "در یک همه‌گیری 5 بیمار رو درمان کن",
        "emoji": "🦸",
        "requirement": {"type": "epidemic_treatments", "value": 5},
    },
    "master_healer": {
        "name": "استاد شفا",
        "description": "100 بیمار رو درمان کن",
        "emoji": "🌟",
        "requirement": {"type": "total_treatments", "value": 100},
    },
    "lucky_patient": {
        "name": "بیمار خوش‌شانس",
        "description": "بدون درمان از بیماری سطح 3 سالم شی",
        "emoji": "🍀",
        "requirement": {"type": "survive_disease", "value": 66},
    },
    "wealthy_doctor": {
        "name": "دکتر ثروتمند",
        "description": "10 میلیون طلا از درمان به‌دست بیار",
        "emoji": "💰",
        "requirement": {"type": "total_earned", "value": 10_000_000},
    },
    "five_star_doctor": {
        "name": "دکتر پنج ستاره",
        "description": "20 ریویو 5 ستاره بگیر",
        "emoji": "⭐",
        "requirement": {"type": "five_star_reviews", "value": 20},
    },
    "epidemic_hero": {
        "name": "قهرمان همه‌گیری",
        "description": "در 3 همه‌گیری شرکت کن",
        "emoji": "🏅",
        "requirement": {"type": "epidemics_participated", "value": 3},
    },
}


# ==================== بیمه درمانی ====================
MEDICAL_INSURANCE_COST = 150_000  # V113
MEDICAL_INSURANCE_DURATION_DAYS = 30
MEDICAL_INSURANCE_REDUCTION = 0.50  # 50٪ کاهش احتمال مریضی


# ==================== تنظیمات مریضی هفتگی ====================
WEEKLY_SICKNESS_MAX = 3
WEEKLY_SICKNESS_CHECK_INTERVAL_HOURS = 24  # چک روزانه
SICKNESS_BASE_CHANCE = 0.18  # 18٪ احتمال مریضی در هر چک


# ==================== توابع دیتابیس ====================

async def init_medical_diseases(db):
    """مقداردهی اولیه جدول بیماری‌ها"""
    for d in DISEASES_DATA:
        await db.execute(
            "INSERT OR IGNORE INTO diseases (id, name, level, description, debuff_type, debuff_value, duration_hours, emoji) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            d
        )
    await db.commit()


async def get_medical_certificate(db, user_id):
    """دریافت مدرک پزشکی کاربر"""
    async with db.execute(
        "SELECT * FROM medical_certificates WHERE user_id = ?", (user_id,)
    ) as cur:
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
    return None


async def set_medical_certificate(db, user_id, level):
    """تنظیم سطح مدرک پزشکی کاربر"""
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        "INSERT INTO medical_certificates (user_id, level, purchased_at, clinic_level, total_treatments, "
        "successful_treatments, total_earned, rating_sum, rating_count) "
        "VALUES (?, ?, ?, 1, 0, 0, 0, 0, 0) "
        "ON CONFLICT(user_id) DO UPDATE SET level = ?, purchased_at = ?",
        (user_id, level, now, level, now)
    )
    await db.commit()


async def upgrade_clinic(db, user_id):
    """ارتقای مطب دکتر"""
    cert = await get_medical_certificate(db, user_id)
    if not cert:
        return False, "ابتدا مدرک پزشکی بخرید!"
    current_level = cert.get("clinic_level", 1)
    if current_level >= 5:
        return False, "مطب شما در بالاترین سطح است!"
    # هزینه ارتقا: level * 1,000,000
    cost = current_level * 1_000_000
    await db.execute(
        "UPDATE medical_certificates SET clinic_level = ? WHERE user_id = ?",
        (current_level + 1, user_id)
    )
    await db.commit()
    return True, cost


def get_clinic_success_bonus(clinic_level):
    """افزایش شانس موفقیت بر اساس سطح مطب"""
    return clinic_level * 0.02  # هر سطح 2٪ افزایش


async def get_disease(db, disease_id):
    """دریافت اطلاعات بیماری"""
    async with db.execute("SELECT * FROM diseases WHERE id = ?", (disease_id,)) as cur:
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
    return None


async def get_weighted_random_disease(db):
    """انتخاب بیماری با احتمال وزن‌دار (سطح 1 رایج‌تر)"""
    # 70٪ سطح 1، 20٪ سطح 2، 8٪ سطح 3، 2٪ سطح 4
    roll = random.random()
    if roll < 0.70:
        max_level = 1
    elif roll < 0.90:
        max_level = 2
    elif roll < 0.98:
        max_level = 3
    else:
        max_level = 4
    async with db.execute(
        "SELECT * FROM diseases WHERE level = ? ORDER BY RANDOM() LIMIT 1", (max_level,)
    ) as cur:
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
    return None


async def infect_user(db, user_id, disease_id=None):
    """آلوده کردن کاربر به بیماری"""
    if disease_id:
        disease = await get_disease(db, disease_id)
    else:
        disease = await get_weighted_random_disease(db)
    if not disease:
        return None
    now = datetime.now(timezone.utc)
    expires = now + timedelta(hours=disease["duration_hours"])
    cur = await db.execute(
        "INSERT INTO user_diseases (user_id, disease_id, infected_at, expires_at, status, severity) "
        "VALUES (?, ?, ?, ?, 'active', ?)",
        (user_id, disease["id"], now.isoformat(), expires.isoformat(), disease["level"])
    )
    disease_row_id = cur.lastrowid
    await db.commit()
    return {
        "row_id": disease_row_id,
        "disease": disease,
        "expires_at": expires.isoformat(),
    }


async def get_user_active_diseases(db, user_id):
    """دریافت بیماری‌های فعال کاربر"""
    now = datetime.now(timezone.utc).isoformat()
    async with db.execute(
        "SELECT ud.*, d.name, d.level, d.description, d.debuff_type, d.debuff_value, "
        "d.duration_hours, d.emoji "
        "FROM user_diseases ud "
        "JOIN diseases d ON ud.disease_id = d.id "
        "WHERE ud.user_id = ? AND ud.status = 'active' AND ud.expires_at > ? "
        "ORDER BY ud.infected_at DESC",
        (user_id, now)
    ) as cur:
        rows = await cur.fetchall()
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in rows]


async def get_user_disease_debuffs(db, user_id):
    """دریافت مجموع debuff های فعال کاربر
    برمی‌گرداند: dict با کلیدهای production_penalty و build_penalty
    مقادیر به صورت درصد (0 تا 100) - حداکثر 80٪ برای جلوگیری از فلج کامل
    """
    diseases = await get_user_active_diseases(db, user_id)
    production_penalty = 0
    build_penalty = 0
    for d in diseases:
        if d["debuff_type"] == "production_penalty":
            production_penalty += d["debuff_value"]
        elif d["debuff_type"] == "build_penalty":
            build_penalty += d["debuff_value"]
    # حداکثر 80٪ - کاربر همیشه کمی تولید داره
    production_penalty = min(80, production_penalty)
    build_penalty = min(80, build_penalty)
    return {
        "production_penalty": production_penalty,
        "build_penalty": build_penalty,
        "diseases_count": len(diseases),
    }


def apply_production_debuff(amount, debuff_percent):
    """اعمال کاهش تولید بر اساس debuff - مقدار جدید رو برمی‌گردونه"""
    if debuff_percent <= 0:
        return amount
    factor = (100 - debuff_percent) / 100
    return max(0, int(amount * factor))


def apply_build_cost_penalty(cost, debuff_percent):
    """اعمال افزایش هزینه ساخت بر اساس debuff - هزینه جدید رو برمی‌گردونه"""
    if debuff_percent <= 0:
        return cost
    # هر درصد debuff = 1٪ افزایش هزینه (حداکثر 80٪ افزایش)
    factor = 1 + (debuff_percent / 100)
    return int(cost * factor)


async def heal_disease(db, disease_row_id):
    """شفای بیماری"""
    await db.execute(
        "UPDATE user_diseases SET status = 'healed' WHERE id = ?", (disease_row_id,)
    )
    await db.commit()


async def expire_diseases(db):
    """منقضی کردن بیماری‌های تمام شده، اعطای ایمنی و اعمال جریمه 5000 طلا
    برمی‌گرداند: لیست کاربرانی که بیماریشون منقضی شده (با جزئیات برای اعلان)
    """
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    # پیدا کردن بیماری‌هایی که منقضی شدن (و هنوز فعال نشده‌اند - یعنی درمان نشده‌اند)
    async with db.execute(
        "SELECT ud.id, ud.user_id, ud.disease_id, ud.status, d.name, d.emoji, d.level "
        "FROM user_diseases ud "
        "JOIN diseases d ON ud.disease_id = d.id "
        "WHERE ud.status = 'active' AND ud.expires_at <= ?",
        (now_iso,)
    ) as cur:
        expired = await cur.fetchall()
    # علامت‌گذاری به عنوان expired
    await db.execute(
        "UPDATE user_diseases SET status = 'expired' "
        "WHERE status = 'active' AND expires_at <= ?", (now_iso,)
    )
    # برای جمع‌آوری برای اعلان - group by user_id
    notifications = {}  # {user_id: [list of diseases]}
    for row in expired:
        user_id = row["user_id"]
        # اعطای ایمنی 24 ساعته به هر بیماری منقضی شده
        try:
            await grant_immunity(db, user_id, row["disease_id"])
        except Exception:
            pass
        # جریمه 5000 طلا به کاربر (چون درمان نکرده)
        try:
            u = await get_user(db, user_id)
            if u:
                new_gold = max(0, u.get("gold", 0) - 5000)
                await db.execute(
                    "UPDATE users SET gold = ? WHERE user_id = ?",
                    (new_gold, user_id)
                )
        except Exception:
            pass
        # اضافه کردن به اعلان‌ها
        if user_id not in notifications:
            notifications[user_id] = []
        notifications[user_id].append({
            "disease_id": row["disease_id"],
            "disease_name": row["name"],
            "disease_emoji": row["emoji"],
            "disease_level": row["level"],
        })
    await db.commit()
    return notifications


async def create_treatment(db, patient_id, doctor_id, disease_id, disease_name,
                            treatment_type, reward, chat_id, message_id,
                            patient_name, doctor_name, duration_minutes):
    """ایجاد رکورد درمان"""
    now = datetime.now(timezone.utc)
    ends = now + timedelta(minutes=duration_minutes)
    cur = await db.execute(
        "INSERT INTO medical_treatments (patient_id, doctor_id, disease_id, disease_name, "
        "started_at, ends_at, status, treatment_type, reward, chat_id, message_id, "
        "patient_name, doctor_name) "
        "VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?)",
        (patient_id, doctor_id, disease_id, disease_name,
         now.isoformat(), ends.isoformat(), treatment_type, reward,
         chat_id, message_id, patient_name, doctor_name)
    )
    treatment_id = cur.lastrowid
    await db.commit()
    return treatment_id


async def get_treatment(db, treatment_id):
    """دریافت اطلاعات درمان"""
    async with db.execute(
        "SELECT * FROM medical_treatments WHERE id = ?", (treatment_id,)
    ) as cur:
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
    return None


async def complete_treatment(db, treatment_id, success, prescription=None):
    """تکمیل درمان"""
    status = "success" if success else "failed"
    await db.execute(
        "UPDATE medical_treatments SET status = ?, prescription = ? WHERE id = ?",
        (status, prescription, treatment_id)
    )
    treatment = await get_treatment(db, treatment_id)
    if treatment and success:
        # به‌روزرسانی آمار دکتر
        cert = await get_medical_certificate(db, treatment["doctor_id"])
        if cert:
            await db.execute(
                "UPDATE medical_certificates SET total_treatments = total_treatments + 1, "
                "successful_treatments = successful_treatments + 1, "
                "total_earned = total_earned + ? WHERE user_id = ?",
                (treatment["reward"], treatment["doctor_id"])
            )
        else:
            await db.execute(
                "INSERT INTO medical_certificates (user_id, level, purchased_at, clinic_level, "
                "total_treatments, successful_treatments, total_earned, rating_sum, rating_count) "
                "VALUES (?, 0, ?, 1, 1, 1, ?, 0, 0)",
                (treatment["doctor_id"], datetime.now(timezone.utc).isoformat(), treatment["reward"])
            )
        # شفای بیماری
        if treatment.get("disease_id"):
            await db.execute(
                "UPDATE user_diseases SET status = 'healed' "
                "WHERE user_id = ? AND disease_id = ? AND status = 'active'",
                (treatment["patient_id"], treatment["disease_id"])
            )
            # اعطای ایمنی 24 ساعته به بیمار
            try:
                await grant_immunity(db, treatment["patient_id"], treatment["disease_id"])
            except Exception:
                pass
    elif treatment:
        # حتی اگه ناموفق باشه، تعداد درمان‌ها زیاد بشه
        cert = await get_medical_certificate(db, treatment["doctor_id"])
        if cert:
            await db.execute(
                "UPDATE medical_certificates SET total_treatments = total_treatments + 1 "
                "WHERE user_id = ?",
                (treatment["doctor_id"],)
            )
    await db.commit()


async def add_doctor_review(db, doctor_id, patient_id, rating, comment, treatment_id):
    """افزودن ریویو به دکتر"""
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        "INSERT INTO doctor_reviews (doctor_id, patient_id, rating, comment, created_at, treatment_id) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (doctor_id, patient_id, rating, comment, now, treatment_id)
    )
    # به‌روزرسانی امتیاز دکتر
    await db.execute(
        "UPDATE medical_certificates SET rating_sum = rating_sum + ?, rating_count = rating_count + 1 "
        "WHERE user_id = ?",
        (rating, doctor_id)
    )
    await db.commit()


async def get_doctor_rating(db, doctor_id):
    """دریافت امتیاز دکتر"""
    cert = await get_medical_certificate(db, doctor_id)
    if not cert or cert.get("rating_count", 0) == 0:
        return 0, 0
    return cert["rating_sum"] / cert["rating_count"], cert["rating_count"]


async def get_top_doctors(db, limit=10):
    """دریافت تاپ دکترها"""
    async with db.execute(
        "SELECT mc.*, u.first_name, u.username FROM medical_certificates mc "
        "JOIN users u ON mc.user_id = u.user_id "
        "WHERE mc.level > 0 "
        "ORDER BY mc.successful_treatments DESC, mc.total_earned DESC LIMIT ?",
        (limit,)
    ) as cur:
        rows = await cur.fetchall()
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in rows]


async def get_doctor_recent_patients(db, doctor_id, limit=5):
    """دریافت بیماران اخیر دکتر"""
    async with db.execute(
        "SELECT t.*, u.first_name as patient_fname FROM medical_treatments t "
        "LEFT JOIN users u ON t.patient_id = u.user_id "
        "WHERE t.doctor_id = ? ORDER BY t.started_at DESC LIMIT ?",
        (doctor_id, limit)
    ) as cur:
        rows = await cur.fetchall()
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in rows]


async def get_patient_recent_treatments(db, patient_id, limit=5):
    """دریافت درمان‌های اخیر بیمار"""
    async with db.execute(
        "SELECT t.*, u.first_name as doctor_fname FROM medical_treatments t "
        "LEFT JOIN users u ON t.doctor_id = u.user_id "
        "WHERE t.patient_id = ? ORDER BY t.started_at DESC LIMIT ?",
        (patient_id, limit)
    ) as cur:
        rows = await cur.fetchall()
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in rows]


async def find_random_doctor(db, min_level, exclude_user_id=None):
    """پیدا کردن دکتر تصادفی با حداقل سطح مشخص"""
    query = (
        "SELECT mc.user_id, mc.level, mc.clinic_level, u.first_name, u.username, u.last_active "
        "FROM medical_certificates mc "
        "JOIN users u ON mc.user_id = u.user_id "
        "WHERE mc.level >= ? "
    )
    params = [min_level]
    if exclude_user_id:
        query += " AND mc.user_id != ?"
        params.append(exclude_user_id)
    query += " ORDER BY RANDOM() LIMIT 1"
    async with db.execute(query, params) as cur:
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
    return None


async def get_insurance(db, user_id):
    """دریافت بیمه درمانی فعال"""
    now = datetime.now(timezone.utc).isoformat()
    async with db.execute(
        "SELECT * FROM medical_insurance WHERE user_id = ? AND expires_at > ?",
        (user_id, now)
    ) as cur:
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
    return None


async def buy_insurance(db, user_id):
    """خرید بیمه درمانی"""
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=MEDICAL_INSURANCE_DURATION_DAYS)
    await db.execute(
        "INSERT INTO medical_insurance (user_id, expires_at, purchased_at) "
        "VALUES (?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET expires_at = ?, purchased_at = ?",
        (user_id, expires.isoformat(), now.isoformat(), expires.isoformat(), now.isoformat())
    )
    await db.commit()


async def add_medical_achievement(db, user_id, achievement_id):
    """افزودن دستاورد پزشکی"""
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        "INSERT OR IGNORE INTO medical_achievements (user_id, achievement_id, earned_at) "
        "VALUES (?, ?, ?)",
        (user_id, achievement_id, now)
    )
    await db.commit()


async def get_user_medical_achievements(db, user_id):
    """دریافت دستاوردهای پزشکی کاربر"""
    async with db.execute(
        "SELECT achievement_id, earned_at FROM medical_achievements WHERE user_id = ?",
        (user_id,)
    ) as cur:
        rows = await cur.fetchall()
    return [{"achievement_id": r[0], "earned_at": r[1]} for r in rows]


async def check_medical_achievements(db, user_id):
    """بررسی و اعطای دستاوردهای پزشکی"""
    cert = await get_medical_certificate(db, user_id)
    if not cert:
        return []
    earned = []
    for ach_id, ach in MEDICAL_ACHIEVEMENTS.items():
        # بررسی اینکه آیا قبلاً گرفته
        async with db.execute(
            "SELECT 1 FROM medical_achievements WHERE user_id = ? AND achievement_id = ?",
            (user_id, ach_id)
        ) as cur:
            if await cur.fetchone():
                continue
        req = ach["requirement"]
        qualified = False
        if req["type"] == "free_treatments":
            # تعداد درمان رایگان
            async with db.execute(
                "SELECT COUNT(*) FROM medical_treatments WHERE doctor_id = ? AND treatment_type = 'free' AND status = 'success'",
                (user_id,)
            ) as cur:
                count = (await cur.fetchone())[0]
            qualified = count >= req["value"]
        elif req["type"] == "total_treatments":
            qualified = cert.get("successful_treatments", 0) >= req["value"]
        elif req["type"] == "total_earned":
            qualified = cert.get("total_earned", 0) >= req["value"]
        elif req["type"] == "five_star_reviews":
            async with db.execute(
                "SELECT COUNT(*) FROM doctor_reviews WHERE doctor_id = ? AND rating = 5",
                (user_id,)
            ) as cur:
                count = (await cur.fetchone())[0]
            qualified = count >= req["value"]
        elif req["type"] == "survive_disease":
            async with db.execute(
                "SELECT 1 FROM user_diseases WHERE user_id = ? AND disease_id = ? AND status = 'expired'",
                (user_id, req["value"])
            ) as cur:
                qualified = bool(await cur.fetchone())
        elif req["type"] == "epidemic_treatments":
            # V124-FIX: subquery قبلی started_at IN (SELECT started_at FROM epidemics)
            # بود یعنی فقط درمانی که دقیقاً در لحظه‌ی شروع همه‌گیری Register شده باشه
            # میشمرد = عملاً هیچوقت! الان درمانهای داخل بازه زمانی هر/allگیری‌ها شمرده میشن.
            async with db.execute(
                "SELECT COUNT(*) FROM medical_treatments t WHERE t.doctor_id = ? AND t.status = 'success' "
                "AND EXISTS (SELECT 1 FROM medical_epidemics e WHERE e.status IN ('active', 'ended') "
                "AND t.started_at BETWEEN e.started_at AND COALESCE(e.ends_at, '9999-12-31T23:59:59'))",
                (user_id,)
            ) as cur:
                count = (await cur.fetchone())[0]
            qualified = count >= req["value"]
        elif req["type"] == "epidemics_participated":
            # V124-FIX: دستاورد «قهرمان همه‌گیری» قبلاً هیچ منطقی نداشت و غیرقابل کسب بود!
            # الان: تعداد همه‌گیری‌هایی که دکتر در آنها حداقل یک درمان موفق داشته.
            async with db.execute(
                "SELECT COUNT(DISTINCT e.id) FROM medical_epidemics e WHERE e.status IN ('active', 'ended') "
                "AND EXISTS (SELECT 1 FROM medical_treatments t WHERE t.doctor_id = ? AND t.status = 'success' "
                "AND t.started_at BETWEEN e.started_at AND COALESCE(e.ends_at, '9999-12-31T23:59:59'))",
                (user_id,)
            ) as cur:
                count = (await cur.fetchone())[0]
            qualified = count >= req["value"]
        if qualified:
            await add_medical_achievement(db, user_id, ach_id)
            earned.append({"id": ach_id, **ach})
    return earned


async def get_active_epidemic(db):
    """دریافت همه‌گیری فعال"""
    now = datetime.now(timezone.utc).isoformat()
    async with db.execute(
        "SELECT * FROM medical_epidemics WHERE status = 'active' AND ends_at > ? ORDER BY started_at DESC LIMIT 1",
        (now,)
    ) as cur:
        row = await cur.fetchone()
        if row:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
    return None


async def start_epidemic(db, name, duration_hours=24):
    """شروع همه‌گیری"""
    now = datetime.now(timezone.utc)
    ends = now + timedelta(hours=duration_hours)
    cur = await db.execute(
        "INSERT INTO medical_epidemics (name, started_at, ends_at, status, affected_count) "
        "VALUES (?, ?, ?, 'active', 0)",
        (name, now.isoformat(), ends.isoformat())
    )
    epidemic_id = cur.lastrowid
    await db.commit()
    return epidemic_id


async def increment_epidemic_count(db, epidemic_id):
    """افزایش شمارش مبتلایان همه‌گیری"""
    await db.execute(
        "UPDATE medical_epidemics SET affected_count = affected_count + 1 WHERE id = ?",
        (epidemic_id,)
    )
    await db.commit()


async def end_expired_epidemics(db):
    """پایان همه‌گیری‌های منقضی"""
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        "UPDATE medical_epidemics SET status = 'ended' WHERE status = 'active' AND ends_at <= ?",
        (now,)
    )
    await db.commit()


async def check_weekly_sickness(db, user_id):
    """بررسی مریضی هفتگی کاربر - 0 تا 3 بار در هفته"""
    # گرفتن بیماری‌های هفتگی اخیر
    now = datetime.now(timezone.utc)
    week_ago = (now - timedelta(days=7)).isoformat()
    async with db.execute(
        "SELECT COUNT(*) FROM user_diseases WHERE user_id = ? AND infected_at > ?",
        (user_id, week_ago)
    ) as cur:
        weekly_count = (await cur.fetchone())[0]
    if weekly_count >= WEEKLY_SICKNESS_MAX:
        return None  # به حداکثر رسیده
    # بررسی بیمه
    insurance = await get_insurance(db, user_id)
    chance = SICKNESS_BASE_CHANCE
    if insurance:
        chance *= (1 - MEDICAL_INSURANCE_REDUCTION)
    # بررسی همه‌گیری
    epidemic = await get_active_epidemic(db)
    if epidemic:
        chance *= 2.5  # در زمان همه‌گیری احتمال 2.5 برابر
    # V203 (فرمان مالک): ژنِ برتر — احتمالِ بیماریِ هر فرد با ژنش کم/زیاد می‌شود
    try:
        from handlers.genetics import gene_disease_factor
        chance *= await gene_disease_factor(db, user_id)
    except Exception:
        pass
    # V205: رویدادِ ماه — احتمالِ بیماریِ کمتر/بیشتر
    try:
        from handlers.events import event_disease_mult
        chance *= event_disease_mult()
    except Exception:
        pass
    if random.random() < chance:
        # مریض شد - اما اگه ایمونیت فعال داره، مریض نمیشه
        # چند بار تلاش کن تا یه بیماری پیدا کنه که بهش ایمون نیست
        for _ in range(5):
            disease = await get_weighted_random_disease(db)
            if not disease:
                return None
            if await has_immunity(db, user_id, disease["id"]):
                continue  # ایمنه، دنبال بیماری دیگه بگرد
            # آلوده کن
            result = await infect_user(db, user_id, disease["id"])
            if result and epidemic:
                await increment_epidemic_count(db, epidemic["id"])
            return result
        return None  # به همه بیماری‌ها ایمون بود
    return None


# ==================== سیستم ایمنی (Immunity) ====================
IMMUNITY_DURATION_HOURS = 24  # 24 ساعت ایمنی بعد از درمان یا بهبود خودکار


async def grant_immunity(db, user_id, disease_id, hours=IMMUNITY_DURATION_HOURS):
    """اعطای ایمنی موقت به بیماری مشخص"""
    now = datetime.now(timezone.utc)
    expires = now + timedelta(hours=hours)
    await db.execute(
        "INSERT INTO medical_immunity (user_id, disease_id, expires_at) "
        "VALUES (?, ?, ?) "
        "ON CONFLICT(user_id, disease_id) DO UPDATE SET expires_at = ?",
        (user_id, disease_id, expires.isoformat(), expires.isoformat())
    )
    await db.commit()


async def has_immunity(db, user_id, disease_id):
    """بررسی ایمنی فعال به بیماری مشخص"""
    now = datetime.now(timezone.utc).isoformat()
    async with db.execute(
        "SELECT 1 FROM medical_immunity WHERE user_id = ? AND disease_id = ? AND expires_at > ?",
        (user_id, disease_id, now)
    ) as cur:
        return bool(await cur.fetchone())


async def cleanup_expired_immunity(db):
    """پاکسازی ایمنی‌های منقضی"""
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        "DELETE FROM medical_immunity WHERE expires_at <= ?", (now,)
    )
    await db.commit()


async def get_user_immunities(db, user_id):
    """دریافت لیست ایمنی‌های فعال کاربر"""
    now = datetime.now(timezone.utc).isoformat()
    async with db.execute(
        "SELECT mi.*, d.name, d.emoji FROM medical_immunity mi "
        "JOIN diseases d ON mi.disease_id = d.id "
        "WHERE mi.user_id = ? AND mi.expires_at > ?",
        (user_id, now)
    ) as cur:
        rows = await cur.fetchall()
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in rows]


# ==================== سیستم خوددرمانی (Self-Treatment) ====================
# داروهای خوددرمانی - قابل خرید از فروشگاه
SELF_TREATMENT_MEDICINES = {
    "herb_basic": {
        "name": "🌿 گیاه دارویی ساده",
        "price": 8_000,  # V113
        "treats_levels": [1],
        "success_rate": 0.50,
        "description": "گیاه دارویی سنتی - درمان بیماری‌های سطح 1 با 50٪ موفقیت",
        "emoji": "🌿",
    },
    "herb_advanced": {
        "name": "🌱 گیاه دارویی پیشرفته",
        "price": 31_000,  # V113
        "treats_levels": [1, 2],
        "success_rate": 0.65,
        "description": "گیاه دارویی قوی - درمان بیماری‌های سطح 1 و 2 با 65٪ موفقیت",
        "emoji": "🌱",
    },
    "potion_healing": {
        "name": "🧪 اکسیر شفابخش",
        "price": 110_000,  # V113
        "treats_levels": [1, 2, 3],
        "success_rate": 0.80,
        "description": "اکسیر درمانی - درمان بیماری‌های سطح 1 تا 3 با 80٪ موفقیت",
        "emoji": "🧪",
    },
    "elixir_divine": {
        "name": "✨ اکسیر الهی",
        "price": 500_000,  # V113
        "treats_levels": [1, 2, 3, 4],
        "success_rate": 0.95,
        "description": "اکسیر افسانه‌ای از معبد ایزیس - درمان همه بیماری‌ها با 95٪ موفقیت",
        "emoji": "✨",
    },
}


async def self_treat(db, user_id, medicine_key):
    """خوددرمانی با داروی مشخص
    برمی‌گرداند: (success, message, disease_name_or_None)
    """
    medicine = SELF_TREATMENT_MEDICINES.get(medicine_key)
    if not medicine:
        return False, "دارو یافت نشد!", None
    # دریافت بیماری‌های فعال
    diseases = await get_user_active_diseases(db, user_id)
    if not diseases:
        return False, "شما هیچ بیماری فعالی ندارید! 💪", None
    # پیدا کردن اولین بیماری که این دارو می‌تونه درمان کنه
    target_disease = None
    for d in diseases:
        if d["level"] in medicine["treats_levels"]:
            target_disease = d
            break
    if not target_disease:
        return False, f"این دارو برای بیماری‌های شما مناسب نیست! بیماری‌های شما سطح بالاتری دارن.", None
    # بررسی موفقیت
    success = random.random() < medicine["success_rate"]
    if success:
        # شفای بیماری
        await db.execute(
            "UPDATE user_diseases SET status = 'self_healed' "
            "WHERE id = ?", (target_disease["id"],)
        )
        # اعطای ایمنی 24 ساعته
        await grant_immunity(db, user_id, target_disease["disease_id"])
        await db.commit()
        return True, f"🎉 درمان موفق! شما از «{target_disease['name']}» شفا یافتید!", target_disease["name"]
    else:
        await db.commit()
        return False, f"💔 دارو اثر نکرد! بیماری «{target_disease['name']}» قوی‌تر از حد انتظار بود. دوباره امتحان کن!", target_disease["name"]


# ==================== آمار سریع پزشکی ====================

async def get_medical_quick_stats(db, user_id):
    """دریافت آمار سریع پزشکی کاربر برای نمایش در منو"""
    cert = await get_medical_certificate(db, user_id)
    diseases = await get_user_active_diseases(db, user_id)
    insurance = await get_insurance(db, user_id)
    epidemic = await get_active_epidemic(db)
    immunities = await get_user_immunities(db, user_id)
    return {
        "cert_level": cert.get("level", 0) if cert else 0,
        "total_treatments": cert.get("successful_treatments", 0) if cert else 0,
        "total_earned": cert.get("total_earned", 0) if cert else 0,
        "active_diseases": len(diseases),
        "has_insurance": insurance is not None,
        "epidemic_active": epidemic is not None,
        "epidemic_name": epidemic.get("name") if epidemic else None,
        "immunity_count": len(immunities),
    }


async def check_medical_conditions(db, user_id):
    """بررسی شرایط خرید مدرک پزشکی"""
    from config import ADMIN_ID
    u = await get_user(db, user_id)
    if not u:
        return False, "کاربر یافت نشد!"
    # ادمین کل نیازی به شرایط نداره
    if u.get("is_admin") or user_id == ADMIN_ID:
        return True, "ادمین کل"
    # بررسی اعتبار
    if u.get("credit", 0) < MEDICAL_CERTIFICATE_REQUIREMENTS["min_credit"]:
        return False, f"اعتبار کافی نیست! نیاز: {MEDICAL_CERTIFICATE_REQUIREMENTS['min_credit']}"
    # بررسی پیروزی
    if u.get("wins", 0) < MEDICAL_CERTIFICATE_REQUIREMENTS["min_wins"]:
        return False, f"پیروزی کافی نیست! نیاز: {MEDICAL_CERTIFICATE_REQUIREMENTS['min_wins']} پیروزی"
    # بررسی ساختمان‌ها
    buildings = await get_all_buildings(db, user_id)
    for btype in ("farm", "mine", "woodshop", "goldfactory"):
        b = buildings.get(btype)
        if not b or b.get("level", 1) < MEDICAL_CERTIFICATE_REQUIREMENTS["min_building_level"]:
            return False, f"ساختمان {btype} باید سطح {MEDICAL_CERTIFICATE_REQUIREMENTS['min_building_level']} یا بالاتر باشد!"
    return True, "شرایط برقرار است"


# ==================== توابع کمکی for messages ====================
def get_disease_debuff_description(debuff_type, debuff_value):
    """توضیح قابل فهم برای debuff"""
    descriptions = {
        "production_penalty": f"سرعت تولید منابع {debuff_value}٪ کاهش یافته",
        "build_penalty": f"سرعت ساختمان‌سازی {debuff_value}٪ کاهش یافته",
        "battle_penalty": f"قدرت نبرد {debuff_value}٪ کاهش یافته",
        "slow_recovery": f"بهبودی {debuff_value}٪ کندتر",
        "no_action": "نمی‌توانید کاری انجام دهید!",
    }
    return descriptions.get(debuff_type, "اثر نامشخص")


def get_random_prescription(disease_name, disease_level):
    """تولید نسخه پزشکی تصادفی دلنشین"""
    prescriptions_level_1 = [
        "عزیزم 3 روز آروم باش، آب انار زیاد بخور، هر شب قبل خواب یه دعا به ایزیس بکن و 150 تا طلا به معبد بده 😌",
        "رفیق من، عسل و شیر رو مخلوط کن، هر صبح یه قاشق بخور، و فراموش نکن که لبخند بزنی! 😊",
        "آب نیل رو سه بار در روز بنوش، یه دانه خرما هم باهاش بخور، و روزی دو بار به خورشید نگاه کن (با عینک طبی!) 😎",
        "گلاب بزن روی پیشانیت، نان جو بخور، و از داد زدن روی بچه‌ها خودداری کن! 🌹",
        "روغن کرمان روی سینه‌ات بمال، سوپ مرغ بخور، و ببین چقدر زودتر خوب میشی! 🍲",
        "صبح ناشتا یه لیوان آب نیل + عسل، ظهر خوراک عدسی، شب زود بخواب. نسخه‌ی کاهن روضه! 😌",
        "روزی ۳ بار به هرم خفرن نگاه کن، ۵ تا لقمه خرما بخور و دعوای با همسایه‌ها رو بذار کنار! 🏺",
        "یه لیف، یه صابون مقدس معبد، یه دعای صبحگاهی — تا ۳ روز خداحافظ بیماری! 🧼",
        "هر روز ۲۰ دقیقه ردیف راه برو کنار نیل، نفس عمیق بکش و به کروکودیل‌ها چیزی نگو! 🐊",
        "شربت تخم شربتی + یه قاشق عسل رع + خواب نیم‌روز؛ فردا یه فرعون تازه‌ای! 🥤",
        "پاهاتو تو آب نمک ولرم بذار، ۱۰ دقیقه سوت بزن، بعد شام بخور. جدی میگم، سوت کجای کاره! 🎶",
        "روغن بنفش رو چونه‌ات بمال، ۳ بار «رع جان شفام بده» بخون و امشب بدون گوشی بخواب! 📵",
        "امروز فقط میوه بخور! فردا فقط سوپ! پس‌فردا هم می‌تونی به من زنگ بزنی و فحش بدی 😅",
        "یه دستمال خیس روی پیشونی، یه لحاف نازک روی پا، و ۸ ساعت خواب عمیق. نسخه‌ی طلایی! 🛌",
        "چای بابونه با عسل بنوش و به هیچکس چیزی نگو تا شب؛ حتی به پرستار خوبم! 🤫",
        "روزی ۲ لیوان شیر شتر + ۱ عدد انجیر + یه پیاده‌روی آروم غروب. ساده ولی جواب می‌ده! 🐪",
        "ده دقیقه بمیره هوای صبح بخور... شوخی کردم! فقط ده دقیقه هوای صبح بخور! 🌅",
        "سه قطره عصاره نیل، دو قطره روغن کرمان، یه قاشق صبر — و هیچ فکری به نبرد فردا نکن! ⚔️",
        "عسل رو با شیر پرحجمشون قاطی کن، هر شب بخور تا بدنت مثل هرم محکم شه! 🏗️",
        "کف پاتو روغن بزن، جوراب گرم بپوش و از این به بعد جوراب ناجور نپوش! سخت‌ترین بخش نسخه همینه! 🧦",
        "روزی پنج بار آب بخور، دو بار آب بخور، یه بار هم آب بخور! جمعاً هشت بار آب! 💧",
        "یه لقمه خرما با پوست بادم — بهش اعتماد کن، کاهن اعظم خودش تو این نسخه رو مهر زده! 🌰",
        "گلوداریت؟ عسل + آب‌لیمو + سکوت مطلق به مدت ۲ ساعت! آره سکوت هم جزو نسخه‌ست! 😐",
        "سرماخوردگی سبکه: سوپ، نان، پنیر، خواب. سرماخوردگی سنگین: همون ولی دوتا پتوی نازک! 🧣",
        "بعد از هر غذا ۵ قدم راه برو، بعد هر راه‌رفتن ۵ لقمه بخور! زندگی همینه! 🚶",
        "میگن خنده رو غم می‌بره؛ پس برو کمدی‌های معبد رو ببین و صداتو درنیار! 😂",
    ]
    prescriptions_level_2 = [
        "قهرمان من، 5 روز استراحت کامل، عصاره گیاه صحرا، و روزی 300 طلا به معبد خورشید بده! 🌅",
        "عزیزم دلتنگ، شیر شتر با عسل بخور، مرهم نیل روی پوستت بمال، و هر شب دعای شفا بخون! 🐪",
        "ای نجیب‌زاده! روغن افسنون بخور، آب نیل با نمک دریا، و 500 طلا به کاهن اعظم بده! 💎",
        "رفیق، خوراک سلطنتی بخور، روی تشک نیل بخواب، و از مشکلات فرار نکن! 🛏️",
        "گرمابه طلا بساز، روزی یه ساعت توش بمون، عسل و شیر زیاد بخور! 🛁",
        "۵ روز فقط سوپ و بخار! نه بخار سوپ، نه سوپ بخار — همون بخار عادی معبد! 🌫️",
        "روزی ۳ بار روغن مورچه صحرایی رو موهایت بمال؛ موهات هم قوی می‌شه هم بیماری از سرت می‌پره! 🐜",
        "دو روز در گرمابه نیل، سه روز استراحت، یک روز برگشت باشکوه به زندگی! برنامه‌ریزی سلطنتی! 👑",
        "شیر شتر تازه دوشیده + پودر گیاه صحرا + دعای صبح و شب. نسخه‌ی محبوب سرداران! 🥛",
        "به مدت ۵ روز فقط از قاشق طلا غذا بخور! گرونه؟ آره ولی شفا هم گرون تموم می‌شه! 🥄",
        "هر شب قبل خواب ۱۰ بار نفس عمیق و ۱ بار «خدایا شفام بده»! بقیه‌ش با ایزیس! 🙏",
        "مرهم عسل کوهی رو روزی دو بار بمال؛ اگه خوردیش هم اتفاقی بدی نیفتاده! 🍯",
        "روزی ۵ کیلومتر کنار نیل پیاده‌روی کن؛ اگه دیدی کروکودیل آمد، ۵ کیلومتر بدو! 🏃",
        "سه روز با غذای کاهنان زندگی کن: نان جو، خرما، آب. بعدش به من بگو هنوز زنده‌ای یا نه! 🍞",
        "امروز دوتا قاشق عصاره گل نیلوفر، فردا یکی، پس‌فردا هیچی! چون تموم شه! 🌸",
        "زیر نور آفتاب ۱۵ دقیقه بنشین (نه بیشتر، نسوختی!)، بعدش یه لیوان شربت سکنجبین! ☀️",
        "روزی ۴ ساعت بخواب شب + ۱ ساعت چرت بعدازظهر + یه چرت وسط غذا! استراحت سلطنتی! 😴",
        "دمنوش زنجبیل + عسل + یه تکه کیک که خودم فرستادم! آره کیک جزو نسخه‌ست! 🍰",
        "کف پا، آرنج، زانو — هر سه رو روغن افسنون بمال؛ فقط جایی نمال که بهش می‌گن جای ممنوعه! 😅",
    ]
    prescriptions_level_3 = [
        "ای فرعون عزیز! 7 روز در معبد باش، عصاره افسانه‌ای و پودر طلا، و 2000 طلا به معبد اوزیریس بده! ⚱️",
        "قهرمان! مرهم مقدس ابوالهول، عصاره نیل با خون ماهی، و روزی 100 بار دعای رع! 🦁",
        "نجیب‌زاده جان! 3 روز در گرمابه طلا، عسل کوهی، شیر شتر، و 5000 طلا به خزانه سلطنتی! 💰",
        "۷ روز پودر طلا + ۳ روز عصاره ققنوس + یه پارتی کوچیک آخر درمان برای روحیه! 🎉",
        "دستور ویژه: روزی ۵۰۰ طلا به معبد، ۵ لیوان آب نیل، ۵ ساعت خواب و صفر فکر اضافه! 🖐️",
        "مرهم شاهانه رو صبح و شب بمال؛ وسط‌هاش هم اگه خواستی بمال ولی بگو به کسی نگو بهت گفتم! 🫙",
        "۵ روز میوه‌خواری مطلق + دعای ایزیس + یه حلقه عسل کامل دور تختت بکش! حلقه واجبه! ⭕",
        "شربت زعفران شاهانه روزی دو بار؛ بین دو بار هم اجازه داری به سلامتی خودت آب بخوری! 🥂",
        "سه شب متوالی در معبد بخواب؛ اگه خواب فرعون دیدی خوبه، اگه خواب کروکودیل دیدی برگرد! 😴",
        "پودر سنگ مقدس در آب نیل حل کن و بنوش؛ سنگ رو هم نگه دار، شاید خودش خواست بهتر شه! 🪨",
        "روزی ۳۰ دقیقه ماساژ با روغن طلا؛ ماساژور باید حتماً چشم آبی داشته باشه! شوخی کردم، مهم نیست! 💆",
        "هفت روز نسخه اوزیریس: عصاره افسانه‌ای صبح، دعای رع ظهر، عسل کوهی شب، دوز خواب وسط روز! 🌗",
        "غذای سلطنتی + مرهم اوبسک + ۳ بار سجده به خدایان + یه لبخند به آینه آخر شب! آخرینش واجبه! 😊",
    ]
    prescriptions_level_4 = [
        "ای فرعون بزرگ! این بیماری مهلکه! 10 روز در معبد بزرگ، عصاره افسانه‌ای، پودر الماس، و 20000 طلا به معبد اوزیریس! 💎",
        "قهرمان! فقط شفا از خدایان میاد! مرهم اوزیریس، خون ققنوس، عسل الهی، و 50000 طلا به معبد خورشید! 🔥",
        "نجیب‌زاده! نیاز به معجزه داری! 14 روز ریاضت، عصاره زندگی، و 100000 طلا به معبد ایزیس! ✨",
        "این آخرین نسخه‌ی کاهن اعظمه: خون ققنوس + پودر الماس + عسل الهی + دعای تمام‌شب! فردا که بیدار شدی خودتم باورت نمی‌شه! 🦄",
        "۱۰ روز در تابوت طلایی استراحت کن! نه، شوخی کردم — تابوت مخصوص آقایان استراحت دائمی‌ست، تو فقط تخت طلا! 🛏️",
        "نسخه‌ی نهایی: سه قطره اشک ابوالهول (اصلش، تقلبی کار نمی‌کنه!) + عسل الهی + ۱۰۰ دعای رع. شفای کامل تضمینی! 🦁",
        "۵۰,۰۰۰ طلا به معبد + خون ققنوس + عصاره زندگی + این پیام رو به ۳ نفر بگو! آخری شوخی بود، بقیه جدی! 📢",
        "۱۴ روز ریاضت سخت: صبح عصاره، ظهر دعا، شب مرهم، نیمه‌شب خواب. این نسخه رو فقط ۳ نفر تا حالا تحمل کردن و هر سه الان امپراتورن! 👑",
        "چون بیماری سطح چهار داری: خون ققنوس صبح، پودر الماس ظهر، عسل الهی شب، و تو روزی ۳ بار به من پیام بده حالت رو بپرسم! پیگیری پزشکی واجب منه! 📞",
    ]
    if disease_level == 1:
        return random.choice(prescriptions_level_1)
    elif disease_level == 2:
        return random.choice(prescriptions_level_2)
    elif disease_level == 3:
        return random.choice(prescriptions_level_3)
    else:
        return random.choice(prescriptions_level_4)


# ==================== توابع پیام‌های پیشرفت درمان ====================
TREATMENT_PROGRESS_MESSAGES = [
    "💉 داره بهتر می‌شه... بیمار داره لبخند می‌زنه! 😊",
    "🧪 اوف یه لحظه حالش بد شد ولی من کنترل کردم!",
    "🌟 درمان داره به آخر خط می‌رسه...",
    "💊 دارو اثر کرد، تب داره میاد پایین!",
    "🩺 نبض بیمار بهتر شد، خدایان کمک می‌کنن!",
    "✨ یه نور مقدس از معبد میاد، شفا نزدیکه!",
    "🌿 گیاهان دارویی اثر کردن، حالا فقط صبر!",
    "😇 بیمار یه لبخند زد، یعنی داره خوب میشه!",
    "🔥 تب شکست، خورشید پیروز شد!",
    "💧 آب نیل اثر کرد، سموم دارن خارج میشن!",
]


def get_treatment_progress_message():
    """پیام پیشرفت تصادفی"""
    return random.choice(TREATMENT_PROGRESS_MESSAGES)
