"""
اجتماعی: ازدواج، فرزندان، دزدی، طلاق - V23 کامل
"""
import logging, aiosqlite, json, random, os
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import get_db, get_user, ensure_user, update_user
from utils.keyboards import back_button, IKB, COLOR_GREEN, COLOR_BLUE, COLOR_RED, COLOR_YELLOW, safe_edit_or_reply, is_style_error, strip_styles, disable_button_styles
from utils.helpers import touch_user, to_persian_num, esc, is_jailed, is_frozen, en_num
from utils.messages import (MARRY_PROPOSE_MSG, MARRY_SUCCESS_MSG, CHILD_BORN_MSG, BABY_DUE_MSG,
                            STEAL_SUCCESS_MSG, STEAL_FAIL_MSG, ALREADY_MARRIED_MSG, INSUFFICIENT_FUNDS,
                            JAILED_MSG, FROZEN_MSG_USER, DIVORCE_CONFIRM_MSG, DIVORCE_SUCCESS_MSG,
                            DIVORCE_NOT_MARRIED_MSG, BABY_NOT_READY_MSG, BABY_BORN_MSG)
from config import (MARRIAGE_COST_GOLD, MARRIAGE_COST_CREDIT, STEAL_COOLDOWN_HOURS,
                    STEAL_SUCCESS_CHANCE, STEAL_MIN_PERCENT, STEAL_MAX_PERCENT,
                    STEAL_FAIL_GOLD_PENALTY, STEAL_FAIL_CREDIT_PENALTY,
                    REPRODUCTION_MIN_CREDIT, REPRODUCTION_COOLDOWN_DAYS, REPRODUCTION_DURATION_DAYS,
                    ADMIN_ID)
from handlers.common import respond
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)
BABY_NAMES_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "baby_names.json")
PENDING_PROPOSALS = {}


# ═══════════ V195 (فرمان مالک): ازدواجِ چند-همسریِ سطحی ═══════════
# سطح 5←۱ همسر | 12←۲ | 25←۳ | 40←۴ | 60←۵
SPOUSE_LIMITS = ((5, 1), (12, 2), (25, 3), (40, 4), (60, 5))


def spouse_limit(level):
    lim = 0
    for lv, n in SPOUSE_LIMITS:
        if (level or 0) >= lv:
            lim = n
    return lim


def spouse_limit_text():
    return ("💍 سقفِ همسر بر اساسِ سطح:\n"
            "• سطح ۵+ ← ۱ همسر/شوهر\n• سطح ۱۲+ ← ۲\n• سطح ۲۵+ ← ۳\n"
            "• سطح ۴۰+ ← ۴\n• سطح ۶۰+ ← ۵")


async def active_spouse_ids(db, uid):
    """شناسهٔ همسرانِ فعلی (ازدواج‌های ناطلقه)"""
    async with db.execute(
            "SELECT user1_id, user2_id FROM marriages "
            "WHERE (user1_id=? OR user2_id=?) AND divorced=0", (uid, uid)) as cur:
        rows = await cur.fetchall()
    return {r[0] if r[1] == uid else r[1] for r in rows}


async def marriage_conditions(db, uid, other_id):
    """شرایطِ فرمانِ مالک: خانه (یکی از دو طرف کافی) | بیماریِ فعال: هیچ‌کدام |
    ساختمان‌ها: همهٔ ساختمان‌هایِ یکی از دو طرف سطح ۶+ (حداقل ۴ ساختمان).
    برمی‌گرداند (ok, دلیل)"""
    async with db.execute(
            "SELECT COUNT(*) FROM houses WHERE owner_id IN (?, ?)", (uid, other_id)) as cur:
        n_house = (await cur.fetchone())[0]
    if n_house <= 0:
        return False, "🏠 خانه: حداقل یکی از دو طرف باید خانهٔ فرعونی داشته باشد!"
    for who, pid in (("تو", uid), ("طرف مقابل", other_id)):
        async with db.execute(
                "SELECT COUNT(*) FROM user_diseases WHERE user_id=? AND status='active'",
                (pid,)) as cur:
            n_dis = (await cur.fetchone())[0]
        if n_dis > 0:
            return False, f"🩺 {who} {en_num(n_dis)} بیماریِ فعال داری! اول درمان کن."
    ok_build = False
    best = ""
    for pid in (uid, other_id):
        async with db.execute(
                "SELECT type, level FROM buildings WHERE user_id=?", (pid,)) as cur:
            brows = await cur.fetchall()
        nb, minlv = len(brows), min((b[1] or 0) for b in brows) if brows else 0
        if (nb or 0) >= 4 and minlv >= 6:
            ok_build = True
            break
        lows = [t for t, lv in brows if (lv or 0) < 6]
        if lows:
            best = f"🏗 ساختمان‌هایِ زیرِ سطحِ ۶: {en_num(len(lows))} عدد ({'، '.join(lows[:4])})"
    if not ok_build:
        return False, ("🏗 ساختمان‌ها: همهٔ ساختمان‌هایِ یکی از دو طرف باید سطحِ ۶+ باشد "
                       "(حداقل ۴ ساختمان). " + (best or "هنوز ساختمانِ کافی نساخته‌ای!"))
    return True, ""


async def cmd_marry(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
        if is_command:
            from utils.helpers import send_typing_action, send_command_sticker
            await send_typing_action(update, ctx)
            await send_command_sticker(update, "marry")
        chat = update.effective_chat
        if chat.type == "private":
            text = (
                "💍 <b>ازدواج در امپراطوری</b> 💍\n\n"
                "📍 <b>ازدواج فقط در گروه امکان‌پذیر است.</b>\n\n"
                # V124-FIX: قبلاً متن قدیمی «500 طلا + 50 اعتبار» بود ولی هزینه واقعی از V113 همین است
                f"💰 <b>هزینه:</b> {to_persian_num(MARRIAGE_COST_GOLD)} طلا + {to_persian_num(MARRIAGE_COST_CREDIT)} اعتبار\n"
                "🎯 <b>روش:</b> در گروه روی پیام کسی reply کن و /marry بزن"
            )
            await respond(update, ctx, text, back_button("social_menu"), is_important=True)
            return

        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        if user.id != ADMIN_ID:
            if is_jailed(u):
                await db.close()
                await respond(update, ctx, JAILED_MSG, back_button("social_menu"))
                return
            if is_frozen(u):
                await db.close()
                await respond(update, ctx, FROZEN_MSG_USER, back_button("social_menu"))
                return
        await db.close()

        target = None
        if update.message and update.message.reply_to_message:
            _rt = update.message.reply_to_message.from_user
            if _rt and not _rt.is_bot:  # V214: گاردِ بات
                target = _rt
        elif ctx.args:
            uname = ctx.args[0].lstrip("@")
            db = await get_db()
            # V214: بدونِ حساسیتِ حروف + پشتیبانی از نامِ تازه‌یافته
            async with db.execute("SELECT * FROM users WHERE lower(username) = lower(?) LIMIT 1", (uname,)) as cur:
                row = await cur.fetchone()
            await db.close()
            if row:
                class Tmp:
                    id = row["user_id"]
                    first_name = row["first_name"] or uname
                    username = row["username"]
                target = Tmp()

        if target is None or target.id == user.id:
            text = ("💍 <b>برای ازدواج:</b>\n• روی پیام طرف reply کن و /marry بزن\n"
                    "• یا /marry @username بزن")
            await respond(update, ctx, text, back_button("social_menu"))
            return

        db = await get_db()
        t = await ensure_user(db, target.id, target.username, target.first_name)
        # V195 (فرمان مالک): ازدواجِ چند-همسریِ سطحی — سطح ۵ برای اولین ازدواج + سقفِ همسر
        from db import get_player_level_safe
        u_level = get_player_level_safe(u, user.id)
        t_level = get_player_level_safe(t, target.id)
        for who, lvl in (("تو", u_level), ("طرف مقابل", t_level)):
            if lvl < 5 and who == "تو" and user.id != ADMIN_ID:
                await db.close()
                await respond(update, ctx,
                    f"🔒 <b>عشق داش!</b>\n\n"
                    f"اولین ازدواج از <b>سطح ۵</b> باز می‌شود!\n"
                    f"📊 سطح فعلی شما: <b>{to_persian_num(lvl)}</b>\n\n"
                    + spouse_limit_text(),
                    back_button("social_menu"))
                return
            if lvl < 5 and who == "طرف مقابل" and target.id != ADMIN_ID:
                await db.close()
                await respond(update, ctx,
                    f"🔒 طرف مقابل به <b>سطح ۵</b> نرسیده (سطحِ او: {to_persian_num(lvl)}).",
                    back_button("social_menu"))
                return
        # سقفِ همسرِ هر دو طرف
        for who, uid, lvl in (("تو", user.id, u_level), ("طرف مقابل", target.id, t_level)):
            if uid == ADMIN_ID:
                continue
            lim = spouse_limit(lvl)
            mine = await active_spouse_ids(db, uid)
            if len(mine) >= lim:
                await db.close()
                await respond(update, ctx,
                    f"💍 <b>{'سقفِ همسرِ تو' if who == 'تو' else 'سقفِ همسرِ طرف مقابل'} پر است!</b>\n\n"
                    f"در سطحِ <b>{to_persian_num(lvl)}</b> حداکثر <b>{to_persian_num(lim)}</b> همسر/شوهر مجاز است "
                    f"(فعلاً: {to_persian_num(len(mine))}).\n\n" + spouse_limit_text(),
                    back_button("social_menu"))
                return
        # شرایطِ فرمانِ مالک: خانه + بیماری + ساختمان‌ها
        ok, why = await marriage_conditions(db, user.id, target.id)
        if not ok and user.id != ADMIN_ID and target.id != ADMIN_ID:
            await db.close()
            await respond(update, ctx,
                f"⛔ <b>شرایطِ ازدواج کامل نیست!</b>\n\n{why}\n\n"
                "💍 شرایط: خانه (یکی از دو طرف کافی) | نداشتنِ بیماریِ فعال | ساختمان‌هایِ یکی از دو طرف همه سطحِ ۶+",
                back_button("social_menu"))
            return
        if u["gold"] < MARRIAGE_COST_GOLD or u["credit"] < MARRIAGE_COST_CREDIT:
            await db.close()
            await respond(update, ctx, INSUFFICIENT_FUNDS, back_button("social_menu"))
            return
        await db.close()

        attacker_name = esc(u.get("first_name"))
        defender_name = esc(t.get("first_name"))
        text = MARRY_PROPOSE_MSG.format(user1=attacker_name, user2=defender_name)
        kb = KB([
            [IKB("💍 قبول", f"marry_accept_{user.id}_{target.id}", COLOR_GREEN),
             IKB("❌ رد", f"marry_reject_{user.id}_{target.id}", COLOR_RED)],
        ])
        await respond(update, ctx, text, kb, is_important=True)
        PENDING_PROPOSALS[(user.id, target.id)] = chat.id
    except Exception as e:
        logger.error(f"cmd_marry error: {e}", exc_info=True)
        await respond(update, ctx, f"❌ خطا: {e}", back_button("social_menu"))


async def marry_accept(update: Update, ctx: ContextTypes.DEFAULT_TYPE, proposer_id: int, target_id: int):
    try:
        q = update.callback_query
        user = update.effective_user
        if user.id != target_id:
            await q.answer("فقط طرف پیشنهاد شده می‌تواند قبول کند!", show_alert=True)
            return
        db = await get_db()
        u = await get_user(db, proposer_id)
        t = await get_user(db, target_id)
        if not u or not t:
            await db.close()
            await q.answer("کاربر یافت نشد!", show_alert=True)
            return
        # V195: سقفِ همسرِ هر دو طرف (چند-همسریِ سطحی)
        from db import get_player_level_safe
        p_level = get_player_level_safe(u, proposer_id)
        t_level2 = get_player_level_safe(t, target_id)
        for uid, lvl in ((proposer_id, p_level), (target_id, t_level2)):
            if uid == ADMIN_ID:
                continue
            mine = await active_spouse_ids(db, uid)
            if len(mine) >= spouse_limit(lvl):
                await db.close()
                if lvl < 5:
                    await q.answer(f"سطحِ {'پیشنهاددهنده' if uid == proposer_id else 'پیشنهادگیرنده'} کم است — اولین ازدواج از سطح ۵ باز می‌شود!", show_alert=True)
                else:
                    await q.answer(f"سقفِ همسرِ یکی از شما پر است (سطحِ {lvl} ← حداکثر {spouse_limit(lvl)})!", show_alert=True)
                return
        # V203 (فرمان مالک): دروازهٔ ژنتیکِ ازدواج — سازگاریِ ژنِ برتر یا مجوزِ دکترِ افسانه‌ای
        try:
            from handlers.genetics import check_marriage_genes
            _ok, _why = await check_marriage_genes(db, proposer_id, target_id)
            if not _ok:
                await db.close()
                await q.answer(_why, show_alert=True)
                return
        except Exception:
            pass
        # V214: کسرِ اتمی — اگر بینِ پیشنهاد و قبول خرج کرده باشد، اینجا واقعاً چک می‌شود
        _cur = await db.execute(
            "UPDATE users SET gold = gold - ?, credit = credit - ?, is_married = 1, "
            "spouse_id = ? WHERE user_id = ? AND gold >= ? AND credit >= ?",
            (MARRIAGE_COST_GOLD, MARRIAGE_COST_CREDIT,
             (u.get("spouse_id") or target_id), proposer_id, MARRIAGE_COST_GOLD, MARRIAGE_COST_CREDIT))
        if _cur.rowcount == 0:
            await db.close()
            await q.answer(f"منابعِ پیشنهاددهنده کافی نیست! ({MARRIAGE_COST_GOLD} طلا + {MARRIAGE_COST_CREDIT} اعتبار لازم است)",
                           show_alert=True)
            return
        await update_user(db, target_id, is_married=1, spouse_id=t.get("spouse_id") or proposer_id)
        await db.execute("INSERT INTO marriages (user1_id, user2_id, married_at) VALUES (?, ?, ?)",
                         (proposer_id, target_id, datetime.now(timezone.utc).isoformat()))
        await db.commit()
        await db.close()
        # V237 (پیشنهاد ۱۶): مراسمِ ازدواجِ خاطره‌انگیز — کتیبهٔ مشترک + دعایِ کاهن
        try:
            from datetime import datetime as _dtw237, timezone as _tzw237
            _date237 = to_persian_num(_dtw237.now(_tzw237.utc).strftime("%Y-%m-%d"))
            _plaque237 = (
                "𓂀 <b>کتیبهٔ ازدواجِ معبدِ فراعنه</b> 𓂀\n"
                "━━━━━━━━━━━━━━━━━━\n"
                f"💍 <b>{esc(u.get('first_name'))}</b> ♥ <b>{esc(t.get('first_name'))}</b>\n"
                f"📜 در روزِ {_date237} زیرِ چشمِ رع و نیل، عقدِ ابدی بسته شد.\n\n"
                "🕯 «دعایِ کاهنِ اعظم: ای دو تن که ژن‌هایتان با هم رقص می‌کند،\n"
                "سایه‌تان از طلوع، خوراکتان از نیل و قرنِ‌تان از طلا باشد؛\n"
                "فرزندانِ شما خطِ خونِ فرعون‌ها را جاودانه کنند.» 🕯\n\n"
                f"💰 مهریه: {to_persian_num(MARRIAGE_COST_GOLD)} طلا + {to_persian_num(MARRIAGE_COST_CREDIT)} اعتبار\n"
                "🧬 این کتیبه را نگه دارید — سندِ خطِ خونِ شماست!"
            )
        except Exception:
            _plaque237 = None
        try:
            await ctx.bot.send_message(proposer_id,
                _plaque237 or f"💍 <b>ازدواج شما با {esc(t.get('first_name'))} ثبت شد!</b>",
                parse_mode="HTML")
        except:
            pass
        try:
            await ctx.bot.send_message(target_id,
                _plaque237 or f"💍 <b>ازدواج شما با {esc(u.get('first_name'))} ثبت شد!</b>",
                parse_mode="HTML")
        except:
            pass
        # مراسمِ عمومی در گروه — اگر ازدواج در گروه انجام شده باشد
        try:
            if chat and chat.type in ("group", "supergroup") and _plaque237:
                await ctx.bot.send_message(chat.id,
                    "🎉🎊 <b>مراسمِ عقدِ فرعونی برپاست!</b> 🎊🎉\n" + _plaque237,
                    parse_mode="HTML")
        except Exception:
            pass
        PENDING_PROPOSALS.pop((proposer_id, target_id), None)
        text = MARRY_SUCCESS_MSG.format(user1=esc(u.get("first_name")), user2=esc(t.get("first_name")))
        await q.answer("💍 ازدواج مبارک!", show_alert=True)
        try:
            await q.edit_message_text(text, parse_mode="HTML")
        except:
            pass
    except Exception as e:
        logger.error(f"marry_accept error: {e}", exc_info=True)


async def marry_reject(update: Update, ctx: ContextTypes.DEFAULT_TYPE, proposer_id: int, target_id: int):
    try:
        q = update.callback_query
        user = update.effective_user
        if user.id != target_id:
            await q.answer("فقط طرف پیشنهاد شده می‌تواند رد کند!", show_alert=True)
            return
        PENDING_PROPOSALS.pop((proposer_id, target_id), None)
        await q.answer()
        try:
            await q.edit_message_text("💔 <b>ای دل شکسته!</b> درخواست ازدواج رد شد.", parse_mode="HTML")
        except:
            pass
    except Exception as e:
        logger.error(f"marry_reject error: {e}", exc_info=True)


async def cmd_children(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V214 (فرمان مالک): «فرزندان» → پنلِ کاملِ خانواده — ساختمان/پزشکی/واریز/سودِ ۴٪"""
    try:
        from handlers.children import children_panel
        await children_panel(update, ctx)
    except Exception as e:
        logger.error(f"cmd_children error: {e}", exc_info=True)


async def cmd_reproduce(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    # V214: سقفِ ۷ فرزندِ زنده — در اولین گامِ فرمان چک می‌شود
    try:
        user = update.effective_user
        chat = update.effective_chat
        if chat.type == "private":
            text = (
                "👶 <b>تولید مثل فرعونی</b> 👶\n\n"
                "📍 <b>تولید مثل فقط در گروه امکان‌پذیر است.</b>\n\n"
                "📋 <b>شرایط:</b>\n• باید ازدواج کرده باشید\n• حداقل 1000 اعتبار\n"
                "• هر 20 روز یک بار\n• 10 روز تا تولد\n\n"
                "🎁 <b>پاداش تولد:</b>\n• پسر: 200 طلا\n• دختر: 100 طلا\n• دوقلو: 500 طلا (شانس 5٪)\n\n"
                "🎯 <b>روش:</b> در گروه /reproduce بزن"
            )
            await respond(update, ctx, text, back_button("social_menu"), is_important=True)
            return

        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        if user.id != ADMIN_ID:
            if is_jailed(u):
                await db.close()
                await respond(update, ctx, JAILED_MSG, back_button("social_menu"))
                return
            if is_frozen(u):
                await db.close()
                await respond(update, ctx, FROZEN_MSG_USER, back_button("social_menu"))
                return
        if not u.get("is_married"):
            await db.close()
            await respond(update, ctx, "💍 <b>اول ازدواج کن!</b> برای تولید مثل باید متأهل باشی.", back_button("social_menu"))
            return
        if u.get("baby_due_date"):
            try:
                due_dt = datetime.fromisoformat(u["baby_due_date"])
                now = datetime.now(timezone.utc)
                if now < due_dt:
                    remaining = due_dt - now
                    days = remaining.days
                    hours = int(remaining.total_seconds() // 3600) % 24
                    await db.close()
                    text = BABY_NOT_READY_MSG.format(days=to_persian_num(days), hours=to_persian_num(hours))
                    await respond(update, ctx, text, back_button("social_menu"), is_important=True)
                    return
            except:
                pass
        if u["credit"] < REPRODUCTION_MIN_CREDIT:
            await db.close()
            await respond(update, ctx, f"⭐ <b>اعتبار کافی نیست!</b> نیاز به {to_persian_num(REPRODUCTION_MIN_CREDIT)} اعتبار.", back_button("social_menu"))
            return
        last = u.get("last_reproduction")
        if last:
            try:
                last_dt = datetime.fromisoformat(last)
                if datetime.now(timezone.utc) - last_dt < timedelta(days=REPRODUCTION_COOLDOWN_DAYS):
                    remaining = timedelta(days=REPRODUCTION_COOLDOWN_DAYS) - (datetime.now(timezone.utc) - last_dt)
                    await db.close()
                    await respond(update, ctx, f"⏳ <b>هنوز زود است!</b> {to_persian_num(remaining.days)} روز دیگر صبر کن.", back_button("social_menu"))
                    return
            except:
                pass
        due_date = datetime.now(timezone.utc) + timedelta(days=REPRODUCTION_DURATION_DAYS)
        # V136: ثبت گروهِ محل بارداری برای تولد مطمئن (حتی بعد از ری‌استارت بات)
        await update_user(db, user.id, last_reproduction=datetime.now(timezone.utc).isoformat(),
                          baby_gender=random.choice(["male", "female"]),
                          baby_due_date=due_date.isoformat(),
                          baby_chat_id=chat.id)
        spouse = await get_user(db, u.get("spouse_id")) if u.get("spouse_id") else None
        spouse_name = esc(spouse.get("first_name")) if spouse else "نامشخص"
        user_name = esc(u.get("first_name"))
        await db.commit()
        await db.close()

        text = BABY_DUE_MSG.format(user1=user_name, user2=spouse_name)
        await respond(update, ctx, text, back_button("social_menu"), is_important=True)
        # V124-FIX: قبلاً تولد با تاخیر ثابت ۶۰ ثانیه زمان‌بندی میشد در حالی که پیام
# میگفت ۱۰ روز! الان دقیقاً روی موعد اعلامشده (baby_due_date) متولد میشه.
        try:
            born_delay = max(5, (due_date - datetime.now(timezone.utc)).total_seconds())
        except Exception:
            born_delay = timedelta(days=REPRODUCTION_DURATION_DAYS).total_seconds()
        # V136: اگر job_queue در دسترس نبود (سروش)، تیک نجات‌دهندهٔ baby_due_check_tick
        # هر ۱۰ دقیقه موعد را چک می‌کند و نوزاد را به دنیا می‌آورد — هیچ نوزادی دیگر گم نمی‌شود.
        try:
            if getattr(ctx, "job_queue", None) is not None:
                ctx.job_queue.run_once(baby_born_job, born_delay, data={"user_id": user.id, "chat_id": chat.id},
                                       name=f"baby_born_{user.id}_{int(datetime.now(timezone.utc).timestamp())}")
        except AttributeError:
            pass
    except Exception as e:
        logger.error(f"cmd_reproduce error: {e}", exc_info=True)
        await respond(update, ctx, f"❌ خطا: {e}", back_button("social_menu"))


async def baby_born_job(ctx):
    try:
        data = ctx.job.data
        user_id, chat_id = data["user_id"], data["chat_id"]
        db = await get_db()
        u = await get_user(db, user_id)
        if not u:
            await db.close()
            return
        # V136: اگر بارداری قبلاً با تیک نجات‌دهنده تحویل شده، دوباره تولد نزن
        if not u.get("baby_due_date"):
            await db.close()
            return
        gender = u.get("baby_gender") or "male"
        is_twin = random.random() < 0.05
        try:
            with open(BABY_NAMES_PATH, "r", encoding="utf-8") as f:
                names = json.load(f)
            baby_names = names.get(gender, ["آریا"])
        except:
            # V136: اسم‌های ایرانی (طبق درخواست صاحب ربات)
            baby_names = ["آریا"] if gender == "male" else ["یاسنا"]
        name = random.choice(baby_names)
        # V136: اگر گروه ثبت‌شده در دسترس نیست از baby_chat_id استفاده کن
        chat_id = chat_id or u.get("baby_chat_id")
        reward = 500 if is_twin else (200 if gender == "male" else 100)
        await update_user(db, user_id, gold=u["gold"] + reward, baby_gender=None,
                          baby_due_date=None, prestige=u["prestige"] + (10 if is_twin else 5))
        _born_iso = datetime.now(timezone.utc).isoformat()
        # V203 (فرمان مالک): ژن‌های نوزاد — پسر از بانکِ ژنِ والدِ مرد، دختر از والدِ زن
        try:
            from handlers.genetics import child_gene_letters
            _child_genes = await child_gene_letters(db, user_id, u.get("spouse_id") or 0, gender)
        except Exception:
            _child_genes = None
        _cur = await db.execute(
            "INSERT INTO children (parent_id, mother_id, father_id, name, gender, born_at, is_twin) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, u.get("spouse_id") or 0, user_id, name, gender,
             _born_iso, 1 if is_twin else 0))
        if _child_genes:
            try:
                await db.execute("UPDATE children SET genes = ? WHERE rowid = ?",
                                 (json.dumps(_child_genes), _cur.lastrowid))
            except Exception:
                pass
        try:  # V214: کدِ ۸ رقمی + عمرِ ۴۰-۱۰۰ روز + ساختمان‌هایِ خودکار + ژنومِ عددی + هدیهٔ ۱۰٪ ژنِ برتر
            from handlers.children import _attach_newborn
            _code, _lifespan = await _attach_newborn(db, _cur.lastrowid, user_id, u.get("spouse_id") or 0)
        except Exception as _e:
            logger.error(f"attach_newborn: {_e}")
        # V124-FIX (باگ خطرناک): قبلاً اینجا بود: UPDATE users SET gold = gold + 10 بدون WHERE
# یعنی موقع هر تولد، همه‌ی بازیکنان کل دیتابیس ۱۰ طلا مجانی می‌گرفتن (تورم بی‌سروصدا)!
        # الان برکت تولد فقط به پدر و مادر میرسه.
        if u.get("spouse_id"):
            spouse_row = await get_user(db, u["spouse_id"])
            if spouse_row:
                from utils.helpers import clamp_db_int
                await update_user(db, u["spouse_id"], gold=clamp_db_int(spouse_row["gold"] + 10))
        await db.commit()
        # V109: 100 XP تولد فرزند (هم به شوهر هم به همسر)
        try:
            from db import add_player_xp
            await add_player_xp(db, user_id, 100)  # شوهر
            spouse_id = u.get("spouse_id")
            if spouse_id:
                await add_player_xp(db, spouse_id, 100)  # همسر
        except:
            pass
        spouse = await get_user(db, u.get("spouse_id")) if u.get("spouse_id") else None
        spouse_name = esc(spouse.get("first_name")) if spouse else "نامشخص"
        user_name = esc(u.get("first_name"))
        await db.close()
        gender_text = "👦 پسر" if gender == "male" else "👧 دختر"
        if is_twin:
            gender_text = "👶 دوقلو!"
        text = BABY_BORN_MSG.format(
            user1=user_name, user2=spouse_name,
            name=esc(name), gender=gender_text, reward=to_persian_num(reward)
        )
        try:
            # V136: طبق قانون دائمی صاحب ربات — هیچ پیامی سنجاق نمی‌شود
            await ctx.bot.send_message(chat_id, text, parse_mode="HTML")
        except:
            pass
        # پیام به پیوی هر دو والد
        try:
            await ctx.bot.send_message(user_id,
                f"👶 <b>فرزندت متولد شد!</b>\n"
                f"👤 نام: {esc(name)}\n"
                f"🪙 پاداش: +{to_persian_num(reward)} طلا",
                parse_mode="HTML")
        except:
            pass
        if u.get("spouse_id"):
            try:
                await ctx.bot.send_message(u["spouse_id"],
                    f"👶 <b>فرزندت متولد شد!</b>\n"
                    f"👤 نام: {esc(name)}\n"
                    f"🪙 پاداش: +10 طلا (هدیه جمعی)",
                    parse_mode="HTML")
            except:
                pass
    except Exception as e:
        logger.error(f"baby_born error: {e}")


async def cmd_steal(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
        if is_command:
            from utils.helpers import send_typing_action, send_command_sticker
            await send_typing_action(update, ctx)
            await send_command_sticker(update, "steal")
        chat = update.effective_chat
        if chat.type != "private":
            text = "🕵️ <b>دزدی فقط در پیوی ربات امکان‌پذیر است!</b>\n📍 به پیوی ربات بیا و دستور /steal رو بزن."
            await respond(update, ctx, text, back_button("social_menu"))
            return

        if not ctx.args:
            db = await get_db()
            u = await ensure_user(db, user.id, user.username, user.first_name)
            await touch_user(db, user.id)
            await db.close()
            text = (
                "🕵️ <b>دزدی فرعونی</b> 🕵️\n\n"
                "🎯 <b>روش استفاده:</b>\n"
                "<code>/steal &lt;آیدی مخفی 12 رقمی&gt;</code>\n\n"
                "⏳ هر 24 ساعت یک بار\n📊 شانس موفقیت: 50٪\n"
                "💰 موفقیت: 10-30٪ طلا قربانی\n💔 شکست: 100 طلا + 10 اعتبار جریمه\n\n"
                "<i>مثال: /steal 123456789012</i>\n\n"
                f"🤫 <b>آیدی مخفی شما:</b> <code>{u['hidden_id']}</code>\n"
                "<i>هر 6 ساعت می‌توانی با دکمه زیر آن را تغییر دهی</i>"
            )
            kb = KB([
                [IKB("🔄 تغییر آیدی مخفی", "change_hidden_id", COLOR_YELLOW)],
                [IKB("🔙 برگشت", "main_menu", COLOR_BLUE)],
            ])
            await respond(update, ctx, text, kb, is_important=True)
            return

        hidden_id = ctx.args[0]
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        # V124-FIX: دستور /steal چک زندان/فریز نداشت - کاربر زندانی و فریزشده می‌توانست دزدی کند!
        if user.id != ADMIN_ID and (is_jailed(u) or is_frozen(u)):
            await db.close()
            await respond(update, ctx, JAILED_MSG if is_jailed(u) else FROZEN_MSG_USER, back_button("social_menu"))
            return
        async with db.execute("SELECT * FROM users WHERE hidden_id = ?", (hidden_id,)) as cur:
            row = await cur.fetchone()
        if not row:
            await db.close()
            await respond(update, ctx, "🔍 <b>قربانی با این آیدی مخفی یافت نشد!</b>", back_button("social_menu"))
            return
        if row["user_id"] == user.id:
            await db.close()
            await respond(update, ctx, "🤔 <b>از خودت دزدی نمی‌توانی بکنی!</b>", back_button("social_menu"))
            return
        last = u.get("last_steal")
        if last:
            try:
                last_dt = datetime.fromisoformat(last)
                if datetime.now(timezone.utc) - last_dt < timedelta(hours=STEAL_COOLDOWN_HOURS):
                    remaining = timedelta(hours=STEAL_COOLDOWN_HOURS) - (datetime.now(timezone.utc) - last_dt)
                    hours = int(remaining.total_seconds() / 3600)
                    await db.close()
                    await respond(update, ctx, f"⏳ <b>هنوز زود است!</b> {to_persian_num(hours)} ساعت دیگر صبر کن.", back_button("social_menu"))
                    return
            except:
                pass
        success = random.random() < STEAL_SUCCESS_CHANCE
        if success:
            percent = random.uniform(STEAL_MIN_PERCENT, STEAL_MAX_PERCENT)
            stolen = int(row["gold"] * percent)
            if stolen <= 0:
                success = False
            else:
                await update_user(db, user.id, gold=u["gold"] + stolen, last_steal=datetime.now(timezone.utc).isoformat())
                await update_user(db, row["user_id"], gold=max(0, row["gold"] - stolen))
                await db.commit()
                await db.close()
                text = STEAL_SUCCESS_MSG.format(user=esc(row["first_name"]), amount=to_persian_num(stolen))
                await respond(update, ctx, text, back_button("social_menu"))
                return
        if not success:
            # V209 (فرمان مالک): جریمهٔ دزدیِ ناموفق = ۵ تا ۱۵٪ از کلِ اموالِ دزد → قربانی
            _pct = random.uniform(0.05, 0.15)
            _r2 = await db.execute("SELECT gold, stone, wheat, wood, credit FROM users WHERE user_id = ?", (user.id,))
            _t = await _r2.fetchone()
            _take = {k: int((_t[k] or 0) * _pct) for k in ("gold", "stone", "wheat", "wood", "credit")}
            await update_user(db, user.id,
                              gold=max(0, u["gold"] - _take["gold"]),
                              credit=max(0, u["credit"] - _take["credit"]),
                              last_steal=datetime.now(timezone.utc).isoformat())
            await db.execute("UPDATE users SET stone=MAX(0, stone-?), wheat=MAX(0, wheat-?), wood=MAX(0, wood-?)"
                             " WHERE user_id=?", (_take["stone"], _take["wheat"], _take["wood"], user.id))
            await db.execute("UPDATE users SET gold=gold+?, stone=stone+?, wheat=wheat+?, wood=wood+?, credit=credit+?"
                             " WHERE user_id=?",
                             (_take["gold"], _take["stone"], _take["wheat"], _take["wood"], _take["credit"],
                              row["user_id"]))
            await db.commit()
            await db.close()
            text = (STEAL_FAIL_MSG.format(user=esc(row["first_name"]))
                    + f"\n⚖️ جریمه: {_pct*100:.0f}٪ از کلِ اموالت به قربانی رسید!")
            await respond(update, ctx, text, back_button("social_menu"))
    except Exception as e:
        logger.error(f"cmd_steal error: {e}", exc_info=True)
        await respond(update, ctx, f"❌ خطا: {e}", back_button("social_menu"))


async def change_hidden_id_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        q = update.callback_query
        user = update.effective_user
        await q.answer()
        db = await get_db()
        u = await get_user(db, user.id)
        if not u:
            await db.close()
            await q.answer("ابتدا /start بزن!", show_alert=True)
            return
        await db.close()
        text = (
            "🔄 <b>تغییر آیدی مخفی</b>\n\n"
            f"🤫 آیدی مخفی فعلی: <code>{u['hidden_id']}</code>\n\n"
            "⚠️ <b>هشدار:</b>\n"
            "• آیدی مخفی قبلی دیگر قابل استفاده نخواهد بود\n"
            "• این عمل قابل بازگشت نیست\n\n"
            "آیا مطمئنی؟"
        )
        kb = KB([
            [IKB("✅ بله، تغییر بده", "do_change_hidden_id", COLOR_GREEN),
             IKB("❌ خیر", "steal_menu", COLOR_RED)],
        ])
        await safe_edit_or_reply(q, text, kb)
    except Exception as e:
        logger.error(f"change_hidden_id_handler error: {e}", exc_info=True)


async def do_change_hidden_id_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        q = update.callback_query
        user = update.effective_user
        await q.answer()
        db = await get_db()
        from db import change_hidden_id
        new_id = await change_hidden_id(db, user.id)
        await db.close()
        text = (
            "✅ <b>آیدی مخفی تغییر کرد!</b>\n\n"
            f"🤫 آیدی مخفی جدید: <code>{new_id}</code>\n\n"
            "<i>این آیدی را مخفی نگه دار!</i>"
        )
        kb = KB([
            [IKB("🔙 برگشت", "steal_menu", COLOR_BLUE)],
        ])
        await safe_edit_or_reply(q, text, kb)
    except Exception as e:
        logger.error(f"do_change_hidden_id error: {e}", exc_info=True)


# ==================== طلاق ====================
async def cmd_divorce(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V195: با چند-همسری، طلاقِ هر همسر جدا انتخاب می‌شود"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        sp_ids = await active_spouse_ids(db, user.id)
        await db.close()
        if not sp_ids:
            await respond(update, ctx, DIVORCE_NOT_MARRIED_MSG, back_button("social_menu"))
            return
        if u["gold"] < 3000 or u["wheat"] < 5000:  # V113
            await respond(update, ctx, "💸 <b>منابع کافی نیست!</b> طلاق نیاز به 3K طلا + 5K گندم دارد.", back_button("social_menu"))
            return
        db = await get_db()
        rows = []
        for sid in list(sp_ids)[:8]:
            s = await get_user(db, sid)
            rows.append((sid, (s or {}).get("first_name") or "ناشناس"))
        await db.close()
        kb = KB([[IKB(f"💔 {nm}", f"divorce_with_{sid}", COLOR_RED)] for sid, nm in rows]
                + [[IKB("❌ انصراف", "main_menu", COLOR_GREEN)]])
        await respond(update, ctx,
                      "💔 <b>طلاق — انتخاب کن:</b>\n\nهزینه: 3K طلا + 5K گندم + ۱٪ اموال\n"
                      "کدام همسر/شوهر؟", kb, is_important=True)
    except Exception as e:
        logger.error(f"cmd_divorce error: {e}", exc_info=True)


async def divorce_with_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE, spouse_id: int):
    """V195: طلاقِ فقط یک همسرِ مشخص (بقیهٔ ازدواج‌ها پابرجا)"""
    try:
        q = update.callback_query
        user = update.effective_user
        await q.answer()
        db = await get_db()
        u = await get_user(db, user.id)
        if not u or user.id not in await active_spouse_ids(db, user.id) or spouse_id not in await active_spouse_ids(db, user.id):
            await db.close()
            await q.answer("این ازدواج دیگر فعال نیست!", show_alert=True)
            return
        if u["gold"] < 3000 or u["wheat"] < 5000:
            await db.close()
            await q.answer("منابع کافی نیست!", show_alert=True)
            return
        spouse = await get_user(db, spouse_id)
        new_gold = u["gold"] - 3000
        new_wheat = u["wheat"] - 5000
        gold_loss = int(new_gold * 0.01)
        wheat_loss = int(new_wheat * 0.01)
        await update_user(db, user.id,
                          gold=new_gold - gold_loss,
                          wheat=new_wheat - wheat_loss,
                          stone=u["stone"] - int(u["stone"] * 0.01),
                          wood=u["wood"] - int(u["wood"] * 0.01))
        # فقط همین پیوند طلاق می‌شود
        await db.execute(
            "UPDATE marriages SET divorced=1, divorced_at=? WHERE divorced=0 AND "
            "((user1_id=? AND user2_id=?) OR (user1_id=? AND user2_id=?))",
            (datetime.now(timezone.utc).isoformat(), user.id, spouse_id,
             spouse_id, user.id))
        # وضعیتِ هر دو پس از طلاق
        rest_me = await active_spouse_ids(db, user.id)
        rest_sp = await active_spouse_ids(db, spouse_id)
        for uid, rest in ((user.id, rest_me), (spouse_id, rest_sp)):
            if rest:
                await update_user(db, uid, is_married=1, spouse_id=list(rest)[0])
            else:
                await update_user(db, uid, is_married=0, spouse_id=None)
        await db.commit()
        # تقسیم بین 5 کاربر تصادفی (سنتِ طلاق)
        async with db.execute(
                "SELECT user_id FROM users WHERE user_id != ? AND is_blocked = 0 "
                "ORDER BY RANDOM() LIMIT 5", (user.id,)) as cur:
            random_users = [r[0] for r in await cur.fetchall()]
        if random_users and gold_loss > 0:
            share = gold_loss // len(random_users)
            for ruid in random_users:
                ru = await get_user(db, ruid)
                if ru:
                    await update_user(db, ruid, gold=ru["gold"] + share)
        await db.commit()
        await db.close()
        try:
            await ctx.bot.send_message(user.id,
                f"💔 <b>طلاق از {(spouse or {}).get('first_name') or 'همسر'} ثبت شد!</b>\n"
                "💸 3K طلا + 5K گندم + ۱٪ اموال", parse_mode="HTML")
        except Exception:
            pass
        try:
            await ctx.bot.send_message(spouse_id,
                f"💔 <b>{esc(u.get('first_name'))} از شما طلاق گرفت!</b>", parse_mode="HTML")
        except Exception:
            pass
        from handlers.common import respond as _resp
        from utils.keyboards import back_button as _bb
        note = f"بقیهٔ ازدواج‌هایت پابرجاست ({en_num(len(rest_me))} همسر دیگر)." if rest_me else "هم‌اکنون مجردی."
        await _resp(update, ctx, f"💔 طلاق ثبت شد — {note}", _bb("social_menu"))
    except Exception as e:
        logger.error(f"divorce_with error: {e}", exc_info=True)


async def divorce_confirm_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        q = update.callback_query
        user = update.effective_user
        await q.answer()
        db = await get_db()
        u = await get_user(db, user.id)
        if not u or not u.get("is_married"):
            await db.close()
            await q.answer("شما ازدواج نکرده‌اید!", show_alert=True)
            return
        if u["gold"] < 3000 or u["wheat"] < 5000:  # V113
            await db.close()
            await q.answer("طلا کافی نیست!", show_alert=True)
            return
        spouse_id = u.get("spouse_id")
        spouse = await get_user(db, spouse_id) if spouse_id else None
        new_gold = u["gold"] - 3000  # V113
        new_wheat = u["wheat"] - 5000  # V113
        gold_loss = int(new_gold * 0.01)
        wheat_loss = int(new_wheat * 0.01)
        stone_loss = int(u["stone"] * 0.01)
        wood_loss = int(u["wood"] * 0.01)
        await update_user(db, user.id,
                          gold=new_gold - gold_loss,
                          wheat=new_wheat - wheat_loss,
                          stone=u["stone"] - stone_loss,
                          wood=u["wood"] - wood_loss,
                          is_married=0, spouse_id=None)
        if spouse:
            await update_user(db, spouse_id, is_married=0, spouse_id=None)
        await db.execute("UPDATE marriages SET divorced=1, divorced_at=? WHERE (user1_id=? OR user2_id=?) AND divorced=0",
                         (datetime.now(timezone.utc).isoformat(), user.id, user.id))
        await db.commit()
        # تقسیم بین 5 کاربر تصادفی
        async with db.execute("SELECT user_id FROM users WHERE user_id != ? AND is_blocked = 0 ORDER BY RANDOM() LIMIT 5", (user.id,)) as cur:
            random_users = [r[0] for r in await cur.fetchall()]
        if random_users and gold_loss > 0:
            share = gold_loss // len(random_users)
            for ruid in random_users:
                ru = await get_user(db, ruid)
                if ru:
                    await update_user(db, ruid, gold=ru["gold"] + share)
            await db.commit()
        await db.close()
        # پیام طلاق به پیوی هر دو طرف
        try:
            await ctx.bot.send_message(user.id,
                f"💔 <b>طلاق ثبت شد!</b>\n"
                f"💸 3000 طلا + 5000 گندم + 1٪ از اموال شما",
                parse_mode="HTML")
        except:
            pass
        if spouse_id:
            try:
                await ctx.bot.send_message(spouse_id,
                    f"💔 <b>{esc(u.get('first_name'))} از شما طلاق گرفت!</b>",
                    parse_mode="HTML")
            except:
                pass
        text = DIVORCE_SUCCESS_MSG
        try:
            await q.edit_message_text(text, reply_markup=back_button("social_menu"), parse_mode="HTML")
        except:
            await q.message.reply_text(text, reply_markup=back_button("social_menu"), parse_mode="HTML")
    except Exception as e:
        logger.error(f"divorce_confirm error: {e}", exc_info=True)


# ==================== V136: تیک نجات‌دهندهٔ تولد نوزاد ====================
async def baby_due_check_tick(ctx):
    """باگ قدیمی: نوزاد بعد از ۱۰ روز به دنیا نمی‌آمد چون job زندهٔ حاملگی
    فقط در حافظه بود و با ری‌استارت بات برای همیشه گم می‌شد.
    این تیک هر ۱۰ دقیقه همهٔ بارداری‌های سررسیده را پیدا و تولد را اجرا می‌کند —
    هیچ نوزاد دیگری گم نمی‌شود (چه تلگرام چه سروش)."""
    try:
        db = await get_db()
        now = datetime.now(timezone.utc)
        async with db.execute(
            "SELECT user_id, baby_due_date, baby_chat_id FROM users "
            "WHERE baby_due_date IS NOT NULL AND baby_due_date <= ?",
            (now.isoformat(),)) as cur:
            due_rows = await cur.fetchall()
        await db.close()
        for row in due_rows:
            try:
                fake_ctx = type("J", (), {})()
                fake_ctx.job = type("JD", (), {})()
                fake_ctx.job.data = {"user_id": row["user_id"],
                                     "chat_id": row["baby_chat_id"] or 0}
                fake_ctx.bot = ctx.bot
                await baby_born_job(fake_ctx)
            except Exception as be:
                logger.error(f"baby_due_check delivery failed for {row['user_id']}: {be}")
    except Exception as e:
        logger.error(f"baby_due_check_tick error: {e}", exc_info=True)
