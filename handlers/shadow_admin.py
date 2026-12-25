"""
V142: سایه‌های نیل — پنل نظارتی فرعون اعظم (بخش ۱۶-۱۸)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
/shadow_admin — دیدن همه‌چیز، دخالت پنهان، پیام ناشناس، تنظیم پاداش، پایان فوری
/shadow_reset — ریست کامل (نابودی همه‌چیز + هفتهٔ جدید از همین لحظه)
TEST_MODE=True → ادمین می‌تواند خودش هم سایه باشد؛ False → فقط ناظر
"""
import logging
import random

from telegram import Update
from telegram.ext import ContextTypes

import shadow_db as sdb
from shadow_db import fmt_gold, now_utc, parse_iso, day_num_for_week
from config import ADMIN_ID, TEST_MODE
from db import get_db, get_user
from utils.helpers import to_persian_num, esc
from utils.keyboards import KB, IKB, COLOR_BLUE, COLOR_GREEN, COLOR_RED, COLOR_YELLOW
from handlers.common import respond, ask_for_input
from handlers.shadows import (settle_week, start_new_week, start_new_week_impl,
                              expose_shadow, _week_lock, _eligibility_funnel_text)

logger = logging.getLogger(__name__)

ANON_ALIASES = ["صوت نیل", "روح فرعون", "نامعلوم", "؟؟؟"]


def _start_report_text(detail):
    """V143: گزارشِ صادقانهٔ شروع هفته — دیگر هیچ «شروع شد دروغین» وجود ندارد.
    ریشه‌درمانیِ «میگه شروع شد ولی متأسفانه شروع نشده 🗿»"""
    if detail.get("ok"):
        msg = (
            "✅ <b>هفتهٔ جدید واقعاً شروع شد!</b>\n\n"
            f"📅 شناسهٔ هفته: <code>{esc(detail.get('week_id', '؟'))}</code>\n"
            f"🎭 سایه‌های انتخاب‌شده: <b>{to_persian_num(detail.get('n', 0))}</b> نفر\n"
            f"📨 پیام مخفی رسید به: <b>{to_persian_num(detail.get('dm_ok', 0))}</b>"
            f" از {to_persian_num(detail.get('n', 0))} سایه"
        )
        if detail.get("dm_fail"):
            msg += (f"\n⚠️ {to_persian_num(detail['dm_fail'])} سایه پیام را نگرفت "
                    "(بات را استارت نکرده یا پیوی بسته است)")
        msg += f"\n📢 اعلام عمومی در {to_persian_num(detail.get('groups_ok', 0))} گروه"
        return msg
    reason = detail.get("reason")
    if reason == "duplicate":
        return ("⚠️ <b>هفته شروع نشد — از قبل باز است!</b>\n\n"
                "🌙 یک هفتهٔ فعال همین الان در جریان است.\n"
                "پنل نظارت را باز کن: <code>/shadow_admin</code>")
    if reason == "not_enough":
        stats = detail.get("stats") or {}
        funnel = _eligibility_funnel_text(stats, TEST_MODE)
        return (
            "❌ <b>هفته شروع نشد — سایهٔ واجد شرایط کافی نیست!</b>\n\n"
            "🔍 <b>قیف انتخاب سایه‌ها:</b>\n" + funnel +
            "\n\n💡 راهنما: کاربر باید فعالِ ۷ روز اخیر + ثبت‌نامِ ۳۰ روز+ + سطح "
            f"{to_persian_num(5)}+ باشد و در ۳۰ روز اخیر سایه نبوده باشد."
            + ("\n🧪 TEST_MODE روشن است — ادمین همیشه واجد است." if TEST_MODE else "")
        )
    return f"❌ <b>هفته شروع نشد — خطا:</b>\n<code>{esc(str(detail.get('error', 'نامشخص')))}</code>"


def _is_admin(user_id):
    return user_id == ADMIN_ID


async def _week_or_none(db):
    week = await sdb.get_active_week(db)
    return dict(week) if week else None


def _admin_root_kb():
    return KB([
        [IKB("📊 لیست کامل سایه‌ها", "admin_shadow_list", COLOR_BLUE),
         IKB("📖 چت‌های مخفی", "admin_shadow_chats", COLOR_BLUE)],
        [IKB("👁️ رصد زنده", "admin_shadow_live", COLOR_YELLOW),
         IKB("💰 تنظیم پاداش", "admin_shadow_set_rewards", COLOR_GREEN)],
        [IKB("🚫 دخالت پنهان", "admin_shadow_intervene", COLOR_RED),
         IKB("📤 پیام ناشناس", "admin_shadow_send_anon", COLOR_YELLOW)],
        [IKB("🚨 پایان فوری هفته", "admin_shadow_end_week", COLOR_RED),
         IKB("🔄 ریست کامل", "admin_shadow_reset", COLOR_RED)],
        [IKB("🔙 بستن", "close_menu", None)],
    ])


async def _render_admin_panel(update, ctx, db):
    week = await _week_or_none(db)
    if not week:
        await respond(update, ctx,
                      "👁️ <b>پنل نظارت سایه‌ها</b>\n\n"
                      "🌙 فعلاً هیچ هفتهٔ فعالی نیست.\n"
                      "سیستم خودش هر شنبه ۰۰:۰۰ هفتهٔ جدید را شروع می‌کند\n"
                      "یا همین حالا «🔄 ریست کامل» را بزن.", _admin_root_kb(), is_important=True)
        return
    members = await sdb.get_week_members(db, week["week_id"], status=None)
    actives = [m for m in members if m.get("status") == "active"]
    exposed = [m for m in members if m.get("status") == "exposed"]
    day = day_num_for_week(week)
    tr, ef = await sdb.get_shared_balances(db, week["week_id"])
    test_line = "🧪 TEST_MODE فعال (ادمین می‌تواند سایه باشد)" if TEST_MODE else "🔒 نسخهٔ اصلی (ادمین فقط ناظر)"
    lines = []
    for m in actives:
        u = await get_user(db, m["user_id"])
        bag = await sdb.get_bag(db, week["week_id"], m["user_id"], create=True)
        role = " 👑استاد" if m.get("role") == "master" else ""
        lines.append(
            f"🎭 {esc(m['alias'])}{role} ← <b>{esc((u or {}).get('first_name') or '؟')}</b> "
            f"(<code>{m['user_id']}</code>) — 💰{fmt_gold(bag.get('personal_bag') or 0)}"
        )
    text = (
        "╔══════════════════════════╗\n"
        "║  👁️ پنل نظارت سایه‌ها     ║\n"
        "╚══════════════════════════╝\n\n"
        f"📅 هفتهٔ <code>{esc(week['week_id'])}</code> | روز {to_persian_num(day)} از ۷\n"
        f"🎭 سایه‌های فعال: {to_persian_num(len(actives))} | لو‌رفته: {to_persian_num(len(exposed))}\n"
        f"🏛️ خزانه: {fmt_gold(tr)} | 🆘 صندوق: {fmt_gold(ef)}\n"
        f"{test_line}\n\n"
        "🎭 <b>لیست سایه‌ها با هویت واقعی:</b>\n"
        + ("\n".join(lines) if lines else "(سایه‌ای فعال نیست)")
        + "\n\n💡 سایه‌ها هرگز نمی‌فهمند که تو همه‌چیز را می‌بینی 😏"
    )
    await respond(update, ctx, text, _admin_root_kb(), is_important=True)


async def cmd_shadow_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/shadow_admin — فقط ادمین کل"""
    user = update.effective_user
    if not _is_admin(user.id):
        await respond(update, ctx,
                      "🚫 این پنل فقط برای <b>فرعون اعظم</b> است!\n"
                      "تو که نگاهش کردی... حالا باید سایه‌ها را پیدا کنی 😏 <code>/find آیدی</code>", None)
        return
    db = await get_db()
    try:
        await _render_admin_panel(update, ctx, db)
    finally:
        await db.close()


async def admin_shadow_panel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _is_admin(update.effective_user.id):
        return
    db = await get_db()
    try:
        await _render_admin_panel(update, ctx, db)
    finally:
        await db.close()


async def admin_shadow_list(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _is_admin(update.effective_user.id):
        return
    db = await get_db()
    try:
        week = await _week_or_none(db)
        if not week:
            await respond(update, ctx, "🌙 هفتهٔ فعالی نیست.", None)
            return
        members = await sdb.get_week_members(db, week["week_id"], status=None)
        lines = []
        for m in members:
            u = await get_user(db, m["user_id"])
            bag = await sdb.get_bag(db, week["week_id"], m["user_id"], create=True)
            state = {"active": "🎭 مخفی", "exposed": "💀 لو رفت",
                     "surrendered": "🏳️ فرار", "survived": "🌙 زنده"}.get(m.get("status"), m.get("status"))
            sat = m.get("satisfaction") or 100
            rev = " 🔥انتقام" if m.get("revenge_armed") else ""
            lines.append(
                f"{state} | 🎭 {esc(m['alias'])} ← <b>{esc((u or {}).get('first_name') or '؟')}</b> "
                f"(<code>{m['user_id']}</code>)\n"
                f"     💰 کیسه: {fmt_gold(bag.get('personal_bag') or 0)} | 📊 رضایت: {to_persian_num(sat)}"
                f" | روزِ لو رفتن: {to_persian_num(m['exposed_day']) if m.get('exposed_day') else '—'}{rev}"
            )
        kb = KB([[IKB("🔙 پنل ادمین", "admin_shadow_panel", COLOR_BLUE)]])
        await respond(update, ctx,
                      "📊 <b>لیست کامل سایه‌ها</b>\n\n" + ("\n\n".join(lines) or "(خالی)"),
                      kb, is_important=True)
    finally:
        await db.close()


async def admin_shadow_chats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """📖 همهٔ پیام‌های مخفی — با هویت واقعی فرستنده"""
    if not _is_admin(update.effective_user.id):
        return
    db = await get_db()
    try:
        week = await _week_or_none(db)
        if not week:
            await respond(update, ctx, "🌙 هفتهٔ فعالی نیست.", None)
            return
        msgs = await sdb.get_shadow_messages(week["week_id"], limit=25)
        if not msgs:
            await respond(update, ctx, "📖 چت مخفی فعلاً خالی است.", None)
            return
        lines = []
        for m in msgs:
            real = "؟"
            alias = m["sender_alias"]
            uid = m.get("sender_user_id")
            if uid:
                u = await get_user(db, uid)
                real = (u or {}).get("first_name") or "؟"
                mem = await sdb.get_shadow_member(db, week["week_id"], uid)
                if mem:
                    alias = mem["alias"]
            lines.append(
                f"🎭 {esc(m['sender_alias'])} ← واقعی: <b>{esc(real)}</b> (<code>{uid}</code>)\n"
                f"     💬 «{esc(m['message'])}»"
            )
        kb = KB([[IKB("🔄 بروزرسانی", "admin_shadow_chats", COLOR_YELLOW)],
                 [IKB("🔙 پنل ادمین", "admin_shadow_panel", COLOR_BLUE)]])
        await respond(update, ctx,
                      "📖 <b>چت‌های مخفی سایه‌ها (رصد کامل)</b>\n\n" + "\n\n".join(lines),
                      kb, is_important=True)
    finally:
        await db.close()


async def admin_shadow_live(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """👁️ رصد زنده: آمار لحظه‌ای"""
    if not _is_admin(update.effective_user.id):
        return
    db = await get_db()
    try:
        week = await _week_or_none(db)
        if not week:
            await respond(update, ctx, "🌙 هفتهٔ فعالی نیست.", None)
            return
        week_id = week["week_id"]
        day = day_num_for_week(week)
        async with db.execute(
            "SELECT COUNT(*) c FROM shadow_attacks WHERE week_id = ?", (week_id,)
        ) as cur:
            attacks = (await cur.fetchone())["c"]
        async with db.execute(
            "SELECT COUNT(*) c FROM shadow_findings WHERE week_id = ? AND found = 1", (week_id,)
        ) as cur:
            found = (await cur.fetchone())["c"]
        async with db.execute(
            "SELECT COUNT(*) c FROM shadow_messages_log WHERE week_id = ?", (week_id,)
        ) as cur:
            chat_msgs = (await cur.fetchone())["c"]
        async with db.execute(
            "SELECT COALESCE(SUM(amount),0) s FROM shadow_attacks WHERE week_id = ?", (week_id,)
        ) as cur:
            stolen = (await cur.fetchone())["s"]
        tr, ef = await sdb.get_shared_balances(db, week_id)
        ends = parse_iso(week["ends_at"])
        hours_left = max(0, int((ends - now_utc()).total_seconds() // 3600)) if ends else 0
        kb = KB([[IKB("🔙 پنل ادمین", "admin_shadow_panel", COLOR_BLUE)]])
        await respond(update, ctx,
                      "👁️ <b>رصد زندهٔ سایه‌های نیل</b>\n\n"
                      f"📅 روز {to_persian_num(day)} | ⏳ {to_persian_num(hours_left)} ساعت مانده\n"
                      f"⚔️ کل حمله‌ها: {to_persian_num(attacks)} (سرقت: {fmt_gold(stolen)} طلا)\n"
                      f"🎯 شکارهای موفق: {to_persian_num(found)}\n"
                      f"💬 پیام‌های چت مخفی تا حالا: {to_persian_num(chat_msgs)}\n"
                      f"🏛️ خزانه: {fmt_gold(tr)} | 🆘 صندوق: {fmt_gold(ef)}\n\n"
                      "سرنخ بعدی: هر روز ۱۲:۰۰ | مجازات: ۰۰:۰۰",
                      kb, is_important=True)
    finally:
        await db.close()


async def admin_shadow_intervene(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """🚫 دخالت پنهان: ادمین یک سایه را بدون جایزه لو می‌دهد"""
    if not _is_admin(update.effective_user.id):
        return
    db = await get_db()
    try:
        week = await _week_or_none(db)
        if not week:
            await respond(update, ctx, "🌙 هفتهٔ فعالی نیست.", None)
            return
        actives = await sdb.get_week_members(db, week["week_id"], status="active")
        if not actives:
            await respond(update, ctx, "🎭 سایهٔ فعالی نیست.", None)
            return
        rows = [[IKB(f"🎭 {m['alias']}", f"admin_shadow_intervene_{m['user_id']}", COLOR_RED)]
                for m in actives]
        rows.append([IKB("🔙 پنل ادمین", "admin_shadow_panel", COLOR_BLUE)])
        await respond(update, ctx,
                      "🚫 <b>دخالت پنهان</b>\n\n"
                      "کدام سایه لو برود؟ (بدون جایزه برای هیچ‌کس!\n"
                      "اعلام می‌شود «فرعون اعظم خودش یافتش»)",
                      KB(rows), is_important=True)
    finally:
        await db.close()


async def admin_shadow_intervene_do(update: Update, ctx: ContextTypes.DEFAULT_TYPE, target_id: int):
    if not _is_admin(update.effective_user.id):
        return
    db = await get_db()
    try:
        week = await _week_or_none(db)
        if not week:
            return
        member = await sdb.get_shadow_member(db, week["week_id"], target_id)
        if not member or member.get("status") != "active":
            await respond(update, ctx, "🎭 این سایه دیگر فعال نیست.", None)
            return
        await expose_shadow(ctx, db, week, member, hunter_id=None, via_admin=True)
        await respond(update, ctx, "✅ دخالت پنهان انجام شد. هیچ‌کس نفهمید از کجا آمد 😏", None)
    finally:
        await db.close()


async def admin_shadow_set_rewards(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """💰 تنظیم پاداش: نمایش جداول + ضریب جهانی"""
    if not _is_admin(update.effective_user.id):
        return
    db = await get_db()
    try:
        mult = await sdb.get_reward_mult(db)
        from handlers.shadows import _hunter_reward_table_text
        from shadow_db import SHADOW_DAILY_REWARDS
        daily_lines = "\n".join(
            f"روز {to_persian_num(d)} ← 💰 {fmt_gold(SHADOW_DAILY_REWARDS[d])}"
            for d in range(1, 8)
        )
        kb = KB([
            [IKB("✖️ ضریب پاداش", "admin_shadow_set_mult", COLOR_YELLOW)],
            [IKB("🔙 پنل ادمین", "admin_shadow_panel", COLOR_BLUE)],
        ])
        await respond(update, ctx,
                      "💰 <b>تنظیم پاداش سایه‌ها</b>\n\n"
                      f"⚙️ ضریب جهانی فعلی: <b>{to_persian_num(mult)}</b>\n"
                      "(همهٔ جوایز × این ضریب می‌شوند)\n\n"
                      f"🎯 <b>جایزهٔ شکار:</b>\n{_hunter_reward_table_text()}\n\n"
                      f"💎 <b>پاداش روزانهٔ سایه:</b>\n{daily_lines}\n\n"
                      "💡 اعداد پایه ثابت‌اند؛ فقط ضریب را می‌توانی عوض کنی.",
                      kb, is_important=True)
    finally:
        await db.close()


async def admin_shadow_set_mult(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _is_admin(update.effective_user.id):
        return
    await ask_for_input(
        update, ctx,
        "⚙️ <b>ضریب پاداش جدید</b> را بنویس (عدد بین ۰ تا ۱۰۰ — مثلاً ۱ یا ۱.۵ یا ۰):",
        "shadow_mult",
        kb=None,
    )


async def admin_shadow_send_anon(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """📤 پیام ناشناس ادمین داخل چت مخفی"""
    if not _is_admin(update.effective_user.id):
        return
    await ask_for_input(
        update, ctx,
        f"📤 <b>پیام ناشناس</b> خودت را بنویس — با اسم «{random.choice(ANON_ALIASES)}»\n"
        "داخل چت مخفی سایه‌ها منتشر می‌شود (آن‌ها فکر می‌کنند یکی از خودشان است!):",
        "shadow_anon_msg",
        kb=None,
    )


async def admin_shadow_end_week(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """🚨 پایان فوری هفته — با تسویهٔ کامل و منصفانه"""
    if not _is_admin(update.effective_user.id):
        return
    await respond(update, ctx,
                  "🚨 <b>پایان فوری هفته؟</b>\n\n"
                  "• کیسه‌ها تسویه و واریز می‌شوند (منصفانه)\n"
                  "• جوایز رتبه‌ای و هدیهٔ عمومی پرداخت می‌شود\n"
                  "• هفتهٔ جدید بلافاصله شروع می‌شود\n\n"
                  "مطمئنی؟",
                  KB([
                      [IKB("🚨 بله، فوری تمامش کن", "admin_shadow_end_week_confirm", COLOR_RED)],
                      [IKB("❌ انصراف", "admin_shadow_panel", COLOR_BLUE)],
                  ]), is_important=True)


async def admin_shadow_end_week_confirm(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _is_admin(update.effective_user.id):
        return
    async with _week_lock:
        db = await get_db()
        try:
            week = await _week_or_none(db)
            if not week:
                await respond(update, ctx, "🌙 هفتهٔ فعالی نیست.", None)
                return
            await settle_week(ctx, db, week)
            _w, detail = await start_new_week_impl(ctx, db, "auto")
        finally:
            await db.close()
    await respond(update, ctx, _start_report_text(detail), None, is_important=True)


async def admin_shadow_reset(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """🔄 ریست کامل — نابودی همه‌چیز (بخش ۱۸)"""
    if not _is_admin(update.effective_user.id):
        return
    db = await get_db()
    try:
        week = await _week_or_none(db)
        members = len(await sdb.get_week_members(db, week["week_id"], status=None)) if week else 0
        destroyed = (
            f"🎭 سایه‌های فعلی: {to_persian_num(members)} نفر (بدون تسویه — کیسه‌ها می‌سوزند!)\n"
            "📖 چت‌های مخفی\n💰 کیسه‌ها\n🏛️ خزانه‌ها\n🔍 سرنخ‌ها\n🎯 گزارش‌های شکار\n🗳️ آرا و اتهامات\n\n"
            "🎭 شروع می‌شود:\n"
            "• هفتهٔ جدید (۷ روز از همین لحظه)\n"
            "• سایه‌های جدید + سرنخ‌های تازه\n"
            "• بعدش سیستم منتظر «شنبهٔ بعد» می‌ماند"
        )
    finally:
        await db.close()
    await respond(update, ctx,
                  "╔══════════════════════════╗\n"
                  "║   ⚠️ ریست کامل سایه‌ها    ║\n"
                  "╚══════════════════════════╝\n\n"
                  f"💀 <b>نابود می‌شود:</b>\n{destroyed}\n\n"
                  "مطمئنی؟ این کار برگشت ندارد!",
                  KB([
                      [IKB("✅ بله، همه‌چیز را نابود کن", "admin_shadow_reset_confirm", COLOR_RED)],
                      [IKB("❌ انصراف", "admin_shadow_panel", COLOR_BLUE)],
                  ]), is_important=True)


async def admin_shadow_reset_confirm(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not _is_admin(update.effective_user.id):
        return
    async with _week_lock:
        db = await get_db()
        try:
            week = await _week_or_none(db)
            if week:
                week_id = week["week_id"]
                for tbl in ("shadow_members", "shadow_bags", "shadow_daily_rewards", "shadow_attacks",
                            "shadow_powers_used", "shadow_messages_log", "shadow_findings",
                            "shadow_penalties", "shadow_winners"):
                    await db.execute(f"DELETE FROM {tbl} WHERE week_id = ?", (week_id,))
                await db.execute("UPDATE shadow_weeks SET status = 'cancelled' WHERE week_id = ?", (week_id,))
                await db.execute("DELETE FROM shadow_settings WHERE key LIKE ?", (f"%{week_id}%",))
                await db.execute("UPDATE shadow_settings SET value = '0' WHERE key = 'celebrate_until'")
                await db.commit()
                logger.info(f"shadow week {week_id} destroyed by admin reset")
            await sdb.reset_shadow_db()
            _w, detail = await start_new_week_impl(ctx, db, "admin", reset_by=ADMIN_ID)
        finally:
            await db.close()
    await respond(update, ctx, _start_report_text(detail), None, is_important=True)


async def cmd_shadow_reset(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/shadow_reset — فقط ادمین"""
    await admin_shadow_reset(update, ctx)


async def handle_admin_input(update, ctx, op):
    """ورودی‌های متنی ادمین برای سایه‌ها"""
    if not _is_admin(update.effective_user.id):
        return False
    action = op.get("action")
    text = (update.message.text or "").strip() if update.message else ""
    if not text:
        return False
    if action == "shadow_mult":
        try:
            mult = float(text.replace("٫", ".").replace(",", "."))
        except ValueError:
            await update.message.reply_text("❌ عدد نامعتبر! مثال: ۱ یا 1.5", parse_mode="HTML")
            return True
        mult = max(0.0, min(100.0, mult))
        db = await get_db()
        try:
            await sdb.set_ssetting(db, "reward_mult", str(mult))
        finally:
            await db.close()
        await update.message.reply_text(
            f"✅ ضریب پاداش جهانی = <b>{to_persian_num(mult)}</b>", parse_mode="HTML")
        return True
    if action == "shadow_anon_msg":
        db = await get_db()
        try:
            week = await _week_or_none(db)
            if not week:
                await update.message.reply_text("🌙 هفتهٔ فعالی نیست.", parse_mode="HTML")
                return True
            alias = random.choice(ANON_ALIASES)
            await sdb.add_shadow_message(week["week_id"], alias, None, text[:300])
            # اطلاع به سایه‌های فعال
            for m in await sdb.get_week_members(db, week["week_id"], status="active"):
                try:
                    await ctx.bot.send_message(
                        m["user_id"],
                        f"🎭 <b>پیام جدید در چت مخفی!</b>\nاز: «{esc(alias)}»\n\n"
                        "📤 بخوانش: <code>/shadow_chat</code>", parse_mode="HTML")
                except Exception:
                    pass
        finally:
            await db.close()
        await update.message.reply_text(
            f"✅ پیام ناشناس با اسم «{esc(alias)}» منتشر شد — سایه‌ها فکر می‌کنند یکی از خودشان است! 😏",
            parse_mode="HTML")
        return True
    return False
