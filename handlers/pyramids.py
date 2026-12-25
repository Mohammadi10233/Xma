"""
اهرام مصر - بازی ماجراجویی پیچیده با 10 مسیر
/ahrom sh - شروع
/end ahrom - پایان

شرط‌ها:
- حداقل منابع کاربر: 50000 طلا و 100000 گندم
- هزینه ورود: 10000 طلا + 5000 سنگ
- اگر 3 مرحله رو انجام نداد درجا عملیات شکست می‌خوره
- جریمه شکست: 1000 طلا + 5000 گندم (V124-FIX: docstring قبلی می‌گفت 2500)
"""
import logging, random, asyncio
from datetime import datetime, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import (get_db, ensure_user, get_user, update_user, get_active_pyramids_run,
                create_pyramids_run, update_pyramids_run, end_pyramids_run,
                get_pyramids_stars, add_pyramids_star,
                PYRAMIDS_ENTRY_COST_GOLD, PYRAMIDS_ENTRY_COST_STONE)
from utils.helpers import (format_big, touch_user, to_persian_num, esc, progress_bar, progress_bar_unified,
                            send_typing_action, send_command_sticker, PROGRESS_BAR_STYLES)
from utils.keyboards import back_button, IKB, COLOR_GREEN, COLOR_BLUE, COLOR_RED, COLOR_YELLOW
from config import ADMIN_ID
from handlers.common import respond
from handlers.pyramid_paths import PYRAMID_PATHS
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)

# شروط جدید
PYRAMIDS_MIN_GOLD = 50000
PYRAMIDS_MIN_WHEAT = 100000
PYRAMIDS_FAIL_PENALTY_GOLD = 1000
PYRAMIDS_FAIL_PENALTY_WHEAT = 5000
PYRAMIDS_MIN_EVENTS_TO_PASS = 3  # اگه 3 رویداد رو انجام نده، شکست می‌خوره

# ریدهای اهرام (برای چیستان)
PYRAMID_RIDDLES = [
    {"q": "من چیستم که همیشه می‌دود ولی خسته نمی‌شود؟", "a": "نیل"},
    {"q": "چه چیزی هر روز بالا می‌رود ولی حرکت نمی‌کند؟", "a": "خورشید"},
    {"q": "من چیستم که خورشید جاودان مرا می‌ترسم؟", "a": "سایه"},
    {"q": "چه چیزی هرچه بیشتر از آن بدهی، بیشتر می‌ماند؟", "a": "عشق"},
    {"q": "من چیستم که در آب غرق نمی‌شوم ولی در خشکی می‌میرم؟", "a": "یخ"},
]

# نتایج احتمالی برای گزینه‌ها
CHOICE_RESULTS = [
    "🪙 +{gold} طلا",
    "🌾 +{wheat} گندم",
    "🪨 +{stone} سنگ",
    "🪵 +{wood} چوب",
    "⭐ +{credit} اعتبار",
    "🪙 -{gold} طلا (ضرر)",
    "🌾 -{wheat} گندم (ضرر)",
    "💀 -{gold} طلا (تله!)",
    "⏳ هیچی اتفاقی نیفتاد",
    "🎉 شانس آوردی! 🪙 +{gold} طلا",
    "😱 تله! 🪙 -{gold} طلا",
    "🙏 خدایان خشنود شدند ⭐ +{credit} اعتبار",
]


def parse_choices(narrative):
    """استخراج گزینه‌ها از متن رویداد"""
    import re
    choices = []
    # پیدا کردن گزینه‌های 1️⃣ 2️⃣ 3️⃣ 4️⃣
    # این ایموجی‌ها از ترکیب رقم + U+FE0F + U+20E3 تشکیل شدن
    # استفاده از re.DOTALL برای تطبیق newline ها
    pattern = r'([1-4]\ufe0f\u20e3)\s*(.+?)(?=[1-4]\ufe0f\u20e3|$)'
    matches = re.findall(pattern, narrative, re.DOTALL)
    for num, text in matches:
        # پاکسازی متن - حذف گزینه‌های بعدی
        text = text.strip()
        # حذف خطوط جدید اضافی
        text = re.sub(r'\n+', ' ', text)
        if text:
            choices.append((num, text))
    return choices


def random_choice_result(choice_idx=None):
    """تولید نتیجه برای یک گزینه
    V124-FIX: انتخاب بازیکن کاملاً نادیده گرفته می‌شد و نتیجه uniform بود!
    الان انتخاب پرریسک/کم‌ریسک روی شانس اثر واقعی داره (گرچه کلیت بازگشت مثل قبل منطقیه)."""
    gold = random.randint(100, 1000)
    wheat = random.randint(100, 2000)
    stone = random.randint(50, 500)
    wood = random.randint(50, 500)
    credit = random.randint(1, 20)
    # استخرهای سود (اندیس‌های مثبت) و ضرر/خنثی
    safe_pool = [0, 1, 2, 3, 4, 9, 11]
    risky_pool = [5, 6, 7, 8, 10]
    if choice_idx is None or choice_idx < 0:
        template = random.choice(CHOICE_RESULTS)   # رفتار قدیمی
    else:
        # هرچه شماره گزینه بالاتر (بزرگ‌تر)، ریسک بیشتر
        safe_chance = max(0.25, 0.85 - 0.15 * choice_idx)
        pool = safe_pool if random.random() < safe_chance else risky_pool
        template = CHOICE_RESULTS[random.choice(pool)]
    return template.format(gold=to_persian_num(gold), wheat=to_persian_num(wheat),
                           stone=to_persian_num(stone), wood=to_persian_num(wood),
                           credit=to_persian_num(credit)), gold, wheat, stone, wood, credit


def apply_result(gold, wheat, stone, wood, credit):
    """بررسی اینکه نتیجه سود یا ضرر است"""
    # مقادیر مثبت = سود، منفی = ضرر
    return {
        "gold": gold,
        "wheat": wheat,
        "stone": stone,
        "wood": wood,
        "credit": credit,
    }


async def cmd_start_ahrom(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """شروع ماجراجویی اهرام - /ahrom sh"""
    try:
        user = update.effective_user
        chat = update.effective_chat
        await send_typing_action(update, ctx)

        # بررسی اینکه آیا آرگومان sh داده شده
        args = ctx.args if ctx.args else []
        if not args or args[0].lower() != "sh":
            # استیکر اهرام
            try:
                await send_command_sticker(update, "ahrom")
            except:
                pass
            await update.message.reply_text(
                "🔺 <b>اهرام مصر</b> 🔺\n\n"
                "📍 برای شروع ماجراجویی:\n"
                "<code>/ahrom sh</code>\n\n"
                "📍 برای پایان:\n"
                "<code>/end ahrom</code>\n\n"
                "💸 <b>هزینه ورود:</b> 10000 طلا + 5000 سنگ\n"
                "💎 <b>حداقل منابع:</b> 50000 طلا + 100000 گندم\n"
                "⚠️ <b>هشدار:</b> اگه 3 مرحله رو نگذرونی، "
                f"{to_persian_num(PYRAMIDS_FAIL_PENALTY_GOLD)} طلا + {to_persian_num(PYRAMIDS_FAIL_PENALTY_WHEAT)} گندم جریمه می‌شی!",
                parse_mode="HTML"
            )
            return

        # بررسی اینکه آیا اجرای فعالی داره
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        active_run = await get_active_pyramids_run(db, user.id)
        if active_run:
            await db.close()
            await update.message.reply_text(
                "🔺 <b>شما در حال حاضر در اهرام هستید!</b>\n"
                "برای خروج: <code>/end ahrom</code>",
                parse_mode="HTML"
            )
            return

        # بررسی حداقل منابع
        if u["gold"] < PYRAMIDS_MIN_GOLD or u["wheat"] < PYRAMIDS_MIN_WHEAT:
            await db.close()
            await update.message.reply_text(
                f"❌ <b>منابع کافی نیست!</b>\n\n"
                f"💎 <b>حداقل منابع لازم:</b>\n"
                f"   🪙 {to_persian_num(PYRAMIDS_MIN_GOLD)} طلا (موجودی: {format_big(u['gold'])})\n"
                f"   🌾 {to_persian_num(PYRAMIDS_MIN_WHEAT)} گندم (موجودی: {format_big(u['wheat'])})\n\n"
                f"⚠️ این حداقل‌ها برای امنیت شماست تا اگه شکست خوردید ضرر بزرگی نکنید!",
                parse_mode="HTML"
            )
            return

        # بررسی هزینه ورود
        if u["gold"] < PYRAMIDS_ENTRY_COST_GOLD:
            await db.close()
            await update.message.reply_text(
                f"🪙 <b>طلا کافی نیست!</b>\n"
                f"💰 نیاز: {to_persian_num(PYRAMIDS_ENTRY_COST_GOLD)} طلا\n"
                f"💎 موجودی شما: {format_big(u['gold'])} طلا",
                parse_mode="HTML"
            )
            return
        if u["stone"] < PYRAMIDS_ENTRY_COST_STONE:
            await db.close()
            await update.message.reply_text(
                f"🪨 <b>سنگ کافی نیست!</b>\n"
                f"💰 نیاز: {to_persian_num(PYRAMIDS_ENTRY_COST_STONE)} سنگ\n"
                f"💎 موجودی شما: {format_big(u['stone'])} سنگ",
                parse_mode="HTML"
            )
            return

        # V130-FIX: قبلاً اینجا مستقیم هزینه کسر می‌شد و مسیر تصادفی انتخاب می‌شد —
        # یعنی بازیکن هیچ حق انتخابی نداشت! الان اول دکمه‌های انتخاب مسیر نشون داده می‌شه،
        # هزینه و شروع ماجراجویی بعد از انتخاب خود کاربر انجام می‌شه
        path_list_text = "\n".join(
            f"{p['emoji_num']} — <b>{esc(p['name'])}</b>" for p in PYRAMID_PATHS)
        select_text = (
            "🔺 <b>اهرام مصر — انتخاب مسیر</b> 🔺\n\n"
            f"⚠️ مسیر ماجراجویی رو خودت انتخاب کن! هر مسیر ۴ مرحله و رویدادهای خودش رو داره:\n\n"
            f"{path_list_text}\n\n"
            f"💸 <b>هزینه ورود (بعد از انتخاب کسر می‌شه):</b>\n"
            f"   🪙 {to_persian_num(PYRAMIDS_ENTRY_COST_GOLD)} طلا\n"
            f"   🪨 {to_persian_num(PYRAMIDS_ENTRY_COST_STONE)} سنگ\n\n"
            "⚠️ <b>هشدار:</b> اگه ۳ رویداد رو انجام ندی، شکست می‌خوری!\n"
            f"💸 جریمه شکست: {to_persian_num(PYRAMIDS_FAIL_PENALTY_GOLD)} طلا + {to_persian_num(PYRAMIDS_FAIL_PENALTY_WHEAT)} گندم"
        )
        kb_rows = []
        for i in range(0, len(PYRAMID_PATHS), 2):
            row = []
            for j in (i, i + 1):
                if j < len(PYRAMID_PATHS):
                    p = PYRAMID_PATHS[j]
                    row.append(InlineKeyboardButton(
                        f"{p['emoji_num'].split()[0]} {p['name']}",
                        callback_data=f"pyrpath_{j}"))
            kb_rows.append(row)
        kb_rows.append([InlineKeyboardButton("« بازگشت", callback_data="main_menu")])
        await update.message.reply_text(
            select_text, parse_mode="HTML",
            reply_markup=KB(kb_rows))
        return

    except Exception as e:
        logger.error(f"cmd_start_ahrom error: {e}", exc_info=True)
        try:
            await update.message.reply_text(f"❌ خطا: {e}", parse_mode="HTML")
        except:
            pass


async def pyramids_path_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, path_index: int):
    """V130: کاربر مسیر اهرام را خودش انتخاب کرد - کسر هزینه + شروع ماجراجویی"""
    try:
        q = update.callback_query
        user = update.effective_user
        chat = update.effective_chat
        if path_index < 0 or path_index >= len(PYRAMID_PATHS):
            await q.answer("مسیر نامعتبره!", show_alert=True)
            return
        db = await get_db()
        u = await get_user(db, user.id)
        active_run = await get_active_pyramids_run(db, user.id)
        if active_run:
            await db.close()
            await q.answer("شما الان داخل اهرام هستید! برای خروج: /end ahrom", show_alert=True)
            return
        if (not u or u["gold"] < max(PYRAMIDS_ENTRY_COST_GOLD, PYRAMIDS_MIN_GOLD)
                or u["wheat"] < PYRAMIDS_MIN_WHEAT
                or u["stone"] < PYRAMIDS_ENTRY_COST_STONE):
            await db.close()
            await q.answer("منابع کافی نیست! حداقل ۵۰٬۰۰۰ طلا + ۱۰۰٬۰۰۰ گندم و هزینهٔ ورود لازمه!", show_alert=True)
            return
        # کسر هزینهٔ ورود (بعد از انتخاب قطعی کاربر)
        await update_user(db, user.id,
                          gold=u["gold"] - PYRAMIDS_ENTRY_COST_GOLD,
                          stone=u["stone"] - PYRAMIDS_ENTRY_COST_STONE)
        await db.commit()
        chosen_path = PYRAMID_PATHS[path_index]
        stars = await get_pyramids_stars(db, user.id)
        await db.close()
        await q.answer(f"مسیر «{chosen_path['name']}» - سفر آغاز شد!", show_alert=True)
        # استیکر شروع اهرام
        try:
            await send_command_sticker(update, "ahrom_sh")
        except:
            pass
        total_duration = chosen_path["stages"][-1]["end_time"]
        start_text = (
            "🔺 <b>اهرام مصر</b> 🔺\n\n"
            f"🗺️ <b>مسیر انتخابی شما:</b> {esc(chosen_path['name'])}\n"
            f"⏱ <b>مدت کل:</b> {to_persian_num(total_duration // 60)} دقیقه\n\n"
            "🏜️ ای شجاع! تو در آستانهٔ ورود به اهرام مصر ایستاده‌ای...\n"
            "💀 هزاران مومیایی در انتظارند...\n"
            "💰 اما گنج‌های عظیمی هم در انتظار است!\n\n"
            f"💸 <b>هزینهٔ ورود پرداخت شد:</b>\n"
            f"   🪙 {to_persian_num(PYRAMIDS_ENTRY_COST_GOLD)} طلا\n"
            f"   🪨 {to_persian_num(PYRAMIDS_ENTRY_COST_STONE)} سنگ\n\n"
            f"⭐ <b>ستاره‌های فعلی:</b> {to_persian_num(stars)}/10\n\n"
        )
        start_text += f"{progress_bar_unified(0, total_duration)}\n\n"
        start_text += "🚀 <b>ماجراجویی شروع شد!</b>\n⏳ ورود به اهرام..."
        # ویرایش پیام انتخاب به پیام شروع (دکمه‌های انتخاب حذف می‌شوند)
        msg_id = None
        try:
            await q.edit_message_text(start_text, parse_mode="HTML")
            msg_id = q.message.message_id
        except Exception:
            pass
        if msg_id is None:
            msg = await update.effective_message.reply_text(start_text, parse_mode="HTML")
            msg_id = msg.message_id
        db = await get_db()
        run_id = await create_pyramids_run(db, user.id, chat.id, msg_id, path_index)
        await db.close()
        asyncio.ensure_future(pyramids_adventure(ctx.bot, user.id, chat.id, msg_id, run_id, chosen_path))
    except Exception as e:
        logger.error(f"pyramids_path_callback error: {e}", exc_info=True)
        try:
            await update.callback_query.answer(f"خطا: {e}", show_alert=True)
        except:
            pass
    except Exception as e:
        logger.error(f"cmd_start_ahrom error: {e}", exc_info=True)
        try:
            await update.message.reply_text(f"❌ خطا: {e}", parse_mode="HTML")
        except:
            pass


async def cmd_end_ahrom(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """پایان ماجراجویی اهرام - /end ahrom"""
    try:
        user = update.effective_user
        await send_typing_action(update, ctx)
        db = await get_db()
        active_run = await get_active_pyramids_run(db, user.id)
        if not active_run:
            await db.close()
            await update.message.reply_text(
                "🔺 <b>شما در حال حاضر در اهرام نیستید!</b>",
                parse_mode="HTML"
            )
            return
        # بررسی اینکه چند مرحله گذرونده
        stage = active_run.get("stage", 0)
        if stage < PYRAMIDS_MIN_EVENTS_TO_PASS:
            # شکست - جریمه
            u = await get_user(db, user.id)
            if u:
                gold_penalty = min(PYRAMIDS_FAIL_PENALTY_GOLD, u["gold"])
                wheat_penalty = min(PYRAMIDS_FAIL_PENALTY_WHEAT, u["wheat"])
                await update_user(db, user.id,
                    gold=max(0, u["gold"] - gold_penalty),
                    wheat=max(0, u["wheat"] - wheat_penalty))
            await end_pyramids_run(db, active_run["id"], "failed_penalty")
            await db.close()
            await update.message.reply_text(
                f"💀 <b>عملیات شکست خورد!</b>\n\n"
                f"😱 شما فقط {to_persian_num(stage)} رویداد از {to_persian_num(PYRAMIDS_MIN_EVENTS_TO_PASS)} رویداد لازم رو انجام دادید!\n\n"
                f"💸 <b>جریمه:</b>\n"
                f"   🪙 -{to_persian_num(PYRAMIDS_FAIL_PENALTY_GOLD)} طلا\n"
                f"   🌾 -{to_persian_num(PYRAMIDS_FAIL_PENALTY_WHEAT)} گندم\n\n"
                f"🔚 <b>ماجراجویی ناموفق بود.</b>",
                parse_mode="HTML"
            )
        else:
            # موفق - خروج داوطلبانه
            await end_pyramids_run(db, active_run["id"], "abandoned")
            await db.close()
            await update.message.reply_text(
                "🏃 <b>از اهرام فرار کردید!</b>\n"
                "💀 مومیایی‌ها نتوانستند شما را بگیرند...\n"
                "💸 ولی هیچ جایزه‌ای نگرفتید.",
                parse_mode="HTML"
            )
    except Exception as e:
        logger.error(f"cmd_end_ahrom error: {e}", exc_info=True)


async def pyramids_adventure(bot, user_id, chat_id, message_id, run_id, path):
    """اجرای ماجراجویی اهرام با مسیر انتخاب شده
    رویدادهای دارای گزینه به صورت دکمه شیشه‌ای نشون داده می‌شن"""
    try:
        logger.info(f"pyramids_adventure STARTED for user {user_id}, run_id={run_id}")
        stages = path["stages"]
        total_duration = stages[-1]["end_time"]
        events_completed = 0
        events_failed = 0  # رویدادهایی که کاربر پاسخ نداده
        collected_gold = 0
        collected_wheat = 0
        collected_stone = 0
        collected_wood = 0

        # انتخاب یک استایل ثابت برای نوار پیشرفت در کل این اجرا
        import random as _rnd
        fixed_style_index = _rnd.randint(0, len(PROGRESS_BAR_STYLES) - 1)

        # جمع‌آوری همه رویدادها از همه مراحل به ترتیب زمان
        all_events = []
        for stage in stages:
            for event in stage["events"]:
                all_events.append({
                    "time": event["time"],
                    "narrative": event["narrative"],
                    "stage_num": stage["num"],
                    "stage_name": stage["name"],
                })
        all_events.sort(key=lambda x: x["time"])
        logger.info(f"Total events to process: {len(all_events)}")

        # اجرای هر رویداد - با تاخیر کوتاه بین رویدادها
        last_time = 0
        for i, event in enumerate(all_events):
            event_time = event["time"]
            # تاخیر کوتاه بین رویدادها (حداکثر 3 ثانیه)
            wait = max(0, event_time - last_time)
            delay = min(wait, 3) if wait > 0 else 2  # حداقل 2 ثانیه بین رویدادها
            await asyncio.sleep(delay)
            last_time = event_time

            # بررسی اینکه آیا هنوز فعال است
            db = await get_db()
            run = await get_active_pyramids_run(db, user_id)
            if not run:
                logger.info(f"Run {run_id} no longer active, stopping adventure")
                await db.close()
                return

            # به‌روزرسانی stage (شماره رویداد)
            current_stage = i + 1
            await update_pyramids_run(db, run_id, stage=current_stage)
            await db.close()
            logger.info(f"Event {i+1}/{len(all_events)}: stage={event['stage_num']}, time={event_time}s")

            # ساخت نوار پیشرفت (استایل ثابت برای کل اجرا)
            progress = progress_bar_unified(event_time, total_duration)

            # بررسی اینکه آیا رویداد گزینه داره
            choices = parse_choices(event["narrative"])

            # ساخت متن پیام
            stage_info = f"📍 مرحله {to_persian_num(event['stage_num'])}: {esc(event['stage_name'])}\n"
            msg_text = (
                f"🔺 <b>اهرام مصر - {esc(path['name'])}</b>\n"
                f"{progress}\n\n"
                f"{stage_info}\n"
                f"{esc(event['narrative'])}"
            )

            # ویرایش پیام اصلی
            try:
                await bot.edit_message_text(msg_text, chat_id=chat_id, message_id=message_id, parse_mode="HTML")
            except Exception as e:
                logger.warning(f"Failed to edit message: {e}")

            # اگه رویداد گزینه داره، دکمه‌های شیشه‌ای بفرست
            if choices:
                logger.info(f"Event {i+1} has {len(choices)} choices - sending buttons")
                # ساخت دکمه‌ها
                kb_rows = []
                for idx, (num_emoji, choice_text) in enumerate(choices):
                    # متن دکمه کوتاه شده
                    short_text = choice_text[:40] + ("..." if len(choice_text) > 40 else "")
                    kb_rows.append([IKB(
                        f"{num_emoji} {short_text}",
                        f"pychoice_{run_id}_{idx}_{i}",
                        COLOR_YELLOW
                    )])
                kb = KB(kb_rows)

                # ارسال دکمه‌ها
                try:
                    choice_msg = await bot.send_message(chat_id,
                        "⚡ <b>سریع انتخاب کن!</b>",
                        reply_markup=kb, parse_mode="HTML")
                except:
                    choice_msg = None

                # صبر برای پاسخ (20 ثانیه)
                response_received = False
                for check in range(20):
                    await asyncio.sleep(1)
                    # بررسی اینکه آیا رویداد پاسخ داده شده
                    db = await get_db()
                    run = await get_active_pyramids_run(db, user_id)
                    if not run:
                        await db.close()
                        return
                    # اگه stage جلوتر رفته یعنی پاسخ داده
                    if run.get("stage", 0) > current_stage:
                        response_received = True
                        events_completed += 1
                        logger.info(f"Choice received after {check+1}s")
                        await db.close()
                        break
                    await db.close()

                if not response_received:
                    events_failed += 1
                    logger.info(f"No response - failed count: {events_failed}")
                    # حذف دکمه‌ها
                    if choice_msg:
                        try:
                            await bot.delete_message(chat_id, choice_msg.message_id)
                        except:
                            pass
                    # پیام عدم پاسخ
                    try:
                        await bot.send_message(chat_id,
                            "⏰ <b>زمان تمام شد!</b> رویداد بدون پاسخ ماند.",
                            parse_mode="HTML")
                    except:
                        pass

                    # بررسی شکست - اگه 3 رویداد پاسخ نداده
                    if events_failed >= PYRAMIDS_MIN_EVENTS_TO_PASS:
                        logger.info(f"User failed - {events_failed} events missed")
                        # شکست!
                        db = await get_db()
                        u = await get_user(db, user_id)
                        if u:
                            gold_penalty = min(PYRAMIDS_FAIL_PENALTY_GOLD, u["gold"])
                            wheat_penalty = min(PYRAMIDS_FAIL_PENALTY_WHEAT, u["wheat"])
                            await update_user(db, user_id,
                                gold=max(0, u["gold"] - gold_penalty),
                                wheat=max(0, u["wheat"] - wheat_penalty))
                        await end_pyramids_run(db, run_id, "failed_no_response")
                        await db.close()
                        fail_text = (
                            f"💀 <b>عملیات شکست خورد!</b>\n\n"
                            f"😱 شما به {to_persian_num(events_failed)} رویداد پاسخ ندادید!\n\n"
                            f"💸 <b>جریمه:</b>\n"
                            f"   🪙 -{to_persian_num(PYRAMIDS_FAIL_PENALTY_GOLD)} طلا\n"
                            f"   🌾 -{to_persian_num(PYRAMIDS_FAIL_PENALTY_WHEAT)} گندم\n\n"
                            f"🔚 <b>ماجراجویی ناموفق بود.</b>"
                        )
                        try:
                            await bot.edit_message_text(fail_text, chat_id=chat_id, message_id=message_id, parse_mode="HTML")
                        except:
                            pass
                        # استیکر شکست اهرام
                        try:
                            from config import RESULT_STICKERS
                            await bot.send_sticker(chat_id, RESULT_STICKERS["ahrom_lose"])
                        except:
                            pass
                        return
                else:
                    # پاسخ داده شده - حذف دکمه‌ها
                    if choice_msg:
                        try:
                            await bot.delete_message(chat_id, choice_msg.message_id)
                        except:
                            pass
            else:
                # رویداد بدون گزینه - فقط نمایش
                events_completed += 1
                logger.info(f"Event {i+1} has no choices - just display")

        # پایان ماجراجویی - موفقیت
        db = await get_db()
        run = await get_active_pyramids_run(db, user_id)
        if not run:
            await db.close()
            return

        # جایزه نهایی
        final_gold = 3000 + collected_gold
        final_wheat = 20000 + collected_wheat
        final_stone = 7000 + collected_stone
        final_wood = 7000 + collected_wood

        u = await get_user(db, user_id)
        if u:
            await update_user(db, user_id,
                gold=u["gold"] + final_gold,
                wheat=u["wheat"] + final_wheat,
                stone=u["stone"] + final_stone,
                wood=u["wood"] + final_wood)
            await db.commit()

        # افزودن ستاره
        stars = await get_pyramids_stars(db, user_id)
        new_stars = stars
        if stars < 10:
            new_stars = await add_pyramids_star(db, user_id)

        await end_pyramids_run(db, run_id, "success",
            collected_gold=final_gold, collected_wheat=final_wheat, stars=1)
        await db.close()

        progress = progress_bar_unified(total_duration, total_duration)
        success_text = (
            f"🔺 <b>اهرام مصر - {esc(path['name'])}</b>\n"
            f"{progress}\n\n"
            "🏆 <b>خروج موفق!</b> 🏆\n\n"
            "🎉 ای شجاع! تو از اهرام مصر زنده بیرون آمدی!\n"
            "🌅 خورشید بر تو طلوع کرد!\n\n"
            "💰 <b>جایزه نهایی:</b>\n"
            f"   🪙 +{to_persian_num(final_gold)} طلا\n"
            f"   🌾 +{to_persian_num(final_wheat)} گندم\n"
            f"   🪨 +{to_persian_num(final_stone)} سنگ\n"
            f"   🪵 +{to_persian_num(final_wood)} چوب\n\n"
        )
        if stars < 10:
            success_text += f"⭐ <b>ستاره جدید!</b> {to_persian_num(stars)} → {to_persian_num(new_stars)}/10\n"
            if new_stars == 10:
                success_text += "🎁 <b>تبریک! 10 ستاره = 5000 پیروزی خالص!</b>\n"
        else:
            success_text += "⭐ شما قبلاً 10 ستاره گرفته‌اید\n"
        success_text += "\n🔚 <b>ماجراجویی پایان یافت.</b>"

        try:
            await bot.edit_message_text(success_text, chat_id=chat_id, message_id=message_id, parse_mode="HTML")
        except:
            pass

        # استیکر پیروزی اهرام
        try:
            from config import RESULT_STICKERS
            await bot.send_sticker(chat_id, RESULT_STICKERS["ahrom_win"])
        except:
            pass
    except Exception as e:
        logger.error(f"pyramids_adventure error: {e}", exc_info=True)


async def pyramid_choice_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE, run_id: int, choice_idx: int, event_idx: int):
    """پردازش انتخاب کاربر در رویداد اهرام"""
    try:
        q = update.callback_query
        user = update.effective_user
        db = await get_db()
        run = await get_active_pyramids_run(db, user.id)
        if not run or run["id"] != run_id:
            await q.answer("این رویداد برای شما نیست!", show_alert=True)
            return
        # تولید نتیجه — V124-FIX: انتخاب بازیکن حالا توی نتیجه نقش داره
        result_text, gold, wheat, stone, wood, credit = random_choice_result(choice_idx)
        # اعمال نتیجه
        u = await get_user(db, user.id)
        if u:
            # بررسی سود یا ضرر
            if "🪙 +" in result_text:
                await update_user(db, user.id, gold=u["gold"] + gold)
            elif "🪙 -" in result_text or "💀" in result_text or "😱" in result_text:
                await update_user(db, user.id, gold=max(0, u["gold"] - gold))
            elif "🌾 +" in result_text:
                await update_user(db, user.id, wheat=u["wheat"] + wheat)
            elif "🌾 -" in result_text:
                await update_user(db, user.id, wheat=max(0, u["wheat"] - wheat))
            elif "🪨 +" in result_text:
                await update_user(db, user.id, stone=u["stone"] + stone)
            elif "🪵 +" in result_text:
                await update_user(db, user.id, wood=u["wood"] + wood)
            elif "⭐" in result_text:
                await update_user(db, user.id, credit=u["credit"] + credit)
            await db.commit()
        # علامت‌گذاری رویداد به عنوان پاسخ داده شده (stage را جلو ببر)
        await update_pyramids_run(db, run_id, stage=event_idx + 2)
        await db.close()
        # نشان دادن نتیجه
        await q.answer(f"📊 نتیجه: {result_text}", show_alert=True)
    except Exception as e:
        logger.error(f"pyramid_choice error: {e}", exc_info=True)



async def pyramids_start_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دکمه شروع اهرام"""
    text = (
        "🔺 <b>اهرام مصر - خشم خدای خورشید</b> 🔺\n\n"
        "🏜️ ای شجاع! آیا آماده‌ای وارد بزرگ‌ترین ماجراجویی بشی؟\n\n"
        "🔥 رع، خدای خورشید، از ورود تو به هرم مقدسش خشمگین شده.\n"
        "💀 هر اتاق پر از شعله‌های خشمگین و مومیایی‌های خشن است.\n"
        "💰 اما گنج‌های عظیمی هم در انتظار است!\n\n"
        "💀 <b>خطرات:</b>\n"
        "• مومیایی‌های خشمگین\n"
        "• شعله‌های آتشین\n"
        "• تله‌های مرگبار\n"
        "• چیستان‌های سخت\n\n"
        "💰 <b>جایزه‌ها:</b>\n"
        "• هزاران طلا و گندم\n"
        "• ستاره‌های افتخار (10 ستاره = 5000 پیروزی!)\n\n"
        "💸 <b>هزینه ورود:</b>\n"
        f"   🪙 {to_persian_num(PYRAMIDS_ENTRY_COST_GOLD)} طلا\n"
        f"   🪨 {to_persian_num(PYRAMIDS_ENTRY_COST_STONE)} سنگ\n\n"
        "💎 <b>حداقل منابع لازم:</b>\n"
        f"   🪙 {to_persian_num(PYRAMIDS_MIN_GOLD)} طلا\n"
        f"   🌾 {to_persian_num(PYRAMIDS_MIN_WHEAT)} گندم\n\n"
        "⚠️ <b>هشدار:</b> اگه 3 رویداد رو انجام ندی، شکست می‌خوری!\n"
        f"💸 جریمه شکست: {to_persian_num(PYRAMIDS_FAIL_PENALTY_GOLD)} طلا + {to_persian_num(PYRAMIDS_FAIL_PENALTY_WHEAT)} گندم\n\n"
        "📍 <b>برای شروع:</b> <code>/ahrom sh</code>\n"
        "📍 <b>برای پایان:</b> <code>/end ahrom</code>"
    )
    await respond(update, ctx, text, back_button("main_menu"), is_important=True)
