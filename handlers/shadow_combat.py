"""
V142: سایه‌های نیل — قدرت‌های سایه و حملهٔ ناشناس
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
۹ قدرت (بخش ۱۱): حملهٔ ناشناس، چت مخفی، رأی‌گیری، جاسوسی، معامله با شکارچی،
سرنخ دروغ، انتقام، تغییر چهره، سکوت مطلق
"""
import logging
import random
from datetime import timedelta

from telegram import Update
from telegram.ext import ContextTypes

import shadow_db as sdb
from shadow_db import (fmt_gold, now_utc, parse_iso, day_num_for_week,
                       SHADOW_POWERS, SHADOW_THEFT, SHADOW_ATTACK_COOLDOWN_HOURS,
                       SHADOW_MAX_ATTACKS_PER_DAY, SHADOW_MIN_VICTIM_GOLD,
                       SHADOW_SILENCE_HOURS, SHADOW_REVENGE_DRAIN)
from config import ADMIN_ID
from db import get_db, get_user
from utils.helpers import to_persian_num, esc
from utils.keyboards import KB, IKB, COLOR_BLUE, COLOR_GREEN, COLOR_RED, COLOR_YELLOW
from handlers.common import respond

logger = logging.getLogger(__name__)

# شانس حملهٔ خودکار هر سایه در هر تیک ساعتی
AUTO_ATTACK_CHANCE = 0.35


async def attacks_today(db, week_id, user_id):
    """تعداد حمله‌های امروز (از نیمه‌شب ایران)"""
    try:
        iran_mid = now_utc().astimezone(sdb.IRAN_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
        # تبدیل به UTC ISO
        from datetime import timezone as _tz
        midnight_utc = iran_mid.astimezone(_tz.utc).isoformat()
        async with db.execute(
            "SELECT COUNT(*) c FROM shadow_attacks WHERE week_id = ? AND attacker_user_id = ? AND attacked_at >= ?",
            (week_id, user_id, midnight_utc)
        ) as cur:
            return (await cur.fetchone())["c"]
    except Exception as e:
        logger.error(f"attacks_today: {e}")
        return 0


async def last_power_use(db, week_id, user_id, power_type):
    try:
        async with db.execute(
            "SELECT used_at FROM shadow_powers_used WHERE week_id = ? AND user_id = ? AND power_type = ? "
            "ORDER BY id DESC LIMIT 1",
            (week_id, user_id, power_type)
        ) as cur:
            row = await cur.fetchone()
        return parse_iso(row["used_at"]) if row else None
    except Exception as e:
        logger.error(f"last_power_use: {e}")
        return None


async def weekly_power_count(db, week_id, user_id, power_type):
    try:
        async with db.execute(
            "SELECT COUNT(*) c FROM shadow_powers_used WHERE week_id = ? AND user_id = ? AND power_type = ?",
            (week_id, user_id, power_type)
        ) as cur:
            return (await cur.fetchone())["c"]
    except Exception as e:
        logger.error(f"weekly_power_count: {e}")
        return 0


async def _can_use(db, week, member, power_key):
    """(ok, پیام خطا) — کول‌داون/سقف هفتگی/هزینه"""
    spec = SHADOW_POWERS[power_key]
    week_id = week["week_id"]
    if spec["cd_hours"] > 0:
        last = await last_power_use(db, week_id, member["user_id"], power_key)
        if last:
            remaining = timedelta(hours=spec["cd_hours"]) - (now_utc() - last)
            if remaining.total_seconds() > 0:
                h = int(remaining.total_seconds() // 3600)
                m = int((remaining.total_seconds() % 3600) // 60)
                return False, (f"⏳ کول‌داون! {to_persian_num(h)} ساعت و "
                               f"{to_persian_num(m)} دقیقه صبر کن.")
    if spec["weekly"]:
        used = await weekly_power_count(db, week_id, member["user_id"], power_key)
        if used >= spec["weekly"]:
            return False, (f"🚫 سقف هفتگی تمام شد! "
                           f"فقط {to_persian_num(spec['weekly'])} بار در هفته.")
    if spec["cost"] > 0:
        bag = await sdb.get_bag(db, week_id, member["user_id"], create=True)
        if (bag.get("personal_bag") or 0) < spec["cost"]:
            return False, (f"💰 کیسه‌ات کافی نیست! هزینه: {fmt_gold(spec['cost'])} طلا "
                           f"(کیسه: {fmt_gold(bag.get('personal_bag') or 0)})")
    return True, ""


async def _pay_cost(db, week_id, user_id, power_key):
    spec = SHADOW_POWERS[power_key]
    if spec["cost"] > 0:
        await sdb.bag_add(db, week_id, user_id, -spec["cost"])
    await db.execute(
        "INSERT INTO shadow_powers_used (week_id, user_id, power_type, cost, used_at) VALUES (?, ?, ?, ?, ?)",
        (week_id, user_id, power_key, spec["cost"], now_utc().isoformat())
    )
    await db.commit()


# ═══════════════════ قدرت ۱: حملهٔ ناشناس ═══════════════════

async def do_attack(ctx, db, week, member, manual=True):
    """حملهٔ ناشناس: X٪ طلا از یک کاربر تصادفی (بدون سپر، بی‌سروصدا) → ۹۵٪ کیسه + ۵٪ صندوق"""
    week_id = week["week_id"]
    attacker_id = member["user_id"]
    day = day_num_for_week(week)
    pct, cap = SHADOW_THEFT.get(day, SHADOW_THEFT[7])
    # سقف روزانه ۲۴ حمله
    if manual:
        n = await attacks_today(db, week_id, attacker_id)
        if n >= SHADOW_MAX_ATTACKS_PER_DAY:
            return False, (f"🚫 سقف روزانه تمام شد! {to_persian_num(n)}/"
                           f"{to_persian_num(SHADOW_MAX_ATTACKS_PER_DAY)} حمله.")
        ok, msg = await _can_use(db, week, member, "attack")
        if not ok:
            return False, msg
    # انتخاب قربانی: تصادفی، غیرسایه، غیرادمین، غیرمسدود، دارای طلا
    try:
        async with db.execute(
            "SELECT user_id, first_name, gold FROM users "
            "WHERE is_blocked = 0 AND user_id != ? AND gold >= ? "
            "AND user_id NOT IN (SELECT user_id FROM shadow_members WHERE week_id = ? AND status = 'active') "
            "AND user_id != ? "
            "ORDER BY RANDOM() LIMIT 1",
            (attacker_id, SHADOW_MIN_VICTIM_GOLD, week_id, ADMIN_ID)
        ) as cur:
            victim = await cur.fetchone()
    except Exception as e:
        logger.error(f"attack victim: {e}")
        return False, "❌ خطا در انتخاب قربانی."
    if not victim:
        return False, "🚫 فعلاً قربانی مناسبی پیدا نشد!"
    amount = min(cap, int((victim["gold"] or 0) * pct / 100))
    if amount <= 0:
        return False, "🚫 قربانی چیزی برای دزدیدن نداشت!"
    try:
        await db.execute("UPDATE users SET gold = gold - ? WHERE user_id = ?",
                         (amount, victim["user_id"]))
        to_bag = amount * 95 // 100
        to_fund = amount - to_bag
        await sdb.bag_add(db, week_id, attacker_id, to_bag)
        if to_fund > 0:
            # اگر صندوق نتوانست دریافت کند (هیچ عضو فعالی نیست) پول در کیسه می‌ماند — هیچ طلا گم نمی‌شود
            if not await sdb.fund_add(db, week_id, to_fund):
                await sdb.bag_add(db, week_id, attacker_id, to_fund)
                to_bag += to_fund
                to_fund = 0
        await db.execute(
            "INSERT INTO shadow_attacks (week_id, attacker_user_id, victim_user_id, amount, attacked_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (week_id, attacker_id, victim["user_id"], amount, now_utc().isoformat())
        )
        if manual:
            await _pay_cost(db, week_id, attacker_id, "attack")
        await db.commit()
    except Exception as e:
        logger.error(f"attack execute: {e}", exc_info=True)
        return False, "❌ خطا در اجرای حمله."
    text = (
        f"⚔️ <b>حملهٔ ناشناس موفق بود!</b>\n\n"
        f"🎭 «{esc(member['alias'])}» از یک قربانی تصادفی\n"
        f"🪙 {to_persian_num(pct)}٪ دزدید: <b>+{fmt_gold(amount)} طلا</b>\n"
        f"💰 به کیسه رفت: {fmt_gold(to_bag)} | 🆘 صندوق فرقه: {fmt_gold(to_fund)}\n"
        f"🤫 قربانی هرگز نمی‌فهمد... سپرش هم فایده نداشت 😏\n"
        f"⏳ حملهٔ بعدی: {to_persian_num(SHADOW_ATTACK_COOLDOWN_HOURS)} ساعت دیگر"
    )
    return True, text


async def shadow_attack_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = await get_db()
    try:
        week = await sdb.get_active_week(db)
        member = await sdb.get_shadow_member(db, week["week_id"], user.id) if week else None
        if not week or not member or member.get("status") != "active":
            await respond(update, ctx, "🎭 دسترسی فقط برای سایه‌های فعال.", None)
            return
        ok, text = await do_attack(ctx, db, week, member, manual=True)
        if not ok:
            await respond(update, ctx, text, None, is_important=True)
            return
        await respond(update, ctx, text, None, is_important=True)
    finally:
        await db.close()


async def auto_attack_tick(ctx, db, week):
    """تیک ساعتی: هر سایه ۳۵٪ شانس حملهٔ خودکار (با احترام به کول‌داون و سقف)"""
    week_id = week["week_id"]
    members = await sdb.get_week_members(db, week_id, status="active")
    for m in members:
        try:
            if random.random() > AUTO_ATTACK_CHANCE:
                continue
            ok, text = await do_attack(ctx, db, week, m, manual=False)
            if ok:
                try:
                    await ctx.bot.send_message(m["user_id"], text, parse_mode="HTML")
                except Exception:
                    pass
        except Exception as e:
            logger.error(f"auto attack {m['user_id']}: {e}")


# ═══════════════════ پنل قدرت‌ها ═══════════════════

async def shadow_powers_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db = await get_db()
    try:
        week = await sdb.get_active_week(db)
        member = await sdb.get_shadow_member(db, week["week_id"], user.id) if week else None
        if not week or not member or member.get("status") != "active":
            await respond(update, ctx, "🎭 دسترسی فقط برای سایه‌های فعال.", None)
            return
        lines = []
        rows = []
        order = ["spy", "deal", "falseclue", "revenge", "face", "silence"]
        for key in order:
            spec = SHADOW_POWERS[key]
            cost_line = f"💰 {fmt_gold(spec['cost'])}" if spec["cost"] > 0 else "🆓 رایگان"
            if spec["cd_hours"]:
                cost_line += f" | ⏳ هر {to_persian_num(spec['cd_hours'])} ساعت"
            if spec["weekly"]:
                cost_line += f" | 🔁 {to_persian_num(spec['weekly'])} بار در هفته"
            lines.append(f"{spec['icon']} <b>{spec['name']}</b> — {cost_line}")
            rows.append([IKB(f"{spec['icon']} {spec['name']}", f"shadow_power_{key}", COLOR_YELLOW)])
        rows.append([IKB("⚔️ حملهٔ ناشناس (دکمهٔ پنل)", "shadow_panel", COLOR_RED)])
        rows.append([IKB("🔙 برگشت", "shadow_panel", COLOR_BLUE)])
        text = (
            "🎯 <b>قدرت‌های سایه</b>\n\n"
            + "\n".join(lines) +
            "\n\n💡 هزینه‌ها از «کیسهٔ مخفی» تو کم می‌شود.\n"
            "🤫 هیچ‌کس نمی‌فهمد از چه قدرتی استفاده کردی!"
        )
        await respond(update, ctx, text, KB(rows), is_important=True)
    finally:
        await db.close()


async def shadow_power_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, power_key: str):
    user = update.effective_user
    db = await get_db()
    try:
        week = await sdb.get_active_week(db)
        member = await sdb.get_shadow_member(db, week["week_id"], user.id) if week else None
        if not week or not member or member.get("status") != "active":
            await respond(update, ctx, "🎭 دسترسی فقط برای سایه‌های فعال.", None)
            return
        if power_key not in ("spy", "deal", "falseclue", "revenge", "face", "silence"):
            return
        ok, msg = await _can_use(db, week, member, power_key)
        if not ok:
            await respond(update, ctx, msg, None, is_important=True)
            return
        spec = SHADOW_POWERS[power_key]
        result = ""
        if power_key == "spy":
            result = await _power_spy(db, week, member)
        elif power_key == "deal":
            result = await _power_deal(db, week, member)
        elif power_key == "falseclue":
            result = await _power_falseclue(db, week, member)
        elif power_key == "revenge":
            result = await _power_revenge(db, week, member)
        elif power_key == "face":
            result = await _power_face(ctx, db, week, member)
        elif power_key == "silence":
            result = await _power_silence(db, week, member)
        await _pay_cost(db, week["week_id"], user.id, power_key)
        await respond(update, ctx,
                      f"{spec['icon']} <b>{spec['name']}</b>\n\n{result}",
                      None, is_important=True)
    finally:
        await db.close()


async def _power_spy(db, week, member):
    """جاسوسی داخلی: یک هم‌فرقهٔ تصادفی — سطح + کیسه"""
    others = [m for m in await sdb.get_week_members(db, week["week_id"], status="active")
              if m["user_id"] != member["user_id"]]
    if not others:
        return "🤷 دیگر سایهٔ فعالی در فرقه نیست!"
    target = random.choice(others)
    u = await get_user(db, target["user_id"])
    lvl = (u or {}).get("player_level") or 1
    bag = await sdb.get_bag(db, week["week_id"], target["user_id"], create=True)
    return (
        "🕵️ <b>گزارش جاسوسی داخلی:</b>\n\n"
        f"🎭 هدف: «{esc(target['alias'])}»\n"
        f"📊 سطح بازیکن: حدود {to_persian_num(max(1, lvl - 1))} تا {to_persian_num(lvl + 1)}\n"
        f"💰 کیسهٔ مخفی‌اش: {fmt_gold(bag.get('personal_bag') or 0)} طلا\n"
        f"👑 مقام: {'استاد بزرگ' if target.get('role') == 'master' else 'عضو'}\n\n"
        "🤫 او خبردار نمی‌شود..."
    )


async def _power_deal(db, week, member):
    """معامله با شکارچی: چه کسی در ۴۸ ساعت اخیر به من اتهام زده؟"""
    cutoff = (now_utc() - timedelta(hours=48)).isoformat()
    try:
        async with db.execute(
            "SELECT hunter_id, found_at FROM shadow_findings "
            "WHERE week_id = ? AND target_id = ? AND found = 0 AND found_at >= ? "
            "ORDER BY found_at DESC LIMIT 10",
            (week["week_id"], member["user_id"], cutoff)
        ) as cur:
            rows = await cur.fetchall()
    except Exception as e:
        logger.error(f"power deal: {e}")
        rows = []
    if not rows:
        return "🤝 هیچ‌کس در ۴۸ ساعت گذشته به تو اتهامی نزده... امن هستی (فعلاً 😏)"
    lines = []
    for r in rows:
        u = await get_user(db, r["hunter_id"])
        lines.append(f"• {esc((u or {}).get('first_name') or '؟')} (<code>{r['hunter_id']}</code>)")
    return (
        "🤝 <b>معامله بسته شد! جاسوس شکارچی‌ها گزارش داد:</b>\n\n"
        + "\n".join(lines) +
        "\n\n⚠️ این‌ها تو را مشکوک می‌دانند — مواظب باش!\n"
        "💡 اگر لو بروی، «انتقام» را از آن‌ها بگیر..."
    )


async def _power_falseclue(db, week, member):
    """سرنخ دروغ: سرنخ بعدی به جای سایه، یک بی‌گناه را نشان می‌دهد"""
    day = day_num_for_week(week)
    key_done = await sdb.get_ssetting(db, f"clue_done_{week['week_id']}_{day}")
    target_day = day + 1 if key_done else day
    if target_day > 7:
        return "🚫 هفته رو به پایان است — دیگر سرنخی نمی‌آید!"
    await sdb.set_ssetting(db, f"falseclue_{week['week_id']}_{target_day}", member["user_id"])
    return (
        f"🌀 <b>سرنخ دروغ کاشته شد!</b>\n\n"
        f"📅 سرنخ روز {to_persian_num(target_day)} به جای یک سایهٔ واقعی،\n"
        "یک «بی‌گناه» تصادفی را نشان می‌دهد!\n"
        "😈 شکارچی‌ها سراغ او می‌روند و جریمه می‌خورند..."
    )


async def _power_revenge(db, week, member):
    """انتقام: اگر لو بروی، شکارچی ۲M طلا به تو پس می‌دهد"""
    await db.execute(
        "UPDATE shadow_members SET revenge_armed = 1 WHERE week_id = ? AND user_id = ?",
        (week["week_id"], member["user_id"])
    )
    await db.commit()
    return (
        "🔥 <b>انتقام مسلح شد!</b>\n\n"
        f"اگر لو بروی، شکارچی‌ات {fmt_gold(SHADOW_REVENGE_DRAIN)} طلا\n"
        "به تو پس می‌دهد (از جیب خودش!)\n"
        "🩸 یک‌بار مصرف — با احتیاط استفاده کن..."
    )


async def _power_face(ctx, db, week, member):
    """تغییر چهره: اسم مستعار جدید"""
    members = await sdb.get_week_members(db, week["week_id"], status=None)
    used = {m["alias"] for m in members}
    free = [a for a in sdb.SHADOW_ALIASES if a not in used]
    old = member["alias"]
    if free:
        new_alias = random.choice(free)
    else:
        other = [m for m in members if m["user_id"] != member["user_id"] and m.get("status") == "active"]
        if not other:
            return "🚫 برای تغییر چهره جای خالی نیست!"
        victim = random.choice(other)
        new_alias = victim["alias"]
        await db.execute("UPDATE shadow_members SET alias = ? WHERE week_id = ? AND user_id = ?",
                         (old, week["week_id"], victim["user_id"]))
        await db.commit()
        try:
            await ctx.bot.send_message(
                victim["user_id"],
                f"🎭 <b>چهرهٔ تو هم عوض شد!</b>\n\n"
                f"📛 اسم جدید تو: «<b>{esc(old)}</b>»\n"
                f"(هم‌فرقه‌ات اسم قبلی تو را برد و تو اسم او را گرفتی!)\n"
                "🤫 سرنخ‌های قدیمی حالا گمراه‌کننده‌اند!",
                parse_mode="HTML")
        except Exception:
            pass
    await db.execute("UPDATE shadow_members SET alias = ? WHERE week_id = ? AND user_id = ?",
                     (new_alias, week["week_id"], member["user_id"]))
    await db.commit()
    return (
        "🎭 <b>چهره‌ات عوض شد!</b>\n\n"
        f"📛 قبلی: «{esc(old)}»\n"
        f"📛 جدید: «<b>{esc(new_alias)}</b>»\n\n"
        "🔍 سرنخ‌های قدیمی حالا به درد نمی‌خورند!"
    )


async def _power_silence(db, week, member):
    """سکوت مطلق: ۲۴ ساعت در سرنخ‌ها ظاهر نمی‌شوی"""
    return (
        "🔇 <b>سکوت مطلق فعال شد!</b>\n\n"
        f"برای {to_persian_num(SHADOW_SILENCE_HOURS)} ساعت آینده:\n"
        "• در سرنخ‌های روزانه ظاهر نمی‌شوی\n"
        "• سرنخ طلایی هم اسمت را لو نمی‌دهد\n"
        "🤫 مثل یک سنگِ خاموش در نیل فرو می‌روی..."
    )
