# -*- coding: utf-8 -*-
"""V205: 🌍 رویدادهای فرعونی — هر ماهِ شمسی یک رویدادِ بزرگ

  • چهار رویداد در چرخهٔ ۴ماهه: نیل فرعون، طوفان شنی، جهنم، بهشت
  • «رویداد» (متنی) یا /event → عکسِ سینمایی + جزئیاتِ کامل + دریافتِ هدیهٔ همگانی
  • افکت‌ها در همهٔ مکانیک‌ها: تولیدِ ساختمان‌ها، زمانِ کاشت، قدرتِ نبردِ زیرِ سطحِ ۱۰،
    جایزهٔ روزانه، احتمالِ بیماریِ هفتگی، قیمتِ رندومِ بخشی از فروشگاه (بات + مینی‌اپ)
  • هدیهٔ همگانی: رویدادهای خوب اضافه می‌کنند، رویدادهای بد کم (لازم است کاربر خودش بگیرد)
  • tickِ ۶ساعته: برای رویدادهای خوب هدیه را خودکار می‌ریزد و رسید می‌فرستد؛
    برای رویدادهای بد یادآوریِ می‌فرستد (با دکمهٔ دریافت) — هر دو فقط یک بار در ماه
  • تنظیماتِ کاربر: notif_events / notif_medical / notif_shadows (جدولِ user_settings — مشترک با مینی‌اپ)
"""
import hashlib
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from utils.helpers import to_persian_num, format_big, esc

logger = logging.getLogger("events")

IMG_DIR = Path(__file__).resolve().parent.parent / "miniapp" / "img"
SEP = "⎯" * 22

MONTH_NAMES = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
               "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]

# ─────────────── تقویمِ شمسی (گرگوری ← جلالی، الگوریتمِ استاندارد) ───────────────
def g2j(gy, gm, gd):
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100) + ((gy2 + 399) // 400) + gd + g_d_m[gm - 1]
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


def jalali_now(dt=None):
    dt = dt or datetime.now(timezone.utc) + timedelta(hours=3, minutes=30)  # تهران
    return g2j(dt.year, dt.month, dt.day)


def month_key(dt=None):
    jy, jm, _ = jalali_now(dt)
    return f"{jy}-{jm:02d}"


# ─────────────── تعریفِ رویدادها ───────────────
# افکت‌ها (درصد): prod=تولیدِ ساختمان | plant=زمانِ کاشت (مثبت=بیشتر) | power=قدرتِ نبردِ زیرِ سطحِ ۱۰
# daily=جایزهٔ روزانه | disease=احتمالِ بیماری (مثبت=بیشتر) | shop=قیمتِ فروشگاهِ رندوم (مثبت=گران‌تر)
GIFT_NILE = {"elephant": 5, "soldier": 10, "wolf": 10, "priest": 10,
             "seed_wheat": 5, "seed_grass": 5,
             "gold": 5000, "wheat": 5000, "stone": 5000, "wood": 5000,
             "level_xp": 250, "meat": 100, "chick": 100, "rosary": 100, "sword_count": 25}
GIFT_HELL = {"elephant": 20, "soldier": 100, "wolf": 100, "priest": 100,
             "seed_wheat": 25, "seed_grass": 25,
             "gold": 60000, "wheat": 60000, "stone": 60000, "wood": 60000,
             "level_xp": 500, "meat": 1000, "chick": 1000, "rosary": 1000, "sword_count": 205}
GIFT_PARADISE = {"elephant": 16, "soldier": 33, "wolf": 33, "priest": 33,
                 "seed_wheat": 25, "seed_grass": 25,
                 "gold": 40000, "wheat": 40000, "stone": 40000, "wood": 40000,
                 "level_xp": 650, "meat": 400, "chick": 400, "rosary": 400, "sword_count": 55}

EVENTS = {
    "nile": {
        "key": "nile", "title": "نیل فرعون", "emoji": "🌊", "img": "event_nile.jpg",
        "good": True, "story": "هاپی بزرگ طغیان کرد و خونِ تازه در رگ‌های امپراتوری جاری شد!",
        "effects": {"prod": 3, "plant": -5, "power": 2, "daily": 7, "disease": -20, "shop": -15},
        "gift": {"mode": "add", "items": GIFT_NILE},
    },
    "sandstorm": {
        "key": "sandstorm", "title": "طوفان شنی فرعون", "emoji": "🌪️", "img": "event_sandstorm.jpg",
        "good": False, "story": "شنِ طلایی آسمان را بلعید؛ امپراتوری نفس‌نفس می‌زند...",
        "effects": {"prod": -5, "plant": 7, "power": -3, "daily": -2, "disease": 30, "shop": 25},
        "gift": {"mode": "deduct", "items": GIFT_NILE},
    },
    "hell_event": {
        "key": "hell_event", "title": "جهنم فرعون", "emoji": "🔥", "img": "event_hell.jpg",
        "good": False, "story": "دروازه‌های زیرزمین باز شد و شعله‌ها تا تاج و تخت زدند!",
        "effects": {"prod": -11, "plant": 14, "power": -16, "daily": -20, "disease": 45, "shop": 35},
        "gift": {"mode": "deduct", "items": GIFT_HELL},
    },
    "paradise": {
        "key": "paradise", "title": "بهشت فرعون", "emoji": "🕊️", "img": "event_paradise.jpg",
        "good": True, "story": "رَخِ رَع بر امپراتوری لبخند زد؛ بهشت روی زمین نشست!",
        "effects": {"prod": 14, "plant": -11, "power": 14, "daily": 22, "disease": -40, "shop": -35},
        "gift": {"mode": "add", "items": GIFT_PARADISE},
    },
}

EVENT_CYCLE = ["nile", "sandstorm", "hell_event", "paradise"]  # چرخهٔ ۴ماهه در ۱۲ ماه شمسی


def active_event_key(dt=None):
    _, jm, _ = jalali_now(dt)
    return EVENT_CYCLE[(jm - 1) % 4]


def active_event(dt=None):
    return EVENTS[active_event_key(dt)]


def event_month_name(dt=None):
    jy, jm, jd = jalali_now(dt)
    return f"{MONTH_NAMES[jm - 1]}", jd, (jm - 1) % 4 + 1, jy


# ─────────────── ضرایبِ افکت‌ها (هستهٔ همهٔ مکانیک‌ها) ───────────────
def event_prod_mult():
    """تولیدِ ساختمان‌ها — در db.production_rate اعمال می‌شود (بات + مینی‌اپ)"""
    return 1 + active_event()["effects"]["prod"] / 100.0


def event_plant_mult():
    """ضریبِ ساعتِ کاشت — مثبت=بیشتر"""
    return 1 + active_event()["effects"]["plant"] / 100.0


def event_power_mult(level):
    """قدرتِ نبرد — فقط برای کاربرانِ زیرِ سطحِ ۱۰"""
    if int(level or 1) >= 10:
        return 1.0
    return 1 + active_event()["effects"]["power"] / 100.0


def event_daily_mult():
    return 1 + active_event()["effects"]["daily"] / 100.0


def event_disease_mult():
    return 1 + active_event()["effects"]["disease"] / 100.0


def event_shop_mult(item_key, base_price):
    """قیمتِ فروشگاه — فقط «بعضی از موارد» (رندومِ قطعیِ هر ماه) بر اساسِ هشِ آیتم+ماه
    خروجی: (ضریب، آیا در زیرمجموعهٔ رویداد است)"""
    jy, jm, _ = jalali_now()
    h = int(hashlib.md5(f"{item_key}:{jy}-{jm:02d}".encode()).hexdigest(), 16)
    in_subset = (h % 3 == 0)  # حدودِ یک‌سومِ آیتم‌ها
    return (1 + active_event()["effects"]["shop"] / 100.0, in_subset)


def event_shop_final(item_key, price):
    """قیمتِ نهاییِ آیتم با احتسابِ رویداد — برای db.get_price_with_discount و مینی‌اپ"""
    try:
        m, in_sub = event_shop_mult(item_key, price)
        if in_sub:
            return max(1, int(price * m))
    except Exception:
        pass
    return price


def event_shop_in_effect(item_key):
    try:
        _, in_sub = event_shop_mult(item_key, 0)
        return in_sub
    except Exception:
        return False


# ─────────────── جداولِ رویداد ───────────────
async def ensure_events_tables(db):
    await db.execute(
        "CREATE TABLE IF NOT EXISTS event_gifts ("
        " user_id INTEGER NOT NULL, month_key TEXT NOT NULL,"
        " claimed_at TEXT, mode TEXT, PRIMARY KEY (user_id, month_key))")
    await db.commit()


GIFT_NAMES = {
    "elephant": "🐘 فیل جنگی", "soldier": "🪖 سرباز", "wolf": "🐺 گرک", "priest": "🙏 کاهن",
    "seed_wheat": "🌾 تخم گندم", "seed_grass": "🌱 تخم علف",
    "gold": "🪙 طلا", "wheat": "🌾 گندم", "stone": "🪨 سنگ", "wood": "🪵 چوب",
    "level_xp": "✨ XP", "meat": "🍖 گوشت", "chick": "🐣 جوجه",
    "rosary": "📿 تسبیح", "sword_count": "⚔️ شمشیر",
}
USER_COLS = {"gold", "wheat", "stone", "wood", "sword_count", "level_xp"}
ARMY_KEYS = {"elephant": "elephant", "soldier": "soldier", "wolf": "wolf", "priest": "priest"}
FOOD_KEYS = {"meat", "chick", "rosary"}
SEED_KEYS = {"seed_wheat": "seed_wheat", "seed_grass": "seed_grass"}


async def _apply_gift(db, user_id, items, mode):
    """اعمالِ هدیه/کسری — همهٔ ستون‌ها با MAX(0,..) ضدمنفی"""
    applied = {}
    user_cols = {k: v for k, v in items.items() if k in USER_COLS}
    if user_cols:
        sets, vals = [], []
        for k, amt in user_cols.items():
            if mode == "deduct":
                sets.append(f"{k} = MAX(0, COALESCE({k},0) - ?)")
            else:
                sets.append(f"{k} = COALESCE({k},0) + ?")
            vals.append(int(amt))
        vals.append(int(user_id))
        await db.execute(f"UPDATE users SET {', '.join(sets)} WHERE user_id = ?", tuple(vals))
        applied.update({k: v for k, v in user_cols.items()})
    for key, col in ARMY_KEYS.items():
        if key not in items:
            continue
        amt = int(items[key])
        if mode == "deduct":
            await db.execute(
                "UPDATE army_units SET count = MAX(0, count - ?) WHERE user_id = ? AND unit_type = ?",
                (amt, user_id, col))
        else:
            from db import add_army_units
            await add_army_units(db, user_id, col, amt)
        applied[key] = amt
    for key, col in SEED_KEYS.items():
        if key not in items:
            continue
        amt = int(items[key])
        if mode == "deduct":
            cur = await db.execute(
                f"UPDATE garden SET {col} = MAX(0, COALESCE({col},0) - ?) WHERE user_id = ?",
                (amt, user_id))
        else:
            cur = await db.execute(
                f"UPDATE garden SET {col} = COALESCE({col},0) + ? WHERE user_id = ?",
                (amt, user_id))
            if cur.rowcount == 0:
                try:
                    await db.execute(
                        f"INSERT INTO garden (user_id, {col}) VALUES (?, ?)", (user_id, amt))
                except Exception:
                    pass
        applied[key] = amt
    food_cols = {"meat": "meat", "chick": "chick", "rosary": "rosary"}
    food_items = {k: v for k, v in items.items() if k in FOOD_KEYS}
    if food_items:
        sets, vals = [], []
        for k, amt in food_items.items():
            col = food_cols[k]
            if mode == "deduct":
                sets.append(f"{col} = MAX(0, COALESCE({col},0) - ?)")
            else:
                sets.append(f"{col} = COALESCE({col},0) + ?")
            vals.append(int(amt))
        vals.append(int(user_id))
        cur = await db.execute(f"UPDATE army_food SET {', '.join(sets)} WHERE user_id = ?", tuple(vals))
        if cur.rowcount == 0 and mode == "add":
            try:
                await db.execute(
                    "INSERT INTO army_food (user_id, meat, rosary, chick) VALUES (?,?,?,?)",
                    (user_id,
                     int(food_items.get("meat", 0)), int(food_items.get("rosary", 0)),
                     int(food_items.get("chick", 0))))
            except Exception:
                pass
        applied.update(food_items)
    await db.commit()
    return applied


async def claim_status(db, user_id):
    mk = month_key()
    async with db.execute(
            "SELECT claimed_at, mode FROM event_gifts WHERE user_id = ? AND month_key = ?",
            (user_id, mk)) as cur:
        r = await cur.fetchone()
    return (r is not None), mk, (r[1] if r else None)


async def claim_gift(db, user_id):
    """دریافتِ هدیهٔ همگانیِ ماه — یک بار در ماه؛ خروجی: (ok, already, text_summary)"""
    ev = active_event()
    items = ev["gift"]["items"]
    mode = ev["gift"]["mode"]
    already, mk, _ = await claim_status(db, user_id)
    if already:
        return False, True, ""
    applied = await _apply_gift(db, user_id, items, mode)
    await db.execute(
        "INSERT INTO event_gifts (user_id, month_key, claimed_at, mode) VALUES (?,?,?,?) "
        "ON CONFLICT(user_id, month_key) DO NOTHING",
        (user_id, mk, datetime.now(timezone.utc).isoformat(), mode))
    await db.commit()
    verb = "🎁 اضافه شد" if mode == "add" else "💔 کم شد"
    lines = [f"{GIFT_NAMES.get(k, k)}: {format_big(v) if k == 'gold' else to_persian_num(v)} {verb}"
             for k, v in applied.items()]
    header = ("🎉 <b>هدیهٔ همگانیِ «{t}» {v}!</b>\n".format(
        t=esc(ev["title"]), v="دریافت شد" if mode == "add" else "اعمال شد"))
    return True, False, header + SEP + "\n" + "\n".join(lines)


# ─────────────── متنِ رویداد ───────────────
def _effects_lines(ev):
    e = ev["effects"]
    def s(v, good_word, bad_word, unit="٪"):
        arrow = "⬆️" if v > 0 else "⬇️"
        return f"{arrow} {good_word}: <b>{to_persian_num(abs(v))}{unit}</b>"
    return [
        s(e["prod"], "تولیدِ ساختمان‌ها", ""),
        s(e["plant"], "زمانِ کاشت" if e["plant"] > 0 else "زمانِ کاشت", ""),
        s(e["power"], "قدرتِ نبردِ زیرِ سطحِ ۱۰", ""),
        s(e["daily"], "جایزهٔ روزانه", ""),
        s(e["disease"], "احتمالِ بیماری", ""),
        s(e["shop"], "قیمتِ بخشی از فروشگاه (رندوم)", ""),
    ]


def _gift_lines(ev):
    mode = ev["gift"]["mode"]
    mark = "➕" if mode == "add" else "➖"
    verb = "به تو اضافه می‌شود" if mode == "add" else "از تو کم می‌شود"
    lines = [f"{mark} <b>هدیهٔ همگانی — {verb}:</b>"]
    for k, v in ev["gift"]["items"].items():
        amt = format_big(v) if k == "gold" else to_persian_num(v)
        lines.append(f"   • {GIFT_NAMES.get(k, k)}: <code>{amt}</code>")
    return lines


def event_full_text(db_row=None, user_level=None):
    ev = active_event()
    mname, jd, cyc_i, jy = event_month_name()
    e = ev["effects"]
    header = (
        f"{ev['emoji']} <b>رویدادِ «{esc(ev['title'])}»</b> {ev['emoji']}\n"
        f"📅 ماهِ {mname} {to_persian_num(jy)} — رویدادِ {to_persian_num(cyc_i)} از ۴\n"
        f"{SEP}\n"
        f"📜 {esc(ev['story'])}\n"
        f"{SEP}\n"
        f"⚡ <b>افکت‌هایِ زندهٔ کلِ امپراتوری:</b>\n")
    body = "\n".join("   " + l for l in _effects_lines(ev)) + "\n" + SEP + "\n"
    body += "\n".join(_gift_lines(ev)) + "\n"
    body += SEP + "\n"
    body += (
        "🗓️ <b>چرخهٔ رویدادها:</b> هر ماهِ شمسی یک رویداد: "
        f"{' → '.join(EVENTS[k]['emoji'] + EVENTS[k]['title'] for k in EVENT_CYCLE)} → و دوباره!\n"
        "💬 فقط بنویس: <code>رویداد</code> — همه‌جا با توست 😌")
    return header + body


def event_teaser_text():
    ev = active_event()
    mname, jd, _, jy = event_month_name()
    return (f"{ev['emoji']} <b>رویدادِ ماه: {esc(ev['title'])}</b> — {mname} {to_persian_num(jy)}\n"
            f"📜 {esc(ev['story'])}\n"
            f"👇 جزئیاتِ کامل و هدیهٔ همگانی:")


def event_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📖 جزئیاتِ کامل", callback_data="event_info"),
         InlineKeyboardButton("🎁 هدیهٔ همگانی", callback_data="event_claim")],
        [InlineKeyboardButton("🔄 بروزرسانی", callback_data="event_refresh")],
    ])


def event_info_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎁 دریافتِ هدیهٔ همگانی", callback_data="event_claim")],
        [InlineKeyboardButton("🔙 برگشت", callback_data="event_back")],
    ])


def event_img_path():
    ev = active_event()
    p = IMG_DIR / ev["img"]
    return p if p.exists() else None


# ─────────────── هندلرها ───────────────
def normalize_event_word(t):
    if not t:
        return False
    t = t.replace("\u200c", " ").strip()
    return t == "رویداد" or (t.startswith("رویداد") and len(t) <= 24)


async def maybe_handle_event_word(update: Update, ctx: ContextTypes.DEFAULT_TYPE, text):
    """هوکِ مسیریابِ متن: «رویداد» → عکس + جزئیات — خروجی: True اگر هندل شد"""
    if not normalize_event_word(text):
        return False
    try:
        from db import get_db
        db = await get_db()
        try:
            await ensure_events_tables(db)
        finally:
            await db.close()
    except Exception:
        pass
    img = event_img_path()
    caption = event_teaser_text()
    try:
        if img:
            with open(img, "rb") as fh:
                await update.message.reply_photo(fh, caption=caption, parse_mode="HTML",
                                                 reply_markup=event_kb())
        else:
            await update.message.reply_text(caption, parse_mode="HTML", reply_markup=event_kb())
    except Exception as e:
        logger.error(f"event photo send: {e}")
        await update.message.reply_text(caption, parse_mode="HTML", reply_markup=event_kb())
    return True


async def cmd_event(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ok = await maybe_handle_event_word(update, ctx, "رویداد")
    if not ok:
        await update.message.reply_text("🌍 برای دیدنِ رویداد فقط بنویس: <code>رویداد</code>",
                                        parse_mode="HTML")


async def event_info_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    try:
        await q.edit_message_text(event_full_text(), parse_mode="HTML",
                                  reply_markup=event_info_kb(), disable_web_page_preview=True)
    except Exception:
        await q.message.reply_text(event_full_text(), parse_mode="HTML",
                                   reply_markup=event_info_kb())
    try:
        await q.answer()
    except Exception:
        pass


async def event_back_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    img = event_img_path()
    try:
        if img:
            with open(img, "rb") as fh:
                await q.message.reply_photo(fh, caption=event_teaser_text(), parse_mode="HTML",
                                            reply_markup=event_kb())
        else:
            await q.message.reply_text(event_teaser_text(), parse_mode="HTML",
                                       reply_markup=event_kb())
    except Exception:
        pass
    try:
        await q.answer()
    except Exception:
        pass


async def event_refresh_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await event_back_cb(update, ctx)


async def event_claim_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    from db import get_db
    db = await get_db()
    try:
        await ensure_events_tables(db)
        ok, already, text = await claim_gift(db, q.from_user.id)
    finally:
        await db.close()
    if already:
        await q.answer("🎉 هدیهٔ این ماه را قبلاً گرفته‌ای!", show_alert=True)
        return
    try:
        await q.message.reply_text(text, parse_mode="HTML")
    except Exception:
        pass
    await q.answer("✅ اعمال شد!")


# ─────────────── تنظیماتِ اعلان (مشترک با مینی‌اپ — جدولِ user_settings) ───────────────
NOTIF_KEYS = ("notif_events", "notif_medical", "notif_shadows", "notif_tax", "notif_war")


async def user_notif_on(db, user_id, key):
    try:
        async with db.execute(
                "SELECT value FROM user_settings WHERE user_id = ? AND key = ?",
                (str(user_id), key)) as cur:
            r = await cur.fetchone()
        return (r[0] if r else "on") != "off"
    except Exception:
        return True


# ─────────────── tickِ هدیهٔ همگانی (هر ۶ ساعت — دستهٔ ۳۰۰نفره) ───────────────
async def event_gift_tick(ctx):
    try:
        from db import get_db
        db = await get_db()
        try:
            await ensure_events_tables(db)
            ev = active_event()
            mk = month_key()
            mode = ev["gift"]["mode"]
            week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
            rows = await db.execute(
                "SELECT u.user_id, u.first_name FROM users u WHERE u.is_blocked = 0 AND u.last_active > ? "
                "AND NOT EXISTS (SELECT 1 FROM event_gifts g WHERE g.user_id = u.user_id AND g.month_key = ?) "
                "ORDER BY RANDOM() LIMIT 300", (week_ago, mk)).fetchall()
            sent = 0
            for row in rows:
                uid, fname = row[0], row[1] or "رفیق"
                try:
                    if mode == "add":
                        _, already, text = await claim_gift(db, uid)
                        if already:
                            continue
                        if await user_notif_on(db, uid, "notif_events"):
                            await ctx.bot.send_message(
                                uid, f"👤 {esc(fname)} عزیز!\n\n{text}", parse_mode="HTML")
                        sent += 1
                    else:
                        # رویدادِ بد: فقط یادآوریِ محترمانه — کاربر خودش می‌گیرد
                        if await user_notif_on(db, uid, "notif_events"):
                            await ctx.bot.send_message(
                                uid,
                                f"{ev['emoji']} <b>رویدادِ «{esc(ev['title'])}» فعال است!</b>\n\n"
                                "💔 طبقِ فرمانِ رویداد، هدیهٔ همگانیِ این ماه باید از اموالِ تو کم شود.\n"
                                "⬇️ با یک دکمه انجام می‌شود:",
                                parse_mode="HTML",
                                reply_markup=InlineKeyboardMarkup([[
                                    InlineKeyboardButton("🎁 اعمالِ هدیهٔ ماه",
                                                         callback_data="event_claim")]]))
                            sent += 1
                except Exception:
                    continue
            if sent:
                logger.info(f"event_gift_tick: {sent} user served ({ev['key']})")
        finally:
            await db.close()
    except Exception as e:
        logger.error(f"event_gift_tick: {e}")
