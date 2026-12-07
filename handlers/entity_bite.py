# -*- coding: utf-8 -*-
"""V181 موج ۳۰: گاز گرفتن خون‌آشام/گرگینه 🧛🐺 (پورت فانی — فرمان مالک)
دستور: «گاز گرفتن» — ریپلای روی کاربر مورد نظر در گروه‌ها
قوانین (فرمان مالک — عین قبلی):
• مهاجم باید صاحب موجودیت خون‌آشام یا گرگینه باشد (سطح ۳۰ فانی+)
• موجودِ سطح‌پایین‌تر نمی‌تواند سطح‌بالاتر را گاز بگیرد (برعکس آزاد)
• 🌸 گل شاه‌پسند یک گاز را خنثی می‌کند (مصرفی) + کول‌داون ×۵ + جریمهٔ 5K-50K طلا
• ۱ دقیقه؛ همان پیام هر ۱۰ ثانیه تغییر می‌کند: ۵ اتفاق + پیام ششم = مرگ
• کول‌داون ۱۰ دقیقه → با فعالیت تا ۶ دقیقه
V181: همهٔ جوایز ارز فانی است (طلا/سنگ/اعتبار) — دنیای جاویدان حذف شد."""
import asyncio
import logging
import random
import time as _time
from collections import deque, defaultdict
from datetime import datetime, timezone

from telegram import Update
from telegram.ext import ContextTypes

import config
from db import get_db, get_user, get_entity_user, get_player_level_safe
from handlers.entities import RACE_VAMPIRE, RACE_WEREWOLF
from handlers.entity_bite_events import VAMPIRE_EVENTS, WEREWOLF_EVENTS
from handlers.entity_common import get_display_name, grant_mortal_currencies, spawn_ritual
from utils.helpers import esc, en_num, format_big, now_iso

logger = logging.getLogger(__name__)

# فعالیت کاربران — پیام‌های اخیر برای کول‌داون تطبیقی (حافظهٔ موقت)
ACTIVITY = defaultdict(deque)

# گاز گرفتن‌های در جریان — ضد تداخل همزمان
ACTIVE_BITES = set()

DEATH_PHRASE = "☠️ <b>انا و انا الیه راجعون</b> ☠️"
SEP = "⎯" * 22


def note_activity(user_id: int):
    """ثبت فعالیت کاربر (هر پیام گروهی) — کول‌داون گاز گرفتن را کم می‌کند"""
    now = _time.monotonic()
    dq = ACTIVITY[user_id]
    dq.append(now)
    win = config.BITE_ACTIVITY_WINDOW_MIN * 60
    while dq and dq[0] < now - win:
        dq.popleft()


def cooldown_minutes(user_id: int) -> int:
    """کول‌داون تطبیقی: ۱۰ دقیقه پایه − ۱ دقیقه به‌ازای هر ۱۰ پیامِ ۲ ساعت اخیر؛ بین ۶ و ۱۰"""
    now = _time.monotonic()
    dq = ACTIVITY.get(user_id)
    msgs = len([t for t in dq if t >= now - config.BITE_ACTIVITY_WINDOW_MIN * 60]) if dq else 0
    cd = config.BITE_COOLDOWN_MAX_MIN - msgs // config.BITE_ACTIVITY_MSGS_PER_REDUCTION
    return max(config.BITE_COOLDOWN_MIN_MIN, min(config.BITE_COOLDOWN_MAX_MIN, cd))


async def _last_bite_ts(db, user_id):
    """(ts, mult) — آخرین گاز؛ mult از rewards JSON (V155: کول‌داون ×۵ با گل شاه‌پسند)"""
    async with db.execute(
            "SELECT at, rewards FROM entity_bites WHERE biter_id = ? ORDER BY id DESC LIMIT 1", (user_id,)) as cur:
        r = await cur.fetchone()
    if not r or not r[0]:
        return 0.0, 1
    try:
        ts = datetime.fromisoformat(r[0]).timestamp()
    except Exception:
        ts = 0.0
    mult = 1
    if r[1]:
        try:
            import json as _json
            mult = int(_json.loads(r[1]).get("cd_mult", 1))
        except Exception:
            mult = 1
    return ts, max(1, mult)


def _roll_rewards():
    """V181: ارز فانی — طلا/سنگ/اعتبار"""
    return {
        "gold": random.randint(*config.BITE_REWARD_GOLD),
        "stone": random.randint(*config.BITE_REWARD_STONE),
        "credit": random.randint(*config.BITE_REWARD_CREDIT),
    }


REWARD_LINES = (
    ("gold", "💰 طلا"), ("stone", "🪨 سنگ"), ("credit", "⭐ اعتبار"),
)


def _rewards_block(rw):
    """ارزها زیر هم — اعداد انگلیسی قابل کپی (فرمان مالک)"""
    lines = ["🩸 <b>غنائم مهاجم:</b>"]
    for k, label in REWARD_LINES:
        lines.append(f"  {label}: <code>+{format_big(rw[k])}</code>")
    return "\n".join(lines)


def _now_hms():
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


async def bite_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """راهنمای گاز گرفتن — وقتی بدون ریپلای زده شود"""
    text = (
        "🧛🐺 <b>گاز گرفتن — آیین خون و وحش</b>\n\n"
        "ریپلای روی پیام کاربرِ مورد نظر در گروه بزن و بنویس:\n"
        f"<code>{config.BITE_CMD}</code>\n\n"
        "🦇 خون‌آشام و 🐺 گرگینه شکار می‌کنند:\n"
        "• موجودِ سطح‌پایین‌تر، سطح‌بالاتر را نمی‌تواند گاز بگیرد (برعکس آزاد است)\n"
        "• 🌸 گل شاه‌پسند (فروشگاه فانی ← سپرها) یک گاز را خنثی می‌کند —\n"
        f"  و گاززننده کول‌داون ×{en_num(config.BITE_FLOWER_COOLDOWN_MULT)} (تا 50 دقیقه!) + جریمهٔ طلا می‌گیرد! {config.BITE_FLOWER_FACE}\n"
        "• قربانیِ در خواب ابدی گاز نداری — تابوتش را بیدار نکن! 💤\n"
        f"• هر گاز {en_num(config.BITE_DURATION_SECONDS)} ثانیه طول می‌کشد — اتفاقات ترسناک لحظه‌به‌لحظه!\n"
        f"• کول‌داون: {en_num(config.BITE_COOLDOWN_MAX_MIN)} دقیقه — با فعالیت کم می‌شود تا {en_num(config.BITE_COOLDOWN_MIN_MIN)} دقیقه")
    if update.message:
        await update.message.reply_text(text, parse_mode="HTML")


async def entity_bite_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE, victim_id: int):
    """اجرای گاز گرفتن — مهاجم = کاربرِ فرمان، هدف = کاربرِ ریپلای‌شده"""
    user = update.effective_user
    chat = update.effective_chat
    msg = update.message
    if not msg:
        return
    if chat and chat.type == "private":
        await msg.reply_text(
            "🧛🐺 گاز گرفتن فقط در گروه‌ها کار می‌کند!\n"
            "روی پیام شکار ریپلای کن و بنویس: <code>گاز گرفتن</code>", parse_mode="HTML")
        return
    if victim_id == user.id:
        await msg.reply_text("🗿 خودت را گاز می‌گیری؟ موجودها این‌قدر گرسنه نیستند!", parse_mode="HTML")
        return
    note_activity(user.id)

    db = await get_db()
    try:
        attacker_eu = await get_entity_user(db, user.id)
        a_user = await get_user(db, user.id)
        if not attacker_eu or attacker_eu.get("race") not in (RACE_VAMPIRE, RACE_WEREWOLF):
            await msg.reply_text(
                "🚪 تو موجودِ شب نیستی!\n"
                "فقط خون‌آشام و گرگینه می‌توانند گاز بگیرند — "
                "اول در «🎯 پیشرفته ← 🧬 موجودیت» (سطح ۳۰) موجودیت بگیر.", parse_mode="HTML")
            return
        race = attacker_eu["race"]
        race_icon = "🧛" if race == RACE_VAMPIRE else "🐺"
        race_name = "خون‌آشام" if race == RACE_VAMPIRE else "گرگینه"

        # ---- کول‌داون (V155: پشتیبانی از ×۵ گل شاه‌پسند) ----
        cd_min = cooldown_minutes(user.id)
        last, cd_mult = await _last_bite_ts(db, user.id)
        left = cd_min * 60 * cd_mult - (datetime.now(timezone.utc).timestamp() - last)
        if left > 0:
            total_s = int(left)
            mm, ss = divmod(total_s, 60)
            hh, mm = divmod(mm, 60)
            dur = (f"{en_num(hh):0>2}:{en_num(mm):0>2}:{en_num(ss):0>2}" if hh
                   else f"{en_num(mm):0>2}:{en_num(ss):0>2}")
            extra = f"\n🌸 گل شاه‌پسندِ قربانی قبلی دندانت را شکسته بود!" if cd_mult > 1 else ""
            await msg.reply_text(
                f"🩸 هنوز تشنگیِ قبلی در دهانت است!{extra}\n"
                f"⏳ کول‌داون: <code>{dur}</code> دیگر "
                f"(فعالیت تو این را کم می‌کند)", parse_mode="HTML")
            return
        if user.id in ACTIVE_BITES or victim_id in ACTIVE_BITES:
            await msg.reply_text("⏳ یکی از دو طرف درگیرِ گاز گرفتنِ دیگری است!", parse_mode="HTML")
            return

        # ---- هدف ----
        victim_eu = await get_entity_user(db, victim_id)
        v_user = await get_user(db, victim_id)
        victim_name = await get_display_name(db, victim_id)

        # ---- V155: خواب ابدی — تابوت امن است ----
        try:
            from handlers.entity_blood import is_sleeping
            v_sleeping, _sl = await is_sleeping(db, victim_id)
            if v_sleeping:
                await msg.reply_text(
                    f"💤 {esc(victim_name)} در <b>خواب ابدی</b> است!\n"
                    "تابوتش را بیدار نکن — شب به او راه ندارد!", parse_mode="HTML")
                return
            a_sleeping, _ = await is_sleeping(db, user.id)
            if a_sleeping:
                await msg.reply_text(
                    "💤 تو در خواب ابدی هستی! اول از تابوت بیدار شو — خواب‌گرد گاز نمی‌گیرد!",
                    parse_mode="HTML")
                return
        except Exception:
            pass

        # ---- قانون سطح (فقط بین صاحبان موجودیت) ----
        if victim_eu and victim_eu.get("race"):
            a_lvl = get_player_level_safe(a_user, user.id)
            v_lvl = get_player_level_safe(v_user, victim_id)
            if a_lvl < v_lvl:
                await msg.reply_text(
                    f"⛔ موجودِ سطح‌بالاتر را نمی‌شود گاز گرفت!\n"
                    f"{race_icon} سطحِ تو: <b>{en_num(a_lvl)}</b> — "
                    f"سطحِ شکار: <b>{en_num(v_lvl)}</b>\n"
                    "اول صعود کن؛ بعد برگرد!", parse_mode="HTML")
                return

        # 🌸 گل شاه‌پسند — سپر یک‌بارمصرف (انبار فانی)
        flower_held = False
        try:
            async with db.execute(
                    "SELECT quantity FROM inventory WHERE user_id = ? AND item_name = 'shah_pasand' AND quantity > 0",
                    (victim_id,)) as cur:
                flower_held = await cur.fetchone() is not None
        except Exception:
            flower_held = False
        if flower_held:
            await db.execute(
                "UPDATE inventory SET quantity = quantity - 1 WHERE user_id = ? AND item_name = 'shah_pasand' "
                "AND quantity > 0", (victim_id,))
            # ---- V155 (فرمان مالک): کول‌داون ×۵ + جریمهٔ طلا 5K-50K + ಠ_ಠ ----
            import json as _json
            now = datetime.now(timezone.utc).isoformat()
            await db.execute(
                "INSERT INTO entity_bites (biter_id, victim_id, race, rewards, at) VALUES (?, ?, ?, ?, ?)",
                (user.id, victim_id, race,
                 _json.dumps({"cd_mult": config.BITE_FLOWER_COOLDOWN_MULT}), now))
            fine = random.randint(*config.BITE_FLOWER_FINE_GOLD)
            async with db.execute("SELECT gold FROM users WHERE user_id = ?", (user.id,)) as cur:
                ar = await cur.fetchone()
            paid = min(fine, (ar[0] or 0) if ar else 0)
            if paid > 0:
                await db.execute("UPDATE users SET gold = MAX(0, gold - ?) WHERE user_id = ?", (paid, user.id))
            await db.commit()
            face = config.BITE_FLOWER_FACE
            cd_real = cooldown_minutes(user.id) * config.BITE_FLOWER_COOLDOWN_MULT
            await msg.reply_text(
                f"🌸 <b>گل شاه‌پسند!</b> {face}\n"
                f"{esc(victim_name)} گل شاه‌پسند در دست داشت — {race_name} با یک نگاهِ تلخ عقب کشید!\n"
                f"🌸 گل مصرف شد؛ نیش به بوی شهد خورد.\n{SEP}\n"
                f"{face} کول‌داونِ تو ×{en_num(config.BITE_FLOWER_COOLDOWN_MULT)} شد: "
                f"<code>{en_num(cd_real)}</code> دقیقه!\n"
                f"💸 جریمهٔ گازِ شکسته: <code>-{format_big(paid)}</code> طلا", parse_mode="HTML")
            try:
                await ctx.bot.send_message(
                    victim_id,
                    f"🌸 <b>گل شاه‌پسند جانت را نجات داد!</b> {face}\n"
                    f"{race_icon} یک {race_name} به نام {esc(user.first_name or 'ناشناس')} خواست تو را گاز بگیرد\n"
                    "اما گل شاه‌پسندت گاز را خنثی کرد (گل مصرف شد).\n"
                    f"😏 او حالا {en_num(cd_real)} دقیقه محکوم است و جریمهٔ طلا هم داد!",
                    parse_mode="HTML")
            except Exception:
                pass
            return

        # ---- جایزه (V181: همهٔ قربانی‌ها فانی‌اند — ضریب پول بیشتر همیشه فعال) ----
        rw = _roll_rewards()
        rw["gold"] = int(rw["gold"] * config.BITE_MORTAL_BONUS)
        rw["stone"] = int(rw["stone"] * config.BITE_MORTAL_BONUS)

        # ---- کسر از قربانی (همان لحظه) + ثبت گاز ----
        victim_loss = {}
        for k, _ in REWARD_LINES:
            have = v_user[k] if k in v_user.keys() else 0
            have = have or 0
            take = min(have, rw[k])
            if take > 0:
                victim_loss[k] = take
        for k, v in victim_loss.items():
            await db.execute(f"UPDATE users SET {k} = MAX(0, {k} - ?) WHERE user_id = ?", (v, victim_id))
        now = datetime.now(timezone.utc).isoformat()
        await db.execute(
            "INSERT INTO entity_bites (biter_id, victim_id, race, rewards, at) VALUES (?, ?, ?, ?, ?)",
            (user.id, victim_id, race, str(rw), now))
        await db.commit()
        a_name = await get_display_name(db, user.id)

        ACTIVE_BITES.add(user.id)
        ACTIVE_BITES.add(victim_id)
        # V202-FREEZEFIX (فرمان مالک): آیین در تسکِ مستقل — هندلر فوری برمی‌گردد و
        # هیچ آپدیتِ دیگری پشتِ آیینِ ۶۰ثانیه‌ای صف نمی‌کشد؛ بات هرگز متوقف نمی‌ماند.
        def _bite_cleanup(_t):
            ACTIVE_BITES.discard(user.id)
            ACTIVE_BITES.discard(victim_id)
        spawn_ritual(_run_bite(update, ctx, user.id, a_name, victim_id, victim_name,
                               race, race_icon, race_name, rw, victim_loss)
                     ).add_done_callback(_bite_cleanup)
    except Exception as e:
        logger.error(f"entity_bite error: {e}", exc_info=True)
        try:
            await msg.reply_text("🖤 خطا در آیین خون — دوباره تلاش کن.", parse_mode="HTML")
        except Exception:
            pass
    finally:
        await db.close()


async def _run_bite(update, ctx, user_id, a_name, victim_id, victim_name,
                    race, race_icon, race_name, rw, victim_loss):
    """چرخهٔ کامل گاز گرفتن: انیمیشن ۶ مرحله‌ای → جوایز → پیام قربانی
    (تمام کار دیتابیس قبل از انیمیشن تمام و commit شده — اتصال بلاک نمی‌شود)"""
    msg = update.message

    # ---- انیمیشن: ۶ مرحله × ۱۰ ثانیه ----
    pool = list(VAMPIRE_EVENTS if race == RACE_VAMPIRE else WEREWOLF_EVENTS)
    random.shuffle(pool)
    try:
        anim = await asyncio.wait_for(msg.reply_text("...", parse_mode="HTML"), timeout=30)
    except Exception:
        anim = None
    total = config.BITE_STAGES
    for stage in range(1, total + 1):
        remain_s = (total - stage) * config.BITE_STAGE_INTERVAL
        mm, ss = divmod(remain_s, 60)
        if stage < total:
            event = pool[stage - 1]
            text = (
                f"{race_icon} <b>گاز گرفتن — آیین خون و وحش</b>\n"
                f"🎯 شکار: {esc(victim_name)} | 🩸 {race_name}: {esc(a_name)}\n"
                f"{SEP}\n"
                f"⚡ <b>اتفاق {en_num(stage)}/{en_num(total)}</b> — ⏳ {en_num(mm):0>2}:{en_num(ss):0>2} تا پایان\n"
                f"{SEP}\n"
                f"{esc(event)}")
        else:
            text = (
                f"{race_icon} <b>گاز گرفتن — پایانِ آیین</b>\n"
                f"🎯 شکار: {esc(victim_name)} | 🩸 {race_name}: {esc(a_name)}\n"
                f"{SEP}\n"
                f"{DEATH_PHRASE}\n"
                f"{esc('روحِ قربانی به آسمانِ خاکستر رفت؛ شب سیر شد.')}\n"
                f"{SEP}\n"
                f"🕐 ساعت مرگ: <code>{_now_hms()}</code>")
        if anim:
            try:
                await asyncio.wait_for(anim.edit_text(text, parse_mode="HTML"), timeout=30)
            except Exception:
                anim = None
        if stage < total:
            await asyncio.sleep(config.BITE_STAGE_INTERVAL)

    # ---- اعطای جوایز به مهاجم (V181: ارز فانی) ----
    db2 = await get_db()
    try:
        await grant_mortal_currencies(db2, user_id, **rw)
        # V181: گازِ موفق گرگینه روی خون‌آشام → زخم گرگی (پیشنهاد 2 — جانشین زخمِ دوئل)
        if race == RACE_WEREWOLF:
            try:
                from db import get_entity_user as _geu
                from handlers.entity_blood import apply_wolf_wound
                victim_eu2 = await _geu(db2, victim_id)
                if victim_eu2 and victim_eu2.get("race") == RACE_VAMPIRE:
                    await apply_wolf_wound(db2, victim_id, source="bite")
                    await db2.commit()
                    try:
                        await ctx.bot.send_message(
                            victim_id,
                            "🩸 <b>زخم گرگی خوردی!</b>\n\n"
                            f"تا <code>{en_num(config.WOLF_WOUND_HOURS)}</code> ساعت: حالت ضعفی همه‌چیز -"
                            f"{en_num(config.WOLF_WOUND_PROD_PCT)}٪\n"
                            "🧛 درمان: خون اشرافی (فروشگاه موجودیت یا انبار خون)",
                            parse_mode="HTML")
                    except Exception:
                        pass
            except Exception:
                pass
        # V155: خونِ تازه → انبار خون خون‌آشام (پیشنهاد 20)
        if race == RACE_VAMPIRE:
            try:
                from handlers.entity_blood import bb_earn
                units = await bb_earn(db2, user_id, config.BLOOD_BITE_UNITS)
                await db2.commit()
                try:
                    await ctx.bot.send_message(
                        user_id,
                        f"🩸 <b>+{en_num(units)}</b> واحد خونِ تازه به <b>انبار خون</b> ریخت!\n"
                        "🧛 پنل موجودیت ← 🩸 انبار خون",
                        parse_mode="HTML")
                except Exception:
                    pass
            except Exception:
                pass
        await db2.commit()
    finally:
        await db2.close()

    # ---- پیام نهایی گروه ----
    loss_block = ""
    if victim_loss:
        loss_lines = []
        for k, label in REWARD_LINES:
            if k in victim_loss:
                icon = label.split(" ")[0]
                nm = " ".join(label.split(" ")[1:])
                loss_lines.append(f"  {icon} {nm}: <code>-{format_big(victim_loss[k])}</code>")
        loss_block = "💸 <b>آنچه از قربانی رفت:</b>\n" + "\n".join(loss_lines) + "\n"
    final_group = (
        f"{race_icon} <b>گاز گرفتن تمام شد — قربانی جان سپرد</b>\n"
        f"🎯 {esc(victim_name)} | 🩸 {esc(a_name)} ({race_name})\n"
        f"{SEP}\n"
        f"{DEATH_PHRASE}\n\n"
        f"{_rewards_block(rw)}\n"
        f"{loss_block}"
        f"🕐 ساعت: <code>{_now_hms()}</code>")
    try:
        if anim:
            await anim.edit_text(final_group, parse_mode="HTML")
        else:
            await msg.reply_text(final_group, parse_mode="HTML")
    except Exception:
        pass

    # ---- ۱۰۰٪ پیام کامل به قربانی (فرمان مالک) ----
    victim_pm = (
        f"{race_icon} <b>تو گاز گرفته شدی!</b>\n"
        f"{SEP}\n"
        f"🩸 موجود: <b>{race_name}</b> — {esc(a_name)} (<code>{en_num(user_id)}</code>)\n"
        f"🕐 ساعت مرگ: <code>{_now_hms()}</code>\n"
        f"{SEP}\n"
        f"{DEATH_PHRASE}\n\n"
        f"{_rewards_block(rw)}\n"
        f"{loss_block}"
        "🖤 شب تو را بلعید؛ قهقههٔ موجود تا صبح در گوشت است.")
    try:
        await ctx.bot.send_message(victim_id, victim_pm, parse_mode="HTML")
    except Exception:
        pass
