"""V120: جعبه فرعونی XP - هر 5 ساعت در گروه‌ها (V124-FIX: هدر قدیمی میگفت ۳ ساعت)"""
import logging, random, asyncio
from datetime import datetime, timezone, timedelta
from telegram import InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import get_db, get_user, update_user, add_player_xp, get_all_groups
from utils.keyboards import IKB, COLOR_GREEN, COLOR_BLUE
from utils.helpers import to_persian_num, esc
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)

# جعبه‌های فعال: {box_id: {"chat_id": int, "xp": int, "claimed": bool, "winner": None}}
ACTIVE_XP_BOXES = {}


async def xp_box_tick(ctx):
    """ارسال جعبه فرعونی XP به همه گروه‌ها هر 3 ساعت"""
    try:
        groups = await get_all_groups()
        for chat_id in groups:
            try:
                await send_xp_box(ctx.bot, chat_id)
            except Exception as e:
                logger.error(f"XP box send error {chat_id}: {e}")
    except Exception as e:
        logger.error(f"xp_box_tick error: {e}")


async def send_xp_box(bot, chat_id):
    """ارسال جعبه فرعونی XP به یک گروه"""
    xp_amount = random.randint(50, 250)
    # V120: box_id ساده - فقط timestamp
    box_id = str(int(datetime.now(timezone.utc).timestamp()))
    text = (
        f"🎁 <b>جعبه فرعونی XP ظاهر شد!</b> 🎁 𓂀\n\n"
        f"⭐ مقدار: <b>{to_persian_num(xp_amount)} XP</b>\n\n"
        f"⚡ هرکی اول دکمه «جمع کردن» رو بزنه، این XP رو می‌گیره!\n"
        f"⏰ 5 دقیقه فرصت دارید!"
    )
    # callback_data: xpbox_{box_id}_{xp_amount}
    kb = KB([
        [IKB("🎁 جمع کردن", f"xpbox_{box_id}_{xp_amount}", COLOR_GREEN)],
    ])
    try:
        msg = await bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
    except:
        return
    ACTIVE_XP_BOXES[box_id] = {
        "chat_id": chat_id,
        "message_id": msg.message_id,
        "xp": xp_amount,
        "claimed": False,
        "winner": None,
    }
    # V199: ثبتِ دیتابیسی — تایمرِ asyncio با ری‌استارت می‌میرد؛ جدول حافظهٔ پایدار است
    try:
        _db = await get_db()
        await _ensure_xp_table(_db)
        await _db.execute(
            "INSERT OR REPLACE INTO xp_boxes (box_id, chat_id, message_id, xp, claimed, created_at) "
            "VALUES (?,?,?,?,0,?)",
            (box_id, chat_id, msg.message_id, xp_amount, datetime.now(timezone.utc).isoformat()))
        await _db.commit()
        await _db.close()
    except Exception as _e:
        logger.error(f"xp_box db insert: {_e}")
    # تایمر 5 دقیقه
    asyncio.create_task(xp_box_timeout(bot, chat_id, box_id, msg.message_id, xp_amount))


async def _ensure_xp_table(db):
    """V199: جدولِ جعبه‌ها — lazily ساخته می‌شود (بدونِ دست‌زدن به init دیتابیس)"""
    await db.execute("""CREATE TABLE IF NOT EXISTS xp_boxes (
        box_id TEXT PRIMARY KEY,
        chat_id INTEGER NOT NULL,
        message_id INTEGER NOT NULL,
        xp INTEGER DEFAULT 0,
        claimed INTEGER DEFAULT 0,
        created_at TEXT
    )""")
    await db.commit()


async def xp_box_claim(update, ctx, box_id, xp_amount=None):
    """جمع کردن جعبه فرعونی XP - V122: حذف بعد از 40 ثانیه
    V124-FIX (امنیت): مقدار XP از سرور خونده میشه نه از callback_data!
    قبلاً کلاینت دستکاری‌شده میتونست هر عددی بنویسه و XP دلخواه بگیره."""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        box = ACTIVE_XP_BOXES.get(box_id)
        if not box:
            # V199: جعبهٔ بی‌پشتوانه = تایمرش با ری‌استارت مرده — پیامِ کهنه را همین‌جا پاک کن
            try:
                await q.message.delete()
            except Exception:
                pass
            await q.answer("⏰ این جعبه منقضی شد!", show_alert=True)
            return
        xp_amount = int(box.get("xp") or 0)  # همیشه مقدار سمت سرور
        if box["claimed"]:
            winner_name = box.get("winner_name", "نامشخص")
            await q.answer(f"❌ دیر رسیدی! {winner_name} قبلا جمعش کرد!", show_alert=True)
            return
        box["claimed"] = True
        box["winner"] = user_id
        box["winner_name"] = q.from_user.first_name or "نامشخص"
        db = await get_db()
        new_level, leveled_up, _ = await add_player_xp(db, user_id, xp_amount)
        try:
            await db.execute("UPDATE xp_boxes SET claimed=1 WHERE box_id=?", (box_id,))
            await db.commit()
        except Exception:
            pass
        await db.close()
        winner_name = esc(q.from_user.first_name or "نامشخص")
        text = (
            f"🎁 <b>جعبه فرعونی XP جمع شد!</b> 🎁\n\n"
            f"🎉 <b>برنده:</b> {winner_name}\n"
            f"⭐ <b>XP دریافت شده:</b> {to_persian_num(xp_amount)}\n\n"
            f"🎊 تبریک! اولین نفری بودی که جمعش کردی!"
        )
        kb = KB([
            [IKB("✅", "noop", COLOR_BLUE)],
        ])
        try:
            await q.edit_message_text(text, reply_markup=kb, parse_mode="HTML")
        except:
            pass
        await q.answer(f"🎉 {to_persian_num(xp_amount)} XP!", show_alert=True)
        # V122: حذف پیام بعد از 40 ثانیه
        chat_id = box.get("chat_id")
        message_id = box.get("message_id")
        asyncio.create_task(_delete_xp_box_msg(ctx.bot, chat_id, message_id))
        if leveled_up:
            try:
                from handlers.v95_features import send_level_up_notification
                class FakeCtx:
                    def __init__(self, bot):
                        self.bot = bot
                fake_ctx = FakeCtx(ctx.bot)
                await send_level_up_notification(fake_ctx, user_id, new_level, 0)
            except:
                pass
    except Exception as e:
        logger.error(f"xp_box_claim error: {e}")


async def _delete_xp_box_msg(bot, chat_id, message_id):
    """V122: حذف پیام جعبه بعد از 40 ثانیه"""
    await asyncio.sleep(40)
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except:
        pass


async def xp_box_timeout(bot, chat_id, box_id, message_id, xp_amount):
    """تایم‌اوت 5 دقیقه جعبه فرعونی - V122: حذف بعد از 40 ثانیه"""
    await asyncio.sleep(300)
    box = ACTIVE_XP_BOXES.get(box_id)
    if box and not box["claimed"]:
        text = (
            f"🎁 <b>جعبه فرعونی XP ناپدید شد!</b> 🎁\n\n"
            f"⏰ زمان تمام شد!\n"
            f"😔 کسی این جعبه رو جمع نکرد!\n"
            f"⭐ مقدار از دست رفته: {to_persian_num(xp_amount)} XP"
        )
        try:
            await bot.edit_message_text(text, chat_id=chat_id, message_id=message_id, parse_mode="HTML")
        except:
            pass
        # V122: حذف بعد از 40 ثانیه
        asyncio.create_task(_delete_xp_box_msg(bot, chat_id, message_id))
    ACTIVE_XP_BOXES.pop(box_id, None)
    # V199: ردیفِ دیتابیسی هم پاک شود
    try:
        _db = await get_db()
        await _db.execute("DELETE FROM xp_boxes WHERE box_id=?", (box_id,))
        await _db.commit()
        await _db.close()
    except Exception:
        pass


async def sweep_xp_boxes(ctx):
    """V199: جاروی جعبه‌های منقضی — تایمرِ asyncio با هر ری‌استارت می‌میرد؛
    این تیکِ دیتابیسیِ هر ۵ دقیقه، هر جعبهٔ ۵ دقیقه‌گذشته‌ای را حذف می‌کند."""
    now = datetime.now(timezone.utc)
    cutoff = (now - timedelta(seconds=300)).isoformat()
    try:
        db = await get_db()
        await _ensure_xp_table(db)
        async with db.execute(
                "SELECT box_id, chat_id, message_id FROM xp_boxes "
                "WHERE claimed=0 AND created_at < ?", (cutoff,)) as cur:
            rows = await cur.fetchall()
        for r in rows:
            try:
                await ctx.bot.delete_message(chat_id=r["chat_id"], message_id=r["message_id"])
            except Exception:
                pass
            ACTIVE_XP_BOXES.pop(r["box_id"], None)
        if rows:
            await db.execute("DELETE FROM xp_boxes WHERE claimed=0 AND created_at < ?", (cutoff,))
            await db.commit()
            print(f"🧹 V199: {len(rows)} جعبهٔ منقضی پاک شد")
        await db.close()
    except Exception as e:
        logger.error(f"sweep_xp_boxes: {e}")
