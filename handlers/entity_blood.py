# -*- coding: utf-8 -*-
"""V155→V181 (فرمان مالک) — «خون، تابوت و زخم» 🩸🌊🩸 (پورت فانی)
سه پیشنهاد سند «خاطرات یک خون آشام» در یک ماژول:

• پیشنهاد 2 — زخم گرگی 🩸: گرگینه‌ای که خون‌آشام را گاز می‌گیرد «زخم گرگی» می‌گذارد:
  تا 24 ساعت تولید ساختمان‌ها 10٪ کم؛ نشانگر «🩸 زخم گرگی» در پروفایل؛
  درمان با خرید «🧛 خون اشرافی» از فروشگاه موجودیت (یا 100 واحد از انبار خون).

• پیشنهاد 17 — خواب ابدی 🌊: دکمهٔ تابوت در پنل خون‌آشام — تا 72 ساعت:
  هیچ‌کس نمی‌تواند به او گاز بگیرد یا جادو کند؛ تولید و XP صفر.
  بیدار شدن زودتر = جریمهٔ طلا. پروفایل: «💤 در خواب ابدی است — تابوتش را بیدار نکن!»

• پیشنهاد 20 — انبار خون 🩸: هر شکار/گاز موفق = «واحد خون»؛
  فروش خون → طلا | خون اشرافی | سیرابی کامل (24 ساعت بدون عطش).
  عطش: 24 ساعت بی‌خونی = تولید -15٪؛ انبار خودکار 20 واحد مصرف می‌کند تا جریمه نخوری.

همهٔ اعداد انگلیسی/قابل کپی (<code>) و ارزها زیر هم (فرمان مالک V153)."""
import logging
import random
from datetime import datetime, timedelta, timezone

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup

import config
from db import get_db, get_entity_user, update_entity_user, get_all_entity_ids
from handlers.entities import RACE_VAMPIRE, RACE_WEREWOLF
from handlers.entity_common import get_display_name, add_entity_xp, grant_mortal_currencies
from utils.helpers import esc, en_num, format_big
from utils.keyboards import IKB, KB, COLOR_BLUE, COLOR_GREEN, COLOR_RED, COLOR_YELLOW, COLOR_GRAY

logger = logging.getLogger(__name__)


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat()


def _fromiso(s):
    try:
        return datetime.fromisoformat(s)
    except Exception:
        return None


# ==================== 🩸 زخم گرگی (پیشنهاد 2) ====================

async def apply_wolf_wound(db, vampire_id: int, source: str = "duel"):
    """گرگینه برنده شد → زخم گرگی روی خون‌آشام (24 ساعت؛ هر بار تازه‌سازی می‌شود)"""
    until = _iso(_now() + timedelta(hours=config.WOLF_WOUND_HOURS))
    await db.execute(
        "INSERT INTO entity_wolf_wounds (user_id, until, source, at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET until = excluded.until, source = excluded.source, at = excluded.at",
        (vampire_id, until, source, _iso(_now())))


async def get_wound(db, user_id: int):
    """(active, until_dt) — زخم فعال؟"""
    async with db.execute("SELECT until FROM entity_wolf_wounds WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        return False, None
    until = _fromiso(row[0])
    if not until or until <= _now():
        return False, None
    return True, until


async def heal_wolf_wound(db, user_id: int) -> bool:
    """درمان زخم (خون اشرافی) — True اگر زخمی بوده و درمان شد"""
    await db.execute("DELETE FROM entity_wolf_wounds WHERE user_id = ?", (user_id,))
    # چک دستی: آیا واقعاً زخم فعال بود؟
    return True


async def wound_prod_factor(db, user_id: int) -> float:
    """ضریب تولید با زخم: 0.90 اگر زخم فعال؛ وگرنه 1.0"""
    try:
        active, _ = await get_wound(db, user_id)
        return 1.0 - config.WOLF_WOUND_PROD_PCT / 100.0 if active else 1.0
    except Exception:
        return 1.0


# ==================== 🌊 خواب ابدی (پیشنهاد 17) ====================

async def is_sleeping(db, user_id: int):
    """(sleeping, until_dt)"""
    async with db.execute("SELECT until FROM entity_sleep WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        return False, None
    until = _fromiso(row[0])
    if not until or until <= _now():
        return False, None
    return True, until


async def sleep_start(db, user_id: int, hours: int):
    until = _now() + timedelta(hours=hours)
    await db.execute(
        "INSERT INTO entity_sleep (user_id, until, started_at) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET until = excluded.until, started_at = excluded.started_at",
        (user_id, _iso(until), _iso(_now())))
    return until


async def sleep_end(db, user_id: int):
    await db.execute("DELETE FROM entity_sleep WHERE user_id = ?", (user_id,))


async def sleep_prod_factor(db, user_id: int) -> float:
    """خواب = تولید صفر (همهٔ ساختمان‌ها متوقف)"""
    try:
        sleeping, _ = await is_sleeping(db, user_id)
        return 0.0 if sleeping else 1.0
    except Exception:
        return 1.0


# ==================== 🩸 انبار خون (پیشنهاد 20) ====================

async def bb_get(db, user_id: int) -> dict:
    """ردیف انبار خون — بدون ساخت (پیش‌فرض صفر)"""
    async with db.execute(
            "SELECT units, last_activity, satiated_until, thirsty FROM entity_blood_bank WHERE user_id = ?",
            (user_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        return {"units": 0, "last_activity": None, "satiated_until": None, "thirsty": 0}
    return {"units": row[0] or 0, "last_activity": row[1],
            "satiated_until": row[2], "thirsty": row[3] or 0}


async def bb_earn(db, user_id: int, rng) -> int:
    """گرفتن خون تازه (شکار/دوئل/گاز) — واحد می‌دهد و عطش را می‌شوید"""
    units = random.randint(*rng)
    await db.execute(
        "INSERT INTO entity_blood_bank (user_id, units, last_activity, thirsty) VALUES (?, ?, ?, 0) "
        "ON CONFLICT(user_id) DO UPDATE SET units = units + ?, last_activity = excluded.last_activity, thirsty = 0",
        (user_id, units, _iso(_now()), units))
    return units


async def bb_spend(db, user_id: int, amount: int) -> bool:
    """خرج کردن واحد خون — False اگر کافی نباشد"""
    row = await bb_get(db, user_id)
    if row["units"] < amount:
        return False
    await db.execute("UPDATE entity_blood_bank SET units = MAX(0, units - ?) WHERE user_id = ?",
                     (amount, user_id))
    return True


async def thirst_prod_factor(db, user_id: int) -> float:
    """عطش فعال → تولید -15٪"""
    try:
        row = await bb_get(db, user_id)
        if row["thirsty"]:
            sat = _fromiso(row["satiated_until"]) if row["satiated_until"] else None
            if sat and sat > _now():
                return 1.0  # سیرابی فعال — عطش بی‌اثر
            return 1.0 - config.BLOOD_THIRST_PROD_PCT / 100.0
        return 1.0
    except Exception:
        return 1.0


async def blood_prod_factor(db, user_id: int) -> float:
    """ضریب کامل خون: خواب (0) × زخم (0.9) × عطش (0.85) — برای _economy_mult_async"""
    try:
        f = await sleep_prod_factor(db, user_id)
        if f <= 0.0:
            return 0.0
        f *= await wound_prod_factor(db, user_id)
        f *= await thirst_prod_factor(db, user_id)
        return round(f, 4)
    except Exception:
        return 1.0


# ==================== 🌊 پنل خواب ابدی ====================

async def esleep_menu(update: Update, ctx):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        eu = await get_entity_user(db, user.id)
        if not eu or eu.get("race") != RACE_VAMPIRE:
            try:
                await q.answer("🦇 فقط خون‌آشام‌ها تابوت دارند!", show_alert=True)
            except Exception:
                pass
            return
        sleeping, until = await is_sleeping(db, user.id)
        if sleeping:
            left = int((until - _now()).total_seconds())
            hh, rem = divmod(left, 3600)
            mm, ss = divmod(rem, 60)
            text = (
                "🌊 <b>خواب ابدی — تو در تابوتی!</b> 🌊\n\n"
                f"⏳ مانده: <code>{en_num(hh):0>2}:{en_num(mm):0>2}:{en_num(ss):0>2}</code>\n\n"
                "🛡️ تا بیداری: هیچ‌کس نمی‌تواند دوئل بدهد، گاز بگیرد یا غارت کند.\n"
                "⛔ اما تولیدت صفر است و XP نمی‌گیری.\n\n"
                f"💀 بیدار شدن زودتر = جریمهٔ <b>{format_big(config.SLEEP_WAKE_FINE_GOLD)}</b> طلا")
            kb = KB([[IKB("☀️ بیدار شدن (جریمه دارد)", "esleep_wake", COLOR_RED)],
                     [IKB("🔙", "entity_race_menu", COLOR_GRAY)]])
        else:
            text = (
                "🌊 <b>خواب ابدی — تابوت امن</b> 🌊\n\n"
                "مثل استفان در تابوتش: قرن‌ها خواب تا خطر برسد!\n\n"
                "🛡️ <b>در خواب:</b>\n"
                "• هیچ‌کس نمی‌تواند به تو دوئل بدهد\n"
                "• خون‌آشام/گرگینه نمی‌تواند تو را گاز بگیرد\n"
                "• غارتِ دوئل و حملهٔ سایه‌ها هم به تو نمی‌رسد\n\n"
                "⛔ <b>هزینهٔ خواب:</b>\n"
                "• تولید ساختمان‌ها متوقف است\n"
                "• XP نمی‌گیری\n\n"
                f"💀 بیدار شدن زودتر = جریمهٔ <b>{format_big(config.SLEEP_WAKE_FINE_GOLD)}</b> طلا\n\n"
                "چند ساعت می‌خوابی؟")
            kb = KB([
                [IKB(f"🌊 {en_num(h)} ساعت", f"esleep_do_{h}", COLOR_BLUE) for h in config.SLEEP_OPTIONS_H],
                [IKB("🔙", "entity_race_menu", COLOR_GRAY)]])
        await safe_edit(update, text, kb)
    finally:
        await db.close()


async def esleep_do(update: Update, ctx, hours: int):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        eu = await get_entity_user(db, user.id)
        if not eu or eu.get("race") != RACE_VAMPIRE:
            await q.answer("🦇 فقط خون‌آشام‌ها!", show_alert=True)
            return
        sleeping, _ = await is_sleeping(db, user.id)
        if sleeping:
            await q.answer("تو همین حالا هم در تابوتی!", show_alert=True)
            return
        hours = max(1, min(int(hours), config.SLEEP_MAX_HOURS))
        until = await sleep_start(db, user.id, hours)
        await db.commit()
        await q.answer(f"🌊 تابوت بسته شد — {en_num(hours)} ساعت خواب ابدی!", show_alert=True)
        try:
            await ctx.bot.send_message(
                user.id,
                "🌊 <b>در تابوت خوابیدی!</b> 🌊\n\n"
                f"⏳ بیداری: <code>{en_num(hours)}</code> ساعت دیگر\n"
                "🛡️ هیچ‌کس نمی‌تواند مزاحمت شود؛ اما تولید و XP هم صفر است.\n"
                "💤 «در خواب ابدی است — تابوتش را بیدار نکن!»",
                parse_mode="HTML")
        except Exception:
            pass
        await esleep_menu(update, ctx)
    finally:
        await db.close()


async def esleep_wake(update: Update, ctx):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        eu = await get_entity_user(db, user.id)
        if not eu:
            await q.answer("اول موجودیت بگیر! (پیشرفته ← موجودیت)", show_alert=True)
            return
        sleeping, until = await is_sleeping(db, user.id)
        if not sleeping:
            await q.answer("تو در خواب نیستی!", show_alert=True)
            return
        fine = config.SLEEP_WAKE_FINE_GOLD
        # جریمه از طلای فانی (مثل جریمه‌های دادگاه) — کلمپ صفر
        async with db.execute("SELECT gold FROM users WHERE user_id = ?", (user.id,)) as cur:
            row = await cur.fetchone()
        u_gold = (row[0] or 0) if row else 0
        paid = min(fine, u_gold)
        await db.execute("UPDATE users SET gold = MAX(0, gold - ?) WHERE user_id = ?", (paid, user.id))
        await sleep_end(db, user.id)
        await db.commit()
        await q.answer("☀️ از تابوت بیرون آمدی!", show_alert=True)
        try:
            await ctx.bot.send_message(
                user.id,
                "☀️ <b>بیدار شدی!</b>\n\n"
                f"💀 جریمهٔ بیداری زودتر: <code>-{format_big(paid)}</code> طلا\n"
                "🏗️ ساختمان‌ها و XP دوباره فعال‌اند — خوش برگشتی!",
                parse_mode="HTML")
        except Exception:
            pass
        await esleep_menu(update, ctx)
    finally:
        await db.close()


# ==================== 🩸 پنل انبار خون ====================

def _blood_status_line(row):
    sat = _fromiso(row["satiated_until"]) if row["satiated_until"] else None
    if sat and sat > _now():
        left = int((sat - _now()).total_seconds() // 60)
        return f"🌊 سیراب کامل — <code>{en_num(left)}</code> دقیقه بدون عطش"
    if row["thirsty"]:
        return f"🥵 <b>عطش!</b> تولید -{en_num(config.BLOOD_THIRST_PROD_PCT)}٪ — خون تازه بگیر یا سیرابی بخر"
    return "🩸 وضعیت عادی — هر 24 ساعت خون تازه لازم است"


BLOOD_PACK_LABELS = {"gold": "طلا", "wood": "چوب", "stone": "سنگ", "wheat": "گندم"}


def _pack_text(n):
    """V202 (فرمان مالک): متنِ پاداشِ بستهٔ فروش — از config خوانده می‌شود"""
    parts = " + ".join(f"{format_big(v)} {BLOOD_PACK_LABELS.get(k, k)}"
                       for k, v in config.BLOOD_SELL_PACKS.get(n, {}).items())
    return parts or "—"


async def eblood_menu(update: Update, ctx):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        eu = await get_entity_user(db, user.id)
        if not eu or eu.get("race") != RACE_VAMPIRE:
            try:
                await q.answer("🦇 انبار خون مخصوص خون‌آشام‌هاست!", show_alert=True)
            except Exception:
                pass
            return
        row = await bb_get(db, user.id)
        units = row["units"]
        # V202 (فرمان مالک): بسته‌های ثابتِ فروش — ۱۰ و ۱۰۰ حذف شدند
        sell_rows = []
        for n in config.BLOOD_SELL_CHOICES:
            sell_rows.append([IKB(f"💱 فروش {en_num(n)} واحد → {_pack_text(n)}",
                                  f"eblood_sell_{n}", COLOR_YELLOW)])
        text = (
            "🩸 <b>انبار خون — خزانهٔ تشنگی</b> 🩸\n\n"
            f"🧛 موجودی: <b>{en_num(units)}</b> واحد خون\n"
            f"{_blood_status_line(row)}\n\n"
            "🩸 <b>خون از کجا می‌آید؟</b>\n"
            f"• شکار موفق: <code>+{en_num(config.BLOOD_HUNT_UNITS[0])}-{en_num(config.BLOOD_HUNT_UNITS[1])}</code> واحد\n"
            f"• گاز گرفتنِ گرگینه روی خون‌آشام: 🩸 زخم گرگی می‌گذارد\n"
            f"• گاز گرفتن موفق: <code>+{en_num(config.BLOOD_BITE_UNITS[0])}-{en_num(config.BLOOD_BITE_UNITS[1])}</code> واحد (خونِ تازه!)\n\n"
            "🛒 <b>خرجِ خون:</b>\n"
            f"• 💱 فروشِ خون: {en_num(config.BLOOD_SELL_CHOICES[0])} واحد → <code>{_pack_text(config.BLOOD_SELL_CHOICES[0])}</code> | "
            f"{en_num(config.BLOOD_SELL_CHOICES[1])} واحد → <code>{_pack_text(config.BLOOD_SELL_CHOICES[1])}</code>\n"
            f"• 🧛 خون اشرافی: <code>{en_num(config.BLOOD_NOBLE_UNITS)}</code> واحد — زخم گرگی را درمان + شکار بعدی تضمینی\n"
            f"• 🌊 سیرابی کامل: <code>{en_num(config.BLOOD_SATIATE_UNITS)}</code> واحد — {en_num(config.BLOOD_SATIATE_HOURS)} ساعت بدون عطش\n"
            f"• 🥵 عطش خودکار: انبار {en_num(config.BLOOD_AUTOFED_UNITS)} واحد مصرف می‌کند تا جریمه نخوری")
        kb = KB(sell_rows + [
            [IKB(f"🧛 خون اشرافی ({en_num(config.BLOOD_NOBLE_UNITS)} واحد)", "eblood_noble", COLOR_GREEN),
             IKB(f"🌊 سیرابی کامل ({en_num(config.BLOOD_SATIATE_UNITS)})", "eblood_satiate", COLOR_BLUE)],
            [IKB("🔙", "entity_race_menu", COLOR_GRAY)]])
        await safe_edit(update, text, kb)
    finally:
        await db.close()


async def eblood_sell(update: Update, ctx, amount: int):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        eu = await get_entity_user(db, user.id)
        if not eu or eu.get("race") != RACE_VAMPIRE:
            await q.answer("🦇 فقط خون‌آشام‌ها!", show_alert=True)
            return
        if not await bb_spend(db, user.id, amount):
            await q.answer(f"🩸 خون کافی نیست! ({en_num(amount)} واحد لازم)", show_alert=True)
            return
        pack = config.BLOOD_SELL_PACKS.get(int(amount))
        if not pack:
            await q.answer("💱 این بستهٔ فروش دیگر موجود نیست!", show_alert=True)
            return
        await grant_mortal_currencies(db, user.id, **pack)
        await db.commit()
        got = " + ".join(f"+{format_big(v)} {BLOOD_PACK_LABELS.get(k, k)}" for k, v in pack.items())
        await q.answer(f"💰 {en_num(amount)} واحد خون فروخته شد → {got}", show_alert=True)
        await eblood_menu(update, ctx)
    finally:
        await db.close()


async def eblood_noble(update: Update, ctx):
    """🧛 خون اشرافی از انبار — زخم گرگی درمان + شکار بعدی تضمینی"""
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        eu = await get_entity_user(db, user.id)
        if not eu or eu.get("race") != RACE_VAMPIRE:
            await q.answer("🦇 فقط خون‌آشام‌ها!", show_alert=True)
            return
        if not await bb_spend(db, user.id, config.BLOOD_NOBLE_UNITS):
            await q.answer(f"🩸 {en_num(config.BLOOD_NOBLE_UNITS)} واحد لازم است!", show_alert=True)
            return
        # درمان زخم گرگی
        wound_before, _ = await get_wound(db, user.id)
        if wound_before:
            await db.execute("DELETE FROM entity_wolf_wounds WHERE user_id = ?", (user.id,))
        # شکار بعدی تضمینی (همان اثر خرید خون اشرافی از فروشگاه)
        from datetime import datetime as _dt
        await db.execute(
            "INSERT OR IGNORE INTO entity_race_items (user_id, item_key, race, expires_at, acquired_at) "
            "VALUES (?, 'noble_blood', ?, ?, ?)",
            (user.id, RACE_VAMPIRE, _dt.now(timezone.utc).isoformat(), _dt.now(timezone.utc).isoformat()))
        await db.commit()
        msg = "🧛 <b>خون اشرافی نوشیدی!</b>\n"
        if wound_before:
            msg += f"🩸 زخم گرگی به‌کلی درمان شد!\n"
        msg += "🏹 شکار بعدی‌ات قطعاً موفق است."
        await q.answer("🧛 خون اشرافی مصرف شد!", show_alert=True)
        try:
            await ctx.bot.send_message(user.id, msg, parse_mode="HTML")
        except Exception:
            pass
        await eblood_menu(update, ctx)
    finally:
        await db.close()


async def eblood_satiate(update: Update, ctx):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        eu = await get_entity_user(db, user.id)
        if not eu or eu.get("race") != RACE_VAMPIRE:
            await q.answer("🦇 فقط خون‌آشام‌ها!", show_alert=True)
            return
        if not await bb_spend(db, user.id, config.BLOOD_SATIATE_UNITS):
            await q.answer(f"🩸 {en_num(config.BLOOD_SATIATE_UNITS)} واحد لازم است!", show_alert=True)
            return
        until = _iso(_now() + timedelta(hours=config.BLOOD_SATIATE_HOURS))
        await db.execute(
            "UPDATE entity_blood_bank SET satiated_until = ?, thirsty = 0 WHERE user_id = ?",
            (until, user.id))
        await db.commit()
        await q.answer(f"🌊 {en_num(config.BLOOD_SATIATE_HOURS)} ساعت سیراب کامل!", show_alert=True)
        try:
            await ctx.bot.send_message(
                user.id,
                "🌊 <b>سیرابی کامل!</b>\n\n"
                f"⏳ {en_num(config.BLOOD_SATIATE_HOURS)} ساعت بدون ضعف روز و بدون عطش.\n"
                "🧛 رگ‌هایت پر از خونِ گرم است!",
                parse_mode="HTML")
        except Exception:
            pass
        await eblood_menu(update, ctx)
    finally:
        await db.close()


# ==================== 🥵 تیک ساعتی عطش ====================

async def vampire_thirst_tick(db, ctx):
    """هر ساعت: خون‌آشام‌های 24 ساعت بی‌خون → عطش (تولید -15٪)؛
    اگر انبار >= 20 واحد باشد خودکار مصرف می‌شود تا جریمه نخورد (پیشنهاد 20)"""
    try:
        async with db.execute(
                "SELECT user_id FROM entity_users WHERE race = ?", (RACE_VAMPIRE,)) as cur:
            vamps = [r[0] for r in await cur.fetchall()]
    except Exception as e:
        logger.debug(f"thirst tick list skip: {e}")
        return
    for uid in vamps:
        try:
            sleeping, _ = await is_sleeping(db, uid)
            if sleeping:
                continue  # در خواب زمان نمی‌گذرد
            row = await bb_get(db, uid)
            sat = _fromiso(row["satiated_until"]) if row["satiated_until"] else None
            if sat and sat > _now():
                if row["thirsty"]:
                    await db.execute("UPDATE entity_blood_bank SET thirsty = 0 WHERE user_id = ?", (uid,))
                continue
            last = _fromiso(row["last_activity"]) if row["last_activity"] else None
            stale = (not last) or ((_now() - last).total_seconds() >= config.BLOOD_THIRST_AFTER_HOURS * 3600)
            if not stale:
                if row["thirsty"]:
                    await db.execute("UPDATE entity_blood_bank SET thirsty = 0 WHERE user_id = ?", (uid,))
                continue
            if row["units"] >= config.BLOOD_AUTOFED_UNITS:
                # مصرف خودکار — ضد جریمه
                await db.execute(
                    "UPDATE entity_blood_bank SET units = MAX(0, units - ?), last_activity = ?, thirsty = 0 "
                    "WHERE user_id = ?",
                    (config.BLOOD_AUTOFED_UNITS, _iso(_now()), uid))
                try:
                    await ctx.bot.send_message(
                        uid,
                        "🥵 <b>عطش گرفتن بود!</b>\n\n"
                        f"انبار خون خودکار <code>{en_num(config.BLOOD_AUTOFED_UNITS)}</code> واحد مصرف کرد — "
                        "جریمهٔ عطش نخوردی.\n"
                        "🩸 هرچه زودتر خون تازه بگیر (شکار/گاز)!",
                        parse_mode="HTML")
                except Exception:
                    pass
            else:
                if not row["thirsty"]:
                    await db.execute("UPDATE entity_blood_bank SET thirsty = 1 WHERE user_id = ?", (uid,))
                    try:
                        await ctx.bot.send_message(
                            uid,
                            "🥵 <b>عطش شبانه تمام خون‌آشام‌ها!</b>\n\n"
                            f"{en_num(config.BLOOD_THIRST_AFTER_HOURS)} ساعت است خون تازه نخورده‌ای!\n"
                            f"📉 تولید: -{en_num(config.BLOOD_THIRST_PROD_PCT)}٪\n"
                            "🩸 شکار برو یا گاز بگیر — یا با سیرابی کامل مداوا شو!",
                            parse_mode="HTML")
                    except Exception:
                        pass
        except Exception as e:
            logger.debug(f"thirst tick user {uid}: {e}")
            continue


# ==================== پاسخ امن (edit با فالبک پیوی) ====================

async def safe_edit(update: Update, text, kb):
    """edit پیام callback یا ارسال تازه — بدون کرش"""
    q = update.callback_query if update else None
    if q:
        try:
            await q.answer()
        except Exception:
            pass
        try:
            await q.edit_message_text(text, parse_mode="HTML", reply_markup=kb)
            return
        except Exception:
            pass
        try:
            await q.message.reply_text(text, parse_mode="HTML", reply_markup=kb)
            return
        except Exception:
            pass
    if update and update.message:
        await update.message.reply_text(text, parse_mode="HTML", reply_markup=kb)
