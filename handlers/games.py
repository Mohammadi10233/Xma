"""بازی‌ها، حیوانات، پاداش روزانه"""
import logging, aiosqlite, random
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import get_user, ensure_user, update_user, get_db
from utils.keyboards import games_menu_kb, back_button, safe_edit_or_reply, pharaoh_box_kb, IKB, COLOR_GREEN, COLOR_BLUE, COLOR_RED
from utils.helpers import touch_user, to_persian_num, is_jailed, is_frozen, esc
from utils.messages import DAILY_REWARD_MSG, DAILY_ALREADY_MSG, JAILED_MSG, FROZEN_MSG_USER
from db import get_entity_user  # V193: پاداشِ روزانهٔ هر موجودیت
from config import (DAILY_REWARD_GOLD, DAILY_REWARD_CREDIT, DAILY_REWARD_WHEAT,
                    DAILY_REWARD_STONE, DAILY_REWARD_WOOD, DAILY_REWARD_SWORDS,
                    DAILY_REWARD_WOLVES, DAILY_REWARD_SOLDIERS, ADMIN_ID)
from handlers.common import safe_edit_send
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)
GAME_LAST_PLAYED = {}


async def check_cooldown(user_id, game_name, hours=12):
    last = GAME_LAST_PLAYED.get((user_id, game_name))
    if last and datetime.now(timezone.utc) - last < timedelta(hours=hours):
        remaining = timedelta(hours=hours) - (datetime.now(timezone.utc) - last)
        hrs = int(remaining.total_seconds() / 3600)
        mins = int((remaining.total_seconds() % 3600) / 60)
        return False, f"⏳ هنوز {to_persian_num(hrs)} ساعت و {to_persian_num(mins)} دقیقه صبر کن."
    return True, None


async def cmd_games(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
        if is_command:
            from utils.helpers import send_typing_action, send_command_sticker
            await send_typing_action(update, ctx)
            await send_command_sticker(update, "games")
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        from db import get_player_level_safe
        plevel = get_player_level_safe(u, user.id)
        text = (
            "🎲 <b>بازی‌های فرعونی</b> 🎲\n\n"
            "🏛️ ای فرعون! وقت سرگرمی و درآمد!\n\n"
            "🎯 <b>بازی‌ها:</b>\n"
            "• 🎲 تاس فرعونی - عدد × 5 طلا\n"
            "• 🥚 تخم مرغ شانسی - روزانه\n"
            "• 🎁 جعبه فرعونی - 9 جعبه، یکی برنده! (سطح 4)"
        )
        await safe_edit_send(update, text, games_menu_kb(plevel))
        await db.close()
    except Exception as e:
        logger.error(f"cmd_games error: {e}", exc_info=True)


EGG_DAILY_LIMIT = 10  # V116: from 20 to 10
EGG_COST = 100
EGG_MIN = 10
EGG_MAX = 1000
EGG_DELAY = 5  # ثانیه


async def play_egg(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """بازی تخم مرغ - 100 طلا، 5 ثانیه بعد بین 10-1000 طلا شانسی"""
    try:
        q = update.callback_query
        user = update.effective_user
        db = await get_db()
        u = await get_user(db, user.id)
        if not u:
            await db.close()
            await q.answer("ابتدا /start بزن!", show_alert=True)
            return
        # بررسی محدودیت روزانه
        today = datetime.now(timezone.utc).date().isoformat()
        last_date = u.get("egg_daily_date")
        count_today = u.get("egg_daily_count") or 0
        if last_date != today:
            count_today = 0
            await update_user(db, user.id, egg_daily_count=0, egg_daily_date=today)
            await db.commit()
        if count_today >= EGG_DAILY_LIMIT:
            await db.close()
            await q.answer(f"🥚 امروز {to_persian_num(EGG_DAILY_LIMIT)} بار تخم مرغ خریدی! فردا بیا.", show_alert=True)
            return
        # بررسی طلا کافی
        if u["gold"] < EGG_COST:
            await db.close()
            await q.answer(f"🪙 {to_persian_num(EGG_COST)} طلا لازم داری!", show_alert=True)
            return
        # کسر طلا و افزایش شمارنده
        await update_user(db, user.id, gold=u["gold"] - EGG_COST,
                          egg_daily_count=count_today + 1, egg_daily_date=today)
        await db.commit()
        remaining_today = EGG_DAILY_LIMIT - (count_today + 1)
        # V116: کیبورد ساده - فقط بترکون + برگشت
        egg_kb = KB([
            [IKB("🥚", "game_egg", COLOR_GREEN)],
            [IKB("🔙", "games_menu", COLOR_BLUE)],
        ])
        # پیام اول - در حال خرید
        await q.answer()
        try:
            msg = await q.edit_message_text(
                f"🥚 <b>تخم مرغ خریدی!</b>\n\n💰 هزینه: {to_persian_num(EGG_COST)} طلا\n"
                f"⏳ بعد از {to_persian_num(EGG_DELAY)} ثانیه نتیجه مشخص میشه...\n\n"
                f"📊 باقی‌مانده امروز: {to_persian_num(remaining_today)}",
                reply_markup=egg_kb, parse_mode="HTML")
        except:
            msg = await q.message.reply_text(
                f"🥚 <b>تخم مرغ خریدی!</b>\n\n💰 هزینه: {to_persian_num(EGG_COST)} طلا\n"
                f"⏳ بعد از {to_persian_num(EGG_DELAY)} ثانیه نتیجه مشخص میشه...\n\n"
                f"📊 باقی‌مانده امروز: {to_persian_num(remaining_today)}",
                reply_markup=egg_kb, parse_mode="HTML")
        # اجرای تابع زمان‌بندی برای نتیجه
        ctx.job_queue.run_once(
            egg_result_job, EGG_DELAY,
            data={"chat_id": msg.chat_id, "message_id": msg.message_id, "user_id": user.id},
            name=f"egg_{user.id}_{msg.message_id}"
        )
    except Exception as e:
        logger.error(f"play_egg error: {e}", exc_info=True)


async def egg_result_job(ctx):
    """نمایش نتیجه تخم مرغ بعد از 5 ثانیه"""
    try:
        data = ctx.job.data
        chat_id = data["chat_id"]
        message_id = data["message_id"]
        user_id = data["user_id"]
        db = await get_db()
        u = await get_user(db, user_id)
        if not u:
            await db.close()
            return
        # V124-FIX (اقتصاد): قبلاً جایزه uniform از ۱۰ تا ۱۰۰۰ بود یعنی میانگین ۵۰۵ طلا
        # با هزینه‌ی ۱۰۰ => بازگشت ۵۰۵٪ = شیر آب پول! الان وزن‌دار شده:
        # اکثراً ۱۰-۱۵۰ و گاهی جکپات تا ۱۰۰۰ (میانگین واقعی ~۱۵۰ طلا).
        if random.random() < 0.12:
            reward = random.randint(400, EGG_MAX)   # جکپات نادر
        else:
            reward = random.randint(EGG_MIN, 150)   # جایزه عادی
        profit = reward - EGG_COST
        await update_user(db, user_id, gold=u["gold"] + reward)
        await db.commit()
        await db.close()
        if profit >= 0:
            result_text = (
                f"🥚 <b>تخم مرغ شکست!</b>\n\n"
                f"💰 جایزه: <b>{to_persian_num(reward)} طلا</b>\n"
                f"📊 سود خالص: <b>+{to_persian_num(profit)} طلا</b> 🎉\n\n"
                f"<i>نیل امروز به تو لبخند زد!</i>"
            )
        else:
            result_text = (
                f"🥚 <b>تخم مرغ شکست!</b>\n\n"
                f"💰 جایزه: <b>{to_persian_num(reward)} طلا</b>\n"
                f"📊 ضرر خالص: <b>{to_persian_num(profit)} طلا</b> 😅\n\n"
                f"<i>دفعه بعد جبران می‌کنی!</i>"
            )
        # V116: کیبورد ساده
        egg_result_kb = KB([
            [IKB("🥚", "game_egg", COLOR_GREEN)],
            [IKB("🔙", "games_menu", COLOR_BLUE)],
        ])
        try:
            await ctx.bot.edit_message_text(result_text, chat_id=chat_id, message_id=message_id,
                                             reply_markup=egg_result_kb, parse_mode="HTML")
        except:
            pass
    except Exception as e:
        logger.error(f"egg_result_job error: {e}")


async def play_dice(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        q = update.callback_query
        user = update.effective_user
        ok, msg = await check_cooldown(user.id, "dice")
        if not ok:
            await q.answer(msg, show_alert=True)
            return
        db = await get_db()
        u = await get_user(db, user.id)
        number = random.randint(1, 6)
        reward = number * 5
        await update_user(db, user.id, gold=u["gold"] + reward)
        await db.commit()
        GAME_LAST_PLAYED[(user.id, "dice")] = datetime.now(timezone.utc)
        text = f"🎲 <b>تاس ریخت!</b> عدد: {to_persian_num(number)}\n🪙 پاداش: {to_persian_num(reward)} طلا"
        await q.answer()
        # V116: کیبورد ساده
        dice_kb = KB([
            [IKB("🎲", "game_dice", COLOR_GREEN)],
            [IKB("🔙", "games_menu", COLOR_BLUE)],
        ])
        await safe_edit_or_reply(q, text, dice_kb, parse_mode="HTML")
        await db.close()
    except Exception as e:
        logger.error(f"play_dice error: {e}", exc_info=True)


async def play_hippo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        q = update.callback_query
        user = update.effective_user
        ok, msg = await check_cooldown(user.id, "hippo")
        if not ok:
            await q.answer(msg, show_alert=True)
            return
        db = await get_db()
        u = await get_user(db, user.id)
        success = random.random() < 0.40
        if success:
            reward = 30
            await update_user(db, user.id, gold=u["gold"] + reward)
            await db.commit()
            text = f"🦛 <b>شکار موفق!</b> اسب آبی رو گرفتی!\n🪙 +{to_persian_num(reward)} طلا"
        else:
            text = "🦛 <b>شکار ناموفق!</b> اسب آبی فرار کرد!\n😅 دفعه بعد!"
        GAME_LAST_PLAYED[(user.id, "hippo")] = datetime.now(timezone.utc)
        await q.answer()
        await safe_edit_or_reply(q, text, back_button("games_menu"), parse_mode="HTML")
        await db.close()
    except Exception as e:
        logger.error(f"play_hippo error: {e}", exc_info=True)


async def play_wheel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        q = update.callback_query
        user = update.effective_user
        ok, msg = await check_cooldown(user.id, "wheel")
        if not ok:
            await q.answer(msg, show_alert=True)
            return
        db = await get_db()
        u = await get_user(db, user.id)
        reward = random.randint(0, 50)
        await update_user(db, user.id, gold=u["gold"] + reward)
        await db.commit()
        GAME_LAST_PLAYED[(user.id, "wheel")] = datetime.now(timezone.utc)
        if reward == 0:
            text = "🎡 <b>چرخ چرخید!</b> متاسفانه جایزه‌ای نگرفتی!\n😅 دفعه بعد!"
        else:
            text = f"🎡 <b>چرخ چرخید!</b> (سپین)\n🪙 +{to_persian_num(reward)} طلا"
        await q.answer()
        await safe_edit_or_reply(q, text, back_button("games_menu"), parse_mode="HTML")
        await db.close()
    except Exception as e:
        logger.error(f"play_wheel error: {e}", exc_info=True)


RIDDLES = [
    {"q": "من چیستم که همیشه می‌دود ولی خسته نمی‌شود؟", "a": "نیل"},
    {"q": "چه چیزی هر روز بالا می‌رود ولی حرکت نمی‌کند؟", "a": "خورشید"},
    {"q": "چه چیزی هر چه بیشتر بگیری، بزرگ‌تر می‌شود؟", "a": "سوراخ"},
    {"q": "من چیستم که به راحتی شکسته می‌شوم ولی هرگز نمی‌توانم حرف بزنم؟", "a": "سکوت"},
    {"q": "چه چیزی برای زندگی ضروری است ولی خودش دیده نمی‌شود؟", "a": "هوا"},
    {"q": "چه چیزی همیشه به عقب برمی‌گردد ولی هرگز نمی‌رود؟", "a": "قلم"},
]


async def play_riddle(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        q = update.callback_query
        user = update.effective_user
        ok, msg = await check_cooldown(user.id, "riddle")
        if not ok:
            await q.answer(msg, show_alert=True)
            return
        riddle = random.choice(RIDDLES)
        db = await get_db()
        u = await get_user(db, user.id)
        await update_user(db, user.id, gold=u["gold"] + 10, credit=u["credit"] + 1)
        await db.commit()
        GAME_LAST_PLAYED[(user.id, "riddle")] = datetime.now(timezone.utc)
        text = (
            f"📜 <b>معمای کاتب:</b>\n\n❓ {esc(riddle['q'])}\n\n"
            f"✅ <b>پاسخ:</b> {esc(riddle['a'])}\n\n"
            f"🎁 پاداش: 10 طلا + 1 اعتبار"
        )
        await q.answer()
        await safe_edit_or_reply(q, text, back_button("games_menu"), parse_mode="HTML")
        await db.close()
    except Exception as e:
        logger.error(f"play_riddle error: {e}", exc_info=True)


async def play_snake(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        q = update.callback_query
        user = update.effective_user
        ok, msg = await check_cooldown(user.id, "snake")
        if not ok:
            await q.answer(msg, show_alert=True)
            return
        db = await get_db()
        u = await get_user(db, user.id)
        success = random.random() < 0.50
        if success:
            reward = 25
            await update_user(db, user.id, gold=u["gold"] + reward)
            text = f"🐍 <b>مار کبرا را شکست دادی!</b>\n🪙 +{to_persian_num(reward)} طلا"
        else:
            penalty = 10
            await update_user(db, user.id, gold=max(0, u["gold"] - penalty))
            text = f"🐍 <b>مار کبرا گازت گرفت!</b>\n💔 -{to_persian_num(penalty)} طلا"
        await db.commit()
        GAME_LAST_PLAYED[(user.id, "snake")] = datetime.now(timezone.utc)
        await q.answer()
        await safe_edit_or_reply(q, text, back_button("games_menu"), parse_mode="HTML")
        await db.close()
    except Exception as e:
        logger.error(f"play_snake error: {e}", exc_info=True)


async def cmd_pets(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
        if is_command:
            from utils.helpers import send_typing_action, send_command_sticker
            await send_typing_action(update, ctx)
            await send_command_sticker(update, "pets")
        db = await get_db()
        await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        async with db.execute("SELECT * FROM pets WHERE user_id = ?", (user.id,)) as cur:
            rows = await cur.fetchall()
        if not rows:
            text = "🐾 <b>هنوز هیچ حیوان خانگی نداری!</b> از فروشگاه بخر."
        else:
            pet_emojis = {"گربهٔ باستت":"🐈","شاهین":"🦅","بچه تمساح":"🐊","شتر":"🐪",
                          "عقرب":"🦂","اژدهای نیل":"🐉","ابوالهول":"🦁","گرگ صحرا":"🐺"}
            lines = [f"🐾 <b>حیوانات خانگی شما ({to_persian_num(len(rows))})</b> 🐾\n"]
            for p in rows:
                emoji = pet_emojis.get(p["pet_type"], "🐾")
                lines.append(f"{emoji} {esc(p['pet_type'])}")
                acquired = p["acquired_at"][:10] if p["acquired_at"] else ""
                lines.append(f"   📅 از: {acquired}\n")
            text = "\n".join(lines)
        await safe_edit_send(update, text, back_button("rewards_menu"))
        await db.close()
    except Exception as e:
        logger.error(f"cmd_pets error: {e}", exc_info=True)


async def cmd_daily_reward(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
        if is_command:
            from utils.helpers import send_typing_action, send_command_sticker
            await send_typing_action(update, ctx)
            await send_command_sticker(update, "daily")
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        if user.id != ADMIN_ID:
            if is_jailed(u):
                await safe_edit_send(update, JAILED_MSG, back_button("rewards_menu"))
                return
            if is_frozen(u):
                await safe_edit_send(update, FROZEN_MSG_USER, back_button("rewards_menu"))
                return
        today = datetime.now(timezone.utc).date().isoformat()
        if u.get("last_daily_reward") == today:
            await safe_edit_send(update, DAILY_ALREADY_MSG, back_button("rewards_menu"))
            return
        # پاداش روزانه کامل — V205: ضریبِ رویدادِ ماه
        from db import add_army_units
        try:
            from handlers.events import event_daily_mult
            _dm = event_daily_mult()
        except Exception:
            _dm = 1.0
        await update_user(db, user.id,
                          gold=u["gold"] + int(DAILY_REWARD_GOLD * _dm),
                          credit=u["credit"] + int(DAILY_REWARD_CREDIT * _dm),
                          wheat=u["wheat"] + int(DAILY_REWARD_WHEAT * _dm),
                          stone=u["stone"] + int(DAILY_REWARD_STONE * _dm),
                          wood=u["wood"] + int(DAILY_REWARD_WOOD * _dm),
                          sword_count=(u.get("sword_count") or 0) + int(DAILY_REWARD_SWORDS * _dm),
                          last_daily_reward=today)
        # اهدای گرگ و سرباز
        await add_army_units(db, user.id, "wolf", DAILY_REWARD_WOLVES)
        await add_army_units(db, user.id, "soldier", DAILY_REWARD_SOLDIERS)
        # V136: بردگی حکومت — ۸۰٪ طلای پاداش روزانهٔ برده به ارباب می‌رسد (بخش ۱۴)
        slave_note = ""
        try:
            async with db.execute(
                "SELECT master_id, debt_amount, id FROM clan_slavery WHERE slave_id = ? AND status = 'active'",
                (user.id,)) as cur:
                slave_row = await cur.fetchone()
            if slave_row:
                master_share = int(DAILY_REWARD_GOLD * 0.8)
                master_u = await get_user(db, slave_row[0])
                if master_u and master_share > 0:
                    await update_user(db, slave_row[0], gold=master_u["gold"] + master_share)
                # بدهی کم می‌شود تا روزی آزاد شود
                new_debt = max(0, int(slave_row[1]) - master_share)
                if new_debt == 0:
                    await db.execute("UPDATE clan_slavery SET status = 'freed', ended_at = ? WHERE id = ?",
                                     (datetime.now(timezone.utc).isoformat(), slave_row[2]))
                    slave_note = "\n🕊️ <b>بدهیات تمام شد — از بردگی آزاد شدی!</b>"
                else:
                    await db.execute("UPDATE clan_slavery SET debt_amount = ? WHERE id = ?",
                                     (new_debt, slave_row[2]))
                    slave_note = (f"\n⛓️ ۸۰٪ پاداش ({to_persian_num(master_share)} طلا) به اربابت رسید"
                                  f" — بدهی باقی‌مانده: {to_persian_num(new_debt)}")
        except Exception as sl_e:
            logger.warning(f"slavery daily hook: {sl_e}")
        await db.commit()
        # ==================== V193 (فرمان مالک): پاداشِ روزانهٔ مخصوصِ هر موجودیت ====================
        entity_note = ""
        try:
            eu_d = await get_entity_user(db, user.id)
            race_d = (eu_d or {}).get("race")
            if race_d in ("vampire", "werewolf"):
                # خون‌آشام/گرگینه: ۳۰ واحد خون به انبار خون
                from handlers.entity_blood import bb_earn
                units = await bb_earn(db, user.id, 30)
                entity_note = f"\n🩸 +{to_persian_num(units)} خون به انبار خونت رسید (پاداشِ موجودیت!)"
            elif race_d == "wizard":
                # جادوگر: ۵۰٪ قدرت + ۵۰٪ انرژی (سقف ۲۰۰٪)
                async with db.execute("SELECT power, energy FROM entity_wizards WHERE user_id = ?", (user.id,)) as cur:
                    wrow = await cur.fetchone()
                if wrow:
                    np = min(200.0, (wrow[0] or 0) + 50.0)
                    ne = min(200.0, (wrow[1] or 0) + 50.0)
                    await db.execute("UPDATE entity_wizards SET power = ?, energy = ? WHERE user_id = ?",
                                     (np, ne, user.id))
                    entity_note = f"\n⚡ قدرت و انرژی +{to_persian_num(50)}٪ شارژ شد (پاداشِ موجودیت!)"
            elif race_d == "hunter":
                # شکارچی: خالکوبی +۲٪
                from handlers.entity_hunter import add_tattoo
                tattoo, evo = await add_tattoo(db, user.id, eu_d, 2.0)
                entity_note = (f"\n🏹 خالکوبی‌ات <code>+2%</code> بزرگتر شد — اکنون: <code>{to_persian_num(int(tattoo))}%</code> (پاداشِ موجودیت!)")
                if evo:
                    entity_note += "\n🧬 <b>تکاملِ شکارچی انجام شد!</b> جوایز کامل در پنلِ موجودیت..."
            elif race_d == "traveler":
                # V195: مسافر — مُهرِ جادهٔ تصادفی
                import random as _rnd
                seal = _rnd.randint(1_000, 5_000)
                await update_user(db, user.id, gold=u["gold"] + seal)
                entity_note = (f"\n🐫 مُهرِ جاده: <code>+{to_persian_num(seal)}</code> طلا پیدا کردی "
                               "(پاداشِ موجودیتِ مسافر!)")
        except Exception as ent_e:
            logger.warning(f"daily entity hook: {ent_e}")
        text = (
            f"🎁 <b>پاداش روزانه فرعون</b> 🎁\n\n"
            f"🪙 +{to_persian_num(DAILY_REWARD_GOLD)} طلا\n"
            f"🌾 +{to_persian_num(DAILY_REWARD_WHEAT)} گندم\n"
            f"🪨 +{to_persian_num(DAILY_REWARD_STONE)} سنگ\n"
            f"🪵 +{to_persian_num(DAILY_REWARD_WOOD)} چوب\n"
            f"⚔️ +{to_persian_num(DAILY_REWARD_SWORDS)} شمشیر\n"
            f"⭐ +{to_persian_num(DAILY_REWARD_CREDIT)} اعتبار\n"
            f"🐺 +{to_persian_num(DAILY_REWARD_WOLVES)} گرگ\n"
            f"🪖 +{to_persian_num(DAILY_REWARD_SOLDIERS)} سرباز\n"
            f"{entity_note}{slave_note}\n\n"
            f"<i>🌅 فردا هم بیا، که نیل سخاوتمند است.</i>"
        )
        await safe_edit_send(update, text, back_button("rewards_menu"))
        await db.close()
    except Exception as e:
        logger.error(f"cmd_daily_reward error: {e}", exc_info=True)


# ==================== V114: جعبه فرعونی ====================
PHARAOH_BOX_DAILY_LIMIT = 3
PHARAOH_BOX_REWARD = {"gold": 500, "wheat": 2000, "stone": 1000, "wood": 1000}
# ذخیره بازی‌های فعال: {box_id: {"user_id": int, "winning_pos": int, "started_at": datetime}}
PHARAOH_BOX_ACTIVE = {}


async def cmd_pharaoh_box(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """جعبه فرعونی - 9 دکمه، یکی برنده"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        u = await get_user(db, user_id)
        if not u:
            await db.close()
            await q.answer("ابتدا /start بزن!", show_alert=True)
            return
        # بررسی سطح 4
        from db import get_player_level_safe
        plevel = get_player_level_safe(u, user_id)
        if plevel < 4 and user_id != ADMIN_ID:
            await db.close()
            await q.answer("🔒 جعبه فرعونی در سطح 4 باز می‌شه!", show_alert=True)
            return
        # بررسی تعداد بازی روزانه — V124-FIX: قبلاً فقط توی حافظه بود و با ریستارت صفر میشد!
        # الان مثل تخم‌مرغ در دیتابیس ذخیره میشه (ستون‌های pbox_daily_count/pbox_daily_date).
        today = datetime.now(timezone.utc).date().isoformat()
        count_today = u.get("pbox_daily_count") or 0
        if u.get("pbox_daily_date") != today:
            count_today = 0
            await update_user(db, user_id, pbox_daily_count=0, pbox_daily_date=today)
            await db.commit()
        if count_today >= PHARAOH_BOX_DAILY_LIMIT:
            await db.close()
            await q.answer(f"⏰ امروز {PHARAOH_BOX_DAILY_LIMIT} بار بازی کردی! فردا بیا!", show_alert=True)
            return
        # ساخت بازی جدید
        import random as _r
        winning_pos = _r.randint(0, 8)
        box_id = f"{user_id}_{int(datetime.now(timezone.utc).timestamp())}"
        PHARAOH_BOX_ACTIVE[box_id] = {
            "user_id": user_id,
            "winning_pos": winning_pos,
            "started_at": datetime.now(timezone.utc),
        }
        # ثبت بازی در دیتابیس
        await update_user(db, user_id, pbox_daily_count=count_today + 1, pbox_daily_date=today)
        await db.commit()
        await db.close()
        text = (
            "🎁 <b>جعبه فرعونی</b> 🎁\n\n"
            "👑 یکی از این 9 جعبه، جعبه فرعون هست!\n"
            "💰 پاداش: 500 طلا + 2000 گندم + 1000 سنگ + 1000 چوب\n"
            "⏰ 30 ثانیه مهلت داری!\n\n"
            "👇 یکی رو انتخاب کن:"
        )
        kb = pharaoh_box_kb(box_id)  # V124-FIX: winning_pos دیگه داخل دکمه‌ها embed نمیشه!
        await safe_edit_or_reply(q, text, kb)
        # زمان‌بندی تایم‌اوت 30 ثانیه
        if hasattr(ctx, 'job_queue') and ctx.job_queue:
            ctx.job_queue.run_once(
                _pharaoh_box_timeout,
                when=30,
                data={"box_id": box_id, "user_id": user_id},
                name=f"pbox_timeout_{box_id}"
            )
    except Exception as e:
        logger.error(f"cmd_pharaoh_box error: {e}", exc_info=True)


async def pharaoh_box_select(update: Update, ctx: ContextTypes.DEFAULT_TYPE, box_id: str, selected_pos: int):
    """انتخاب جعبه"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        # بررسی بازی فعال
        game = PHARAOH_BOX_ACTIVE.get(box_id)
        if not game or game["user_id"] != user_id:
            await q.answer("⏰ بازی منقضی شده!", show_alert=True)
            return
        # حذف بازی
        PHARAOH_BOX_ACTIVE.pop(box_id, None)
        # V124-FIX (امنیت): جایزه برنده اینجا از سرور خونده میشه؛ قبلاً position برنده
        # داخل callback_data همه‌ی ۹ دکمه بود و با یک کلاینت دستکاری‌شده میشد همیشه برد!
        winning_pos = game["winning_pos"]
        if selected_pos == winning_pos:
            # برد!
            db = await get_db()
            u = await get_user(db, user_id)
            await update_user(db, user_id,
                gold=u["gold"] + PHARAOH_BOX_REWARD["gold"],
                wheat=u["wheat"] + PHARAOH_BOX_REWARD["wheat"],
                stone=u["stone"] + PHARAOH_BOX_REWARD["stone"],
                wood=u["wood"] + PHARAOH_BOX_REWARD["wood"])
            await db.close()
            await q.answer("🎉 آفرین! جعبه فرعون رو پیدا کردی!", show_alert=True)
            text = (
                "🎉 <b>برنده شدی!</b> 🎉\n\n"
                "🎁 جعبه فرعون رو پیدا کردی!\n\n"
                f"💰 +{to_persian_num(PHARAOH_BOX_REWARD['gold'])} طلا\n"
                f"🌾 +{to_persian_num(PHARAOH_BOX_REWARD['wheat'])} گندم\n"
                f"🪨 +{to_persian_num(PHARAOH_BOX_REWARD['stone'])} سنگ\n"
                f"🪵 +{to_persian_num(PHARAOH_BOX_REWARD['wood'])} چوب"
            )
        else:
            # باخت
            await q.answer("❌ اشتباه زدی! جعبه فرعون اینجا نبود!", show_alert=True)
            # نشان دادن جعبه درست
            correct_pos_text = f"ردیف {to_persian_num(winning_pos // 3 + 1)}، ستون {to_persian_num(winning_pos % 3 + 1)}"
            text = (
                "❌ <b>اشتباه زدی!</b>\n\n"
                f"🎁 جعبه فرعون اینجا بود: {correct_pos_text}\n"
                "💡 دفعه بعدی شانست بهتره!"
            )
        kb = KB([
            [IKB("🔄", "game_pharaoh_box", COLOR_GREEN)],
            [IKB("🔙", "games_menu", COLOR_BLUE)],
        ])
        await safe_edit_or_reply(q, text, kb)
    except Exception as e:
        logger.error(f"pharaoh_box_select error: {e}", exc_info=True)


async def _pharaoh_box_timeout(ctx):
    """تایم‌اوت جعبه فرعونی"""
    try:
        box_id = ctx.job.data.get("box_id")
        user_id = ctx.job.data.get("user_id")
        game = PHARAOH_BOX_ACTIVE.pop(box_id, None)
        if game:
            try:
                await ctx.bot.send_message(user_id,
                    "⏰ <b>زمان تمام شد!</b>\n\n"
                    "🎁 جعبه فرعونی رو پیدا نکردی!\n"
                    "💡 دفعه بعدی سریع‌تر باش!",
                    parse_mode="HTML")
            except:
                pass
    except Exception as e:
        logger.error(f"_pharaoh_box_timeout error: {e}")
