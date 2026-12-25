# -*- coding: utf-8 -*-
"""
V188 (فرمان مالک): گزارش‌های جنگ نقشه — پل بین وب‌آپی مینی‌اپ و بات
وب‌آپی نتیجهٔ نبرد را در war_reports می‌نویسد؛ این تیک هر ۶۰ ثانیه
گزارش‌ها را به مهاجم و مدافع می‌فرستد (با احترام به تنظیم notif_war).
"""
import logging

logger = logging.getLogger("war_reports")


async def war_reports_tick(ctx):
    """پمپ گزارش‌های جنگ — هر ۶۰ ثانیه"""
    try:
        from db import get_db
        from config import DB_PATH
        import aiosqlite
        from utils.helpers import _setting_raw

        con = await aiosqlite.connect(DB_PATH, timeout=30)
        con.row_factory = aiosqlite.Row
        try:
            async with con.execute(
                "SELECT id, user_id, kind, body FROM war_reports WHERE sent=0 ORDER BY id LIMIT 40"
            ) as cur:
                rows = await cur.fetchall()
            for r in rows:
                uid = int(r["user_id"])
                off = False
                try:
                    off = await _setting_raw(uid, "notif_war", "on") == "off"
                except Exception:
                    off = False
                if not off:
                    try:
                        await ctx.bot.send_message(uid, r["body"], parse_mode="HTML")
                    except Exception:
                        pass
                await con.execute("UPDATE war_reports SET sent=1 WHERE id=?", (r["id"],))
                await con.commit()
            if rows:
                logger.info(f"war reports flushed: {len(rows)}")
        finally:
            await con.close()
    except Exception as e:
        logger.error(f"war_reports_tick: {e}", exc_info=True)
