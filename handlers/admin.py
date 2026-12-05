"""پنل ادمین کامل - 100٪ کاربردی - با پاسخ به مجرم"""
import logging, aiosqlite
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import get_user, update_user, get_db
from utils.keyboards import (admin_panel_kb, admin_users_kb, admin_resources_kb, admin_game_kb,
                              admin_amount_kb, admin_jail_kb, admin_freeze_kb, back_button,
                              admin_xp_kb, IKB, COLOR_GREEN, COLOR_BLUE, COLOR_RED, COLOR_YELLOW, COLOR_GRAY,
                              safe_edit_or_reply, is_style_error, strip_styles, disable_button_styles)
from utils.helpers import to_persian_num, esc
from utils.messages import (ADMIN_PANEL_MSG, STATS_MSG, FLOOD_MSG, FESTIVAL_MSG, APOPHIS_MSG,
                            JAIL_MSG, FROZEN_MSG, ADMIN_NO_ACCESS, ADMIN_ONLY_PM)
from config import ADMIN_ID
from handlers.common import safe_edit_send
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)
ADMIN_OPS = {}


def is_admin(user_id):
    return user_id == ADMIN_ID


async def cmd_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat
    is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
    if is_command:
        from utils.helpers import send_typing_action, send_command_sticker
        await send_typing_action(update, ctx)
        await send_command_sticker(update, "admin")
    if not is_admin(user.id):
        await safe_edit_send(update, ADMIN_NO_ACCESS, back_button("main_menu"))
        return
    if chat.type != "private":
        if update.callback_query:
            await update.callback_query.answer("فقط در پیوی!", show_alert=True)
        else:
            await update.message.reply_text(ADMIN_ONLY_PM, parse_mode="HTML")
        return
    # V181: پنل ادمین تک‌دنیایی (فرمان مالک: دنیای جاویدان حذف شد)
    from utils.keyboards import admin_root_kb
    text = (
        "👑 <b>پنل فرعون اعظم</b> 👑\n\n"
        "امپراطوری یک دنیا دارد — فانیِ ۷۰ سطحی — و همهٔ ابزارها در مشت توست:\n\n"
        "🏺 کاربران، منابع، بازی، پیام همگانی، قبیله‌ها، سایه‌ها، مهاجرت و...\n\n"
        "باز کن:")
    await safe_edit_send(update, text, admin_root_kb())


async def admin_mortal_panel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V147: بخش «🏺 دنیای فانی» از ریشهٔ ادمین — همان پنل قبلی، بدون هیچ تغییر"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    await admin_send(q, ADMIN_PANEL_MSG, admin_panel_kb())


async def admin_send(q, text, kb):
    """ویرایش یا ارسال پیام ادمین"""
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
        await _send_with_fallback(q.edit_message_text, text, reply_markup=kb, parse_mode="HTML")
    except:
        try:
            await _send_with_fallback(q.message.reply_text, text, reply_markup=kb, parse_mode="HTML")
        except:
            pass


async def admin_users(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    text = (
        "👥 <b>مدیریت کاربران</b> 👥\n\n"
        "📌 <b>دستورات متنی:</b>\n"
        "• /reset &lt;id&gt;\n• /jail &lt;id&gt; &lt;hours&gt;\n"
        "• /unjail &lt;id&gt;\n• /freeze &lt;id&gt; &lt;hours&gt;\n"
        "• /delete &lt;id&gt;\n• /makeadmin &lt;id&gt;\n• /hidden &lt;id&gt;\n\n"
        "<i>یا از دکمه‌ها استفاده کن</i>"
    )
    await admin_send(q, text, admin_users_kb())


async def admin_reset(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "reset"}
    await admin_send(q, "🔄 <b>ریست کامل کاربر</b>\n\n👤 آیدی عددی کاربر رو بفرست:", back_button("admin_users"))


async def admin_jail(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    await admin_send(q, "⛓️ <b>زندان</b> - مدت رو انتخاب کن:", admin_jail_kb())


async def admin_jail_duration(update: Update, ctx: ContextTypes.DEFAULT_TYPE, hours: int):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "jail", "hours": hours}
    await admin_send(q, f"⛓️ <b>زندان ({to_persian_num(hours)} ساعت)</b>\n\n👤 آیدی کاربر رو بفرست:", back_button("admin_users"))


async def admin_unjail(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "unjail"}
    await admin_send(q, "🔓 <b>آزادی از زندان</b> - آیدی کاربر رو بفرست:", back_button("admin_users"))


async def admin_freeze(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    await admin_send(q, "❄️ <b>فریز</b> - مدت رو انتخاب کن:", admin_freeze_kb())


async def admin_freeze_duration(update: Update, ctx: ContextTypes.DEFAULT_TYPE, hours: int):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "freeze", "hours": hours}
    await admin_send(q, f"❄️ <b>فریز ({to_persian_num(hours)} ساعت)</b>\n\n👤 آیدی کاربر رو بفرست:", back_button("admin_users"))


async def admin_block_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی مسدودیت"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    from utils.keyboards import admin_block_kb
    text = "🚫 <b>مدیریت مسدودیت</b>\n\nیک گزینه را انتخاب کن:"
    await admin_send(q, text, admin_block_kb())


async def admin_block_on(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """مسدود کردن کاربر"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "block_on"}
    await admin_send(q, "🚫 <b>مسدود کردن کاربر</b>\n\n👤 آیدی کاربر رو بفرست:", back_button("admin_users"))


async def admin_block_off(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """رفع مسدودیت کاربر"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "block_off"}
    await admin_send(q, "✅ <b>رفع مسدودیت کاربر</b>\n\n👤 آیدی کاربر رو بفرست:", back_button("admin_users"))


async def admin_hidden_profile(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "hidden_profile"}
    await admin_send(q, "📊 <b>پروفایل مخفی</b> - آیدی رو بفرست:", back_button("admin_users"))


async def admin_make_sick(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """مریض کردن کاربر با 1-3 بیماری رندوم"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "make_sick"}
    await admin_send(q,
        "🦠 <b>مریض کردن کاربر</b>\n\n"
        "👤 آیدی عددی کاربر رو بفرست تا با 1 تا 3 بیماری رندوم مریض بشه!\n"
        "⚠️ کاربر مطلع می‌شه که مریض شده.",
        back_button("admin_users"))


async def admin_heal_user(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """درمان رایگان همه بیماری‌های کاربر"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "heal_user"}
    await admin_send(q,
        "💉 <b>درمان کامل کاربر</b>\n\n"
        "👤 آیدی عددی کاربر رو بفرست تا همه بیماری‌هاش رایگان درمان بشن!\n"
        "🛡️ کاربر 24 ساعت به بیماری‌هاش ایمن می‌شه.",
        back_button("admin_users"))


async def admin_resources(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    text = (
        "💰 <b>مدیریت منابع</b> 💰\n\n"
        "<b>دستورات متنی:</b>\n"
        "• /addgold &lt;id&gt; &lt;amt&gt;\n• /subgold &lt;id&gt; &lt;amt&gt;\n"
        "• /setcredit &lt;id&gt; &lt;amt&gt;\n• /addwheat &lt;id&gt; &lt;amt&gt;\n"
        "• /addstone &lt;id&gt; &lt;amt&gt;\n• /addwood &lt;id&gt; &lt;amt&gt;\n"
        "• /gift &lt;id&gt; &lt;g&gt; &lt;c&gt; &lt;w&gt; &lt;s&gt;\n• /inflation &lt;percent&gt;"
    )
    await admin_send(q, text, admin_resources_kb())


async def admin_add_gold_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "add_gold"}
    await admin_send(q, "💰 <b>افزایش طلا</b> - مقدار رو انتخاب کن:", admin_amount_kb("addgold"))


async def admin_add_gold_amount(update: Update, ctx: ContextTypes.DEFAULT_TYPE, amount: int):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "add_gold", "amount": amount}
    await admin_send(q, f"💰 <b>افزایش {to_persian_num(amount)} طلا</b>\n\n👤 آیدی کاربر رو بفرست:", back_button("admin_resources"))


async def admin_sub_gold_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "sub_gold"}
    await admin_send(q, "💸 <b>کاهش طلا</b> - مقدار رو انتخاب کن:", admin_amount_kb("subgold"))


async def admin_sub_gold_amount(update: Update, ctx: ContextTypes.DEFAULT_TYPE, amount: int):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "sub_gold", "amount": amount}
    await admin_send(q, f"💸 <b>کاهش {to_persian_num(amount)} طلا</b>\n\n👤 آیدی کاربر رو بفرست:", back_button("admin_resources"))


async def admin_set_credit_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "set_credit"}
    await admin_send(q, "⭐ <b>تنظیم اعتبار</b> - مقدار رو انتخاب کن:", admin_amount_kb("setcredit"))


async def admin_set_credit_amount(update: Update, ctx: ContextTypes.DEFAULT_TYPE, amount: int):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "set_credit", "amount": amount}
    await admin_send(q, f"⭐ <b>اعتبار = {to_persian_num(amount)}</b>\n\n👤 آیدی کاربر رو بفرست:", back_button("admin_resources"))


async def admin_add_wheat_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "add_wheat"}
    await admin_send(q, "🌾 <b>افزایش گندم</b> - مقدار رو انتخاب کن:", admin_amount_kb("addwheat"))


async def admin_add_wheat_amount(update: Update, ctx: ContextTypes.DEFAULT_TYPE, amount: int):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "add_wheat", "amount": amount}
    await admin_send(q, f"🌾 <b>افزایش {to_persian_num(amount)} گندم</b>\n\n👤 آیدی کاربر رو بفرست:", back_button("admin_resources"))


async def admin_add_stone_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "add_stone"}
    await admin_send(q, "🪨 <b>افزایش سنگ</b> - مقدار رو انتخاب کن:", admin_amount_kb("addstone"))


async def admin_add_stone_amount(update: Update, ctx: ContextTypes.DEFAULT_TYPE, amount: int):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "add_stone", "amount": amount}
    await admin_send(q, f"🪨 <b>افزایش {to_persian_num(amount)} سنگ</b>\n\n👤 آیدی کاربر رو بفرست:", back_button("admin_resources"))


async def admin_add_wood_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "add_wood"}
    await admin_send(q, "🪵 <b>افزایش چوب</b> - مقدار رو انتخاب کن:", admin_amount_kb("addwood"))


async def admin_add_wood_amount(update: Update, ctx: ContextTypes.DEFAULT_TYPE, amount: int):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "add_wood", "amount": amount}
    await admin_send(q, f"🪵 <b>افزایش {to_persian_num(amount)} چوب</b>\n\n👤 آیدی کاربر رو بفرست:", back_button("admin_resources"))


async def admin_game(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    text = (
        "🎮 <b>مدیریت بازی</b>\n\n"
        "<b>دستورات متنی:</b>\n"
        "• /forcebattle &lt;id1&gt; &lt;id2&gt;\n• /seize &lt;from&gt; &lt;to&gt; &lt;amt&gt;"
    )
    await admin_send(q, text, admin_game_kb())


async def admin_flood(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """سیل نیل - تولید گندم و چوب 2 برابر برای 1 ساعت + پیام به همه پیوی‌ها"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer("🌊 سیل نیل فعال شد!", show_alert=True)
    # پیام به همه کاربران در پیوی
    from utils.messages import FLOOD_PM_MSG
    import asyncio
    db = await get_db()
    async with db.execute("SELECT user_id FROM users WHERE is_blocked = 0") as cur:
        users = [r[0] for r in await cur.fetchall()]
    # افزایش موقت تولید - با تنظیم یک فلگ در دیتابیس (با استفاده از inflation فیلد)
    # در واقع برای سادگی، تولید را در production_tick چک می‌کنیم
    # فعلاً یک رکورد در جدول events می‌گذاریم
    await db.execute("INSERT INTO events (type, started_at, ended_at, payload) VALUES ('flood', ?, ?, ?)",
                     (datetime.now(timezone.utc).isoformat(),
                      (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                      '{"multiplier": 2, "resources": ["wheat", "wood"]}'))
    await db.commit()
    # ارسال پیام به همه پیوی‌ها
    for uid in users:
        try:
            await ctx.bot.send_message(uid, FLOOD_PM_MSG, parse_mode="HTML")
            await asyncio.sleep(0.05)
        except:
            pass
    await admin_send(q, FLOOD_MSG, admin_game_kb())
    await db.close()


async def admin_festival(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """جشنواره - 200 طلا + 300 گندم + 80 سنگ + 2 اعتبار به همه + پیام به پیوی‌ها"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer("🎭 جشنواره شروع شد!", show_alert=True)
    from utils.messages import FESTIVAL_PM_MSG
    import asyncio
    db = await get_db()
    # اهدای جوایز به همه
    await db.execute("UPDATE users SET gold = gold + 200, wheat = wheat + 300, stone = stone + 80, credit = credit + 2 WHERE is_blocked = 0")
    async with db.execute("SELECT user_id FROM users WHERE is_blocked = 0") as cur:
        users = [r[0] for r in await cur.fetchall()]
    await db.commit()
    # ارسال پیام به همه پیوی‌ها
    for uid in users:
        try:
            await ctx.bot.send_message(uid, FESTIVAL_PM_MSG, parse_mode="HTML")
            await asyncio.sleep(0.05)
        except:
            pass
    await admin_send(q, FESTIVAL_MSG, admin_game_kb())
    await db.close()


async def admin_apophis(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """حمله آپوفیس - 100 طلا + 200 گندم + 30 سنگ از همه + پیام دردناک به پیوی‌ها"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer("💀 آپوفیس حمله کرد!", show_alert=True)
    from utils.messages import APOPHIS_PM_MSG
    import asyncio
    db = await get_db()
    # کسر از همه
    await db.execute("UPDATE users SET gold = MAX(0, gold - 100), wheat = MAX(0, wheat - 200), stone = MAX(0, stone - 30) WHERE is_blocked = 0 AND user_id != ?", (ADMIN_ID,))
    async with db.execute("SELECT user_id FROM users WHERE is_blocked = 0 AND user_id != ?", (ADMIN_ID,)) as cur:
        users = [r[0] for r in await cur.fetchall()]
    await db.commit()
    # ارسال پیام دردناک به همه پیوی‌ها
    for uid in users:
        try:
            await ctx.bot.send_message(uid, APOPHIS_PM_MSG, parse_mode="HTML")
            await asyncio.sleep(0.05)
        except:
            pass
    await admin_send(q, APOPHIS_MSG, admin_game_kb())
    await db.close()


async def admin_wrath(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """غضب فرعون - رندوم: برکت یا ویرانی + پیام به همه پیوی‌ها"""
    import random
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer("😡 غضب فرعون!", show_alert=True)
    import asyncio
    is_blessing = random.random() < 0.5
    db = await get_db()
    if is_blessing:
        # برکت - 500 طلا + 1000 گندم به همه
        await db.execute("UPDATE users SET gold = gold + 500, wheat = wheat + 1000 WHERE is_blocked = 0")
        from utils.messages import WRATH_BLESSING_MSG
        pm_msg = WRATH_BLESSING_MSG
        admin_msg = "😊 <b>غضب فرعون - برکت!</b>\n🌟 خدایان خشم فرعون را کنترل کردند!\n🎁 500 طلا + 1000 گندم به همه داده شد!"
    else:
        # ویرانی - 600 طلا + 1500 گندم از همه
        await db.execute("UPDATE users SET gold = MAX(0, gold - 600), wheat = MAX(0, wheat - 1500) WHERE is_blocked = 0 AND user_id != ?", (ADMIN_ID,))
        from utils.messages import WRATH_DESTRUCTION_MSG
        pm_msg = WRATH_DESTRUCTION_MSG
        admin_msg = "😡 <b>غضب فرعون - ویرانی!</b>\n💀 خدایان نتوانستند کنترل کنند!\n💔 600 طلا + 1500 گندم از همه کسر شد!"
    async with db.execute("SELECT user_id FROM users WHERE is_blocked = 0 AND user_id != ?", (ADMIN_ID,)) as cur:
        users = [r[0] for r in await cur.fetchall()]
    await db.commit()
    # ارسال پیام به همه پیوی‌ها
    for uid in users:
        try:
            await ctx.bot.send_message(uid, pm_msg, parse_mode="HTML")
            await asyncio.sleep(0.05)
        except:
            pass
    await admin_send(q, admin_msg, admin_game_kb())
    await db.close()


async def admin_stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    db = await get_db()
    async with db.execute("SELECT COUNT(*) FROM users") as cur: users = (await cur.fetchone())[0]
    async with db.execute("SELECT COUNT(*) FROM users WHERE last_active > ?", ((datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(),)) as cur: online = (await cur.fetchone())[0]
    async with db.execute("SELECT COALESCE(SUM(gold), 0) FROM users") as cur: gold = (await cur.fetchone())[0]
    async with db.execute("SELECT COUNT(*) FROM users WHERE is_jailed = 1") as cur: jailed = (await cur.fetchone())[0]
    async with db.execute("SELECT COUNT(*) FROM users WHERE is_frozen = 1") as cur: frozen = (await cur.fetchone())[0]
    async with db.execute("SELECT COUNT(*) FROM buildings") as cur: buildings = (await cur.fetchone())[0]
    async with db.execute("SELECT COUNT(*) FROM marriages WHERE divorced = 0") as cur: marriages = (await cur.fetchone())[0]
    async with db.execute("SELECT COUNT(*) FROM children") as cur: children = (await cur.fetchone())[0]
    async with db.execute("SELECT COUNT(*) FROM battles") as cur: battles = (await cur.fetchone())[0]
    text = STATS_MSG.format(users=to_persian_num(users), online=to_persian_num(online),
                            gold=to_persian_num(gold), jailed=to_persian_num(jailed),
                            frozen=to_persian_num(frozen), buildings=to_persian_num(buildings),
                            marriages=to_persian_num(marriages), children=to_persian_num(children),
                            battles=to_persian_num(battles))
    await admin_send(q, text, admin_panel_kb())
    await db.close()


async def handle_admin_input(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """پردازش آیدی که ادمین می‌فرستد - فقط با ریپلای"""
    user = update.effective_user
    if not is_admin(user.id):
        return False
    op = ADMIN_OPS.get(user.id)
    if not op:
        return False
    action = op.get("action")

    # اگر در حال دریافت نام لیگ است
    if action == "league_name":
        from handlers.league import league_name_received
        return await league_name_received(update, ctx)

    # اگر در حال دریافت پیام همگانی است
    if action == "broadcast_message":
        from handlers.league import broadcast_message_received
        return await broadcast_message_received(update, ctx)

    # اگر در حال دریافت جایزه لیگ است
    if action == "league_prize_input":
        from handlers.league import league_prize_input_received
        return await league_prize_input_received(update, ctx)

    # V187 (فرمان مالک): تخصیص مبلغ از خزانهٔ بیت‌المال
    if action == "beyt_grant":
        from handlers.beyt import beyt_grant_input
        return await beyt_grant_input(update, ctx)

    # برای عملیات‌های ادمین (add_gold, jail, etc) - هم با ریپلای هم با آیدی عددی
    if action in ("add_gold", "sub_gold", "set_credit", "add_wheat", "add_stone", "add_wood",
                  "reset", "jail", "unjail", "freeze", "block_on", "block_off", "hidden_profile",
                  "make_sick", "heal_user", "xp_select_user", "xp_set_level"):
        # اول ریپلای رو چک کن
        if update.message and update.message.reply_to_message:
            target = update.message.reply_to_message.from_user
            if target.is_bot:
                return True
            target_id = target.id
        else:
            # اگه ریپلای نبود، آیدی عددی بگیر
            # V86: پشتیبانی از اعداد فارسی
            text = update.message.text or ""
            persian_to_english = str.maketrans("0123456789", "0123456789")
            text_clean = text.strip().translate(persian_to_english)
            parts = text_clean.split()
            if not parts:
                return True
            try:
                target_id = int(parts[0])
            except:
                await update.message.reply_text("❌ آیدی عددی معتبر بفرست یا روی پیام کاربر ریپلای کن!")
                return True

    try:
        db = await get_db()

        if action == "reset":
            await db.execute("UPDATE users SET gold=100, dbn=200, wheat=50, stone=50, wood=0, credit=0, "
                             "wins=0, losses=0, pure_wins=0, political_rank=0, military_rank=0, "
                             "is_married=0, spouse_id=NULL, sword_count=1, shield_count=0, "
                             "shield_type=NULL, prestige=0 WHERE user_id = ?", (target_id,))
            await db.execute("DELETE FROM buildings WHERE user_id = ?", (target_id,))
            await db.execute("DELETE FROM pets WHERE user_id = ?", (target_id,))
            await db.execute("DELETE FROM inventory WHERE user_id = ?", (target_id,))
            await db.execute("DELETE FROM children WHERE parent_id = ?", (target_id,))
            await db.commit()
            ADMIN_OPS.pop(user.id, None)
            # اعلان به مجرم
            try:
                from utils.messages import RESET_MSG
                await ctx.bot.send_message(target_id, RESET_MSG, parse_mode="HTML")
            except:
                pass
            await update.message.reply_text(f"✅ کاربر <code>{target_id}</code> ریست شد!", parse_mode="HTML")
            return True

        elif action == "jail":
            hours = op["hours"]
            until = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()
            await db.execute("UPDATE users SET is_jailed=1, jail_until=? WHERE user_id=?", (until, target_id))
            await db.commit()
            ADMIN_OPS.pop(user.id, None)
            # اعلان سنگین به مجرم
            try:
                await ctx.bot.send_message(target_id, JAIL_MSG.format(hours=to_persian_num(hours)), parse_mode="HTML")
            except:
                pass
            await update.message.reply_text(f"⛓️ کاربر <code>{target_id}</code> زندانی شد!", parse_mode="HTML")
            return True

        elif action == "unjail":
            # آزاد کردن از همه (زندان + فریز + مسدودیت)
            await db.execute(
                "UPDATE users SET is_jailed=0, jail_until=NULL, "
                "is_frozen=0, freeze_until=NULL, is_blocked=0 WHERE user_id=?",
                (target_id,)
            )
            await db.commit()
            ADMIN_OPS.pop(user.id, None)
            # اعلان به مجرم
            try:
                from utils.messages import UNJAILED_MSG
                await ctx.bot.send_message(target_id, UNJAILED_MSG, parse_mode="HTML")
            except:
                pass
            await update.message.reply_text(f"🔓 کاربر <code>{target_id}</code> از همه مجازات‌ها آزاد شد!", parse_mode="HTML")
            return True

        elif action == "freeze":
            hours = op["hours"]
            until = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()
            await db.execute("UPDATE users SET is_frozen=1, freeze_until=? WHERE user_id=?", (until, target_id))
            await db.commit()
            ADMIN_OPS.pop(user.id, None)
            # اعلان سنگین به مجرم
            try:
                await ctx.bot.send_message(target_id, FROZEN_MSG.format(hours=to_persian_num(hours)), parse_mode="HTML")
            except:
                pass
            await update.message.reply_text(f"❄️ کاربر <code>{target_id}</code> فریز شد!", parse_mode="HTML")
            return True

        elif action == "block_on":
            # مسدودیت کامل
            await db.execute("UPDATE users SET is_blocked=1 WHERE user_id=?", (target_id,))
            await db.commit()
            ADMIN_OPS.pop(user.id, None)
            # اعلان سنگین به مجرم
            try:
                from utils.messages import BLOCKED_MSG
                await ctx.bot.send_message(target_id, BLOCKED_MSG, parse_mode="HTML")
            except:
                pass
            await update.message.reply_text(f"🚫 کاربر <code>{target_id}</code> مسدود شد!", parse_mode="HTML")
            return True

        elif action == "block_off":
            # رفع مسدودیت
            await db.execute("UPDATE users SET is_blocked=0 WHERE user_id=?", (target_id,))
            await db.commit()
            ADMIN_OPS.pop(user.id, None)
            # اعلان به مجرم
            try:
                from utils.messages import UNBLOCKED_MSG
                await ctx.bot.send_message(target_id, UNBLOCKED_MSG, parse_mode="HTML")
            except:
                pass
            await update.message.reply_text(f"✅ کاربر <code>{target_id}</code> رفع مسدودیت شد!", parse_mode="HTML")
            return True

        elif action == "hidden_profile":
            u = await get_user(db, target_id)
            await db.close()
            ADMIN_OPS.pop(user.id, None)
            if not u:
                await update.message.reply_text("❌ کاربر یافت نشد!")
                return True
            msg = (
                f"📊 <b>پروفایل مخفی - <code>{u['user_id']}</code></b>\n\n"
                f"👤 <b>نام:</b> {esc(u.get('first_name'))}\n"
                f"🤫 <b>آیدی مخفی:</b> <code>{u.get('hidden_id')}</code>\n"
                f"🪙 <b>طلا:</b> {u.get('gold', 0)}\n"
                f"⭐ <b>اعتبار:</b> {u.get('credit', 0)}\n"
                f"🏆 <b>پیروزی خالص:</b> {u.get('pure_wins', 0)}\n"
                f"👑 <b>ادمین:</b> {'بله' if u.get('is_admin') else 'خیر'}\n"
                f"⛓️ <b>زندان:</b> {'بله' if u.get('is_jailed') else 'خیر'}\n"
                f"❄️ <b>فریز:</b> {'بله' if u.get('is_frozen') else 'خیر'}\n"
                f"💍 <b>متأهل:</b> {'بله' if u.get('is_married') else 'خیر'}\n"
            )
            await update.message.reply_text(msg, parse_mode="HTML")
            return True

        elif action in ("add_gold", "sub_gold", "set_credit", "add_wheat", "add_stone", "add_wood"):
            amount = op.get("amount", 0)
            u = await get_user(db, target_id)
            if not u:
                await update.message.reply_text("❌ کاربر یافت نشد!")
                ADMIN_OPS.pop(user.id, None)
                return True
            field_map = {"add_gold": "gold", "sub_gold": "gold", "set_credit": "credit",
                         "add_wheat": "wheat", "add_stone": "stone", "add_wood": "wood"}
            field = field_map[action]
            if action == "add_gold":
                new_val = u[field] + amount
            elif action == "sub_gold":
                new_val = max(0, u[field] - amount)
            elif action == "set_credit":
                new_val = amount
            else:
                new_val = u[field] + amount
            await update_user(db, target_id, **{field: new_val})
            ADMIN_OPS.pop(user.id, None)
            label = {"add_gold": "طلا", "sub_gold": "طلا", "set_credit": "اعتبار",
                     "add_wheat": "گندم", "add_stone": "سنگ", "add_wood": "چوب"}[action]
            await db.close()
            await update.message.reply_text(f"✅ {label} کاربر <code>{target_id}</code> تغییر کرد!", parse_mode="HTML")
            return True

        elif action == "make_sick":
            # مریض کردن کاربر با 1-3 بیماری رندوم
            u = await get_user(db, target_id)
            if not u:
                await update.message.reply_text("❌ کاربر یافت نشد!")
                ADMIN_OPS.pop(user.id, None)
                await db.close()
                return True
            import random as _random
            from handlers.medical_db import infect_user, get_weighted_random_disease, get_disease_debuff_description
            from utils.messages import MEDICAL_SICK_MSG
            from utils.keyboards import medical_find_doctor_kb
            num_diseases = _random.randint(1, 3)
            infected_list = []
            for _ in range(num_diseases):
                # تلاش برای پیدا کردن بیماری متفاوت
                for _attempt in range(5):
                    disease = await get_weighted_random_disease(db)
                    if not disease:
                        break
                    # بررسی اینکه قبلاً آلوده شده یا نه
                    async with db.execute(
                        "SELECT 1 FROM user_diseases WHERE user_id = ? AND disease_id = ? AND status = 'active'",
                        (target_id, disease["id"])
                    ) as cur:
                        if await cur.fetchone():
                            continue  # قبلاً آلوده شده، یکی دیگه بگیر
                    result = await infect_user(db, target_id, disease["id"])
                    if result:
                        infected_list.append(result["disease"])
                    break
            ADMIN_OPS.pop(user.id, None)
            await db.close()
            if not infected_list:
                await update.message.reply_text("❌ مریض کردن ناموفق بود!")
                return True
            # اعلان به کاربر
            name = u.get("first_name") or "رفیق"
            for disease in infected_list:
                debuff_desc = get_disease_debuff_description(disease["debuff_type"], disease["debuff_value"])
                try:
                    await ctx.bot.send_message(
                        target_id,
                        MEDICAL_SICK_MSG.format(
                            name=esc(name),
                            disease_name=esc(disease["name"]),
                            disease_level=to_persian_num(disease["level"]),
                            disease_desc=esc(disease["description"]),
                            debuff_desc=debuff_desc,
                        ),
                        parse_mode="HTML",
                        reply_markup=medical_find_doctor_kb()
                    )
                except:
                    pass
            # خلاصه برای ادمین
            disease_names = "، ".join(f"{d['emoji']} {d['name']} (سطح {to_persian_num(d['level'])})" for d in infected_list)
            await update.message.reply_text(
                f"🦠 <b>کاربر مریض شد!</b>\n\n"
                f"👤 کاربر: <code>{target_id}</code>\n"
                f"📊 تعداد بیماری: {to_persian_num(len(infected_list))}\n"
                f"🦠 بیماری‌ها: {esc(disease_names)}\n\n"
                f"✅ پیام به کاربر ارسال شد!",
                parse_mode="HTML"
            )
            return True

        elif action == "heal_user":
            # درمان رایگان همه بیماری‌های کاربر
            u = await get_user(db, target_id)
            if not u:
                await update.message.reply_text("❌ کاربر یافت نشد!")
                ADMIN_OPS.pop(user.id, None)
                await db.close()
                return True
            from handlers.medical_db import get_user_active_diseases, grant_immunity
            # دریافت بیماری‌های فعال قبل از درمان
            diseases = await get_user_active_diseases(db, target_id)
            if not diseases:
                ADMIN_OPS.pop(user.id, None)
                await db.close()
                await update.message.reply_text(
                    f"✅ کاربر <code>{target_id}</code> هیچ بیماری فعلی نداره!",
                    parse_mode="HTML"
                )
                return True
            # درمان همه بیماری‌ها و اعطای ایمنی
            for d in diseases:
                await db.execute(
                    "UPDATE user_diseases SET status = 'healed' WHERE id = ?",
                    (d["id"],)
                )
                try:
                    await grant_immunity(db, target_id, d["disease_id"])
                except Exception:
                    pass
            await db.commit()
            ADMIN_OPS.pop(user.id, None)
            await db.close()
            # اعلان به کاربر
            disease_names = "، ".join(f"{d['emoji']} {esc(d['name'])}" for d in diseases)
            try:
                await ctx.bot.send_message(
                    target_id,
                    f"💉 <b>معجزه الهی!</b> 💉\n\n"
                    f"🎉 خدایان رحم کردند و شما رو شفا دادند!\n"
                    f"🦠 بیماری‌های درمان شده: {disease_names}\n"
                    f"💰 هزینه: <b>رایگان</b> (هدیه فرعون)\n"
                    f"🛡️ 24 ساعت به این بیماری‌ها ایمن هستید!\n\n"
                    f"💪 حالا سالم و سلامتی! قدر سلامتی رو بدون!",
                    parse_mode="HTML"
                )
            except:
                pass
            await update.message.reply_text(
                f"💉 <b>درمان کامل!</b>\n\n"
                f"👤 کاربر: <code>{target_id}</code>\n"
                f"📊 بیماری‌های درمان شده: {to_persian_num(len(diseases))}\n"
                f"🦠 بیماری‌ها: {disease_names}\n\n"
                f"✅ پیام به کاربر ارسال شد!",
                parse_mode="HTML"
            )
            return True

        elif action == "xp_select_user":
            # V85: انتخاب کاربر برای مدیریت XP
            u = await get_user(db, target_id)
            if not u:
                await update.message.reply_text("❌ کاربر یافت نشد!")
                ADMIN_OPS.pop(user.id, None)
                await db.close()
                return True
            # ادمین کل رو نمیشه تغییر داد
            if target_id == ADMIN_ID or u.get("is_admin"):
                ADMIN_OPS.pop(user.id, None)
                await db.close()
                await update.message.reply_text("❌ نمی‌تونی XP ادمین رو تغییر بدی!")
                return True
            from db import MAX_PLAYER_LEVEL, xp_needed_for_level
            player_name = esc(u.get("first_name") or str(target_id))
            player_level = u.get("player_level", 1)
            level_xp = u.get("level_xp", 0)
            xp_needed = xp_needed_for_level(player_level) if player_level < MAX_PLAYER_LEVEL else 0
            xp_percent = int((level_xp / xp_needed) * 100) if xp_needed > 0 else 100
            ADMIN_OPS[user.id] = {"action": "xp_action", "target_id": target_id}
            await db.close()
            await update.message.reply_text(
                f"⭐ <b>مدیریت XP</b>\n\n"
                f"👤 کاربر: <b>{player_name}</b>\n"
                f"🆔 آیدی: <code>{target_id}</code>\n"
                f"📊 سطح: <b>{to_persian_num(player_level)}</b>/20\n"
                f"✨ XP: <code>{to_persian_num(level_xp)}</code>/<code>{to_persian_num(xp_needed)}</code> ({to_persian_num(xp_percent)}٪)\n\n"
                f"👇 عملیات مورد نظر رو انتخاب کن:",
                reply_markup=admin_xp_kb(),
                parse_mode="HTML"
            )
            return True

        elif action == "xp_set_level":
            # V85: ست کردن سطح کاربر
            # V86: پشتیبانی از اعداد فارسی
            # V88: هدیه + اطلاع‌رسانی
            text = update.message.text or ""
            persian_to_english = str.maketrans("0123456789", "0123456789")
            text_clean = text.strip().translate(persian_to_english)
            try:
                new_level = int(text_clean)
            except:
                await update.message.reply_text("❌ سطح باید عدد باشد (1-70)!")
                return True
            if new_level < 1 or new_level > 70:
                await update.message.reply_text("❌ سطح باید بین 1 و 70 باشد!")
                return True
            target_id = op.get("target_id")
            await db.execute(
                "UPDATE users SET player_level = ?, level_xp = 0 WHERE user_id = ?",
                (new_level, target_id))
            await db.commit()
            # V88: هدیه طلا و گندم
            await db.execute(
                "UPDATE users SET gold = gold + 5000, wheat = wheat + 10000 WHERE user_id = ?",
                (target_id,))
            await db.commit()
            ADMIN_OPS.pop(user.id, None)
            await db.close()
            # V100: اطلاع به کاربر با فرمت جدید
            try:
                from handlers.v95_features import send_level_up_notification
                class FakeCtx:
                    def __init__(self, bot):
                        self.bot = bot
                fake_ctx = FakeCtx(ctx.bot)
                await send_level_up_notification(fake_ctx, target_id, new_level, 0)
            except:
                pass
            await update.message.reply_text(
                f"✅ سطح کاربر <code>{target_id}</code> به <b>{to_persian_num(new_level)}</b> تنظیم شد!",
                parse_mode="HTML"
            )
            return True

    except Exception as e:
        logger.error(f"handle_admin_input error: {e}", exc_info=True)
        try:
            await db.close()
        except:
            pass
        await update.message.reply_text(f"❌ خطا: {e}")
        ADMIN_OPS.pop(user.id, None)
        return True

    return False


# ==================== سیستم نظرات ====================
async def admin_feedback_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی نظرات کاربران"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    db = await get_db()
    async with db.execute("SELECT COUNT(*) FROM feedback WHERE status = 'pending'") as cur:
        pending_count = (await cur.fetchone())[0]
    async with db.execute("SELECT COUNT(*) FROM feedback") as cur:
        total_count = (await cur.fetchone())[0]
    await db.close()
    text = (
        f"📝 <b>نظرات کاربران</b> 📝\n\n"
        f"⏳ نظرات بررسی نشده: <b>{to_persian_num(pending_count)}</b>\n"
        f"📊 کل نظرات: <b>{to_persian_num(total_count)}</b>\n\n"
        "یک گزینه را انتخاب کن:"
    )
    kb = KB([
        [IKB("📖 خواندن نظرات", "feedback_read", COLOR_BLUE)],
        [IKB("🔙 برگشت", "admin_panel", COLOR_BLUE)],
    ])
    await safe_edit_or_reply(q, text, kb)


async def feedback_read(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """خواندن نظرات"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    db = await get_db()
    async with db.execute("SELECT * FROM feedback WHERE status = 'pending' ORDER BY created_at DESC LIMIT 10") as cur:
        rows = await cur.fetchall()
    await db.close()
    if not rows:
        text = "📝 <b>هیچ نظر جدیدی وجود ندارد!</b>"
        kb = KB([
            [IKB("🔙 برگشت", "admin_feedback", COLOR_BLUE)],
        ])
    else:
        lines = ["📝 <b>نظرات جدید</b> 📝\n"]
        for r in rows:
            mention = f"@{r['username']}" if r['username'] else "نامشخص"
            lines.append(f"📬 <b>پیام {to_persian_num(r['id'])}</b>")
            lines.append(f"👤 نام: {esc(r['first_name'])}")
            lines.append(f"🆔 آیدی: <code>{r['user_id']}</code>")
            lines.append(f"📎 منشن: {mention}")
            lines.append(f"📝 پیام: {esc(r['message'])}")
            lines.append(f"📅 زمان: {r['created_at'][:16]}")
            lines.append(f"✅ بررسی | ❌ بستن\n")
        text = "\n".join(lines)
        # دکمه‌های بررسی و بستن برای هر نظر
        kb_rows = []
        for r in rows:
            kb_rows.append([
                IKB(f"✅ بررسی #{to_persian_num(r['id'])}", f"feedback_review_{r['id']}", COLOR_GREEN),
                IKB(f"❌ بستن #{to_persian_num(r['id'])}", f"feedback_close_{r['id']}", COLOR_RED),
            ])
        kb_rows.append([IKB("🔙 برگشت", "admin_feedback", COLOR_BLUE)])
        kb = KB(kb_rows)
    await safe_edit_or_reply(q, text, kb)


async def feedback_review(update: Update, ctx: ContextTypes.DEFAULT_TYPE, feedback_id: int):
    """بررسی نظر و دادن 100 طلا به کاربر"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer("✅ نظر بررسی شد!", show_alert=False)
    db = await get_db()
    async with db.execute("SELECT * FROM feedback WHERE id = ?", (feedback_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        await db.close()
        return
    await db.execute("UPDATE feedback SET status = 'reviewed' WHERE id = ?", (feedback_id,))
    await db.commit()
    # دادن 100 طلا به کاربر
    u = await get_user(db, row["user_id"])
    if u:
        await update_user(db, row["user_id"], gold=u["gold"] + 100)
        await db.commit()
    await db.close()
    # پیام به کاربر
    try:
        await ctx.bot.send_message(row["user_id"],
            "✅ <b>فرعون نظر شما را بررسی کرد!</b>\n🎁 100 طلا هدیه دریافت کردید!",
            parse_mode="HTML")
    except:
        pass
    await feedback_read(update, ctx)


async def feedback_close(update: Update, ctx: ContextTypes.DEFAULT_TYPE, feedback_id: int):
    """بستن نظر"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer("❌ نظر بسته شد!", show_alert=False)
    db = await get_db()
    await db.execute("UPDATE feedback SET status = 'closed' WHERE id = ?", (feedback_id,))
    await db.commit()
    await db.close()
    await feedback_read(update, ctx)


async def feedback_submit_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """شروع ثبت نظر از کاربر"""
    try:
        q = update.callback_query
        await q.answer()
        ADMIN_OPS[q.from_user.id] = {"action": "feedback_submit"}
        text = (
            "📝 <b>نظر دهی</b> 📝\n\n"
            "💬 نظر، پیشنهاد یا مشکل خود را بفرستید:\n\n"
            "<i>فرعون به نظرات شما اهمیت می‌دهد!</i>"
        )
        from utils.keyboards import back_button
        _prompt_msg = await safe_edit_or_reply(q, text, back_button("help_menu"), parse_mode="HTML")
        from handlers.common import attach_prompt_id
        attach_prompt_id(q.from_user.id, "feedback_submit", _prompt_msg)
    except Exception as e:
        logger.error(f"feedback_submit_handler error: {e}", exc_info=True)


# ==================== تخفیف ====================
async def admin_discount_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی تخفیف ادمین - با دستور واحد"""
    try:
        q = update.callback_query
        if not is_admin(q.from_user.id):
            await q.answer("دسترسی ندارید!", show_alert=True)
            return
        await q.answer()
        db = await get_db()
        from db import get_all_active_discounts
        discounts = await get_all_active_discounts(db)
        await db.close()
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
        lines = ["🏷️ <b>پنل تخفیف</b>\n"]
        # ساخت دکمه‌های حذف برای هر تخفیف
        kb_rows = []
        if discounts:
            lines.append("📋 <b>تخفیف‌های فعال:</b>")
            for d in discounts:
                ends = d["ends_at"][:16].replace("T", " ") if d["ends_at"] else ""
                lines.append(f"   • {d['item_name']}: {to_persian_num(d['percent'])}٪ تا {ends}")
                kb_rows.append([IKB(
                    f"🗑️ حذف {d['item_name']} ({to_persian_num(d['percent'])}٪)",
                    f"discount_del_{d['item_name']}",
                    COLOR_RED
                )])
            lines.append("")
        lines.append("💡 <b>برای تنظیم تخفیف، دستور زیر را بفرست:</b>")
        lines.append("<code>/discount &lt;آیتم&gt; &lt;درصد&gt; &lt;ساعت&gt;</code>")
        lines.append("مثال: <code>/discount sword_iron 50 24</code>")
        lines.append("یعنی 50٪ تخفیف روی شمشیر آهنی برای 24 ساعت")
        kb_rows.append([IKB("🔙 برگشت", "admin_panel", COLOR_BLUE)])
        kb = KB(kb_rows)
        await safe_edit_or_reply(q, "\n".join(lines), kb=kb, parse_mode="HTML")
    except Exception as e:
        logger.error(f"admin_discount_menu error: {e}", exc_info=True)


async def admin_discount_delete(update: Update, ctx: ContextTypes.DEFAULT_TYPE, item_name: str):
    """حذف تخفیف یک آیتم"""
    try:
        q = update.callback_query
        if not is_admin(q.from_user.id):
            await q.answer("دسترسی ندارید!", show_alert=True)
            return
        await q.answer()
        db = await get_db()
        await db.execute("DELETE FROM discounts WHERE item_name = ?", (item_name,))
        await db.commit()
        await db.close()
        await q.answer(f"✅ تخفیف {item_name} حذف شد!", show_alert=True)
        await admin_discount_menu(update, ctx)
    except Exception as e:
        logger.error(f"admin_discount_delete error: {e}", exc_info=True)


async def cmd_discount(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/discount <item> <percent> <hours> - تنظیم تخفیف"""
    try:
        user = update.effective_user
        if not is_admin(user.id):
            return
        args = ctx.args if ctx.args else []
        if len(args) < 3:
            # لیست کامل آیتم‌ها با نام فارسی
            items_list = (
                "🏷️ <b>تنظیم تخفیف</b>\n\n"
                "📌 فرمت: <code>/discount &lt;آیتم&gt; &lt;درصد&gt; &lt;ساعت&gt;</code>\n\n"
                "📋 <b>لیست همه آیتم‌های فروشگاه:</b>\n\n"
                "🛡️ <b>سپرها:</b>\n"
                "• <code>shield_straw</code> - سپر کاهی (150 طلا)\n"
                "• <code>shield_bronze</code> - سپر برنزی (300 طلا)\n"
                "• <code>shield_silver</code> - سپر نقره‌ای (500 طلا)\n"
                "• <code>shield_gold_ra</code> - سپر طلایی رع (900 طلا)\n"
                "• <code>shield_diamond</code> - سپر الماسی (2000 طلا)\n\n"
                "⚔️ <b>سلاح‌ها:</b>\n"
                "• <code>sword_iron</code> - شمشیر آهنی (30 طلا)\n"
                "• <code>sword_gold</code> - شمشیر طلایی (45 طلا)\n"
                "• <code>bow</code> - تیروکمان (300 طلا)\n"
                "• <code>chariot</code> - ارابه (800 طلا)\n"
                "• <code>war_elephant</code> - فیل جنگی (2000 طلا)\n"
                "• <code>sword_legendary</code> - شمشیر افسانه‌ای (5000 طلا)\n\n"
                "🏰 <b>لشکر:</b>\n"
                "• <code>army_soldier</code> - سرباز (25 طلا)\n"
                "• <code>army_priest</code> - کاهن (110 طلا)\n"
                "• <code>army_elephant</code> - فیل (900 طلا)\n"
                "• <code>army_wolf</code> - گرگ (10 طلا)\n\n"
                "🍖 <b>مواد غذایی:</b>\n"
                "• <code>food_meat</code> - گوشت (3 طلا)\n"
                "• <code>food_rosary</code> - تسبیح (3 طلا)\n"
                "• <code>food_chick</code> - جوجه (10 گندم)\n\n"
                "💡 <b>مثال‌ها:</b>\n"
                "<code>/discount shield_straw 50 24</code> → 50٪ تخفیف روی سپر کاهی برای 24 ساعت\n"
                "<code>/discount army_elephant 30 12</code> → 30٪ تخفیف روی فیل برای 12 ساعت\n"
                "<code>/discount food_meat 100 6</code> → رایگان! گوشت برای 6 ساعت\n"
            )
            await update.message.reply_text(items_list, parse_mode="HTML")
            return
        item_name = args[0]
        try:
            percent = int(args[1])
            duration = int(args[2])
        except ValueError:
            await update.message.reply_text("❌ درصد و ساعت باید عدد باشند!", parse_mode="HTML")
            return
        if percent < 0 or percent > 100:
            await update.message.reply_text("❌ درصد باید بین 0 و 100 باشد!", parse_mode="HTML")
            return
        if duration <= 0:
            await update.message.reply_text("❌ ساعت باید بیشتر از صفر باشد!", parse_mode="HTML")
            return
        db = await get_db()
        from db import set_discount, get_price_with_discount, get_price
        base_price = await get_price(db, item_name)
        if not base_price:
            await db.close()
            # لیست آیتم‌های موجود رو نشون بده
            await update.message.reply_text(
                f"❌ آیتم <code>{item_name}</code> در فروشگاه یافت نشد!\n\n"
                "📋 آیتم‌های موجود:\n"
                "<code>shield_straw</code>, <code>shield_bronze</code>, <code>shield_silver</code>, "
                "<code>shield_gold_ra</code>, <code>shield_diamond</code>\n"
                "<code>sword_iron</code>, <code>sword_gold</code>, <code>bow</code>, "
                "<code>chariot</code>, <code>war_elephant</code>, <code>sword_legendary</code>\n"
                "<code>army_soldier</code>, <code>army_priest</code>, <code>army_elephant</code>, <code>army_wolf</code>\n"
                "<code>food_meat</code>, <code>food_rosary</code>, <code>food_chick</code>",
                parse_mode="HTML"
            )
            return
        await set_discount(db, item_name, percent, duration, user.id)
        final_price, _ = await get_price_with_discount(db, item_name)
        await db.close()
        await update.message.reply_text(
            f"✅ <b>تخفیف اعمال شد!</b>\n\n"
            f"🏷️ آیتم: <code>{item_name}</code>\n"
            f"📊 تخفیف: {to_persian_num(percent)}٪\n"
            f"⏱ مدت: {to_persian_num(duration)} ساعت\n"
            f"💰 قیمت اصلی: {to_persian_num(base_price)} طلا\n"
            f"💰 قیمت جدید: <b>{to_persian_num(final_price)} طلا</b>\n\n"
            f"🎉 کاربران حالا می‌تونن با تخفیف بخرن!",
            parse_mode="HTML"
        )
    except Exception as e:
        logger.error(f"cmd_discount error: {e}", exc_info=True)


async def cmd_users_list_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V102: لیست کاربران با دستور متنی «لیست کاربران»
    - فقط ادمین
    - فقط در پیوی
    - هر پیام 40 نفر
    - وضعیت آنلاین/آفلاین + آیدی عددی + اسم
    """
    user = update.effective_user
    chat = update.effective_chat
    # فقط ادمین
    if not is_admin(user.id):
        return
    # فقط در پیوی
    if chat.type != "private":
        try:
            await update.message.reply_text("❌ این دستور فقط در پیوی ربات کار می‌کند!", parse_mode="HTML")
        except:
            pass
        return
    # تایپینگ اکشن
    try:
        from telegram.constants import ChatAction
        await ctx.bot.send_chat_action(chat_id=chat.id, action=ChatAction.TYPING)
    except:
        pass
    db = await get_db()
    try:
        async with db.execute(
            "SELECT user_id, first_name, username, last_active, is_blocked, is_jailed, is_frozen "
            "FROM users ORDER BY last_active DESC"
        ) as cur:
            rows = await cur.fetchall()
    except Exception as e:
        logger.error(f"cmd_users_list_text query error: {e}", exc_info=True)
        await db.close()
        return
    await db.close()

    if not rows:
        await update.message.reply_text("📭 هنوز هیچ کاربری ثبت نشده!", parse_mode="HTML")
        return

    total = len(rows)
    USERS_PER_MSG = 40
    # تعداد پیام‌ها
    num_msgs = (total + USERS_PER_MSG - 1) // USERS_PER_MSG

    # پیام اول با هدر و خلاصه
    header = (
        f"👥 <b>لیست کاربران</b>\n"
        f"📊 تعداد کل: <b>{to_persian_num(total)}</b> نفر\n"
        f"📨 در <b>{to_persian_num(num_msgs)}</b> پیام نمایش داده می‌شود\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
    )

    for msg_idx in range(num_msgs):
        start = msg_idx * USERS_PER_MSG
        end = min(start + USERS_PER_MSG, total)
        chunk = rows[start:end]
        lines = []
        if msg_idx == 0:
            lines.append(header)
        lines.append(f"📄 <b>بخش {to_persian_num(msg_idx + 1)}/{to_persian_num(num_msgs)}</b>")
        lines.append("")
        for r in chunk:
            name = esc(r["first_name"] or "نامشخص")
            uid = r["user_id"]
            # وضعیت آنلاین/آفلاین
            online = False
            if r["last_active"]:
                try:
                    from utils.helpers import is_online
                    online = is_online(dict(r))
                except:
                    pass
            status_emoji = "🟢" if online else "🔴"
            status_text = "آنلاین" if online else "آفلاین"
            # فلگ‌های اضافی
            extra_flags = ""
            if r["is_blocked"]:
                extra_flags += " 🚫"
            if r["is_jailed"]:
                extra_flags += " ⛓️"
            if r["is_frozen"]:
                extra_flags += " ❄️"
            lines.append(f"{status_emoji} <b>{status_text}</b> | <code>{uid}</code> | {name}{extra_flags}")
        text = "\n".join(lines)
        try:
            await update.message.reply_text(text, parse_mode="HTML")
        except Exception as e:
            logger.error(f"cmd_users_list_text send chunk error: {e}", exc_info=True)
        # مکث کوتاه بین پیام‌ها برای جلوگیری از محدودیت تلگرام
        if msg_idx < num_msgs - 1:
            import asyncio
            await asyncio.sleep(0.3)


# ==================== V85: مدیریت XP کاربران ====================

async def admin_xp(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی مدیریت XP کاربران"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    ADMIN_OPS[q.from_user.id] = {"action": "xp_select_user"}
    await admin_send(q,
        "⭐ <b>مدیریت XP</b>\n\n"
        "👤 آیدی عددی کاربر رو بفرست:",
        back_button("admin_users"))


async def admin_xp_action(update: Update, ctx: ContextTypes.DEFAULT_TYPE, action: str):
    """انجام عملیات XP روی کاربر انتخاب شده"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        try:
            await q.answer("\U0001F512 این بخش فقط برای فرعون اعظم است!", show_alert=True)
        except Exception:
            pass
        return
    await q.answer()
    op = ADMIN_OPS.get(q.from_user.id, {})
    target_id = op.get("target_id")
    if not target_id:
        await q.answer("اول کاربر رو انتخاب کن!", show_alert=True)
        return
    db = await get_db()
    u = await get_user(db, target_id)
    if not u:
        await db.close()
        await q.answer("کاربر یافت نشد!", show_alert=True)
        return
    # ادمین کل رو نمیشه تغییر داد
    if target_id == ADMIN_ID or u.get("is_admin"):
        await db.close()
        await q.answer("نمی‌تونی XP ادمین رو تغییر بدی!", show_alert=True)
        return
    from db import add_player_xp, MAX_PLAYER_LEVEL, get_level_progress, xp_needed_for_level
    player_name = esc(u.get("first_name") or str(target_id))
    current_level = u.get("player_level", 1)
    current_xp = u.get("level_xp", 0)
    if action == "level_up":
        if current_level < MAX_PLAYER_LEVEL:
            new_level = current_level + 1
            await db.execute(
                "UPDATE users SET player_level = ?, level_xp = 0 WHERE user_id = ?",
                (new_level, target_id))
            await db.commit()
            await db.execute(
                "UPDATE users SET gold = gold + 5000, wheat = wheat + 10000 WHERE user_id = ?",
                (target_id,))
            await db.commit()
            await q.answer(f"\u2b06\ufe0f \u0633\u0637\u062d \u0628\u0647 {new_level} \u0631\u0633\u06cc\u062f!", show_alert=True)
            # V100: \u0627\u0637\u0644\u0627\u0639 \u0628\u0647 \u06a9\u0627\u0631\u0628\u0631 \u0628\u0627 \u0641\u0631\u0645\u062a \u062c\u062f\u06cc\u062f
            try:
                from handlers.v95_features import send_level_up_notification
                class FakeCtx:
                    def __init__(self, bot):
                        self.bot = bot
                fake_ctx = FakeCtx(ctx.bot)
                await send_level_up_notification(fake_ctx, target_id, new_level, 0)
            except:
                pass
        else:
            await db.close()
            await q.answer("\u06a9\u0627\u0631\u0628\u0631 \u062f\u0631 \u062d\u062f\u0627\u06a9\u062b\u0631 \u0633\u0637\u062d \u0627\u0633\u062a!", show_alert=True)
            return
    elif action == "level_down":
        if current_level > 1:
            new_level = current_level - 1
            await db.execute(
                "UPDATE users SET player_level = ?, level_xp = 0 WHERE user_id = ?",
                (new_level, target_id))
            await db.commit()
            await q.answer(f"⬇️ سطح به {new_level} رسید!", show_alert=True)
            # اطلاع به کاربر
            try:
                await ctx.bot.send_message(
                    target_id,
                    f"⬇️ <b>سطح شما کاهش یافت!</b>\n\n"
                    f"📊 سطح جدید شما: <b>{to_persian_num(new_level)}</b>/20\n"
                    f"⚠️ برخی قابلیت‌ها ممکنه قفل بشن!\n\n"
                    f"💪 ادامه بده تا دوباره بالا بری!",
                    parse_mode="HTML")
            except:
                pass
        else:
            await db.close()
            await q.answer("کاربر در حداقل سطح است!", show_alert=True)
            return
    elif action == "set_level":
        ADMIN_OPS[q.from_user.id]["action"] = "xp_set_level"
        await db.close()
        await admin_send(q,
            f"🔄 <b>ست سطح کاربر</b>\n\n"
            f"👤 کاربر: {player_name}\n"
            f"📊 سطح فعلی: {to_persian_num(current_level)}\n\n"
            f"👤 سطح جدید رو بفرست (1-70):",
            back_button("admin_users"))
        return
    else:
        # افزودن یا کم کردن XP
        xp_map = {
            "add_100": 100, "add_500": 500, "add_1000": 1000,
            "sub_100": -100, "sub_500": -500, "sub_1000": -1000,
        }
        xp_amount = xp_map.get(action, 0)
        if xp_amount == 0:
            await db.close()
            return
        new_level, leveled_up, levels_gained = await add_player_xp(db, target_id, xp_amount)
        sign = "+" if xp_amount > 0 else ""
        await q.answer(f"\u2b50 {sign}{to_persian_num(xp_amount)} XP", show_alert=False)
        # V100: \u0627\u06af\u0647 \u0633\u0637\u062d \u0628\u0627\u0644\u0627 \u0631\u0641\u062a\u060c \u067e\u06cc\u0627\u0645 \u0628\u0641\u0631\u0633\u062a
        if leveled_up and xp_amount > 0:
            try:
                from handlers.v95_features import send_level_up_notification
                class FakeCtx:
                    def __init__(self, bot):
                        self.bot = bot
                fake_ctx = FakeCtx(ctx.bot)
                await send_level_up_notification(fake_ctx, target_id, new_level, 0)
            except:
                pass
    # به‌روزرسانی اطلاعات
    u = await get_user(db, target_id)
    await db.close()
    player_level = u.get("player_level", 1) if u else 1
    level_xp = u.get("level_xp", 0) if u else 0
    xp_needed = xp_needed_for_level(player_level) if player_level < MAX_PLAYER_LEVEL else 0
    xp_percent = int((level_xp / xp_needed) * 100) if xp_needed > 0 else 100
    await admin_send(q,
        f"⭐ <b>مدیریت XP</b>\n\n"
        f"👤 کاربر: <b>{player_name}</b>\n"
        f"🆔 آیدی: <code>{target_id}</code>\n"
        f"📊 سطح: <b>{to_persian_num(player_level)}</b>/20\n"
        f"✨ XP: <code>{to_persian_num(level_xp)}</code>/<code>{to_persian_num(xp_needed)}</code> ({to_persian_num(xp_percent)}٪)\n\n"
        f"👇 عملیات مورد نظر رو انتخاب کن:",
        admin_xp_kb())



# ═══════════════════ V143: دفترچهٔ دستورات ادمین — صفر تا صد ═══════════════════
# دکمهٔ «📜 دستورات ادمین» در پنل ادمین — همهٔ دستورهای فرعون اعظم در ۵ دسته + صفحهٔ کامل

ADMIN_COMMAND_CATS = {
    "users": ("👥 مدیریت کاربران", COLOR_YELLOW, [
        ("/reset <آیدی>", "ریست کامل کاربر (منابع، ساختمان‌ها، ازدواج...)"),
        ("/jail <آیدی> <ساعت>", "زندانی‌کردن کاربر"),
        ("/unjail <آیدی>", "آزادکردن از زندان"),
        ("/freeze <آیدی> <ساعت>", "فریز کامل (هیچ کاری نمی‌تواند بکند)"),
        ("/block <آیدی>", "مسدودسازی مطلق از امپراتوری"),
        ("/unblock <آیدی>", "آزادسازی از مسدودی"),
        ("/delete <آیدی>", "حذف کامل و بی‌بازگشت کاربر"),
        ("/makeadmin <آیدی>", "اعطای مقام ادمین درون‌بازی"),
        ("/hidden <آیدی>", "پروفایل مخفی + وضعیت‌های سیستمی"),
        ("«لیست کاربران»", "پیام متنی — لیست ۴۰ نفره با وضعیت آنلاین"),
    ]),
    "economy": ("💰 منابع و اقتصاد", COLOR_GREEN, [
        ("/addgold <آیدی> <مقدار>", "افزودن طلا (با سقف ضد-اورفلو)"),
        ("/subgold <آیدی> <مقدار>", "کسر طلا"),
        ("/setcredit <آیدی> <مقدار>", "تنظیم مستقیم اعتبار"),
        ("/addwheat <آیدی> <مقدار>", "افزودن گندم"),
        ("/addstone <آیدی> <مقدار>", "افزودن سنگ"),
        ("/addwood <آیدی> <مقدار>", "افزودن چوب"),
        ("/gift <آیدی> <طلا> <اعتبار> <گندم> <سنگ>", "هدیهٔ ۴منبعیه یک‌جا"),
        ("/inflation <درصد>", "افزایش تورم جهانی قیمت‌ها"),
        ("/seize <از> <به> <مقدار>", "انتقال اجباری طلا بین دو کاربر"),
        ("/discount <آیتم> <درصد> <ساعت>", "تخفیف فروشگاه (بدون آرگومان = راهنما)"),
    ]),
    "events": ("⚔️ رویداد و نبرد", COLOR_RED, [
        ("/forcebattle <آیدی۱> <آیدی۲>", "اجبار نبرد بین دو کاربر"),
        ("/epidemic [نام] [ساعت]", "شیوع همه‌گیری در امپراتوری"),
        ("/infect <آیدی> [بیماری]", "آلوده‌کردن کاربر به بیماری پزشکی"),
        ("/hell <آیدی> <روز> [ساعت]", "رویداد جهنم فرعون"),
        ("/unhell <آیدی>", "آزادسازی از جهنم"),
    ]),
    "shadows": ("🎭 سایه‌های نیل", COLOR_BLUE, [
        ("/shadow_admin", "پنل نظارت کامل: لیست، چت مخفی، رصد زنده، دخالت پنهان، پیام ناشناس، پایان فوری، ریست"),
        ("/shadow_reset", "ریست کامل سایه‌ها + شروع هفتهٔ جدید از همین لحظه"),
        ("دکمهٔ «🎭 سایه‌ها»", "همان پنل /shadow_admin از داخل پنل ادمین"),
        ("(یادآوری)", "/find و /shadow برای همهٔ کاربران آزاد است — دستور ادمین نیست"),
    ]),
    "panel": ("🏛️ پنل و ابزار", COLOR_GRAY, [
        ("/admin یا /stats", "بازکردن پنل ادمین (فقط پیوی)"),
        ("/ping", "عیب‌یاب مطلق — بدون دیتابیس و بدون middleware"),
        ("دکمهٔ «👥 کاربران»", "ریست/زندان/فریز/مسدودی/پروفایل مخفی/XP"),
        ("دکمهٔ «💰 منابع»", "طلا/اعتبار/گندم/سنگ/چوب با دکمه"),
        ("دکمهٔ «🎮 بازی»", "فlood/جشن/خشم آپوفیس/مدیریت بیماری"),
        ("دکمهٔ «📢 پیام همگانی»", "برادکست به همهٔ کاربران"),
        ("دکمهٔ «📝 نظرات»", "خواندن و بستن بازخورد کاربران"),
        ("دکمهٔ «🏛️ قبیله‌ها»", "نظارت ۱۰۰٪: تذکر/عزل/منصوب/انحلال + لغو انتخابات"),
        ("دکمهٔ «🏷️ تخفیف»", "مدیریت تخفیف‌های فعال"),
        ("دکمهٔ «📊 آمار»", "آمار کامل امپراتوری"),
        ("دکمهٔ «🎭 سایه‌ها»", "پنل نظارت سایه‌های نیل"),
    ]),
}


def _admin_cmd_cat_kb(current=None):
    rows = [
        [IKB("👥 کاربران", "admin_cmdcat_users", COLOR_YELLOW),
         IKB("💰 اقتصاد", "admin_cmdcat_economy", COLOR_GREEN)],
        [IKB("⚔️ رویداد", "admin_cmdcat_events", COLOR_RED),
         IKB("🎭 سایه‌ها", "admin_cmdcat_shadows", COLOR_BLUE)],
        [IKB("🏛️ پنل و ابزار", "admin_cmdcat_panel", COLOR_GRAY)],
        [IKB("📜 همهٔ دستورات", "admin_cmdcat_all", COLOR_YELLOW)],
        [IKB("🔙 پنل ادمین", "admin_panel", COLOR_BLUE)],
    ]
    return KB(rows)


async def admin_commands_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V143: دفترچهٔ کامل دستورات ادمین — منوی دسته‌ای"""
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    text = (
        "📜 <b>دفترچهٔ دستورات فرعون اعظم</b> 📜\n"
        "╔══════════════════════════╗\n"
        "║  👑 صفر تا صد، بدون استثنا  ║\n"
        "╚══════════════════════════╝\n\n"
        "مجموعاً ۵ دسته است — یکی را باز کن:\n\n"
        "👥 <b>کاربران</b> — ریست، زندان، فریز، مسدودی، حذف\n"
        "💰 <b>اقتصاد</b> — طلا/منابع/هدیه/تورم/تخفیف\n"
        "⚔️ <b>رویداد</b> — نبرد اجباری، همه‌گیری، جهنم\n"
        "🎭 <b>سایه‌ها</b> — نظارت و ریست سایه‌های نیل\n"
        "🏛️ <b>پنل و ابزار</b> — همهٔ دکمه‌های پنل + عیب‌یابی\n\n"
        "💡 «📜 همهٔ دستورات» همه را در یک نگاه نشان می‌دهد."
    )
    await admin_send(q, text, _admin_cmd_cat_kb())


async def admin_commands_cat(update: Update, ctx: ContextTypes.DEFAULT_TYPE, cat: str):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("دسترسی ندارید!", show_alert=True)
        return
    await q.answer()
    if cat == "all":
        parts = ["📜 <b>همهٔ دستورات فرعون اعظم — صفر تا صد</b>\n"]
        for key in ("users", "economy", "events", "shadows", "panel"):
            title, _c, items = ADMIN_COMMAND_CATS[key]
            parts.append(f"\n{title}:\n" + "\n".join(
                f"• <code>{esc(cmd)}</code> — {esc(desc)}" for cmd, desc in items))
        parts.append("\n🌙 امپراتوری در مشت توست — با قدرت، با عدالت!")
        text = "\n".join(parts)
        if len(text) > 4000:
            mid = text.rfind("\n", 0, 3800)
            await admin_send(q, text[:mid], _admin_cmd_cat_kb())
            await q.message.reply_text(text[mid:], parse_mode="HTML",
                                       reply_markup=None)
        else:
            await admin_send(q, text, _admin_cmd_cat_kb())
        return
    info = ADMIN_COMMAND_CATS.get(cat)
    if not info:
        await admin_send(q, "❌ دسته نامعلوم!", _admin_cmd_cat_kb())
        return
    title, _c, items = info
    lines = "\n".join(f"• <code>{esc(cmd)}</code>\n   └ {esc(desc)}" for cmd, desc in items)
    text = (f"{title}\n"
            "━━━━━━━━━━━━━━━\n\n" + lines +
            "\n\n💡 فرمت را دقیقاً رعایت کن — آیدیها عددی‌اند.")
    await admin_send(q, text, _admin_cmd_cat_kb())


async def cmd_setxp(update, ctx):
    """V182 (فرمان مالک): تغییر XP کاربر توسط ادمین — ریپلای روی کاربر + /setxp عدد
    عدد مثبت = افزودن XP؛ منفی = کسر؛ اگر نتیجه سطح‌آپ شود خودکار اعلان می‌رود."""
    from db import get_db, get_user, add_player_xp, get_player_level_safe
    user = update.effective_user
    if user.id != ADMIN_ID and not (await get_user(await get_db(), user.id) or {}).get("is_admin"):
        await update.message.reply_text("🗿 فقط فرعون اعظم!")
        return
    msg = update.message
    rtm = msg.reply_to_message if msg else None
    if not (rtm and rtm.from_user):
        await msg.reply_text("🎯 الگو: روی پیام کاربر ریپلای کن و بنویس:\n<code>/setxp 500</code>\n\nعدد منفی XP را کم می‌کند.", parse_mode="HTML")
        return
    parts = (msg.text or "").split()
    if len(parts) < 2:
        await msg.reply_text("❌ عدد XP را بنویس! مثل: <code>/setxp 500</code>", parse_mode="HTML")
        return
    try:
        amt = int(parts[1].replace(",", "").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")))
    except ValueError:
        await msg.reply_text("❌ عدد نامعتبر!", parse_mode="HTML")
        return
    uid = rtm.from_user.id
    db = await get_db()
    try:
        u = await get_user(db, uid)
        if not u:
            await msg.reply_text("🚫 این کاربر در امپراطوری ثبت نیست!")
            return
        before = get_player_level_safe(u, uid)
        _nl, _up, gained = await add_player_xp(db, uid, amt)
        _u2 = await get_user(db, uid)
        after = get_player_level_safe(_u2, uid)
        await db.commit()
        emoji = "➕" if amt >= 0 else "➖"
        await msg.reply_text(
            f"🎯 <b>XP کاربر تغییر کرد!</b>\n\n"
            f"{emoji} تغییر XP: <code>{amt:+d}</code>\n"
            f"👤 کاربر: <b>{(u.get('first_name') or 'ناشناس')}</b> (<code>{uid}</code>)\n"
            f"🏅 سطح: {before} → <b>{after}</b>" + (f"\n🎉 <b>{gained} سطح بالا رفت!</b>" if gained else ""))
    finally:
        await db.close()
