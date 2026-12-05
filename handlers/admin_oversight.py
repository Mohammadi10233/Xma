"""
نظارت فرعون اعظم (ADMIN_ID) — V136 (بخش ۱۹ پرامپت حکومت)
=====================================================
۱۹.۱ گزارش خودکار رضایت پایین (هر ۶ ساعت) → پیام به ADMIN_ID با ۴ دکمه اقدام
۱۹.۲ چهار اقدام: هشدار (مهلت ۷ روز) | عزل (۴۸س انتخابات) | تعویض | نابودی 💀
۱۹.۳ گزارش مردمی از منوی حکومت (در clan_government.gov_report_menu)
۱۹.۴ حفاظت از گزارش‌دهنده (جریمه انتقام در clan_government._check_revenge)
۱۹.۵ پنل نظارتی: لیست قبایل + رضایت + قبایل مشکل‌دار + دسترسی ۱۰۰٪
"""
import logging
from datetime import datetime, timedelta, timezone
from telegram import Update
from telegram.error import BadRequest
from telegram.ext import ContextTypes
from db import get_db, get_user, update_user
from utils.keyboards import back_button, safe_edit_or_reply, IKB, KB, COLOR_GREEN, COLOR_BLUE, COLOR_YELLOW, COLOR_RED
from utils.helpers import to_persian_num, esc
from handlers.clan import get_clan_by_id, get_user_clan
from handlers.clan_government import (
    _now, _iso, get_satisfaction, change_satisfaction, change_loyalty,
    get_gov_member, member_class, class_label, is_gov_pharaoh, announce_clan,
)
from handlers.clan_elections import cancel_election

logger = logging.getLogger(__name__)


# ==================== ۱۹.۱ گزارش رضایت پایین ====================
async def gov_low_satisfaction_report_tick(ctx):
    """هر ۶ ساعت: قبایل با رضایت <۵۰٪ → گزارش به ADMIN_ID با دکمه‌های اقدام"""
    from config import ADMIN_ID
    try:
        db = await get_db()
        async with db.execute(
            "SELECT c.id, c.name, c.tag, c.leader_id, s.satisfaction "
            "FROM clans c LEFT JOIN clan_satisfaction s ON s.clan_id = c.id") as cur:
            clans = await cur.fetchall()
        for c in clans:
            sat = float(c["satisfaction"] if c["satisfaction"] is not None else 70)
            if sat >= 50:
                continue
            async with db.execute("SELECT COUNT(*) FROM clan_members WHERE clan_id = ?", (c["id"],)) as cur:
                n_members = (await cur.fetchone())[0]
            # دلایل احتمالی
            reasons = []
            async with db.execute(
                "SELECT percent FROM clan_tax_settings WHERE clan_id = ? AND class = 'peasant'",
                (c["id"],)) as cur:
                tr = await cur.fetchone()
                if tr and tr[0] > 7:
                    reasons.append("مالیات بالای ۷٪ برای عوام")
            async with db.execute(
                "SELECT amount FROM clan_salary_settings WHERE clan_id = ? AND target_type = 'class' AND target_value = 'peasant'",
                (c["id"],)) as cur:
                sr = await cur.fetchone()
                if sr and sr[0] == 0:
                    reasons.append("حقوق صفر برای عوام")
            async with db.execute("SELECT COALESCE(gold,0) FROM clans WHERE id = ?", (c["id"],)) as cur:
                if (await cur.fetchone())[0] <= 0:
                    reasons.append("خزانه خالی")
            leader_u = await get_user(db, c["leader_id"]) if c["leader_id"] else None
            txt = ("╔══════════════════════════╗\n"
                   "║   🚨  هشدار رضایت پایین  🚨   ║\n"
                   "╚══════════════════════════╝\n\n"
                   f"🏛️ قبیله: {esc(c['name'] or '')} [{esc(c['tag'] or '')}]\n"
                   f"👑 رهبر: {esc((leader_u or {}).get('first_name') or '؟')} "
                   f"<code>{to_persian_num(c['leader_id'] or 0)}</code>\n"
                   f"👥 اعضا: {to_persian_num(n_members)}/۴۰\n"
                   f"📊 رضایت: {to_persian_num(int(sat))}٪ "
                   f"{'🔴' if sat >= 10 else '⚫'}\n\n")
            txt += ("⚠️ دلایل احتمالی:\n" + "\n".join(f"• {r}" for r in reasons)
                    if reasons else "⚠️ دلیل مشخصی پیدا نشد — چشم فرعون را ببین")
            kb = KB([
                [IKB("⚠️ هشدار رهبر", f"admin_clan_warn_{c['id']}", COLOR_YELLOW),
                 IKB("🚫 عزل", f"admin_clan_remove_{c['id']}", COLOR_RED)],
                [IKB("🔄 تعویض", f"admin_clan_replace_{c['id']}", COLOR_BLUE),
                 IKB("💀 نابودی", f"admin_clan_destroy_{c['id']}", COLOR_RED)],
                [IKB("🏛️ مشاهده قبیله", f"admin_clan_view_{c['id']}", COLOR_BLUE)],
            ])
            try:
                await ctx.bot.send_message(ADMIN_ID, txt, reply_markup=kb, parse_mode="HTML")
            except Exception:
                pass
            await db.execute(
                "INSERT INTO clan_low_satisfaction_log (clan_id, satisfaction_at_report, reported_at) "
                "VALUES (?, ?, ?)", (c["id"], sat, _iso(_now())))
            await db.commit()
        await db.close()
    except Exception as e:
        logger.error(f"low_satisfaction_report error: {e}", exc_info=True)


# ==================== ۱۹.۵ پنل نظارتی ====================
async def admin_clan_panel(update, ctx, db):
    q = update.callback_query
    async with db.execute(
        "SELECT c.id, c.name, c.tag, c.leader_id, s.satisfaction, "
        "(SELECT COUNT(*) FROM clan_members cm WHERE cm.clan_id = c.id) AS n "
        "FROM clans c LEFT JOIN clan_satisfaction s ON s.clan_id = c.id ORDER BY s.satisfaction") as cur:
        clans = await cur.fetchall()
    txt = ("👁️ <b>پنل نظارت قبیله‌ها — فرعون اعظم</b>\n\n"
           "🔴 = رضایت زیر ۳۰ (بحران) | 🟠 = زیر ۵۰ | 🟢 = سالم\n\n")
    problem = 0
    for c in clans:
        sat = float(c["satisfaction"] if c["satisfaction"] is not None else 70)
        icon = "🔴" if sat < 30 else ("🟠" if sat < 50 else "🟢")
        if sat < 50:
            problem += 1
        txt += f"{icon} {esc(c['name'] or '')} [{esc(c['tag'] or '')}] — 👥{to_persian_num(c['n'])} — {to_persian_num(int(sat))}٪\n"
    txt += f"\n⚠️ قبایل مشکل‌دار: {to_persian_num(problem)}"
    rows = []
    for c in clans[:15]:
        sat = float(c["satisfaction"] if c["satisfaction"] is not None else 70)
        icon = "🔴" if sat < 30 else ("🟠" if sat < 50 else "🟢")
        rows.append([IKB(f"{icon} {c['name'] or c['id'][:8]}", f"admin_clan_view_{c['id']}", COLOR_BLUE)])
    rows.append([IKB("🔙", "admin", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


async def admin_clan_view(update, ctx, db, clan_id):
    q = update.callback_query
    clan = await get_clan_by_id(db, clan_id)
    if not clan:
        await q.answer("❌ قبیله پیدا نشد!", show_alert=True)
        return
    sat = await get_satisfaction(db, clan_id)
    leader_u = await get_user(db, clan.get("leader_id")) if clan.get("leader_id") else None
    async with db.execute("SELECT COUNT(*) FROM clan_members WHERE clan_id = ?", (clan_id,)) as cur:
        n = (await cur.fetchone())[0]
    txt = (
        f"🏛️ <b>{esc(clan.get('name') or '')}</b> [{esc(clan.get('tag') or '')}]\n\n"
        f"👑 رهبر: {esc((leader_u or {}).get('first_name') or '؟')} <code>{to_persian_num(clan.get('leader_id') or 0)}</code>\n"
        f"👥 اعضا: {to_persian_num(n)}/۴۰\n"
        f"📊 رضایت: {to_persian_num(int(sat))}٪\n"
        f"🪙 خزانه: {to_persian_num(clan.get('gold') or 0)} طلا\n"
        f"⭐ سطح قبیله: {to_persian_num(clan.get('level') or 1)}\n"
    )
    kb = KB([
        [IKB("⚠️ هشدار", f"admin_clan_warn_{clan_id}", COLOR_YELLOW),
         IKB("🚫 عزل رهبر", f"admin_clan_remove_{clan_id}", COLOR_RED)],
        [IKB("🔄 تعویض رهبر", f"admin_clan_replace_{clan_id}", COLOR_BLUE),
         IKB("💀 نابودی", f"admin_clan_destroy_{clan_id}", COLOR_RED)],
        [IKB("📢 گزارشات مردمی", f"admin_clan_report_{clan_id}", COLOR_YELLOW)],
        [IKB("🔙", "admin_clan_panel", COLOR_BLUE)],
    ])
    await safe_edit_or_reply(q, txt, kb)


# ==================== ۱۹.۲ چهار اقدام ====================
async def admin_clan_warn(update, ctx, db, clan_id):
    q = update.callback_query
    from config import ADMIN_ID
    clan = await get_clan_by_id(db, clan_id)
    if not clan:
        return
    leader = clan.get("leader_id")
    if leader:
        try:
            await ctx.bot.send_message(leader,
                "⚠️ <b>هشدار فرعون اعظم!</b>\n\n"
                f"🏛️ قبیله {esc(clan.get('name') or '')} از نظر رضایت مردم در وضعیت بدی است.\n"
                "📅 <b>مهلت اصلاح: ۷ روز</b>\n"
                "اگر اصلاح نکنی → عزل!",
                parse_mode="HTML")
        except Exception:
            pass
    await db.execute(
        "INSERT INTO clan_admin_actions (clan_id, admin_id, action_type, target_user_id, reason, details, performed_at) "
        "VALUES (?, ?, 'warn', ?, 'low_satisfaction', 'deadline_7d', ?)",
        (str(clan_id), ADMIN_ID, leader, _iso(_now())))
    await db.commit()
    await q.answer("⚠️ هشدار با مهلت ۷ روز برای رهبر ارسال شد!", show_alert=True)
    await admin_clan_view(update, ctx, db, clan_id)


async def admin_clan_remove(update, ctx, db, clan_id):
    q = update.callback_query
    from config import ADMIN_ID
    clan = await get_clan_by_id(db, clan_id)
    if not clan:
        return
    old_leader = clan.get("leader_id")
    await db.execute("UPDATE clans SET leader_id = NULL WHERE id = ?", (str(clan_id),))
    if old_leader:
        await db.execute(
            "UPDATE clan_members SET gov_class = 'peasant', gov_position = NULL WHERE clan_id = ? AND user_id = ?",
            (str(clan_id), old_leader))
    await db.execute(
        "INSERT INTO clan_leader_history (clan_id, old_leader_id, new_leader_id, reason, changed_by, changed_at) "
        "VALUES (?, ?, 0, 'admin_removed', ?, ?)",
        (str(clan_id), old_leader, ADMIN_ID, _iso(_now())))
    await db.execute(
        "INSERT INTO clan_admin_actions (clan_id, admin_id, action_type, target_user_id, reason, details, performed_at) "
        "VALUES (?, ?, 'remove', ?, 'low_satisfaction', '48h_to_elect', ?)",
        (str(clan_id), ADMIN_ID, old_leader, _iso(_now())))
    await db.commit()
    if old_leader:
        try:
            await ctx.bot.send_message(old_leader, "🚫 <b>فرعون اعظم تو را عزل کرد!</b>\n۴۸ ساعت فرصت انتخاب رهبر جدید است.", parse_mode="HTML")
        except Exception:
            pass
    await cancel_election(db, clan_id, "admin_removed")
    await q.answer("🚫 رهبر عزل شد — ۴۸ ساعت مهلت انتخاب", show_alert=True)
    await admin_clan_view(update, ctx, db, clan_id)


async def admin_clan_replace(update, ctx, db, clan_id):
    q = update.callback_query
    clan = await get_clan_by_id(db, clan_id)
    if not clan:
        return
    # کاندیدها بر اساس وفاداری
    async with db.execute(
        "SELECT cm.user_id, u.first_name, COALESCE(cl.loyalty_score, 50) AS loy "
        "FROM clan_members cm JOIN users u ON u.user_id = cm.user_id "
        "LEFT JOIN clan_loyalty cl ON cl.clan_id = cm.clan_id AND cl.user_id = cm.user_id "
        "WHERE cm.clan_id = ? AND cm.user_id != ? ORDER BY loy DESC LIMIT 8",
        (str(clan_id), clan.get("leader_id") or 0)) as cur:
        candidates = await cur.fetchall()
    txt = ("🔄 <b>تعویض رهبر — فرعون اعظم</b>\n\n"
           "کاندیدها بر اساس وفاداری (بالاترین اول):\n")
    rows = []
    for c in candidates:
        txt += f"• {esc(c['first_name'] or '')} — ⭐{to_persian_num(int(c['loy']))}\n"
        rows.append([IKB(f"👑 {c['first_name'] or c['user_id']}", f"admin_clan_appoint_{clan_id}_{c['user_id']}", COLOR_GREEN)])
    rows.append([IKB("🔙", f"admin_clan_view_{clan_id}", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


async def admin_clan_appoint(update, ctx, db, clan_id, new_leader):
    q = update.callback_query
    from config import ADMIN_ID
    clan = await get_clan_by_id(db, clan_id)
    if not clan:
        return
    old_leader = clan.get("leader_id")
    nm = await get_gov_member(db, clan_id, new_leader)
    if not nm:
        await q.answer("🚫 این کاربر عضو قبیله نیست!", show_alert=True)
        return
    if old_leader:
        await db.execute(
            "UPDATE clan_members SET gov_class = 'noble', gov_position = NULL WHERE clan_id = ? AND user_id = ?",
            (str(clan_id), old_leader))
    await db.execute(
        "UPDATE clan_members SET gov_class = 'pharaoh', gov_position = NULL WHERE clan_id = ? AND user_id = ?",
        (str(clan_id), new_leader))
    await db.execute("UPDATE clans SET leader_id = ? WHERE id = ?", (new_leader, str(clan_id)))
    await db.execute(
        "INSERT INTO clan_leader_history (clan_id, old_leader_id, new_leader_id, reason, changed_by, changed_at) "
        "VALUES (?, ?, ?, 'admin_appointed', ?, ?)",
        (str(clan_id), old_leader, new_leader, ADMIN_ID, _iso(_now())))
    await db.execute(
        "INSERT INTO clan_admin_actions (clan_id, admin_id, action_type, target_user_id, reason, details, performed_at) "
        "VALUES (?, ?, 'replace', ?, 'admin_appoint', '', ?)",
        (str(clan_id), ADMIN_ID, new_leader, _iso(_now())))
    await db.commit()
    await cancel_election(db, clan_id, "admin_appointed")
    try:
        await ctx.bot.send_message(new_leader,
            "👑 <b>فرعون اعظم تو را رهبر جدید قبیله کرد!</b>\nحکومت را در دست بگیر!", parse_mode="HTML")
    except Exception:
        pass
    await q.answer("👑 رهبر جدید منصوب شد!", show_alert=True)
    await admin_clan_view(update, ctx, db, clan_id)


async def admin_clan_destroy(update, ctx, db, clan_id):
    """💀 نابودی کامل: خزانه → فرعون اعظم، اخراج همه، محرومیت دائمی رهبر، کارما −۵۰۰"""
    q = update.callback_query
    from config import ADMIN_ID
    clan = await get_clan_by_id(db, clan_id)
    if not clan:
        return
    treasury_gold = clan.get("gold") or 0
    admin_u = await get_user(db, ADMIN_ID)
    if admin_u:
        await update_user(db, ADMIN_ID, gold=(admin_u.get("gold") or 0) + treasury_gold)
    async with db.execute("SELECT user_id FROM clan_members WHERE clan_id = ?", (str(clan_id),)) as cur:
        members = await cur.fetchall()
    for mem in members:
        mu = await get_user(db, mem["user_id"])
        if mu:
            await update_user(db, mem["user_id"], credit=max(-999999, (mu.get("credit") or 0) - 500))
        await db.execute("DELETE FROM clan_members WHERE clan_id = ? AND user_id = ?",
                         (str(clan_id), mem["user_id"]))
    # محرومیت دائمی رهبر از ساخت قبیله
    if clan.get("leader_id"):
        await db.execute(
            "INSERT OR IGNORE INTO clan_bans (user_id, clan_name, conquered_by, date) VALUES (?, ?, ?, ?)",
            (clan["leader_id"], clan.get("name") or "", "فرعون اعظم", _iso(_now())))
    # حذف کامل قبیله و وابستگی‌ها
    for tbl in ("clan_join_requests", "clan_wars", "clan_alliances", "clan_transfers",
                "clan_pharaoh_actions", "clan_salary_settings", "clan_tax_settings",
                "clan_shop_lock", "clan_satisfaction", "clan_holy_laws",
                "clan_elections", "clan_coups", "clan_courts", "clan_slavery"):
        try:
            await db.execute(f"DELETE FROM {tbl} WHERE {'clan_a' if tbl == 'clan_wars' else 'clan_id'} = ?",
                             (str(clan_id),))
        except Exception:
            pass
    await db.execute("DELETE FROM clans WHERE id = ?", (str(clan_id),))
    await db.execute(
        "INSERT INTO clan_admin_actions (clan_id, admin_id, action_type, target_user_id, reason, details, performed_at) "
        "VALUES (?, ?, 'destroy', ?, 'admin_destroy', ?, ?)",
        (str(clan_id), ADMIN_ID, clan.get("leader_id"), f"treasury={treasury_gold} members={len(members)}", _iso(_now())))
    await db.commit()
    try:
        await ctx.bot.send_message(ADMIN_ID,
            f"💀 قبیله {esc(clan.get('name') or '')} نابود شد!\n"
            f"🪙 خزانه ({to_persian_num(treasury_gold)} طلا) به تو رسید | 👥 {to_persian_num(len(members))} عضو اخراج",
            parse_mode="HTML")
    except Exception:
        pass
    try:
        await q.answer("💀 قبیله نابود شد!", show_alert=True)
    except Exception:
        pass
    await admin_clan_panel(update, ctx, db)


async def admin_clan_reports(update, ctx, db, clan_id):
    q = update.callback_query
    async with db.execute(
        "SELECT id, report_type, description, reported_at, status FROM clan_people_reports "
        "WHERE clan_id = ? ORDER BY id DESC LIMIT 15", (str(clan_id),)) as cur:
        reports = await cur.fetchall()
    txt = f"📢 <b>گزارشات مردمی قبیله</b>\n\n"
    if not reports:
        txt += "🈳 گزارشی نیست."
    from handlers.clan_government import REPORT_TYPES
    for r in reports:
        label = REPORT_TYPES.get(r["report_type"], r["report_type"])
        st = {"new": "🆕", "done": "✅", "ignored": "🚫"}.get(r["status"], "")
        txt += f"{st} #{to_persian_num(r['id'])} {label}\n  «{esc((r['description'] or '')[:70])}»\n"
    rows = []
    for r in reports[:10]:
        if r["status"] == "new":
            rows.append([IKB(f"✅ رسیدگی #{to_persian_num(r['id'])}", f"admin_clan_report_done_{r['id']}", COLOR_GREEN)])
    rows.append([IKB("🔙", f"admin_clan_view_{clan_id}", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


async def admin_clan_report_done(update, ctx, db, report_id):
    q = update.callback_query
    from config import ADMIN_ID
    await db.execute(
        "UPDATE clan_people_reports SET status = 'done', admin_action = 'reviewed', admin_action_at = ? "
        "WHERE id = ?", (_iso(_now()), report_id))
    await db.commit()
    await q.answer("✅ ثبت شد", show_alert=False)


# ==================== مسیریاب نظارت ====================
async def route_admin_oversight(update, ctx, db, data):
    q = update.callback_query
    user = update.effective_user
    from config import ADMIN_ID
    if user.id != ADMIN_ID:
        await q.answer("👁️ فقط فرعون اعظم!", show_alert=True)
        return
    if data == "admin_clan_panel" or data == "admin_clan_list":
        await admin_clan_panel(update, ctx, db); return
    if data.startswith("admin_clan_view_"):
        await admin_clan_view(update, ctx, db, data.replace("admin_clan_view_", "")); return
    if data.startswith("admin_clan_warn_"):
        await admin_clan_warn(update, ctx, db, data.replace("admin_clan_warn_", "")); return
    if data.startswith("admin_clan_remove_"):
        await admin_clan_remove(update, ctx, db, data.replace("admin_clan_remove_", "")); return
    if data.startswith("admin_clan_replace_"):
        await admin_clan_replace(update, ctx, db, data.replace("admin_clan_replace_", "")); return
    if data.startswith("admin_clan_appoint_"):
        p = data.replace("admin_clan_appoint_", "").split("_")
        await admin_clan_appoint(update, ctx, db, p[0], int(p[1])); return
    if data.startswith("admin_clan_destroy_"):
        await admin_clan_destroy(update, ctx, db, data.replace("admin_clan_destroy_", "")); return
    if data.startswith("admin_clan_report_done_"):
        await admin_clan_report_done(update, ctx, db, int(data.replace("admin_clan_report_done_", ""))); return
    if data.startswith("admin_clan_report_"):
        await admin_clan_reports(update, ctx, db, data.replace("admin_clan_report_", "")); return
    if data == "admin_election_cancel":
        await admin_election_cancel(update, ctx, db); return
    if data.startswith("admin_election_force_cancel_"):
        await admin_election_force(update, ctx, db, int(data.replace("admin_election_force_cancel_", ""))); return
    if data.startswith("admin_election_force_winner_"):
        await admin_election_force(update, ctx, db, int(data.replace("admin_election_force_winner_", ""))); return


async def admin_election_cancel(update, ctx, db):
    q = update.callback_query
    from config import ADMIN_ID
    # آخرین انتخابات فعال — ادمین انتخاب می‌کند از لیست
    async with db.execute(
        "SELECT id, clan_id, election_num FROM clan_elections WHERE status IN ('candidacy','voting')") as cur:
        actives = await cur.fetchall()
    if not actives:
        await q.answer("🈳 انتخابات فعالی نیست!", show_alert=True)
        return
    rows = []
    for el in actives:
        clan = await get_clan_by_id(db, el["clan_id"])
        rows.append([IKB(f"🚫 {clan['name'] or el['clan_id'][:8]} #{to_persian_num(el['election_num'])}",
                         f"admin_election_force_cancel_{el['id']}", COLOR_RED)])
    rows.append([IKB("🔙", "admin_clan_panel", COLOR_BLUE)])
    await safe_edit_or_reply(q, "🗳️ <b>لغو انتخابات</b>\n\nکدام انتخابات لغو شود؟", KB(rows))


async def admin_election_force(update, ctx, db, el_id):
    """لغو دستی یک انتخابات خاص (از admin_election_cancel)"""
    q = update.callback_query
    from config import ADMIN_ID
    await db.execute(
        "UPDATE clan_elections SET status = 'cancelled', ended_at = ? WHERE id = ?",
        (_iso(_now()), el_id))
    await db.commit()
    await db.execute(
        "INSERT INTO clan_admin_actions (clan_id, admin_id, action_type, target_user_id, reason, details, performed_at) "
        "SELECT clan_id, ?, 'election_cancel', 0, 'admin_intervention', 'election id ' || ?, ? "
        "FROM clan_elections WHERE id = ?",
        (ADMIN_ID, el_id, _iso(_now()), el_id))
    await db.commit()
    await q.answer("🚫 انتخابات لغو شد (دخالت فرعون اعظم)", show_alert=True)
