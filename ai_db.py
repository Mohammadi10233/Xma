"""V132: 🧠 حافظهٔ گفتگوی هوش مصنوعی فرعون — دیتابیس کاملاً جدا با فایل جدا (ai_memory.db)

- فایل دیتابیس: ai_memory.db کنار بات (کاملاً جدا از pharaoh_empire.db)
- هر تبادل /ask (سوال کاربر + جواب فرعون) اینجا ثبت می‌شود
- برای هر کاربر فقط ۱۰۰ پیامِ آخر نگه داشته می‌شود؛ قدیمی‌ترها خودکار پاک می‌شوند
  تا دیتابیس هیچ‌وقت بزرگ نشود (AI_MEMORY_LIMIT = 100)
- موقع جواب دادن، AI_CONTEXT_MESSAGES پیامِ آخر به‌عنوان زمینهٔ گفتگو به مدل می‌رود
  تا فرعون حافظه داشته باشد و «خنگ» نماند
"""
import os
from datetime import datetime, timezone

import aiosqlite

from db import SharedConn

# مسیر فایل دیتابیس جدا (قابل بازنویسی از config.py در صورت نیاز)
try:
    from config import AI_DB_PATH as _CFG_AI_DB_PATH
    AI_DB_PATH = _CFG_AI_DB_PATH
except Exception:
    AI_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ai_memory.db")

AI_MEMORY_LIMIT = 100       # حافظهٔ ذخیره‌شده برای هر کاربر — فقط ۱۰۰ پیام آخر
AI_CONTEXT_MESSAGES = 20    # چند پیام آخر به‌عنوان زمینه به مدل فرستاده شود

_INIT_DONE = False


_ai_shared = None


async def get_ai_db():
    """اتصال دائمی مشترک حافظهٔ AI — مثل db.get_db فقط یک ترد برای همیشه (V133)"""
    global _ai_shared
    if _ai_shared is None:
        conn = await aiosqlite.connect(AI_DB_PATH, timeout=15)
        await conn.execute("PRAGMA journal_mode=DELETE")
        await conn.execute("PRAGMA synchronous=NORMAL")
        await conn.execute("PRAGMA busy_timeout=15000")
        _ai_shared = SharedConn(conn)
    return _ai_shared


async def close_ai_db():
    """بستن واقعی اتصال حافظهٔ AI (فقط خاموش‌کردن/تست)"""
    global _ai_shared
    if _ai_shared is not None:
        real = _ai_shared._conn
        _ai_shared = None
        try:
            await real.close()
        except Exception:
            pass


async def init_ai_db():
    """ساخت جدول حافظه (یک بار در استارتاپ)"""
    global _INIT_DONE
    if _INIT_DONE:
        return
    db = await get_ai_db()
    try:
        await db.execute(
            """CREATE TABLE IF NOT EXISTS ai_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )""")
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_ai_user ON ai_messages(user_id, id)")
        await db.commit()
        _INIT_DONE = True
    finally:
        await db.close()


async def add_ai_message(user_id, role, content):
    """ثبت یک پیام در حافظه + پاکسازی خودکار: برای هر کاربر فقط
    AI_MEMORY_LIMIT (۱۰۰) پیام آخر می‌ماند و بقیه حذف می‌شوند."""
    db = await get_ai_db()
    try:
        await db.execute(
            "INSERT INTO ai_messages (user_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (user_id, role, (content or "")[:4000],
             datetime.now(timezone.utc).isoformat()))
        await db.execute(
            "DELETE FROM ai_messages WHERE user_id = ? AND id NOT IN "
            "(SELECT id FROM ai_messages WHERE user_id = ? ORDER BY id DESC LIMIT ?)",
            (user_id, user_id, AI_MEMORY_LIMIT))
        await db.commit()
    finally:
        await db.close()


async def get_ai_history(user_id):
    """آخرین پیام‌های گفتگوی کاربر با فرعون — به ترتیب قدیم → جدید
    (به‌عنوان زمینه به مدل فرستاده می‌شود؛ خطا = حافظهٔ خالی، جواب همچنان کار می‌کند)"""
    try:
        db = await get_ai_db()
    except Exception:
        return []
    try:
        async with db.execute(
            "SELECT role, content FROM "
            "(SELECT role, content, id FROM ai_messages WHERE user_id = ? "
            "ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
            (user_id, AI_CONTEXT_MESSAGES)) as cur:
            rows = await cur.fetchall()
        return [{"role": r, "content": c} for r, c in rows]
    except Exception:
        return []
    finally:
        try:
            await db.close()
        except Exception:
            pass


async def ai_memory_count(user_id):
    """تعداد پیام‌های حافظهٔ یک کاربر (برای تست و پایش)"""
    db = await get_ai_db()
    try:
        async with db.execute(
            "SELECT COUNT(*) FROM ai_messages WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
        return int(row[0]) if row else 0
    finally:
        await db.close()
