"""
V142: سایه‌های نیل — هستهٔ بازی (هفته، انتخاب، پاداش، مجازات، سرنخ، جشن)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
چرخهٔ هفتگی: شنبه ۰۰:۰۰ (ایران) انتخاب سایه‌ها ← ۷ روز جستجو ← جمعه ۲۳:۵۹ پایان
اگر تا آخر روز هیچ سایه‌ای لو نرود، همهٔ کاربران همان روز مجازات می‌شوند.
"""
import asyncio
import json
import logging
import random
from datetime import timedelta

from telegram import Update
from telegram.ext import ContextTypes

from config import ADMIN_ID, TEST_MODE
import shadow_db as sdb
from shadow_db import (fmt_gold, now_utc, now_iran, parse_iso, day_num_for_week,
                       SHADOW_HUNTER_REWARDS, SHADOW_DAILY_REWARDS,
                       SHADOW_EXPOSURE_CUT_PCT, SHADOW_USER_PUNISHMENT,
                       SHADOW_RANK_REWARDS, SHADOW_PUBLIC_GIFT, SHADOW_GIFT_ITEMS,
                       SHADOW_CELEBRATION_HOURS, SHADOW_CELEBRATION_MSG_GOLD,
                       SHADOW_CELEBRATION_MSG_CAP, SHADOW_MIN_LEVEL)
from db import get_db, get_user, update_user, get_all_groups, add_army_units, add_army_food
from utils.helpers import to_persian_num, esc, clamp_db_int
from utils.keyboards import KB, IKB, back_button, COLOR_BLUE, COLOR_GREEN, COLOR_RED, COLOR_YELLOW
from handlers.common import respond

logger = logging.getLogger(__name__)

# قفل هفته — هیچ دو تیکی همزمان هفته را شروع/تسویه نمی‌کنند
_week_lock = asyncio.Lock()

# شمارندهٔ پیام جشن {user_id: count} — با شروع جشن ریست می‌شود
CELEB_COUNTS = {}

FA_WEEKDAYS = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه", "شنبه", "یکشنبه"]


def raw_day_for_week(week_row):
    """روز خام هفته (بدون سقف ۷) — برای محاسبهٔ مجازاتِ شب قبل"""
    try:
        started = parse_iso(week_row["started_at"])
        if not started:
            return 1
        started_iran = started.astimezone(sdb.IRAN_TZ)
        return max(1, (now_iran() - started_iran).days + 1)
    except Exception:
        return 1


async def rw(db, amount):
    """اعمال ضریب پاداش جهانی (ابزار ادمین)"""
    try:
        return int(int(amount) * await sdb.get_reward_mult(db))
    except Exception:
        return int(amount)


async def announce_all_groups(ctx, text):
    """اعلام عمومی به همهٔ گروه‌های ثبت‌شده — V143: تعداد موفق را برمی‌گرداند"""
    try:
        groups = await get_all_groups()
    except Exception as e:
        logger.error(f"announce groups fetch: {e}")
        return 0
    ok = 0
    for gid in groups:
        try:
            await ctx.bot.send_message(gid, text, parse_mode="HTML",
                                       disable_web_page_preview=True)
            ok += 1
        except Exception:
            pass
    return ok


def _eligibility_funnel_text(stats, test_mode_on):
    """V143: متن قیف تشخیصی — ادمین دقیقاً می‌بیند چرا سایه‌ای انتخاب نشد"""
    total = stats.get("total", 0)
    blocked = stats.get("blocked", 0)
    no_act = stats.get("no_activity", 0)
    no_reg = stats.get("no_register", 0)
    base = stats.get("passed_base", 0)
    recent = stats.get("by_recent", 0)
    elig = stats.get("eligible", 0)
    lines = [
        f"👥 کل کاربران: <b>{to_persian_num(total)}</b> نفر",
        f"🚫 مسدود: {to_persian_num(blocked)} | 😴 غیرفعالِ ۷ روز اخیر: {to_persian_num(no_act)}",
        f"🆕 ثبت‌نام کمتر از {to_persian_num(30)} روز: {to_persian_num(no_reg)}",
        f"🎓 رد شده از هر ۳ فیلتر (فعال+باسابقه+سطح {to_persian_num(SHADOW_MIN_LEVEL)}+): <b>{to_persian_num(base)}</b> نفر",
        f"🎭 سایه در ۳۰ روز اخیر بودند: {to_persian_num(recent)}",
        f"✅ نتیجهٔ نهایی: <b>{to_persian_num(elig)}</b> واجد شرایط",
    ]
    if test_mode_on:
        admin_note = "ادمین به‌عنوان سایه اضافه شد" if stats.get("test_admin_added") else "ادمین از قبل واجد بود"
        lines.append(f"🧪 TEST_MODE: {admin_note}")
    return "\n".join(lines)


# ═══════════════════ شروع هفته ═══════════════════

def _hunter_reward_table_text():
    lines = []
    for d in range(1, 8):
        lines.append(f"روز {to_persian_num(d)} ← 💰 {fmt_gold(SHADOW_HUNTER_REWARDS[d])}")
    return "\n".join(lines)


async def start_new_week_impl(ctx, db, week_type="auto", reset_by=None):
    """V143: شروع هفته + انتخاب سایه‌ها + اعلام عمومی + پیام مخفی به سایه‌ها
    خروجی: (week_or_None, detail_dict) — detail حاوی آمار واقعی ارسال/انتخاب برای گزارش صادقانهٔ ادمین"""
    week, result = await sdb.start_week(db, week_type, reset_by)
    if week is None:
        reason = result.get("reason") if isinstance(result, dict) else str(result)
        if reason in ("not_enough", "duplicate"):
            logger.info(f"shadows week not started: {reason}")
            return None, {"ok": False, "reason": reason,
                          "stats": result.get("stats", {}) if isinstance(result, dict) else {}}
        err = result.get("error", "?") if isinstance(result, dict) else str(result)
        logger.error(f"shadows start_week failed: {err}")
        return None, {"ok": False, "reason": "error", "error": err}
    selected = result
    n = len(selected)
    max_reward = max(SHADOW_HUNTER_REWARDS.values())
    announce = (
        "🌙🔥 <b>سایه‌های نیل بیدار شدند!</b> 🔥🌙\n"
        "╔══════════════════════════╗\n"
        f"║  👥 {to_persian_num(n)} سایهٔ مخفی بین شماست\n"
        "╚══════════════════════════╝\n\n"
        "😈 <b>فرعون اعظم، ۷ خیانتکار را مخفیانه انتخاب کرد.</b>\n"
        "آن‌ها هر روز از مردم دزدی می‌کنند و پول می‌گیرند!\n\n"
        "🎯 <b>وظیفهٔ تو:</b> پیدا کن و شکار کن!\n"
        "📌 دستور: <code>/find آیدی_عددی</code>\n\n"
        f"💰 <b>جدول جایزهٔ شکار:</b>\n{_hunter_reward_table_text()}\n\n"
        "💀 <b>هشدار:</b> هر روزی که هیچ سایه‌ای لو نرود،\n"
        "کل امپراتوری مجازات می‌شود (طلا، گندم، سنگ، چوب)!\n\n"
        "🤫 سایه‌ها خودشان می‌دانند کی هستند... تو نیستی 😏"
    )
    groups_ok = await announce_all_groups(ctx, announce)
    # V143: اگر هیچ گروهی پیام را نگرفت، خودِ ادمین نسخهٔ اعلام را می‌بیند
    # (دیگر هیچ شروعی «بی‌صدا» از چشم ادمین پنهان نمی‌ماند)
    if groups_ok == 0:
        try:
            await ctx.bot.send_message(ADMIN_ID,
                                       "📡 (اعلام به گروه‌ها ناموفق بود — نسخهٔ ادمین)\n\n" + announce,
                                       parse_mode="HTML", disable_web_page_preview=True)
        except Exception:
            pass
    # پیام مخفی به هر سایه — با شمارش واقعی موفق/ناموفق
    dm_ok, dm_fail = 0, 0
    failed_ids = []
    for m in selected:
        try:
            role_line = ("👑 مقام تو: <b>استاد بزرگ فرقه</b> (کنترل خزانه و صندوق اضطراری)"
                         if m["role"] == "master" else "⚔️ عضو فرقهٔ سایه‌ها")
            await ctx.bot.send_message(
                m["user_id"],
                "🎭🤫 <b>تو یکی از «سایه‌های نیل» شدی!</b>\n\n"
                f"📛 اسم مستعار تو: <b>{esc(m['alias'])}</b>\n"
                f"{role_line}\n\n"
                "🔒 تا وقتی لو نروی هر روز پاداش می‌گیری (خودکار، بدون دکمه).\n"
                "📡 پنل مخفی: <code>/shadow</code> (فقط همین‌جا در پیوی!)\n"
                "💬 چت مخفی فرقه: <code>/shadow_chat</code>\n\n"
                "⚠️ <b>هرگز به کسی نگو!</b> اگر لو بروی بخشی از کیسه‌ات می‌سوزد!",
                parse_mode="HTML"
            )
            dm_ok += 1
        except Exception:
            dm_fail += 1
            failed_ids.append(m["user_id"])
    if failed_ids:
        logger.warning(f"shadow DM failed for {len(failed_ids)} users: {failed_ids}")
    logger.info(f"shadow week started: {week['week_id']} with {n} shadows "
                f"(dm_ok={dm_ok}, dm_fail={dm_fail}, groups_ok={groups_ok})")
    detail = {"ok": True, "week_id": week["week_id"], "n": n,
              "dm_ok": dm_ok, "dm_fail": dm_fail, "groups_ok": groups_ok}
    return week, detail


async def start_new_week(ctx, db, week_type="auto", reset_by=None):
    """شروع هفته (سازگار با V142 — فقط week یا None). برای گزارش صادقانهٔ ادمین از start_new_week_impl استفاده کن."""
    week, _detail = await start_new_week_impl(ctx, db, week_type, reset_by)
    return week


# ═══════════════════ پاداش روزانهٔ سایه‌ها ═══════════════════

async def pay_missing_daily_rewards(db, week, limit_day=7):
    """پرداخت پاداش روزهایی که سایه کامل زنده مانده (idempotent — مقاوم به ری‌استارت)
    - سایهٔ فعال: روزهای ۱ تا (امروز-۱)
    - سایهٔ لو‌رفته: روزهای ۱ تا (روزِ لو رفتن - ۱)
    ۱۰٪ هر پاداش خودکار به خزانهٔ مشترک فرقه می‌رود."""
    week_id = week["week_id"]
    members = await sdb.get_week_members(db, week_id, status=None)
    paid_count = 0
    for m in members:
        st = m.get("status")
        if st == "exposed":
            max_d = (m.get("exposed_day") or 1) - 1
        elif st == "active":
            max_d = limit_day - 1
        else:
            continue
        for d in range(1, max_d + 1):
            try:
                async with db.execute(
                    "SELECT 1 FROM shadow_daily_rewards WHERE user_id = ? AND week_id = ? AND day_num = ?",
                    (m["user_id"], week_id, d)
                ) as cur:
                    if await cur.fetchone():
                        continue
                amount = await rw(db, SHADOW_DAILY_REWARDS.get(d, 0))
                if amount <= 0:
                    continue
                await db.execute(
                    "INSERT OR IGNORE INTO shadow_daily_rewards (user_id, week_id, day_num, amount, paid, paid_at) "
                    "VALUES (?, ?, ?, ?, 1, ?)",
                    (m["user_id"], week_id, d, amount, now_utc().isoformat())
                )
                await sdb.bag_add(db, week_id, m["user_id"], amount)
                await sdb.treasury_add(db, week_id, amount * 10 // 100)  # ۱۰٪ خزانه
                paid_count += 1
            except Exception as e:
                logger.error(f"pay_daily user {m['user_id']} day {d}: {e}")
    if paid_count:
        logger.info(f"shadow daily rewards paid: {paid_count} entries ({week_id})")
    return paid_count


# ═══════════════════ مجازات روزانهٔ کاربران ═══════════════════

async def apply_daily_punishment(ctx, db, week, punish_day):
    """بخش ۱۵: اگر در «روز N» هیچ سایه‌ای لو نرفته باشد، همه مجازات می‌شوند"""
    week_id = week["week_id"]
    key = f"punish_done_{week_id}_{punish_day}"
    if await sdb.get_ssetting(db, key):
        return
    try:
        async with db.execute(
            "SELECT COUNT(*) c FROM shadow_findings WHERE week_id = ? AND day_num = ? AND found = 1",
            (week_id, punish_day)
        ) as cur:
            exposed_today = (await cur.fetchone())["c"]
        punish = SHADOW_USER_PUNISHMENT.get(punish_day, {"gold": 1})
        if exposed_today > 0:
            text = (
                "🎉 <b>امروز کسی مجازات نمی‌شود!</b>\n\n"
                f"💀 در روز {to_persian_num(punish_day)}، {to_persian_num(exposed_today)} سایه لو رفت\n"
                "👑 فرعون اعظم از شما راضی است... فعلاً 😏\n\n"
                f"🌙 هنوز سایه‌های مخفی در امپراتوری هستند — <code>/find آیدی</code>"
            )
        else:
            parts = []
            res_names = {"gold": "🪙 طلا", "wheat": "🌾 گندم", "stone": "🪨 سنگ", "wood": "🪵 چوب"}
            for res, pct in punish.items():
                await db.execute(
                    f"UPDATE users SET {res} = CAST(MAX(0, {res} * (100 - ?) / 100) AS INTEGER) "
                    "WHERE is_blocked = 0 AND user_id != ?",
                    (pct, ADMIN_ID)
                )
                parts.append(f"{res_names.get(res, res)} -{to_persian_num(pct)}٪")
            day_now = day_num_for_week(week)
            bounty = SHADOW_HUNTER_REWARDS.get(day_now, SHADOW_HUNTER_REWARDS[7])
            text = (
                f"💀 <b>مجازات روز {to_persian_num(punish_day)}</b> 💀\n\n"
                "😠 سایه‌ها هنوز آزادند! خشم فرعون بر همه سرازیر شد:\n"
                f"🩸 {' | '.join(parts)}\n\n"
                f"🎯 جایزهٔ شکار امروز: <b>{fmt_gold(bounty)}</b> طلا\n"
                f"🔍 <code>/find آیدی_عددی</code> — سایه‌ها را پیدا کن و نجات پیدا کن!"
            )
            await db.execute(
                "INSERT INTO shadow_penalties (week_id, user_id, day_num, penalty_data, applied_at) "
                "VALUES (?, 0, ?, ?, ?)",
                (week_id, punish_day, json.dumps(punish, ensure_ascii=False), now_utc().isoformat())
            )
        await sdb.set_ssetting(db, key, "1")
        await db.commit()
        await announce_all_groups(ctx, text)
    except Exception as e:
        logger.error(f"apply_daily_punishment: {e}", exc_info=True)


# ═══════════════════ سرنخ روزانه (ساعت ۱۲:۰۰) ═══════════════════

_PERSIAN_LETTERS = set("آأإابپتثجچحخدذرزژسشصضطظعغفقکگلمنوهی")


def _first_letter(name):
    for ch in (name or "").strip():
        if ch in _PERSIAN_LETTERS:
            return ch
    return None


async def _clue_target_user(db, week, day):
    """هدف سرنخ: اگر سرنخ دروغ فعال است → کاربر بی‌گناه؛ وگرنه یک سایهٔ واقعی (بدون سکوت مطلق)"""
    week_id = week["week_id"]
    fc = await sdb.get_ssetting(db, f"falseclue_{week_id}_{day}")
    if fc:
        await sdb.del_ssetting(db, f"falseclue_{week_id}_{day}")
        try:
            fc_uid = int(fc)
        except (TypeError, ValueError):
            fc_uid = 0
        if fc_uid:
            u = await get_user(db, fc_uid)
            if u:
                return u
    members = await sdb.get_week_members(db, week_id, status="active")
    silence_cutoff = (now_utc() - timedelta(hours=24)).isoformat()
    candidates = []
    for m in members:
        async with db.execute(
            "SELECT 1 FROM shadow_powers_used WHERE week_id = ? AND user_id = ? AND power_type = 'silence' AND used_at >= ?",
            (week_id, m["user_id"], silence_cutoff)
        ) as cur:
            if await cur.fetchone():
                continue
        candidates.append(m)
    if not candidates:
        return None
    m = random.choice(candidates)
    return await get_user(db, m["user_id"])


def _wealth_bucket(gold):
    if gold < 100_000:
        return "کم‌بضاعت (زیر ۱۰۰ هزار طلا)"
    if gold < 1_000_000:
        return "متوسط (بین ۱۰۰ هزار تا ۱ میلیون طلا)"
    if gold < 10_000_000:
        return "ثروتمند (بین ۱ تا ۱۰ میلیون طلا)"
    if gold < 100_000_000:
        return "خیلی ثروتمند (بین ۱۰ تا ۱۰۰ میلیون طلا)"
    return "میلیاردر (بیش از ۱۰۰ میلیون طلا!)"


PET_NAMES = {"cat": "گربه", "falcon": "شاهین", "camel": "شتر", "scorpion": "عقرب", "dragon": "اژدهای نیل"}
CLASS_NAMES = {"peasant": "دهقان", "merchant": "بازرگان", "noble": "اشراف",
               "priest": "کاهن", "slave": "برده", "royal": "خاندان سلطنتی"}


async def generate_clue(db, week, day):
    """ساخت متن سرنخ روز — انواع ۹گانه + سرنخ طلایی ۲۰٪"""
    day_now = day_num_for_week(week)
    bounty = await rw(db, SHADOW_HUNTER_REWARDS.get(day_now, SHADOW_HUNTER_REWARDS[7]))
    header = (
        f"🔍 <b>سرنخ روز {to_persian_num(day)}</b> — سایه‌های نیل 🌙\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
    )
    target = await _clue_target_user(db, week, day)
    if not target:
        return header + "امروز سرنخی در دست نیست... سایه‌ها زیاد حرف می‌زنند! 🤫"
    kinds = ["level", "wealth", "clan", "clasz", "battle", "member", "pet", "loyalty"]
    if random.random() < 0.20:  # سرنخ طلایی
        letter = _first_letter(target.get("first_name") or "")
        if letter:
            body = f"🔠 <b>اسم یکی از سایه‌ها با حرف «{letter}» شروع می‌شود!</b> 🌟"
        else:
            body = None
        if body is None:
            body = f"📊 یکی از سایه‌ها سطح <b>{to_persian_num(max(1, (target.get('player_level') or 1) - 1))} تا {to_persian_num(min(20, (target.get('player_level') or 1) + 1))}</b> دارد"
    else:
        kind = random.choice(kinds)
        if kind == "level":
            lvl = target.get("player_level") or 1
            body = f"📊 یکی از سایه‌ها سطح <b>{to_persian_num(max(1, lvl - 1))} تا {to_persian_num(min(20, lvl + 1))}</b> دارد"
        elif kind == "wealth":
            body = f"💰 یکی از سایه‌ها <b>{esc(_wealth_bucket(target.get('gold') or 0))}</b> است"
        elif kind == "clan":
            async with db.execute(
                "SELECT c.name FROM clan_members cm JOIN clans c ON c.id = cm.clan_id WHERE cm.user_id = ?",
                (target["user_id"],)
            ) as cur:
                crow = await cur.fetchone()
            if crow:
                body = f"🏛️ یکی از سایه‌ها عضو قبیلهٔ <b>{esc(crow['name'])}</b> است"
            else:
                body = "🏛️ یکی از سایه‌ها <b>عضو هیچ قبیله‌ای نیست</b>"
        elif kind == "clasz":
            async with db.execute(
                "SELECT gov_class FROM clan_members WHERE user_id = ?", (target["user_id"],)
            ) as cur:
                crow = await cur.fetchone()
            gc = crow["gov_class"] if crow and crow["gov_class"] else None
            if gc:
                body = f"🎭 یکی از سایه‌ها در قبیله‌اش «<b>{esc(CLASS_NAMES.get(gc, gc))}</b>» است"
            else:
                body = "🎭 یکی از سایه‌ها <b>کاربر عادی بیرون از قبیله‌هاست</b>"
        elif kind == "battle":
            wins = target.get("pure_wins") or 0
            lo = max(0, wins - max(3, wins // 5))
            body = f"⚔️ یکی از سایه‌ها بین <b>{to_persian_num(lo)} تا {to_persian_num(wins + 5)}</b> پیروزی نبرد دارد"
        elif kind == "member":
            reg = parse_iso(target.get("registered_at"))
            if reg:
                days = max(1, (now_utc() - reg).days)
                lo = max(1, days - 10)
                body = f"📅 یکی از سایه‌ها بین <b>{to_persian_num(lo)} تا {to_persian_num(days + 10)} روز</b> پیش عضو امپراتوری شده"
            else:
                body = "📅 یکی از سایه‌ها از اعضای قدیمی امپراتوری است"
        elif kind == "pet":
            async with db.execute(
                "SELECT pet_type FROM user_pets WHERE user_id = ?", (target["user_id"],)
            ) as cur:
                prow = await cur.fetchone()
            if prow:
                body = f"🐾 یکی از سایه‌ها حیوان خانگی‌اش «<b>{esc(PET_NAMES.get(prow['pet_type'], prow['pet_type']))}</b>» است"
            else:
                body = "🐾 یکی از سایه‌ها <b>هیچ حیوان خانگی ندارد</b>"
        else:  # loyalty
            credit = target.get("credit") or 0
            body = f"🌟 وفاداری یکی از سایه‌ها: <b>{to_persian_num(max(0, credit - 50))} تا {to_persian_num(credit + 50)}</b> اعتبار"
    return (
        header + body + "\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🎯 جایزهٔ شکار امروز: <b>{fmt_gold(bounty)}</b> طلا\n"
        "📌 <code>/find آیدی_عددی</code> — شکارش کن تا مجازات متوقف شود!"
    )


# ═══════════════════ لو رفتن / فرار ═══════════════════

async def _add_real_gold(db, user_id, amount):
    if amount and amount != 0:
        await db.execute("UPDATE users SET gold = MAX(0, gold + ?) WHERE user_id = ?",
                         (int(amount), user_id))


async def expose_shadow(ctx, db, week, member, hunter_id=None, hunter_name=None, via_admin=False):
    """بخش ۸+۱۰-ب: سایه لو رفت — کسر پله‌ای فقط از کیسه، منابع اصلی دست نمی‌خورد"""
    week_id = week["week_id"]
    day = day_num_for_week(week)
    cut = SHADOW_EXPOSURE_CUT_PCT.get(day, 70)
    bag = await sdb.get_bag(db, week_id, member["user_id"], create=True)
    total = bag.get("personal_bag") or 0
    paid_out = total * (100 - cut) // 100
    burned = total - paid_out
    revenge_note = ""
    # 🔥 انتقام مسلح؟ شکارچی تا ۲M به سایه پس می‌دهد
    if member.get("revenge_armed") and hunter_id:
        hunter = await get_user(db, hunter_id)
        if hunter:
            drain = min(2_000_000, hunter.get("gold") or 0)
            if drain > 0:
                await _add_real_gold(db, hunter_id, -drain)
                await _add_real_gold(db, member["user_id"], drain)
                revenge_note = (
                    f"\n🔥 <b>انتقام سایه!</b> شکارچی {fmt_gold(drain)} طلا به سایهٔ لو‌رفته پس داد!"
                )
    # واریز فوری (۱۰۰-X)٪ کیسه به طلای واقعی
    await _add_real_gold(db, member["user_id"], paid_out)
    await db.execute(
        "UPDATE shadow_members SET status = 'exposed', exposed_day = ?, exposed_by = ?, revenge_armed = 0 "
        "WHERE week_id = ? AND user_id = ?",
        (day, hunter_id, week_id, member["user_id"])
    )
    await db.commit()
    # پیام‌های مخفی‌اش می‌سوزد
    await sdb.delete_user_messages(member["user_id"])
    # اعلام عمومی
    who = f"👑 <b>فرعون اعظم</b> خودش او را یافت!" if via_admin else f"🎯 شکارچی: <b>{esc(hunter_name or 'نامشخص')}</b>"
    remain = len(await sdb.get_week_members(db, week_id, status="active"))
    text = (
        "💀🚨 <b>یک سایه لو رفت!</b> 🚨💀\n"
        "╔══════════════════════════╗\n"
        f"║  🎭 «{esc(member['alias'])}» اسیر شد\n"
        "╚══════════════════════════╝\n\n"
        f"📅 روز {to_persian_num(day)} از هفته | {who}\n"
        f"🩸 کسر پله‌ای: <b>{to_persian_num(cut)}٪</b> از کیسهٔ سایه"
        + (f" ({fmt_gold(burned)} طلا سوخت)" if burned > 0 else "")
        + (f"\n💰 {fmt_gold(paid_out)} طلا باقی‌ماندهٔ کیسه به او برگشت" if paid_out > 0 else "")
        + revenge_note
        + (f"\n\n🌙 هنوز <b>{to_persian_num(remain)} سایهٔ مخفی</b> در امپراتوری پرسه می‌زنند!"
           if remain > 0 else "\n\n🎉 همهٔ سایه‌ها پیدا شدند! جشن پیروزی نزدیک است...")
    )
    await announce_all_groups(ctx, text)
    # اگر همه لو رفتند → پایان زودهنگام هفته
    if remain == 0:
        async with _week_lock:
            fresh = await sdb.get_active_week(db)
            if fresh and fresh["week_id"] == week_id:
                await settle_week(ctx, db, dict(fresh))
        return None
    return text


async def surrender_shadow(ctx, db, week, member):
    """بخش ۱۰-ج: فرار — ۵۰٪ به سایه، ۳۰٪ می‌سوزد، ۲۰٪ به خزانهٔ فرقه"""
    week_id = week["week_id"]
    bag = await sdb.get_bag(db, week_id, member["user_id"], create=True)
    total = bag.get("personal_bag") or 0
    keep = total * 50 // 100
    to_guild = total * 20 // 100
    burned = total - keep - to_guild
    await _add_real_gold(db, member["user_id"], keep)
    if to_guild > 0:
        await sdb.treasury_add(db, week_id, to_guild)
    await db.execute(
        "UPDATE shadow_members SET status = 'surrendered', revenge_armed = 0 "
        "WHERE week_id = ? AND user_id = ?",
        (week_id, member["user_id"])
    )
    await db.commit()
    await sdb.delete_user_messages(member["user_id"])
    remain = len(await sdb.get_week_members(db, week_id, status="active"))
    text = (
        "🏳️ <b>یک سایه خودش را تسلیم کرد!</b>\n\n"
        f"🎭 «{esc(member['alias'])}» دیگر نمی‌جنگد...\n"
        f"💰 {fmt_gold(keep)} طلا (۵۰٪ کیسه) نزد خودش ماند\n"
        f"🏛️ {fmt_gold(to_guild)} طلا (۲۰٪) به خزانهٔ فرقه رسید\n"
        f"🔥 {fmt_gold(burned)} طلا (۳۰٪) در نیل غرق شد\n"
        + (f"\n🌙 {to_persian_num(remain)} سایهٔ مخفی هنوز آزادند!" if remain > 0
           else "\n🎉 دیگر هیچ سایهٔ فعالی نمانده!")
    )
    await announce_all_groups(ctx, text)
    if remain == 0:
        async with _week_lock:
            fresh = await sdb.get_active_week(db)
            if fresh and fresh["week_id"] == week_id:
                await settle_week(ctx, db, dict(fresh))
    return text


# ═══════════════════ تسویه و پایان هفته (بخش ۱۰-آ/د + ۲۰ + ۲۱ + ۱۹) ═══════════════════

def _rank_rewards_for(rank):
    if rank <= 3:
        return SHADOW_RANK_REWARDS[rank]
    if rank <= 5:
        return SHADOW_RANK_REWARDS[4]
    if rank <= 10:
        return SHADOW_RANK_REWARDS[6]
    return None


async def settle_week(ctx, db, week):
    """پایان هفته: تسویه کیسه‌ها، جوایز رتبه‌ای، هدیهٔ عمومی، جشن، آرشیو، پاکسازی"""
    week_id = week["week_id"]
    logger.info(f"shadow week settling: {week_id}")
    members = await sdb.get_week_members(db, week_id, status=None)
    # ۱) پاداش روزهای باقی‌ماندهٔ سایه‌های زنده (تا آخرین روز)
    await pay_missing_daily_rewards(db, week, limit_day=7)
    # ۲) خزانهٔ مشترک بین سایه‌های زنده تقسیم می‌شود؛ صندوق اضطراری به استاد بزرگ
    tr, ef = await sdb.get_shared_balances(db, week_id)
    actives = [m for m in members if m.get("status") == "active"]
    if tr > 0 and actives:
        share = tr // len(actives)
        for m in actives:
            await sdb.bag_add(db, week_id, m["user_id"], share)
        await db.execute("UPDATE shadow_bags SET shared_treasury = 0 WHERE week_id = ?", (week_id,))
    if ef > 0:
        master = next((m for m in actives if m.get("role") == "master"), None)
        if master:
            await sdb.bag_add(db, week_id, master["user_id"], ef)
        elif actives:  # استاد بزرگ نبود → بین بقیه
            share = ef // len(actives)
            for m in actives:
                await sdb.bag_add(db, week_id, m["user_id"], share)
        await db.execute("UPDATE shadow_bags SET emergency_fund = 0 WHERE week_id = ?", (week_id,))
    # ۳) بونوس «سایهٔ برتر از نظر فرقه» (رأی‌گیری مخفی) — ۱۰٪ اضافه روی کیسه
    votes = {}
    try:
        async with db.execute(
            "SELECT user_id, power_type, MAX(id) mx FROM shadow_powers_used "
            "WHERE week_id = ? AND power_type LIKE 'vote:%' GROUP BY user_id",
            (week_id,)
        ) as cur:
            for r in await cur.fetchall():
                try:
                    target = int(r["power_type"].split(":", 1)[1])
                    votes.setdefault(target, set()).add(r["user_id"])
                except Exception:
                    pass
    except Exception as e:
        logger.error(f"settle votes: {e}")
    top_shadow = None
    if votes:
        best_target, best_votes = max(votes.items(), key=lambda kv: len(kv[1]))
        best_n = len(best_votes)  # V190: max() خودِ set را برمی‌گرداند نه طولش — باگ هفتگی
        if best_n >= 1 and any(m["user_id"] == best_target and m.get("status") == "active" for m in members):
            top_shadow = best_target
            bag = await sdb.get_bag(db, week_id, best_target, create=True)
            bonus = (bag.get("personal_bag") or 0) * 10 // 100
            if bonus > 0:
                await sdb.bag_add(db, week_id, best_target, bonus)
    # ۴) واریز نهایی کیسه‌های سایه‌های زنده (۱۰۰٪ - موفقیت/تایم‌اوت)
    survived = []
    for m in actives:
        bag = await sdb.get_bag(db, week_id, m["user_id"])
        amount = (bag or {}).get("personal_bag") or 0
        if amount > 0:
            await _add_real_gold(db, m["user_id"], amount)
        await db.execute(
            "UPDATE shadow_members SET status = 'survived' WHERE week_id = ? AND user_id = ?",
            (week_id, m["user_id"])
        )
        await sdb.grant_title(db, m["user_id"], "سایهٔ افسانه‌ای", "🌙", 7,
                              f"هفتهٔ کامل مخفی ماند ({week_id})")
        survived.append((m, amount))
    await db.commit()
    # ۵) رتبه‌بندی شکارچی‌ها + جوایز پله‌ای
    ranked = []
    try:
        async with db.execute(
            "SELECT hunter_id, COUNT(*) c, MIN(found_at) fa FROM shadow_findings "
            "WHERE week_id = ? AND found = 1 GROUP BY hunter_id "
            "ORDER BY c DESC, fa ASC LIMIT 10",
            (week_id,)
        ) as cur:
            for r in await cur.fetchall():
                ranked.append({"hunter_id": r["hunter_id"], "count": r["c"]})
    except Exception as e:
        logger.error(f"settle ranks: {e}")
    total_found = sum(r["count"] for r in ranked)
    winners_text = ""
    for i, r in enumerate(ranked):
        rank = i + 1
        rr = _rank_rewards_for(rank)
        if not rr:
            break
        gold, swords, soldiers, wolves, priests, elephants, meat = rr
        gold = await rw(db, gold)
        uid = r["hunter_id"]
        try:
            await db.execute("UPDATE users SET sword_count = sword_count + ? WHERE user_id = ?",
                             (swords, uid))
            if soldiers:
                await add_army_units(db, uid, "soldier", soldiers)
            if wolves:
                await add_army_units(db, uid, "wolf", wolves)
            if priests:
                await add_army_units(db, uid, "priest", priests)
            if elephants:
                await add_army_units(db, uid, "elephant", elephants)
            if meat:
                await add_army_food(db, uid, "meat", meat)
            await db.execute("UPDATE users SET gold = gold + ? WHERE user_id = ?", (gold, uid))
            medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(rank, f"🏅{to_persian_num(rank)}")
            u = await get_user(db, uid)
            winners_text += (
                f"{medal} <b>{esc((u or {}).get('first_name') or '؟')}</b> — "
                f"{to_persian_num(r['count'])} شکار: 💰{fmt_gold(gold)} | ⚔️{to_persian_num(swords)} شمشیر | "
                f"🗡️{to_persian_num(soldiers)} سرباز | 🐺{to_persian_num(wolves)} گرگ | "
                f"🔮{to_persian_num(priests)} کاهن | 🐘{to_persian_num(elephants)} فیل\n"
            )
            await db.execute(
                "INSERT INTO shadow_winners (week_id, user_id, rank, rewards, won_at) VALUES (?, ?, ?, ?, ?)",
                (week_id, uid, rank, json.dumps({"gold": gold, "swords": swords, "soldiers": soldiers,
                                                 "wolves": wolves, "priests": priests,
                                                 "elephants": elephants, "meat": meat},
                                                ensure_ascii=False), now_utc().isoformat())
            )
            if rank == 1:
                await sdb.grant_title(db, uid, "خدای سایه", "👑", 7, "بهترین شکارچی هفته")
        except Exception as e:
            logger.error(f"rank reward {uid}: {e}")
    await db.commit()
    # ۶) هدیهٔ عمومی به همه + آیتم رندوم + لقب «ناجی امپراتوری» (یک UPDATE انبوه)
    gift = SHADOW_PUBLIC_GIFT
    g_gold = await rw(db, gift["gold"])
    try:
        await db.execute(
            "UPDATE users SET gold = gold + ?, wheat = wheat + ?, stone = stone + ?, "
            "wood = wood + ?, credit = credit + ? WHERE is_blocked = 0 AND user_id != ?",
            (g_gold, gift["wheat"], gift["stone"], gift["wood"], gift["credit"], ADMIN_ID)
        )
        await db.commit()
        # آیتم رندوم + لقب «ناجی امپراتوری» برای همه (انبوه، یک تراکنش)
        try:
            async with db.execute(
                "SELECT user_id FROM users WHERE is_blocked = 0 AND user_id != ?", (ADMIN_ID,)
            ) as cur:
                uid_rows = await cur.fetchall()
            now_i = now_utc().isoformat()
            exp_i = (now_utc() + timedelta(days=7)).isoformat()
            item_rows = []
            title_rows = []
            for r in uid_rows:
                item_rows.append((r["user_id"], "shadow_gift", random.choice(SHADOW_GIFT_ITEMS), 1))
                title_rows.append((r["user_id"], "ناجی امپراتوری", "🏛️", now_i, exp_i,
                                   f"پایان هفتهٔ {week_id}"))
            if item_rows:
                await db.executemany(
                    "INSERT INTO inventory (user_id, item_type, item_name, quantity) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(user_id, item_type, item_name) DO UPDATE SET quantity = quantity + 1",
                    item_rows
                )
            if title_rows:
                await db.executemany(
                    "INSERT INTO user_titles (user_id, title, icon, category, granted_at, expires_at, reason, is_active) "
                    "VALUES (?, ?, ?, 'shadow', ?, ?, ?, 1)",
                    title_rows
                )
            await db.commit()
        except Exception as e:
            logger.error(f"public gift items/titles: {e}")
    except Exception as e:
        logger.error(f"public gift: {e}")
    # ۷) آرشیو + پایان هفته
    ends_iran = parse_iso(week["ends_at"]).astimezone(sdb.IRAN_TZ) if week.get("ends_at") else now_iran()
    summary = json.dumps({
        "shadows": len(members), "found": total_found, "survived": len(survived),
        "top_hunter": ranked[0]["hunter_id"] if ranked else None,
        "top_shadow": top_shadow,
    }, ensure_ascii=False)
    try:
        await db.execute(
            "INSERT INTO shadow_archive (week_id, ended_at, total_shadows, total_found, winner_id, summary) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (week_id, now_utc().isoformat(), len(members), total_found,
             ranked[0]["hunter_id"] if ranked else None, summary)
        )
        await db.execute("UPDATE shadow_weeks SET status = 'ended' WHERE week_id = ?", (week_id,))
        for tbl in ("shadow_members", "shadow_bags", "shadow_daily_rewards", "shadow_attacks",
                    "shadow_powers_used", "shadow_messages_log", "shadow_findings", "shadow_penalties"):
            await db.execute(f"DELETE FROM {tbl} WHERE week_id = ?", (week_id,))
        await db.execute("DELETE FROM shadow_settings WHERE key LIKE ?", (f"%{week_id}%",))
        await db.execute("UPDATE shadow_settings SET value = '0' WHERE key = 'celebrate_until'")
        await db.commit()
    except Exception as e:
        logger.error(f"settle archive/cleanup: {e}", exc_info=True)
    # ۸) پاکسازی دیتابیس چت مخفی (بخش ۱۹)
    await sdb.reset_shadow_db()
    CELEB_COUNTS.clear()
    # ۹) جشن پیروزی (فقط اگر حداقل یک سایه پیدا شده باشد)
    if total_found > 0:
        until = now_utc() + timedelta(hours=SHADOW_CELEBRATION_HOURS)
        await sdb.set_ssetting(db, "celebrate_until", until.isoformat())
        CELEB_COUNTS.clear()
        celeb = (
            "🎉🔥 <b>جشن پیروزی امپراتوری!</b> 🔥🎉\n\n"
            f"💀 همهٔ سایه‌های نیل شکست خوردند! ({to_persian_num(total_found)} شکار)\n"
            "🔥 مشعل‌ها روشن شد! برای یک ساعت:\n"
            f"💰 هر پیام در گروه = <b>+{fmt_gold(SHADOW_CELEBRATION_MSG_GOLD)} طلا</b>\n\n"
            + (f"🏅 <b>شکارچیان برتر:</b>\n{winners_text}\n" if winners_text else "")
            + f"🎁 <b>هدیهٔ عمومی به همه:</b>\n"
              f"💰 +{fmt_gold(g_gold)} طلا | 🌾 +{fmt_gold(gift['wheat'])} | 🪨 +{fmt_gold(gift['stone'])} | "
              f"🪵 +{fmt_gold(gift['wood'])} | ⭐ +{to_persian_num(gift['credit'])} اعتبار\n"
              "🎁 +۱ آیتم رندوم | 🎭 لقب «ناجی امپراتوری» (۷ روز)\n\n"
            + (f"🌙 «سایهٔ برتر از نظر فرقه» هم بونوس گرفت!" if top_shadow else "")
        )
        await announce_all_groups(ctx, celeb)
    else:
        text = (
            "🌙 <b>سایه‌های نیل پیروز شدند!</b>\n\n"
            f"😈 هیچ‌کس پیدا نشد! {to_persian_num(len(survived))} سایه با کیسهٔ کامل فرار کردند...\n"
            "⚖️ انتقام امپراتوری به هفتهٔ بعد موکول شد! آماده باش ⚔️"
        )
        await announce_all_groups(ctx, text)
    logger.info(f"shadow week ended: {week_id} (found={total_found}, survived={len(survived)})")
    return week.get("next_auto_start")


# ═══════════════════ تیک‌های زمان‌بندی (بخش ۲۳) ═══════════════════

async def shadow_week_check_tick(ctx):
    """۱) هر ۱ ساعت: چک پایان هفته / شروع هفتهٔ جدید (شنبه ۰۰:۰۰ یا next_auto_start)"""
    try:
        async with _week_lock:
            db = await get_db()
            try:
                week = await sdb.get_active_week(db)
                if week:
                    ends = parse_iso(week["ends_at"])
                    if ends and now_utc() >= ends:
                        nas = await settle_week(ctx, db, dict(week))
                        nd = parse_iso(nas) if nas else None
                        if not nd or now_utc() >= nd:
                            await start_new_week(ctx, db, "auto")
                        else:
                            await sdb.set_ssetting(db, "next_auto_start", nas)
                    return
                nas = await sdb.get_ssetting(db, "next_auto_start")
                nd = parse_iso(nas) if nas else None
                if nd and now_utc() < nd:
                    return
                await start_new_week(ctx, db, "auto")
            finally:
                await db.close()
    except Exception as e:
        logger.error(f"shadow_week_check_tick: {e}", exc_info=True)


async def shadow_weekly_reset_tick(ctx):
    """۶) ایمنی اضافهٔ شنبه ۰۰:۰۰ — همان منطق week_check (idempotent با قفل)"""
    await shadow_week_check_tick(ctx)


async def shadow_daily_reward_tick(ctx):
    """۲) هر ۱ ساعت: پرداخت پاداش روزهای کامل‌شده + مجازات روزانه در ۰۰:۰۰ ایران"""
    try:
        db = await get_db()
        try:
            week = await sdb.get_active_week(db)
            if not week:
                return
            await pay_missing_daily_rewards(db, week, limit_day=day_num_for_week(week))
            iran = now_iran()
            if iran.hour == 0:
                punish_day = raw_day_for_week(week) - 1
                if 1 <= punish_day <= 7:
                    await apply_daily_punishment(ctx, db, week, punish_day)
        finally:
            await db.close()
    except Exception as e:
        logger.error(f"shadow_daily_reward_tick: {e}", exc_info=True)


async def shadow_clue_tick(ctx):
    """۳) هر ۱ ساعت (فقط ۱۲:۰۰ ایران): سرنخ روزانه به همهٔ گروه‌ها"""
    try:
        db = await get_db()
        try:
            week = await sdb.get_active_week(db)
            if not week:
                return
            if now_iran().hour != 12:
                return
            day = day_num_for_week(week)
            key = f"clue_done_{week['week_id']}_{day}"
            if await sdb.get_ssetting(db, key):
                return
            clue = await generate_clue(db, week, day)
            await sdb.set_ssetting(db, key, "1")
            await announce_all_groups(ctx, clue)
        finally:
            await db.close()
    except Exception as e:
        logger.error(f"shadow_clue_tick: {e}", exc_info=True)


async def shadow_attack_tick(ctx):
    """۴) هر ۱ ساعت: حمله‌های خودکار سایه‌ها (در shadow_combat)"""
    try:
        db = await get_db()
        try:
            week = await sdb.get_active_week(db)
            if not week:
                return
            from handlers.shadow_combat import auto_attack_tick
            await auto_attack_tick(ctx, db, week)
        finally:
            await db.close()
    except Exception as e:
        logger.error(f"shadow_attack_tick: {e}", exc_info=True)


async def shadow_message_cleanup_tick(ctx):
    """۵) هر ۱ ساعت: پاکسازی پیام‌های منقضی چت مخفی"""
    try:
        await sdb.cleanup_expired_messages()
    except Exception as e:
        logger.error(f"shadow_message_cleanup_tick: {e}")


async def shadow_title_expiry_tick(ctx):
    """۷) هر ۱ ساعت: انقضای لقب‌های ۷ روزه (ادمین معاف)"""
    try:
        db = await get_db()
        try:
            await sdb.expire_titles_tick(db)
        finally:
            await db.close()
    except Exception as e:
        logger.error(f"shadow_title_expiry_tick: {e}")


async def shadow_satisfaction_tick(ctx):
    """۸) هر ۱ ساعت: رضایت سایه‌ها — بی‌فعالیت ۲۴ ساعته -۱۰ / فعالیت +۵"""
    try:
        db = await get_db()
        try:
            week = await sdb.get_active_week(db)
            if not week:
                return
            cutoff = (now_utc() - timedelta(hours=24)).isoformat()
            members = await sdb.get_week_members(db, week["week_id"], status="active")
            for m in members:
                try:
                    active = False
                    for tbl, uid_col in (("shadow_powers_used", "user_id"),
                                         ("shadow_messages_log", "sender_user_id")):
                        async with db.execute(
                            f"SELECT 1 FROM {tbl} WHERE week_id = ? AND {uid_col} = ? AND sent_at >= ? LIMIT 1"
                            if tbl == "shadow_messages_log" else
                            f"SELECT 1 FROM {tbl} WHERE week_id = ? AND {uid_col} = ? AND used_at >= ? LIMIT 1",
                            (week["week_id"], m["user_id"], cutoff)
                        ) as cur:
                            if await cur.fetchone():
                                active = True
                                break
                    if not active:
                        async with db.execute(
                            "SELECT 1 FROM shadow_attacks WHERE week_id = ? AND attacker_user_id = ? "
                            "AND attacked_at >= ? LIMIT 1",
                            (week["week_id"], m["user_id"], cutoff)
                        ) as cur:
                            if await cur.fetchone():
                                active = True
                    delta = 5 if active else -10
                    new_sat = max(0, min(100, (m.get("satisfaction") or 100) + delta))
                    if new_sat != (m.get("satisfaction") or 100):
                        await db.execute(
                            "UPDATE shadow_members SET satisfaction = ? WHERE id = ?",
                            (new_sat, m["id"])
                        )
                except Exception as ee:
                    logger.error(f"satisfaction member {m['user_id']}: {ee}")
            await db.commit()
        finally:
            await db.close()
    except Exception as e:
        logger.error(f"shadow_satisfaction_tick: {e}", exc_info=True)


async def shadow_low_satisfaction_report_tick(ctx):
    """۹) هر ۶ ساعت: گزارش سایه‌های ناراضی (خطر فرار) فقط به ادمین"""
    try:
        db = await get_db()
        try:
            week = await sdb.get_active_week(db)
            if not week:
                return
            members = await sdb.get_week_members(db, week["week_id"], status="active")
            low = [m for m in members if (m.get("satisfaction") or 100) < 40]
            if not low:
                return
            lines = []
            for m in low:
                u = await get_user(db, m["user_id"])
                lines.append(
                    f"• 🎭 {esc(m['alias'])} ← واقعی: {esc((u or {}).get('first_name') or '؟')} "
                    f"(<code>{m['user_id']}</code>) — رضایت {to_persian_num(m.get('satisfaction') or 0)}"
                )
            try:
                await ctx.bot.send_message(
                    ADMIN_ID,
                    "👁️ <b>گزارش رضایت پایین سایه‌ها</b>\n\n"
                    "⚠️ این‌ها ۲۴ ساعت است هیچ فعالیتی نداشته‌اند (خطر ریزش/فرار):\n"
                    + "\n".join(lines),
                    parse_mode="HTML"
                )
            except Exception:
                pass
        finally:
            await db.close()
    except Exception as e:
        logger.error(f"shadow_low_satisfaction_report_tick: {e}", exc_info=True)


async def celebration_gold_for_message(db, user_id):
    """بخش ۲۱: در ۱ ساعت جشن، هر پیام گروه = +۳۵۰۰ طلا (سقف ضداسپم ۲۰ پیام)"""
    try:
        raw = await sdb.get_ssetting(db, "celebrate_until")
        until = parse_iso(raw) if raw else None
        if not until or now_utc() >= until:
            return 0
        n = CELEB_COUNTS.get(user_id, 0)
        if n >= SHADOW_CELEBRATION_MSG_CAP:
            return 0
        CELEB_COUNTS[user_id] = n + 1
        await db.execute("UPDATE users SET gold = gold + ? WHERE user_id = ?",
                         (SHADOW_CELEBRATION_MSG_GOLD, user_id))
        await db.commit()
        return SHADOW_CELEBRATION_MSG_GOLD
    except Exception as e:
        logger.error(f"celebration_gold: {e}")
        return 0


# ═══════════════════ پنل سایه /shadow (بخش ۲۴: callbackها) ═══════════════════

async def _ensure_pm(update, ctx):
    """سایه فقط در پیوی — امنیت هویت"""
    chat = update.effective_chat
    if chat and chat.type != "private":
        await respond(update, ctx,
                      "🤫 برای امنیت سایه‌ها، پنل مخفی <b>فقط در پیوی بات</b> باز می‌شود!",
                      None)
        return False
    return True


async def _shadow_context(db, user_id):
    """(هفتهٔ فعال، عضویت فعال) یا (None, None)"""
    week = await sdb.get_active_week(db)
    if not week:
        return None, None
    member = await sdb.get_shadow_member(db, week["week_id"], user_id)
    if not member or member.get("status") != "active":
        return week, None
    return week, member


def _panel_kb(member):
    rows = [
        [IKB("💬 چت مخفی", "shadow_chat_menu", COLOR_BLUE),
         IKB("⚔️ حملهٔ ناشناس", "shadow_attack", COLOR_RED)],
        [IKB("🎯 قدرت‌های سایه", "shadow_powers", COLOR_YELLOW),
         IKB("🗳️ رأی‌گیری مخفی", "shadow_vote", COLOR_BLUE)],
    ]
    if member.get("role") == "master":
        rows.append([IKB("🏛️ خزانهٔ فرقه (استاد بزرگ)", "shadow_treasury", COLOR_GREEN)])
    rows.append([IKB("🏳️ تسلیم می‌شوم (فرار)", "shadow_surrender", COLOR_RED)])
    rows.append([IKB("🔙 بستن", "close_menu", None)])
    return KB(rows)


async def _render_panel(update, ctx, db, week, member):
    from handlers.shadow_combat import attacks_today
    day = day_num_for_week(week)
    bag = await sdb.get_bag(db, week["week_id"], member["user_id"], create=True)
    tr, ef = await sdb.get_shared_balances(db, week["week_id"])
    atk = await attacks_today(db, week["week_id"], member["user_id"])
    role_line = "👑 استاد بزرگ فرقه" if member.get("role") == "master" else "⚔️ عضو فرقه"
    ends = parse_iso(week["ends_at"])
    hours_left = max(0, int((ends - now_utc()).total_seconds() // 3600)) if ends else 0
    text = (
        "╔══════════════════════════╗\n"
        "║   🎭 پنل مخفی سایهٔ نیل   ║\n"
        "╚══════════════════════════╝\n\n"
        f"📛 اسم مستعار: <b>{esc(member['alias'])}</b> | {role_line}\n"
        f"🗓️ روز {to_persian_num(day)} از ۷ | ⏳ {to_persian_num(hours_left)} ساعت تا پایان هفته\n\n"
        f"💰 <b>کیسهٔ شخصی</b> (تا آخر هفته قفل): {fmt_gold(bag.get('personal_bag') or 0)} طلا\n"
        f"🏛️ خزانهٔ مشترک فرقه: {fmt_gold(tr)} طلا\n"
        f"🆘 صندوق اضطراری: {fmt_gold(ef)} طلا\n"
        f"⚔️ حمله‌های امروز: {to_persian_num(atk)}/{to_persian_num(24)}\n\n"
        "💡 پاداش هر روز نیمه‌شب خودکار به کیسه می‌آید.\n"
        "⚠️ اگر لو بروی، تا {cut}٪ کیسه‌ات می‌سوزد!\n\n"
        "📡 از این پنل هیچ‌کس باخبر نیست... حتی فرعون 😏".replace("{cut}", to_persian_num(SHADOW_EXPOSURE_CUT_PCT.get(day, 70)))
    )
    await respond(update, ctx, text, _panel_kb(member), is_important=True)


async def cmd_shadow_panel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """پنل مخفی سایه (فقط پیوی) — V181: تک‌دنیایی"""
    user = update.effective_user
    if not await _ensure_pm(update, ctx):
        return
    db = await get_db()
    try:
        week, member = await _shadow_context(db, user.id)
        if not week:
            await respond(update, ctx,
                          "🌙 فعلاً «سایه‌های نیل» فعال نیست.\n"
                          "اگر روزی انتخاب شوی، خود بات مخفیانه به تو پیام می‌دهد... 😏", None)
            return
        if member is None:
            await respond(update, ctx,
                          "🎭 <b>تو سایه نیستی!</b>\n\n"
                          "این پنل فقط برای «سایه‌های منتخب فرعون» باز می‌شود.\n"
                          "کار تو پیدا کردن آن‌هاست: <code>/find آیدی_عددی</code> 😏", None)
            return
        await _render_panel(update, ctx, db, week, member)
    finally:
        await db.close()


async def shadow_panel_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = await get_db()
    try:
        week, member = await _shadow_context(db, user.id)
        if not week or member is None:
            await respond(update, ctx, "🎭 پنل سایه در دسترس نیست.", None)
            return
        await _render_panel(update, ctx, db, week, member)
    finally:
        await db.close()


async def shadow_info_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """راهنمای عمومی بازی (گروه/پیوی)"""
    text = (
        "🌙 <b>سایه‌های نیل — بازی مخفی امپراتوری</b> 🌙\n\n"
        "😈 هر هفته فرعون اعظم چند نفر را مخفیانه به‌عنوان «سایه» انتخاب می‌کند:\n"
        "• سایه‌ها هر روز دزدی می‌کنند و پاداش مخفی می‌گیرند 💰\n"
        "• هر روزی که سایه‌ای لو نرود، «همهٔ» امپراتوری مجازات می‌شود 💀\n\n"
        "🎯 <b>وظیفهٔ تو:</b>\n"
        "📌 <code>/find آیدی_عددی</code> — اتهام بزن!\n"
        f"✅ درست → جایزهٔ تا {fmt_gold(max(SHADOW_HUNTER_REWARDS.values()))} طلا + لقب «شکارچی»\n"
        f"❌ اشتباه → {fmt_gold(1_000_000)} طلا جریمه + لقب «خرسوار»\n\n"
        f"💰 <b>جدول جایزهٔ شکار:</b>\n{_hunter_reward_table_text()}\n\n"
        "🔍 هر روز ساعت ۱۲:۰۰ یک «سرنخ» در گروه‌ها منتشر می‌شود!\n"
        "👑 ادمین کل از همه‌چیز بی‌خبر است... فکر می‌کند 😏"
    )
    await respond(update, ctx, text, back_button("main_menu"), is_important=True)


async def shadow_vote_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """رأی‌گیری مخفی هر ۶ ساعت — رأی به «سایهٔ برتر فرقه»"""
    user = update.effective_user
    db = await get_db()
    try:
        week, member = await _shadow_context(db, user.id)
        if not week or member is None:
            await respond(update, ctx, "🎭 دسترسی فقط برای سایه‌های فعال.", None)
            return
        cutoff = (now_utc() - timedelta(hours=6)).isoformat()
        async with db.execute(
            "SELECT 1 FROM shadow_powers_used WHERE week_id = ? AND user_id = ? "
            "AND power_type LIKE 'vote:%' AND used_at >= ?",
            (week["week_id"], user.id, cutoff)
        ) as cur:
            if await cur.fetchone():
                await respond(update, ctx,
                              "🗳️ قبلاً رأی دادی! بعدی تا ۶ ساعت دیگر.", None)
                return
        others = [m for m in await sdb.get_week_members(db, week["week_id"], status="active")
                  if m["user_id"] != user.id]
        if not others:
            await respond(update, ctx, "🗳️ فعلاً سایهٔ دیگری برای رأی نیست.", None)
            return
        rows = [[IKB(f"🎭 {m['alias']}", f"shadow_vote_{m['user_id']}", COLOR_BLUE)] for m in others]
        rows.append([IKB("🔙 برگشت", "shadow_panel", None)])
        await respond(update, ctx,
                      "🗳️ <b>رأی‌گیری مخفی فرقه</b>\n\n"
                      "به کدام سایه رأی «سایهٔ برتر هفته» می‌دهی؟\n"
                      "🏆 برنده در پایان هفته ۱۰٪ بونوس کیسه می‌گیرد!\n"
                      "🤫 رأی تو حتی برای استاد بزرگ هم مخفی است.",
                      KB(rows), is_important=True)
    finally:
        await db.close()


async def shadow_vote_do(update: Update, ctx: ContextTypes.DEFAULT_TYPE, target_id: int):
    user = update.effective_user
    db = await get_db()
    try:
        week, member = await _shadow_context(db, user.id)
        if not week or member is None:
            await respond(update, ctx, "🎭 دسترسی فقط برای سایه‌های فعال.", None)
            return
        if target_id == user.id:
            await respond(update, ctx, "🤭 به خودت رأی نمی‌دهی!", None)
            return
        members = await sdb.get_week_members(db, week["week_id"], status="active")
        if not any(m["user_id"] == target_id for m in members):
            await respond(update, ctx, "🎭 این سایه دیگر در فرقه نیست.", None)
            return
        await db.execute(
            "INSERT INTO shadow_powers_used (week_id, user_id, power_type, cost, used_at) "
            "VALUES (?, ?, ?, 0, ?)",
            (week["week_id"], user.id, f"vote:{target_id}", now_utc().isoformat())
        )
        await db.commit()
        await respond(update, ctx,
                      "✅ <b>رأی مخفی‌ات ثبت شد!</b>\n\n"
                      "🤫 هیچ‌کس نمی‌فهمد به کی رأی دادی.\n"
                      "🗳️ رأی بعدی: ۶ ساعت دیگر", None, is_important=True)
    finally:
        await db.close()


async def shadow_treasury_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """خزانهٔ مشترک — فقط استاد بزرگ"""
    user = update.effective_user
    db = await get_db()
    try:
        week, member = await _shadow_context(db, user.id)
        if not week or member is None:
            await respond(update, ctx, "🎭 دسترسی فقط برای سایه‌های فعال.", None)
            return
        tr, ef = await sdb.get_shared_balances(db, week["week_id"])
        if member.get("role") != "master":
            await respond(update, ctx,
                          f"🏛️ <b>خزانهٔ مشترک فرقه</b>\n\n"
                          f"💰 موجودی: {fmt_gold(tr)} طلا\n"
                          f"🆘 صندوق اضطراری: {fmt_gold(ef)} طلا\n\n"
                          "👑 فقط «استاد بزرگ» حق برداشت دارد.", None)
            return
        rows = [
            [IKB(f"📤 توزیع خزانه بین همه ({fmt_gold(tr)})", "shadow_treasury_gift", COLOR_GREEN)],
            [IKB(f"🆘 برداشت صندوق اضطراری ({fmt_gold(ef)})", "shadow_fund_withdraw", COLOR_YELLOW)],
            [IKB("🔙 برگشت", "shadow_panel", None)],
        ]
        await respond(update, ctx,
                      "👑 <b>کنترل استاد بزرگ</b>\n\n"
                      f"🏛️ خزانهٔ مشترک: <b>{fmt_gold(tr)}</b> طلا\n"
                      f"🆘 صندوق اضطراری: <b>{fmt_gold(ef)}</b> طلا\n\n"
                      "📤 «توزیع» خزانه را مساوی بین کیسهٔ همهٔ سایه‌های فعال می‌ریزد.\n"
                      "🆘 «برداشت» کل صندوق اضطراری را می‌ریزد در کیسهٔ خودت.",
                      KB(rows), is_important=True)
    finally:
        await db.close()


async def shadow_treasury_gift(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = await get_db()
    try:
        week, member = await _shadow_context(db, user.id)
        if not week or member is None or member.get("role") != "master":
            await respond(update, ctx, "👑 فقط استاد بزرگ!", None)
            return
        tr, _ef = await sdb.get_shared_balances(db, week["week_id"])
        if tr <= 0:
            await respond(update, ctx, "🏛️ خزانه خالی است!", None)
            return
        actives = await sdb.get_week_members(db, week["week_id"], status="active")
        share = tr // max(1, len(actives))
        for m in actives:
            await sdb.bag_add(db, week["week_id"], m["user_id"], share)
        await db.execute("UPDATE shadow_bags SET shared_treasury = 0 WHERE week_id = ?", (week["week_id"],))
        await db.commit()
        # اطلاع مخفی به سایه‌ها
        for m in actives:
            try:
                await ctx.bot.send_message(
                    m["user_id"],
                    f"🏛️ <b>استاد بزرگ خزانه را تقسیم کرد!</b>\n"
                    f"💰 +{fmt_gold(share)} طلا به کیسهٔ مخفی‌ات اضافه شد.\n"
                    "🤫 ساکت باش!", parse_mode="HTML")
            except Exception:
                pass
        await respond(update, ctx,
                      f"✅ خزانه ({fmt_gold(tr)}) بین {to_persian_num(len(actives))} سایه توزیع شد\n"
                      f"(سهم هر نفر: {fmt_gold(share)} طلا)", None, is_important=True)
    finally:
        await db.close()


async def shadow_fund_withdraw(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = await get_db()
    try:
        week, member = await _shadow_context(db, user.id)
        if not week or member is None or member.get("role") != "master":
            await respond(update, ctx, "👑 فقط استاد بزرگ!", None)
            return
        _tr, ef = await sdb.get_shared_balances(db, week["week_id"])
        if ef <= 0:
            await respond(update, ctx, "🆘 صندوق اضطراری خالی است!", None)
            return
        await sdb.bag_add(db, week["week_id"], user.id, ef)
        await db.execute("UPDATE shadow_bags SET emergency_fund = 0 WHERE week_id = ?", (week["week_id"],))
        await db.commit()
        await respond(update, ctx,
                      f"🆘 {fmt_gold(ef)} طلا از صندوق اضطراری به کیسهٔ تو ریخته شد!\n"
                      "🤫 هیچ‌کس نمی‌داند.", None, is_important=True)
    finally:
        await db.close()


async def shadow_surrender_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await respond(update, ctx,
                  "🏳️ <b>فرار از سایه‌ها؟</b>\n\n"
                  "اگر تسلیم شوی:\n"
                  "💰 ۵۰٪ کیسه‌ات را نگه می‌داری (همین حالا واریز می‌شود)\n"
                  "🏛️ ۲۰٪ به خزانهٔ فرقه می‌رود\n"
                  "🔥 ۳۰٪ در نیل غرق می‌شود\n"
                  "🚫 تا آخر هفته دیگر سایه نخواهی بود!\n\n"
                  "مطمئنی؟",
                  KB([
                      [IKB("✅ بله، فرار می‌کنم", "shadow_surrender_confirm", COLOR_RED)],
                      [IKB("❌ منصرف شدم", "shadow_panel", COLOR_BLUE)],
                  ]), is_important=True)


async def shadow_surrender_confirm(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = await get_db()
    try:
        week, member = await _shadow_context(db, user.id)
        if not week or member is None:
            await respond(update, ctx, "🎭 دسترسی فقط برای سایه‌های فعال.", None)
            return
        await surrender_shadow(ctx, db, week, member)
        await respond(update, ctx,
                      "🏳️ <b>فرار ثبت شد!</b>\n\n"
                      "سهمت واریز شد و از فرقه خارج شدی.\n"
                      "از این بعد تو هم یک «شکارچی» هستی... <code>/find آیدی</code> 😏",
                      None, is_important=True)
    finally:
        await db.close()


async def shadow_input_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE, op):
    """ورودی‌های متنی سایه (از ADMIN_OPS) — مسیریاب message_router"""
    action = op.get("action")
    if action == "shadow_msg":
        from handlers.shadow_chat import handle_msg_input
        return await handle_msg_input(update, ctx, op)
    if action in ("shadow_anon_msg", "shadow_mult"):
        from handlers.shadow_admin import handle_admin_input
        return await handle_admin_input(update, ctx, op)
    return False
