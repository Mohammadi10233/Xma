"""
لشکر فرعون - حمله با ارتش به کاربران در پیوی
دستور: /attack to <id>
فرایند:
  ثانیه 0: استیکر حمله
  ثانیه 1: اعلام حمله به پیوی مدافع با لشکرها
  ثانیه 10: «جنگ شروع شد...»
  ثانیه 20: «جنگ در حال تشدید هست...»
  ثانیه 30: «جنگ در حال اتمام...»
  ثانیه 40: پایان جنگ و ارسال نتایج به هر دو طرف
"""
import logging, asyncio, random
from datetime import datetime, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import (get_user, ensure_user, update_user, get_db, get_army_units, set_army_unit_count,
                add_army_units, ARMY_UNIT_INFO, ARMY_PRICES, army_total_power)
from utils.keyboards import army_menu_kb, back_button
from utils.helpers import (touch_user, to_persian_num, esc, is_jailed, is_frozen, format_big,
                            get_attack_shield_status)
from config import ADMIN_ID
from handlers.common import respond

logger = logging.getLogger(__name__)

# استیکرهای لشکر
STICKER_ATTACK = "CAACAgQAAxUAAWpRBskKpWQLvwcXCZgv2ZFmEBVKAAKSHgACSVyJUmuIeKtA6-4aPAQ"
STICKER_ATTACK_WIN = "CAACAgQAAxUAAWpRBslh8Udio-Z98hvEMb3Ray2bAAIcIAACcNCBUpYds7ZWYnatPAQ"
STICKER_ATTACK_LOSE = "CAACAgQAAxUAAWpRBsmuqYsvMCfCwaO8Vtt7STTaAAKFLgACTCOJUkQLwAP9RT9GPAQ"


async def army_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی لشکر"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        units = await get_army_units(db, user.id)
        await db.close()
        power = army_total_power(units)
        lines = ["🏰 <b>لشکر فرعون</b> 🏰\n"]
        if not units:
            lines.append("📭 هنوز هیچ سربازی نداری!")
            lines.append("🛒 از فروشگاه → لشکر، سرباز و گرگ و کاهن و فیل بخر.")
        else:
            lines.append("📋 <b>سپاه شما:</b>")
            for utype in ["soldier", "priest", "elephant", "wolf"]:
                info = ARMY_UNIT_INFO.get(utype)
                cnt = units.get(utype, 0)
                if cnt > 0:
                    # نام شامل ایموجی هست، پس فقط نام رو نشون بده
                    lines.append(f"   {info['name']}: <b>{to_persian_num(cnt)}</b>")
            lines.append(f"\n⚔️ <b>قدرت کل لشکر:</b> <code>{to_persian_num(power)}</code>")
        lines.append("\n💡 <b>راهنما:</b>")
        lines.append("• برای حمله: <code>/attack to &lt;آیدی عددی&gt;</code>")
        lines.append("• حمله فقط به پیوی انجام میشه")
        lines.append("• مدافع نباید سپر حمله‌ای داشته باشه")
        await respond(update, ctx, "\n".join(lines), army_menu_kb(), is_important=True)
    except Exception as e:
        logger.error(f"army_menu_callback error: {e}", exc_info=True)


async def army_view_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """مشاهده لشکر"""
    await army_menu_callback(update, ctx)


async def army_attack_help_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """راهنمای حمله"""
    text = (
        "⚔️ <b>راهنمای حمله با لشکر</b> ⚔️\n\n"
        "📌 <b>دستور:</b> <code>/attack to &lt;آیدی عددی&gt;</code>\n"
        "مثال: <code>/attack to 123456789</code>\n\n"
        "🎯 <b>قوانین:</b>\n"
        "• حمله فقط در پیوی انجام میشه\n"
        "• مدافع نباید سپر طلایی/نقره‌ای/الماسی داشته باشه\n"
        # V124-FIX: تبلیغ «uses» (سرباز بعد از یک حمله میمیره) هیچوقت پیاده نشده بود؛ حذف شد
        "• هر نبرد تلفاتی روی هر دو طرف داره (کاهن‌ها نصف تلفات میگیرن)\n"
        "• اگه لشکر مدافع قوی‌تر باشه، شما شکست می‌خوری و 15-30٪ سرباز/گرگ از دست میدی ولی منابعت نمیاد\n\n"
        "🏰 <b>غارت = سود 3-9٪ ارزش واحدهای مهاجم از دارایی مدافع:</b>\n"
        "(محدود به موجودی واقعی قربانی؛ هیچ عدد ثابت جادویی وجود نداره)\n"
        "• ارزش طلايی: 🐘 فیل 700 > 📿 کاهن 100 > ⚔️ سرباز 20 > 🐺 گرگ 10\n"
    )
    await respond(update, ctx, text, army_menu_kb(), is_important=True)


async def cmd_attack(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دستور /attack to <id> - حمله با لشکر به پیوی کاربر"""
    try:
        user = update.effective_user
        chat = update.effective_chat

        from utils.helpers import send_typing_action, send_command_sticker
        await send_typing_action(update, ctx)

        # پارس کردن دستور
        text = (update.message.text or "").strip()
        parts = text.split()
        # /attack to <id>
        if len(parts) < 3 or parts[1].lower() != "to":
            await update.message.reply_text(
                "⚠️ <b>فرمت نادرست!</b>\n\n"
                "📌 نمونه صحیح: <code>/attack to 123456789</code>\n"
                "🎯 باید آیدی عددی کاربر را وارد کنی.",
                parse_mode="HTML"
            )
            return
        try:
            target_id = int(parts[2])
        except ValueError:
            await update.message.reply_text(
                "⚠️ <b>آیدی باید عدد باشد!</b>\n\n"
                "📌 نمونه: <code>/attack to 123456789</code>",
                parse_mode="HTML"
            )
            return

        # ═══ V209 (فرمان مالک): دروازهٔ 🌉 پلِ نیل — تحریم + عوارض ═══
        try:
            from miniapp.webapi import bridge_war_gate
            _bg = bridge_war_gate(user.id)
            if _bg.get("blocked"):
                await update.message.reply_text(
                    f"🌉 <b>عبور ممنوع!</b>\n{_bg.get('reason', 'پلِ نیل به روی تو بسته است.')}",
                    parse_mode="HTML")
                return
            if _bg.get("toll"):
                try:
                    from utils.helpers import to_persian_num
                    await update.message.reply_text(
                        f"⚖️ عوارضِ عبور از 🌉 پلِ نیل: <b>{to_persian_num(_bg['toll'])} طلا</b> به فرمانروای پل پرداخت شد.",
                        parse_mode="HTML")
                except Exception:
                    pass
        except Exception as _be:
            logger.warning(f"bridge gate error (ادامه بدونِ دروازه): {_be}")

        # ارسال استیکر حمله اول
        try:
            sticker_msg = await update.message.reply_sticker(STICKER_ATTACK)
        except Exception as e:
            logger.warning(f"sticker send failed: {e}")
            sticker_msg = None

        # بررسی‌های اولیه
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        # جلوگیری از حمله به خود
        if target_id == user.id:
            await db.close()
            await update.message.reply_text("🤣 نمی‌تونی به خودت حمله کنی!", parse_mode="HTML")
            return
        # بررسی زندان/فریز
        if user.id != ADMIN_ID:
            if is_jailed(u):
                await db.close()
                await update.message.reply_text("⛓️ شما در زندان هستید!", parse_mode="HTML")
                return
            if is_frozen(u):
                await db.close()
                await update.message.reply_text("❄️ حساب شما فریز شده!", parse_mode="HTML")
                return
        # بررسی پیمان عدم حمله
        async with db.execute(
            "SELECT * FROM pacts WHERE (user1_id = ? AND user2_id = ? OR user1_id = ? AND user2_id = ?) AND status = 'active'",
            (user.id, target_id, target_id, user.id)
        ) as cur:
            pact = await cur.fetchone()
        if pact:
            # پیمان شکسته می‌شه
            await db.execute("UPDATE pacts SET status = 'broken' WHERE id = ?", (pact[0],))
            await db.commit()
            # V195 (فرمان مالک): جریمهٔ شکستنِ پیمان 25K تا 100K — سیستم تعیین می‌کند
            from config import PACT_BREAK_FINE_MIN, PACT_BREAK_FINE_MAX
            pact_fine = random.randint(PACT_BREAK_FINE_MIN, PACT_BREAK_FINE_MAX)
            await update_user(db, user.id, gold=max(0, u["gold"] - pact_fine))
            await db.commit()
            await db.close()
            # اعلام به هر دو طرف
            await update.message.reply_text(
                "💔 <b>پیمان شکسته شد!</b>\n"
                "💀 شما به طرف مقابل حمله کردید!\n"
                f"💸 جریمهٔ شکستنِ پیمان: <code>{format_big(pact_fine)}</code> طلا! (سیستم بین 25K تا 100K تعیین کرد)",
                parse_mode="HTML")
            try:
                await ctx.bot.send_message(target_id,
                    f"💔 <b>پیمان شما شکسته شد!</b>\n"
                    f"🦁 {esc(u.get('first_name',''))} به شما حمله کرد!\n"
                    f"💸 1000 طلا از شما کسر شد!",
                    parse_mode="HTML")
            except:
                pass
            return
        # بررسی هدف
        target = await get_user(db, target_id)
        if not target:
            await db.close()
            await update.message.reply_text(
                f"❌ کاربر با آیدی <code>{to_persian_num(target_id)}</code> یافت نشد!",
                parse_mode="HTML"
            )
            return
        # بررسی سپر حمله‌ای مدافع
        a_active, a_name, a_hours, _ = get_attack_shield_status(target)
        if a_active:
            await db.close()
            await update.message.reply_text(
                f"🛡️ مدافع سپر حمله‌ای <b>{esc(a_name)}</b> فعال دارد ({to_persian_num(a_hours)} ساعت باقی‌مانده)!\n"
                f"نمی‌توانید به او حمله کنید!",
                parse_mode="HTML"
            )
            return
        # بررسی لشکر مهاجم
        attacker_units = await get_army_units(db, user.id)
        if not attacker_units or army_total_power(attacker_units) == 0:
            await db.close()
            await update.message.reply_text(
                "🏰 شما هیچ سربازی ندارید!\n🛒 از فروشگاه → لشکر بخرید.",
                parse_mode="HTML"
            )
            return
        # بررسی لشکر مدافع و برج دفاعی مدافع
        defender_units = await get_army_units(db, target_id)
        from db import get_defense_tower, defense_total_power, DEFENSE_PARTS
        defender_tower = await get_defense_tower(db, target_id)
        await db.close()
        attacker_power = army_total_power(attacker_units)
        defender_army_power = army_total_power(defender_units)
        # V205: رویدادِ ماه — قدرتِ نبردِ زیرِ سطحِ ۱۰
        try:
            from handlers.events import event_power_mult
            attacker_power = int(attacker_power * event_power_mult(u.get("player_level") or 1))
            defender_army_power = int(defender_army_power * event_power_mult(target.get("player_level") or 1))
        except Exception:
            pass
        defender_tower_power = defense_total_power(defender_tower)
        # قدرت کل مدافع = برج دفاعی + لشکر
        # مهاجم باید اول برج دفاعی رو شکست بده، بعد به لشکر برسه
        defender_total_power = defender_tower_power + defender_army_power

        # شروع فرایند حمله - ارسال به پیوی مدافع
        attacker_name = esc(u.get("first_name") or str(user.id))
        defender_name = esc(target.get("first_name") or str(target_id))
        # لیست لشکر مهاجم برای نمایش
        attacker_units_text = "\n".join([
            f"   {ARMY_UNIT_INFO[utype]['name']}: {to_persian_num(cnt)}"
            for utype, cnt in attacker_units.items() if cnt > 0
        ]) or "   (خالی)"
        # ارسال به پیوی مدافع (ثانیه 1)
        defender_msg = (
            f"⚔️ <b>هشدار حمله!</b> ⚔️\n\n"
            f"🦁 مهاجم: <b>{attacker_name}</b>\n"
            f"🆔 آیدی مهاجم: <code>{to_persian_num(user.id)}</code>\n\n"
            f"🏰 <b>لشکر مهاجم:</b>\n{attacker_units_text}\n\n"
            f"⚔️ قدرت مهاجم: <code>{to_persian_num(attacker_power)}</code>\n"
            f"🛡️ قدرت دفاعی شما (برج): <code>{to_persian_num(defender_tower_power)}</code>\n"
            f"🏰 قدرت لشکر شما: <code>{to_persian_num(defender_army_power)}</code>\n"
            f"💪 قدرت کل شما: <code>{to_persian_num(defender_total_power)}</code>\n\n"
            f"⏳ جنگ در حال شروع است..."
        )
        # V205: تنظیماتِ اعلانِ کاربر — نهیبِ جنگ
        _war_ok = True
        try:
            from handlers.events import user_notif_on
            from db import get_db as _gdb_war
            _d3 = await _gdb_war()
            _war_ok = await user_notif_on(_d3, target_id, "notif_war")
            await _d3.close()
        except Exception:
            _war_ok = True
        if _war_ok:
            try:
                await ctx.bot.send_message(target_id, defender_msg, parse_mode="HTML")
            except Exception as e:
                logger.warning(f"Cannot send to defender {target_id}: {e}")
                await update.message.reply_text(
                    "❌ پیام به مدافع ارسال نشد! شاید ربات را بلاک کرده است.",
                    parse_mode="HTML"
                )
                return

        # پیام به مهاجم
        attacker_msg = (
            f"⚔️ <b>حمله آغاز شد!</b> ⚔️\n\n"
            f"🛡️ هدف: <b>{defender_name}</b>\n"
            f"🆔 آیدی هدف: <code>{to_persian_num(target_id)}</code>\n\n"
            f"⚔️ قدرت شما: <code>{to_persian_num(attacker_power)}</code>\n"
            f"🛡️ قدرت برج دفاعی مدافع: <code>{to_persian_num(defender_tower_power)}</code>\n"
            f"🏰 قدرت لشکر مدافع: <code>{to_persian_num(defender_army_power)}</code>\n"
            f"💪 قدرت کل مدافع: <code>{to_persian_num(defender_total_power)}</code>\n\n"
            f"⏳ جنگ در حال شروع است..."
        )
        progress_msg = await update.message.reply_text(attacker_msg, parse_mode="HTML")

        # زمان‌بندی پیام‌ها
        await asyncio.sleep(10)  # ثانیه 10
        try:
            await ctx.bot.send_message(target_id,
                "⚔️ <b>جنگ شروع شد...</b>\n\n"
                "🏇🏇🏇🏇🏇🤺🤺🤺🤺🤺\n"
                "🏇🏇🏇🏇🏇🤺🤺🤺🤺🤺\n"
                "🏇🏇🏇🏇🏇🤺🤺🤺🤺🤺\n"
                "🏇🏇🏇🏇🏇🤺🤺🤺🤺🤺",
                parse_mode="HTML")
            await progress_msg.edit_text(
                attacker_msg.replace("⏳ جنگ در حال شروع است...",
                    "⚔️ <b>جنگ شروع شد...</b>\n\n🏇🏇🏇🏇🏇🤺🤺🤺🤺🤺\n🏇🏇🏇🏇🏇🤺🤺🤺🤺🤺"),
                parse_mode="HTML"
            )
        except Exception:
            pass

        await asyncio.sleep(10)  # ثانیه 20
        try:
            await ctx.bot.send_message(target_id,
                "🔥 <b>جنگ در حال تشدید هست...</b>\n\n"
                "💥🔥💀⚔️💥🔥💀⚔️💥🔥💀⚔️\n"
                "💀🔥💥⚔️💀🔥💥⚔️💀🔥💥⚔️\n"
                "🔥💀⚔️💥🔥💀⚔️💥🔥💀⚔️💥",
                parse_mode="HTML")
            await progress_msg.edit_text(
                attacker_msg.replace("⏳ جنگ در حال شروع است...",
                    "🔥 <b>جنگ در حال تشدید هست...</b>\n\n💥🔥💀⚔️💥🔥💀⚔️💥🔥💀⚔️"),
                parse_mode="HTML"
            )
        except Exception:
            pass

        await asyncio.sleep(10)  # ثانیه 30
        try:
            await ctx.bot.send_message(target_id,
                "⏰ <b>جنگ در حال اتمام...</b>\n\n"
                "🏳️💨💀⚔️🏆🏳️💨💀⚔️🏆\n"
                "💀⚔️🏆🏳️💨💀⚔️🏆🏳️💨",
                parse_mode="HTML")
            await progress_msg.edit_text(
                attacker_msg.replace("⏳ جنگ در حال شروع است...",
                    "⏰ <b>جنگ در حال اتمام...</b>\n\n🏳️💨💀⚔️🏆🏳️💨💀⚔️🏆"),
                parse_mode="HTML"
            )
        except Exception:
            pass

        await asyncio.sleep(10)  # ثانیه 30
        try:
            await ctx.bot.send_message(target_id,
                "⏰ <b>جنگ در حال اتمام...</b>\n\n"
                "🏳️💨💀⚔️🏆🏳️💨💀⚔️🏆\n"
                "💀⚔️🏆🏳️💨💀⚔️🏆🏳️💨",
                parse_mode="HTML")
            await progress_msg.edit_text(
                attacker_msg.replace("⏳ جنگ در حال شروع است...",
                    "⏰ <b>جنگ در حال اتمام...</b>\n\n🏳️💨💀⚔️🏆🏳️💨💀⚔️🏆"),
                parse_mode="HTML"
            )
        except Exception:
            pass

        await asyncio.sleep(10)  # ثانیه 40 - پایان

        # محاسبه نبرد - مرحله به مرحله
        # مرحله 1: حمله به برج دفاعی
        remaining_attacker_power = attacker_power
        tower_destroyed = False
        tower_lost_count = {}  # V124-FIX: قبلاً اینجا initialize نمی‌شد
        if defender_tower_power > 0:
            # مهاجم باید قدرت برج رو بشکنه
            if remaining_attacker_power > defender_tower_power:
                # برج نابود شد
                remaining_attacker_power -= defender_tower_power
                tower_destroyed = True
                # تلفات مهاجم از نبرد با برج: 5-10٪
                tower_loss = random.randint(5, 10) / 100
                tower_lost_count = {}
                for utype in list(attacker_units.keys()):
                    lost = int(attacker_units[utype] * tower_loss)
                    tower_lost_count[utype] = lost
            else:
                # برج قوی‌تره - مهاجم شکست می‌خوره
                remaining_attacker_power = 0
                tower_destroyed = False
        else:
            tower_destroyed = True  # برج نداره

        # مرحله 2: نبرد با لشکر مدافع (اگه برج خراب شد)
        defender_army_defeated = False
        if tower_destroyed and remaining_attacker_power > 0:
            if remaining_attacker_power > defender_army_power:
                # لشکر مدافع شکست خورد
                remaining_attacker_power -= defender_army_power
                defender_army_defeated = True
            else:
                # لشکر مدافع قوی‌تره
                remaining_attacker_power = 0
                defender_army_defeated = False

        # نتیجه نبرد
        attacker_wins = tower_destroyed and defender_army_defeated and remaining_attacker_power > 0

        db = await get_db()
        u = await get_user(db, user.id)
        t = await get_user(db, target_id)
        if not u or not t:
            await db.close()
            return

        # محاسبه تلفات مهاجم - متناسب با شدت نبرد
        new_units = dict(attacker_units)
        if attacker_wins:
            # مهاجم برنده - تلفات کم (5-15٪)
            loss_percent = random.randint(5, 15) / 100
        elif tower_destroyed:
            # برج رو خراب کرد ولی لشکتر رو نه - تلفات متوسط (20-35٪)
            loss_percent = random.randint(20, 35) / 100
        else:
            # اصلاً برج رو هم رد نکرد - تلفات سنگین (40-60٪)
            loss_percent = random.randint(40, 60) / 100

        for utype in list(new_units.keys()):
            if utype == "priest":
                lost = int(new_units[utype] * loss_percent / 2)
            else:
                lost = int(new_units[utype] * loss_percent)
            new_units[utype] = max(0, new_units[utype] - lost)

        # V124-FIX: تلفات شکستن برج محاسبه می‌شد ولی هیچگاه از موجودی کم نمیشد!
        # الان سربازانی که موقع خرد کردن برج مردن واقعاً از لشکر کم میشن.
        if tower_destroyed and tower_lost_count:
            for utype, tower_dead in tower_lost_count.items():
                if tower_dead > 0:
                    new_units[utype] = max(0, new_units[utype] - tower_dead)

        # تلفات مدافع (اگه برج خراب شد)
        defender_units_after = dict(defender_units)
        eliya_buff_used = False
        if tower_destroyed:
            if defender_army_defeated:
                # لشکر مدافع کاملاً نابود شد
                for utype in defender_units_after:
                    defender_units_after[utype] = 0
            else:
                # لشکر مدافع تلفات داد ولی پیروز شد
                def_loss = random.randint(10, 25) / 100
                for utype in list(defender_units_after.keys()):
                    lost = int(defender_units_after[utype] * def_loss)
                    defender_units_after[utype] = max(0, defender_units_after[utype] - lost)
            # V124-FIX: فرشته «ایلیا» ادعای +10٪ خسارت داشت ولی هیچ پیاده‌سازی نداشت!
            # الان اگه مهاجم ایلیای فعال داشته باشه، تلفات مدافع 10٪ بیشتر میشه.
            try:
                from handlers.angels import get_user_angel
                ang = await get_user_angel(db, user.id)
                if ang and ang.get("is_active") == 1 and ang.get("angel_type") == "eliya":
                    for utype in list(defender_units_after.keys()):
                        extra = int(defender_units_after[utype] * 0.10)
                        defender_units_after[utype] = max(0, defender_units_after[utype] - extra)
                    eliya_buff_used = True
            except Exception as _e:
                logger.debug(f"eliya buff skip: {_e}")

        # غارت فقط اگه برج و لشکر هر دو نابود شدن
        # سود 3-9٪ برای هر واحد بر اساس ارزش واحد
        total_loot = {"gold": 0, "wheat": 0, "stone": 0, "wood": 0}
        if attacker_wins:
            # ارزش هر واحد (قیمت خرید واقعی ARMY_PRICES)
            # V124-FIX: قیمت‌های قدیمی و اشتباه بود (25/110/900) — با ARMY_PRICES هماهنگ شد
            unit_values = {
                "soldier": 20,
                "priest": 100,
                "elephant": 700,
                "wolf": 10,
            }
            for utype, cnt in attacker_units.items():
                if cnt <= 0:
                    continue
                # سود 3-9٪ از ارزش واحد
                profit_percent = random.randint(3, 9) / 100
                unit_value = unit_values.get(utype, 0)
                total_gold_from_unit = int(unit_value * cnt * profit_percent)
                total_loot["gold"] += total_gold_from_unit
                # گندم بر اساس نوع واحد
                wheat_per_unit = {"soldier": 5, "priest": 20, "elephant": 150, "wolf": 2}.get(utype, 0)
                total_loot["wheat"] += int(wheat_per_unit * cnt * profit_percent)
                # سنگ بر اساس نوع واحد
                stone_per_unit = {"soldier": 3, "priest": 10, "elephant": 50, "wolf": 1}.get(utype, 0)
                total_loot["stone"] += int(stone_per_unit * cnt * profit_percent)
                # چوب بر اساس نوع واحد
                wood_per_unit = {"soldier": 2, "priest": 5, "elephant": 30, "wolf": 1}.get(utype, 0)
                total_loot["wood"] += int(wood_per_unit * cnt * profit_percent)
            # محدودیت: از موجودی مدافع بیشتر نگیر
            total_loot["gold"] = min(total_loot["gold"], t.get("gold", 0))
            total_loot["wheat"] = min(total_loot["wheat"], t.get("wheat", 0))
            total_loot["stone"] = min(total_loot["stone"], t.get("stone", 0))
            total_loot["wood"] = min(total_loot["wood"], t.get("wood", 0))
            # اعمال غارت
            u = await get_user(db, user.id)
            t = await get_user(db, target_id)
            await update_user(db, user.id,
                              gold=u["gold"] + total_loot["gold"],
                              wheat=u["wheat"] + total_loot["wheat"],
                              stone=u["stone"] + total_loot["stone"],
                              wood=u["wood"] + total_loot["wood"])
            # V84: 8 XP برای پیروزی نبرد لشکری
            try:
                from db import add_player_xp, MAX_PLAYER_LEVEL
                new_level, leveled_up, _ = await add_player_xp(db, user.id, 10)  # V109: 8 -> 10
                if leveled_up:
                    from handlers.v95_features import send_level_up_notification
                    u_updated = await get_user(db, user.id)
                    total_xp = u_updated.get("level_xp", 0) if u_updated else 0
                    await send_level_up_notification(ctx, user.id, new_level, total_xp)
            except Exception as e:
                logger.error(f"XP add for army win error: {e}")
            await update_user(db, target_id,
                              gold=max(0, t["gold"] - total_loot["gold"]),
                              wheat=max(0, t["wheat"] - total_loot["wheat"]),
                              stone=max(0, t["stone"] - total_loot["stone"]),
                              wood=max(0, t["wood"] - total_loot["wood"]))
            # آپدیت واحدهای مدافع
            for utype, cnt in defender_units_after.items():
                await set_army_unit_count(db, target_id, utype, cnt)
            # ثبت در army_attacks
            cur = await db.execute(
                "INSERT INTO army_attacks (attacker_id, defender_id, started_at, ended_at, status, "
                "winner_id, looted_gold, looted_wheat, looted_stone, looted_wood) "
                "VALUES (?, ?, ?, ?, 'ended', ?, ?, ?, ?, ?)",
                (user.id, target_id,
                 datetime.now(timezone.utc).isoformat(), datetime.now(timezone.utc).isoformat(),
                 user.id, total_loot["gold"], total_loot["wheat"], total_loot["stone"], total_loot["wood"])
            )
            attack_id = cur.lastrowid
            await db.commit()
            # آپدیت واحدها
            for utype, cnt in new_units.items():
                await set_army_unit_count(db, user.id, utype, cnt)
            await db.commit()
            await db.close()

            # استیکر پیروزی برای مهاجم (ریپلای به پیام پیشرفت)
            try:
                await progress_msg.reply_sticker(STICKER_ATTACK_WIN)
            except Exception:
                pass

            # ارسال نتایج به مهاجم
            result_attacker = (
                f"🏆 <b>پیروزی!</b> 🏆\n\n"
                f"⚔️ شما با لشکر خود به <b>{defender_name}</b> حمله کردید و پیروز شدید!\n\n"
                f"💰 <b>غارت:</b>\n"
                f"   🪙 طلا: +{to_persian_num(total_loot['gold'])}\n"
                f"   🌾 گندم: +{to_persian_num(total_loot['wheat'])}\n"
                f"   🪨 سنگ: +{to_persian_num(total_loot['stone'])}\n"
                f"   🪵 چوب: +{to_persian_num(total_loot['wood'])}\n\n"
                f"💀 <b>تلفات شما:</b>\n"
            )
            for utype in ["soldier", "priest", "elephant", "wolf"]:
                info = ARMY_UNIT_INFO.get(utype)
                before = attacker_units.get(utype, 0)
                after = new_units.get(utype, 0)
                lost = before - after
                if before > 0:
                    result_attacker += f"   {info['name']}: {to_persian_num(before)} → {to_persian_num(after)} (-{to_persian_num(lost)})\n"
            try:
                await progress_msg.reply_text(result_attacker, parse_mode="HTML")
            except Exception:
                pass

            # استیکر شکست برای مدافع و ارسال نتایج
            try:
                await ctx.bot.send_sticker(target_id, STICKER_ATTACK_LOSE)
            except Exception:
                pass
            result_defender = (
                f"💔 <b>شکست!</b> 💔\n\n"
                f"🦁 مهاجم: <b>{attacker_name}</b> (آیدی: <code>{to_persian_num(user.id)}</code>)\n"
                f"⚔️ قدرت مهاجم: <code>{to_persian_num(attacker_power)}</code>\n"
                f"🛡️ قدرت برج شما: <code>{to_persian_num(defender_tower_power)}</code>\n"
                f"🏰 قدرت لشکر شما: <code>{to_persian_num(defender_army_power)}</code>\n"
                f"💪 قدرت کل شما: <code>{to_persian_num(defender_total_power)}</code>\n\n"
                f"💸 <b>منابع غارت شده:</b>\n"
                f"   🪙 طلا: -{to_persian_num(total_loot['gold'])}\n"
                f"   🌾 گندم: -{to_persian_num(total_loot['wheat'])}\n"
                f"   🪨 سنگ: -{to_persian_num(total_loot['stone'])}\n"
                f"   🪵 چوب: -{to_persian_num(total_loot['wood'])}\n\n"
                # V124-FIX: قبلاً همیشه میگفت «لشکرت آسیبی ندید» حتی وقتی صفر شده بود!
                f"💀 <b>تلفات لشکر شما:</b>\n"
            )
            any_def_loss = False
            for utype in ["soldier", "priest", "elephant", "wolf"]:
                d_before = defender_units.get(utype, 0)
                d_after = defender_units_after.get(utype, 0)
                if d_before > 0:
                    any_def_loss = True
                    result_defender += (
                        f"   {ARMY_UNIT_INFO.get(utype, {}).get('name', utype)}: "
                        f"{to_persian_num(d_before)} → {to_persian_num(d_after)} (-{to_persian_num(d_before - d_after)})\n"
                    )
            if not any_def_loss:
                result_defender += "   شما اصلاً لشکری نداشتید!\n"
            if eliya_buff_used:
                result_defender += "\n🦸 فرشته مهاجم (ایلیا) ضربه را ۱۰٪ سنگین‌تر کرد!"
            try:
                await ctx.bot.send_message(target_id, result_defender, parse_mode="HTML")
            except Exception:
                pass
        else:
            # مهاجم شکست خورد - تلفات + از دست دادن منابع
            # تلفات قبلاً محاسبه شده (loss_percent)
            # از دست دادن 10-100 طلا و 20-50 گندم از منابع خودش
            lost_gold = random.randint(10, 100)
            lost_wheat = random.randint(20, 50)
            u2 = await get_user(db, user.id)
            actual_gold_lost = min(lost_gold, u2.get("gold", 0))
            actual_wheat_lost = min(lost_wheat, u2.get("wheat", 0))
            await update_user(db, user.id,
                              gold=max(0, u2["gold"] - actual_gold_lost),
                              wheat=max(0, u2["wheat"] - actual_wheat_lost))
            # V86: 1- XP برای شکست در نبرد لشکری
            try:
                from db import add_player_xp
                await add_player_xp(db, user.id, -1)
            except Exception as e:
                logger.error(f"XP remove for army loss error: {e}")
            # ثبت
            cur = await db.execute(
                "INSERT INTO army_attacks (attacker_id, defender_id, started_at, ended_at, status, "
                "winner_id, attacker_lost) VALUES (?, ?, ?, ?, 'ended', ?, 1)",
                (user.id, target_id,
                 datetime.now(timezone.utc).isoformat(), datetime.now(timezone.utc).isoformat(),
                 target_id)
            )
            attack_id = cur.lastrowid
            await db.commit()
            for utype, cnt in new_units.items():
                await set_army_unit_count(db, user.id, utype, cnt)
            # آپدیت واحدهای مدافع
            for utype, cnt in defender_units_after.items():
                await set_army_unit_count(db, target_id, utype, cnt)
            await db.close()

            # استیکر شکست برای مهاجم
            try:
                await progress_msg.reply_sticker(STICKER_ATTACK_LOSE)
            except Exception:
                pass

            result_attacker = (
                f"💔 <b>شکست!</b> 💔\n\n"
                f"⚔️ شما با لشکر خود به <b>{defender_name}</b> حمله کردید اما شکست خوردید!\n"
                f"🛡️ لشکر مدافع قوی‌تر بود.\n\n"
                f"💀 <b>تلفات شما:</b>\n"
            )
            for utype in ["soldier", "priest", "elephant", "wolf"]:
                info = ARMY_UNIT_INFO.get(utype)
                before = attacker_units.get(utype, 0)
                after = new_units.get(utype, 0)
                lost = before - after
                if before > 0:
                    result_attacker += f"   {info['name']}: {to_persian_num(before)} → {to_persian_num(after)} (-{to_persian_num(lost)})\n"
            result_attacker += (
                f"\n💸 <b>منابع از دست رفته:</b>\n"
                f"   🪙 طلا: -{to_persian_num(actual_gold_lost)}\n"
                f"   🌾 گندم: -{to_persian_num(actual_wheat_lost)}\n"
            )
            try:
                await progress_msg.reply_text(result_attacker, parse_mode="HTML")
            except Exception:
                pass

            # استیکر پیروزی برای مدافع
            try:
                await ctx.bot.send_sticker(target_id, STICKER_ATTACK_WIN)
            except Exception:
                pass
            result_defender = (
                f"🏆 <b>پیروزی دفاعی!</b> 🏆\n\n"
                f"🦁 مهاجم: <b>{attacker_name}</b> (آیدی: <code>{to_persian_num(user.id)}</code>)\n"
                f"⚔️ قدرت مهاجم: <code>{to_persian_num(attacker_power)}</code>\n"
                f"🛡️ قدرت برج شما: <code>{to_persian_num(defender_tower_power)}</code>\n"
                f"🏰 قدرت لشکر شما: <code>{to_persian_num(defender_army_power)}</code>\n"
                f"💪 قدرت کل شما: <code>{to_persian_num(defender_total_power)}</code>\n\n"
                f"💪 لشکر و برج شما دفاع کرد و مهاجم را عقب راند!\n"
                f"🎉 هیچ منبعی از دست ندادید!"
            )
            try:
                await ctx.bot.send_message(target_id, result_defender, parse_mode="HTML")
            except Exception:
                pass
    except Exception as e:
        logger.error(f"cmd_attack error: {e}", exc_info=True)
        try:
            await update.message.reply_text(f"❌ خطا در حمله: {e}", parse_mode="HTML")
        except:
            pass
