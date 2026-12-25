"""
سیستم قبیله V126 - بازسازی کامل از صفر
=====================================================
طبق طراحی اصلی کارفرما در چت نسخه‌های اول (پیام «دکمه جدید و بسیار خفن قبیله»):
- ساخت قبیله با هزینه؛ کل هزینه به خزانه قبیله واریز می‌شود
- آیدی ۱۵ رقمی خودکار، ظرفیت ۴۰ عضو، هر کاربر فقط ۱ قبیله
- خزانه جمعی (طلا/گندم/سنگ/چوب/اعتبار) + اهدا با /clan donate
- ۴ ساختمان: معبد رع، انبار نیل، پادگان حوروس، دیوار ست (ارتقا با منابع خزانه)
- فروشگاه قبیله: سپر/تجهیزات نظامی/روغن جنگی (اثر ۱۰۰٪ قطعی)
- سطوح قبیله ۱ تا ۱۰ با بونوس (ظرفیت بیشتر، جایزه روزانه، ...)
- جنگ قبیله‌ای ۲۴ ساعته؛ حمله هر ۳۰ دقیقه، هر حمله ۴۰ ثانیه؛ غارت خزانه حریف
- فتح خودکار وقتی منابع قبیله حریف تمام شود: حذف کامل قبیله بازنده،
  منابع به فاتح، محرومیت ابدی رهبر بازنده از ساخت قبیله، افتخار دائمی فاتح
- اتحاد دو قبیله + انتقال منابع بین متحدان با تأییدیه رهبر متحد
- «آزادی قبیله»: اگه روشن باشه همه اعضا می‌تونن خرید/ارتقا کنن
دسترسی: سطح ۶ (LOCKED_FEATURES + COMMAND_LEVELS در bot.py)
"""
import logging, random, json, asyncio
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import get_db, get_user, ensure_user, update_user
from utils.keyboards import (back_button, clan_menu_kb, clan_requests_kb, clan_confirm_kb,
                             safe_edit_or_reply, IKB, COLOR_GREEN, COLOR_BLUE, COLOR_YELLOW, COLOR_RED)
from utils.helpers import touch_user, to_persian_num, esc, en_num  # V153: en_num برای لیست قبایل
from handlers.common import respond
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)

# ==================== ثابت‌ها (عین چت اصلی کارفرما) ====================
CLAN_CREATE_COST = {"gold": 50000, "wheat": 90000, "stone": 10000, "wood": 5000, "credit": 20}
CLAN_JOIN_COST = 500          # هزینه درخواست عضویت
CLAN_LEAVE_PENALTY = 50000    # جریمه ترک قبیله
CLAN_DESTROY_FINE = 1_000_000  # V153 (فرمان مالک): جریمهٔ رهبرِ نابودکنندهٔ قبیله = 50 برابر = 1M طلا
CLAN_MAX_MEMBERS = 40         # ظرفیت پایه
CLAN_PROMOTE_COST = 20000     # هزینه انتقال رهبری

WAR_DURATION_HOURS = 24       # مدت جنگ
ATTACK_COOLDOWN_MIN = 30      # فاصله حمله هر عضو
ATTACK_DURATION_SEC = 40      # طول هر حمله
LOOT_BASE = {"gold": 500, "wheat": 700, "stone": 300, "wood": 200}  # سطح ۱ قبیله

# سطوح قبیله ۱ تا ۱۰ - XP لازم برای رسیدن به هر سطح
CLAN_LEVEL_XP = [0, 0, 5000, 15000, 35000, 70000, 120000, 200000, 320000, 500000, 750000]
CLAN_LEVEL_NAMES = ["", "روستا", "دهکده", "شهرک", "شهر", "دژ", "قلعه", "امارت", "سلطنت", "پادشاهی", "امپراطوری"]
MAX_CLAN_LEVEL = 10
MAX_BUILDING_LEVEL = 10

# فروشگاه قبیله - بخش خزانه‌ای (هزینه از خزانهٔ قبیله پرداخت می‌شود - فقط رهبر/معاون یا آزادی قبیله)
CLAN_SHOP = {
    "military": {"price_gold": 50000, "hours": 2, "name": "تجهیزات نظامی",
                 "desc": "قدرت حمله اعضا در جنگ +۱۰٪ (۲ ساعت)"},
    "potion":   {"price_gold": 30000, "hours": 1, "name": "روغن جنگی",
                 "desc": "شانس موفقیت حمله +۲۵٪ (۱ ساعت)"},
}

# V140: بخش شخصی فروشگاه قبیله (طبق دستور صریح کارفرما: «در فروشگاه قبیله بزارش،
# نه حکومت نه اصلی نه بازی») — پرداخت با طلای «شخصیِ» خریدار، ولی اثر مستقیم به نفع قبیله
CLAN_STORE = {
    "clan_shield":     {"price": 150000, "name": "🛡️ سپر قبیله‌ای",
                        "desc": "۲۴ ساعت — اعلام جنگ، فتح و غارت علیه قبیلهٔ شما کاملاً ممنوع می‌شود"},
    "gold_machine_1":  {"price": 250000, "name": "⚙️ دستگاه تولید طلا I",
                        "desc": "۱۰۰ روز — هر دقیقه ۱۰ طلا مستقیم داخل خزانهٔ قبیله"},
    "gold_machine_2":  {"price": 444000, "name": "⚙️ دستگاه تولید طلا II",
                        "desc": "۱۰۰ روز — هر دقیقه ۲۰ طلا مستقیم داخل خزانهٔ قبیله"},
    "gold_machine_xi": {"price": 4900000, "name": "⚙️ دستگاه تولید طلا XI",
                        "desc": "۱۰۰ روز — هر دقیقه ۱۰۰ طلا مستقیم داخل خزانهٔ قبیله"},
    "anonymous":       {"price": 60000, "name": "🎭 ماسک ناشناس",
                        "desc": "۱۲ ساعت — پیام ناشناس در چت حکومت قبیله"},
    "announce":        {"price": 90000, "name": "🌟 جوهر مقدس",
                        "desc": "مصرفی — اعلامیهٔ مقدس با امضای طلایی در قبیله"},
}

# V140: مشخصات دستگاه‌های تولید طلا (خروجی هر دقیقه → خزانهٔ قبیله)
CLAN_GOLD_MACHINES = {
    "gold_machine_1": {"rate": 10, "days": 100},
    "gold_machine_2": {"rate": 20, "days": 100},
    "gold_machine_xi": {"rate": 100, "days": 100},
}

# ساختمان‌های قبیله - هزینه از خزانه قبیله پرداخت می‌شود
# base = هزینه پایه (طلا) + دومین منبع؛ هزینه سطح n = base × n
CLAN_BUILDINGS = {
    "temple":   {"name": "معبد رع", "glyph": "🏛️", "base_gold": 30000, "base_res": "wheat", "base_res_amt": 20000,
                 "desc": "تولید اعتبار قبیله + بونوس روزانه خزانه"},
    "storage":  {"name": "انبار نیل", "glyph": "📦", "base_gold": 25000, "base_res": "stone", "base_res_amt": 15000,
                 "desc": "افزایش ظرفیت ذخیره خزانه (+۲۵۰٬۰۰۰ هر سطح)"},
    "barracks": {"name": "پادگان حوروس", "glyph": "⚔️", "base_gold": 40000, "base_res": "wood", "base_res_amt": 25000,
                 "desc": "افزایش قدرت حمله اعضا در جنگ (+۴٪ هر سطح)"},
    "wall":     {"name": "دیوار ست", "glyph": "🛡️", "base_gold": 35000, "base_res": "stone", "base_res_amt": 20000,
                 "desc": "کاهش درصد غارت در جنگ (−۸٪ هر سطح)"},
}

RESOURCE_GLYPHS = {"gold": "🪙", "wheat": "🌾", "stone": "🪨", "wood": "🪵", "credit": "🌟"}
RESOURCE_NAMES = {"gold": "طلا", "wheat": "گندم", "stone": "سنگ", "wood": "چوب"}
TREASURY_FIELDS = ("gold", "wheat", "stone", "wood")
ROLE_NAMES = {"leader": "👑 رهبر", "deputy": "🎖️ معاون", "member": "🔹 عضو"}
ROLE_GLYPHS = {"leader": "👑", "deputy": "🎖️", "member": "🔹"}
# V126.1: متن هزینهٔ ساخت — از CLAN_CREATE_COST ساخته می‌شود تا همیشه همگام بماند
CLAN_CREATE_COST_TXT = " | ".join(
    f"{RESOURCE_GLYPHS[k]} {to_persian_num(v)} {RESOURCE_NAMES.get(k, 'اعتبار')}"
    for k, v in CLAN_CREATE_COST.items()
)


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat()


def _fa2en(s):
    """تبدیل ارقام فارسی/عربی به انگلیسی برای پارس ورودی کاربر"""
    return str(s).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))


def _parse_amount(s):
    """V195: پارس مقدار منابع — ارقام فارسی + جداکننده + پسوندِ K/M/B (250k=250000)"""
    try:
        from utils.helpers import parse_amount as _pa
        v = _pa(s)
        if v is not None:
            return v
    except Exception:
        pass
    try:
        return int(_fa2en(str(s)).replace("٬", "").replace(",", "").strip())
    except Exception:
        return None


def gen_clan_id():
    return "".join([str(random.randint(0, 9)) for _ in range(15)])


async def get_clan_by_id(db, clan_id):
    async with db.execute("SELECT * FROM clans WHERE id = ?", (str(clan_id),)) as cur:
        row = await cur.fetchone()
    if not row:
        return None
    return dict(zip([d[0] for d in cur.description], row))


async def get_user_clan(db, user_id):
    """قبیله + نقش کاربر؛ اگر قبیله حذف شده باشد عضویت یتیم هم پاک می‌شود"""
    async with db.execute("SELECT clan_id, role, title FROM clan_members WHERE user_id = ?", (user_id,)) as cur:
        mrow = await cur.fetchone()
    if not mrow:
        return None, None
    clan_id = mrow[0]
    clan = await get_clan_by_id(db, clan_id)
    if not clan:
        # عضویت یتیم (قبیله حذف شده - مثلا فتح شده) پاکسازی شود
        await db.execute("DELETE FROM clan_members WHERE user_id = ?", (user_id,))
        await db.commit()
        return None, None
    return clan, {"role": mrow[1] or "member", "title": mrow[2]}


def is_leader(clan, user_id):
    return clan and clan.get("leader_id") == user_id


def is_officer(clan, member):
    """رهبر یا معاون"""
    if not clan or not member:
        return False
    return clan.get("leader_id") == member.get("user_id", 0) or member.get("role") in ("leader", "deputy")


def clan_capacity(clan):
    """ظرفیت خزانه به ازای هر منبع: پایه ۱٬۰۰۰٬۰۰۰ + انبار نیل + سطح قبیله"""
    return 1000000 + 250000 * (clan.get("storage_level") or 0) + 100000 * ((clan.get("level") or 1) - 1)


def fmt_treasury(clan):
    return (f"🪙 {to_persian_num(clan['gold'])} | 🌾 {to_persian_num(clan['wheat'])} | "
            f"🪨 {to_persian_num(clan['stone'])} | 🪵 {to_persian_num(clan['wood'])} | 🌟 {to_persian_num(clan['credit'])}")


def fmt_clan_title(clan):
    lvl = clan.get("level") or 1
    return f"[{esc(clan['tag'])}] {esc(clan['name'])} {clan.get('logo') or '🏰'} — 📊 سطح {to_persian_num(lvl)} ({CLAN_LEVEL_NAMES[lvl] if lvl < len(CLAN_LEVEL_NAMES) else 'امپراطوری'})"


async def clan_member_count(db, clan_id):
    async with db.execute("SELECT COUNT(*) FROM clan_members WHERE clan_id = ?", (str(clan_id),)) as cur:
        return (await cur.fetchone())[0]


async def treasury_add(db, clan, amount, resource):
    """اضافه کردن منبع به خزانه با رعایت ظرفیت - مبلغ پذیرفته‌شده برگردانده می‌شود"""
    if resource not in TREASURY_FIELDS or amount <= 0:
        return 0
    cap = clan_capacity(clan)
    cur_amt = clan[resource] or 0
    accepted = min(amount, max(0, cap - cur_amt))
    if accepted > 0:
        await db.execute(f"UPDATE clans SET {resource} = {resource} + ? WHERE id = ?", (accepted, clan["id"]))
        clan[resource] = cur_amt + accepted
    return accepted


async def treasury_take(db, clan, amount, resource):
    """برداشت منبع از خزانه - تا سقف موجودی"""
    if resource not in TREASURY_FIELDS or amount <= 0:
        return 0
    cur_amt = clan[resource] or 0
    taken = min(amount, cur_amt)
    if taken > 0:
        await db.execute(f"UPDATE clans SET {resource} = {resource} - ? WHERE id = ?", (taken, clan["id"]))
        clan[resource] = cur_amt - taken
    return taken


async def add_clan_xp(db, clan, xp):
    """افزودن XP قبیله + ارتقای سطح؛ سطح جدید یا None برمی‌گرداند"""
    lvl = clan.get("level") or 1
    total = (clan.get("xp") or 0) + xp
    new_lvl = lvl
    while new_lvl < MAX_CLAN_LEVEL and total >= CLAN_LEVEL_XP[new_lvl + 1]:
        new_lvl += 1
    await db.execute("UPDATE clans SET xp = ?, level = ? WHERE id = ?", (total, new_lvl, clan["id"]))
    clan["xp"] = total
    clan["level"] = new_lvl
    return new_lvl if new_lvl > lvl else None


async def notify_clan_members(bot, clan_id, text, exclude=None):
    """ارسال پیام خصوصی به همه اعضای قبیله (بی‌صدا از خطاها عبور می‌کند)"""
    db = await get_db()
    try:
        async with db.execute("SELECT user_id FROM clan_members WHERE clan_id = ?", (str(clan_id),)) as cur:
            rows = await cur.fetchall()
    finally:
        await db.close()
    for r in rows:
        uid = r[0]
        if exclude and uid == exclude:
            continue
        try:
            await bot.send_message(uid, text, parse_mode="HTML")
        except Exception:
            pass


# ==================== موتور جنگ / فتح ====================
async def get_active_war(db, clan_id, bot=None):
    """جنگ فعال قبیله (اگر منقضی شده، همان‌جا نتیجه‌گیری می‌شود)"""
    clan_id = str(clan_id)
    async with db.execute(
        "SELECT * FROM clan_wars WHERE status = 'active' AND (attacker_clan = ? OR defender_clan = ?) "
        "ORDER BY id DESC LIMIT 1", (clan_id, clan_id)
    ) as cur:
        row = await cur.fetchone()
    if not row:
        return None
    war = dict(zip([d[0] for d in cur.description], row))
    try:
        ends = datetime.fromisoformat(war["ends_at"])
    except Exception:
        ends = _now()
    if ends <= _now():
        await finalize_war(db, war, bot=bot)
        return None
    return war


async def get_clan_name(db, clan_id):
    clan = await get_clan_by_id(db, clan_id)
    return f"[{clan['tag']}] {clan['name']}" if clan else "؟"


async def finalize_war(db, war, bot=None):
    """پایان جنگ بعد از ۲۴ ساعت: برنده = امتیاز بیشتر؛ جایزه MVP"""
    if war["status"] != "active":
        return
    winner = war["attacker_clan"] if (war["score_a"] or 0) >= (war["score_b"] or 0) else war["defender_clan"]
    loser = war["defender_clan"] if winner == war["attacker_clan"] else war["attacker_clan"]
    mvp_id = None
    try:
        async with db.execute(
            "SELECT user_id FROM clan_members WHERE clan_id = ? ORDER BY war_score DESC, war_attacks DESC LIMIT 1",
            (winner,)
        ) as cur:
            mrow = await cur.fetchone()
        mvp_id = mrow[0] if mrow else None
    except Exception:
        pass
    await db.execute("UPDATE clan_wars SET status = 'finished', winner = ?, mvp = ? WHERE id = ?",
                     (winner, mvp_id, war["id"]))
    # جایزه MVP: ۵٬۰۰۰ طلا شخصی + ۵۰ پرستیژ
    if mvp_id:
        u = await get_user(db, mvp_id)
        if u:
            await update_user(db, mvp_id, gold=(u["gold"] or 0) + 5000, prestige=(u.get("prestige") or 0) + 50)
    # پاداش برنده: ۱۰۰۰ XP قبیله
    wclan = await get_clan_by_id(db, winner)
    if wclan:
        await add_clan_xp(db, wclan, 1000)
    # ریست امتیازهای جنگی دو قبیله
    await db.execute("UPDATE clan_members SET war_score = 0, war_attacks = 0 WHERE clan_id IN (?, ?)",
                     (war["attacker_clan"], war["defender_clan"]))
    await db.commit()
    # اطلاع‌رسانی به هر دو قبیله
    wname = await get_clan_name(db, winner)
    lname = await get_clan_name(db, loser)
    mvp_line = ""
    if mvp_id:
        u = await get_user(db, mvp_id)
        mvp_line = f"\n🏆 MVP جنگ: {esc(u['first_name'] if u else '؟')} (۵٬۰۰۰ 🪙 + ۵۰ پرستیژ)"
    text = (
        f"⚔️ <b>جنگ پایان یافت!</b>\n\n"
        f"🏆 برنده: <b>{esc(wname)}</b>\n"
        f"💀 بازنده: <b>{esc(lname)}</b>{mvp_line}\n\n"
        f"💬 امتیاز نهایی: {to_persian_num(war['score_a'] or 0)} - {to_persian_num(war['score_b'] or 0)}"
    )
    if bot:
        for cid in (war["attacker_clan"], war["defender_clan"]):
            try:
                await notify_clan_members(bot, cid, text)
            except Exception:
                pass


async def conquer_clan(bot, victor_clan, loser_clan_id, war=None):
    """فتح کامل: بازنده حذف می‌شود، همه چیز به فاتح می‌رسد (عین چت اصلی)"""
    db = await get_db()
    try:
        loser = await get_clan_by_id(db, loser_clan_id)
        if not loser:
            await db.close()
            return None
        # V139: سپر قبیله‌ای — قبیلهٔ محافظت‌شده فتح و غارت نمی‌شود؛ خزانه‌اش امن است
        try:
            from db import clan_shield_until
            if await clan_shield_until(db, loser_clan_id):
                await db.close()
                return None
        except Exception:
            pass
        # ۱) انتقال کل خزانه بازنده به فاتح (بدون محدودیت ظرفیت - جایزه فتح)
        loot = {k: loser.get(k, 0) or 0 for k in TREASURY_FIELDS}
        set_parts = []
        params = []
        for k in TREASURY_FIELDS:
            set_parts.append(f"{k} = {k} + ?")
            params.append(loot[k])
        params.append(victor_clan["id"])
        await db.execute(f"UPDATE clans SET {', '.join(set_parts)} WHERE id = ?", params)
        # ۲) اعتبار خزانه بازنده هم به فاتح
        if loser.get("credit"):
            await db.execute("UPDATE clans SET credit = credit + ? WHERE id = ?",
                             (loser["credit"], victor_clan["id"]))
        # ۳) محرومیت ابدی رهبر بازنده + ثبت در پروفایل
        await db.execute(
            "INSERT OR REPLACE INTO clan_bans (user_id, clan_name, conquered_by, date) VALUES (?, ?, ?, ?)",
            (loser["leader_id"], f"{loser['name']} [{loser['tag']}]",
             f"{victor_clan['name']} [{victor_clan['tag']}]", _iso(_now()))
        )
        # ۴) افتخار دائمی فاتح (با تاریخ فتح)
        try:
            cons = json.loads(victor_clan.get("conquests") or "[]")
        except Exception:
            cons = []
        cons.append({"name": loser["name"], "tag": loser["tag"], "date": _iso(_now())[:10]})
        await db.execute("UPDATE clans SET conquests = ? WHERE id = ?",
                         (json.dumps(cons, ensure_ascii=False), victor_clan["id"]))
        # ۵) +۵۰۰ پرستیژ برای همه اعضای فاتح
        await db.execute(
            "UPDATE users SET prestige = prestige + 500 WHERE user_id IN "
            "(SELECT user_id FROM clan_members WHERE clan_id = ?)", (victor_clan["id"],)
        )
        # ۶) ثبت نتیجه جنگ
        if war:
            await db.execute("UPDATE clan_wars SET status = 'conquered', winner = ? WHERE id = ?",
                             (victor_clan["id"], war["id"]))
        # ۷) حذف کامل قبیله بازنده از دیتابیس
        await db.execute("DELETE FROM clan_members WHERE clan_id = ?", (loser_clan_id,))
        await db.execute("DELETE FROM clan_join_requests WHERE clan_id = ?", (loser_clan_id,))
        await db.execute("DELETE FROM clan_alliances WHERE clan_a = ? OR clan_b = ?", (loser_clan_id, loser_clan_id))
        await db.execute("DELETE FROM clan_transfers WHERE from_clan = ? OR to_clan = ?", (loser_clan_id, loser_clan_id))
        await db.execute("UPDATE clan_members SET war_score = 0, war_attacks = 0 WHERE clan_id = ?",
                         (victor_clan["id"],))
        await db.execute("DELETE FROM clans WHERE id = ?", (loser_clan_id,))
        await db.commit()
    finally:
        try:
            await db.close()
        except Exception:
            pass
    # ۸) اطلاع‌رسانی به هر دو قبیله
    vname = f"{victor_clan['name']} [{victor_clan['tag']}]"
    lname = f"{loser['name']} [{loser['tag']}]"
    loot_txt = " | ".join(f"{RESOURCE_GLYPHS[k]} {to_persian_num(loot.get(k, 0))}" for k in TREASURY_FIELDS)
    text = (
        f"🌞 <b>فتح کامل شد!</b> 🌞\n\n"
        f"🏰 قبیله <b>{esc(lname)}</b> به‌طور کامل توسط <b>{esc(vname)}</b> فتح شد!\n\n"
        f"💰 غنیمت خزانه: {loot_txt}\n"
        f"🏆 +۵۰۰ پرستیژ برای همه اعضای فاتح\n"
        f"🥈 رهبر فاتح: تاج دائمی «فتح‌کننده»\n"
        f"💀 رهبر بازنده برای همیشه از ساخت قبیله محروم شد!"
    )
    try:
        await notify_clan_members(bot, victor_clan["id"], text)
    except Exception:
        pass
    try:
        await notify_clan_members(bot, loser_clan_id, text)
    except Exception:
        pass
    return loot


def war_participant_side(war, clan_id):
    """attacker | defender | None"""
    clan_id = str(clan_id)
    if war["attacker_clan"] == clan_id:
        return "attacker"
    if war["defender_clan"] == clan_id:
        return "defender"
    return None


def attack_success_chance(atk_clan, def_clan, targeted=False):
    """شانس موفقیت حمله: پایه ۵۵٪ + پادگان − دیوار + بونوس‌ها (همه اثرها قطعی)"""
    chance = 0.55
    chance += 0.04 * (atk_clan.get("barracks_level") or 0)
    chance -= 0.03 * (def_clan.get("wall_level") or 0)
    now = _now()
    try:
        if atk_clan.get("buff_military_until") and datetime.fromisoformat(atk_clan["buff_military_until"]) > now:
            chance += 0.10  # تجهیزات نظامی
        if atk_clan.get("buff_potion_until") and datetime.fromisoformat(atk_clan["buff_potion_until"]) > now:
            chance += 0.25  # روغن جنگی
    except Exception:
        pass
    if targeted:
        chance += 0.10
    return max(0.15, min(0.92, chance))


def loot_for(atk_clan, def_clan):
    """غارت واقعی: پایه سطح ۱ × کاهش سطح فاتح × کاهش دیوار ست"""
    mult = 1.0 - 0.05 * ((atk_clan.get("level") or 1) - 1)   # سطح بالاتر قبیله مهاجم = غارت کمتر (عین چت)
    mult *= 1.0 - 0.08 * (def_clan.get("wall_level") or 0)   # دیوار ست غارت را کم می‌کند
    mult = max(0.10, mult)
    return {k: max(1, int(LOOT_BASE[k] * mult)) for k in TREASURY_FIELDS}


def is_shielded(clan):
    try:
        return bool(clan.get("shield_until") and datetime.fromisoformat(clan["shield_until"]) > _now())
    except Exception:
        return False


# ==================== منوی اصلی ====================
CLAN_MENU_COMMANDS = (
    "📝 <b>دستورات قبیله:</b>\n"
    "• <code>/clan create</code> — ساخت قبیله\n"
    "• <code>/clan join</code> آیدی — درخواست عضویت (۵۰۰ 🪙)\n"
    "• <code>/clan info</code> — اطلاعات قبیله\n"
    "• <code>/clan members</code> — اعضا و لقب‌ها\n"
    "• <code>/clan requests</code> — درخواست‌های عضویت (رهبر/معاون)\n"
    "• <code>/clan donate</code> مقدار منبع — اهدا به خزانه\n"
    "• <code>/clan title</code> کاربر لقب — لقب‌دهی (رهبر)\n"
    "• <code>/clan kick</code> کاربر — اخراج (رهبر/معاون)\n"
    "• <code>/clan promote</code> کاربر — انتقال رهبری (۲۰٬۰۰۰ 🪙)\n"
    "• <code>/clan war</code> آیدی — اعلام جنگ (۲۴ ساعت)\n"
    "• <code>/clan attack</code> — حمله (هر ۳۰ دقیقه، ۴۰ ثانیه)\n"
    "• <code>/clan ally</code> آیدی — پیشنهاد اتحاد\n"
    "• <code>/clan unally</code> — قطع اتحاد\n"
    "• <code>/clan addt</code> آیدی منبع مقدار — انتقال به متحد\n"
    "• <code>/clan freebuy</code> — آزادی قبیله (رهبر)\n"
    "• <code>/clan id</code> — نمایش آیدی قبیله\n"
    "• <code>/clan leave</code> — ترک قبیله (جریمه ۵۰٬۰۰۰ 🪙)"
)


# V129: جدول زیردستورهای /clan — قبلاً dispatch کلاً گم شده بود و هر چی تایپ
# می‌شد (حتی /clan join آیدی) همیشه فقط منو نشون می‌داد!
CLAN_SUBCOMMANDS = {
    "create": "clan_create_start",
    "join": "clan_join_cmd",
    "info": "clan_info",
    "members": "clan_members_cmd",
    "requests": "clan_requests",
    "donate": "clan_donate_cmd",
    "title": "clan_title_cmd",
    "kick": "clan_kick_cmd",
    "promote": "clan_promote_cmd",
    "war": "clan_war_cmd",
    "attack": "clan_attack_cmd",
    "ally": "clan_ally_cmd",
    "unally": "clan_unally_cmd",
    "addt": "clan_addt_cmd",
    "freebuy": "clan_freebuy_cmd",
    "id": "clan_id_cmd",
    "leave": "clan_leave",
}


async def cmd_clan(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """منوی اصلی قبیله - هم با دستور /clan هم با دکمه «دیگر ← قبیله»"""
    # V129: dispatch زیردستورها - /clan join آیدی و بقیه بالاخره کار می‌کنن
    try:
        raw_args = list(getattr(ctx, "args", None) or [])
        if raw_args:
            sub = str(raw_args[0]).lower().strip().lstrip("/").replace("_", "")
            fname = CLAN_SUBCOMMANDS.get(sub)
            if fname:
                ctx.args = raw_args[1:]  # توابع زیردستور خودشون ctx.args می‌خونن
                await globals()[fname](update, ctx)
                return
            # زیردستور ناشناخته → منو نشون بده (همون رفتار قبلی)
    except Exception as e:
        logger.error(f"cmd_clan dispatch error: {e}", exc_info=True)
        try:
            await respond(update, ctx, f"❌ خطا در دستور قبیله: {e}", back_button("main_menu"))
        except Exception:
            pass
        return
    try:
        user = update.effective_user
        db = await get_db()
        await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        clan, member_info = await get_user_clan(db, user.id)
        mcount = await clan_member_count(db, clan["id"]) if clan else 0
        await db.close()

        if clan:
            text = (
                f"🏰 <b>قبیله {fmt_clan_title(clan)}</b> 𓊖\n\n"
                f"🆔 آیدی: <code>{clan['id']}</code>\n"
                f"👥 اعضا: <b>{to_persian_num(mcount)}</b>/{to_persian_num(CLAN_MAX_MEMBERS)}\n"
                f"💰 خزانه: {fmt_treasury(clan)}\n"
                + (f"🛡️ سپر فعال تا چند ساعت آینده!\n" if is_shielded(clan) else "")
                + f"\n{CLAN_MENU_COMMANDS}"
            )
        else:
            text = (
                "🏰 <b>سیستم قبیله</b> 🏰 𓊖\n\n"
                "👥 قبیله‌ها گروه‌هایی از فرعون‌ها هستند که با هم امپراطوری می‌سازند؛ "
                "خزانه جمعی، ساختمان، جنگ، فتح و افتخار دائمی!\n\n"
                f"💎 هزینه ساخت: {CLAN_CREATE_COST_TXT}\n\n"
                f"{CLAN_MENU_COMMANDS}\n\n"
                "🎯 شما هنوز قبیله ندارید!"
            )
        is_off = bool(member_info and member_info.get("role") in ("leader", "deputy"))
        # V128: طبق قانون کارفرما - قبیله استیکر نداره، پس هیچ پیام تزئینی هم نمیاد؛
        # پیام اصلی مستقیم ارسال می‌شه (پارامتر emoji هم کلاً منقضی شد)
        await respond(update, ctx, text, clan_menu_kb(has_clan=bool(clan), is_officer=is_off),
                      is_important=True)
    except Exception as e:
        logger.error(f"cmd_clan error: {e}", exc_info=True)
        await respond(update, ctx, f"❌ خطا: {e}", back_button("main_menu"))


async def clan_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """مسیر دکمه «دیگر ← قبیله» (بعد از چک سطح ۶ در LOCKED_FEATURES)"""
    await cmd_clan(update, ctx)


async def _clan_banned(db, user_id):
    async with db.execute("SELECT * FROM clan_bans WHERE user_id = ?", (user_id,)) as cur:
        return await cur.fetchone()


async def clan_create_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """شروع جریان ساخت قبیله (دکمه یا /clan create)"""
    try:
        user = update.effective_user
        db = await get_db()
        u = await get_user(db, user.id)
        clan, _ = await get_user_clan(db, user.id)
        banned = await _clan_banned(db, user.id)
        await db.close()

        if update.callback_query:
            await update.callback_query.answer()
        if clan:
            await respond(update, ctx, "❌ شما قبلاً قبیله دارید!", back_button("clan_menu"))
            return
        if banned:
            b = banned
            await respond(update, ctx,
                f"💀 <b>محرومیت ابدی!</b>\n\n"
                f"شما به‌عنوان رهبر قبیله فتح‌شده «{esc(b['clan_name'])}» "
                f"توسط «{esc(b['conquered_by'])}» برای همیشه از ساخت قبیله محروم هستید.",
                back_button("clan_menu"))
            return
        if not u:
            await respond(update, ctx, "❌ ابتدا /start بزن!", back_button("main_menu"))
            return

        missing = []
        for res, label in (("gold", "طلا"), ("wheat", "گندم"), ("stone", "سنگ"), ("wood", "چوب"), ("credit", "اعتبار")):
            if (u[res] or 0) < CLAN_CREATE_COST[res]:
                missing.append(f"{to_persian_num(CLAN_CREATE_COST[res])} {label}")
        if missing:
            await respond(update, ctx, f"❌ <b>منابع کافی نیست!</b>\nنیاز دارید: {', '.join(missing)}",
                          back_button("clan_menu"))
            return

        from handlers.admin import ADMIN_OPS
        ADMIN_OPS[user.id] = {"action": "clan_create_name", "time": _iso(_now())}
        text = (
            "🏰 <b>ساخت قبیله جدید</b>\n\n"
            "💎 <b>هزینه (به خزانه قبیله واریز می‌شود):</b>\n"
            f"• 🪙 {to_persian_num(CLAN_CREATE_COST['gold'])} طلا\n"
            f"• 🌾 {to_persian_num(CLAN_CREATE_COST['wheat'])} گندم\n"
            f"• 🪨 {to_persian_num(CLAN_CREATE_COST['stone'])} سنگ\n"
            f"• 🪵 {to_persian_num(CLAN_CREATE_COST['wood'])} چوب\n"
            f"• ⭐ {to_persian_num(CLAN_CREATE_COST['credit'])} اعتبار\n\n"
            "🥉 <b>نام قبیله را بفرست (۳ تا ۲۵ کاراکتر):</b>\n"
            "💬 برای لغو، «لغو» بفرست."
        )
        _msg = None
        if update.callback_query:
            from utils.keyboards import safe_edit_or_reply
            _msg = await safe_edit_or_reply(update.callback_query, text, back_button("clan_menu"))
        else:
            _msg = await update.message.reply_text(text, reply_markup=back_button("clan_menu"), parse_mode="HTML")
        # V136: الزام ریپلای روی پیام سوال
        from handlers.common import attach_prompt_id
        attach_prompt_id(user.id, "clan_create_name", _msg)
    except Exception as e:
        logger.error(f"clan_create_start error: {e}", exc_info=True)


async def _clan_create_cancel_check(update, text):
    if (text or "").strip() in ("لغو", "cancel", "انصراف"):
        from handlers.admin import ADMIN_OPS
        ADMIN_OPS.pop(update.effective_user.id, None)
        await update.message.reply_text("💎💎💎 ساخت قبیله لغو شد.")
        return True
    return False


async def clan_create_name_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    from handlers.admin import ADMIN_OPS
    user = update.effective_user
    op = ADMIN_OPS.get(user.id)
    if not op or op.get("action") != "clan_create_name":
        return False
    name = (update.message.text or "").strip()
    if await _clan_create_cancel_check(update, name):
        return True
    if not name or len(name) < 3 or len(name) > 25:
        await update.message.reply_text("❌ نام باید ۳ تا ۲۵ کاراکتر باشد! دوباره بفرست:")
        return True
    op["name"] = name
    op["action"] = "clan_create_tag"
    op["time"] = _iso(_now())
    _msg = await update.message.reply_text(
        f"✅ نام: <b>{esc(name)}</b>\n\n"
        f"🏷️ <b>تگ قبیله را بفرست (۲ تا ۵ کاراکتر، مثل PHR):</b>",
        parse_mode="HTML"
    )
    from handlers.common import attach_prompt_id
    attach_prompt_id(user.id, "clan_create_tag", _msg)
    return True


async def clan_create_tag_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    from handlers.admin import ADMIN_OPS
    user = update.effective_user
    op = ADMIN_OPS.get(user.id)
    if not op or op.get("action") != "clan_create_tag":
        return False
    tag = (update.message.text or "").strip().strip("[]")
    if await _clan_create_cancel_check(update, tag):
        return True
    if not tag or len(tag) < 2 or len(tag) > 5:
        await update.message.reply_text("❌ تگ باید ۲ تا ۵ کاراکتر باشد! دوباره بفرست:")
        return True
    op["tag"] = tag
    op["action"] = "clan_create_logo"
    op["time"] = _iso(_now())
    _msg = await update.message.reply_text(
        f"✅ تگ: <b>[{esc(tag)}]</b>\n\n"
        f"🎨 <b>یک هیروگلیف برای لوگو بفرست</b> (مثل 🏰 🏠 💖 ⚔️ 🌞):",
        parse_mode="HTML"
    )
    from handlers.common import attach_prompt_id
    attach_prompt_id(user.id, "clan_create_logo", _msg)
    return True


async def clan_create_logo_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    from handlers.admin import ADMIN_OPS
    user = update.effective_user
    op = ADMIN_OPS.get(user.id)
    if not op or op.get("action") != "clan_create_logo":
        return False
    logo = (update.message.text or "").strip()
    if await _clan_create_cancel_check(update, logo):
        return True
    if not logo or len(logo) > 2:
        await update.message.reply_text("❌ فقط یک کاراکتر (هیروگلیف) بفرست! مثل 🏰 :")
        return True

    name, tag = op["name"], op["tag"]
    db = await get_db()
    try:
        u = await get_user(db, user.id)
        clan, _ = await get_user_clan(db, user.id)
        if clan or not u:
            ADMIN_OPS.pop(user.id, None)
            await update.message.reply_text("❌ شما قبلاً قبیله دارید یا کاربر یافت نشد!")
            return True
        if (u["gold"] or 0) < CLAN_CREATE_COST["gold"] or (u["wheat"] or 0) < CLAN_CREATE_COST["wheat"] \
           or (u["stone"] or 0) < CLAN_CREATE_COST["stone"] or (u["wood"] or 0) < CLAN_CREATE_COST["wood"] \
           or (u["credit"] or 0) < CLAN_CREATE_COST["credit"]:
            ADMIN_OPS.pop(user.id, None)
            await update.message.reply_text("❌ منابع کافی نیست!")
            return True

        await update_user(db, user.id,
                          gold=u["gold"] - CLAN_CREATE_COST["gold"],
                          wheat=u["wheat"] - CLAN_CREATE_COST["wheat"],
                          stone=u["stone"] - CLAN_CREATE_COST["stone"],
                          wood=u["wood"] - CLAN_CREATE_COST["wood"],
                          credit=u["credit"] - CLAN_CREATE_COST["credit"])
        clan_id = gen_clan_id()
        while await get_clan_by_id(db, clan_id):  # تضمین یکتایی آیدی ۱۵ رقمی
            clan_id = gen_clan_id()
        await db.execute(
            "INSERT INTO clans (id, name, tag, logo, leader_id, gold, wheat, stone, wood, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (clan_id, name, tag, logo, user.id,
             CLAN_CREATE_COST["gold"], CLAN_CREATE_COST["wheat"],
             CLAN_CREATE_COST["stone"], CLAN_CREATE_COST["wood"], _iso(_now()))
        )
        await db.execute(
            "INSERT INTO clan_members (clan_id, user_id, role, joined_at, gov_class, gov_joined_at) "
            "VALUES (?, ?, 'leader', ?, 'pharaoh', ?)",
            (clan_id, user.id, _iso(_now()), _iso(_now()))
        )
        await db.commit()
        clan = await get_clan_by_id(db, clan_id)
        mcount = await clan_member_count(db, clan_id)
    finally:
        await db.close()

    ADMIN_OPS.pop(user.id, None)
    text = (
        f"🎉 <b>قبیله ساخته شد!</b> 🎉\n\n"
        f"🏰 نام: <b>{esc(name)}</b> [{esc(tag)}]\n"
        f"🎨 لوگو: {logo}\n"
        f"🆔 آیدی: <code>{clan_id}</code>\n"
        f"📊 سطح: {to_persian_num(1)} (روستا)\n"
        f"👥 اعضا: {to_persian_num(mcount)}/{to_persian_num(CLAN_MAX_MEMBERS)}\n"
        f"💰 خزانه: {fmt_treasury(clan)}\n"
        f"🏗️ ساختمان‌ها: 🏛️{to_persian_num(0)} | 📦{to_persian_num(0)} | ⚔️{to_persian_num(0)} | 🛡️{to_persian_num(0)}\n\n"
        f"🏆 کل هزینه‌ها به خزانه قبیله واریز شد!\n"
        f"💪 آیدی ۱۵ رقمی را به دوستانت بده تا با <code>/clan join {clan_id}</code> بیایند!"
    )
    await update.message.reply_text(text, reply_markup=clan_menu_kb(has_clan=True, is_officer=True),
                                    parse_mode="HTML")
    return True


# ==================== عضویت ====================
async def clan_join_info(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        if update.callback_query:
            await update.callback_query.answer()
        text = (
            "🔍 <b>عضویت در قبیله</b>\n\n"
            "💬 برای عضویت:\n"
            "• آیدی ۱۵ رقمی قبیله را از لیست قبایل بردار (کپی کن!)\n"
            f"• هزینه تأیید عضویت: <code>{CLAN_JOIN_COST}</code> 🪙 طلا\n\n"
            "📝 دستور:\n"
            f"<code>/clan join &lt;آیدی قبیله&gt;</code>\n\n"
            "<i>بعد از درخواست، رهبر یا معاون باید تأیید کند.</i>"
        )
        kb = KB([
            [IKB("🏰 دیدن قبیله ها", "clan_browse", COLOR_GREEN)],
            back_button("clan_menu"),
        ])
        await respond(update, ctx, text, kb)
    except Exception as e:
        logger.error(f"clan_join_info error: {e}", exc_info=True)


async def _resolve_member_user(db, update, ctx, args):
    """پیدا کردن کاربر هدف: ریپلای، آیدی عددی یا @username — (db، user_id یا None)"""
    msg = update.message
    if msg and msg.reply_to_message:
        t = msg.reply_to_message.from_user
        if t and not t.is_bot:
            return t.id
    if not args:
        return None
    raw = _fa2en(args[0]).strip().lstrip("@")
    if raw.isdigit():
        return int(raw)
    if raw:
        async with db.execute("SELECT user_id FROM users WHERE LOWER(username) = LOWER(?)", (raw,)) as cur:
            row = await cur.fetchone()
        if row:
            return row[0]
        async with db.execute("SELECT user_id FROM users WHERE hidden_id = ?", (raw,)) as cur:
            row = await cur.fetchone()
        if row:
            return row[0]
    return None


async def clan_join_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        if not ctx.args:
            await clan_join_info(update, ctx)
            return
        clan_id = _fa2en(ctx.args[0]).strip()
        db = await get_db()
        try:
            u = await get_user(db, user.id)
            clan, _ = await get_user_clan(db, user.id)
            if clan:
                await respond(update, ctx, "❌ شما قبلاً قبیله دارید!", back_button("main_menu"))
                return
            target = await get_clan_by_id(db, clan_id)
            if not target:
                await respond(update, ctx, "❌ قبیله با این آیدی یافت نشد! آیدی ۱۵ رقمی را چک کن.",
                              back_button("main_menu"))
                return
            count = await clan_member_count(db, clan_id)
            if count >= CLAN_MAX_MEMBERS:
                await respond(update, ctx, "❌ قبیله پر است!", back_button("main_menu"))
                return
            if target["leader_id"] == user.id:
                await respond(update, ctx, "❌ خودت رهبر این قبیله هستی!", back_button("main_menu"))
                return
            async with db.execute(
                "SELECT id FROM clan_join_requests WHERE clan_id = ? AND user_id = ?", (clan_id, user.id)
            ) as cur:
                if await cur.fetchone():
                    await respond(update, ctx, "❌ درخواست شما قبلاً ثبت شده! منتظر تأیید باش.",
                                  back_button("main_menu"))
                    return
            await db.execute(
                "INSERT INTO clan_join_requests (clan_id, user_id, requested_at) VALUES (?, ?, ?)",
                (clan_id, user.id, _iso(_now()))
            )
            await db.commit()
            tname = f"[{target['tag']}] {target['name']}"
        finally:
            await db.close()
        await respond(update, ctx,
            f"✅ <b>درخواست عضویت ارسال شد!</b>\n\n"
            f"🏰 قبیله: <b>{esc(tname)}</b>\n"
            f"⏳ منتظر تأیید رهبر یا معاون بمان. (در صورت تأیید {to_persian_num(CLAN_JOIN_COST)} طلا هزینه می‌شود)",
            back_button("main_menu"))
        # اطلاع به رهبر
        try:
            await ctx.bot.send_message(
                target["leader_id"],
                f"🔍 <b>درخواست عضویت جدید!</b>\n"
                f"👤 {esc(user.first_name)} (<code>{user.id}</code>)\n"
                f"🏰 قبیله: {esc(tname)}\n\n"
                f"با <code>/clan requests</code> بررسی کن.",
                parse_mode="HTML")
        except Exception:
            pass
    except Exception as e:
        logger.error(f"clan_join_cmd error: {e}", exc_info=True)
        await respond(update, ctx, f"❌ خطا: {e}", back_button("main_menu"))


async def clan_requests(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """لیست درخواست‌های عضویت + دکمه تأیید/رد (رهبر/معاون)"""
    try:
        user = update.effective_user
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan:
                await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
                return
            if member_info["role"] not in ("leader", "deputy"):
                await respond(update, ctx, "❌ فقط رهبر یا معاون به این بخش دسترسی دارد!", back_button("clan_menu"))
                return
            async with db.execute(
                "SELECT r.id, r.user_id, u.first_name FROM clan_join_requests r "
                "JOIN users u ON r.user_id = u.user_id WHERE r.clan_id = ? ORDER BY r.id",
                (clan["id"],)
            ) as cur:
                reqs = [{"id": r[0], "user_id": r[1], "name": r[2]} for r in await cur.fetchall()]
        finally:
            await db.close()
        if update.callback_query:
            await update.callback_query.answer()
        if not reqs:
            await respond(update, ctx, "👑 <b>درخواست عضویتی وجود ندارد.</b>", back_button("clan_menu"))
            return
        await respond(update, ctx,
            f"👑 <b>درخواست‌های عضویت قبیله {esc(clan['name'])}</b>\n\nتأیید یا رد کن:",
            clan_requests_kb(reqs))
    except Exception as e:
        logger.error(f"clan_requests error: {e}", exc_info=True)


async def clan_request_decide(update, ctx, req_id, accept):
    user = update.effective_user
    q = update.callback_query
    db = await get_db()
    try:
        clan, member_info = await get_user_clan(db, user.id)
        if not clan or member_info["role"] not in ("leader", "deputy"):
            await q.answer("دسترسی ندارید!", show_alert=True)
            return
        async with db.execute("SELECT * FROM clan_join_requests WHERE id = ? AND clan_id = ?",
                              (req_id, clan["id"])) as cur:
            row = await cur.fetchone()
        if not row:
            await q.answer("این درخواست دیگر وجود ندارد!", show_alert=True)
            return
        req_user_id = row[2]
        if not accept:
            await db.execute("DELETE FROM clan_join_requests WHERE id = ?", (req_id,))
            await db.commit()
            await db.close()
            db = None
            await q.answer("درخواست رد شد.")
            try:
                await ctx.bot.send_message(req_user_id,
                    f"❌ درخواست عضویت شما در قبیله «{esc(clan['name'])}» رد شد.", parse_mode="HTML")
            except Exception:
                pass
            await clan_requests(update, ctx)
            return
        count = await clan_member_count(db, clan["id"])
        if count >= CLAN_MAX_MEMBERS:
            await q.answer("قبیله پر است!", show_alert=True)
            return
        joiner = await get_user(db, req_user_id)
        if not joiner:
            await q.answer("کاربر یافت نشد!", show_alert=True)
            return
        if (joiner["gold"] or 0) < CLAN_JOIN_COST:
            await q.answer("طلا کافی برای هزینه عضویت ندارد!", show_alert=True)
            return
        _, jinfo = await get_user_clan(db, req_user_id)
        if jinfo:
            await db.execute("DELETE FROM clan_join_requests WHERE id = ?", (req_id,))
            await db.commit()
            await q.answer("او حالا قبیله دیگری دارد!", show_alert=True)
            return
        await update_user(db, req_user_id, gold=(joiner["gold"] or 0) - CLAN_JOIN_COST)
        await db.execute(
            "INSERT INTO clan_members (clan_id, user_id, role, joined_at, gov_class, gov_joined_at) "
            "VALUES (?, ?, 'member', ?, 'peasant', ?)",
            (clan["id"], req_user_id, _iso(_now()), _iso(_now()))
        )
        # V136: قانون سپات — عضو قبیله شد، قفل سپات برداشته می‌شود
        try:
            from handlers.sepaat_law import sepaat_unlocked_member
            await sepaat_unlocked_member(db, req_user_id)
        except Exception:
            pass
        await db.execute("DELETE FROM clan_join_requests WHERE id = ?", (req_id,))
        # هزینه عضویت به خزانه قبیله
        fresh = await get_clan_by_id(db, clan["id"])
        if fresh:
            await treasury_add(db, fresh, CLAN_JOIN_COST, "gold")
        await db.commit()
        jname = joiner["first_name"]
    finally:
        if db:
            await db.close()
    await q.answer("عضو جدید تأیید شد!")
    try:
        await ctx.bot.send_message(req_user_id,
            f"🏆 <b>به قبیله «{esc(clan['name'])}» خوش آمدی!</b>\n"
            f"🪙 {to_persian_num(CLAN_JOIN_COST)} طلا هزینه عضویت بود.", parse_mode="HTML")
    except Exception:
        pass
    try:
        await notify_clan_members(ctx.bot, clan["id"],
            f"🏆 <b>عضو جدید!</b>\n👤 {esc(jname)} به قبیله «{esc(clan['name'])}» پیوست!",
            exclude=req_user_id)
    except Exception:
        pass
    await clan_requests(update, ctx)


async def clan_info(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan:
                await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
                return
            mcount = await clan_member_count(db, clan["id"])
            war = await get_active_war(db, clan["id"], bot=ctx.bot)
            async with db.execute(
                # V129-FIX: ستون winner در clan_alliances وجود نداره (مال clan_wars است) —
                # همین باعث crash «/clan info» برای همه می‌شد؛ ضمناً winner اصلاً استفاده نمی‌شد
                "SELECT clan_a, clan_b, status FROM clan_alliances "
                "WHERE (clan_a = ? OR clan_b = ?) AND status = 'active' LIMIT 1", (clan["id"], clan["id"])
            ) as cur:
                ally_row = await cur.fetchone()
            leader = await get_user(db, clan["leader_id"])
            ally_line = ""
            if ally_row:
                aid = ally_row[1] if ally_row[0] == clan["id"] else ally_row[0]
                aname = await get_clan_name(db, aid)
                ally_line = f"🏆 اتحاد با: <b>{esc(aname)}</b>\n"
            war_line = ""
            if war:
                ename = await get_clan_name(db, war["defender_clan"] if war["attacker_clan"] == clan["id"] else war["attacker_clan"])
                my_score = war["score_a"] if war["attacker_clan"] == clan["id"] else war["score_b"]
                enemy_score = war["score_b"] if war["attacker_clan"] == clan["id"] else war["score_a"]
                war_line = (f"⚔️ <b>جنگ فعال با {esc(ename)}!</b>\n"
                            f"   امتیاز شما: {to_persian_num(my_score)} — حریف: {to_persian_num(enemy_score)}\n")
        finally:
            await db.close()

        lvl = clan.get("level") or 1
        xp_now = clan.get("xp") or 0
        xp_next = CLAN_LEVEL_XP[lvl + 1] if lvl < MAX_CLAN_LEVEL else None
        xp_line = (f"📊 سطح: <b>{to_persian_num(lvl)}</b> ({CLAN_LEVEL_NAMES[lvl]}) — XP: {to_persian_num(xp_now)}"
                   + (f"/{to_persian_num(xp_next)}" if xp_next else " (MAX)"))
        # زمان سپر
        shield_line = ""
        if is_shielded(clan):
            try:
                hrs = (datetime.fromisoformat(clan["shield_until"]) - _now()).total_seconds() / 3600
                shield_line = f"🛡️ سپر قبیله فعال ({to_persian_num(max(1, int(hrs) + 1))} ساعت آینده)\n"
            except Exception:
                shield_line = "🛡️ سپر قبیله فعال!\n"
        cons_count = 0
        try:
            cons_count = len(json.loads(clan.get("conquests") or "[]"))
        except Exception:
            pass
        cons_line = f"🥈 فتح‌ها: <b>{to_persian_num(cons_count)}</b>\n" if cons_count else ""
        freebuy = "🏆 آزاد (همه اعضا)" if clan.get("free_buy") else "👑 فقط رهبر و معاون"
        text = (
            f"🏰 <b>قبیله {fmt_clan_title(clan)}</b>\n\n"
            f"🆔 آیدی: <code>{clan['id']}</code>\n"
            f"👑 رهبر: {esc(leader['first_name'] if leader else '؟')} (<code>{clan['leader_id']}</code>)\n"
            f"{xp_line}\n"
            f"👥 اعضا: <b>{to_persian_num(mcount)}</b>/{to_persian_num(CLAN_MAX_MEMBERS)}\n"
            f"💰 خزانه: {fmt_treasury(clan)}\n"
            f"📦 ظرفیت هر منبع: {to_persian_num(clan_capacity(clan))}\n\n"
            f"{shield_line}{ally_line}{cons_line}{war_line}\n"
            f"🏗️ <b>ساختمان‌ها:</b>\n"
            f"🏛️ معبد رع: {to_persian_num(clan['temple_level'])} | 📦 انبار نیل: {to_persian_num(clan['storage_level'])}\n"
            f"⚔️ پادگان حوروس: {to_persian_num(clan['barracks_level'])} | 🛡️ دیوار ست: {to_persian_num(clan['wall_level'])}\n\n"
            f"🥉 آزادی قبیله: {freebuy}"
        )
        await respond(update, ctx, text, back_button("clan_menu"))
    except Exception as e:
        logger.error(f"clan_info error: {e}", exc_info=True)


async def clan_members_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        db = await get_db()
        try:
            clan, _ = await get_user_clan(db, user.id)
            if not clan:
                await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
                return
            async with db.execute(
                "SELECT cm.user_id, cm.role, cm.title, u.first_name FROM clan_members cm "
                "JOIN users u ON cm.user_id = u.user_id WHERE cm.clan_id = ? "
                "ORDER BY CASE cm.role WHEN 'leader' THEN 0 WHEN 'deputy' THEN 1 ELSE 2 END, cm.joined_at",
                (clan["id"],)
            ) as cur:
                members = await cur.fetchall()
        finally:
            await db.close()
        lines = [f"👥 <b>اعضای قبیله {esc(clan['name'])}</b> ({to_persian_num(len(members))}/{to_persian_num(CLAN_MAX_MEMBERS)})\n"]
        for m in members:
            g = ROLE_GLYPHS.get(m[1], "🔹")
            title = f" — «{esc(m[2])}»" if m[2] else ""
            lines.append(f"{g} {esc(m[3])} (<code>{m[0]}</code>){title}")
        await respond(update, ctx, "\n".join(lines), back_button("clan_menu"))
    except Exception as e:
        logger.error(f"clan_members_cmd error: {e}", exc_info=True)


# ==================== اقتصاد جمعی ====================
PERSIAN_RESOURCE_NAMES = {"طلا": "gold", "گندم": "wheat", "سنگ": "stone", "چوب": "wood",
                          "gold": "gold", "wheat": "wheat", "stone": "stone", "wood": "wood"}


async def clan_donate_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        if not ctx.args or len(ctx.args) < 2:
            await respond(update, ctx,
                "💰 <b>اهدا به خزانه قبیله</b>\n\n"
                "📝 راهنما:\n<code>/clan donate &lt;مقدار&gt; &lt;منبع&gt;</code>\n\n"
                f"📋 منابع: طلا 🪙 | گندم 🌾 | سنگ 🪨 | چوب 🪵\n"
                f"💡 مثال: <code>/clan donate 1000 طلا</code> یا <code>/clan donate 1000 gold</code>",
                back_button("clan_menu"))
            return
        amount = _parse_amount(ctx.args[0])
        resource = PERSIAN_RESOURCE_NAMES.get(ctx.args[1].strip().lower())
        if amount is None or amount <= 0:
            await respond(update, ctx, "❌ مقدار باید عدد مثبت باشد!", back_button("clan_menu"))
            return
        if not resource:
            await respond(update, ctx, "❌ منبع نامعتبر! (طلا/گندم/سنگ/چوب)", back_button("clan_menu"))
            return
        db = await get_db()
        try:
            clan, _ = await get_user_clan(db, user.id)
            if not clan:
                await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("main_menu"))
                return
            u = await get_user(db, user.id)
            if (u[resource] or 0) < amount:
                await respond(update, ctx,
                    f"❌ {RESOURCE_NAMES[resource]} کافی ندارید! موجودی: {to_persian_num(u[resource] or 0)}",
                    back_button("clan_menu"))
                return
            await update_user(db, user.id, **{resource: u[resource] - amount})
            accepted = await treasury_add(db, clan, amount, resource)
            await add_clan_xp(db, clan, max(1, amount // 100))
            await db.commit()
            clan2 = await get_clan_by_id(db, clan["id"])
            rejected = amount - accepted
        finally:
            await db.close()
        if accepted <= 0:
            await respond(update, ctx,
                f"📦 <b>خزانه پر است!</b> ظرفیت: {to_persian_num(clan_capacity(clan))}\n"
                f"سطح «انبار نیل» را ارتقا دهید.", back_button("clan_menu"))
            return
        rej_line = f"\n❌ {to_persian_num(rejected)} به‌خاطر پر بودن خزانه اهدا نشد!" if rejected > 0 else ""
        await respond(update, ctx,
            f"✅ <b>اهدا موفق!</b>\n\n"
            f"{RESOURCE_GLYPHS[resource]} {to_persian_num(accepted)} {RESOURCE_NAMES[resource]} به خزانه اهدا شد!{rej_line}\n\n"
            f"💰 خزانه: {fmt_treasury(clan2)}", back_button("clan_menu"))
    except Exception as e:
        logger.error(f"clan_donate_cmd error: {e}", exc_info=True)


async def clan_donate(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دکمه خزانه/اهدا - راهنمای اهدا"""
    await clan_donate_cmd(update, ctx)


# ==================== مدیریت داخلی ====================
async def clan_title_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """لقب‌دهی پیشرفته توسط رهبر - عین چت اصلی (خائن، قهرمان، جاسوس، وفادار، نابغه و...)"""
    try:
        user = update.effective_user
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan:
                await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
                return
            if member_info["role"] != "leader":
                await respond(update, ctx, "❌ فقط رهبر می‌تواند لقب بدهد!", back_button("clan_menu"))
                return
            if not ctx.args:
                await respond(update, ctx,
                    "💬 <b>لقب‌دهی</b>\n\n<code>/clan title</code> کاربر لقب\n\n"
                    "💡 مثال: <code>/clan title @ali وفادار</code>\n"
                    "(یا روی پیام عضو ریپلای کن و بنویس <code>/clan title قهرمان</code>)",
                    back_button("clan_menu"))
                return
            target_id = await _resolve_member_user(db, update, ctx, ctx.args[:1])
            if not target_id:
                await respond(update, ctx, "❌ کاربر هدف پیدا نشد! ریپلای کن یا آیدی عددی/@username بده.",
                              back_button("clan_menu"))
                return
            async with db.execute("SELECT role FROM clan_members WHERE clan_id = ? AND user_id = ?",
                                  (clan["id"], target_id)) as cur:
                trow = await cur.fetchone()
            if not trow:
                await respond(update, ctx, "❌ این کاربر عضو قبیله شما نیست!", back_button("clan_menu"))
                return
            # لقب: حالت ریپلای = کل آرگومان‌ها لقب است؛ حالت عادی = اولین آرگومان کاربر، بقیه لقب
            if update.message.reply_to_message:
                title = " ".join(ctx.args).strip()
            else:
                title = " ".join(ctx.args[1:]).strip()
            if not title or len(title) > 30:
                await respond(update, ctx, "❌ لقب باید بین ۱ تا ۳۰ کاراکتر باشد!", back_button("clan_menu"))
                return
            await db.execute("UPDATE clan_members SET title = ? WHERE clan_id = ? AND user_id = ?",
                             (title, clan["id"], target_id))
            await db.commit()
            tu = await get_user(db, target_id)
        finally:
            await db.close()
        await respond(update, ctx,
            f"✅ <b>لقب ثبت شد!</b>\n\n"
            f"👤 {esc(tu['first_name'] if tu else '؟')} حالا لقب «<b>{esc(title)}</b>» دارد!",
            back_button("clan_menu"))
        try:
            await ctx.bot.send_message(target_id,
                f"✅ رهبر قبیله «{esc(clan['name'])}» به تو لقب «<b>{esc(title)}</b>» داد!", parse_mode="HTML")
        except Exception:
            pass
    except Exception as e:
        logger.error(f"clan_title_cmd error: {e}", exc_info=True)


async def clan_kick_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """اخراج عضو توسط رهبر/معاون"""
    try:
        user = update.effective_user
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan:
                await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
                return
            if member_info["role"] not in ("leader", "deputy"):
                await respond(update, ctx, "❌ فقط رهبر یا معاون می‌تواند اخراج کند!", back_button("clan_menu"))
                return
            target_id = await _resolve_member_user(db, update, ctx, ctx.args[:1] if ctx.args else [])
            if not target_id:
                await respond(update, ctx,
                    "❌ کاربر هدف پیدا نشد!\n<code>/clan kick</code> کاربر (ریپلای یا آیدی یا @username)",
                    back_button("clan_menu"))
                return
            if target_id == user.id:
                await respond(update, ctx, "❌ نمی‌توانی خودت را اخراج کنی! (برای ترک: /clan leave)",
                              back_button("clan_menu"))
                return
            async with db.execute("SELECT role FROM clan_members WHERE clan_id = ? AND user_id = ?",
                                  (clan["id"], target_id)) as cur:
                trow = await cur.fetchone()
            if not trow:
                await respond(update, ctx, "❌ این کاربر عضو قبیله شما نیست!", back_button("clan_menu"))
                return
            trole = trow[0]
            if trole == "leader" or (member_info["role"] == "deputy" and trole == "deputy"):
                await respond(update, ctx, "❌ اجازه اخراج این عضو را نداری!", back_button("clan_menu"))
                return
            await db.execute("DELETE FROM clan_members WHERE clan_id = ? AND user_id = ?",
                             (clan["id"], target_id))
            await db.commit()
            tu = await get_user(db, target_id)
        finally:
            await db.close()
        await respond(update, ctx,
            f"💎💎💎 عضو {esc(tu['first_name'] if tu else '؟')} از قبیله اخراج شد!", back_button("clan_menu"))
        try:
            await ctx.bot.send_message(target_id,
                f"💀 شما از قبیله «{esc(clan['name'])}» اخراج شدید!", parse_mode="HTML")
        except Exception:
            pass
    except Exception as e:
        logger.error(f"clan_kick_cmd error: {e}", exc_info=True)


async def clan_promote_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """انتقال رهبری با هزینه ۲۰٬۰۰۰ طلا (رهبر فعلی هزینه را می‌دهد)"""
    try:
        user = update.effective_user
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan:
                await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
                return
            if member_info["role"] != "leader":
                await respond(update, ctx, "❌ فقط رهبر می‌تواند رهبری را منتقل کند!", back_button("clan_menu"))
                return
            target_id = await _resolve_member_user(db, update, ctx, ctx.args[:1] if ctx.args else [])
            if not target_id:
                await respond(update, ctx,
                    "💬 <b>انتقال رهبری</b>\n\n<code>/clan promote</code> کاربر\n"
                    f"هزینه: {to_persian_num(CLAN_PROMOTE_COST)} 🪙 طلا (از رهبر فعلی)\n\n"
                    "💡 ریپلای روی پیام عضو یا آیدی/@username بده.",
                    back_button("clan_menu"))
                return
            if target_id == user.id:
                await respond(update, ctx, "❌ خودت که رهبری!", back_button("clan_menu"))
                return
            async with db.execute("SELECT role FROM clan_members WHERE clan_id = ? AND user_id = ?",
                                  (clan["id"], target_id)) as cur:
                trow = await cur.fetchone()
            if not trow:
                await respond(update, ctx, "❌ این کاربر عضو قبیله شما نیست!", back_button("clan_menu"))
                return
            u = await get_user(db, user.id)
            if (u["gold"] or 0) < CLAN_PROMOTE_COST:
                await respond(update, ctx,
                    f"❌ طلا کافی نیست! هزینه انتقال رهبری: {to_persian_num(CLAN_PROMOTE_COST)} طلا",
                    back_button("clan_menu"))
                return
            await update_user(db, user.id, gold=u["gold"] - CLAN_PROMOTE_COST)
            await db.execute("UPDATE clan_members SET role = 'deputy' WHERE clan_id = ? AND user_id = ?",
                             (clan["id"], user.id))
            await db.execute("UPDATE clan_members SET role = 'leader' WHERE clan_id = ? AND user_id = ?",
                             (clan["id"], target_id))
            await db.execute("UPDATE clans SET leader_id = ? WHERE id = ?", (target_id, clan["id"]))
            await db.commit()
            tu = await get_user(db, target_id)
        finally:
            await db.close()
        await respond(update, ctx,
            f"🏆 <b>رهبری منتقل شد!</b>\n\n"
            f"👑 رهبر جدید: {esc(tu['first_name'] if tu else '؟')}\n"
            f"🪙 {to_persian_num(CLAN_PROMOTE_COST)} طلا هزینه شد.",
            back_button("clan_menu"))
        try:
            await ctx.bot.send_message(target_id,
                f"👑 <b>حالا تو رهبر قبیله «{esc(clan['name'])}» هستی!</b>", parse_mode="HTML")
        except Exception:
            pass
    except Exception as e:
        logger.error(f"clan_promote_cmd error: {e}", exc_info=True)


async def clan_leave(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """ترک قبیله با جریمه 50٬000 طلا.
    V153 (فرمان مالک): رهبر دیگر قفل نیست — ولی «دو هشدار» دارد:
    هشدار اول → قبول کرد → هشدار دوم (نهایی) → قبول کرد → قبیله به‌طور کامل نابود می‌شود؛
    جریمهٔ رهبر 50 برابر = 1٬000٬000 طلا؛ همهٔ اعضا خودکار خارج و پیام می‌گیرند."""
    try:
        user = update.effective_user
        if update.callback_query:
            await update.callback_query.answer()
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan:
                await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
                return
            if member_info["role"] == "leader":
                members = await clan_member_count(db, clan["id"])
                text = (
                    "⚠️ ━━━━━━━━━━━━━━━━ ⚠️\n"
                    "        <b>هشدار اول به رهبر</b>\n"
                    "⚠️ ━━━━━━━━━━━━━━━━ ⚠️\n\n"
                    f"👑 تو رهبر قبیله <b>{esc(clan['name'])}</b> هستی!\n"
                    "رهبری که قبیله را ترک کند، قبیله <b>به‌طور کامل منحل و نابود</b> می‌شود 🗿\n\n"
                    f"👥 اعضای فعلی: <code>{members}</code> نفر — همه اخراج می‌شوند\n"
                    f"🪙 جریمهٔ تو: <b><code>1M</code></b> طلا (50 برابر جریمهٔ عادی!)\n\n"
                    "❓ ادامه می‌دهی؟ اگر قبول کنی، «هشدار دوم» می‌آید.")
                kb = KB([
                    [IKB("⚠️ هشدار اول را می‌پذیرم", "clan_leave_w1", COLOR_RED),
                     IKB("❌ انصراف", "clan_leave_cancel", COLOR_GREEN)],
                    [IKB("🔙", "clan_menu", COLOR_BLUE)],
                ])
                await respond(update, ctx, text, kb)
                return
            u = await get_user(db, user.id)
            if (u["gold"] or 0) < CLAN_LEAVE_PENALTY:
                await respond(update, ctx,
                    f"❌ طلا کافی نیست! جریمه ترک: <code>{CLAN_LEAVE_PENALTY}</code> طلا",
                    back_button("clan_menu"))
                return
            await update_user(db, user.id, gold=u["gold"] - CLAN_LEAVE_PENALTY)
            await db.execute("DELETE FROM clan_members WHERE clan_id = ? AND user_id = ?",
                             (clan["id"], user.id))
            await db.commit()
            # V136: قانون سپات — از قبیله خارج شد؛ اگه سطح ۶+ باشد دوباره قفل می‌شود
            try:
                from db import get_player_level_safe
                from handlers.sepaat_law import _now as _sep_now
                _lvl = get_player_level_safe(u, user.id)
                if _lvl is not None and _lvl >= 6:
                    await db.execute(
                        "INSERT INTO clan_citizenship_law (user_id, reached_level_6_at, status, notes) "
                        "VALUES (?, ?, 'locked', 'left_clan') "
                        "ON CONFLICT(user_id) DO UPDATE SET status = 'locked'",
                        (user.id, _sep_now().isoformat()))
                    await db.commit()
            except Exception:
                pass
        finally:
            await db.close()
        await respond(update, ctx,
            f"💎💎💎 قبیله را ترک کردید!\n🪙 جریمه: <code>{CLAN_LEAVE_PENALTY}</code> طلا",
            back_button("main_menu"))
    except Exception as e:
        logger.error(f"clan_leave error: {e}", exc_info=True)


async def clan_leave_warn1(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V153: رهبر هشدار اول را پذیرفت → هشدار دوم و نهایی"""
    try:
        user = update.effective_user
        if update.callback_query:
            await update.callback_query.answer()
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan or member_info["role"] != "leader":
                await respond(update, ctx, "❌ این دکمه فقط برای رهبرِ قبیله است!", back_button("clan_menu"))
                return
            members = await clan_member_count(db, clan["id"])
            u = await get_user(db, user.id)
            text = (
                "💀 ━━━━━━━━━━━━━━━━ 💀\n"
                "        <b>هشدار دوم — نهایی!</b>\n"
                "💀 ━━━━━━━━━━━━━━━━ 💀\n\n"
                " این آخرین فرصت است، ای رهبر!\n\n"
                f"🏰 قبیله <b>{esc(clan['name'])}</b> [<code>{clan['id']}</code>] با <code>{members}</code> عضو\n"
                "اگر ادامه بدهی، «همین لحظه» این‌ها می‌شود:\n\n"
                "☠️ قبیله برای همیشه از دفتر قبایل پاک می‌شود\n"
                "👥 همهٔ اعضا خودکار بیرون می‌آیند و پیام می‌گیرند\n"
                f"🪙 جریمهٔ تو: <b><code>1M</code></b> طلا (حالا داری: <code>{u['gold'] or 0}</code>)\n"
                "📜 جنگ‌های فعال قبیله بی‌رأی تمام می‌شوند\n\n"
                "🗿 <b>هیچ راه برگشتی نیست!</b>")
            kb = KB([
                [IKB("💀 قبول می‌کنم — قبیله نابود شود", "clan_leave_w2", COLOR_RED),
                 IKB("❌ انصراف", "clan_leave_cancel", COLOR_GREEN)],
                [IKB("🔙", "clan_menu", COLOR_BLUE)],
            ])
            await respond(update, ctx, text, kb)
        finally:
            await db.close()
    except Exception as e:
        logger.error(f"clan_leave_warn1 error: {e}", exc_info=True)


async def clan_leave_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V153: انصراف از هر مرحلهٔ خروج رهبر"""
    try:
        user = update.effective_user
        if update.callback_query:
            await update.callback_query.answer("😌 تصمیم درست! قبیله زنده ماند.", show_alert=True)
        await respond(update, ctx,
            "😌 انصراف دادید! قبیله‌ات هنوز نفس می‌کشد — رهبری را ادامه بده.",
            back_button("clan_menu"))
    except Exception as e:
        logger.error(f"clan_leave_cancel error: {e}", exc_info=True)


async def _destroy_clan(db, ctx, clan, leader_id):
    """V153: نابودی کامل قبیله — اعضا خودکار خارج و پیام می‌گیرند؛ جریمهٔ 1M برای رهبر."""
    clan_id = clan["id"]
    # ۱) فهرست اعضا قبل از پاک شدن
    async with db.execute("SELECT user_id FROM clan_members WHERE clan_id = ?", (str(clan_id),)) as cur:
        member_ids = [r[0] for r in await cur.fetchall()]
    # ۲) جنگ‌های فعال بی‌رأی تمام می‌شوند
    try:
        await db.execute(
            "UPDATE clan_wars SET status = 'ended', ended_at = ? "
            "WHERE status = 'active' AND (attacker_clan = ? OR defender_clan = ?)",
            (_now().isoformat(), str(clan_id), str(clan_id)))
    except Exception:
        pass
    # ۳) جریمهٔ رهبر: 1M طلا (کلمپ به صفر — منفی ممنوع)
    u = await get_user(db, leader_id)
    if u:
        await update_user(db, leader_id, gold=max(0, (u["gold"] or 0) - CLAN_DESTROY_FINE))
    # ۴) رکورد قبیله + همهٔ عضویت‌ها پاک می‌شود
    await db.execute("DELETE FROM clan_members WHERE clan_id = ?", (str(clan_id),))
    await db.execute("DELETE FROM clans WHERE id = ?", (str(clan_id),))
    await db.commit()
    # ۵) سپات: رهبرِ بیرون‌آمده سطح ۶+ دوباره قفل می‌شود
    try:
        from db import get_player_level_safe
        from handlers.sepaat_law import _now as _sep_now
        _lvl = get_player_level_safe(u, leader_id) if u else None
        if _lvl is not None and _lvl >= 6:
            await db.execute(
                "INSERT INTO clan_citizenship_law (user_id, reached_level_6_at, status, notes) "
                "VALUES (?, ?, 'locked', 'clan_destroyed_by_leader') "
                "ON CONFLICT(user_id) DO UPDATE SET status = 'locked'",
                (leader_id, _sep_now().isoformat()))
            await db.commit()
    except Exception:
        pass
    # ۶) پیام به همهٔ اعضا + خودکار خروج
    clan_name = esc(clan.get("name") or "قبیله")
    for uid in member_ids:
        if uid == leader_id:
            continue
        try:
            await ctx.bot.send_message(
                uid,
                f"☠️ ━━━━━━━━━━━━━━━━ ☠️\n"
                f"        <b>قبیله نابود شد!</b>\n"
                f"☠️ ━━━━━━━━━━━━━━━━ ☠️\n\n"
                f"🏰 قبیله <b>{clan_name}</b> به‌طور کامل منحل شد\n"
                "(رهبر آن را ترک کرد و هر دو هشدار را پذیرفت 🗿)\n\n"
                "👥 تو خودکار از قبیله خارج شدی — عضویتت پاک است.\n"
                "💡 برای ادامهٔ بازی (سطح 6+) باید عضو قبیله‌ای دیگر شوی.",
                parse_mode="HTML")
        except Exception:
            pass
    try:
        await ctx.bot.send_message(
            leader_id,
            f"☠️ <b>قبیله {clan_name} برای همیشه نابود شد!</b>\n\n"
            f"🪙 جریمهٔ 50 برابری پرداخت شد: <code>1M</code> طلا\n"
            f"👥 {len(member_ids) - 1 if member_ids else 0} عضو خودکار بیرون آمدند و پیام گرفتند.\n\n"
            "🗿 دفتر قبایل صفحه‌ات را پاک کرد... آغاز دوباره، هنوز ممکن است.",
            parse_mode="HTML")
    except Exception:
        pass
    logger.warning(f"CLAN DESTROYED BY LEADER: clan={clan_id} leader={leader_id} members={len(member_ids)}")


async def clan_leave_warn2(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V153: رهبر هشدار دوم را هم پذیرفت → نابودی کامل قبیله"""
    try:
        user = update.effective_user
        if update.callback_query:
            await update.callback_query.answer()
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan or member_info["role"] != "leader":
                await respond(update, ctx, "❌ این دکمه فقط برای رهبرِ قبیله است!", back_button("clan_menu"))
                return
            clan_name = clan["name"]
            clan_id = clan["id"]
            await _destroy_clan(db, ctx, clan, user.id)
        finally:
            await db.close()
        await respond(update, ctx,
            f"☠️ قبیله <b>{esc(clan_name)}</b> [<code>{clan_id}</code>] نابود شد.\n"
            "🪙 جریمه: <code>1M</code> طلا — همهٔ اعضا باخبر شدند.",
            back_button("main_menu"))
    except Exception as e:
        logger.error(f"clan_leave_warn2 error: {e}", exc_info=True)


# ==================== V153: دیدن قبیله‌ها — ۳۰ قبیله در هر پیام (فرمان مالک) ====================

CLAN_BROWSE_PAGE = 30


async def clan_browse(update: Update, ctx: ContextTypes.DEFAULT_TYPE, page: int = 0):
    """لیست همهٔ قبایل ساخته‌شده — هر پیام 30 قبیله با آیدی عددی (قابل کپی) + اسم + تعداد اعضا.
    از پیام قانون سپات و از «عضویت در قبیله» باز می‌شود؛ هدف: عضویت راحت بدون گیج‌شدن."""
    try:
        user = update.effective_user
        if update.callback_query:
            await update.callback_query.answer()
        db = await get_db()
        try:
            async with db.execute("SELECT COUNT(*) FROM clans") as cur:
                total = (await cur.fetchone())[0]
            if total == 0:
                await respond(update, ctx,
                    "🏰 هنوز هیچ قبیله‌ای ساخته نشده!\n"
                    "اولین نفر باش: «🏗️ ساخت قبیله» را بزن.",
                    KB([[IKB("🏗️ ساخت قبیله", "clan_create", COLOR_GREEN)],
                        [IKB("🔙", "clan_menu", COLOR_BLUE)]]))
                return
            offset = max(0, page) * CLAN_BROWSE_PAGE
            async with db.execute(
                "SELECT c.id, c.name, c.tag, c.logo, c.level, "
                "(SELECT COUNT(*) FROM clan_members m WHERE m.clan_id = c.id) AS members "
                "FROM clans c ORDER BY members DESC, c.id LIMIT ? OFFSET ?",
                (CLAN_BROWSE_PAGE, offset)) as cur:
                rows = await cur.fetchall()
            if not rows:
                await respond(update, ctx, "❌ این صفحه خالی است!", back_button("clan_menu"))
                return
            lines = [
                "🏰 ━━━━━━━━━━━━━━━━ 🏰",
                f"   <b>قبایل امپراتوری</b> (صفحه {page + 1})",
                "━━━━━━━━━━━━━━━━━━",
                f"📊 کل قبایل: <code>{total}</code> — برای عضویت، آیدی قبیله را کپی کن و بزن:",
                "<code>/clan join آیدی_قبیله</code>",
                "",
            ]
            for cid, name, tag, logo, level, members in rows:
                lines.append(f"🆔 <code>{cid}</code>")
                lines.append(f"   🏰 {esc(name)} [{esc(tag or '')}] {logo or '🏰'} — 👥 <code>{members}</code> عضو — 📊 سطح {en_num(level)}")
                lines.append("")
            nav = []
            if page > 0:
                nav.append(IKB("◀️ قبلی", f"clan_browse_{page - 1}", COLOR_BLUE))
            if offset + CLAN_BROWSE_PAGE < total:
                nav.append(IKB("بعدی ▶️", f"clan_browse_{page + 1}", COLOR_BLUE))
            kb_rows = [nav] if nav else []
            kb_rows.append([IKB("🏗️ ساخت قبیله", "clan_create", COLOR_GREEN),
                            IKB("🔙", "clan_menu", COLOR_BLUE)])
            await respond(update, ctx, "\n".join(lines), KB(kb_rows))
        finally:
            await db.close()
    except Exception as e:
        logger.error(f"clan_browse error: {e}", exc_info=True)


async def clan_freebuy_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """آزادی قبیله: روشن/خاموش - اگه روشن باشد همه اعضا می‌توانند خرید و ارتقا کنند"""
    try:
        user = update.effective_user
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan:
                await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
                return
            if member_info["role"] != "leader":
                await respond(update, ctx, "❌ فقط رهبر می‌تواند آزادی قبیله را تغییر دهد!", back_button("clan_menu"))
                return
            new_val = 0 if clan.get("free_buy") else 1
            await db.execute("UPDATE clans SET free_buy = ? WHERE id = ?", (new_val, clan["id"]))
            await db.commit()
        finally:
            await db.close()
        state = "🏆 <b>آزاد</b> — همه اعضا می‌توانند از فروشگاه خرید و ساختمان‌ها را ارتقا دهند." if new_val \
            else "👑 <b>محافظت‌شده</b> — فقط رهبر و معاون می‌توانند خرید/ارتقا کنند."
        await respond(update, ctx,
            f"🥉 <b>آزادی قبیله: {'روشن' if new_val else 'خاموش'}</b>\n\n{state}",
            back_button("clan_menu"))
    except Exception as e:
        logger.error(f"clan_freebuy_cmd error: {e}", exc_info=True)


async def clan_id_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        db = await get_db()
        try:
            clan, _ = await get_user_clan(db, user.id)
        finally:
            await db.close()
        if not clan:
            await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
            return
        await respond(update, ctx,
            f"🆔 آیدی قبیله «{esc(clan['name'])}»:\n<code>{clan['id']}</code>\n\n"
            f"💬 دوستانت با <code>/clan join {clan['id']}</code> درخواست عضویت بفرستند!",
            back_button("clan_menu"))
    except Exception as e:
        logger.error(f"clan_id_cmd error: {e}", exc_info=True)


# ==================== جنگ قبیله‌ای ====================
async def clan_war_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        if update.callback_query:
            await update.callback_query.answer()
        user = update.effective_user
        db = await get_db()
        try:
            clan, _ = await get_user_clan(db, user.id)
            war = await get_active_war(db, clan["id"], bot=ctx.bot) if clan else None
            war_ename = None
            if war:
                war_ename = await get_clan_name(db, war["defender_clan"] if war["attacker_clan"] == clan["id"] else war["attacker_clan"])
        finally:
            await db.close()
        if not clan:
            await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
            return
        text = (
            "⚔️ <b>جنگ قبیله‌ای</b>\n\n"
            f"📝 <code>/clan war</code> آیدی — اعلام جنگ به قبیله حریف (رهبر/معاون)\n"
            f"📝 <code>/clan attack</code> — حمله (اختیاری: ریپلای روی پیام عضو حریف = حمله هدفمند)\n\n"
            f"⏱ مدت جنگ: {to_persian_num(WAR_DURATION_HOURS)} ساعت\n"
            f"⏰ هر حمله: {to_persian_num(ATTACK_DURATION_SEC)} ثانیه\n"
            f"🔄 فاصله حمله هر عضو: {to_persian_num(ATTACK_COOLDOWN_MIN)} دقیقه\n\n"
            f"💰 غارت از خزانه حریف در صورت موفقیت:\n"
            f"🪙 {to_persian_num(LOOT_BASE['gold'])} | 🌾 {to_persian_num(LOOT_BASE['wheat'])} | "
            f"🪨 {to_persian_num(LOOT_BASE['stone'])} | 🪵 {to_persian_num(LOOT_BASE['wood'])}\n"
            f"(مقادیر پایه سطح ۱ — پادگان حوروس شانس را بالا می‌برد، دیوار ست حریف غارت را کم می‌کند)\n\n"
            f"🛡️ اگر قبیله حریف سپر فعال داشته باشد، حمله ممکن نیست!\n"
            f"🌞 وقتی کل خزانه حریف تمام شود → <b>فتح کامل</b> خودکار!\n"
            f"🏆 امتیاز: موفق {to_persian_num(3)} | ناموفق {to_persian_num(1)} | MVP جایزه دارد"
        )
        if war:
            text = f"⚔️ <b>جنگ فعال با {esc(war_ename or '؟')}!</b>\n\n" + text
        await respond(update, ctx, text, back_button("clan_menu"))
    except Exception as e:
        logger.error(f"clan_war_menu error: {e}", exc_info=True)


async def clan_war_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """اعلام جنگ بین دقیقاً دو قبیله - ۲۴ ساعت"""
    try:
        user = update.effective_user
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan:
                await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
                return
            if member_info["role"] not in ("leader", "deputy"):
                await respond(update, ctx, "❌ فقط رهبر یا معاون می‌تواند جنگ اعلام کند!", back_button("clan_menu"))
                return
            if not ctx.args:
                await respond(update, ctx, "❌ آیدی قبیله حریف را بده:\n<code>/clan war آیدی۱۵رقمی</code>",
                              back_button("clan_menu"))
                return
            enemy_id = _fa2en(ctx.args[0]).strip()
            if enemy_id == clan["id"]:
                await respond(update, ctx, "❌ نمی‌توانی به قبیله خودت جنگ اعلام کنی!", back_button("clan_menu"))
                return
            enemy = await get_clan_by_id(db, enemy_id)
            if not enemy:
                await respond(update, ctx, "❌ قبیله حریف یافت نشد!", back_button("clan_menu"))
                return
            existing = await get_active_war(db, clan["id"], bot=ctx.bot)
            if existing:
                ename = await get_clan_name(db, existing["defender_clan"] if existing["attacker_clan"] == clan["id"] else existing["attacker_clan"])
                await respond(update, ctx,
                    f"❌ قبیله شما در حال حاضر در جنگ با {esc(ename)} است!\n"
                    f"هر قبیله فقط با یک حریف همزمان می‌جنگد.", back_button("clan_menu"))
                return
            enemy_war = await get_active_war(db, enemy_id, bot=ctx.bot)
            if enemy_war:
                await respond(update, ctx,
                    "❌ قبیله حریف در حال جنگ با قبیله دیگری است!\n"
                    "طبق قانون: جنگ فقط بین همان دو قبیله اعلام‌شده انجام می‌شود.", back_button("clan_menu"))
                return
            # اتحاد مانع جنگ است
            async with db.execute(
                "SELECT id FROM clan_alliances WHERE status = 'active' AND "
                "((clan_a = ? AND clan_b = ?) OR (clan_a = ? AND clan_b = ?))",
                (clan["id"], enemy_id, enemy_id, clan["id"])
            ) as cur:
                if await cur.fetchone():
                    await respond(update, ctx,
                        "🏆 شما با این قبیله پیمان اتحاد دارید!\nابتدا با /clan unally اتحاد را قطع کن.",
                        back_button("clan_menu"))
                    return
            # V139: سپر قبیله‌ای (فروشگاه اصلی → بخش قبیله‌ای) مانع اعلام جنگ است
            try:
                from db import clan_shield_until
                if await clan_shield_until(db, enemy_id):
                    await respond(update, ctx,
                        "🛡️ قبیلهٔ حریف «سپر قبیله‌ای» فعال دارد!\n"
                        "تا پایان اثر سپر (۲۴ ساعت) نمی‌توانی به این قبیله جنگ اعلام کنی.",
                        back_button("clan_menu"))
                    return
            except Exception as shield_e:
                logger.debug(f"clan shield check: {shield_e}")
            ends = _now() + timedelta(hours=WAR_DURATION_HOURS)
            await db.execute(
                "INSERT INTO clan_wars (attacker_clan, defender_clan, started_at, ends_at, status, score_a, score_b) "
                "VALUES (?, ?, ?, ?, 'active', 0, 0)",
                (clan["id"], enemy_id, _iso(_now()), _iso(ends))
            )
            await db.commit()
            ename = f"{enemy['name']} [{enemy['tag']}]"
            cname = f"{clan['name']} [{clan['tag']}]"
            ends_txt = to_persian_num(WAR_DURATION_HOURS)
        finally:
            await db.close()
        war_txt = (
            f"⚔️ <b>جنگ قبیله‌ای اعلام شد!</b> ⚔️\n\n"
            f"🏰 <b>{esc(cname)}</b> 🏆 در برابر 💀 <b>{esc(ename)}</b>\n\n"
            f"⏱ مدت: {ends_txt} ساعت\n"
            f"💬 اعضا با <code>/clan attack</code> حمله کنند!\n"
            f"🌞 اگه خزانه حریف کامل خالی شود → فتح کامل!"
        )
        await respond(update, ctx, war_txt, back_button("clan_menu"))
        await notify_clan_members(ctx.bot, clan["id"], war_txt, exclude=user.id)
        await notify_clan_members(ctx.bot, enemy_id, war_txt)
    except Exception as e:
        logger.error(f"clan_war_cmd error: {e}", exc_info=True)


async def _clan_attack_resolve(bot, chat_id, msg_id, user_id, clan_id, targeted_name=None):
    """حل نهایی حمله بعد از ۴۰ ثانیه - ویرایش همان پیام"""
    try:
        db = await get_db()
        try:
            clan = await get_clan_by_id(db, clan_id)
            if not clan:
                return
            war = await get_active_war(db, clan_id, bot=bot)
            if not war:
                text = "❌ جنگ تمام شده! حمله بی‌نتیجه بود."
                try:
                    await bot.edit_message_text(text, chat_id=chat_id, message_id=msg_id, parse_mode="HTML")
                except Exception:
                    pass
                return
            side = war_participant_side(war, clan_id)
            enemy_id = war["defender_clan"] if side == "attacker" else war["attacker_clan"]
            enemy = await get_clan_by_id(db, enemy_id)
            if not enemy:
                return
            # کولداون دوباره چک نشود (قبل از شروع چک شده) - شانس موفقیت
            chance = attack_success_chance(clan, enemy)
            success = random.random() < chance
            # نتیجه
            score_col = "score_a" if side == "attacker" else "score_b"
            gained = 3 if success else 1
            await db.execute(f"UPDATE clan_wars SET {score_col} = {score_col} + ? WHERE id = ?",
                             (gained, war["id"]))
            await db.execute(
                "UPDATE clan_members SET war_score = war_score + ?, war_attacks = war_attacks + 1 "
                "WHERE clan_id = ? AND user_id = ?", (gained, clan_id, user_id)
            )
            loot_line = ""
            if success:
                loot = loot_for(clan, enemy)
                taken_parts = []
                for k in TREASURY_FIELDS:
                    taken = await treasury_take(db, enemy, loot[k], k)
                    if taken > 0:
                        added = await treasury_add(db, clan, taken, k)
                        taken_parts.append(f"{RESOURCE_GLYPHS[k]} {to_persian_num(added)}")
                await add_clan_xp(db, clan, 150)
                await db.commit()
                loot_line = ("💰 <b>غارت موفق:</b> " + " | ".join(taken_parts)) if taken_parts \
                    else "💰 خزانه حریف خالی بود!"
                # فتح خودکار: اگر کل خزانه حریف صفر شد
                enemy2 = await get_clan_by_id(db, enemy_id)
                if enemy2 and all((enemy2.get(k) or 0) <= 0 for k in TREASURY_FIELDS):
                    await db.close()
                    db = None
                    await conquer_clan(bot, clan, enemy_id, war)
                    text = (
                        f"🌞 <b>فتح کامل!</b> 🌞\n\n"
                        f"🏰 قبیله <b>{esc(clan['name'])}</b> خزانه حریف را کامل تصرف کرد و قبیله حریف "
                        f"برای همیشه از تاریخ محو شد!\n\n"
                        f"⚔️ حمله {esc(targeted_name or 'دشمن')} آخرین ضربه بود!"
                    )
                    try:
                        await bot.edit_message_text(text, chat_id=chat_id, message_id=msg_id, parse_mode="HTML")
                    except Exception:
                        pass
                    return
            else:
                await db.commit()
            pct = int(chance * 100)
            if success:
                text = (
                    f"🏆 <b>حمله موفق بود!</b> 🏆\n\n"
                    f"⚔️ جنگجویان قبیله «{esc(clan['name'])}» از خزانه حریف غارت کردند:\n"
                    f"{loot_line}\n\n"
                    f"💬 امتیاز: +{to_persian_num(gained)} (شانس این حمله {to_persian_num(pct)}٪)"
                )
            else:
                text = (
                    f"💀 <b>حمله شکست خورد!</b>\n\n"
                    f"🛡️ مدافعان قبیله حریف ایستادگی کردند!\n"
                    f"💬 امتیاز شرکت در جنگ: +{to_persian_num(gained)} (شانس این حمله {to_persian_num(pct)}٪)"
                )
        finally:
            if db:
                await db.close()
        try:
            await bot.edit_message_text(text, chat_id=chat_id, message_id=msg_id, parse_mode="HTML")
        except Exception:
            pass
    except Exception as e:
        logger.error(f"_clan_attack_resolve error: {e}", exc_info=True)


async def clan_attack_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """حمله قبیله‌ای - ۴۰ ثانیه طول می‌کشد، هر عضو هر ۳۰ دقیقه"""
    try:
        user = update.effective_user
        chat = update.effective_chat
        db = await get_db()
        try:
            clan, _ = await get_user_clan(db, user.id)
            if not clan:
                await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("main_menu"))
                return
            war = await get_active_war(db, clan["id"], bot=ctx.bot)
            if not war:
                await respond(update, ctx,
                    "❌ جنگ فعالی ندارید!\nرهبر/معاون باید با <code>/clan war آیدی</code> جنگ اعلام کند.",
                    back_button("clan_menu"))
                return
            async with db.execute("SELECT last_attack FROM clan_members WHERE clan_id = ? AND user_id = ?",
                                  (clan["id"], user.id)) as cur:
                mrow = await cur.fetchone()
            if mrow and mrow[0]:
                try:
                    last = datetime.fromisoformat(mrow[0])
                    mins = ( _now() - last).total_seconds() / 60
                    if mins < ATTACK_COOLDOWN_MIN:
                        remain = int(ATTACK_COOLDOWN_MIN - mins) + 1
                        await respond(update, ctx,
                            f"🔄 هنوز زود است! {to_persian_num(remain)} دقیقه دیگر می‌توانی حمله کنی.",
                            back_button("clan_menu"))
                        return
                except Exception:
                    pass
            side = war_participant_side(war, clan["id"])
            enemy_id = war["defender_clan"] if side == "attacker" else war["attacker_clan"]
            enemy = await get_clan_by_id(db, enemy_id)
            if not enemy:
                await respond(update, ctx, "❌ قبیله حریف یافت نشد!", back_button("clan_menu"))
                return
            if is_shielded(enemy):
                await respond(update, ctx,
                    "🛡️ <b>سپر قبیله حریف فعال است!</b>\nهیچ‌کس نمی‌تواند به قبیله‌ای که سپر دارد حمله کند.",
                    back_button("clan_menu"))
                return
            # حمله هدفمند با ریپلای روی عضو حریف
            targeted_name = None
            msg = update.message
            if msg and msg.reply_to_message:
                rt = msg.reply_to_message.from_user
                if rt and not rt.is_bot:
                    async with db.execute("SELECT clan_id FROM clan_members WHERE user_id = ?", (rt.id,)) as cur:
                        trow = await cur.fetchone()
                    if trow and trow[0] == enemy_id:
                        targeted_name = rt.first_name
            await db.execute("UPDATE clan_members SET last_attack = ? WHERE clan_id = ? AND user_id = ?",
                             (_iso(_now()), clan["id"], user.id))
            await db.commit()
            ename = f"{enemy['name']} [{enemy['tag']}]"
        finally:
            await db.close()
        target_line = f"\n⚔️ حمله هدفمند روی {esc(targeted_name)}!" if targeted_name else ""
        sent = await respond(update, ctx,
            f"⚔️ <b>حمله قبیله‌ای آغاز شد!</b>\n\n"
            f"🏰 قبیله «{esc(clan['name'])}» به «{esc(ename)}» یورش برد!{target_line}\n\n"
            f"⏰ نتیجه تا {to_persian_num(ATTACK_DURATION_SEC)} ثانیه دیگر همین‌جا اعلام می‌شود...",
            None)
        if sent and getattr(sent, "message_id", None):
            asyncio.create_task(_clan_attack_resolve(
                ctx.bot, chat.id, sent.message_id, user.id, clan["id"], targeted_name))
    except Exception as e:
        logger.error(f"clan_attack_cmd error: {e}", exc_info=True)


# ==================== فروشگاه قبیله ====================
def _can_buy(clan, member_info):
    """اجازه خرید/ارتقا: رهبر و معاون همیشه؛ بقیه فقط با «آزادی قبیله»"""
    return (member_info and member_info.get("role") in ("leader", "deputy")) or bool(clan.get("free_buy"))


async def clan_shop(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        if update.callback_query:
            await update.callback_query.answer()
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            u = await get_user(db, user.id)
            # V140: قیمت‌های واقعی (با تخفیف ادمین اگر باشد) از جدول prices
            prices = {}
            try:
                from db import get_price_with_discount
                for k, spec in CLAN_STORE.items():
                    p, d = await get_price_with_discount(db, k)
                    prices[k] = (p if p else spec["price"], d)
            except Exception:
                for k, spec in CLAN_STORE.items():
                    prices[k] = (spec["price"], 0)
        finally:
            await db.close()
        if not clan:
            await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
            return

        def _p(k):
            return to_persian_num(prices[k][0])

        rows = [
            [IKB(f"🛡️ سپر قبیله‌ای ۲۴س — 🪙{_p('clan_shield')}", "clan_buy_clan_shield", COLOR_GREEN)],
            [IKB(f"⚙️ دستگاه تولید طلا I — 🪙{_p('gold_machine_1')}", "clan_buy_gold_machine_1", COLOR_GREEN)],
            [IKB(f"⚙️ دستگاه تولید طلا II — 🪙{_p('gold_machine_2')}", "clan_buy_gold_machine_2", COLOR_GREEN)],
            [IKB(f"⚙️ دستگاه تولید طلا XI — 🪙{_p('gold_machine_xi')}", "clan_buy_gold_machine_xi", COLOR_GREEN)],
            [IKB(f"🎭 ماسک ناشناس ۱۲س — 🪙{_p('anonymous')}", "clan_buy_anonymous", COLOR_GREEN)],
            [IKB(f"🌟 جوهر مقدس (مصرفی) — 🪙{_p('announce')}", "clan_buy_announce", COLOR_GREEN)],
            [IKB(f"⚔️ تجهیزات نظامی ۲h — 🪙{to_persian_num(CLAN_SHOP['military']['price_gold'])} (خزانه)", "clan_buy_military", COLOR_YELLOW)],
            [IKB(f"🔥 روغن جنگی ۱h — 🪙{to_persian_num(CLAN_SHOP['potion']['price_gold'])} (خزانه)", "clan_buy_potion", COLOR_YELLOW)],
            [IKB("🔙", "clan_menu", COLOR_BLUE)],
        ]
        my_gold = u["gold"] if u else 0
        text = (
            f"🛒 <b>فروشگاه قبیله {esc(clan['name'])}</b>\n\n"
            f"💰 خزانهٔ قبیله: 🪙 {to_persian_num(clan['gold'] or 0)}\n"
            f"👤 طلای شخصی شما: 🪙 {to_persian_num(my_gold)}\n\n"
            "━━━━━━━━━━━━━━━\n"
            "🎁 <b>بخش شخصی</b> — با طلای خودت می‌خری، اثرش مستقیم به نفع قبیله است:\n\n"
            f"🛡️ <b>سپر قبیله‌ای</b> — {_p('clan_shield')} 🪙\n"
            f"   {CLAN_STORE['clan_shield']['desc']}\n\n"
            f"⚙️ <b>دستگاه تولید طلا I</b> — {_p('gold_machine_1')} 🪙\n"
            f"   {CLAN_STORE['gold_machine_1']['desc']}\n\n"
            f"⚙️ <b>دستگاه تولید طلا II</b> — {_p('gold_machine_2')} 🪙\n"
            f"   {CLAN_STORE['gold_machine_2']['desc']}\n\n"
            f"⚙️ <b>دستگاه تولید طلا XI</b> — {_p('gold_machine_xi')} 🪙\n"
            f"   {CLAN_STORE['gold_machine_xi']['desc']}\n\n"
            f"🎭 <b>ماسک ناشناس</b> — {_p('anonymous')} 🪙\n"
            f"   {CLAN_STORE['anonymous']['desc']}\n\n"
            f"🌟 <b>جوهر مقدس</b> — {_p('announce')} 🪙\n"
            f"   {CLAN_STORE['announce']['desc']}\n\n"
            "━━━━━━━━━━━━━━━\n"
            "🏛️ <b>بخش خزانه‌ای</b> — هزینه از خزانهٔ قبیله کم می‌شود "
            f"({'همه اعضا — آزادی قبیله روشن است' if clan.get('free_buy') else 'فقط رهبر و معاون'}):\n\n"
            f"⚔️ <b>تجهیزات نظامی</b> — {to_persian_num(CLAN_SHOP['military']['price_gold'])} 🪙\n"
            f"   {CLAN_SHOP['military']['desc']}\n\n"
            f"🔥 <b>روغن جنگی</b> — {to_persian_num(CLAN_SHOP['potion']['price_gold'])} 🪙\n"
            f"   {CLAN_SHOP['potion']['desc']}\n"
        )
        await respond(update, ctx, text, KB(rows))
    except Exception as e:
        logger.error(f"clan_shop error: {e}", exc_info=True)


async def _clan_store_buy(q, user, clan, kind, price):
    """V140: خرید شخصی از فروشگاه قبیله — طلا از کیفِ خریدار، اثر مستقیم به نفع قبیله.
    برمی‌گرداند: (confirm_text, notify_text) یا None اگر خرید لغو شده باشد (پیام داده شده)"""
    db = await get_db()
    try:
        spec = CLAN_STORE[kind]
        now = _now()
        now_iso = _iso(now)
        u = await get_user(db, user.id)
        if not u or u["gold"] < price:
            await q.answer(f"🪙 طلای شخصی‌ات کافی نیست! نیاز: {to_persian_num(price)}",
                           show_alert=True)
            return None
        # اعتبارسنجی «قبل از» پرداخت
        if kind == "clan_shield":
            from db import clan_shield_until
            if await clan_shield_until(db, clan["id"]):
                await q.answer("🛡️ قبیله‌تان همین الان سپر فعال دارد! اول صبر کن تمام شود.",
                               show_alert=True)
                return None
        elif kind in CLAN_GOLD_MACHINES:
            async with db.execute(
                "SELECT 1 FROM clan_gold_machines WHERE clan_id = ? AND machine_key = ? "
                "AND is_active = 1 AND expires_at > ?",
                (str(clan["id"]), kind, now_iso)) as cur:
                if await cur.fetchone():
                    await q.answer("⚙️ قبیله‌تان همین دستگاه را فعال دارد! (از هر نوع ۱ دستگاه همزمان)",
                                   show_alert=True)
                    return None
        # پرداخت — TOCTOU-safe: دوباره خواندن + floor (درس V124)
        u = await get_user(db, user.id)
        await update_user(db, user.id, gold=max(0, u["gold"] - price))
        until_txt = ""
        if kind == "clan_shield":
            from db import activate_clan_shield
            until = await activate_clan_shield(db, clan["id"], user.id, 24)
            # همگام با سیستم قدیمی سپر (is_shielded در موتور جنگ)
            await db.execute("UPDATE clans SET shield_until = ? WHERE id = ?",
                             (until, str(clan["id"])))
            await db.commit()
            from utils.helpers import fa_datetime
            until_txt = f"\n⏳ فعال تا: {fa_datetime(until)}"  # V196: شمسی
            notify = "🛡️ سپر قبیله‌ای ۲۴ ساعته فعال شد — اعلام جنگ و غارت علیه قبیله ممنوع!"
        elif kind in CLAN_GOLD_MACHINES:
            m = CLAN_GOLD_MACHINES[kind]
            expires = (now + timedelta(days=m["days"])).isoformat()
            await db.execute(
                "INSERT INTO clan_gold_machines (clan_id, owner_id, machine_key, rate_per_min, "
                "expires_at, is_active, created_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
                (str(clan["id"]), user.id, kind, m["rate"], expires, now_iso))
            await db.commit()
            until_txt = (f"\n⏳ {to_persian_num(m['days'])} روز — از همین لحظه هر دقیقه "
                         f"{to_persian_num(m['rate'])} طلا داخل خزانه می‌ریزد")
            notify = (f"⚙️ {spec['name']} روشن شد — هر دقیقه {to_persian_num(m['rate'])} "
                      f"طلا به خزانهٔ قبیله اضافه می‌شود!")
        else:
            # ماسک ناشناس (۱۲ ساعته) / جوهر مقدس (مصرفی) — همان جدول قبل تا
            # سیستم پیام ناشناس/اعلامیه مقدس حکومت بدون تغییر کار کند
            expires = (now + timedelta(hours=12)).isoformat() if kind == "anonymous" else None
            await db.execute(
                "INSERT INTO clan_shop_purchases (clan_id, user_id, item_key, price_paid, "
                "purchased_at, expires_at, is_active) VALUES (?, ?, ?, ?, ?, ?, 1)",
                (str(clan["id"]), user.id, kind, price, now_iso, expires))
            await db.commit()
            notify = spec["desc"]
        confirm = (f"✅ <b>{esc(spec['name'])} خریداری شد!</b>\n\n"
                   f"{esc(spec['desc'])}\n"
                   f"🪙 {to_persian_num(price)} طلا از کیف شخصی‌ات کم شد\n"
                   f"{until_txt}\n"
                   f"🏛️ اثر مستقیم: قبیلهٔ «{esc(clan['name'])} [{esc(clan['tag'])}]»")
        return confirm, notify
    finally:
        await db.close()


async def clan_shop_buy(update: Update, ctx: ContextTypes.DEFAULT_TYPE, kind: str):
    try:
        q = update.callback_query
        await q.answer()
        user = update.effective_user
        # V140: دکمه‌های قدیمی «سپر خزانه‌ای» به سپر جدید هدایت می‌شوند
        if kind == "shield":
            kind = "clan_shield"
        # ─── بخش شخصی (سپر قبیله‌ای، دستگاه‌های طلا، ماسک، جوهر) ───
        if kind in CLAN_STORE:
            db = await get_db()
            try:
                clan, member_info = await get_user_clan(db, user.id)
                if not clan:
                    await q.answer("شما قبیله ندارید!", show_alert=True)
                    return
                # قیمت واقعی (با تخفیف ادمین اگر باشد)
                spec = CLAN_STORE[kind]
                try:
                    from db import get_price_with_discount
                    price, discount = await get_price_with_discount(db, kind)
                    if not price:
                        price, discount = spec["price"], 0
                except Exception:
                    price, discount = spec["price"], 0
            finally:
                await db.close()
            res = await _clan_store_buy(q, user, clan, kind, price)
            if res is None:
                return
            confirm, notify = res
            gname = f"{clan['name']} [{clan['tag']}]"
            await respond(update, ctx, confirm, back_button("clan_menu"))
            if kind == "clan_shield" or kind in CLAN_GOLD_MACHINES:
                await notify_clan_members(ctx.bot, clan["id"],
                    f"🛒 <b>{esc(spec['name'])}</b> توسط {esc(user.first_name or 'عضو')} "
                    f"برای قبیله «{esc(gname)}» خریداری شد!\n{notify}", exclude=user.id)
            return
        # ─── بخش خزانه‌ای (تجهیزات نظامی / روغن جنگی) — همان سیستم قبلی ───
        item = CLAN_SHOP.get(kind)
        if not item:
            return
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan:
                await q.answer("شما قبیله ندارید!", show_alert=True)
                return
            if not _can_buy(clan, member_info):
                await q.answer("فقط رهبر و معاون می‌توانند خرید کنند! (رهبر می‌تواند «آزادی قبیله» را روشن کند)",
                               show_alert=True)
                return
            if (clan["gold"] or 0) < item["price_gold"]:
                await q.answer(f"🪙 طلا خزانه کافی نیست! موجودی: {to_persian_num(clan['gold'] or 0)}",
                               show_alert=True)
                return
            now = _now()
            col = "buff_military_until" if kind == "military" else "buff_potion_until"
            base = clan.get(col) and datetime.fromisoformat(clan[col])
            start = max(base, now) if base and base > now else now
            until = start + timedelta(hours=item["hours"])
            await db.execute(f"UPDATE clans SET {col} = ?, gold = gold - ? WHERE id = ?",
                             (_iso(until), item["price_gold"], clan["id"]))
            await db.commit()
            gname = f"{clan['name']} [{clan['tag']}]"
            price = item["price_gold"]
            iname = item["name"]
            desc = item["desc"]
        finally:
            await db.close()
        await respond(update, ctx,
            f"✅ <b>{esc(iname)} خریداری شد!</b>\n\n{desc}\n🪙 {to_persian_num(price)} طلا از خزانه کم شد.\n"
            f"⏳ فعال تا ساعت {to_persian_num(until.strftime('%H:%M'))}", back_button("clan_menu"))
        await notify_clan_members(ctx.bot, clan["id"],
            f"🛒 <b>{esc(iname)}</b> برای قبیله «{esc(gname)}» خریداری شد!\n{desc}", exclude=user.id)
    except Exception as e:
        logger.error(f"clan_shop_buy error: {e}", exc_info=True)


# ==================== ساختمان‌های قبیله ====================
def building_cost(kind, target_level):
    b = CLAN_BUILDINGS[kind]
    return b["base_gold"] * target_level, b["base_res"], b["base_res_amt"] * target_level


async def clan_buildings(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        if update.callback_query:
            await update.callback_query.answer()
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
        finally:
            await db.close()
        if not clan:
            await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
            return
        lvl = clan.get("level") or 1
        rows = []
        text = f"🏗️ <b>ساختمان‌های قبیله {esc(clan['name'])}</b>\n\n"
        for kind, b in CLAN_BUILDINGS.items():
            cur_lvl = clan.get(f"{kind}_level") or 0
            if cur_lvl >= MAX_BUILDING_LEVEL:
                text += f"{b['glyph']} <b>{b['name']}</b>: سطح {to_persian_num(cur_lvl)} (MAX)\n   {b['desc']}\n\n"
                continue
            target = cur_lvl + 1
            cg, cres, cram = building_cost(kind, target)
            need_clan_lvl = target
            ok_clan = lvl >= need_clan_lvl
            afford = (clan["gold"] or 0) >= cg and (clan[cres] or 0) >= cram
            text += (
                f"{b['glyph']} <b>{b['name']}</b>: سطح {to_persian_num(cur_lvl)}\n"
                f"   {b['desc']}\n"
                f"   🏆 ارتقا به {to_persian_num(target)}: 🪙{to_persian_num(cg)} + {RESOURCE_GLYPHS[cres]}{to_persian_num(cram)}"
                f" | نیاز به سطح قبیله {to_persian_num(need_clan_lvl)}"
                f"{'' if ok_clan else ' 🔒 سطح قبیله کم است!'}\n\n"
            )
            rows.append([IKB(
                f"{b['glyph']} ارتقای {b['name']} ← {to_persian_num(target)}",
                f"clan_up_{kind}",
                COLOR_GREEN if (ok_clan and afford) else None)])
        rows.append([IKB("🔙", "clan_menu", COLOR_BLUE)])
        text += f"💰 خزانه: {fmt_treasury(clan)}\n🥉 ارتقا از خزانه قبیله پرداخت می‌شود — {'همه اعضا' if clan.get('free_buy') else 'فقط رهبر/معاون'}"
        await respond(update, ctx, text, KB(rows))
    except Exception as e:
        logger.error(f"clan_buildings error: {e}", exc_info=True)


async def clan_upgrade(update: Update, ctx: ContextTypes.DEFAULT_TYPE, kind: str):
    try:
        q = update.callback_query
        await q.answer()
        user = update.effective_user
        if kind not in CLAN_BUILDINGS:
            return
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan:
                await q.answer("شما قبیله ندارید!", show_alert=True)
                return
            if not _can_buy(clan, member_info):
                await q.answer("فقط رهبر و معاون می‌توانند ارتقا دهند! (رهبر می‌تواند «آزادی قبیله» را روشن کند)",
                               show_alert=True)
                return
            b = CLAN_BUILDINGS[kind]
            cur_lvl = clan.get(f"{kind}_level") or 0
            if cur_lvl >= MAX_BUILDING_LEVEL:
                await q.answer("حداکثر سطح رسیده!", show_alert=True)
                return
            target = cur_lvl + 1
            if (clan.get("level") or 1) < target:
                await q.answer(f"ابتدا قبیله باید سطح {to_persian_num(target)} شود!", show_alert=True)
                return
            cg, cres, cram = building_cost(kind, target)
            if (clan["gold"] or 0) < cg or (clan[cres] or 0) < cram:
                await q.answer(
                    f"منابع خزانه کافی نیست!\nنیاز: 🪙{to_persian_num(cg)} + {RESOURCE_GLYPHS[cres]}{to_persian_num(cram)}",
                    show_alert=True)
                return
            await db.execute(
                f"UPDATE clans SET {kind}_level = ?, gold = gold - ?, {cres} = {cres} - ? WHERE id = ?",
                (target, cg, cram, clan["id"])
            )
            clan[f"{kind}_level"] = target
            await add_clan_xp(db, clan, max(50, cg // 1000))
            await db.commit()
            new_lvl_target = target
        finally:
            await db.close()
        await respond(update, ctx,
            f"🏆 <b>{b['name']} به سطح {to_persian_num(new_lvl_target)} ارتقا یافت!</b>\n\n{b['desc']}",
            back_button("clan_buildings"))
        await notify_clan_members(ctx.bot, clan["id"],
            f"🏗️ ساختمان «{b['name']}» قبیله «{esc(clan['name'])}» به سطح {to_persian_num(new_lvl_target)} رسید!",
            exclude=user.id)
    except Exception as e:
        logger.error(f"clan_upgrade error: {e}", exc_info=True)


# ==================== اتحاد و انتقال منابع ====================
async def clan_ally_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """پیشنهاد اتحاد دو قبیله - با تأیید رهبر قبیله مقصد"""
    try:
        user = update.effective_user
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan:
                await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
                return
            if member_info["role"] != "leader":
                await respond(update, ctx, "❌ فقط رهبر می‌تواند اتحاد پیشنهاد دهد!", back_button("clan_menu"))
                return
            if not ctx.args:
                await respond(update, ctx, "❌ آیدی قبیله را بده:\n<code>/clan ally آیدی۱۵رقمی</code>",
                              back_button("clan_menu"))
                return
            target_id = _fa2en(ctx.args[0]).strip()
            if target_id == clan["id"]:
                await respond(update, ctx, "❌ خودت که قبیله خودتی!", back_button("clan_menu"))
                return
            target = await get_clan_by_id(db, target_id)
            if not target:
                await respond(update, ctx, "❌ قبیله مقصد یافت نشد!", back_button("clan_menu"))
                return
            async with db.execute(
                "SELECT id, status FROM clan_alliances WHERE (clan_a = ? AND clan_b = ?) OR (clan_a = ? AND clan_b = ?)",
                (clan["id"], target_id, target_id, clan["id"])
            ) as cur:
                arow = await cur.fetchone()
            if arow and arow[1] == "active":
                await respond(update, ctx, "🏆 شما قبلاً با این قبیله متحد هستید!", back_button("clan_menu"))
                return
            if arow and arow[1] == "pending":
                await respond(update, ctx, "⏳ پیشنهاد اتحاد قبلاً فرستاده شده! منتظر تأیید رهبر حریف باش.",
                              back_button("clan_menu"))
                return
            # اگه جنگ فعال بین دو قبیله است، اتحاد ممنوع
            w1 = await get_active_war(db, clan["id"], bot=ctx.bot)
            w2 = await get_active_war(db, target_id, bot=ctx.bot)
            if w1 and {w1["attacker_clan"], w1["defender_clan"]} == {clan["id"], target_id}:
                await respond(update, ctx, "⚔️ شما در حال جنگ با این قبیله هستید! اول جنگ را تمام کن.",
                              back_button("clan_menu"))
                return
            await db.execute(
                "INSERT INTO clan_alliances (clan_a, clan_b, status, created_at) VALUES (?, ?, 'pending', ?)",
                (clan["id"], target_id, _iso(_now()))
            )
            aid = arow[0] if arow else 0
            await db.commit()
            tname = f"{target['name']} [{target['tag']}]"
            tleader = target["leader_id"]
        finally:
            await db.close()
        ttext = (
            f"🏆 <b>پیشنهاد اتحاد!</b>\n\n"
            f"قبیله «{esc(clan['name'])} [{clan['tag']}]» پیشنهاد اتحاد به قبیله شما داده است.\n\n"
            f"با اتحاد: دو قبیله به هم کمک می‌کنند و رهبرها می‌توانند با /clan addt منابع جابه‌جا کنند."
        )
        try:
            await ctx.bot.send_message(tleader, ttext, parse_mode="HTML",
                                       reply_markup=clan_confirm_kb("ally", aid))
        except Exception:
            pass
        await respond(update, ctx,
            f"🏆 <b>پیشنهاد اتحاد به {esc(tname)} فرستاد شد!</b>\nمنتظر تأیید رهبر آن قبیله باش.",
            back_button("clan_menu"))
    except Exception as e:
        logger.error(f"clan_ally_cmd error: {e}", exc_info=True)


async def clan_unally_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan:
                await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
                return
            if member_info["role"] != "leader":
                await respond(update, ctx, "❌ فقط رهبر می‌تواند اتحاد را قطع کند!", back_button("clan_menu"))
                return
            async with db.execute(
                "SELECT id, clan_a, clan_b FROM clan_alliances WHERE status = 'active' AND (clan_a = ? OR clan_b = ?)",
                (clan["id"], clan["id"])
            ) as cur:
                arow = await cur.fetchone()
            if not arow:
                await respond(update, ctx, "❌ اتحاد فعالی ندارید!", back_button("clan_menu"))
                return
            other = arow[2] if arow[1] == clan["id"] else arow[1]
            await db.execute("DELETE FROM clan_alliances WHERE id = ?", (arow[0],))
            await db.commit()
            oname = await get_clan_name(db, other)
            oclan = await get_clan_by_id(db, other)
            other_leader = oclan["leader_id"] if oclan else None
        finally:
            await db.close()
        await respond(update, ctx, f"💎💎💎 اتحاد با {esc(oname)} قطع شد!", back_button("clan_menu"))
        if other_leader:
            try:
                await ctx.bot.send_message(other_leader,
                    f"💎💎💎 قبیله «{esc(clan['name'])}» اتحاد را قطع کرد!", parse_mode="HTML")
            except Exception:
                pass
    except Exception as e:
        logger.error(f"clan_unally_cmd error: {e}", exc_info=True)


async def clan_addt_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """انتقال منابع از خزانه به قبیله متحد - با تأییدیه رهبر متحد (عین چت اصلی)"""
    try:
        user = update.effective_user
        db = await get_db()
        try:
            clan, member_info = await get_user_clan(db, user.id)
            if not clan:
                await respond(update, ctx, "❌ شما قبیله ندارید!", back_button("clan_menu"))
                return
            if member_info["role"] != "leader":
                await respond(update, ctx, "❌ فقط رهبر می‌تواند از خزانه به متحد انتقال بدهد!", back_button("clan_menu"))
                return
            if len(ctx.args) < 3:
                await respond(update, ctx,
                    "🏆 <b>انتقال به متحد</b>\n\n<code>/clan addt آیدی متحد منبع مقدار</code>\n"
                    f"💡 مثال: <code>/clan addt 125646596215362 طلا 5000</code>",
                    back_button("clan_menu"))
                return
            target_id = _fa2en(ctx.args[0]).strip()
            resource = PERSIAN_RESOURCE_NAMES.get(ctx.args[1].strip().lower())
            amount = _parse_amount(ctx.args[2])
            if not resource or not amount or amount <= 0:
                await respond(update, ctx, "❌ منبع یا مقدار نامعتبر است!", back_button("clan_menu"))
                return
            target = await get_clan_by_id(db, target_id)
            if not target:
                await respond(update, ctx, "❌ قبیله متحد یافت نشد!", back_button("clan_menu"))
                return
            async with db.execute(
                "SELECT id FROM clan_alliances WHERE status = 'active' AND "
                "((clan_a = ? AND clan_b = ?) OR (clan_a = ? AND clan_b = ?))",
                (clan["id"], target_id, target_id, clan["id"])
            ) as cur:
                if not await cur.fetchone():
                    await respond(update, ctx, "❌ شما با این قبیله متحد نیستید!", back_button("clan_menu"))
                    return
            if (clan[resource] or 0) < amount:
                await respond(update, ctx,
                    f"❌ خزانه {to_persian_num(amount)} {RESOURCE_NAMES[resource]} ندارد!",
                    back_button("clan_menu"))
                return
            # رزرو منابع تا لحظه تأیید (برداشت فوری از خزانه فرستنده)
            await treasury_take(db, clan, amount, resource)
            await db.execute(
                "INSERT INTO clan_transfers (from_clan, to_clan, resource, amount, requested_by, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                (clan["id"], target_id, resource, amount, user.id, _iso(_now()))
            )
            async with db.execute(
                "SELECT id FROM clan_transfers WHERE from_clan = ? AND to_clan = ? AND status = 'pending' "
                "ORDER BY id DESC LIMIT 1", (clan["id"], target_id)
            ) as cur:
                trow = await cur.fetchone()
            tid = trow[0] if trow else 0
            await db.commit()
            tleader = target["leader_id"]
            tname = f"{target['name']} [{target['tag']}]"
            cname = f"{clan['name']} [{clan['tag']}]"
        finally:
            await db.close()
        ttext = (
            f"🏆 <b>انتقال منابع از قبیله متحد</b>\n\n"
            f"قبیله «{esc(cname)}» می‌خواهد {to_persian_num(amount)} {RESOURCE_NAMES[resource]} "
            f"{RESOURCE_GLYPHS[resource]} به خزانه قبیله شما بفرستد.\n\nتأیید می‌کنید؟"
        )
        try:
            await ctx.bot.send_message(tleader, ttext, parse_mode="HTML",
                                       reply_markup=clan_confirm_kb("tr", tid))
        except Exception:
            pass
        await respond(update, ctx,
            f"🏆 درخواست انتقال {to_persian_num(amount)} {RESOURCE_NAMES[resource]} به «{esc(tname)}» "
            f"ثبت شد و منابع رزرو شدند.\nمنتظر تأیید رهبر متحد باش.", back_button("clan_menu"))
    except Exception as e:
        logger.error(f"clan_addt_cmd error: {e}", exc_info=True)


async def clan_confirm(update: Update, ctx: ContextTypes.DEFAULT_TYPE, kind: str, obj_id: int, accept: bool):
    """پردازش تأیید/رد: اتحاد (ally) و انتقال منابع (tr)"""
    try:
        q = update.callback_query
        await q.answer()
        user = update.effective_user
        db = await get_db()
        try:
            if kind == "ally":
                async with db.execute("SELECT * FROM clan_alliances WHERE id = ? AND status = 'pending'",
                                      (obj_id,)) as cur:
                    arow = await cur.fetchone()
                if not arow:
                    await q.answer("این پیشنهاد دیگر معتبر نیست!", show_alert=True)
                    return
                # فقط رهبر قبیله مقصد
                target_clan = await get_clan_by_id(db, arow[2])
                if not target_clan or target_clan["leader_id"] != user.id:
                    await q.answer("فقط رهبر قبیله مقصد می‌تواند تأیید کند!", show_alert=True)
                    return
                if accept:
                    await db.execute("UPDATE clan_alliances SET status = 'active' WHERE id = ?", (obj_id,))
                    await db.commit()
                    src = await get_clan_by_id(db, arow[1])
                    aname = f"{src['name']} [{src['tag']}]"
                    bname = f"{target_clan['name']} [{target_clan['tag']}]"
                else:
                    await db.execute("DELETE FROM clan_alliances WHERE id = ?", (obj_id,))
                    await db.commit()
                    src = await get_clan_by_id(db, arow[1])
                    aname = f"{src['name']} [{src['tag']}]" if src else "؟"
                    bname = ""
            elif kind == "tr":
                async with db.execute("SELECT * FROM clan_transfers WHERE id = ? AND status = 'pending'",
                                      (obj_id,)) as cur:
                    trow = await cur.fetchone()
                if not trow:
                    await q.answer("این انتقال دیگر معتبر نیست!", show_alert=True)
                    return
                dest = await get_clan_by_id(db, trow[2])
                if not dest or dest["leader_id"] != user.id:
                    await q.answer("فقط رهبر قبیله مقصد می‌تواند تأیید کند!", show_alert=True)
                    return
                src = await get_clan_by_id(db, trow[1])
                if accept:
                    # منابع قبلاً از فرستنده رزرو شده - حالا به مقصد برسد
                    got = await treasury_add(db, dest, trow[4], trow[3])
                    back_to = trow[5]
                    rejected = trow[4] - got
                    if rejected > 0 and src:
                        # مابقی ظرفیت پر به فرستنده برگردد
                        await treasury_add(db, src, rejected, trow[3])
                    await db.execute("UPDATE clan_transfers SET status = 'done' WHERE id = ?", (obj_id,))
                    await db.commit()
                    aname = f"{src['name']} [{src['tag']}]" if src else "؟"
                    bname = f"{dest['name']} [{dest['tag']}]"
                    amount, resource = trow[4], trow[3]
                else:
                    # برگرداندن منابع رزرو شده به فرستنده
                    if src:
                        await treasury_add(db, src, trow[4], trow[3])
                    await db.execute("UPDATE clan_transfers SET status = 'rejected' WHERE id = ?", (obj_id,))
                    await db.commit()
                    aname = f"{src['name']} [{src['tag']}]" if src else "؟"
                    bname = ""
                    amount, resource = trow[4], trow[3]
            else:
                return
        finally:
            await db.close()
        if kind == "ally":
            if accept:
                await respond(update, ctx, f"🏆 <b>اتحاد میان {esc(aname)} و {esc(bname)} برقرار شد!</b>",
                              back_button("clan_menu"))
                if src:
                    await notify_clan_members(ctx.bot, src["id"],
                        f"🏆 اتحاد با «{esc(bname)}» برقرار شد!")
                await notify_clan_members(ctx.bot, target_clan["id"],
                    f"🏆 اتحاد با «{esc(aname)}» برقرار شد!")
            else:
                await respond(update, ctx, f"💎💎💎 پیشنهاد اتحاد قبیله «{esc(aname)}» رد شد.", back_button("clan_menu"))
                if src:
                    await notify_clan_members(ctx.bot, src["id"],
                        f"💎💎💎 پیشنهاد اتحاد شما توسط «{esc(bname or 'قبیله مقصد')}» رد شد.")
        else:
            if accept:
                await respond(update, ctx,
                    f"🏆 <b>انتقال انجام شد!</b> {to_persian_num(amount)} {RESOURCE_NAMES[resource]} "
                    f"به خزانه «{esc(bname)}» رسید.", back_button("clan_menu"))
                if src:
                    await notify_clan_members(ctx.bot, src["id"],
                        f"🏆 انتقال {to_persian_num(amount)} {RESOURCE_NAMES[resource]} به «{esc(bname)}» تأیید شد.")
            else:
                await respond(update, ctx,
                    f"💎💎💎 انتقال {to_persian_num(amount)} {RESOURCE_NAMES[resource]} رد شد و منابع برگشت.",
                    back_button("clan_menu"))
                if src:
                    await notify_clan_members(ctx.bot, src["id"],
                        f"💎💎💎 انتقال منابع به «{esc(bname or 'قبیله مقصد')}» رد شد و منابع به خزانه برگشت.")
    except Exception as e:
        logger.error(f"clan_confirm error: {e}", exc_info=True)


# ==================== جایزه روزانه قبیله (job) ====================
async def clan_daily_tick(ctx: ContextTypes.DEFAULT_TYPE):
    """پاداش روزانه قبیله: معبد رع + بونوس سطح + بونوس دائمی فتح‌ها"""
    try:
        db = await get_db()
        try:
            async with db.execute("SELECT * FROM clans") as cur:
                clans = [dict(zip([d[0] for d in cur.description], r)) for r in await cur.fetchall()]
            for clan in clans:
                gold_add = 0
                wheat_add = 0
                stone_add = 0
                wood_add = 0
                credit_add = 0
                temple = clan.get("temple_level") or 0
                if temple > 0:
                    credit_add += temple * 5
                    gold_add += temple * 2000
                gold_add += (clan.get("level") or 1) * 1000  # جایزه روزانه سطح قبیله
                try:
                    cons = json.loads(clan.get("conquests") or "[]")
                except Exception:
                    cons = []
                for c in cons:  # بونوس دائمی فتح: ۱۰٬۰۰۰ طلا + ۵۰٬۰۰۰ گندم + ۲۵٬۰۰۰ سنگ + ۲۵٬۰۰۰ چوب
                    gold_add += 10000
                    wheat_add += 50000
                    stone_add += 25000
                    wood_add += 25000
                for res, amt in (("gold", gold_add), ("wheat", wheat_add), ("stone", stone_add), ("wood", wood_add)):
                    if amt > 0:
                        await treasury_add(db, clan, amt, res)
                if credit_add > 0:
                    await db.execute("UPDATE clans SET credit = credit + ? WHERE id = ?",
                                     (credit_add, clan["id"]))
            await db.commit()
        finally:
            await db.close()
    except Exception as e:
        logger.error(f"clan_daily_tick error: {e}", exc_info=True)


# ==================== پروفایل ====================
async def get_clan_profile_info(db, user_id):
    """خطوط قبیله برای پروفایل: قبیله فعلی + لقب + افتخار فتح + محرومیت رهبر فتح‌شده"""
    lines = ""
    try:
        clan, member_info = await get_user_clan(db, user_id)
        if clan:
            role = member_info["role"] if member_info else "member"
            g = ROLE_GLYPHS.get(role, "🔹")
            title = f" «{esc(member_info['title'])}»" if member_info and member_info.get("title") else ""
            cons_count = 0
            try:
                cons_count = len(json.loads(clan.get("conquests") or "[]"))
            except Exception:
                pass
            cons_line = f" — 🥈 {to_persian_num(cons_count)} فتح" if cons_count else ""
            lines += (
                f" |🏰 قبیله: {esc(clan['name'])} [{esc(clan['tag'])}] 📊{to_persian_num(clan['level'])}{cons_line}\n"
                f" |←{g} نقش: {ROLE_NAMES.get(role, 'عضو')}{title}\n"
            )
        async with db.execute("SELECT clan_name, conquered_by, date FROM clan_bans WHERE user_id = ?",
                              (user_id,)) as cur:
            ban = await cur.fetchone()
        if ban:
            lines += f" |💀 سابقاً رهبر قبیله «{esc(ban[0])}» — فتح شده توسط «{esc(ban[1])}»\n"
    except Exception as e:
        logger.error(f"get_clan_profile_info error: {e}")
    return lines


# ==================== مسیریاب داخلی callbackها ====================
async def clan_callback_router(update: Update, ctx: ContextTypes.DEFAULT_TYPE, data: str):
    """دیسپچ callbackهای قبیله - از callback_router اصلی bot.py صدا زده می‌شود"""
    # V136: ثبت گروه برای اعلام‌های خودکار حکومت (انتخابات/مراسم/کودتا)
    try:
        _chat = update.effective_chat
        if _chat and _chat.type in ("group", "supergroup"):
            _db0 = await get_db()
            await _db0.execute("UPDATE clans SET announce_chat_id = ? WHERE id IN "
                               "(SELECT clan_id FROM clan_members WHERE user_id = ?)",
                               (_chat.id, update.effective_user.id))
            await _db0.commit()
            await _db0.close()
    except Exception:
        pass
    if data == "clan_menu":
        await cmd_clan(update, ctx)
    elif data == "clan_create":
        await clan_create_start(update, ctx)
    elif data == "clan_join_info":
        await clan_join_info(update, ctx)
    elif data == "clan_info":
        await clan_info(update, ctx)
    elif data == "clan_members":
        await clan_members_cmd(update, ctx)
    elif data == "clan_requests":
        await clan_requests(update, ctx)
    elif data == "clan_donate":
        await clan_donate(update, ctx)
    elif data == "clan_buildings":
        await clan_buildings(update, ctx)
    elif data == "clan_shop":
        await clan_shop(update, ctx)
    elif data == "clan_war_menu":
        await clan_war_menu(update, ctx)
    elif data == "clan_leave":
        await clan_leave(update, ctx)
    elif data == "clan_leave_w1":
        await clan_leave_warn1(update, ctx)
    elif data == "clan_leave_w2":
        await clan_leave_warn2(update, ctx)
    elif data == "clan_leave_cancel":
        await clan_leave_cancel(update, ctx)
    elif data == "clan_browse":
        await clan_browse(update, ctx, 0)
    elif data.startswith("clan_browse_"):
        try:
            await clan_browse(update, ctx, int(data[12:]))
        except ValueError:
            pass
    elif data.startswith("clan_buy_"):
        await clan_shop_buy(update, ctx, data[9:])
    elif data.startswith("clan_up_"):
        await clan_upgrade(update, ctx, data[8:])
    elif data.startswith("clan_rq_ok_"):
        await clan_request_decide(update, ctx, int(data[11:]), True)
    elif data.startswith("clan_rq_no_"):
        await clan_request_decide(update, ctx, int(data[11:]), False)
    elif data.startswith("clan_cf_ally_"):
        await clan_confirm(update, ctx, "ally", int(data[13:]), True)
    elif data.startswith("clan_cf_no_ally_"):
        await clan_confirm(update, ctx, "ally", int(data[16:]), False)
    elif data.startswith("clan_cf_tr_"):
        await clan_confirm(update, ctx, "tr", int(data[11:]), True)
    elif data.startswith("clan_cf_no_tr_"):
        await clan_confirm(update, ctx, "tr", int(data[14:]), False)
    elif data == "clan_rq_view":
        # V232 فیکس: دکمهٔ «✅ اسمِ درخواست» قبلاً مرده بود — هیچ هندلری نداشت
        try:
            await update.callback_query.answer(
                "ℹ️ برای تأیید یا ردِ این درخواست از دکمه‌های «🏆 تأیید» و «❌ رد» کنارِ اسم استفاده کن.",
                show_alert=True)
        except Exception:
            pass
    else:
        # V232 فیکس: هر کال‌بکِ ناشناختهٔ قبیله قبلاً بی‌صدا می‌مرد (ساعت شنیِ بی‌پایان)
        try:
            await update.callback_query.answer("⌛ این دکمه دیگر معتبر نیست — منوی قبیله را دوباره باز کن.", show_alert=True)
        except Exception:
            pass

