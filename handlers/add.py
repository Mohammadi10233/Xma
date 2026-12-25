"""
دستور اهدا منابع به کاربران دیگر
/add gold|wheat|stone|wood to <id> <amount>
مثال: /add gold to 123456789 500
"""
import logging
from telegram import Update
from telegram.ext import ContextTypes
from db import get_user, ensure_user, update_user, get_db
from utils.helpers import touch_user, to_persian_num, esc
from config import ADMIN_ID
from handlers.common import respond

logger = logging.getLogger(__name__)

# منابع قابل اهدا
GIFTABLE_RESOURCES = {
    "gold":  {"name": "🪙 طلا",  "field": "gold"},
    "wheat": {"name": "🌾 گندم", "field": "wheat"},
    "stone": {"name": "🪨 سنگ",  "field": "stone"},
    "wood":  {"name": "🪵 چوب",  "field": "wood"},
}


async def cmd_add(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """اهدا منبع به کاربر دیگر
    فرمت: /add gold to <id> <amount>
    """
    try:
        user = update.effective_user
        from utils.helpers import send_typing_action
        await send_typing_action(update, ctx)
        # پارس کردن دستور
        text = (update.message.text or "").strip()
        parts = text.split()
        # /add gold to 123 500  => 5 parts
        if len(parts) < 5:
            await update.message.reply_text(
                "⚠️ <b>فرمت نادرست!</b>\n\n"
                "📌 نمونه صحیح:\n"
                "<code>/add gold to 123456789 500</code>\n\n"
                "💰 منابع قابل اهدا: <code>gold</code>, <code>wheat</code>, <code>stone</code>, <code>wood</code>",
                parse_mode="HTML"
            )
            return
        resource = parts[1].lower()
        if resource not in GIFTABLE_RESOURCES:
            await update.message.reply_text(
                "⚠️ <b>منبع نامعتبر!</b>\n\n"
                "💰 منابع قابل اهدا: <code>gold</code>, <code>wheat</code>, <code>stone</code>, <code>wood</code>",
                parse_mode="HTML"
            )
            return
        if parts[2].lower() != "to":
            await update.reply_text(
                "⚠️ فرمت نادرست! کلمه «to» الزامی است.\n"
                "نمونه: <code>/add gold to 123456789 500</code>",
                parse_mode="HTML"
            ) if False else await update.message.reply_text(
                "⚠️ فرمت نادرست! کلمه «to» الزامی است.\n"
                "نمونه: <code>/add gold to 123456789 500</code>",
                parse_mode="HTML"
            )
            return
        try:
            target_id = int(parts[3])
            amount = int(parts[4])
        except ValueError:
            await update.message.reply_text(
                "⚠️ آیدی و مقدار باید عدد باشند!\n"
                "نمونه: <code>/add gold to 123456789 500</code>",
                parse_mode="HTML"
            )
            return
        if amount <= 0:
            await update.message.reply_text("⚠️ مقدار باید بیشتر از صفر باشد!", parse_mode="HTML")
            return
        if target_id == user.id:
            await update.message.reply_text("🤣 نمی‌تونی به خودت اهدا کنی!", parse_mode="HTML")
            return
        # بررسی کاربر مبدا و مقصد
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        target = await get_user(db, target_id)
        if not target:
            await db.close()
            await update.message.reply_text(
                f"❌ کاربر با آیدی <code>{to_persian_num(target_id)}</code> یافت نشد!",
                parse_mode="HTML"
            )
            return
        field = GIFTABLE_RESOURCES[resource]["field"]
        res_name = GIFTABLE_RESOURCES[resource]["name"]
        # بررسی موجودی کافی
        if u.get(field, 0) < amount:
            await db.close()
            await update.message.reply_text(
                f"❌ موجودی شما کافی نیست!\n"
                f"💰 {res_name} شما: <code>{to_persian_num(u.get(field, 0))}</code>\n"
                f"📝 درخواستی: <code>{to_persian_num(amount)}</code>",
                parse_mode="HTML"
            )
            return
        # انجام اهدا
        await update_user(db, user.id, **{field: u[field] - amount})
        await update_user(db, target_id, **{field: target.get(field, 0) + amount})
        await db.commit()
        await db.close()
        # پیام به اهداکننده
        target_name = esc(target.get("first_name") or str(target_id))
        sender_text = (
            f"✅ <b>اهدا موفق!</b>\n\n"
            f"💰 {res_name}: <code>{to_persian_num(amount)}</code>\n"
            f"👤 به: <b>{target_name}</b> (<code>{to_persian_num(target_id)}</code>)\n"
            f"📉 باقیمانده شما: <code>{to_persian_num(u[field] - amount)}</code>"
        )
        await update.message.reply_text(sender_text, parse_mode="HTML")
        # پیام به گیرنده
        sender_name = esc(u.get("first_name") or str(user.id))
        receiver_text = (
            f"🎁 <b>اهدا دریافت کردید!</b>\n\n"
            f"💰 {res_name}: <code>{to_persian_num(amount)}</code>\n"
            f"👤 از: <b>{sender_name}</b> (<code>{to_persian_num(user.id)}</code>)\n"
            f"📈 جمع جدید شما: <code>{to_persian_num(target.get(field, 0) + amount)}</code>"
        )
        try:
            await ctx.bot.send_message(target_id, receiver_text, parse_mode="HTML")
        except Exception as e:
            logger.warning(f"Cannot send gift notification to {target_id}: {e}")
    except Exception as e:
        logger.error(f"cmd_add error: {e}", exc_info=True)
        try:
            await update.message.reply_text(f"❌ خطا: {e}", parse_mode="HTML")
        except:
            pass
