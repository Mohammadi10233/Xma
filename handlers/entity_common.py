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

# ═══════════ V214: موتورِ انرژیِ خون‌آشام/گرگینه (فرمانِ مالک) ═══════════

async def _ensure_energy_cols(db):
    for _col, _ddl in (("energy_pct", "REAL DEFAULT 1000.0"),
                       ("hunt_lock_until", "TEXT"),
                       ("hunt_lock_kind", "TEXT DEFAULT ''")):
        try:
            await db.execute(f"ALTER TABLE entity_users ADD COLUMN {_col} {_ddl}")
        except Exception:
            pass


async def energy_info(db, user_id):
    """(energy, lock_until, lock_kind, restored) — قفلِ منقضی خودکار بازیابی می‌شود (۱۰۰۰٪)"""
    await _ensure_energy_cols(db)
    from datetime import datetime as _dt, timezone as _tz
    _cur = await db.execute("SELECT energy_pct, hunt_lock_until, hunt_lock_kind FROM entity_users WHERE user_id=?",
                            (int(user_id),))
    row = await _cur.fetchone()
    e = float(row[0]) if row and row[0] is not None else float(config.ENERGY_MAX)
    lu = row[1] if row else None
    lk = (row[2] or "") if row else ""
    restored = False
    if lu:
        try:
            if _dt.now(_tz.utc) >= _dt.fromisoformat(lu):
                e = float(config.ENERGY_MAX)
                lu, lk, restored = None, "", True
                await db.execute("UPDATE entity_users SET energy_pct=?, hunt_lock_until=NULL, hunt_lock_kind='' "
                                 "WHERE user_id=?", (e, int(user_id)))
                await db.commit()
        except Exception:
            pass
    return e, lu, lk or "", restored


async def energy_spend(db, user_id, amount, lock_kind):
    """کاهشِ انرژی؛ رسیدن به صفر ← قفلِ تصادفیِ ۲-۵ روزه. برمی‌گرداند (energy, lock_days|None)"""
    await _ensure_energy_cols(db)
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz
    _cur = await db.execute("SELECT energy_pct FROM entity_users WHERE user_id=?", (int(user_id),))
    row = await _cur.fetchone()
    e = float(row[0]) if row and row[0] is not None else float(config.ENERGY_MAX)
    e = max(0.0, e - max(0.0, float(amount)))
    if e <= 0.0:
        days = int(random.randint(*config.ENERGY_LOCK_DAYS))
        until = (_dt.now(_tz.utc) + _td(days=days)).isoformat()
        await db.execute("UPDATE entity_users SET energy_pct=0, hunt_lock_until=?, hunt_lock_kind=? "
                         "WHERE user_id=?", (until, str(lock_kind), int(user_id)))
        await db.commit()
        return 0.0, days
    await db.execute("UPDATE entity_users SET energy_pct=? WHERE user_id=?", (e, int(user_id)))
    await db.commit()
    return e, None


async def entity_energy_tick(db, ctx=None):
    """هر ساعت: زوالِ ۵-۲۵٪ بی‌صدا + قفلِ خودکارِ صفرها + بازگشتِ ۱۰۰۰٪ قفل‌هایِ تمام‌شده"""
    try:
        await _ensure_energy_cols(db)
        from datetime import datetime as _dt, timedelta as _td, timezone as _tz
        now = _dt.now(_tz.utc)
        _cur = await db.execute("SELECT user_id, energy_pct, hunt_lock_until, hunt_lock_kind FROM entity_users "
                                "WHERE race IN ('vampire','werewolf')")
        rows = await _cur.fetchall()
        for (uid, e, lu, lk) in rows:
            try:
                e = float(e) if e is not None else float(config.ENERGY_MAX)
                if lu:
                    expired = False
                    try:
                        expired = now >= _dt.fromisoformat(lu)
                    except Exception:
                        expired = True
                    if expired:
                        await db.execute("UPDATE entity_users SET energy_pct=?, hunt_lock_until=NULL, "
                                         "hunt_lock_kind='' WHERE user_id=?", (float(config.ENERGY_MAX), int(uid)))
                        await db.commit()
                        if ctx:
                            try:
                                await ctx.bot.send_message(
                                    int(uid), "⚡ <b>انرژیِ شبانه‌ات دوباره ۱۰۰۰٪ شد!</b>\n"
                                    "شکارِ کاربران (و اگر شکارچی فرسوده‌ات کرده بود، شکارِ انفرادی هم) باز شد — شب مالِ توست! 🌙",
                                    parse_mode="HTML")
                            except Exception:
                                pass
                    continue
                # V215 (فرمان مالک): زوالِ خودکار فقط ۰۸:۰۰ تا ۲۱:۰۰ تهران — شب آرام است
                _h = (now.timestamp() + 3.5 * 3600) // 3600 % 24
                if not (8 <= _h < 21):
                    continue
                decay = float(random.uniform(*config.ENERGY_DECAY_PER_HOUR))
                ne = max(0.0, e - decay)
                if ne <= 0.0:
                    days = int(random.randint(*config.ENERGY_LOCK_DAYS))
                    until = (now + _td(days=days)).isoformat()
                    kind = "users"  # زوالِ عادی/گل ← فقط شکارِ کاربران قفل می‌شود
                    await db.execute("UPDATE entity_users SET energy_pct=0, hunt_lock_until=?, hunt_lock_kind=? "
                                     "WHERE user_id=?", (until, kind, int(uid)))
                    await db.commit()
                    if ctx:
                        try:
                            await ctx.bot.send_message(
                                int(uid), "🪫 <b>انرژیِ تو صفر شد!</b> (زوالِ طبیعیِ شب)\n"
                                f"⏳ {days} روز شکارِ کاربران ممنوع است — شکارِ انفرادی باز است.\n"
                                "⚡ بعد از آن انرژی خودکار ۱۰۰۰٪ برمی‌گردد.", parse_mode="HTML")
                        except Exception:
                            pass
                else:
                    await db.execute("UPDATE entity_users SET energy_pct=? WHERE user_id=?", (ne, int(uid)))
                    await db.commit()
            except Exception:
                continue
    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"entity_energy_tick: {e}")
