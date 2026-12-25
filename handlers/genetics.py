# -*- coding: utf-8 -*-
"""V203 — بخش ژنتیکِ فرعون (فرمان مالک)

هر فرعونی با ۴ ژن زاده می‌شود؛ ژنِ «برتر» (بالاترین رتبه) در همه‌چیز حرفِ آخر را می‌زند:
  • ازدواج: سازگاریِ ژنِ برترِ دو طرف — ناسازگار؟ مجوزِ یک‌بارمصرفِ دکترِ سطحِ مکس + ۱ ساعت انتظار
  • جنگ: پاداشِ دائمیِ درصدی روی شانسِ پیروزیِ نبرد (فقط ژنِ برتر؛ بقیه ساکت‌اند)
  • پزشکی: ضریبِ احتمالِ بیماریِ هفتگی (۵۰٪ = خنثی؛ قواعدِ مرد و زن مشترک است)
  • تولیدمثل: نوزاد ژن‌هایش را از بانکِ ژنِ والدِ هم‌جنسیت می‌گیرد (پسر از پدر، دختر از مادر)
گیتِ جنسیت: تا جنسیت ثبت نشود، هیچ دستور/دکمه‌ای پاسخ نمی‌گیرد (ضدِ اسپمِ ۴۵ ثانیه‌ای).
"""
import json
import logging
import random
import time
from datetime import datetime, timedelta, timezone

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from utils.keyboards import IKB, COLOR_GREEN, KB
from telegram.ext import ApplicationHandlerStop, ContextTypes

from config import ADMIN_ID
from db import get_db, get_user, ensure_user
from utils.helpers import esc, to_persian_num

logger = logging.getLogger(__name__)

# ═══════════ بانکِ ژن‌ها (فرمان مالک — ژن‌های خیالی) ═══════════
# رتبه: هر چه بالاتر قوی‌تر — battle=٪ قدرتِ دائمیِ نبرد، disease=٪ احتمالِ بیماری،
# marry=ژن‌هایی که ژنِ برترِ طرف مقابل باید از آن‌ها باشد، repro=بانکِ ژنِ نوزاد
MALE_GENES = {
    "A": dict(name="آلفا", battle=0, disease=75, marry="mdt", repro="ABMSO"),
    "B": dict(name="بتا", battle=2, disease=67, marry="mdtl", repro="ABMSO"),
    "M": dict(name="ماگما", battle=5, disease=61, marry="mdtla", repro="BMSO"),
    "S": dict(name="سیگما", battle=7, disease=55, marry="dtlaf", repro="MSO"),
    "O": dict(name="اوباما", battle=11, disease=50, marry="tlaf", repro="MSON"),
    "N": dict(name="ناسا", battle=15, disease=45, marry="lafq", repro="SON"),
    "D": dict(name="داعش", battle=21, disease=39, marry="lafq", repro="MSOND"),
}
FEMALE_GENES = {
    "m": dict(name="مونو", battle=0, disease=75, marry="ABM", repro="mdtla"),
    "d": dict(name="دی", battle=2, disease=67, marry="ABMS", repro="mdtla"),
    "t": dict(name="تری", battle=5, disease=61, marry="ABMSO", repro="dtlaf"),
    "l": dict(name="تترا", battle=7, disease=55, marry="BMSOND", repro="dtlaf"),
    "a": dict(name="طلا", battle=11, disease=50, marry="MSOND", repro="tlafq"),
    "f": dict(name="پول", battle=15, disease=45, marry="SOND", repro="tlafq"),
    "q": dict(name="قد", battle=21, disease=39, marry="ND", repro="tlafq"),
}
GENE_TABLES = {"male": MALE_GENES, "female": FEMALE_GENES}
GENE_ORDER = {"male": "ABMSOND", "female": "mdtlafq"}

SEP = "⎯" * 18

# ═══════════ دیتابیس ═══════════
_ENSURED = False


async def ensure_genetics_tables(db):
    """جداولِ ژنتیک + ستونِ genes برای فرزندان (idempotent)"""
    await db.execute(
        "CREATE TABLE IF NOT EXISTS user_genes ("
        "user_id INTEGER PRIMARY KEY, gender TEXT, genes TEXT, registered_at TEXT)")
    await db.execute(
        "CREATE TABLE IF NOT EXISTS gene_permits ("
        "permit_id INTEGER PRIMARY KEY AUTOINCREMENT, doctor_id INTEGER, "
        "man_id INTEGER, woman_id INTEGER, issued_at TEXT, active_at TEXT, used_at TEXT)")
    # ستونِ ژنِ نوزاد در جدولِ children (V203)
    async with db.execute("PRAGMA table_info(children)") as cur:
        cols = {r[1] for r in await cur.fetchall()}
    if "genes" not in cols:
        try:
            await db.execute("ALTER TABLE children ADD COLUMN genes TEXT")
        except Exception:
            pass


async def _ensure(db):
    global _ENSURED
    if not _ENSURED:
        await ensure_genetics_tables(db)
        _ENSURED = True


async def get_gene_row(db, user_id):
    await _ensure(db)
    async with db.execute("SELECT * FROM user_genes WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
        if row:
            return dict(zip([d[0] for d in cur.description], row))
    return None


def parse_genes(row):
    try:
        g = json.loads(row["genes"] or "[]")
        return [str(x) for x in g][:4]
    except Exception:
        return []


def highest_gene(genes, gender):
    """ژنِ برتر = بالاترین رتبه"""
    order = GENE_ORDER[gender]
    return max(genes, key=lambda g: order.index(g)) if genes else None


def gene_names(genes, gender):
    t = GENE_TABLES[gender]
    return " + ".join(t[g]["name"] for g in genes)


def gene_code(genes):
    """حروفِ انگلیسیِ ژن‌ها — کوتاه، خفن، قابلِ کپی (فرمان مالک V204)"""
    return "".join(genes)


def gene_breakdown(genes, gender):
    """تجزیهٔ فارسیِ خلاصه — مثال: ماگما×۳ + اوباما"""
    from collections import Counter
    t = GENE_TABLES[gender]
    c = Counter(genes)
    return " + ".join(f"{t[g]['name']}×{to_persian_num(n)}" if n > 1 else t[g]["name"]
                      for g, n in c.items())


# ═══════════ جلوه‌های ژن در نبرد/پزشکی ═══════════
async def gene_battle_bonus(db, user_id) -> float:
    """پاداشِ دائمیِ ژنِ برتر روی شانسِ نبرد (۰ تا ۰.۲۱)"""
    try:
        row = await get_gene_row(db, user_id)
        if not row or not row["gender"]:
            return 0.0
        genes = parse_genes(row)
        hi = highest_gene(genes, row["gender"])
        if not hi:
            return 0.0
        return GENE_TABLES[row["gender"]][hi]["battle"] / 100.0
    except Exception as e:
        logger.warning(f"gene_battle_bonus: {e}")
        return 0.0


async def gene_disease_factor(db, user_id) -> float:
    """ضریبِ احتمالِ بیماری — ۵۰٪ ژن = خنثی (۱.۰)"""
    try:
        row = await get_gene_row(db, user_id)
        if not row or not row["gender"]:
            return 1.0
        genes = parse_genes(row)
        hi = highest_gene(genes, row["gender"])
        if not hi:
            return 1.0
        return GENE_TABLES[row["gender"]][hi]["disease"] / 50.0
    except Exception as e:
        logger.warning(f"gene_disease_factor: {e}")
        return 1.0


# ═══════════ سازگاریِ ازدواج + مجوزِ دکتر ═══════════
def couple_compatible(man_genes, woman_genes):
    """ژنِ برترِ مرد باید در فهرستِ ازدواجِ ژنِ برترِ زن باشد و برعکس"""
    hm = highest_gene(man_genes, "male")
    hw = highest_gene(woman_genes, "female")
    if not hm or not hw:
        return False
    return (hw in MALE_GENES[hm]["marry"]) and (hm in FEMALE_GENES[hw]["marry"])


async def _valid_permit(db, man_id, woman_id, consume=False):
    """مجوزِ یک‌بارمصرفِ فعال؟ consume=True یعنی مصرفش کن"""
    now = datetime.now(timezone.utc)
    async with db.execute(
        "SELECT * FROM gene_permits WHERE man_id = ? AND woman_id = ? AND used_at IS NULL "
        "ORDER BY permit_id DESC LIMIT 1", (man_id, woman_id)) as cur:
        row = await cur.fetchone()
        if not row:
            return None
        cols = [d[0] for d in cur.description]
        permit = dict(zip(cols, row))
    try:
        active_at = datetime.fromisoformat(permit["active_at"])
    except Exception:
        return None
    if active_at > now:
        return {"wait": (active_at - now).total_seconds()}
    if consume:
        await db.execute("UPDATE gene_permits SET used_at = ? WHERE permit_id = ?",
                         (now.isoformat(), permit["permit_id"]))
    return {"ok": True}


async def check_marriage_genes(db, man_id, woman_id):
    """دروازهٔ ژنتیکِ ازدواج — (مجاز؟، پیامِ کوتاه برای alert)"""
    mu = await get_gene_row(db, man_id)
    wu = await get_gene_row(db, woman_id)
    if not mu or not wu or not mu["gender"] or not wu["gender"]:
        return False, "اول جنسیت و ژن‌هات ثبت نشده! از /start شروع کن 🧬"
    if mu["gender"] == wu["gender"]:
        return False, "🧬 ژنتیکِ فرعون ازدواجِ مرد و زن را تعریف کرده!"
    man_genes, woman_genes = parse_genes(mu), parse_genes(wu)
    if couple_compatible(man_genes, woman_genes):
        return True, ""
    permit = await _valid_permit(db, man_id, woman_id)
    if permit and permit.get("ok"):
        return True, ""
    if permit and permit.get("wait"):
        mins = int(permit["wait"] // 60) + 1
        return False, f"مجوزت صادر شده ولی {to_persian_num(mins)} دقیقهٔ دیگر فعال می‌شود ⏳"
    return False, "🧬 ژن‌های شما سازگار نیست! مجوزِ دکترِ سطحِ مکس لازم است: /gene_permit"


# ═══════════ گیتِ جنسیت ═══════════
GATE_TEXT = (
    "🧬 <b>سلام ای فرعون!</b>\n\n"
    "برای ورود به امپراتوری اول باید <b>جنسیتت</b> را ثبت کنی 😌\n"
    "بعد از ثبت، <b>ژن‌هایت</b> هم مشخص می‌شوند — هر فرعونی با ۴ ژن ساخته می‌شود و "
    "ژن‌ها در ازدواج، جنگ، پزشکی و تولیدمثل حرفِ آخر را می‌زنند!\n\n"
    "👇 حالا انتخاب کن:")
GENDER_KB = InlineKeyboardMarkup([[
    InlineKeyboardButton("🚹 مرد", callback_data="gender_set_male"),
    InlineKeyboardButton("🚺 زن", callback_data="gender_set_female"),
]])
_PROMPTED = {}  # ضدِ اسپم: uid → آخرین زمانِ پیامِ گیت


def _is_admin_id(uid, urow=None):
    if uid == ADMIN_ID:
        return True
    try:
        return bool(urow and urow.get("is_admin"))
    except Exception:
        return False


async def _registered(db, uid):
    try:
        row = await get_gene_row(db, uid)
        return bool(row and row["gender"])
    except Exception:
        return False


def _rate_ok(uid):
    now = time.time()
    if now - _PROMPTED.get(uid, 0) < GATE_RATE_SECONDS:
        return False
    _PROMPTED[uid] = now
    return True


async def gender_gate(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """گروهِ -۱: تا جنسیت ثبت نشود دستور/دکمه پاسخ نمی‌گیرد (فقط دستورها و دکمه‌ها — نه اسپم)"""
    try:
        if update.callback_query:
            q = update.callback_query
            data = q.data or ""
            if data.startswith("gender_set_"):
                await _register_gender(update, ctx)
                raise ApplicationHandlerStop
            uid = q.from_user.id
            db = await get_db()
            try:
                if await _registered(db, uid):
                    return
                if _is_admin_id(uid):
                    return
                if _rate_ok(uid):
                    try:
                        await ctx.bot.send_message(uid, GATE_TEXT, reply_markup=GENDER_KB,
                                                   parse_mode="HTML")
                    except Exception:
                        try:
                            await q.message.reply_text(GATE_TEXT, reply_markup=GENDER_KB,
                                                       parse_mode="HTML")
                        except Exception:
                            pass
                try:
                    await q.answer("اول جنسیتت را ثبت کن! 🧬", show_alert=True)
                except Exception:
                    pass
            finally:
                await db.close()
            raise ApplicationHandlerStop
        msg = update.effective_message
        if not msg or not (msg.text or "").startswith("/"):
            return  # فقط دستورها — اسپمِ متنِ عادی گیت نمی‌خورد
        uid = update.effective_user.id if update.effective_user else 0
        db = await get_db()
        try:
            if await _registered(db, uid):
                return
            urow = await get_user(db, uid)
            if _is_admin_id(uid, urow):
                return
            if _rate_ok(uid):
                try:
                    await msg.reply_text(GATE_TEXT, reply_markup=GENDER_KB, parse_mode="HTML")
                except Exception:
                    pass
        finally:
            await db.close()
        raise ApplicationHandlerStop
    except ApplicationHandlerStop:
        raise
    except Exception as e:
        logger.error(f"gender_gate error: {e}", exc_info=True)


async def _register_gender(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    gender = "male" if q.data == "gender_set_male" else "female"
    db = await get_db()
    try:
        await _ensure(db)
        row = await get_gene_row(db, uid)
        if row and row["gender"]:
            try:
                await q.answer("جنسیتت قبلاً ثبت شده! 🧬", show_alert=True)
            except Exception:
                pass
            return
        await ensure_user(db, uid, q.from_user.username, q.from_user.first_name)
        pool = GENE_ORDER[gender]
        genes = [random.choice(pool) for _ in range(4)]
        await db.execute(
            "INSERT OR REPLACE INTO user_genes (user_id, gender, genes, registered_at) "
            "VALUES (?, ?, ?, ?)",
            (uid, gender, json.dumps(genes), datetime.now(timezone.utc).isoformat()))
        await db.commit()
        hi = highest_gene(genes, gender)
        hg = GENE_TABLES[gender][hi]
        text = (
            "🧬 <b>جنسیتت ثبت شد — به امپراتوری خوش آمدی!</b>\n\n"
            f"👤 جنسیت: {'🚹 مرد' if gender == 'male' else '🚺 زن'}\n"
            f"🧬 ژن‌های تو: <b><code>{gene_code(genes)}</code></b> ({gene_breakdown(genes, gender)})\n"
            f"👑 ژنِ برتر: <b><code>{hi}</code></b> {hg['name']}\n"
            f"⚔️ قدرتِ دائمیِ نبرد: +{to_persian_num(hg['battle'])}٪\n\n"
            "جزئیاتِ کامل: پزشکی ← 🧬 ژنتیک ← ژن من 😌")
        try:
            await q.edit_message_text(text, parse_mode="HTML")
        except Exception:
            try:
                await ctx.bot.send_message(q.message.chat_id, text, parse_mode="HTML")
            except Exception:
                pass
        try:
            await q.answer("ثبت شد! 🧬")
        except Exception:
            pass
    finally:
        await db.close()


# ═══════════ پنلِ ژنتیک (بخشِ پزشکی) ═══════════
PANEL_INTRO = (
    "🧬 <b>ژنتیکِ فرعون — دانشِ خون و تاج و تخت</b>\n\n"
    "هر فرعونی با <b>۴ ژن</b> زاده می‌شود؛ ژنِ <b>برترِ</b> تو در ازدواج 😌 جنگ 😌 پزشکی 😌 "
    "تولیدمثل 😌 حرفِ آخر را می‌زند.\n")
GENETICS_KB = InlineKeyboardMarkup([
    [InlineKeyboardButton("🧬 ژن من", callback_data="gene_my"),
     InlineKeyboardButton("🧬 ژن فرعونی چیست؟ (اطلاعات کامل)", callback_data="gene_info")],
    [IKB("🔬 آزمایشگاهِ ژنتیک — رونویسی/ترجمه/همانندسازی", "lab219_menu", COLOR_GREEN)],
    [InlineKeyboardButton("🔙 برگشت", callback_data="med_menu")],
])


async def genetics_panel_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    db = await get_db()
    try:
        row = await get_gene_row(db, uid)
        if row and row["gender"]:
            genes = parse_genes(row)
            hi = highest_gene(genes, row["gender"])
            hg = GENE_TABLES[row["gender"]][hi]
            body = (f"👤 جنسیت: {'🚹 مرد' if row['gender'] == 'male' else '🚺 زن'}\n"
                    f"🧬 ژن‌های تو: <b><code>{gene_code(genes)}</code></b> ({gene_breakdown(genes, row['gender'])})\n"
                    f"👑 ژنِ برتر: <b><code>{hi}</code></b> {hg['name']}\n\n"
                    "از دکمه‌های زیر استفاده کن:")
            kb = GENETICS_KB
        else:
            # V203: ادمین‌ها از گیت عبور می‌کنند — ثبتِ جنسیت از همین‌جا هم ممکن است
            body = ("هنوز جنسیتت ثبت نشده 😌 اول با دکمهٔ زیر ثبت کن تا ۴ ژنَت مشخص شود؛ "
                    "بعد «ژن من» شناسنامهٔ کاملت را می‌دهد:\n")
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("🚹 مرد", callback_data="gender_set_male"),
                 InlineKeyboardButton("🚺 زن", callback_data="gender_set_female")],
                [InlineKeyboardButton("🧬 ژن من", callback_data="gene_my"),
                 InlineKeyboardButton("🧬 ژن فرعونی چیست؟ (اطلاعات کامل)", callback_data="gene_info")],
                [InlineKeyboardButton("🔙 برگشت", callback_data="med_menu")],
            ])
        await q.edit_message_text(PANEL_INTRO + body, reply_markup=kb, parse_mode="HTML")
        try:
            await q.answer()
        except Exception:
            pass
    finally:
        await db.close()


async def gene_my_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    db = await get_db()
    try:
        row = await get_gene_row(db, uid)
        if not row or not row["gender"]:
            await q.answer("اول جنسیتت را ثبت کن! 🧬", show_alert=True)
            return
        genes = parse_genes(row)
        gender = row["gender"]
        table = GENE_TABLES[gender]
        hi = highest_gene(genes, gender)
        hg = table[hi]
        order = GENE_ORDER[gender]
        marry_names = " / ".join(GENE_TABLES["female" if gender == "male" else "male"][g]["name"]
                                 for g in hg["marry"])
        repro_names = " / ".join(table[g]["name"] for g in hg["repro"])
        # مجوزِ فعال؟
        permit_line = ""
        other_id = None
        async with db.execute(
            "SELECT man_id, woman_id, active_at FROM gene_permits "
            "WHERE used_at IS NULL AND (man_id = ? OR woman_id = ?) "
            "ORDER BY permit_id DESC LIMIT 1", (uid, uid)) as cur:
            pr = await cur.fetchone()
        if pr:
            try:
                act = datetime.fromisoformat(pr[2])
                remain = act - datetime.now(timezone.utc)
                if remain.total_seconds() > 0:
                    mins = int(remain.total_seconds() // 60) + 1
                    permit_line = f"⏳ مجوزِ ازدواجِ صادرشده: {to_persian_num(mins)} دقیقهٔ دیگر فعال می‌شود\n"
                else:
                    permit_line = "🎟️ مجوزِ ازدواجِ یک‌بارمصرفِ <b>فعال</b> داری!\n"
            except Exception:
                pass
        text = (
            "🧬 <b>شناسنامهٔ ژنتیکیِ تو</b>\n"
            f"{SEP}\n"
            f"👤 جنسیت: {'🚹 مرد' if gender == 'male' else '🚺 زن'}\n"
            f"🧬 ژن‌های تو: <b><code>{gene_code(genes)}</code></b> ({gene_breakdown(genes, gender)})\n"
            f"👑 ژنِ برتر: <b><code>{hi}</code></b> {hg['name']} (رتبهٔ {to_persian_num(order.index(hi) + 1)} از {to_persian_num(7)})\n"
            f"{SEP}\n"
            f"⚔️ <b>جنگ:</b> قدرتِ دائمی +{to_persian_num(hg['battle'])}٪ (فقط از ژنِ برتر)\n"
            f"🏥 <b>پزشکی:</b> احتمالِ بیماریِ هفتگیِ تو {to_persian_num(hg['disease'])}٪ "
            f"(میانگینِ امپراتوری ۵۰٪)\n"
            f"💍 <b>ازدواج:</b> با {'🚺' if gender == 'male' else '🚹'} ژنِ برترِ "
            f"<code>{hg['marry']}</code> ({marry_names}) سازگاری\n"
            f"👶 <b>تولیدمثل:</b> نوزادانت از <code>{hg['repro']}</code> ({repro_names}) خواهند بود\n"
            f"{SEP}\n"
            f"{permit_line}"
            "🎟️ سازگار نیستی؟ مجوزِ یک‌بارمصرفِ دکترِ سطحِ مکس بگیر: "
            "<code>/gene_permit</code> (با ریپلای به طرف)\n"
            f"{SEP}\n"
            "🔬 به‌زودی: جهشِ ژنتیکی، بیماری‌های ژنتیکی، سرطان، گروهِ خونی و... 😌")
        await q.edit_message_text(text, reply_markup=GENETICS_KB, parse_mode="HTML")
        try:
            await q.answer()
        except Exception:
            pass
    finally:
        await db.close()


# ═══════════ دانشنامهٔ ژنتیک — تب‌هایِ مرتب و جذاب (V204 فرمان مالک) ═══════════
INFO_KB = InlineKeyboardMarkup([
    [InlineKeyboardButton("🚹 ژن‌های مردان", callback_data="gene_info_m"),
     InlineKeyboardButton("🚺 ژن‌های زنان", callback_data="gene_info_f")],
    [InlineKeyboardButton("⚖️ قوانینِ کیهانِ ژن", callback_data="gene_info_r"),
     InlineKeyboardButton("💍 ازدواج و مجوز", callback_data="gene_info_p")],
    [InlineKeyboardButton("👶 تولیدمثل و به‌زودی‌ها", callback_data="gene_info_s")],
    [InlineKeyboardButton("🧬 ژن من", callback_data="gene_my")],
    [InlineKeyboardButton("🔙 برگشت به ژنتیک", callback_data="med_genetics")],
])

INFO_INTRO = (
    "🧬 <b>ژن فرعونی چیست؟ — مرکزِ دانشِ خون و تاج و تخت</b>\n"
    f"{SEP}\n"
    "هر انسانِ تازه‌نفس در امپراتوری با <b>۴ ژن</b> زاده می‌شود — مُهرِ تاجی که ۴ بار کوبیده شده!\n\n"
    "✨ ژن‌ها با <b>حروفِ انگلیسیِ</b> خودشان نامیده می‌شوند و همه‌جا <b>قابلِ کپی</b>‌اند؛ "
    "مثال: <code>AADM</code> یا <code>ltmd</code> 😌\n\n"
    "ژن‌ها در ۴ چیز حرفِ آخر را می‌زنند:\n"
    "⚔️ جنگ | 🏥 پزشکی | 💍 ازدواج | 👶 تولیدمثل\n\n"
    "👇 از تب‌های زیر همه‌چیز را کامل و مرتب ببین:")

INFO_MEN = (
    "🚹 <b>ژن‌های مردان — سلسله‌مراتبِ قدرت</b> (ضعیف ← قوی)\n"
    f"{SEP}\n"
    "<code>A</code> آلفا — ⚔️ عادی | 🏥 ۷۵٪ | 💍 <code>mdt</code> | 👶 <code>ABMSO</code>\n"
    "<code>B</code> بتا — ⚔️ +۲٪ | 🏥 ۶۷٪ | 💍 <code>mdtl</code> | 👶 <code>ABMSO</code>\n"
    "<code>M</code> ماگما — ⚔️ +۵٪ | 🏥 ۶۱٪ | 💍 <code>mdtla</code> | 👶 <code>BMSO</code>\n"
    "<code>S</code> سیگما — ⚔️ +۷٪ | 🏥 ۵۵٪ | 💍 <code>dtlaf</code> | 👶 <code>MSO</code>\n"
    "<code>O</code> اوباما — ⚔️ +۱۱٪ | 🏥 ۵۰٪ | 💍 <code>tlaf</code> | 👶 <code>MSON</code>\n"
    "<code>N</code> ناسا — ⚔️ +۱۵٪ | 🏥 ۴۵٪ | 💍 <code>lafq</code> | 👶 <code>SON</code>\n"
    "<code>D</code> داعش — ⚔️ +۲۱٪ | 🏥 ۳۹٪ | 💍 <code>lafq</code> | 👶 <code>MSOND</code>\n"
    f"{SEP}\n"
    "⚔️ قدرتِ دائمیِ نبرد | 🏥 احتمالِ بیماریِ هفتگی\n"
    "💍 ژنِ برترِ زنی که می‌توانی بگیری | 👶 بانکِ ژنِ پسرانت\n\n"
    "💡 ژنِ برترِ مردِ <code>ABOM</code> فقط <code>O</code> است — بقیه در جنگ ساکت‌اند!")

INFO_WOMEN = (
    "🚺 <b>ژن‌های زنان — آینهٔ مردان</b> (ضعیف ← قوی)\n"
    f"{SEP}\n"
    "<code>m</code> مونو — ⚔️ عادی | 🏥 ۷۵٪ | 💍 <code>ABM</code> | 👶 <code>mdtla</code>\n"
    "<code>d</code> دی — ⚔️ +۲٪ | 🏥 ۶۷٪ | 💍 <code>ABMS</code> | 👶 <code>mdtla</code>\n"
    "<code>t</code> تری — ⚔️ +۵٪ | 🏥 ۶۱٪ | 💍 <code>ABMSO</code> | 👶 <code>dtlaf</code>\n"
    "<code>l</code> تترا — ⚔️ +۷٪ | 🏥 ۵۵٪ | 💍 <code>BMSOND</code> | 👶 <code>dtlaf</code>\n"
    "<code>a</code> طلا — ⚔️ +۱۱٪ | 🏥 ۵۰٪ | 💍 <code>MSOND</code> | 👶 <code>tlafq</code>\n"
    "<code>f</code> پول — ⚔️ +۱۵٪ | 🏥 ۴۵٪ | 💍 <code>SOND</code> | 👶 <code>tlafq</code>\n"
    "<code>q</code> قد — ⚔️ +۲۱٪ | 🏥 ۳۹٪ | 💍 <code>ND</code> | 👶 <code>tlafq</code>\n"
    f"{SEP}\n"
    "💍 ژنِ برترِ مردی که می‌توانی بگیری | 👶 بانکِ ژنِ دخترانت\n\n"
    "💡 زنان دقیقاً رتبه‌به‌رتبه مثل مردان‌اند — فقط در آینه: "
    "مونو (<code>m</code>) فقط با آلفا/بتا/ماگما ازدواج می‌کند 😌")

INFO_RULES = (
    "⚖️ <b>قوانینِ کیهانِ ژن — ۴ قانونِ تغییرناپذیر</b>\n"
    f"{SEP}\n"
    "۱️⃣ <b>چهار مُهر:</b> هر فرعونی با دقیقاً ۴ ژن زاده می‌شود — هر ۴ هم‌نوع (مثل <code>BBBB</code>) "
    "یا کاملاً قاطی (مثل <code>AADM</code> یا <code>OMAB</code>)! جهش هنوز کشف نشده... شاید فردا؟ 🧟\n\n"
    "۲️⃣ <b>قانونِ ژنِ برتر:</b> در جنگ و ازدواج فقط «ژنِ برتر» (بالاترین رتبه) حرف می‌زند! "
    "مردِ <code>ABOM</code>؟ در جنگ فقط <code>O</code> حساب می‌شود (+۱۱٪) — A، B و M ساکت‌اند 🗿\n\n"
    "۳️⃣ <b>شناسنامه:</b> بقیهٔ ژن‌ها فقط شناسنامه‌اند — به نبرد کمکی نمی‌رسند ولی هویتِ تو هستند.\n\n"
    "۴️⃣ <b>آینه:</b> ژنِ زن و مردِ هم‌رتبه قدرتِ یکسانی دارند؛ فقط حروفشان فرق دارد "
    "(<code>A↔m</code>، <code>D↔q</code>).\n"
    f"{SEP}\n"
    "🧬 ژن‌هایت را کپی کن و به رفیق‌هایت فخش بده: <code>AADM</code> 😌")

INFO_MARRIAGE = (
    "💍 <b>ازدواج ژنتیکی — قانونِ قلب و خون</b>\n"
    f"{SEP}\n"
    "🔥 <b>قاعده:</b> ژنِ برترِ مرد باید در فهرستِ 💍 ژنِ برترِ زن باشد (و برعکس).\n"
    "مثال: مردِ <code>AADM</code> (برتر: <code>D</code>) با زنی که برترش "
    "<code>q</code>/<code>l</code>/<code>a</code>/<code>f</code> است جور است ✓\n"
    f"{SEP}\n"
    "🚫 <b>ناسازگار بودید؟ راهِ سلطنتی:</b>\n"
    "🏥 مجوزِ پزشک! فقط دکترهایِ <b>«مدرک افسانه‌ای»</b> (سطحِ مکس) حقِ صدور دارند.\n"
    "🎟️ مجوزِ <b>یک‌بارمصرف</b> است — فقط برای همان شخصِ خواسته‌شده.\n"
    "⏳ <b>۱ ساعت</b> بعد از صدور فعال می‌شود؛ بعدش با /marry برو!\n"
    f"{SEP}\n"
    "📝 <b>درخواست:</b> روی پیامِ طرف ریپلای کن و بنویس <code>/gene_permit</code>\n"
    "یا: <code>/gene_permit @username</code>\n\n"
    "💡 دکترِ افسانه‌ای بودن = قدرتِ واقعی — مردم برای مجوزِ عشقِشان به تو نیاز دارند 😌")

INFO_REPRO = (
    "👶 <b>تولیدمثل — بانکِ ژنِ خاندان</b>\n"
    f"{SEP}\n"
    "🧬 <b>قانون:</b> پسر ژن‌هایش را از بانکِ 👶 والدِ مرد می‌گیرد، دختر از بانکِ والدِ زن — "
    "بر اساسِ ژنِ برترِ آن والد.\n"
    "مثال: پدرِ <code>MMMO</code> (برتر: <code>O</code>) → پسرانش از <code>MSON</code> زاده می‌شوند.\n\n"
    "📜 نسل به نسل، خاندانِ تو شکلِ ژنتیکیِ خاصِ خودش را می‌گیرد — سلسله‌ای واقعی! 𓂀\n"
    f"{SEP}\n"
    "🔬 <b>به‌زودی در آزمایشگاهِ فرعون:</b>\n"
    "🧪 همانندسازی — ارتشی از خودت!\n"
    "🧟 جهشِ ژنتیکی — ژنِ پنجمِ ممنوعه؟\n"
    "🦠 بیماری‌های ژنتیکی — میراثِ خاندان‌های نفرین‌شده\n"
    "🎗️ سرطان — دشمنِ پنهانِ خون\n"
    "📊 اطلاعاتِ کامل و دقیقِ بدن\n"
    "📜 رونویسی و ترجمه — رمزگشاییِ خون\n"
    "🩸 گروهِ خونی — تطابقِ درمان‌ها\n\n"
    "علمِ امپراتوری هر روز جلوتر می‌رود 😌 چه‌کسی می‌داند؟؟؟!")

_INFO_PAGES = {"men": INFO_MEN, "women": INFO_WOMEN, "rules": INFO_RULES,
               "marriage": INFO_MARRIAGE, "repro": INFO_REPRO}
_TAB_MAP = {"m": "men", "f": "women", "r": "rules", "p": "marriage", "s": "repro"}


async def gene_info_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.edit_message_text(INFO_INTRO, reply_markup=INFO_KB, parse_mode="HTML")
    try:
        await q.answer()
    except Exception:
        pass


async def gene_info_tab_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, tab: str):
    q = update.callback_query
    text = _INFO_PAGES.get(_TAB_MAP.get(tab, tab), INFO_INTRO)
    await q.edit_message_text(text, reply_markup=INFO_KB, parse_mode="HTML")
    try:
        await q.answer()
    except Exception:
        pass


# ═══════════ مجوزِ ازدواجِ ژنتیکی ═══════════
async def cmd_gene_permit(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """مجوزِ ازدواج از دکترِ سطحِ مکس — با ریپلای به طرفِ موردنظر یا @username/آی‌دی"""
    user = update.effective_user
    msg = update.effective_message
    target = None
    if msg and msg.reply_to_message and msg.reply_to_message.from_user:
        target = msg.reply_to_message.from_user
    elif ctx.args:
        raw = (ctx.args[0] or "").strip().lstrip("@")
        db0 = await get_db()
        try:
            if raw.isdigit():
                async with db0.execute("SELECT user_id FROM users WHERE user_id = ?", (int(raw),)) as c:
                    r = await c.fetchone()
                if r:
                    target = type("T", (), {"id": r[0]})()
            else:
                async with db0.execute(
                        "SELECT user_id FROM users WHERE username = ? COLLATE NOCASE",
                        (raw,)) as c:
                    r = await c.fetchone()
                if r:
                    target = type("T", (), {"id": r[0]})()
        finally:
            await db0.close()
    if not target:
        await msg.reply_text(
            "🧬 <b>مجوزِ ازدواجِ ژنتیکی</b>\n\n"
            "روی پیامِ طرفِ موردنظرت <b>ریپلای</b> کن و بنویس <code>/gene_permit</code>\n"
            "یا: <code>/gene_permit @username</code>\n\n"
            "اگر ژنِ برترِ شما سازگار نباشد، درخواستت به یک دکترِ «مدرک افسانه‌ای» می‌رسد؛ "
            "مجوزِ او یک‌بارمصرف است و ۱ ساعت بعد فعال می‌شود 😌",
            parse_mode="HTML")
        return
    if target.id == user.id:
        await msg.reply_text("😅 به خودت؟ ژن‌هایت با خودت صددرصد سازگارند ولی قانون نه!", parse_mode="HTML")
        return
    db = await get_db()
    try:
        await _ensure(db)
        mu = await get_gene_row(db, user.id)
        tu = await get_gene_row(db, target.id)
        if not mu or not mu["gender"] or not tu or not tu["gender"]:
            await msg.reply_text("🧬 جنسیتِ یکی از شما ثبت نشده — اول از گیتِ ثبت عبور کنید!", parse_mode="HTML")
            return
        if mu["gender"] == tu["gender"]:
            await msg.reply_text("🧬 ژنتیکِ فرعون ازدواجِ مرد و زن را تعریف کرده!", parse_mode="HTML")
            return
        man_row = mu if mu["gender"] == "male" else tu
        woman_row = tu if mu["gender"] == "male" else mu
        man_id = man_row["user_id"]
        woman_id = woman_row["user_id"]
        if couple_compatible(parse_genes(man_row), parse_genes(woman_row)):
            await msg.reply_text(
                "💖 <b>ژن‌های شما سازگارند!</b>\nمجوزِ لازم نیست — مستقیم با <code>/marry</code> برو!\n"
                f"🧬 مرد: <code>{gene_code(parse_genes(man_row))}</code> | "
                f"زن: <code>{gene_code(parse_genes(woman_row))}</code>", parse_mode="HTML")
            return
        permit = await _valid_permit(db, man_id, woman_id)
        if permit and permit.get("ok"):
            await msg.reply_text("🎟️ شما همین حالا <b>مجوزِ فعالِ</b> یک‌بارمصرف دارید — برو با /marry!", parse_mode="HTML")
            return
        if permit and permit.get("wait"):
            mins = int(permit["wait"] // 60) + 1
            await msg.reply_text(f"⏳ مجوزتان صادر شده؛ {to_persian_num(mins)} دقیقهٔ دیگر فعال می‌شود!", parse_mode="HTML")
            return
        # دکترِ سطحِ مکس (مدرک افسانه‌ای — ۵) غیر از خودِ زوج
        async with db.execute(
            "SELECT mc.user_id, u.first_name FROM medical_certificates mc "
            "JOIN users u ON mc.user_id = u.user_id "
            "WHERE mc.level >= 5 AND mc.user_id NOT IN (?, ?) "
            "ORDER BY RANDOM() LIMIT 1", (man_id, woman_id)) as cur:
            doc = await cur.fetchone()
        if not doc:
            await msg.reply_text(
                "🏥 فعلاً هیچ <b>دکترِ سطحِ مکسی</b> (مدرک افسانه‌ای) در امپراتوری نیست!\n"
                "بعداً دوباره /gene_permit بزن 😌", parse_mode="HTML")
            return
        doctor_id = doc[0]
        from db import get_user as _gu
        man_u = await _gu(db, man_id) or {}
        woman_u = await _gu(db, woman_id) or {}
        man_name = esc(man_u.get("first_name") or "فرعون")
        woman_name = esc(woman_u.get("first_name") or "فرعونی")
        man_genes = parse_genes(man_row)
        woman_genes = parse_genes(woman_row)
        try:
            from telegram import InlineKeyboardButton as _B, InlineKeyboardMarkup as _M
            doc_kb = _M([[
                _B("✅ صدورِ مجوز", callback_data=f"gene_req_yes_{doctor_id}_{man_id}_{woman_id}"),
                _B("❌ رد", callback_data=f"gene_req_no_{doctor_id}_{man_id}_{woman_id}")]])
            await ctx.bot.send_message(
                doctor_id,
                "🏥 <b>درخواستِ مجوزِ ازدواجِ ژنتیکی</b>\n\n"
                f"🚹 مرد: <b>{man_name}</b> — ژن‌ها: <code>{gene_code(man_genes)}</code> ({gene_breakdown(man_genes, 'male')})\n"
                f"🚺 زن: <b>{woman_name}</b> — ژن‌ها: <code>{gene_code(woman_genes)}</code> ({gene_breakdown(woman_genes, 'female')})\n\n"
                "ژنِ برترِ این دو سازگار نیست؛ به‌عنوان دکترِ «مدرک افسانه‌ای» فقط تو می‌توانی "
                "مجوزِ یک‌بارمصرف صادر کنی (۱ ساعت بعد فعال می‌شود).",
                reply_markup=doc_kb, parse_mode="HTML")
        except Exception:
            await msg.reply_text("پیام به دکتر نرفت (بلاک کرده؟) — دوباره تلاش کن /gene_permit", parse_mode="HTML")
            return
        await msg.reply_text(
            "🏥 <b>درخواستت به یک دکترِ سطحِ مکس رسید!</b>\n"
            f"اگر موافقت کند، مجوزِ یک‌بارمصرفِ ازدواج با <b>{woman_name}</b> صادر می‌شود "
            "(۱ ساعت بعد از صدور فعال می‌شود) 😌", parse_mode="HTML")
    finally:
        await db.close()


async def gene_request_decide_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    user = q.from_user
    parts = (q.data or "").split("_")  # gene_req_yes_{doc}_{man}_{woman}
    try:
        action, doctor_id, man_id, woman_id = parts[2], int(parts[3]), int(parts[4]), int(parts[5])
    except Exception:
        await q.answer("درخواست نامعتبر!", show_alert=True)
        return
    if user.id != doctor_id:
        await q.answer("این درخواست مال دکترِ دیگری است!", show_alert=True)
        return
    db = await get_db()
    try:
        await _ensure(db)
        async with db.execute("SELECT level FROM medical_certificates WHERE user_id = ?",
                              (doctor_id,)) as cur:
            lvl = await cur.fetchone()
        if not lvl or (lvl[0] or 0) < 5:
            await q.answer("فقط دکترِ «مدرک افسانه‌ای» می‌تواند مجوز بدهد!", show_alert=True)
            return
        if action == "yes":
            now = datetime.now(timezone.utc)
            # مجوزهای قبلیِ همین زوج را باطل کن و یکی تازه صادر کن
            await db.execute(
                "UPDATE gene_permits SET used_at = ? WHERE man_id = ? AND woman_id = ? AND used_at IS NULL",
                (now.isoformat(), man_id, woman_id))
            await db.execute(
                "INSERT INTO gene_permits (doctor_id, man_id, woman_id, issued_at, active_at, used_at) "
                "VALUES (?, ?, ?, ?, ?, NULL)",
                (doctor_id, man_id, woman_id, now.isoformat(),
                 (now + timedelta(hours=1)).isoformat()))
            await db.commit()
            try:
                await q.edit_message_text("✅ مجوزِ ژنتیکی صادر شد (یک‌بارمصرف — ۱ ساعت بعد فعال).",
                                          parse_mode="HTML")
            except Exception:
                pass
            for uid in (man_id, woman_id):
                try:
                    await ctx.bot.send_message(
                        uid, "🎟️ <b>مجوزِ ازدواجِ ژنتیکی صادر شد!</b>\n"
                        "یک‌بارمصرف است و <b>۱ ساعت دیگر</b> فعال می‌شود — بعد با /marry بروید!\n"
                        "🩺 دکترِ افسانه‌ای: امضای مُهر شد 😌", parse_mode="HTML")
                except Exception:
                    pass
            await q.answer("مجوز صادر شد ✅")
        else:
            try:
                await q.edit_message_text("❌ درخواست از سوی دکتر رد شد.", parse_mode="HTML")
            except Exception:
                pass
            try:
                await ctx.bot.send_message(
                    man_id, "❌ دکترِ افسانه‌ای درخواستِ مجوزِ ازدواجِ شما را <b>رد</b> کرد.\n"
                    "می‌توانی دوباره از دکترِ دیگر /gene_permit بگیری 😌", parse_mode="HTML")
            except Exception:
                pass
            await q.answer("رد شد ❌")
    finally:
        await db.close()


# ═══════════ ژنِ نوزاد ═══════════
async def child_gene_letters(db, parent_a_id, parent_b_id, child_gender):
    """پسر از بانکِ ژنِ والدِ مرد، دختر از بانکِ ژنِ والدِ زن (ژنِ برتر ← بانکِ تولیدمثل)"""
    try:
        await _ensure(db)
        pool = None
        for pid in (parent_a_id, parent_b_id):
            if not pid:
                continue
            row = await get_gene_row(db, pid)
            if row and row["gender"] == child_gender:
                genes = parse_genes(row)
                hi = highest_gene(genes, child_gender)
                if hi:
                    pool = GENE_TABLES[child_gender][hi]["repro"]
                break
        if not pool:
            pool = GENE_ORDER[child_gender]
        return [random.choice(pool) for _ in range(4)]
    except Exception as e:
        logger.warning(f"child_gene_letters: {e}")
        return [random.choice(GENE_ORDER[child_gender]) for _ in range(4)]


# ═══════════ خطِ ژنتیکِ پروفایل ═══════════
async def profile_gene_line(db, user_id):
    try:
        row = await get_gene_row(db, user_id)
        if not row or not row["gender"]:
            return " |←🧬 ژن‌ها: هنوز ثبت نشده (اولین دستور ← ثبتِ جنسیت) 😌\n"
        genes = parse_genes(row)
        hi = highest_gene(genes, row["gender"])
        return (f" |←🧬 ژن‌ها: <code>{gene_code(genes)}</code> "
                f"(برتر: <code>{hi}</code> {GENE_TABLES[row['gender']][hi]['name']}) | "
                f"{'🚹 مرد' if row['gender'] == 'male' else '🚺 زن'}\n")
    except Exception:
        return ""


# ═══════════ مانوالِ هوش مصنوعیِ فرعونی ═══════════
GENETICS_MANUAL = (
    "════════ ژنتیکِ فرعون (V203) — کامل ════════\n"
    "• هر بازیکن با ۴ ژن زاده می‌شود (ترکیبِ آزاد؛ حتی ۴ ژنِ هم‌نوع). ثبتِ جنسیت اجباری است: تا جنسیت ثبت نشود هیچ دستور/دکمه‌ای جواب نمی‌دهد؛ با اولین دستور، بات دکمهٔ «مرد/زن» می‌دهد و بعد از انتخاب، ۴ ژنِ تصادفی به او اختصاص می‌یابد. ژن‌ها در پروفایل هم نمایش داده می‌شوند.\n"
    "• ژن‌های مردان (ضعیف→قوی): آلفا A، بتا B، ماگما M، سیگما S، اوباما O، ناسا N، داعش D. ژن‌های زنان: مونو m، دی d، تری t، تترا l، طلا a، پول f، قد q (آینهٔ مردان).\n"
    "• قدرتِ نبرد فقط از ژنِ برتر: A=عادی، B=+۲٪، M=+۵٪، S=+۷٪، O=+۱۱٪، N=+۱۵٪، D=+۲۱٪ (دائمی روی شانسِ پیروزیِ نبرد). مثال: ABOM فقط +۱۱٪ از O می‌گیرد.\n"
    "• احتمالِ بیماریِ هفتگی هم از ژنِ برتر (مشترکِ دو جنس): A/m=۷۵٪، B/d=۶۷٪، M/t=۶۱٪، S/l=۵۵٪، O/a=۵۰٪، N/f=۴۵٪، D/q=۳۹٪.\n"
    "• ازدواج: سازگاریِ ژنِ برترِ دو طرف شرط است. مرد: آلفا با مونو/دی/تری؛ بتا با مونو/دی/تری/تترا؛ ماگما با مونو/دی/تری/تترا/طلا؛ سیگما با دی/تری/تترا/طلا/پول؛ اوباما با تری/تترا/طلا/پول؛ ناسا و داعش با تترا/طلا/پول/قد. زنان عینِ آینه. ناسازگار؟ مجوزِ ازدواج: دستورِ /gene_permit با ریپلای به طرف → درخواست به یک دکترِ «مدرک افسانه‌ای» (سطح مکس، تنها مرجعِ مجوز) → صدورِ مجوزِ یک‌بارمصرف که ۱ ساعت بعد فعال می‌شود و فقط برای همان شخصِ خواسته‌شده است.\n"
    "• تولیدمثل: پسر ژن‌هایش را از بانکِ ژنِ والدِ مرد می‌گیرد، دختر از والدِ زن — بر اساسِ ژنِ برترِ آن والد. بانک‌ها: آلفا/بتا→آلفا،بتا،ماگما،سیگما،اوباما | ماگما→بتا→اوباما | سیگما→ماگما،سیگما،اوباما | اوباما→ماگما→ناسا | ناسا→سیگما،اوباما،ناسا | داعش→ماگما،سیگما،اوباما،ناسا،داعش.\n"
    "• نمایشِ ژن‌ها در همه‌جا (پروفایل، پنل، مجوز) با حروفِ انگلیسیِ قابلِ کپی است — مثال: MMMO؛ تجزیه‌اش: ماگما×۳ + اوباما. دانشنامه در پزشکی ← 🧬 ژنتیک ← «ژن فرعونی چیست؟» با ۵ تب: مردان، زنان، قوانین، ازدواج و مجوز، تولیدمثل و به‌زودی‌ها (همانندسازی، جهش، بیماری‌های ژنتیکی، سرطان، بدن، رونویسی، گروهِ خونی).\n"
    "══════════════════════════════════════\n"
)
