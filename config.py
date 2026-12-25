"""پیکربندی ربات امپراطوری مصر فرعونیان"""
import os

# V125: طبق خواسته‌ی مالک، توکن مستقیم داخل همین فایل نگه داشته میشه.
BOT_TOKEN = "8613240571:AAEG7pLUPYttdTbIOiaTXMtYn2TJTZlEDx0"
ADMIN_ID = 8221980557

# V106: کانال بات
CHANNEL_URL = "https://t.me/Pharaohspro"
CHANNEL_USERNAME = "@Pharaohspro"
CHANNEL_ID = -1004461341041  # V107: آیدی عددی کانال
CHANNEL_JOIN_REWARD_GOLD = 5000
CHANNEL_JOIN_REWARD_WHEAT = 10000

DB_PATH = os.path.join(os.path.dirname(__file__), "pharaoh_empire.db")

AUTO_DELETE_SECONDS = 120
QUIZ_DELETE_SECONDS = 30
# V197: سیستمِ معرفی (Referral)
BOT_USERNAME = "Pharaohsofegbot"
BOT_VERSION = "V237.1"  # فرمان مالک: حذفِ کاملِ باتِ فرعی — پشتیبانیِ مینی‌اپ فقط باتِ اصلی Pharaohsofegbot  # V237 = سندِ ۱۰۰ پیشنهاد: ۲۴ قلمِ انتخابیِ مالک (۱۹ UX مینی‌اپ + ۴ فیچر + ۴ بات) با ممیزیِ زندهٔ دوهویتی  # V236 = سطحِ خودکارِ آزمایشگاه طبق پرامپتِ مالک + رفعِ موجودیتِ مینی‌اپ (فرانت data-jump + بکِ genome) + ممیزیِ زندهٔ ۱۱۰ مسیر  # V235 = رفعِ کرشِ آزمایشگاهِ ژنتیک + پیام‌هایِ خفن + قانونِ توقفِ ۲ ساعتهٔ فرشته‌ها  # V232 = ممیزیِ کامل: ریشه‌کنیِ دکمه‌هایِ مرده (clan_rq_view/noop_eg/loan_repay_menu) + تکمیلِ COMMANDS_TEXT + /health دقیق — پایه: V231
# V199 (فرمان مالک): جوایزِ سنگینِ معرفی — ارزشِ دعوت واقعاً بالا رفت!
REF_REWARD_GOLD_REFERRER = 50000      # 🪙 طلا برای دعوت‌کننده
REF_REWARD_WHEAT_REFERRER = 60000     # 🌾 گندم برای دعوت‌کننده
REF_REWARD_STONE_REFERRER = 5000      # 🪨 سنگ برای دعوت‌کننده
REF_REWARD_WOOD_REFERRER = 4000       # 🪵 چوب برای دعوت‌کننده
REF_REWARD_CREDIT_REFERRER = 25       # 👑 اعتبار برای دعوت‌کننده
REF_REWARD_XP_REFERRER = 250          # ⭐ XP برای دعوت‌کننده
REF_REWARD_GOLD_INVITED = 10000       # 🪙 هدیهٔ ورودِ دعوت‌شونده
REF_REWARD_WHEAT_INVITED = 5000       # 🌾 هدیهٔ ورودِ دعوت‌شونده

# V124-FIX: قبلاً ۶۰۰ بود ولی کامنت میگفت هر ۲۰ دقیقه؛ بیرون از این فایل هیچ‌کس
# استفاده‌اش نمی‌کرد (زمان واقعی در bot.py هاردکد ۷۲۰۰ بود). الان با واقعیت هماهنگ شد.
QUIZ_INTERVAL_SECONDS = 7200
QUIZ_ANSWER_SECONDS = 300
PRODUCTION_TICK_SECONDS = 60

MARRIAGE_COST_GOLD = 1000  # V113
MARRIAGE_COST_CREDIT = 10  # V113

STEAL_COOLDOWN_HOURS = 24
STEAL_SUCCESS_CHANCE = 0.5
STEAL_MIN_PERCENT = 0.10
STEAL_MAX_PERCENT = 0.30
STEAL_FAIL_GOLD_PENALTY = 100
STEAL_FAIL_CREDIT_PENALTY = 10

REPRODUCTION_MIN_CREDIT = 1000
REPRODUCTION_COOLDOWN_DAYS = 20
REPRODUCTION_DURATION_DAYS = 10

DAILY_REWARD_GOLD = 200
DAILY_REWARD_CREDIT = 5
DAILY_REWARD_WHEAT = 500
DAILY_REWARD_STONE = 300
DAILY_REWARD_WOOD = 250
DAILY_REWARD_SWORDS = 2
DAILY_REWARD_WOLVES = 3
DAILY_REWARD_SOLDIERS = 1

# استیکرهای دستورات (فقط هنگام اجرای دستور، نه دکمه)
COMMAND_STICKERS = {
    "start":     "CAACAgQAAxUAAWpRBsnfI0vo0D5fK-UWzd-KYTHdAALHHwAC2jCIUnaPXoxIxaDrPAQ",
    "profile":   "CAACAgQAAxUAAWpRBskzYvaYvFHkHcZx0j3ny1jCAAISHQACLJSJUqPxwiFrI2bdPAQ",
    "resources": "CAACAgQAAxUAAWpRBsmOxW3_KwAB_nIuXh5o3c_zOQACFyIAAonWgVJdpcwHinLjRTwE",
    "rank":      "CAACAgQAAxUAAWpRBsl1PoZbgW5QTGaR_szyu1FQAAL2IgACaK2JUgzronld_FrzPAQ",
    "battle":    "CAACAgQAAxUAAWpRBskNmd9ztBPE0frXEQepoHlHAAK-IgACLV2IUgMXbXrGXnPrPAQ",
    "attack":    "CAACAgQAAxUAAWpRBskKpWQLvwcXCZgv2ZFmEBVKAAKSHgACSVyJUmuIeKtA6-4aPAQ",
    "build":     "CAACAgQAAxUAAWpRBskEfAugMQ8nkaMfkCe54J7wAAK4IQAC4lyIUqr8aYgomH89PAQ",
    "shop":      "CAACAgQAAxUAAWpRBslv08OGrfUqOphddfJ_wbrhAAJBHAACw-6BUqsPJkP3mCKiPAQ",
    "marry":     "CAACAgQAAxUAAWpRBsmNV89lp8yqnz8Kcs8CwOb5AAJFHgAC8b6JUm3O_ckH7_R5PAQ",
    "steal":     "CAACAgQAAxUAAWpRBsnNus58cR-bAAEXpo2vQ2LidwACxRwAApLeiFIbbciYrXAVqjwE",
    "pets":      "CAACAgQAAxUAAWpRBsnCsU1J6ozRCdqPFAF3-4avAALNHQACLFKAUtp9FPSduhvbPAQ",
    "games":     "CAACAgQAAxUAAWpRBsn8t5cvGivyN3Y6lCPOrVbSAALSIAACbUCJUmfgF-L98CzPPAQ",
    "daily":     "CAACAgQAAxUAAWpRBsnZn4gcJZWiz5K_qjBFHyAJAAIaHgAC3_CIUuY2yDiJpcWKPAQ",
    "league":    "CAACAgQAAxUAAWpRBsnCoWgrtnMLgwexR6bHQd35AAJwHAACDxiIUg3IzKAcEJq6PAQ",
    "help":      "CAACAgQAAxUAAWpRBsnVSHmFtg8-G8e2wI8KJ0jgAALRGQAC8XiIUmwl3iY_hiYFPAQ",
    "admin":     "CAACAgQAAxUAAWpRBsliSg2iLsPiHRmVqp471Bx9AAL8HQACXSGIUtkYYBh5sznYPAQ",
    "ahrom":     "CAACAgQAAxUAAWpRBsmaSEHM0CkEft74Cm75yMBZAALNHAAC5uGIUmGIFiYkE8cPPAQ",
    "ahrom_sh":  "CAACAgQAAxUAAWpRBsknytYnNuSVphlSDJ8mz2tcAAKUIAACBKyIUrVh-dGc_5Y7PAQ",
}
# استیکرهای نتیجه نبرد (ریپلای روی پیام نتیجه)
RESULT_STICKERS = {
    "battle_win":   "CAACAgQAAxUAAWpRBslstnBL5Jac4wFO979qAAE56wACyRwAAoOtiVJPTL8e5tbV3DwE",
    "battle_lose":  "CAACAgQAAxUAAWpRBsmtZ2HV4MbuQPSAYIa4J5a-AAJGHAACqL6JUpIBXLPwWCASPAQ",
    "attack_win":   "CAACAgQAAxUAAWpRBslh8Udio-Z98hvEMb3Ray2bAAIcIAACcNCBUpYds7ZWYnatPAQ",
    "attack_lose":  "CAACAgQAAxUAAWpRBsmuqYsvMCfCwaO8Vtt7STTaAAKFLgACTCOJUkQLwAP9RT9GPAQ",
    "ahrom_win":    "CAACAgQAAxUAAWpRBskT7WkuZy13-2XvUEU9pwkdAAKEHwACHGyIUkt9gSubjzRAPAQ",
    "ahrom_lose":   "CAACAgQAAxUAAWpRBsm7IWpqpwavOoWxSThT16QGAAKqGQACvoKJUmIJ7BtCmBRhPAQ",
}

# استیکرهای جدید مالک (V175) — ۹ توکن، ذخیرهٔ ابدی
NEW_STICKERS = {
    "S14": "CAACAgQAAxkBAAIPzWrbD-DOvlkF9sdItz5kJsisgDXFAALBHQACfY3YUpiwHfkuQkEUPQQ",
    "S1": "CAACAgQAAxkBAAIP0GrbEEquTSsiVtt5qs76LCYZ_KK1AAJ9IAACm6bYUnSisqUT9JwlPQQ",
    "S2": "CAACAgQAAxkBAAIP1GrbEFsg7uWsvUpPgnZxG8kWVibmAALwHgAC8__ZUi-TBnvdH1OHPQQ",
    "S3": "CAACAgQAAxkBAAIP1mrbEFwkgWo5VdQlnUaNMgb5Oi85AAJnHQACUdbZUteghCIRkvKVPQQ",
    "S4": "CAACAgQAAxkBAAIP2GrbEF1y26G1aaL5eMydHa9zcDSsAAJBHQACZ7TZUsXYRzb9HnNwPQQ",
    "S5": "CAACAgQAAxkBAAIP2mrbEF4dMXvJodRGJZpJumluY2AZAAJSIgACvXHYUlPMJVjNpG1iPQQ",
    "S6": "CAACAgQAAxkBAAIP3GrbEF_65cPdCslfNC1fm_KTCh3OAAK-HgACPL7YUnywGJd_CPGgPQQ",
    "S7": "CAACAgQAAxkBAAIP3mrbEGAtMrbo4IkW7e0iYUG-JnpbAALXHgAChdvZUrfqG9PKCkyzPQQ",
    "S8": "CAACAgQAAxkBAAIP4GrbEGFV9MHDso5Y3X5FYth_fZgIAAIGIAACv8fYUjGtopCLFWwLPQQ",
}

# ایموجی‌های پریمیوم (Premium Custom Emojis)
# این ایموجی‌ها با فرمت <tg-emoji emoji-id="ID">EMOJI</tg-emoji> در HTML استفاده میشن
# برای کلاینت‌های پریمیوم، ایموجی انیمیشنی و رنگی نمایش داده میشه
PREMIUM_EMOJIS = {
    # پروفایل و کاربر
    "👤": "5373012449597335010",
    "👑": "5467406098367521267",
    "🆔": "5373012449597335010",  # جایگزین: 👤
    # منابع
    "💰": "5375296873982604963",
    "🪙": "5379600444098093058",
    "💵": "5375296873982604963",  # جایگزین: 💰
    "🌾": "5188308218551475917",  # جایگزین: 🐾 (گیاه)
    "🪨": "5436275698664759373",  # جایگزین: 🧱
    "🪵": "5188239353045868629",
    "⭐": "5435957248314579621",
    # تجهیزات
    "🛡️": "5429403746696189687",  # جایگزین: 🏰 (محافظت)
    "🏛️": "5359778044745622115",
    "⚔️": "5408935401442267103",
    "📦": "5199749070830197566",  # جایگزین: 🎁 (بسته)
    "👶": "5379601719703379510",
    # لشکر
    "🏰": "5429403746696189687",
    "🐘": "5224708023435404637",
    "🐺": "5276289730256842699",
    "📿": "5471883477219549006",  # جایگزین: 💪
    "💪": "5471883477219549006",
    "🧱": "5436275698664759373",
    "🗼": "5359778044745622115",  # جایگزین: 🏛
    # بانک و صرافی
    "🏦": "5264895611517300926",
    "💱": "5471899089425667918",
    "📥": "5433811242135331842",
    "📋": "5433811242135331842",  # جایگزین: 📥
    # بازی‌ها
    "🎲": "5350460637182993292",  # جایگزین: 🎯
    "🦛": "5247022225374063963",
    "🎡": "5226711870492126219",
    "🎯": "5350460637182993292",
    "📊": "5431577498364158238",
    "🐍": "5409076727341130651",
    "🥚": "5379601719703379510",  # جایگزین: 👶 (بچه)
    # جایزه و موفقیت
    "🏆": "5409008750893734809",
    "🎁": "5199749070830197566",
    "🎉": "5436040291507247633",
    "✅": "5427009714745517609",
    "❌": "5465665476971471368",
    "✨": "5472164874886846699",
    # احساسات
    "🤭": "5373044447103687138",
    "🤣": "5370712413005945913",
    "😅": "5373015670822804395",
    "😎": "5373141891321699086",
    "😌": "5370699111492229743",
    "💔": "5471954395719539651",
    "💀": "5370971163310693562",
    # وضعیت
    "⛓️": "5318757666800031348",
    "❄️": "5431895003821513760",
    "🔥": "5420315771991497307",
    "⏳": "5451732530048802485",
    "⏰": "5413704112220949842",
    "⚠️": "5465665476971471368",  # جایگزین: ❌
    "🚫": "5465665476971471368",  # جایگزین: ❌
    # حیوانات
    "🦁": "5397972596203462916",
    "🐪": "5224323379049296560",
    "🦂": "5380003148821712039",
    "🐉": "5470088387048266598",
    "🐈": "5413492778355140447",
    "🦅": "5283051451889756068",  # جایگزین: 🦊
    "🐊": "5409076727341130651",  # جایگزین: 🐍
    # موارد
    "💎": "5471952986970267163",
    "🪓": "5350341795437911403",
    "📈": "5373001317042101552",
    "📉": "5361748661640372834",
    "💸": "5472030678633684592",
    "📝": "5334882760735598374",
    "💥": "5469785308386041323",
    "🎺": "5467522887118257234",
    "🔍": "5424885441100782420",  # جایگزین برای جستجو
    # مدال
    "🥇": "5280735858926822987",
    "🥈": "5283195573812340110",
    "🥉": "5282750778409233531",
    # متفرقه
    "💍": "5402100905883488232",
    "🐾": "5188308218551475917",
    "🛒": "5431499171045581032",
    "📜": "5334882760735598374",  # جایگزین: 📝
    "🏗️": "5429403746696189687",  # جایگزین: 🏰
    "🛠️": "5471883477219549006",  # جایگزین: 💪
    "🔙": "5469770542288478598",  # جایگزین: 👍
    "🌅": "5420315771991497307",  # جایگزین: 🔥
    "🍺": "5402227731972771532",
    "🌱": "5188308218551475917",  # جایگزین: 🐾
    "🕵️": "5424885441100782420",  # جایگزین: 👀
}


def premium_emoji(emoji):
    """تبدیل ایموجی استاندارد به ایموجی پریمیوم با فرمت HTML.
    اگر ایموجی در PREMIUM_EMOJIS باشد، فرمت tg-emoji برمی‌گرداند، در غیر این صورت خود ایموجی."""
    eid = PREMIUM_EMOJIS.get(emoji)
    if eid:
        return f'<tg-emoji emoji-id="{eid}">{emoji}</tg-emoji>'
    return emoji


def premium_text(text):
    """تبدیل همه ایموجی‌های موجود در متن به نسخه پریمیوم.
    فقط ایموجی‌هایی که در PREMIUM_EMOJIS هستند تبدیل می‌شوند.
    از جایگزینی مستقیم برای اطمینان از تطبیق کامل ایموجی‌ها (با variation selector) استفاده می‌کند.
    این تابع idempotent هست - اگه متن قبلاً پردازش شده، دوباره پردازش نمی‌کنه."""
    if not isinstance(text, str):
        return text
    # اگه متن قبلاً tg-emoji داره، دوباره پردازش نکن (idempotent)
    if '<tg-emoji' in text:
        return text
    # مرتب کردن کلیدها بر اساس طول (طولانی‌ترین اول) تا ایموجی‌های چندکاراکتری اول تطبیق بخورن
    sorted_emojis = sorted(PREMIUM_EMOJIS.keys(), key=len, reverse=True)
    result = text
    for emoji in sorted_emojis:
        eid = PREMIUM_EMOJIS[emoji]
        replacement = f'<tg-emoji emoji-id="{eid}">{emoji}</tg-emoji>'
        result = result.replace(emoji, replacement)
    return result



# V113: divorce costs
DIVORCE_COST_GOLD = 3000
DIVORCE_COST_WHEAT = 5000

# ==================== V131: هوش مصنوعی فرعون (Agnes AI) ====================
# سند رسمی: https://wiki.agnes-ai.com  |  Base URL سازگار با OpenAI
AGNES_BASE_URL = "https://apihub.agnes-ai.com/v1"
# V131: جدیدترین مدل‌ها (طبق ویکی: agnes-3.0-flash چت / 2.5 تصویر / 2.5-flash ویدیو)
AGNES_CHAT_MODEL = "agnes-3.0-flash"
AGNES_IMAGE_MODEL = "agnes-image-2.5-flash"
AGNES_VIDEO_MODEL = "agnes-video-2.5-flash"

# ۱۶ کلید از ۳ اکانت — چرخشی استفاده می‌شن و اگه یکی جواب نداد میره سراغ بعدی (failover)
AGNES_API_KEYS = [
    # اکانت ۱
    "sk-fJltYO3GUXwZ9KzLcyQHCKbiQPKbonwbEm9TAgyCLv0DKDJZ",
    "sk-7VkaLcszIKNo93bj3fkYFvlgG8JPgkIeUEKHRaWiUTiniMpd",
    "sk-PmzO5XgeH36ysWyPBm6zaF3soIBJViVpbD5T1OkAwC3jUYXs",
    "sk-Wd7DhJ0DnNKyAKgEbRQX6jxZMIFY0yvQYvlfiDt4cL0avDzF",
    "sk-R0dZeS46OQ7uVxyiFvb4ZoG8BDvcFdHygG1dTLw5smcpYUZN",
    # اکانت ۲
    "sk-FmhUfsnYAZC9TxAKEHm5Be8s8yaDbjaWKA0bBAB9GC6CivfN",
    "sk-4kn31Jkdp24D2xzLWtZ3Ya4zSDRtwRZZQkNDAAeRkXlXWYF3",
    "sk-4SN02r1ZZe6ZTDUbP66bDkPMeIjNR1aqXOc6i9uKNt0Rslow",
    "sk-04c8lmf4NJfYGk6VaID5831nvspTzY1PDSdvddV9mkyGEQj0",
    "sk-OonxvCSBNDDswJZOFdqLR2vhvX2EGe46VbjwvvMkXqmfETce",
    # اکانت ۳
    "sk-bLA14th3bu06IQORItLsqkYCKDmCupWSUJONPXoX90ozZf5q",
    "sk-wWX59MfbuAVn67FALo84bZqvCUfgsbaIQOJa8coxeWyLgnkR",
    "sk-j17fpiobhOkS5qn2xECzLVeUfuV2T3rdCheeZJkg2cE3MQk1",
    "sk-gWbeHyAnBA4qxqOGeqLvtfF5FAbd0Tw6Yiig0PFUPRTp99t9",
    "sk-EktTydauloCoDIOsMC3ATjgLJFYQdpQ5GcS0OEOeTfNTcB9Z",
    "sk-fhFcZ3BCjE1KXqpej1XXdWq016NZnivoRvCzb9BZa0dz5bmR",
]

# هزینه‌های هوش مصنوعی (طلا) — طبق دستور فرعون اعظم
AI_ASK_COST_GOLD = 25
AI_DAILY_ASK_LIMIT = 25               # V195: سهمیهٔ روزانهٔ هر کاربر برای چت با فرعون (صرفه‌جوییِ API)
AI_IMAGE_COST_GOLD = 20000
AI_VIDEO_COST_GOLD = 2000000
# ویدیو: حداکثر زمان انتظار نتیجه (ثانیه) — تست واقعی: ~۷ دقیقه طول کشید
AI_VIDEO_TIMEOUT_SECONDS = 900
AI_VIDEO_POLL_SECONDS = 8

# ==================== V142: سایه‌های نیل ====================
# دیتابیس سایه (جداگانه) — فقط چت‌های مخفی؛ هر هفته خودکار ریست می‌شود
SHADOW_DB_PATH = os.path.join(os.path.dirname(__file__), "shadow_chats.db")

# 🧪 حالت تست (ادمین دسترسی کامل داره — می‌تونه خودش هم سایه بشه)
# در نسخه اصلی → False کن
TEST_MODE = True

# تنظیمات سایه‌ها
SHADOW_MAX_COUNT = 7
SHADOW_MESSAGE_EXPIRY_HOURS = 6
SHADOW_WEEK_DAYS = 7
SHADOW_MIN_LEVEL = 5
SHADOW_MIN_DAYS_MEMBER = 30

# کاهش ۳۰٪ روی همه‌ی پاداش‌ها اعمال شده (اعداد نهایی در shadow_db.py)

# ==================== گروه اصلی امپراطوری ====================
# لینک گروه اصلی فرعون (مالک عوض کرد) — اعلام‌های سراسری همین‌جاست
GROUP_URL = "https://t.me/+R5j3nE9nG4kyMTg0"
# آیدی عددی گروه اصلی: خودکار یاد گرفته می‌شود (اولین پیام ادمین در گروه اصلی → بایند دائمی
# در جدول settings). دستی هم می‌شود: ادمین در گروه بنویسد «گروه اصلی»
MAIN_GROUP_ID = None  # None = هنوز بایند نشده؛ بعد از بایند در settings ذخیره می‌شود

# ==================== V181 موج ۳۰: مرگ دنیای جاویدان — یک دنیا: فانی ۷۰ سطحی ====================
# فرمان مالک: «از این به بعد دنیای جاویدان نداریم 🗿 بلکه 50 لول اضافه میکنیم یعنی جمعا 70»
# ۴ سیستم جاویدان به فانی منتقل شد: باغ فرعون («دیگر»، سطح ۱۰) • شکار (صفحهٔ اصلی، سطح ۳۰)
# • موجودیت («پیشرفته»، سطح ۳۰؛ تکامل از ۴۵) • لیدربورد فانی ۳۰ روزه. بقیه کلاً حذف.

# 🏹 شکار انفرادی (فرمان مالک V146 — عین اعداد قبلی): هر ساعت، ۳ تا ۷ دقیقه
ENTITY_HUNT_COOLDOWN_SECONDS = 3600
ENTITY_HUNT_MIN_SECONDS = 180
ENTITY_HUNT_MAX_SECONDS = 420
ENTITY_HUNT_BASE_SUCCESS = 0.55
ENTITY_HUNT_NIGHT_BONUS = 0.10        # شب (۱۸ تا ۶) شانس بیشتر
ENTITY_HUNT_DAY_PENALTY = 0.10
ENTITY_HUNT_SUCCESS_CAP = (0.15, 0.85)

# 🧬 موجودیت — گیت‌های فرمان مالک V181
ENTITY_LEVEL_REQ = 30                 # انتخاب موجودیت از سطح ۳۰
ENTITY_EVOLVE_LEVEL = 45              # تکامل از سطح ۴۵ (فرمان مالک V181)

XP_MULTIPLIER = 6  # V182: پیشرفتِ ۷۰ سطحی — منابع XP فانی ×۶ (فرمان ضمنی مالک: «سطح‌ها همچنان ۲۰ تان»)

# 🔄 مهاجرت جاویدان‌ها (فرمان مالک V181): سطح ۲۰ + ۲M طلا + DM عذرخواهی
MIGRATION_LEVEL = 20
MIGRATION_GOLD = 2_000_000

# موتور امتیاز لیدربورد فانی ۳۰ روزه (ادامهٔ اعداد قبلی — شکار هم امتیاز می‌دهد)
ENTITY_SCORE_GAME_HOUR = 10           # فعال بودن هر ساعت در بازی
ENTITY_SCORE_GROUP_HOUR = 8           # فعال بودن هر ساعت در گروه اصلی
ENTITY_SCORE_OTHER_CAP = 20
ENTITY_SCORE_OTHER = {"hunt_success": 3}
MORTAL_LB_CYCLE_DAYS = 30

# V183 (فرمان مالک: «تک تک قسمت ها رو تست کن») — تست وب نشان داد جوایز لیدربورد تعریف نشده‌اند
# و /lb در ربات و مینی‌اپ هر دو خطا می‌دادند. جوایز پایان دورهٔ ۳۰ روزهٔ فانی:
MORTAL_LB_REWARDS = {
    1: {"gold": 25_000_000, "stone": 100_000, "wood": 100_000,
        "title": "پادشاه فانی", "title_days": 7},
    2: {"gold": 12_000_000, "stone": 60_000, "wood": 60_000,
        "title": "دست‌راست فرعون", "title_days": 5},
    3: {"gold": 6_000_000, "stone": 30_000, "wood": 30_000},
}
MORTAL_LB_TOP_N = 20

# ==================== V181: فروشگاه/قلمرو/سایهٔ جاویدان/ماعت/معبد — کلاً حذف (فرمان مالک) ====================
# آیتم‌های لازم فروشگاه جاویدان به فروشگاه فانی منتقل شدند (دستور /shop — دستهٔ «موجودیت»).

BOT_DESCRIPTION_FA = (
    "𓂀 امپراطوری مصر فرعونیان 𓂀\n\n"
    "از کشاورز شروع کن، تا سطح ۷۰ صعود کن، موجودیت بگیر (خون‌آشام/گرگینه/جادوگر)،\n"
    "خانه بساز، باغ بکار و با فراعنه بجنگ — فرعون اعظم شو!\n\n"
    "دستورات: /start - شروع | /profile - پروفایل | /commands - همهٔ دستورات\n\n"
    "نبرد فقط در گروه اصلی و با ریپلای روی پیام حریف انجام می‌شود."
)
BOT_SHORT_DESCRIPTION_FA = "𓂀 امپراطوری فرعونیان — صعود کن تا ۷۰، موجودیت بگیر، فرعون شو!"

# ==================== V152: باغ فرعون 🌱 ====================
GARDEN_GATE_LEVEL = 10              # V181: باغ در «دیگر» — از سطح ۱۰ فانی
GARDEN_PLOTS_BY_LEVEL = [          # V181: کرت‌ها بر پایهٔ سطح فانی — بالاترین آستانهٔ برنده
    (10, 2), (20, 4), (30, 7), (45, 10), (60, 15),
]
GARDEN_POND_CAP = {1: 500.0, 2: 1000.0}     # ظرفیت حوض بر حسب ٪
GARDEN_POND_UPGRADE_GOLD = 300_000          # ارتقاء حوض به سطح ۲ — V181: فقط طلا (آب‌ارز حذف شد)
GARDEN_POND_REFILL_GOLD_PER = 100           # V181: هر ۱٪ پر کردن = ۱۰۰ طلا (هم‌ارز ۵ طلا + ۱ آب قبلی)
GARDEN_POND_REFILL_BELOW = 50.0             # فقط وقتی حوض زیر ۵۰٪ رفت می‌شود پر کرد

GARDEN_PRODUCTS = {
    # ساعت تا برداشت | ٪ آب حوض در هر ساعت | ٪ آفت/بیماری | سقف کرت همزمان
    # V153 (فرمان مالک): «در ساختمان باغ درخت رو کلا پاک کن» — محصول درخت فرعون کاملاً حذف شد
    "wheat": {"name": "گندم",        "icon": "🌾", "hours": 7,   "water_pct": 0.5, "pest": 5, "max_plots": None, "seed_col": "seed_wheat"},
    "grass": {"name": "علف",         "icon": "🌿", "hours": 10,  "water_pct": 0.7, "pest": 7, "max_plots": None, "seed_col": "seed_grass"},
    "pome":  {"name": "انار",        "icon": "🍎", "hours": 24,  "water_pct": 1.7, "pest": 6, "max_plots": 3,    "seed_col": "seed_pome"},
    "grape": {"name": "انگور",       "icon": "🍇", "hours": 48,  "water_pct": 2.5, "pest": 7, "max_plots": 2,    "seed_col": "seed_grape"},
}
GARDEN_SHOP = {
    # V181: همهٔ قیمت‌ها فقط طلا (هم‌ارز ارزشی قبلی) + سطح باز شدن بر پایهٔ فانی
    "seed_wheat": {"name": "🌾 تخم گندم",  "gold": 50_000,   "lvl": 10, "grants": ("seed_wheat", 1)},
    "seed_grass": {"name": "🌿 تخم علف",   "gold": 90_000,   "lvl": 12, "grants": ("seed_grass", 1)},
    "seed_pome":  {"name": "🍎 ریشه انار", "gold": 890_000,  "lvl": 15, "grants": ("seed_pome", 1)},   # 100K + 5K هوا معادل
    "pesticide":  {"name": "🧪 آفت‌کش",    "gold": 60_000,   "lvl": 10, "grants": None},               # 50K + 50 آتش معادل
}
GARDEN_SEED_NAMES = {
    "seed_wheat": "🌾 تخم گندم", "seed_grass": "🌿 تخم علف", "seed_pome": "🍎 ریشه انار",
    "seed_grape": "🍇 دانه انگور",
}
GARDEN_SELL_PRICES = {
    # V181: فروش فقط طلا — هم‌ارز ارزشی دقیق قبلی (آب×112، هوا×158، آتش×192، گرد به هزار)
    "wheat": {"gold": 76_000},      # 75K + 5 آب
    "grass": {"gold": 117_000},     # 115K + 10 آب
    "pome":  {"gold": 150_000},     # 135K + 25 آب + 60 آتش
    "grape": {"gold": 550_000},     # 425K + 500 هوا + 200 آب + 125 آتش
}
GARDEN_PESTICIDE_HOURS = 30                 # آفت‌کش ۳۰ ساعته است
GARDEN_PESTICIDE_PEST_PCT = 1               # با آفت‌کش فعال، شانس آفت همهٔ کاشت‌ها ۱٪
GARDEN_SICK_LOCK_HOURS = 24                 # محصول آفت‌زده تا ۲۴ ساعت بعد از برداشت قابل فروش نیست
GARDEN_DEATH_SHORTFALL_STEP = 0.2           # هر ۰٫۲٪ کم‌آبی
GARDEN_DEATH_PENALTY_PCT = 1.0              # ← ۱٪ افت ارزش محصول
GARDEN_PENALTY_CAP = 90.0                   # سقف افت ارزش (فیلتر محکم: محصول هیچ‌وقت صفر نمی‌شود)
GARDEN_INFLATION_MIN = -50                  # فیلتر اقتصاد: تورم باغ زیر ۵۰٪ منفی نمی‌رود
GARDEN_INFLATION_MAX = 300                  # و بالای ۳۰۰٪ نمی‌رود
GARDEN_AUTO_INFLATION_HOURS = 48            # هر ۴۸ ساعت سیستم خودکار تورم باغ را جابه‌جا می‌کند
GARDEN_AUTO_INFLATION_STEP = 50             # ±۵۰٪ یا ثابت
GARDEN_DUEL_GRAPE_LVL = 8                   # V181: دانه انگور از نبرد فانی — فقط سطح ۸+
GARDEN_DUEL_GRAPE_MIN, GARDEN_DUEL_GRAPE_MAX = 15, 25   # ٪ شانس بعد از هر پیروزی
# V153: دانه درخت فرعون از شکار هم با خودِ درخت حذف شد (فرمان مالک)

# ==================== V152: ارزش‌گذاری ارزها (فرمان مالک) ====================
# «من ارزش هر کدوم رو مشخص میکنم و در همه جا اعمالش کن» — واحد ارزش نسبی (٪)
# V181: ارزهای رسمی امپراطوری — فقط دنیای فانی (ارزهای جاویدانی حذف شدند)
CURRENCY_NAMES = {
    "gold": "طلا", "wheat": "گندم", "stone": "سنگ", "wood": "چوب", "credit": "اعتبار",
}
CURRENCY_ICONS = {
    "gold": "💰", "wheat": "🌾", "stone": "🪨", "wood": "🪵", "credit": "⭐",
}
ECONOMY_GUARD_MAX_OP_VALUE = 5.0e9       # فیلتر محکم: سقف ارزش هر عملیات اقتصادی (ضد انفجار اقتصاد)
ECONOMY_LOG_KEEP = 2000                  # سقف رکوردهای دفتر اقتصاد (ضد رشد بی‌نهایت)

# ==================== V152: سایه‌های قدرتمند — حذف کامل (موج ۳۰) ====================
# با مرگ سایهٔ جاویدان، قدرت‌ها (آتش جهنم/طوفان/بستن دهان/...) هم کلاً حذف شدند.\n

# ==================== تکامل موجودیت (موج ۳۰: سطح ۴۵ — فرمان مالک V181) ====================
ENTITY_EVOLVE_GOLD = 210_000_000       # ۲۰۰M طلا قبلی + ۹٫۹M معادل ۱۰ سیاه‌نما (ارزش‌حفظی)
ENTITY_EVOLVE_HUNTS = 25
ENTITY_EVOLVE_PROD_BONUS = 8           # +۸٪ تولید دائمی
ENTITY_EVOLVE_HUNT_BONUS = 0.05        # +۵٪ شانس شکار دائمی
ENTITY_EVOLUTIONS = {
    "werewolf": {"form": "🐺‍🌑 آلفای شب", "desc": "پادشاه گرگ‌ها؛ زوزه‌اش ستاره‌ها را جابه‌جا می‌کند"},
    "vampire":  {"form": "🦇👑 ارل خون",  "desc": "ارستوکراتِ شب؛ خون فراعنه در رگ‌هایش خط خطی می‌خورد"},
    # V178 (فیکس کرش KeyError: 'wizard' — فرمان مالک): تکامل جادوگر
    "wizard":   {"form": "🔮✨ کاهن اعظم تحوت", "desc": "خداوندِ جادو؛ کلماتش بر لوح‌های آسمان نوشته می‌شود و شن‌ها فرمانش را می‌برند"},
}

# ==================== V154: گاز گرفتن خون‌آشام/گرگینه 🧛🐺 (فرمان مالک) ====================
BITE_CMD = "گاز گرفتن"                # ریپلای روی کاربر مورد نظر در گروه‌ها
BITE_STAGES = 6                        # ۶ اتفاق در ۱ دقیقه — آخری پیام مرگ است
BITE_STAGE_INTERVAL = 10               # هر ۱۰ ثانیه پیام تغییر می‌کند
BITE_DURATION_SECONDS = BITE_STAGES * BITE_STAGE_INTERVAL
BITE_COOLDOWN_MAX_MIN = 10             # کول‌داون بین ۱۰ و ۶ دقیقه
BITE_COOLDOWN_MIN_MIN = 6
BITE_ACTIVITY_WINDOW_MIN = 120         # پنجرهٔ فعالیت: ۲ ساعت اخیر
BITE_ACTIVITY_MSGS_PER_REDUCTION = 10  # هر ۱۰ پیام فعال = ۱ دقیقه کول‌داون کمتر
PACT_BREAK_FINE_MIN = 25_000          # V195 (فرمان مالک): جریمهٔ شکستنِ پیمان — سیستم تعیین می‌کند
PACT_BREAK_FINE_MAX = 100_000
ECONOMY_LOOT_MULT = 0.30              # V195 (فرمان مالک): غنیمتِ شکار/گاز = ۳۰٪ قبلی (حفظِ اقتصاد)
BITE_MORTAL_BONUS = 0.6               # V195: ۳۰٪ مقدار قبلی (2.0) — توازنِ اقتصاد
# بازه‌های جایزه (فرمان مالک: طلا 1M-5M | سنگ 300K-1M | اعتبار 20K-100K) — V181: ارز فانی
BITE_REWARD_GOLD = (1_000_000, 5_000_000)
BITE_REWARD_STONE = (300_000, 1_000_000)
BITE_REWARD_CREDIT = (20_000, 100_000)
BITE_PROTECT_ITEM = "shah_pasand"      # 🌸 گل شاه‌پسند — سپر یک‌بارمصرف
# V155 (فرمان مالک): گاز زدن به صاحبِ گل شاه‌پسند = کول‌داون ×۵ + جریمهٔ طلا 5K-50K + ایموجی دقیق ಠ_ಠ
BITE_FLOWER_COOLDOWN_MULT = 5
BITE_FLOWER_FINE_GOLD = (5_000, 50_000)
BITE_FLOWER_FACE = "ಠ_ಠ"              # دقیقاً با همین ایموجی (فرمان مالک)

# ==================== V177: نتایج جادوی جادوگر 🧙 (فرمان مالک موج ۲۶) ====================
# «عین خون آشام ۶ اتفاق می‌افته 🗿 و 150 اتفاق واسه جادوگر هم بنویس 😌»
WIZ_SPELL_STAGES = 6                   # آیین جادو = عین گاز گرفتن: ۶ اتفاق × ۱۰ ثانیه
WIZ_SPELL_STAGE_INTERVAL = 10
# غارت فانی‌ها (درصد از دارایی دنیای فانیِ هدف — همه به جادوگر می‌رسد)
WIZ_LOOT_GOLD_PCT = 0.04               # ۴٪ طلا
WIZ_LOOT_WHEAT_PCT = 0.07              # ۷٪ گندم
WIZ_LOOT_STONE_PCT = 0.04              # ۴٪ سنگ
WIZ_LOOT_WOOD_PCT = 0.05               # ۵٪ چوب
# جایزهٔ حدودی (بازه‌ها دقیقاً فرمان مالک) — V181: ارز فانی (درخت→گندم×۱۰ هم‌ارز ارزشی)
WIZ_REWARD_GOLD = (2_000_000, 7_000_000)      # طلا
WIZ_REWARD_STONE = (500_000, 1_500_000)       # سنگ
WIZ_REWARD_WHEAT = (5_000_000, 20_000_000)    # گندم (معادل 500K-2M درخت)
WIZ_REWARD_CREDIT = (50_000, 100_000)         # اعتبار
# هر سطح بالاترِ هدف = ۱٪ جایزهٔ بیشتر (سطح ۳۵ → +۳۵٪)
WIZ_LEVEL_BONUS_PCT = 0.01

# ==================== V155: زخم گرگی — پیشنهاد 2 (خاطرات یک خون آشام) ====================
WOLF_WOUND_HOURS = 24                  # تا ۲۴ ساعت می‌ماند
WOLF_WOUND_PROD_PCT = 10               # تولید ساختمان‌ها -۱۰٪
WOLF_WOUND_PROFILE = "🩸 زخم گرگی"     # نشانگر پروفایل

# ==================== V155: خواب ابدی خون‌آشام — پیشنهاد 17 ====================
SLEEP_MAX_HOURS = 72                   # حداکثر ۷۲ ساعت
SLEEP_OPTIONS_H = (24, 48, 72)         # گزینه‌های تابوت
SLEEP_WAKE_FINE_GOLD = 500_000         # جریمهٔ بیدار شدن زودتر (طلا)

# ==================== V155: انبار خون خون‌آشام — پیشنهاد 20 ====================
BLOOD_HUNT_UNITS = (3, 8)              # واحد خون هر شکار موفق
BLOOD_DUEL_UNITS = (10, 20)            # واحد خون هر برد دوئل
BLOOD_BITE_UNITS = (25, 40)            # واحد خون هر گاز موفق (خونِ تازه!)
# V202 (فرمان مالک): فروشِ خون = بسته‌های ثابتِ چند-ارزی — فروشِ ۱۰ و ۱۰۰ حذف شدند
BLOOD_SELL_CHOICES = (50, 200)         # دکمه‌های فروش
BLOOD_SELL_PACKS = {                   # پاداشِ هر بستهٔ فروش (ارز فانی)
    50:  {"gold": 35_000, "wood": 1_000},
    200: {"gold": 95_000, "wood": 5_000, "stone": 3_000, "wheat": 3_000},
}
BLOOD_NOBLE_UNITS = 100                # خون اشرافی از انبار = ۱۰۰ واحد
BLOOD_SATIATE_UNITS = 150              # سیرابی کامل = ۱۵۰ واحد
BLOOD_SATIATE_HOURS = 24               # ۲۴ ساعت بدون ضعف روز/عطش
BLOOD_THIRST_AFTER_HOURS = 24          # ۲۴ ساعت بی‌خونی = عطش
BLOOD_THIRST_PROD_PCT = 15             # عطش: تولید -۱۵٪
BLOOD_AUTOFED_UNITS = 20               # مصرف خودکار انبار هنگام عطش (ضد جریمه)

# ==================== V155: اجبار خون‌آشام — پیشنهاد 18 (قدرت ذهنی) ====================
COMPULSION_CMD = "اجبار"               # ریپلای روی فانی در گروه
COMPULSION_COST_CREDIT = 5_000         # هزینهٔ هر اجبار (اعتبار — V181 ارز فانی)
COMPULSION_DAILY_VAMPIRE = 3           # سقف روزانهٔ هر خون‌آشام
COMPULSION_FINE_GOLD = 300_000         # برگشت اجبار (ورابین در خون!) — جریمهٔ خون‌آشام
COMPULSION_CALM_HOURS = 1              # «آرام باش»: ۱ ساعت بدون نبرد فانی
COMPULSION_GOLD_PCT = (2, 5)           # «طلا بده»: ۲-۵٪ طلای فانی
COMPULSION_GOLD_MIN = 1_000
COMPULSION_GOLD_MAX = 500_000
COMPULSION_SENTENCE_MAX = 100          # حداکثر حروف «سخن بگو»

# ==================== V154: سقف مصرف روزانهٔ تجهیزات نبرد ====================
WAR_ITEM_DAILY_LIMIT = 2               # حداکثر مصرف روزانه هر کدام: ۲ بار (فرمان مالک)


# ==================== V137: پروکسی اختیاری تلگرام ====================
# در ایران api.telegram.org بدون فیلترشکن باز نمی‌شود (ارور ConnectTimeout یعنی همین).
# دو راه حل:
#   ۱) VPN/فیلترشکن کل گوشی روشن باشد → این مقدار خالی بماند (پیش‌فرض)
#   ۲) پروکسی محلی (Hiddify/NekoBox/V2rayNG روی همین گوشی) → آدرسش را اینجا بگذار:
#      TELEGRAM_PROXY_URL = "socks5://127.0.0.1:1080"     (سوکس۵ - Hiddify/NekoBox)
#      TELEGRAM_PROXY_URL = "http://127.0.0.1:8888"       (HTTP پروکسی)
# خالی = بدون پروکسی. با متغیر محیطی هم می‌شود: TELEGRAM_PROXY_URL=... bash start.sh
TELEGRAM_PROXY_URL = os.environ.get("TELEGRAM_PROXY_URL", "")

# ═══════════ V214: انرژیِ موجودیت‌ها + جوایزِ تازهٔ شکار (فرمانِ مالک) ═══════════
ENERGY_MAX = 1000.0                      # انرژیِ خون‌آشام/گرگینه — سقفِ ۱۰۰۰٪
ENERGY_DECAY_PER_HOUR = (5.0, 25.0)      # زوالِ ساعتیِ بی‌صدا (ضدِ اسپم)
ENERGY_LOCK_DAYS = (2, 5)                # صفرشدنِ انرژی ← قفلِ تصادفیِ ۲-۵ روزه
BITE_VICTIM_ENERGY_DRAIN = (10.0, 50.0)  # گاز به کاربرِ موجودیت‌دار ← کشتِ انرژیِ قربانی
FLOWER_ENERGY_DRAIN = (50.0, 250.0)      # گلِ شاه‌پسند ← کشتِ انرژیِ مهاجم
HUNTER_ENERGY_DRAIN = (150.0, 450.0)     # شکارچی ← کشتِ انرژیِ خون‌آشام/گرگینه (قفلِ کامل)
SOLO_HUNT_REWARDS = {"gold": (20_000, 150_000), "wheat": (40_000, 200_000), "stone": (2_000, 20_000),
                     "wood": (2_500, 25_000), "credit": (10, 50), "xp": (50, 200), "blood": (10, 35)}
USER_HUNT_REWARDS = {"gold": (1_000, 70_000), "wheat": (2_000, 90_000), "stone": (200, 2_000),
                     "wood": (200, 3_000), "credit": (2, 10), "xp": (90, 400), "blood": (20, 50)}
