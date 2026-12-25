# -*- coding: utf-8 -*-
"""V193 (فرمان مالک): موجودیت «🏹 شکارچی» — ضدِ خون‌آشام و گرگینه
دستور: «شکار شکارچی» — ریپلای روی کاربرِ هدف در گروه‌ها
• هدفِ فانی/جادوگر: ۶۰٪ موفقیت — خالکوبی +۳٪
• هدفِ خون‌آشام/گرگینه: ۴۵٪ موفقیت — خالکوبی +۷٪؛ شکست: -۳٪
• شکارِ ۱ دقیقه‌ای با نوارِ پیشرفتِ ⊙ (۵۰٪/۷۵٪/۱۰۰٪)
• کول‌داونِ داینامیک ۵-۱۲ دقیقه: با شکارِ پیروز کم، با بی‌شکاری زیاد می‌شود
• خالکوبیِ ۱۰۰٪ = تکامل (سقف ۱۰۰۰٪ + جوایزِ بزرگ)؛ ساعتِ بی‌شکاری = زوالِ بی‌صدای ۱-۲٪
• فقط ۵ شکارچی در کل بازی؛ اگر هر ۵ نفر خالکوبیِ ۱۰۰٪+ بگیرند:
  +۱۰٪ قدرت در همهٔ نبردها + برکتِ اقتصادیِ ساعتیِ بی‌صدا
• گزارشِ زوال‌ها فقط در پنلِ موجودیت (۵ تای آخر) — ضدِ اسپمِ پیوی"""
import json
import logging
import random
from datetime import datetime, timedelta, timezone

from telegram import Update
from telegram.ext import ContextTypes

from db import (get_db, get_user, update_user, get_entity_user, update_entity_user,
                add_army_units, add_army_food)
from handlers.entity_common import (get_display_name, entity_announce, add_entity_xp,
                                    grant_mortal_currencies, _add_other_score)
from handlers.entities import hunt_rewards, RACE_HUNTER, RACE_BALANCE
from utils.helpers import en_num, esc, format_big
from utils.keyboards import KB, IKB, COLOR_BLUE, COLOR_GREEN, COLOR_RED

logger = logging.getLogger(__name__)

# ═══════════ ثابت‌های فرمانِ مالک ═══════════
HUNTER_MAX = 5                    # فقط ۵ شکارچی در کل بازی
HUNT_SECONDS = 60                 # طول شکار: ۱ دقیقه
CHANCE_FANI = 0.60                # هدفِ کاربرِ عادی/جادوگر
CHANCE_ENTITY = 0.45              # هدفِ خون‌آشام/گرگینه
TATTOO_GAIN_FANI = 3.0            # +۳٪ خالکوبی
TATTOO_GAIN_ENTITY = 7.0          # +۷٪ خالکوبی
TATTOO_FAIL_ENTITY = 3.0          # شکستِ هدفِ موجودیتی: -۳٪
CD_MIN_M = 5.0                    # کول‌داونِ حداقل (دقیقه)
CD_MAX_M = 12.0                   # کول‌داونِ حداکثر
CD_STEP_SUCCESS = 0.5             # هر شکارِ پیروز: -۰٫۵ دقیقه
CD_STEP_IDLE = 1.0                # هر ساعتِ بی‌شکاری: +۱ دقیقه
DECAY_MIN, DECAY_MAX = 1.0, 2.0   # زوالِ ساعتیِ بی‌صدا
EVOLVE_1 = 100.0                  # تکامل اول
EVOLVE_2 = 1000.0                 # سقفِ نهایی
SQUAD_POWER_BONUS = 0.10          # +۱۰٪ قدرت در همهٔ نبردها
SQUAD_HOURLY_GOLD = 500           # برکتِ اقتصادیِ ساعتیِ گروهِ کامل
SQUAD_HOURLY_WHEAT = 500

# جوایزِ تکامل — اعدادِ دقیقِ فرمانِ مالک
EVOLVE1_REWARDS = {
    "grape_seed": 10, "pet": "camel",
    "soldier": 250, "elephant": 50, "priest": 75,
    "meat": 500, "chick": 1_000, "rosary": 750,
    "gold": 75_000, "wheat": 125_000, "xp": 250,
}
EVOLVE2_REWARDS = {
    "grape_seed": 90, "grape_root": 100, "pet": "scorpion",
    "soldier": 750, "elephant": 250, "priest": 300,
    "meat": 7_500, "chick": 12_000, "rosary": 9_900,
    "gold": 950_000, "wheat": 900_000, "xp": 1_500,
}

BAR_EMPTY = "○"
BAR_FULL = "⊙"


def tattoo_bar(pct, cap):
    """نوارِ خالکوبی به سبکِ فرمانِ مالک: ۱۰ خانهٔ ⊙/○"""
    filled = int(round(max(0.0, min(1.0, pct / cap)) * 10))
    return BAR_FULL * filled + BAR_EMPTY * (10 - filled)


def _now():
    return datetime.now(timezone.utc)


# ═══════════ پرس‌وجوهای پایه ═══════════

async def hunters_list(db):
    async with db.execute("SELECT user_id FROM entity_users WHERE race = 'hunter'") as cur:
        return [r[0] for r in await cur.fetchall()]


async def squad_complete(db):
    """گروهِ کامل: دقیقاً ۵ شکارچی و همه با خالکوبیِ ۱۰۰٪+"""
    async with db.execute(
        "SELECT COUNT(*), MIN(tattoo_pct) FROM entity_users WHERE race = 'hunter'") as cur:
        n, min_t = await cur.fetchone()
        return n >= HUNTER_MAX and (min_t or 0) >= EVOLVE_1


async def hunter_battle_bonus(db, user_id):
    """+۱۰٪ قدرت در نبرد — فقط وقتی گروهِ شکارچی‌ها کامل تکامل خورده"""
    try:
        async with db.execute(
            "SELECT race, tattoo_pct FROM entity_users WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
        if not row or row[0] != RACE_HUNTER or (row[1] or 0) < EVOLVE_1:
            return 0.0
        return SQUAD_POWER_BONUS if await squad_complete(db) else 0.0
    except Exception:
        return 0.0


def _log_append(eu, text, keep=5):
    """۵ تای آخرِ رویدادهای خالکوبی (زوال/برکت) — در پنل، نه پیوی"""
    try:
        log = json.loads(eu.get("hunter_log") or "[]")
    except Exception:
        log = []
    log.append({"ts": _now().isoformat(), "t": text})
    return json.dumps(log[-keep:], ensure_ascii=False)


def _read_log(eu):
    try:
        return json.loads(eu.get("hunter_log") or "[]")
    except Exception:
        return []


async def add_tattoo(db, user_id, eu, delta, reason=None, silent_log=False):
    """تغییرِ خالکوبی + رسیدگی به تکامل — برمی‌گرداند: (خالکوبیِ جدید، پیامِ تکامل یا None)"""
    tattoo = max(0.0, (eu.get("tattoo_pct") or 0) + delta)
    stage = eu.get("hunter_stage") or 0
    evolve_msg = None
    caps = {0: EVOLVE_1, 1: EVOLVE_2, 2: EVOLVE_2}
    cap = caps[stage]
    if stage == 0 and tattoo >= EVOLVE_1:
        stage = 1
        evolve_msg = "evo1"
        if tattoo > EVOLVE_1:
            pass  # خالکوبی از ۱۰۰ می‌گذرد و مسیرِ ۱۰۰۰ را ادامه می‌دهد
    elif stage == 1 and tattoo >= EVOLVE_2:
        stage = 2
        evolve_msg = "evo2"
        tattoo = EVOLVE_2
    upd = {"tattoo_pct": round(tattoo, 2), "hunter_stage": stage}
    if silent_log and reason:
        upd["hunter_log"] = _log_append(eu, reason)
    await update_entity_user(db, user_id, **upd)
    eu.update(upd)
    return tattoo, evolve_msg


# ═══════════ جوایزِ تکامل ═══════════

async def _grant_evolution(db, ctx, user_id, kind):
    """جوایزِ ۱۰۰٪ یا ۱۰۰۰٪ — عینِ اعدادِ فرمانِ مالک"""
    rw = EVOLVE1_REWARDS if kind == "evo1" else EVOLVE2_REWARDS
    # باغ: تخم/ریشهٔ انگور
    try:
        from handlers.garden import ensure_garden
        await ensure_garden(db, user_id)
        await db.execute(
            "UPDATE garden SET seed_grape = seed_grape + ? WHERE user_id = ?",
            (rw["grape_seed"] + rw.get("grape_root", 0), user_id))
    except Exception as e:
        logger.error(f"hunter evo garden: {e}")
    # لشکر
    await add_army_units(db, user_id, "soldier", rw["soldier"])
    await add_army_units(db, user_id, "elephant", rw["elephant"])
    await add_army_units(db, user_id, "priest", rw["priest"])
    # آذوقهٔ لشکر
    await add_army_food(db, user_id, "meat", rw["meat"])
    await add_army_food(db, user_id, "chick", rw["chick"])
    await add_army_food(db, user_id, "rosary", rw["rosary"])
    # طلا و گندم
    await grant_mortal_currencies(db, user_id, gold=rw["gold"], wheat=rw["wheat"])
    # حیوان خانگی — اگر حیوان دارد: طلا جایگزین
    pet_line = ""
    try:
        from handlers.pets import PETS, get_user_pet
        pet = await get_user_pet(db, user_id)
        if pet:
            comp = int(PETS[rw["pet"]].get("price_gold", 10_000) * 50)
            await update_user(db, user_id, gold=(await get_user(db, user_id))["gold"] + comp)
            pet_line = f"\n🐈 حیوان خانگی داری — به‌جایش <code>{format_big(comp)}</code>💰 طلا گرفتی"
        else:
            info = PETS[rw["pet"]]
            now = _now().isoformat()
            await db.execute(
                "INSERT INTO user_pets (user_id, pet_type, hp, max_hp, status, acquired_at, last_fed) "
                "VALUES (?, ?, ?, ?, 'rest', ?, ?)",
                (user_id, rw["pet"], info["hp"], info["hp"], now, now))
            pet_line = f"\n🐾 حیوانِ جدیدِ تو: <b>{info['name']}</b>"
    except Exception as e:
        logger.error(f"hunter evo pet: {e}")
        pet_line = ""
    await add_entity_xp(db, user_id, rw["xp"])
    return rw, pet_line


# ═══════════ دستور شکار ═══════════

async def hunter_hunt_help(update, ctx):
    await update.message.reply_text(
        "🏹 <b>شکارِ شکارچی — آیینِ تیر و خالکوبی</b>\n\n"
        "ریپلای کن روی پیامِ کاربرِ هدف و بنویس <code>شکار شکارچی</code>\n\n"
        "🎯 <b>هدف‌ها:</b>\n"
        "• 🧍 کاربرِ عادی / 🧙 جادوگر — ۶۰٪ موفقیت — خالکوبی <code>+3%</code>\n"
        "• 🦇 خون‌آشام / 🐺 گرگینه — ۴۵٪ موفقیت — خالکوبی <code>+7%</code>؛ شکست: <code>-3%</code>\n\n"
        "⏱ شکار <b>۱ دقیقه</b> طول می‌کشد — همان‌جا در گروه، حلقهٔ پیشرفتِ خالکوبی تدریجی پر می‌شود:\n"
        f"10%  {BAR_FULL}{BAR_EMPTY * 9}\n"
        f"50%  {BAR_FULL * 5}{BAR_EMPTY * 5}\n"
        f"90%  {BAR_FULL * 9}{BAR_EMPTY}\n"
        f"100% {BAR_FULL * 10} ← نتیجه و غنیمت هم در همان پیام!\n\n"
        f"⏳ کول‌داون: <b>5 تا 12 دقیقه</b> — هر شکارِ پیروز کوتاه‌ترش می‌کند، هر ساعتِ بی‌شکاری طولانی‌تر!\n"
        f"🧬 خالکوبیِ <b>100%</b> = تکامل + جوایزِ افسانه‌ای؛ سقفِ نهایی <b>1000%</b>!\n"
        "⚠️ هر ساعتِ بی‌شکاری <code>1-2%</code> خالکوبی می‌سوزد (بی‌صدا — در پنلِ موجودیت می‌بینی)",
        parse_mode="HTML")


async def cmd_hunter_hunt(update, ctx, target_id):
    """دستور «شکار شکارچی» — ریپلای روی هدف (از dispatcher متنی bot.py)"""
    user = update.effective_user
    db = await get_db()
    try:
        eu = await get_entity_user(db, user.id)
        if not eu or eu.get("race") != RACE_HUNTER:
            await update.message.reply_text(
                "🏹 شکارِ شکارچی فقط برای <b>🏹 شکارچی‌ها</b> است!\n"
                f"موجودیت از سطح ۳۰ در «🎯 پیشرفته» ← 🧬 موجودیت انتخاب می‌شود.",
                parse_mode="HTML")
            return
        if target_id == user.id:
            await update.message.reply_text("🤨 نمی‌توانی خودت را شکار کنی، شکارچی!", parse_mode="HTML")
            return
        tgt = await get_user(db, target_id)
        if not tgt:
            await update.message.reply_text("👁 هدف پیدا نشد — او هنوز به مصر نیامده.", parse_mode="HTML")
            return
        # شکارِ فعال؟
        if (eu.get("hunt_status") or "none") == "active":
            await update.message.reply_text("🎯 تو در شکاری! اول این یکی را تمام کن.", parse_mode="HTML")
            return
        # کول‌داونِ داینامیک
        now = _now()
        cd_m = float(eu.get("hunter_cd_min") or CD_MAX_M)
        last = eu.get("hunter_last_hunt_at")
        if last:
            try:
                left = cd_m * 60 - (now - datetime.fromisoformat(last)).total_seconds()
                if left > 0:
                    await update.message.reply_text(
                        f"⏳ کول‌داونِ شکار: <code>{int(left // 60) + 1}</code> دقیقه دیگر — "
                        "هر شکارِ پیروز کول‌داون را کوتاه‌تر می‌کند!",
                        parse_mode="HTML")
                    return
            except Exception:
                pass
        # هدفِ موجودیتی؟
        teu = await get_entity_user(db, target_id)
        tr = (teu or {}).get("race")
        if tr == RACE_HUNTER:
            await update.message.reply_text(
                "🤝 شکارچی، شکارچی را شکار نمی‌کند — شما یک گروهید!", parse_mode="HTML")
            return
        entity_target = tr in ("vampire", "werewolf")
        chance = CHANCE_ENTITY if entity_target else CHANCE_FANI
        # شروعِ شکار
        ends = (now + timedelta(seconds=HUNT_SECONDS)).isoformat()
        await update_entity_user(db, user.id, hunt_status="active", hunt_started_at=now.isoformat(),
                                 hunt_ends_at=ends, hunt_target_id=target_id,
                                 hunter_last_hunt_at=now.isoformat())
        await db.commit()
        p = int(chance * 100)
        sent = await update.message.reply_text(
            f"🏹 <b>شکار آغاز شد!</b>\n\n"
            f"🎯 هدف: <b>{esc(tgt.get('first_name') or 'ناشناس')}</b>"
            f" {'🦇 خون‌آشام' if tr == 'vampire' else ('🐺 گرگینه' if tr == 'werewolf' else ('🧙 جادوگر' if tr == 'wizard' else '🧍 فانی'))}\n"
            f"⏱ طول شکار: <code>01:00</code>   🎲 شانس: <code>{p}%</code>\n"
            f"🧬 خالکوبیِ فعلی: <code>{en_num(int(eu.get('tattoo_pct') or 0))}%</code>\n\n"
            f"{tattoo_bar(0, 100)}",
            parse_mode="HTML")
        # V194.5 — همه‌چیز در همان گروه: حلقهٔ پیشرفتِ ۱۰٪→۱۰۰٪ روی همین پیام
        # ویرایش می‌شود و نتیجهٔ شکار هم در همان پیامِ گروه می‌نشیند
        jd = {"chat_id": update.effective_chat.id, "mid": sent.message_id,
              "uid": user.id, "pct": 0, "tid": target_id}
        ctx.job_queue.run_repeating(_progress_job, first=6, interval=6,
                                    data=jd, name=f"hp_{user.id}")
        ctx.job_queue.run_once(_resolve_job, HUNT_SECONDS,
                               data={"chat_id": update.effective_chat.id, "mid": sent.message_id,
                                     "uid": user.id, "tid": target_id},
                               name=f"hres_{user.id}")
        logger.info(f"HUNTER HUNT START: {user.id} -> {target_id} entity={entity_target} chat={update.effective_chat.id}")
    finally:
        await db.close()


async def _progress_job(context):
    """V194.5 — حلقهٔ پیشرفتِ شکار: هر ۶ ثانیه +۱۰٪ تا ۹۰٪؛ همان پیامِ گروه ویرایش می‌شود"""
    d = context.job.data
    try:
        pct = int(d.get("pct") or 0) + 10
        d["pct"] = pct
        left = max(0, HUNT_SECONDS - (pct * HUNT_SECONDS // 100))
        text = (f"🏹 <b>شکار در جریان…</b>  ⏱ <code>{left:02d}s</code>\n\n"
                f"{pct}%  {tattoo_bar(pct, 100)}")
        try:
            await context.bot.edit_message_text(
                chat_id=d["chat_id"], message_id=d["mid"], text=text, parse_mode="HTML")
        except Exception as e:
            # «متغیر نیست» و ترتیبِ ویرایش‌ها مهم نیست — ادامه بده
            logger.debug(f"hunter progress edit: {e}")
        if pct >= 90:
            context.job.schedule_removal()
    except Exception as e:
        logger.error(f"hunter progress: {e}")


async def _resolve_job(context):
    """نتیجهٔ شکار — ۶۰ ثانیه بعد؛ V194.5: در همان پیامِ گروهِ شکار می‌نشیند (نه پیوی!)"""
    d = context.job.data
    uid, tid = d["uid"], d["tid"]
    chat_id, mid = d.get("chat_id"), d.get("mid")
    db = await get_db()
    try:
        eu = await get_entity_user(db, uid)
        if not eu or (eu.get("hunt_status") or "none") != "active":
            return
        if eu.get("hunt_target_id") != tid:
            return
        # ضدِ تداخل همزمان
        await update_entity_user(db, uid, hunt_status="none", hunt_ends_at=None, hunt_target_id=None)
        teu = await get_entity_user(db, tid)
        tr = (teu or {}).get("race")
        entity_target = tr in ("vampire", "werewolf")
        chance = CHANCE_ENTITY if entity_target else CHANCE_FANI
        success = random.random() < chance
        u = await get_user(db, uid)
        lvl = int(u.get("player_level") or 1) if u else 1
        cd_m = float(eu.get("hunter_cd_min") or CD_MAX_M)
        try:
            name = await get_display_name(db, uid)
        except Exception:
            name = "شکارچی"
        if success:
            gain = TATTOO_GAIN_ENTITY if entity_target else TATTOO_GAIN_FANI
            tattoo, evo = await add_tattoo(db, uid, eu, gain)
            # جایزه: مثل جوایزِ موجودیت‌ها + ۲-۵٪ بیشتر (فرمانِ مالک)
            base = hunt_rewards(lvl, "werewolf")
            mult = random.uniform(1.02, 1.05)
            rw = {k: max(1, int(v * mult)) for k, v in base.items() if k != "xp"}
            rw["xp"] = base.get("xp", 0)
            await grant_mortal_currencies(db, uid, gold=rw.get("gold", 0),
                                          stone=rw.get("stone", 0), wheat=rw.get("wheat", 0))
            await add_entity_xp(db, uid, rw.get("xp", 0))
            # ═══ V214 (فرمان مالک): شکارچی ۱۵۰-۴۵۰٪ انرژیِ خون‌آشام/گرگینه را می‌کاهد ═══
            if entity_target:
                try:
                    from handlers.entity_common import energy_spend as _es5
                    _he, _hlk = await _es5(db, tid, random.uniform(*config.HUNTER_ENERGY_DRAIN), "all")
                    if _hlk:
                        try:
                            await context.bot.send_message(
                                int(tid), "🗡 <b>شکارچی تو را فرسود!</b> انرژی‌ات صفر شد —\n"
                                f"⏳ {en_num(_hlk)} روز نه شکارِ کاربران، نه حتی شکارِ انفرادی!\n"
                                "⚡ بعدش خودکار ۱۰۰۰٪ برمی‌گردد.", parse_mode="HTML")
                        except Exception:
                            pass
                except Exception:
                    pass
            granted = await _add_other_score(db, uid, 3)
            # کول‌داونِ داینامیک: پیروز = کوتاه‌تر
            await update_entity_user(db, uid, hunter_cd_min=max(CD_MIN_M, cd_m - CD_STEP_SUCCESS))
            await db.commit()
            icon_map = {"gold": "💰 طلا", "stone": "🪨 سنگ", "wheat": "🌾 گندم"}
            rw_lines = "\n".join(
                f"  {icon_map.get(k, k)}: <code>{format_big(v)}</code>"
                for k, v in rw.items() if k != "xp" and v)
            msg = (
                "═══════════════════\n"
                f"100%  {tattoo_bar(100, 100)}\n"
                "═══════════════════\n\n"
                f"🎉 <b>تبریک شکارچی!</b>\n"
                f"خالکوبی‌ات <code>+{en_num(int(gain))}%</code> بزرگتر شد 🤭\n"
                f"🧬 خالکوبیِ کل: <code>{en_num(int(tattoo))}%</code>\n\n"
                f"🎁 <b>غنیمتِ شکار:</b>\n{rw_lines}\n"
                f"✨ XP: <code>+{en_num(rw.get('xp', 0))}</code>"
                + (f"\n🏆 امتیاز لیدربورد: <code>+{en_num(granted)}</code>" if granted else ""))
            if evo == "evo1":
                rw1, pet_line = await _grant_evolution(db, context, uid, "evo1")
                await db.commit()
                msg += (
                    "\n\n🧬━━━━━━━━━━━━━━━🧬\n"
                    "  <b>تکاملِ شکارچی!</b>\n"
                    "🧬━━━━━━━━━━━━━━━🧬\n"
                    f"خالکوبی‌ات ۱۰۰٪ شد — <b>تکامل یافتی!</b> سقفِ جدید: <b>1000%</b>\n\n"
                    f"🎁 <b>جوایزِ تکاملِ ۱۰۰٪:</b>\n"
                    f"  🍇 تخم انگور: <code>{en_num(rw1['grape_seed'])}</code>\n"
                    f"  ⚔️ سرباز: <code>{en_num(rw1['soldier'])}</code> | 🐘 فیل: <code>{en_num(rw1['elephant'])}</code> | 📿 کاهن: <code>{en_num(rw1['priest'])}</code>\n"
                    f"  🥩 گوشت: <code>{format_big(rw1['meat'])}</code> | 🐣 جوجه: <code>{format_big(rw1['chick'])}</code> | 📿 تسبیح: <code>{format_big(rw1['rosary'])}</code>\n"
                    f"  💰 طلا: <code>{format_big(rw1['gold'])}</code> | 🌾 گندم: <code>{format_big(rw1['wheat'])}</code> | ✨ XP: <code>+{en_num(rw1['xp'])}</code>"
                    + pet_line)
                await entity_announce(
                    context, f"🏹 <b>{name}</b> به خالکوبیِ ۱۰۰٪ رسید و تکامل یافت! بوق‌های شکارچی در مصر پیچید! 🗿", "minor")
            elif evo == "evo2":
                rw2, pet_line = await _grant_evolution(db, context, uid, "evo2")
                await db.commit()
                msg += (
                    "\n\n🧬━━━━━━━━━━━━━━━🧬\n"
                    "  <b>خالکوبیِ ۱۰۰۰٪ — اسطوره!</b>\n"
                    "🧬━━━━━━━━━━━━━━━🧬\n\n"
                    f"🎁 <b>جوایزِ نهاییِ ۱۰۰۰٪:</b>\n"
                    f"  🍇 تخم انگور: <code>{en_num(rw2['grape_seed'])}</code> + ریشهٔ انگور: <code>{en_num(rw2['grape_root'])}</code>\n"
                    f"  ⚔️ سرباز: <code>{en_num(rw2['soldier'])}</code> | 🐘 فیل: <code>{en_num(rw2['elephant'])}</code> | 📿 کاهن: <code>{en_num(rw2['priest'])}</code>\n"
                    f"  🥩 گوشت: <code>{format_big(rw2['meat'])}</code> | 🐣 جوجه: <code>{format_big(rw2['chick'])}</code> | 📿 تسبیح: <code>{format_big(rw2['rosary'])}</code>\n"
                    f"  💰 طلا: <code>{format_big(rw2['gold'])}</code> | 🌾 گندم: <code>{format_big(rw2['wheat'])}</code> | ✨ XP: <code>+{en_num(rw2['xp'])}</code>"
                    + pet_line)
                await entity_announce(
                    context, f"🏹 <b>{name}</b> به خالکوبیِ اسطوره‌ایِ <b>۱۰۰۰٪</b> رسید! نامش در سنگِ تاریخِ مصر حک شد! 🗿", "major")
            # برکتِ گروهِ کامل
            if await squad_complete(db):
                msg += ("\n\n🔥 <b>گروهِ شکارچی‌ها کامل و تکامل‌یافته است!</b>\n"
                        f"⚡ +{en_num(10)}٪ قدرت در همهٔ نبردها + برکتِ ساعتیِ منابع — فعال!")
        else:
            # شکست
            lost_note = ""
            if entity_target:
                tattoo, _ = await add_tattoo(
                    db, uid, eu, -TATTOO_FAIL_ENTITY,
                    reason=f"شکست در شکارِ {'خون‌آشام' if tr == 'vampire' else 'گرگینه'}: {en_num(int(TATTOO_FAIL_ENTITY))}٪ سوخت",
                    silent_log=True)
                lost_note = f"\n💔 خالکوبی‌ات <code>-{en_num(int(TATTOO_FAIL_ENTITY))}%</code> شد — اکنون: <code>{en_num(int(tattoo))}%</code>"
            await update_entity_user(db, uid, hunter_cd_min=cd_m)  # شکست: کول‌داون تغییر نمی‌کند
            await add_entity_xp(db, uid, 15)
            await db.commit()
            fails = [
                "🦇 هدف در تاریکی محو شد؛ تیر به سنگ خورد!",
                "🌫 بادِ صحرا مسیرِ تیر را برگرداند...",
                "🐾 ردپا گم شد؛ شکارچی امشب طعمه شد!",
            ]
            msg = (
                "═══════════════════\n"
                f"100%  {tattoo_bar(100, 100)}\n"
                "═══════════════════\n\n"
                f"💀 <b>شکار نافرجام!</b>\n" + random.choice(fails) + lost_note +
                "\n\n✨ +15 XP تجربهٔ تلخ")
        # V194.5 — نتیجه در همان پیامِ گروهِ شکار (ویرایشِ همان پیام)؛ اگر نشد، پیامِ گروه
        try:
            if chat_id and mid:
                await context.bot.edit_message_text(chat_id=chat_id, message_id=mid,
                                                    text=msg, parse_mode="HTML")
            else:
                raise ValueError("no group anchor")
        except Exception:
            try:
                if chat_id:
                    await context.bot.send_message(chat_id, msg, parse_mode="HTML")
            except Exception as e:
                logger.warning(f"hunter resolve group delivery: {e}")
    finally:
        await db.close()


# ═══════════ تیکِ ساعتی: زوالِ بی‌صدا + برکتِ گروه ═══════════

async def hunter_hourly_tick(context):
    """هر ساعت: بی‌شکاریِ ۱ ساعت = -۱ تا ۲٪ خالکوبی (بی‌صدا + پنل) + کول‌داونِ بلندتر؛
    گروهِ کاملِ تکامل‌یافته = برکتِ اقتصادیِ ساعتی"""
    db = await get_db()
    try:
        now = _now()
        ids = await hunters_list(db)
        for uid in ids:
            eu = await get_entity_user(db, uid)
            if not eu:
                continue
            # V194.5: پاکسازیِ شکارِ سرگردان — ری‌استارتِ بات جاب‌ها را می‌بُرد؛ قفلِ شکار نباید ابدی شود
            if (eu.get("hunt_status") or "none") == "active" and eu.get("hunt_ends_at"):
                try:
                    if (now - datetime.fromisoformat(eu["hunt_ends_at"])).total_seconds() > 120:
                        await update_entity_user(db, uid, hunt_status="none",
                                                 hunt_ends_at=None, hunt_target_id=None)
                        eu.update({"hunt_status": "none"})
                except Exception:
                    pass
            last = eu.get("hunter_last_hunt_at")
            idle = True
            if last:
                try:
                    idle = (now - datetime.fromisoformat(last)).total_seconds() >= 3600
                except Exception:
                    idle = True
            cd_m = float(eu.get("hunter_cd_min") or CD_MAX_M)
            tattoo = eu.get("tattoo_pct") or 0
            if idle:
                loss = random.uniform(DECAY_MIN, DECAY_MAX)
                loss = min(loss, tattoo)
                if loss > 0:
                    await add_tattoo(
                        db, uid, eu, -loss,
                        reason=f"یک ساعت بی‌شکاری: <code>-{loss:.1f}%</code> خالکوبی سوخت",
                        silent_log=True)
                # کول‌داونِ بلندتر با بی‌شکاری
                await update_entity_user(db, uid, hunter_cd_min=min(CD_MAX_M, cd_m + CD_STEP_IDLE))
            # برکتِ گروهِ کامل — بی‌صدا (فقط پنل)
            if tattoo >= EVOLVE_1 and await squad_complete(db):
                await grant_mortal_currencies(db, uid, gold=SQUAD_HOURLY_GOLD, wheat=SQUAD_HOURLY_WHEAT)
                eu2 = await get_entity_user(db, uid)
                await update_entity_user(
                    db, uid,
                    hunter_log=_log_append(
                        eu2, f"برکتِ گروهِ کامل: <code>+{format_big(SQUAD_HOURLY_GOLD)}</code>💰 +<code>{format_big(SQUAD_HOURLY_WHEAT)}</code>🌾"))
        await db.commit()
    except Exception as e:
        logger.error(f"hunter_hourly_tick: {e}", exc_info=True)
    finally:
        await db.close()


# ═══════════ پنلِ شکارچی (در منوی موجودیت) ═══════════

async def hunter_panel_lines(db, user_id, eu):
    """خطوطِ پنلِ شکارچی — خالکوبی، مرحله، کول‌داون، ۵ زوالِ آخر"""
    tattoo = eu.get("tattoo_pct") or 0
    stage = eu.get("hunter_stage") or 0
    cap = EVOLVE_1 if stage == 0 else EVOLVE_2
    cd_m = float(eu.get("hunter_cd_min") or CD_MAX_M)
    lines = (
        f"🏹 <b>خالکوبیِ شکارچی:</b> <code>{en_num(int(tattoo))}%</code> / {en_num(int(cap))}%\n"
        f"{tattoo_bar(tattoo, cap)}\n")
    if stage == 0:
        lines += f"🧬 تکامل در <b>100%</b> — سقفِ نهایی <b>1000%</b>\n"
    elif stage == 1:
        lines += f"🧬 تکامل‌یافته! مسیرِ اسطوره تا <b>1000%</b>\n"
    else:
        lines += f"🗿 اسطورهٔ ۱۰۰۰٪ — اوجِ جاودانگی\n"
    n_h = len(await hunters_list(db))
    lines += f"🔥 شکارچی‌های مصر: <code>{en_num(n_h)}</code>/{en_num(HUNTER_MAX)}"
    if await squad_complete(db):
        lines += " — گروهِ کامل: ⚡+10٪ نبرد + برکتِ ساعتی!"
    lines += f"\n⏳ کول‌داونِ فعلی: <code>{en_num(int(cd_m))}</code> دقیقه (5-12 — پیروز=کوتاه‌تر، بی‌شکاری=بلندتر)\n"
    log = _read_log(eu)
    if log:
        lines += "\n🗒 <b>آخرین رویدادهای خالکوبی:</b>\n"
        for e in reversed(log[-5:]):
            try:
                from utils.helpers import fa_datetime
                hh = fa_datetime(e["ts"])  # V196: شمسیِ تهران
            except Exception:
                hh = ""
            lines += f"  • [{hh}] {e['t']}\n"
    return lines
