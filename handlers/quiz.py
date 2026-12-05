"""کوییز خودکار هر 2 ساعت - اولین جواب درست برنده است (V124-FIX: هدر قدیمی میگفت 20 دقیقه)"""
import logging, aiosqlite, asyncio, json, os
from datetime import datetime, timezone
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes
from db import (get_user, ensure_user, update_user, get_unanswered_quiz, mark_quiz_used,
                has_answered_quiz, record_quiz_answer, get_all_groups, get_db)
from utils.keyboards import quiz_options_kb
from utils.messages import (QUIZ_MSG, QUIZ_INTRO_VARIANTS, QUIZ_CORRECT_MSG, QUIZ_WRONG_MSG, QUIZ_ALREADY_MSG,
                            QUIZ_ALREADY_CORRECT_MSG, QUIZ_TIMEOUT_MSG)
from utils.helpers import esc, to_persian_num, safe_answer  # V135: safe_answer
from config import QUIZ_ANSWER_SECONDS, QUIZ_DELETE_SECONDS

logger = logging.getLogger(__name__)
# نگاشت quiz_id -> {correct_answer, options, answered_correctly: bool, message_id, chat_id}
ACTIVE_QUIZZES = {}


async def load_quiz_questions():
    path = os.path.join(os.path.dirname(__file__), "..", "data", "quiz_questions.json")
    with open(path, "r", encoding="utf-8") as f:
        questions = json.load(f)
    db = await get_db()
    for q in questions:
        await db.execute(
            "INSERT OR IGNORE INTO quiz (question, option1, option2, option3, option4, "
            "correct_answer, category, used) VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
            (q["question"], q["option1"], q["option2"], q["option3"], q["option4"],
             q["correct_answer"], q["category"]))
    await db.commit()
    logger.info(f"Loaded {len(questions)} quiz questions.")
    await db.close()


async def quiz_tick(ctx):
    """ارسال کوییز به همه گروه‌ها هر 2 ساعت"""
    try:
        groups = await get_all_groups()
        for chat_id in groups:
            try:
                await send_quiz(ctx.bot, chat_id)
            except Exception as e:
                logger.error(f"Quiz send error {chat_id}: {e}")
    except Exception as e:
        logger.error(f"quiz_tick error: {e}")


async def send_quiz(bot, chat_id):
    db = await get_db()
    quiz = await get_unanswered_quiz(db)
    if not quiz:
        return
    await mark_quiz_used(db, quiz["id"])
    options = [quiz["option1"], quiz["option2"], quiz["option3"], quiz["option4"]]
    import random as _random
    # V124-FIX (بازی عادلانه): توزیع correct_answer در بانک سوال به‌شدت بایاس بود
    # (گزینه۲=۵۰٪، گزینه۳=۳۵٪، گزینه۱=۱۳٪، گزینه۴ فقط ۱ سوال!) و حرفه‌ای‌ها می‌تونستن
    # روی گزینه ۲ شرط ببندن. الان ترتیب گزینه‌ها موقع هر ارسال شافل میشه؛ کلید سوال
    # سمت سرور بازنویسی میشه و دیگه قابل پیش‌بینی نیست.
    try:
        _order = [0, 1, 2, 3]
        _random.shuffle(_order)
        options = [options[i] for i in _order]
        correct_answer_shuffled = str(_order.index(int(quiz["correct_answer"]) - 1) + 1)
    except Exception:
        correct_answer_shuffled = str(quiz["correct_answer"])  # fallback امن
    intro = _random.choice(QUIZ_INTRO_VARIANTS)
    text = QUIZ_MSG.format(question=esc(quiz["question"]), intro=intro)
    kb = quiz_options_kb(quiz["id"], options)
    try:
        msg = await bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
    except:
        return
    ACTIVE_QUIZZES[quiz["id"]] = {
        "quiz_id": quiz["id"],
        "message_id": msg.message_id,
        "chat_id": chat_id,
        "correct": correct_answer_shuffled,
        "options": options,
        "answered_correctly": False,
        "winner_id": None,
    }
    # تایمر 5 دقیقه برای پایان (اگر کسی درست جواب نداد)
    asyncio.create_task(quiz_timeout(bot, chat_id, quiz["id"], msg.message_id,
                                      correct_answer_shuffled, options))
    await db.close()


async def quiz_timeout(bot, chat_id, quiz_id, message_id, correct_answer, options):
    """پس از 5 دقیقه - اگر کسی درست جواب نداده بود، پاسخ صحیح را نشان بده و بعد 2 دقیقه پاک کن"""
    await asyncio.sleep(QUIZ_ANSWER_SECONDS)
    state = ACTIVE_QUIZZES.pop(quiz_id, None)
    if not state or state.get("answered_correctly"):
        return  # اگر قبلاً درست جواب داده شده، کاری نکن
    try:
        correct_idx = int(correct_answer) - 1
        correct_text = options[correct_idx] if 0 <= correct_idx < len(options) else "نامشخص"
        text = QUIZ_TIMEOUT_MSG.format(answer=esc(correct_text))
        await bot.edit_message_text(text, chat_id=chat_id, message_id=message_id, parse_mode="HTML")
    except:
        pass
    # پاکسازی بعد از 2 دقیقه
    await asyncio.sleep(QUIZ_DELETE_SECONDS)
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except:
        pass


async def quiz_answer_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE, quiz_id: str, option_idx: str):
    """پاسخ کاربر به کوییز - V88: رفع race condition"""
    try:
        q = update.callback_query
        user = update.effective_user
        quiz_id_int, option_idx_int = int(quiz_id), int(option_idx)

        state = ACTIVE_QUIZZES.get(quiz_id_int)
        if not state:
            # V135: دکمهٔ سؤال منقضی — answer خطای «Query is too old» می‌دهد؛ safe_answer می‌بلعد
            await safe_answer(q, "⏰ این سوال به پایان رسیده است!", True)
            return

        # V88: فوراً قفل کن قبل از هر چیز دیگه - جلوگیری از race condition
        if state.get("answered_correctly"):
            await safe_answer(q, "⏰ این سوال قبلاً توسط کسی جواب داده شده!\n🔄 صبر کن تا سوال بعدی!", True)
            return

        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)

        # اگر کاربر قبلاً جواب داده
        if await has_answered_quiz(db, user.id, quiz_id_int):
            await safe_answer(q, QUIZ_ALREADY_MSG, True)
            await db.close()
            return

        async with db.execute("SELECT * FROM quiz WHERE id = ?", (quiz_id_int,)) as cur:
            row = await cur.fetchone()
        if not row:
            await db.close()
            await safe_answer(q, "سوال یافت نشد!", True)
            return
        # V124-FIX: کلیدِ شافل‌شده از state خونده میشه (نه خام از دیتابیس)
        correct = state.get("correct") or str(row["correct_answer"])
        is_correct = str(option_idx_int) == correct

        await record_quiz_answer(db, user.id, quiz_id_int, str(option_idx_int), is_correct)

        if is_correct:
            # V88: فوراً قفل کن قبل از هر چیز دیگه
            state["answered_correctly"] = True
            state["winner_id"] = user.id
            # اولین نفر درست! - جایزه و اعلام
            import random as _random
            from db import add_army_units, ARMY_UNIT_INFO
            prize_gold = 10
            prize_credit = 1
            # هدیه گرگ همیشه
            bonus_units = {"wolf": 1}
            bonus_text_parts = ["🐺 1 گرگ"]
            # نادر: سرباز یا کاهن (15٪ شانس)
            rare_roll = _random.random()
            if rare_roll < 0.05:
                # 5٪ کاهن
                bonus_units["priest"] = bonus_units.get("priest", 0) + 1
                bonus_text_parts.append("📿 1 کاهن (نادر!)")
            elif rare_roll < 0.15:
                # 10٪ سرباز
                bonus_units["soldier"] = bonus_units.get("soldier", 0) + 1
                bonus_text_parts.append("⚔️ 1 سرباز (نادر!)")
            await update_user(db, user.id, gold=u["gold"] + prize_gold,
                              credit=u["credit"] + prize_credit)
            for utype, cnt in bonus_units.items():
                await add_army_units(db, user.id, utype, cnt)
            await db.commit()

            # V98: اضافه کردن XP برای جواب درست کوییز
            try:
                from db import add_player_xp, MAX_PLAYER_LEVEL
                new_level, leveled_up, levels_gained = await add_player_xp(db, user.id, 50)  # V109: 45 -> 50
                if leveled_up:
                    from handlers.v95_features import send_level_up_notification
                    u_updated = await get_user(db, user.id)
                    total_xp = u_updated.get("level_xp", 0) if u_updated else 0
                    await send_level_up_notification(ctx, user.id, new_level, total_xp)
                await db.execute(
                    "UPDATE users SET total_quiz_correct = total_quiz_correct + 1 WHERE user_id = ?",
                    (user.id,)
                )
                await db.commit()
            except Exception as e:
                logger.error(f"XP add for quiz error: {e}")

            # V88: already set at the top

            correct_idx = int(correct) - 1
            correct_text = state["options"][correct_idx] if 0 <= correct_idx < len(state["options"]) else "نامشخص"
            user_name = esc(u.get("first_name") or str(user.id))
            prize_text = f"{to_persian_num(prize_gold)} طلا + {to_persian_num(prize_credit)} اعتبار + " + " + ".join(bonus_text_parts)

            text = QUIZ_CORRECT_MSG.format(
                answer=esc(correct_text),
                user_name=user_name,
                prize=prize_text
            )
            await safe_answer(q, "✅ درست!")

            # ویرایش پیام کوییز با پیام برنده
            chat_id = state["chat_id"]
            message_id = state["message_id"]
            try:
                await ctx.bot.edit_message_text(text, chat_id=chat_id, message_id=message_id, parse_mode="HTML")
            except:
                pass

            # پاکسازی بعد از 2 دقیقه
            asyncio.create_task(quiz_delete_after_correct(ctx.bot, chat_id, message_id))
        else:
            # غلط - پیام در alert، سوال سر جاش می‌مونه
            await db.commit()
            await safe_answer(q, QUIZ_WRONG_MSG, True)
            await db.close()
    except Exception as e:
        logger.error(f"quiz_answer error: {e}", exc_info=True)


async def quiz_delete_after_correct(bot, chat_id, message_id):
    """پاکسازی پیام کوییز بعد از 2 دقیقه از جواب درست"""
    await asyncio.sleep(QUIZ_DELETE_SECONDS)
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except:
        pass
