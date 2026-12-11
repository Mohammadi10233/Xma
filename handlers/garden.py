# -*- coding: utf-8 -*-
"""V181 موج ۳۰ — باغ فرعون فانی 🌱 (فرمان مالک: «باغ فرعون ← در قسمت دیگر باشه»)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
باغ فرعون — بخش اقتصادی سبز دنیای فانی (پورت کامل از جاویدان):
  • باز شدن از سطح ۱۰ فانی — دکمه در منوی «دیگر» + فرمان /garden و متن «باغ»
  • کاشت/برداشت — کرت‌ها بر پایهٔ سطح فانی (10→2 | 20→4 | 30→7 | 45→10 | 60→15)
  • 4 محصول: گندم 7س | علف 10س | انار 24س | انگور 48س
  • حوض — 500٪ آب (ارتقاء یک‌بار به 1000٪)؛ مصرف ساعتی محصولات؛ کم‌آبی = مرگ یا افت ارزش
  • آفت/بیماری — بعد از برداشت 24 ساعت قفلِ سم‌پاشی؛ دلیل بیماری در انبار
  • فروشگاه باغ — تخم‌ها/ریشه/آفت‌کش با تورم (/tavarom bag + خودکار 48 ساعته)
  • انبار — همهٔ محصولات + دلیل بیماری (16 اتفاق برای هر محصول)
  • فروش محصولات — فقط طلا (هم‌ارز ارزشی قبلی) با تورم و افت ارزش کم‌آبی
  • دانه انگور از نبرد فانی (سطح 8+، 15-25٪ بعد از هر برد)
همهٔ پرداخت‌ها با ارز فانی (طلا) و با دفتر اقتصاد (economy_log) قابل ممیزی‌اند.
"""
import json
import logging
import random
from datetime import datetime, timedelta, timezone

from telegram import Update
from telegram.ext import ContextTypes

import config
from config import ADMIN_ID
from db import get_db, get_user, get_player_level_safe, settings_get, settings_set
from utils.helpers import en_num, esc, format_big, fmt_hms, fmt_hm
from utils.keyboards import KB, IKB, COLOR_GREEN, COLOR_BLUE, COLOR_RED, COLOR_YELLOW, COLOR_GRAY
from handlers.common import safe_edit_send

logger = logging.getLogger(__name__)


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat()


def _fromiso(s):
    try:
        dt = datetime.fromisoformat(s)
        # V216fix: ردیفِ نایو (نوشتهٔ وب) — تهران را ببند تا مقایسه نترکد
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone(timedelta(hours=3, minutes=30)))
        return dt
    except Exception:
        return None


# ==================== دلایل آفت و بیماری — 16 اتفاق برای هر محصول ====================
# (فرمان مالک: «برای هر محصول حداقل 15 اتفاق داشته باشه»)
DISEASE_REASONS = {
    "wheat": [
        "ملخ‌ها حمله کردند و یک سُم روی خوشه‌ها ریختند؛ گندم پژمرد 😕 خدا لعنتشان کند 😑",
        "کرم گندم‌خوار شبانه از زیر خاک بیرون آمد و ریشه‌ها را جوید.",
        "باد گرم صحرا رطوبت کرت را کشید و خوشه‌ها زرد شدند.",
        "قارچ زنگ گندم برگ‌ها را مثل زنگار پوشاند.",
        "کلاغ‌های معبد دانه‌ها را چیدند و بقیه را لگدمال کردند.",
        "شبنم اسیدی از آسمانِ شومی بارید و برگ‌ها سوخت.",
        "موش‌های انبار همسایه به کرت آمدند و جشن گرفتند.",
        "طوفان شن خوشه‌های تازه را شکست.",
        "کاهن بی‌دقت کود را بیش از حد ریخت؛ ریشه سوخت.",
        "کرم‌های سفید ریشه را تنبان کردند.",
        "آب لجن‌آلود از حوض کشید شد و خاک مسموم شد.",
        "سرمای نابهنگام شب، شیرهٔ گیاه را یخ زد.",
        "زنبورهای چوب‌خوار ساقه‌ها را سوراخ سوراخ کردند.",
        "جن‌های دوات نیمه‌شب رقص عمومی گذاشتند و محصول له شد.",
        "بیماری سفیدک پودری مثل برفِ سمی روی برگ‌ها نشست.",
        "سگ خرسی گندم‌ها را برای خواب زمستانی انبار کرد!",
    ],
    "grass": [
        "ملخ‌ها حمله کردند و اونجا یک سُم ریختند؛ علف پژمرد و بیمار شد 😕 خدا لعنتشان کند 😑",
        "کرم خاکستری علف‌ها را از ته خورد.",
        "بز همسایه از حصار پرید و نصف علف را جوید.",
        "قارچ برگری برگ‌ها را خاکستری کرد.",
        "خاک شور شد؛ ریشه‌ها سوختند.",
        "آفتاب سوزان ظهر علف را برشته کرد.",
        "کک‌های صحرایی کل مزرعه را گرفتند.",
        "مه سمی دشت، قطره‌قطره علف را مسموم کرد.",
        "موش‌ها لانه‌شان را وسط کرت کندند.",
        "باد گرم و خشک شیرهٔ ساقه‌ها را کشید.",
        "کرم سیمی ساقه را از داخل پوساند.",
        "آب راکد زیر کرت ریشه را گنداند.",
        "پرندگان مهاجر بی‌امان نوک زدند.",
        "جن‌باد شبانه بذرهای نیمه‌رس را پراکند.",
        "سفیدک دماغویی علف را مثل تار عنکبوت پوشاند.",
        "خرگوش طمع‌کار خانواده‌اش را دعوت کرد؛ شام مفصلی بود!",
    ],
    "pome": [
        "سن‌های هزارچشم انارها را سوراخ کردند و سُم ریختند 😕",
        "کرم گلوگاه انار از تاج میوه داخل رفت.",
        "شکافِ تنه درخت از سرما بسته نشد و شیره رفت.",
        "قارچ دوده روی میوه‌ها مثل تاریکی نشست.",
        "پروانهٔ انار تخم‌هایش را در گل ریخت.",
        "طوفان شن شکوفه‌ها را ریخت.",
        "آبیاری بیش از حد ریشه را خفه کرد.",
        "زردی رگبرگ‌ها؛ کمبود آهنِ خاکِ شور.",
        "مورچه‌های قرمز شیرهٔ جوانه‌ها را خوردند.",
        "کنهٔ قرمز برگ‌ها را فلج کرد.",
        "سرمای شبِ صحرا گل‌ها را انداخت.",
        "مگس مدیترانه‌ای تخم در میوه گذاشت؛ کرم‌دار شد.",
        "باد جانب کرت را برهنه کرد و شاخه شکست.",
        "پوسیدگی قهوه‌ای میوه‌ها را مومیایی کرد.",
        "کلاغ‌های معبد نوکشان را به انارها زد.",
        "دانه‌های سیاهِ بیماری از درختِ همسایه پراکنده شد!",
    ],
    "grape": [
        "پروانهٔ خوشه‌خوار تخم‌هایش را میان دانه‌ها ریخت و انگور کرم‌دار شد 😕",
        "سفیدک واقعی برگ‌ها را مثل خاکستر کرد.",
        "باران تندِ بی‌موقع خوشه‌ها را ترکاند.",
        "میوه‌نوار در تاک افتاد و شیره چکید.",
        "کرم ریشه تاک، ریشه‌ها را تنبان کرد.",
        "گرمای 50 درجهٔ ظهر، دانه‌ها را کشت.",
        "زنبورهای زردآلود خوشه‌ها را سوراخ کردند.",
        "قارچ سیاه پای تاک بالا رفت.",
        "شب‌بوهای وحشی برگ‌ها را بلعیدند.",
        "خاک فشرده شد؛ ریشه نفس نکشید.",
        "کم‌سویی خاک، خوشه‌ها را ترش و کوچک کرد.",
        "کنهٔ تاک برگ‌ها را پیچاند و خشکاند.",
        "سرمای بامداد، گل‌های تاک را انداخت.",
        "موش‌ها تنهٔ تاک را از پای جویدند.",
        "شبنم آلوده به هاگ، خوشه را گنداند.",
        "میوه‌خوار شبانه با خانواده‌اش ضیافت گذاشت!",
    ],
}

# ==================== helpers ====================

PRODUCT_ORDER = ("wheat", "grass", "pome", "grape")
SEED_TO_PRODUCT = {"seed_wheat": "wheat", "seed_grass": "grass", "seed_pome": "pome",
                   "seed_grape": "grape"}

SQLITE_MAX = 9_223_372_036_854_775_807


def prod(product):
    return config.GARDEN_PRODUCTS.get(product)


def plot_count(level):
    """تعداد کرت بر پایهٔ سطح فانی — بالاترین آستانهٔ برنده"""
    n = config.GARDEN_PLOTS_BY_LEVEL[0][1]
    for min_lvl, cnt in config.GARDEN_PLOTS_BY_LEVEL:
        if level >= min_lvl:
            n = cnt
    return n


# ==================== اقتصاد باغ (محلی — جایگزین economy_value) ====================

async def econ_log(db, user_id, source, delta, value):
    """ثبت در دفتر اقتصاد — قابل ممیزی توسط ادمین"""
    try:
        await db.execute(
            "INSERT INTO economy_log (user_id, source, delta, value, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, source, json.dumps(delta, ensure_ascii=False), value,
             datetime.now(timezone.utc).isoformat()))
        await db.execute(
            "DELETE FROM economy_log WHERE id NOT IN "
            "(SELECT id FROM economy_log ORDER BY id DESC LIMIT ?)",
            (getattr(config, "ECONOMY_LOG_KEEP", 2000),))
    except Exception:
        pass


async def take_gold(db, user_id, amount):
    """برداشت امن طلا فانی — None اگر کافی نباشد"""
    try:
        amount = int(amount)
    except (TypeError, ValueError):
        return None
    if amount <= 0:
        return 0
    async with db.execute("SELECT gold FROM users WHERE user_id = ?", (user_id,)) as c:
        row = await c.fetchone()
    have = (row[0] or 0) if row else 0
    if have < amount:
        return None
    await db.execute("UPDATE users SET gold = gold - ? WHERE user_id = ?", (amount, user_id))
    return amount


async def grant_gold(db, user_id, amount):
    """اعطای امن طلا فانی — سقف ۶۴بیت"""
    try:
        amount = int(amount)
    except (TypeError, ValueError):
        return
    if amount <= 0:
        return
    amount = min(amount, SQLITE_MAX)
    await db.execute(
        "UPDATE users SET gold = CAST(MIN(?, CAST(gold AS INTEGER) + ?) AS INTEGER) WHERE user_id = ?",
        (SQLITE_MAX, amount, user_id))


async def get_garden_inflation(db) -> int:
    """تورم مؤثر باغ = تورم جهانی (prices.inflation — /inflation) + تورم اختصاصی باغ"""
    try:
        async with db.execute("SELECT COALESCE(inflation, 0) FROM prices WHERE item_name = 'wheat'") as cur:
            row = await cur.fetchone()
        global_inf = int(row[0]) if row else 0
    except Exception:
        global_inf = 0
    own = await settings_get(db, "garden_inflation", 0)
    try:
        own = int(own)
    except (TypeError, ValueError):
        own = 0
    return max(config.GARDEN_INFLATION_MIN, min(config.GARDEN_INFLATION_MAX, global_inf + own))


async def set_garden_inflation(db, delta_pct: int, source="admin") -> int:
    own = await settings_get(db, "garden_inflation", 0)
    try:
        own = int(own)
    except (TypeError, ValueError):
        own = 0
    own = max(config.GARDEN_INFLATION_MIN, min(config.GARDEN_INFLATION_MAX, own + int(delta_pct)))
    await settings_set(db, "garden_inflation", own)
    logger.info(f"GARDEN INFLATION [{source}]: {delta_pct:+d}% → own={own}")
    return own


def inflate_price(base: int, inflation_pct: int) -> int:
    """قیمت تورم‌خورده — گرد به بالا، حداقل 1"""
    try:
        p = float(base) * (1.0 + float(inflation_pct) / 100.0)
    except (TypeError, ValueError):
        return int(base)
    return max(1, int(p // 1 + (1 if p % 1 else 0)))


# ==================== دسترسی باغ ====================

async def ensure_garden(db, user_id):
    """گرفتن/ساختن ردیف باغ"""
    async with db.execute("SELECT * FROM garden WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
    if row:
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))
    await db.execute("INSERT OR IGNORE INTO garden (user_id) VALUES (?)", (user_id,))
    await db.commit()
    async with db.execute("SELECT * FROM garden WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
        cols = [d[0] for d in cur.description] if row else []
    return dict(zip(cols, row)) if row else {}


async def get_plots(db, user_id):
    plots = {i: None for i in range(1, plot_count(99) + 1)}
    async with db.execute(
            "SELECT plot_idx, product, planted_at, ready_at, value_penalty, sick, sick_reason, notif "
            "FROM garden_plots WHERE user_id = ?", (user_id,)) as cur:
        async for idx, product, planted, ready, pen, sick, reason, notif in cur:
            plots[idx] = {"product": product, "planted_at": planted, "ready_at": ready,
                          "penalty": pen or 0.0, "sick": sick or 0, "reason": reason,
                          "notif": notif or 0}
    return plots


async def count_planted(db, user_id, product):
    async with db.execute(
            "SELECT COUNT(*) FROM garden_plots WHERE user_id = ? AND product = ?",
            (user_id, product)) as cur:
        return (await cur.fetchone())[0]


def garden_root_kb():
    """منوی باغ فرعون — شبکهٔ 2× (فرمان مالک)"""
    return KB([
        [IKB("🌾 کاشت/برداشت", "eg_plots", COLOR_GREEN),
         IKB("🛒 فروشگاه باغ", "eg_shop", COLOR_GREEN)],
        [IKB("💧 حوض", "eg_pond", COLOR_BLUE),
         IKB("🏚️ انبار", "eg_barn", COLOR_YELLOW)],
        [IKB("💰 فروش محصولات", "eg_sell", COLOR_YELLOW),
         IKB("📖 راهنمای کامل", "eg_guide", COLOR_BLUE)],
        [IKB("🔙 دیگر", "more_menu", COLOR_GRAY)],
    ])


def _fmt_hm(seconds):
    """V153 (فرمان مالک): زمان استاندارد قابل کپی — HH:MM:SS انگلیسی"""
    return fmt_hms(seconds)


async def _user_level(db, user_id):
    u = await get_user(db, user_id)
    return get_player_level_safe(u, user_id)


# ==================== منوی اصلی باغ ====================

async def garden_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        lvl = get_player_level_safe(u, user.id)
        if lvl < config.GARDEN_GATE_LEVEL and user.id != ADMIN_ID and not (u and u.get("is_admin")):
            txt = (f"🔒 <b>باغ فرعون در سطح {config.GARDEN_GATE_LEVEL} باز می‌شود!</b>\n\n"
                   f"سطح فعلی تو: <b>{en_num(lvl)}</b> — <b>{config.GARDEN_GATE_LEVEL - lvl}</b> سطح مانده.")
            if update.callback_query:
                try:
                    await update.callback_query.answer(txt[:190], show_alert=True)
                except Exception:
                    pass
            elif update.message:
                await update.message.reply_text(txt, parse_mode="HTML")
            return
        g = await ensure_garden(db, user.id)
        n_plots = plot_count(lvl)
        infl = await get_garden_inflation(db)
        pest_active = g.get("pesticide_until") and _fromiso(g["pesticide_until"]) or None
        pest_line = (f"🧪 آفت‌کش فعال تا {_fmt_hm((pest_active - _now()).total_seconds())}"
                     if pest_active and pest_active > _now() else "🧪 آفت‌کش خاموش")
        text = (
            "═══ 🌱 باغ فرعون 🌱 ═══\n\n"
            f"🏅 سطح تو: <code>{en_num(lvl)}</code> — 🟫 کرت‌ها: <code>{en_num(n_plots)}</code>\n"
            f"💧 حوض: <code>{en_num(int(g.get('pond_water') or 0))}</code>٪ از "
            f"<code>{en_num(int(config.GARDEN_POND_CAP.get(g.get('pond_level') or 1)))}</code>٪\n"
            f"📈 تورم باغ: <code>{en_num(infl)}</code>٪  |  {pest_line}\n"
            f"🍂 چوخ (کود مرده‌ها): <code>{en_num(g.get('compost') or 0)}</code>\n"
            f"💰 طلا: <code>{format_big(u['gold'] if u else 0)}</code>\n\n"
            "ای فرعون؛ باغِ تو، گندمِ زندگی است — هر دانه‌ای که در خاکِ نیل بکاری، "
            "خزانه‌ات را طغیان می‌دهد 🗿\n\nیک بخش را انتخاب کن:")
        await safe_edit_send(update, text, garden_root_kb())
    finally:
        await db.close()


async def cmd_garden_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """فرمان /garden و متن «باغ» — با گیت سطح ۱۰"""
    await garden_menu(update, ctx)


# ==================== کاشت/برداشت ====================

async def plots_view(update: Update, ctx: ContextTypes.DEFAULT_TYPE, header=""):
    user = update.effective_user
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        lvl = get_player_level_safe(u, user.id)
        g = await ensure_garden(db, user.id)
        n_plots = plot_count(lvl)
        rows = []
        now = _now()
        plots = await get_plots(db, user.id)
        for i in range(1, n_plots + 1):
            p = plots.get(i)
            if p and p["product"]:
                pr = prod(p["product"])
                ready = _fromiso(p["ready_at"]) if p["ready_at"] else None
                if ready and ready <= now:
                    rows.append([IKB(f"✅ {pr['icon']} {pr['name']} — کرت {en_num(i)}",
                                     f"eg_plot_plant_{i}", COLOR_BLUE),
                                 IKB("🟢 برداشت کن!", f"eg_harvest_{i}", COLOR_GREEN)])
                else:
                    left = (ready - now).total_seconds() if ready else 0
                    sick_tag = " ☣️" if p["sick"] else ""
                    rows.append([IKB(f"{pr['icon']} {pr['name']}{sick_tag} — کرت {en_num(i)}",
                                     f"eg_plot_plant_{i}", COLOR_BLUE),
                                 IKB(f"🔴 {_fmt_hm(left)}", f"eg_harvest_{i}", COLOR_RED)])
            else:
                rows.append([IKB(f"🟫 کرت {en_num(i)} — کاشت", f"eg_plot_plant_{i}", COLOR_GREEN),
                             IKB("—", "noop_eg", COLOR_GRAY)])
        hdr = f"\n{header}\n" if header else ""
        text = (f"🌾 <b>کاشت / برداشت</b>\n"
                f"💧 آب حوض: {en_num(int(g.get('pond_water') or 0))}٪{hdr}\n"
                "🔴 = هنوز نرسیده (زمان باقی‌مانده) | 🟢 = آمادهٔ برداشت\n"
                "روی «کاشت» بزن تا محصول انتخاب کنی؛ برداشت سبز، کرت را خالی می‌کند!")
        kb = KB(rows + [[IKB("🔙 باغ فرعون", "eg_menu", COLOR_GRAY)]])
        await safe_edit_send(update, text, kb)
    finally:
        await db.close()


async def plant_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE, plot_idx: int):
    user = update.effective_user
    db = await get_db()
    try:
        g = await ensure_garden(db, user.id)
        rows = []
        lock_lines = []
        now = _now()
        pest_active = bool(g.get("pesticide_until") and _fromiso(g["pesticide_until"]) and
                           _fromiso(g["pesticide_until"]) > now)
        for key in PRODUCT_ORDER:
            pr = prod(key)
            have = g.get(pr["seed_col"]) or 0
            # سقف کرت همزمان (انار 3 / انگور 2)
            maxp = pr.get("max_plots")
            if maxp:
                planted = await count_planted(db, user.id, key)
                if planted >= maxp:
                    lock_lines.append(f"⛔ {pr['icon']} {pr['name']}: حداکثر {en_num(maxp)} کرت همزمان "
                                      f"(الان {en_num(planted)} داری)")
                    continue
            if have <= 0:
                need_line = config.GARDEN_SEED_NAMES.get(pr["seed_col"], "")
                lock_lines.append(f"❌ {pr['icon']} {pr['name']}: تخمی نداری — «{need_line}» لازم است")
                continue
            rows.append([IKB(f"{pr['icon']} {pr['name']} (×{en_num(have)}) — {en_num(pr['hours'])}ساعت",
                             f"eg_plant_do_{plot_idx}_{key}", COLOR_GREEN)])
        if not rows:
            text = ("🌱 <b>کاشت در کرت " + en_num(plot_idx) + "</b>\n\n"
                    "هیچ تخمی قابل کاشت نیست!\n\n" + "\n".join(lock_lines) +
                    "\n\n🛒 از فروشگاه باغ تخم بخر؛ دانه انگور از نبرد فانی (سطح 8+) "
                    "به دست می‌آید!")
        else:
            text = ("🌱 <b>کاشت در کرت " + en_num(plot_idx) + "</b>\n\n"
                    + "\n".join(lock_lines) + "\n\nمحصول را انتخاب کن:")
        await safe_edit_send(update, text, KB(rows + [[IKB("🔙 کاشت/برداشت", "eg_plots", COLOR_GRAY)]]))
    finally:
        await db.close()


async def plant_do(update: Update, ctx: ContextTypes.DEFAULT_TYPE, plot_idx: int, product: str):
    user = update.effective_user
    q = update.callback_query
    pr = prod(product)
    if not pr:
        try:
            await q.answer("محصول نامعتبر!", show_alert=True)
        except Exception:
            pass
        return
    db = await get_db()
    try:
        g = await ensure_garden(db, user.id)
        # کرت هنوز خالی است؟
        async with db.execute(
                "SELECT product FROM garden_plots WHERE user_id = ? AND plot_idx = ?",
                (user.id, plot_idx)) as cur:
            busy = await cur.fetchone()
        if busy and busy[0]:
            try:
                await q.answer("این کرت پر است!", show_alert=True)
            except Exception:
                pass
            return
        have = g.get(pr["seed_col"]) or 0
        if have <= 0:
            try:
                await q.answer(f"❌ {config.GARDEN_SEED_NAMES.get(pr['seed_col'], 'تخم')} نداری!", show_alert=True)
            except Exception:
                pass
            return
        maxp = pr.get("max_plots")
        if maxp and await count_planted(db, user.id, product) >= maxp:
            try:
                await q.answer(f"⛔ حداکثر {en_num(maxp)} کرت همزمان!", show_alert=True)
            except Exception:
                pass
            return
        now = _now()
        # شانس آفت — آفت‌کش فعال: 1٪ (فرمان مالک)
        pest_active = bool(g.get("pesticide_until") and _fromiso(g["pesticide_until"]) and
                           _fromiso(g["pesticide_until"]) > now)
        pest_pct = config.GARDEN_PESTICIDE_PEST_PCT if pest_active else pr["pest"]
        sick = 1 if random.random() * 100 < pest_pct else 0
        reason = random.choice(DISEASE_REASONS.get(product, ["دلیل نامعلوم!"])) if sick else None
        # V205: رویدادِ ماه — زمانِ کاشتِ کمتر/بیشتر
        try:
            from handlers.events import event_plant_mult
            _ph = pr["hours"] * event_plant_mult()
        except Exception:
            _ph = pr["hours"]
        ready = now + timedelta(hours=_ph)
        await db.execute(
            "INSERT INTO garden_plots (user_id, plot_idx, product, planted_at, ready_at, "
            "value_penalty, sick, sick_reason, notif) VALUES (?, ?, ?, ?, ?, 0, ?, ?, 0) "
            "ON CONFLICT(user_id, plot_idx) DO UPDATE SET product = excluded.product, "
            "planted_at = excluded.planted_at, ready_at = excluded.ready_at, value_penalty = 0, "
            "sick = excluded.sick, sick_reason = excluded.sick_reason, notif = 0",
            (user.id, plot_idx, product, _iso(now), _iso(ready), sick, reason))
        await db.execute(
            f"UPDATE garden SET {pr['seed_col']} = {pr['seed_col']} - 1, "
            f"planted_total = planted_total + 1 WHERE user_id = ?", (user.id,))
        await db.commit()
        try:
            await q.answer(f"🌾 {pr['name']} کاشتی! {en_num(pr['hours'])} ساعت تا برداشت.", show_alert=False)
        except Exception:
            pass
        sick_note = "\n☣️ <b>این کاشت آفت/بیماری گرفت!</b> بعد از برداشت 24 ساعت قابل فروش نیست." if sick else ""
        # آب مصرفی ساعتی را هم اعلام کن
        await plots_view(update, ctx,
                         header=f"✅ <b>{pr['icon']} {pr['name']} در کرت {en_num(plot_idx)} کاشته شد!</b>"
                                f" (آب مصرفی: {en_num(pr['water_pct'])}٪ در ساعت){sick_note}")
    finally:
        await db.close()


async def harvest(update: Update, ctx: ContextTypes.DEFAULT_TYPE, plot_idx: int):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        now = _now()
        async with db.execute(
                "SELECT product, ready_at, value_penalty, sick, sick_reason FROM garden_plots "
                "WHERE user_id = ? AND plot_idx = ?", (user.id, plot_idx)) as cur:
            row = await cur.fetchone()
        if not row or not row[0]:
            try:
                await q.answer("این کرت خالی است!", show_alert=True)
            except Exception:
                pass
            return
        product, ready_s, penalty, sick, reason = row
        ready = _fromiso(ready_s) if ready_s else None
        if not ready or ready > now:
            left = _fmt_hm((ready - now).total_seconds()) if ready else "؟"
            try:
                await q.answer(f"🔴 هنوز نرسیده! {left} مانده.", show_alert=True)
            except Exception:
                pass
            return
        pr = prod(product)
        await db.execute("DELETE FROM garden_plots WHERE user_id = ? AND plot_idx = ?",
                         (user.id, plot_idx))
        if sick:
            await db.execute(
                "INSERT INTO garden_sick (user_id, product, reason, harvested_at, sprayed) "
                "VALUES (?, ?, ?, ?, 0)", (user.id, product, reason or "دلیل نامعلوم", _iso(now)))
        await db.execute(
            f"UPDATE garden SET prod_{product} = prod_{product} + 1, "
            f"harvest_total = harvest_total + 1 WHERE user_id = ?", (user.id,))
        await db.commit()
        try:
            await q.answer(f"🟢 {pr['name']} برداشت شد!", show_alert=False)
        except Exception:
            pass
        hdr = (f"✅ <b>برداشت موفق: {pr['icon']} {pr['name']} از کرت {en_num(plot_idx)} به انبار رفت!</b>"
               + (f"\n☣️ این محصول آفت‌زده است — تا 24 ساعت قابل فروش نیست (سم‌پاشی لازم).\n   دلیل: {esc(reason)}"
                  if sick else "")
               + (f"\n📉 افت ارزش کم‌آبی: {en_num(int(penalty))}٪" if penalty else ""))
        await plots_view(update, ctx, header=hdr)
    finally:
        await db.close()

# ==================== فروشگاه باغ (با تورم — فقط طلا) ====================

async def garden_shop(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        lvl = get_player_level_safe(u, user.id)
        g = await ensure_garden(db, user.id)
        infl = await get_garden_inflation(db)
        lines = [f"🛒 <b>فروشگاه باغ فرعون</b>\n",
                 f"📈 تورم فعلی باغ: <b>{en_num(infl)}٪</b> — روی همهٔ قیمت‌ها اثر مستقیم دارد 🗿",
                 f"🧪 آفت‌کش انبار: {en_num(g.get('pesticide') or 0)} عدد"]
        rows = []
        for key, it in config.GARDEN_SHOP.items():
            gold = inflate_price(it["gold"], infl)
            price_txt = f"\n      💰 طلا: <code>{format_big(gold)}</code>"
            if lvl < it["lvl"]:
                lines.append(f"🔒 {esc(it['name'])} — در سطح {en_num(it['lvl'])} باز می‌شود")
                continue
            desc = ("شانس آفت همهٔ کاشت‌هایت را تا 30 ساعت به 1٪ می‌رساند؛ هر عدد سم‌پاشی فوری هم 1 عدد مصرف می‌کند"
                    if key == "pesticide" else "تخم کاشت")
            lines.append(f"{esc(it['name'])} {price_txt}\n   📖 {desc} (در سطح {en_num(it['lvl'])} باز شد)")
            rows.append(IKB(f"🛍️ {it['name']}", f"eg_shop_buy_{key}", COLOR_GREEN))
        kb_rows = [rows[i:i + 2] for i in range(0, len(rows), 2)]
        kb_rows.append([IKB("🔙 باغ فرعون", "eg_menu", COLOR_GRAY)])
        text = "\n".join(lines) + "\n\nروی آیتم بزن تا خرید!"
        await safe_edit_send(update, text, KB(kb_rows))
    finally:
        await db.close()


async def garden_shop_buy(update: Update, ctx: ContextTypes.DEFAULT_TYPE, key: str):
    user = update.effective_user
    q = update.callback_query
    it = config.GARDEN_SHOP.get(key)
    if not it:
        try:
            await q.answer("آیتم نامعتبر!", show_alert=True)
        except Exception:
            pass
        return
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        lvl = get_player_level_safe(u, user.id)
        if lvl < it["lvl"]:
            try:
                await q.answer(f"🔒 در سطح {en_num(it['lvl'])} باز می‌شود!", show_alert=True)
            except Exception:
                pass
            return
        infl = await get_garden_inflation(db)
        gold = inflate_price(it["gold"], infl)
        if (u["gold"] or 0) < gold:
            try:
                await q.answer(f"💰 طلا کافی نیست! ({format_big(gold)} لازم است)", show_alert=True)
            except Exception:
                pass
            return
        paid = await take_gold(db, user.id, gold)
        if paid is None:
            await db.rollback()
            try:
                await q.answer("💰 طلا کافی نیست!", show_alert=True)
            except Exception:
                pass
            return
        await econ_log(db, user.id, f"garden_buy:{key}", {"gold": -gold}, float(gold))
        grants = it.get("grants")
        if grants:
            col, qty = grants
            await db.execute(f"UPDATE garden SET {col} = {col} + ? WHERE user_id = ?",
                             (qty, user.id))
        else:  # آفت‌کش → انبار آفت‌کش
            await db.execute("UPDATE garden SET pesticide = pesticide + 1 WHERE user_id = ?",
                             (user.id,))
        await db.commit()
        try:
            await q.answer(f"🛍️ {it['name']} خریدی!", show_alert=True)
        except Exception:
            pass
        await garden_shop(update, ctx)
        logger.info(f"GARDEN SHOP BUY: user={user.id} item={key} infl={infl}")
    finally:
        await db.close()


# ==================== حوض (V181: پر کردن فقط با طلا) ====================

async def pond_view(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        lvl = get_player_level_safe(u, user.id)
        g = await ensure_garden(db, user.id)
        cap = config.GARDEN_POND_CAP.get(g.get("pond_level") or 1)
        water = float(g.get("pond_water") or 0)
        lines = [f"💧 <b>حوض باغ فرعون</b>\n",
                 f"🪣 آب حوض: <b>{en_num(int(water))}٪</b> از {en_num(int(cap))}٪",
                 f"🏅 سطح تو: {en_num(lvl)} — 🟫 کرت‌ها: {en_num(plot_count(lvl))}",
                 "",
                 "هر محصولِ در حال رشد، هر ساعت آب مصرف می‌کند:",
                 "🌾 گندم 0٫5٪ | 🌿 علف 0٫7٪ | 🍎 انار 1٫7٪ | 🍇 انگور 2٫5٪",
                 "",
                 "☠️ اگر آب حوض کامل تمام شود، همهٔ محصولات می‌میرند و به چوخ می‌روند!",
                 "📉 اگر آب کم برسد، به ازای هر 0٫2٪ کم‌آبی، 1٪ ارزش محصول کم می‌شود.",
                 f"🪣 پر کردن: هر 1٪ آب = {en_num(config.GARDEN_POND_REFILL_GOLD_PER)} طلا (فقط زیر {en_num(50)}٪)"]
        rows = []
        if water < config.GARDEN_POND_REFILL_BELOW:
            need_pct = cap - water
            cost_g = int(need_pct * config.GARDEN_POND_REFILL_GOLD_PER)
            rows.append([IKB(f"🪣 پر کردن حوض ({en_num(int(need_pct))}٪ — {format_big(cost_g)}💰)",
                             "eg_pond_refill", COLOR_GREEN)])
        else:
            lines.append("🟢 حوض هنوز پر است — زیر 50٪ که رفت دکمهٔ پر کردن باز می‌شود.")
        if (g.get("pond_level") or 1) == 1:
            lines.append(f"⬆️ ارتقاء حوض به سطح 2 (ظرفیت {en_num(1000)}٪): "
                         f"{format_big(config.GARDEN_POND_UPGRADE_GOLD)} طلا — فقط یک بار!")
            rows.append([IKB("⬆️ ارتقاء حوض (یک‌بار برای همیشه)", "eg_pond_up", COLOR_YELLOW)])
        else:
            lines.append(f"⬆️ حوض تو سطح {en_num(2)} است — ظرفیت {en_num(1000)}٪ (ارتقاء تمام شد)")
        rows.append([IKB("🔙 باغ فرعون", "eg_menu", COLOR_GRAY)])
        await safe_edit_send(update, "\n".join(lines), KB(rows))
    finally:
        await db.close()


async def pond_refill(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        g = await ensure_garden(db, user.id)
        cap = config.GARDEN_POND_CAP.get(g.get("pond_level") or 1)
        water = float(g.get("pond_water") or 0)
        if water >= config.GARDEN_POND_REFILL_BELOW:
            try:
                await q.answer("🟢 حوض هنوز پر است — زیر 50٪ که رفت می‌شود پر کرد!", show_alert=True)
            except Exception:
                pass
            return
        need_pct = cap - water
        cost_g = int(need_pct * config.GARDEN_POND_REFILL_GOLD_PER)
        paid = await take_gold(db, user.id, cost_g)
        if paid is None:
            await db.rollback()
            try:
                await q.answer(f"💰 طلا کافی نیست! ({format_big(cost_g)} می‌خواهد)", show_alert=True)
            except Exception:
                pass
            return
        await econ_log(db, user.id, "garden_pond_refill", {"gold": -cost_g}, float(cost_g))
        await db.execute("UPDATE garden SET pond_water = ? WHERE user_id = ?",
                         (float(cap), user.id))
        await db.commit()
        try:
            await q.answer("🪣 حوض تا لبه پر شد!", show_alert=True)
        except Exception:
            pass
        await pond_view(update, ctx)
    finally:
        await db.close()


async def pond_upgrade(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        g = await ensure_garden(db, user.id)
        if (g.get("pond_level") or 1) >= 2:
            try:
                await q.answer("حوض تو از قبل سطح 2 است!", show_alert=True)
            except Exception:
                pass
            return
        cost_g = config.GARDEN_POND_UPGRADE_GOLD
        paid = await take_gold(db, user.id, cost_g)
        if paid is None:
            await db.rollback()
            try:
                await q.answer(f"⚠️ هزینه: {format_big(cost_g)} طلا — کافی نیست!", show_alert=True)
            except Exception:
                pass
            return
        await econ_log(db, user.id, "garden_pond_upgrade", {"gold": -cost_g}, float(cost_g))
        # آب قدیم حفظ می‌شود؛ فقط ظرفیت بزرگ‌تر می‌شود
        await db.execute("UPDATE garden SET pond_level = 2 WHERE user_id = ?", (user.id,))
        await db.commit()
        try:
            await q.answer("⬆️ حوض به سطح 2 ارتقاء یافت — ظرفیت 1000٪! دکمهٔ ارتقاء برای همیشه پنهان شد 😎",
                           show_alert=True)
        except Exception:
            pass
        await pond_view(update, ctx)
    finally:
        await db.close()


# ==================== انبار ====================

async def barn_view(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = await get_db()
    try:
        g = await ensure_garden(db, user.id)
        now = _now()
        lines = ["🏚️ <b>انبار باغ فرعون</b>\n",
                 "🌾 <b>تخم‌ها (برای کاشت):</b>"]
        seeds = [(config.GARDEN_SEED_NAMES[c], g.get(c) or 0)
                 for c in ("seed_wheat", "seed_grass", "seed_pome", "seed_grape")]
        lines += [f"  • {name}: {en_num(q)}" for name, q in seeds]
        lines.append("\n🧺 <b>محصولات برداشت‌شده (برای فروش):</b>")
        prods = [(config.GARDEN_PRODUCTS[p]["icon"], config.GARDEN_PRODUCTS[p]["name"],
                  g.get(f"prod_{p}") or 0) for p in PRODUCT_ORDER]
        lines += [f"  • {icon} {name}: {en_num(q)}" for icon, name, q in prods]
        lines.append(f"\n🍂 چوخ (کود محصولات مرده): {en_num(g.get('compost') or 0)}")
        # محصولات بیمار — دلیل زیر خودِ محصول (فرمان مالک)
        sick_rows = []
        async with db.execute(
                "SELECT id, product, reason, harvested_at, sprayed FROM garden_sick "
                "WHERE user_id = ? AND sprayed = 0 ORDER BY id", (user.id,)) as cur:
            async for sid, product, reason, harvested, _spr in cur:
                h = _fromiso(harvested)
                left_h = max(0, config.GARDEN_SICK_LOCK_HOURS - int((now - h).total_seconds() // 3600)) if h else 0
                sick_rows.append((sid, product, reason, left_h))
        if sick_rows:
            lines.append("\n☣️ <b>محصولات آفت‌زده و بیمار (تا سم‌پاشی 24 ساعته، فروش ممنوع):</b>")
            for sid, product, reason, left_h in sick_rows:
                pr = prod(product) or {}
                lines.append(f"\n{pr.get('icon', '🌱')} <b>{pr.get('name', product)}</b> آفت‌زده و بیمار "
                             f"(کد: {en_num(sid)})")
                lines.append(f"دلیل: {esc(reason)}")
                lines.append(f"⏳ {en_num(left_h)} ساعت تا سم‌پاشی خودکار — یا فوراً با 1 آفت‌کش "
                             f"(داری: {en_num(g.get('pesticide') or 0)})")
        else:
            lines.append("\n🟢 هیچ محصول بیماری در انبار نیست.")
        sprays = [[IKB(f"🧪 سم‌پاشی فوری کد {en_num(sid)}", f"eg_spray_{sid}", COLOR_YELLOW)]
                  for sid, _p, _r, _l in sick_rows[:6]]
        pest_active = bool(g.get("pesticide_until") and _fromiso(g["pesticide_until"]) and
                           _fromiso(g["pesticide_until"]) > now)
        pest_line = ("🧪 آفت‌کش 30 ساعته فعال است — کاشت‌های تازه فقط 1٪ آفت می‌گیرند"
                     if pest_active else f"🧪 آفت‌کش ذخیره: {en_num(g.get('pesticide') or 0)}")
        lines.append(f"\n{pest_line}")
        rows = sprays + [[IKB("💰 فروش محصولات", "eg_sell", COLOR_GREEN)],
                         [IKB("🔙 باغ فرعون", "eg_menu", COLOR_GRAY)]]
        await safe_edit_send(update, "\n".join(lines), KB(rows))
    finally:
        await db.close()


async def barn_spray(update: Update, ctx: ContextTypes.DEFAULT_TYPE, sick_id: int):
    """سم‌پاشی فوری با 1 آفت‌کش — محصول بلافاصله قابل فروش می‌شود"""
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        g = await ensure_garden(db, user.id)
        if (g.get("pesticide") or 0) <= 0:
            try:
                await q.answer("🧪 آفت‌کش نداری! از فروشگاه باغ بخر (60k طلا).", show_alert=True)
            except Exception:
                pass
            return
        async with db.execute("SELECT id FROM garden_sick WHERE id = ? AND user_id = ? AND sprayed = 0",
                              (sick_id, user.id)) as cur:
            row = await cur.fetchone()
        if not row:
            try:
                await q.answer("این محصول از قبل سم‌پاشی شده!", show_alert=True)
            except Exception:
                pass
            return
        await db.execute("UPDATE garden_sick SET sprayed = 1 WHERE id = ?", (sick_id,))
        await db.execute("UPDATE garden SET pesticide = pesticide - 1 WHERE user_id = ?",
                         (user.id,))
        await db.commit()
        try:
            await q.answer("🧪 سم‌پاشی شد! حالا قابل فروش است.", show_alert=True)
        except Exception:
            pass
        await barn_view(update, ctx)
    finally:
        await db.close()


# ==================== فروش محصولات (V181: فقط طلا) ====================

def _sell_price_lines(product, qty, infl, penalty_pct):
    """V153 (فرمان مالک): قیمت‌ها «زیر هم» — اعداد انگلیسی قابل کپی"""
    pr = config.GARDEN_SELL_PRICES.get(product, {})
    f = (1.0 - float(penalty_pct or 0) / 100.0)
    parts = []
    for cur, base in pr.items():
        amt = int(inflate_price(base, infl) * qty * f)
        parts.append(f"      {config.CURRENCY_ICONS.get(cur, '')} {config.CURRENCY_NAMES.get(cur, cur)}: "
                     f"<code>{format_big(amt)}</code>")
    return "\n" + "\n".join(parts) if parts else "—"


async def sell_view(update: Update, ctx: ContextTypes.DEFAULT_TYPE, header=""):
    user = update.effective_user
    db = await get_db()
    try:
        g = await ensure_garden(db, user.id)
        infl = await get_garden_inflation(db)
        now = _now()
        lines = [f"💰 <b>فروش محصولات باغ</b>\n",
                 f"📈 تورم باغ: <b>{en_num(infl)}٪</b> — قیمت‌ها زنده تغییر می‌کنند 🗿\n"]
        rows = []
        any_sellable = False
        for p in PRODUCT_ORDER:
            pr = prod(p)
            qty = g.get(f"prod_{p}") or 0
            ex_line = _sell_price_lines(p, 1, infl, 0)
            sick_q = 0
            async with db.execute(
                    "SELECT COUNT(*) FROM garden_sick WHERE user_id = ? AND product = ? AND sprayed = 0",
                    (user.id, p)) as cur:
                sick_q = (await cur.fetchone())[0]
            lines.append(f"{pr['icon']} <b>{pr['name']}</b> — موجودی: {en_num(qty)}"
                         + (f" ☣️ سم‌پاشی‌نشده: {en_num(sick_q)} (فروش ممنوع)" if sick_q else ""))
            lines.append(f"   قیمت هر {pr['name']}:{ex_line}")
            if qty > 0:
                any_sellable = True
                rows.append([IKB(f"فروش 1 {pr['icon']}", f"eg_sellone_{p}", COLOR_GREEN),
                             IKB(f"فروش همهٔ {pr['icon']} (×{en_num(qty)})",
                                 f"eg_sellall_{p}", COLOR_YELLOW)])
        hdr = f"\n{header}\n" if header else ""
        if not any_sellable:
            lines.append("\nانبار فروش خالی است — اول برداشت کن!")
        rows.append([IKB("🏚️ انبار", "eg_barn", COLOR_BLUE)])
        rows.append([IKB("🔙 باغ فرعون", "eg_menu", COLOR_GRAY)])
        await safe_edit_send(update, "\n".join(lines) + hdr, KB(rows))
    finally:
        await db.close()


async def _do_sell(db, user_id, product, qty):
    """فروش واقعی با دفتر اقتصاد — برگرداندن (ok, پیام)"""
    g = await ensure_garden(db, user_id)
    have = g.get(f"prod_{product}") or 0
    qty = min(qty, have)
    if qty <= 0:
        return False, "این محصول را نداری!"
    infl = await get_garden_inflation(db)
    base = config.GARDEN_SELL_PRICES.get(product, {})
    total = 0
    for cur, b in base.items():
        total += inflate_price(b, infl) * qty
    await grant_gold(db, user_id, total)
    await econ_log(db, user_id, f"garden_sell:{product}x{qty}", {"gold": total}, float(total))
    await db.execute(f"UPDATE garden SET prod_{product} = prod_{product} - ? WHERE user_id = ?",
                     (qty, user_id))
    await db.commit()
    pr = prod(product)
    gains_txt = "\n".join(
        f"      {config.CURRENCY_ICONS.get(k, '')} {config.CURRENCY_NAMES.get(k, k)}: <code>+{format_big(inflate_price(b, infl) * qty)}</code>"
        for k, b in base.items())
    msg = (f"💰 {en_num(qty)}× {pr['icon']} {pr['name']} فروخته شد!\n"
           + "🎁 <b>درآمد:</b>\n" + gains_txt
           + f"\n📈 با تورم {en_num(infl)}٪ حساب شد.")
    return True, msg


async def sell_one(update: Update, ctx: ContextTypes.DEFAULT_TYPE, product: str):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        ok, msg = await _do_sell(db, user.id, product, 1)
        try:
            await q.answer(msg, show_alert=not ok)
        except Exception:
            pass
        if ok:
            await sell_view(update, ctx, header=f"✅ {esc(msg.split(chr(10))[0])}")
    finally:
        await db.close()


async def sell_all(update: Update, ctx: ContextTypes.DEFAULT_TYPE, product: str):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        g = await ensure_garden(db, user.id)
        qty = g.get(f"prod_{product}") or 0
        ok, msg = await _do_sell(db, user.id, product, qty)
        try:
            await q.answer(msg, show_alert=not ok)
        except Exception:
            pass
        if ok:
            await sell_view(update, ctx, header=f"✅ {esc(msg.split(chr(10))[0])}")
    finally:
        await db.close()


# ==================== راهنمای کامل ====================

async def garden_guide(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = (
        "📖 <b>راهنمای کامل باغ فرعون</b> 📖\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"🌱 <b>کرت‌ها بر پایهٔ سطح فانی</b> (باغ از سطح {config.GARDEN_GATE_LEVEL} باز می‌شود):\n"
        "سطح 10 ← 2 کرت | سطح 20 ← 4 کرت | سطح 30 ← 7 کرت | سطح 45 ← 10 کرت | سطح 60 ← 15 کرت\n\n"
        "🌾 <b>محصولات:</b>\n"
        "• 🌾 گندم — 7 ساعت | آب 0٫5٪/ساعت | آفت 5٪ | نیاز: 1 تخم گندم\n"
        "• 🌿 علف — 10 ساعت | آب 0٫7٪/ساعت | آفت 7٪ | نیاز: 1 تخم علف\n"
        "• 🍎 انار — 24 ساعت | آب 1٫7٪/ساعت | آفت 6٪ | حداکثر 3 کرت همزمان | نیاز: 1 ریشه انار\n"
        "• 🍇 انگور — 48 ساعت | آب 2٫5٪/ساعت | آفت 7٪ | حداکثر 2 کرت همزمان | نیاز: 1 دانه انگور\n"
        "💧 <b>حوض:</b> 500٪ آب دارد و محصولات از آن می‌نوشند. زیر 50٪ که رفت می‌توانی پرش کنی — "
        "هر 1٪: 100 طلا. با 300k طلا می‌توانی فقط یک بار آن را به ظرفیت 1000٪ برسانی.\n"
        "☠️ آب تمام شود → محصولات می‌میرند و به چوخ می‌روند. کم برسد → هر 0٫2٪ کم‌آبی = 1٪ افت ارزش.\n\n"
        "☣️ <b>آفت و بیماری:</b> اگر محصولی گرفتار شود، بعد از برداشت 24 ساعت قابل فروش نیست تا سم‌پاشی "
        "شود (خودکار بعد از 24 ساعت، یا فوری با 1 آفت‌کش). دلیل بیماری در انبار نوشته می‌شود!\n"
        f"🧪 <b>آفت‌کش</b> ({format_big(config.GARDEN_SHOP['pesticide']['gold'])} طلا): تا 30 ساعت شانس آفت همهٔ کاشت‌هایت را به 1٪ می‌رساند.\n\n"
        "🛒 <b>فروشگاه باغ:</b> تخم گندم 50k (سطح 10) | تخم علف 90k (سطح 12) | ریشه انار 890k (سطح 15)\n\n"
        "💰 <b>قیمت فروش (پایه، بدون تورم — همه طلا):</b>\n"
        "• گندم: 76k طلا\n"
        "• علف: 117k طلا\n"
        "• انار: 150k طلا\n"
        "• انگور: 550k طلا\n"
        "📈 <b>تورم باغ:</b> ادمین با <code>/tavarom bag ±عدد</code> آن را تغییر می‌دهد؛ خودِ بازی هم هر 48 ساعت "
        "می‌تواند ±50٪ یا ثابت بماند. تورم جهانی (/inflation) هم روی باغ اثر می‌گذارد. تورم روی خرید و فروش "
        "اثر مستقیم دارد!\n\n"
        "🎲 <b>تخم‌هایی که در فروشگاه نیستند:</b>\n"
        "• 🍇 دانه انگور — از پیروزی در نبرد فانی؛ بعد از هر برد 15٪ تا 25٪ شانس (فقط سطح 8 به بالا)\n\n"
        "💡 چوخ، کودِ مردهٔ محصولات است — یادگار کم‌آبی!")
    await safe_edit_send(update, text, KB([[IKB("🔙 باغ فرعون", "eg_menu", COLOR_GRAY)]]))


# ==================== تیک ساعتی باغ (ضد CPU) ====================

async def garden_tick(db, ctx):
    """هر ساعت:
    1) مصرف آب حوض همهٔ کاشت‌های فعال + مرگ کم‌آبی + افت ارزش
    2) اطلاع‌رسانی آماده‌شد محصول (پیوی)
    3) سم‌پاشی خودکار بعد از 24 ساعت
    4) تورم خودکار هر 48 ساعت (±50٪ یا ثابت)
    همه idempotent و سقف‌دار."""
    # --- 4) تورم خودکار 48 ساعته ---
    last = await settings_get(db, "garden_auto_infl_last")
    now = _now()
    due = True
    if last:
        last_dt = _fromiso(last)
        if last_dt and (now - last_dt).total_seconds() < config.GARDEN_AUTO_INFLATION_HOURS * 3600:
            due = False
    if due:
        await settings_set(db, "garden_auto_infl_last", _iso(now))
        choice = random.choice((-1, 0, 1))
        if choice == 0:
            await settings_set(db, "garden_auto_note", "ثابت ماند")
        else:
            own = await set_garden_inflation(db, choice * config.GARDEN_AUTO_INFLATION_STEP, "auto48h")
            await settings_set(db, "garden_auto_note",
                               f"{'+' if choice > 0 else '-'}{config.GARDEN_AUTO_INFLATION_STEP}٪ → {own}٪")
        logger.info(f"GARDEN AUTO INFLATION: choice={choice}")
        await db.commit()  # V192: نوشتنِ settings بدون commit = تراکنشِ باز (قفل دیتابیس)

    # --- 1+2+3) کاشت‌های فعال ---
    async with db.execute(
            "SELECT user_id, plot_idx, product, ready_at, value_penalty, sick, notif "
            "FROM garden_plots WHERE product IS NOT NULL") as cur:
        active = await cur.fetchall()
    if not active:
        return
    # خواب ابدی خون‌آشام — زمانِ باغِ تابوت‌دار می‌خوابد (بدون مصرف آب/بدون اطلاع)
    try:
        from handlers.entity_blood import is_sleeping
        _awake_active = []
        _sleepers = set()
        for _row in active:
            if _row[0] not in _sleepers:
                _sl, _ = await is_sleeping(db, _row[0])
                if _sl:
                    _sleepers.add(_row[0])
            if _row[0] not in _sleepers:
                _awake_active.append(_row)
        active = _awake_active
        if not active:
            return
    except Exception:
        pass
    # مصرف آب به ازای هر باغدار جمع می‌شود
    demand = {}
    for user_id, _i, product, _r, _p, _s, _n in active:
        pr = prod(product)
        if pr:
            demand[user_id] = demand.get(user_id, 0.0) + pr["water_pct"]
    deaths = {}      # user_id → [نام محصولات]
    ready_notifs = {}  # user_id → [متن]
    for user_id, plot_idx, product, ready_s, penalty, sick, notif in active:
        pr = prod(product)
        if not pr:
            continue
        now = _now()
        ready = _fromiso(ready_s) if ready_s else None
        # 2) آماده شد؟ اطلاع‌رسانی
        if ready and ready <= now and not notif:
            ready_notifs.setdefault(user_id, []).append(f"{pr['icon']} {pr['name']} در کرت {plot_idx}")
            await db.execute("UPDATE garden_plots SET notif = 1 WHERE user_id = ? AND plot_idx = ?",
                             (user_id, plot_idx))
        # 1) آب — فقط برای محصولاتی که هنوز نرسیده‌اند آب می‌نوشند
        if ready and ready <= now:
            continue
        async with db.execute("SELECT pond_water FROM garden WHERE user_id = ?", (user_id,)) as cur:
            prow = await cur.fetchone()
        if not prow:
            continue
        pond = float(prow[0] or 0)
        need = pr["water_pct"]
        if pond <= 0:
            # مرگ کامل: به چوخ می‌رود و کرت خالی می‌شود (فرمان مالک 🗿)
            await db.execute("DELETE FROM garden_plots WHERE user_id = ? AND plot_idx = ?",
                             (user_id, plot_idx))
            await db.execute("UPDATE garden SET compost = compost + 1, death_total = death_total + 1 "
                             "WHERE user_id = ?", (user_id,))
            deaths.setdefault(user_id, []).append(f"{pr['icon']} {pr['name']} (کرت {plot_idx})")
            continue
        total_demand = demand.get(user_id, 0.0)
        if pond < total_demand:
            # کم‌آبی: سهم آب کافی نیست → افت ارزش (هر 0٫2٪ کم‌آبی = 1٪ افت)
            await db.execute("UPDATE garden SET pond_water = 0.0 WHERE user_id = ?", (user_id,))
            ratio = pond / total_demand if total_demand else 1.0
            shortfall = need * (1.0 - ratio)
            pen_add = min(config.GARDEN_PENALTY_CAP - (penalty or 0.0),
                          shortfall / config.GARDEN_DEATH_SHORTFALL_STEP * config.GARDEN_DEATH_PENALTY_PCT)
            if pen_add > 0:
                await db.execute(
                    "UPDATE garden_plots SET value_penalty = MIN(?, value_penalty + ?) "
                    "WHERE user_id = ? AND plot_idx = ?",
                    (config.GARDEN_PENALTY_CAP, pen_add, user_id, plot_idx))
        else:
            await db.execute("UPDATE garden SET pond_water = pond_water - ? WHERE user_id = ?",
                             (need, user_id))
    # یک پیام جمعی برای مرگ‌ها
    for user_id, names in deaths.items():
        try:
            await ctx.bot.send_message(
                user_id,
                "💀 <b>در باغ فرعونت فاجعه افتاد!</b>\n\n"
                + "\n".join(f"  ☠️ {n} از تشنگی مرد و به چوخ رفت؛ کرتش خودکار خالی شد." for n in names)
                + "\n\n💧 حوضت خالی بود! حواست باشد محصولاتِ باغ هم آب می‌خواهند 🗿",
                parse_mode="HTML")
        except Exception:
            pass
    for user_id, names in ready_notifs.items():
        try:
            await ctx.bot.send_message(
                user_id,
                "🌾 <b>باغ فرعون خبر می‌دهد!</b>\n\n"
                + "\n".join(f"  ✅ {n} آمادهٔ برداشت است!" for n in names)
                + "\n\n🟢 دکمهٔ برداشت سبز شده — برو برداشت کن!",
                parse_mode="HTML")
        except Exception:
            pass
    # 3) سم‌پاشی خودکار 24 ساعته
    cutoff = _iso(now - timedelta(hours=config.GARDEN_SICK_LOCK_HOURS))
    await db.execute(
        "UPDATE garden_sick SET sprayed = 1 "
        "WHERE sprayed = 0 AND harvested_at <= ?", (cutoff,))
    await db.commit()
    if deaths or ready_notifs:
        logger.info(f"GARDEN TICK: deaths={sum(len(v) for v in deaths.values())} "
                    f"ready={sum(len(v) for v in ready_notifs.values())}")


# ==================== قلاب‌ها: دانهٔ نبرد ====================

async def garden_battle_drop(db, ctx, winner_id, level):
    """بعد از پیروزی نبرد فانی: سطح 8+ با شانس 15-25٪ دانه انگور (فرمان مالک)"""
    try:
        if level < config.GARDEN_DUEL_GRAPE_LVL:
            return 0
        chance = random.uniform(config.GARDEN_DUEL_GRAPE_MIN, config.GARDEN_DUEL_GRAPE_MAX) / 100.0
        if random.random() >= chance:
            return 0
        await ensure_garden(db, winner_id)
        await db.execute("UPDATE garden SET seed_grape = seed_grape + 1 WHERE user_id = ?",
                         (winner_id,))
        await db.commit()
        try:
            await ctx.bot.send_message(
                winner_id,
                "🍇 <b>غنیمت ویژهٔ نبرد!</b>\nاز جیب حریف یک <b>دانه انگور</b> افتاد — باغ فرعونت منتظر است! "
                "(انگور: 48 ساعت، فروش 550k طلا 🗿)",
                parse_mode="HTML")
        except Exception:
            pass
        return 1
    except Exception as e:
        logger.debug(f"garden_battle_drop skip: {e}")
        return 0


# ==================== فرمان ادمین: /tavarom bag ====================

async def cmd_tavarom(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/tavarom bag ±عدد — تورم باغ فرعون (فقط ادمین) — تأثیر فوری و مستقیم"""
    user = update.effective_user
    if user.id != ADMIN_ID:
        await update.message.reply_text("🗿 این فرمان فقط مال فرعون اعظم است!")
        return
    parts = (update.message.text or "").split()
    if len(parts) < 3 or parts[1].lower() not in ("bag", "باغ"):
        await update.message.reply_text(
            "📈 <b>فرمان تورم باغ فرعون</b>\n\n"
            "الگوی درست: <code>/tavarom bag +50</code> یا <code>/tavarom bag -30</code>\n"
            "(عدد فارسی یا انگلیسی؛ تأثیر فوری و مستقیم روی خرید و فروش باغ)\n\n"
            "⚠️ سیستم خودکار هم هر 48 ساعت ±50٪ یا ثابت نگه می‌دارد.\n"
            "فیلتر اقتصاد: تورم بین −50٪ تا +300٪ کلمپ می‌شود.", parse_mode="HTML")
        return
    raw = parts[2].strip().replace("－", "-").replace("＋", "+")
    _fa = {"۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4", "۵": "5",
           "۶": "6", "۷": "7", "۸": "8", "۹": "9",
           "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5",
           "٦": "6", "٧": "7", "٨": "8", "٩": "9"}
    raw = "".join(_fa.get(ch, ch) for ch in raw)
    try:
        pct = int(raw)
    except ValueError:
        await update.message.reply_text("❌ عدد فهمیدنی نیامد! مثل: <code>/tavarom bag +50</code>",
                                        parse_mode="HTML")
        return
    db = await get_db()
    try:
        own = await set_garden_inflation(db, pct, "admin_cmd")
        eff = await get_garden_inflation(db)
        note = await settings_get(db, "garden_auto_note", "")
        await db.commit()
        await update.message.reply_text(
            f"📈 <b>تورم باغ فرعون {en_num(pct)}٪ {'افزایش' if pct >= 0 else 'کاهش'} یافت!</b>\n\n"
            f"🧮 تورم اختصاصی باغ: {en_num(own)}٪\n"
            f"🌍 تورم مؤثر نهایی (جهانی + باغ): <b>{en_num(eff)}٪</b>\n"
            f"🤖 آخرین حرکت خودکار سیستم: {esc(note)}\n\n"
            "قیمت‌های فروشگاه باغ و فروش محصولات همین حالا عوض شدند 🗿", parse_mode="HTML")
    finally:
        await db.close()
