# -*- coding: utf-8 -*-
"""V176→V177→V181: جادوگر — موجودیت سوم (پورت فانی — فرمان مالک)
• انرژی و قدرت هر دو حداکثر ۲۰۰٪؛ با هر جادو مصرف می‌شوند
• قدرت هر دقیقه خودکار ۰.۵٪ برمی‌گردد (تا سقف)؛ انرژی فقط از فروشگاه فانی (دستهٔ «موجودیت»)
• دستور «جادو» با ریپلای روی کاربر — فانی/خون‌آشام/گرگینه همه جادو می‌شوند
• کول‌داون ۱۰ تا ۱۵ دقیقه — با فعالیت جادویی کم می‌شود

V177 (فرمان مالک): نتایج جادو — «عین خون آشام ۶ اتفاق می‌افته 🗿 و 150 اتفاق واسه جادوگر هم بنویس 😌»
• آیین جادو = عین ساختار گاز گرفتن: انیمیشن ۶ اتفاق × ۱۰ ثانیه (۵ اتفاق از بانک ۱۵۰تایی جادوگر
  + پیام ششم = فرودِ طلسم) — handlers/entity_wizard_events.py
• غارت دارایی هدف: ۴٪ طلا + ۷٪ گندم + ۴٪ سنگ + ۵٪ چوب — همه فقط به جادوگر می‌رسد
• جایزهٔ حدودی (V181 — ارز فانی): طلا 2M-7M | سنگ 500K-1.5M | گندم 5M-20M | اعتبار 50K-100K
• خون‌آشام/گرگینه: هر سطح بالاترِ هدف = ۱٪ جایزهٔ بیشتر (سطح ۳۵ → ×۱٫۳۵)"""
import asyncio
import json
import logging
import random
import time
from datetime import datetime, timezone

from telegram import Update
from telegram.ext import ContextTypes

import config
from config import ADMIN_ID
from db import get_db, get_user, get_entity_user, get_player_level_safe
from handlers.entities import (RACE_WEREWOLF, RACE_VAMPIRE, RACE_WIZARD, RACE_BALANCE,
                               WIZARD_MAX_PCT, WIZARD_POWER_REGEN_PER_MIN, WIZARD_SPELL_TEXT,
                               WIZARD_COSTS, wizard_spell_cost, wizard_cooldown_minutes)
from handlers.entity_wizard_events import (WIZARD_EVENTS, WIZ_FINALE_TITLE, WIZ_FINALE_LINE,
                                           WIZ_SPELL_TITLE)
from handlers.entity_common import get_display_name, grant_mortal_currencies, spawn_ritual
from utils.helpers import en_num, esc, format_big

logger = logging.getLogger(__name__)

WIZ_SPELL_EFFECT_MINUTES = 30  # مدت ثبت افسون روی هدف
SEP = "⎯" * 22

# جادوهای در جریان — ضد تداخل همزمان (عین ACTIVE_BITES)
ACTIVE_SPELLS = set()

# غارت هدف — (ستون users، درصد، آیکن، نام)
WIZ_LOOT_LINES = (
    ("gold",  config.WIZ_LOOT_GOLD_PCT,  "💰", "طلا"),
    ("wheat", config.WIZ_LOOT_WHEAT_PCT, "🌾", "گندم"),
    ("stone", config.WIZ_LOOT_STONE_PCT, "🪨", "سنگ"),
    ("wood",  config.WIZ_LOOT_WOOD_PCT,  "🪵", "چوب"),
)

# جایزه — V181: (ستون فانی users، بازهٔ config، آیکن، نام)
WIZ_REWARD_LINES = (
    ("gold",   config.WIZ_REWARD_GOLD,   "💰", "طلا"),
    ("stone",  config.WIZ_REWARD_STONE,  "🪨", "سنگ"),
    ("wheat",  config.WIZ_REWARD_WHEAT,  "🌾", "گندم"),
    ("credit", config.WIZ_REWARD_CREDIT, "⭐", "اعتبار"),
)


async def ensure_wizard_tables(db):
    await db.execute("""CREATE TABLE IF NOT EXISTS entity_wizards (
        user_id INTEGER PRIMARY KEY,
        energy REAL DEFAULT 200.0,
        power REAL DEFAULT 200.0,
        last_regen_ts INTEGER DEFAULT 0,
        last_spell_ts INTEGER DEFAULT 0,
        spell_activity INTEGER DEFAULT 0,
        casts_total INTEGER DEFAULT 0)""")
    await db.execute("""CREATE TABLE IF NOT EXISTS entity_spells (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        wizard_id INTEGER, target_id INTEGER,
        kind TEXT, ts INTEGER, expires_ts INTEGER)""")
    # V177: ستون غنائم جادو (JSON) — برای جدول‌های ساخته‌شده در نسخه‌های قبل
    try:
        await db.execute("ALTER TABLE entity_spells ADD COLUMN rewards TEXT")
    except Exception:
        pass


def _now():
    return int(time.time())


async def wizard_state(db, user_id):
    """وضعیت جادوگر + شارژ خودکار قدرت (۰.۵٪ هر دقیقه — تنبل اما دقیق)"""
    await ensure_wizard_tables(db)
    row = (await (await db.execute("SELECT user_id, energy, power, last_regen_ts, last_spell_ts,"
                                   " spell_activity, casts_total FROM entity_wizards WHERE user_id = ?",
                                   (user_id,))).fetchone())
    if not row:
        await db.execute("INSERT OR IGNORE INTO entity_wizards (user_id, energy, power,"
                         " last_regen_ts) VALUES (?, 200.0, 200.0, ?)", (user_id, _now()))
        row = (await (await db.execute("SELECT user_id, energy, power, last_regen_ts, last_spell_ts,"
                                       " spell_activity, casts_total FROM entity_wizards WHERE user_id = ?",
                                       (user_id,))).fetchone())
    cols = ("user_id", "energy", "power", "last_regen_ts", "last_spell_ts", "spell_activity", "casts_total")
    w = dict(zip(cols, row))
    ts = w.get("last_regen_ts") or 0
    if ts <= 0:
        await db.execute("UPDATE entity_wizards SET last_regen_ts = ? WHERE user_id = ?", (_now(), user_id))
        w["last_regen_ts"] = _now()
        return w
    elapsed_min = max(0, (_now() - ts) // 60)
    if elapsed_min > 0 and w["power"] < WIZARD_MAX_PCT:
        new_power = min(WIZARD_MAX_PCT, w["power"] + elapsed_min * WIZARD_POWER_REGEN_PER_MIN)
        await db.execute("UPDATE entity_wizards SET power = ?, last_regen_ts = ? WHERE user_id = ?",
                         (new_power, _now(), user_id))
        w["power"] = new_power
        w["last_regen_ts"] = _now()
    return w


def _kind_of_target(tu, teu):
    """نوع هدف: فانی / خون‌آشام / گرگینه (جادوگرِ هدف = فانی عادی)"""
    if teu and teu.get("race") == RACE_VAMPIRE:
        return "vampire"
    if teu and teu.get("race") == RACE_WEREWOLF:
        return "werewolf"
    return "fani"


def wiz_reward_scale(kind, target_level):
    """ضریب جایزه: خون‌آشام/گرگینه = ۱ + ۱٪ × سطحِ هدف؛ فانی عادی = ۱ (فرمان مالک)"""
    if kind in ("vampire", "werewolf"):
        return 1.0 + max(0, int(target_level)) * config.WIZ_LEVEL_BONUS_PCT
    return 1.0


def roll_wiz_rewards(kind, target_level):
    """جایزهٔ حدودی جادو — ارز فانی؛ خون‌آشام/گرگینه ضریب سطح می‌گیرند"""
    sc = wiz_reward_scale(kind, target_level)
    rw = {}
    for key, rng, _icon, _name in WIZ_REWARD_LINES:
        rw[key] = int(random.randint(rng[0], rng[1]) * sc)
    rw["_scale"] = sc
    return rw


def roll_wiz_loot(tu):
    """غارت دارایی هدف — ۴٪ طلا / ۷٪ گندم / ۴٪ سنگ / ۵٪ چوب (فرمان مالک)"""
    loot = {}
    for key, pct, _icon, _name in WIZ_LOOT_LINES:
        have = int((tu or {}).get(key) or 0)
        loot[key] = int(have * pct)
    return loot


def _rewards_block(rw):
    """غنائم — اعداد انگلیسی قابل کپی (فرمان مالک)"""
    lines = ["🪄 <b>غنائم جادوگر:</b>"]
    for key, _rng, icon, name in WIZ_REWARD_LINES:
        lines.append(f"  {icon} {name}: <code>+{format_big(rw[key])}</code>")
    return "\n".join(lines)


def _loot_block(loot, sign="+", title="🪄 <b>غارت امپراطوری:</b>"):
    lines = [title]
    for key, _pct, icon, name in WIZ_LOOT_LINES:
        if loot.get(key):
            lines.append(f"  {icon} {name}: <code>{sign}{format_big(loot[key])}</code>")
    if len(lines) == 1:
        lines.append("  (انبار هدف خالی بود)")
    return "\n".join(lines)


def _scale_note(rw):
    sc = rw.get("_scale") or 1.0
    if sc > 1.0:
        return (f"\n🦇 <b>موجودِ سطح‌بالا — جایزه ×{sc:.2f}</b> "
                f"(هر سطح بالاتر +{en_num(int(round((sc - 1) * 100)))}٪)")
    return ""


async def wizard_line(db, user_id):
    """خط وضعیت جادوگر برای منوی موجودیت/پروفایل"""
    w = await wizard_state(db, user_id)
    return (f"🧙 جادوگر — ✨ انرژی: <b>{w['energy']:.1f}٪</b> | 🔮 قدرت: <b>{w['power']:.1f}٪</b>\n"
            f"🪄 دستور جادو: روی پیام کاربر ریپلای کن و بنویس <code>{WIZARD_SPELL_TEXT}</code>")


def _now_hms():
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


async def wizard_spell_entry(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دستور متنی «جادو» — با ریپلای: آیین کامل جادو؛ بدون ریپلای: راهنما"""
    user = update.effective_user
    msg = update.message
    rtm = msg.reply_to_message if msg else None
    if not (rtm and rtm.from_user and not rtm.from_user.is_bot):
        await msg.reply_text(
            "🪄 <b>جادوگر — آیین شن و طلسم</b>\n\n"
            "روی پیام کاربری که می‌خواهی جادو کنی <b>ریپلای</b> کن و بنویس:\n"
            f"<code>{WIZARD_SPELL_TEXT}</code>\n\n"
            "✨ هر جادو انرژی و قدرت مصرف می‌کند؛ قدرت هر دقیقه ۰٫۵٪ شارژ می‌شود و انرژی از فروشگاه فانی (دستهٔ «موجودیت») خریداری می‌شود.\n"
            "🪄 نتیجهٔ جادو: <b>عین آیین گاز گرفتن — ۶ اتفاق</b>؛ غارت ۴٪ طلا، ۷٪ گندم، ۴٪ سنگ و ۵٪ چوبِ هدف "
            "+ جایزهٔ (طلا 2M-7M، سنگ 500K-1.5M، گندم 5M-20M، اعتبار 50K-100K)\n"
            "🦇 روی خون‌آشام/گرگینه هر سطح بالاتر = ۱٪ جایزهٔ بیشتر!",
            parse_mode="HTML")
        return
    target_id = rtm.from_user.id
    if target_id == user.id:
        await msg.reply_text("🪄 جادوگر خودش را جادو نمی‌کند!", parse_mode="HTML")
        return
    db = await get_db()
    try:
        eu = await get_entity_user(db, user.id)
        if not eu or eu.get("race") != RACE_WIZARD:
            await msg.reply_text("🪄 فقط <b>جادوگرها</b> جادو می‌کنند! موجودیت تو جادوگر نیست.", parse_mode="HTML")
            return
        w = await wizard_state(db, user.id)
        # کول‌داون
        cd_min = wizard_cooldown_minutes(w.get("spell_activity") or 0)
        since = _now() - (w.get("last_spell_ts") or 0)
        if w.get("last_spell_ts") and since < cd_min * 60:
            left = int(cd_min * 60 - since)
            await msg.reply_text(
                f"⏳ <b>چوب جادویت هنوز خنک نمی‌شود!</b>\n⏰ {left // 60} دقیقه و {left % 60} ثانیه دیگر (کول‌داون فعلی: {cd_min:.1f} دقیقه)",
                parse_mode="HTML")
            return
        if user.id in ACTIVE_SPELLS or target_id in ACTIVE_SPELLS:
            await msg.reply_text("⏳ یکی از دو طرف درگیرِ آیینِ دیگری است!", parse_mode="HTML")
            return
        teu = await get_entity_user(db, target_id)
        tu = await get_user(db, target_id)
        if not tu:
            await msg.reply_text("❓ این کاربر در امپراطوری ثبت نیست.", parse_mode="HTML")
            return
        t_level = get_player_level_safe(tu, target_id)
        kind = _kind_of_target(tu, teu)
        cost_p, cost_e = wizard_spell_cost(kind, t_level)
        if w["power"] < cost_p or w["energy"] < cost_e:
            short = []
            if w["power"] < cost_p:
                short.append(f"🔮 قدرت: داری {w['power']:.1f}٪ — لازم {cost_p:.2f}٪")
            if w["energy"] < cost_e:
                short.append(f"✨ انرژی: داری {w['energy']:.1f}٪ — لازم {cost_e:.2f}٪")
            await msg.reply_text("🌀 <b>جادو نیمه‌کاره ماند — جادوگر خالی است!</b>\n" + "\n".join(short) +
                                 "\n\n💡 قدرت خودش شارژ می‌شود؛ انرژی از فروشگاه فانی ← دستهٔ «موجودیت».",
                                 parse_mode="HTML")
            return
        # ---- غنائم و غارت قبل از آیین (عین گاز گرفتن) ----
        rw = roll_wiz_rewards(kind, t_level)
        # غارت از خوانش تازهٔ دارایی هدف (عین خوانش تازهٔ گاز گرفتن)
        async with db.execute("SELECT gold, wheat, stone, wood FROM users WHERE user_id = ?", (target_id,)) as cur:
            t_res = await cur.fetchone()
        fresh = dict(zip(("gold", "wheat", "stone", "wood"), t_res)) if t_res else {}
        loot = roll_wiz_loot(fresh)
        # کسر غارت از دارایی هدف — همان لحظه
        victim_loss = {}
        for key, _pct, _icon, _name in WIZ_LOOT_LINES:
            take = int(loot.get(key) or 0)
            if take > 0:
                victim_loss[key] = take
        if victim_loss:
            sets = ", ".join(f"{k} = MAX(0, {k} - ?)" for k in victim_loss)
            await db.execute(f"UPDATE users SET {sets} WHERE user_id = ?", (*victim_loss.values(), target_id))
        # ثبت افسون + غنائم
        w2 = await wizard_state(db, user.id)
        new_activity = max(0, (w2.get("spell_activity") or 0) - ((_now() - (w2.get("last_spell_ts") or _now())) // 86400) * 10) + 1
        await db.execute(
            "UPDATE entity_wizards SET power = power - ?, energy = energy - ?, last_spell_ts = ?,"
            " spell_activity = ?, casts_total = casts_total + 1 WHERE user_id = ?",
            (cost_p, cost_e, _now(), new_activity, user.id))
        await db.execute(
            "INSERT INTO entity_spells (wizard_id, target_id, kind, ts, expires_ts, rewards) VALUES (?, ?, ?, ?, ?, ?)",
            (user.id, target_id, kind, _now(), _now() + WIZ_SPELL_EFFECT_MINUTES * 60,
             json.dumps({k: v for k, v in rw.items()}, ensure_ascii=False)))
        await db.commit()
        cname = WIZARD_COSTS[kind]["label"]
        victim_name = await get_display_name(db, target_id)
        wizard_name = await get_display_name(db, user.id)
        ACTIVE_SPELLS.add(user.id)
        ACTIVE_SPELLS.add(target_id)
        logger.info(f"WIZARD SPELL: {user.id} -> {target_id} kind={kind} cost=({cost_p:.2f},{cost_e:.2f}) "
                    f"scale={rw.get('_scale'):.2f} loot={victim_loss} rewards_gold={rw['gold']}")
        # V202-FREEZEFIX (فرمان مالک): آیین در تسکِ مستقل — هندلر فوری برمی‌گردد، بات متوقف نمی‌ماند
        def _spell_cleanup(_t):
            ACTIVE_SPELLS.discard(user.id)
            ACTIVE_SPELLS.discard(target_id)
        spawn_ritual(_run_spell(update, ctx, user.id, wizard_name, target_id, victim_name,
                                kind, cname, t_level, rw, loot, victim_loss, cost_p, cost_e,
                                w2, new_activity)
                     ).add_done_callback(_spell_cleanup)
    except Exception as e:
        logger.error(f"wizard_spell error: {e}", exc_info=True)
        try:
            await msg.reply_text("🌀 خطا در آیین شن — دوباره تلاش کن.", parse_mode="HTML")
        except Exception:
            pass
    finally:
        await db.close()


async def _run_spell(update, ctx, user_id, wizard_name, target_id, victim_name,
                     kind, cname, t_level, rw, loot, victim_loss, cost_p, cost_e,
                     w2, new_activity):
    """آیین کامل جادو — عین گاز گرفتن: انیمیشن ۶ اتفاق × ۱۰ ثانیه → اعطای غنائم → پیام نهایی"""
    msg = update.message
    race_icon = "🧙"
    # ---- انیمیشن: ۶ اتفاق × ۱۰ ثانیه (۵ اتفاق + فرودِ طلسم) ----
    pool = list(WIZARD_EVENTS)
    random.shuffle(pool)
    try:
        anim = await asyncio.wait_for(msg.reply_text("🌀...", parse_mode="HTML"), timeout=30)
    except Exception:
        anim = None
    total = config.WIZ_SPELL_STAGES
    for stage in range(1, total + 1):
        remain_s = (total - stage) * config.WIZ_SPELL_STAGE_INTERVAL
        mm, ss = divmod(remain_s, 60)
        if stage < total:
            event = pool[stage - 1]
            text = (
                f"{race_icon} <b>{WIZ_SPELL_TITLE}</b>\n"
                f"🎯 هدف: {victim_name} | 🪄 جادوگر: {wizard_name}\n"
                f"{SEP}\n"
                f"⚡ <b>اتفاق {en_num(stage)}/{en_num(total)}</b> — ⏳ {en_num(mm):0>2}:{en_num(ss):0>2} تا پایان\n"
                f"{SEP}\n"
                f"{esc(event)}")
        else:
            text = (
                f"{race_icon} <b>{WIZ_SPELL_TITLE} — پایانِ آیین</b>\n"
                f"🎯 هدف: {victim_name} | 🪄 جادوگر: {wizard_name}\n"
                f"{SEP}\n"
                f"{WIZ_FINALE_TITLE}\n"
                f"{esc(WIZ_FINALE_LINE)}\n"
                f"{SEP}\n"
                f"🕐 ساعت فرودِ جادو: <code>{_now_hms()}</code>")
        if anim:
            try:
                await asyncio.wait_for(anim.edit_text(text, parse_mode="HTML"), timeout=30)
            except Exception:
                anim = None
        if stage < total:
            await asyncio.sleep(config.WIZ_SPELL_STAGE_INTERVAL)

    # ---- اعطای غنائم به جادوگر (بعد از آیین — عین گاز گرفتن؛ V181 ارز فانی) ----
    db2 = await get_db()
    try:
        await grant_mortal_currencies(db2, user_id, **{k: rw.get(k, 0) for k, _r, _i, _n in WIZ_REWARD_LINES})
        # غارت — به حساب جادوگر («طلاها فقط به جادوگر می‌رسند»)
        if victim_loss:
            sets = ", ".join(f"{k} = {k} + ?" for k in victim_loss)
            await db2.execute(f"UPDATE users SET {sets} WHERE user_id = ?",
                              (*victim_loss.values(), user_id))
        await db2.commit()
    finally:
        await db2.close()

    # ---- پیام نهایی گروه ----
    loss_block = ""
    if victim_loss:
        loss_lines = []
        for key, _pct, icon, name in WIZ_LOOT_LINES:
            if key in victim_loss:
                loss_lines.append(f"  {icon} {name}: <code>-{format_big(victim_loss[key])}</code>")
        loss_block = "💸 <b>آنچه از قربانی رفت:</b>\n" + "\n".join(loss_lines) + "\n"
    final_group = (
        f"{race_icon} <b>جادو تمام شد — طلسم نشست</b>\n"
        f"🎯 {victim_name} | 🪄 {wizard_name} ({cname} سطح {en_num(t_level)})\n"
        f"{SEP}\n"
        f"{WIZ_FINALE_TITLE}\n\n"
        f"{_loot_block(loot)}\n"
        f"{_rewards_block(rw)}{_scale_note(rw)}\n"
        f"{loss_block}"
        f"{SEP}\n"
        f"🔮 قدرت: مصرف {cost_p:.2f}٪ — مانده: <b>{w2['power'] - cost_p:.1f}٪</b> | ✨ انرژی: مصرف {cost_e:.2f}٪ — مانده: <b>{w2['energy'] - cost_e:.1f}٪</b>\n"
        f"⏳ کول‌داون بعدی: <b>{wizard_cooldown_minutes(new_activity):.1f} دقیقه</b> — با جادوی بیشتر، سریع‌تر!\n"
        f"🕐 ساعت: <code>{_now_hms()}</code>")
    try:
        if anim:
            await anim.edit_text(final_group, parse_mode="HTML")
        else:
            await msg.reply_text(final_group, parse_mode="HTML")
    except Exception:
        pass

    # ---- ۱۰۰٪ پیام کامل به قربانی (عین گاز گرفتن) ----
    victim_pm = (
        f"{race_icon} <b>تو جادو شدی!</b>\n"
        f"{SEP}\n"
        f"🪄 جادوگر: <b>{wizard_name}</b> (<code>{en_num(user_id)}</code>)\n"
        f"🕐 ساعت فرودِ جادو: <code>{_now_hms()}</code>\n"
        f"{SEP}\n"
        f"{WIZ_FINALE_TITLE}\n\n"
        f"{_loot_block(victim_loss, sign='-', title='💸 <b>آنچه از تو رفت:</b>')}\n"
        "🖤 شن‌ها تو را بلعیدند؛ غارت، فقط به جادوگر رسید.")
    try:
        await ctx.bot.send_message(target_id, victim_pm, parse_mode="HTML")
    except Exception:
        pass


async def wizard_status_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """«وضعیت جادو» — نمایش انرژی/قدرت/کول‌داون"""
    user = update.effective_user
    db = await get_db()
    try:
        eu = await get_entity_user(db, user.id)
        if not eu or eu.get("race") != RACE_WIZARD:
            await update.message.reply_text("🪄 این وضعیت مخصوص جادوگرهاست.", parse_mode="HTML")
            return
        w = await wizard_state(db, user.id)
        await update.message.reply_text(
            f"🧙 <b>وضعیت جادوگر</b>\n\n"
            f"✨ انرژی: <b>{w['energy']:.1f}٪</b> / {WIZARD_MAX_PCT:.0f}٪\n"
            f"🔮 قدرت: <b>{w['power']:.1f}٪</b> / {WIZARD_MAX_PCT:.0f}٪ (+۰٫۵٪ هر دقیقه)\n"
            f"🪄 کل جادوها: <b>{en_num(w.get('casts_total') or 0)}</b> — کول‌داون فعلی: {wizard_cooldown_minutes(w.get('spell_activity') or 0):.1f} دقیقه\n\n"
            "💡 انرژی فقط از فروشگاه فانی ← دستهٔ «موجودیت» خریداری می‌شود.",
            parse_mode="HTML")
    finally:
        await db.close()
