# -*- coding: utf-8 -*-
"""V181 موج ۳۰: لیدربورد ۳۰ روزهٔ فانی (پورت از بخش فانی لیدربورد سابق)
فرمان دقیق مالک: 50 امتیاز هر ارتقای سطح • 10 امتیاز هر برد نبرد • 2 امتیاز هر ساعت فعالیت •
1 امتیاز هر برداشت کامل • 0-20 امتیاز در ساعت «دیگر موارد» (شکار موفق +3)
جوایز نفرات 1-3 از config.MORTAL_LB_REWARDS — دورهٔ ۳۰ روزه با طراحی دفتر فرعون"""
import logging
from datetime import datetime, timedelta, timezone

from telegram import Update
from telegram.ext import ContextTypes

import config
from config import ADMIN_ID
from db import (get_db, get_user, update_user, add_activity_score, hour_key_now)
from handlers.entity_common import get_display_name, get_main_group_id
from utils.helpers import en_num, esc, format_big, send_with_auto_delete
from handlers.common import safe_edit_send

logger = logging.getLogger(__name__)

# کش سبک ساعتی (ضد CPU: بدون SELECT در هر پیام)
_MORTAL_HOUR_KEYS = {}


# ==================== موتور امتیاز فانی ====================

async def activity_hour_tick(db, user_id):
    """2 امتیاز هر ساعت فعالیت — بازی یا گروه اصلی، فرقی ندارد (تک‌دنیایی)"""
    hk = hour_key_now()
    if _MORTAL_HOUR_KEYS.get(user_id) == hk:
        return
    _MORTAL_HOUR_KEYS[user_id] = hk
    if len(_MORTAL_HOUR_KEYS) > 20000:
        _MORTAL_HOUR_KEYS.clear()
    await add_activity_score(db, "mortal", user_id, config.MORTAL_SCORE_ACTIVE_HOUR)


async def mortal_level_up_score(db, user_id, levels_gained):
    """50 امتیاز هر ارتقای سطح فانی"""
    if levels_gained > 0:
        await add_activity_score(db, "mortal", user_id, config.MORTAL_SCORE_LEVEL_UP * levels_gained)


async def mortal_battle_win_score(db, user_id):
    """10 امتیاز هر نبرد برده"""
    await add_activity_score(db, "mortal", user_id, config.MORTAL_SCORE_BATTLE_WIN)


async def mortal_collect_score(db, user_id):
    """1 امتیاز هر برداشت ساختمان (ساعتی، ضداسپم)"""
    hk = hour_key_now()
    key = f"collect_{user_id}"
    if _MORTAL_HOUR_KEYS.get(key) == hk:
        return
    _MORTAL_HOUR_KEYS[key] = hk
    await add_activity_score(db, "mortal", user_id, config.MORTAL_SCORE_COLLECT)


# ==================== نمایش لیدربورد ====================

async def get_active_period_id(db, kind):
    async with db.execute(
        "SELECT id FROM mortal_periods WHERE kind = ? AND status = 'active' ORDER BY id DESC LIMIT 1",
        (kind,)) as cur:
        row = await cur.fetchone()
    return row[0] if row else None


async def _top_scores(db, kind, limit=20):
    pid = await get_active_period_id(db, kind)
    if not pid:
        return pid, []
    async with db.execute(
        "SELECT user_id, score FROM mortal_scores WHERE period_id = ? AND kind = ? AND score > 0 "
        "ORDER BY score DESC LIMIT ?", (pid, kind, limit)) as cur:
        rows = await cur.fetchall()
    return pid, rows


async def mortal_lb_view(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """لیدربورد ۳۰ روزهٔ فانی — جوایز از config تا هیچ‌وقت با پرداخت یکی نباشد"""
    user = update.effective_user
    db = await get_db()
    try:
        pid, rows = await _top_scores(db, "mortal", config.MORTAL_LB_TOP_N)
        lines = [
            "🏺 <b>لیدربورد 30 روزهٔ امپراطوری</b> 🏺\n",
            "📊 امتیازها: ارتقای سطح 50 • نبرد برده 10 • هر ساعت فعالیت 2 • برداشت 1 • شکار موفق 3\n",
            "👑 جوایز پایان دوره:",
        ]
        for rank in (1, 2, 3):
            rw = config.MORTAL_LB_REWARDS.get(rank)
            medal = {1: "🥇", 2: "🥈", 3: "🥉"}[rank]
            if rw:
                lines.append(f"{medal} {_fmt_reward(rw)}")
        lines.append("")
        if not rows:
            lines.append("هنوز امتیازی ثبت نشده — فعالیت کن!")
        for i, (uid, score) in enumerate(rows, 1):
            medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(i, f"{en_num(i)}.")
            lines.append(f"{medal} {esc(await get_display_name(db, uid))} — {en_num(score)} امتیاز")
        ends = await _period_ends(db, "mortal")
        if ends:
            days = max(0, (ends - datetime.now(timezone.utc)).days)
            lines.append(f"\n⏳ {en_num(days)} روز تا پایان دوره")
        from utils.keyboards import main_menu_pm, IKB, COLOR_BLUE
        u = await get_user(db, user.id)
        kb = main_menu_pm(bool(u and (u.get("is_admin") or user.id == ADMIN_ID)),
                          await _safe_level(db, user.id))
        # V192 (UX-2): صفحهٔ لیدربورد هم دکمهٔ 🔙 استاندارد داشته باشد (هماهنگ با بقیهٔ صفحات)
        try:
            from telegram import InlineKeyboardMarkup
            _rows = list(kb.inline_keyboard)
            _rows.append([IKB("🔙", "main_menu", COLOR_BLUE)])
            kb = InlineKeyboardMarkup(_rows)
        except Exception:
            pass
        await safe_edit_send(update, "\n".join(lines), kb)
    finally:
        await db.close()


async def _safe_level(db, user_id):
    from db import get_player_level_safe
    u = await get_user(db, user_id)
    return get_player_level_safe(u, user_id) if u else 1


async def _period_ends(db, kind):
    async with db.execute(
        "SELECT ends_at FROM mortal_periods WHERE kind = ? AND status = 'active' ORDER BY id DESC LIMIT 1",
        (kind,)) as cur:
        row = await cur.fetchone()
    if not row:
        return None
    try:
        return datetime.fromisoformat(row[0])
    except Exception:
        return None


# ==================== بستن دوره و پرداخت جوایز ====================

async def close_expired_periods(db, bot):
    """تیک ساعتی — هر دورهٔ منقضی بسته و دورهٔ تازه باز می‌شود (idempotent)"""
    now = datetime.now(timezone.utc).isoformat()
    async with db.execute(
        "SELECT id, kind FROM mortal_periods WHERE status = 'active' AND ends_at <= ?", (now,)) as cur:
        expired = await cur.fetchall()
    for pid, kind in expired:
        # قفل نرم: اگر دو تیک همزمان رسید، فقط یکی می‌بندد
        cur = await db.execute(
            "UPDATE mortal_periods SET status = 'closing' WHERE id = ? AND status = 'active'", (pid,))
        if cur.rowcount != 1:
            continue
        await db.commit()
        try:
            rewards_text = await _pay_rewards(db, bot, pid, kind)
            await db.execute(
                "UPDATE mortal_periods SET status = 'closed', closed_at = ?, rewards_given = ? WHERE id = ?",
                (now, rewards_text, pid))
            # دورهٔ تازه فوراً باز می‌شود (لیدربورد همیشه دورهٔ فعال دارد)
            await db.execute(
                "INSERT INTO mortal_periods (kind, started_at, ends_at, status) VALUES (?, ?, ?, 'active')",
                (kind, now, (datetime.now(timezone.utc) + timedelta(days=config.MORTAL_LB_CYCLE_DAYS)).isoformat()))
            await db.commit()
        except Exception as e:
            logger.error(f"period close error kind={kind} pid={pid}: {e}", exc_info=True)
            await db.execute("UPDATE mortal_periods SET status = 'active' WHERE id = ? AND status = 'closing'", (pid,))
            await db.commit()
            return


def _fmt_reward(r):
    icon_map = {"gold": "💰", "wheat": "🌾", "stone": "🪨", "wood": "🪵", "credit": "⭐"}
    parts = []
    for k, v in r.items():
        if k in ("title", "title_days"):
            continue
        parts.append(f"{icon_map.get(k, '')}{format_big(v)}")
    if r.get("title"):
        parts.append(f"لقب «{r['title']}»")
    return " + ".join(parts)


async def _pay_rewards(db, bot, pid, kind):
    """پرداخت جوایز نفرات 1-3 + اعلام — اعداد دقیق فرمان مالک"""
    async with db.execute(
        "SELECT user_id, score FROM mortal_scores WHERE period_id = ? AND kind = ? AND score > 0 "
        "ORDER BY score DESC LIMIT 3", (pid, kind)) as cur:
        top3 = await cur.fetchall()
    now = datetime.now(timezone.utc).isoformat()
    rewards_map = config.MORTAL_LB_REWARDS
    lines = []
    for i, (uid, score) in enumerate(top3, 1):
        rw = rewards_map.get(i)
        if not rw:
            continue
        name = await get_display_name(db, uid)
        medal = {1: "🥇", 2: "🥈", 3: "🥉"}[i]
        lines.append(f"{medal} {name} — {en_num(score)} امتیاز — {_fmt_reward(rw)}")
        u = await get_user(db, uid)
        if u:
            upd = {}
            for k in ("gold", "wheat", "stone", "wood"):
                if k in rw:
                    upd[k] = (u[k] or 0) + rw[k]
            if upd:
                await update_user(db, uid, **upd)
            if rw.get("title"):
                try:
                    from shadow_db import grant_title
                    await grant_title(db, uid, rw["title"], days=rw.get("title_days", 30),
                                      reason="لیدربورد ۳۰ روزهٔ امپراطوری")
                except Exception:
                    pass
        try:
            await bot.send_message(
                uid, f"🏆 <b>پایان دورهٔ لیدربورد 30 روزه</b>\n\n{medal} رتبهٔ <b>{en_num(i)}</b> با {en_num(score)} امتیاز!\n\n🎁 جایزه‌ات:\n{_fmt_reward(rw)}\n\nنیشت نگه‌دار، دورهٔ تازه شروع شد! 😌",
                parse_mode="HTML")
        except Exception:
            pass
    text = ("\n".join(lines)) if lines else "بدون شرکت‌کنندهٔ امتیازدار"
    # اعلام عمومی: یک پیام کوتاه در گروه اصلی (حذف خودکار)
    try:
        await send_with_auto_delete(
            bot, int(get_main_group_id() or 0),
            f"🏆 <b>پایان دورهٔ 30 روزهٔ امپراطوری 🏺</b>\n{text}",
            priority="important")
    except Exception:
        pass
    return text


async def ensure_periods(db):
    """اگر هیچ دورهٔ فعالی نیست، دورهٔ تازه باز می‌شود (استارتاپ/تیک)"""
    now = datetime.now(timezone.utc)
    async with db.execute(
        "SELECT id FROM mortal_periods WHERE kind = 'mortal' AND status = 'active' LIMIT 1") as cur:
        row = await cur.fetchone()
    if not row:
        await db.execute(
            "INSERT INTO mortal_periods (kind, started_at, ends_at, status) VALUES ('mortal', ?, ?, 'active')",
            (now.isoformat(), (now + timedelta(days=config.MORTAL_LB_CYCLE_DAYS)).isoformat()))
    await db.commit()
