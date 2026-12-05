"""
V105: سیستم حیوانات کامل
- 5 حیوان: گربه باستت، شاهین، شتر، عقرب، اژدهای نیل
- سیستم HP و گرسنگی
- ماموریت‌ها با پاداش XP
- نقل‌قول‌های تصادفی هر 24 ساعت
- فروشگاه حیوانات و غذای حیوانات
- ادمین کل بدون محدودیت کوچ‌دان
"""
import logging, random, asyncio
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import get_db, get_user, update_user, ensure_user, add_player_xp
from utils.helpers import touch_user, to_persian_num, esc, send_typing_action, progress_bar_unified
from utils.keyboards import (IKB, COLOR_GREEN, COLOR_BLUE, COLOR_RED, COLOR_YELLOW, COLOR_GRAY,
                              safe_edit_or_reply, back_button)
from config import ADMIN_ID
from handlers.common import respond, safe_reply
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)


# ==================== تنظیمات حیوانات ====================

PET_TYPES = {
    "cat": {
        "name": "گربهٔ باستت",
        "emoji": "🐈",
        "price_gold": 5000,
        "price_wheat": 0,
        "hp": 125,
        "food": "chick",
        "food_name": "جوجه",
        "desc": "گربه‌ای مقدس از معبد باستت. نرم و چابک، با چشمانی طلایی.",
        "mission": {
            "name": "پیدا کردن گنج",
            "duration_hours": 5,
            "hp_cost_min": 5, "hp_cost_max": 20,
            "success_chance": 0.55,
            "reward_xp": 25,
            "reward_desc": "طلا تصادفی",
        },
    },
    "falcon": {
        "name": "شاهین",
        "emoji": "🦅",
        "price_gold": 7000,
        "price_wheat": 0,
        "hp": 200,
        "food": "pigeon",
        "food_name": "کبوتر",
        "desc": "شاهینی آسمان‌ها با چنگال‌هایی فولادی و دیدی استثنایی.",
        "mission": {
            "name": "لو دادن آیدی مخفی",
            "duration_hours": 7,
            "hp_cost_min": 7, "hp_cost_max": 23,
            "success_chance": 0.50,
            "reward_xp": 45,
            "reward_desc": "افشای آیدی مخفی کاربر تصادفی",
        },
    },
    "camel": {
        "name": "شتر",
        "emoji": "🐪",
        "price_gold": 10000,
        "price_wheat": 25000,
        "hp": 300,
        "food": "grass",
        "food_name": "علف",
        "desc": "شتری صبور که صحراها را با کوهان پر از آب طی می‌کند.",
        "mission": {
            "name": "سفر به قبیله‌ها",
            "duration_hours": 6,
            "hp_cost_min": 8, "hp_cost_max": 25,
            "success_chance": 0.60,
            "reward_xp": 65,
            "reward_desc": "1000 تا 10000 گندم + 200 تا 2000 طلا",
        },
    },
    "scorpion": {
        "name": "عقرب",
        "emoji": "🦂",
        "price_gold": 30000,
        "price_wheat": 75000,
        "hp": 720,
        "food": "pharaoh_water",
        "food_name": "آب فرعون",
        "desc": "عقربی افسانه‌ای با زهر کشنده‌ای که از معابد باستانی می‌آید.",
        "mission": {
            "name": "تولید سم",
            "duration_hours": 8,
            "hp_cost_min": 19, "hp_cost_max": 40,
            "success_chance": 0.55,
            "reward_xp": 85,
            "reward_desc": "5000 تا 70000 طلا + 10000 تا 50000 چوب",
        },
    },
    "dragon": {
        "name": "اژدهای نیل",
        "emoji": "🐉",
        "price_gold": 100000,
        "price_wheat": 500000,
        "hp": 2900,
        "food": "dragon_energy",
        "food_name": "انرژی اژدها",
        "desc": "اژدهای باستانی نیل، با نفس آتشین و فلس‌هایی نفیس.",
        "mission": {
            "name": "نابودی 5 کاربر",
            "duration_hours": 10,
            "hp_cost_min": 25, "hp_cost_max": 60,
            "success_chance": 0.50,
            "reward_xp": 100,
            "reward_desc": "50٪ طلا + 30٪ گندم + 20٪ چوب + 10٪ سنگ از 5 کاربر تصادفی",
        },
    },
}

# غذای حیوانات و قیمت‌ها
PET_FOOD_TYPES = {
    "chick":         {"name": "جوجه",         "emoji": "🐣", "price_gold": 0,  "price_wheat": 10},
    "pigeon":        {"name": "کبوتر",        "emoji": "🕊️", "price_gold": 10, "price_wheat": 0},
    "grass":         {"name": "علف",          "emoji": "🌱", "price_gold": 0,  "price_wheat": 20},
    "pharaoh_water": {"name": "آب فرعون",     "emoji": "💧", "price_gold": 15, "price_wheat": 0},
    "dragon_energy": {"name": "انرژی اژدها",  "emoji": "⚡", "price_gold": 20, "price_wheat": 0},
}

# نقل‌قول‌های هر حیوان (5-10 جمله)
PET_QUOTES = {
    "cat": [
        "گربه با آرامش نگاه می‌کند و دمش را تکان می‌دهد.",
        "چشمان طلایی گربه در تاریکی می‌درخشد.",
        "گربه باستت نجوا می‌کند: صبر کلید پیروزی است.",
        "گربه خمیازه می‌کند و دوباره به خواب می‌رود.",
        "گربه با پنجه‌های نرمش بازی می‌کند.",
        "صدای خرخر گربه آرامش می‌بخشد.",
        "گربه می‌گوید: حواس‌ت جمع باشد، موش‌ها_shaطند!",
        "گربه با وقار حرکت می‌کند، شکارچیی واقعی.",
    ],
    "falcon": [
        "شاهین به آسمان خیره می‌شود.",
        "بال‌های شاهین در باد می‌لرزند.",
        "شاهین نجوا می‌کند: از بالا همه چیز دیده می‌شود.",
        "چنگال‌های شاهین آماده شکار است.",
        "شاهین بانگی از سر کشیده می‌کشد.",
        "چشمان شاهین چیزی را از کیلومترها می‌بیند.",
        "شاهین می‌گوید: بالا بمان، پایین نیا!",
    ],
    "camel": [
        "شتر آرام مژده می‌کشد و به راهش ادامه می‌دهد.",
        "کوهان شتر پر از آب و انرژی است.",
        "شتر نجوا می‌کند: صبر بی‌انتها کلید صحراست.",
        "پاهای شتر روی شن‌ها محکم فرود می‌آیند.",
        "شتر لب‌هایش را می‌جوید و به فکر فرو می‌رود.",
        "شتر می‌گوید: راه دور، قدم کوتاه!",
        "شتر با آرامش به افق خیره می‌شود.",
    ],
    "scorpion": [
        "عقرب دمش را بالا می‌گیرد و آماده نبرد است.",
        "زهر عقرب در نور می‌درخشد.",
        "عقرب نجوا می‌کند: یک نیش کافی است.",
        "پنجه‌های عقرب روی سنگ صدا می‌دهد.",
        "عقرب در سایه پنهان می‌شود.",
        "عقرب می‌گوید: کمین کن، سپس بزن!",
        "چنگال‌های عقرب آماده دفاع است.",
    ],
    "dragon": [
        "اژدها نفس عمیق می‌کشد و دود از بینی‌اش بیرون می‌زند.",
        "فلس‌های اژدها در آفتاب می‌درخشند.",
        "اژدها نجوا می‌کند: من فرزند خدایان باستانی‌ام.",
        "بال‌های اژدها سایه‌ای بزرگ می‌اندازند.",
        "چشمان اژدها مانند یاقوت سرخ می‌درخشند.",
        "اژدها غرشی از ته حلقی می‌کشد.",
        "اژدها می‌گوید: با من نجنگ، بگریز!",
        "دم اژدها روی زمین می‌خزد.",
        "اژدها خمیازه‌ای می‌کند و شعله‌ای بیرون می‌زند.",
    ],
}


# ==================== توابع کمکی دیتابیس ====================

async def get_user_pet(db, user_id):
    """دریافت حیوان کاربر"""
    async with db.execute("SELECT * FROM user_pets WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
    if row:
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))
    return None


async def get_pet_food(db, user_id):
    """دریافت موجودی غذای حیوانات کاربر"""
    async with db.execute("SELECT * FROM pet_food WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
    if row:
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))
    return {"chick": 0, "pigeon": 0, "grass": 0, "pharaoh_water": 0, "dragon_energy": 0}


async def update_pet_food(db, user_id, food_type, amount):
    """به‌روزرسانی موجودی غذای حیوانات"""
    pet_food = await get_pet_food(db, user_id)
    new_amount = pet_food.get(food_type, 0) + amount
    if pet_food.get("user_id"):
        await db.execute(f"UPDATE pet_food SET {food_type} = ? WHERE user_id = ?",
                         (new_amount, user_id))
    else:
        await db.execute(
            f"INSERT INTO pet_food (user_id, {food_type}) VALUES (?, ?)",
            (user_id, new_amount)
        )
    await db.commit()


async def get_today_quote(pet_type, last_quote, last_quote_at):
    """گرفتن نقل‌قول امروز - هر 24 ساعت تغییر می‌کند"""
    now = datetime.now(timezone.utc)
    if last_quote and last_quote_at:
        try:
            last_dt = datetime.fromisoformat(last_quote_at)
            if (now - last_dt) < timedelta(hours=24):
                return last_quote
        except:
            pass
    quotes = PET_QUOTES.get(pet_type, ["..."])
    return random.choice(quotes)


# V115: progress_bar حذف شد - از progress_bar_unified استفاده می‌شه


# ==================== توابع منو ====================

async def cmd_pets_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی اصلی حیوانات"""
    try:
        user = update.effective_user
        db = await get_db()
        await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        # بررسی سطح
        from db import get_player_level_safe
        u = await get_user(db, user.id)
        player_level = get_player_level_safe(u, user.id)
        if player_level < 3:
            await db.close()
            await respond(update, ctx,
                f"🔒 <b>قفل شده!</b>\n\n"
                f"برای دسترسی به حیوانات باید به سطح <b>{to_persian_num(3)}</b> برسی!\n"
                f"سطح فعلی شما: <b>{to_persian_num(player_level)}</b>",
                back_button("advanced_menu"))
            return
        pet = await get_user_pet(db, user.id)
        await db.close()
        if not pet:
            # حیوان ندارد - نمایش فروشگاه
            await respond(update, ctx,
                "🐾 <b>حیوانات</b>\n\n"
                "😻 شما هنوز حیوانی ندارید!\n"
                "🛒 برای خرید حیوان، از فروشگاه حیوانات استفاده کن.\n\n"
                "💡 حیوانات می‌تونن برات ماموریت انجام بدن و پاداش بگیرن!",
                KB([
                    [IKB("🛒 فروشگاه حیوانات", "shop_pets", COLOR_GREEN)],
                    [IKB("🔙", "advanced_menu", COLOR_BLUE)],
                ]))
            return
        # حیوان دارد - نمایش وضعیت
        pet_info = PET_TYPES.get(pet["pet_type"])
        if not pet_info:
            await respond(update, ctx, "❌ خطا: حیوان نامعتبر!", back_button("advanced_menu"))
            return
        # محاسبه وضعیت ماموریت
        status_text = "😴 در حال استراحت"
        mission_progress = ""
        if pet["status"] == "mission" and pet["mission_end"]:
            try:
                end_dt = datetime.fromisoformat(pet["mission_end"])
                now = datetime.now(timezone.utc)
                if now < end_dt:
                    total_duration = pet.get("mission_duration_hours", 1) * 3600
                    elapsed = (now - datetime.fromisoformat(pet.get("mission_start", now.isoformat()))).total_seconds()
                    progress = min(100, int((elapsed / total_duration) * 100))
                    remaining = end_dt - now
                    hours_left = int(remaining.total_seconds() // 3600)
                    mins_left = int((remaining.total_seconds() % 3600) // 60)
                    status_text = f"🎯 در حال ماموریت: {pet_info['mission']['name']}"
                    mission_progress = (
                        f"\n📊 پیشرفت: {to_persian_num(progress)}٪\n"
                        f"⏰ زمان باقی‌مانده: {to_persian_num(hours_left)} ساعت و {to_persian_num(mins_left)} دقیقه"
                    )
                else:
                    # ماموریت تموم شده - محاسبه نتیجه
                    status_text = "✅ ماموریت تمام شد! نتیجه آماده است."
                    mission_progress = "\n💡 برای دیدن نتیجه، دکمه «ماموریت» رو بزن!"
            except:
                status_text = "🎯 در حال ماموریت"
        # نقل‌قول امروز
        quote = await get_today_quote(pet["pet_type"], pet.get("last_quote"), pet.get("last_quote_at"))
        # نوار HP
        hp_bar = progress_bar_unified(pet["hp"], pet["max_hp"])
        hp_percent = int((pet["hp"] / pet["max_hp"]) * 100) if pet["max_hp"] > 0 else 0
        text = (
            f"{pet_info['emoji']} <b>{pet_info['name']}</b>\n\n"
            f"📝 <i>{pet_info['desc']}</i>\n\n"
            f"❤ <b>HP:</b> <code>{to_persian_num(pet['hp'])}/{to_persian_num(pet['max_hp'])}</code>\n"
            f"   {hp_bar}\n\n"
            f"📊 <b>وضعیت:</b> {status_text}{mission_progress}\n\n"
            f"🍽️ <b>غذا:</b> {pet_info['food_name']}\n\n"
            f"💬 <i>«{esc(quote)}»</i>\n"
        )
        # دکمه‌ها - V106: شبکه 2×2
        kb_rows = []
        if pet["status"] == "rest":
            if pet["hp"] >= 20:
                mission_btn = IKB("🎯 ماموریت", "pet_mission_start", COLOR_GREEN)
            else:
                mission_btn = IKB("⚠️ غذا بخر", "shop_pet_food", COLOR_YELLOW)
        else:
            mission_btn = IKB("🔄 بررسی ماموریت", "pet_mission_check", COLOR_BLUE)
        feed_btn = IKB("🍖 غذا دادن", "pet_feed_menu", COLOR_GREEN)
        shop_btn = IKB("🛒 فروشگاه غذا", "shop_pet_food", COLOR_GREEN)
        release_btn = IKB("❌ ولش کن", "pet_release_confirm", COLOR_RED)
        back_btn = IKB("🔙", "advanced_menu", COLOR_BLUE)
        # ردیف 1: ماموریت + غذا دادن
        kb_rows.append([mission_btn, feed_btn])
        # ردیف 2: فروشگاه غذا + ولش کن
        kb_rows.append([shop_btn, release_btn])
        # ردیف 3: برگشت (تکی)
        kb_rows.append([back_btn])
        await respond(update, ctx, text, KB(kb_rows))
    except Exception as e:
        logger.error(f"cmd_pets_menu error: {e}", exc_info=True)


async def pet_feed_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی غذا دادن به حیوان"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        pet = await get_user_pet(db, user_id)
        pet_food = await get_pet_food(db, user_id)
        await db.close()
        if not pet:
            await q.answer("حیوانی نداری!", show_alert=True)
            return
        pet_info = PET_TYPES.get(pet["pet_type"])
        if not pet_info:
            await q.answer("حیوان نامعتبر!", show_alert=True)
            return
        food_key = pet_info["food"]
        food_info = PET_FOOD_TYPES.get(food_key)
        current_amount = pet_food.get(food_key, 0)
        text = (
            f"🍖 <b>غذا دادن به {pet_info['name']}</b>\n\n"
            f"🍽️ غذا: {food_info['emoji']} {food_info['name']}\n"
            f"📦 موجودی شما: <code>{to_persian_num(current_amount)}</code>\n"
            f"❤ HP فعلی: <code>{to_persian_num(pet['hp'])}/{to_persian_num(pet['max_hp'])}</code>\n\n"
            f"💡 با 1 واحد غذا، HP حیوان به‌طور کامل پر می‌شه!"
        )
        if current_amount > 0:
            kb = KB([
                [IKB(f"✅ غذا بده ({food_info['emoji']} 1 عدد)", "pet_feed_do", COLOR_GREEN)],
                [IKB("🛒 خرید غذا", "shop_pet_food", COLOR_GREEN)],
                [IKB("🔙", "pets_menu", COLOR_BLUE)],
            ])
        else:
            kb = KB([
                [IKB("🛒 خرید غذا", "shop_pet_food", COLOR_GREEN)],
                [IKB("🔙", "pets_menu", COLOR_BLUE)],
            ])
        await safe_edit_or_reply(q, text, kb)
    except Exception as e:
        logger.error(f"pet_feed_menu error: {e}", exc_info=True)


async def pet_feed_do(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """غذا دادن به حیوان"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        pet = await get_user_pet(db, user_id)
        if not pet:
            await q.answer("حیوانی نداری!", show_alert=True)
            await db.close()
            return
        pet_info = PET_TYPES.get(pet["pet_type"])
        if not pet_info:
            await q.answer("حیوان نامعتبر!", show_alert=True)
            await db.close()
            return
        food_key = pet_info["food"]
        pet_food = await get_pet_food(db, user_id)
        current_amount = pet_food.get(food_key, 0)
        # V124-FIX: قبلاً موقع ماموریت هم میشد غذا داد و HP پر می‌شد؛ یعنی هزینه‌ی
        # HP ماموریت عملاً صفر میشد (اکسپلویت)! الان تا آخر ماموریت غذا دادن بسته است.
        if pet.get("status") == "mission":
            await q.answer("🚫 حیوانت در حال ماموریته! اول منتظر برگشتنش بمون.", show_alert=True)
            await db.close()
            return
        if current_amount <= 0:
            await q.answer("غذا کافی نداری!", show_alert=True)
            await db.close()
            return
        # مصرف غذا و پر کردن HP
        await update_pet_food(db, user_id, food_key, -1)
        await db.execute(
            "UPDATE user_pets SET hp = max_hp, last_fed = ? WHERE user_id = ?",
            (datetime.now(timezone.utc).isoformat(), user_id)
        )
        await db.commit()
        await db.close()
        await q.answer("✅ حیوان غذا خورد! HP پر شد!", show_alert=False)
        # برگشت به منوی حیوانات
        update.callback_query = q  # برای پاسخ به respond
        await cmd_pets_menu(update, ctx)
    except Exception as e:
        logger.error(f"pet_feed_do error: {e}", exc_info=True)


async def pet_mission_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """شروع ماموریت حیوان"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        pet = await get_user_pet(db, user_id)
        u = await get_user(db, user_id)
        if not pet:
            await q.answer("حیوانی نداری!", show_alert=True)
            await db.close()
            return
        if pet["status"] == "mission":
            await q.answer("حیوان در حال ماموریت است!", show_alert=True)
            await db.close()
            return
        if pet["hp"] < 20:
            await q.answer("HP حیوان کم است! اول غذا بده!", show_alert=True)
            await db.close()
            return
        pet_info = PET_TYPES.get(pet["pet_type"])
        if not pet_info:
            await q.answer("حیوان نامعتبر!", show_alert=True)
            await db.close()
            return
        # بررسی کوچ‌دان (به جز ادمین)
        is_admin = (user_id == ADMIN_ID) or (u and u.get("is_admin"))
        mission = pet_info["mission"]
        now = datetime.now(timezone.utc)
        # بررسی آخرین ماموریت (کوچ‌دان 1 ساعت برای ادمین، در غیر این صورت duration)
        if not is_admin and pet.get("last_mission_end"):
            try:
                last_end = datetime.fromisoformat(pet["last_mission_end"])
                cooldown = timedelta(hours=mission["duration_hours"])
                if now - last_end < cooldown:
                    remaining = cooldown - (now - last_end)
                    hours = int(remaining.total_seconds() // 3600)
                    mins = int((remaining.total_seconds() % 3600) // 60)
                    await q.answer(
                        f"⏰ کوچ‌دان! {to_persian_num(hours)} ساعت و {to_persian_num(mins)} دقیقه دیگه!",
                        show_alert=True
                    )
                    await db.close()
                    return
            except:
                pass
        # شروع ماموریت
        mission_end = now + timedelta(hours=mission["duration_hours"])
        await db.execute(
            "UPDATE user_pets SET status = 'mission', mission_id = ?, mission_end = ?, "
            "mission_start = ?, mission_duration_hours = ? WHERE user_id = ?",
            (mission["name"], mission_end.isoformat(), now.isoformat(),
             mission["duration_hours"], user_id)
        )
        await db.commit()
        await db.close()
        await q.answer(f"🎯 ماموریت شروع شد: {mission['name']}!", show_alert=False)
        # برگشت به منوی حیوانات
        await cmd_pets_menu(update, ctx)
    except Exception as e:
        logger.error(f"pet_mission_start error: {e}", exc_info=True)


async def pet_mission_check(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """بررسی نتیجه ماموریت"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        pet = await get_user_pet(db, user_id)
        if not pet:
            await q.answer("حیوانی نداری!", show_alert=True)
            await db.close()
            return
        if pet["status"] != "mission":
            await q.answer("حیوان در ماموریت نیست!", show_alert=True)
            await db.close()
            return
        # بررسی اتمام ماموریت
        now = datetime.now(timezone.utc)
        try:
            end_dt = datetime.fromisoformat(pet["mission_end"])
        except:
            await q.answer("خطا در زمان ماموریت!", show_alert=True)
            await db.close()
            return
        if now < end_dt:
            remaining = end_dt - now
            hours = int(remaining.total_seconds() // 3600)
            mins = int((remaining.total_seconds() % 3600) // 60)
            await q.answer(
                f"⏰ هنوز تموم نشده! {to_persian_num(hours)} ساعت و {to_persian_num(mins)} دقیقه",
                show_alert=True
            )
            await db.close()
            return
        # ماموریت تمام شده - محاسبه نتیجه
        pet_info = PET_TYPES.get(pet["pet_type"])
        mission = pet_info["mission"]
        # مصرف HP
        hp_cost = random.randint(mission["hp_cost_min"], mission["hp_cost_max"])
        new_hp = max(0, pet["hp"] - hp_cost)
        success = random.random() < mission["success_chance"]
        reward_text = ""
        if success:
            # پاداش
            u = await get_user(db, user_id)
            if pet["pet_type"] == "cat":
                reward_gold = random.randint(500, 5000)
                await update_user(db, user_id, gold=u["gold"] + reward_gold)
                reward_text = f"💰 +{to_persian_num(reward_gold)} طلا"
            elif pet["pet_type"] == "falcon":
                # افشای آیدی مخفی یک کاربر تصادفی
                # V124-FIX: ادمین/مسدود/فریزشده از قربانی‌های جاسوسی حذف شدن
                from config import ADMIN_ID as _ADMIN
                async with db.execute(
                    "SELECT user_id, first_name, hidden_id FROM users WHERE user_id != ? AND user_id != ? "
                    "AND hidden_id IS NOT NULL AND is_blocked = 0 AND is_frozen = 0 ORDER BY RANDOM() LIMIT 1",
                    (user_id, _ADMIN)
                ) as cur:
                    target = await cur.fetchone()
                if target:
                    reward_text = (
                        f"🕵️ آیدی مخفی کاربر پیدا شد!\n"
                        f"👤 نام: {esc(target['first_name'])}\n"
                        f"🆔 آیدی عددی: <code>{target['user_id']}</code>\n"
                        f"🤫 آیدی مخفی: <code>{target['hidden_id']}</code>"
                    )
                else:
                    reward_text = "🤔 هیچ کاربری پیدا نشد!"
            elif pet["pet_type"] == "camel":
                reward_wheat = random.randint(1000, 10000)
                reward_gold = random.randint(200, 2000)
                await update_user(db, user_id, wheat=u["wheat"] + reward_wheat, gold=u["gold"] + reward_gold)
                reward_text = f"🌾 +{to_persian_num(reward_wheat)} گندم\n💰 +{to_persian_num(reward_gold)} طلا"
            elif pet["pet_type"] == "scorpion":
                reward_gold = random.randint(5000, 70000)
                reward_wood = random.randint(10000, 50000)
                await update_user(db, user_id, gold=u["gold"] + reward_gold, wood=u["wood"] + reward_wood)
                reward_text = f"💰 +{to_persian_num(reward_gold)} طلا\n🪵 +{to_persian_num(reward_wood)} چوب"
            elif pet["pet_type"] == "dragon":
                # نابودی 5 کاربر تصادفی
                async with db.execute(
                    "SELECT user_id, gold, wheat, wood, stone FROM users WHERE user_id != ? AND user_id != ? "
                    "AND is_blocked = 0 ORDER BY RANDOM() LIMIT 5",
                    (user_id, __import__("config").ADMIN_ID)
                ) as cur:
                    victims = await cur.fetchall()
                total_gold = total_wheat = total_wood = total_stone = 0
                for v in victims:
                    gold_taken = int(v["gold"] * 0.5)
                    wheat_taken = int(v["wheat"] * 0.3)
                    wood_taken = int(v["wood"] * 0.2)
                    stone_taken = int(v["stone"] * 0.1)
                    await db.execute(
                        "UPDATE users SET gold = MAX(0, gold - ?), wheat = MAX(0, wheat - ?), "
                        "wood = MAX(0, wood - ?), stone = MAX(0, stone - ?) WHERE user_id = ?",
                        (gold_taken, wheat_taken, wood_taken, stone_taken, v["user_id"])
                    )
                    total_gold += gold_taken
                    total_wheat += wheat_taken
                    total_wood += wood_taken
                    total_stone += stone_taken
                u = await get_user(db, user_id)
                await update_user(db, user_id,
                    gold=u["gold"] + total_gold,
                    wheat=u["wheat"] + total_wheat,
                    wood=u["wood"] + total_wood,
                    stone=u["stone"] + total_stone)
                reward_text = (
                    f"💀 5 کاربر نابود شدند!\n"
                    f"💰 +{to_persian_num(total_gold)} طلا\n"
                    f"🌾 +{to_persian_num(total_wheat)} گندم\n"
                    f"🪵 +{to_persian_num(total_wood)} چوب\n"
                    f"🪨 +{to_persian_num(total_stone)} سنگ"
                )
            # پاداش XP
            new_level, leveled_up, levels_gained = await add_player_xp(db, user_id, mission["reward_xp"])
            reward_text += f"\n⭐ +{to_persian_num(mission['reward_xp'])} XP"
        else:
            reward_text = "❌ ماموریت ناموفق بود! دفعه بعد شانست بهتره."
        # به‌روزرسانی حیوان
        await db.execute(
            "UPDATE user_pets SET status = 'rest', hp = ?, mission_id = NULL, mission_end = NULL, "
            "last_mission_end = ? WHERE user_id = ?",
            (new_hp, now.isoformat(), user_id)
        )
        # به‌روزرسانی نقل‌قول
        new_quote = random.choice(PET_QUOTES.get(pet["pet_type"], ["..."]))
        await db.execute(
            "UPDATE user_pets SET last_quote = ?, last_quote_at = ? WHERE user_id = ?",
            (new_quote, now.isoformat(), user_id)
        )
        await db.commit()
        # V124-FIX: حذف حیوانِ مرده باید قبل از close انجام بشه؛ قبلاً DELETE بعد از
        # db.close() اجرا می‌شد، exception میداد و بی‌صدا خورده می‌شد => حیوانات مرده هرگز پاک نمیشدن!
        pet_died = False
        if new_hp <= 0:
            await db.execute("DELETE FROM user_pets WHERE user_id = ?", (user_id,))
            pet_died = True
        await db.close()
        # پیام نتیجه
        result_text = (
            f"{pet_info['emoji']} <b>نتیجه ماموریت: {mission['name']}</b>\n\n"
            f"📊 موفقیت: {'✅ بله' if success else '❌ خیر'}\n"
            f"💔 HP مصرف شده: {to_persian_num(hp_cost)}\n"
            f"❤ HP باقی‌مانده: {to_persian_num(new_hp)}/{to_persian_num(pet['max_hp'])}\n\n"
            f"🎁 پاداش:\n{reward_text}"
        )
        if pet_died:
            result_text += "\n\n💀 متأسفانه حیوان از HP کم به هلاکت رسید!"
        await q.answer()
        kb = KB([
            [IKB("🔙 برگشت به حیوانات", "pets_menu", COLOR_BLUE)],
        ])
        try:
            await q.edit_message_text(result_text, reply_markup=kb, parse_mode="HTML")
        except:
            await q.message.reply_text(result_text, reply_markup=kb, parse_mode="HTML")
    except Exception as e:
        logger.error(f"pet_mission_check error: {e}", exc_info=True)


async def pet_release_confirm(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """تأیید ول کردن حیوان"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        pet = await get_user_pet(db, user_id)
        await db.close()
        if not pet:
            await q.answer("حیوانی نداری!", show_alert=True)
            return
        pet_info = PET_TYPES.get(pet["pet_type"])
        text = (
            f"❌ <b>ول کردن حیوان</b>\n\n"
            f"آیا مطمئنی که می‌خوای {pet_info['emoji']} <b>{pet_info['name']}</b> رو ول کنی؟\n\n"
            f"⚠️ این عمل قابل بازگشت نیست!\n"
            f"💔 حیوان برای همیشه از بین می‌رود!"
        )
        kb = KB([
            [IKB("✅ بله، ولش کن", "pet_release_do", COLOR_RED)],
            [IKB("❌ خیر، نگهش دار", "pets_menu", COLOR_GREEN)],
        ])
        await safe_edit_or_reply(q, text, kb)
    except Exception as e:
        logger.error(f"pet_release_confirm error: {e}", exc_info=True)


async def pet_release_do(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """انجام ول کردن حیوان"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        pet = await get_user_pet(db, user_id)
        if not pet:
            await q.answer("حیوانی نداری!", show_alert=True)
            await db.close()
            return
        pet_info = PET_TYPES.get(pet["pet_type"])
        await db.execute("DELETE FROM user_pets WHERE user_id = ?", (user_id,))
        await db.commit()
        await db.close()
        await q.answer("✅ حیوان ول شد!", show_alert=False)
        text = (
            f"👋 {pet_info['emoji']} <b>{pet_info['name']}</b> ول شد!\n\n"
            f"حالا می‌تونی حیوان جدیدی بخرید."
        )
        kb = KB([
            [IKB("🛒 فروشگاه حیوانات", "shop_pets", COLOR_GREEN)],
            [IKB("🔙", "advanced_menu", COLOR_BLUE)],
        ])
        try:
            await q.edit_message_text(text, reply_markup=kb, parse_mode="HTML")
        except:
            await q.message.reply_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception as e:
        logger.error(f"pet_release_do error: {e}", exc_info=True)


# ==================== فروشگاه حیوانات ====================

async def shop_pets_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """فروشگاه حیوانات"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        pet = await get_user_pet(db, user_id)
        await db.close()
        lines = ["🐾 <b>فروشگاه حیوانات</b>\n"]
        kb_rows = []
        for key, info in PET_TYPES.items():
            price_parts = []
            if info["price_gold"] > 0:
                price_parts.append(f"{to_persian_num(info['price_gold'])}🪙")
            if info["price_wheat"] > 0:
                price_parts.append(f"{to_persian_num(info['price_wheat'])}🌾")
            price_text = " + ".join(price_parts)
            # خلاصه توضیح
            short_desc = info["desc"][:40] + ("..." if len(info["desc"]) > 40 else "")
            lines.append(f"{info['emoji']} <b>{info['name']}</b> - {price_text}")
            lines.append(f"   <i>{short_desc}</i>\n")
            if pet:
                # حیوان دارد - اگه همون حیوان رو داره، نشان بده؛ در غیر این صورت غیرفعال
                if pet["pet_type"] == key:
                    kb_rows.append([IKB(
                        f"{info['emoji']} {info['name']} ✅ (حیوان فعلی شما)",
                        "pet_already_owned", COLOR_GREEN
                    )])
                else:
                    kb_rows.append([IKB(
                        f"{info['emoji']} {info['name']} (اول حیوانت رو ول کن)",
                        "pet_swap_blocked", COLOR_RED
                    )])
            else:
                kb_rows.append([IKB(
                    f"{info['emoji']} {info['name']} - {price_text}",
                    f"pet_buy_{key}", COLOR_GREEN
                )])
        if pet:
            pet_info_current = PET_TYPES.get(pet["pet_type"], {})
            lines.append(
                f"⚠️ شما حیوان دارید: {pet_info_current.get('emoji', '🐾')} <b>{pet_info_current.get('name', 'نامشخص')}</b>\n"
                f"💡 برای خرید حیوان جدید، اول حیوان فعلی رو از منوی حیوانات ول کن!"
            )
        kb_rows.append([IKB("🔙", "shop_menu", COLOR_BLUE)])
        await safe_edit_or_reply(q, "\n".join(lines), KB(kb_rows))
    except Exception as e:
        logger.error(f"shop_pets_menu error: {e}", exc_info=True)


async def pet_buy(update: Update, ctx: ContextTypes.DEFAULT_TYPE, pet_type: str):
    """خرید حیوان"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        pet_info = PET_TYPES.get(pet_type)
        if not pet_info:
            await q.answer("حیوان نامعتبر!", show_alert=True)
            return
        db = await get_db()
        # بررسی حیوان موجود
        existing = await get_user_pet(db, user_id)
        if existing:
            await q.answer("شما حیوان دارید! اول حیوان فعلی رو ول کن!", show_alert=True)
            await db.close()
            return
        u = await get_user(db, user_id)
        # بررسی منابع
        if u["gold"] < pet_info["price_gold"] or u["wheat"] < pet_info["price_wheat"]:
            await q.answer("منابع کافی نیست!", show_alert=True)
            await db.close()
            return
        # کسر منابع
        await update_user(db, user_id,
            gold=u["gold"] - pet_info["price_gold"],
            wheat=u["wheat"] - pet_info["price_wheat"])
        # ثبت حیوان
        now = datetime.now(timezone.utc).isoformat()
        await db.execute(
            "INSERT INTO user_pets (user_id, pet_type, hp, max_hp, status, acquired_at, last_fed) "
            "VALUES (?, ?, ?, ?, 'rest', ?, ?)",
            (user_id, pet_type, pet_info["hp"], pet_info["hp"], now, now)
        )
        await db.commit()
        await db.close()
        await q.answer(f"🎉 {pet_info['name']} خریداری شد!", show_alert=False)
        # نمایش منوی حیوان
        await cmd_pets_menu(update, ctx)
    except Exception as e:
        logger.error(f"pet_buy error: {e}", exc_info=True)


# ==================== فروشگاه غذای حیوانات ====================

async def shop_pet_food_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """فروشگاه غذای حیوانات"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        pet_food = await get_pet_food(db, user_id)
        await db.close()
        lines = ["🥩 <b>فروشگاه غذای حیوانات</b>\n"]
        kb_rows = []
        for key, info in PET_FOOD_TYPES.items():
            price_parts = []
            if info["price_gold"] > 0:
                price_parts.append(f"{to_persian_num(info['price_gold'])}🪙")
            if info["price_wheat"] > 0:
                price_parts.append(f"{to_persian_num(info['price_wheat'])}🌾")
            price_text = " + ".join(price_parts) if price_parts else "رایگان"
            current = pet_food.get(key, 0)
            lines.append(f"{info['emoji']} <b>{info['name']}</b> - {price_text}")
            lines.append(f"   📦 موجودی شما: <code>{to_persian_num(current)}</code>\n")
            kb_rows.append([IKB(
                f"{info['emoji']} خرید {info['name']} ({price_text})",
                f"pet_food_buy_{key}", COLOR_GREEN
            )])
        kb_rows.append([IKB("🔙", "shop_menu", COLOR_BLUE)])
        await safe_edit_or_reply(q, "\n".join(lines), KB(kb_rows))
    except Exception as e:
        logger.error(f"shop_pet_food_menu error: {e}", exc_info=True)


async def pet_food_buy(update: Update, ctx: ContextTypes.DEFAULT_TYPE, food_type: str):
    """خرید غذای حیوانات"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        food_info = PET_FOOD_TYPES.get(food_type)
        if not food_info:
            await q.answer("غذای نامعتبر!", show_alert=True)
            return
        db = await get_db()
        u = await get_user(db, user_id)
        # بررسی منابع
        if u["gold"] < food_info["price_gold"] or u["wheat"] < food_info["price_wheat"]:
            await q.answer("منابع کافی نیست!", show_alert=True)
            await db.close()
            return
        # کسر منابع
        await update_user(db, user_id,
            gold=u["gold"] - food_info["price_gold"],
            wheat=u["wheat"] - food_info["price_wheat"])
        # افزودن غذا
        await update_pet_food(db, user_id, food_type, 1)
        await db.close()
        price_text = ""
        if food_info["price_gold"] > 0:
            price_text += f"{to_persian_num(food_info['price_gold'])}🪙"
        if food_info["price_wheat"] > 0:
            price_text += f" + {to_persian_num(food_info['price_wheat'])}🌾"
        await q.answer(f"✅ 1 عدد {food_info['name']} خریداری شد! ({price_text})", show_alert=False)
        # برگشت به فروشگاه غذا
        await shop_pet_food_menu(update, ctx)
    except Exception as e:
        logger.error(f"pet_food_buy error: {e}", exc_info=True)


# ==================== تیک خودکار مصرف HP ====================

async def pet_hp_tick(ctx):
    """هر ساعت - بررسی HP حیوانات در ماموریت و خودکار غذا دادن"""
    try:
        db = await get_db()
        async with db.execute(
            "SELECT user_id, pet_type, hp, max_hp, status FROM user_pets WHERE status = 'mission'"
        ) as cur:
            pets = [dict(zip([d[0] for d in cur.description], r)) for r in await cur.fetchall()]
        now = datetime.now(timezone.utc)
        for pet in pets:
            try:
                # اگر HP کمتر از 20 شد، خودکار غذا بده
                if pet["hp"] < 20 and pet["max_hp"] > 20:
                    pet_info = PET_TYPES.get(pet["pet_type"])
                    food_key = pet_info["food"]
                    pet_food = await get_pet_food(db, pet["user_id"])
                    # V124-FIX: هزینه‌ی HP ماموریت فقط آخر کار کسر میشه؛ پس غذا دادن
                    # وسط ماموریت عملاً هزینه رو خنثی می‌کرد (اکسپلویت). الان حیوانِ
                    # در حال ماموریت فقط اخطار گرسنگی میگیره و بعد از برگشت غذا میخوره.
                    if pet.get("status") == "mission":
                        try:
                            await ctx.bot.send_message(pet["user_id"],
                                f"⚠️ <b>حیوانت گرسنه است!</b>\n\n"
                                f"{pet_info['emoji']} HP به {to_persian_num(pet['hp'])} رسیده؛ تا برگشت از ماموریت غذا دادن غیرفعاله!\n"
                                f"🛒 برای بعدش غذاش رو آماده کن: فروشگاه ← مواد غذایی حیوانات",
                                parse_mode="HTML")
                        except:
                            pass
                    elif pet_food.get(food_key, 0) > 0:
                        await update_pet_food(db, pet["user_id"], food_key, -1)
                        await db.execute(
                            "UPDATE user_pets SET hp = max_hp, last_fed = ? WHERE user_id = ?",
                            (now.isoformat(), pet["user_id"])
                        )
                        await db.commit()
                        # اطلاع به کاربر
                        try:
                            await ctx.bot.send_message(pet["user_id"],
                                f"🍽️ <b>غذا خودکار!</b>\n\n"
                                f"{pet_info['emoji']} حیوانت گرسنه شد و خودکار غذا خورد!\n"
                                f"❤ HP پر شد: <code>{to_persian_num(pet['max_hp'])}/{to_persian_num(pet['max_hp'])}</code>",
                                parse_mode="HTML")
                        except:
                            pass
                    else:
                        # غذا ندارد - اطلاع به کاربر
                        try:
                            await ctx.bot.send_message(pet["user_id"],
                                f"⚠️ <b>حیوانت گرسنه است!</b>\n\n"
                                f"{pet_info['emoji']} HP حیوان به {to_persian_num(pet['hp'])} رسید!\n"
                                f"🛒 سریع غذا بخر: فروشگاه ← مواد غذایی حیوانات",
                                parse_mode="HTML")
                        except:
                            pass
            except Exception as e:
                logger.error(f"pet_hp_tick user {pet['user_id']}: {e}")
        await db.close()
    except Exception as e:
        logger.error(f"pet_hp_tick error: {e}", exc_info=True)
