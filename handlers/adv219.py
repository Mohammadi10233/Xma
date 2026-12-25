# -*- coding: utf-8 -*-
"""V219 (فرمانِ مالک) — هستهٔ مشترکِ بات + مینی‌اپ (sync sqlite3، اتصالِ کوتاه):
• آزمایشگاهِ ژنتیک: رونویسی(L21) / ترجمه(L22) / همانندسازی(L25)
• وکیل(L23) · هرمِ کوچک(L24) · تولیدات(L27) · فروشگاهِ جنگی(L29) · درختِ موجودیت(L33) · گردشگری(L34)
بیت‌المال = حسابِ فرعونِ اعظم (ADMIN_ID).
"""
import json
import random
import sqlite3
import string
import time
from datetime import datetime, timedelta, timezone

import config

DB_PATH = getattr(config, "DB_PATH", "pharaoh_empire.db")
ADMIN_ID = int(getattr(config, "ADMIN_ID", 0) or 0)
BAYT = ADMIN_ID  # بیت‌المال


def _con():
    c = sqlite3.connect(f"file:{DB_PATH}?mode=rw", uri=True, timeout=15)
    c.row_factory = sqlite3.Row
    for _col in ("last_clone", "last_tarjome"):
        try:
            c.execute(f"ALTER TABLE lab_meta ADD COLUMN {_col} TEXT")
        except Exception:
            pass
    return c


def ensure_tables(con=None):
    c = con or _con()
    try:
        c.executescript("""
CREATE TABLE IF NOT EXISTS lab_jobs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, kind TEXT NOT NULL,
  amount INTEGER DEFAULT 0, amounts TEXT DEFAULT '{}', code TEXT DEFAULT '',
  trans_level INTEGER DEFAULT 1, stage INTEGER DEFAULT 1,
  ready_at TEXT NOT NULL, done INTEGER DEFAULT 0, note TEXT DEFAULT '', created TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS lab_meta(
  user_id INTEGER PRIMARY KEY, last_ronavisi TEXT, last_clone TEXT, last_tarjome TEXT,
  trans_level INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS lawyer_members(user_id INTEGER PRIMARY KEY, since TEXT);
CREATE TABLE IF NOT EXISTS lawyer_cases(
  id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT, complainant INTEGER, accused INTEGER,
  text TEXT DEFAULT '', status TEXT DEFAULT 'open', fine_cur TEXT DEFAULT '',
  fine_amt INTEGER DEFAULT 0, reviewed_by INTEGER DEFAULT 0, verdict TEXT DEFAULT '', created TEXT);
CREATE TABLE IF NOT EXISTS lawyer_reviews(id INTEGER PRIMARY KEY AUTOINCREMENT,
  reviewer INTEGER, case_id INTEGER, month TEXT, reward TEXT DEFAULT '{}', created TEXT);
CREATE TABLE IF NOT EXISTS small_pyramid(user_id INTEGER PRIMARY KEY,
  gold INTEGER DEFAULT 0, wheat INTEGER DEFAULT 0, stone INTEGER DEFAULT 0, wood INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS productions(user_id INTEGER PRIMARY KEY,
  sword_at TEXT, shield_at TEXT, pasand_at TEXT, inv TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS war_items(user_id INTEGER PRIMARY KEY,
  super_sword INTEGER DEFAULT 0, deadly_potion INTEGER DEFAULT 0, opta_powder INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS entity_tree(user_id INTEGER PRIMARY KEY,
  bonus_pct REAL DEFAULT 0, builds INTEGER DEFAULT 0, last_at TEXT);
CREATE TABLE IF NOT EXISTS trips(id INTEGER PRIMARY KEY AUTOINCREMENT, leader INTEGER,
  members TEXT DEFAULT '[]', phase TEXT DEFAULT 'wait', city TEXT DEFAULT 'alexandria',
  started_at TEXT, phase_at TEXT, events_sent INTEGER DEFAULT 0,
  loot TEXT DEFAULT '{}', done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS trip_codes(code TEXT PRIMARY KEY, trip_id INTEGER, used INTEGER DEFAULT 0);
""")
        c.commit()
    except Exception:
        pass
    finally:
        if con is None:
            c.close()


def _lvl(uid, player_level):
    """سطحِ مؤثر — فرعونِ اعظم از همهٔ گیت‌ها عبور می‌کند (فرمانِ مالک: «با اکانتِ من تست کن»)"""
    try:
        if int(uid) == ADMIN_ID:
            return 999
        return int(player_level or 1)
    except Exception:
        return 1


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat()


def _user(con, uid):
    return con.execute("SELECT * FROM users WHERE user_id=?", (int(uid),)).fetchone()


def _add_bayt(con, cur_key, amt):
    if BAYT and amt > 0:
        con.execute(f"UPDATE users SET {cur_key}={cur_key}+? WHERE user_id=?", (int(amt), BAYT))


def _gen_code(n=20):
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=n))


# ═══════════════ ۱) آزمایشگاهِ ژنتیک ═══════════════
RONAVISI_CD_H = 6   # V220: فرمانِ مالک
CLONE_CD_H = 9      # V220: همانندسازی
TARJOME_CD_H = 5    # V220: ترجمه
TRANS_TABLE = {1: (1, 50), 2: (2, 41), 3: (4, 29), 4: (5, 13)}  # lvl → (کاهش٪, احتمال٪)
CLONE_TABLE = {1: (1, 55), 2: (3, 46), 3: (6, 39), 4: (11, 27), 5: (15, 12)}  # lvl → (کاهش٪, احتمال٪)


# V236 (فرمانِ مالک — پرامپتِ اصلیِ ژنتیک): سطحِ کارها پس از ساختِ خودکار تعیین می‌شود؛
# کاربر هرگز سطح انتخاب نمی‌کند. احتمال‌ها دقیقاً از پرامپت: کلون ۶ سطح، ترجمه ۵ سطح.
CLONE_LVL_WEIGHTS = {1: 55, 2: 46, 3: 39, 4: 27, 5: 12, 6: 4}   # سطحِ ۶ = دنا می‌سوزد!
TARJOME_LVL_WEIGHTS = {1: 50, 2: 41, 3: 29, 4: 13, 5: 2}        # سطحِ ۵ = رنا کلاً خراب می‌شود


def _auto_clone_level():
    """دنا ساخته شد → یاخته‌ها خودشان سطحِ خطا را رقم می‌زنند (جدولِ پرامپتِ مالک)"""
    return random.choices(list(CLONE_LVL_WEIGHTS), weights=list(CLONE_LVL_WEIGHTS.values()))[0]


def _auto_tarjome_level():
    """رنا ساخته شد → سطحِ دقتِ ترجمه‌اش خودکار قلم می‌خورد (جدولِ پرامپتِ مالک)"""
    return random.choices(list(TARJOME_LVL_WEIGHTS), weights=list(TARJOME_LVL_WEIGHTS.values()))[0]


def lab_status(uid):
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return None
        meta = con.execute("SELECT * FROM lab_meta WHERE user_id=?", (int(uid),)).fetchone()
        jobs = [dict(r) for r in con.execute(
            "SELECT * FROM lab_jobs WHERE user_id=? AND done=0 ORDER BY ready_at", (int(uid),)).fetchall()]
        def _cd_left(col, hours):
            if not meta or not meta[col]:
                return 0.0
            try:
                t = datetime.fromisoformat(meta[col])
                if t.tzinfo is None:
                    t = t.replace(tzinfo=timezone.utc)
                return max(0.0, hours - (_now() - t).total_seconds() / 3600.0)
            except Exception:
                return 0.0
        return {"level": _lvl(uid, u["player_level"]), "gold": int(u["gold"] or 0),
                "wheat": int(u["wheat"] or 0), "stone": int(u["stone"] or 0),
                "wood": int(u["wood"] or 0), "credit": int(u["credit"] or 0),
                "jobs": jobs, "cd_left_h": round(_cd_left("last_ronavisi", RONAVISI_CD_H), 1),
                "clone_cd_h": round(_cd_left("last_clone", CLONE_CD_H), 1),
                "tarjome_cd_h": round(_cd_left("last_tarjome", TARJOME_CD_H), 1),
                "trans_level": int((meta or {"trans_level": 1})["trans_level"] or 1)}
    finally:
        con.close()


def ronavisi_start(uid):
    """L21+ — کپیِ کلِ طلا: ۵۰٪ حذف، ۲۵٪ خطا، ۱۰٪ بیت‌المال، ۵٪ مالیاتِ کار، ۱۰٪ قفلِ نزدِ کد"""
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return {"ok": False, "msg": "کاربر پیدا نشد"}
        if _lvl(uid, u["player_level"]) < 21:
            return {"ok": False, "msg": "🔒 رونویسی از لولِ ۲۱ باز می‌شود"}
        g = int(u["gold"] or 0)
        if g < 1000:
            return {"ok": False, "msg": "💰 حداقلِ ۱٬۰۰۰ طلا برایِ رونویسی لازم است"}
        meta = con.execute("SELECT last_ronavisi FROM lab_meta WHERE user_id=?", (int(uid),)).fetchone()
        if meta and meta["last_ronavisi"]:
            try:
                lr = datetime.fromisoformat(meta["last_ronavisi"])
                if lr.tzinfo is None:
                    lr = lr.replace(tzinfo=timezone.utc)
                left = RONAVISI_CD_H * 3600 - (_now() - lr).total_seconds()
                if left > 0:
                    h, m = int(left // 3600), int(left % 3600 // 60)
                    return {"ok": False, "msg": f"⏳ کول‌داونِ رونویسی (۶ ساعت): {h} ساعت و {m} دقیقه مانده"}
            except Exception:
                pass
        mins = random.randint(70, 140)
        ready = _now() + timedelta(minutes=mins)
        code = _gen_code(20)
        con.execute("BEGIN IMMEDIATE")
        con.execute("INSERT INTO lab_jobs (user_id, kind, amount, code, ready_at, note, created)"
                    " VALUES (?,?,?,?,?,?,?)",
                    (int(uid), "ronavisi", g, code, _iso(ready),
                     f"کپیِ {g} طلا — ۵۰٪ حذف، ۲۵٪ خطا، ۱۰٪ بیت‌المال، ۵٪ مالیات، ۱۰٪ قفل", _iso(_now())))
        con.execute("UPDATE lab_meta SET last_ronavisi=? WHERE user_id=?",
                    (_iso(_now()), int(uid)))
        if not con.execute("SELECT 1 FROM lab_meta WHERE user_id=?", (int(uid),)).fetchone():
            con.execute("INSERT INTO lab_meta (user_id, last_ronavisi) VALUES (?,?)", (int(uid), _iso(_now())))
        con.commit()
        return {"ok": True, "msg": f"🧬 رونویسی آغاز شد! RNAِ پیام‌رسان، نسخهٔ خامِ {g:,} طلا را برمی‌دارد — {mins} دقیقه · 🔑 کدِ: {code}"}
    finally:
        con.close()


def _ronavisi_deliver(con, job):
    """تحویلِ رونویسی — تقسیمِ کپی: ۵۰٪ حذف، ۲۵٪ خطا، ۱۰٪ بیت‌المال، ۵٪ مالیات، ۱۰٪ قفل"""
    g = int(job["amount"])
    bayt = int(g * 0.10)
    tax = int(g * 0.05)
    locked = int(g * 0.10)
    _add_bayt(con, "gold", bayt)
    new_code = _gen_code(20)
    mins = random.randint(25, 60)
    _tlvl = _auto_tarjome_level()  # V236: سطحِ ترجمهٔ این رنا خودکارِ قلم می‌خورد
    con.execute("INSERT INTO lab_jobs (user_id, kind, amount, code, trans_level, ready_at, note, created)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (int(job["user_id"]), "tarjome", locked, new_code, _tlvl,
                 _iso(_now() + timedelta(minutes=mins)),
                 f"رنایِ قفل‌شدهٔ {locked:,} طلا — آمادهٔ ترجمه", _iso(_now())))
    con.execute("UPDATE lab_jobs SET done=1 WHERE id=?", (int(job["id"]),))
    return (f"🧬 <b>رونویسی کامل شد — RNAِ پیام‌رسانِ فرعونی!</b>\n\n"
            f"<i>«ویرایشگر، نسخهٔ خام را با بی‌رحمی ویرایش می‌کند؛ چیزی که می‌ماند، می‌ماند.»</i>\n\n"
            f"📊 <b>دفترِ ویرایشِ نسخهٔ {g:,} طلا:</b>\n"
            f"   🗑 ۵۰٪ حذف شد ({g*50//100:,}) — اینترون‌هایِ زاید\n"
            f"   ⚠️ ۲۵٪ در خطا گم شد ({g*25//100:,}) — تایپوگرافیِ ژن‌ها!\n"
            f"   🏛 ۱۰٪ به بیت‌المال رفت ({bayt:,})\n"
            f"   🧾 ۵٪ مالیاتِ کارِ آزمایشگاه ({tax:,})\n"
            f"   🔒 ۱۰٪ اگزونِ قفل‌شده ({locked:,}) — 🔑 کدِ: <code>{new_code}</code>\n\n"
            f"🎲 سطحِ دقتِ ترجمهٔ این رنا «خودکار» قلم خورد: <b>سطحِ {_tlvl}</b>"
            + (" — ریبوزوم بی‌نقص نشسته! 😌" if _tlvl <= 2 else " — یاخته‌ها بی‌حوصله بودند… 🗿") + "\n"
            f"⏳ <b>ترجمه</b> این رنا {mins} دقیقهٔ دیگر آماده است — از دکمهٔ «ترجمه‌هایِ آماده» یا <code>/tarjome {new_code}</code> 📜")


def tarjome_pick(uid):
    """فهرستِ رناهایِ قفلِ قابلِ ترجمه (V235fix: فقط kind='tarjome' — رونویسیِ خام ترجمه نمی‌شود؛
    وگرنه در stage=2 گیر می‌کرد و طلایش برای همیشه می‌سوخت!)"""
    con = _con()
    try:
        ensure_tables(con)
        rows = con.execute(
            "SELECT * FROM lab_jobs WHERE user_id=? AND done=0 AND ready_at<=? AND kind='tarjome' ORDER BY created",
            (int(uid), _iso(_now()))).fetchall()
        out = []
        for r in rows:
            out.append({"id": r["id"], "kind": "tarjome", "code": r["code"],
                        "label": f"🔒 رنایِ قفلِ {int(r['amount']):,} طلا (کدِ {r['code'][:8]}…)"})
        return out
    finally:
        con.close()


def tarjome_start(uid, code_or_id, trans_level=None):
    """L22+ — ترجمهٔ رنایِ قفل؛ V236: سطحِ ترجمه از خودِ رنا می‌آید (سطحِ خودکارِ لحظهٔ ساخت) —
    پارامترِ trans_level فقط برایِ سازگاریِ قدیمی و نادیده گرفته می‌شود"""
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return {"ok": False, "msg": "کاربر پیدا نشد"}
        if _lvl(uid, u["player_level"]) < 22:
            return {"ok": False, "msg": "🔒 ترجمه از لولِ ۲۲ باز می‌شود"}
        con.execute("BEGIN IMMEDIATE")
        job = None
        if code_or_id:
            txt = str(code_or_id).strip().upper()
            if txt.isdigit():
                job = con.execute("SELECT * FROM lab_jobs WHERE id=? AND user_id=? AND done=0",
                                  (int(txt), int(uid))).fetchone()
            else:
                job = con.execute("SELECT * FROM lab_jobs WHERE user_id=? AND done=0 AND code LIKE ?",
                                  (int(uid), txt[:8] + "%")).fetchone()
        if not job:
            con.rollback()
            return {"ok": False, "msg": "❌ رنایِ قفلِ قابلِ ترجمه با این کد پیدا نشد"}
        if job["kind"] != "tarjome":
            # V235fix: فقط رنا (خروجیِ رونویسی) ترجمه می‌شود — نه رونویسیِ خام
            con.rollback()
            return {"ok": False, "msg": "❌ این کار ترجمه‌پذیر نیست — رنایِ قفلِ خروجیِ رونویسی را ترجمه کن"}
        if job["ready_at"] > _iso(_now()):
            con.rollback()
            return {"ok": False, "msg": "⏳ هنوز آماده نیست"}
        meta3 = con.execute("SELECT last_tarjome FROM lab_meta WHERE user_id=?", (int(uid),)).fetchone()
        if meta3 and meta3["last_tarjome"]:
            try:
                lt = datetime.fromisoformat(meta3["last_tarjome"])
                if lt.tzinfo is None:
                    lt = lt.replace(tzinfo=timezone.utc)
                left = TARJOME_CD_H * 3600 - (_now() - lt).total_seconds()
                if left > 0:
                    h, m = int(left // 3600), int(left % 3600 // 60)
                    con.rollback()
                    return {"ok": False, "msg": f"⏳ کول‌داونِ ترجمه (۵ ساعت): {h} ساعت و {m} دقیقه مانده"}
            except Exception:
                pass
        mins = random.randint(25, 60)
        ready = _now() + timedelta(minutes=mins)
        trans_level = int(job["trans_level"] or 1)  # V236: سطحِ خودکارِ لحظهٔ ساختِ رنا
        con.execute("UPDATE lab_jobs SET stage=2, ready_at=?, note=? WHERE id=?",
                    (_iso(ready), f"ترجمهٔ سطحِ {trans_level} در جریان — {mins} دقیقه", int(job["id"])))
        con.execute("INSERT INTO lab_meta (user_id, last_tarjome) VALUES (?,?)"
                    " ON CONFLICT(user_id) DO UPDATE SET last_tarjome=?",
                    (int(uid), _iso(_now()), _iso(_now())))
        con.commit()
        return {"ok": True, "msg": f"📜 ترجمهٔ سطحِ {trans_level} آغاز شد! ریبوزومِ فرعونی رنا را کدگشایی می‌کند — {mins} دقیقه"}
    finally:
        con.close()


def _tarjome_deliver(con, job):
    amt = int(job["amount"])
    lvl = int(job["trans_level"] or 1)
    if lvl == 5:
        roll = random.uniform(0, 100)
        if roll < 2.0:
            con.execute("UPDATE lab_jobs SET done=1 WHERE id=?", (int(job["id"]),))
            return "💀 ترجمهٔ سطحِ ۵ خراب شد — رنایِ ذخیره‌شده برایِ همیشه از بین رفت! 😑"
        payout = amt
        msg_tail = "✅ ترجمهٔ بی‌نقص!"
    else:
        cut_pct, chance = TRANS_TABLE[lvl]
        if random.uniform(0, 100) < chance:
            loss = int(amt * cut_pct / 100.0)
            payout = amt - loss
            msg_tail = f"⚠️ خطایِ ترجمه — {cut_pct}٪ کم شد (سطحِ {lvl})"
        else:
            payout = amt
            msg_tail = "✅ ترجمهٔ تمیز!"
    con.execute("UPDATE users SET gold=gold+? WHERE user_id=?", (int(payout), int(job["user_id"])))
    con.execute("UPDATE lab_jobs SET done=1 WHERE id=?", (int(job["id"]),))
    return (f"📜 <b>ترجمه تمام شد — ریبوزوم کارش را کرد!</b>\n\n"
            f"💰 <b>{payout:,} طلا</b> به خزانه‌ات ریخته شد\n{msg_tail}\n\n"
            f"<i>«هر کدِ قفل‌شده، روزی ترجمه می‌شود؛ سؤال این است که با چند خطا» — سنگ‌نوشتهٔ آزمایشگاه 🗿</i>")


def hamanandsazi_start(uid, clone_level=None):
    """L25+ — همانندسازی؛ V236: سطحِ خطایِ یاخته‌ها پس از ساختِ دنا «خودکار» تعیین می‌شود
    (جدولِ احتمالِ پرامپتِ مالک) — پارامترِ clone_level قدیمی نادیده گرفته می‌شود"""
    clone_level = _auto_clone_level()
    """L25+ — همانندسازیِ طلا/گندم/چوب/سنگ/اعتبار؛ DNA + بررسیِ یاخته‌ها"""
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return {"ok": False, "msg": "کاربر پیدا نشد"}
        if _lvl(uid, u["player_level"]) < 25:
            return {"ok": False, "msg": "🔒 همانندسازی از لولِ ۲۵ باز می‌شود"}
        try:
            clone_level = max(1, min(6, int(clone_level or 1)))
        except Exception:
            clone_level = 1
        meta2 = con.execute("SELECT last_clone FROM lab_meta WHERE user_id=?", (int(uid),)).fetchone()
        if meta2 and meta2["last_clone"]:
            try:
                lc = datetime.fromisoformat(meta2["last_clone"])
                if lc.tzinfo is None:
                    lc = lc.replace(tzinfo=timezone.utc)
                left = CLONE_CD_H * 3600 - (_now() - lc).total_seconds()
                if left > 0:
                    h, m = int(left // 3600), int(left % 3600 // 60)
                    return {"ok": False, "msg": f"⏳ کول‌داونِ همانندسازی (۹ ساعت): {h} ساعت و {m} دقیقه مانده"}
            except Exception:
                pass
        snap = {"gold": int(u["gold"] or 0), "wheat": int(u["wheat"] or 0),
                "stone": int(u["stone"] or 0), "wood": int(u["wood"] or 0),
                "credit": int(u["credit"] or 0)}
        if snap["gold"] + snap["wheat"] + snap["stone"] + snap["wood"] + snap["credit"] < 5000:
            return {"ok": False, "msg": "🧪 دارایی برایِ همانندسازی خیلی کم است (حداقلِ مجموعِ ۵K)"}
        mins = random.randint(135, 244)
        con.execute("BEGIN IMMEDIATE")
        con.execute("INSERT INTO lab_jobs (user_id, kind, amounts, trans_level, stage, ready_at, note, created)"
                    " VALUES (?,?,?,?,?,?,?,?)",
                    (int(uid), "clone", json.dumps(snap), clone_level, 1,
                     _iso(_now() + timedelta(minutes=mins)),
                     f"همانندسازیِ ۵ ارز — سطحِ {clone_level} — {mins} دقیقه تا DNA، بعد ۴۰ دقیقه بررسیِ یاخته‌ها",
                     _iso(_now())))
        con.execute("INSERT INTO lab_meta (user_id, last_clone) VALUES (?,?)"
                    " ON CONFLICT(user_id) DO UPDATE SET last_clone=?",
                    (int(uid), _iso(_now()), _iso(_now())))
        con.commit()
        return {"ok": True, "msg": (f"🧪 همانندسازی آغاز شد! دو هلیسِ دنا باز شدند — DNA بعدِ {mins} دقیقه، سپس 🔬 ۴۰ دقیقه بررسیِ یاخته‌ها\n"
                                    f"🎲 سطحِ خطایِ یاخته‌ها همین لحظه «خودکار» رقم خورد: <b>سطحِ {clone_level}</b>"
                                    + (" — امید که دنا نسوزد! 😌" if clone_level >= 5 else ""))}
    finally:
        con.close()


def _clone_deliver(con, job):
    snap = json.loads(job["amounts"] or "{}")
    lvl = int(job["trans_level"] or 1)
    total = sum(int(v) for v in snap.values())
    lost = int(total * 0.50)
    bayt_amt = int(total * 0.30)
    cand = {k: int(v * 0.20) for k, v in snap.items()}
    for k, v in cand.items():
        if v > 0:
            _add_bayt(con, k, int(v * 0.30 / 0.20 * 0.30) if False else 0)  # بیت‌المال پایین حساب می‌شود
    # بیت‌المال: ۳۰٪ از کلِ هر ارز
    for k, v in snap.items():
        b = int(v * 0.30)
        if b > 0:
            _add_bayt(con, k, b)
    if job["stage"] == 1:
        # فازِ DNA تمام → ۴۰ دقیقه بررسیِ یاخته‌ها
        con.execute("UPDATE lab_jobs SET stage=2, ready_at=?, note=? WHERE id=?",
                    (_iso(_now() + timedelta(minutes=40)),
                     "🔬 بررسیِ یاخته‌ها (۴۰ دقیقه) — اگر بدونِ خطا باشد ۲۰٪ می‌رسد", int(job["id"])))
        return (f"🧪 <b>DNA ساخته شد!</b>\n\n"
                f"<i>«دنا تازه دو نیم شد؛ حالا یاخته‌ها باید حرفِ آخر را بزنند»</i>\n\n"
                f"📊 دفترِ همانندسازیِ {total:,}:\n"
                f"   🗑 ۵۰٪ هدر رفت ({lost:,}) — نیم‌رشته‌هایِ شکسته\n"
                f"   🏛 ۳۰٪ به بیت‌المال رفت ({bayt_amt:,})\n"
                f"   🔬 ۴۰ دقیقهٔ دیگر بررسیِ یاخته‌ها تمام می‌شود — سهمِ تو ۲۰٪ است")
    # فازِ ۲: نتیجهٔ یاخته‌ها
    if lvl == 6:
        con.execute("UPDATE lab_jobs SET done=1 WHERE id=?", (int(job["id"]),))
        return ("💀 <b>یاخته‌ها خطایِ کامل دادند — دنا سوخت!</b>\n\n"
                "<i>«سطحِ ۶ بازی با آتش است؛ این‌بار آتش بازیگرِ اصلی بود» 😑\n"
                "از دست رفتنِ همهٔ نسخه — هیچی به تو نرسید. دفعهٔ بعد محتاط‌تر! 🗿</i>")
    cut_pct, chance = CLONE_TABLE[lvl]
    if random.uniform(0, 100) < chance:
        parts = []
        for k, v in cand.items():
            pay = int(v * (100 - cut_pct) / 100.0)
            if pay > 0:
                con.execute(f"UPDATE users SET {k}={k}+? WHERE user_id=?", (pay, int(job["user_id"])))
                parts.append(f"{k}: +{pay:,}")
        con.execute("UPDATE lab_jobs SET done=1 WHERE id=?", (int(job["id"]),))
        return (f"🔬 <b>یاخته‌ها {cut_pct}٪ خطا دادند (سطحِ {lvl})</b>\n\n"
                f"<i>«کپی، همیشه کمی از خودش را می‌بازد»</i> — سهمِ نهاییِ تو:\n" + " · ".join(parts))
    parts = []
    for k, v in cand.items():
        if v > 0:
            con.execute(f"UPDATE users SET {k}={k}+? WHERE user_id=?", (int(v), int(job["user_id"])))
            parts.append(f"{k}: +{v:,}")
    con.execute("UPDATE lab_jobs SET done=1 WHERE id=?", (int(job["id"]),))
    return ("🔬 <b>بررسیِ یاخته‌ها بدونِ خطا — سهمِ کاملِ ۲۰٪!</b>\n\n"
            "<i>«کمتر از یک‌بار در هزار، دنا بی‌خطا همانند می‌شود؛ تو آنِ یک‌بار بودی» 😌🔥</i>\nسهمِ تو:\n"
            + " · ".join(parts))


def lab_deliver_ready(uid):
    """تحویلِ همهٔ کارهایِ آمادهٔ آزمایشگاه — خروجی: [متن‌ها]"""
    con = _con()
    try:
        ensure_tables(con)
        rows = con.execute("SELECT * FROM lab_jobs WHERE user_id=? AND done=0 AND ready_at<=?",
                           (int(uid), _iso(_now()))).fetchall()
        msgs = []
        for j in rows:
            try:
                if j["kind"] == "ronavisi":
                    if j["stage"] == 1:
                        con.execute("BEGIN IMMEDIATE")
                        msgs.append(_ronavisi_deliver(con, j))
                        con.commit()
                elif j["kind"] == "tarjome":
                    if j["stage"] == 2:
                        con.execute("BEGIN IMMEDIATE")
                        msgs.append(_tarjome_deliver(con, j))
                        con.commit()
                elif j["kind"] == "clone":
                    con.execute("BEGIN IMMEDIATE")
                    msgs.append(_clone_deliver(con, j))
                    con.commit()
            except Exception as e:
                try:
                    con.rollback()
                except Exception:
                    pass
                msgs.append(f"⚠️ خطایِ آزمایشگاه: {str(e)[:80]}")
        return msgs
    finally:
        con.close()


# ═══════════════ ۲) وکیل (L23) ═══════════════
LAWYER_FEE = {"gold": 100_000, "wheat": 100_000}
LAWYER_FINE_CAP = 250_000
REVIEW_REWARD = (5_000, 20_000)


def lawyer_status(uid):
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return None
        member = con.execute("SELECT * FROM lawyer_members WHERE user_id=?", (int(uid),)).fetchone()
        if member:
            _lv = _user(con, uid)
            credit = int(_lv["credit"] or 0) if _lv else 0
        cases_open = [dict(r) for r in con.execute(
            "SELECT * FROM lawyer_cases WHERE status='open' ORDER BY id DESC LIMIT 20").fetchall()]
        my_cases = [dict(r) for r in con.execute(
            "SELECT * FROM lawyer_cases WHERE complainant=? OR accused=? ORDER BY id DESC LIMIT 10",
            (int(uid), int(uid))).fetchall()]
        reviewed = con.execute("SELECT COUNT(*) c FROM lawyer_reviews WHERE reviewer=?",
                               (int(uid),)).fetchone()["c"]
        month = _now().strftime("%Y-%m")
        my_month = con.execute("SELECT COUNT(*) c FROM lawyer_reviews WHERE reviewer=? AND month=?",
                               (int(uid), month)).fetchone()["c"]
        return {"level": _lvl(uid, u["player_level"]), "is_lawyer": bool(member),
                "open_cases": cases_open, "my_cases": my_cases,
                "reviews_total": reviewed, "reviews_month": my_month,
                "fee": LAWYER_FEE, "balances": {"gold": int(u["gold"] or 0), "wheat": int(u["wheat"] or 0)}}
    finally:
        con.close()


def lawyer_join(uid):
    """مدرک: لایسنسِ وکیلی — L23+ و پرداختِ هزینه"""
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return {"ok": False, "msg": "کاربر پیدا نشد"}
        if _lvl(uid, u["player_level"]) < 23:
            return {"ok": False, "msg": "🔒 وکیل شدن از لولِ ۲۳ باز می‌شود"}
        if con.execute("SELECT 1 FROM lawyer_members WHERE user_id=?", (int(uid),)).fetchone():
            return {"ok": False, "msg": "✅ تو از قبل وکیلِ رسمیِ امپراتوری هستی"}
        short = {k: v for k, v in LAWYER_FEE.items() if int(u[k] or 0) < v}
        if short:
            need = " + ".join(f"{v:,} {k}" for k, v in short.items())
            return {"ok": False, "msg": f"💰 مدرکِ وکیلی: کم داری — {need}"}
        con.execute("BEGIN IMMEDIATE")
        for k, v in LAWYER_FEE.items():
            con.execute(f"UPDATE users SET {k}={k}-? WHERE user_id=?", (v, int(uid)))
            _add_bayt(con, k, v)
        con.execute("INSERT OR IGNORE INTO lawyer_members (user_id, since) VALUES (?,?)",
                    (int(uid), _iso(_now())))
        con.commit()
        return {"ok": True, "msg": "⚖️ مدرکِ وکیلی پذیرفته شد — تو وکیلِ رسمیِ امپراتوری شدی!"}
    finally:
        con.close()


def lawyer_file_case(complainant, accused, text):
    """ثبتِ شکایت (از ریپلایِ بات یا فرمِ مینی‌اپ)"""
    con = _con()
    try:
        ensure_tables(con)
        cu = _user(con, complainant)
        au = _user(con, accused)
        if not cu or not au:
            return {"ok": False, "msg": "طرفِ شکایت پیدا نشد"}
        if int(complainant) == int(accused):
            return {"ok": False, "msg": "شکایت از خودت؟ 🗿"}
        text = (text or "").strip()[:500]
        if len(text) < 10:
            return {"ok": False, "msg": "متنِ شکایت باید حداقلِ ۱۰ کاراکتر باشد (حداکثر ۵۰۰)"}
        code = _gen_code(8)
        con.execute("INSERT INTO lawyer_cases (code, complainant, accused, text, created)"
                    " VALUES (?,?,?,?,?)",
                    (code, int(complainant), int(accused), text, _iso(_now())))
        con.commit()
        return {"ok": True, "msg": f"📄 شکایتِ {code} ثبت شد — وکیل‌ها بررسی می‌کنند", "code": code}
    finally:
        con.close()


def lawyer_review(uid, case_id, fine_cur=None, fine_amt=0, verdict="", escalate=False):
    """بررسیِ وکیل: جریمهٔ ارزی (سقف ۲۵۰K از هر ارز) از یک طرف به طرفِ دیگر + پاداشِ بررسی"""
    con = _con()
    try:
        ensure_tables(con)
        if not con.execute("SELECT 1 FROM lawyer_members WHERE user_id=?", (int(uid),)).fetchone():
            return {"ok": False, "msg": "⚖️ فقط وکیل‌هایِ رسمی می‌توانند بررسی کنند"}
        case = con.execute("SELECT * FROM lawyer_cases WHERE id=?", (int(case_id),)).fetchone()
        if not case:
            return {"ok": False, "msg": "پرونده پیدا نشد"}
        if case["status"] != "open":
            return {"ok": False, "msg": "این پرونده بسته شده است"}
        fine_amt = max(0, min(LAWYER_FINE_CAP, int(fine_amt or 0)))
        fine_msg = ""
        if fine_cur in ("gold", "wheat", "stone", "wood") and fine_amt > 0:
            con.execute("BEGIN IMMEDIATE")
            who = int(case["accused"]) if (verdict or "guilty") == "guilty" else int(case["complainant"])
            other = int(case["complainant"]) if who == int(case["accused"]) else int(case["accused"])
            w = _user(con, who)
            have = int(w[fine_cur] or 0) if w else 0
            pay = min(have, fine_amt)
            if pay > 0:
                con.execute(f"UPDATE users SET {fine_cur}=max(0,{fine_cur}-?) WHERE user_id=?", (pay, who))
                con.execute(f"UPDATE users SET {fine_cur}={fine_cur}+? WHERE user_id=?", (pay, other))
            fine_msg = f"⚖️ جریمه: {pay:,} {fine_cur} از {'متهم' if verdict == 'guilty' else 'شاکی'} به طرفِ مقابل"
        con.execute("UPDATE lawyer_cases SET status='closed', fine_cur=?, fine_amt=?, reviewed_by=?, verdict=? WHERE id=?",
                    (fine_cur or "", fine_amt, int(uid), verdict or "", int(case_id)))
        g = random.randint(*REVIEW_REWARD)
        w = random.randint(*REVIEW_REWARD)
        con.execute("UPDATE users SET gold=gold+?, wheat=wheat+? WHERE user_id=?", (g, w, int(uid)))
        con.execute("INSERT INTO lawyer_reviews (reviewer, case_id, month, reward, created) VALUES (?,?,?,?,?)",
                    (int(uid), int(case_id), _now().strftime("%Y-%m"), json.dumps({"gold": g, "wheat": w}), _iso(_now())))
        con.commit()
        return {"ok": True, "msg": f"✅ پرونده بررسی شد — پاداشِ بررسی: {g:,} طلا + {w:,} گندم" + (("\n" + fine_msg) if fine_msg else "")}
    finally:
        con.close()


def lawyer_leaderboard():
    """لیدربوردِ ماهانهٔ بررسی‌ها"""
    con = _con()
    try:
        ensure_tables(con)
        month = _now().strftime("%Y-%m")
        rows = con.execute(
            "SELECT reviewer, COUNT(*) c FROM lawyer_reviews WHERE month=? GROUP BY reviewer ORDER BY c DESC LIMIT 10",
            (month,)).fetchall()
        out = []
        for r in rows:
            u = _user(con, r["reviewer"])
            out.append({"uid": r["reviewer"], "name": (u["first_name"] if u else "وکیل"), "count": int(r["c"])})
        return out
    finally:
        con.close()


def lawyer_monthly_prize(ctx_bot=None):
    """اولِ ماه: جایزهٔ نفرِ اولِ ماهِ قبل — 175K طلا، 200K گندم، 20K سنگ و چوب، 250 اعتبار، 2K XP"""
    con = _con()
    try:
        ensure_tables(con)
        last = (_now() - timedelta(days=1)).strftime("%Y-%m")
        top = con.execute(
            "SELECT reviewer, COUNT(*) c FROM lawyer_reviews WHERE month=? GROUP BY reviewer ORDER BY c DESC LIMIT 1",
            (last,)).fetchone()
        if not top:
            return None
        con.execute("BEGIN IMMEDIATE")
        con.execute("UPDATE users SET gold=gold+175000, wheat=wheat+200000, stone=stone+20000,"
                    " wood=wood+20000, credit=credit+250 WHERE user_id=?", (int(top["reviewer"]),))
        con.execute("UPDATE users SET player_xp=player_xp+2000 WHERE user_id=?", (int(top["reviewer"]),))
        con.commit()
        return {"uid": int(top["reviewer"]), "count": int(top["c"]), "month": last}
    except Exception:
        try:
            con.rollback()
        except Exception:
            pass
        return None
    finally:
        con.close()


# ═══════════════ ۳) هرمِ کوچک (L24) ═══════════════
PYR_BUILD = {"gold": 3_000_000, "wheat": 3_000_000, "stone": 4_000_000}
PYR_CAP = {"gold": 500_000_000, "wheat": 600_000_000, "stone": 150_000_000, "wood": 150_000_000}
PYR_TAX = 0.03


def pyramid_status(uid):
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return None
        row = con.execute("SELECT * FROM small_pyramid WHERE user_id=?", (int(uid),)).fetchone()
        return {"level": _lvl(uid, u["player_level"]), "built": bool(row),
                "store": {k: int(row[k] or 0) for k in ("gold", "wheat", "stone", "wood")} if row else None,
                "caps": PYR_CAP, "tax_pct": 3, "balances": {k: int(u[k] or 0) for k in ("gold", "wheat", "stone", "wood")}}
    finally:
        con.close()


def pyramid_build(uid):
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return {"ok": False, "msg": "کاربر پیدا نشد"}
        if _lvl(uid, u["player_level"]) < 24:
            return {"ok": False, "msg": "🔒 هرمِ کوچک از لولِ ۲۴ باز می‌شود"}
        if con.execute("SELECT 1 FROM small_pyramid WHERE user_id=?", (int(uid),)).fetchone():
            return {"ok": False, "msg": "🗿 هرمِ کوچکت از قبل ساخته است"}
        short = {k: v for k, v in PYR_BUILD.items() if int(u[k] or 0) < v}
        if short:
            need = " + ".join(f"{v:,} {k}" for k, v in short.items())
            return {"ok": False, "msg": f"💰 کم داری: {need}"}
        con.execute("BEGIN IMMEDIATE")
        for k, v in PYR_BUILD.items():
            con.execute(f"UPDATE users SET {k}={k}-? WHERE user_id=?", (v, int(uid)))
        con.execute("INSERT INTO small_pyramid (user_id) VALUES (?)", (int(uid),))
        con.commit()
        return {"ok": True, "msg": "🗿 هرمِ کوچکت ساخته شد! خزانهٔ شخصیِ ۵۰۰M/۶۰۰M/۱۵۰M/۱۵۰M"}
    finally:
        con.close()


def pyramid_move(uid, cur_key, amt, direction):
    """direction: deposit (مالیاتِ ۳٪ به بیت‌المال) | withdraw"""
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return {"ok": False, "msg": "کاربر پیدا نشد"}
        row = con.execute("SELECT * FROM small_pyramid WHERE user_id=?", (int(uid),)).fetchone()
        if not row:
            return {"ok": False, "msg": "اول هرمِ کوچک را بساز"}
        if cur_key not in PYR_CAP:
            return {"ok": False, "msg": "ارز نامعتبر"}
        amt = int(amt or 0)
        if amt <= 0:
            return {"ok": False, "msg": "مقدار نامعتبر"}
        con.execute("BEGIN IMMEDIATE")
        if direction == "deposit":
            have = int(u[cur_key] or 0)
            pay = min(have, amt)
            if pay <= 0:
                con.rollback()
                return {"ok": False, "msg": f"❌ {cur_key} کافی نداری"}
            tax = int(pay * PYR_TAX)
            kept = pay - tax
            stored = int(row[cur_key] or 0)
            room = PYR_CAP[cur_key] - stored
            kept = min(kept, max(0, room))
            if kept <= 0:
                con.rollback()
                return {"ok": False, "msg": "🗿 هرم پر است"}
            con.execute(f"UPDATE users SET {cur_key}=max(0,{cur_key}-?) WHERE user_id=?", (pay, int(uid)))
            con.execute(f"UPDATE small_pyramid SET {cur_key}={cur_key}+? WHERE user_id=?", (kept, int(uid)))
            _add_bayt(con, cur_key, tax)
            con.commit()
            return {"ok": True, "msg": f"📥 واریز: {kept:,} {cur_key} داخلِ هرم (مالیاتِ ۳٪: {tax:,} → بیت‌المال)"}
        else:
            stored = int(row[cur_key] or 0)
            pay = min(stored, amt)
            if pay <= 0:
                con.rollback()
                return {"ok": False, "msg": "هرم از این ارز خالی است"}
            tax = int(pay * PYR_TAX)
            out = pay - tax
            con.execute(f"UPDATE small_pyramid SET {cur_key}={cur_key}-? WHERE user_id=?", (pay, int(uid)))
            con.execute(f"UPDATE users SET {cur_key}={cur_key}+? WHERE user_id=?", (out, int(uid)))
            _add_bayt(con, cur_key, tax)
            con.commit()
            return {"ok": True, "msg": f"📤 برداشت: {out:,} {cur_key} رسید (مالیاتِ ۳٪: {tax:,})"}
    finally:
        con.close()


# ═══════════════ ۴) تولیدات (L27) ═══════════════
PROD_PERIOD_H = {"sword": 2, "shield": 3, "pasand": 5}
PROD_CAP = 10
ATTACK_SHIELD_KEYS = ["shield_bronze", "shield_silver", "shield_gold_ra", "shield_diamond", "shield_straw"]
LEGENDARY_CHANCE = 5.0


def _shop_price(con, item_key):
    r = con.execute("SELECT price, inflation FROM prices WHERE item_name=?", (item_key,)).fetchone()
    if not r:
        return None
    return int(int(r["price"]) * (1 + (r["inflation"] or 0) / 100.0))


def productions_status(uid):
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return None
        row = con.execute("SELECT * FROM productions WHERE user_id=?", (int(uid),)).fetchone()
        inv = json.loads(row["inv"]) if row else {}
        inv = {k: int(inv.get(k, 0)) for k in ("sword", "legendary", "shield", "pasand")}
        return {"level": _lvl(uid, u["player_level"]), "inv": inv,
                "periods": PROD_PERIOD_H, "cap": PROD_CAP,
                "timers": {k: (row[k] if row else None) for k in ("sword_at", "shield_at", "pasand_at")},
                "prices": {k: _shop_price(con, k) for k in
                           ("sword_iron", "sword_legendary", "shield_bronze", "shah_pasand")}}
    finally:
        con.close()


def productions_collect(uid):
    """برداشتِ تولیداتِ سرِ وقتِ همهٔ خط‌ها (لِنگی — هنگامِ بازکردن)"""
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return {"ok": False, "msg": "کاربر پیدا نشد"}
        if _lvl(uid, u["player_level"]) < 27:
            return {"ok": False, "msg": "🔒 تولیدات از لولِ ۲۷ باز می‌شود"}
        row = con.execute("SELECT * FROM productions WHERE user_id=?", (int(uid),)).fetchone()
        if not row:
            con.execute("INSERT INTO productions (user_id, sword_at, shield_at, pasand_at) VALUES (?,?,?,?)",
                        (int(uid), _iso(_now()), _iso(_now()), _iso(_now())))
            con.commit()
            return {"ok": True, "msg": "🏭 کارگاهِ تولید راه افتاد — اولینِ شمشیر ۲ ساعت دیگر!"}
        inv = json.loads(row["inv"] or "{}")
        made = []
        now = _now()
        # شمشیر: هر ۲ ساعت (۵٪ افسانه‌ای)
        for key, hours, name in (("sword_at", 2, "sword"), ("shield_at", 3, "shield"), ("pasand_at", 5, "pasand")):
            last = row[key]
            if not last:
                continue
            try:
                lt = datetime.fromisoformat(last)
                if lt.tzinfo is None:
                    lt = lt.replace(tzinfo=timezone.utc)
            except Exception:
                continue
            slots = int((now - lt).total_seconds() // (hours * 3600))
            slots = min(slots, PROD_CAP)
            if slots <= 0:
                continue
            if name == "sword":
                for _ in range(slots):
                    if random.uniform(0, 100) < LEGENDARY_CHANCE:
                        inv["legendary"] = inv.get("legendary", 0) + 1
                    else:
                        inv["sword"] = inv.get("sword", 0) + 1
                made.append(f"⚔️ شمشیر ×{slots}")
            elif name == "shield":
                inv["shield"] = inv.get("shield", 0) + slots
                made.append(f"🛡 سپر ×{slots}")
            else:
                inv["pasand"] = inv.get("pasand", 0) + slots
                made.append(f"🌸 گلِ شاه‌پسند ×{slots}")
            new_last = lt + timedelta(hours=hours * slots)
            con.execute(f"UPDATE productions SET {key}=? WHERE user_id=?", (_iso(new_last), int(uid)))
        con.execute("UPDATE productions SET inv=? WHERE user_id=?", (json.dumps(inv), int(uid)))
        con.commit()
        return {"ok": True, "msg": ("🏭 برداشت: " + " · ".join(made)) if made else "🏭 هنوز خطی سرِ وقت نشده"}
    finally:
        con.close()


def productions_sell(uid, item, qty):
    """فروش به سیستم با قیمتِ فروشگاه − ۵٪ مالیات"""
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return {"ok": False, "msg": "کاربر پیدا نشد"}
        qty = max(1, int(qty or 1))
        key_map = {"sword": ("sword", "sword_iron"), "legendary": ("legendary", "sword_legendary"),
                   "shield": ("shield", "shield_bronze"), "pasand": ("pasand", "shah_pasand")}
        if item not in key_map:
            return {"ok": False, "msg": "آیتم نامعتبر"}
        inv_key, price_key = key_map[item]
        row = con.execute("SELECT * FROM productions WHERE user_id=?", (int(uid),)).fetchone()
        if not row:
            return {"ok": False, "msg": "اول کارگاه را راه بینداز"}
        inv = json.loads(row["inv"] or "{}")
        have = int(inv.get(inv_key, 0))
        if have < qty:
            return {"ok": False, "msg": f"❌ انبارِ کارگاه: {have} عدد"}
        price = _shop_price(con, price_key)
        if not price:
            price = {"sword": 6000, "legendary": 120000, "shield": 25000, "pasand": 45000}[item]
        gross = price * qty
        tax = int(gross * 0.05)
        net = gross - tax
        con.execute("BEGIN IMMEDIATE")
        inv[inv_key] = have - qty
        con.execute("UPDATE productions SET inv=? WHERE user_id=?", (json.dumps(inv), int(uid)))
        con.execute("UPDATE users SET gold=gold+? WHERE user_id=?", (net, int(uid)))
        _add_bayt(con, "gold", tax)
        con.commit()
        return {"ok": True, "msg": f"💰 فروختی {qty}× — ناخالص {gross:,} − مالیاتِ ۵٪ ({tax:,}) = {net:,} طلا"}
    finally:
        con.close()


# ═══════════════ ۵) فروشگاهِ جنگی (L29) ═══════════════
WAR_SHOP = {
    "super_sword": {"name": "⚔️ شمشیرِ ابرقدرتی", "desc": "قدرتِ نبرد را ۷۰٪ بیشتر می‌کند — یکبارِ مصرف",
                    "cost": {"gold": 65_000, "wheat": 70_000, "stone": 1_000}},
    "deadly_potion": {"name": "🧪 معجونِ کشنده", "desc": "۱۵٪ از غنائمِ طرف را می‌گیرد (سقفِ ۱۰M طلا، ۱۵M گندم، ۵M سنگ و چوب)",
                      "cost": {"gold": 13_000_000}},
    "opta_powder": {"name": "💀 پودرِ OPTA", "desc": "اگر گرگینه/خون‌آشام نیشت بزند، کلِ انرژی‌اش صفر می‌شود",
                    "cost": {"wood": 2_500_000}},
}
WAR_NOTICE = "📢 «هر آیتمی که میخری در اولین عملِ مشخص، آیتمِ خریده‌شده مصرف خواهد شد»"


def warshop_status(uid):
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return None
        row = con.execute("SELECT * FROM war_items WHERE user_id=?", (int(uid),)).fetchone()
        inv = {k: int(row[k] or 0) for k in ("super_sword", "deadly_potion", "opta_powder")} if row else {}
        return {"level": _lvl(uid, u["player_level"]), "inv": inv, "items": WAR_SHOP,
                "notice": WAR_NOTICE,
                "balances": {k: int(u[k] or 0) for k in ("gold", "wheat", "stone", "wood")}}
    finally:
        con.close()


def warshop_buy(uid, item_key):
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return {"ok": False, "msg": "کاربر پیدا نشد"}
        if _lvl(uid, u["player_level"]) < 29:
            return {"ok": False, "msg": "🔒 فروشگاهِ جنگی از لولِ ۲۹ باز می‌شود"}
        item = WAR_SHOP.get(item_key)
        if not item:
            return {"ok": False, "msg": "آیتم نامعتبر"}
        cost = item["cost"]
        short = {k: v for k, v in cost.items() if int(u[k] or 0) < v}
        if short:
            need = " + ".join(f"{v:,} {k}" for k, v in short.items())
            return {"ok": False, "msg": f"💰 کم داری: {need}"}
        con.execute("BEGIN IMMEDIATE")
        for k, v in cost.items():
            con.execute(f"UPDATE users SET {k}=max(0,{k}-?) WHERE user_id=?", (v, int(uid)))
        con.execute("INSERT INTO war_items (user_id, " + item_key + ") VALUES (?,1)"
                    " ON CONFLICT(user_id) DO UPDATE SET " + item_key + "=" + item_key + "+1",
                    (int(uid),))
        con.commit()
        return {"ok": True, "msg": f"🛒 {item['name']} خریده شد — در اولینِ عملِ مشخص مصرف می‌شود!\n\n{WAR_NOTICE}"}
    finally:
        con.close()


def warshop_consume(uid, item_key, con=None):
    """مصرفِ خودکارِ یک آیتم در عملِ بعدی — True یعنی مصرف شد"""
    own = con is None
    c = con or _con()
    try:
        ensure_tables(c)
        row = c.execute("SELECT " + item_key + " FROM war_items WHERE user_id=?", (int(uid),)).fetchone()
        if not row or int(row[0] or 0) <= 0:
            return False
        c.execute("UPDATE war_items SET " + item_key + "=max(0," + item_key + "-1) WHERE user_id=?", (int(uid),))
        if own:
            c.commit()
        return True
    finally:
        if own:
            c.close()


# ═══════════════ ۶) درختِ موجودیت (L33) ═══════════════
TREE_BRANCHES = {
    "T": {"name": "🌿 شاخهٔ T", "pct": 50, "cost": {"wood": 95_000, "wheat": 144_000},
          "minutes": 15, "fail": 11.0},
    "X": {"name": "🌿 شاخهٔ X", "pct": 110, "cost": {"wood": 185_000, "wheat": 275_000},
          "minutes": 30, "fail": 7.0},
    "Y": {"name": "🌿 شاخهٔ Y", "pct": 250, "cost": {"wood": 255_000, "wheat": 525_000},
          "minutes": 45, "fail": 4.0},
}
TREE_RACES = ("vampire", "werewolf", "wizard")


def etree_status(uid):
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return None
        er = con.execute("SELECT race FROM entity_users WHERE user_id=?", (int(uid),)).fetchone()
        race = er[0] if er else None
        row = con.execute("SELECT * FROM entity_tree WHERE user_id=?", (int(uid),)).fetchone()
        w = con.execute("SELECT energy FROM entity_wizards WHERE user_id=?", (int(uid),)).fetchone() if race == "wizard" else None
        energy = float(w["energy"]) if w and w["energy"] is not None else None
        if energy is None and race in TREE_RACES:
            try:
                er2 = con.execute("SELECT energy_pct FROM entity_users WHERE user_id=?", (int(uid),)).fetchone()
                energy = float(er2["energy_pct"] or 0) if er2 else None
            except Exception:
                energy = None
        return {"level": _lvl(uid, u["player_level"]), "race": race, "branches": TREE_BRANCHES,
                "bonus_pct": float(row["bonus_pct"] or 0) if row else 0.0,
                "builds": int(row["builds"] or 0) if row else 0,
                "jobs": [dict(r) for r in con.execute(
                    "SELECT * FROM lab_jobs WHERE user_id=? AND kind='tree' AND done=0", (int(uid),)).fetchall()],
                "energy": energy}
    finally:
        con.close()


def etree_build(uid, branch):
    """ساختِ شاخه — پس از زمانِ مشخص: درجا انرژی +max*pct یا شکست"""
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return {"ok": False, "msg": "کاربر پیدا نشد"}
        if _lvl(uid, u["player_level"]) < 33:
            return {"ok": False, "msg": "🔒 درختِ موجودیت از لولِ ۳۳ باز می‌شود"}
        er = con.execute("SELECT race FROM entity_users WHERE user_id=?", (int(uid),)).fetchone()
        race = er[0] if er else None
        if race not in TREE_RACES:
            return {"ok": False, "msg": "🌙 فقط خون‌آشام/گرگینه/جادوگر می‌توانند شاخه بسازند"}
        b = TREE_BRANCHES.get((branch or "").upper())
        if not b:
            return {"ok": False, "msg": "شاخهٔ نامعتبر"}
        short = {k: v for k, v in b["cost"].items() if int(u[k] or 0) < v}
        if short:
            need = " + ".join(f"{v:,} {k}" for k, v in short.items())
            return {"ok": False, "msg": f"💰 کم داری: {need}"}
        con.execute("BEGIN IMMEDIATE")
        for k, v in b["cost"].items():
            con.execute(f"UPDATE users SET {k}=max(0,{k}-?) WHERE user_id=?", (v, int(uid)))
        ready = _now() + timedelta(minutes=int(b["minutes"]))
        con.execute("INSERT INTO lab_jobs (user_id, kind, amount, amounts, ready_at, note, created)"
                    " VALUES (?,?,?,?,?,?,?)",
                    (int(uid), "tree", int(b["pct"]), branch.upper(), _iso(ready),
                     f"{b['name']} در حالِ رشد — {b['minutes']} دقیقه", _iso(_now())))
        con.commit()
        return {"ok": True, "msg": f"🌱 {b['name']} کاشته شد — {b['minutes']} دقیقه دیگر رشد می‌کند (شکست: {b['fail']}٪)"}
    finally:
        con.close()


def _tree_deliver(con, job):
    branch = job["amounts"]
    b = TREE_BRANCHES.get(branch)
    if not b:
        con.execute("UPDATE lab_jobs SET done=1 WHERE id=?", (int(job["id"]),))
        return None
    uid = int(job["user_id"])
    if random.uniform(0, 100) < float(b["fail"]):
        con.execute("UPDATE lab_jobs SET done=1 WHERE id=?", (int(job["id"]),))
        return f"🥀 {b['name']} خشک شد و از بین رفت ({b['fail']}٪ شکست)!"
    # درجا انرژی: +max*بدونِ سقفِ اضافه — انرژیِ فعلی + pct٪ از ۱۰۰۰
    max_e = 1000.0
    gain = max_e * float(b["pct"]) / 100.0
    race_row = con.execute("SELECT race FROM entity_users WHERE user_id=?", (uid,)).fetchone()
    race = race_row[0] if race_row else None
    if race == "wizard":
        row = con.execute("SELECT energy FROM entity_wizards WHERE user_id=?", (uid,)).fetchone()
        cur = float(row["energy"] or 0) if row else 200.0
        if row:
            con.execute("UPDATE entity_wizards SET energy=? WHERE user_id=?", (min(cur + gain, max_e), uid))
        else:
            con.execute("INSERT INTO entity_wizards (user_id, energy) VALUES (?,?)", (uid, min(gain, max_e)))
    else:
        # انرژیِ گرگینه/خون‌آشام در energy_pct (۱۰۰۰٪) است — ستون‌ها را هم تضمین کن
        try:
            con.execute("ALTER TABLE entity_users ADD COLUMN energy_pct REAL DEFAULT 0")
        except Exception:
            pass
        row = con.execute("SELECT energy_pct FROM entity_users WHERE user_id=?", (uid,)).fetchone()
        cur = float(row["energy_pct"] or 0) if row and row["energy_pct"] is not None else float(config.ENERGY_MAX if hasattr(config, "ENERGY_MAX") else 1000) * 0.0
        if row:
            con.execute("UPDATE entity_users SET energy_pct=? WHERE user_id=?", (min(cur + gain, max_e), uid))
        else:
            con.execute("UPDATE entity_users SET energy_pct=? WHERE user_id=?", (min(gain, max_e), uid))
    con.execute("INSERT INTO entity_tree (user_id, bonus_pct, builds, last_at) VALUES (?,?,?,?)"
                " ON CONFLICT(user_id) DO UPDATE SET bonus_pct=bonus_pct+?, builds=builds+1, last_at=?",
                (uid, float(b["pct"]), 1, _iso(_now()), float(b["pct"]), _iso(_now())))
    con.execute("UPDATE lab_jobs SET done=1 WHERE id=?", (int(job["id"]),))
    return f"🌿 {b['name']} رشد کرد! انرژیِ تو درجا +{int(gain)} شد ({b['pct']}٪)"


# ═══════════════ ۷) گردشگری — اسکندریه (L34) ═══════════════
TRIP_CITY = {"alexandria": {
    "name": "🏛 اسکندریه",
    "cost": {"gold": 50_000, "wheat": 50_000, "wood": 25_000},
    "travel_h": 16, "tour_h": 2, "back_h": 16,
    "travel_event_min": 30, "tour_event_min": 10,
    "loot": {"gold": (0, 100_000), "wheat": (0, 250_000), "wood": (0, 25_000),
             "stone": (0, 26_000), "sword": (0, 8), "grape_seed": (0, 10),
             "wheat_seed": (0, 15), "fruit": (0, 20)},
}}
TRIP_MAX_MEMBERS = 10

_TRAVEL_T = [
    "🐫 کاروان از کنارِ نیل می‌گذرد و {a} دیده می‌شود",
    "🌙 شبِ کویر آرام است؛ ستاره‌ها {b} می‌شمارند",
    "🏺 در یک ایستگاهِ بازرگانی {c} خریدی",
    "⛈ توفانِ شن کوچکی آمد؛ کاروان {d} گرفت",
    "🛕 معبدی کهن در افق پیداست؛ کاهنش {e} می‌بخشد",
    "🪙 روی ماسه‌ها {f} برق می‌زند",
    "🐒 میمون‌هایِ صخره‌ای {g} می‌دزدند",
    "🍢 در قهوه‌خانهٔ صحرا {h} مهمان می‌شوید",
    "🗺 راهزن‌ها دور می‌زنند ولی {i} آنها را دور می‌کند",
    "🌊 بویِ دریا می‌آید؛ اسکندریه نزدیک است — {j}",
]
_TRAVEL_FILL = {
    "a": ["بازرگانِ بزرگ", "دروازهٔ شهرِ کهن", "تالابِ فلamingو", "مقبره‌ای ناشناخته", "کاروانِ رقیب"],
    "b": ["۷ ستاره", "صدها شهاب", "صورتِ فلکیِ شِدی", "ماهِ کامل", "سحابیِ روشن"],
    "c": ["تخمِ انگور", "انگشتریِ مسی", "نقشهٔ قدیمی", "کوزهٔ عسل", "طلسمِ کوچک"],
    "d": ["سرِ پناه", "راهِ دیگر", "چادرِ بزرگ", "توقفِ کوتاه", "ریتمِ تندتر"],
    "e": ["برکتِ سفر", "نمکِ مقدس", "دعایِ راه", "آبِ حیات", "خیرِ نیل"],
    "f": ["سکه‌ای قدیمی", "ذرهٔ طلا", "سنگِ قیمتی", "خاکِ طلایی", "حلقه‌ای زنگ‌زده"],
    "g": ["کیسهٔ گندم", "کلاهِ راهنما", "میوه‌ها", "کوزهٔ آب", "دستمالِ نقشه"],
    "h": ["چایِ مغزفروش", "نانِ گرم", "خرمایِ خرمایِ خرم", "شیرِ بز", "عسلِ صحرا"],
    "i": ["راهنمایِ پیر", "صداِ آجُر", "اسبِ تازه", "طبلِ کاروان", "هوشِ گروه"],
    "j": ["قلب‌ها تند می‌زند", "چمدان‌ها بازبینی می‌شوند", "کله‌ها از پنجره بیرون است", "دوربین‌ها آماده است", "شعرِ ورود خوانده می‌شود"],
}
_TOUR_T = [
    "🏛 {a} را دیدی — شگفت‌زده شدی",
    "📚 در کتابخانهٔ بزرگ {b} پیدا کردی",
    "🌊 ساحلِ مدیترانه؛ {c}",
    "🥙 غذایِ اسکندریه: {d} — عالی بود",
    "🎭 تئاترِ کهن؛ نمایشی دربارهٔ {e} دیدی",
    "🛍 بازارِ شهری؛ {f} خریدی",
    "⚓️ بندرِ پرترافیک؛ کشتیِ {g} را دیدی",
    "🗼 فانوسِ دریاییِ افسانه‌ای — {h}",
    "🏺 موزهٔ باستان‌شناسی؛ {i} تماشا کردی",
    "🧭 راهنمایِ تور گفت: {j}",
]
_TOUR_FILL = {
    "a": ["ستون‌هایِ پومپی", "آمفی‌تئاترِ رومی", "قلعهٔ قایتبای", "مقبرهٔ کوم‌الشقافة", "مسجدِ ابوالعباس"],
    "b": ["نسخه‌ای از اودیسه", "نقشهٔ نیلِ باستان", "دست‌خطی یونانی", "طوماری مصری", "کتابی نایاب"],
    "c": ["موج‌ها طلایی‌اند", "بادِ خنک می‌وزد", "دلفین‌ها می‌پرند", "غروبِ خیره‌کننده است", "صدایِ مرغانِ دریایی"],
    "d": ["مِکرونه", "سمکِ مشوی", "کُشاری", "فطیر", "حلوانِ مصری"],
    "e": ["فراعنه", "اسکندر", "کلئوپاترا", "فانوسِ دریایی", "کتابخانه"],
    "f": ["پاپیروسِ تزئینی", "عطرِ نیلوفر", "اسکارابِ فیروزه‌ای", "سینیِ مسِ حکاکی‌شده", "گردنبندِ اُژدها"],
    "g": ["بارِ گندم", "چوبِ سدر", "سنگِ تراورتن", "طلا و عاج", "پارچه‌هایِ بنفش"],
    "h": ["رکوردِ لنگرِ امروز", "نورِ شبانه‌اش", "داستانِ ساختش", "شگفتیِ دنیایِ باستان", "نقاشیِ گردشگرها"],
    "i": ["مومیاییِ طلایی", "سنگ‌نبشتهٔ رزتا", "تاجِ بازرگانان", "قایقِ آفتابیِ فرعون", "کوزه‌هایِ شراب"],
    "j": ["امروز شانس با توست", "گنجی پنهان است", "آب و هوا عالی است", "دیر برگردید!", "از بازارِ سبز غافل نشوید"],
}


def _event_pools():
    """۲۵۰ اتفاقِ سفر + ۱۵۰ اتفاقِ گردش — یکتا با قالب×پُرکننده×زمانِ روز"""
    times = ["صبحِ زود", "ظهرِ تفتیده", "عصرِ طلایی", "شبِ پرستاره", "سحرگاهِ مه‌گرفته"]
    travel, seen = [], set()
    for t in _TRAVEL_T:
        for k, vals in _TRAVEL_FILL.items():
            if "{" + k + "}" not in t:
                continue
            for v in vals:
                for tm in times:
                    s = f"[{tm}] " + t.replace("{" + k + "}", v)
                    if s not in seen:
                        seen.add(s)
                        travel.append(s)
        if len(travel) >= 250:
            break
    tour, tseen = [], set()
    for t in _TOUR_T:
        for k, vals in _TOUR_FILL.items():
            if "{" + k + "}" not in t:
                continue
            for v in vals:
                for tm in times[:3]:
                    s = f"[{tm}] " + t.replace("{" + k + "}", v)
                    if s not in tseen:
                        tseen.add(s)
                        tour.append(s)
        if len(tour) >= 150:
            break
    return travel[:250], tour[:150]


TRAVEL_EVENTS, TOUR_EVENTS = _event_pools()


def trip_status(uid):
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return None
        trips = [dict(r) for r in con.execute(
            "SELECT * FROM trips WHERE (leader=? OR members LIKE ?) AND done=0 ORDER BY id DESC LIMIT 5",
            (int(uid), f'%"{int(uid)}"%')).fetchall()]
        my_trips = [dict(r) for r in con.execute(
            "SELECT * FROM trips WHERE leader=? AND done=0 ORDER BY id DESC LIMIT 3", (int(uid),)).fetchall()]
        codes = [dict(r) for r in con.execute(
            "SELECT * FROM trip_codes WHERE trip_id IN (SELECT id FROM trips WHERE leader=? AND done=0) AND used=0",
            (int(uid),)).fetchall()]
        return {"level": _lvl(uid, u["player_level"]), "city": TRIP_CITY, "trips": trips,
                "my_trips": my_trips, "codes": codes,
                "balances": {k: int(u[k] or 0) for k in ("gold", "wheat", "wood")}}
    finally:
        con.close()


def trip_create(uid, want_group=False, group_size=1):
    """ایجادِ سفر (فردی یا گروهی با کدهایِ ۱۵ رقمیِ یکبارِ مصرف)"""
    con = _con()
    try:
        ensure_tables(con)
        u = _user(con, uid)
        if not u:
            return {"ok": False, "msg": "کاربر پیدا نشد"}
        if _lvl(uid, u["player_level"]) < 34:
            return {"ok": False, "msg": "🔒 گردشگری از لولِ ۳۴ باز می‌شود"}
        if con.execute("SELECT 1 FROM trips WHERE leader=? AND done=0", (int(uid),)).fetchone():
            return {"ok": False, "msg": "🧳 یک سفرِ فعال داری — اول همان را تمام کن"}
        cost = TRIP_CITY["alexandria"]["cost"]
        short = {k: v for k, v in cost.items() if int(u[k] or 0) < v}
        if short:
            need = " + ".join(f"{v:,} {k}" for k, v in short.items())
            return {"ok": False, "msg": f"💰 کم داری: {need}"}
        group_size = max(1, min(TRIP_MAX_MEMBERS, int(group_size or 1)))
        if want_group and group_size > 1 and group_size - 1 > 0:
            codes = []
            for _ in range(group_size - 1):
                c15 = "".join(random.choices(string.digits, k=15))
                codes.append(c15)
            con.execute("BEGIN IMMEDIATE")
            cur = con.execute("INSERT INTO trips (leader, members, phase, city, loot) VALUES (?,?,?,?,?)",
                              (int(uid), json.dumps([int(uid)]), "wait", "alexandria", "{}"))
            tid = cur.lastrowid
            for c15 in codes:
                con.execute("INSERT INTO trip_codes (code, trip_id) VALUES (?,?)", (c15, tid))
            for k, v in cost.items():
                con.execute(f"UPDATE users SET {k}=max(0,{k}-?) WHERE user_id=?", (v, int(uid)))
            con.commit()
            return {"ok": True, "msg": ("🧳 سفرِ گروهی ساخته شد — هزینه از تو گرفته شد.\nکدهایِ جوین (هر کدام یکبارِ مصرف):\n"
                                        + "\n".join(f"• <code>{c}</code>" for c in codes)),
                    "codes": codes, "trip_id": tid}
        con.execute("BEGIN IMMEDIATE")
        con.execute("INSERT INTO trips (leader, members, phase, city, loot) VALUES (?,?,?,?,?)",
                    (int(uid), json.dumps([int(uid)]), "wait", "alexandria", "{}"))
        for k, v in cost.items():
            con.execute(f"UPDATE users SET {k}=max(0,{k}-?) WHERE user_id=?", (v, int(uid)))
        con.commit()
        return {"ok": True, "msg": "🧳 سفرِ انفرادیِ اسکندریه ساخته شد — هر وقت خواستی «شروعِ سفر» را بزن!"}
    finally:
        con.close()


def trip_join(uid, code):
    con = _con()
    try:
        ensure_tables(con)
        r = con.execute("SELECT * FROM trip_codes WHERE code=?", (str(code).strip(),)).fetchone()
        if not r or r["used"]:
            return {"ok": False, "msg": "❌ کد نامعتبر یا مصرف‌شده"}
        trip = con.execute("SELECT * FROM trips WHERE id=? AND done=0", (r["trip_id"],)).fetchone()
        if not trip or trip["phase"] != "wait":
            return {"ok": False, "msg": "⏳ سفرِ گروهی شروع شده — کد دیگر کار نمی‌کند"}
        members = json.loads(trip["members"] or "[]")
        if int(uid) in members:
            return {"ok": False, "msg": "تو از قبل عضو این سفر هستی"}
        if len(members) >= TRIP_MAX_MEMBERS:
            return {"ok": False, "msg": "🚫 ظرفیتِ سفر پر است (۱۰ نفر)"}
        cost = TRIP_CITY["alexandria"]["cost"]
        u = _user(con, uid)
        short = {k: v for k, v in cost.items() if int(u[k] or 0) < v}
        if short:
            need = " + ".join(f"{v:,} {k}" for k, v in short.items())
            return {"ok": False, "msg": f"💰 هزینهٔ سفر کم داری: {need}"}
        con.execute("BEGIN IMMEDIATE")
        for k, v in cost.items():
            con.execute(f"UPDATE users SET {k}=max(0,{k}-?) WHERE user_id=?", (v, int(uid)))
        members.append(int(uid))
        con.execute("UPDATE trips SET members=? WHERE id=?", (json.dumps(members), int(trip["id"])))
        con.execute("UPDATE trip_codes SET used=1 WHERE code=?", (str(code).strip(),))
        con.commit()
        return {"ok": True, "msg": f"🎉 به سفرِ اسکندریه ({len(members)}/{TRIP_MAX_MEMBERS}) جوین شدی!"}
    finally:
        con.close()


def trip_start(uid):
    con = _con()
    try:
        ensure_tables(con)
        trip = con.execute("SELECT * FROM trips WHERE leader=? AND done=0 AND phase='wait'",
                           (int(uid),)).fetchone()
        if not trip:
            return {"ok": False, "msg": "سفرِ در-انتظارِ شروعی نداری"}
        c = TRIP_CITY[trip["city"]]
        members = json.loads(trip["members"] or "[]")
        con.execute("UPDATE trips SET phase='travel', started_at=?, phase_at=?, events_sent=0 WHERE id=?",
                    (_iso(_now()), _iso(_now()), int(trip["id"])))
        con.commit()
        return {"ok": True, "msg": (f"🚩 سفرِ {c['name']} شروع شد! {len(members)} مسافر · {c['travel_h']} ساعتِ راه — "
                                    f"هر {c['travel_event_min']} دقیقه یک اتفاق می‌شنوی 🐫")}
    finally:
        con.close()


def trips_tick(notify):
    """موتورِ سفر: اتفاق‌ها + غنیمت + برگشت — notify(uid, text)"""
    con = _con()
    try:
        ensure_tables(con)
        rows = [dict(r) for r in con.execute("SELECT * FROM trips WHERE done=0 AND phase!='wait'").fetchall()]
        for trip in rows:
            c = TRIP_CITY[trip["city"]]
            members = json.loads(trip["members"] or "[]")
            phase = trip["phase"]
            try:
                pa = datetime.fromisoformat(trip["phase_at"])
                if pa.tzinfo is None:
                    pa = pa.replace(tzinfo=timezone.utc)
            except Exception:
                continue
            now = _now()
            if phase == "travel":
                emin = c["travel_event_min"]
                due = int((now - pa).total_seconds() // (emin * 60))
                while trip["events_sent"] < min(due, 32):
                    ev = TRAVEL_EVENTS[(trip["id"] * 7 + trip["events_sent"]) % len(TRAVEL_EVENTS)]
                    for m in members:
                        notify(m, f"🐫 اتفاقِ سفر #{trip['events_sent'] + 1}: {ev}")
                    trip["events_sent"] += 1
                con.execute("UPDATE trips SET events_sent=? WHERE id=?", (trip["events_sent"], int(trip["id"])))
                if (now - pa).total_seconds() >= c["travel_h"] * 3600:
                    con.execute("UPDATE trips SET phase='tour', phase_at=?, events_sent=0 WHERE id=?",
                                (_iso(now), int(trip["id"])))
                    for m in members:
                        notify(m, f"🏛 به {c['name']} رسیدی! ۲ ساعت گردش شروع شد — هر {c['tour_event_min']} دقیقه یک اتفاق ✨")
            elif phase == "tour":
                emin = c["tour_event_min"]
                due = int((now - pa).total_seconds() // (emin * 60))
                while trip["events_sent"] < min(due, 12):
                    ev = TOUR_EVENTS[(trip["id"] * 5 + trip["events_sent"]) % len(TOUR_EVENTS)]
                    for m in members:
                        notify(m, f"✨ اتفاقِ گردش #{trip['events_sent'] + 1}: {ev}")
                    trip["events_sent"] += 1
                con.execute("UPDATE trips SET events_sent=? WHERE id=?", (trip["events_sent"], int(trip["id"])))
                if (now - pa).total_seconds() >= c["tour_h"] * 3600:
                    loot_all = {}
                    for m in members:
                        l = {}
                        for k, (lo, hi) in c["loot"].items():
                            l[k] = random.randint(lo, hi)
                        loot_all[str(m)] = l
                        notify(m, "🎁 گردش تمام شد! گنج‌هایِ اسکندریه: " +
                               " · ".join(f"{k}:{v:,}" for k, v in l.items()))
                    con.execute("UPDATE trips SET phase='back', phase_at=?, loot=? WHERE id=?",
                                (_iso(now), json.dumps(loot_all), int(trip["id"])))
            elif phase == "back":
                if (now - pa).total_seconds() >= c["back_h"] * 3600:
                    loot_all = json.loads(trip["loot"] or "{}")
                    for m in members:
                        l = loot_all.get(str(m), {})
                        con.execute("BEGIN IMMEDIATE")
                        for k, v in l.items():
                            if k in ("gold", "wheat", "wood", "stone"):
                                if v > 0:
                                    con.execute(f"UPDATE users SET {k}={k}+? WHERE user_id=?", (int(v), int(m)))
                            elif k == "sword" and v > 0:
                                con.execute("INSERT INTO war_items (user_id, super_sword) VALUES (?,0)"
                                            " ON CONFLICT(user_id) DO NOTHING", (int(m),))
                                # شمشیرِ معمولیِ سفر → انبارِ تولیدات
                                con.execute("INSERT INTO productions (user_id, inv) VALUES (?,?)"
                                            " ON CONFLICT(user_id) DO UPDATE SET inv=inv",
                                            (int(m), json.dumps({})))
                                prow = con.execute("SELECT inv FROM productions WHERE user_id=?", (int(m),)).fetchone()
                                inv2 = json.loads(prow["inv"] or "{}")
                                inv2["sword"] = int(inv2.get("sword", 0)) + int(v)
                                con.execute("UPDATE productions SET inv=? WHERE user_id=?", (json.dumps(inv2), int(m)))
                            elif k == "grape_seed" and v > 0:
                                try:
                                    con.execute("UPDATE garden_seeds SET grape_seed=grape_seed+? WHERE user_id=?", (int(v), int(m)))
                                except Exception:
                                    pass
                            elif k == "wheat_seed" and v > 0:
                                try:
                                    con.execute("UPDATE garden_seeds SET wheat_seed=wheat_seed+? WHERE user_id=?", (int(v), int(m)))
                                except Exception:
                                    pass
                            elif k == "fruit" and v > 0:
                                con.execute("UPDATE users SET wheat=wheat+? WHERE user_id=?", (int(v) * 120, int(m)))
                        con.commit()
                        notify(m, f"🏠 به مصر برگشتی — سفرِ {c['name']} تمام شد! غنیمت‌ها به خزانه‌ات رفت 🗿")
                    con.execute("UPDATE trips SET done=1 WHERE id=?", (int(trip["id"]),))
    finally:
        con.close()


def deliver_all_jobs(uid):
    """تحویلِ آماده‌ها: آزمایشگاه + درختِ موجودیت — خروجی: [متن]"""
    msgs = list(lab_deliver_ready(uid))
    con = _con()
    try:
        ensure_tables(con)
        rows = [dict(r) for r in con.execute(
            "SELECT * FROM lab_jobs WHERE user_id=? AND kind='tree' AND done=0 AND ready_at<=?",
            (int(uid), _iso(_now()))).fetchall()]
        for j in rows:
            try:
                m = _tree_deliver(con, j)
                con.commit()
                if m:
                    msgs.append(m)
            except Exception as _e:
                try:
                    con.rollback()
                except Exception:
                    pass
                msgs.append(f"⚠️ خطایِ درخت: {str(_e)[:90]}")
        return msgs
    finally:
        con.close()
