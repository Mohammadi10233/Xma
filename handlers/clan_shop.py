"""
هلپرهای آیتم‌های ویژه قبیله — V139
=====================================================
V139: فروشگاه اختصاصی قبیله حذف شد (درخواست مالک: «همون فروشگاه اصلی کافیه»).
از این فایل فقط هلپرهای مشترک باقی مانده است:
  - has_active_item / has_item_consumable / consume_item  → ماسک ناشناس و جوهر مقدس
    (این دو آیتم حالا از فروشگاه اصلی /shop بخش «قبیله‌ای» خریداری می‌شوند)
  - is_shop_locked → قفل فروشگاه اصلی توسط فرعون قبیله (نجبا/دربار آزادند)
  - gov_shop_expire_tick → انقضای خودکار آیتم‌های زمان‌دار (ماسک و...)
"""
import logging
from datetime import datetime, timezone
from db import get_db

logger = logging.getLogger(__name__)


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat()


# ==================== کمکی‌های آیتم ====================
async def has_active_item(db, user_id, item_key):
    """آیتم زمان‌دار فعال"""
    async with db.execute(
        "SELECT 1 FROM clan_shop_purchases WHERE user_id = ? AND item_key = ? AND is_active = 1 AND "
        "(expires_at IS NULL OR expires_at > ?) LIMIT 1",
        (user_id, item_key, _iso(_now()))) as cur:
        return await cur.fetchone() is not None


async def has_item_consumable(db, user_id, item_key):
    """آیتم مصرفی خریداری‌شده و هنوز مصرف نشده (آخرین خرید مصرف‌نشده)"""
    async with db.execute(
        "SELECT id FROM clan_shop_purchases WHERE user_id = ? AND item_key = ? AND is_active = 1 "
        "ORDER BY id DESC LIMIT 1", (user_id, item_key)) as cur:
        return await cur.fetchone() is not None


async def consume_item(db, user_id, item_key):
    """مصرف آیتم مصرفی — آخرین خرید فعال را غیرفعال می‌کند"""
    await db.execute(
        "UPDATE clan_shop_purchases SET is_active = 0 WHERE id = "
        "(SELECT id FROM clan_shop_purchases WHERE user_id = ? AND item_key = ? AND is_active = 1 ORDER BY id DESC LIMIT 1)",
        (user_id, item_key))
    await db.commit()


async def is_shop_locked(db, clan_id):
    async with db.execute("SELECT is_locked FROM clan_shop_lock WHERE clan_id = ?",
                          (str(clan_id),)) as cur:
        row = await cur.fetchone()
    return bool(row and row[0])


# ==================== انقضای آیتم‌ها (بخش ۲۴ بند ۵) ====================
async def gov_shop_expire_tick(ctx):
    """آیتم‌های منقضی خودکار غیرفعال می‌شوند (ماسک ناشناس و دیگر آیتم‌های زمان‌دار)"""
    try:
        db = await get_db()
        await db.execute(
            "UPDATE clan_shop_purchases SET is_active = 0 "
            "WHERE is_active = 1 AND expires_at IS NOT NULL AND expires_at <= ?",
            (_iso(_now()),))
        await db.commit()
        await db.close()
    except Exception as e:
        logger.error(f"gov_shop_expire_tick error: {e}")
