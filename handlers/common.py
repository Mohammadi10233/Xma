"""
هندلرهای اصلی با تابع respond جهانی
"""
import logging
import re, asyncio, aiosqlite
from telegram import Update
from telegram.ext import ContextTypes
from config import ADMIN_ID, AUTO_DELETE_SECONDS
from db import get_user, ensure_user, get_political_rank, get_military_rank, get_db
from utils.keyboards import main_menu_pm, main_menu_group, back_button
from utils.messages import (WELCOME, WELCOME_GROUP, HELP_TEXT, RULES_TEXT, COMMANDS_TEXT,
                             PROFILE_TEMPLATE, RESOURCES_TEMPLATE, RANK_TEMPLATE, REF_TEXT)
from utils.helpers import format_big, touch_user, get_marital_status, to_persian_num, esc, \
    get_political_progress, get_military_progress

logger = logging.getLogger(__name__)


async def auto_delete_job(ctx):
    """پاکسازی پیام بعد از زمان مشخص"""
    data = ctx.job.data
    try:
        await ctx.bot.delete_message(chat_id=data["chat_id"], message_id=data["msg_id"])
    except:
        pass


async def schedule_delete(ctx, msg, chat_id):
    """زمان‌بندی پاکسازی پیام غیرمهم در گروه"""
    if chat_id < 0 and msg:
        ctx.job_queue.run_once(
            auto_delete_job, AUTO_DELETE_SECONDS,
            data={"chat_id": chat_id, "msg_id": msg.message_id},
            name=f"del_{chat_id}_{msg.message_id}"
        )


async def _register_group_owner(msg, user_id):
    """ثبت مالکیت پیام ربات در گروه - همه پیام‌های جدید ربات در گروه مالک دارن"""
    if not msg:
        return
    try:
        import sys
        _bot_module = sys.modules.get('bot')
        if _bot_module and hasattr(_bot_module, 'GROUP_START_OWNERS'):
            _bot_module.GROUP_START_OWNERS[msg.message_id] = user_id
            # پاکسازی پیام‌های قدیمی برای جلوگیری از نشت حافظه
            if len(_bot_module.GROUP_START_OWNERS) > _bot_module.GROUP_START_MAX:
                keys = list(_bot_module.GROUP_START_OWNERS.keys())
                for k in keys[:len(keys) // 2]:
                    _bot_module.GROUP_START_OWNERS.pop(k, None)
    except Exception:
        pass


async def respond(update, ctx, text, kb=None, is_important=False, emoji=None, parse_mode="HTML"):
    """تابع جهانی پاسخ — V154: پارامتر parse_mode (None = متن ساده بدون زیباسازی)"""
    # V128: قانون دائمی کارفرما — فقط استیکر، ایموجی متنی هرگز!
    # (اگر دستور استیکر نداشت هیچ پیام تزئینی فرستاده نمی‌شه - پیام اصلی مستقیم میاد)
    _ = emoji  # عمداً نادیده گرفته می‌شود
    msg = None
    chat = update.effective_chat
    is_group = chat and chat.type != "private"
    user = update.effective_user
    user_id = user.id if user else 0

    # V192 باگ #۱۰: answer دیگر در ابتدا انجام نمی‌شود؛ بعد از نتیجهٔ edit انجام
    # می‌شود تا اگر دکمهٔ کهنه‌ای «message is not modified» داد، بتوانیم توستِ
    # واضح بدهیم و کاربر بی‌واکنش نماند.

    # V104.1: تابع کمکی برای fallback style
    async def _send_with_fallback(send_func, *args, **kwargs):
        """ارسال با fallback برای button style error"""
        nonlocal msg
        try:
            return await send_func(*args, **kwargs)
        except Exception as e:
            from utils.keyboards import is_style_error, strip_styles, disable_button_styles
            if is_style_error(e):
                # Fallback: حذف style‌ها و ارسال مجدد
                disable_button_styles()  # جلوگیری از ساخت دکمه style‌دار در آینده
                kb_arg = kwargs.get('reply_markup')
                if kb_arg:
                    kwargs['reply_markup'] = strip_styles(kb_arg)
                try:
                    return await send_func(*args, **kwargs)
                except Exception as e2:
                    logger.warning(f"respond fallback failed: {e2}")
                    raise
            # V190: دکمهٔ بی‌type → پاک‌سازی کیبورد و تلاش مجدد، بعد بدون کیبورد
            from utils.keyboards import is_button_error, sanitize_kb
            if is_button_error(e):
                kb_arg = kwargs.get('reply_markup')
                if kb_arg:
                    kwargs['reply_markup'] = sanitize_kb(kb_arg)
                try:
                    return await send_func(*args, **kwargs)
                except Exception as e2:
                    logger.warning(f"respond button-sanitize fallback failed: {e2}")
                    kwargs.pop('reply_markup', None)
                    try:
                        return await send_func(*args, **kwargs)
                    except Exception as e3:
                        logger.warning(f"respond no-kb fallback failed: {e3}")
                        raise
            raise

    try:
        if update.callback_query:
            q = update.callback_query
            # اول تلاش برای edit
            edited = False
            answered = False
            try:
                await asyncio.wait_for(
                    _send_with_fallback(
                        q.edit_message_text, text, reply_markup=kb, parse_mode=parse_mode
                    ), timeout=25)
                edited = True
            except Exception as e:
                # V147: «Message is not modified» یعنی محتوا دقیقاً همان است = موفقیت.
                # دیگر WARNING ریخته نمی‌شود (لاگ کنسول تمیز می‌ماند).
                if "message is not modified" in str(e).lower():
                    edited = True
                    # V192 باگ #۱۰: دکمهٔ کهنهٔ دوبارفشرده → توستِ واضح، نه سکوتِ بی‌واکنش
                    try:
                        await q.answer("🎭 این دکمهٔ کهنه بود؛ صفحهٔ تازه برایت باز شد.", show_alert=False)
                        answered = True
                    except Exception:
                        pass
                else:
                    logger.warning(f"respond edit failed: {e}")
            # V192: answer بعد از نتیجهٔ edit — توستِ باگ #۱۰ ممکن می‌شود
            if not answered:
                try:
                    await q.answer()
                except Exception:
                    pass
            # اگر edit نشد، پیام جدید بفرست
            if not edited:
                try:
                    msg = await asyncio.wait_for(
                        _send_with_fallback(
                            q.message.reply_text, text, reply_markup=kb, parse_mode=parse_mode
                        ), timeout=20)
                except Exception as e2:
                    logger.warning(f"respond reply failed: {e2}")
                    try:
                        msg = await asyncio.wait_for(
                            _send_with_fallback(
                                ctx.bot.send_message, chat.id, text, reply_markup=kb, parse_mode=parse_mode
                            ), timeout=20)
                    except Exception as e3:
                        logger.error(f"respond send failed: {e3}")
        elif update.message:
            # V128: ضد hang - حتی اگه لایه HTTP گیر کنه، حداکثر ۲۵ ثانیه بعد
            # fallback ساده اجرا می‌شه و کاربر همیشه جواب می‌گیره
            msg = await asyncio.wait_for(
                _send_with_fallback(
                    update.message.reply_text, text, reply_markup=kb, parse_mode=parse_mode
                ), timeout=25)
        else:
            msg = await asyncio.wait_for(
                _send_with_fallback(
                    ctx.bot.send_message, chat.id, text, reply_markup=kb, parse_mode=parse_mode
                ), timeout=25)
    except Exception as e:
        logger.error(f"respond error: {e}", exc_info=True)
        # آخرین تلاش: متن ساده بدون HTML
        try:
            plain = text.replace("<b>", "").replace("</b>", "").replace("<code>", "").replace("</code>", "")
            plain = plain.replace("<i>", "").replace("</i>", "").replace("<pre>", "").replace("</pre>", "")
            # V104.1: حذف style از کیبورد برای fallback نهایی
            from utils.keyboards import strip_styles, sanitize_kb
            fallback_kb = sanitize_kb(strip_styles(kb)) if kb else None
            if update.callback_query and update.callback_query.message:
                msg = await asyncio.wait_for(
                    update.callback_query.message.reply_text(plain[:4000], reply_markup=fallback_kb),
                    timeout=15)
            elif update.message:
                msg = await asyncio.wait_for(
                    update.message.reply_text(plain[:4000], reply_markup=fallback_kb),
                    timeout=15)
        except Exception as e2:
            logger.error(f"respond plain-fallback failed: {e2}")
            # V190: آخرین تلاش — کاملاً بدون کیبورد
            try:
                if update.callback_query and update.callback_query.message:
                    msg = await asyncio.wait_for(
                        update.callback_query.message.reply_text(plain[:4000]), timeout=15)
                elif update.message:
                    msg = await asyncio.wait_for(
                        update.message.reply_text(plain[:4000]), timeout=15)
            except Exception as e3:
                logger.error(f"respond no-kb fallback failed: {e3}")

    # ثبت مالکیت برای پیام‌های جدید در گروه (_critical fix)
    # این کار باعث میشه فقط همون کاربری که پیام رو ایجاد کرده بتونه دکمه‌هاش رو بزنه
    if msg and is_group and user_id:
        await _register_group_owner(msg, user_id)

    # پاکسازی خودکار در گروه
    if msg and not is_important and is_group:
        await schedule_delete(ctx, msg, chat.id)

    return msg


# حفظ backward compatibility
async def safe_edit_send(update, text, kb=None, is_important=False):
    return await respond(update, None, text, kb, is_important)


async def safe_reply(update, ctx, text, kb=None, parse_mode="HTML"):
    """ویرایش پیام موجود یا ارسال پیام جدید با ثبت مالکیت در گروه
    جایگزین مطمئن برای q.edit_message_text / q.message.reply_text"""
    q = update.callback_query
    msg = None
    if q:
        try:
            await q.answer()
        except:
            pass
        # V104.1: تابع کمکی برای fallback style
        async def _send_with_fallback(send_func, *args, **kwargs):
            try:
                return await send_func(*args, **kwargs)
            except Exception as e:
                from utils.keyboards import is_style_error, strip_styles, disable_button_styles
                if is_style_error(e):
                    disable_button_styles()
                    kb_arg = kwargs.get('reply_markup')
                    if kb_arg:
                        kwargs['reply_markup'] = strip_styles(kb_arg)
                    try:
                        return await send_func(*args, **kwargs)
                    except Exception as e2:
                        pass
                raise
        try:
            await _send_with_fallback(
                q.edit_message_text, text, reply_markup=kb, parse_mode=parse_mode
            )
        except Exception:
            try:
                msg = await _send_with_fallback(
                    q.message.reply_text, text, reply_markup=kb, parse_mode=parse_mode
                )
            except Exception:
                chat = update.effective_chat
                if chat:
                    try:
                        msg = await _send_with_fallback(
                            ctx.bot.send_message, chat.id, text, reply_markup=kb, parse_mode=parse_mode
                        )
                    except Exception:
                        pass
    # ثبت مالکیت در گروه
    if msg:
        chat = update.effective_chat
        if chat and chat.type != "private":
            user_id = update.effective_user.id if update.effective_user else 0
            if user_id:
                await _register_group_owner(msg, user_id)
    return msg


def is_pm(update):
    return update.effective_chat.type == "private"


async def cmd_ping(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V128: ساده‌ترین دستور ممکن - بدون دیتابیس، بدون استیکر، بدون تزئینات.
    عیب‌یابی: اگه /ping جواب داد ولی /start نه، مشکل از مسیر تزئینی/دیتابیسه.
    اگه /ping هم جواب نداد، آپدیت‌ها اصلاً به بات نمی‌رسن."""
    try:
        if update.message:
            await update.message.reply_text("⚠️ pong!")
        else:
            await update.effective_chat.send_message("⚠️ pong!")
    except Exception as e:
        logger.error(f"cmd_ping error: {e}")


async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        chat = update.effective_chat
        # استیکر فقط برای دستور (نه callback)
        is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
        if is_command:
            from utils.helpers import send_typing_action, send_command_sticker
            await send_typing_action(update, ctx)
            sticker_msg = await send_command_sticker(update, "start")
        db = await get_db()
        # V197: سیستمِ معرفی — تشخیصِ تازه‌وارد قبل از ثبت
        pre_user = await get_user(db, user.id)
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)

        # V197: لینکِ دعوت — /start ref_<id> (فقط پیوی، فقط کاربرِ جدیدِ واقعی)
        ref_bonus_msg = ""
        args = getattr(ctx, "args", None) or []
        if is_pm(update) and args:
            m = re.fullmatch(r"ref_(\d+)", str(args[0]).strip())
            if m:
                rid = int(m.group(1))
                if pre_user is None and rid != user.id:
                    from db import add_referral, update_user
                    from config import (REF_REWARD_GOLD_REFERRER, REF_REWARD_WHEAT_REFERRER,
                                        REF_REWARD_STONE_REFERRER, REF_REWARD_WOOD_REFERRER,
                                        REF_REWARD_CREDIT_REFERRER, REF_REWARD_XP_REFERRER,
                                        REF_REWARD_GOLD_INVITED, REF_REWARD_WHEAT_INVITED)
                    if await add_referral(db, rid, user.id):
                        # V199 (فرمان مالک): هدیهٔ ورودِ سنگین برای دعوت‌شونده
                        await update_user(db, user.id,
                                          gold=(u["gold"] or 0) + REF_REWARD_GOLD_INVITED,
                                          wheat=(u["wheat"] or 0) + REF_REWARD_WHEAT_INVITED)
                        u = await get_user(db, user.id)
                        ref_bonus_msg = ("\n\n🎁 شما با لینکِ دعوت وارد شدید — "
                                         f"<b>{REF_REWARD_GOLD_INVITED:,} 🪙 طلا + "
                                         f"{REF_REWARD_WHEAT_INVITED:,} 🌾 گندم</b> هدیهٔ ورود گرفتید!")
                        try:
                            ru = await get_user(db, rid)
                            if ru:
                                # V199: جایزهٔ کامل برای دعوت‌کننده
                                await update_user(db, rid,
                                                  gold=(ru["gold"] or 0) + REF_REWARD_GOLD_REFERRER,
                                                  wheat=(ru["wheat"] or 0) + REF_REWARD_WHEAT_REFERRER,
                                                  stone=(ru["stone"] or 0) + REF_REWARD_STONE_REFERRER,
                                                  wood=(ru["wood"] or 0) + REF_REWARD_WOOD_REFERRER,
                                                  credit=(ru["credit"] or 0) + REF_REWARD_CREDIT_REFERRER,
                                                  level_xp=(ru["level_xp"] or 0) + REF_REWARD_XP_REFERRER)
                        except Exception:
                            pass
                        try:
                            await ctx.bot.send_message(
                                rid, f"👥 یک دوست با لینکِ تو واردِ امپراطوری شد!\n"
                                     f"🎁 جایزهٔ معرفی (V199):\n"
                                     f"🪙 {REF_REWARD_GOLD_REFERRER:,} طلا\n"
                                     f"🌾 {REF_REWARD_WHEAT_REFERRER:,} گندم\n"
                                     f"🪨 {REF_REWARD_STONE_REFERRER:,} سنگ\n"
                                     f"🪵 {REF_REWARD_WOOD_REFERRER:,} چوب\n"
                                     f"👑 {REF_REWARD_CREDIT_REFERRER} اعتبار\n"
                                     f"⭐ {REF_REWARD_XP_REFERRER} XP")
                        except Exception:
                            pass

        name = esc(user.first_name)
        is_admin = (user.id == ADMIN_ID) or (u and u.get("is_admin"))
        # V83: سطح بازیکن - ادمین کل همیشه 50
        from db import get_player_level_safe, MAX_PLAYER_LEVEL
        player_level = get_player_level_safe(u, user.id)

        if is_pm(update):
            text = WELCOME + ref_bonus_msg
            kb = main_menu_pm(is_admin, player_level)
        else:
            text = WELCOME_GROUP
            kb = main_menu_group(is_admin, player_level)

        # V154 (فرمان مالک): پیام هدر بالا (/start) بدون HTML — تلگرام در هدر بالا مارک‌داون را نمی‌پذیرد
        msg = await respond(update, ctx, text, kb, is_important=True, parse_mode=None)
        # ثبت مالکیت پیام در گروه توسط respond انجام می‌شه - نیاز به کار اضافی نیست
        await db.close()
    except Exception as e:
        logger.error(f"cmd_start error: {e}", exc_info=True)


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
    if is_command:
        from utils.helpers import send_typing_action, send_command_sticker
        await send_typing_action(update, ctx)
        await send_command_sticker(update, "help")
    await respond(update, ctx, HELP_TEXT, back_button("main_menu"), is_important=True)


async def cmd_ref(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V197: دعوتِ دوستان — لینکِ شخصی و آمارِ معرفی"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        from db import referral_count, referral_recent
        from config import (BOT_USERNAME, REF_REWARD_GOLD_REFERRER,
                            REF_REWARD_GOLD_INVITED, REF_REWARD_XP_REFERRER)
        cnt = await referral_count(db, user.id)
        rows = await referral_recent(db, user.id)
        await db.close()
        from utils.helpers import fa_datetime
        link = f"https://t.me/{BOT_USERNAME}?start=ref_{user.id}"
        if rows:
            recent = "\n🗒 آخرینِ معرفی‌ها:\n" + "\n".join(
                f"  • {esc(r[2] or 'فرعونِ ناشناس')} — {fa_datetime(r[1])}" for r in rows)
        else:
            recent = "\nهنوز کسی را معرفی نکرده‌ای — لینک را برای دوستات بفرست و طلا بگیر!"
        text = (REF_TEXT.format(link=link, count=cnt, recent=recent)
                .replace("5,000", f"{REF_REWARD_GOLD_REFERRER:,}")
                .replace("2,000", f"{REF_REWARD_GOLD_INVITED:,}")
                .replace("100 XP", f"{REF_REWARD_XP_REFERRER} XP"))
        await respond(update, ctx, text, back_button("more_menu"), is_important=True)
    except Exception as e:
        logger.error(f"cmd_ref error: {e}", exc_info=True)


async def ref_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V197: دکمهٔ دعوتِ دوستان در منوی «دیگر»"""
    await cmd_ref(update, ctx)


async def cmd_rules(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
    if is_command:
        from utils.helpers import send_typing_action
        await send_typing_action(update, ctx)
    await respond(update, ctx, RULES_TEXT, back_button("main_menu"), is_important=True)


async def cmd_commands(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
    if is_command:
        from utils.helpers import send_typing_action
        await send_typing_action(update, ctx)
    await respond(update, ctx, COMMANDS_TEXT, back_button("main_menu"), is_important=True)


async def help_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش زیرمنوی راهنما"""
    from utils.keyboards import help_submenu_kb
    await respond(update, ctx, "📜 <b>راهنما</b>\n\nیک بخش را انتخاب کن:", help_submenu_kb(), is_important=True)


async def marry_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش زیرمنوی ازدواج"""
    from utils.keyboards import marry_submenu_kb
    await respond(update, ctx, "💍 <b>بخش خانواده</b>\n\nیک گزینه را انتخاب کن:", marry_submenu_kb(), is_important=True)


async def cmd_profile(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        # V142: «پروفایل فرعون» با ریپلای — نمایش پروفایل کاربرِ ریپلای‌شده
        target_user = user
        if update.message and update.message.reply_to_message:
            rtu = update.message.reply_to_message.from_user
            if rtu and not rtu.is_bot and rtu.id != user.id:
                target_user = rtu
        # استیکر فقط برای دستور (نه callback)
        is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
        if is_command:
            from utils.helpers import send_typing_action, send_command_sticker
            await send_typing_action(update, ctx)
            await send_command_sticker(update, "profile")
        db = await get_db()
        await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        u = await get_user(db, target_user.id)
        if u is None:
            await db.close()
            await respond(update, ctx,
                          "❌ این کاربر هنوز در امپراتوری ثبت‌نام نکرده!\n"
                          "اول باید با بات بازی کند 😌", back_button("main_menu"))
            return
        # V142: لقب‌های ۷ روزه (سایه‌های نیل)
        try:
            from shadow_db import titles_line
            titles = await titles_line(db, target_user.id)
        except Exception:
            titles = ""
        async with db.execute("SELECT COUNT(*) FROM children WHERE parent_id = ?", (target_user.id,)) as cur:
            children_count = (await cur.fetchone())[0]
        async with db.execute("SELECT COUNT(*) FROM pets WHERE user_id = ?", (target_user.id,)) as cur:
            pets_count = (await cur.fetchone())[0]
        async with db.execute("SELECT COUNT(*) FROM inventory WHERE user_id = ? AND quantity > 0", (target_user.id,)) as cur:
            inventory_count = (await cur.fetchone())[0]
        # ساختمان‌ها
        farm_level = 1
        mine_level = 1
        woodshop_level = 1
        goldfactory_level = 1
        async with db.execute("SELECT type, level FROM buildings WHERE user_id = ?", (target_user.id,)) as cur:
            rows = await cur.fetchall()
            for r in rows:
                if r["type"] == "farm": farm_level = r["level"]
                elif r["type"] == "mine": mine_level = r["level"]
                elif r["type"] == "woodshop": woodshop_level = r["level"]
                elif r["type"] == "goldfactory": goldfactory_level = r["level"]
        # اطلاعات همسر
        spouse_info = ""
        if u.get("is_married") and u.get("spouse_id"):
            spouse = await get_user(db, u["spouse_id"])
            if spouse:
                spouse_info = f" |←💍 همسر: {esc(spouse.get('first_name'))}\n"
        # اطلاعات فرزندان
        children_info = ""
        if children_count > 0:
            async with db.execute("SELECT name, gender, is_twin FROM children WHERE parent_id = ? ORDER BY born_at DESC LIMIT 5", (target_user.id,)) as cur2:
                child_rows = await cur2.fetchall()
            child_lines = []
            for cr in child_rows:
                emoji = "👦" if cr["gender"] == "male" else "👧"
                twin = " (دوقلو)" if cr["is_twin"] else ""
                child_lines.append(f" |←{emoji} {esc(cr['name'])}{twin}")
            children_info = "\n".join(child_lines) + "\n"
        # اطلاعات لشکر
        from db import get_army_units, army_total_power, get_army_food, get_pyramids_stars
        army_units = await get_army_units(db, target_user.id)
        army_power = army_total_power(army_units)
        army_food = await get_army_food(db, target_user.id)
        pyramids_stars = await get_pyramids_stars(db, target_user.id)
        # اطلاعات پزشکی V73
        medical_info = ""
        try:
            from handlers.medical import get_medical_profile_info
            medical_info = await get_medical_profile_info(db, target_user.id)
        except Exception as me:
            logger.error(f"medical profile info error: {me}")
        # V203 (فرمان مالک): جنسیت و ژن‌ها در پروفایل — خطِ ژنتیک بالای بخشِ پزشکی
        try:
            from handlers.genetics import profile_gene_line
            _gene_line = await profile_gene_line(db, target_user.id)
            if _gene_line:
                medical_info = _gene_line + medical_info
        except Exception:
            pass
        # V84: اطلاعات سطح بازیکن
        from db import get_player_level_safe, get_level_progress, MAX_PLAYER_LEVEL, xp_needed_for_level, FEATURE_LEVEL_REQUIREMENTS
        player_level = get_player_level_safe(u, target_user.id)
        # V85: اگه ادمین یا حداکثر سطح، XP رو MAX نشون بده
        is_admin_user = (target_user.id == ADMIN_ID) or (u and u.get("is_admin"))
        if is_admin_user or player_level >= MAX_PLAYER_LEVEL:
            level_xp = MAX_PLAYER_LEVEL  # نمایش MAX برای ادمین
            xp_needed = MAX_PLAYER_LEVEL
        else:
            level_xp = u.get("level_xp", 0) if u else 0
            xp_needed = xp_needed_for_level(player_level)
        # V84: بخش‌های شرطی بر اساس سطح
        # دارایی‌ها (انبار، فرزندان، اهرام) - نیاز به سطح 7 (دارایی) و 15 (اجتماعی) و 30 (اهرام)
        if player_level >= 7:
            inventory_section = (
                " |📦 دارایی‌ها\n"
                "──────────────────────\n"
                f" |←📦 آیتم‌های انبار: <code>{to_persian_num(inventory_count)}</code>\n"
            )
            if player_level >= 15:
                inventory_section += f" |←👶 فرزندان: <code>{to_persian_num(children_count)}</code>\n"
            else:
                inventory_section += f" |←👶 فرزندان: 🔒 به سطح {to_persian_num(15)} برس!\n"
            # V130-FIX: ستاره‌های اهرام قبلاً شرط سطح ۳۰ داشت در حالی که MAX_PLAYER_LEVEL=20 —
            # یعنی هیچ‌کس تا ابد نمی‌تونست ببینه! الان هم‌تراز با باز شدن خود اهرام (سطح ۱۹) شد
            if player_level >= 19:
                inventory_section += f" |←⭐ ستاره‌های اهرام: <code>{to_persian_num(pyramids_stars)}</code>/10\n"
            else:
                inventory_section += f" |←🌟 ستاره‌های اهرام: 🔒 به سطح {to_persian_num(19)} برس!\n"
        else:
            inventory_section = (
                " |📦 دارایی‌ها\n"
                "──────────────────────\n"
                f" |←🔒 به سطح {to_persian_num(7)} برس تا اطلاعات رو ببینی!\n"
            )
        # لشکر - همیشه در دسترس (سطح 1)
        army_section = (
            " |🏰 لشکر فرعون\n"
            "──────────────────────\n"
            f" |←⚔️ سرباز: <code>{to_persian_num(army_units.get('soldier', 0))}</code>\n"
            f" |←📿 کاهن: <code>{to_persian_num(army_units.get('priest', 0))}</code>\n"
            f" |←🐘 فیل: <code>{to_persian_num(army_units.get('elephant', 0))}</code>\n"
            f" |←🐺 گرگ: <code>{to_persian_num(army_units.get('wolf', 0))}</code>\n"
            f" |←💪 قدرت کل: <code>{to_persian_num(army_power)}</code>\n"
            f" |←🍖 گوشت: <code>{format_big(army_food.get('meat', 0))}</code> | 📿 تسبیح: <code>{format_big(army_food.get('rosary', 0))}</code> | 🐣 جوجه: <code>{format_big(army_food.get('chick', 0))}</code>\n"
        )
        # خانواده - نیاز به سطح 15 (اجتماعی)
        if player_level >= 15:
            family_section = (
                " |💍 خانواده\n"
                "──────────────────────\n"
                f" |←💍 وضعیت: {get_marital_status(u)}\n"
                f"{spouse_info}{children_info}"
            )
        else:
            family_section = (
                " |💍 خانواده\n"
                "──────────────────────\n"
                f" |←🔒 به سطح {to_persian_num(15)} برس تا اطلاعات رو ببینی!\n"
            )
        # V126: اطلاعات قبیله (import محلی برای جلوگیری از import چرخشی)
        from handlers.clan import get_clan_profile_info
        clan_lines = await get_clan_profile_info(db, target_user.id)
        if clan_lines:
            clan_section = (
                " |🏰 قبیله\n"
                "──────────────────────\n" + clan_lines
            )
        else:
            clan_section = (
                " |🏰 قبیله\n"
                "──────────────────────\n"
                f" |←🔒 قبیله نداری! از سطح {to_persian_num(6)} با «دیگر ← قبیله» بساز!\n"
            )
        await db.close()
        p_idx, p_name = get_political_rank(u["credit"])
        m_idx, m_name = get_military_rank(u["pure_wins"])
        from utils.helpers import get_destroy_shield_status, get_attack_shield_status
        # سپر منهدم‌کننده (کاهی/برنزی)
        d_active, d_name, d_hours, _ = get_destroy_shield_status(u)
        if d_active:
            destroy_shield_display = f"{esc(d_name)} ({to_persian_num(d_hours)} ساعت)"
        else:
            destroy_shield_display = "ندارد"
        # سپر حمله‌ای (نقره‌ای/طلایی رع/الماسی)
        a_active, a_name, a_hours, _ = get_attack_shield_status(u)
        if a_active:
            attack_shield_display = f"{esc(a_name)} ({to_persian_num(a_hours)} ساعت)"
        else:
            attack_shield_display = "ندارد"
        is_admin_text = "بله 👑 (Elon Musk)" if (u.get("is_admin") and u.get("user_id") == ADMIN_ID) else ("بله 👑" if u.get("is_admin") else "خیر")
        text = PROFILE_TEMPLATE.format(
            user_id=u.get("user_id", 0),
            name=esc(u.get("first_name") or ""),
            political_rank=esc(p_name), military_rank=esc(m_name),
            is_admin=is_admin_text,
            # V195: قاعدهٔ k/m بدون استثنا — ارزهای اصلی با format_big
            gold=format_big(u.get("gold", 0)),
            wheat=format_big(u.get("wheat", 0)), stone=format_big(u.get("stone", 0)),
            wood=format_big(u.get("wood", 0)), credit=format_big(u.get("credit", 0)),
            sword_count=to_persian_num(u.get("sword_count", 0)),
            destroy_shield=destroy_shield_display, attack_shield=attack_shield_display,
            farm_level=to_persian_num(farm_level), mine_level=to_persian_num(mine_level),
            woodshop_level=to_persian_num(woodshop_level), goldfactory_level=to_persian_num(goldfactory_level),
            wins=to_persian_num(u.get("wins", 0)), losses=to_persian_num(u.get("losses", 0)),
            pure_wins=to_persian_num(u.get("pure_wins", 0)),
            medical_info=medical_info,
            titles_line=titles,
            player_level=to_persian_num(player_level),
            level_xp=to_persian_num(level_xp),
            xp_needed=to_persian_num(xp_needed),
            inventory_section=inventory_section,
            army_section=army_section,
            clan_section=clan_section,
            family_section=family_section,
        )
        # V182 (فرمان مالک): پروفایل عادی = فقط متن کامل — بدون عکس!
        # کارتِ تصویری فقط وقتی می‌آید که کاربر با ریپلای بنویسد «پروفایل فرعون».
        from utils.keyboards import IKB as _IKB, KB as _KB, COLOR_GREEN as _CG, COLOR_BLUE as _CB
        _pkb = _KB([[_IKB("🧭 چگونه پیشرفت کنیم؟", "progress_guide", _CG)],
                    [_IKB("🔙", "main_menu", _CB)]])
        _msg_text = (update.message.text or "") if update.message else ""
        if "پروفایل فرعون" in _msg_text and update.message.reply_to_message:
            # کارتِ تصویری — فقط با دستورِ صریح «پروفایل فرعون» روی ریپلای
            try:
                from handlers.pharaoh_card import send_profile_message
                # V186 (فرمان مالک): عکس کارت بالا + متن کامل پروفایل زیرِ آن — یک پیام
                _okc = await send_profile_message(ctx.bot, update.effective_chat.id, target_user.id, None,
                                                  text, keyboard=_pkb,
                                                  reply_to=update.message.reply_to_message.message_id)
                if _okc:
                    return
                # کارت نیامد — متن کامل پروفایل همان کاربر بفرست
                await respond(update, ctx, text, _pkb, is_important=True)
                return
            except Exception as _pe:
                logger.error(f"pharaoh card error: {_pe}")
        await respond(update, ctx, text, _pkb, is_important=True)
    except Exception as e:
        logger.error(f"cmd_profile error: {e}", exc_info=True)
        await respond(update, ctx, "❌ خطا در دریافت پروفایل", back_button("main_menu"))


async def cmd_resources(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
        if is_command:
            from utils.helpers import send_typing_action, send_command_sticker
            await send_typing_action(update, ctx)
            await send_command_sticker(update, "resources")
        db = await get_db()
        await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        u = await get_user(db, user.id)
        text = RESOURCES_TEMPLATE.format(
            gold=to_persian_num(u.get("gold", 0)),
            wheat=to_persian_num(u.get("wheat", 0)), stone=to_persian_num(u.get("stone", 0)),
            wood=to_persian_num(u.get("wood", 0)), credit=to_persian_num(u.get("credit", 0)),
        )
        await respond(update, ctx, text, back_button("main_menu"), is_important=True)
        await db.close()
    except Exception as e:
        logger.error(f"cmd_resources error: {e}", exc_info=True)


async def cmd_rank(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
        if is_command:
            from utils.helpers import send_typing_action, send_command_sticker
            await send_typing_action(update, ctx)
            await send_command_sticker(update, "rank")
        db = await get_db()
        await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        u = await get_user(db, user.id)
        p_name, p_next, p_next_req = get_political_progress(u["credit"])
        m_name, m_next, m_next_req = get_military_progress(u["pure_wins"])
        text = RANK_TEMPLATE.format(
            political_rank=esc(p_name), credit=format_big(u["credit"]),
            next_political=esc(p_next), next_credit=to_persian_num(p_next_req),
            military_rank=esc(m_name), pure_wins=to_persian_num(u["pure_wins"]),
            next_military=esc(m_next), next_wins=to_persian_num(m_next_req),
        )
        await respond(update, ctx, text, back_button("main_menu"), is_important=True)
        await db.close()
    except Exception as e:
        logger.error(f"cmd_rank error: {e}", exc_info=True)


async def cmd_top(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        db = await get_db()
        async with db.execute(
            "SELECT user_id, first_name, pure_wins, gold, credit FROM users "
            "ORDER BY pure_wins DESC, gold DESC LIMIT 10"
        ) as cur:
            rows = await cur.fetchall()
        if not rows:
            text = "📊 <b>هنوز کسی ثبت نشده!</b>"
        else:
            lines = ["🏆 <b>تاپ 10 فرعونان</b> 🏆\n"]
            medals = ["🥇", "🥈", "🥉"] + ["🔹"] * 7
            for i, r in enumerate(rows):
                name = esc(r["first_name"])
                lines.append(f"{medals[i]} {name}\n   👑 پیروزی: <code>{r['pure_wins']}</code> | 🪙 طلا: <code>{r['gold']}</code>")
            text = "\n".join(lines)
        await respond(update, ctx, text, back_button("main_menu"), is_important=True)
        await db.close()
    except Exception as e:
        logger.error(f"cmd_top error: {e}", exc_info=True)


async def main_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        is_admin = (user.id == ADMIN_ID) or (u and u.get("is_admin"))
        # V83: ادمین کل همیشه سطح 50
        from db import get_player_level_safe
        player_level = get_player_level_safe(u, user.id)
        if is_pm(update):
            text = WELCOME
            kb = main_menu_pm(is_admin, player_level)
        else:
            text = WELCOME_GROUP
            kb = main_menu_group(is_admin, player_level)
        # V154 (فرمان مالک): هدر بالا بدون HTML
        await respond(update, ctx, text, kb, is_important=True, parse_mode=None)
        await db.close()
    except Exception as e:
        logger.error(f"main_menu_callback error: {e}", exc_info=True)


async def close_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("بسته شد ✅")
    try:
        await q.message.delete()
    except:
        pass


# V160: miniapp_wait_callback برگشت (فرمان مالک: دکمهٔ مینی‌اپ پایین منو هم باشد)
async def miniapp_wait_callback(update, ctx):
    """کاربر روی دکمهٔ انتظار زد (آدرس هنوز نرسیده) — اگر URL آمده، همان دکمه را
    به web_app واقعی تبدیل کن؛ وگرنه راهنمای صبورانه بده. هرگز خطا نمی‌دهد."""
    q = update.callback_query
    try:
        await q.answer()
    except Exception:
        pass
    try:
        from utils.keyboards import _miniapp_url, MINIAPP_BTN_TEXT
        from telegram import WebAppInfo, InlineKeyboardMarkup, InlineKeyboardButton
        url = _miniapp_url()
        if url:
            # V161-FIX: فقط web_app — url کنار web_app تلگرام نمی‌پذیرد
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(
                MINIAPP_BTN_TEXT, web_app=WebAppInfo(url=url))]])
            try:
                await q.edit_message_reply_markup(reply_markup=kb)
                return
            except Exception:
                return
        await q.answer(
            "🏛 معبد فرعون چند لحظه بعد از استارت بات آنلاین می‌شود (تونل امن ۳۰-۹۰ ثانیه).\n"
            "چند لحظه صبر کن، منو را ببند و باز کن — یا دکمهٔ «PHARAOH» کنار ورودی متن را بزن!",
            show_alert=True)
    except Exception as _e:
        print(f"iniapp-wait] skip: {_e}")


# ==================== V136: ورودی تعاملی با الزام ریپلای روی پیام بات ====================
async def ask_for_input(update, ctx, text, action, kb=None, prev_action=None, **extra):
    """V136 (درخواست صاحب ربات): هر عملیاتی که نیاز به جواب کاربر دارد باید
    «روی پیام بات ریپلای» بشود — چه در پیوی چه در گروه — تا در گروه گم نشود.

    این تابع:
    1. سوال را به‌صورت ریپلای روی پیام کاربر می‌فرستد (در گروه دیده می‌شود)
    2. prompt_msg_id را در ADMIN_OPS ثبت می‌کند تا message_router فقط
       جوابِ ریپلای‌شده روی همین سوال را بپذیرد.
    extra: هر داده اضافی برای op (مثلاً target id)
    """
    from datetime import datetime, timezone as _tz
    import sys as _sys
    user = update.effective_user
    chat = update.effective_chat
    # V138 (درخواست صاحب ربات): راهنمای ریپلای باید «داخل خود پیام سوال» باشد
    # در همهٔ بخش‌ها — تا کاربر از اول بداند و یادآورِ تکراری/اسپمی لازم نشود
    if text and "ریپلای" not in text:
        text = f"{text}\n\n✍️ <b>روی همین پیام ریپلای کن</b> و جوابت را همان‌جا بنویس 😌"
    msg = None
    try:
        if update.callback_query and update.callback_query.message:
            try:
                msg = await update.callback_query.message.reply_text(text, reply_markup=kb, parse_mode="HTML")
            except Exception:
                msg = await ctx.bot.send_message(chat.id, text, reply_markup=kb, parse_mode="HTML")
        elif update.message:
            # ریپلای روی پیام کاربر → در گروه بدون گم‌شدن
            msg = await update.message.reply_text(text, reply_markup=kb, parse_mode="HTML")
        else:
            msg = await ctx.bot.send_message(chat.id, text, reply_markup=kb, parse_mode="HTML")
    except Exception as e:
        logger.error(f"ask_for_input send failed: {e}")
        return None
    # ثبت op با شناسه پیام سوال
    try:
        from handlers.admin import ADMIN_OPS
        op = {"action": action, "time": datetime.now(_tz.utc).isoformat()}
        if msg:
            op["prompt_msg_id"] = msg.message_id
        if prev_action:
            op["prev_action"] = prev_action
        op.update(extra)
        ADMIN_OPS[user.id] = op
    except Exception as e:
        logger.error(f"ask_for_input op register failed: {e}")
    # مالکیت گروهی
    if msg and chat and chat.type != "private" and user:
        await _register_group_owner(msg, user.id)
    return msg


def attach_prompt_id(user_id, action, msg):
    """V136: بعد از فرستادن سوال ورودی، شناسه پیام را در op ثبت کن تا
    message_router فقط جواب ریپلای‌شده روی همان سوال را بپذیرد."""
    if not msg:
        return
    try:
        from handlers.admin import ADMIN_OPS
        op = ADMIN_OPS.get(user_id)
        if op and op.get("action") == action:
            op["prompt_msg_id"] = msg.message_id
    except Exception:
        pass


# ==================== V176: چگونه پیشرفت کنیم؟ (دنیای فانی) ====================

async def progress_guide(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """🧭 چگونه پیشرفت کنیم؟ — نسخهٔ فانی (فرمان مالک موج ۲۵): تازه‌واردها سرگردان نمی‌مانند"""
    from utils.keyboards import main_menu_pm
    u = None
    lvl = 1
    db = await get_db()
    try:
        u = await get_user(db, update.effective_user.id)
        lvl = (u or {}).get("player_level", 1) or 1
    finally:
        await db.close()
    from utils.helpers import to_persian_num
    # V179 (فیکس قطعی): این تابع از دو مسیر صدا زده می‌شود — دکمهٔ callback (پیامِ update.message
    # همیشه None است!) و دستور متنی. باید از effective_message استفاده شود وگرنه کرش:
    #   AttributeError: 'NoneType' object has no attribute 'reply_text'
    msg = update.effective_message
    if msg is None:
        return
    try:
        if update.callback_query:
            await update.callback_query.answer()
    except Exception:
        pass
    text = (
        "🧭 <b>چگونه در دنیای فانی پیشرفت کنیم؟</b>\n\n"
        f"📊 سطح فعلی تو: <b>{to_persian_num(lvl)}</b> از ۲۰ — سطح فقط با <b>XP</b> بالا می‌رود!\n\n"
        "✨ <b>XP از کجا می‌آید؟</b>\n"
        "• ⚔️ <b>نبرد</b> — هر برد <b>+۲۰ XP</b> (باخت −۲): از منوی اصلی «⚔️ نبرد»\n"
        "• 🎯 <b>آزمون‌ها</b> — هر جواب درست <b>+۵۰ XP</b> (هر ۲ ساعت یک آزمون می‌آید)\n"
        "• 📢 <b>شعار</b> — شعار خوبت تأیید شود XP دارد (از «📂 دیگر»)\n"
        "• ⚔️ <b>غارتگری</b> — با لشکر غارت کن: <b>+۱۰ XP</b> (سطح ۹)\n"
        "• 🩺 <b>پزشکی</b> — بیمار درمان کن: <b>+۵۰ XP</b>\n"
        "• 👼 <b>فرشته‌ها</b> — هر کار فرشته‌ات XP می‌دهد\n"
        "• 🐾 <b>حیوان خانگی</b> — مأموریت بفرست: XP پاداش دارد\n"
        "• 🎁 <b>جعبهٔ XP</b> — هر ۵ ساعت بین ۵۰ تا ۲۵۰ XP (خودکار می‌آید!)\n"
        "• 💍 <b>ازدواج</b> — برای هر دو نفر <b>+۱۰۰ XP</b>\n"
        "• 🤲 <b>برکت الهی</b> — <b>+۵۰ XP</b> (سطح ۱۹)\n"
        "• 💤 بی‌فعالیتی هر شب ۱۵ XP کم می‌کند — فعال باش!\n\n"
        "🏗️ <b>راه‌های پیشرفت:</b>\n"
        "1. 🏗️ <b>ساختمان</b> بساز و هر ساعت برداشت کن (طلا و گندم = همه‌چیز)\n"
        "2. 🛒 از <b>فروشگاه</b> سلاح و سپر بخر تا در نبرد قوی‌تر شوی\n"
        "3. 🏰 لشکر بچین (سطح ۲) → غارتگری (سطح ۹) → درآمد عظیم\n"
        "4. 🎁 <b>جایزهٔ روزانه</b> را هر ۲۰ ساعت بگیر — رایگان است!\n"
        "5. 🔓 با هر سطح، قابلیت‌های تازه باز می‌شود: لشکر ۲، پیشرفته ۳، قبیله ۶، اهرام ۱۹...\n\n"
        "👑 به سطح ۲۰ که برسی <b>جک‌پات بزرگ</b> می‌گیری (۲۵M طلا + ۳۰M گندم + ۲۰M سنگ + ۲۰M چوب) — و در سطح ۳۰ موجودیت و شکار باز می‌شود!\n\n"
        "💡 همین حالا شروع کن: «⚔️ نبرد» بزن یا منتظر آزمون بعدی بمون! 🗿")
    await msg.reply_text(text, parse_mode="HTML",
                         reply_markup=main_menu_pm(False, lvl))
