# -*- coding: utf-8 -*-
"""V155→V181 (فرمان مالک) — پیشنهاد 18: اجبار 🧠 — قدرت ذهنی خون‌آشام (پورت فانی)
ریپلای روی پیام کاربر فانی در گروه + «اجبار» →

• خون‌آشام (موجودیت) با هزینهٔ اعتبار ذهن کاربر را تسخیر می‌کند و یکی از
  سه فرمان سبک را اجرا می‌کند:
  💰 «طلا بده»  → قربانی 2-5٪ طلایش (کف 1K / سقف 500K) را می‌دهد
  🗣 «سخن بگو» → قربانی جملهٔ خون‌آشام را در گروه فریاد می‌زند
  😶 «آرام باش» → قربانی 1 ساعت نمی‌تواند نبرد بدهد

• سقف‌ها: هر خون‌آشام 3 اجبار در روز | هر کاربر 1 اجبار در روز
• 🌸 اگر قربانی «گل شاه‌پسند» (ورابین) در کیسه داشته باشد اجبار برمی‌گردد و
  خون‌آشام جریمهٔ طلا می‌شود (گل مصرف نمی‌شود — هالهٔ همیشگی!)
• پیام کامل به قربانی هم می‌رسد؛ اعداد انگلیسی و قابل کپی"""
import logging
import random
import time as _time
from datetime import datetime, timedelta, timezone

from telegram import Update
from telegram.ext import ContextTypes

import config
from db import get_db, get_user, update_user, get_entity_user
from handlers.entity_common import get_display_name as _gdn, grant_mortal_currencies, take_mortal_currency
from handlers.entities import RACE_VAMPIRE
from handlers.entity_common import get_display_name
from utils.helpers import esc, en_num, format_big
from utils.keyboards import IKB, KB, COLOR_BLUE, COLOR_GREEN, COLOR_RED, COLOR_YELLOW

logger = logging.getLogger(__name__)

# وضعیت‌های در انتظار ورودی (جملهٔ سخن بگو)
COMPULSION_STATE = {}  # vampire_id → {"stage": "sentence", "victim": int, "time": iso, "msg_id": int}

SEP = "⎯" * 22


def _now():
    return datetime.now(timezone.utc)


def _today_key():
    return _now().strftime("%Y-%m-%d")


async def _has_flower_mortal(db, victim_id: int) -> bool:
    """فانی گل شاه‌پسند دارد؟ (انبار دنیای فانی — هالهٔ همیشگی، مصرف نمی‌شود)"""
    try:
        async with db.execute(
                "SELECT quantity FROM inventory WHERE user_id = ? AND item_name = 'shah_pasand' AND quantity > 0",
                (victim_id,)) as cur:
            return await cur.fetchone() is not None
    except Exception:
        return False


async def _count_today(db, sql_cond: str, uid: int) -> int:
    today = _today_key()
    async with db.execute(
            f"SELECT COUNT(*) FROM entity_compulsions WHERE {sql_cond} = ? AND at >= ?",
            (uid, today)) as cur:
        return (await cur.fetchone())[0]


# ==================== فرمان اصلی: ریپلای + «اجبار» ====================

async def compulsion_help(update: Update, ctx):
    text = (
        "🧠 <b>اجبار — قدرت ذهنی خون‌آشام</b> 🧠\n\n"
        "ریپلای روی پیام کاربرِ مورد نظر در گروه بزن و بنویس:\n"
        f"<code>{config.COMPULSION_CMD}</code>\n\n"
        "🩸 بعد از تسخیر ذهن، یکی از سه فرمان را انتخاب می‌کنی:\n"
        "💰 <b>طلا بده</b> — فانی 2-5٪ طلایش را می‌دهد\n"
        "🗣 <b>سخن بگو</b> — فانی جملهٔ تو را در گروه فریاد می‌زند\n"
        "😶 <b>آرام باش</b> — فانی 1 ساعت نمی‌تواند نبرد بدهد\n\n"
        f"⭐ هزینهٔ هر اجبار: <code>{format_big(config.COMPULSION_COST_CREDIT)}</code> اعتبار\n"
        f"🧠 سقف تو: <code>{en_num(config.COMPULSION_DAILY_VAMPIRE)}</code> اجبار در روز | هر فانی روزی یک بار\n"
        "🌸 اگر قربانی گل شاه‌پسند داشته باشد اجبار برمی‌گردد و جریمه می‌شوی!")
    if update.message:
        await update.message.reply_text(text, parse_mode="HTML")


async def entity_compel_cmd(update: Update, ctx, victim_id: int):
    """ریپلای + «اجبار» — شروع تسخیر ذهن"""
    user = update.effective_user
    msg = update.message
    if not msg:
        return
    chat = update.effective_chat
    if chat and chat.type == "private":
        await msg.reply_text("🧠 اجبار فقط در گروه‌ها کار می‌کند! روی پیام قربانی ریپلای کن.", parse_mode="HTML")
        return
    if victim_id == user.id:
        await msg.reply_text("🧠 ذهن خودت را تسخیر می‌کنی؟! خون‌آشام‌ها هم بامی‌زه‌اند 🗿", parse_mode="HTML")
        return
    db = await get_db()
    try:
        # ---- مهاجم: خون‌آشام واقعی ----
        eu = await get_entity_user(db, user.id)
        if not eu or eu.get("race") != RACE_VAMPIRE:
            await msg.reply_text(
                "🦇 فقط خون‌آشام‌ها چشمِ اجبار دارند!\n"
                "اول در «🎯 پیشرفته ← 🧬 موجودیت» (سطح ۳۰) خون‌آشام شو.", parse_mode="HTML")
            return
        # ---- هدف: فانی واقعی ----
        v_eu = await get_entity_user(db, victim_id)
        if v_eu and v_eu.get("race"):
            await msg.reply_text(
                "🧠 چشم‌هایت می‌درخشند اما کاری نمی‌کنند!\n"
                "اجبار روی <b>موجودهای شب</b> کار نمی‌کند — ذهن مقاوم دارند.",
                parse_mode="HTML")
            return
        v_user = await get_user(db, victim_id)
        if not v_user:
            await msg.reply_text("🚫 این کاربر هنوز در امپراطوری ثبت‌نام نکرده!", parse_mode="HTML")
            return
        victim_name = await get_display_name(db, victim_id)

        # ---- 🌸 گل شاه‌پسند (ورابین) → برگشت اجبار + جریمه ----
        if await _has_flower_mortal(db, victim_id):
            _u = await get_user(db, user.id)
            fine = min(config.COMPULSION_FINE_GOLD, (_u["gold"] or 0) if _u else 0)
            if fine > 0:
                await db.execute("UPDATE users SET gold = MAX(0, gold - ?) WHERE user_id = ?", (fine, user.id))
                async with db.execute("SELECT gold FROM users WHERE user_id = ?", (victim_id,)) as cur:
                    vr = await cur.fetchone()
                if vr:
                    await update_user(db, victim_id, gold=(vr[0] or 0) + fine)
            await db.commit()
            await msg.reply_text(
                f"🌸 <b>اجبار برگشت! {config.BITE_FLOWER_FACE}</b>\n{SEP}\n"
                f"🧠 {esc(await get_display_name(db, user.id))} خیره شد... اما فانی "
                f"«{esc(victim_name)}» 🌸 <b>گل شاه‌پسند</b> در کیسه داشت!\n"
                "🧠 چشم‌های خونین سوخت؛ ذهنِ فانی مثل آینه شکست!\n\n"
                f"💸 جریمهٔ برگشتِ اجبار: <code>-{format_big(fine)}</code> طلا → به جیبِ فانی!\n"
                "💡 گل شاه‌پسند مصرف نمی‌شود — تا وقتی در کیسه است هاله دارد!",
                parse_mode="HTML")
            try:
                await ctx.bot.send_message(
                    victim_id,
                    f"🌸 <b>گل شاه‌پسند جانت را نجات داد!</b> {config.BITE_FLOWER_FACE}\n"
                    f"🧠 یک خون‌آشام خواست ذهنت را تسخیر کند — گل شاه‌پسندت اجبارش را به خودش برگرداند!\n"
                    f"💰 جریمهٔ او ({format_big(fine)} طلا) به کیسهٔ تو ریخت!",
                    parse_mode="HTML")
            except Exception:
                pass
            logger.info(f"ECOMPEL BACKFIRE: vampire={user.id} victim={victim_id} fine={fine}")
            return

        # ---- سقف روزانه‌ها ----
        v_count = await _count_today(db, "vampire_id", user.id)
        if v_count >= config.COMPULSION_DAILY_VAMPIRE:
            await msg.reply_text(
                f"🧠 ذهنِ تو خسته شد! سقف امروز: <code>{en_num(config.COMPULSION_DAILY_VAMPIRE)}</code> اجبار — "
                "فردا شب دوباره!", parse_mode="HTML")
            return
        t_count = await _count_today(db, "victim_id", victim_id)
        if t_count >= 1:
            await msg.reply_text(
                f"🧠 ذهنِ {esc(victim_name)} امروز قبلاً یک بار تسخیر شده — هر کس روزی یک بار!",
                parse_mode="HTML")
            return

        # ---- هزینه (V181: اعتبار فانی) ----
        paid = await take_mortal_currency(db, user.id, "credit", config.COMPULSION_COST_CREDIT)
        if paid is None:
            await msg.reply_text(
                f"⭐ هزینهٔ اجبار <code>{format_big(config.COMPULSION_COST_CREDIT)}</code> اعتبار است — کافی نداری!",
                parse_mode="HTML")
            return
        await db.commit()

        # ---- انتخاب فرمان ----
        kb = KB([
            [IKB("💰 طلا بده", f"ecompel_{victim_id}_gold", COLOR_YELLOW),
             IKB("🗣 سخن بگو", f"ecompel_{victim_id}_speech", COLOR_GREEN)],
            [IKB("😶 آرام باش", f"ecompel_{victim_id}_calm", COLOR_BLUE)],
        ])
        await msg.reply_text(
            f"🧠 <b>ذهنِ {esc(victim_name)} تسخیر شد!</b> 🧠\n{SEP}\n"
            f"🦇 {esc(await get_display_name(db, user.id))} خیره شد و چشم‌هایش مثل شبِ بی‌ستاره درخشید!\n"
            f"⭐ هزینه: <code>-{format_big(config.COMPULSION_COST_CREDIT)}</code> اعتبار\n\n"
            "اکنون فرمانِ بده:",
            parse_mode="HTML", reply_markup=kb)
        logger.info(f"ECOMPEL OPEN: vampire={user.id} victim={victim_id}")
    except Exception as e:
        logger.error(f"compel cmd error: {e}", exc_info=True)
        try:
            await msg.reply_text("🧠 چشم‌ها سوخت اما ذهن مقاومت کرد — دوباره تلاش کن.", parse_mode="HTML")
        except Exception:
            pass
    finally:
        await db.close()


# ==================== اجرای فرمان‌های سه‌گانه ====================

async def compulsion_pick(update: Update, ctx, victim_id: int, kind: str):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        eu = await get_entity_user(db, user.id)
        if not eu or eu.get("race") != RACE_VAMPIRE:
            await q.answer("🦇 فقط خون‌آشام!", show_alert=True)
            return
        v_user = await get_user(db, victim_id)
        if not v_user:
            await q.answer("فانی یافت نشد!", show_alert=True)
            return
        victim_name = await get_display_name(db, victim_id)
        vamp_name = await get_display_name(db, user.id)
        now = _now().isoformat()

        if kind == "gold":
            # 💰 طلا بده — 2-5٪ (کف/سقف)
            pct = random.uniform(*config.COMPULSION_GOLD_PCT)
            amount = int((v_user["gold"] or 0) * pct / 100)
            amount = max(config.COMPULSION_GOLD_MIN, min(amount, config.COMPULSION_GOLD_MAX))
            amount = min(amount, v_user["gold"] or 0)
            if amount <= 0:
                await q.answer("این فانی هیچ طلا ندارد — ذهنش خالی‌تر از جیبش است! 🗿", show_alert=True)
                return
            await update_user(db, victim_id, gold=max(0, (v_user["gold"] or 0) - amount))
            await grant_mortal_currencies(db, user.id, gold=amount)
            await db.execute(
                "INSERT INTO entity_compulsions (vampire_id, victim_id, kind, detail, at) VALUES (?, ?, 'gold', ?, ?)",
                (user.id, victim_id, str(amount), now))
            await db.commit()
            group_text = (
                f"🧠 <b>اجبار خون‌آشامی!</b> 🧠\n{SEP}\n"
                f"🦇 {esc(vamp_name)} خیره شد → دستِ {esc(victim_name)} مثل سُکوتِ شب، لرزان به جیبش رفت...\n"
                f"💰 «طلا بده!» — و او داد: <code>-{format_big(amount)}</code> طلا\n{SEP}\n"
                f"🩸 جیبِ خون‌آشام: <code>+{format_big(amount)}</code> طلا")
            pm_text = (
                f"🧠 <b>ذهنت را تسخیر کردند!</b> 🧠\n{SEP}\n"
                f"🦇 {esc(vamp_name)} (<code>{en_num(user.id)}</code>) به چشمانت خیره شد و ناخواسته "
                f"<code>{format_big(amount)}</code> طلا دادی!\n"
                "🌸 گل شاه‌پسند در فروشگاه ← سپرها، ذهنت را قفل می‌کند!")
        elif kind == "speech":
            # 🗣 سخن بگو — جمله از خون‌آشام (حالت منتظر ورودی)
            COMPULSION_STATE[user.id] = {"stage": "sentence", "victim": victim_id,
                                         "time": now, "victim_name": victim_name}
            await q.answer("🗣 جمله‌ات را در پیام بعدی بنویس (تا 2 دقیقه)!", show_alert=True)
            try:
                await q.message.reply_text(
                    f"🗣 <b>فرمانِ سخن!</b>\n\n"
                    f"جمله‌ای که {esc(victim_name)} باید در گروه فریاد بزند را در «یک پیام» بنویس "
                    f"(حداکثر {en_num(config.COMPULSION_SENTENCE_MAX)} حرف، 2 دقیقه فرصت):",
                    parse_mode="HTML")
            except Exception:
                pass
            return
        elif kind == "calm":
            # 😶 آرام باش — 1 ساعت بدون نبرد فانی
            until = _now() + timedelta(hours=config.COMPULSION_CALM_HOURS)
            await db.execute(
                "INSERT INTO entity_compulsions (vampire_id, victim_id, kind, detail, at) VALUES (?, ?, 'calm', ?, ?)",
                (user.id, victim_id, until.isoformat(), now))
            await db.commit()
            group_text = (
                f"🧠 <b>اجبار خون‌آشامی!</b> 🧠\n{SEP}\n"
                f"🦇 {esc(vamp_name)} زمزمه کرد: «آرام باش...»\n"
                f"😶 {esc(victim_name)} ناگهان آرام شد — برای <code>{en_num(config.COMPULSION_CALM_HOURS)}</code> ساعت "
                "نه شمشیری می‌کشد، نه نبردی می‌رود!")
            pm_text = (
                f"🧠 <b>ذهنت را تسخیر کردند!</b> 🧠\n"
                f"🦇 {esc(vamp_name)} فرمان داد آرام باشی — "
                f"<code>{en_num(config.COMPULSION_CALM_HOURS)}</code> ساعت نمی‌توانی نبرد بدهی!\n"
                "🌸 گل شاه‌پسند بخر تا دفعهٔ بعد ذهنت قفل بماند!")
        else:
            await q.answer("فرمان ناشناخته!", show_alert=True)
            return
        await q.answer("🧠 اجبار اجرا شد!", show_alert=True)
        try:
            await q.message.reply_text(group_text, parse_mode="HTML")
        except Exception:
            pass
        try:
            await ctx.bot.send_message(victim_id, pm_text, parse_mode="HTML")
        except Exception:
            pass
        logger.info(f"ECOMPEL DO: vampire={user.id} victim={victim_id} kind={kind}")
    except Exception as e:
        logger.error(f"compel pick error: {e}", exc_info=True)
    finally:
        await db.close()


async def compulsion_sentence_received(update, ctx):
    """جملهٔ «سخن بگو» رسید → قربانی در گروه فریاد می‌زند"""
    user = update.effective_user
    state = COMPULSION_STATE.get(user.id)
    if not state or state.get("stage") != "sentence":
        return False
    text = ((update.message.text or "") if update.message else "").strip()
    if not text:
        return True
    elapsed = (_now() - datetime.fromisoformat(state["time"])).total_seconds()
    if elapsed > 120:
        COMPULSION_STATE.pop(user.id, None)
        await update.message.reply_text("⌛ مهلت جمله تمام شد — دوباره اجبار بزن!", parse_mode="HTML")
        return True
    COMPULSION_STATE.pop(user.id, None)
    sentence = text[:config.COMPULSION_SENTENCE_MAX]
    victim_id = state["victim"]
    victim_name = state.get("victim_name") or f"فرعون #{victim_id}"
    db = await get_db()
    try:
        vamp_name = await get_display_name(db, user.id)
        await db.execute(
            "INSERT INTO entity_compulsions (vampire_id, victim_id, kind, detail, at) VALUES (?, ?, 'speech', ?, ?)",
            (user.id, victim_id, sentence[:200], _now().isoformat()))
        await db.commit()
        await update.message.reply_text(
            f"🧠 <b>اجبارِ سخن!</b> 🧠\n{SEP}\n"
            f"🦇 {esc(vamp_name)} زمزمه کرد و... {esc(victim_name)} مثل عروسکِ خونین فریاد زد:\n\n"
            f"🗣 «<b>{esc(sentence)}</b>»\n\n{SEP}\n"
            "🤡 کل گروه شنید — و او نتوانست جلوی دهانش را بگیرد!",
            parse_mode="HTML")
        try:
            await ctx.bot.send_message(
                victim_id,
                f"🧠 <b>ذهنت را تسخیر کردند!</b>\n"
                f"🦇 {esc(vamp_name)} تو را وادار کرد در گروه فریاد بزنی:\n"
                f"🗣 «{esc(sentence)}»\n"
                "🌸 گل شاه‌پسند بخر تا خون‌آشام‌ها ذهنت را نبوسند!",
                parse_mode="HTML")
        except Exception:
            pass
        logger.info(f"ECOMPEL SPEECH: vampire={user.id} victim={victim_id}")
    finally:
        await db.close()
    return True


async def is_calm_locked(db, user_id: int):
    """آرام باش فعال؟ (برای گِیت نبرد فانی)"""
    try:
        async with db.execute(
                "SELECT detail FROM entity_compulsions WHERE victim_id = ? AND kind = 'calm' "
                "ORDER BY id DESC LIMIT 1", (user_id,)) as cur:
            row = await cur.fetchone()
        if not row:
            return False
        until = None
        try:
            until = datetime.fromisoformat(row[0])
        except Exception:
            return False
        return until and until > _now()
    except Exception:
        return False
