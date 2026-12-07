# -*- coding: utf-8 -*-
"""V181 موج ۳۰ — هستهٔ مشترک سیستم‌های منتقل‌شده از جاویدان به فانی
فرمان مالک: «از این به بعد دنیای جاویدان نداریم» — موجودیت/شکار/باغ حالا فانی‌اند.
این ماژول قطعات مشترک سیستم‌های پورت‌شده است: اعلام گروه اصلی، نمایش نام، XP،
سقف امتیاز ساعتی، گیت سطح فانی و کمک‌ارزهای فانی."""
import asyncio
import logging
from datetime import datetime, timezone

import config
from config import ADMIN_ID
from db import get_db, get_user, add_player_xp, settings_get, settings_set
from utils.helpers import esc
from utils.helpers import send_with_auto_delete

# ═══ V202-FREEZEFIX ═══
# آیین‌های موجودیت‌ها (نیشِ خون‌آشام/گرگینه، جادوی جادوگر) ۶ اتفاق × ۱۰ ثانیه‌اند؛
# اگر هندلر «منتظرِ» آیین بماند، هر چه در آن مسیر بلوک/کِش بیاید تجربهٔ «توقفِ کلِ بات» می‌شود.
# راه‌حل: آیین در تسکِ مستقل (fire-and-forget) اجرا می‌شود — هندلر همان لحظه برمی‌گردد،
# صفِ آپدیت‌ها آزاد می‌ماند و پاک‌سازیِ ACTIVE_* هم در callback پایانِ تسک انجام می‌شود.
RITUAL_TASKS: set = set()


def spawn_ritual(coro):
    """آیینِ ۶۰ثانیه‌ای را در تسکِ مستقل می‌سازد — برگرداندنِ تسک برای track/گزارشِ خطا"""
    t = asyncio.create_task(coro)
    RITUAL_TASKS.add(t)
    t.add_done_callback(_ritual_done)
    return t


def _ritual_done(t):
    RITUAL_TASKS.discard(t)
    if t.cancelled():
        return
    exc = t.exception()
    if exc is not None:
        logging.getLogger(__name__).error("entity ritual task failed: %s", exc, exc_info=exc)

logger = logging.getLogger(__name__)

# ─── کش تنظیمات و گروه اصلی ───
_settings_cache = {}


def settings_get_sync(key, default=None):
    """خواندن همگام از کش (در استارتاپ پر می‌شود)"""
    return _settings_cache.get(key, default)


async def load_settings_cache():
    db = await get_db()
    try:
        async with db.execute("SELECT key, value FROM settings") as cur:
            async for k, v in cur:
                _settings_cache[k] = v
    finally:
        await db.close()


async def bind_main_group(chat_id):
    db = await get_db()
    try:
        await settings_set(db, "main_group_id", str(chat_id))
        await db.commit()
    finally:
        await db.close()
    _settings_cache["main_group_id"] = str(chat_id)
    config.MAIN_GROUP_ID = chat_id


def get_main_group_id():
    """آیدی عددی گروه اصلی (settings → config → None)"""
    return settings_get_sync("main_group_id")


async def entity_announce(ctx, text, priority="normal"):
    """اعلام عمومی — فقط در گروه اصلی و فقط با حذف خودکار (قانون ضداسپم)"""
    gid = get_main_group_id()
    if not gid:
        return False
    try:
        await send_with_auto_delete(ctx.bot, int(gid), text, priority=priority)
        return True
    except Exception as e:
        logger.debug(f"entity_announce skip: {e}")
        return False


async def get_display_name(db, user_id):
    async with db.execute("SELECT first_name, username FROM users WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
    if row and row[0]:
        return esc(row[0])
    return f"فرعون #{user_id}"


async def add_entity_xp(db, user_id, xp_amount):
    """XP فانی برای سیستم‌های منتقل‌شده (شکار/موجودیت) — همان موتور سطح فانی"""
    return await add_player_xp(db, user_id, xp_amount)


# ─── سقف امتیاز «دیگر موارد» (در حافظه — سقف ۲۰ در هر ساعت) ───
_OTHER_SCORE_STATE = {}


async def _add_other_score(db, user_id, pts):
    now = datetime.now(timezone.utc)
    hk = now.strftime("%Y%m%d%H")
    cur_key, cur_pts = _OTHER_SCORE_STATE.get(user_id, (None, 0))
    if cur_key != hk:
        cur_pts = 0
        _OTHER_SCORE_STATE[user_id] = (hk, 0)
    room = max(0, config.ENTITY_SCORE_OTHER_CAP - cur_pts)
    granted = min(int(pts), room)
    if granted:
        _OTHER_SCORE_STATE[user_id] = (hk, cur_pts + granted)
        from db import add_activity_score
        await add_activity_score(db, "mortal", user_id, granted)
    return granted


# ─── گیت سطح فانی برای سیستم‌های منتقل‌شده ───
async def entity_level_gate(update, ctx, user_id, req_level):
    """دروازهٔ سطح فانی — اگر سطح کم باشد پیام قفل می‌دهد و False برمی‌گرداند"""
    if user_id == ADMIN_ID:
        return True
    db = await get_db()
    try:
        u = await get_user(db, user_id)
        lvl = (u.get("player_level", 1) if u else 1)
        if u and u.get("is_admin"):
            return True
    finally:
        await db.close()
    if lvl >= req_level:
        return True
    txt = (f"🔒 <b>این بخش در سطح {req_level} باز می‌شود!</b> 🔒\n\n"
           f"سطح فعلی تو: <b>{lvl}</b> — <b>{req_level - lvl}</b> سطح مانده.\n"
           "با کوئیز، شعار، نبرد و اهرام XP بگیر و سریع‌تر بالا بیا! 🗿")
    if update.callback_query:
        try:
            await update.callback_query.answer(txt[:190], show_alert=True)
        except Exception:
            pass
    elif update.message:
        try:
            await update.message.reply_text(txt, parse_mode="HTML")
        except Exception:
            pass
    return False


# ─── ارزهای فانی برای سیستم‌های منتقل‌شده (ضد منفی/سرریز) ───
SQLITE_INT_MAX = 9_223_372_036_854_775_807
MORTAL_CURS = ("gold", "wheat", "stone", "wood", "credit")


async def grant_mortal_currencies(db, user_id, **deltas):
    """اعطای ارز فانی به کاربر (فقط gold/wheat/stone/wood/credit) — سقف ۶۴بیت"""
    clean = {}
    for k, v in deltas.items():
        if k in MORTAL_CURS and v:
            try:
                clean[k] = max(0, int(v))
            except (TypeError, ValueError):
                continue
    if not clean:
        return
    sets = ", ".join(
        f"{k} = CAST(MIN({SQLITE_INT_MAX}, CAST({k} AS INTEGER) + ?) AS INTEGER)"
        for k in clean)
    vals = list(clean.values()) + [user_id]
    await db.execute(f"UPDATE users SET {sets} WHERE user_id = ?", vals)


async def take_mortal_currency(db, user_id, cur, amount):
    """برداشت امن یک ارز فانی؛ None = موجودی ناکافی؛ در غیر این صورت مقدار برداشته‌شده"""
    if cur not in MORTAL_CURS:
        return None
    try:
        amount = int(amount)
    except (TypeError, ValueError):
        return None
    if amount <= 0:
        return 0
    async with db.execute(f"SELECT {cur} FROM users WHERE user_id = ?", (user_id,)) as c:
        row = await c.fetchone()
    have = (row[0] or 0) if row else 0
    if have < amount:
        return None
    await db.execute(f"UPDATE users SET {cur} = {cur} - ? WHERE user_id = ?", (amount, user_id))
    return amount


def is_night_now():
    """شب امپراطوری: 18 تا 6 (ایران UTC+3:30)"""
    h = int((datetime.now(timezone.utc).timestamp() + 3.5 * 3600) // 3600) % 24
    return h >= 18 or h < 6
