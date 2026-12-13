"""
فرزندانِ فرعون — V214 (فرمانِ مالک)
• ورود با «فرزندان» یا دکمهٔ اجتماعی؛ پنلِ مینی‌اپ در «دیگر» (فقط متأهل‌ها)
• ساختمان‌هایِ هر فرزند خودکار: پُر شدن ← جمعِ خودکار ← ۱۵ دقیقه استراحت ← چرخهٔ ادامه
• سودِ ۴٪ روزانه از داراییِ فرزند به پدر و مادر
• کدِ ۸ رقمی + واریزِ طلا/گندم/سنگ/چوب (سقفِ ۲۰K روزانه برایِ هر ارزِ هر فرزند)
• بیماری (توقفِ ساختمان‌ها) + ژنِ برترِ فرزند ← ۱۰٪ دائمی به پدر و مادر + مرگ در پایانِ عمر
• حداکثرِ ۷ فرزندِ زنده؛ عمرِ هر فرزند ۴۰ تا ۱۰۰ روزِ تصادفی
"""
import json, random, logging
from datetime import datetime, timedelta, timezone
from telegram import Update
from telegram.ext import ContextTypes
from db import get_db, get_user, ensure_user, upgrade_cost as game_upgrade_cost, \
    production_rate as game_production_rate, BUILDING_MAX_LEVEL
from utils.keyboards import IKB, KB, safe_edit_or_reply, COLOR_GREEN, COLOR_BLUE, COLOR_RED, COLOR_YELLOW
from utils.helpers import touch_user, to_persian_num, esc, en_num
from handlers.common import respond
from config import ADMIN_ID

logger = logging.getLogger(__name__)
TEHRAN = timezone(timedelta(hours=3, minutes=30))

CHILD_MAX_ALIVE = 7
DEPOSIT_DAILY_CAP = 20_000          # برای هر ارز، برای هر فرزند
PARENT_SHARE = 0.04                 # ۴٪ روزانه
UPGRADE_BASE_COST = 3_000           # منسوخ — V215: هزینهٔ عینِ بازی
HEAL_COST_GOLD = 5_000
REST_MINUTES = 15                   # فقط استراحت — تفاوتِ تنها با ساختمانِ خودِ بازی
WORK_MINUTES = 60                   # یک چرخهٔ کار = یک ساعتِ تولیدِ عینِ بازی
CHILD_SEED_NEED = 2_000             # منسوخ — V218: ساختمان‌ها از تولد می‌چرخند
CHILD_BUILDING_MAX = 10             # سقفِ سطحِ هر ساختمانِ فرزند
# V218 (فرمانِ مالک): فقط و فقط این ۴ ساختمان — عددها عینِ فرمان 🗿
# r0/dr: تولید در دقیقه در لول ۱ و رشدِ هر لول — cap0/dcap: ظرفیتِ انبار
# costs: پایهٔ هزینهٔ ارتقاء (عادلانه و ریاضیاتی: هزینهٔ رفتن به لولِ n = base × n^1.35)
CHILD_BUILDINGS = {
    "wheat": {"name": "🌾 گندم‌سازی", "cur": "wheat", "r0": 25, "dr": 20,
              "cap0": 500, "dcap": 100, "costs": {"gold": 800, "stone": 400, "wood": 400}},
    "wood":  {"name": "🪓 چوب‌بری",   "cur": "wood",  "r0": 7,  "dr": 7,
              "cap0": 500, "dcap": 100, "costs": {"gold": 800, "stone": 300, "wheat": 300}},
    "stone": {"name": "⛰️ گنجِ سنگ",  "cur": "stone", "r0": 7,  "dr": 7,
              "cap0": 500, "dcap": 100, "costs": {"gold": 800, "wheat": 300, "wood": 300}},
    "gold":  {"name": "💎 طلاسازی",   "cur": "gold",  "r0": 10, "dr": 11,
              "cap0": 500, "dcap": 150, "costs": {"gold": 1500, "stone": 500, "wood": 500, "wheat": 500}},
}
# سازگاریِ نام‌هایِ قدیمی برایِ مهاجرتِ داده
BUILDING_TYPES = {k: (v["name"], v["cur"], k) for k, v in CHILD_BUILDINGS.items()}
_OLD_BKEY_MAP = {"farm": "wheat", "mine": "stone", "wood": "wood"}


def child_rate_per_min(bkey, lvl):
    """تولید در دقیقه — عینِ جدولِ فرمانِ مالک"""
    b = CHILD_BUILDINGS[bkey]
    return int(b["r0"] + b["dr"] * (max(1, int(lvl)) - 1))


def child_storage_cap(bkey, lvl):
    """ظرفیتِ انبارِ ساختمان"""
    b = CHILD_BUILDINGS[bkey]
    return int(b["cap0"] + b["dcap"] * (max(1, int(lvl)) - 1))


def _round10(x):
    return int(round(float(x) / 10.0) * 10)


def child_upgrade_cost(bkey, new_lvl):
    """هزینهٔ ارتقاء به new_lvl — ریاضیاتی: base × new_lvl^1.35 (گرد به ۱۰)"""
    b = CHILD_BUILDINGS[bkey]
    f = max(1.0, float(new_lvl)) ** 1.35
    return {k: _round10(v * f) for k, v in b["costs"].items()}


def child_production(bkey, lvl):
    """سازگاریِ قدیمی: تولیدِ یک چرخهٔ ۶۰ دقیقه‌ای"""
    return child_rate_per_min(bkey, lvl) * 60
FOOTER = ("📌 <b>در آینده ممکن است تغییرات یا آپدیت‌هایی صورت بگیرد و چیز‌هایی اضافه یا کم کنیم — "
          "منتظر آپدیت‌های خفنمون باشید…</b>\n"
          "<b>هر مشکل یا باگی دیدید یا انتقادی داشتید از قسمت «📂 دیگر ← رسانه و راهنما ← راهنما ← "
          "نظر دهی» به ما اعلام کنید…</b>")


def _now():
    return datetime.now(timezone.utc)


async def ensure_children_cols(db):
    cols = [
        ("code", "TEXT"), ("alive", "INTEGER DEFAULT 1"),
        ("lifespan_days", "INTEGER DEFAULT 70"), ("sick_until", "TEXT"),
        ("buildings", "TEXT DEFAULT '{}'"), ("balance", "TEXT DEFAULT '{}'"),
        ("last_tick", "TEXT"), ("last_payout", "TEXT"),
        ("deposit_day", "TEXT"), ("deposited", "TEXT DEFAULT '{}'"),
        ("genome_num", "TEXT DEFAULT '{}'"),
        ("activated", "INTEGER DEFAULT 0"), ("seeded", "TEXT DEFAULT '{}'"),
    ]
    for c, ddl in cols:
        try:
            await db.execute(f"ALTER TABLE children ADD COLUMN {c} {ddl}")
        except Exception:
            pass


def _bld_init():
    return {k: {"lvl": 1, "prog": 0.0} for k in CHILD_BUILDINGS}


def _migrate_blds(blds):
    """V218: کلیدهایِ قدیمی (farm/mine/wood) ← کلیدهایِ تازه + طلاسازیِ لولِ ۱"""
    if not isinstance(blds, dict):
        return _bld_init()
    out = {}
    for k, v in blds.items():
        nk = _OLD_BKEY_MAP.get(k, k)
        if nk in CHILD_BUILDINGS:
            out[nk] = v if isinstance(v, dict) else {"lvl": 1, "prog": 0.0}
    for k in CHILD_BUILDINGS:
        if k not in out:
            out[k] = {"lvl": 1, "prog": 0.0}
    return out


def work_minutes(lvl):
    return WORK_MINUTES  # V215: هر چرخه یک ساعتِ کارِ کامل — تولیدِ عینِ بازی


def produce_amount(lvl):
    return 0  # منسوخ — تولید از child_production(bkey, lvl)


def child_age_days(born_at):
    try:
        b = datetime.fromisoformat(str(born_at))
        if b.tzinfo is None:
            b = b.replace(tzinfo=timezone.utc)
        return max(0, int((_now() - b).total_seconds() // 86400))
    except Exception:
        return 0


async def register_new_child(db, parent_id, spouse_id, gender, is_twin=0):
    """از baby_born_job صدا زده می‌شود — کد/عمر/ساختمان‌ها/ژن + هدیهٔ دائمیِ ژنِ برتر"""
    await ensure_children_cols(db)
    code = f"{random.randint(10_000_000, 99_999_999)}"
    lifespan = random.randint(40, 100)
    genes = await _inherit_genes(db, parent_id, spouse_id)
    await db.execute(
        """INSERT INTO children (parent_id, mother_id, father_id, name, gender, born_at, is_twin,
           code, alive, lifespan_days, sick_until, buildings, balance, last_tick, last_payout,
           deposit_day, deposited, genome_num)
           VALUES (?,?,?,?,?,?,?,?,1,?,NULL,?,NULL,?,NULL,NULL,'{}',?)""",
        (parent_id, None, None, "نوزاد", gender, _now().isoformat(), is_twin,
         code, lifespan, json.dumps(_bld_init()), _now().isoformat(), json.dumps(genes)))
    await _grant_gene_bestow(db, parent_id, spouse_id, genes)
    return code, lifespan


async def _attach_newborn(db, rowid, parent_id, spouse_id):
    """baby_born_job نوزاد را ساخته — کد/عمر/ساختمان‌ها/ژنومِ عددی را می‌چسبانیم + هدیهٔ ژنِ برتر"""
    code = f"{random.randint(10_000_000, 99_999_999)}"
    lifespan = random.randint(40, 100)
    genes = await _inherit_genes(db, parent_id, spouse_id)
    await db.execute(
        "UPDATE children SET code=?, alive=1, lifespan_days=?, sick_until=NULL, buildings=?, "
        "balance='{}', last_tick=?, last_payout=NULL, deposit_day=NULL, deposited='{}', genome_num=? WHERE id=?",
        (code, lifespan, json.dumps(_bld_init()), _now().isoformat(), json.dumps(genes), int(rowid)))
    await _grant_gene_bestow(db, parent_id, spouse_id, genes)
    return code, lifespan


async def _grant_gene_bestow(db, parent_id, spouse_id, genes):
    """ژنِ برترِ نوزاد ← ۱۰٪ دائمی به پدر و مادر"""
    try:
        best_k = max(genes, key=lambda k: genes.get(k, 0)) if genes else None
        if best_k:
            await _grant_gene_share(db, parent_id, best_k, genes[best_k])
            await _grant_gene_share(db, spouse_id, best_k, genes[best_k])
    except Exception:
        pass


async def _inherit_genes(db, parent_id, spouse_id):
    """میانگینِ ژنومِ پدر و مادر ± جهشِ ۱۰-۹۵"""
    out = {}
    for uid in (parent_id, spouse_id):
        try:
            _cur = await db.execute("SELECT genome FROM users WHERE user_id=?", (uid,))
            r = await _cur.fetchone()
            if r and r[0]:
                g = json.loads(r[0])
                for k, v in (g.get("genes") or {}).items():
                    out.setdefault(k, []).append(int(v))
        except Exception:
            pass
    genes = {}
    for k in ("str", "imm", "met", "hun", "luc", "reg", "mut", "psy"):
        vals = out.get(k) or [random.randint(20, 70)]
        base = sum(vals) / len(vals)
        genes[k] = int(max(5, min(95, base + random.uniform(-15, 15))))
    return genes


async def _grant_gene_share(db, uid, gene_key, gene_val):
    """۱۰٪ قدرتِ ژنِ برترِ فرزند — دائمی، سقفِ ۹۵"""
    try:
        _cur = await db.execute("SELECT genome FROM users WHERE user_id=?", (uid,))
        r = await _cur.fetchone()
        if not r or not r[0]:
            return
        g = json.loads(r[0])
        cur_v = float((g.get("genes") or {}).get(gene_key, 50))
        g.setdefault("genes", {})[gene_key] = int(min(95.0, cur_v + 0.10 * float(gene_val)))
        await db.execute("UPDATE users SET genome=? WHERE user_id=?", (json.dumps(g), uid))
    except Exception:
        pass


async def _backfill_children(db):
    """فرزندانِ پیش از V214: کد/عمر/ساختمان‌ها/ژنومِ عددی می‌گیرند"""
    await ensure_children_cols(db)
    _cur = await db.execute("SELECT id FROM children WHERE alive=1 AND (code IS NULL OR buildings='{}')")
    rows = await _cur.fetchall()
    for r in rows:
        code = f"{random.randint(10_000_000, 99_999_999)}"
        lifespan = random.randint(40, 100)
        await db.execute(
            "UPDATE children SET code=COALESCE(code,?), lifespan_days=COALESCE(NULLIF(lifespan_days,0),?), "
            "buildings=CASE WHEN buildings='{}' THEN ? ELSE buildings END, "
            "last_tick=COALESCE(last_tick,?), genome_num=COALESCE(NULLIF(genome_num,'{}'),?) WHERE id=?",
            (code, lifespan, json.dumps(_bld_init()), _now().isoformat(), json.dumps({}), r["id"]))
        # V215: اگر چرخه‌هایِ قدیمیِ خزانه نیستند — همهٔ ارزها در seeded لحاظ شوند
        _sc = await db.execute("SELECT seeded FROM children WHERE id=?", (r["id"],))
        _srow = await _sc.fetchone()
    await db.commit()


async def _alive_children(db, uid):
    await _backfill_children(db)
    await ensure_children_cols(db)
    _cur = await db.execute(
        "SELECT * FROM children WHERE (parent_id=? OR father_id=? OR mother_id=?) AND alive=1 ORDER BY id",
        (uid, uid, uid))
    rows = await _cur.fetchall()
    return rows


def _row_dict(r):
    return {k: r[k] for k in r.keys()}


def _is_sick(child):
    su = child.get("sick_until")
    if not su:
        return False
    try:
        return _now() < datetime.fromisoformat(su)
    except Exception:
        return False


def _balance(child):
    try:
        return json.loads(child.get("balance") or "{}")
    except Exception:
        return {}


def _deposited(child):
    try:
        return json.loads(child.get("deposited") or "{}")
    except Exception:
        return {}


def _blds(child):
    try:
        b = json.loads(child.get("buildings") or "{}")
        return _migrate_blds(b if isinstance(b, dict) and b else {})
    except Exception:
        return _bld_init()


# ═══════════ پنلِ بات ═══════════
async def children_panel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    db = await get_db()
    try:
        await ensure_user(db, u.id, u.username, u.first_name)
        await touch_user(db, u.id)
        await ensure_children_cols(db)
        me = await get_user(db, u.id)
        kids = await _alive_children(db, u.id)
        await db.commit()
    finally:
        await db.close()
    if not (me and me.get("is_married")):
        await respond(update, ctx,
                      "👶 <b>پنلِ فرزندان فقط برای خانواده‌هایِ سلطنتی است!</b>\n"
                      "اول ازدواج کن (اجتماعی ← ازدواج، سطحِ ۵+)، بعد «فرزندان» را باز کن 👨‍👩‍👧",
                      KB([[IKB("💍 اجتماعی", "social_menu")], [IKB("🔙", "main_menu")]]))
        return
    lines = [f"👶 <b>پنلِ فرزندانِ فرعونی</b> 👶\n"]
    if kids:
        for ch in kids:
            c = _row_dict(ch)
            age = child_age_days(c.get("born_at"))
            sick = " 🤒 بیمار!" if _is_sick(c) else ""
            bal = _balance(c)
            bsum = sum(int(b.get("lvl", 1)) for b in _blds(c).values())
            lines.append(
                f"🧒 <b>{esc((c.get('name') or 'فرزند')[:20])}</b> ({'پسر' if c.get('gender') == 'male' else 'دختر'})"
                f" — کد: <code>{c.get('code')}</code>\n"
                f"   • عمر: {to_persian_num(age)} روز (سقفِ {to_persian_num(c.get('lifespan_days') or 70)}){sick}\n"
                f"   • ساختمان‌ها: مجموعِ سطحِ {to_persian_num(bsum)} | دارایی: "
                f"{to_persian_num(int(bal.get('gold', 0)))} طلا، {to_persian_num(int(bal.get('wheat', 0)))} گندم\n"
                f"   • سودِ ۴٪ روزانه به پدر و مادر + واریز تا ۲۰K/روزِ هر ارز\n")
    else:
        lines.append("هنوز فرزندی نداری — با «🍼 بچه‌دار شدن» قدمِ بعدیِ خانواده را بردار!\n")
    lines.append("ℹ️ فقط ساختمان، جایزهٔ روزانه و پزشکیِ فرزندان کار می‌کند. حداکثرِ ۷ فرزند.\n")
    lines.append(FOOTER)
    kb = KB([
        [IKB("🍼 بچه‌دار شدن", "reproduce_menu", COLOR_GREEN), IKB("🏗 ارتقاء ساختمانِ فرزند", "child_build_menu", COLOR_YELLOW)],
        [IKB("🏦 خزانه و دارایی", "child_treasury", COLOR_BLUE), IKB("💊 پزشکیِ فرزند", "child_heal_menu", COLOR_BLUE)],
        [IKB("💰 راهنمای واریز", "child_deposit_help", COLOR_YELLOW), IKB("🔙", "social_menu", COLOR_RED)],
    ])
    await respond(update, ctx, "\n".join(lines), kb, is_important=True)


async def child_build_menu_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    db = await get_db()
    try:
        kids = await _alive_children(db, uid)
        await db.commit()
    finally:
        await db.close()
    if not kids:
        await safe_edit_or_reply(q, "👶 فرزندی نداری — اول خانواده‌ات را بساز!", KB([[IKB("🔙", "children_menu", COLOR_RED)]]))
        return
    fa = {"gold": "طلا", "wheat": "گندم", "stone": "سنگ", "wood": "چوب"}
    rows = []
    for ch in kids[:7]:
        c = _row_dict(ch)
        blds = _blds(c)
        sick = _is_sick(c)
        rows.append([IKB(f"🧒 {esc((c.get('name') or 'فرزند')[:12])} — کدِ {c.get('code')}" + (" 🤒 بیمار" if sick else ""),
                         "child_noop", COLOR_BLUE)])
        for bkey, binfo in CHILD_BUILDINGS.items():
            b = blds.get(bkey) or {"lvl": 1, "prog": 0.0}
            lvl = int(b.get("lvl", 1))
            cap = child_storage_cap(bkey, lvl)
            prog = min(cap, float(b.get("prog", 0.0) or 0.0))
            rest = " 😴 استراحت" if b.get("rest_until") else ""
            if lvl >= CHILD_BUILDING_MAX:
                rows.append([IKB(f"{binfo['name']} — لولِ {to_persian_num(lvl)} (MAX) | {to_persian_num(child_rate_per_min(bkey, lvl))}/دقیقه | انبار {to_persian_num(int(prog))}/{to_persian_num(cap)}{rest}",
                                 "child_noop", COLOR_GREEN)])
            else:
                cost = child_upgrade_cost(bkey, lvl + 1)
                cstr = " + ".join(f"{to_persian_num(v)} {fa[k]}" for k, v in cost.items() if v)
                rows.append([IKB(f"{binfo['name']} — لولِ {to_persian_num(lvl)} | {to_persian_num(child_rate_per_min(bkey, lvl))}/دقیقه | انبار {to_persian_num(int(prog))}/{to_persian_num(cap)}{rest}",
                                 "child_noop" if sick else f"child_up_{c['id']}_{bkey}", COLOR_YELLOW),
                             IKB(f"⬆️ {cstr}", "child_noop" if sick else f"child_up_{c['id']}_{bkey}", COLOR_YELLOW)])
    rows.append([IKB("🏦 خزانه و دارایی", "child_treasury", COLOR_BLUE), IKB("🔙", "children_menu", COLOR_RED)])
    txt = ("🏗 <b>ساختمان‌هایِ فرزندان — فقط و فقط این ۴ تا 🗿</b>\n\n"
           "• 🌾 گندم‌سازی: لولِ ۱ ← ۲۵/دقیقه · انبار ۵۰۰ — هر لول +۲۰/دقیقه و +۱۰۰ انبار (مکس ۱۰)\n"
           "• 🪓 چوب‌بری: لولِ ۱ ← ۷/دقیقه · انبار ۵۰۰ — هر لول +۷ و +۱۰۰ (مکس ۱۰)\n"
           "• ⛰️ گنجِ سنگ: لولِ ۱ ← ۷/دقیقه · انبار ۵۰۰ — هر لول +۷ و +۱۰۰ (مکس ۱۰)\n"
           "• 💎 طلاسازی: لولِ ۱ ← ۱۰/دقیقه · انبار ۵۰۰ — هر لول +۱۱ و +۱۵۰ (مکس ۱۰)\n\n"
           "♻️ چرخه: انبار پر می‌شود ← خودکار به خزانهٔ فرزند می‌ریزد ← ۱۵ دقیقه استراحت ← دوباره!\n"
           "🧮 هزینهٔ ارتقاء به لولِ n = پایه × n^1.35 — عادلانه و ریاضیاتی\n"
           "🤒 فرزندِ بیمار تا درمان هیچ چرخه‌ای ندارد\n")
    await safe_edit_or_reply(q, txt, KB(rows))


async def child_upgrade_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, cid: int, bkey: str):
    q = update.callback_query
    uid = q.from_user.id
    if bkey not in CHILD_BUILDINGS:
        return
    db = await get_db()
    try:
        await ensure_children_cols(db)
        _cur = await db.execute("SELECT * FROM children WHERE id=? AND alive=1", (cid,))
        r = await _cur.fetchone()
        if not r:
            await db.commit()
            await db.close()
            await q.answer("فرزند پیدا نشد!", show_alert=True)
            return
        c = _row_dict(r)
        if c.get("parent_id") != uid and c.get("father_id") != uid and c.get("mother_id") != uid:
            await db.commit()
            await db.close()
            await q.answer("این فرزندِ تو نیست!", show_alert=True)
            return
        if _is_sick(c):
            await db.commit()
            await db.close()
            await q.answer("🤒 تا سلامتِ فرزند، هیچ ارتقایی ممکن نیست!", show_alert=True)
            return
        blds = _blds(c)
        b = blds.get(bkey) or {"lvl": 1, "prog": 0.0}
        nl = int(b.get("lvl", 1)) + 1
        if nl > int(CHILD_BUILDING_MAX):
            await db.commit()
            await db.close()
            await q.answer(f"🏰 سقفِ سطحِ ساختمانِ فرزند — {CHILD_BUILDING_MAX}!", show_alert=True)
            return
        cost = child_upgrade_cost(bkey, nl)
        me = await get_user(db, uid)
        if not me:
            await db.commit()
            await db.close()
            await q.answer("کاربر پیدا نشد!", show_alert=True)
            return
        short = {k: max(0, int(v) - int(me.get(k) or 0)) for k, v in cost.items() if v and v > int(me.get(k) or 0)}
        if short:
            await db.commit()
            await db.close()
            need = " + ".join(f"{to_persian_num(v)} { {'gold': 'طلا', 'wheat': 'گندم', 'stone': 'سنگ', 'wood': 'چوب'}[k] }" for k, v in short.items())
            await q.answer(f"💰 کم داری: {need}", show_alert=True)
            return
        for k, v in cost.items():
            if v:
                await db.execute(f"UPDATE users SET {k}=MAX(0,{k}-?) WHERE user_id=?", (v, uid))
        b["lvl"] = nl
        b["prog"] = 0.0
        blds[bkey] = b
        await db.execute("UPDATE children SET buildings=? WHERE id=?", (json.dumps(blds), cid))
        await db.commit()
    finally:
        try:
            await db.close()
        except Exception:
            pass
    await q.answer(f"🏗 ارتقاء شد — ساختمان حالا سطحِ {nl} است!")
    try:
        await child_build_menu_cb(update, ctx)
    except Exception:
        pass


async def child_heal_menu_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    db = await get_db()
    try:
        kids = await _alive_children(db, uid)
        await db.commit()
    finally:
        await db.close()
    sick_rows = []
    for ch in kids:
        c = _row_dict(ch)
        if _is_sick(c):
            sick_rows.append([IKB(f"💊 درمانِ {esc((c.get('name') or 'فرزند')[:14])} — {to_persian_num(HEAL_COST_GOLD)} طلا",
                                  f"child_heal_{c['id']}", COLOR_GREEN)])
    if not sick_rows:
        await safe_edit_or_reply(q, "✅ همهٔ فرزندان سالم‌اند — نیازی به پزشکی نیست!",
                                 KB([[IKB("🔙", "children_menu")]]))
        return
    sick_rows.append([IKB("🔙", "children_menu", COLOR_RED)])
    await safe_edit_or_reply(q, "💊 <b>پزشکیِ فرزندان</b> — تا سلامتِ کامل، ساختمان‌ها متوقف‌اند:", KB(sick_rows))


async def child_heal_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, cid: int):
    q = update.callback_query
    uid = q.from_user.id
    db = await get_db()
    try:
        _cur = await db.execute("SELECT * FROM children WHERE id=? AND alive=1", (cid,))
        r = await _cur.fetchone()
        if not r:
            await db.commit()
            await db.close()
            await q.answer("فرزند پیدا نشد!", show_alert=True)
            return
        c = _row_dict(r)
        me = await get_user(db, uid)
        if not me or (me.get("gold") or 0) < HEAL_COST_GOLD:
            await db.commit()
            await db.close()
            await q.answer(f"💰 {to_persian_num(HEAL_COST_GOLD)} طلا لازم است!", show_alert=True)
            return
        await db.execute("UPDATE users SET gold=MAX(0,gold-?) WHERE user_id=?", (HEAL_COST_GOLD, uid))
        await db.execute("UPDATE children SET sick_until=NULL WHERE id=?", (cid,))
        await db.commit()
    finally:
        try:
            await db.close()
        except Exception:
            pass
    await q.answer("💊 درمان کامل شد — ساختمان‌ها دوباره چرخیدن گرفتند!")
    try:
        await child_heal_menu_cb(update, ctx)
    except Exception:
        pass


async def child_treasury_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V215: 🏦 خزانه و دارایی — وضعیتِ خزانهٔ هر فرزند + فعال‌سازی"""
    q = update.callback_query
    uid = q.from_user.id
    db = await get_db()
    try:
        kids = await _alive_children(db, uid)
        await db.commit()
    finally:
        await db.close()
    if not kids:
        await safe_edit_or_reply(q, "👶 فرزندی نداری — اول خانواده‌ات را بساز!", KB([[IKB("🔙", "children_menu", COLOR_RED)]]))
        return
    lines = ["🏦 <b>خزانه و داراییِ فرزندان</b> 🏦\n",
             "فرزند در حالتِ عادی هیچی ندارد — خزانه‌اش از ساختمان‌ها پر می‌شود (انبار پر ← خودکار ریختن به خزانه ← ۱۵ دقیقه استراحت) یا پدر/مادر واریز کنند.\n"]
    for ch in kids:
        c = _row_dict(ch)
        bal = _balance(c)
        lines.append(f"🧒 <b>{esc((c.get('name') or 'فرزند')[:14])}</b> — کدِ <code>{c.get('code')}</code> ✅ ساختمان‌ها می‌چرخند")
        lines.append(f"   • دارایی: {to_persian_num(int(bal.get('gold', 0)))} طلا، {to_persian_num(int(bal.get('wheat', 0)))} گندم، "
                     f"{to_persian_num(int(bal.get('stone', 0)))} سنگ، {to_persian_num(int(bal.get('wood', 0)))} چوب")
        lines.append("   • واریز: <code>واریز [مقدار] طلا/گندم/سنگ/چوب به " + str(c.get("code")) + "</code> — سقفِ ۲۰K روزانه از هر ارز\n")
    lines.append("💡 سودِ ۴٪ روزانه از داراییِ خزانه به پدر و مادر می‌رسد 🗿")
    await safe_edit_or_reply(q, "\n".join(lines),
                             KB([[IKB("🏗 ارتقاء ساختمان", "child_build_menu", COLOR_YELLOW)],
                                 [IKB("💰 راهنمای واریز", "child_deposit_help", COLOR_BLUE)],
                                 [IKB("🔙", "children_menu", COLOR_RED)]]))


async def child_deposit_help_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await safe_edit_or_reply(update.callback_query,
                             "💰 <b>واریز به فرزند</b>\n\n"
                             "هر فرزند یک <b>کدِ ۸ رقمی</b> دارد. بفرست:\n"
                             "<code>واریز 5000 طلا به 12345678</code>\n"
                             "یا بدونِ مقدار (سقفِ روزانه):\n<code>واریز طلا به 12345678</code>\n\n"
                             "• ارزها: طلا / گندم / سنگ / چوب — فقط همینا!\n"
                             "• سقف: <b>۲۰K</b> از هر ارز، روزانه، برای هر فرزند\n"
                             "• داراییِ فرزند، منبعِ سودِ ۴٪ روزانهٔ توست 👨‍👩‍👧",
                             KB([[IKB("🔙", "children_menu")]]))


async def child_deposit_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE, cur_name: str, code: str, amount=None):
    """واریز [مقدار] [ارز] به [کد] — از روترِ متن"""
    u = update.effective_user
    cmap = {"طلا": "gold", "گندم": "wheat", "سنگ": "stone", "چوب": "wood"}
    ckey = cmap.get(cur_name)
    if not ckey:
        await update.message.reply_text("🗿 فقط طلا / گندم / سنگ / چوب واریز می‌شود!")
        return
    db = await get_db()
    try:
        await ensure_children_cols(db)
        _cur = await db.execute("SELECT * FROM children WHERE code=? AND alive=1", (str(code),))
        r = await _cur.fetchone()
        if not r:
            await update.message.reply_text("❓ فرزندی با این کد پیدا نشد — کدِ ۸ رقمی را از پنلِ «فرزندان» ببین.")
            return
        c = _row_dict(r)
        if c.get("parent_id") != u.id and c.get("father_id") != u.id and c.get("mother_id") != u.id:
            await update.message.reply_text("🚫 این فرزندِ تو نیست — فقط پدر و مادر واریز می‌کنند!")
            return
        today = _now().strftime("%Y-%m-%d")
        dep_day = c.get("deposit_day") or ""
        dep = _deposited(c) if dep_day == today else {}
        used = int(dep.get(ckey, 0))
        me = await get_user(db, u.id)
        have = int((me or {}).get(ckey, 0) or 0)
        amt = DEPOSIT_DAILY_CAP if amount is None else max(0, min(int(amount), DEPOSIT_DAILY_CAP))
        left = DEPOSIT_DAILY_CAP - used
        amt = min(amt, left, have)
        if amt <= 0:
            await db.commit()
            await update.message.reply_text(
                f"🚫 واریز ممکن نیست — سقفِ روزانهٔ {esc(cur_name)} برای این فرزند پر شده (۲۰K/روز) یا موجودیِ تو خالی است!")
            return
        await db.execute(f"UPDATE users SET {ckey}=MAX(0,{ckey}-?) WHERE user_id=?", (amt, u.id))
        bal = _balance(c)
        bal[ckey] = int(bal.get(ckey, 0)) + amt
        dep[ckey] = used + amt
        # V218: بدونِ گِیتِ فعال‌سازی — واریز مستقیم به خزانهٔ فرزند
        await db.execute("UPDATE children SET balance=?, deposit_day=?, deposited=? WHERE id=?",
                         (json.dumps(bal), today, json.dumps(dep), c["id"]))
        await db.commit()
        await update.message.reply_text(
            f"✅ <b>{to_persian_num(amt)} {esc(cur_name)}</b> به فرزندِ کدِ <code>{code}</code> رسید!\n"
            f"📊 امروز: {to_persian_num(used + amt)}/{to_persian_num(DEPOSIT_DAILY_CAP)} از سقفِ {esc(cur_name)}",
            parse_mode="HTML")
    finally:
        await db.close()


# ═══════════ تیکِ ۵ دقیقه‌ای: چرخهٔ ساختمان + بیماری + مرگ + سودِ روزانه ═══════════
async def children_tick(db, ctx=None):
    try:
        await ensure_children_cols(db)
        await _backfill_children(db)
        now = _now()
        _cur = await db.execute("SELECT * FROM children WHERE alive=1")
        rows = await _cur.fetchall()
        for r in rows:
            c = _row_dict(r)
            cid = c["id"]
            age = child_age_days(c.get("born_at"))
            lifespan = int(c.get("lifespan_days") or 70)
            # مرگ — همه‌چیز از بین می‌رود 🥺
            if age >= lifespan:
                await db.execute("UPDATE children SET alive=0 WHERE id=?", (cid,))
                await db.commit()
                for par in {c.get("parent_id"), c.get("father_id"), c.get("mother_id")}:
                    if par:
                        try:
                            if ctx:
                                await ctx.bot.send_message(
                                    int(par), "🕯 <b>فرزندِ شما به پایانِ عمرِ روزانه‌اش رسید و از دنیا رفت…</b> 🥺\n"
                                    f"کدِ <code>{c.get('code')}</code> با همهٔ دارایی و قدرتش به نیل سپرده شد.\n"
                                    "خداوندش بیامرزد — فرزندانِ تازه، یادگارِ او خواهند بود 🕯",
                                    parse_mode="HTML")
                        except Exception:
                            pass
                continue
            # بیماری — شانسِ کوچک در هر تیک
            sick = _is_sick(c)
            if not sick and random.random() < 0.012:
                hours = random.randint(12, 36)
                until = (now + timedelta(hours=hours)).isoformat()
                await db.execute("UPDATE children SET sick_until=? WHERE id=?", (until, cid))
                await db.commit()
                sick = True
                for par in {c.get("parent_id"), c.get("father_id"), c.get("mother_id")}:
                    if par and ctx:
                        try:
                            await ctx.bot.send_message(
                                int(par), f"🤒 <b>فرزندِ شما بیمار شد!</b> (کدِ <code>{c.get('code')}</code>)\n"
                                f"ساختمان‌هایش تا سلامت متوقف‌اند — با «فرزندان ← 💊 پزشکیِ فرزند» درمانش کن ({HEAL_COST_GOLD} طلا).",
                                parse_mode="HTML")
                        except Exception:
                            pass
            if sick:
                continue
            # V218: چرخهٔ تازه — تولیدِ پیوسته؛ انبار پر شد → خودکار به خزانهٔ فرزند → ۱۵ دقیقه استراحت
            blds = _blds(c)
            last = c.get("last_tick")
            elapsed_min = 5.0
            if last:
                try:
                    _lt = datetime.fromisoformat(last)
                    if _lt.tzinfo is None:
                        _lt = _lt.replace(tzinfo=timezone.utc)
                    elapsed_min = max(0.0, (now - _lt).total_seconds() / 60.0)
                except Exception:
                    pass
            bal = _balance(c)
            changed = False
            for bkey, binfo in CHILD_BUILDINGS.items():
                cur_key = binfo["cur"]
                b = blds.get(bkey) or {"lvl": 1, "prog": 0.0}
                if b.get("rest_until"):
                    try:
                        if now < datetime.fromisoformat(b["rest_until"]):
                            blds[bkey] = b
                            continue
                    except Exception:
                        pass
                    b.pop("rest_until", None)
                cap = child_storage_cap(bkey, b.get("lvl", 1))
                gained = child_rate_per_min(bkey, b.get("lvl", 1)) * elapsed_min
                prog = float(b.get("prog", 0.0) or 0.0) + gained
                if prog >= cap:
                    bal[cur_key] = int(bal.get(cur_key, 0)) + cap  # خودکار به خزانهٔ فرزند
                    prog = 0.0
                    b["rest_until"] = (now + timedelta(minutes=REST_MINUTES)).isoformat()
                    changed = True
                b["prog"] = round(min(prog, cap), 1)
                blds[bkey] = b
            # سودِ ۴٪ روزانه به پدر و مادر
            payout_due = True
            if c.get("last_payout"):
                try:
                    payout_due = now.date() > datetime.fromisoformat(c["last_payout"]).date()
                except Exception:
                    payout_due = True
            parents = {c.get("parent_id"), c.get("father_id"), c.get("mother_id")} - {None}
            if payout_due:
                total_gold = int(bal.get("gold", 0)) + int(bal.get("wheat", 0)) + int(bal.get("stone", 0)) + int(bal.get("wood", 0))
                share = int(total_gold * PARENT_SHARE)
                if share > 0 and parents:
                    bal["gold"] = int(bal.get("gold", 0)) - min(int(bal.get("gold", 0)), share)
                    from handlers.entity_common import grant_mortal_currencies
                    for par in parents:
                        try:
                            await grant_mortal_currencies(db, int(par), gold=max(1, share // max(1, len(parents))))
                        except Exception:
                            pass
                await db.execute("UPDATE children SET last_payout=? WHERE id=?", (now.isoformat(), cid))
                changed = True
            if changed:
                await db.execute("UPDATE children SET buildings=?, balance=?, last_tick=? WHERE id=?",
                                 (json.dumps(blds), json.dumps(bal), now.isoformat(), cid))
            else:
                await db.execute("UPDATE children SET last_tick=? WHERE id=?", (now.isoformat(), cid))
            await db.commit()
    except Exception as e:
        logger.error(f"children_tick: {e}")
        try:
            await db.commit()
        except Exception:
            pass
