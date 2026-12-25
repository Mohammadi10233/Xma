# -*- coding: utf-8 -*-
"""V180: خانهٔ فرعونی 🏠 — فقط دنیای فانی (فرمان مالک)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
• در سطح ۲ فانی برای همیشه باز می‌شود (بخش «دیگر» منوی فانی)
• ساخت: ۲۵k طلا + ۳۰k گندم + ۵۰k سنگ + ۱۰k چوب
• هر خانه: کد ۸ رقمی عددی + اسم (تغییر اسم = ۵k طلا)
• منو: تغییرات | فروشگاه — داخل خانه | بیرون خانه — اطلاعات | انبار — لیدربورد برترینان
• فروشگاه ۴ بخش: لوازم خانگی / حیوانات خانگی / بیرون خانه / بهداشت — همه با سقف دقیق مالک
• زمین: خانهٔ سطح ۱ = ۲۵۰ متر؛ هر سطح فانی +۵۰ متر؛ خرید زمین اضافه بر اساس متر
• داخل خانه هر ۱۵-۲۵ روز سم‌پاشی می‌خواهد، بیرون خانه هر ۲۰-۳۰ روز؛ وگرنه موذی‌ها می‌آیند
• درخت‌ها هر ۱۰ روز میوه می‌دهند → انبار → فروش یا پذیرایی از مهمان‌ها
• مهمانی: «تشریف به خانه [کد ۸ رقمی]» → قبول میزبان → رسیدن ۳۰-۹۰ دقیقه → ماندن ۶۰ دقیقه
  → پذیرایی (میوه/غذا) → امتیاز ۱ تا ۵ مهمان → دو لیدربورد هفتگی با جوایز
زمان‌بندی همهٔ رویدادها «تنبل» (Lazy) است — چون بات JobQueue ندارد؛ هر دسترسی
وضعیت را از روی timestamp ها به‌روز می‌کند. (الگوی موجود: کول‌داون‌های شکار/گاز)
"""
import json
import logging
import random
import re
from datetime import datetime, timedelta, timezone

from telegram import Update
from telegram.ext import ContextTypes

from db import get_db, get_user, update_user, add_army_units, add_army_food
from handlers.common import safe_edit_send, respond
from utils.helpers import format_big, esc, en_num, cbig
from utils.keyboards import IKB, KB, COLOR_GREEN, COLOR_YELLOW, COLOR_BLUE, COLOR_RED

logger = logging.getLogger(__name__)

PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
now_iso = lambda: datetime.now(timezone.utc).isoformat()

# ────────────────── ثابت‌های فرمان مالک ──────────────────
HOUSE_UNLOCK_LEVEL = 2
BUILD_COST = {"gold": 25_000, "wheat": 30_000, "stone": 50_000, "wood": 10_000}
RENAME_COST = 5_000
BASE_LAND = 250            # سطح ۱ خانه = ۲۵۰ متر زمین
LAND_PER_LEVEL = 50        # هر سطح فانی +۵۰ متر
HOUSE_FOOTPRINT = 60       # خودِ ساختمان روی زمین
LAND_PRICE_M2 = 1_200      # هر متر زمین اضافه
FRUIT_CYCLE_DAYS = 10      # درخت‌ها هر ۱۰ روز میوه می‌دهند
MAX_MISSED_CYCLES = 9      # حداکثر ۹ دوره جمع‌نشده (ضد انفجار انبار)
MEAL_WHEAT = 10_000        # هر ظرف غذا برای مهمان
MEAL_VALUE = 6_000         # ارزش پذیرایی هر ظرف غذا در امتیاز
SPRAY_IN_MIN, SPRAY_IN_MAX = 15, 25   # داخل خانه: هر ۱۵-۲۵ روز
SPRAY_OUT_MIN, SPRAY_OUT_MAX = 20, 30  # بیرون خانه: هر ۲۰-۳۰ روز
VERMIN_BLOCK = 50          # بالای این موذی، مهمان نمی‌آید
PARTY_STAY_MIN = 60        # مهمان ۶۰ دقیقه می‌ماند
ARRIVE_MIN, ARRIVE_MAX = 30, 90       # رسیدن مهمان ۳۰-۹۰ دقیقه
MAX_HOST_ACTIVE = 3        # حداکثر مهمانی فعال همزمانِ یک میزبان
PARTY_TTL_HOURS = 3        # V190: درخواست مهمانی ۳ ساعت اعتبار دارد (فرمان مالک)

# رجیستری آیتم‌ها — sec: in=لوازم، pet=حیوانات، out=بیرون خانه، hy=بهداشت
# cap = سقف دقیق مالک | size = متر زمین (فقط بیرونی‌ها) | beauty = امتیاز زیبایی | yield = محصول دوره‌ای
HOUSE_ITEMS = {
    "carpet":    {"n": "🟥 فرش (هر متر)", "price": 5_000,   "cap": 200, "size": 0, "sec": "in",  "beauty": 8,   "per": "متر"},
    "bed":       {"n": "🛏 تخت",            "price": 50_000,  "cap": 2,   "size": 0, "sec": "in",  "beauty": 40},
    "chair":     {"n": "🪑 صندلی",          "price": 30_000,  "cap": 7,   "size": 0, "sec": "in",  "beauty": 12},
    "flowerpot": {"n": "🪴 گلدان",          "price": 10_000,  "cap": 10,  "size": 0, "sec": "in",  "beauty": 10},
    "candle":    {"n": "🕯 شمع بزرگ",       "price": 1_000,   "cap": 15,  "size": 0, "sec": "in",  "beauty": 6},
    "perfume_oop": {"n": "🧴 عطر طلایی OOP", "price": 125_000, "cap": 5,  "size": 0, "sec": "in",  "beauty": 90},
    "perfume_opp": {"n": "🧴 عطر طلایی OPP", "price": 250_000, "cap": 2,  "size": 0, "sec": "in",  "beauty": 160},
    "blanket":   {"n": "🛌 ملافه/پتوی فرعونی", "price": 60_000, "cap": 25, "size": 0, "sec": "in", "beauty": 20, "guest": True},
    "dog":       {"n": "🐶 سگ خونگی",       "price": 25_000,  "cap": 2,   "size": 0, "sec": "pet", "beauty": 30},
    "cat":       {"n": "🐱 گربهٔ خونگی",    "price": 5_000,   "cap": 2,   "size": 0, "sec": "pet", "beauty": 25},
    "sheep":     {"n": "🐑 گوسفند",         "price": 45_000,  "cap": 18,  "size": 4,  "sec": "pet", "beauty": 15, "yield": ("wool", 4)},
    "cow":       {"n": "🐄 گاو",            "price": 344_000, "cap": 10,  "size": 10, "sec": "pet", "beauty": 20, "yield": ("milk", 5)},
    "cobra":     {"n": "🐍 مار کبری",       "price": 790_000, "cap": 1,   "size": 0,  "sec": "pet", "beauty": 120, "bite": 0.03},
    "scorpion":  {"n": "🦂 عقرب بدون زهر",  "price": 270_000, "cap": 1,   "size": 0,  "sec": "pet", "beauty": 80},
    "palm":      {"n": "🌴 درخت خرما",      "price": 90_000,  "cap": 30,  "size": 9,  "sec": "out", "beauty": 25, "yield": ("date", 8)},
    "olive":     {"n": "🫒 درخت زیتون",     "price": 115_000, "cap": 4,   "size": 7,  "sec": "out", "beauty": 35, "yield": ("olive", 6)},
    "grape":     {"n": "🍇 درخت انگور",     "price": 144_000, "cap": 15,  "size": 6,  "sec": "out", "beauty": 30, "yield": ("grape", 10)},
    "pomegranate": {"n": "🍎 درخت انار",    "price": 199_000, "cap": 15,  "size": 6,  "sec": "out", "beauty": 40, "yield": ("pome", 12)},
    "sprayer":   {"n": "💨 سم‌پاش",         "price": 15_000,  "cap": 10,  "size": 0,  "sec": "hy",  "beauty": 0},
    "disinfectant": {"n": "🧴 ضدعفونی‌کننده", "price": 5_000,  "cap": 30,  "size": 0,  "sec": "hy",  "beauty": 0},
    "roach_killer": {"n": "🪳 سوسک‌کش",      "price": 55_000,  "cap": 20,  "size": 0,  "sec": "hy",  "beauty": 0},
}
SEC_NAMES = {"in": "🛋 لوازم خانگی", "fr": "🌴 میوه", "pet": "🐾 حیوانات خانگی",
             "out": "🌳 بیرون خانه", "hy": "🧼 بهداشت"}
SEC_KEYS = ["in", "fr", "pet", "out", "hy"]
# V190 (فرمان مالک): میوهٔ فروشگاه — مستقیم به انبار می‌رود (پذیرایی از مهمان‌ها)
# قیمت و سقف دقیق فرمان: خرما ۱۲٫۵k — زیتون ۱۶٫۹k — سقف ۲۵ از هر کدام — خرید ۱تایی/۱۰تایی
SHOP_FRUITS = {"date": {"n": "🌴 خرما", "price": 12_500, "cap": 25, "ware": "date"},
               "olive": {"n": "🫒 زیتون", "price": 16_900, "cap": 25, "ware": "olive"}}

# محصولات انبار (میوهٔ درخت‌ها + محصولات حیوانات) — قیمت فروش هر عدد
WARE_ITEMS = {
    "date":  {"n": "🌴 خرما",  "price": 900},
    "olive": {"n": "🫒 زیتون", "price": 1_400},
    "grape": {"n": "🍇 انگور", "price": 1_100},
    "pome":  {"n": "🍎 انار",  "price": 1_800},
    "milk":  {"n": "🥛 شیر",   "price": 800},
    "wool":  {"n": "🧶 پشم",   "price": 1_000},
}

# جوایز هفتگی لیدربورد (فرمان مالک — نفر ۲: ۱۰٪ کمتر، نفر ۳: ۲۵٪ کمتر)
HOME_PRIZE_1 = {"gold": 350_000, "wheat": 750_000, "stone": 345_000,
                "meat": 5_000, "elephant": 10}   # گندم ۴۰۰k + ۳۵۰k طبق فرمان
HOST_PRIZE_1 = {"gold": 250_000, "wheat": 550_000, "stone": 245_000,
                "meat": 4_800, "elephant": 9}    # گندم ۳۰۰k + ۲۵۰k طبق فرمان
RANK_MULT = {1: 1.0, 2: 0.9, 3: 0.75}

# حالت‌های ورودی متنی (تغییر اسم / خرید زمین) — TTL ۱۰ دقیقه
_INPUT = {}


def _inp(uid, mode=None):
    st = _INPUT.get(uid)
    if st and (datetime.now(timezone.utc) - st["ts"]).total_seconds() > 600:
        _INPUT.pop(uid, None)
        st = None
    if mode:
        _INPUT[uid] = {"mode": mode, "ts": datetime.now(timezone.utc)}
    elif st:
        _INPUT.pop(uid, None)
    return st


def _fmt_dur(days):
    d = int(days)
    return f"{en_num(d)} روز" if d else "امروز"


# ────────────────── دیتابیس ──────────────────
async def get_house(db, owner_id):
    async with db.execute("SELECT * FROM houses WHERE owner_id = ?", (owner_id,)) as cur:
        return await cur.fetchone()


async def get_house_by_code(db, code):
    async with db.execute("SELECT * FROM houses WHERE code = ?", (str(code),)) as cur:
        return await cur.fetchone()


def items_of(h):
    try:
        return json.loads(h["items"] or "{}")
    except Exception:
        return {}


def ware_of(h):
    try:
        return json.loads(h["warehouse"] or "{}")
    except Exception:
        return {}


async def save_items(db, house_id, items):
    await db.execute("UPDATE houses SET items = ? WHERE house_id = ?",
                     (json.dumps(items, ensure_ascii=False), house_id))


async def save_ware(db, house_id, ware):
    await db.execute("UPDATE houses SET warehouse = ? WHERE house_id = ?",
                     (json.dumps(ware, ensure_ascii=False), house_id))


def max_land(u, h):
    """سقف زمین: ۲۵۰ + ۵۰×(سطح-۱) + خریداری‌شده"""
    lvl = (u["player_level"] if u and "player_level" in u.keys() else 1) or 1
    return BASE_LAND + LAND_PER_LEVEL * (lvl - 1) + (h["extra_land"] if h else 0)


def used_land(h):
    """زمین مصرف‌شده: ساختمان + هر آیتمِ دارای متراژ (گوسفند/گاو/درخت‌ها)"""
    it = items_of(h)
    used = HOUSE_FOOTPRINT
    for k, cnt in it.items():
        info = HOUSE_ITEMS.get(k)
        if info and info.get("size"):
            used += info["size"] * cnt
    return used


def house_score(h):
    """امتیاز خانه‌داری: زیبایی آیتم‌ها + زمین، ضربدر پاکیزگی"""
    it = items_of(h)
    base = sum(HOUSE_ITEMS[k]["beauty"] * v for k, v in it.items() if k in HOUSE_ITEMS)
    base += (h["extra_land"] + BASE_LAND) * 0.2
    ver = (h["inside_vermin"] or 0) + (h["outside_vermin"] or 0)
    clean = 1.15 if ver == 0 else max(0.3, 1 - ver / 250)
    return round(base * clean, 1)


def vermin_label(v):
    if v <= 0:
        return "✅ تمیز"
    if v < 25:
        return "🟡 کمی مشکوک"
    if v < VERMIN_BLOCK:
        return "🟠 آلوده"
    return "🔴 آلودهٔ سنگین — مهمان نمی‌آید!"


# ────────────────── به‌روزرسانی تنبل موذی‌ها و برداشت ──────────────────
async def house_tick(db, h):
    """موذی‌های سررسیدشده + برداشت میوهٔ دوره‌ای — در هر دسترسی اجرا می‌شود"""
    h = dict(h)  # sqlite3.Row تغییرناپذیر است — نسخهٔ dict برای به‌روزرسانی درون‌تابعی
    now = datetime.now(timezone.utc)
    ch = False
    for side, col in (("inside", "inside_next_spray"), ("outside", "outside_next_spray")):
        due = h[col]
        vcol = f"{side}_vermin"
        if due:
            try:
                due_dt = datetime.fromisoformat(str(due))
                if now >= due_dt:
                    over_days = max(1, (now - due_dt).days)
                    nv = min(100, (h[vcol] or 0) + over_days * 12 + 5)
                    await db.execute(
                        f"UPDATE houses SET {vcol} = ?, {col} = NULL WHERE house_id = ?",
                        (nv, h["house_id"]))
                    h[vcol] = nv
                    h[col] = None
                    ch = True
            except Exception:
                pass
        elif not due:
            # سررسیده از قبل — با هر مراجعه بدتر می‌شود (به مرور زمان)
            if (h[vcol] or 0) > 0 and (h[vcol] or 0) < 100:
                nv = min(100, h[vcol] + 5)
                await db.execute(f"UPDATE houses SET {vcol} = ? WHERE house_id = ?", (nv, h["house_id"]))
                h[vcol] = nv
                ch = True
    # برداشت میوه/محصولات — هر ۱۰ روز
    it = items_of(h)
    yields = {}
    for k, cnt in it.items():
        info = HOUSE_ITEMS.get(k)
        if info and info.get("yield") and cnt:
            wkey, per = info["yield"]
            yields[wkey] = yields.get(wkey, 0) + per * cnt
    if yields:
        last = h["outside_last_harvest"]
        try:
            base = datetime.fromisoformat(str(last)) if last else None
        except Exception:
            base = None
        if base is None:
            base = now
            await db.execute("UPDATE houses SET outside_last_harvest = ? WHERE house_id = ?",
                             (now.isoformat(), h["house_id"]))
            h["outside_last_harvest"] = now.isoformat()
            ch = True
        else:
            days = (now - base).total_seconds() / 86400
            cycles = int(days // FRUIT_CYCLE_DAYS)
            if cycles >= 1:
                cycles = min(cycles, MAX_MISSED_CYCLES)
                ware = ware_of(h)
                for wk, per_cycle in yields.items():
                    ware[wk] = ware.get(wk, 0) + per_cycle * cycles
                nxt = base + timedelta(days=FRUIT_CYCLE_DAYS * cycles)
                await db.execute("UPDATE houses SET warehouse = ?, outside_last_harvest = ? WHERE house_id = ?",
                                 (json.dumps(ware, ensure_ascii=False), nxt.isoformat(), h["house_id"]))
                h["warehouse"] = json.dumps(ware, ensure_ascii=False)
                h["outside_last_harvest"] = nxt.isoformat()
                ch = True
    if ch:
        await db.commit()
        async with db.execute("SELECT * FROM houses WHERE house_id = ?", (h["house_id"],)) as cur:
            h = await cur.fetchone()
    return h


# ────────────────── کیبوردها ──────────────────
def house_menu_kb():
    """منوی دقیق فرمان مالک + ردیف مهمانی"""
    return KB([
        [IKB("⚙️ تغییرات", "house_rename_menu", COLOR_YELLOW),
         IKB("🛒 فروشگاه", "house_shop", COLOR_GREEN)],
        [IKB("🛋 داخل خانه", "house_inside", COLOR_BLUE),
         IKB("🌳 بیرون خانه", "house_outside", COLOR_GREEN)],
        [IKB("📊 اطلاعات", "house_info", COLOR_YELLOW),
         IKB("📦 انبار", "house_ware", COLOR_BLUE)],
        [IKB("🏆 لیدربورد", "house_lb", COLOR_GREEN), IKB("🏘 خانه‌ها", "house_houses", COLOR_BLUE)],
        [IKB("🎉 مهمانی‌ها", "house_parties", COLOR_RED),
         IKB("🔙", "more_menu", COLOR_BLUE)],
    ])


def build_kb():
    return KB([
        [IKB("🏗️ ساخت خانه (۲۵k 💰 + ۳۰k 🌾 + ۵۰k 🪨 + ۱۰k 🪵)", "house_build", COLOR_GREEN)],
        [IKB("🔙", "more_menu", COLOR_BLUE)],
    ])


def house_shop_kb():
    return KB([[IKB(SEC_NAMES[s], f"house_shop_{s}", COLOR_GREEN)] for s in SEC_KEYS]
              + [[IKB("🔙", "house_menu", COLOR_BLUE)]])


def house_shop_sec_kb(sec):
    rows = []
    # V190: میوه — دکمهٔ خرید تکی و ۱۰تایی کنار هم
    if sec == "fr":
        for fk, finfo in SHOP_FRUITS.items():
            rows.append([IKB(f"{finfo['n']} ×۱ — {format_big(finfo['price'])}💰", f"house_buy_f_{fk}", COLOR_GREEN),
                         IKB(f"×۱۰ — {format_big(finfo['price'] * 10)}💰", f"house_buy_f_{fk}_10", COLOR_GREEN)])
        rows.append([IKB("🔙", "house_shop", COLOR_BLUE)])
        return KB(rows)
    for k, info in HOUSE_ITEMS.items():
        if info["sec"] != sec:
            continue
        rows.append([IKB(f"{info['n']} — {format_big(info['price'])}💰 (سقف {en_num(info['cap'])})",
                         f"house_buy_{k}", COLOR_GREEN)])
    rows.append([IKB("🔙", "house_shop", COLOR_BLUE)])
    return KB(rows)


def house_back_kb(to="house_menu"):
    return KB([[IKB("🔙", to, COLOR_BLUE)]])


# ────────────────── صفحه‌های اصلی ──────────────────
async def house_menu(update, ctx):
    user = update.effective_user
    # V180: پرداخت هفتگی جوایز دو لیدربورد — تنبل، در ورودی منو
    try:
        await house_weekly_check(getattr(ctx, "bot", None))
    except Exception:
        pass
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        lvl = (u["player_level"] if u and "player_level" in u.keys() else 1) or 1
        if lvl < HOUSE_UNLOCK_LEVEL:
            await safe_edit_send(update,
                f"🏠 <b>خانهٔ فرعونی</b>\n\n🔒 ای فرعون، درِ خانه تا <b>سطح {en_num(HOUSE_UNLOCK_LEVEL)}</b> فانی بسته است!\n"
                f"الان سطحت: <code>{en_num(lvl)}</code> — با XP پیش برو.",
                KB([[IKB("🔙", "more_menu", COLOR_BLUE)]]))
            return
        h = await get_house(db, user.id)
        if not h:
            await safe_edit_send(update,
                "🏠 <b>خانهٔ فرعونی</b>\n\n"
                "هنوز خانه‌ای نداری! در دوران فراعنه هر خانواده‌ای سهمیه‌ای از نیل دارد...\n\n"
                "🏗️ <b>هزینهٔ ساخت:</b>\n"
                "💰 طلا: <b>۲۵٬۰۰۰</b>\n🌾 گندم: <b>۳۰٬۰۰۰</b>\n🪨 سنگ: <b>۵۰٬۰۰۰</b>\n🪵 چوب: <b>۱۰٬۰۰۰</b>\n\n"
                "✨ بعد از ساخت: کد ۸ رقمی + اسم دلخواه + زمین ۲۵۰ متری (و با هر سطح +۵۰ متر)",
                build_kb())
            return
        h = await house_tick(db, h)
        sc = house_score(h)
        text = (f"🏠 <b>{esc(h['name'])}</b>  <code>#{h['code']}</code>\n\n"
                f"🏅 امتیاز خانه: <b>{en_num(int(sc))}</b> — {vermin_label(h['inside_vermin'])} داخل | "
                f"{vermin_label(h['outside_vermin'])} بیرون\n"
                f"📐 زمین: {en_num(used_land(h))} از {en_num(max_land(u, h))} متر\n\n"
                "یکی از بخش‌ها را انتخاب کن:")
        await safe_edit_send(update, text, house_menu_kb())
    finally:
        await db.close()


async def house_build(update, ctx):
    user = update.effective_user
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        lvl = (u["player_level"] if u and "player_level" in u.keys() else 1) or 1
        if lvl < HOUSE_UNLOCK_LEVEL:
            await safe_edit_send(update, "🔒 <b>خانه از سطح ۲ فانی باز می‌شود!</b>", house_back_kb())
            return
        if await get_house(db, user.id):
            await house_menu(update, ctx)
            return
        RES_FA = {"gold": "💰 طلا", "wheat": "🌾 گندم", "stone": "🪨 سنگ", "wood": "🪵 چوب"}
        for res, cost in BUILD_COST.items():
            if (u[res] or 0) < cost:
                await safe_edit_send(update,
                    f"❌ <b>{RES_FA[res]} کم داری!</b>\nهزینهٔ ساخت: ۲۵k 💰 + ۳۰k 🌾 + ۵۰k 🪨 + ۱۰k 🪵\n"
                    f"موجودی تو: <code>{cbig(u[res])}</code>", house_back_kb())
                return
        for res, cost in BUILD_COST.items():
            await update_user(db, user.id, **{res: u[res] - cost})
        # کد ۸ رقمی یکتا
        while True:
            code = str(random.randint(10_000_000, 99_999_999))
            if not await get_house_by_code(db, code):
                break
        await db.execute(
            "INSERT INTO houses (owner_id, code, name, created_at) VALUES (?, ?, ?, ?)",
            (user.id, code, "خانهٔ فرعونی من", now_iso()))
        await db.commit()
        await safe_edit_send(update,
            f"🎉 <b>خانهٔ تو ساخته شد!</b> 🏠\n\n"
            f"🏷 اسم: <b>خانهٔ فرعونی من</b> (از «تغییرات» عوضش کن — ۵k 💰)\n"
            f"🔢 کد خانه: <code>{code}</code>\n"
            f"📐 زمین: {en_num(BASE_LAND)} متر (با هر سطح فانی +{en_num(LAND_PER_LEVEL)} متر)\n\n"
            "💡 به دوستانت بگو: <code>تشریف به خانه " + code + "</code>\n"
            "📍 از «فروشگاه» تخت و فرش بخر، درخت بکار، حیوان بگیر!",
            house_menu_kb())
    finally:
        await db.close()


async def house_rename_menu(update, ctx):
    user = update.effective_user
    db = await get_db()
    try:
        h = await get_house(db, user.id)
        if not h:
            return await house_menu(update, ctx)
        await safe_edit_send(update,
            f"⚙️ <b>تغییرات خانه</b>\n\n"
            f"🏷 اسم فعلی: <b>{esc(h['name'])}</b>\n"
            f"🔢 کد: <code>{h['code']}</code>\n\n"
            f"✏️ برای تغییر اسم، دکمهٔ زیر را بزن و اسم جدید را بفرست.\n"
            f"💰 هزینه: <b>{cbig(RENAME_COST)} طلا</b>\n\n"
            "🔮 در نسخه‌های بعدی امکانات بیشتری به همین بخش اضافه می‌شود (نقشه، رنگ در، حیاط و...)",
            KB([[IKB("✏️ تغییر اسم (۵k 💰)", "house_rename", COLOR_GREEN)],
                [IKB("🔙", "house_menu", COLOR_BLUE)]]))
    finally:
        await db.close()


async def house_rename(update, ctx):
    user = update.effective_user
    db = await get_db()
    try:
        h = await get_house(db, user.id)
        u = await get_user(db, user.id)
        if not h or (u["gold"] or 0) < RENAME_COST:
            await safe_edit_send(update, "❌ طلا کافی نیست! (۵k 💰)", house_back_kb("house_rename_menu"))
            return
        # V191: کسر طلا فقط هنگام ثبتِ اسمِ معتبر در _text_rename (قبلاً اینجا هم کم می‌شد = دو بار کسر)
        _inp(user.id, "rename")
        await safe_edit_send(update,
            "✏️ <b>اسم جدید خانه را بفرست:</b>\n\n"
            "• بین ۲ تا ۳۲ حرف\n• در پیوی همین چت\n• ۱۰ دقیقه وقت داری",
            house_back_kb("house_rename_menu"))
    finally:
        await db.close()
# ────────────────── فروشگاه ──────────────────
async def house_shop(update, ctx, sec=None):
    user = update.effective_user
    db = await get_db()
    try:
        h = await get_house(db, user.id)
        if not h:
            return await house_menu(update, ctx)
        if not sec:
            await safe_edit_send(update,
                "🛒 <b>فروشگاه خانه</b>\n\nپنج بخش داریم — هر آیتم سقف دقیق دارد:\n"
                "🛋 لوازم خانگی • 🌴 میوه • 🐾 حیوانات خانگی\n🌳 بیرون خانه (درخت‌ها) • 🧼 بهداشت\n\n"
                "💡 میوهٔ فروشگاه (خرما/زیتون) مستقیم به انبار می‌رود — برای پذیرایی از مهمان‌ها!\n"
                "💡 درخت‌ها هر ۱۰ روز میوه می‌دهند → انبار → فروش یا پذیرایی!\n"
                "💡 حیوان‌ها از این به بعد خانه می‌خواهند (گوشت/شیر/پشم می‌دهند)",
                house_shop_kb())
            return
        if sec == "fr":
            ware = ware_of(h)
            lines = []
            for fk, finfo in SHOP_FRUITS.items():
                cnt = ware.get(finfo["ware"], 0)
                lines.append(f"{finfo['n']}: <b>{en_num(cnt)}/{en_num(finfo['cap'])}</b> — {format_big(finfo['price'])}💰")
            text = ("🌴 <b>میوهٔ فروشگاه — پذیرایی از مهمان‌ها</b>\n\n" + "\n".join(lines) +
                    "\n\n🛒 خرید مستقیم به انبار می‌رود؛ هر میوه حداکثر ۲۵ عدد.\n"
                    "برای خرید از دکمه‌های زیر بزن (تکی یا ۱۰تایی):")
            await safe_edit_send(update, text, house_shop_sec_kb("fr"))
            return
        it = items_of(h)
        lines = []
        for k, info in HOUSE_ITEMS.items():
            if info["sec"] != sec:
                continue
            cnt = it.get(k, 0)
            cap_txt = f"{en_num(info['cap'])}{' ' + info['per'] if info.get('per') else ''}"
            lines.append(f"{info['n']}: <b>{en_num(cnt)}/{cap_txt}</b>")
        text = (f"🛒 <b>{SEC_NAMES[sec]}</b>\n\n" + "\n".join(lines) +
                "\n\nبرای خرید، آیتم را از دکمه‌های زیر بزن (هر بار ۱ عدد):")
        await safe_edit_send(update, text, house_shop_sec_kb(sec))
    finally:
        await db.close()


async def house_buy(update, ctx, key):
    user = update.effective_user
    db = await get_db()
    try:
        # V190 (فرمان مالک): میوهٔ فروشگاه — house_buy_f_date[_10] → خرید به انبار
        if key.startswith("f_"):
            fk = key[2:]
            qty = 1
            if fk.endswith("_10"):
                fk = fk[:-3]
                qty = 10
            finfo = SHOP_FRUITS.get(fk)
            h = await get_house(db, user.id)
            if not finfo or not h:
                return
            u = await get_user(db, user.id)
            ware = ware_of(h)
            cur_n = ware.get(finfo["ware"], 0)
            can = finfo["cap"] - cur_n
            if can <= 0:
                await safe_edit_send(update,
                    f"❌ سقف «{esc(finfo['n'])}» پر است! حداکثر {en_num(finfo['cap'])} — اول به مهمان‌ها پذیرایی بده!",
                    house_back_kb("house_shop_fr"))
                return
            if qty > can:
                qty = can  # ×۱۰ ولی سقف پر است → هرچی جا هست
            cost = finfo["price"] * qty
            if (u["gold"] or 0) < cost:
                await safe_edit_send(update,
                    f"❌ طلا کافی نیست!\n{en_num(qty)} {esc(finfo['n'])}: <b>{cbig(cost)} 💰</b> — موجودی تو: {cbig(u['gold'])}",
                    house_back_kb("house_shop_fr"))
                return
            await update_user(db, user.id, gold=u["gold"] - cost)
            ware[finfo["ware"]] = cur_n + qty
            await save_ware(db, h["house_id"], ware)
            await db.commit()
            await safe_edit_send(update,
                f"✅ <b>{en_num(qty)} عدد {esc(finfo['n'])} خریدی!</b>\n"
                f"💰 -{cbig(cost)} طلا | انبار: <b>{en_num(cur_n + qty)}/{en_num(finfo['cap'])}</b>\n"
                "🎉 حالا از 🎉 مهمانی‌ها به مهمان پذیرایی بده!",
                house_back_kb("house_shop_fr"))
            return
        info = HOUSE_ITEMS.get(key)
        h = await get_house(db, user.id)
        if not info or not h:
            return
        u = await get_user(db, user.id)
        it = items_of(h)
        cnt = it.get(key, 0)
        if cnt >= info["cap"]:
            await safe_edit_send(update,
                f"❌ سقف «{esc(info['n'])}» پر است! حداکثر {en_num(info['cap'])}", house_back_kb(f"house_shop_{info['sec']}"))
            return
        if (u["gold"] or 0) < info["price"]:
            await safe_edit_send(update,
                f"❌ طلا کافی نیست!\nقیمت {esc(info['n'])}: <b>{cbig(info['price'])} 💰</b> — موجودی تو: {cbig(u['gold'])}",
                house_back_kb(f"house_shop_{info['sec']}"))
            return
        if info.get("size"):
            u2 = u
            free = max_land(u2, h) - used_land(h)
            if info["size"] > free:
                await safe_edit_send(update,
                    f"📐 <b>جا نیست!</b> {esc(info['n'])} {en_num(info['size'])} متر زمین می‌خواهد.\n"
                    f"آزاد: <b>{en_num(int(free))} متر</b> — از «بیرون خانه → خرید زمین» بیشتر بخر!",
                    house_back_kb(f"house_shop_{info['sec']}"))
                return
        await update_user(db, user.id, gold=u["gold"] - info["price"])
        it[key] = cnt + 1
        await save_items(db, h["house_id"], it)
        await db.commit()
        extra = ""
        if info.get("yield"):
            extra = f"\n🌾 هر ۱۰ روز {en_num(info['yield'][1])} {WARE_ITEMS[info['yield'][0]]['n']} می‌دهد!"
        if info.get("guest"):
            extra = "\n🤭 برای مهمان‌ها هم قابل استفاده است!"
        if key == "cobra":
            extra = "\n⚠️ مواظب باش — گاهی (۳٪) آسیب می‌زند!"
        await safe_edit_send(update,
            f"✅ <b>{esc(info['n'])} خریدی!</b>\n"
            f"💰 -{cbig(info['price'])} طلا | موجودی: <b>{en_num(cnt + 1)}/{en_num(info['cap'])}</b>{extra}",
            house_back_kb(f"house_shop_{info['sec']}"))
    finally:
        await db.close()


# ────────────────── داخل خانه ──────────────────
async def house_inside(update, ctx):
    user = update.effective_user
    db = await get_db()
    try:
        h = await get_house(db, user.id)
        if not h:
            return await house_menu(update, ctx)
        h = await house_tick(db, h)
        it = items_of(h)
        # مار کبری — ۳٪ آسیب (فرمان مالک)
        bite_txt = ""
        if it.get("cobra", 0) >= 1 and random.random() < HOUSE_ITEMS["cobra"]["bite"]:
            u = await get_user(db, user.id)
            dmg = min(int((u["gold"] or 0) * 0.01), 50_000)
            if dmg > 0:
                await update_user(db, user.id, gold=u["gold"] - dmg)
                await db.commit()
                bite_txt = (f"\n\n🐍 <b>مار کبری حمله کرد!</b> دمِ تیزش پایت را زد!\n"
                            f"💰 {cbig(dmg)} طلا برای دواگر خرج شد... حیوان خطرناک است!")
        inv = []
        for k in ("bed", "chair", "carpet", "candle", "flowerpot", "perfume_oop", "perfume_opp", "blanket"):
            if it.get(k):
                inv.append(f"{HOUSE_ITEMS[k]['n']}: <b>{en_num(it[k])}</b>")
        pets = [f"{HOUSE_ITEMS[k]['n']}: <b>{en_num(it[k])}</b>"
                for k in ("dog", "cat", "cobra", "scorpion") if it.get(k)]
        spr = it.get("sprayer", 0)
        dis = it.get("disinfectant", 0)
        rok = it.get("roach_killer", 0)
        due_in = "—" if not h["inside_next_spray"] else _fmt_dur(
            (datetime.fromisoformat(str(h["inside_next_spray"])) - datetime.now(timezone.utc)).days)
        text = (f"🛋 <b>داخل {esc(h['name'])}</b>\n\n"
                f"🧼 وضعیت: <b>{vermin_label(h['inside_vermin'])}</b> (موذی: {en_num(h['inside_vermin'])}/۱۰۰)\n"
                f"💨 سم‌پاشی بعدی: <b>{due_in}</b> — هر ۱۵ تا ۲۵ روز لازم است!\n"
                f"📦 ابزار: سم‌پاش {en_num(spr)} • ضدعفونی {en_num(dis)} • سوسک‌کش {en_num(rok)}\n\n"
                + ("🛋 <b>وسایل چیده‌شده:</b>\n" + "\n".join(inv) + "\n\n" if inv else "")
                + ("🐾 <b>حیوانات داخل:</b>\n" + "\n".join(pets) + "\n\n" if pets else "")
                + "💡 وسایل خریداری‌شده خودکار در جای دلخواه چیده می‌شوند — با خرید بیشتر خانه را تزیین کن!")
        kb_rows = [[IKB("💨 سم‌پاشی داخل (۱ سم‌پاش)", "house_spray_in", COLOR_GREEN)],
                   [IKB("🧴 ضدعفونی (۱ عدد)", "house_disin_in", COLOR_YELLOW),
                    IKB("🪳 سوسک‌کش (۱ عدد)", "house_roach_in", COLOR_YELLOW)],
                   [IKB("🔙", "house_menu", COLOR_BLUE)]]
        await safe_edit_send(update, text + bite_txt, KB(kb_rows))
    finally:
        await db.close()


async def house_spray(update, ctx, side):
    """سم‌پاشی — ۱ سم‌پاش مصرف می‌کند؛ مهلت بعدی تصادفی ۱۵-۲۵ (داخل) یا ۲۰-۳۰ (بیرون) روز"""
    user = update.effective_user
    db = await get_db()
    try:
        h = await get_house(db, user.id)
        if not h:
            return await house_menu(update, ctx)
        it = items_of(h)
        if it.get("sprayer", 0) < 1:
            await safe_edit_send(update,
                "❌ <b>سم‌پاش نداری!</b> از فروشگاه → بهداشت بخر (۱۵k 💰)",
                house_back_kb("house_inside" if side == "inside" else "house_outside"))
            return
        it["sprayer"] -= 1
        days = random.randint(SPRAY_IN_MIN, SPRAY_IN_MAX) if side == "inside" else \
            random.randint(SPRAY_OUT_MIN, SPRAY_OUT_MAX)
        nxt = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
        vcol = f"{side}_vermin"
        await db.execute(
            f"UPDATE houses SET items = ?, {vcol} = 0, {side}_next_spray = ? WHERE house_id = ?",
            (json.dumps(it, ensure_ascii=False), nxt, h["house_id"]))
        await db.commit()
        await safe_edit_send(update,
            f"💨 <b>سم‌پاشی {'داخل خانه' if side == 'inside' else 'حیاط'} انجام شد!</b>\n\n"
            f"☠️ همهٔ موذی‌ها نابود شدند!\n"
            f"📅 سم‌پاشی بعدی: <b>{_fmt_dur(days)} دیگر</b> (بین ۱۵ تا ۲۵ روزهٔ فرمان ملکهٔ نظافت!)"
            if side == "inside" else
            f"💨 <b>سم‌پاشی حیاط انجام شد!</b>\n\n☠️ موذی‌های بیرون نابود شدند!\n📅 بعدی: <b>{_fmt_dur(days)} دیگر</b> (۲۰ تا ۳۰ روز)",
            house_back_kb("house_inside" if side == "inside" else "house_outside"))
    finally:
        await db.close()


async def house_cure(update, ctx, side, tool):
    """ضدعفونی (-۲۵ موذی) یا سوسک‌کش (-۶۰ موذی) — مصرف ۱ عدد"""
    user = update.effective_user
    db = await get_db()
    try:
        h = await get_house(db, user.id)
        if not h:
            return await house_menu(update, ctx)
        it = items_of(h)
        if it.get(tool, 0) < 1:
            await safe_edit_send(update, "❌ این ابزار را نداری! (فروشگاه → بهداشت)", house_back_kb("house_inside"))
            return
        it[tool] -= 1
        cut = 25 if tool == "disinfectant" else 60
        vcol = f"{side}_vermin"
        nv = max(0, (h[vcol] or 0) - cut)
        await db.execute(f"UPDATE houses SET items = ?, {vcol} = ? WHERE house_id = ?",
                         (json.dumps(it, ensure_ascii=False), nv, h["house_id"]))
        await db.commit()
        await safe_edit_send(update,
            f"✅ استفاده شد! موذی: <b>{en_num(nv)}/۱۰۰</b> ({cut} کم شد)\n"
            + ("🧼 هنوز آلوده است — سم‌پاشی کامل کن!" if nv >= VERMIN_BLOCK else "😌 وضعیت بهتر شد!"),
            house_back_kb("house_inside" if side == "inside" else "house_outside"))
    finally:
        await db.close()


# ────────────────── بیرون خانه ──────────────────
async def house_outside(update, ctx):
    user = update.effective_user
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        h = await get_house(db, user.id)
        if not h:
            return await house_menu(update, ctx)
        h = await house_tick(db, h)
        it = items_of(h)
        trees = [f"{HOUSE_ITEMS[k]['n']}: <b>{en_num(it[k])}</b>"
                 for k in ("palm", "olive", "grape", "pomegranate") if it.get(k)]
        animals = [f"{HOUSE_ITEMS[k]['n']}: <b>{en_num(it[k])}</b>"
                   for k in ("sheep", "cow") if it.get(k)]
        ml = max_land(u, h)
        used = used_land(h)
        free = ml - used
        due_out = "—" if not h["outside_next_spray"] else _fmt_dur(
            (datetime.fromisoformat(str(h["outside_next_spray"])) - datetime.now(timezone.utc)).days)
        ware = ware_of(h)
        ware_line = " • ".join(f"{WARE_ITEMS[k]['n']} {en_num(v)}" for k, v in ware.items() if v) or "خالی"
        text = (f"🌳 <b>بیرون {esc(h['name'])}</b>\n\n"
                f"📐 زمین: <b>{en_num(used)}</b> از <b>{en_num(ml)}</b> متر (آزاد: {en_num(int(free))})\n"
                f"🧼 وضعیت حیاط: <b>{vermin_label(h['outside_vermin'])}</b> (موذی: {en_num(h['outside_vermin'])}/۱۰۰)\n"
                f"💨 سم‌پاشی بعدی: <b>{due_out}</b> — هر ۲۰ تا ۳۰ روز!\n\n"
                + ("🌳 <b>درخت‌ها:</b>\n" + "\n".join(trees) + "\n" if trees else "🌴 هنوز درختی نکاشتی!\n")
                + ("\n🐄 <b>حیوانات حیاط:</b>\n" + "\n".join(animals) + "\n" if animals else "")
                + f"\n🌾 برداشت بعدی: هر ۱۰ روز → انبار\n📦 انبار: {ware_line}\n\n"
                "💡 حیوانات از این به بعد خانه می‌خواهند — خریدشان فقط با خانه ممکن است!")
        kb_rows = [[IKB("💨 سم‌پاشی حیاط (۱ سم‌پاش)", "house_spray_out", COLOR_GREEN)],
                   [IKB("🌾 برداشت محصولات", "house_harvest", COLOR_YELLOW),
                    IKB("📐 خرید زمین", "house_land", COLOR_BLUE)],
                   [IKB("🔙", "house_menu", COLOR_BLUE)]]
        await safe_edit_send(update, text, KB(kb_rows))
    finally:
        await db.close()


async def house_harvest(update, ctx):
    """برداشت دستی میوه/محصولات — دوره‌های ۱۰ روزه جمع می‌شوند"""
    user = update.effective_user
    db = await get_db()
    try:
        h = await get_house(db, user.id)
        if not h:
            return await house_menu(update, ctx)
        before = ware_of(h)
        h = await house_tick(db, h)
        after = ware_of(h)
        got = {k: after.get(k, 0) - before.get(k, 0) for k in after}
        got = {k: v for k, v in got.items() if v > 0}
        if got:
            lines = [f"{WARE_ITEMS[k]['n']}: <b>+{en_num(v)}</b>" for k, v in got.items()]
            text = "🌾 <b>برداشت انجام شد!</b>\n\n" + "\n".join(lines) + \
                "\n\n📦 همه به انبار رفت — بفروش یا به مهمان‌ها پذیرایی کن!"
        else:
            days = 10
            if h["outside_last_harvest"]:
                days = max(1, 10 - int((datetime.now(timezone.utc) -
                                        datetime.fromisoformat(str(h["outside_last_harvest"]))).days))
            text = (f"⏳ <b>هنوز موقع برداشت نیست!</b>\n\n"
                    f"درخت‌ها هر ۱۰ روز میوه می‌دهند — حدود <b>{_fmt_dur(days)}</b> دیگر!\n"
                    "(اگر درخت یا حیوانی نداری، از فروشگاه → بیرون خانه بخر)")
        await safe_edit_send(update, text, house_back_kb("house_outside"))
    finally:
        await db.close()


async def house_land(update, ctx):
    user = update.effective_user
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        h = await get_house(db, user.id)
        if not h:
            return await house_menu(update, ctx)
        ml = max_land(u, h)
        free = ml - used_land(h)
        await safe_edit_send(update,
            f"📐 <b>خرید زمین بیشتر</b>\n\n"
            f"🏠 خانهٔ سطح {en_num((u['player_level'] or 1))}: سقف زمین <b>{en_num(ml)} متر</b>\n"
            f"(۲۵۰ پایه + {en_num(LAND_PER_LEVEL)} متر به‌ازای هر سطح + خریداری‌شده: {en_num(h['extra_land'])})\n"
            f"🟢 آزاد: <b>{en_num(int(free))} متر</b>\n\n"
            f"💰 قیمت: <b>{cbig(LAND_PRICE_M2)} طلا هر متر</b>\n\n"
            "✏️ متراژ موردنظر (حداقل ۱۰) را بفرست — مثلاً: <code>100</code>",
            KB([[IKB("✏️ خرید زمین", "house_land_input", COLOR_GREEN)],
                [IKB("🔙", "house_outside", COLOR_BLUE)]]))
    finally:
        await db.close()


async def house_land_input(update, ctx):
    user = update.effective_user
    _inp(user.id, "land")
    await safe_edit_send(update,
        "📐 <b>چند متر زمین می‌خواهی؟</b>\n\nعدد را بفرست (حداقل ۱۰) — هر متر ۱٬۲۰۰ 💰",
        house_back_kb("house_outside"))


# ────────────────── انبار و اطلاعات ──────────────────
async def house_ware(update, ctx):
    user = update.effective_user
    db = await get_db()
    try:
        h = await get_house(db, user.id)
        if not h:
            return await house_menu(update, ctx)
        h = await house_tick(db, h)
        ware = ware_of(h)
        if not any(v for v in ware.values()):
            await safe_edit_send(update,
                "📦 <b>انبار خانه</b>\n\nخالی است!\n\n"
                "🌾 درخت‌ها هر ۱۰ روز میوه می‌دهند و حیوانات شیر/پشم می‌دهند — همه اینجا ذخیره می‌شوند.\n"
                "بعداً می‌توانی بفروشی یا به مهمان‌هایت پذیرایی کنی.",
                house_back_kb("house_menu"))
            return
        rows = []
        lines = []
        for k, v in sorted(ware.items(), key=lambda x: -x[1]):
            if not v:
                continue
            info = WARE_ITEMS[k]
            lines.append(f"{info['n']}: <b>{en_num(v)}</b> — ارزش {cbig(info['price'] * v)} 💰")
            rows.append([IKB(f"💵 فروش همهٔ {info['n']} (+{format_big(info['price'] * v)}💰)",
                             f"house_sell_{k}", COLOR_GREEN)])
        rows.append([IKB("🔙", "house_menu", COLOR_BLUE)])
        await safe_edit_send(update,
            "📦 <b>انبار خانه</b>\n\n" + "\n".join(lines) +
            "\n\n💡 می‌توانی هر کالا را همه‌یکجا بفروشی، یا هنگام مهمانی به مهمان‌ها پذیرایی کنی!", KB(rows))
    finally:
        await db.close()


async def house_sell(update, ctx, key):
    user = update.effective_user
    db = await get_db()
    try:
        info = WARE_ITEMS.get(key)
        h = await get_house(db, user.id)
        if not info or not h:
            return
        ware = ware_of(h)
        qty = ware.get(key, 0)
        if qty <= 0:
            await safe_edit_send(update, "❌ از این کالا در انبار نداری!", house_back_kb("house_ware"))
            return
        gold = info["price"] * qty
        u = await get_user(db, user.id)
        await update_user(db, user.id, gold=u["gold"] + gold)
        ware[key] = 0
        await save_ware(db, h["house_id"], ware)
        await db.commit()
        await safe_edit_send(update,
            f"💵 <b>فروش کامل!</b>\n\n{info['n']} × {en_num(qty)} = <b>+{cbig(gold)} طلا</b>",
            house_back_kb("house_ware"))
    finally:
        await db.close()


async def house_info(update, ctx):
    user = update.effective_user
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        h = await get_house(db, user.id)
        if not h:
            return await house_menu(update, ctx)
        h = await house_tick(db, h)
        it = items_of(h)
        ware = ware_of(h)
        avg = (h["rating_sum"] / h["rating_count"]) if h["rating_count"] else 0
        text = (f"📊 <b>اطلاعات کامل خانه — صفر تا صد</b>\n\n"
                f"🏷 اسم: <b>{esc(h['name'])}</b>\n"
                f"🔢 کد ۸ رقمی: <code>{h['code']}</code> — دعوت: <code>تشریف به خانه {h['code']}</code>\n"
                f"📅 ساخته‌شده: {en_num(h['created_at'][:10])}\n\n"
                f"📐 زمین: {en_num(used_land(h))}/{en_num(max_land(u, h))} متر (پایه ۲۵۰ + ۵۰/سطح + خریدی {en_num(h['extra_land'])})\n"
                f"🏅 امتیاز خانه‌داری: <b>{en_num(int(house_score(h)))}</b> (هفتگی: {en_num(int(h['house_week_score']))})\n"
                f"🤝 امتیاز مهمان‌نوازی: <b>{en_num(int(h['host_week_score']))}</b> (کل: {en_num(int(h['host_total_score']))})\n"
                f"⭐ میانگین رضایت مهمان‌ها: <b>{en_num(round(avg, 1))}</b> از ۵ ({en_num(h['rating_count'])} نظر، {en_num(h['guests_total'])} مهمان)\n\n"
                f"🧼 داخل: {vermin_label(h['inside_vermin'])} ({en_num(h['inside_vermin'])}) — سم‌پاشی هر ۱۵-۲۵ روز\n"
                f"🧼 بیرون: {vermin_label(h['outside_vermin'])} ({en_num(h['outside_vermin'])}) — سم‌پاشی هر ۲۰-۳۰ روز\n"
                f"📦 ابزار: سم‌پاش {en_num(it.get('sprayer', 0))} • ضدعفونی {en_num(it.get('disinfectant', 0))} • سوسک‌کش {en_num(it.get('roach_killer', 0))}\n\n"
                f"🛋 وسایل: {en_num(sum(v for k, v in it.items() if k != 'sprayer' and k != 'disinfectant' and k != 'roach_killer'))} عدد\n"
                f"📦 انبار: {en_num(sum(ware.values()))} کالا — ارزش {cbig(sum(WARE_ITEMS[k]['price'] * v for k, v in ware.items() if k in WARE_ITEMS))} 💰\n\n"
                "🕐 <b>زمان‌ها:</b> رسیدن مهمان ۳۰-۹۰ دقیقه • ماندن ۶۰ دقیقه • میوه هر ۱۰ روز • "
                "اسم جدید ۵k 💰 • زمین ۱٬۲۰۰ 💰/متر • جوایز لیدربورد هر هفته")
        # V190: «اطلاعات پایین» — دکمهٔ همهٔ خانه‌های امپراتوری
        await safe_edit_send(update, text, KB([
            [IKB("🏘 همهٔ خانه‌های امپراتوری", "house_houses", COLOR_BLUE)],
            [IKB("🔙", "house_menu", COLOR_BLUE)]]))
    finally:
        await db.close()
# ────────────────── لیدربورد برترینان + جوایز هفتگی ──────────────────
RES_EMOJI = {"gold": "💰 طلا", "wheat": "🌾 گندم", "stone": "🪨 سنگ", "meat": "🍖 گوشت"}


def _uname(u):
    for k in ("name", "full_name", "username", "first_name"):
        try:
            if u and k in u.keys() and u[k]:
                return str(u[k])
        except Exception:
            pass
    return "فرعون ناشناس"


async def house_weekly_check(bot=None):
    """پرداخت هفتگی جوایز دو لیدربورد — تنبل: در اولین دسترسی هر هفته ISO"""
    db = await get_db()
    try:
        wk = datetime.now(timezone.utc).strftime("%G-W%V")
        async with db.execute("SELECT value FROM house_meta WHERE key = 'payout_week'") as cur:
            row = await cur.fetchone()
        if row and row[0] == wk:
            return
        hosts, homes = [], []
        async with db.execute(
            "SELECT owner_id, name, host_week_score FROM houses WHERE host_week_score > 0 "
            "ORDER BY host_week_score DESC LIMIT 3") as cur:
            hosts = await cur.fetchall()
        async with db.execute(
            "SELECT owner_id, name, house_week_score FROM houses WHERE house_week_score > 0 "
            "ORDER BY house_week_score DESC LIMIT 3") as cur:
            homes = await cur.fetchall()
        if hosts or homes:
            for kind, rank, r in ([("house", i + 1, x) for i, x in enumerate(homes)] +
                                  [("host", i + 1, x) for i, x in enumerate(hosts)]):
                base = HOME_PRIZE_1 if kind == "house" else HOST_PRIZE_1
                m = RANK_MULT[rank]
                u = await get_user(db, r["owner_id"])
                if not u:
                    continue
                prize = []
                for res in ("gold", "wheat", "stone"):
                    amt = int(base[res] * m)
                    await update_user(db, r["owner_id"], **{res: (u[res] or 0) + amt})
                    prize.append(f"{cbig(amt)} {RES_EMOJI[res]}")
                # گوشت در جدول army_food است — نه ستون users
                try:
                    await add_army_food(db, r["owner_id"], "meat", int(base["meat"] * m))
                    prize.append(f"{cbig(int(base['meat'] * m))} {RES_EMOJI['meat']}")
                except Exception:
                    pass
                ep = int(base["elephant"] * m)
                try:
                    await add_army_units(db, r["owner_id"], "elephant", ep)
                    prize.append(f"{en_num(ep)} 🐘 فیل")
                except Exception:
                    pass
                if bot:
                    try:
                        await bot.send_message(
                            r["owner_id"],
                            f"🏆 <b>جایزهٔ هفتگی {'خانه‌داری' if kind == 'house' else 'مهمان‌نوازی'} — "
                            f"رتبهٔ {en_num(rank)}</b>\n🏠 {esc(r['name'])}\n🎁 {' + '.join(prize)}",
                            parse_mode="HTML")
                    except Exception:
                        pass
            await db.execute("UPDATE houses SET house_week_score = 0, host_week_score = 0")
        await db.execute(
            "INSERT INTO house_meta (key, value) VALUES ('payout_week', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (wk,))
        await db.commit()
    except Exception as e:
        logger.error(f"house_weekly_check error: {e}")
    finally:
        await db.close()


async def house_lb(update, ctx):
    await safe_edit_send(update,
        "🏆 <b>لیدربورد برترینان خانه</b>\n\nدو مسابقهٔ هفتگی:\n"
        "🏠 <b>بهترین خانه‌ها</b> — با امتیاز خانه‌داری (زیبایی + پاکیزگی + زمین)\n"
        "🤝 <b>بهترین میزبان‌ها</b> — با امتیاز مهمان‌نوازی (پذیرایی + رضایت مهمان‌ها)\n\n"
        "🎁 جوایز هر هفته (نفر ۱ → ۲: ٪۱۰ کمتر → ۳: ٪۲۵ کمتر):\n"
        "🏠 خانه‌داری: ۳۵۰k 💰 + ۷۵۰k 🌾 + ۳۴۵k 🪨 + ۵k 🍖 + ۱۰ 🐘\n"
        "🤝 مهمان‌نوازی: ۲۵۰k 💰 + ۵۵۰k 🌾 + ۲۴۵k 🪨 + ۴٫۸k 🍖 + ۹ 🐘\n\n"
        "⏰ هر هفته پرداخت می‌شود؛ امتیازها ریست و برندگان پیام خصوصی می‌گیرند!",
        KB([[IKB("🏠 بهترین خانه‌ها", "house_lb_home", COLOR_GREEN)],
            [IKB("🤝 بهترین میزبان‌ها", "house_lb_host", COLOR_YELLOW)],
            [IKB("🔙", "house_menu", COLOR_BLUE)]]))


async def house_lb_home(update, ctx):
    db = await get_db()
    try:
        async with db.execute("SELECT * FROM houses") as cur:
            rows = await cur.fetchall()
        scored = sorted(((r, house_score(r)) for r in rows), key=lambda x: -x[1])[:10]
        if not scored:
            await safe_edit_send(update, "🏠 هنوز خانه‌ای ساخته نشده! اولین باش!", house_back_kb("house_lb"))
            return
        medals = ["🥇", "🥈", "🥉"] + ["🏅"] * 7
        lines = []
        for i, (r, sc) in enumerate(scored):
            lines.append(f"{medals[i]} <b>{esc(r['name'])}</b> <code>#{r['code']}</code> — {en_num(int(sc))} امتیاز")
        await safe_edit_send(update,
            "🏠 <b>بهترین خانه‌های هفته (بر اساس خانه‌داری)</b>\n\n" + "\n".join(lines) +
            "\n\n💡 زیبایی بخر، سم‌پاشی کن، زمین بخر — امتیازت بالا می‌رود!",
            KB([[IKB("🤝 میزبان‌ها", "house_lb_host", COLOR_YELLOW)],
                [IKB("🔙", "house_lb", COLOR_BLUE)]]))
    finally:
        await db.close()


async def house_lb_host(update, ctx):
    db = await get_db()
    try:
        async with db.execute(
            "SELECT * FROM houses WHERE host_total_score > 0 "
            "ORDER BY host_week_score DESC, host_total_score DESC LIMIT 10") as cur:
            rows = await cur.fetchall()
        if not rows:
            await safe_edit_send(update,
                "🤝 هنوز هیچ میزبانی امتیاز نگرفته!\n\nبرای امتیاز: دعوت مهمان بپذیر، میوه و غذا پذیرایی کن، "
                "و بگذار مهمان‌ها به خانه‌ات امتیاز ۱ تا ۵ بدهند!", house_back_kb("house_lb"))
            return
        medals = ["🥇", "🥈", "🥉"] + ["🏅"] * 7
        lines = []
        for i, r in enumerate(rows):
            avg = (r["rating_sum"] / r["rating_count"]) if r["rating_count"] else 0
            lines.append(f"{medals[i]} <b>{esc(r['name'])}</b> — هفته: {en_num(int(r['host_week_score']))} | "
                         f"کل: {en_num(int(r['host_total_score']))} | ⭐ {en_num(round(avg, 1))}")
        await safe_edit_send(update,
            "🤝 <b>بهترین میزبان‌های هفته</b>\n\n" + "\n".join(lines) +
            "\n\n💡 امتیاز هر مهمان: امتیاز رضایت ×۲۵ + ارزش پذیرایی + ۱۰ امتیاز پایه",
            KB([[IKB("🏠 خانه‌ها", "house_lb_home", COLOR_GREEN)],
                [IKB("🔙", "house_lb", COLOR_BLUE)]]))
    finally:
        await db.close()


async def house_party_expiry_tick(bot):
    """V190 (فرمان مالک): هر ۱۰ دقیقه — درخواست‌های ۳ ساعته منقضی + خبر ۱۰۰٪ به مهمان"""
    db = await get_db()
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=PARTY_TTL_HOURS)).isoformat()
        async with db.execute(
            "SELECT * FROM house_parties WHERE status='pending' AND invited_at IS NOT NULL AND invited_at <= ?",
            (cutoff,)) as cur:
            rows = await cur.fetchall()
        for p in rows:
            await db.execute("UPDATE house_parties SET status='expired' WHERE party_id = ?", (p["party_id"],))
        await db.commit()
        sent = 0
        for p in rows:
            try:
                await bot.send_message(p["guest_id"],
                    f"⌛ درخواست مهمانی #{en_num(p['party_id'])} منقضی شد — میزبان تا ۳ ساعت جواب نداد.\n"
                    "دوباره تلاش کن یا خانهٔ دیگری را انتخاب کن!", parse_mode="HTML")
                sent += 1
            except Exception:
                pass
        if rows:
            logger.info(f"party expiry: {len(rows)} منقضی، {sent} پیام رفت")
        return len(rows)
    finally:
        await db.close()


async def house_houses(update, ctx, page=0):
    """V190 (فرمان مالک): همهٔ خانه‌های ساخته‌شده — ۲۵ تای اول با کد و منشن، بقیه «+N»
    مثلاً ۳۰ خانه → ۲۵ تا + «+۵» • ۳۱ خانه → «+۶» (صفحهٔ بعدی با لمس +N)"""
    db = await get_db()
    try:
        per = 25
        async with db.execute("SELECT COUNT(*) c FROM houses") as cur:
            total = (await cur.fetchone())["c"]
        async with db.execute(
            "SELECT house_id, code, name, owner_id FROM houses ORDER BY house_id LIMIT ? OFFSET ?",
            (per + 1, page * per)) as cur:
            rows = await cur.fetchall()
        has_more = len(rows) > per
        rows = rows[:per]
        lines = []
        for i, hr in enumerate(rows, start=page * per + 1):
            ou = await get_user(db, hr["owner_id"])
            nm = esc(_uname(ou))
            lines.append(f"{en_num(i)}. 🏠 {esc(str(hr['name']))} — <code>#{hr['code']}</code> — "
                         f"<a href=\"tg://user?id={hr['owner_id']}\">{nm}</a>")
        remain = max(0, total - (page + 1) * per)
        kb_rows = []
        if has_more and remain > 0:
            kb_rows.append([IKB(f"+{en_num(remain)} خانهٔ دیگر", f"house_houses_{page + 1}", COLOR_YELLOW)])
        kb_rows.append([IKB("🔙", "house_menu", COLOR_BLUE)])
        text = (f"🏘 <b>خانه‌های امپراتوری</b> — کل: <b>{en_num(total)}</b>\n\n"
                + ("\n".join(lines) if lines else "هنوز خانه‌ای ساخته نشده! اولین باش: 🏗️ ساخت خانه")
                + "\n\n💡 روی اسم هر خانه‌دار لمس کن تا چتش باز شود؛ کد خانه را بفرست تا مهمانش شوی.")
        await safe_edit_send(update, text, KB(kb_rows))
    finally:
        await db.close()


# ────────────────── سیستم مهمانی 🎉 ──────────────────
PARTY_ST = {"pending": "⏳ در انتظار پاسخ میزبان", "accepted": "🚶 مهمان در راه است",
            "arrived": "🎉 مهمان در خانه است", "finished": "🏁 مهمانی تمام شد", "expired": "⌛ منقضی — ۳ ساعت بی‌پاسخ",
            "declined": "🚫 رد شد", "cancelled": "↩️ لغو شد"}


async def get_party(db, pid):
    async with db.execute("SELECT * FROM house_parties WHERE party_id = ?", (pid,)) as cur:
        return await cur.fetchone()


def _party_expired(p):
    """V190: آیا درخواستِ در انتظار از ۳ ساعت گذشته؟"""
    try:
        return (datetime.now(timezone.utc) >=
                datetime.fromisoformat(str(p["invited_at"])) + timedelta(hours=PARTY_TTL_HOURS))
    except Exception:
        return False


async def _party_tick(db, p):
    """گذارهای زمانی تنبل: pending→expired (۳ ساعت)، accepted→arrived، arrived→finished
    V192: هر UPDATE همین‌جا commit می‌شود — وگرنه تراکنشِ نوشتاریِ باز می‌ماند و
    مینی‌اپ/پروسهٔ دیگر «database is locked» می‌گیرد (الگوی فیکسِ ensure_user در V191)"""
    now = datetime.now(timezone.utc)
    if p["status"] == "pending" and p["invited_at"] and _party_expired(p):
        try:
            await db.execute("UPDATE house_parties SET status = 'expired' WHERE party_id = ?", (p["party_id"],))
            await db.commit()
            p = await get_party(db, p["party_id"])
        except Exception:
            pass
    if p["status"] == "accepted" and p["arrive_at"]:
        try:
            if now >= datetime.fromisoformat(str(p["arrive_at"])):
                await db.execute("UPDATE house_parties SET status = 'arrived' WHERE party_id = ?", (p["party_id"],))
                await db.commit()
                p = await get_party(db, p["party_id"])
        except Exception:
            pass
    if p["status"] == "arrived" and p["depart_at"]:
        try:
            if now >= datetime.fromisoformat(str(p["depart_at"])):
                await db.execute("UPDATE house_parties SET status = 'finished' WHERE party_id = ?", (p["party_id"],))
                await db.commit()
                p = await get_party(db, p["party_id"])
        except Exception:
            pass
    return p


def _hm(dt):
    return en_num(dt.strftime("%H:%M"))


async def party_invite(update, ctx, code):
    """مهمان: «تشریف به خانه [کد ۸ رقمی]»"""
    user = update.effective_user
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        lvl = (u["player_level"] if u and "player_level" in u.keys() else 1) or 1
        if lvl < HOUSE_UNLOCK_LEVEL:
            await respond(update, ctx, "🔒 خانه از سطح ۲ فانی باز می‌شود!")
            return
        target = await get_house_by_code(db, code)
        if not target:
            await respond(update, ctx, "❌ خانه‌ای با این کد پیدا نشد! کد ۸ رقمی را درست بفرست.")
            return
        if target["owner_id"] == user.id:
            await respond(update, ctx, "😄 خودت را به خانهٔ خودت دعوت نکن!")
            return
        async with db.execute(
            "SELECT COUNT(*) c FROM house_parties WHERE guest_id = ? AND status IN ('pending','accepted','arrived')",
            (user.id,)) as cur:
            if (await cur.fetchone())["c"] > 0:
                await respond(update, ctx, "⚠️ یک مهمانی فعال داری! اول همان را تمام کن (از 🎉 مهمانی‌ها).")
                return
        async with db.execute(
            "SELECT COUNT(*) c FROM house_parties WHERE guest_id = ? AND status = 'finished' AND rating IS NULL",
            (user.id,)) as cur:
            if (await cur.fetchone())["c"] > 0:
                await respond(update, ctx, "⭐ اول به مهمانی قبلی‌ات امتیاز بده (از 🎉 مهمانی‌ها)!")
                return
        async with db.execute(
            "SELECT COUNT(*) c FROM house_parties WHERE host_id = ? AND status IN ('pending','accepted','arrived')",
            (target["owner_id"],)) as cur:
            if (await cur.fetchone())["c"] >= MAX_HOST_ACTIVE:
                await respond(update, ctx, "🏠 خانهٔ میزبان شلوغ است (۳ مهمانی فعال)! بعداً دوباره برو.")
                return
        if (target["inside_vermin"] or 0) >= VERMIN_BLOCK or (target["outside_vermin"] or 0) >= VERMIN_BLOCK:
            await respond(update, ctx,
                "🪳 <b>مهمان‌ها به خانهٔ موذی نمی‌آیند!</b>\nمیزبان باید اول خانه را سم‌پاشی کند!",
                parse_mode="HTML")
            return
        async with db.execute(
            "SELECT COUNT(*) c FROM house_parties WHERE guest_id = ? AND host_id = ? AND status IN ('pending','accepted','arrived')",
            (user.id, target["owner_id"])) as cur:
            if (await cur.fetchone())["c"] > 0:
                await respond(update, ctx, "⏳ دعوت قبلی تو هنوز باز است!")
                return
        host = await get_user(db, target["owner_id"])
        async with db.execute(
            "INSERT INTO house_parties (house_id, host_id, guest_id, status, invited_at) VALUES (?, ?, ?, 'pending', ?)",
            (target["house_id"], target["owner_id"], user.id, now_iso())) as cur:
            party_id = cur.lastrowid
        await db.commit()
        # V190 (فرمان مالک): دکمهٔ قبول/رد مستقیم در پیوی میزبان + اعتبار ۳ ساعت
        # V191: دکمه‌ها به party_id گره می‌خورند (نه house_id) تا با دو درخواستِ هم‌زمان، درخواست اشتباه قبول/رد نشود
        kb_host = KB([[IKB("✅ قبول می‌کنم", f"house_pkp_{party_id}", COLOR_GREEN),
                       IKB("❌ رد", f"house_pjp_{party_id}", COLOR_RED)]])
        host_ok = True
        try:
            await ctx.bot.send_message(target["owner_id"],
                f"🔔 <b>درخواست مهمانی!</b>\n\n"
                f"👤 {esc(_uname(u))} می‌خواهد به خانهٔ تو بیاید:\n"
                f"🏠 {esc(target['name'])} <code>#{target['code']}</code>\n\n"
                f"⌛ این درخواست <b>۳ ساعت</b> اعتبار دارد — از دکمه‌های زیر قبول/رد کن:",
                reply_markup=kb_host, parse_mode="HTML")
        except Exception:
            host_ok = False
        if host_ok:
            await respond(update, ctx,
                f"📨 <b>درخواستت رفت دست میزبان!</b>\n\n"
                f"🏠 {esc(target['name'])} <code>#{target['code']}</code>\n"
                f"⌛ تا <b>۳ ساعت</b> اعتبار دارد — جوابش ۱۰۰٪ همین‌جا به تو پیام می‌شود.\n"
                f"✋ می‌توانی از 🎉 مهمانی‌ها لغو کنی.", is_important=True)
        else:
            await db.execute(
                "UPDATE house_parties SET status='cancelled' WHERE party_id = ?", (party_id,))
            await db.commit()
            await respond(update, ctx,
                "⚠️ <b>پیام به میزبان نرسید!</b>\n"
                "میزبان هنوز ربات را استارت نکرده (پیوی‌اش بسته است). درخواستت لغو شد — بعداً دوباره تلاش کن.",
                is_important=True)
    finally:
        await db.close()


async def _host_pending_party(db, host_id, ref, by_party):
    """V191: درخواستِ در انتظارِ میزبان — by_party=True: ref = party_id (دکمهٔ تازهٔ house_pkp_N)؛
    by_party=False: ref = house_id (دکمهٔ قدیمیِ house_pk_N که پیش‌تر در پیوی میزبان‌ها فرستاده شده)"""
    try:
        ref = int(ref)
    except (TypeError, ValueError):
        return None
    if by_party:
        async with db.execute(
            "SELECT * FROM house_parties WHERE party_id = ? AND host_id = ? AND status = 'pending'",
            (ref, host_id)) as cur:
            return await cur.fetchone()
    async with db.execute(
        "SELECT * FROM house_parties WHERE host_id = ? AND house_id = ? AND status = 'pending' "
        "ORDER BY party_id DESC LIMIT 1", (host_id, ref)) as cur:
        return await cur.fetchone()


async def party_accept(update, ctx, pid, by_party=True):
    """قبول دعوت توسط میزبان — pid = party_id (دکمهٔ تازه) یا house_id (دکمهٔ قدیمی)"""
    user = update.effective_user
    db = await get_db()
    try:
        p = await _host_pending_party(db, user.id, pid, by_party)
        if not p:
            await safe_edit_send(update, "⏳ این درخواست دیگر معتبر نیست.", house_back_kb("house_parties"))
            return
        if _party_expired(p):
            await db.execute("UPDATE house_parties SET status='expired' WHERE party_id = ?", (p["party_id"],))
            await db.commit()
            await safe_edit_send(update, "⌛ این درخواست منقضی شد (۳ ساعت گذشت).", house_back_kb("house_parties"))
            return
        mins = random.randint(ARRIVE_MIN, ARRIVE_MAX)
        arrive = datetime.now(timezone.utc) + timedelta(minutes=mins)
        depart = arrive + timedelta(minutes=PARTY_STAY_MIN)
        await db.execute(
            "UPDATE house_parties SET status = 'accepted', accepted_at = ?, arrive_at = ?, depart_at = ? WHERE party_id = ?",
            (now_iso(), arrive.isoformat(), depart.isoformat(), p["party_id"]))
        await db.commit()
        # V191: اول خبر به مهمان می‌رود، بعد متنِ میزبان با نتیجهٔ واقعی ساخته می‌شود
        try:
            await ctx.bot.send_message(p["guest_id"],
                f"🚶 <b>دعوتت قبول شد!</b> در راه خانهٔ میزبان هستی...\n"
                f"⏰ حدود {en_num(mins)} دقیقه دیگر می‌رسی و ۶۰ دقیقه می‌مانی.\n"
                "نتایج را از 🏠 خانه → 🎉 مهمانی‌ها دنبال کن!", parse_mode="HTML")
            guest_note = "✅ خبر قبولی ۱۰۰٪ به مهمان رفت!"
        except Exception:
            guest_note = "⚠️ پیام به مهمان نرسید (ربات را استارت نکرده)."
        gu = await get_user(db, p["guest_id"])
        await safe_edit_send(update,
            f"✅ <b>قبول کردی!</b> {esc(_uname(gu)) if gu else 'مهمان'} در راه خانه است... 🚶\n\n"
            f"⏰ حدود <b>{en_num(mins)} دقیقه دیگر</b> (ساعت {_hm(arrive)}) می‌رسد\n"
            f"🏁 تا ساعت {_hm(depart)} مهمان توست (۶۰ دقیقه)\n\n"
            "🍉 برای پذیرایی: میوهٔ انبار یا غذا (۱۰k 🌾 هر ظرف) — از 🎉 مهمانی‌ها\n\n" + guest_note,
            house_back_kb("house_parties"))
    finally:
        await db.close()


async def party_decline(update, ctx, pid, by_party=True):
    user = update.effective_user
    db = await get_db()
    try:
        p = await _host_pending_party(db, user.id, pid, by_party)
        if not p:
            await safe_edit_send(update, "⏳ این درخواست دیگر معتبر نیست.", house_back_kb("house_parties"))
            return
        if _party_expired(p):
            await db.execute("UPDATE house_parties SET status='expired' WHERE party_id = ?", (p["party_id"],))
            await db.commit()
            await safe_edit_send(update, "⌛ این درخواست منقضی شد (۳ ساعت گذشت).", house_back_kb("house_parties"))
            return
        await db.execute("UPDATE house_parties SET status = 'declined' WHERE party_id = ?", (p["party_id"],))
        await db.commit()
        note = "✅ خبر ردشدن ۱۰۰٪ به مهمان رفت."
        try:
            await ctx.bot.send_message(p["guest_id"], "🚫 میزبان دعوت تو را رد کرد.")
        except Exception:
            note = "⚠️ پیام به مهمان نرسید (ربات را استارت نکرده)."
        await safe_edit_send(update, "🚫 رد کردی. " + note, house_back_kb("house_parties"))
    finally:
        await db.close()


async def party_cancel(update, ctx, pid):
    user = update.effective_user
    db = await get_db()
    try:
        p = await get_party(db, pid)
        if not p or p["guest_id"] != user.id or p["status"] not in ("pending", "accepted"):
            await _party_stale(update, pid)
            return
        await db.execute("UPDATE house_parties SET status = 'cancelled' WHERE party_id = ?", (pid,))
        await db.commit()
        await safe_edit_send(update, "↩️ دعوت را لغو کردی.", house_back_kb("house_parties"))
        try:
            await ctx.bot.send_message(p["host_id"], "↩️ مهمان دعوتش را لغو کرد.")
        except Exception:
            pass
    finally:
        await db.close()


async def house_parties(update, ctx):
    """نمای مهمانی‌ها: میزبان + مهمان + امتیازدهی"""
    user = update.effective_user
    db = await get_db()
    try:
        rows = []
        async with db.execute(
            "SELECT * FROM house_parties WHERE (host_id = ? OR guest_id = ?) AND status IN ('pending','accepted','arrived') "
            "ORDER BY party_id DESC LIMIT 10", (user.id, user.id)) as cur:
            rows = await cur.fetchall()
        for i, p in enumerate(rows):
            rows[i] = await _party_tick(db, p)
        unrated = []
        async with db.execute(
            "SELECT * FROM house_parties WHERE guest_id = ? AND status = 'finished' AND rating IS NULL "
            "ORDER BY party_id DESC LIMIT 5", (user.id,)) as cur:
            unrated = await cur.fetchall()
        lines, kb_rows = [], []
        for p in rows:
            role = "🤝 میزبان" if p["host_id"] == user.id else "👣 مهمان"
            other = p["guest_id"] if p["host_id"] == user.id else p["host_id"]
            ou = await get_user(db, other)
            extra = ""
            if p["status"] == "accepted" and p["arrive_at"]:
                left = (datetime.fromisoformat(str(p["arrive_at"])) - datetime.now(timezone.utc))
                extra = f" — رسیدن ~{en_num(max(1, int(left.total_seconds() // 60)))} دقیقه دیگر"
            elif p["status"] == "arrived" and p["depart_at"]:
                left = (datetime.fromisoformat(str(p["depart_at"])) - datetime.now(timezone.utc))
                extra = f" — {en_num(max(1, int(left.total_seconds() // 60)))} دقیقه مانده"
            lines.append(f"{role}: {esc(_uname(ou))} — {PARTY_ST[p['status']]}{extra}")
            kb_rows.append([IKB(f"مشاهدهٔ مهمانی #{en_num(p['party_id'])}", f"house_party_{p['party_id']}", COLOR_YELLOW)])
        rate_rows = []
        for p in unrated:
            lines.append(f"⭐ امتیازدهی: مهمانی #{en_num(p['party_id'])} — به میزبان چقدر امتیاز می‌دهی؟")
            rate_rows.append([IKB(f"{en_num(n)}⭐", f"house_rate_{p['party_id']}_{n}",
                                  COLOR_GREEN if n >= 4 else (COLOR_YELLOW if n == 3 else COLOR_RED)) for n in (1, 2, 3, 4, 5)])
        kb_rows.extend(rate_rows)
        kb_rows.append([IKB("🔙", "house_menu", COLOR_BLUE)])
        text = ("🎉 <b>مهمانی‌های خانه</b>\n\n"
                "👤 برای دعوت: <code>تشریف به خانه [کد ۸ رقمی]</code> را بفرست\n"
                "🤝 برای پذیرایی، مهمانی فعال را باز کن\n\n" + ("\n".join(lines) if lines else "فعلاً مهمانی‌ای نداری."))
        await safe_edit_send(update, text, KB(kb_rows) if len(kb_rows) > 1 else house_back_kb("house_menu"))
    finally:
        await db.close()



async def _party_stale(update, pid):
    """V191: دکمهٔ مهمانیِ که دیگر معتبر نیست — به‌جای سکوت، پیام واضح"""
    await safe_edit_send(update, f"⏳ مهمانی #{en_num(pid)} دیگر فعال نیست (تمام/لغو/منقضی شده).",
                         house_back_kb("house_parties"))

async def party_view(update, ctx, pid):
    user = update.effective_user
    db = await get_db()
    try:
        p = await get_party(db, pid)
        if not p or user.id not in (p["host_id"], p["guest_id"]):
            await _party_stale(update, pid)
            return
        p = await _party_tick(db, p)
        served = json.loads(p["served"] or "{}")
        served_txt = " • ".join(f"{WARE_ITEMS[k]['n']} ×{en_num(v)}" for k, v in served.items() if v and k in WARE_ITEMS)
        if served.get("meal"):
            served_txt = (served_txt + " • " if served_txt else "") + f"🍚 غذا ×{en_num(served['meal'])}"
        served_txt = served_txt or "هنوز چیزی سرو نشده"
        if p["status"] == "arrived":
            kb_rows = []
            if p["host_id"] == user.id:
                h = await get_house(db, p["host_id"])
                ware = ware_of(h) if h else {}
                frow = [IKB(f"{WARE_ITEMS[k]['n']} ×{en_num(v)}", f"house_servef_{pid}_{k}", COLOR_GREEN)
                        for k, v in sorted(ware.items(), key=lambda x: -x[1])[:3] if v > 0]
                if frow:
                    kb_rows.append(frow)
                kb_rows.append([IKB("🍚 غذا (۱۰k 🌾)", f"house_serveg_{pid}", COLOR_YELLOW)])
                kb_rows.append([IKB("🏁 پایان مهمانی", f"house_pfin_{pid}", COLOR_RED)])
            kb_rows.append([IKB("🔙", "house_parties", COLOR_BLUE)])
            text = (f"🎉 <b>مهمانی #{en_num(pid)} — مهمان در خانه است!</b>\n\n"
                    f"🍽 پذیرایی‌شده: {served_txt}\n"
                    f"💰 ارزش پذیرایی: {cbig(int(p['served_value']))}\n\n"
                    "💡 هر میوه/غذا که سرو کنی، ارزش پذیرایی و امتیاز میزبانت بالا می‌رود!\n"
                    "⭐ در پایان، مهمان از ۱ تا ۵ امتیاز می‌دهد.")
            await safe_edit_send(update, text, KB(kb_rows))
        elif p["status"] in ("pending", "accepted"):
            extra = ""
            if p["status"] == "accepted" and p["arrive_at"]:
                mins = max(1, int((datetime.fromisoformat(str(p["arrive_at"])) -
                                   datetime.now(timezone.utc)).total_seconds() // 60))
                extra = f"\n⏰ مهمان حدود {en_num(mins)} دقیقه دیگر می‌رسد."
            kb_rows = []
            if p["guest_id"] == user.id and p["status"] in ("pending", "accepted"):
                kb_rows.append([IKB("↩️ لغو دعوت", f"house_pc_{pid}", COLOR_RED)])
            # V190: میزبان حتی از لیست هم می‌تواند قبول/رد کند (اگر پیوی میزبان گم شده)
            if p["host_id"] == user.id and p["status"] == "pending":
                kb_rows.append([IKB("✅ قبول می‌کنم", f"house_pkp_{p['party_id']}", COLOR_GREEN),
                                IKB("❌ رد", f"house_pjp_{p['party_id']}", COLOR_RED)])
            kb_rows.append([IKB("🔙", "house_parties", COLOR_BLUE)])
            await safe_edit_send(update,
                f"🎉 <b>مهمانی #{en_num(pid)}</b>\n\nوضعیت: {PARTY_ST[p['status']]}{extra}\n"
                "⌛ درخواست ۳ ساعت اعتبار دارد", KB(kb_rows))
        else:
            await safe_edit_send(update,
                f"🎉 <b>مهمانی #{en_num(pid)}</b>\n\nوضعیت: {PARTY_ST[p['status']]}\n"
                f"🍽 پذیرایی‌شده: {served_txt}\n⭐ امتیاز: {en_num(p['rating']) if p['rating'] else 'ثبت نشده'}",
                house_back_kb("house_parties"))
    finally:
        await db.close()


async def party_serve_fruit(update, ctx, pid, key):
    user = update.effective_user
    db = await get_db()
    try:
        info = WARE_ITEMS.get(key)
        p = await get_party(db, pid)
        if not info or not p or p["status"] != "arrived":
            await _party_stale(update, pid)
            return
        if p["host_id"] != user.id:
            await safe_edit_send(update, "⛔ پذیرایی کارِ میزبان است — تو مهمان این مهمانی هستی.",
                                 house_back_kb("house_parties"))
            return
        h = await get_house(db, user.id)
        ware = ware_of(h)
        if ware.get(key, 0) < 1:
            await safe_edit_send(update, "❌ انبار خالی است! از بیرون خانه برداشت کن.",
                                 house_back_kb(f"house_party_{pid}"))
            return
        ware[key] -= 1
        await save_ware(db, h["house_id"], ware)
        served = json.loads(p["served"] or "{}")
        served[key] = served.get(key, 0) + 1
        sv = p["served_value"] + info["price"]
        await db.execute("UPDATE house_parties SET served = ?, served_value = ? WHERE party_id = ?",
                         (json.dumps(served, ensure_ascii=False), sv, pid))
        await db.commit()
        await safe_edit_send(update,
            f"🍽 <b>{info['n']} سرو شد!</b>\n\n"
            f"😋 مهمان مشغول خوردن است — میوه‌ها در طول مهمانی به مرور خورده می‌شوند (~۵ دقیقه هر بشقاب)\n"
            f"💰 ارزش کل پذیرایی: <b>{cbig(int(sv))}</b>\n"
            f"📦 انبار {info['n']}: {en_num(ware[key])}",
            house_back_kb(f"house_party_{pid}"))
    finally:
        await db.close()


async def party_serve_meal(update, ctx, pid):
    user = update.effective_user
    db = await get_db()
    try:
        p = await get_party(db, pid)
        if not p or p["status"] != "arrived":
            await _party_stale(update, pid)
            return
        if p["host_id"] != user.id:
            await safe_edit_send(update, "⛔ پذیرایی کارِ میزبان است — تو مهمان این مهمانی هستی.",
                                 house_back_kb("house_parties"))
            return
        u = await get_user(db, user.id)
        if (u["wheat"] or 0) < MEAL_WHEAT:
            await safe_edit_send(update, f"❌ گندم کافی نیست! هر ظرف غذا {cbig(MEAL_WHEAT)} 🌾 است.",
                                 house_back_kb(f"house_party_{pid}"))
            return
        await update_user(db, user.id, wheat=u["wheat"] - MEAL_WHEAT)
        served = json.loads(p["served"] or "{}")
        served["meal"] = served.get("meal", 0) + 1
        sv = p["served_value"] + MEAL_VALUE
        await db.execute("UPDATE house_parties SET served = ?, served_value = ? WHERE party_id = ?",
                         (json.dumps(served, ensure_ascii=False), sv, pid))
        await db.commit()
        await safe_edit_send(update,
            f"🍚 <b>ظرف غذای گرم سرو شد!</b>\n\n🌾 -{cbig(MEAL_WHEAT)} گندم | ارزش پذیرایی: <b>{cbig(int(sv))}</b>\n"
            f"😋 بوی غذا تا حیاط هم رفت!",
            house_back_kb(f"house_party_{pid}"))
    finally:
        await db.close()


async def party_finish(update, ctx, pid):
    """پایان زودهنگام (دستی) — مهمان باید امتیاز بدهد"""
    user = update.effective_user
    db = await get_db()
    try:
        p = await get_party(db, pid)
        if not p or p["host_id"] != user.id or p["status"] not in ("arrived", "accepted"):
            await _party_stale(update, pid)
            return
        await db.execute("UPDATE house_parties SET status = 'finished', depart_at = ? WHERE party_id = ?",
                         (now_iso(), pid))
        await db.commit()
        await safe_edit_send(update,
            "🏁 <b>مهمانی تمام شد!</b>\n\nمهمان باید حالا به تو امتیاز ۱ تا ۵ بدهد — "
            "از 🎉 مهمانی‌ها (سَمَت مهمان) انجام می‌شود.",
            house_back_kb("house_parties"))
        try:
            await ctx.bot.send_message(p["guest_id"],
                "🏁 مهمانی تمام شد! لطفاً به میزبان امتیاز ۱ تا ۵ بده:\n🏠 خانه → 🎉 مهمانی‌ها", parse_mode="HTML")
        except Exception:
            pass
    finally:
        await db.close()


async def party_rate(update, ctx, pid, n):
    user = update.effective_user
    db = await get_db()
    try:
        p = await get_party(db, pid)
        if not p or p["guest_id"] != user.id or p["status"] != "finished" or p["rating"]:
            await _party_stale(update, pid)
            return
        hh = await get_house(db, p["host_id"])
        hs = house_score(hh) if hh else 0
        host_pts = round(25 * n + p["served_value"] / 1000 + 10, 1)
        home_pts = round(20 * n + hs / 200 + p["served_value"] / 4000, 1)
        await db.execute(
            "UPDATE house_parties SET rating = ?, rated_at = ? WHERE party_id = ?", (n, now_iso(), pid))
        await db.execute(
            "UPDATE houses SET host_week_score = host_week_score + ?, house_week_score = house_week_score + ?, "
            "host_total_score = host_total_score + ?, rating_sum = rating_sum + ?, "
            "rating_count = rating_count + 1, guests_total = guests_total + 1 WHERE house_id = ?",
            (host_pts, home_pts, host_pts, n, p["house_id"]))
        await db.commit()
        await safe_edit_send(update,
            f"⭐ <b>امتیازت ثبت شد: {en_num(n)} از ۵!</b>\n\n"
            f"🤝 میزبان +{en_num(int(host_pts))} امتیاز مهمان‌نوازی\n"
            f"🏠 خانهٔ میزبان +{en_num(int(home_pts))} امتیاز خانه‌داری\n\n"
            "دوباره می‌توانی دعوت کنی: <code>تشریف به خانه [کد]</code>", house_back_kb("house_menu"))
        try:
            await ctx.bot.send_message(p["host_id"],
                f"⭐ مهمان به مهمانی‌ات {en_num(n)} از ۵ داد!\n"
                f"🤝 +{en_num(int(host_pts))} مهمان‌نوازی | 🏠 +{en_num(int(home_pts))} خانه‌داری",
                parse_mode="HTML")
        except Exception:
            pass
    finally:
        await db.close()


# ────────────────── ورودی‌های متنی (اسم / زمین) ──────────────────
async def _text_rename(update, ctx, text):
    user = update.effective_user
    db = await get_db()
    try:
        h = await get_house(db, user.id)
        u = await get_user(db, user.id)
        if not h:
            await respond(update, ctx, "❌ خانه‌ای نداری! اول از 🏠 خانه ساختش را بزن.")
            return
        text = text.strip()
        if not (2 <= len(text) <= 32):
            await respond(update, ctx, "❌ اسم باید بین ۲ تا ۳۲ حرف باشد. دوباره از «تغییرات» بزن.")
            return
        if (u["gold"] or 0) < RENAME_COST:
            await respond(update, ctx, f"❌ طلا کافی نیست! تغییر اسم {cbig(RENAME_COST)} 💰 است.")
            return
        await update_user(db, user.id, gold=u["gold"] - RENAME_COST)
        await db.execute("UPDATE houses SET name = ? WHERE house_id = ?", (text, h["house_id"]))
        await db.commit()
        await respond(update, ctx, f"✅ اسم خانه شد: <b>{esc(text)}</b> (۵k 💰 کم شد)", parse_mode="HTML")
    finally:
        await db.close()


async def _text_land(update, ctx, meters):
    user = update.effective_user
    db = await get_db()
    try:
        h = await get_house(db, user.id)
        u = await get_user(db, user.id)
        if not h:
            await respond(update, ctx, "❌ خانه‌ای نداری! اول از 🏠 خانه ساختش را بزن.")
            return
        cost = meters * LAND_PRICE_M2
        if (u["gold"] or 0) < cost:
            await respond(update, ctx, f"❌ {en_num(meters)} متر = {cbig(cost)} 💰 — طلا کافی نیست!")
            return
        await update_user(db, user.id, gold=u["gold"] - cost)
        await db.execute("UPDATE houses SET extra_land = extra_land + ? WHERE house_id = ?", (meters, h["house_id"]))
        await db.commit()
        await respond(update, ctx,
            f"📐 <b>{en_num(meters)} متر زمین اضافه شد!</b>\n💰 -{cbig(cost)} طلا | "
            f"سقف جدید: {en_num(max_land(u, h) + meters)} متر — حالا درخت و حیوان بیشتر بخر!",
            parse_mode="HTML")
    finally:
        await db.close()


async def house_text(update, ctx):
    """هوک پیام متنی — True یعنی مصرف شد (دعوت مهمانی / اسم / متر زمین)"""
    user = update.effective_user
    if not user:
        return False
    text = (update.effective_message.text or "").strip() if update.effective_message else ""
    if not text:
        return False
    uid = user.id
    m = re.match(r"^تشریف\s+به\s+خانه\s+([0-9۰-۹٠-٩]{8})$", text.translate(PERSIAN_DIGITS))
    if m:
        await party_invite(update, ctx, m.group(1))
        return True
    st = _INPUT.get(uid)
    if not st:
        return False
    mode = st["mode"]
    _INPUT.pop(uid, None)
    if (datetime.now(timezone.utc) - st["ts"]).total_seconds() > 600:
        await respond(update, ctx, "⌛ وقت ورودی تمام شد — دوباره از منوی خانه شروع کن.")
        return True
    if mode == "rename":
        await _text_rename(update, ctx, text)
        return True
    if mode == "land":
        if not text.isdigit() or int(text) < 10:
            await respond(update, ctx, "❌ یک عدد معتبر (حداقل ۱۰ متر) بفرست — مثلاً: 100")
            return True
        await _text_land(update, ctx, int(text))
        return True
    return False


# ────────────────── مسیریاب callback ──────────────────
async def house_cb_router(update, ctx):
    q = update.callback_query
    data = q.data or ""
    try:
        await q.answer()
    except Exception:
        pass
    try:
        if data == "house_menu":
            return await house_menu(update, ctx)
        if data == "house_build":
            return await house_build(update, ctx)
        if data == "house_rename_menu":
            return await house_rename_menu(update, ctx)
        if data == "house_rename":
            return await house_rename(update, ctx)
        if data == "house_shop":
            return await house_shop(update, ctx, None)
        if data.startswith("house_shop_"):
            sec = data[len("house_shop_"):]
            if sec in SEC_KEYS:
                return await house_shop(update, ctx, sec)
            return await house_menu(update, ctx)
        if data.startswith("house_buy_"):
            return await house_buy(update, ctx, data[len("house_buy_"):])
        if data == "house_inside":
            return await house_inside(update, ctx)
        if data == "house_outside":
            return await house_outside(update, ctx)
        if data in ("house_spray_in", "house_spray_out"):
            return await house_spray(update, ctx, "inside" if data.endswith("in") else "outside")
        if data in ("house_disin_in", "house_disin_out"):
            return await house_cure(update, ctx, "inside" if data.endswith("in") else "outside", "disinfectant")
        if data in ("house_roach_in", "house_roach_out"):
            return await house_cure(update, ctx, "inside" if data.endswith("in") else "outside", "roach_killer")
        if data == "house_harvest":
            return await house_harvest(update, ctx)
        if data == "house_land":
            return await house_land(update, ctx)
        if data == "house_land_input":
            return await house_land_input(update, ctx)
        if data == "house_ware":
            return await house_ware(update, ctx)
        if data.startswith("house_sell_"):
            return await house_sell(update, ctx, data[len("house_sell_"):])
        if data == "house_info":
            return await house_info(update, ctx)
        if data == "house_lb":
            return await house_lb(update, ctx)
        if data == "house_lb_home":
            return await house_lb_home(update, ctx)
        if data == "house_lb_host":
            return await house_lb_host(update, ctx)
        if data == "house_houses":
            return await house_houses(update, ctx, 0)
        if data.startswith("house_houses_"):
            try:
                return await house_houses(update, ctx, int(data.rsplit("_", 1)[1]))
            except ValueError:
                return await house_houses(update, ctx, 0)
        if data == "house_parties":
            return await house_parties(update, ctx)
        if data.startswith("house_party_"):
            try:
                return await party_view(update, ctx, int(data.rsplit("_", 1)[1]))
            except ValueError:
                return await house_menu(update, ctx)
        if data.startswith("house_servef_"):
            _, _, pid, key = data.split("_", 3)
            return await party_serve_fruit(update, ctx, int(pid), key)
        if data.startswith("house_serveg_"):
            return await party_serve_meal(update, ctx, int(data.rsplit("_", 1)[1]))
        if data.startswith("house_pfin_"):
            return await party_finish(update, ctx, int(data.rsplit("_", 1)[1]))
        # V191: «house_pkp_<party_id>» دکمهٔ تازه است؛ «house_pk_<house_id>» فقط برای دکمه‌های قدیمیِ موجود در پیوی‌ها
        if data.startswith("house_pkp_") or data.startswith("house_pjp_"):
            pid = data.rsplit("_", 1)[1]
            if data.startswith("house_pkp_"):
                return await party_accept(update, ctx, pid, True)
            return await party_decline(update, ctx, pid, True)
        if data.startswith("house_pk_") or data.startswith("house_pj_"):
            pid = data.rsplit("_", 1)[1]
            if data.startswith("house_pk_"):
                return await party_accept(update, ctx, pid, False)
            return await party_decline(update, ctx, pid, False)
        if data.startswith("house_pc_"):
            return await party_cancel(update, ctx, int(data.rsplit("_", 1)[1]))
        if data.startswith("house_rate_"):
            _, _, pid, n = data.split("_")
            return await party_rate(update, ctx, int(pid), int(n))
        return await house_menu(update, ctx)
    except Exception as e:
        logger.error(f"house_cb_router error ({data}): {e}")
        try:
            await safe_edit_send(update, "⚠️ خطایی رخ داد — دوباره تلاش کن.", house_back_kb("house_menu"))
        except Exception:
            pass

