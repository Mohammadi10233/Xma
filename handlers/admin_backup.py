# -*- coding: utf-8 -*-
"""V199 (فرمان مالک): پشتیبانِ دیتابیس — هیچ‌چیز نباید گم شود!
• دکمهٔ «📥 دریافت دیتابیس» در پنل ادمین → زیپِ دیتابیس‌ها همین‌حالا به پیوی می‌آید
• هر روز ساعت ۱۲:۰۰ تهران خودکار فرستاده می‌شود (+ catchupِ بوت اگر بات ظهر خاموش بود)
• ضدِ تکرار: مارکرِ روزِ تهران در user_settings(user_id='0', key='db_backup_last')
"""
import io
import logging
import os
import zipfile
from datetime import datetime, timedelta, timezone

from db import get_db

logger = logging.getLogger(__name__)

TEHRAN = timezone(timedelta(hours=3, minutes=30))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_FILES = ["pharaoh_empire.db", "shadow_chats.db"]


async def build_db_zip():
    """زیپِ دیتابیس‌ها در حافظه (بدونِ فایلِ موقت روی دیسک)"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in DB_FILES:
            p = os.path.join(ROOT, f)
            if os.path.exists(p):
                z.write(p, f)
    buf.seek(0)
    return buf


async def send_db_backup(ctx, chat_id, manual=False):
    """ارسالِ زیپِ دیتابیس به chat_id — manual=True یعنی درخواستِ دستیِ فرعون اعظم"""
    bot = getattr(ctx, "bot", ctx)
    buf = await build_db_zip()
    try:
        from config import BOT_VERSION
    except Exception:
        BOT_VERSION = "V199"
    try:
        db = await get_db()
        async with db.execute("SELECT COUNT(*) FROM users") as cur:
            n = (await cur.fetchone())[0]
        await db.close()
    except Exception:
        n = 0
    now = datetime.now(TEHRAN)
    cap = (f"🗄 پشتیبانِ دیتابیسِ فرعونی — {BOT_VERSION}\n"
           f"🗓 {now.strftime('%Y-%m-%d %H:%M')} (تهران)\n"
           f"👥 بازیکنان: {n:,}\n"
           + ("👆 درخواستِ دستیِ فرعون اعظم" if manual else "⏰ پشتیبانِ خودکارِ روزانه — همه‌چیز حفظ است 😉"))
    await bot.send_document(
        chat_id=chat_id, document=buf,
        filename=f"pharaoh_backup_{now.strftime('%Y%m%d_%H%M')}.zip",
        caption=cap)
    return now


async def db_backup_tick(ctx):
    """ساعت ۱۲ تهران + catchupِ بوت — هر روزِ تهران فقط یک‌بار"""
    try:
        from config import ADMIN_ID
        now = datetime.now(TEHRAN)
        today = now.strftime("%Y-%m-%d")
        if now.hour < 12:
            return  # هنوز ظهرِ تهران نشده — jobِ ۱۲ خودش می‌رسد
        db = await get_db()
        async with db.execute(
                "SELECT value FROM user_settings WHERE user_id='0' AND key='db_backup_last'") as cur:
            row = await cur.fetchone()
        if row and row[0] == today:
            await db.close()
            return
        await db.execute(
            "INSERT INTO user_settings (user_id,key,value) VALUES ('0','db_backup_last',?) "
            "ON CONFLICT(user_id,key) DO UPDATE SET value=excluded.value", (today,))
        await db.commit()
        await db.close()
        await send_db_backup(ctx, ADMIN_ID, manual=False)
        print(f"🗄 پشتیبانِ روزانه برای فرعون اعظم فرستاده شد ({today})")
    except Exception as e:
        logger.error(f"db_backup_tick: {e}")


# ═══ V208 (فرمان مالک): زیپِ سورسِ کامل با توضیحات — فقط در ربات ═══
_SRC_SKIP_DIRS = {"__pycache__", ".git", "tg_session", "data", "logs", "bin", ".venv", "venv", "node_modules"}


async def build_source_zip():
    """زیپِ سورسِ کاملِ پروژه در حافظه — بدونِ دیتابیس/سشن/کش"""
    buf = io.BytesIO()
    n = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in _SRC_SKIP_DIRS]
            for fn in filenames:
                if fn.endswith((".pyc", ".db", ".db-wal", ".db-shm", ".pid", ".session")):
                    continue
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, ROOT)
                try:
                    z.write(full, rel)
                    n += 1
                except Exception:
                    pass
    buf.seek(0)
    return buf, n


async def cmd_vzip(update, ctx):
    """/vzip — فقط فرعون اعظم: سورسِ کامل با توضیحات (نسخهٔ در-ربات)"""
    try:
        from config import ADMIN_ID, BOT_VERSION
    except Exception:
        return
    u = update.effective_user
    if not u or u.id != ADMIN_ID:
        return
    buf, n = await build_source_zip()
    now = datetime.now(TEHRAN)
    cap = (f"📦 سورسِ کاملِ «فراعنه» — {BOT_VERSION}\n"
           f"🗓 {now.strftime('%Y-%m-%d %H:%M')} (تهران) | 🗂 {n} فایل\n"
           "━\n"
           "👑 نسخهٔ با توضیحاتِ در-ربات؛ در کانالِ فرعون، فقط فایلِ خام بدونِ توضیحات.")
    await getattr(ctx, "bot", ctx).send_document(
        chat_id=update.effective_chat.id, document=buf,
        filename=f"Xma_{BOT_VERSION}.zip", caption=cap)
