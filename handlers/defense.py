"""
برج دفاعی - ارتقای پایه/دیوار/برج برای دفاع در برابر حمله لشکر
"""
import logging
from telegram import Update
from telegram.ext import ContextTypes
from db import (get_user, ensure_user, get_db, DEFENSE_PARTS, defense_upgrade_cost,
                get_defense_tower, get_defense_part_level, upgrade_defense_part, defense_total_power)
from utils.keyboards import defense_tower_kb, back_button
from utils.helpers import touch_user, to_persian_num, esc
from handlers.common import respond

logger = logging.getLogger(__name__)


async def defense_tower_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی برج دفاعی - نمایش سطح فعلی و هزینه ارتقا"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        tower = await get_defense_tower(db, user.id)
        total_power = defense_total_power(tower)
        lines = ["🗼 <b>برج دفاعی</b> 🏰\n"]
        lines.append("🎯 <b>قطعات برج:</b>\n")
        for part_key in ["base", "wall", "tower"]:
            info = DEFENSE_PARTS[part_key]
            level = tower.get(part_key, 0)
            cost = defense_upgrade_cost(part_key, level)
            lines.append(f"{info['name']} - سطح: <b>{to_persian_num(level)}/{to_persian_num(info['max_level'])}</b>")
            lines.append(f"   🪙 {to_persian_num(cost['gold'])} | 🪨 {to_persian_num(cost['stone'])} | "
                         f"🪵 {to_persian_num(cost['wood'])} | 🌾 {to_persian_num(cost['wheat'])}")
            lines.append(f"   💪 قدرت: {to_persian_num(info['power_per_level'] * level)}")
            lines.append("")
        lines.append(f"🛡️ <b>قدرت دفاعی کل:</b> <code>{to_persian_num(total_power)}</code>")
        lines.append("\n💡 برج دفاعی در برابر حمله لشکر از شما محافظت می‌کند.")
        await db.close()
        await respond(update, ctx, "\n".join(lines), defense_tower_kb(), is_important=True)
    except Exception as e:
        logger.error(f"defense_tower_menu error: {e}", exc_info=True)


async def defense_upgrade_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, part: str):
    """ارتقای یک بخش برج دفاعی"""
    try:
        q = update.callback_query
        user = update.effective_user
        info = DEFENSE_PARTS.get(part)
        if not info:
            await q.answer("بخش نامعتبر!", show_alert=True)
            return
        db = await get_db()
        success, msg, new_level = await upgrade_defense_part(db, user.id, part)
        await db.close()
        if success:
            await q.answer(f"🎉 {info['name']} به سطح {to_persian_num(new_level)} ارتقا یافت!", show_alert=False)
            # نمایش مجدد منو
            await defense_tower_menu_callback(update, ctx)
        else:
            await q.answer(f"❌ {msg}", show_alert=True)
    except Exception as e:
        logger.error(f"defense_upgrade error: {e}", exc_info=True)
        try:
            await update.callback_query.answer("❌ خطا!", show_alert=True)
        except:
            pass
