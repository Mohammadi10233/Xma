"""
انتخابات فرعونی — V136 (بخش ۲۰ پرامپت حکومت)
=====================================================
چرخه ۱۵ روزه: روز ۱۳ نامزدی (۲۴س) → روز ۱۴ رأی‌گیری (۲۴س) → روز ۱۵ تاجگذاری.
وزن رأی بر اساس سطح: ۱-۵:۰.۵ | ۶-۹:۱.۰ | ۱۰-۱۴:۱.۵ | ۱۵-۱۹:۲.۰ | ۲۰:۳.۰
اگر رهبر فعلی ۷۰٪ آرا بگیرد: بدون انتخابات ۱۵ روز دیگر هم حکومت می‌کند.
جوایز: ۱←رهبر ۱۰۰⭐ | ۲←صدراعظم ۷۵⭐ | ۳←کاهن ۵۰⭐ | ۴←سردار ۲۵⭐ | ۵←خزانه‌دار ۱۰⭐
استثناها (بخش ۲۰.۹): قبیله <۱۰ عضو لغو | تک‌کاندید خودکار | انصراف/بن رهبر = فوری |
کودتا/دخالت ادمین = لغو.
"""
import logging
from datetime import datetime, timedelta, timezone
from telegram import Update
from telegram.error import BadRequest
from telegram.ext import ContextTypes
from db import get_db, get_user, update_user, get_player_level_safe
from utils.keyboards import back_button, safe_edit_or_reply, IKB, KB, COLOR_GREEN, COLOR_BLUE, COLOR_YELLOW, COLOR_RED
from utils.helpers import to_persian_num, esc
from handlers.clan import get_clan_by_id, get_user_clan
from handlers.clan_government import (
    _now, _iso, _fa2en, _parse_amount, _parse_float,
    get_gov_member, member_class, class_label, is_gov_pharaoh,
    get_satisfaction, change_satisfaction, get_loyalty, change_loyalty,
    log_pharaoh_action, announce_clan, COURT_POSITIONS,
)

logger = logging.getLogger(__name__)

ELECTION_CYCLE_DAYS = 15
CANDIDACY_HOURS = 24
VOTING_HOURS = 24
CANDIDACY_FEE = 50000
MAX_CANDIDATES = 5
INCUMBENT_AUTO_WIN_PCT = 70.0
MIN_MEMBERS_FOR_ELECTION = 10
CAMPAIGN_COST = 5000
CAMPAIGN_MAX = 5
ELECTION_REWARDS = [
    (1, "leader", 100),
    (2, "vizier", 75),
    (3, "priest", 50),
    (4, "general", 25),
    (5, "treasurer", 10),
]


def _vote_weight_by_level(level):
    if level >= 20:
        return 3.0
    if level >= 15:
        return 2.0
    if level >= 10:
        return 1.5
    if level >= 6:
        return 1.0
    return 0.5


def _election_box(title):
    return ("╔══════════════════════════╗\n"
            f"║   {title}   ║\n"
            "╚══════════════════════════╝\n\n")


# ==================== شروع انتخابات (تیک) ====================
async def gov_election_start_tick(ctx):
    """هر ۱۵ روز برای هر قبیله: اگر انتخابات فعالی نیست و ۱۵ روز از آخرین دوره گذشته"""
    try:
        db = await get_db()
        async with db.execute("SELECT id, name, leader_id, announce_chat_id FROM clans") as cur:
            clans = await cur.fetchall()
        for c in clans:
            clan_id = c["id"]
            async with db.execute(
                "SELECT 1 FROM clan_elections WHERE clan_id = ? AND status IN ('candidacy','voting') LIMIT 1",
                (clan_id,)) as cur:
                if await cur.fetchone():
                    continue
            async with db.execute(
                "SELECT MAX(started_at) FROM clan_elections WHERE clan_id = ?", (clan_id,)) as cur:
                last_start = (await cur.fetchone())[0]
            if last_start:
                try:
                    if _now() < datetime.fromisoformat(last_start) + timedelta(days=ELECTION_CYCLE_DAYS):
                        continue
                except Exception:
                    pass
            # قبیله کمتر از ۱۰ عضو: لغو (بخش ۲۰.۹)
            async with db.execute("SELECT COUNT(*) FROM clan_members WHERE clan_id = ?", (clan_id,)) as cur:
                n_members = (await cur.fetchone())[0]
            if n_members < MIN_MEMBERS_FOR_ELECTION:
                continue
            async with db.execute(
                "SELECT COALESCE(MAX(election_num),0) + 1 FROM clan_elections WHERE clan_id = ?",
                (clan_id,)) as cur:
                next_num = (await cur.fetchone())[0]
            await db.execute(
                "INSERT INTO clan_elections (clan_id, election_num, started_at, candidacy_end, voting_end, status) "
                "VALUES (?, ?, ?, ?, ?, 'candidacy')",
                (clan_id, next_num, _iso(_now()),
                 _iso(_now() + timedelta(hours=CANDIDACY_HOURS)),
                 _iso(_now() + timedelta(hours=CANDIDACY_HOURS + VOTING_HOURS))))
            await db.commit()
            # اعلام به گروه قبیله
            clan = await get_clan_by_id(db, clan_id)
            txt = (_election_box("🗳️  انتخابات فرعونی آغاز شد") +
                   f"🏛️ قبیله: {esc(clan.get('name') or '')} — دوره {to_persian_num(next_num)}\n\n"
                   f"📅 مرحله ۱: نامزدی\n⏱ مهلت: {to_persian_num(CANDIDACY_HOURS)} ساعت\n"
                   f"🎯 حداکثر کاندید: {to_persian_num(MAX_CANDIDATES)} نفر\n\n"
                   "📋 شرایط نامزدی:\n"
                   "✅ سطح ۱۰ یا بالاتر\n✅ وفاداری بالای ۱۰۰\n"
                   "✅ حداقل ۳۰ روز عضویت\n✅ نداشتن سابقه خیانت\n"
                   "✅ نداشتن پرونده باز در دادگاه\n\n"
                   f"💰 هزینه نامزدی: {to_persian_num(CANDIDACY_FEE)} طلا (به خزانه قبیله)")
            kb = KB([[IKB("📝 کاندید شدن", f"gov_election_candidacy_{next_num}", COLOR_GREEN)],
                     [IKB("🏛️ منوی حکومت", "gov_menu", COLOR_BLUE)]])
            await announce_clan(ctx, db, clan, txt, kb)
        await db.close()
    except Exception as e:
        logger.error(f"gov_election_start_tick error: {e}", exc_info=True)


# ==================== اسکن فازها (هر ۵ دقیقه) ====================
async def election_phase_scan(ctx):
    """انتقال نامزدی→رأی‌گیری→نتایج بر اساس timestamp دیتابیس (مقاوم به ری‌استارت)"""
    try:
        db = await get_db()
        async with db.execute("SELECT * FROM clan_elections WHERE status IN ('candidacy','voting')") as cur:
            rows = await cur.fetchall()
        cols = [d[0] for d in cur.description]
        for row in rows:
            el = dict(zip(cols, row))
            clan = await get_clan_by_id(db, el["clan_id"])
            if not clan:
                await db.execute("UPDATE clan_elections SET status = 'cancelled', ended_at = ? WHERE id = ?",
                                 (_iso(_now()), el["id"]))
                continue
            # کودتای فعال → انتخابات لغو (بخش ۲۰.۹)
            async with db.execute("SELECT 1 FROM clan_coups WHERE clan_id = ? AND status = 'voting'",
                                  (el["clan_id"],)) as cur:
                if await cur.fetchone():
                    await db.execute("UPDATE clan_elections SET status = 'cancelled', ended_at = ? WHERE id = ?",
                                     (_iso(_now()), el["id"]))
                    await db.commit()
                    continue
            now = _now()
            cand_end = datetime.fromisoformat(el["candidacy_end"])
            vote_end = datetime.fromisoformat(el["voting_end"])
            if el["status"] == "candidacy" and now >= cand_end:
                await _start_voting(ctx, db, el, clan)
            elif el["status"] == "voting" and now >= vote_end:
                await _finish_election(ctx, db, el, clan)
        await db.commit()
        await db.close()
    except Exception as e:
        logger.error(f"election_phase_scan error: {e}", exc_info=True)


async def _start_voting(ctx, db, el, clan):
    async with db.execute("SELECT COUNT(*) FROM clan_candidates WHERE election_id = ?", (el["id"],)) as cur:
        n = (await cur.fetchone())[0]
    if n == 0:
        # هیچ کاندیدی — رهبر فعلی می‌ماند
        await db.execute("UPDATE clan_elections SET status = 'no_candidates', ended_at = ? WHERE id = ?",
                         (_iso(_now()), el["id"]))
        await db.commit()
        await announce_clan(ctx, db, clan,
            f"🗳️ انتخابات دوره {to_persian_num(el['election_num'])}: هیچ کاندیدی نیامد!\n👑 فرعون فعلی می‌ماند.")
        return
    if n == 1:
        # تک‌کاندید → خودکار رهبر (بخش ۲۰.۹)
        async with db.execute("SELECT user_id FROM clan_candidates WHERE election_id = ?", (el["id"],)) as cur:
            uid = (await cur.fetchone())[0]
        await _crown(ctx, db, el, clan, [(uid, 0, 100.0)])
        await db.execute("UPDATE clan_elections SET status = 'finished', ended_at = ? WHERE id = ?",
                         (_iso(_now()), el["id"]))
        await db.commit()
        return
    await db.execute("UPDATE clan_elections SET status = 'voting', total_candidates = ? WHERE id = ?",
                     (n, el["id"]))
    await db.commit()
    el["status"] = "voting"
    await announce_clan(ctx, db, clan, await _voting_text(db, el, clan),
                        KB([[IKB("🗳️ رأی‌گیری", "gov_election_vote_menu", COLOR_RED)],
                            [IKB("🏛️ منوی حکومت", "gov_menu", COLOR_BLUE)]]))


async def _voting_text(db, el, clan):
    async with db.execute(
        "SELECT cc.id, cc.user_id, cc.program, u.first_name FROM clan_candidates cc "
        "JOIN users u ON u.user_id = cc.user_id WHERE cc.election_id = ? ORDER BY cc.id",
        (el["id"],)) as cur:
        cands = await cur.fetchall()
    txt = _election_box("🗳️  رای‌گیری آغاز شد!")
    txt += f"📋 لیست کاندیدها ({to_persian_num(len(cands))} نفر):\n\n"
    for i, c in enumerate(cands, 1):
        loy = await get_loyalty(db, el["clan_id"], c["user_id"])
        gm = await get_gov_member(db, el["clan_id"], c["user_id"])
        txt += (f"{to_persian_num(i)}. {esc(c['first_name'] or '')} — ⭐{to_persian_num(int(loy))} — {class_label(gm)}\n"
                f"   برنامه: «{esc((c['program'] or '')[:80])}»\n\n")
    txt += f"⏱ مهلت: {to_persian_num(VOTING_HOURS)} ساعت\n🧮 وزن رأی بر اساس سطح (۱-۵:۰.۵ تا ۲۰:۳.۰)"
    return txt


async def _finish_election(ctx, db, el, clan):
    # شمارش وزنی
    async with db.execute(
        "SELECT cc.id, cc.user_id, COALESCE(SUM(ev.vote_weight),0) AS wv, COUNT(ev.id) AS nv "
        "FROM clan_candidates cc LEFT JOIN clan_election_votes ev ON ev.candidate_id = cc.id "
        "WHERE cc.election_id = ? GROUP BY cc.id ORDER BY wv DESC", (el["id"],)) as cur:
        results = await cur.fetchall()
    if not results:
        await db.execute("UPDATE clan_elections SET status = 'finished', ended_at = ? WHERE id = ?",
                         (_iso(_now()), el["id"]))
        return
    total_w = sum(r["wv"] for r in results) or 1
    winner = results[0]
    pct = winner["wv"] / total_w * 100
    # قاعده ۷۰٪ رهبر فعلی
    if winner["user_id"] == clan.get("leader_id") and pct >= INCUMBENT_AUTO_WIN_PCT:
        await db.execute("UPDATE clan_elections SET status = 'extended', winner_id = ?, ended_at = ? WHERE id = ?",
                         (winner["user_id"], _iso(_now()), el["id"]))
        await db.commit()
        await change_satisfaction(db, el["clan_id"], +5)
        await announce_clan(ctx, db, clan,
            _election_box("👑  تمدید حکومت!") +
            f"🔥 فرعون فعلی با {to_persian_num(int(pct))}٪ آرا، ۱۵ روز دیگر هم حکومت می‌کند!")
        return
    ranked = [(r["user_id"], r["nv"], (r["wv"] / total_w * 100)) for r in results[:5]]
    await _crown(ctx, db, el, clan, ranked)
    await db.execute(
        "UPDATE clan_elections SET status = 'finished', winner_id = ?, total_votes = ?, ended_at = ? WHERE id = ?",
        (winner["user_id"], int(sum(r["nv"] for r in results)), _iso(_now()), el["id"]))
    await db.commit()


async def _crown(ctx, db, el, clan, ranked):
    """تاجگذاری: جایزه‌ها + منصب‌ها + پاداش رأی‌دهندگان"""
    clan_id = el["clan_id"]
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]
    positions = [None, "vizier", "priest", "general", "treasurer"]
    credits = [100, 75, 50, 25, 10]
    txt = _election_box("👑  نتایج انتخابات!")
    txt += "📊 نتایج نهایی:\n"
    for i, (uid, nv, pct) in enumerate(ranked):
        u = await get_user(db, uid)
        name = (u or {}).get("first_name") or str(uid)
        txt += f"{medals[i]} {esc(name)} — {to_persian_num(nv)} رأی ({to_persian_num(int(pct))}٪)\n"
        # منصب و اعتبار
        gm = await get_gov_member(db, clan_id, uid)
        if gm:
            if i == 0:
                await db.execute(
                    "UPDATE clan_members SET gov_class = 'pharaoh', gov_position = NULL WHERE clan_id = ? AND user_id = ?",
                    (clan_id, uid))
                # رهبر سابق → نجیب (اگر خودش نباشد)
                if clan.get("leader_id") and clan["leader_id"] != uid:
                    await db.execute(
                        "UPDATE clan_members SET gov_class = 'noble', gov_position = NULL "
                        "WHERE clan_id = ? AND user_id = ? AND gov_class = 'pharaoh'",
                        (clan_id, clan["leader_id"]))
                    await db.execute(
                        "INSERT INTO clan_leader_history (clan_id, old_leader_id, new_leader_id, reason, changed_by, changed_at) "
                        "VALUES (?, ?, ?, 'election', ?, ?)",
                        (clan_id, clan["leader_id"], uid, uid, _iso(_now())))
                await db.execute("UPDATE clans SET leader_id = ? WHERE id = ?", (uid, clan_id))
                await db.execute(
                    "INSERT INTO clan_salary_settings (clan_id, target_type, target_value, amount, period_days, set_by, set_at) "
                    "VALUES (?, 'user', ?, 500000, 30, ?, ?) "
                    "ON CONFLICT(clan_id, target_type, target_value) DO UPDATE SET amount = 500000, period_days = 30",
                    (clan_id, uid, uid, _iso(_now())))
            elif positions[i]:
                await db.execute(
                    "UPDATE clan_members SET gov_class = 'court', gov_position = ? WHERE clan_id = ? AND user_id = ?",
                    (positions[i], clan_id, uid))
                # سابقهٔ منصب قبلیِ دیگران در همان منصب پاک شود
                await db.execute(
                    "UPDATE clan_members SET gov_class = 'noble', gov_position = NULL "
                    "WHERE clan_id = ? AND gov_position = ? AND user_id != ?",
                    (clan_id, positions[i], uid))
            u2 = await get_user(db, uid)
            if u2:
                await update_user(db, uid, credit=(u2.get("credit") or 0) + credits[i])
        txt += f"   ⭐ +{to_persian_num(credits[i])} اعتبار\n"
    await db.commit()
    # پاداش رأی‌دهندگان: ۵K طلا + ۱۰ اعتبار + ۵ وفاداری
    async with db.execute("SELECT DISTINCT voter_id FROM clan_election_votes WHERE election_id = ?",
                          (el["id"],)) as cur:
        voters = await cur.fetchall()
    for v in voters:
        vu = await get_user(db, v["voter_id"])
        if vu:
            await update_user(db, v["voter_id"], gold=(vu.get("gold") or 0) + 5000,
                              credit=(vu.get("credit") or 0) + 10)
        await change_loyalty(db, clan_id, v["voter_id"], +5)
    await db.commit()
    winner_name = ((await get_user(db, ranked[0][0])) or {}).get("first_name") or ""
    txt += f"\n🎉 رهبر جدید قبیله: <b>{esc(winner_name)}</b>\n📅 دوره حکومت: ۱۵ روز"
    txt += ("\n\n🏆 پاداش ویژه:\n"
            "👑 ۳ دوره پیاپی → «فرعون ابدی» + حقوق ۲ برابر\n"
            "👑 ۱۰۰٪ آرا → «فرعون بیرقیب» + ۱M طلا")
    await announce_clan(ctx, db, clan, txt, KB([[IKB("🏛️ منوی حکومت", "gov_menu", COLOR_YELLOW)]]))
    await change_satisfaction(db, clan_id, +10)


# ==================== بروزرسانی زنده (هر ۳۰ دقیقه) ====================
async def gov_election_live_update_tick(ctx):
    try:
        db = await get_db()
        async with db.execute("SELECT * FROM clan_elections WHERE status = 'voting'") as cur:
            rows = await cur.fetchall()
        cols = [d[0] for d in cur.description]
        for row in rows:
            el = dict(zip(cols, row))
            clan = await get_clan_by_id(db, el["clan_id"])
            if not clan:
                continue
            async with db.execute(
                "SELECT cc.user_id, u.first_name, COALESCE(SUM(ev.vote_weight),0) AS wv "
                "FROM clan_candidates cc JOIN users u ON u.user_id = cc.user_id "
                "LEFT JOIN clan_election_votes ev ON ev.candidate_id = cc.id "
                "WHERE cc.election_id = ? GROUP BY cc.id ORDER BY wv DESC", (el["id"],)) as cur:
                results = await cur.fetchall()
            if not results:
                continue
            total = sum(r["wv"] for r in results) or 1
            bar_len = 10
            txt = _election_box("📊  نتایج زنده")
            for r in results[:5]:
                pct = r["wv"] / total * 100
                filled = int(bar_len * pct / 100)
                bar = "🟩" * filled + "⬜" * (bar_len - filled)
                txt += f"{esc(r['first_name'] or '')} {bar} {to_persian_num(int(pct))}٪\n"
            txt += "\n⏳ رأی‌گیری جریان دارد — از منوی حکومت رأی بده!"
            await announce_clan(ctx, db, clan, txt,
                                KB([[IKB("🗳️ رأی‌گیری", "gov_election_vote_menu", COLOR_RED)]]))
        await db.close()
    except Exception as e:
        logger.error(f"election_live_update error: {e}", exc_info=True)


# ==================== یادآور ساعتی ====================
async def gov_election_reminder_tick(ctx):
    try:
        db = await get_db()
        async with db.execute("SELECT clan_id, status, election_num FROM clan_elections "
                              "WHERE status IN ('candidacy','voting')") as cur:
            rows = await cur.fetchall()
        await db.close()
        for r in rows:
            if r["status"] == "candidacy":
                logger.debug(f"election reminder: clan {r['clan_id']} candidacy phase #{r['election_num']}")
    except Exception as e:
        logger.error(f"election_reminder error: {e}")


# ==================== callbackهای انتخابات ====================
async def route_elections(update, ctx, db, data):
    q = update.callback_query
    user = update.effective_user
    clan, m = await get_user_clan(db, user.id)
    if not clan:
        await safe_edit_or_reply(q, "🚫 عضو قبیله نیستی!", back_button("gov_menu"))
        return
    # ---- اطلاعات ----
    if data in ("gov_election_info", "gov_election"):
        await election_info(update, ctx, db, clan); return
    if data == "gov_election_vote_menu":
        await election_vote_menu(update, ctx, db, clan); return
    if data.startswith("gov_election_vote_"):
        # فرمت: gov_election_vote_{candidate_id}  (بدون underscore اضافه در id)
        try:
            cand_id = int(data.replace("gov_election_vote_", ""))
        except ValueError:
            await q.answer("❌ رأی نامعتبر!", show_alert=True)
            return
        await election_vote(update, ctx, db, clan, cand_id); return
    if data.startswith("gov_election_candidacy_"):
        await election_candidacy_start(update, ctx, db, clan); return
    if data == "gov_election_confirm":
        await election_confirm_candidacy(update, ctx, db, clan); return
    if data == "gov_election_live_results":
        await election_live_results(update, ctx, db, clan); return
    if data == "gov_election_campaign":
        await election_campaign(update, ctx, db, clan); return


async def _get_active_election(db, clan_id):
    async with db.execute(
        "SELECT * FROM clan_elections WHERE clan_id = ? AND status IN ('candidacy','voting') "
        "ORDER BY id DESC LIMIT 1", (str(clan_id),)) as cur:
        row = await cur.fetchone()
    if not row:
        return None
    return dict(zip([d[0] for d in cur.description], row))


async def election_info(update, ctx, db, clan):
    q = update.callback_query
    user = update.effective_user
    el = await _get_active_election(db, clan["id"])
    txt = ("🗳️ <b>انتخابات فرعونی</b>\n\n"
           "📅 چرخه ۱۵ روزه: نامزدی ۲۴س ← رأی‌گیری ۲۴س ← تاجگذاری\n"
           f"🎯 حداکثر {to_persian_num(MAX_CANDIDATES)} کاندید | 💰 هزینه: {to_persian_num(CANDIDACY_FEE)} طلا\n"
           "🧮 وزن رأی: سطح ۱-۵:۰.۵ | ۶-۹:۱ | ۱۰-۱۴:۱.۵ | ۱۵-۱۹:۲ | ۲۰:۳\n"
           f"👑 اگر فرعون فعلی {to_persian_num(int(INCUMBENT_AUTO_WIN_PCT))}٪ بگیرد: ۱۵ روز تمدید!\n\n")
    if not el:
        txt += "⏳ الان انتخابات فعالی نیست — دوره بعدی خودکار شروع می‌شود."
    elif el["status"] == "candidacy":
        try:
            left = max(0, int((datetime.fromisoformat(el["candidacy_end"]) - _now()).total_seconds() // 3600))
        except Exception:
            left = 0
        txt += f"📝 <b>مرحله نامزدی!</b> {to_persian_num(left)} ساعت باقی مانده."
    else:
        txt += "🗳️ <b>مرحله رأی‌گیری جریان دارد!</b> از دکمه زیر رأی بده."
    rows = []
    if el and el["status"] == "candidacy":
        rows.append([IKB("📝 کاندید شدن", "gov_election_candidacy_now", COLOR_GREEN)])
    if el and el["status"] == "voting":
        rows.append([IKB("🗳️ رأی بده", "gov_election_vote_menu", COLOR_RED),
                     IKB("📊 نتایج زنده", "gov_election_live_results", COLOR_BLUE)])
    rows.append([IKB("🔙", "gov_menu", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


async def election_candidacy_start(update, ctx, db, clan):
    q = update.callback_query
    user = update.effective_user
    el = await _get_active_election(db, clan["id"])
    if not el or el["status"] != "candidacy":
        await q.answer("⏳ مرحله نامزدی فعال نیست!", show_alert=True)
        return
    async with db.execute("SELECT COUNT(*) FROM clan_candidates WHERE election_id = ?", (el["id"],)) as cur:
        n = (await cur.fetchone())[0]
    if n >= MAX_CANDIDATES:
        await q.answer(f"🎯 ظرفیت {to_persian_num(MAX_CANDIDATES)} کاندید پر شده!", show_alert=True)
        return
    async with db.execute("SELECT 1 FROM clan_candidates WHERE election_id = ? AND user_id = ?",
                          (el["id"], user.id)) as cur:
        if await cur.fetchone():
            await q.answer("✅ تو قبلاً کاندید شده‌ای!", show_alert=True)
            return
    # چک شرایط (بخش ۲۰.۲)
    u = await get_user(db, user.id)
    plevel = get_player_level_safe(u, user.id)
    loy = await get_loyalty(db, clan["id"], user.id)
    gm = await get_gov_member(db, clan["id"], user.id)
    joined = gm.get("gov_joined_at") or gm.get("joined_at")
    days_in = 999
    if joined:
        try:
            days_in = (_now() - datetime.fromisoformat(str(joined))).days
        except Exception:
            pass
    async with db.execute("SELECT 1 FROM clan_courts WHERE clan_id = ? AND accused_id = ? AND status = 'open'",
                          (clan["id"], user.id)) as cur:
        open_case = await cur.fetchone()
    fails = []
    if plevel < 10:
        fails.append(f"سطح {to_persian_num(plevel)} < ۱۰")
    if loy <= 100:
        fails.append(f"وفاداری {to_persian_num(int(loy))} ≤ ۱۰۰")
    if days_in < 30:
        fails.append(f"عضویت {to_persian_num(days_in)} روز < ۳۰ روز")
    if open_case:
        fails.append("پرونده باز در دادگاه")
    if fails:
        await q.answer("🚫 شرایط کامل نیست: " + " | ".join(fails), show_alert=True)
        return
    if (u.get("gold") or 0) < CANDIDACY_FEE:
        await q.answer(f"💰 {to_persian_num(CANDIDACY_FEE)} طلا برای هزینه نامزدی لازم است!", show_alert=True)
        return
    from handlers.common import ask_for_input
    await ask_for_input(update, ctx,
        "📝 <b>برنامه انتخاباتی</b>\n\n"
        "برنامه‌ات (حداکثر ۱۰۰۰ کاراکتر) را بفرست — به کل قبیله نمایش داده می‌شود:",
        action=f"gov_election_program_{el['id']}")


async def election_input_received(update, ctx, op, text):
    action = op.get("action") or ""
    user = update.effective_user
    db = await get_db()
    try:
        if action.startswith("gov_election_program_"):
            el_id = int(action.replace("gov_election_program_", ""))
            clan, m = await get_user_clan(db, user.id)
            if not clan:
                return True
            u = await get_user(db, user.id)
            if (u.get("gold") or 0) < CANDIDACY_FEE:
                await update.message.reply_text("💰 پول کافی نداری!")
                return True
            async with db.execute("SELECT status FROM clan_elections WHERE id = ?", (el_id,)) as cur:
                st = await cur.fetchone()
            if not st or st[0] != "candidacy":
                await update.message.reply_text("⏳ مرحله نامزدی تمام شد!")
                return True
            async with db.execute("SELECT COUNT(*) FROM clan_candidates WHERE election_id = ?", (el_id,)) as cur:
                n = (await cur.fetchone())[0]
            if n >= MAX_CANDIDATES:
                await update.message.reply_text("🎯 ظرفیت پر شده!")
                return True
            program = text[:1000]
            await update_user(db, user.id, gold=u["gold"] - CANDIDACY_FEE)
            await db.execute("UPDATE clans SET gold = COALESCE(gold,0) + ? WHERE id = ?",
                             (CANDIDACY_FEE, clan["id"]))
            await db.execute(
                "INSERT INTO clan_candidates (election_id, user_id, program, registered_at) VALUES (?, ?, ?, ?)",
                (el_id, user.id, program, _iso(_now())))
            await db.commit()
            await update.message.reply_text(
                f"✅ <b>کاندید شدی!</b>\n\n💰 {to_persian_num(CANDIDACY_FEE)} طلا به خزانه قبیله پرداخت شد\n"
                "🗳️ منتظر مرحله رأی‌گیری باش — تبلیغات هم می‌توانی بکنی!",
                parse_mode="HTML")
            return True
        if action.startswith("gov_election_campaign_"):
            el_id = int(action.replace("gov_election_campaign_", ""))
            clan, m = await get_user_clan(db, user.id)
            if not clan:
                return True
            async with db.execute(
                "SELECT id, user_id FROM clan_candidates WHERE election_id = ? AND user_id = ?",
                (el_id, user.id)) as cur:
                cand = await cur.fetchone()
            if not cand:
                await update.message.reply_text("🚫 تو کاندید این انتخابات نیستی!")
                return True
            async with db.execute("SELECT status FROM clan_elections WHERE id = ?", (el_id,)) as cur:
                st = await cur.fetchone()
            if not st or st[0] != "voting":
                await update.message.reply_text("⏳ تبلیغات فقط در مرحله رأی‌گیری است!")
                return True
            async with db.execute("SELECT COUNT(*) FROM clan_campaign_messages WHERE candidate_id = ?",
                                  (cand["id"],)) as cur:
                n_ads = (await cur.fetchone())[0]
            if n_ads >= CAMPAIGN_MAX:
                await update.message.reply_text(f"🚫 سقف {to_persian_num(CAMPAIGN_MAX)} پیام تبلیغاتی پر شد!")
                return True
            u = await get_user(db, user.id)
            if (u.get("gold") or 0) < CAMPAIGN_COST:
                await update.message.reply_text(f"💰 هر پیام تبلیغ {to_persian_num(CAMPAIGN_COST)} طلا است!")
                return True
            await update_user(db, user.id, gold=u["gold"] - CAMPAIGN_COST)
            await db.execute("UPDATE clans SET gold = COALESCE(gold,0) + ? WHERE id = ?",
                             (CAMPAIGN_COST, clan["id"]))
            await db.execute(
                "INSERT INTO clan_campaign_messages (election_id, candidate_id, message, sent_at, cost) "
                "VALUES (?, ?, ?, ?, ?)",
                (el_id, cand["id"], text[:800], _iso(_now()), CAMPAIGN_COST))
            await db.commit()
            chat_id = clan.get("announce_chat_id")
            if chat_id:
                try:
                    await ctx.bot.send_message(chat_id,
                        f"📣 <b>پیام تبلیغاتی کاندید:</b>\n\n{esc(text[:600])}\n\n"
                        f"💸 هزینه: {to_persian_num(CAMPAIGN_COST)} طلا | "
                        f"📢 تبلیغ {to_persian_num(n_ads + 1)}/{to_persian_num(CAMPAIGN_MAX)}",
                        parse_mode="HTML")
                except Exception:
                    pass
            await update.message.reply_text("✅ تبلیغ منتشر شد!", parse_mode="HTML")
            return True
        return False
    except Exception as e:
        logger.error(f"election_input error: {e}", exc_info=True)
        return False
    finally:
        await db.close()


async def election_confirm_candidacy(update, ctx, db, clan):
    q = update.callback_query
    await election_candidacy_start(update, ctx, db, clan)


async def election_vote_menu(update, ctx, db, clan):
    q = update.callback_query
    user = update.effective_user
    el = await _get_active_election(db, clan["id"])
    if not el or el["status"] != "voting":
        await q.answer("⏳ رأی‌گیری فعالی نیست!", show_alert=True)
        return
    # برده و تعلیق‌شده‌ها رأی ندارند
    async with db.execute("SELECT 1 FROM clan_slavery WHERE slave_id = ? AND status = 'active'",
                          (user.id,)) as cur:
        if await cur.fetchone():
            await q.answer("⛓️ برده حق رأی ندارد!", show_alert=True)
            return
    from handlers.clan_government import is_vote_suspended
    if await is_vote_suspended(db, clan["id"], user.id):
        await q.answer("🚫 حق رأی تو موقتاً قطع است!", show_alert=True)
        return
    async with db.execute(
        "SELECT cc.id, cc.user_id, cc.program, u.first_name FROM clan_candidates cc "
        "JOIN users u ON u.user_id = cc.user_id WHERE cc.election_id = ? ORDER BY cc.id",
        (el["id"],)) as cur:
        cands = await cur.fetchall()
    u = await get_user(db, user.id)
    plevel = get_player_level_safe(u, user.id)
    w = _vote_weight_by_level(plevel)
    txt = (_election_box("🗳️  رأی تو") +
           f"🧮 وزن رأی تو (سطح {to_persian_num(plevel)}): <b>{to_persian_num(w)}</b>\n\n"
           "📋 کاندیدها:\n")
    rows = []
    for c in cands:
        txt += f"{esc(c['first_name'] or '')}: «{esc((c['program'] or '')[:50])}»\n"
        rows.append([IKB(f"✋ {c['first_name'] or 'کاندید'}", f"gov_election_vote_{c['id']}", COLOR_GREEN)])
    rows.append([IKB("📊 نتایج زنده", "gov_election_live_results", COLOR_BLUE)])
    rows.append([IKB("🔙", "gov_election_info", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


async def election_vote(update, ctx, db, clan, cand_id):
    q = update.callback_query
    user = update.effective_user
    el = await _get_active_election(db, clan["id"])
    if not el or el["status"] != "voting":
        await q.answer("⏳ رأی‌گیری تمام شد!", show_alert=True)
        return
    # کاندید که نباشد!
    async with db.execute("SELECT 1 FROM clan_candidates WHERE id = ? AND user_id = ?",
                          (cand_id, user.id)) as cur:
        if await cur.fetchone():
            await q.answer("😅 به خودت نمی‌شود رأی داد!", show_alert=True)
            return
    u = await get_user(db, user.id)
    plevel = get_player_level_safe(u, user.id)
    w = _vote_weight_by_level(plevel)
    await db.execute(
        "INSERT INTO clan_election_votes (election_id, voter_id, candidate_id, voted_at, vote_weight) "
        "VALUES (?, ?, ?, ?, ?) ON CONFLICT(election_id, voter_id) DO NOTHING",
        (el["id"], user.id, cand_id, _iso(_now()), w))
    await db.commit()
    await q.answer("🗳️ رأیت ثبت شد! +۵⭐ وفاداری", show_alert=False)
    await change_loyalty(db, clan["id"], user.id, +5)
    await election_vote_menu(update, ctx, db, clan)


async def election_live_results(update, ctx, db, clan):
    q = update.callback_query
    el = await _get_active_election(db, clan["id"])
    if not el:
        await q.answer("⏳ انتخاباتی نیست!", show_alert=True)
        return
    async with db.execute(
        "SELECT cc.user_id, u.first_name, COALESCE(SUM(ev.vote_weight),0) AS wv "
        "FROM clan_candidates cc JOIN users u ON u.user_id = cc.user_id "
        "LEFT JOIN clan_election_votes ev ON ev.candidate_id = cc.id "
        "WHERE cc.election_id = ? GROUP BY cc.id ORDER BY wv DESC", (el["id"],)) as cur:
        results = await cur.fetchall()
    if not results:
        await q.answer("🈳 هنوز کاندیدی نیست!", show_alert=True)
        return
    total = sum(r["wv"] for r in results) or 1
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]
    txt = "📊 <b>نتایج زنده</b>\n\n"
    for i, r in enumerate(results[:5]):
        pct = r["wv"] / total * 100
        filled = int(10 * pct / 100)
        bar = "🟩" * filled + "⬜" * (10 - filled)
        txt += f"{medals[i]} {esc(r['first_name'] or '')} {bar} {to_persian_num(int(pct))}٪\n"
    await safe_edit_or_reply(q, txt, KB([[IKB("🔙", "gov_election_info", COLOR_BLUE)]]))


async def election_campaign(update, ctx, db, clan):
    from handlers.common import ask_for_input
    q = update.callback_query
    user = update.effective_user
    el = await _get_active_election(db, clan["id"])
    if not el or el["status"] != "voting":
        await q.answer("⏳ تبلیغات فقط در مرحله رأی‌گیری!", show_alert=True)
        return
    async with db.execute("SELECT id FROM clan_candidates WHERE election_id = ? AND user_id = ?",
                          (el["id"], user.id)) as cur:
        cand = await cur.fetchone()
    if not cand:
        await q.answer("🚫 تو کاندید نیستی!", show_alert=True)
        return
    await ask_for_input(update, ctx,
        f"📣 <b>پیام تبلیغاتی</b>\n\nمتن تبلیغ را بفرست:\n"
        f"(هر پیام {to_persian_num(CAMPAIGN_COST)} طلا — حداکثر {to_persian_num(CAMPAIGN_MAX)} پیام)",
        action=f"gov_election_campaign_{el['id']}")


# ==================== لغو توسط ادمین / فوری‌سازی ====================
async def cancel_election(db, clan_id, reason):
    await db.execute(
        "UPDATE clan_elections SET status = 'cancelled', ended_at = ? "
        "WHERE clan_id = ? AND status IN ('candidacy','voting')",
        (_iso(_now()), str(clan_id)))
    await db.commit()
    logger.info(f"election cancelled clan={clan_id} reason={reason}")
