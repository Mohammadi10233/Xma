"""کیبوردهای شیشه‌ای V89 - شبکه 3×3 مرتب - V104.2 استایل رنگی دکمه‌ها (Telegram Bot API 9.4)
سازگار با Telegram Bot API 9.4 (9 فوریه 2026):
سه استایل رسمی: primary (آبی), success (سبز), danger (قرمز)
"""
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from config import CHANNEL_URL  # V131: دکمه حمایت کانال در همه پیام‌ها


# ==================== V131: دکمه حمایت کانال فرعونیان ====================
# طبق دستور فرعون اعظم: زیر همه دکمه‌های هر پیام، دکمه «حمایت کانال فرعونیان»
# همیشه در دسترس باشد. کافیست به‌جای InlineKeyboardMarkup از KB استفاده شود؛
# KB خودش ردیف کانال را آخر کیبورد اضافه می‌کند (اگر قبلاً نباشد).
CHANNEL_SUPPORT_TEXT = "📢 حمایت کانال فرعونیان"


def _rows_have_channel(rows):
    """بررسی اینکه آیا ردیف کانال از قبل در کیبورد هست (جلوگیری از تکرار)"""
    for row in rows:
        for btn in row:
            url = getattr(btn, "url", None)
            if url and "t.me/" in str(url):
                return True
    return False


def KB(rows, add_channel=True):
    """V131: ساخت InlineKeyboardMarkup با ردیف حمایت کانال فرعونیان (اتوماتیک)

    همه کیبوردهای ربات باید از این تابع ساخته شوند تا دکمه کانال
    همیشه زیر همه دکمه‌ها در دسترس باشد.
    """
    try:
        rows = [list(r) for r in rows]
    except Exception:
        rows = list(rows)
    if add_channel and CHANNEL_URL and not _rows_have_channel(rows):
        rows.append([InlineKeyboardButton(CHANNEL_SUPPORT_TEXT, url=CHANNEL_URL)])
    return InlineKeyboardMarkup(rows)


# V104.2: ثابت‌های رنگ دکمه‌ها (Telegram Bot API 9.4)
# فقط 3 استایل رسمی پشتیبانی می‌شن:
#   primary - آبی - برای اقدامات اصلی / ناوبری / اطلاعات
#   success - سبز - برای تأیید / خرید / پاداش / موفقیت
#   danger  - قرمز - برای مخرب / لغو / حذف / خروج
# برای backward compatibility، نام‌های قدیمی رو هم نگه می‌داریم
COLOR_GREEN = "success"     # تأیید / خرید / پاداش / موفقیت
COLOR_BLUE = "primary"      # ناوبری / اطلاعات / مشاهده / اقدام اصلی
COLOR_RED = "danger"        # مخرب / لغو / حذف / خروج / هشدار
COLOR_YELLOW = "primary"    # هشدار / ویژه / ادمین → primary (موجود نیست، fallback به primary)
COLOR_WHITE = None          # خنثی → بدون استایل
COLOR_GRAY = None           # قفل شده → بدون استایل (موجود نیست)

# نام‌های مستقیم استایل‌های رسمی Telegram Bot API 9.4
STYLE_PRIMARY = "primary"   # آبی
STYLE_SUCCESS = "success"   # سبز
STYLE_DANGER = "danger"     # قرمز


# V104.1: flag global برای فعال/غیرفعال کردن style
# اگر Telegram Bot API از style پشتیبانی نکرد، خودکار False می‌شه
_BUTTON_STYLES_ENABLED = True


def IKB(text, callback_data=None, color=None, url=None):
    """ساخت دکمه شیشه‌ای با پشتیبانی از رنگ (V104.2) و url (V106)

    پارامتر color می‌تواند یکی از مقادیر زیر باشد:
    - COLOR_GREEN / "success": تأیید، خرید، پاداش
    - COLOR_BLUE / "primary": ناوبری، اطلاعات، اقدام اصلی
    - COLOR_RED / "danger": مخرب، لغو، حذف
    - COLOR_YELLOW: همان primary
    - COLOR_WHITE / COLOR_GRAY: بدون استایل

    V106: اگه url داده بشه، دکمه URL می‌شه (به جای callback_data)
    """
    global _BUTTON_STYLES_ENABLED
    # V106: پشتیبانی از url
    if url:
        if color and _BUTTON_STYLES_ENABLED:
            valid_styles = {"primary", "success", "danger"}
            style_aliases = {
                "green": "success", "blue": "primary", "red": "danger",
                "yellow": "primary", "white": None, "gray": None,
            }
            actual_style = style_aliases.get(color, color)
            if actual_style and actual_style in valid_styles:
                return InlineKeyboardButton(
                    text=text, url=url,
                    api_kwargs={"style": actual_style}
                )
        return InlineKeyboardButton(text=text, url=url)
    # دکمه callback_data
    if color and _BUTTON_STYLES_ENABLED:
        valid_styles = {"primary", "success", "danger"}
        style_aliases = {
            "green": "success", "blue": "primary", "red": "danger",
            "yellow": "primary", "white": None, "gray": None,
        }
        actual_style = style_aliases.get(color, color)
        if actual_style and actual_style in valid_styles:
            return InlineKeyboardButton(
                text=text,
                callback_data=callback_data,
                api_kwargs={"style": actual_style}
            )
    return InlineKeyboardButton(text=text, callback_data=callback_data)


def disable_button_styles():
    """V104.1: غیرفعال کردن style‌ها (بعد از خطای Telegram API)

    این تابع بعد از اولین خطای "invalid button style" صدا زده می‌شه
    تا دیگه دکمه‌های جدید style‌دار ساخته نشن.
    """
    global _BUTTON_STYLES_ENABLED
    _BUTTON_STYLES_ENABLED = False


def strip_styles(kb):
    """V104.1: حذف style از همه دکمه‌های کیبورد (fallback)

    اگر Telegram Bot API از style پشتیبانی نکرد، این تابع کیبورد جدیدی
    بدون style می‌سازه تا ربات بتونه پیام رو ارسال کنه.
    """
    if not kb:
        return kb
    # اگر ReplyKeyboardMarkup باشه، کاری نکن
    if not hasattr(kb, 'inline_keyboard'):
        return kb
    if not kb.inline_keyboard:
        return kb
    new_rows = []
    for row in kb.inline_keyboard:
        new_row = []
        for btn in row:
            # ساخت دکمه جدید با همون پارامترها ولی بدون api_kwargs (style)
            kwargs = {}
            if hasattr(btn, 'text') and btn.text is not None:
                kwargs['text'] = btn.text
            if hasattr(btn, 'callback_data') and btn.callback_data is not None:
                kwargs['callback_data'] = btn.callback_data
            if hasattr(btn, 'url') and btn.url:
                kwargs['url'] = btn.url
            # V190: دکمهٔ بی‌type → حذف (نه ساخت دوباره!)
            if not kwargs.get('callback_data') and not kwargs.get('url'):
                continue
            try:
                new_btn = InlineKeyboardButton(**kwargs)
                new_row.append(new_btn)
            except Exception:
                continue
        if new_row:
            new_rows.append(new_row)
    if not new_rows:
        return None
    return InlineKeyboardMarkup(new_rows)


def is_button_error(error_msg):
    """V190: خطاهای ساختار دکمه (نه استایل) — ریشهٔ Button_type_invalid"""
    if not error_msg:
        return False
    err = str(error_msg).lower()
    for k in ("button_type_invalid", "text buttons are not allowed", "button_url_invalid",
              "buttons are not allowed", "can't parse inlinekeyboardbutton", "invalid inline keyboard"):
        if k in err:
            return True
    return False


def sanitize_kb(kb):
    """V190: حذف دکمه‌های بی‌type (نه callback_data نه url) — تلگرام همین‌ها را Button_type_invalid می‌کند"""
    if not kb:
        return None
    if not hasattr(kb, 'inline_keyboard'):
        return kb
    if not kb.inline_keyboard:
        return None
    new_rows = []
    for row in kb.inline_keyboard:
        new_row = []
        for btn in row:
            cb = getattr(btn, 'callback_data', None)
            url = getattr(btn, 'url', None)
            txt = getattr(btn, 'text', '') or ' '
            if cb:
                new_row.append(InlineKeyboardButton(text=txt, callback_data=cb))
            elif url:
                new_row.append(InlineKeyboardButton(text=txt, url=url))
            # دکمهٔ بدون type → دور ریخته می‌شود
        if new_row:
            new_rows.append(new_row)
    if not new_rows:
        return None
    return InlineKeyboardMarkup(new_rows)


def is_style_error(error_msg):
    """V104.1: بررسی اینکه آیا خطا مربوط به button style هست یا نه"""
    if not error_msg:
        return False
    err = str(error_msg).lower()
    return "button style" in err or "invalid button" in err


async def safe_edit(q, text, kb=None, parse_mode="HTML"):
    """V104.1: edit_message_text با fallback برای button style error

    استفاده: await safe_edit(q, text, kb)
    به جای: await q.edit_message_text(text, reply_markup=kb, parse_mode="HTML")
    """
    try:
        return await q.edit_message_text(text, reply_markup=kb, parse_mode=parse_mode)
    except Exception as e:
        if is_style_error(e):
            disable_button_styles()
            new_kb = strip_styles(kb) if kb else None
            try:
                return await q.edit_message_text(text, reply_markup=new_kb, parse_mode=parse_mode)
            except Exception:
                pass
        raise


async def safe_reply_text(q, text, kb=None, parse_mode="HTML"):
    """V104.1: q.message.reply_text با fallback برای button style error

    استفاده: msg = await safe_reply_text(q, text, kb)
    به جای: msg = await q.message.reply_text(text, reply_markup=kb, parse_mode="HTML")
    """
    try:
        return await q.message.reply_text(text, reply_markup=kb, parse_mode=parse_mode)
    except Exception as e:
        if is_style_error(e):
            disable_button_styles()
            new_kb = strip_styles(kb) if kb else None
            try:
                return await q.message.reply_text(text, reply_markup=new_kb, parse_mode=parse_mode)
            except Exception:
                pass
        raise


async def safe_edit_or_reply(q, text, kb=None, parse_mode="HTML"):
    """V104.1: ترکیب edit و reply با fallback برای button style error

    اول edit می‌کنه، اگه نشد reply می‌کنه.
    استفاده: msg = await safe_edit_or_reply(q, text, kb)
    به جای:
        try:
            await q.edit_message_text(text, reply_markup=kb, parse_mode="HTML")
        except:
            await q.message.reply_text(text, reply_markup=kb, parse_mode="HTML")
    """
    try:
        return await safe_edit(q, text, kb, parse_mode)
    except Exception:
        try:
            return await safe_reply_text(q, text, kb, parse_mode)
        except Exception:
            return None


# ==================== V160: دکمهٔ ورود به مینی‌اپ (بازگشت به فرمان مالک) ====================
MINIAPP_BTN_TEXT = "🏛 ورود به مینی‌اپ فرعون"
MINIAPP_WAIT_TEXT = "🏛 ورود به مینی‌اپ (در حال ساخت…)"


def _miniapp_url():
    """آدرس زندهٔ مینی‌اپ — V195: اول Pages (آدرسِ ثابت، همیشه بالا) بعد تونل — فقط https"""
    import os
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for name in ("pages_url.txt", "public_url.txt"):
        try:
            with open(os.path.join(base, "miniapp", name), "r", encoding="utf-8") as f:
                u = (f.read() or "").strip()
            if u.startswith("https://"):
                return u
        except Exception:
            continue
    return None


def _miniapp_row():
    """URL هست → دکمهٔ واقعی web_app؛ نیست → دکمهٔ انتظار
    V161-FIX: دکمهٔ web_app باید مستقیم با InlineKeyboardButton ساخته شود —
    IKB پارامتر web_app ندارد و اینجا با URL زندهٔ تونل کل منو کرش می‌کرد
    (IKB() got an unexpected keyword argument 'web_app'). دکمهٔ web_app فقط
    و فقط web_app می‌گیرد؛ url کنارش ممنوع (تلگرام رد می‌کند)."""
    from telegram import WebAppInfo
    u = _miniapp_url()
    if u:
        return [InlineKeyboardButton(MINIAPP_BTN_TEXT, web_app=WebAppInfo(url=u))]
    return [IKB(MINIAPP_WAIT_TEXT, "miniapp_wait", COLOR_YELLOW)]


def main_menu_pm(is_admin=False, player_level=1):
    """V110: منوی اصلی با ساختمان — V147: لیدربورد 30 روزهٔ فانی این‌جاست (فرمان مالک)"""
    rows = [
        [IKB("👤 پروفایل", "profile", COLOR_BLUE),
         IKB("🏆 لیدربورد فراعنه", "mortal_lb", COLOR_GREEN)],
        [IKB("⚔️ نبرد", "battle_menu", COLOR_RED),
         IKB("🏗️ ساختمان", "build_menu", COLOR_YELLOW)],
        # V181 (فرمان مالک): شکار انفرادی — صفحهٔ اصلی، از سطح 30
        [IKB("🏹 شکار" if player_level >= 30 else "🔒", "hunt_menu",
             COLOR_GREEN if player_level >= 30 else COLOR_RED)],
        [IKB("🛒 فروشگاه", "shop_menu", COLOR_GREEN),
         IKB("🎁 جایزه", "rewards_menu", COLOR_GREEN)],
        # V109: پیشرفته قرمز تا سطح 3، بعد آبی
        [IKB("🎯 پیشرفته" if player_level >= 3 else "🔒", "advanced_menu",
             COLOR_BLUE if player_level >= 3 else COLOR_RED),
         IKB("📂 دیگر", "more_menu", COLOR_YELLOW)],
        [IKB("❌", "close_menu", COLOR_RED)],
        # V160: دکمهٔ ورود به مینی‌اپ به فرمان مالک برگشت (پایین پایین + دکمهٔ کنار چت)
        _miniapp_row(),
    ]
    if is_admin:
        rows.append([IKB("🛠️ پنل ادمین", "admin_panel", COLOR_YELLOW)])
    return KB(rows)


def more_menu_kb(player_level=1):
    """V198 (فرمان مالک): منوی «دیگر» جمع‌وجور — ۳ گروه با زیرمنو؛ دیتاهایِ callback دست‌نخورده"""
    return KB([
        # V197: دعوتِ دوستان (سیستمِ معرفی) — سرِ منو، مهم‌ترین
        [IKB("👥 دعوتِ دوستان — جایزه بگیر!", "ref_menu", COLOR_GREEN)],
        # سه گروهِ موضوعی — هر کدام زیرمنو دارند
        [IKB("🏘️ املاک و قبیله", "more_assets", COLOR_BLUE),
         IKB("⚔️ قدرت و ماوراء", "more_power", COLOR_RED)],
        [IKB("📢 رسانه و راهنما", "more_media", COLOR_YELLOW)],
        [IKB("🔙", "main_menu", COLOR_BLUE)],
    ])


def more_assets_kb(player_level=1):
    """V198: زیرمنوی املاک و قبیله — وصیت‌نامه/خانه (2+)، قبیله (6+)، باغ (10+)، خزانه"""
    return KB([
        [IKB("📜 وصیت‌نامه" if player_level >= 2 else "🔒", "will_menu",
             COLOR_BLUE if player_level >= 2 else COLOR_RED),
         IKB("🏠 خانهٔ فرعونی" if player_level >= 2 else "🔒", "house_menu",
             COLOR_GREEN if player_level >= 2 else COLOR_RED)],
        # V126: قبیله (سطح 6+) | V180: باغ فرعون (سطح 10+)
        [IKB("🏰 قبیله" if player_level >= 6 else "🔒", "clan_menu",
             COLOR_YELLOW if player_level >= 6 else COLOR_RED),
         IKB("🌱 باغ فرعون" if player_level >= 10 else "🔒", "eg_menu",
             COLOR_GREEN if player_level >= 10 else COLOR_RED)],
        # V187 (فرمان مالک): خزانهٔ بیت‌المال — عدالت فرعونی
        [IKB("🏛 خزانه بیت‌المال", "beyt_menu", COLOR_GREEN)],
        [IKB("🔙", "more_menu", COLOR_BLUE)],
    ])


def more_power_kb(player_level=1):
    """V198: زیرمنوی قدرت و ماوراء — لشکر (2+)/پزشکی، فرشته‌ها/سایه‌های نیل"""
    return KB([
        [IKB("🏰 لشکر" if player_level >= 2 else "🔒", "army_menu",
             COLOR_YELLOW if player_level >= 2 else COLOR_RED),
         IKB("🩺 پزشکی", "med_menu", COLOR_BLUE)],
        [IKB("👼 فرشته‌ها", "angels_menu", COLOR_YELLOW),
         IKB("🎭 سایه‌های نیل", "shadow_info", COLOR_RED)],
        [IKB("🔙", "more_menu", COLOR_BLUE)],
    ])


def more_media_kb(player_level=1):
    """V198: زیرمنوی رسانه و راهنما — راهنما/پیشرفت، کانال/شعار، فرعون‌نشنال"""
    return KB([
        [IKB("📜 راهنما", "help_menu", COLOR_BLUE),
         IKB("🧭 چگونه پیشرفت کنیم؟", "progress_guide", COLOR_GREEN)],
        [IKB("📢 کانال بات", "channel_join", COLOR_BLUE),
         IKB("📢 شعار", "slogan_info", COLOR_YELLOW)],
        # V214 (فرمان مالک): تالارِ شعرِ نیل
        [IKB("✍️ شعر نویسی", "poem_menu", COLOR_GREEN)],
        # V195: فرعون‌نشنال — تابلوی اخبارِ رسمیِ امپراتوری
        [IKB("📰 فرعون‌نشنال", "pharaoh_national", COLOR_YELLOW)],
        [IKB("🔙", "more_menu", COLOR_BLUE)],
    ])


# ==================== V126: قبیله ====================
CLAN_CREATE_COST_TXT = "50٬000 🪙 + 90٬000 🌾 + 10٬000 🪨 + 5٬000 🪵 + 20 🌟"


def clan_menu_kb(has_clan=False, is_officer=False):
    """منوی قبیله - V126: دکمه‌های اصلی (دستورات در متن منو نمایش داده می‌شوند) - V136: حکومت"""
    rows = []
    if has_clan:
        rows.append([IKB("✅ اطلاعات قبیله", "clan_info", COLOR_BLUE),
                     IKB("👥 اعضا", "clan_members", COLOR_BLUE)])
        rows.append([IKB("🏛️ حکومت قبیله", "gov_menu", COLOR_YELLOW),
                     IKB("💰 خزانه/اهدا", "clan_donate", COLOR_GREEN)])
        rows.append([IKB("🏗️ ساختمان‌ها", "clan_buildings", COLOR_BLUE),
                     IKB("🛒 فروشگاه قبیله", "clan_shop", COLOR_GREEN)])
        rows.append([IKB("⚔️ جنگ", "clan_war_menu", COLOR_RED)])
        if is_officer:
            rows.append([IKB("👑 درخواست‌های عضویت", "clan_requests", COLOR_YELLOW)])
        rows.append([IKB("💎💎💎 ترک قبیله", "clan_leave", COLOR_RED)])
    else:
        rows.append([IKB("🥉 ساخت قبیله", "clan_create", COLOR_GREEN),
                     IKB("🔍 عضویت در قبیله", "clan_join_info", COLOR_BLUE)])
    rows.append([IKB("🔙", "main_menu", COLOR_BLUE)])
    return KB(rows)


def clan_requests_kb(requests):
    """دکمه‌های تأیید/رد درخواست عضویت - هر ردیف یک درخواست"""
    rows = []
    for r in requests[:10]:
        rows.append([
            IKB(f"✅ {r['name']}", "clan_rq_view", COLOR_BLUE),
            IKB("🏆 تأیید", f"clan_rq_ok_{r['id']}", COLOR_GREEN),
            IKB("❌ رد", f"clan_rq_no_{r['id']}", COLOR_RED),
        ])
    rows.append([IKB("🔙", "clan_menu", COLOR_BLUE)])
    return KB(rows)


def clan_confirm_kb(kind, obj_id):
    """کیبورد تأیید عمومی قبیله (اتحاد/انتقال منابع)"""
    return KB([
        [IKB("🏆 تأیید", f"clan_cf_{kind}_{obj_id}", COLOR_GREEN),
         IKB("❌ رد", f"clan_cf_no_{kind}_{obj_id}", COLOR_RED)],
        [IKB("🔙", "clan_menu", COLOR_BLUE)],
    ])


def main_menu_group(is_admin=False, player_level=1):
    return main_menu_pm(is_admin, player_level)


def advanced_menu_kb(player_level=1):
    """منوی پیشرفته - V112: چینش جدید طبق درخواست"""
    rows = []
    # ردیف 1: حیوانات (سطح 4)
    rows.append([IKB("🐾 حیوانات" if player_level >= 4 else "🔒", "pets_menu",
                     COLOR_GREEN if player_level >= 4 else COLOR_RED)])
    # ردیف 2: پیمان (5) + دارایی (7) + بانک (7)
    row2 = []
    row2.append(IKB("🤝 پیمان" if player_level >= 5 else "🔒", "pact_menu",
                    COLOR_BLUE if player_level >= 5 else COLOR_RED))
    row2.append(IKB("💰 دارایی" if player_level >= 7 else "🔒", "resources",
                    COLOR_GREEN if player_level >= 7 else COLOR_RED))
    row2.append(IKB("🏦 بانک" if player_level >= 7 else "🔒", "bank_menu",
                    COLOR_GREEN if player_level >= 7 else COLOR_RED))
    rows.append(row2)
    # ردیف 3: صرافی (8) + قرض (10) + دزدی (11)
    row3 = []
    row3.append(IKB("💱 صرافی" if player_level >= 8 else "🔒", "exchange_menu",
                    COLOR_GREEN if player_level >= 8 else COLOR_RED))
    row3.append(IKB("💵 قرض" if player_level >= 10 else "🔒", "loan_menu",
                    COLOR_YELLOW if player_level >= 10 else COLOR_RED))
    row3.append(IKB("🕵️ دزدی" if player_level >= 11 else "🔒", "steal_menu",
                    COLOR_RED if player_level >= 11 else COLOR_RED))
    rows.append(row3)
    # ردیف 4: ساخت (12) + اجتماعی (15) + تولید مثل (17)
    row4 = []
    row4.append(IKB("🔨 ساخت" if player_level >= 12 else "🔒", "craft_menu",
                    COLOR_YELLOW if player_level >= 12 else COLOR_RED))
    row4.append(IKB("👥 اجتماعی" if player_level >= 15 else "🔒", "social_menu",
                    COLOR_YELLOW if player_level >= 15 else COLOR_RED))
    row4.append(IKB("👶 تولید مثل" if player_level >= 17 else "🔒", "reproduce_menu",
                    COLOR_GREEN if player_level >= 17 else COLOR_RED))
    rows.append(row4)
    # ردیف 5: اهرام (19)
    rows.append([IKB("🔺 اهرام" if player_level >= 19 else "🔒", "pyramids_start",
                     COLOR_YELLOW if player_level >= 19 else COLOR_RED)])
    # V181 (فرمان مالک): موجودیت — «پیشرفته»، از سطح 30 فانی
    # V219: وکیل «قبل و کنارِ موجودیت» + تولیدات «کنار و جلوی وکیل» (فرمانِ مالک)
    rows.append([IKB("⚔️ تولیدات" if player_level >= 27 else "🔒", "prod219_menu",
                     COLOR_GREEN if player_level >= 27 else COLOR_RED),
                 IKB("⚖️ وکیل" if player_level >= 23 else "🔒", "lawyer_menu",
                     COLOR_GREEN if player_level >= 23 else COLOR_RED),
                 IKB("🧬 موجودیت" if player_level >= 30 else "🔒", "entity_race_menu",
                     COLOR_YELLOW if player_level >= 30 else COLOR_RED)])
    rows.append([IKB("🗿 هرمِ کوچک" if player_level >= 24 else "🔒", "pyr219_menu",
                     COLOR_YELLOW if player_level >= 24 else COLOR_RED),
                 IKB("⚔️ فروشگاهِ جنگی" if player_level >= 29 else "🔒", "war219_menu",
                     COLOR_RED if player_level >= 29 else COLOR_RED)])
    rows.append([IKB("🌱 درختِ موجودیت" if player_level >= 33 else "🔒", "etree219_menu",
                     COLOR_GREEN if player_level >= 33 else COLOR_RED),
                 IKB("✈️ گردشگری" if player_level >= 34 else "🔒", "trip219_menu",
                     COLOR_GREEN if player_level >= 34 else COLOR_RED)])
    rows.append([IKB("🔙", "main_menu", COLOR_BLUE)])
    return KB(rows)


# ==================== جایزه - V95 شبکه 3×3 ====================
def rewards_menu_kb(player_level=1):
    """V113: حذف باکس شانسی"""
    rows = []
    # پاداش روزانه - سطح 1 (همیشه)
    rows.append([IKB("🎁 پاداش روزانه", "daily_reward", COLOR_GREEN)])
    # بازی‌ها - سطح 3
    if player_level >= 3:
        rows.append([IKB("🎲 بازی‌ها", "games_menu", COLOR_YELLOW)])
    else:
        rows.append([IKB("🔒", "noop", COLOR_RED)])
    rows.append([IKB("🔙", "main_menu", COLOR_BLUE)])
    return KB(rows)


# ==================== پیمان ====================
def pact_menu_kb():
    return KB([
        [IKB("📋 پیمان‌های فعال من", "pact_list", COLOR_BLUE)],
        [IKB("🔙", "main_menu", COLOR_BLUE)],
    ])


# ==================== اجتماعی - V89 فقط ازدواج و طلاق ====================
def social_menu_kb():
    return KB([
        [IKB("💍 ازدواج", "marry_menu", COLOR_GREEN), IKB("💔 طلاق", "divorce_menu", COLOR_RED)],
        [IKB("👶 فرزندان", "children_menu", COLOR_YELLOW)],  # V214: پنلِ خانواده
        [IKB("🔙", "advanced_menu", COLOR_BLUE)],
    ])


# ==================== دارایی و تبدیل ====================
def assets_menu_kb():
    """V126.1: منوی دارایی - منابع/بانک/صرافی (قبلاً assets_menu_kb تعریف نشده بود و NameError می‌داد)"""
    return KB([
        [IKB("💰 منابع", "resources", COLOR_BLUE),
         IKB("🏦 بانک", "bank_menu", COLOR_BLUE)],
        [IKB("💱 صرافی", "exchange_menu", COLOR_BLUE)],
        [IKB("🔙", "main_menu", COLOR_BLUE)],
    ])


# ==================== بانک ====================
def bank_menu_kb():
    return KB([
        [IKB("💵 سپرده‌گذاری", "bank_deposit_menu", COLOR_GREEN), IKB("📥 برداشت", "bank_withdraw_menu", COLOR_GREEN)],
        [IKB("📋 سپرده‌های من", "bank_list", COLOR_BLUE)],
        [IKB("🔙", "advanced_menu", COLOR_BLUE)],
    ])


def bank_deposit_kb():
    return KB([
        [IKB("1 روز (1.5٪)", "bank_dep_1", COLOR_GREEN),
         IKB("7 روز (2.5٪)", "bank_dep_7", COLOR_GREEN),
         IKB("14 روز (3.5٪)", "bank_dep_14", COLOR_GREEN)],
        [IKB("30 روز (5٪)", "bank_dep_30", COLOR_GREEN)],
        [IKB("🔙", "bank_menu", COLOR_BLUE)],
    ])


# ==================== صرافی ====================
def exchange_menu_kb():
    return KB([
        [IKB("🪙→🌾", "ex_gold_wheat", COLOR_GREEN),
         IKB("🪙→🪨", "ex_gold_stone", COLOR_GREEN),
         IKB("🪙→🪵", "ex_gold_wood", COLOR_GREEN)],
        [IKB("🌾→🪙", "ex_wheat_gold", COLOR_GREEN),
         IKB("🪨→🪙", "ex_stone_gold", COLOR_GREEN),
         IKB("🪵→🪙", "ex_wood_gold", COLOR_GREEN)],
        [IKB("🔙", "advanced_menu", COLOR_BLUE)],
    ])


# ==================== لشکر ====================
def army_menu_kb():
    return KB([
        [IKB("⚔️ لشکرکشی", "army_view", COLOR_RED), IKB("🗼 برج دفاعی", "defense_tower_menu", COLOR_YELLOW)],
        [IKB("📜 راهنمای حمله", "army_attack_help", COLOR_BLUE)],
        [IKB("🔙", "main_menu", COLOR_BLUE)],
    ])


def defense_tower_kb():
    return KB([
        [IKB("🧱 پایه", "defense_upgrade_base", COLOR_YELLOW),
         IKB("🛡️ دیوار", "defense_upgrade_wall", COLOR_YELLOW),
         IKB("🗼 برج", "defense_upgrade_tower", COLOR_YELLOW)],
        [IKB("🔙", "army_menu", COLOR_BLUE)],
    ])


# ==================== ازدواج ====================
def marry_submenu_kb():
    return KB([
        [IKB("💍 ازدواج", "marry_action", COLOR_GREEN), IKB("💔 طلاق", "divorce_menu", COLOR_RED)],
        [IKB("🔙", "social_menu", COLOR_BLUE)],
    ])


# ==================== راهنما - V89 با راهنما و دستورات ====================
def help_submenu_kb():
    return KB([
        [IKB("📜 راهنما", "help", COLOR_BLUE), IKB("📋 دستورات", "commands", COLOR_BLUE)],
        [IKB("📝 نظر دهی", "feedback_submit", COLOR_YELLOW)],
        [IKB("🔙", "main_menu", COLOR_BLUE)],
    ])


def back_button(cb="main_menu"):
    return KB([[IKB("🔙", cb, COLOR_BLUE)]])


# ==================== فروشگاه ====================
def shop_menu_kb():
    return KB([
        [IKB("🛡️ سپرها", "shop_shields", COLOR_GREEN),
         IKB("⚔️ سلاح‌ها", "shop_weapons", COLOR_GREEN),
         IKB("🏰 لشکر", "shop_army", COLOR_GREEN)],
        [IKB("🍖 مواد غذایی لشکر", "shop_food", COLOR_GREEN)],
        # V105: فروشگاه حیوانات و غذای حیوانات
        [IKB("🐾 حیوانات", "shop_pets", COLOR_GREEN),
         IKB("🥩 مواد غذایی حیوانات", "shop_pet_food", COLOR_GREEN)],
        # V117: فروشگاه فرشته‌ها
        [IKB("👼 فرشته‌ها", "shop_angels", COLOR_YELLOW)],
        # V140: بخش «قبیله‌ای» حذف شد — آیتم‌های قبیله فقط در «فروشگاه قبیله» داخل خود قبیله هستند
        [IKB("🔙", "main_menu", COLOR_BLUE)],
    ])


def category_kb(items):
    rows = []
    row = []
    for key, name, price in items:
        row.append(IKB(f"{name} - {price}🪙", f"viewitem_{key}", COLOR_GREEN))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([IKB("🔙", "shop_menu", COLOR_BLUE)])
    return KB(rows)


def build_menu_kb():
    # V218 (فرمان مالک): فقط ایموجی — چهار تا کنار هم، بعد «جمع‌آوریِ همه»، بعد برگشت
    return KB([
        [IKB("🌾", "build_farm", COLOR_YELLOW),
         IKB("🪓", "build_woodshop", COLOR_YELLOW),
         IKB("⛰️", "build_mine", COLOR_YELLOW),
         IKB("💎", "build_goldfactory", COLOR_YELLOW)],
        [IKB("📥 جمع‌آوریِ همه", "collect_all", COLOR_GREEN)],
        [IKB("🔙", "main_menu", COLOR_BLUE)],
    ])


def building_actions_kb(btype):
    return KB([
        [IKB("⬆️ ارتقا", f"upgrade_{btype}", COLOR_GREEN), IKB("📥 جمع‌آوری", f"collect_{btype}", COLOR_GREEN)],
        [IKB("🔙", "build_menu", COLOR_BLUE)],
    ])


def games_menu_kb(player_level=1):
    """V114: چینش جدید بازی‌ها - حذف چرخ شانس، اسب آبی، مار"""
    rows = []
    # ردیف 1: تخم مرغ شانسی | تاس فرعونی
    row1 = []
    if player_level >= 3:
        row1.append(IKB("🥚 تخم مرغ شانسی", "game_egg", COLOR_YELLOW))
        row1.append(IKB("🎲 تاس فرعونی", "game_dice", COLOR_YELLOW))
    else:
        row1.append(IKB("🔒", "noop", COLOR_RED))
        row1.append(IKB("🔒", "noop", COLOR_RED))
    rows.append(row1)
    # ردیف 2: جعبه فرعونی (سطح 4)
    if player_level >= 4:
        rows.append([IKB("🎁 جعبه فرعونی", "game_pharaoh_box", COLOR_GREEN)])
    else:
        rows.append([IKB("🔒", "noop", COLOR_RED)])
    rows.append([IKB("🔙", "rewards_menu", COLOR_BLUE)])
    return KB(rows)


def pharaoh_box_kb(box_id):
    """V114: 9 دکمه شیشه‌ای در شبکه 3×3 برای جعبه فرعونی
    V124-FIX (امنیت): winning_pos دیگر داخل callback_data نیست — جایگاه برنده
    فقط سمت سرور در PHARAOH_BOX_ACTIVE ذخیره میشه وگرنه با کلاینت دستکاری‌شده
    میشد همیشه برد!"""
    rows = []
    for i in range(9):
        if i % 3 == 0:
            rows.append([])
        rows[-1].append(IKB("🎁", f"pbox_{box_id}_{i}"))
    return KB(rows)


def admin_root_kb():
    """V181: پنل ادمین تک‌دنیایی شد (فرمان مالک — موج 30)"""
    return KB([
        [IKB("🏺 پنل ادمین امپراطوری", "admin_mortal", COLOR_YELLOW)],
        [IKB("❌", "main_menu", COLOR_RED)],
    ])


def admin_panel_kb():
    # V138: دکمهٔ «قبیله‌ها» — دسترسی 100٪ فرعون اعظم به همهٔ قبایل
    # (نظارت، 4 اقدام: تذکر/عزل/منصوب‌کردن/انحلال + گزارش مردمی + لغو انتخابات)
    # V143: «🎭 سایه‌ها» (همان /shadow_admin با دکمه) + «📜 دستورات ادمین» (صفر تا صد)
    # V147: این پنل حالا بخش «🏺 دنیای فانی» است + دکمهٔ برگشت به ریشهٔ ادمین
    return KB([
        [IKB("👥 کاربران", "admin_users", COLOR_YELLOW),
         IKB("🎯 XP کاربر", "admin_xp_hint", COLOR_GREEN),
         IKB("💰 منابع", "admin_resources", COLOR_YELLOW),
         IKB("🎮 بازی", "admin_game", COLOR_YELLOW)],
        [IKB("📢 پیام همگانی", "admin_broadcast", COLOR_YELLOW),
         IKB("📝 نظرات", "admin_feedback", COLOR_YELLOW)],
        [IKB("🏛️ قبیله‌ها", "admin_clan_panel", COLOR_BLUE),
         IKB("🏷️ تخفیف", "admin_discount", COLOR_YELLOW),
         IKB("📊 آمار", "admin_stats", COLOR_BLUE)],
        [IKB("🎭 سایه‌ها", "admin_shadow_panel", COLOR_RED),
         IKB("📜 دستورات ادمین", "admin_commands_help", COLOR_BLUE)],
        # V195: خبررسانیِ فرعون‌نشنال + گیفت‌کدِ حرفه‌ای
        [IKB("📰 خبررسانی", "adm_news", COLOR_GREEN),
         IKB("🎁 گیفت‌کد", "adm_gifts", COLOR_YELLOW)],
        # V199 (فرمان مالک): پشتیبانِ دیتابیس — خودکارِ روزانه + دستی
        [IKB("📥 دریافت دیتابیس", "admin_getdb", COLOR_GREEN),
         IKB("👑 ریشهٔ ادمین", "admin_root", COLOR_GREEN)],
        [IKB("❌", "main_menu", COLOR_RED)],
    ])


def admin_league_kb():
    return KB([
        [IKB("🏆 ساخت لیگ", "league_create", COLOR_GREEN), IKB("📋 لیگ‌های فعال", "league_list", COLOR_BLUE)],
        [IKB("🔙", "admin_panel", COLOR_BLUE)],
    ])


def admin_users_kb():
    return KB([
        [IKB("🔄 ریست", "admin_reset", COLOR_RED),
         IKB("⛓️ زندان", "admin_jail", COLOR_RED),
         IKB("❄️ فریز", "admin_freeze", COLOR_RED)],
        [IKB("🔓 آزاد", "admin_unjail", COLOR_GREEN),
         IKB("🚫 مسدودیت", "admin_block", COLOR_RED),
         IKB("📊 مخفی", "admin_hidden_profile", COLOR_BLUE)],
        [IKB("🦠 مریض کن", "admin_make_sick", COLOR_RED),
         IKB("💉 درمان کن", "admin_heal_user", COLOR_GREEN),
         IKB("⭐ XP", "admin_xp", COLOR_YELLOW)],
        [IKB("🔙", "admin_panel", COLOR_BLUE)],
    ])


def admin_users_list_kb(page=0, total_pages=1):
    """صفحه‌بندی لیست کاربران"""
    rows = []
    if page > 0:
        rows.append([IKB("⬅️ قبلی", f"admin_users_page_{page-1}", COLOR_BLUE)])
    if page < total_pages - 1:
        rows.append([IKB("➡️ بعدی", f"admin_users_page_{page+1}", COLOR_BLUE)])
    rows.append([IKB("🔙", "admin_users", COLOR_BLUE)])
    return KB(rows)


def admin_xp_kb():
    return KB([
        [IKB("➕100", "admin_xp_add_100", COLOR_GREEN),
         IKB("➕500", "admin_xp_add_500", COLOR_GREEN),
         IKB("➕1K", "admin_xp_add_1000", COLOR_GREEN)],
        [IKB("➖100", "admin_xp_sub_100", COLOR_RED),
         IKB("➖500", "admin_xp_sub_500", COLOR_RED),
         IKB("➖1K", "admin_xp_sub_1000", COLOR_RED)],
        [IKB("⬆️ سطح+1", "admin_xp_level_up", COLOR_GREEN),
         IKB("⬇️ سطح-1", "admin_xp_level_down", COLOR_RED),
         IKB("🔄 ست سطح", "admin_xp_set_level", COLOR_YELLOW)],
        [IKB("🔙", "admin_users", COLOR_BLUE)],
    ])


def admin_block_kb():
    return KB([
        [IKB("🚫 مسدود کن", "admin_block_on", COLOR_RED),
         IKB("✅ رفع مسدودیت", "admin_block_off", COLOR_GREEN)],
        [IKB("🔙", "admin_users", COLOR_BLUE)],
    ])


def admin_resources_kb():
    return KB([
        [IKB("💰 طلا+", "admin_add_gold", COLOR_GREEN),
         IKB("💸 طلا-", "admin_sub_gold", COLOR_RED),
         IKB("⭐ اعتبار", "admin_set_credit", COLOR_YELLOW)],
        [IKB("🌾 گندم", "admin_add_wheat", COLOR_GREEN),
         IKB("🪨 سنگ", "admin_add_stone", COLOR_GREEN),
         IKB("🪵 چوب", "admin_add_wood", COLOR_GREEN)],
        [IKB("🔙", "admin_panel", COLOR_BLUE)],
    ])


def admin_game_kb():
    return KB([
        [IKB("🌊 سیل نیل", "admin_flood", COLOR_GREEN),
         IKB("🎭 جشنواره", "admin_festival", COLOR_GREEN),
         IKB("💀 آپوفیس", "admin_apophis", COLOR_RED)],
        [IKB("😡 غضب فرعون", "admin_wrath", COLOR_RED)],
        [IKB("🔙", "admin_panel", COLOR_BLUE)],
    ])


def admin_broadcast_kb():
    return KB([
        [IKB("📩 پیویها", "broadcast_pm", COLOR_YELLOW),
         IKB("👥 گپ‌ها", "broadcast_group", COLOR_YELLOW)],
        [IKB("🌐 مشترک", "broadcast_both", COLOR_YELLOW)],
        [IKB("🔙", "admin_panel", COLOR_BLUE)],
    ])


def league_type_kb(name):
    return KB([
        [IKB("⚔️ نبردی", f"league_type_battle_{name}", COLOR_RED),
         IKB("⭐ اعتباری", f"league_type_credit_{name}", COLOR_YELLOW)],
        [IKB("🏗️ ساخت‌وسازی", f"league_type_build_{name}", COLOR_GREEN),
         IKB("💰 سرمایه‌ای", f"league_type_capital_{name}", COLOR_GREEN)],
        [IKB("🔙", "admin_league", COLOR_BLUE)],
    ])


def league_prize_kb(name, ltype):
    return KB([
        [IKB("🎁 تکی", f"league_prize_single_{name}_{ltype}", COLOR_GREEN),
         IKB("📦 ترکیبی", f"league_prize_combo_{name}_{ltype}", COLOR_GREEN)],
        [IKB("🔙", "admin_league", COLOR_BLUE)],
    ])


def league_duration_kb(name, ltype, prize):
    return KB([
        [IKB("1 ساعت", f"league_dur_1_{name}_{ltype}_{prize}", COLOR_YELLOW),
         IKB("3 ساعت", f"league_dur_3_{name}_{ltype}_{prize}", COLOR_YELLOW),
         IKB("6 ساعت", f"league_dur_6_{name}_{ltype}_{prize}", COLOR_YELLOW)],
        [IKB("12 ساعت", f"league_dur_12_{name}_{ltype}_{prize}", COLOR_YELLOW),
         IKB("24 ساعت", f"league_dur_24_{name}_{ltype}_{prize}", COLOR_YELLOW),
         IKB("48 ساعت", f"league_dur_48_{name}_{ltype}_{prize}", COLOR_YELLOW)],
        [IKB("🔙", "admin_league", COLOR_BLUE)],
    ])


def league_confirm_kb(name, ltype, prize, duration):
    return KB([
        [IKB("✅ تأیید و ساخت", f"league_do_create_{name}_{ltype}_{prize}_{duration}", COLOR_GREEN),
         IKB("❌ لغو", "admin_league", COLOR_RED)],
    ])


def league_list_kb(leagues):
    rows = []
    for lg in leagues:
        rows.append([IKB(f"🗑️ حذف: {lg['name']}", f"league_delete_{lg['id']}", COLOR_RED)])
    rows.append([IKB("🔙", "admin_league", COLOR_BLUE)])
    return KB(rows)


def league_join_kb(league_id):
    return KB([
        [IKB("✅ شرکت می‌کنم", f"league_join_{league_id}", COLOR_GREEN)],
        [IKB("🔄 بروز رسانی", f"league_update_{league_id}", COLOR_YELLOW)],
    ])


def broadcast_confirm_kb(target, message):
    return KB([
        [IKB("✅ تأیید و ارسال", f"broadcast_do_{target}", COLOR_GREEN),
         IKB("❌ لغو", "admin_broadcast", COLOR_RED)],
    ])


def admin_amount_kb(prefix):
    return KB([
        [IKB("100", f"{prefix}_100", COLOR_GREEN),
         IKB("500", f"{prefix}_500", COLOR_GREEN),
         IKB("1K", f"{prefix}_1000", COLOR_GREEN)],
        [IKB("5K", f"{prefix}_5000", COLOR_GREEN),
         IKB("10K", f"{prefix}_10000", COLOR_GREEN),
         IKB("100K", f"{prefix}_100000", COLOR_GREEN)],
        [IKB("1M", f"{prefix}_1000000", COLOR_GREEN),
         IKB("10M", f"{prefix}_10000000", COLOR_GREEN),
         IKB("999T", f"{prefix}_999000000000000", COLOR_GREEN)],
        [IKB("🔙", "admin_resources", COLOR_BLUE)],
    ])


def admin_jail_kb():
    return KB([
        [IKB("6 ساعت", "jail_6", COLOR_RED),
         IKB("12 ساعت", "jail_12", COLOR_RED),
         IKB("24 ساعت", "jail_24", COLOR_RED)],
        [IKB("48 ساعت", "jail_48", COLOR_RED),
         IKB("72 ساعت", "jail_72", COLOR_RED)],
        [IKB("🔙", "admin_users", COLOR_BLUE)],
    ])


def admin_freeze_kb():
    return KB([
        [IKB("1 ساعت", "freeze_1", COLOR_RED),
         IKB("3 ساعت", "freeze_3", COLOR_RED),
         IKB("6 ساعت", "freeze_6", COLOR_RED)],
        [IKB("12 ساعت", "freeze_12", COLOR_RED)],
        [IKB("🔙", "admin_users", COLOR_BLUE)],
    ])


def quiz_options_kb(quiz_id, options):
    return KB([
        [IKB(options[0], f"quiz_{quiz_id}_1", COLOR_BLUE),
         IKB(options[1], f"quiz_{quiz_id}_2", COLOR_BLUE)],
        [IKB(options[2], f"quiz_{quiz_id}_3", COLOR_BLUE),
         IKB(options[3], f"quiz_{quiz_id}_4", COLOR_BLUE)],
    ])


def divorce_confirm_kb():
    return KB([
        [IKB("💔 بله، طلاق بگیر", "divorce_confirm", COLOR_RED),
         IKB("❌ خیر", "marry_menu", COLOR_GREEN)],
    ])


# ==================== پزشکی V89 ====================

def medical_menu_kb(player_level=1):
    """منوی پزشکی - V109: سطوح جدید (داروخانه 5، ایمنی 6، مدرک/مطب 8، دستاوردها 10)"""
    rows = []
    # ردیف 1: همیشه باز
    row1 = []
    row1.append(IKB("🏥 بیماری‌های من", "med_my_diseases", COLOR_BLUE))
    row1.append(IKB("🔎 جستجوی دکتر", "med_find_doctor", COLOR_GREEN))
    row1.append(IKB("🏆 رتبه دکترها", "med_top_doctors", COLOR_BLUE))
    rows.append(row1)
    # ردیف 2: بیمه (همیشه) + داروخانه (سطح 5) + ایمنی (سطح 6)
    row2 = []
    row2.append(IKB("🛡️ بیمه", "med_insurance", COLOR_GREEN))
    row2.append(IKB("💊 داروخانه" if player_level >= 5 else "🔒", "med_pharmacy",
                    COLOR_GREEN if player_level >= 5 else COLOR_RED))
    row2.append(IKB("🛡️ ایمنی‌ها" if player_level >= 6 else "🔒", "med_immunity",
                    COLOR_BLUE if player_level >= 6 else COLOR_RED))
    rows.append(row2)
    # ردیف 3: مدرک (8) + مطب (8) + دستاوردها (10)
    row3 = []
    row3.append(IKB("🩺 مدرک" if player_level >= 8 else "🔒", "med_certificate",
                    COLOR_GREEN if player_level >= 8 else COLOR_RED))
    row3.append(IKB("🩺 مطب من" if player_level >= 8 else "🔒", "med_my_clinic",
                    COLOR_GREEN if player_level >= 8 else COLOR_RED))
    row3.append(IKB("🎖️ دستاوردها" if player_level >= 10 else "🔒", "med_achievements",
                    COLOR_BLUE if player_level >= 10 else COLOR_RED))
    rows.append(row3)
    # V203 (فرمان مالک): بخش ژنتیک
    rows.append([IKB("🧬 ژنتیک", "med_genetics", COLOR_GREEN)])
    rows.append([IKB("📜 قوانین پزشکی", "med_rules", COLOR_BLUE)])
    rows.append([IKB("🔙", "main_menu", COLOR_BLUE)])
    return KB(rows)


def _fmt_price_compact(n):
    """V124: نمایش فشرده قیمت برای لیبل دکمه‌ها (8K/31K/450K/1.95M/4.1M)"""
    n = int(n)
    if n >= 1_000_000:
        return f"{n / 1_000_000:g}M"
    if n >= 1_000:
        return f"{n / 1000:g}K"
    return str(n)


def medical_certificate_levels_kb(user_gold=0):
    """V124-FIX: قیمت‌های لیبل از ثابت‌های واقعی میاد؛ قبلاً دکمه‌های 1 و 2 قیمت
    قدیمی 50K/150K نشان میدادند ولی سیستم 8K/31K شارژ می‌کرد (کاربر گیج می‌شد)!"""
    from handlers.medical_db import MEDICAL_CERTIFICATE_LEVELS
    rows = []
    for lvl in sorted(MEDICAL_CERTIFICATE_LEVELS.keys()):
        info = MEDICAL_CERTIFICATE_LEVELS[lvl]
        rows.append([IKB(
            f"{info.get('emoji', '📜')} سطح {lvl} - {_fmt_price_compact(info['price'])}🪙",
            f"med_buy_cert_{lvl}", COLOR_GREEN)])
    rows.append([IKB("🔙", "med_menu", COLOR_BLUE)])
    return KB(rows)


def medical_back_kb(target="med_menu"):
    return KB([[IKB("🔙", target, COLOR_BLUE)]])


def medical_find_doctor_kb():
    return KB([
        [IKB("🔎 جستجوی دکتر فوری", "med_do_search", COLOR_GREEN)],
        [IKB("🔙", "med_menu", COLOR_BLUE)],
    ])


def medical_doctor_actions_kb(treatment_id):
    return KB([
        [IKB("❤ رایگان درمانش کنم", f"med_treat_free_{treatment_id}", COLOR_GREEN)],
        [IKB("💰 با پول درمانش کنم", f"med_treat_paid_{treatment_id}", COLOR_GREEN)],
        [IKB("😶 ولش کنم", f"med_treat_ignore_{treatment_id}", COLOR_RED)],
    ])


def medical_review_kb(treatment_id):
    return KB([
        [IKB("⭐⭐⭐⭐⭐", f"med_review_5_{treatment_id}", COLOR_YELLOW),
         IKB("⭐⭐⭐⭐", f"med_review_4_{treatment_id}", COLOR_YELLOW)],
        [IKB("⭐⭐⭐", f"med_review_3_{treatment_id}", COLOR_YELLOW),
         IKB("⭐⭐", f"med_review_2_{treatment_id}", COLOR_YELLOW)],
        [IKB("⭐", f"med_review_1_{treatment_id}", COLOR_YELLOW)],
        [IKB("🔙", "med_menu", COLOR_BLUE)],
    ])


def medical_insurance_kb():
    """V124-FIX: قیمت بیمه الان از ثابت واقعی میاد (قبلاً هاردکد بود)"""
    from handlers.medical_db import MEDICAL_INSURANCE_COST
    return KB([
        [IKB(f"💊 خرید بیمه ({_fmt_price_compact(MEDICAL_INSURANCE_COST)}🪙 - 30 روز)", "med_buy_insurance", COLOR_GREEN)],
        [IKB("🔙", "med_menu", COLOR_BLUE)],
    ])


def medical_clinic_kb(current_level=1):
    rows = []
    if current_level < 5:
        cost = current_level * 1_000_000
        rows.append([IKB(f"🩺 ارتقای مطب ({cost:,}🪙)", "med_upgrade_clinic", COLOR_GREEN)])
    else:
        rows.append([IKB("✅ مطب در بالاترین سطح است", "noop", COLOR_GRAY)])
    rows.append([IKB("🔙", "med_menu", COLOR_BLUE)])
    return KB(rows)


def medical_pharmacy_kb():
    return KB([
        [IKB("🌿 گیاه ساده - 8K🪙", "med_buy_medicine_herb_basic", COLOR_GREEN),
         IKB("🌱 گیاه پیشرفته - 31K🪙", "med_buy_medicine_herb_advanced", COLOR_GREEN),
         IKB("🧪 اکسیر شفابخش - 110K🪙", "med_buy_medicine_potion_healing", COLOR_GREEN)],
        [IKB("✨ اکسیر الهی - 500K🪙", "med_buy_medicine_elixir_divine", COLOR_GREEN)],
        [IKB("🔙", "med_menu", COLOR_BLUE)],
    ])
