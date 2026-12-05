# -*- coding: utf-8 -*-
"""V165 — «صرافی» — تبدیل ارزهای بازی‌ها به طلا با موجودیِ واقعیِ سمت سرور

فرمان مالک: بازی‌ها فقط برای بازی‌اند و هیچ طلا و... نمی‌دهند — دکمهٔ بزرگ تبدیل از
داخل بازی‌ها حذف شد و تبدیل حالا فقط از «صرافی» در دکمه‌های اصلی مینی‌اپ انجام می‌شود.

نرخ‌ها (فرمان مالک):
    سکهٔ «شن‌های فرعون»  →  ۱۰ سکه = ۱ طلا
    سکهٔ «فرعون M»      →  ۱۵ سکه = ۱ طلا
    الماس «فرعون M»     →  ۱ الماس = ۳ طلا

موجودی‌ها (ضدتقلب — همه سمت سرور):
    coins   → miniapp_sands.bank   (بازی شن‌های فرعون — sands_save)
    gcoins  → miniapp_gm.bank      (بازی فرعون M — gm_save)
    diamond → miniapp_gm.diamonds  (بازی فرعون M — gm_save)
طلا مستقیم به اکانت کاربر (users) واریز می‌شود (V181 — یک دنیا).
"""
import time
import sqlite3

RATES = {
    # V181: فقط دنیای فانی (جاویدان حذف شد)
    "fani": {
        "coins": (10, 1, "سکهٔ شن‌های فرعون"),
        "gcoins": (15, 1, "سکهٔ فرعون M"),
        "diamond": (1, 3, "الماس"),
    },
}

# منبع واقعی هر ارز (جدول، ستون) — ضدتقلب: همهٔ موجودی‌ها سمت سرور
SRC_TABLE = {
    "coins": ("miniapp_sands", "bank"),
    "gcoins": ("miniapp_gm", "bank"),
    "diamond": ("miniapp_gm", "diamonds"),
}

_MAX_AMT = 50_000_000
_last_hit = {}


def _rl(uid: int) -> bool:
    """ضد اسپم ساده: هر ۳ ثانیه یک تبدیل برای هر کاربر"""
    now = time.time()
    if now - _last_hit.get(uid, 0) < 3:
        return False
    _last_hit[uid] = now
    return True


def rates_payload():
    out = {}
    for w, d in RATES.items():
        out[w] = {k: {"need": v[0], "give": v[1], "label": v[2]} for k, v in d.items()}
    return out


def _credit(con, world, uid, gold):
    con.execute("UPDATE users SET gold=gold+? WHERE user_id=?", (gold, int(uid)))


def balances_of(uid: int, db_path) -> dict:
    """موجودی‌های قابل تبدیل — برای نمایش در «صرافی»"""
    out = {"coins": 0, "gcoins": 0, "diamond": 0}
    try:
        con = sqlite3.connect(db_path, timeout=10)
        r = con.execute("SELECT bank FROM miniapp_sands WHERE user_id=?", (uid,)).fetchone()
        out["coins"] = int(r[0] or 0) if r else 0
        r = con.execute("SELECT bank, diamonds FROM miniapp_gm WHERE user_id=?", (uid,)).fetchone()
        if r:
            out["gcoins"] = int(r[0] or 0)
            out["diamond"] = int(r[1] or 0)
        con.close()
    except Exception:
        pass
    return out


def ensure_gm_table(con):
    con.execute("""CREATE TABLE IF NOT EXISTS miniapp_gm(
        user_id INTEGER PRIMARY KEY,
        bank INTEGER NOT NULL DEFAULT 0,
        diamonds INTEGER NOT NULL DEFAULT 0,
        updated TEXT)""")


def gm_save(uid: int, bank, diamonds, db_path) -> dict:
    """ذخیرهٔ موجودی بازی دوم (فرعون M) — فقط موجودیِ خودِ بازی، هیچ طلایی نمی‌دهد"""
    try:
        bank = max(0, min(int(bank or 0), 999_999_999))
        diamonds = max(0, min(int(diamonds or 0), 999_999))
    except Exception:
        return {"ok": False, "err": "مقدار نامعتبر"}
    con = sqlite3.connect(db_path, timeout=15)
    try:
        con.execute("PRAGMA journal_mode=WAL")
        ensure_gm_table(con)
        con.execute("BEGIN IMMEDIATE")
        con.execute("INSERT INTO miniapp_gm(user_id, bank, diamonds, updated) VALUES(?,?,?,?) "
                    "ON CONFLICT(user_id) DO UPDATE SET bank=excluded.bank, diamonds=excluded.diamonds, "
                    "updated=excluded.updated",
                    (int(uid), bank, diamonds, time.strftime("%Y-%m-%d %H:%M:%S")))
        con.commit()
        return {"ok": True}
    except Exception as e:
        try:
            con.rollback()
        except Exception:
            pass
        return {"ok": False, "err": str(e)}
    finally:
        con.close()


def convert_do(uid, res, amount, world, db_path):
    """تبدیل اتمی با کسر موجودی واقعی — فقط از «صرافی» صدا زده می‌شود"""
    if not _rl(uid):
        return {"ok": False, "err": "کمی صبر کن (۳ ثانیه)"}
    if res == "beetle":  # سازگاری با نسخهٔ قبل — سوسک = سکهٔ فرعون M
        res = "gcoins"
    if world not in RATES:
        world = "fani"  # V181: تنها دنیا
    rr = RATES[world].get(res)
    if not rr:
        return {"ok": False, "err": "ارز نامعتبر"}
    try:
        amount = int(amount)
    except Exception:
        return {"ok": False, "err": "مقدار نامعتبر"}
    if amount <= 0 or amount > _MAX_AMT:
        return {"ok": False, "err": "مقدار نامعتبر"}
    need, give, _lbl = rr
    if amount < need:
        return {"ok": False, "err": "حداقل %d لازم است" % need}
    gold = (amount // need) * give
    if gold <= 0:
        return {"ok": False, "err": "مقدار کم است"}
    used = (amount // need) * need

    tbl, col = SRC_TABLE[res]
    con = sqlite3.connect(db_path, timeout=15)
    try:
        con.execute("PRAGMA journal_mode=WAL")
        ensure_gm_table(con)
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT %s FROM %s WHERE user_id=?" % (col, tbl), (int(uid),)).fetchone()
        have = int(row[0]) if row else 0
        if have < used:
            con.execute("ROLLBACK")
            return {"ok": False, "err": "موجودی %s کافی نیست (سرور: %s)" % (_lbl, f"{have:,}")}
        con.execute("UPDATE %s SET %s=%s-? WHERE user_id=?" % (tbl, col, col), (used, int(uid)))
        _credit(con, world, uid, gold)
        con.execute("COMMIT")
    except Exception:
        try:
            con.execute("ROLLBACK")
        except Exception:
            pass
        return {"ok": False, "err": "خطای سرور — دوباره تلاش کن"}
    finally:
        con.close()
    return {"ok": True, "gold": gold, "used": used, "res": res, "world": world}
