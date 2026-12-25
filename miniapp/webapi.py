# -*- coding: utf-8 -*-
"""V156 — miniapp/webapi.py — قلب مینی‌اپ فرعون
==================================================
۱) وب‌سرور امن داخل خودِ پروسهٔ بات (بدون وابستگی جدید — فقط کتابخانهٔ استاندارد پایتون)
   صفحهٔ miniapp/index.html را روی http://127.0.0.1:PORT سرو می‌کند.
۲) تونل HTTPS رایگان Cloudflare (cloudflared quick tunnel) خودکار اجرا می‌شود تا اپ از
   داخل تلگرام باز شود. فال‌بک: پل pinggy از راه ssh. اگر هیچ‌کدام نشد پیام به ادمین + بات سالم می‌ماند.
۳) بعد از گرفتن آدرس عمومی، دکمهٔ منوی چت با setChatMenuButton روی «🏛 معبد فرعون» تنظیم
   می‌شود — هر بار بات بالا بیاید آدرس تازه می‌شود (تونل‌های رایگان آدرسشان عوض می‌شود).
۴) APIهای امن:
      POST /api/validate {initData} → تأیید هویت (HMAC-SHA256 دقیقاً طبق سند تلگرام)
      POST /api/profile  {initData} → کیف پول دو دنیا + وضعیت هدیهٔ روزانه (فقط-خواندنی)
۵) فاز ۱ — خرید واقعی از داخل معبد:
      POST /api/shop {initData} → فهرست آیتم‌ها با قیمت/تخفیف زنده از دیتابیس ربات
      POST /api/buy  {initData,item,qty} → خرید واقعی با نگهبان اتمی طلا (دقیقاً قواعد فروشگاه ربات)
      POST /api/gift {initData} → هدیهٔ روزانهٔ معبد (هر ۲۰ ساعت)
      GET  /img/<name>.webp → عکس‌های واقعی کارت‌ها (کش ۲۴ ساعته)
۶) فاز ۲ و ۳ (V158) — همهٔ دروازه‌ها باز شدند:
      POST /api/estate    → ساختمان (دقیقاً با نام منوی ربات): ساختمان‌ها + انبار + هزینهٔ ارتقا (فقط-خواندنی)
      POST /api/collect   → برداشت واقعی تولید (آینهٔ build.py)
      POST /api/build     → ارتقای واقعی ساختمان (سطح ۵۰)
      POST /api/battle    → نبرد واقعی با حریف تصادفی (آینهٔ battle.py: شانس/غنیمت/شمشیر/XP)
      V181: اندپوینت‌های حذف‌شده (شکار/فروشگاه/ساختمان/دوئل/...) — همه در بات زنده‌اند
      POST /api/admin      → آمار امپراتوری (فقط ادمین — ۴۰۳ برای بقیه)
      POST /api/advanced   → حیوانات + لشکر + انبار آیتم‌ها (دنیای فانی)
امنیت: هیچ داده‌ای بدون امضای معتبر تلگرام پذیرفته نمی‌شود — جعل هویت ریاضی‌شده غیرممکن است.
"""
import hashlib
import hmac
import json
import os
import random
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_THIS = os.path.dirname(os.path.abspath(__file__))
_BOT_ROOT = os.path.dirname(_THIS)
if _BOT_ROOT not in os.sys.path:  # type: ignore[attr-defined]
    import sys
    sys.path.insert(0, _BOT_ROOT)

try:
    import config
    # V201-ROOTFIX: توکنِ اول از محیطِ گیت‌هاب (Secret: BOT_TOKEN) — همان‌که تلگرام با آن امضا می‌کند!
    # config.BOT_TOKEN هاردکدِ توکنِ یک باتِ قدیمیِ دیگر بود → اعتبارسنجیِ initData برای «همه» 401 می‌شد!
    BOT_TOKEN = (os.environ.get("BOT_TOKEN") or "").strip() or config.BOT_TOKEN
    ADMIN_ID = int(config.ADMIN_ID)
    DB_PATH = config.DB_PATH
    PROXY = (getattr(config, "TELEGRAM_PROXY_URL", "") or "").strip()
    PORT = int(getattr(config, "MINIAPP_PORT", 8765))
    ENABLED = bool(getattr(config, "MINIAPP_ENABLED", True))
except Exception as _cfg_e:  # بات نباید بمیرد — فقط مینی‌اپ خاموش می‌شود
    print(f"⚠️ [miniapp] config خوانده نشد ({_cfg_e}) — مینی‌اپ غیرفعال")
    ENABLED = False
    BOT_TOKEN = ADMIN_ID = DB_PATH = PROXY = None
    PORT = 8765

VERSION = __import__("config").BOT_VERSION
                  # + بازی دوم (فرعون M) اجرا شد (/lib/three.min.js) + حذف بازی «راه فرعون» — مینی‌اپ عین V167
MENU_TEXT = "PHARAOH"
CF_RELEASE = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-{arch}"
_URL_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")
_PINGGY_RE = re.compile(r"https://[a-zA-Z0-9-]+\.a\.free\.pinggy\.io")
_state = {"url": None, "proc": None, "started": False, "lock": threading.Lock(), "notified_fail": False}

# ══════════════════════════ ۱) امنیت: HMAC-SHA256 ══════════════════════════
def validate_init_data(init_data: str, max_age_hours: int = 72):
    """امضای initData را با توکن بات بررسی می‌کند — دقیقاً طبق سند رسمی تلگرام.
    خروجی: دیکشنری کاربر تاییدشده یا None (هر چیزی مشکوک = None)."""
    if not init_data or not BOT_TOKEN:
        return None
    try:
        pairs = urllib.parse.parse_qsl(init_data, keep_blank_values=True)
    except Exception:
        return None
    got_hash, fields = None, []
    for k, v in pairs:
        if k == "hash":
            got_hash = v
        else:
            fields.append((k, v))
    if not got_hash or len(got_hash) != 64:
        return None
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode("utf-8"), hashlib.sha256).digest()
    calc = hmac.new(secret, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc, got_hash):
        return None
    auth_date = 0
    user = None
    for k, v in fields:
        if k == "user":
            try:
                user = json.loads(v)
            except Exception:
                user = None
        elif k == "auth_date":
            try:
                auth_date = int(v)
            except Exception:
                pass
    if not auth_date or (max_age_hours and time.time() - auth_date > max_age_hours * 3600):
        return None
    if not isinstance(user, dict) or not user.get("id"):
        return None
    return {"user": user, "auth_date": auth_date}


# ═══════════════════ فاز ۱: فروشگاه واقعی + هدیهٔ روزانهٔ معبد ═══════════════════
# قواعد دقیقاً همان فروشگاه ربات است (handlers/shop.py) — فقط اتمی‌تر و امن‌تر:
# خرید با BEGIN IMMEDIATE و شرط موجودی در همان تراکنش انجام می‌شود (ضد TOCTOU).
GIFT_COOLDOWN = 20 * 3600  # هدیهٔ معبد هر ۲۰ ساعت
GIFT_REWARDS = {"gold": 5000, "wheat": 500, "stone": 200, "credit": 50}
# V218 (فرمان مالک): پاریتیِ کامل — هر چیزی که در فروشگاهِ بات هست اینجا هم هست، نه کم نه بیش
MA_CATEGORIES = ("shields", "weapons", "pets", "luxury", "army", "food", "entity")
MA_CAT_TITLES = {"shields": "🛡️ سپرها", "weapons": "⚔️ سلاح‌ها", "pets": "🐾 حیوانات",
                 "luxury": "👑 لوکسِ سلطنتی", "army": "🏰 لشکر فرعون",
                 "food": "🍖 غذای لشکر", "entity": "🧙 موجودیت"}
MA_QTYS = (1, 10)
_buy_rl = {}  # ضد اسپم خرید: uid → آخرین زمان خرید
_IMG_DIR = os.path.join(_THIS, "img")
_IMG_RE = re.compile(r"[a-z0-9_]+\.webp")


def _db_rw():
    """اتصال نوشتنی کوتاه‌عمر — فقط برای خرید/هدیه، تراکنش‌های چند میلی‌ثانیه‌ای"""
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    return con


def _sync_price(cur, item_key):
    """آینهٔ get_price_with_discount — قیمت با تورم + تخفیف فعال (فقط-خواندنی)"""
    cur.execute("SELECT price, inflation FROM prices WHERE item_name=?", (item_key,))
    row = cur.fetchone()
    if not row:
        return None, 0
    base = int(row[0] * (1 + (row[1] or 0) / 100))
    cur.execute("SELECT discount_percent, ends_at FROM discounts WHERE item_name=?", (item_key,))
    d = cur.fetchone()
    percent = 0
    if d and d[0]:
        valid = True
        if d[1]:
            try:
                valid = datetime.now(timezone.utc) <= datetime.fromisoformat(str(d[1]))
            except Exception:
                valid = True
        if valid:
            percent = int(d[0])
    if percent > 0:
        final = int(base * (100 - percent) / 100)
        try:
            from handlers.events import event_shop_final
            final = event_shop_final(item_key, final)
        except Exception:
            pass
        return final, percent
    try:
        from handlers.events import event_shop_final
        return event_shop_final(item_key, base), 0
    except Exception:
        return base, 0


def shop_catalog(uid: int):
    """فهرست کامل فروشگاه معبد + موجودی کاربر — فقط-خواندنی"""
    from handlers.shop import SHOP_ITEMS, ITEM_INFO_MAP
    out = {"categories": [], "user": None}
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        cur = con.cursor()
        u = cur.execute("SELECT gold, stone, wheat, wood, credit, sword_count FROM users WHERE user_id=?",
                        (int(uid),)).fetchone()
        if u:
            out["user"] = {"gold": u["gold"], "stone": u["stone"], "wheat": u["wheat"],
                           "wood": u["wood"], "credit": u["credit"], "sword_count": u["sword_count"]}
        for cat in MA_CATEGORIES:
            items = []
            for key, name, desc in SHOP_ITEMS.get(cat, []):
                price, disc = _sync_price(cur, key)
                if price is None:  # آیتم بدون قیمت ثبت‌شده → نمایش داده نمی‌شود
                    continue
                info = ITEM_INFO_MAP.get(key)
                items.append({"key": key, "name": name, "desc": desc,
                              "type": info[0] if info else cat,
                              "price": price, "discount": disc})
            if items:
                out["categories"].append({"id": cat, "title": MA_CAT_TITLES.get(cat, cat), "items": items})
    finally:
        con.close()
    return out


def buy_item(uid: int, item_key: str, qty):
    """خرید واقعی — آینهٔ buy_item ربات با تراکنش اتمی و ضد اسپم"""
    from handlers.shop import ITEM_INFO_MAP, find_item_name
    from db import ARMY_PRICES, ARMY_FOOD_INFO
    if not isinstance(qty, int) or qty < 1 or qty > 1_000_000:  # V206: تا ۱ میلیون
        return {"ok": False, "error": "bad_qty"}
    if item_key not in ITEM_INFO_MAP:
        return {"ok": False, "error": "no_item"}
    now = time.time()
    if now - _buy_rl.get(uid, 0) < 2.0:
        return {"ok": False, "error": "rate"}
    _buy_rl[uid] = now
    if len(_buy_rl) > 5000:
        for k in [k for k, v in _buy_rl.items() if v < now - 3600]:
            _buy_rl.pop(k, None)

    item_type, item_name, _ = ITEM_INFO_MAP[item_key]
    # V157-FIX (باگ پول‌سوز): سپرها و هر نوعِ بدون منطق تحویل در معبد ممنوعند —
    # در غیر این صورت طلا کم می‌شد و چیزی تحویل نمی‌شد (سپر فقط از ربات با منطق وضعیتش).
    if item_type not in ("weapon", "potion", "pet", "luxury", "army", "food", "shield", "entity"):
        return {"ok": False, "error": "no_item"}
    con = _db_rw()
    try:
        cur = con.cursor()
        price, disc = _sync_price(cur, item_key)
        if price is None:
            con.rollback()
            return {"ok": False, "error": "no_price"}
        total = price * qty
        need_gold = total
        need_stone = need_wheat = 0
        if item_type == "army":
            p = ARMY_PRICES.get(item_name, {})
            need_stone = p.get("stone", 0) * qty
            need_wheat = p.get("wheat", 0) * qty
        elif item_type == "food":
            f = ARMY_FOOD_INFO.get(item_name, {})
            need_stone = f.get("price_stone", 0) * qty
            need_wheat = f.get("price_wheat", 0) * qty

        con.execute("BEGIN IMMEDIATE")  # قفل کوتاه — ضد دوخریدِ همزمان
        u = cur.execute("SELECT gold, stone, wheat FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not u:
            con.rollback()
            return {"ok": False, "error": "no_user"}
        if u["gold"] < need_gold or u["stone"] < need_stone or u["wheat"] < need_wheat:
            con.rollback()
            return {"ok": False, "error": "poor",
                    "need": {"gold": need_gold, "stone": need_stone, "wheat": need_wheat},
                    "have": {"gold": u["gold"], "stone": u["stone"], "wheat": u["wheat"]}}
        cur.execute("UPDATE users SET gold=gold-?, stone=stone-?, wheat=wheat-? WHERE user_id=?",
                    (need_gold, need_stone, need_wheat, int(uid)))

        # اثر خرید — دقیقاً همان قواعد فروشگاه ربات
        if item_type == "weapon" and "sword" in item_key:
            cur.execute("UPDATE users SET sword_count=sword_count+? WHERE user_id=?", (qty, int(uid)))
        elif item_type in ("weapon", "potion", "luxury", "entity"):
            cur.execute(
                "INSERT INTO inventory (user_id, item_type, item_name, quantity) VALUES (?,?,?,?) "
                "ON CONFLICT(user_id, item_type, item_name) DO UPDATE SET quantity=quantity+?",
                (int(uid), item_type, item_name, qty, qty))
        elif item_type == "shield":
            # V218: پاریتیِ کاملِ سپرها — دقیقاً همان قواعدِ فروشگاهِ بات
            from utils.helpers import SHIELD_INFO, shield_category
            from datetime import timedelta as _tdd
            info = SHIELD_INFO.get(item_name)
            cat = shield_category(item_name)
            hours = info["hours"] if info else 15
            _until = (datetime.now(timezone.utc) + _tdd(hours=hours)).isoformat()
            if cat == "destroy":
                cur.execute("UPDATE users SET shield_count=1, shield_type=?, shield_until=?, "
                            "shield_destroy_type=?, shield_destroy_until=? WHERE user_id=?",
                            (item_name, _until, item_name, _until, int(uid)))
            elif cat == "attack":
                cur.execute("UPDATE users SET shield_count=1, shield_type=?, shield_until=?, "
                            "shield_attack_type=?, shield_attack_until=? WHERE user_id=?",
                            (item_name, _until, item_name, _until, int(uid)))
            else:
                cur.execute("UPDATE users SET shield_count=1, shield_type=?, shield_until=? WHERE user_id=?",
                            (item_name, _until, int(uid)))
        elif item_type == "pet":
            cur.execute(
                "INSERT OR IGNORE INTO pets (user_id, pet_type, acquired_at) VALUES (?,?,?)",
                (int(uid), item_name, datetime.now(timezone.utc).isoformat()))
        elif item_type == "army":
            cur.execute(
                "INSERT INTO army_units (user_id, unit_type, count) VALUES (?,?,?) "
                "ON CONFLICT(user_id, unit_type) DO UPDATE SET count=count+?",
                (int(uid), item_name, qty, qty))
        elif item_type == "food":
            if item_name not in ARMY_FOOD_INFO:
                con.rollback()
                return {"ok": False, "error": "no_item"}
            cur.execute(f"UPDATE army_food SET {item_name}={item_name}+? WHERE user_id=?", (qty, int(uid)))
            if cur.rowcount == 0:
                cur.execute(
                    "INSERT INTO army_food (user_id, meat, rosary, chick, last_fed) VALUES (?,?,?,?,?)",
                    (int(uid),
                     qty if item_name == "meat" else 0,
                     qty if item_name == "rosary" else 0,
                     qty if item_name == "chick" else 0,
                     datetime.now(timezone.utc).isoformat()))

        con.commit()
        b = cur.execute("SELECT gold, stone, wheat, sword_count FROM users WHERE user_id=?",
                        (int(uid),)).fetchone()
        return {"ok": True, "item": find_item_name(item_key), "qty": qty, "total": total,
                "discount": disc,
                "balances": {"gold": b["gold"], "stone": b["stone"],
                             "wheat": b["wheat"], "sword_count": b["sword_count"]}}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] buy error: {_e}")
        return {"ok": False, "error": "server"}
    finally:
        con.close()


def _gift_table(cur):
    cur.execute("CREATE TABLE IF NOT EXISTS miniapp_claims ("
                "user_id INTEGER PRIMARY KEY, last_ts INTEGER)")


def gift_status(uid: int):
    """وضعیت هدیهٔ روزانه — فقط-خواندنی (برای پروفایل/خانه)"""
    try:
        con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
        try:
            cur = con.cursor()
            _gift_table(cur)  # امن: CREATE IF NOT EXISTS روی فقط-خواندنی خطا می‌دهد → پایین هندل می‌شود
            con.commit()
            row = cur.execute("SELECT last_ts FROM miniapp_claims WHERE user_id=?", (int(uid),)).fetchone()
        finally:
            con.close()
    except Exception:
        row = None  # جدول هنوز ساخته نشده = هرگز ادعا نکرده = آماده
    now = time.time()
    if row and row[0] and now - row[0] < GIFT_COOLDOWN:
        return {"ready": False, "next_in": int(GIFT_COOLDOWN - (now - row[0]))}
    return {"ready": True, "next_in": 0}


def gift_claim(uid: int):
    """هدیهٔ روزانهٔ معبد — یک‌بار در ۲۰ ساعت، با تراکنش اتمی"""
    con = _db_rw()
    try:
        cur = con.cursor()
        _gift_table(cur)
        con.commit()
        con.execute("BEGIN IMMEDIATE")
        row = cur.execute("SELECT last_ts FROM miniapp_claims WHERE user_id=?", (int(uid),)).fetchone()
        now = time.time()
        if row and row[0] and now - row[0] < GIFT_COOLDOWN:
            con.rollback()
            return {"ok": False, "error": "cooldown",
                    "next_in": int(GIFT_COOLDOWN - (now - row[0]))}
        cur.execute("INSERT INTO miniapp_claims (user_id, last_ts) VALUES (?,?) "
                    "ON CONFLICT(user_id) DO UPDATE SET last_ts=excluded.last_ts",
                    (int(uid), int(now)))
        cur.execute("UPDATE users SET gold=gold+?, wheat=wheat+?, stone=stone+?, credit=credit+? "
                    "WHERE user_id=?",
                    (GIFT_REWARDS["gold"], GIFT_REWARDS["wheat"], GIFT_REWARDS["stone"],
                     GIFT_REWARDS["credit"], int(uid)))
        con.commit()
        return {"ok": True, "rewards": dict(GIFT_REWARDS), "next_in": GIFT_COOLDOWN}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] gift error: {_e}")
        return {"ok": False, "error": "server"}
    finally:
        con.close()


# ════════════════════ فاز ۲ و ۳ (V158): ساختمان، نبرد، شکار، دنیای ابدی، ماعت، دادگاه ════════════════════
# همهٔ اعداد و قواعد آینهٔ دقیق هندلرهای ربات‌اند:
#   ساختمان ← build.py + db.production_rate/storage_capacity/upgrade_cost
#   نبرد  ← battle.py (شانس ۵۵٪، غنیمت بر پایهٔ pure_wins، شمشیر −۱، XP ±)
# امنیت: همهٔ نوشتن‌ها BEGIN IMMEDIATE کوتاه + ضد اسپم + uid فقط از initData معتبر.

_RL_SECS = {"battle": 5.0, "hunt": 2.0, "pray": 2.0, "sacr": 2.0, "asc": 2.0,
            "ebuy": 2.0, "col": 1.0, "bld": 1.0,
            # V159 فاز ۴
            "duel": 2.0, "expl": 2.0, "guard": 2.0, "bshit": 2.0, "ecol": 1.0, "ebld": 1.0,
            # V160 فاز ۵
            "bank": 1.0, "exch": 1.0, "cdon": 1.0, "angl": 1.0, "steal": 2.0}
_rl = {k: {} for k in _RL_SECS}  # kind → {uid: last_ts}


def _rl_ok(kind: str, uid: int) -> bool:
    now = time.time()
    d = _rl[kind]
    if now - d.get(uid, 0) < _RL_SECS[kind]:
        return False
    d[uid] = now
    if len(d) > 5000:
        for k in [k for k, v in d.items() if v < now - 3600]:
            d.pop(k, None)
    return True


def _hour_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d%H")


_MORTAL_XP = None  # V185-FIX: جدول XP باید در سطح ماژول مقدار اولیه داشته باشد — وگرنه battle کرش می‌کرد


def _xp_table():
    global _MORTAL_XP
    if _MORTAL_XP is None:
        try:
            from db import LEVEL_XP_TABLE, MAX_PLAYER_LEVEL
            _MORTAL_XP = (dict(LEVEL_XP_TABLE), int(MAX_PLAYER_LEVEL))
        except Exception:
            _MORTAL_XP = ({i: 100 for i in range(1, 21)}, 20)
    return _MORTAL_XP


def _player_xp_delta(cur, uid: int, delta: int) -> int:
    """آینهٔ add_player_xp — V176: بدون هدیهٔ سطح (فرمان مالک). خروجی: تعداد سطح‌های گرفته‌شده."""
    table, maxl = _xp_table()
    r = cur.execute("SELECT player_level, level_xp, is_admin FROM users WHERE user_id=?",
                    (int(uid),)).fetchone()
    if not r or r["is_admin"]:
        return 0
    lvl = r["player_level"] or 1
    xp = r["level_xp"] or 0
    if delta < 0:
        new_xp = xp + delta
        while new_xp < 0 and lvl > 1:
            lvl -= 1
            new_xp += table.get(lvl, 100)
        new_xp = max(0, new_xp)
        cur.execute("UPDATE users SET player_level=?, level_xp=? WHERE user_id=?", (lvl, new_xp, int(uid)))
        return 0
    if lvl >= maxl:
        return 0
    new_xp = xp + delta
    gained = 0
    while lvl < maxl:
        need = table.get(lvl, 100)
        if new_xp >= need:
            new_xp -= need
            lvl += 1
            gained += 1
            # V179: جایزهٔ سطح ۲۰ فانی — آینهٔ db.add_player_xp (۲۵M طلا + ۳۰M گندم + ۲۰M سنگ + ۲۰M چوب)
            if lvl == 20:
                cur.execute(
                    "UPDATE users SET gold = gold + 25000000, "
                    "wheat = wheat + 30000000, "
                    "stone = stone + 20000000, "
                    "wood = wood + 20000000 "
                    "WHERE user_id=?", (int(uid),))
            # V176 (فرمان مالک): هدیهٔ سطوح دیگر حذف شد — سطح فقط با XP
        else:
            break
    cur.execute("UPDATE users SET player_level=?, level_xp=? WHERE user_id=?", (lvl, new_xp, int(uid)))
    return gained


def _prod_rate(btype, level):
    return {"farm": level * 20, "mine": level * 18, "woodshop": level * 18,
            "goldfactory": level * 2}.get(btype, 0)


def _store_cap(level):
    return min(level * 200, 10000)


def _build_cost(btype, level):
    base = {"farm": 20, "mine": 24, "woodshop": 24, "goldfactory": 80}.get(btype, 20)
    g = int(base * (1.5 ** level))
    r = int(g * 0.5)
    return {"gold": g, "stone": r if btype != "mine" else 0,
            "wood": r if btype != "woodshop" else 0,
            "wheat": r if btype == "goldfactory" else 0}


BUILD_MAX_LEVEL = 50  # V183 (مطابق V178)

# V183: نام‌های ساختمان‌ها (مطابق نمایش ربات — utils/messages.py)
BUILD_NAMES = {"farm": "🌾 مزرعه", "mine": "⛏️ معدن سنگ",
               "woodshop": "🪵 کارگاه چوب", "goldfactory": "🏭 کارخانهٔ طلا"}

# V185-FIX: نگاشت ساختمان→منبع که BUILD_RES تعریف نشده بود و collect/build کرش می‌کردند
BUILD_RES = {"farm": "wheat", "mine": "stone", "woodshop": "wood", "goldfactory": "gold"}


def estate_of(uid: int):
    """وضعیت ساختمان‌های فانی (آینهٔ «ساختمان» ربات) — ساختمان‌ها + موجودی (فقط-خواندنی)"""
    out = {"buildings": [], "user": None}
    try:
        con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
        con.row_factory = sqlite3.Row
        try:
            u = con.execute("SELECT gold, stone, wheat, wood FROM users WHERE user_id=?",
                            (int(uid),)).fetchone()
            if u:
                out["user"] = dict(u)
            rows = con.execute("SELECT type, level, stored FROM buildings WHERE user_id=?",
                               (int(uid),)).fetchall()
            have = {r["type"]: r for r in rows}
            for btype in ("farm", "mine", "woodshop", "goldfactory"):
                r = have.get(btype)
                level = r["level"] if r else 1
                stored = (r["stored"] or 0) if r else 0
                cost = _build_cost(btype, level)
                out["buildings"].append({
                    "type": btype, "name": BUILD_NAMES[btype], "level": level,
                    "stored": stored, "cap": _store_cap(level),
                    "rate": _prod_rate(btype, level),
                    "cost": cost, "maxed": level >= BUILD_MAX_LEVEL})
        finally:
            con.close()
    except Exception as _e:
        print(f"[miniapp] estate read skip: {_e}")
    return out


def _e_score_mirror(cur, uid: int, kind: str, points: int):
    """آینهٔ امتیاز لیدربورد ۳۰ روزه — V185-FIX: این تابع در V184 فراموش شده بود
    و collect/battle مینی‌اپ با NameError کرش می‌کردند"""
    row = cur.execute("SELECT id FROM mortal_periods WHERE kind=? AND status='active' "
                      "ORDER BY id DESC LIMIT 1", (kind,)).fetchone()
    if not row:
        cur.execute("INSERT INTO mortal_periods (kind, started_at, ends_at, status) "
                    "VALUES (?, datetime('now'), datetime('now', '+30 days'), 'active')", (kind,))
        row = cur.execute("SELECT id FROM mortal_periods WHERE kind=? AND status='active' "
                          "ORDER BY id DESC LIMIT 1", (kind,)).fetchone()
    pid = row[0]
    cur.execute("INSERT INTO mortal_scores (period_id, kind, user_id, score) VALUES (?,?,?,?) "
                "ON CONFLICT(period_id, kind, user_id) DO UPDATE SET score = score + excluded.score",
                (int(pid), kind, int(uid), int(points)))


def collect_do(uid: int, btype=None):
    """برداشت — آینهٔ collect_building / collect_all با تراکنش اتمی"""
    if btype is not None and btype not in BUILD_RES:
        return {"ok": False, "error": "no_building"}
    con = _db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        if btype:
            rows = cur.execute("SELECT id, type, stored FROM buildings WHERE user_id=? AND type=?",
                               (int(uid), btype)).fetchall()
        else:
            rows = cur.execute("SELECT id, type, stored FROM buildings WHERE user_id=?",
                               (int(uid),)).fetchall()
        totals = {}
        now_iso = datetime.now(timezone.utc).isoformat()
        touched = 0
        for r in rows:
            stored = r["stored"] or 0
            if stored <= 0:
                continue
            res = BUILD_RES[r["type"]]
            totals[res] = totals.get(res, 0) + stored
            cur.execute("UPDATE buildings SET stored=0, last_collected=? WHERE id=?", (now_iso, r["id"]))
            touched += 1
        if not touched:
            con.rollback()
            return {"ok": False, "error": "empty"}
        sets = ", ".join(f"{k}={k}+?" for k in totals)
        cur.execute(f"UPDATE users SET {sets} WHERE user_id=?",
                    tuple(totals.values()) + (int(uid),))
        # امتیاز لیدربورد فانی: ۱ امتیاز برداشت در هر ساعت (آینهٔ mortal_collect_score)
        _col_hk = getattr(collect_do, "_hk", {})
        if _col_hk.get(uid) != _hour_key():
            _col_hk[uid] = _hour_key()
            collect_do._hk = _col_hk
            _e_score_mirror(cur, uid, "mortal", 1)
        con.commit()
        b = cur.execute("SELECT gold, stone, wheat, wood FROM users WHERE user_id=?",
                        (int(uid),)).fetchone()
        return {"ok": True, "collected": totals,
                "balances": {"gold": b["gold"], "stone": b["stone"],
                             "wheat": b["wheat"], "wood": b["wood"]}}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] collect error: {_e}")
        return {"ok": False, "error": "server"}
    finally:
        con.close()


def build_upgrade_do(uid: int, btype: str):
    """ارتقای ساختمان — آینهٔ upgrade_building (سطح ۵۰ سقف)"""
    if btype not in BUILD_RES:
        return {"ok": False, "error": "no_building"}
    con = _db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        b = cur.execute("SELECT id, level FROM buildings WHERE user_id=? AND type=?",
                        (int(uid), btype)).fetchone()
        if not b:
            cur.execute("INSERT INTO buildings (user_id, type, level, stored) VALUES (?,?,1,0)",
                        (int(uid), btype))
            cur.execute("SELECT id, level FROM buildings WHERE user_id=? AND type=?",
                        (int(uid), btype))
            b = cur.fetchone()
        if b["level"] >= BUILD_MAX_LEVEL:
            con.rollback()
            return {"ok": False, "error": "max_level"}
        cost = _build_cost(btype, b["level"])
        u = cur.execute("SELECT gold, stone, wood, wheat FROM users WHERE user_id=?",
                        (int(uid),)).fetchone()
        if not u:
            con.rollback()
            return {"ok": False, "error": "no_user"}
        for res in ("gold", "stone", "wood", "wheat"):
            if cost.get(res, 0) and u[res] < cost[res]:
                con.rollback()
                return {"ok": False, "error": "poor", "res": res,
                        "need": cost[res], "have": u[res]}
        cur.execute("UPDATE users SET gold=gold-?, stone=stone-?, wood=wood-?, wheat=wheat-? "
                    "WHERE user_id=?",
                    (cost["gold"], cost["stone"], cost["wood"], cost["wheat"], int(uid)))
        cur.execute("UPDATE buildings SET level=level+1 WHERE id=?", (b["id"],))
        con.commit()
        b2 = cur.execute("SELECT level FROM buildings WHERE id=?", (b["id"],)).fetchone()
        bal = cur.execute("SELECT gold, stone, wood, wheat FROM users WHERE user_id=?",
                          (int(uid),)).fetchone()
        return {"ok": True, "level": b2["level"], "cost": cost,
                "balances": {"gold": bal["gold"], "stone": bal["stone"],
                             "wheat": bal["wheat"], "wood": bal["wood"]}}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] build error: {_e}")
        return {"ok": False, "error": "server"}
    finally:
        con.close()


# ────────────────── میدان نبرد (آینهٔ battle.py) ──────────────────
# ═══ V218 (فرمان مالک): پیش‌نمایشِ حریف + حریفِ بعدی با هزینه + ژنتیکِ واقعی ═══
REROLL_COST = {"gold": 50, "wheat": 50, "stone": 3, "wood": 3}
_BATTLE_PREVIEW = {}  # uid → {"foe": uid, "ts": float, "chance": float}


def _battle_gene_mult(cur, uid):
    """ضریبِ ژنتیکیِ نبرد — ژنِ قدرت (str) و ایمنی (imm) واقعاً اثر دارند 🧬
    V236fix: ستونِ خیالیِ users.genome حذف شد — از سیستمِ واقعیِ ژنومِ مینی‌اپ (_genome_get) می‌خواند
    (قبلاً کرشِ «no such column: genome» می‌داد و میدانِ نبرد/موجودیت می‌مردند!)"""
    try:
        g = (_genome_get(cur, int(uid)) or {}).get("genes") or {}
    except Exception:
        g = {}
    try:
        strv = float(g.get("str", 50))
        immv = float(g.get("imm", 50))
    except Exception:
        strv, immv = 50.0, 50.0
    return max(0.6, min(1.6, 1.0 + (strv - 50.0) / 220.0 + (immv - 50.0) / 380.0))


def _army_power(cur, uid):
    tot = 0
    for r in cur.execute("SELECT unit_type, count FROM army_units WHERE user_id=? AND count>0",
                         (int(uid),)).fetchall():
        tot += int(WAR_ARMY_PW.get(r[0], 0)) * int(r[1] or 0)
    return tot


def battle_preview_do(uid: int, reroll: bool = False):
    """حریفِ بعدی — بارِ اول رایگان؛ هر رفرش: ۵۰ طلا + ۵۰ گندم + ۳ سنگ + ۳ چوب"""
    con = _db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        me = cur.execute("SELECT user_id, first_name, player_level, sword_count, wins, losses,"
                         " is_jailed, is_frozen, is_blocked FROM users WHERE user_id=?",
                         (int(uid),)).fetchone()
        if not me:
            con.rollback()
            return {"ok": False, "error": "no_user"}
        if me["is_jailed"] or me["is_frozen"] or me["is_blocked"]:
            con.rollback()
            return {"ok": False, "error": "locked"}
        if reroll:
            poor = {}
            for k, v in REROLL_COST.items():
                have = cur.execute(f"SELECT {k} FROM users WHERE user_id=?", (int(uid),)).fetchone()
                if int(have[0] or 0) < v:
                    poor[k] = v
            if poor:
                con.rollback()
                return {"ok": False, "error": "poor_reroll", "need": poor}
            sets = ", ".join(f"{k}=max(0,{k}-?)" for k in REROLL_COST)
            cur.execute(f"UPDATE users SET {sets} WHERE user_id=?",
                        (*REROLL_COST.values(), int(uid)))
        b = cur.execute("SELECT gold, wheat, stone, wood FROM users WHERE user_id=?",
                        (int(uid),)).fetchone()
        cands = cur.execute(
            "SELECT user_id, first_name, player_level, gold, shield_attack_until"
            " FROM users WHERE user_id != ? AND is_admin = 0 AND is_jailed = 0"
            "  AND is_frozen = 0 AND is_blocked = 0 AND gold > 200"
            " ORDER BY RANDOM() LIMIT 30", (int(uid),)).fetchall()
        foe = None
        for c in cands:
            until = c["shield_attack_until"]
            if until:
                try:
                    if datetime.fromisoformat(str(until)) > datetime.now(timezone.utc):
                        continue
                except Exception:
                    pass
            foe = c
            break
        if foe is None:
            con.rollback()
            return {"ok": False, "error": "no_target"}
        my_p = max(1, int(_army_power(cur, uid) * _battle_gene_mult(cur, uid)) + 300 * int(me["player_level"] or 1))
        foe_p = max(1, int(_army_power(cur, foe["user_id"]) * _battle_gene_mult(cur, foe["user_id"])) + 300 * int(foe["player_level"] or 1))
        chance = max(0.20, min(0.85, my_p / max(1, my_p + foe_p) + 0.05))
        _BATTLE_PREVIEW[int(uid)] = {"foe": int(foe["user_id"]), "ts": time.time(), "chance": chance}
        con.commit()
        return {"ok": True, "foe": {"name": foe["first_name"] or "فرعون", "level": int(foe["player_level"] or 1),
                                    "power": foe_p},
                "me": {"power": my_p}, "chance": round(chance, 3),
                "reroll_cost": REROLL_COST,
                "balances": {"gold": b["gold"], "wheat": b["wheat"], "stone": b["stone"], "wood": b["wood"]}}
    except Exception as e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] battle_preview skip: {e}")
        return {"ok": False, "error": "server", "detail": str(e)[:120]}
    finally:
        con.close()


# ═══ V218 (فرمان مالک): موجودیتِ مینی‌اپ — پنل + شکارِ کاربران 🌙 ═══
ENTITY_RACE_FA = {"werewolf": "🐺 گرگینه", "vampire": "🦇 خون‌آشام", "hunter": "🏹 شکارچی", "wizard": "🧙 جادوگر"}
ENTITY_RACE_POWER = {"werewolf": 1.25, "vampire": 1.0, "hunter": 1.15, "wizard": 0.95}
ENTITY_HUNT_CD_MIN = 60          # شکارِ کاربران در مینی‌اپ — یک بار در ساعت
ENTITY_LOOT_PCT = (0.05, 0.12)   # ۵ تا ۱۲٪ داراییِ شکار

def _my_entity(cur, uid):
    r = cur.execute("SELECT race, hunts_total, hunts_won, hunt_last_start, hunter_stage, tattoo_pct"
                    " FROM entity_users WHERE user_id=?", (int(uid),)).fetchone()
    if not r:
        return None
    return {"race": r[0], "hunts_total": int(r[1] or 0), "hunts_won": int(r[2] or 0),
            "last_start": r[3], "hunter_stage": int(r[4] or 0), "tattoo_pct": float(r[5] or 0)}


def entity_panel_do(uid: int):
    from datetime import datetime as _dtm, timezone as _tz
    con = _db_rw()
    try:
        cur = con.cursor()
        me = cur.execute("SELECT player_level, gold, wheat, stone, wood FROM users WHERE user_id=?",
                         (int(uid),)).fetchone()
        if not me:
            return {"ok": False, "error": "no_user"}
        eu = _my_entity(cur, uid)
        lvl_req = 15
        cd_left = 0
        if eu and eu.get("last_start"):
            try:
                ls = _dtm.fromisoformat(str(eu["last_start"]))
                if ls.tzinfo is None:
                    ls = ls.replace(tzinfo=_tz.utc)
                cd_left = max(0, int(ENTITY_HUNT_CD_MIN - (now_ts() - ls.timestamp()) / 60.0))
            except Exception:
                cd_left = ENTITY_HUNT_CD_MIN
        # V236fix: ژنومِ واقعیِ مینی‌اپ (قبلاً ستونِ خیالیِ users.genome → کرشِ پنلِ موجودیت)
        try:
            genes = (_genome_get(cur, int(uid)) or {}).get("genes") or {}
        except Exception:
            genes = {}
        blood = 0
        try:
            br = cur.execute("SELECT units FROM entity_blood_bank WHERE user_id=?", (int(uid),)).fetchone()
            blood = int(br[0]) if br else 0
        except Exception:
            blood = 0
        return {"ok": True, "level": int(me["player_level"] or 1), "level_req": lvl_req,
                "race": (eu or {}).get("race"), "races": ENTITY_RACE_FA,
                "energy": _wizard_energy(cur, uid) if eu and eu["race"] == "wizard" else None,
                "blood": blood if eu and eu["race"] == "vampire" else None,
                "hunter": ({"stage": eu["hunter_stage"], "tattoo": int(eu["tattoo_pct"])} if eu and eu["race"] == "hunter" else None),
                "hunts": {"total": (eu or {}).get("hunts_total", 0), "won": (eu or {}).get("hunts_won", 0)},
                "cd_left": cd_left, "genes": genes,
                "balances": {"gold": me["gold"], "wheat": me["wheat"], "stone": me["stone"], "wood": me["wood"]}}
    finally:
        con.close()


def now_ts():
    import time as _t
    return _t.time()


def _wizard_energy(cur, uid):
    try:
        r = cur.execute("SELECT energy FROM entity_wizards WHERE user_id=?", (int(uid),)).fetchone()
        return int(r[0]) if r and r[0] is not None else None
    except Exception:
        return None


def _entity_power(cur, uid, race):
    base = _army_power(cur, uid) + 1500
    mult = ENTITY_RACE_POWER.get(race, 1.0) * _battle_gene_mult(cur, uid)
    return max(1, int(base * mult))


def entity_hunt_preview_do(uid: int, reroll: bool = False):
    """شکارِ کاربران — حریفِ بعدی با همان هزینهٔ میدان نبرد؛ ده لول خفن‌تر 🌙"""
    from datetime import datetime as _dtm, timezone as _tz
    con = _db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        me = cur.execute("SELECT player_level, is_jailed, is_frozen, is_blocked FROM users WHERE user_id=?",
                         (int(uid),)).fetchone()
        if not me:
            con.rollback()
            return {"ok": False, "error": "no_user"}
        if me["is_jailed"] or me["is_frozen"] or me["is_blocked"]:
            con.rollback()
            return {"ok": False, "error": "locked"}
        eu = _my_entity(cur, uid)
        if not eu or not eu.get("race"):
            con.rollback()
            return {"ok": False, "error": "no_race", "msg": "اول از «دیگر ← موجودیت» در بات نژادت را انتخاب کن"}
        if eu.get("last_start"):
            try:
                ls = _dtm.fromisoformat(str(eu["last_start"]))
                if ls.tzinfo is None:
                    ls = ls.replace(tzinfo=_tz.utc)
                left = max(0, int(ENTITY_HUNT_CD_MIN - (now_ts() - ls.timestamp()) / 60.0))
                if left > 0:
                    con.rollback()
                    return {"ok": False, "error": "cooldown", "left": left}
            except Exception:
                pass
        if reroll:
            poor = {}
            for k, v in REROLL_COST.items():
                have = cur.execute(f"SELECT {k} FROM users WHERE user_id=?", (int(uid),)).fetchone()
                if int(have[0] or 0) < v:
                    poor[k] = v
            if poor:
                con.rollback()
                return {"ok": False, "error": "poor_reroll", "need": poor}
            sets = ", ".join(f"{k}=max(0,{k}-?)" for k in REROLL_COST)
            cur.execute(f"UPDATE users SET {sets} WHERE user_id=?", (*REROLL_COST.values(), int(uid)))
        cands = cur.execute(
            "SELECT user_id, first_name, player_level, gold, wheat, stone, wood"
            " FROM users WHERE user_id != ? AND is_admin = 0 AND is_jailed = 0"
            "  AND is_frozen = 0 AND is_blocked = 0 AND gold > 300"
            " ORDER BY RANDOM() LIMIT 30", (int(uid),)).fetchall()
        prey = cands[0] if cands else None
        if prey is None:
            con.rollback()
            return {"ok": False, "error": "no_target"}
        pr = cur.execute("SELECT race FROM entity_users WHERE user_id=?", (prey["user_id"],)).fetchone()
        prey_race = pr[0] if pr else None
        my_p = _entity_power(cur, uid, eu["race"])
        fo_p = _entity_power(cur, prey["user_id"], prey_race)
        chance = max(0.25, min(0.88, my_p / max(1, my_p + fo_p) + (0.10 if eu["race"] == "werewolf" else 0.0)))
        _BATTLE_PREVIEW[int(uid)] = {"foe": int(prey["user_id"]), "ts": time.time(), "chance": chance,
                                     "mode": "hunt"}
        b = cur.execute("SELECT gold, wheat, stone, wood FROM users WHERE user_id=?", (int(uid),)).fetchone()
        con.commit()
        return {"ok": True, "my_race": eu["race"], "races_fa": ENTITY_RACE_FA,
                "prey": {"name": prey["first_name"] or "فرعون", "level": int(prey["player_level"] or 1),
                         "race": prey_race, "power": fo_p,
                         "assets": {"gold": prey["gold"], "wheat": prey["wheat"], "stone": prey["stone"], "wood": prey["wood"]}},
                "me": {"power": my_p}, "chance": round(chance, 3),
                "balances": {"gold": b["gold"], "wheat": b["wheat"], "stone": b["stone"], "wood": b["wood"]}}
    except Exception as e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] entity_preview skip: {e}")
        return {"ok": False, "error": "server", "detail": str(e)[:120]}
    finally:
        con.close()


def entity_hunt_do(uid: int):
    """یورشِ نهایی به شکار — غنیمت ۵ تا ۱۲٪ داراییِ طعمه؛ شکست = ۳٪ طلای تو"""
    import random as _rd
    from datetime import datetime as _dtm, timezone as _tz
    con = _db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        me = cur.execute("SELECT first_name, gold, wheat, stone, wood, is_jailed, is_frozen, is_blocked"
                         " FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not me:
            con.rollback()
            return {"ok": False, "error": "no_user"}
        if me["is_jailed"] or me["is_frozen"] or me["is_blocked"]:
            con.rollback()
            return {"ok": False, "error": "locked"}
        pv = _BATTLE_PREVIEW.pop(int(uid), None)
        if not pv or pv.get("mode") != "hunt" or time.time() - float(pv.get("ts", 0)) > 600:
            con.rollback()
            return {"ok": False, "error": "no_preview"}
        prey = cur.execute("SELECT user_id, first_name, gold, wheat, stone, wood, shield_attack_until"
                           " FROM users WHERE user_id=?", (int(pv["foe"]),)).fetchone()
        if not prey or int(prey["user_id"]) == int(uid):
            con.rollback()
            return {"ok": False, "error": "no_target"}
        until = prey["shield_attack_until"]
        if until:
            try:
                if datetime.fromisoformat(str(until)) > datetime.now(timezone.utc):
                    con.rollback()
                    return {"ok": False, "error": "shielded"}
            except Exception:
                pass
        eu = _my_entity(cur, uid)
        race = (eu or {}).get("race") or "werewolf"
        my_p = _entity_power(cur, uid, race)
        pr = cur.execute("SELECT race FROM entity_users WHERE user_id=?", (prey["user_id"],)).fetchone()
        fo_p = _entity_power(cur, prey["user_id"], pr[0] if pr else None)
        chance = max(0.25, min(0.88, pv.get("chance") or my_p / max(1, my_p + fo_p)))
        won = _rd.random() < chance
        now_iso = datetime.now(_tz.utc).isoformat()
        loot = {}
        if won:
            fa = {"gold": prey["gold"] or 0, "wheat": prey["wheat"] or 0,
                  "stone": prey["stone"] or 0, "wood": prey["wood"] or 0}
            pct = _rd.uniform(*ENTITY_LOOT_PCT)
            loot = {k: int(v * pct) for k, v in fa.items()}
            loot["gold"] = max(0, min(loot["gold"], fa["gold"]))
            loot["wheat"] = max(0, min(loot["wheat"], fa["wheat"]))
            loot["stone"] = max(0, min(loot["stone"], fa["stone"]))
            loot["wood"] = max(0, min(loot["wood"], fa["wood"]))
            cur.execute("UPDATE users SET gold=gold+?, wheat=wheat+?, stone=stone+?, wood=wood+? WHERE user_id=?",
                        (loot["gold"], loot["wheat"], loot["stone"], loot["wood"], int(uid)))
            cur.execute("UPDATE users SET gold=max(0,gold-?), wheat=max(0,wheat-?), stone=max(0,stone-?), wood=max(0,wood-?)"
                        " WHERE user_id=?",
                        (loot["gold"], loot["wheat"], loot["stone"], loot["wood"], int(prey["user_id"])))
            _player_xp_delta(cur, uid, 30)
            _e_score_mirror(cur, uid, "entity_hunt_win", 15)
        else:
            lose = int((me["gold"] or 0) * 0.03)
            cur.execute("UPDATE users SET gold=max(0,gold-?) WHERE user_id=?", (lose, int(uid)))
            cur.execute("UPDATE users SET gold=gold+? WHERE user_id=?", (lose, int(prey["user_id"])))
            _player_xp_delta(cur, uid, 8)
        cur.execute(
            "INSERT INTO entity_users (user_id, race, hunts_total, hunts_won, hunt_last_start)"
            " VALUES (?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET"
            " hunts_total=hunts_total+1, hunts_won=hunts_won+?, hunt_last_start=?",
            (int(uid), race, 1, 1 if won else 0, now_iso, 1 if won else 0, now_iso))
        con.commit()
        b = cur.execute("SELECT gold, wheat, stone, wood FROM users WHERE user_id=?", (int(uid),)).fetchone()
        return {"ok": True, "won": bool(won), "chance": round(chance, 3),
                "prey_name": prey["first_name"] or "فرعون", "loot": loot if won else None,
                "lose_gold": 0 if won else lose,
                "balances": {"gold": b["gold"], "wheat": b["wheat"], "stone": b["stone"], "wood": b["wood"]}}
    except Exception as e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] entity_hunt skip: {e}")
        return {"ok": False, "error": "server", "detail": str(e)[:120]}
    finally:
        con.close()


def battle_do(uid: int, insured: bool = False):
    """نبرد واقعی با حریف تصادفی — دقیقاً فرمول battle.py:
    شانس ۰.۵۵ (کلمپ ۰.۲۰-۰.۸۵) · غنیمت بر پایهٔ pure_wins حریف و سقف دارایی‌اش
    · شمشیر −۱ · XP +۲۰/−۲ · ردیف battles + ۱۰ امتیاز لیدربورد.
    V162 بیمهٔ نبرد (پیشنهاد ۲۳): با insured=True حق بیمهٔ داینامیک کسر و
    در باخت ۵۰٪ غرامت طلا برمی‌گردد — نرخ بر پایهٔ سابقهٔ برد/باخت."""
    if not _rl_ok("battle", uid):
        return {"ok": False, "error": "rate"}
    con = _db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        me = cur.execute(
            "SELECT user_id, first_name, gold, wheat, stone, wood, sword_count, wins, losses,"
            " pure_wins, player_level, is_jailed, is_frozen, is_blocked"
            " FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not me:
            con.rollback()
            return {"ok": False, "error": "no_user"}
        if me["is_jailed"] or me["is_frozen"] or me["is_blocked"]:
            con.rollback()
            return {"ok": False, "error": "locked"}
        if (me["sword_count"] or 0) < 1:
            con.rollback()
            return {"ok": False, "error": "no_sword"}
        premium = 0
        if insured:
            from miniapp.features_v162 import insurance_premium
            premium, _lr = insurance_premium(me["wins"], me["losses"])
            if (me["gold"] or 0) < premium:
                con.rollback()
                return {"ok": False, "error": "no_gold_ins", "premium": premium}
        now_iso = datetime.now(timezone.utc).isoformat()
        # V218: حریفِ پیش‌نمایش‌شده (حریفِ بعدی) اولویت دارد — همان که دیدی، همان را می‌جنگی
        _pv = _BATTLE_PREVIEW.pop(int(uid), None)
        if _pv and time.time() - float(_pv.get("ts", 0)) < 600:
            _f = cur.execute(
                "SELECT user_id, first_name, gold, wheat, stone, wood, pure_wins, shield_attack_until"
                " FROM users WHERE user_id=?", (int(_pv["foe"]),)).fetchone()
            if _f and int(_f["user_id"]) != int(uid):
                foe = _f
        # حریف تصادفی: غیرادمین، سالم، با غنیمت معنی‌دار، بدون سپر حملهٔ فعال
        cands = cur.execute(
            "SELECT user_id, first_name, gold, wheat, stone, wood, pure_wins,"
            " shield_attack_until"
            " FROM users"
            " WHERE user_id != ? AND is_admin = 0 AND is_jailed = 0 AND is_frozen = 0"
            "  AND is_blocked = 0 AND gold > 200"
            " ORDER BY RANDOM() LIMIT 25", (int(uid),)).fetchall()
        foe = None
        for c in cands:
            until = c["shield_attack_until"]
            if until:
                try:
                    if datetime.fromisoformat(str(until)) > datetime.now(timezone.utc):
                        continue
                except Exception:
                    pass
            foe = c
            break
        if foe is None:
            con.rollback()
            return {"ok": False, "error": "no_target"}
        # V218: شانسِ واقعیِ ژنتیکی — قدرتِ لشکر × ژنِ قدرت/ایمنی + سطح
        _my_p = max(1, int(_army_power(cur, uid) * _battle_gene_mult(cur, uid)) + 300 * int(me["player_level"] or 1))
        _foe_p = max(1, int(_army_power(cur, foe["user_id"]) * _battle_gene_mult(cur, foe["user_id"])) + 300 * 50)
        # V220: آیتم‌هایِ جنگی — اثرِ واقعی + پیامِ مصرف در مینی‌اپ
        _war_notes = ""
        try:
            from handlers.adv219 import warshop_consume
            # V220.1: با «همان اتصالِ نبرد» — نه اتصالِ جدا (قفلِ دیتابیس ممنوع!)
            if warshop_consume(int(uid), "super_sword", con):
                _my_p = max(1, int(_my_p * 1.70))
                _war_notes = "⚡ شمشیرِ ابرقدرتی مصرف شد — قدرتِ تو ۷۰٪ بیشتر بود\n"
        except Exception:
            pass
        _war_deadly = False
        try:
            from handlers.adv219 import warshop_consume
            _war_deadly = warshop_consume(int(uid), "deadly_potion", con)
        except Exception:
            pass
        win_chance = max(0.20, min(0.85, 0.55 + (_my_p - _foe_p) / max(1, _my_p + _foe_p) * 0.30))
        attacker_wins = random.random() < win_chance
        if attacker_wins:
            loot_gold = random.randint(40, min(10000, 40 + (foe["pure_wins"] or 0) * 5))
            loot_wheat = random.randint(20, min(5000, 20 + (foe["pure_wins"] or 0) * 3))
            loot_stone = int(loot_gold * 0.3)
            loot_wood = int(loot_gold * 0.2)
            win_gold = random.randint(20, 50)
            # V124: غنیمت حداکثر به اندازهٔ دارایی واقعی حریف
            loot_gold = min(loot_gold, foe["gold"] or 0)
            loot_wheat = min(loot_wheat, foe["wheat"] or 0)
            loot_stone = min(loot_stone, foe["stone"] or 0)
            loot_wood = min(loot_wood, foe["wood"] or 0)
            # V220: معجونِ کشنده — ۱۵٪ اضافه از داراییِ حریف (سقف: ۱۰M/۱۵M/۵M/۵M)
            if _war_deadly:
                st_gold = min(int((foe["gold"] or 0) * 0.15), 10_000_000)
                st_wheat = min(int((foe["wheat"] or 0) * 0.15), 15_000_000)
                st_stone = min(int((foe["stone"] or 0) * 0.15), 5_000_000)
                st_wood = min(int((foe["wood"] or 0) * 0.15), 5_000_000)
                loot_gold += st_gold
                loot_wheat += st_wheat
                loot_stone += st_stone
                loot_wood += st_wood
                _war_notes += f"🧪 معجونِ کشنده مصرف شد — ۱۵٪ از داراییِ حریف: {st_gold:,} طلا · {st_wheat:,} گندم\n"
            cur.execute(
                "UPDATE users SET gold=gold+?, wheat=wheat+?, stone=stone+?, wood=wood+?,"
                " wins=wins+1, pure_wins=pure_wins+1, sword_count=max(0, sword_count-1)"
                " WHERE user_id=?",
                (win_gold + loot_gold, loot_wheat, loot_stone, loot_wood, int(uid)))
            _player_xp_delta(cur, uid, 20)
            cur.execute(
                "UPDATE users SET gold=max(0, gold-?), wheat=max(0, wheat-?),"
                " stone=max(0, stone-?), wood=max(0, wood-?), losses=losses+1 WHERE user_id=?",
                (loot_gold, loot_wheat, loot_stone, loot_wood, foe["user_id"]))
            cur.execute(
                "INSERT INTO battles (attacker_id, defender_id, chat_id, status, message_id,"
                " started_at, ended_at, winner_id, gold_looted)"
                " VALUES (?,?,NULL,'attack',NULL,?,?,?,?)",
                (int(uid), foe["user_id"], now_iso, now_iso, int(uid), win_gold + loot_gold))
            _e_score_mirror(cur, uid, "mortal", 10)  # mortal_battle_win_score
            con.commit()
            b = cur.execute("SELECT gold, wheat, stone, wood, sword_count, wins, losses, player_level"
                            " FROM users WHERE user_id=?", (int(uid),)).fetchone()
            return {"ok": True, "won": True, "win_gold": win_gold,
                    "loot": {"gold": loot_gold, "wheat": loot_wheat,
                             "stone": loot_stone, "wood": loot_wood},
                    "war_notes": _war_notes,
                    "foe": (foe["first_name"] or "حریف")[:24],
                    "balances": dict(b)}
        else:
            cur.execute("UPDATE users SET gold=gold+30, wins=wins+1, pure_wins=pure_wins+1"
                        " WHERE user_id=?", (foe["user_id"],))
            cur.execute("UPDATE users SET gold=max(0, gold-20), losses=losses+1,"
                        " pure_wins=max(0, pure_wins-1), sword_count=max(0, sword_count-1)"
                        " WHERE user_id=?", (int(uid),))
            _player_xp_delta(cur, uid, -2)
            ins_paid = 0
            if insured:
                # غرامت ۵۰٪ باخت (۲۰ طلا → ۱۰ طلا برمی‌گردد)
                ins_paid = int(20 * 0.5)
                cur.execute("UPDATE users SET gold=gold+? WHERE user_id=?", (ins_paid, int(uid)))
            if premium:
                cur.execute("UPDATE users SET gold=max(0, gold-?) WHERE user_id=?",
                            (premium, int(uid)))
            cur.execute(
                "INSERT INTO battles (attacker_id, defender_id, chat_id, status, message_id,"
                " started_at, ended_at, winner_id, gold_looted)"
                " VALUES (?,?,NULL,'attack_failed',NULL,?,?,?,0)",
                (int(uid), foe["user_id"], now_iso, now_iso, foe["user_id"]))
            con.commit()
            b = cur.execute("SELECT gold, wheat, stone, wood, sword_count, wins, losses, player_level"
                            " FROM users WHERE user_id=?", (int(uid),)).fetchone()
            return {"ok": True, "won": False, "lost_gold": 20,
                    "insurance": {"paid": True, "premium": premium,
                                  "compensation": ins_paid},
                    "war_notes": _war_notes,
                    "foe": (foe["first_name"] or "حریف")[:24],
                    "balances": dict(b)}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] battle error: {_e}")
        return {"ok": False, "error": "server"}
    finally:
        con.close()


def _setting_get(cur, key):
    cur.execute("SELECT value FROM settings WHERE key=?", (key,))
    row = cur.fetchone()
    return row[0] if row else None


def _setting_set(cur, key, value):
    cur.execute("INSERT INTO settings (key, value) VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))



def _cfg(name, default):
    try:
        return getattr(config, name)
    except Exception:
        return default


_FALLBACK_RACE = {
    "werewolf": {"name": "🐺 گرگینه", "pvp": 1.70, "boss": 1.50, "explore": 1.30,
                 "economy": 1.00, "night": 0.30, "day": -0.20},
    "vampire": {"name": "🦇 خون‌آشام", "pvp": 1.52, "boss": 1.35, "explore": 1.18,
                "economy": 1.20, "night": 0.37, "day": -0.25},
}


def _display_name(cur, uid):
    r = cur.execute("SELECT first_name, username FROM users WHERE user_id=?", (int(uid),)).fetchone()
    if r and (r["first_name"] or r["username"]):
        return (r["first_name"] or ("@" + r["username"]))[:24]
    return f"فرعون #{int(uid) % 10000}"


def _fmt_reward(rw):
    icons = {"gold": "💰", "wheat": "🌾", "stone": "🪨", "wood": "🪵", "divine_stone": "🪨",
             "divine_credit": "⭐", "obsidian": "💎", "water": "💧", "fire": "🔥"}
    parts = []
    for k, v in (rw or {}).items():
        if k in ("title", "title_days"):
            continue
        parts.append(f"{icons.get(k, '')}{int(v):,}".replace(",", "٬"))
    if rw and rw.get("title"):
        parts.append(f"لقب «{rw['title']}»")
    return " + ".join(parts) if parts else "—"


def lb_of(uid: int, kind: str):
    """لیدربورد ۳۰ روزهٔ فانی"""
    con = _db_rw()
    try:
        cur = con.cursor()
        cur.execute("SELECT id FROM mortal_periods WHERE kind=? AND status='active' "
                    "ORDER BY id DESC LIMIT 1", (kind,))
        row = cur.fetchone()
        if not row:
            cur.execute("INSERT INTO mortal_periods (kind, started_at, ends_at, status) "
                        "VALUES (?, datetime('now'), datetime('now', '+30 days'), 'active')", (kind,))  # V185-FIX: kind پارامتر نادیده گرفته شده بود
            con.commit()
            cur.execute("SELECT id FROM mortal_periods WHERE kind='mortal' AND status='active' "
                        "ORDER BY id DESC LIMIT 1")
            row = cur.fetchone()
        pid = row[0]
        cur.execute("SELECT user_id, score FROM mortal_scores WHERE period_id=? AND kind=? AND score>0 "
                    "ORDER BY score DESC LIMIT 20", (pid, kind))
        rows = cur.fetchall()
        out = []
        for k, (r_uid, score) in enumerate(rows, 1):
            out.append({"rank": k, "uid": r_uid,
                        "name": _display_name(cur, r_uid), "score": int(score or 0)})
        cur.execute("SELECT ends_at FROM mortal_periods WHERE id=?", (pid,))
        ends = (cur.fetchone() or [None])[0]
        rewards = []
        for rank in (1, 2, 3):
            rw = config.MORTAL_LB_REWARDS.get(rank)
            if rw:
                rewards.append({"rank": rank, "text": _fmt_reward(rw)})
        return {"period_id": pid, "kind": kind, "top": out,
                "rewards": rewards, "ends_at": ends}
    finally:
        con.close()


def admin_stats(uid: int):
    """آمار امپراتوری — فقط ادمین (آینهٔ admin_stats ربات)"""
    if int(uid) != int(ADMIN_ID or 0):
        return None
    out = {}
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=8)
    con.row_factory = sqlite3.Row  # برای _display_name (دسترسی با نام ستون)
    try:
        cur = con.cursor()
        out["users"] = cur.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        from datetime import timedelta
        lim = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        out["online24"] = cur.execute("SELECT COUNT(*) FROM users WHERE last_active > ?",
                                      (lim,)).fetchone()[0]
        out["gold"] = cur.execute("SELECT COALESCE(SUM(gold),0) FROM users").fetchone()[0]
        out["jailed"] = cur.execute("SELECT COUNT(*) FROM users WHERE is_jailed=1").fetchone()[0]
        out["frozen"] = cur.execute("SELECT COUNT(*) FROM users WHERE is_frozen=1").fetchone()[0]
        out["battles"] = cur.execute("SELECT COUNT(*) FROM battles").fetchone()[0]
        out["buildings"] = cur.execute("SELECT COUNT(*) FROM buildings").fetchone()[0]
        # V181: آمار تک‌دنیایی
        try:
            out["top_rich"] = [
                {"name": _display_name(cur, r[0]), "gold": r[1]}
                for r in cur.execute("SELECT user_id, gold FROM users ORDER BY gold DESC LIMIT 5").fetchall()]
        except Exception:
            out["top_rich"] = []
        out["version"] = VERSION
        out["time"] = int(time.time())
    except Exception as _e:
        print(f"[miniapp] admin stats skip: {_e}")
    finally:
        con.close()
    return out


def advanced_of(uid: int):
    """پیشرفتهٔ فانی — حیوانات + لشکر + غذای لشکر + انبار (فقط-خواندنی)"""
    out = {"pets": [], "army": [], "food": None, "items": []}
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        cur = con.cursor()
        try:
            from handlers.shop import SHOP_ITEMS
            pet_names = {k: n for k, n, _ in SHOP_ITEMS.get("pets", [])}
        except Exception:
            pet_names = {}
        for r in cur.execute("SELECT pet_type, acquired_at FROM pets WHERE user_id=?", (int(uid),)).fetchall():
            out["pets"].append({"type": r["pet_type"], "name": pet_names.get(r["pet_type"], r["pet_type"])})
        for r in cur.execute("SELECT unit_type, count FROM army_units WHERE user_id=? AND count>0",
                             (int(uid),)).fetchall():
            out["army"].append({"type": r["unit_type"], "count": r["count"]})
        f = cur.execute("SELECT meat, rosary, chick FROM army_food WHERE user_id=?",
                        (int(uid),)).fetchone()
        if f:
            out["food"] = {"meat": f["meat"], "rosary": f["rosary"], "chick": f["chick"]}
        for r in cur.execute("SELECT item_type, item_name, quantity FROM inventory WHERE user_id=?"
                             " AND quantity>0 ORDER BY quantity DESC LIMIT 40", (int(uid),)).fetchall():
            out["items"].append({"type": r["item_type"], "name": r["item_name"], "qty": r["quantity"]})
    except Exception as _e:
        print(f"[miniapp] advanced read skip: {_e}")
    finally:
        con.close()
    return out


# ══════════ فاز ۵ (V160): همهٔ دکمه‌های بات داخل معبد ══════════
# آینهٔ sync: assets.py (بانک/صرافی) · clan.py (اهدا) · angels.py (شروع/توقف) ·
# social.py (دزدی) · medical.py (بیماری‌ها) · will.py · features.py (قرض/پیمان) · shadows.py
# همه اتمی با BEGIN IMMEDIATE + ضد اسپم جدا + uid فقط از initData.

BANK_RATES = {1: 0.015, 7: 0.025, 14: 0.035, 30: 0.05}
BANK_MIN_WD = {1: 0, 7: 2, 14: 9, 30: 17}
BANK_WD_FEE = float(_cfg("BANK_WITHDRAW_FEE", 0.002))
EXCH_RATES = {"gold": 1.0, "wheat": 0.1, "stone": 0.2, "wood": 0.15}
EXCH_FEE = float(_cfg("EXCHANGE_FEE", 0.05))
RES_NAMES = {"gold": "🪙 طلا", "wheat": "🌾 گندم", "stone": "🪨 سنگ", "wood": "🪵 چوب"}
STEAL_CD_H = int(_cfg("STEAL_COOLDOWN_HOURS", 24))
STEAL_CHANCE = float(_cfg("STEAL_SUCCESS_CHANCE", 0.5))
STEAL_MIN_P = float(_cfg("STEAL_MIN_PERCENT", 0.10))
STEAL_MAX_P = float(_cfg("STEAL_MAX_PERCENT", 0.30))
STEAL_FAIL_GOLD = int(_cfg("STEAL_FAIL_GOLD_PENALTY", 100))
STEAL_FAIL_CRED = int(_cfg("STEAL_FAIL_CREDIT_PENALTY", 10))
TREASURY_FIELDS = ("gold", "wheat", "stone", "wood")


def bank_of(uid: int):
    """بانک فرعون — سپرده‌های فعال با سود زنده (آینهٔ bank_menu/bank_list)"""
    out = {"gold": None, "deposits": [], "rates": {str(k): v for k, v in BANK_RATES.items()},
           "min_wd": {str(k): v for k, v in BANK_MIN_WD.items()}, "wd_fee": BANK_WD_FEE}
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        u = con.execute("SELECT gold FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if u:
            out["gold"] = u["gold"]
        for d in con.execute("SELECT * FROM bank_deposits WHERE user_id=? AND status='active'"
                             " ORDER BY deposited_at DESC", (int(uid),)).fetchall():
            days_passed = 0
            days_left = d["duration_days"]
            try:
                dep = datetime.fromisoformat(str(d["deposited_at"]))
                days_passed = max(0, (datetime.now(timezone.utc) - dep).days)
                wa = datetime.fromisoformat(str(d["withdraw_at"]))
                days_left = max(0, (wa - datetime.now(timezone.utc)).days)
            except Exception:
                pass
            interest = int((d["amount"] or 0) * (d["interest_rate"] or 0) * days_passed)
            out["deposits"].append({
                "id": d["id"], "amount": d["amount"], "days": d["duration_days"],
                "passed": days_passed, "left": days_left, "interest": interest,
                "total": (d["amount"] or 0) + interest,
                "rate": d["interest_rate"], "can_wd": days_passed >= BANK_MIN_WD.get(d["duration_days"], 0)})
    except Exception as _e:
        print(f"[miniapp] bank read skip: {_e}")
    finally:
        con.close()
    return out


def bank_do(uid: int, action: str, days=None, amount=None, deposit_id=None):
    """سپرده‌گذاری/برداشت — آینهٔ bank_deposit_amount_received + withdraw_bank_deposit (اتمی)"""
    if not _rl_ok("bank", uid):
        return {"ok": False, "error": "rate"}
    if action not in ("deposit", "withdraw"):
        return {"ok": False, "error": "bad_request"}
    con = _db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        u = cur.execute("SELECT gold FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not u:
            con.rollback()
            return {"ok": False, "error": "no_user"}
        if action == "deposit":
            if days not in BANK_RATES:
                con.rollback()
                return {"ok": False, "error": "bad_days"}
            if not isinstance(amount, int) or amount <= 0 or amount > 1_000_000_000_000:
                con.rollback()
                return {"ok": False, "error": "bad_amount"}
            if (u["gold"] or 0) < amount:
                con.rollback()
                return {"ok": False, "error": "poor", "have": u["gold"] or 0, "need": amount}
            rate = BANK_RATES[days]
            now_dt = datetime.now(timezone.utc)
            from datetime import timedelta as _td
            cur.execute("UPDATE users SET gold=gold-? WHERE user_id=?", (amount, int(uid)))
            cur.execute("INSERT INTO bank_deposits (user_id, amount, deposited_at, duration_days,"
                        " withdraw_at, interest_rate, status) VALUES (?,?,?,?,?,?,'active')",
                        (int(uid), amount, now_dt.isoformat(), days,
                         (now_dt + _td(days=days)).isoformat(), rate))
            con.commit()
            b = cur.execute("SELECT gold FROM users WHERE user_id=?", (int(uid),)).fetchone()
            return {"ok": True, "action": "deposit", "amount": amount, "days": days, "rate": rate,
                    "predicted_interest": int(amount * rate * days),
                    "balances": {"gold": b["gold"]}}
        # withdraw
        if not isinstance(deposit_id, int):
            con.rollback()
            return {"ok": False, "error": "bad_request"}
        d = cur.execute("SELECT * FROM bank_deposits WHERE id=? AND user_id=? AND status='active'",
                        (deposit_id, int(uid))).fetchone()
        if not d:
            con.rollback()
            return {"ok": False, "error": "no_deposit"}
        dep = datetime.fromisoformat(str(d["deposited_at"]))
        days_passed = max(0, (datetime.now(timezone.utc) - dep).days)
        min_days = BANK_MIN_WD.get(d["duration_days"], 0)
        if days_passed < min_days:
            con.rollback()
            return {"ok": False, "error": "too_soon", "left": min_days - days_passed}
        interest = int((d["amount"] or 0) * (d["interest_rate"] or 0) * days_passed)
        total = (d["amount"] or 0) + interest
        fee = int(total * BANK_WD_FEE)
        payout = total - fee
        cur.execute("UPDATE users SET gold=gold+? WHERE user_id=?", (payout, int(uid)))
        adm = cur.execute("SELECT user_id FROM users WHERE user_id=?", (int(ADMIN_ID or 0),)).fetchone()
        if adm:
            cur.execute("UPDATE users SET gold=gold+? WHERE user_id=?", (fee, int(ADMIN_ID)))
        cur.execute("UPDATE bank_deposits SET status='withdrawn' WHERE id=?", (deposit_id,))
        con.commit()
        b = cur.execute("SELECT gold FROM users WHERE user_id=?", (int(uid),)).fetchone()
        return {"ok": True, "action": "withdraw", "payout": payout, "interest": interest, "fee": fee,
                "balances": {"gold": b["gold"]}}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] bank error: {_e}")
        return {"ok": False, "error": "server"}
    finally:
        con.close()


def exchange_of(uid: int):
    """صرافی — نرخ‌ها + موجودی (آینهٔ exchange_menu)"""
    out = {"rates": EXCH_RATES, "fee": EXCH_FEE, "bal": {}}
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
    try:
        r = con.execute("SELECT gold, wheat, stone, wood FROM users WHERE user_id=?",
                        (int(uid),)).fetchone()
        if r:
            out["bal"] = {"gold": r[0], "wheat": r[1], "stone": r[2], "wood": r[3]}
    except Exception as _e:
        print(f"[miniapp] exchange read skip: {_e}")
    finally:
        con.close()
    return out


def exchange_do(uid: int, from_res: str, to_res: str, amount):
    """تبدیل منابع — آینهٔ do_exchange (کارمزد ۵٪ به بیت‌المال) اتمی"""
    if not _rl_ok("exch", uid):
        return {"ok": False, "error": "rate"}
    if from_res not in EXCH_RATES or to_res not in EXCH_RATES or from_res == to_res:
        return {"ok": False, "error": "bad_request"}
    if not isinstance(amount, int) or amount <= 0:
        return {"ok": False, "error": "bad_amount"}
    con = _db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        u = cur.execute(f"SELECT user_id, {from_res}, {to_res}, gold FROM users WHERE user_id=?",
                        (int(uid),)).fetchone()
        if not u:
            con.rollback()
            return {"ok": False, "error": "no_user"}
        if (u[from_res] or 0) < amount:
            con.rollback()
            return {"ok": False, "error": "poor", "have": u[from_res] or 0, "need": amount}
        from_value = amount * EXCH_RATES[from_res]
        fee = int(from_value * EXCH_FEE)
        received = int((from_value - fee) / EXCH_RATES[to_res])
        if received <= 0:
            con.rollback()
            return {"ok": False, "error": "too_small"}
        sets = []
        vals = []
        if from_res != "gold":
            sets.append(f"{from_res}={from_res}-?")
            vals.append(amount)
        else:
            sets.append("gold=gold-?")
            vals.append(amount)
        if to_res != "gold":
            sets.append(f"{to_res}={to_res}+?")
            vals.append(received)
        else:
            sets.append("gold=gold+?")
            vals.append(received)
        cur.execute(f"UPDATE users SET {', '.join(sets)} WHERE user_id=?",
                    tuple(vals) + (int(uid),))
        adm = cur.execute("SELECT user_id FROM users WHERE user_id=?", (int(ADMIN_ID or 0),)).fetchone()
        if adm:
            cur.execute("UPDATE users SET gold=gold+? WHERE user_id=?", (fee, int(ADMIN_ID)))
        con.commit()
        b = cur.execute("SELECT gold, wheat, stone, wood FROM users WHERE user_id=?",
                        (int(uid),)).fetchone()
        return {"ok": True, "received": received, "fee": fee,
                "balances": {"gold": b[0], "wheat": b[1], "stone": b[2], "wood": b[3]}}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] exchange error: {_e}")
        return {"ok": False, "error": "server"}
    finally:
        con.close()


def clan_of(uid: int):
    """قبیله من — اطلاعات + خزانه + اعضا (آینهٔ clan_info)"""
    out = {"has": False}
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        m = con.execute("SELECT clan_id, role, title FROM clan_members WHERE user_id=?",
                        (int(uid),)).fetchone()
        if not m:
            return out
        c = con.execute("SELECT * FROM clans WHERE id=?", (m["clan_id"],)).fetchone()
        if not c:
            return out
        cap = 1_000_000 + 250_000 * (c["storage_level"] or 0) + 100_000 * ((c["level"] or 1) - 1)
        out.update({"has": True, "name": c["name"], "level": c["level"], "xp": c["xp"],
                    "role": m["role"], "title": m["title"],
                    "treasury": {k: c[k] for k in TREASURY_FIELDS}, "cap": cap,
                    "storage_level": c["storage_level"],
                    "members": con.execute("SELECT COUNT(*) FROM clan_members WHERE clan_id=?",
                                           (m["clan_id"],)).fetchone()[0]})
        out["top"] = [{"name": _display_name(con, r["user_id"]), "role": r["role"]}
                      for r in con.execute("SELECT user_id, role FROM clan_members WHERE clan_id=?"
                                           " ORDER BY CASE role WHEN 'leader' THEN 0 WHEN 'deputy' THEN 1 ELSE 2 END"
                                           " LIMIT 10", (m["clan_id"],)).fetchall()]
    except Exception as _e:
        print(f"[miniapp] clan read skip: {_e}")
    finally:
        con.close()
    return out


def clan_donate_do(uid: int, resource: str, amount):
    """اهدا به خزانه قبیله — آینهٔ clan_donate_cmd (ظرفیت + XP قبیله) اتمی"""
    if not _rl_ok("cdon", uid):
        return {"ok": False, "error": "rate"}
    if resource not in TREASURY_FIELDS:
        return {"ok": False, "error": "bad_request"}
    if not isinstance(amount, int) or amount <= 0:
        return {"ok": False, "error": "bad_amount"}
    con = _db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        m = cur.execute("SELECT clan_id FROM clan_members WHERE user_id=?", (int(uid),)).fetchone()
        if not m:
            con.rollback()
            return {"ok": False, "error": "no_clan"}
        c = cur.execute("SELECT * FROM clans WHERE id=?", (m["clan_id"],)).fetchone()
        if not c:
            con.rollback()
            return {"ok": False, "error": "no_clan"}
        u = cur.execute(f"SELECT {resource} FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not u or (u[resource] or 0) < amount:
            con.rollback()
            return {"ok": False, "error": "poor", "have": (u[resource] if u else 0) or 0, "need": amount}
        cap = 1_000_000 + 250_000 * (c["storage_level"] or 0) + 100_000 * ((c["level"] or 1) - 1)
        accepted = min(amount, max(0, cap - (c[resource] or 0)))
        if accepted <= 0:
            con.rollback()
            return {"ok": False, "error": "full", "cap": cap}
        cur.execute(f"UPDATE users SET {resource}={resource}-? WHERE user_id=?", (accepted, int(uid)))
        cur.execute(f"UPDATE clans SET {resource}={resource}+? WHERE id=?", (accepted, m["clan_id"]))
        cur.execute("UPDATE clans SET xp=xp+? WHERE id=?", (max(1, accepted // 100), m["clan_id"]))
        con.commit()
        c2 = cur.execute(f"SELECT {resource} FROM clans WHERE id=?", (m["clan_id"],)).fetchone()
        b = cur.execute("SELECT gold, wheat, stone, wood FROM users WHERE user_id=?", (int(uid),)).fetchone()
        return {"ok": True, "accepted": accepted, "rejected": amount - accepted,
                "treasury_now": c2[resource], "cap": cap,
                "balances": {"gold": b[0], "wheat": b[1], "stone": b[2], "wood": b[3]}}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] clan donate error: {_e}")
        return {"ok": False, "error": "server"}
    finally:
        con.close()


def angel_of(uid: int):
    """فرشتهٔ من — آینهٔ cmd_angels_menu (فقط-خواندنی)"""
    out = {"has": False}
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        a = con.execute("SELECT * FROM user_angels WHERE user_id=?", (int(uid),)).fetchone()
        if not a:
            return out
        info = {}
        try:
            from handlers.angels import ANGELS
            info = ANGELS.get(a["angel_type"], {})
        except Exception:
            pass
        out.update({"has": True, "type": a["angel_type"], "name": info.get("name", a["angel_type"]),
                    "emoji": info.get("emoji", "👼"), "desc": info.get("desc", ""),
                    "active": bool(a["is_active"]), "actions": a["total_actions"] or 0})
    except Exception as _e:
        print(f"[miniapp] angel read skip: {_e}")
    finally:
        con.close()
    return out


def angel_do(uid: int, action: str):
    """شروع/توقف فرشته — آینهٔ angel_start / angel_stop"""
    if not _rl_ok("angl", uid):
        return {"ok": False, "error": "rate"}
    if action not in ("start", "stop"):
        return {"ok": False, "error": "bad_request"}
    con = _db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        a = cur.execute("SELECT is_active FROM user_angels WHERE user_id=?", (int(uid),)).fetchone()
        if not a:
            con.rollback()
            return {"ok": False, "error": "no_angel"}
        cur.execute("UPDATE user_angels SET is_active=? WHERE user_id=?",
                    (1 if action == "start" else 0, int(uid)))
        con.commit()
        return {"ok": True, "active": action == "start"}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            pass
        return {"ok": False, "error": "server"}
    finally:
        con.close()


def medical_of(uid: int):
    """بیماری‌های فعال من — آینهٔ medical_my_diseases (فقط-خواندنی)"""
    out = {"diseases": []}
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        try:
            rows = con.execute(
                "SELECT ud.id, d.name, d.emoji, d.description, d.debuff_type, d.debuff_value,"
                " ud.expires_at, ud.severity, ud.status"
                " FROM user_diseases ud JOIN diseases d ON ud.disease_id = d.id"
                " WHERE ud.user_id=? AND ud.status='active' ORDER BY ud.infected_at DESC",
                (int(uid),)).fetchall()
            for r in rows:
                hours_left = None
                try:
                    dt = datetime.fromisoformat(str(r["expires_at"]))
                    if dt > datetime.now(timezone.utc):
                        hours_left = max(0, int((dt - datetime.now(timezone.utc)).total_seconds() // 3600))
                    else:
                        continue
                except Exception:
                    pass
                out["diseases"].append({"id": r["id"], "name": r["name"], "emoji": r["emoji"],
                                        "desc": r["description"], "debuff": f"{r['debuff_type']} {r['debuff_value']}٪",
                                        "hours_left": hours_left, "severity": r["severity"]})
        except Exception:
            pass
    finally:
        con.close()
    return out


def will_of(uid: int):
    """وصیت‌نامهٔ من (فقط-خواندنی)"""
    out = {"has": False}
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        w = con.execute("SELECT * FROM wills WHERE user_id=?", (int(uid),)).fetchone()
        if w:
            out.update({"has": True, "content": w["content"], "is_public": bool(w["is_public"]),
                        "updated_at": w["updated_at"] if "updated_at" in w.keys() else None})
    except Exception as _e:
        print(f"[miniapp] will read skip: {_e}")
    finally:
        con.close()
    return out


def loan_of(uid: int):
    """وام‌های من — آینهٔ cmd_loan (فقط-خواندنی + محاسبهٔ جریمهٔ زنده)"""
    out = {"loans": [], "banned_days": 0}
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        d = con.execute("SELECT paid_at FROM loans WHERE user_id=? AND status='defaulted'"
                        " ORDER BY paid_at DESC LIMIT 1", (int(uid),)).fetchone()
        if d and d["paid_at"]:
            try:
                ban_until = datetime.fromisoformat(str(d["paid_at"])).timestamp() \
                    + int(_cfg("LOAN_BAN_DAYS", 7)) * 86400
                if time.time() < ban_until:
                    out["banned_days"] = max(0, int((ban_until - time.time()) // 86400))
            except Exception:
                pass
        pen = float(_cfg("LOAN_PENALTY_PER_DAY", 0.05))
        for l in con.execute("SELECT * FROM loans WHERE user_id=? AND status IN ('active','overdue')"
                             " ORDER BY due_at", (int(uid),)).fetchall():
            days_left = None
            total_due = l["total_due"] or l["amount"]
            try:
                days_left = (datetime.fromisoformat(str(l["due_at"])) - datetime.now(timezone.utc)).days
                if days_left < 0:
                    total_due += int(total_due * pen * abs(days_left))
            except Exception:
                pass
            out["loans"].append({"id": l["id"], "amount": l["amount"], "status": l["status"],
                                 "days_left": days_left, "total_due": total_due})
    except Exception as _e:
        print(f"[miniapp] loan read skip: {_e}")
    finally:
        con.close()
    return out


def pact_of(uid: int):
    """پیمان‌های من (فقط-خواندنی)"""
    out = {"pacts": []}
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        for p in con.execute("SELECT * FROM pacts WHERE (user1_id=? OR user2_id=?)"
                             " AND status IN ('active','pending') ORDER BY created_at DESC",
                             (int(uid), int(uid))).fetchall():
            other = p["user2_id"] if p["user1_id"] == int(uid) else p["user1_id"]
            days_left = None
            try:
                days_left = max(0, (datetime.fromisoformat(str(p["expires_at"]))
                                    - datetime.now(timezone.utc)).days)
            except Exception:
                pass
            out["pacts"].append({"other": _display_name(con, other), "status": p["status"],
                                 "days_left": days_left})
    except Exception as _e:
        print(f"[miniapp] pact read skip: {_e}")
    finally:
        con.close()
    return out


def shadow_of(uid: int):
    """سایه‌های نیل — وضعیت هفته و نقش من (فقط-خواندنی، امن با جدول اختیاری)"""
    out = {"week": None, "me": None}
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        wk = con.execute("SELECT * FROM shadow_weeks WHERE status='active' ORDER BY week_id DESC LIMIT 1").fetchone()
        if wk:
            out["week"] = {"id": wk["week_id"], "day": wk["day"] if "day" in wk.keys() else None}
            try:
                me = con.execute("SELECT * FROM shadow_players WHERE week_id=? AND user_id=?",
                                 (wk["week_id"], int(uid))).fetchone()
                if me:
                    out["me"] = {"alive": not me["dead"] if "dead" in me.keys() else True,
                                 "role": me["role"] if "role" in me.keys() else None,
                                 "score": me["score"] if "score" in me.keys() else None}
            except Exception:
                pass
    except Exception:
        pass
    finally:
        con.close()
    return out


def steal_of(uid: int):
    """دزدی فرعونی — آیدی مخفی + کول‌داون (آینهٔ /steal بدون هدف)"""
    out = {"hidden_id": None, "next_in": 0, "chance": int(STEAL_CHANCE * 100),
           "loot_pct": f"{int(STEAL_MIN_P * 100)}-{int(STEAL_MAX_P * 100)}",
           "fail_gold": STEAL_FAIL_GOLD, "fail_credit": STEAL_FAIL_CRED}
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
    try:
        r = con.execute("SELECT hidden_id, last_steal FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if r:
            out["hidden_id"] = r[0]
            if r[1]:
                try:
                    el = (datetime.now(timezone.utc)
                          - datetime.fromisoformat(str(r[1]))).total_seconds()
                    out["next_in"] = max(0, int(STEAL_CD_H * 3600 - el))
                except Exception:
                    pass
    except Exception as _e:
        print(f"[miniapp] steal read skip: {_e}")
    finally:
        con.close()
    return out


def steal_do(uid: int, hidden_id):
    """دزدی — آینهٔ کامل /steal (کول‌داون ۲۴h · شانس ۵۰٪ · غنیمت ۱۰-۳۰٪ · جریمهٔ شکست) اتمی"""
    if not _rl_ok("steal", uid):
        return {"ok": False, "error": "rate"}
    if not isinstance(hidden_id, str) or not hidden_id.isdigit() or len(hidden_id) != 12:
        return {"ok": False, "error": "bad_id"}
    con = _db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        u = cur.execute("SELECT user_id, gold, credit, last_steal, is_jailed, is_frozen, is_blocked"
                        " FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not u:
            con.rollback()
            return {"ok": False, "error": "no_user"}
        if int(uid) != int(ADMIN_ID or 0) and (u["is_jailed"] or u["is_frozen"] or u["is_blocked"]):
            con.rollback()
            return {"ok": False, "error": "locked"}
        if u["last_steal"]:
            try:
                el = (datetime.now(timezone.utc)
                      - datetime.fromisoformat(str(u["last_steal"]))).total_seconds()
                if el < STEAL_CD_H * 3600:
                    con.rollback()
                    return {"ok": False, "error": "cooldown", "next_in": int(STEAL_CD_H * 3600 - el)}
            except Exception:
                pass
        v = cur.execute("SELECT user_id, first_name, gold FROM users WHERE hidden_id=?",
                        (hidden_id,)).fetchone()
        if not v:
            con.rollback()
            return {"ok": False, "error": "no_victim"}
        if v["user_id"] == int(uid):
            con.rollback()
            return {"ok": False, "error": "self"}
        now_iso = datetime.now(timezone.utc).isoformat()
        if random.random() < STEAL_CHANCE:
            stolen = int((v["gold"] or 0) * random.uniform(STEAL_MIN_P, STEAL_MAX_P))
            if stolen <= 0:
                cur.execute("UPDATE users SET last_steal=? WHERE user_id=?", (now_iso, int(uid)))
                con.commit()
                return {"ok": True, "won": False, "victim": (v["first_name"] or "قربانی")[:24],
                        "empty": True}
            cur.execute("UPDATE users SET gold=gold+?, last_steal=? WHERE user_id=?",
                        (stolen, now_iso, int(uid)))
            cur.execute("UPDATE users SET gold=MAX(0, gold-?) WHERE user_id=?", (stolen, v["user_id"]))
            con.commit()
            b = cur.execute("SELECT gold FROM users WHERE user_id=?", (int(uid),)).fetchone()
            return {"ok": True, "won": True, "victim": (v["first_name"] or "قربانی")[:24],
                    "stolen": stolen, "balances": {"gold": b["gold"]}}
        # V209 (فرمان مالک): جریمهٔ دزدیِ ناموفق = ۵ تا ۱۵٪ از کلِ اموالِ دزد → قربانی
        t2 = cur.execute("SELECT gold, stone, wheat, wood, credit FROM users WHERE user_id=?", (int(uid),)).fetchone()
        pct = random.uniform(0.05, 0.15)
        take = {k: int((t2[k] or 0) * pct) for k in ("gold", "stone", "wheat", "wood", "credit")}
        cur.execute("UPDATE users SET gold=MAX(0, gold-?), stone=MAX(0, stone-?), wheat=MAX(0, wheat-?),"
                    " wood=MAX(0, wood-?), credit=MAX(0, credit-?), last_steal=? WHERE user_id=?",
                    (take["gold"], take["stone"], take["wheat"], take["wood"], take["credit"], now_iso, int(uid)))
        cur.execute("UPDATE users SET gold=gold+?, stone=stone+?, wheat=wheat+?, wood=wood+?, credit=credit+?"
                    " WHERE user_id=?",
                    (take["gold"], take["stone"], take["wheat"], take["wood"], take["credit"], v["user_id"]))
        con.commit()
        b = cur.execute("SELECT gold, credit FROM users WHERE user_id=?", (int(uid),)).fetchone()
        return {"ok": True, "won": False, "victim": (v["first_name"] or "قربانی")[:24],
                "penalty_gold": STEAL_FAIL_GOLD, "penalty_credit": STEAL_FAIL_CRED,
                "balances": {"gold": b["gold"], "credit": b["credit"]}}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] steal error: {_e}")
        return {"ok": False, "error": "server"}
    finally:
        con.close()


# ══════════════════════════ ۲) پروفایل فقط-خواندنی ══════════════════════════
def profile_of(user_id: int):
    """پروفایل تک‌دنیایی (V181) — فقط SELECT، هرگز INSERT/UPDATE."""
    out = {"user_id": int(user_id), "mortal": None,
           "world": "none", "is_admin": False}
    try:
        con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
        con.row_factory = sqlite3.Row
        try:
            r = con.execute(
                "SELECT user_id, username, first_name, gold, dbn, wheat, stone, wood, credit,"
                " sword_count, shield_count, wins, losses, prestige, pyramids_stars, player_level,"
                " level_xp, is_admin"
                " FROM users WHERE user_id=?", (int(user_id),)).fetchone()
            if r:
                out["mortal"] = dict(r)
        finally:
            con.close()
    except Exception as _e:
        print(f"[miniapp] profile read skip: {_e}")
    if out["mortal"]:
        out["world"] = "mortal"
    m = out.get("mortal") or {}
    out["is_admin"] = bool(int(user_id) == int(ADMIN_ID or 0) or m.get("is_admin"))
    # V162: اطلاعات قبیله + پرچم آموزش + رکورد بازی برای کارت پروفایل و صفحهٔ خانه
    try:
        con2 = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
        con2.row_factory = sqlite3.Row
        cm = con2.execute("SELECT c.id, c.name, c.tag, m.role FROM clan_members m"
                          " JOIN clans c ON m.clan_id=c.id WHERE m.user_id=? LIMIT 1",
                          (int(user_id),)).fetchone()
        out["clan"] = dict(cm) if cm else None
        ob = con2.execute("SELECT 1 FROM miniapp_cooldowns WHERE user_id=? AND key='onboard'",
                          (int(user_id),)).fetchone()
        out["onboard_done"] = bool(ob)
        try:
            sd = con2.execute("SELECT best_bank, plays FROM miniapp_sands WHERE user_id=?",
                              (int(user_id),)).fetchone()
            out["sands"] = {"best_bank": sd[0], "plays": sd[1]} if sd else {"best_bank": 0, "plays": 0}
        except Exception:
            out["sands"] = {"best_bank": 0, "plays": 0}
        try:
            pets_n = con2.execute("SELECT COUNT(*) FROM user_pets WHERE user_id=?",
                                  (int(user_id),)).fetchone()[0]
            out["pets_count"] = int(pets_n or 0)
        except Exception:
            out["pets_count"] = 0
        con2.close()
    except Exception:
        out["clan"] = None
        out["onboard_done"] = True
        out["sands"] = {"best_bank": 0, "plays": 0}
        out["pets_count"] = 0
    return out


# ══════════════════════════ ۳) سرور HTTP ══════════════════════════
_INDEX_PATH = os.path.join(_THIS, "index.html")
_INDEX_CACHE = {"data": None, "mtime": 0}


def _index_bytes():
    try:
        mt = os.path.getmtime(_INDEX_PATH)
        if _INDEX_CACHE["data"] is None or mt != _INDEX_CACHE["mtime"]:
            with open(_INDEX_PATH, "rb") as f:
                _INDEX_CACHE["data"] = f.read()
            _INDEX_CACHE["mtime"] = mt
        return _INDEX_CACHE["data"]
    except Exception:
        return "<!doctype html><meta charset=utf-8><title>معبد فرعون</title><p>index.html یافت نشد".encode("utf-8")


_GAME_PATH = os.path.join(_THIS, "game_sands.html")
_GAME_CACHE = {"data": None, "mtime": 0}


def _game_bytes():
    """فایل بازی شن‌های فرعون — هر بار که مالک فایل را عوض کند تازه می‌شود"""
    try:
        mt = os.path.getmtime(_GAME_PATH)
        if _GAME_CACHE["data"] is None or mt != _GAME_CACHE["mtime"]:
            with open(_GAME_PATH, "rb") as f:
                _GAME_CACHE["data"] = f.read()
            _GAME_CACHE["mtime"] = mt
        return _GAME_CACHE["data"]
    except Exception:
        return "<!doctype html><meta charset=utf-8><title>شن‌های فرعون</title><p>فایل بازی یافت نشد".encode("utf-8")



_GAME_M_PATH = os.path.join(_THIS, "game_m.html")
_GAME_M_CACHE = {"data": None, "mtime": 0}


def _game_m_bytes():
    """V163: بازی دوم فرعون — فایل محلی با کش mtime (رفع وابستگی CDN در ایران)"""
    try:
        mt = os.path.getmtime(_GAME_M_PATH)
        if _GAME_M_CACHE["data"] is None or mt != _GAME_M_CACHE["mtime"]:
            with open(_GAME_M_PATH, "rb") as f:
                _GAME_M_CACHE["data"] = f.read()
            _GAME_M_CACHE["mtime"] = mt
        return _GAME_M_CACHE["data"]
    except Exception:
        return "<!doctype html><meta charset=utf-8><title>بازی فرعون</title><p>فایل بازی دوم یافت نشد".encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    server_version = f"PharaohsMiniApp/{VERSION}"
    protocol_version = "HTTP/1.1"

    def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8", cache: bool = False):
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=86400" if cache else "no-store")
            self.end_headers()
            self.wfile.write(body)
        except Exception:
            pass

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _read_json(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except Exception:
            n = 0
        if n <= 0 or n > 1_000_000:
            return None
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return None

    def do_GET(self):  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._send(200, _index_bytes(), "text/html; charset=utf-8")
        elif path in ("/game_sands.html", "/game"):
            # V162: بازی «شن‌های فرعون» — تمام‌صفحه (فرمان مالک)
            self._send(200, _game_bytes(), "text/html; charset=utf-8")
        elif path == "/game_m.html":
            # V163: بازی دوم فرعون — تمام‌صفحه (فرمان مالک، موج R2 بند ۷)
            self._send(200, _game_m_bytes(), "text/html; charset=utf-8")
        elif path == "/api/convert":
            # V163: نرخ‌های تبدیل (عمومی — بدون دادهٔ کاربر)
            from miniapp import v163_convert as _CV163
            return self._json({"ok": True, "rates": _CV163.rates_payload()})
        elif path == "/api/health":
            self._json({"ok": True, "version": VERSION, "time": int(time.time())})
        elif path == "/api/card_img":
            # V165: پیش‌نمایش کارت بانکی — initData در query اعتبارسنجی می‌شود
            import urllib.parse as _up
            from handlers.pharaoh_card import gen_card, _bal, WORLD_FA
            q = _up.parse_qs(_up.urlparse(self.path).query)
            ini = (q.get("initData") or [""])[0]
            verdict = validate_init_data(ini) if ini else None
            if verdict is None:
                return self._json({"ok": False, "error": "unauthorized"}, 401)
            try:
                d_i = max(0, min(9, int((q.get("d") or ["0"])[0])))
            except Exception:
                d_i = 0
            w = (q.get("w") or ["fa"])[0]
            world = WORLD_FA if w == "et" else WORLD_FA
            uid = verdict["user"]["id"]
            nm = verdict["user"].get("first_name") or "فرعون"
            g, s = _bal(uid, world)
            try:
                p = gen_card(uid, d_i, world, nm, g, s)
                with open(p, "rb") as f:
                    self._send(200, f.read(), "image/png", cache=True)
            except Exception as _e:
                self._json({"ok": False, "error": str(_e)}, 500)
        elif path.startswith("/img/"):
            # V168-FIX (فرمان مالک: «بعضی عکس ها لود نشدن — کارت ها و ارز ها»):
            # قبلاً فقط [a-z0-9_]+\.webp تخت سرو می‌شد → یعنی:
            #   • img/cur/*.png   (آیکون‌های شفاف ارز)  ۴۰۴
            #   • img/boss/*.webp (عکس باس‌ها)           ۴۰۴
            #   • img/st_*.webm   (هر ۲۵ استیکر!)       ۴۰۴
            # V168-HOTFIX (تست واقعی Playwright): نسخهٔ اول فیکس فقط زیرپوشه را
            # پاس می‌کرد — فایل‌های «تختِ» ریشه (img/hero.webp، img/st_*.webm،
            # img/boss.webp و همهٔ ۹۸ عکس اصلی!) چون نقطه در گروه اول نداشتند
            # باز ۴۰۴ می‌شدند. حالا نقطه در هر سگمنت مجاز است + ممانعت صریح از «..».
            name = path[len("/img/"):].lstrip("/")
            safe = os.path.normpath(name).replace("\\", "/")
            _nf = lambda: self._send(404, b"{\"ok\":false}", "application/json")
            if (not safe or safe.startswith("../") or safe.startswith("/")
                    or ".." in safe.split("/")
                    or not re.fullmatch(r"[a-z0-9_.\-]+(/[a-z0-9_.\-]+)*", safe)):
                return _nf()
            ext = os.path.splitext(safe)[1].lower()
            mime = {".webp": "image/webp", ".png": "image/png",
                    ".webm": "video/webm", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}.get(ext)
            if not mime:
                return _nf()
            root = os.path.abspath(_IMG_DIR)
            p = os.path.abspath(os.path.join(root, safe))
            if not p.startswith(root + os.sep):
                return _nf()
            try:
                with open(p, "rb") as f:
                    self._send(200, f.read(), mime, cache=True)
                return
            except Exception:
                pass
            _nf()
        elif path.startswith("/lib/") or path.startswith("/bin/"):
            # V168-FIX (فرمان مالک: «بازی دوم اجرا نمیشه»):
            # game_m.html به lib/three.min.js نیاز دارد؛ قبلاً هیچ مسیری برای
            # /lib/ تعریف نشده بود → ۴۰۴ → «THREE is not defined» → بازیِ دوم
            # همان اول می‌مرد! فقط فایل‌های .js/.map امن از همین دو پوشه.
            _nf = lambda: self._send(404, b'{"ok":false}', "application/json")
            name = path.split("/", 2)[2] if path.count("/") >= 2 else ""
            safe = os.path.normpath(name).replace("\\", "/")
            if (not safe or safe.startswith("../") or safe.startswith("/")
                    or not re.fullmatch(r"[a-z0-9_.\-]+(\.js|\.map|\.polyfill\.js)", safe)):
                return _nf()
            root = os.path.abspath(_THIS)
            p = os.path.abspath(os.path.join(root, path.lstrip("/")))
            if not p.startswith(root + os.sep):
                return _nf()
            try:
                with open(p, "rb") as f:
                    self._send(200, f.read(), "application/javascript", cache=True)
                return
            except Exception:
                pass
            _nf()
        else:
            self._json({"ok": False, "error": "not_found"}, 404)

    def do_POST(self):  # noqa: N802
        try:
            return self._do_POST_impl()
        except Exception as _e:
            import logging, traceback
            logging.getLogger("miniapp").error("do_POST error: %s\n%s", _e, traceback.format_exc())
            try:
                return self._json({"ok": False, "error": f"server_error: {_e}"}, 500)
            except Exception:
                pass

    def _do_POST_impl(self):  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        data = self._read_json()
        if not isinstance(data, dict) or not isinstance(data.get("initData"), str):
            return self._json({"ok": False, "error": "bad_request"}, 400)
        verdict = validate_init_data(data["initData"])
        if verdict is None:
            return self._json({"ok": False, "error": "unauthorized"}, 401)
        uid = verdict["user"]["id"]
        # ═══ V221: گیتِ واقعیِ سطح برایِ بخش‌هایِ پیشرفته — برایِ همه حتی ادمین ═══
        _API_GATES = {"/api/pyr219": 24, "/api/pyr219_do": 24, "/api/prod219": 27, "/api/prod219_sell": 27,
                      "/api/war219": 29, "/api/war219_buy": 29, "/api/etree219": 33, "/api/etree219_build": 33,
                      "/api/trip219": 34, "/api/trip219_do": 34, "/api/lawyer219": 23, "/api/lawyer_join": 23,
                      "/api/lawyer_review": 23, "/api/lawyer_file": 23, "/api/entity_panel": 30,
                      "/api/entity_hunt_preview": 30, "/api/entity_hunt": 30}
        _min = _API_GATES.get(path)
        if _min:
            try:
                _gcon = _db_rw()
                try:
                    _lrow = _gcon.execute("SELECT player_level FROM users WHERE user_id=?", (int(uid),)).fetchone()
                finally:
                    _gcon.close()
                _lv = int(_lrow["player_level"] or 1) if _lrow else 1
                if _lv < _min:
                    return self._json({"ok": False, "error": "locked", "min_level": _min, "level": _lv})
            except Exception:
                pass
        if path == "/api/validate":
            u = verdict["user"]
            return self._json({"ok": True, "user": {
                "id": u.get("id"), "first_name": u.get("first_name", ""),
                "username": u.get("username", ""), "photo_url": u.get("photo_url", "")}})
        if path == "/api/profile":
            try:
                from miniapp.features_v162 import stats_snapshot
                stats_snapshot(uid)  # V162: اسنپ‌شات روزانهٔ پیشخوان آمار
            except Exception:
                pass
            prof = profile_of(uid)
            prof["gift"] = gift_status(uid)  # V157: وضعیت هدیهٔ روزانهٔ معبد
            return self._json({"ok": True, "profile": prof})
        # ═══ فاز ۱: فروشگاه واقعی + هدیهٔ روزانه ═══
        if path == "/api/shop":
            return self._json({"ok": True, "shop": shop_catalog(uid)})
        if path == "/api/buy":
            item = data.get("item")
            qty = data.get("qty", 1)
            if not isinstance(item, str) or len(item) > 64:
                return self._json({"ok": False, "error": "bad_request"}, 400)
            return self._json(buy_item(uid, item, qty))
        if path == "/api/gift":
            return self._json(gift_claim(uid))
        # ═══ فاز ۲ و ۳ (V158): باغ / نبرد / شکار / دنیای ابدی / ماعت / دادگاه ═══
        if path == "/api/estate":
            return self._json({"ok": True, "estate": estate_of(uid)})
        if path == "/api/collect":
            b = data.get("building")
            if b is not None and (not isinstance(b, str) or len(b) > 20):
                return self._json({"ok": False, "error": "bad_request"}, 400)
            return self._json(collect_do(uid, b))
        if path == "/api/build":
            b = data.get("building")
            if not isinstance(b, str) or len(b) > 20:
                return self._json({"ok": False, "error": "bad_request"}, 400)
            return self._json(build_upgrade_do(uid, b))
        if path == "/api/battle":
            ins = bool(data.get("insured"))
            return self._json(battle_do(uid, insured=ins))
        if path == "/api/battle_preview":
            return self._json(battle_preview_do(uid, reroll=bool(data.get("reroll"))))
        if path == "/api/entity_panel":
            return self._json(entity_panel_do(uid))
        # ═══════════ V219 (فرمان مالک) ═══════════
        if path == "/api/lab219":
            from handlers.adv219 import lab_status, tarjome_pick, deliver_all_jobs
            msgs = deliver_all_jobs(uid)
            return self._json({"ok": True, "lab": lab_status(uid), "picks": tarjome_pick(uid),
                               "msgs": msgs})
        if path == "/api/lab_ronavisi":
            from handlers.adv219 import ronavisi_start, deliver_all_jobs
            _m = deliver_all_jobs(uid)
            r = ronavisi_start(uid)
            r["msgs"] = _m
            return self._json(r)
        if path == "/api/lab_tarjome":
            from handlers.adv219 import tarjome_start, deliver_all_jobs
            _m = deliver_all_jobs(uid)
            r = tarjome_start(uid, data.get("code") or data.get("id"))  # V236: سطح از خودِ رنا
            r["msgs"] = _m
            return self._json(r)
        if path == "/api/lab_clone":
            from handlers.adv219 import hamanandsazi_start, deliver_all_jobs
            _m = deliver_all_jobs(uid)
            r = hamanandsazi_start(uid)  # V236: سطحِ خودکار — طبق پرامپتِ مالک
            r["msgs"] = _m
            return self._json(r)
        if path == "/api/lawyer219":
            from handlers.adv219 import lawyer_status, lawyer_leaderboard, deliver_all_jobs
            return self._json({"ok": True, "lawyer": lawyer_status(uid),
                               "lb": lawyer_leaderboard()})
        if path == "/api/lawyer_join":
            from handlers.adv219 import lawyer_join
            return self._json(lawyer_join(uid))
        if path == "/api/lawyer_review":
            from handlers.adv219 import lawyer_review, lawyer_status
            if not (lawyer_status(uid) or {}).get("is_lawyer"):
                return self._json({"ok": False, "msg": "⚖️ فقط وکلایِ رسمی!"})
            act = (data.get("act") or "").strip()
            cid = int(data.get("case_id") or 0)
            if act == "fine":
                r = lawyer_review(uid, cid, data.get("cur"), int(data.get("amt") or 0), "guilty")
            elif act == "close":
                r = lawyer_review(uid, cid, None, 0, "acquitted")
            elif act == "escalate":
                import json as _j, urllib.request as _u
                from handlers.adv219 import _con
                con2 = _con()
                try:
                    row = con2.execute("SELECT * FROM lawyer_cases WHERE id=?", (cid,)).fetchone()
                    cd = dict(row) if row else {}
                finally:
                    con2.close()
                try:
                    from config import BOT_TOKEN as _bt, ADMIN_ID as _adm
                    _rq = _u.Request(f"https://api.telegram.org/bot{_bt}/sendMessage",
                                     data=_j.dumps({"chat_id": int(_adm),
                                                    "text": f"📣 گزارشِ وکیلِ {uid} — پروندهٔ #{cid} ({cd.get('code')})\nشاکی: {cd.get('complainant')}\nمتهم: {cd.get('accused')}\n\n{cd.get('text')}",
                                                    "parse_mode": "HTML"}).encode(),
                                     headers={"Content-Type": "application/json"})
                    _u.urlopen(_rq, timeout=15)
                    r = {"ok": True, "msg": "📣 به فرعونِ اعظم گزارش شد 🗿"}
                except Exception as _e:
                    r = {"ok": False, "msg": f"❌ {_e}"}
            else:
                r = {"ok": False, "msg": "عملیاتِ نامعتبر"}
            return self._json(r)
        if path == "/api/lawyer_file":
            from handlers.adv219 import lawyer_file_case
            t = (data.get("target") or "").strip()
            tid = 0
            try:
                tid = int(t)
            except Exception:
                tid = 0
            if not tid:
                return self._json({"ok": False, "msg": "آیدیِ عددیِ طرف را وارد کن"})
            return self._json(lawyer_file_case(uid, tid, data.get("text") or ""))
        if path == "/api/pyr219":
            from handlers.adv219 import pyramid_status, deliver_all_jobs
            return self._json({"ok": True, "pyr": pyramid_status(uid)})
        if path == "/api/pyr219_do":
            from handlers.adv219 import pyramid_build, pyramid_move, pyramid_status
            act = (data.get("act") or "").strip()
            if act == "build":
                r = pyramid_build(uid)
            else:
                r = pyramid_move(uid, data.get("cur"), data.get("amt") or 100000,
                                 "deposit" if act == "dep" else "withdraw")
            r["pyr"] = pyramid_status(uid)
            return self._json(r)
        if path == "/api/prod219":
            from handlers.adv219 import productions_collect, productions_status
            c = productions_collect(uid)
            return self._json({"ok": True, "prod": productions_status(uid), "msg": c.get("msg")})
        if path == "/api/prod219_sell":
            from handlers.adv219 import productions_sell, productions_status
            r = productions_sell(uid, data.get("item"), data.get("qty") or 1)
            r["prod"] = productions_status(uid)
            return self._json(r)
        if path == "/api/war219":
            from handlers.adv219 import warshop_status
            return self._json({"ok": True, "war": warshop_status(uid)})
        if path == "/api/war219_buy":
            from handlers.adv219 import warshop_buy, warshop_status
            r = warshop_buy(uid, data.get("item"))
            r["war"] = warshop_status(uid)
            return self._json(r)
        if path == "/api/etree219":
            from handlers.adv219 import etree_status, deliver_all_jobs
            msgs = deliver_all_jobs(uid)
            return self._json({"ok": True, "etree": etree_status(uid), "msgs": msgs})
        if path == "/api/etree219_build":
            from handlers.adv219 import etree_build, etree_status, deliver_all_jobs
            msgs = deliver_all_jobs(uid)
            r = etree_build(uid, data.get("branch"))
            r["etree"] = etree_status(uid)
            r["msgs"] = msgs
            return self._json(r)
        if path == "/api/trip219":
            from handlers.adv219 import trip_status, deliver_all_jobs
            return self._json({"ok": True, "trip": trip_status(uid)})
        if path == "/api/trip219_do":
            from handlers.adv219 import trip_create, trip_start, trip_status
            act = (data.get("act") or "").strip()
            if act == "solo":
                r = trip_create(uid, False, 1)
                if r.get("ok"):
                    r2 = trip_start(uid)
                    r["msg"] = (r.get("msg") or "") + "\n" + (r2.get("msg") or "")
            elif act == "group":
                r = trip_create(uid, True, int(data.get("size") or 2))
            elif act == "start":
                r = trip_start(uid)
            else:
                r = {"ok": False, "msg": "عملیاتِ نامعتبر"}
            r["trip"] = trip_status(uid)
            return self._json(r)
        if path == "/api/entity_hunt_preview":
            return self._json(entity_hunt_preview_do(uid, reroll=bool(data.get("reroll"))))
        if path == "/api/entity_hunt":
            return self._json(entity_hunt_do(uid))
        if path == "/api/insurance_quote":
            q = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
            try:
                r = q.execute("SELECT wins, losses FROM users WHERE user_id=?",
                              (int(uid),)).fetchone()
            finally:
                q.close()
            from miniapp.features_v162 import insurance_premium
            prem, lr = insurance_premium(r[0] if r else 0, r[1] if r else 0)
            return self._json({"ok": True, "premium": prem, "loss_rate": lr,
                               "payout": 10, "pct": 50})
        # ═══ V183: حیوانات مقدس — تکامل با تغذیه (پیشنهاد ۶) ═══
        if path == "/api/pets":
            from miniapp.features_v162 import pets_of
            return self._json({"ok": True, "pets": pets_of(uid)})
        if path == "/api/pet_feed":
            from miniapp.features_v162 import pet_feed
            pt = data.get("pet")
            if not isinstance(pt, str) or len(pt) > 24:
                return self._json({"ok": False, "error": "bad_request"}, 400)
            return self._json(pet_feed(uid, pt))
        # ═══ V183: کارگاه ساخت + چت و تابلوی قبیله (فانی — پورت از V178) ═══
        if path == "/api/craft":
            from miniapp.features_v162 import craft_of, craft_deliver
            _ready = craft_deliver(uid)  # V218: تحویلِ آماده‌ها هنگامِ بازکردنِ کارگاه
            return self._json({"ok": True, "craft": craft_of(uid), "delivered": [{"name": n, "qty": q} for n, q in _ready]})
        if path == "/api/craft_do":
            from miniapp.features_v162 import craft_do
            rk = data.get("recipe")
            _cq = data.get("qty") or 1
            if not isinstance(_cq, int):
                _cq = 1
            if not isinstance(rk, str) or len(rk) > 32:
                return self._json({"ok": False, "error": "bad_request"}, 400)
            return self._json(craft_do(uid, rk, _cq))  # V218: چندتایی
        if path == "/api/clan_chat":
            from miniapp.features_v162 import clan_chat_of
            return self._json({"ok": True, "chat": clan_chat_of(uid)})
        if path == "/api/clan_chat_post":
            from miniapp.features_v162 import clan_chat_post
            return self._json(clan_chat_post(uid, data.get("text")))
        if path == "/api/clan_board_post":
            from miniapp.features_v162 import clan_board_post
            return self._json(clan_board_post(uid, data.get("text")))
        # ═══ V188: نقشهٔ امپراطوری — جنگ کامل (مارس/نبرد/بازگشت) ═══
        if path == "/api/map":
            return self._json(map_of(uid))
        if path == "/api/map_attack":
            t = data.get("target")
            if not isinstance(t, int):
                return self._json({"ok": False, "error": "bad_request"}, 400)
            comp = data.get("comp")
            if comp is not None and not isinstance(comp, dict):
                return self._json({"ok": False, "error": "bad_request"}, 400)
            return self._json(map_attack_do(uid, t, comp))
        if path == "/api/map_recall":
            return self._json(map_recall_do(uid, data.get("attack_id")))
        if path == "/api/map_state":
            aid = data.get("attack")
            if aid is not None and not isinstance(aid, int):
                return self._json({"ok": False, "error": "bad_request"}, 400)
            return self._json(map_state_do(uid, aid))
        if path == "/api/map_resolve":
            aid = data.get("attack")
            if aid is not None and not isinstance(aid, int):
                return self._json({"ok": False, "error": "bad_request"}, 400)
            return self._json(map_resolve_do(uid, aid))
        # ═══ V188: تنظیمات کاربر ═══
        if path == "/api/settings_get":
            return self._json(settings_get(uid))
        if path == "/api/settings_set":
            return self._json(settings_set(uid, data.get("key", ""), data.get("value", "")))
        if path == "/api/lb":
            # V181: فقط فانی · V237: فلشِ ▲▼ رتبه نسبت به دیروز
            _lb = lb_of(uid, "mortal")
            try:
                _con3 = _db_rw()
                try:
                    _lb_ranks_tick(_con3.cursor(), _lb.get("top") or [])
                    _con3.commit()
                finally:
                    _con3.close()
            except Exception:
                pass
            return self._json({"ok": True, "lb": _lb})
        if path == "/api/admin":
            # V215fix: تعریفِ دومِ admin_stats بدونِ آرگومان است + گاردِ ادمینِ صریح
            if int(uid) != int(ADMIN_ID or 0):
                return self._json({"ok": False, "error": "forbidden"}, 403)
            st = admin_stats()
            try:  # V206: بیت‌المال در آمار
                _c9 = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=8)
                _r9 = _c9.execute("SELECT COALESCE(gold,0), COALESCE(wheat,0), "
                                  "COALESCE(stone,0), COALESCE(wood,0) FROM treasury WHERE user_id=0").fetchone()
                _c9.close()
                st["bait_almal"] = {"gold": _r9[0], "wheat": _r9[1], "stone": _r9[2], "wood": _r9[3]}
            except Exception:
                pass
            return self._json({"ok": True, "admin": st})
        # ═══ V205: رویدادها + ادمینِ کامل ═══
        if path == "/api/event":
            return self._json(event_of(uid))
        if path == "/api/event_gift":
            return self._json(event_gift_do(uid))
        if path == "/api/admin_do":
            return self._json(admin_do(uid, data))
        if path == "/api/advanced":
            return self._json({"ok": True, "advanced": advanced_of(uid)})
        # ═══ فاز ۵ (V160): بانک / صرافی / قبیله / فرشته / پزشکی / وصیت / قرض / پیمان / سایه / دزدی ═══
        if path == "/api/bank":
            return self._json({"ok": True, "bank": bank_of(uid)})
        if path == "/api/bank_do":
            act = data.get("action")
            days = data.get("days")
            if isinstance(days, str) and days.isdigit():
                days = int(days)
            amt = data.get("amount")
            if isinstance(amt, str) and amt.isdigit():
                amt = int(amt)
            did = data.get("id")
            if isinstance(did, str) and did.isdigit():
                did = int(did)
            return self._json(bank_do(uid, act, days, amt, did))
        if path == "/api/exchange":
            return self._json({"ok": True, "exchange": exchange_of(uid)})
        if path == "/api/exchange_do":
            fr = data.get("from")
            to = data.get("to")
            amt = data.get("amount")
            if isinstance(amt, str) and amt.isdigit():
                amt = int(amt)
            if not isinstance(fr, str) or not isinstance(to, str) or len(fr) > 10 or len(to) > 10 \
                    or fr not in EXCH_RATES or to not in EXCH_RATES:
                return self._json({"ok": False, "error": "bad_request"}, 400)
            res = exchange_do(uid, fr, to, amt)
            try:
                from miniapp.features_v162 import fx_log, rate_snapshot
                rate_snapshot()  # V162: نرخ روزانه
                if res.get("ok"):
                    fx_log(uid, fr, to, amt, res.get("received", 0), res.get("fee", 0))
            except Exception:
                pass
            return self._json(res)
        if path == "/api/clan":
            return self._json({"ok": True, "clan": clan_of(uid)})
        if path == "/api/clan_donate":
            res = data.get("resource")
            amt = data.get("amount")
            if isinstance(amt, str) and amt.isdigit():
                amt = int(amt)
            if not isinstance(res, str) or len(res) > 10:
                return self._json({"ok": False, "error": "bad_request"}, 400)
            return self._json(clan_donate_do(uid, res, amt))
        if path == "/api/angel":
            return self._json({"ok": True, "angel": angel_of(uid)})
        if path == "/api/angel_do":
            act = data.get("action")
            if act not in ("start", "stop"):
                return self._json({"ok": False, "error": "bad_request"}, 400)
            return self._json(angel_do(uid, act))
        # ═══ V214: فرزندان ═══
        if path == "/api/children_panel":
            return self._json(children_panel_data(uid))
        if path == "/api/child_upgrade":
            return self._json(child_upgrade_do(uid, data.get("id"), data.get("bkey")))
        if path == "/api/child_heal":
            _cid = data.get("id")
            if _cid is None:
                return self._json({"ok": False, "error": "bad_request"})
            return self._json(child_heal_do(uid, _cid))
        if path == "/api/child_deposit":
            return self._json(child_deposit_do(uid, data.get("id"), data.get("cur"), data.get("amount")))
        # ═══ V214: تالارِ شعرِ نیل ═══
        if path == "/api/poem_list":
            return self._json(poem_list(uid))
        if path == "/api/poem_post":
            return self._json(poem_post(uid, data.get("text"), data.get("html")))
        if path == "/api/poem_del":
            _pid = data.get("id")
            if _pid is None:
                return self._json({"ok": False, "error": "bad_request"})
            return self._json(poem_del(uid, _pid))
        if path == "/api/poem_rate":
            _pid, _sc = data.get("id"), data.get("score")
            if _pid is None or _sc is None:
                return self._json({"ok": False, "error": "bad_request"})
            return self._json(poem_rate(uid, _pid, _sc))
        # ═══ V207: ژنتیک + درمان + هوش مصنوعی ═══
        if path == "/api/gene_repair":
            return self._json(gene_repair(uid, data.get("key")))
        if path == "/api/genome":
            return self._json(genome_of(uid))
        if path == "/api/med_treat":
            did = data.get("id")
            if not isinstance(did, int):
                return self._json({"ok": False, "error": "bad_request"}, 400)
            return self._json(med_treat(uid, did))
        # ═══ V209 (فرمان مالک): باغ + پلِ نیل + ادمینِ مینی‌اپ ═══
        if path == "/api/garden":
            return self._json(garden_of(uid))
        if path == "/api/garden_act":
            return self._json(garden_do(uid, data.get("act"), data.get("plot"),
                                        data.get("product"), data.get("sid")))
        if path == "/api/bridge":
            return self._json(bridge_of(uid))
        if path == "/api/bridge_send":
            return self._json(bridge_send(uid))
        if path == "/api/bridge_toll":
            if not _admin_guard(uid):
                return self._json({"ok": False, "error": "forbidden"}, 403)
            if isinstance(data.get("tolls"), list):
                return self._json(bridge_toll_set(uid, data.get("tolls")))
            return self._json(bridge_toll(uid, data.get("pct", 0)))
        if path == "/api/bridge_sanction":
            if not _admin_guard(uid):
                return self._json({"ok": False, "error": "forbidden"}, 403)
            t = data.get("target")
            if not isinstance(t, int):
                return self._json({"ok": False, "error": "bad_request"}, 400)
            res = bridge_sanction(uid, t, bool(data.get("on")))
            try:
                res["msg"] = ("🚫 تحریم شد" if data.get("on") else "✅ از تحریم خارج شد")
            except Exception:
                pass
            return self._json(res)
        if path.startswith("/api/admin_") and path != "/api/admin_me":
            if not _admin_guard(uid):
                return self._json({"ok": False, "error": "forbidden"}, 403)
            if path == "/api/admin_user":
                t = data.get("target")
                return self._json(admin_user_info(int(t))) if isinstance(t, int) else \
                    self._json({"ok": False, "error": "bad_request"}, 400)
            if path == "/api/admin_setres":
                t, rs, am = data.get("target"), data.get("res"), data.get("amount")
                if not isinstance(t, int) or not isinstance(rs, str) or not isinstance(am, int):
                    return self._json({"ok": False, "error": "bad_request"}, 400)
                return self._json(admin_set_res(t, rs, am, "set" if data.get("mode") == "set" else "add"))
            if path == "/api/admin_flag":
                t, fl = data.get("target"), data.get("flag")
                if not isinstance(t, int) or not isinstance(fl, str):
                    return self._json({"ok": False, "error": "bad_request"}, 400)
                return self._json(admin_flag(uid, t, fl, bool(data.get("on"))))
            if path == "/api/admin_price":
                it, pr = data.get("item"), data.get("price")
                if not isinstance(it, str) or not isinstance(pr, int):
                    return self._json({"ok": False, "error": "bad_request"}, 400)
                return self._json(admin_price(it, pr, data.get("discount") or 0))
            if path == "/api/admin_bridge_force":
                return self._json(admin_bridge_force(str(data.get("action", ""))))
            if path == "/api/admin_stats":
                return self._json(admin_stats())
        if path == "/api/ai_image":
            return self._json(ai_image(uid, data.get("text"), data.get("style") or "epic"))
        if path == "/api/ai_send_text":
            return self._json(ai_send_text(uid, data.get("text")))
        if path == "/api/ai_send_image":
            return self._json(ai_send_image(uid, data.get("image"), data.get("caption") or "",
                                            bool(data.get("b64"))))
        if path == "/api/ai_chat":
            tx = data.get("text")
            if not isinstance(tx, str) or not tx.strip():
                return self._json({"ok": False, "error": "bad_request"}, 400)
            return self._json(ai_chat(uid, data.get("text"), bool(data.get("regen"))))
        if path == "/api/medical":
            return self._json({"ok": True, "medical": medical_of(uid)})
        if path == "/api/will":
            return self._json({"ok": True, "will": will_of(uid)})
        if path == "/api/loan":
            return self._json({"ok": True, "loan": loan_of(uid)})
        if path == "/api/pact":
            return self._json({"ok": True, "pact": pact_of(uid)})
        if path == "/api/shadow":
            return self._json({"ok": True, "shadow": shadow_of(uid)})
        if path == "/api/steal":
            return self._json({"ok": True, "steal": steal_of(uid)})
        if path == "/api/steal_do":
            hid = data.get("hidden_id")
            if not isinstance(hid, str) or len(hid) != 12 or not hid.isdigit():
                return self._json({"ok": False, "error": "bad_request"}, 400)
            return self._json(steal_do(uid, hid))
        # ═══ V162/V181: پیشنهادهای فانی مینی‌اپ + بازی‌ها ═══
        from miniapp import features_v162 as V162
        V162.ensure_tables()
        if path == "/api/onboard":
            return self._json({"ok": True, **V162.onboard_status(uid)})
        if path == "/api/onboard_done":
            return self._json(V162.onboard_done(uid))
        if path == "/api/sands_save":
            return self._json(V162.sands_save(uid, data.get("bank"), data.get("bag"),
                                              data.get("army"), data.get("items")))
        if path == "/api/sands":
            return self._json({"ok": True, "sands": V162.sands_of(uid)})
        if path == "/api/goldchart":
            V162.rate_snapshot()
            return self._json({"ok": True, "chart": V162.goldchart_of(uid)})
        if path == "/api/stats":
            _yday = None
            try:
                _con2 = _db_rw()
                try:
                    _yday = _wallet_daily_tick(_con2.cursor(), uid)
                    _con2.commit()
                finally:
                    _con2.close()
            except Exception:
                pass
            _st = V162.stats_of(uid)
            return self._json({"ok": True, "stats": _st, "yday": _yday or {"has": False},
                               "balances": {"gold": _st.get("gold", 0), "wheat": _st.get("wheat", 0),
                                            "stone": _st.get("stone", 0), "wood": _st.get("wood", 0),
                                            "credit": _st.get("credit", 0)}})
        # ═══ V237: مسیرهایِ سندِ ۱۰۰ پیشنهاد ═══
        if path == "/api/nav_badges":
            return self._json(nav_badges_of(uid))
        if path == "/api/sim_battle":
            return self._json(sim_battle_do(uid))
        if path == "/api/family_tree":
            return self._json(family_tree_of(uid))
        if path == "/api/contracts":
            return self._json(contracts_of(uid))
        if path == "/api/contract_create":
            return self._json(contract_create(uid, data.get("target"), data.get("amount"),
                                              data.get("interest_pct"), data.get("due_hours")))
        if path == "/api/contract_do":
            return self._json(contract_do(uid, data.get("id"), data.get("action")))
        if path == "/api/ticker":
            return self._json({"ok": True, "ticker": V162.ticker_of(uid)})
        if path == "/api/convert":
            # V163: تبدیل سکه/سوسک/الماس به طلا — واریز مستقیم به اکانت (فرمان مالک)
            from miniapp import v163_convert as _CV163
            return self._json(_CV163.convert_do(
                uid, data.get("res"), data.get("amount"), data.get("world"), DB_PATH))
        if path == "/api/gm_save":
            # V165: ذخیرهٔ موجودی بازی دوم (فرعون M) — فقط موجودیِ بازی، طلا نمی‌دهد
            from miniapp import v163_convert as _CV163
            return self._json(_CV163.gm_save(uid, data.get("bank"), data.get("diamonds"), DB_PATH))
        if path == "/api/sarafi_of":
            # V165: موجودی‌ها + نرخ‌ها برای «صرافی»
            from miniapp import v163_convert as _CV163
            return self._json({"ok": True, "bal": _CV163.balances_of(uid, DB_PATH),
                               "rates": _CV163.rates_payload()})
        if path == "/api/card_of":
            # V165: صفحهٔ کارت بانکی در مینی‌اپ
            try:
                from handlers.pharaoh_card import card_page_data, WORLD_FA
                world = WORLD_FA
                return self._json(card_page_data(uid, world))
            except Exception as _e:
                return self._json({"ok": False, "error": str(_e)}, 500)
        if path == "/api/card_buy":
            try:
                from handlers.pharaoh_card import buy_design, WORLD_FA
                world = WORLD_FA
                return self._json(buy_design(uid, world, int(data.get("design") or 0)))
            except Exception as _e:
                return self._json({"ok": False, "error": str(_e)}, 500)
        if path == "/api/card_sel":
            try:
                from handlers.pharaoh_card import select_design, owned_designs, WORLD_FA
                world = WORLD_FA
                d_i = int(data.get("design") or 0)
                if d_i not in owned_designs(uid, world):
                    return self._json({"ok": False, "error": "اول این طرح را بخر"})
                return self._json({"ok": select_design(uid, world, d_i)})
            except Exception as _e:
                return self._json({"ok": False, "error": str(_e)}, 500)
        if path == "/api/card_send":
            # V165: «ارسال کارت در چت» — تولید + sendPhoto (خرید خودکار اگر مالک نیست)
            try:
                from handlers.pharaoh_card import (gen_card, buy_design, owned_designs,
                                                   select_design, _bal, DESIGNS, WORLD_FA)
                world = WORLD_FA
                d_i = data.get("design")
                if d_i is None:
                    from handlers.pharaoh_card import selected_design as _seld
                    d_i = _seld(uid, world) or 0
                d_i = max(0, min(9, int(d_i)))
                if d_i not in owned_designs(uid, world):
                    r = buy_design(uid, world, d_i)
                    if not r.get("ok"):
                        return self._json(r)
                else:
                    select_design(uid, world, d_i)
                g, s = _bal(uid, world)
                nm = verdict["user"].get("first_name") or "فرعون"
                p = gen_card(uid, d_i, world, nm, g, s)
                cap = "💳 کارت بانکی «%s» | %s\n🆔 %s" % (DESIGNS[d_i][0], world, uid)
                res = _tg_send_photo(uid, p, cap)
                if res and res.get("ok"):
                    return self._json({"ok": True})
                return self._json({"ok": False, "error": "ارسال ناموفق — دوباره تلاش کن"})
            except Exception as _e:
                return self._json({"ok": False, "error": str(_e)}, 500)
        return self._json({"ok": False, "error": "not_found"}, 404)

    def log_message(self, fmt, *args):  # ساکت — کنسول بات شلوغ نشود
        pass


_SERVER_STARTED = False


def ensure_server():
    """V199: استارتِ idempotentِ وب‌سرورِ داخلی (فقط HTTP — بدون تونل؛
    تونلِ اصلی را deploy.yml روی 7860 می‌چیند و /api/* با پروکسی می‌رسد)."""
    global _SERVER_STARTED
    if _SERVER_STARTED:
        return
    _SERVER_STARTED = True
    try:
        _ensure_map_tables()
    except Exception:
        pass
    threading.Thread(target=_server_worker, name="miniapp-server", daemon=True).start()
    print("🏛 [miniapp] V199: وب‌سرورِ داخلی (8765) با پروکسیِ /api/* زنده شد")


def _server_worker():
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
        srv.daemon_threads = True
        print(f"🏛 [miniapp] وب‌سرور داخلی روی http://127.0.0.1:{PORT} بالا آمد")
        srv.serve_forever(poll_interval=0.5)
    except OSError as _oe:
        print(f"⚠️ [miniapp] پورت {PORT} اشغال است (احتمالاً نسخهٔ قبلی زنده است) — {_oe}")
    except Exception as _e:
        print(f"⚠️ [miniapp] سرور متوقف شد: {_e}")


# ══════════════════════════ ۴) تلگرام API (httpx موجود در پروژه) ══════════════════════════
def _tg_call(method: str, payload: dict):
    try:
        import httpx
        kw = {"timeout": 30.0}
        if PROXY:
            kw["proxy"] = PROXY
        with httpx.Client(**kw) as c:
            r = c.post(f"https://api.telegram.org/bot{BOT_TOKEN}/{method}", json=payload)
            return r.json() if r.status_code == 200 else None
    except Exception as _e:
        print(f"⚠️ [miniapp] {method} ناموفق: {_e}")
        return None


def _tg_send_photo(chat_id: int, photo_path: str, caption: str):
    """V165: ارسال کارت بانکی تولیدشده به چت کاربر (multipart)"""
    try:
        import httpx
        kw = {"timeout": 60.0}
        if PROXY:
            kw["proxy"] = PROXY
        with open(photo_path, "rb") as fh:
            files = {"photo": (os.path.basename(photo_path), fh, "image/png")}
            data = {"chat_id": str(int(chat_id)), "caption": caption}
            with httpx.Client(**kw) as c:
                r = c.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto", data=data, files=files)
                return r.json() if r.status_code == 200 else None
    except Exception as _e:
        print(f"⚠️ [miniapp] sendPhoto ناموفق: {_e}")
        return None


def set_menu_button(url: str):
    res = _tg_call("setChatMenuButton", {"menu_button": {
        "type": "web_app", "text": MENU_TEXT, "web_app": {"url": url}}})
    if res and res.get("ok"):
        print(f"🏛 [miniapp] دکمهٔ منوی چت تنظیم شد → {url}")
    return bool(res and res.get("ok"))


def notify_admin(text: str):
    return bool(_tg_call("sendMessage", {
        "chat_id": ADMIN_ID, "text": text[:3500], "disable_web_page_preview": True}))


# ══════════════════════════ ۵) تونل HTTPS خودکار ══════════════════════════
def _cf_binary():
    """مسیر cloudflared را برمی‌گرداند؛ نبود → دانلود خودکار در miniapp/bin/"""
    local = os.path.join(_THIS, "bin", "cloudflared")
    if os.path.isfile(local) and os.access(local, os.X_OK):
        return local
    found = shutil.which("cloudflared")
    if found:
        return found
    arch = "arm64" if os.uname().machine in ("aarch64", "arm64") else "amd64"
    os.makedirs(os.path.dirname(local), exist_ok=True)
    try:
        print(f"🏛 [miniapp] دانلود cloudflared ({arch})…")
        req = urllib.request.Request(CF_RELEASE.format(arch=arch),
                                     headers={"User-Agent": "pharaohs-miniapp"})
        with urllib.request.urlopen(req, timeout=180) as r, open(local, "wb") as f:
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
        os.chmod(local, 0o755)
        print("🏛 [miniapp] cloudflared آماده شد")
        return local
    except Exception as _e:
        print(f"⚠️ [miniapp] دانلود cloudflared نشد: {_e}")
        try:
            os.unlink(local)
        except Exception:
            pass
        return None


def _publish_url(url: str, how: str):
    _state["url"] = url
    try:
        with open(os.path.join(_THIS, "public_url.txt"), "w") as f:
            f.write(url + "\n")
    except Exception:
        pass
    ok = set_menu_button(url)
    print(f"🏛 [miniapp] آدرس عمومی ({how}): {url} | دکمهٔ منو: {'✅' if ok else '❌'}")
    notify_admin(
        "🏛 <b>معبد فرعون آنلاین شد!</b>\n\n"
        f"آدرس مینی‌اپ (<code>{how}</code>):\n<code>{url}</code>\n\n"
        "✅ دکمهٔ «PHARAOH» روی منوی چت همهٔ کاربران تنظیم شد.\n"
        "ℹ️ اگر بات ری‌استارت شود و آدرس عوض شود، همین پیام دوباره می‌آید و دکمه خودکار تازه می‌شود.")


def _tunnel_worker():
    """نگهبان تونل: اجرای cloudflared → گرفتن آدرس → تنظیم منو → اگر مرد، دوباره با فاصله."""
    backoff = 15
    while True:
        url, proc = None, None
        cf = _cf_binary()
        if cf:
            try:
                proc = subprocess.Popen(
                    [cf, "tunnel", "--no-autoupdate", "--protocol", "http2",
                     "--url", f"http://127.0.0.1:{PORT}"],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
                t0 = time.time()
                for line in proc.stdout:
                    m = _URL_RE.search(line or "")
                    if m:
                        url = m.group(0)
                        break
                    if time.time() - t0 > 90:
                        break
            except Exception as _e:
                print(f"⚠️ [miniapp] cloudflared اجرا نشد: {_e}")
        if not url:
            ssh = shutil.which("ssh")
            if ssh:  # فال‌بک رایگان: پل pinggy
                try:
                    proc = subprocess.Popen(
                        [ssh, "-o", "StrictHostKeyChecking=no", "-o", "ServerAliveInterval=30",
                         "-p", "443", "-R0:localhost:%d" % PORT, "free@a.pinggy.io"],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
                    t0 = time.time()
                    for line in proc.stdout:
                        m = _PINGGY_RE.search(line or "")
                        if m:
                            url = m.group(0)
                            break
                        if time.time() - t0 > 90:
                            break
                except Exception as _e:
                    print(f"⚠️ [miniapp] pinggy اجرا نشد: {_e}")
        if url:
            backoff = 15
            _publish_url(url, "cloudflared" if "trycloudflare" in url else "pinggy")
            try:
                proc.wait()
            except Exception:
                pass
            print("⚠️ [miniapp] تونل بسته شد — ۱۰ ثانیه بعد دوباره بالا می‌آید…")
            time.sleep(10)
            continue
        if proc:
            try:
                proc.kill()
            except Exception:
                pass
        if not _state["notified_fail"]:
            _state["notified_fail"] = True
            notify_admin(
                "⚠️ <b>تونل مینی‌اپ برقرار نشد.</b>\n\n"
                "میزبان تو اجازهٔ دانلود/اجرای cloudflared یا ssh را نمی‌دهد.\n"
                "راه‌حل ۵ دقیقه‌ای: فایل <code>miniapp/index.html</code> را در GitHub Pages "
                "بگذار و آدرسش را در config.py بگذار:\n"
                "<code>MINIAPP_PUBLIC_URL = \"https://….github.io/…/\"</code>\n\n"
                "(ربات سالم است؛ فقط دکمهٔ معبد تا آن موقع تنظیم نمی‌شود.)")
        print(f"⚠️ [miniapp] تونل در دسترس نیست — {backoff} ثانیه بعد دوباره تلاش می‌کنم…")
        time.sleep(backoff)
        backoff = min(backoff * 2, 120)


def _static_url_worker():
    """اگر مالک آدرس ثابت (GitHub Pages و…) در config گذاشته باشد، تونل لازم نیست."""
    fixed = (getattr(config, "MINIAPP_PUBLIC_URL", "") or "").strip()
    if not fixed:
        return True  # ادامه به تونل
    if not fixed.endswith("/"):
        fixed += "/"
    _publish_url(fixed, "static")
    return False


# ══════════════════════════ ۶) نقطهٔ ورود ══════════════════════════
def start_miniapp():
    """از bot.py صدا زده می‌شود — هرگز خطا نمی‌دهد، هرگز بات را نمی‌بندد."""
    if not ENABLED:
        return
    with _state["lock"]:
        if _state["started"]:
            return
        _state["started"] = True
    # V162: جدول‌های فیچرهای تازه (باغ/جعبه/چت قبیله/کمپین/حیوان/بازی) ساخته شوند
    try:
        from miniapp.features_v162 import ensure_tables as _v162_tables
        _v162_tables()
    except Exception as _te:
        print(f"[miniapp] V162 tables early skip: {_te}")
    # V156-FIX: آدرس کهنهٔ اجرای قبل پاک می‌شود — تونل رایگان هر بار آدرس تازه می‌دهد؛
    # دکمهٔ «ورود به مینی‌اپ فرعون» در صفحهٔ اصلی باید فقط با آدرس زنده ظاهر شود.
    try:
        os.unlink(os.path.join(_THIS, "public_url.txt"))
    except Exception:
        pass
    try:
        _ensure_map_tables()
    except Exception as _e:
        import logging; logging.getLogger('miniapp').error('map tables: %s', _e)
    threading.Thread(target=_server_worker, name="miniapp-server", daemon=True).start()
    fixed = ""
    try:
        fixed = (getattr(config, "MINIAPP_PUBLIC_URL", "") or "").strip()
    except Exception:
        fixed = ""
    # V156-FIX (باگ بحرانی): قبلاً فقط _static_url_worker استارت می‌شد و در حالت
    # پیش‌فرض (آدرس ثابت خالی) همان return True می‌کرد و _tunnel_worker هرگز
    # اجرا نمی‌شد → تونل HTTPS بالا نمی‌آمد و دکمهٔ «🏛 معبد فرعون» هرگز تنظیم نمی‌شد.
    if fixed:
        threading.Thread(target=_static_url_worker, name="miniapp-url", daemon=True).start()
    else:
        threading.Thread(target=_tunnel_worker, name="miniapp-tunnel", daemon=True).start()
    print("🏛 [miniapp] فاز ۰ فعال شد — معبد فرعون در حال آنلاین شدن است…")


# ══════════════════ V183: نقشهٔ امپراطوری — قصرها + حملهٔ زندهٔ زمان‌دار ══════════════════
def _phalo_pos(i: int):
    """V207 (فرمان مالک): چیدمانِ آفتابگردان (فینگرفلور) — هر قلعه شمارهٔ یکتا دارد؛
    فاصلهٔ همسایه‌ها ~۹ تا ۱۳ متر است یعنی «حداقل ۵ متر» تضمینی و هیچ دو قلعه‌ای تو‌در‌تو نمی‌شوند"""
    import math as _m
    GA = 2.39996322972865332  # زاویهٔ طلایی
    r = 58.0 + 36.0 * _m.sqrt(max(0, int(i)))  # V217: پراکندگیِ بیشتر — خانه‌ها بازتر (فرمان مالک)
    a = int(i) * GA
    return (round(r * _m.cos(a), 1), round(r * _m.sin(a), 1))


def _map_rank(uid: int):
    """رتبهٔ یکتای قلعه = تعدادِ فرعون‌هایِ قبلی (پایدار و بی‌تکرار)"""
    try:
        con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
        try:
            return con.execute("SELECT COUNT(*) FROM users WHERE user_id < ? AND is_blocked=0",
                               (int(uid),)).fetchone()[0]
        finally:
            con.close()
    except Exception:
        return int(uid) % 9000


def _castle_pos(uid: int):
    return _phalo_pos(_map_rank(uid))
    return x, y


WAR_ARMY_PW = {"soldier": 12, "priest": 25, "elephant": 90, "wolf": 8}   # V188: قدرت رزمی هر واحد
# ═══ V189 (فرمان مالک): زمان‌های فرعونی — بر پایهٔ نوع و تعداد لشکر ═══
WAR_MARCH_PM = {"elephant": 25, "soldier": 15, "priest": 15, "wolf": 3}     # ثانیه در هر متر (مارس)
WAR_BATTLE_PS = {"elephant": 45, "soldier": 35, "wolf": 25, "priest": 20}   # ثانیه برای هر واحد (نبرد)
WAR_RETURN_PM = {"elephant": 30, "soldier": 20, "priest": 20, "wolf": 5}    # ثانیه در هر متر (بازگشت)


def _war_times(dist_px: float, comp: dict, def_units: dict):
    """V189: زمان‌ها با فرمول فرمان مالک — ستون لشکر با کندترین واحد می‌رود؛
    نبرد = مجموعِ ثانیهٔ تک‌تک واحدهای دو طرف. خروجی: (متر، مارس، نبرد، بازگشت)"""
    dist_m = max(6.0, dist_px / 10.0)
    spd = [WAR_MARCH_PM[k] for k in comp if comp.get(k)]
    travel = int(min(5400, max(120, dist_m * (max(spd) if spd else 15))))
    rpd = [WAR_RETURN_PM[k] for k in comp if comp.get(k)]
    ret = int(min(5400, max(120, dist_m * (max(rpd) if rpd else 20))))
    bs = sum(WAR_BATTLE_PS.get(k, 20) * v for k, v in comp.items()) + \
         sum(WAR_BATTLE_PS.get(k, 20) * v for k, v in (def_units or {}).items())
    battle = int(min(3600, max(120, bs)))
    return round(dist_m, 1), travel, battle, ret
WAR_ARMY_EM = {"soldier": "⚔️", "priest": "📿", "elephant": "🐘", "wolf": "🐺"}
WAR_ARMY_FA = {"soldier": "سرباز", "priest": "کاهن", "elephant": "فیل جنگی", "wolf": "گرگ"}
WAR_SETTINGS_KEYS = ("media_style", "notif_angels", "notif_tax", "notif_war", "notif_medical", "notif_shadows", "notif_events", "theme", "anim", "data_saver")  # V237: ذخیرهٔ داده  # V207: تم و انیمیشن


def _war_army_counts(cur, uid):
    """ارتشِ فعلی کاربر — دیکشنری {نوع: تعداد}"""
    rows = cur.execute("SELECT unit_type, count FROM army_units WHERE user_id=? AND count>0",
                       (int(uid),)).fetchall()
    return {r[0]: int(r[1]) for r in rows if r[0] in WAR_ARMY_PW}


def _war_army_power(units):
    return sum(WAR_ARMY_PW.get(k, 0) * v for k, v in (units or {}).items())


def _war_jnow():
    import datetime as _dt
    return _dt.datetime.now(_dt.timezone.utc)


def _war_iso(dt):
    return dt.isoformat()


def _war_parse(ts):
    import datetime as _dt
    try:
        return _dt.datetime.fromisoformat(str(ts))
    except Exception:
        return None


def _war_ensure_cols(cur):
    """ستون‌های تازهٔ جنگ V188 — idempotent"""
    for col, typ in (("army_json", "TEXT"), ("phase", "TEXT DEFAULT 'marching'"),
                     ("travel_ends_at", "TEXT"), ("battle_ends_at", "TEXT"),
                     ("return_ends_at", "TEXT"), ("result_json", "TEXT"),
                     ("atk_power", "REAL DEFAULT 0"), ("def_power", "REAL DEFAULT 0")):
        try:
            cur.execute(f"ALTER TABLE map_attacks ADD COLUMN {col} {typ}")
        except Exception:
            pass
    cur.execute("""CREATE TABLE IF NOT EXISTS war_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL, kind TEXT, body TEXT,
        created TEXT, sent INTEGER DEFAULT 0)""")


def _war_report(cur, uid, kind, body):
    cur.execute("INSERT INTO war_reports (user_id, kind, body, created) VALUES (?,?,?,?)",
                (int(uid), kind, body, _war_iso(_war_jnow())))


def _war_fa(comp):
    parts = []
    for k, v in (comp or {}).items():
        if v:
            parts.append(f"{WAR_ARMY_EM.get(k, '')} {WAR_ARMY_FA.get(k, k)} ×{v}")
    return " + ".join(parts) if parts else "بدون لشکر"


def _war_restore_if_unresolved(cur, aid, army_json):
    """V214: لشکرِ فراخوانی‌شده سالمِ سالم به خانه برمی‌گردد (فقط اگر نبرده‌ای رخ نداده)"""
    try:
        if not army_json:
            return
        comp = json.loads(army_json)
        for k, v in (comp or {}).items():
            try:
                v = int(v)
            except Exception:
                continue
            if v > 0:
                cur.execute("UPDATE army_units SET count=count+? WHERE user_id=(SELECT attacker_id "
                            "FROM map_attacks WHERE id=?) AND unit_type=?", (v, int(aid), str(k)))
    except Exception:
        pass


# ═══════════ V214: پنلِ فرزندان (مشترک با بات) ═══════════

CHILD_MAX_ALIVE = 7
CHILD_DEPOSIT_CAP = 20_000
CHILD_UPGRADE_BASE = 3_000
CHILD_HEAL_COST = 5_000
# V218 (فرمان مالک): فقط ۴ ساختمانِ فرزند — همان عددهایِ handlers.children
try:
    from handlers.children import (CHILD_BUILDINGS as _CHB, child_rate_per_min as _ch_rate,
                                   child_storage_cap as _ch_cap, child_upgrade_cost as _ch_cost,
                                   CHILD_BUILDING_MAX as _CH_MAX)
except Exception:
    _CHB = {
        "wheat": {"name": "🌾 گندم‌سازی", "cur": "wheat", "r0": 25, "dr": 20,
                  "cap0": 500, "dcap": 100, "costs": {"gold": 800, "stone": 400, "wood": 400}},
        "wood":  {"name": "🪓 چوب‌بری",   "cur": "wood",  "r0": 7,  "dr": 7,
                  "cap0": 500, "dcap": 100, "costs": {"gold": 800, "stone": 300, "wheat": 300}},
        "stone": {"name": "⛰️ گنجِ سنگ",  "cur": "stone", "r0": 7,  "dr": 7,
                  "cap0": 500, "dcap": 100, "costs": {"gold": 800, "wheat": 300, "wood": 300}},
        "gold":  {"name": "💎 طلاسازی",   "cur": "gold",  "r0": 10, "dr": 11,
                  "cap0": 500, "dcap": 150, "costs": {"gold": 1500, "stone": 500, "wood": 500, "wheat": 500}},
    }
    def _ch_rate(bk, lvl):
        b = _CHB[bk]; return int(b["r0"] + b["dr"] * (max(1, int(lvl)) - 1))
    def _ch_cap(bk, lvl):
        b = _CHB[bk]; return int(b["cap0"] + b["dcap"] * (max(1, int(lvl)) - 1))
    def _ch_cost(bk, nl):
        f = max(1.0, float(nl)) ** 1.35
        return {k: int(round(v * f / 10.0) * 10) for k, v in _CHB[bk]["costs"].items()}
    _CH_MAX = 10
CHILD_BLD = {k: v["name"] for k, v in _CHB.items()}
CHILD_OLD_KEYS = {"farm": "wheat", "mine": "stone", "wood": "wood"}
CHILD_CURS = {"gold": "طلا", "wheat": "گندم", "stone": "سنگ", "wood": "چوب"}


def _child_migrate_blds(bb):
    """V218: کلیدهایِ قدیمی ← تازه + ۴تاییِ کامل"""
    out = {}
    for k, v in (bb or {}).items():
        nk = CHILD_OLD_KEYS.get(k, k)
        if nk in _CHB:
            out[nk] = v if isinstance(v, dict) else {"lvl": 1, "prog": 0.0}
    for k in _CHB:
        if k not in out:
            out[k] = {"lvl": 1, "prog": 0.0}
    return out


def _children_ensure(cur):
    for _col, _ddl in (("code", "TEXT"), ("alive", "INTEGER DEFAULT 1"),
                       ("lifespan_days", "INTEGER DEFAULT 70"), ("sick_until", "TEXT"),
                       ("buildings", "TEXT DEFAULT '{}'"), ("balance", "TEXT DEFAULT '{}'"),
                       ("last_tick", "TEXT"), ("last_payout", "TEXT"),
                       ("deposit_day", "TEXT"), ("deposited", "TEXT DEFAULT '{}'"),
                       ("genome_num", "TEXT DEFAULT '{}'"),
                       ("activated", "INTEGER DEFAULT 0"), ("seeded", "TEXT DEFAULT '{}'")):
        try:
            cur.execute(f"ALTER TABLE children ADD COLUMN {_col} {_ddl}")
        except Exception:
            pass  # commit در دستِ صداکننده


def _child_work_minutes(lvl):
    return max(25, 240 - int(lvl) * 20)


def _child_upgrade_cost(new_lvl):
    return CHILD_UPGRADE_BASE * int(new_lvl)


def _child_j(x):
    import json as _j
    try:
        v = _j.loads(x or "{}")
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def _dtm_safe(x):
    """تاریخِ دیتابیس را آگاهِ منطقه‌ای می‌کند — naive فرضِ UTC (V214)"""
    from datetime import datetime as _dtm, timezone as _tz
    if not x:
        return None
    try:
        d = _dtm.fromisoformat(str(x))
        if d.tzinfo is None:
            d = d.replace(tzinfo=_tz.utc)
        return d
    except Exception:
        return None


def children_panel_data(uid: int):
    from datetime import datetime as _dtm, timezone as _tz
    con = _db_rw()
    try:
        cur = con.cursor()
        _children_ensure(cur)
        me = cur.execute("SELECT is_married, spouse_id, first_name FROM users WHERE user_id=?",
                         (int(uid),)).fetchone()
        married = bool(me and (me[0] or 0))
        kids = []
        now = _dtm.now(_tz.utc)
        if married:
            for r in cur.execute("SELECT * FROM children WHERE (parent_id=? OR father_id=? OR mother_id=?) "
                                 "AND alive=1 ORDER BY id", (int(uid), int(uid), int(uid))).fetchall():
                cols = [d[0] for d in cur.description]
                ch = dict(zip(cols, r))
                born = _dtm_safe(ch.get("born_at"))
                age = max(0, int((now - born).total_seconds() // 86400)) if born else 0
                sick = bool(ch.get("sick_until")) and (now < (_dtm_safe(ch["sick_until"]) or now))
                blds = []
                bb = _child_migrate_blds(_child_j(ch.get("buildings")))
                ch_activated = 1  # V218: ساختمان‌ها از تولد می‌چرخند
                for k, binfo in _CHB.items():
                    b = bb.get(k) or {"lvl": 1, "prog": 0.0}
                    resting = bool(b.get("rest_until")) and (now < (_dtm_safe(b["rest_until"]) or now))
                    lvl = int(b.get("lvl", 1))
                    cap = _ch_cap(k, lvl)
                    prog = min(cap, float(b.get("prog", 0.0) or 0.0))
                    blds.append({"key": k, "name": binfo["name"], "lvl": lvl,
                                 "pct": min(100, round(100.0 * prog / max(1, cap))),
                                 "prog": int(prog), "cap": cap,
                                 "resting": resting,
                                 "cost": _ch_cost(k, lvl + 1) if lvl < _CH_MAX else {},
                                 "prod": _ch_rate(k, lvl),
                                 "maxed": lvl >= _CH_MAX})
                dep = _child_j(ch.get("deposited")) if (ch.get("deposit_day") or "") == _dtm.now().strftime("%Y-%m-%d") else {}
                genes = _child_j(ch.get("genome_num"))
                best_k = max(genes, key=lambda k: genes.get(k, 0)) if genes else None
                try:
                    seeded = _child_j(ch.get("seeded"))
                except Exception:
                    seeded = {}
                kids.append({
                    "id": int(ch["id"]), "name": (ch.get("name") or "فرزند")[:20],
                    "gender": ch.get("gender"), "code": ch.get("code") or "—",
                    "age": age, "lifespan": int(ch.get("lifespan_days") or 70),
                    "sick": sick, "buildings": blds, "activated": ch_activated,
                    "seeded": {k: int(seeded.get(k, 0)) for k in CHILD_CURS},
                    "seed_need": 2000,  # منسوخ — UI سازگار می‌ماند
                    "balance": {k: int(_child_j(ch.get("balance")).get(k, 0)) for k in CHILD_CURS},
                    "deposited": {k: int(dep.get(k, 0)) for k in CHILD_CURS},
                    "genes": genes, "best_gene": best_k})
        con.commit()
        return {"ok": True, "married": married, "kids": kids,
                "max_alive": CHILD_MAX_ALIVE,
                "me": (me[2] if me else "") or "فرعون"}
    finally:
        con.close()


def child_upgrade_do(uid: int, cid: int, bkey: str):
    from datetime import datetime as _dtm, timezone as _tz
    if bkey not in CHILD_BLD:
        return {"ok": False, "msg": "ساختمان نامعتبر"}
    con = _db_rw()
    try:
        cur = con.cursor()
        _children_ensure(cur)
        r = cur.execute("SELECT * FROM children WHERE id=? AND alive=1", (int(cid),)).fetchone()
        if not r:
            con.commit()
            return {"ok": False, "msg": "فرزند پیدا نشد"}
        cols = [d[0] for d in cur.description]
        ch = dict(zip(cols, r))
        if int(ch.get("parent_id") or 0) != int(uid) and int(ch.get("father_id") or 0) != int(uid)                 and int(ch.get("mother_id") or 0) != int(uid):
            con.commit()
            return {"ok": False, "msg": "این فرزندِ تو نیست!"}
        try:
            _sick = _dtm_safe(ch.get("sick_until"))
            if _sick and _dtm.now(_tz.utc) < _sick:
                con.commit()
                return {"ok": False, "msg": "🤒 تا سلامتِ فرزند، هیچ ارتقایی ممکن نیست!"}
        except Exception:
            pass
        bb = _child_migrate_blds(_child_j(ch.get("buildings")))
        b = bb.get(bkey) or {"lvl": 1, "prog": 0.0}
        nl = int(b.get("lvl", 1)) + 1
        if nl > int(_CH_MAX):
            con.commit()
            return {"ok": False, "msg": f"🏰 سقفِ سطحِ ساختمانِ فرزند — {_CH_MAX}!"}
        cost = _ch_cost(bkey, nl)
        row = cur.execute("SELECT gold, wheat, stone, wood FROM users WHERE user_id=?", (int(uid),)).fetchone()
        short = {k: v for k, v in cost.items() if v and (not row or int(row[{"gold": 0, "wheat": 1, "stone": 2, "wood": 3}[k]] or 0) < v)}
        if short:
            con.commit()
            fa = {"gold": "طلا", "wheat": "گندم", "stone": "سنگ", "wood": "چوب"}
            need = " + ".join(f"{v:,} {fa[k]}".replace(",", "٬") for k, v in short.items())
            return {"ok": False, "msg": f"💰 کم داری: {need}"}
        for k, v in cost.items():
            if v:
                cur.execute(f"UPDATE users SET {k}=MAX(0,{k}-?) WHERE user_id=?", (v, int(uid)))
        b["lvl"] = nl
        b["prog"] = 0.0
        b["rest_until"] = None
        bb[bkey] = b
        cur.execute("UPDATE children SET buildings=? WHERE id=?", (json.dumps(bb), int(cid)))
        con.commit()
        return {"ok": True, "msg": f"🏗 {CHILD_BLD[bkey]} به سطحِ {nl} رسید!", "lvl": nl}
    finally:
        con.close()


def child_heal_do(uid: int, cid: int):
    from datetime import datetime as _dtm, timezone as _tz
    con = _db_rw()
    try:
        cur = con.cursor()
        _children_ensure(cur)
        r = cur.execute("SELECT * FROM children WHERE id=? AND alive=1", (int(cid),)).fetchone()
        if not r:
            con.commit()
            return {"ok": False, "msg": "فرزند پیدا نشد"}
        cols = [d[0] for d in cur.description]
        ch = dict(zip(cols, r))
        try:
            _sick = _dtm_safe(ch.get("sick_until"))
            if not (_sick and _dtm.now(_tz.utc) < _sick):
                con.commit()
                return {"ok": False, "msg": "✅ این فرزند سالم است!"}
        except Exception:
            pass
        row = cur.execute("SELECT gold FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not row or int(row[0] or 0) < CHILD_HEAL_COST:
            con.commit()
            return {"ok": False, "msg": f"💰 {CHILD_HEAL_COST:,} طلا لازم است".replace(",", "٬")}
        cur.execute("UPDATE users SET gold=MAX(0,gold-?) WHERE user_id=?", (CHILD_HEAL_COST, int(uid)))
        cur.execute("UPDATE children SET sick_until=NULL WHERE id=?", (int(cid),))
        con.commit()
        return {"ok": True, "msg": "💊 درمان کامل — ساختمان‌ها دوباره چرخیدن گرفتند!"}
    finally:
        con.close()


def child_deposit_do(uid: int, cid: int, ckey: str, amount):
    from datetime import datetime as _dtm
    if ckey not in CHILD_CURS:
        return {"ok": False, "msg": "فقط طلا / گندم / سنگ / چوب!"}
    con = _db_rw()
    try:
        cur = con.cursor()
        _children_ensure(cur)
        r = cur.execute("SELECT * FROM children WHERE id=? AND alive=1", (int(cid),)).fetchone()
        if not r:
            con.commit()
            return {"ok": False, "msg": "فرزند پیدا نشد"}
        cols = [d[0] for d in cur.description]
        ch = dict(zip(cols, r))
        if int(ch.get("parent_id") or 0) != int(uid) and int(ch.get("father_id") or 0) != int(uid)                 and int(ch.get("mother_id") or 0) != int(uid):
            con.commit()
            return {"ok": False, "msg": "این فرزندِ تو نیست!"}
        now = _dtm.now()
        today = now.strftime("%Y-%m-%d")
        dep = _child_j(ch.get("deposited")) if (ch.get("deposit_day") or "") == today else {}
        used = int(dep.get(ckey, 0))
        amt = CHILD_DEPOSIT_CAP if amount is None else max(0, min(int(amount), CHILD_DEPOSIT_CAP))
        row = cur.execute(f"SELECT {ckey} FROM users WHERE user_id=?", (int(uid),)).fetchone()
        have = int(row[0] or 0) if row else 0
        amt = min(amt, CHILD_DEPOSIT_CAP - used, have)
        if amt <= 0:
            con.commit()
            return {"ok": False, "msg": "🚫 سقفِ روزانهٔ این ارز برای فرزند پر شده (۲۰K) یا موجودیِ تو خالی است"}
        cur.execute(f"UPDATE users SET {ckey}=MAX(0,{ckey}-?) WHERE user_id=?", (amt, int(uid)))
        bal = _child_j(ch.get("balance"))
        bal[ckey] = int(bal.get(ckey, 0)) + amt
        dep[ckey] = used + amt
        seeded = _child_j(ch.get("seeded"))
        seeded[ckey] = int(seeded.get(ckey, 0)) + amt
        activated = int(ch.get("activated") or 0)
        newly = False
        if not activated and all(int(seeded.get(k, 0)) >= 2_000 for k in CHILD_CURS):
            activated, newly = 1, True
        cur.execute("UPDATE children SET balance=?, deposit_day=?, deposited=?, seeded=?, activated=? WHERE id=?",
                    (json.dumps(bal), today, json.dumps(dep), json.dumps(seeded), activated, int(cid)))
        con.commit()
        msg = f"✅ {amt:,} {CHILD_CURS[ckey]} رسید".replace(",", "٬")
        if newly:
            msg += " — 🏗 خزانه فعال شد! ساختمان‌ها (عینِ بازی) از حالا کار می‌کنند"
        return {"ok": True, "msg": msg, "used": used + amt, "cap": CHILD_DEPOSIT_CAP,
                "activated": activated}
    finally:
        con.close()


# ═══════════ V214: تالارِ شعرِ نیل (جدول‌ها با بات مشترک) ═══════════

def _poem_ensure(cur):
    cur.execute("""CREATE TABLE IF NOT EXISTS poems (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uid INTEGER NOT NULL, name TEXT DEFAULT '', text TEXT NOT NULL,
        html TEXT DEFAULT '', created_at TEXT NOT NULL, month TEXT NOT NULL)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS poem_ratings (
        poem_id INTEGER NOT NULL, voter INTEGER NOT NULL, score INTEGER NOT NULL,
        voted_at TEXT, PRIMARY KEY (poem_id, voter))""")
    cur.execute("""CREATE TABLE IF NOT EXISTS poem_winners (
        month TEXT NOT NULL, rank INTEGER NOT NULL, uid INTEGER NOT NULL,
        poem_id INTEGER, score INTEGER DEFAULT 0, paid INTEGER DEFAULT 0,
        PRIMARY KEY (month, rank))""")  # commit در دستِ صداکننده


def _poem_html_mini(t):
    """سانیتایزرِ رنگیِ مینی‌اپ: فقط spanِ رنگِ هگز + تگ‌هایِ سفیدفهرست"""
    import html as _html, re as _re
    from datetime import datetime as _dtm
    t = (t or "").replace("\r\n", "\n").strip()
    t = _html.escape(t, quote=False)
    for tag in ("b", "i", "u", "s", "code", "pre", "blockquote", "tg-spoiler"):
        t = t.replace(f"&lt;{tag}&gt;", f"<{tag}>").replace(f"&lt;/{tag}&gt;", f"</{tag}>")
    t = _re.sub(r'&lt;span style="color:(#[0-9a-fA-F]{6})"&gt;',
                lambda m: f'<span style="color:{m.group(1).lower()}">', t)
    t = t.replace("&lt;/span&gt;", "</span>")
    # توازنِ span
    if t.count("<span ") != t.count("</span>"):
        return _html.escape((t or ""))
    return t


def poem_list(uid: int):
    con = _db_rw()
    try:
        cur = con.cursor()
        _poem_ensure(cur)
        from datetime import datetime as _dtm
        me = _dtm.now().isoformat()
        cur.execute("SELECT COUNT(*) FROM poems WHERE uid=? AND substr(created_at,1,10)=?",
                    (int(uid), me[:10]))
        today = int(cur.fetchone()[0] or 0)
        poems = []
        for pid, puid, nm, htm, txt, ca in cur.execute(
                "SELECT id, uid, name, html, text, created_at FROM poems ORDER BY id DESC LIMIT 50").fetchall():
            r = cur.execute("SELECT COALESCE(AVG(score),0), COUNT(*) FROM poem_ratings WHERE poem_id=?",
                            (pid,)).fetchone()
            mine = cur.execute("SELECT score FROM poem_ratings WHERE poem_id=? AND voter=?",
                               (pid, int(uid))).fetchone()
            poems.append({"id": int(pid), "uid": int(puid), "name": (nm or "گمنام")[:32],
                          "html": htm or txt, "created": (ca or "")[:10],
                          "avg": round(float(r[0] or 0), 1), "votes": int(r[1] or 0),
                          "mine": int(mine[0]) if mine else 0, "is_me": int(puid) == int(uid)})
        top = [{"uid": int(r[0]), "name": (r[1] or "گمنام")[:24], "n": int(r[2]), "stars": int(r[3] or 0)}
               for r in cur.execute("""SELECT p.uid, COALESCE(p.name,'گمنام') nm, COUNT(*) np,
                    SUM(COALESCE(r.s,0)) st FROM poems p
                    LEFT JOIN (SELECT poem_id, SUM(score) s FROM poem_ratings GROUP BY poem_id) r
                    ON r.poem_id=p.id GROUP BY p.uid ORDER BY st DESC, np DESC LIMIT 10""").fetchall()]
        con.commit()
        return {"ok": True, "poems": poems, "top": top,
                "left": max(0, 2 - today), "me": int(uid)}
    finally:
        con.close()


def poem_post(uid: int, text, html_colored=None):
    from handlers.poetry import profanity_check, POEM_MAX_LEN, has_link
    is_admin = int(uid) == int(ADMIN_ID or 0)
    raw = str(text or "").strip()
    if not raw:
        return {"ok": False, "error": "empty", "msg": "شعر خالی است ✍️"}
    if len(raw) > POEM_MAX_LEN:
        return {"ok": False, "error": "long", "msg": f"سقفِ شعر {POEM_MAX_LEN} کاراکتر است — {len(raw)} فرستادی 📏"}
    if has_link(raw):
        return {"ok": False, "error": "link", "msg": "🔗 لینک و آیدیِ خارجی در شعر ممنوع است 🗿"}
    clean, bad = profanity_check(raw)
    if not clean:
        return {"ok": False, "error": "profanity", "word": bad,
                "msg": f"🗿 فحش در تالارِ نیل جای ندارد — واژهٔ آلوده: {bad} (ستاره‌دار شد)"}
    con = _db_rw()
    try:
        cur = con.cursor()
        _poem_ensure(cur)
        from datetime import datetime as _dtm
        now = _dtm.now().isoformat()
        cur.execute("SELECT COUNT(*) FROM poems WHERE uid=? AND substr(created_at,1,10)=?",
                    (int(uid), now[:10]))
        if int(cur.fetchone()[0] or 0) >= 2 and not is_admin:
            con.commit()
            return {"ok": False, "error": "limit", "msg": "🕳 سهمیهٔ امروزت پر شد — فردا بیا (۲ شعر در روز)"}
        html_out = _poem_html_mini(str(html_colored) if html_colored else raw)
        cur.execute("SELECT first_name FROM users WHERE user_id=?", (int(uid),))
        _u = cur.fetchone()
        nm = (_u[0] if _u else "") or "گمنام"
        cur.execute("INSERT INTO poems (uid, name, text, html, created_at, month) VALUES (?,?,?,?,?,?)",
                    (int(uid), nm, raw, html_out, now, now[:7]))
        con.commit()
        _cc = cur.execute("SELECT COUNT(*) FROM poems WHERE uid=? AND substr(created_at,1,10)=?",
                          (int(uid), now[:10]))
        left = 2 - int(_cc.fetchone()[0] or 0)
        return {"ok": True, "msg": "📜 شعرت در تالارِ نیل درخشید!", "left": max(0, left)}
    finally:
        con.close()


def poem_rate(uid: int, pid: int, score: int):
    score = max(1, min(5, int(score or 0)))
    con = _db_rw()
    try:
        cur = con.cursor()
        _poem_ensure(cur)
        row = cur.execute("SELECT uid FROM poems WHERE id=?", (int(pid),)).fetchone()
        if not row:
            con.commit()
            return {"ok": False, "error": "not_found"}
        if int(row[0]) == int(uid) and int(uid) != int(ADMIN_ID or 0):  # V215: ادمینِ کل آزاد
            con.commit()
            return {"ok": False, "error": "self", "msg": "🗿 روی شعرِ خودت نمره نمی‌گذارند!"}
        from datetime import datetime as _dtm
        cur.execute("""INSERT INTO poem_ratings (poem_id, voter, score, voted_at) VALUES (?,?,?,?)
                       ON CONFLICT(poem_id, voter) DO UPDATE SET score=excluded.score, voted_at=excluded.voted_at""",
                    (int(pid), int(uid), score, _dtm.now().isoformat()))
        r = cur.execute("SELECT COALESCE(AVG(score),0), COUNT(*) FROM poem_ratings WHERE poem_id=?",
                        (int(pid),)).fetchone()
        con.commit()
        return {"ok": True, "avg": round(float(r[0] or 0), 1), "votes": int(r[1] or 0), "mine": score}
    finally:
        con.close()


def poem_del(uid: int, pid: int):
    """V215: حذفِ شعر — فقط ادمینِ کل"""
    if int(uid) != int(ADMIN_ID or 0):
        return {"ok": False, "error": "forbidden", "msg": "🔒 فقط فرعونِ اعظم!"}
    con = _db_rw()
    try:
        cur = con.cursor()
        _poem_ensure(cur)
        cur.execute("DELETE FROM poems WHERE id=?", (int(pid),))
        cur.execute("DELETE FROM poem_ratings WHERE poem_id=?", (int(pid),))
        con.commit()
        return {"ok": True, "msg": f"🗑 شعرِ #{pid} حذف شد"}
    finally:
        con.close()


def _war_cleanup(cur):
    """V214: ردیف‌هایِ فاسدِ قدیمی (ستون‌هایِ NULL از ALTER) ابدیِ flying نمی‌مانند —
    ریشهٔ «لشکر حرکت نمی‌کند»: یک ردیفِ فاسد با already_flying همهٔ حمله‌ها را بلاک می‌کرد"""
    try:
        from datetime import datetime, timedelta, timezone as _tz
        _cut = (datetime.now(_tz.utc) - timedelta(hours=6)).isoformat()
        cur.execute("UPDATE map_attacks SET status='done' WHERE status IN ('flying','returning') AND ("
                    "battle_ends_at IS NULL OR battle_ends_at='' OR battle_ends_at NOT LIKE '20%' "
                    "OR started_at IS NULL OR started_at='' OR started_at < ?)", (_cut,))
    except Exception:
        pass


def map_of(uid: int):
    con = _db_rw()
    try:
        cur = con.cursor()
        _war_ensure_cols(cur)
        _war_cleanup(cur)
        con.commit()
        # V205 (فرمان مالک): نقشه فقط برای سطحِ ۶+ — و فقط فرعون‌هایِ سطحِ ۶+ روی نقشه
        _mv = cur.execute("SELECT player_level FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not _mv or int(_mv[0] or 1) < 6:
            return {"error": "level_locked", "need": 6}
        cur.execute("SELECT user_id, first_name, player_level, gold FROM users "
                    "WHERE is_blocked=0 AND player_level >= 6 ORDER BY last_active DESC LIMIT 60")
        _rows = cur.fetchall()  # V207fix: اول ماتریالایز — cursor نباید کِلَر شود
        _rk = {}
        try:
            for _i, (_u2,) in enumerate(con.execute(
                    "SELECT user_id FROM users WHERE is_blocked=0 AND player_level >= 6 ORDER BY user_id").fetchall()):
                _rk[int(_u2)] = _i
        except Exception:
            pass
        castles = []
        for r in _rows:
            x, y = _phalo_pos(_rk.get(int(r[0]), _map_rank(int(r[0]))))
            castles.append({"uid": int(r[0]), "name": (r[1] or "فرعون")[:16],
                            "level": int(r[2] or 1), "gold": int(r[3] or 0),
                            "x": x, "y": y, "me": int(r[0]) == int(uid),
                            "army": _war_army_counts(cur, int(r[0]))})
        try:  # V214: قلعهٔ خودِ فرعون حتی اگر از فیلترِ ۶۰تایی جا مانده باشد — وگرنه هیچ حرکتی کشیده نمی‌شد
            if not any(int(r[0]) == int(uid) for r in _rows):
                _mr = cur.execute("SELECT user_id, first_name, player_level, gold FROM users "
                                  "WHERE user_id=?", (int(uid),)).fetchone()
                if _mr:
                    x, y = _phalo_pos(_map_rank(int(_mr[0])))
                    castles.append({"uid": int(_mr[0]), "name": (_mr[1] or "فرعون")[:16],
                                    "level": int(_mr[2] or 1), "gold": int(_mr[3] or 0),
                                    "x": x, "y": y, "me": True,
                                    "army": _war_army_counts(cur, int(_mr[0]))})
        except Exception:
            pass
        my = _war_army_counts(cur, int(uid))
        cur.execute("SELECT id, target_id, started_at, travel_ends_at, battle_ends_at, "
                    "return_ends_at, phase, army_json, atk_power, result_json FROM map_attacks "
                    "WHERE attacker_id=? AND status IN ('flying','returning') ORDER BY id DESC LIMIT 5",
                    (int(uid),))
        mine = [{"id": int(a[0]), "target": int(a[1]), "started_at": a[2],
                 "travel_ends_at": a[3], "battle_ends_at": a[4], "return_ends_at": a[5],
                 "phase": a[6] or "marching", "army": a[7], "atk_power": a[8] or 0,
                 "result": a[9]} for a in cur.fetchall()]
        cur.execute("SELECT id, attacker_id, started_at, travel_ends_at, battle_ends_at, "
                    "phase, army_json, atk_power FROM map_attacks "
                    "WHERE target_id=? AND status='flying' ORDER BY id DESC LIMIT 5", (int(uid),))
        incoming = [{"id": int(a[0]), "attacker": int(a[1]), "started_at": a[2],
                     "travel_ends_at": a[3], "battle_ends_at": a[4],
                     "phase": a[5] or "marching", "army": a[6], "atk_power": a[7] or 0}
                    for a in cur.fetchall()]
        _tot = _rk[-1] if False else max(1, (len(_rk) or 1))
        try:
            _tot = cur.execute("SELECT COUNT(*) FROM users WHERE is_blocked=0").fetchone()[0]
        except Exception:
            pass
        import math as _m2
        _half = int(58.0 + 36.0 * _m2.sqrt(max(60, _tot)) + 190)
        return {"ok": True, "map": {"size": [_half, _half], "castles": castles,
                                    "my_army": my, "my_power": _war_army_power(my),
                                    "attacks": mine, "incoming": incoming}}
    finally:
        con.close()


def garden_do(uid: int, action, plot_idx=None, product=None, sid=None):
    """V216: باغِ مینی‌اپ — کاشت/برداشت/سم‌پاشی؛ عینِ منطقِ handlers/garden.py"""
    import random as _rnd
    from datetime import datetime as _dtm2, timedelta as _td2
    from handlers.garden import prod as _gprod, DISEASE_REASONS as _gdis, _now as _gnow, _iso as _giso, _fromiso as _gfromiso
    con = _db_rw()
    try:
        cur = con.cursor()
        now = _gnow()  # V216fix: همان ساعتِ آگاهِ بات — ISO نایو باعثِ خطایِ مقایسه می‌شد
        g = cur.execute("SELECT * FROM garden WHERE user_id=?", (int(uid),)).fetchone()
        if not g:
            cur.execute("INSERT OR IGNORE INTO garden (user_id) VALUES (?)", (int(uid),))
            con.commit()
            g = cur.execute("SELECT * FROM garden WHERE user_id=?", (int(uid),)).fetchone()
        gcols = [d[0] for d in cur.description]
        g = dict(zip(gcols, g))
        _pu = g.get("pesticide_until")
        pest_active = bool(_pu and _gfromiso(str(_pu)) and _gfromiso(str(_pu)) > now)
        if action == "plant":
            pr = _gprod(str(product))
            if not pr:
                return {"ok": False, "msg": "محصول نامعتبر!"}
            busy = cur.execute("SELECT product FROM garden_plots WHERE user_id=? AND plot_idx=?",
                               (int(uid), int(plot_idx))).fetchone()
            if busy and busy[0]:
                return {"ok": False, "msg": "این کرت پر است!"}
            have = int(g.get(pr["seed_col"]) or 0)
            if have <= 0:
                return {"ok": False, "msg": "❌ تخم نداری — از فروشگاهِ باغ (بات) بخر"}
            mp = pr.get("max_plots")
            if mp:
                pn = int(cur.execute("SELECT COUNT(*) FROM garden_plots WHERE user_id=? AND product=?",
                                     (int(uid), str(product))).fetchone()[0])
                if pn >= mp:
                    return {"ok": False, "msg": f"⛔ حداکثر {mp} کرتِ همزمان"}
            pest_pct = config.GARDEN_PESTICIDE_PEST_PCT if pest_active else pr["pest"]
            sickf = 1 if _rnd.random() * 100 < pest_pct else 0
            reason = _rnd.choice(_gdis.get(str(product), ["دلیل نامعلوم!"])) if sickf else None
            try:
                from handlers.events import event_plant_mult as _epm
                _ph = float(pr["hours"]) * float(_epm())
            except Exception:
                _ph = float(pr["hours"])
            ready = now + _td2(hours=_ph)
            cur.execute(
                "INSERT INTO garden_plots (user_id, plot_idx, product, planted_at, ready_at, "
                "value_penalty, sick, sick_reason, notif) VALUES (?, ?, ?, ?, ?, 0, ?, ?, 0) "
                "ON CONFLICT(user_id, plot_idx) DO UPDATE SET product=excluded.product, "
                "planted_at=excluded.planted_at, ready_at=excluded.ready_at, value_penalty=0, "
                "sick=excluded.sick, sick_reason=excluded.sick_reason, notif=0",
                (int(uid), int(plot_idx), str(product), _giso(now), _giso(ready), sickf, reason))
            cur.execute(f"UPDATE garden SET {pr['seed_col']}={pr['seed_col']}-1, "
                        f"planted_total=planted_total+1 WHERE user_id=?", (int(uid),))
            con.commit()
            msg = f"🌾 {pr.get('name')} کاشته شد! {int(_ph)} ساعت تا برداشت"
            if sickf:
                msg += " — ☣️ آفت گرفت! بعد از برداشت سم‌پاشی لازم است"
            return {"ok": True, "msg": msg}
        if action == "harvest":
            row = cur.execute("SELECT product, ready_at, sick, sick_reason FROM garden_plots "
                              "WHERE user_id=? AND plot_idx=?", (int(uid), int(plot_idx))).fetchone()
            if not row or not row[0]:
                return {"ok": False, "msg": "کرت خالی است!"}
            product_s, ready_s, sickf, reason = row[0], row[1], row[2] or 0, row[3]
            ready = _gfromiso(ready_s) if ready_s else None
            if not ready or ready > now:
                left = int((ready - now).total_seconds() // 60) if ready else 0
                return {"ok": False, "msg": f"🔴 هنوز نرسیده! {left} دقیقه مانده"}
            pr = _gprod(product_s)
            cur.execute("DELETE FROM garden_plots WHERE user_id=? AND plot_idx=?", (int(uid), int(plot_idx)))
            if sickf:
                cur.execute("INSERT INTO garden_sick (user_id, product, reason, harvested_at, sprayed) "
                            "VALUES (?, ?, ?, ?, 0)", (int(uid), product_s, reason or "دلیل نامعلوم", _giso(now)))
            cur.execute(f"UPDATE garden SET prod_{product_s}=prod_{product_s}+1, "
                        f"harvest_total=harvest_total+1 WHERE user_id=?", (int(uid),))
            con.commit()
            msg = f"🟢 {pr.get('name') if pr else product_s} به انبار رفت!"
            if sickf:
                msg += " ☣️ تا سم‌پاشیِ ۲۴ ساعته، فروش ممنوع"
            return {"ok": True, "msg": msg}
        if action == "spray":
            if int(g.get("pesticide") or 0) <= 0:
                return {"ok": False, "msg": "🧪 آفت‌کش نداری — از فروشگاهِ باغِ بات (۶۰K طلا)"}
            row = cur.execute("SELECT id FROM garden_sick WHERE id=? AND user_id=? AND sprayed=0",
                              (int(sid), int(uid))).fetchone()
            if not row:
                return {"ok": False, "msg": "این محصول از قبل سم‌پاشی شده!"}
            cur.execute("UPDATE garden_sick SET sprayed=1 WHERE id=?", (int(sid),))
            cur.execute("UPDATE garden SET pesticide=pesticide-1 WHERE user_id=?", (int(uid),))
            con.commit()
            return {"ok": True, "msg": "🧪 سم‌پاشی شد — حالا قابلِ فروش است!"}
        return {"ok": False, "msg": "اکشنِ نامعتبر"}
    finally:
        con.close()



def map_attack_do(uid: int, target_id: int, comp=None):
    """V188: حملهٔ واقعی — ترکیب لشکر + مسافت + زمان پرواز/نبرد/بازگشت"""
    import json as _js
    import random as _rd
    if int(target_id) == int(uid):
        return {"ok": False, "error": "self"}
    comp = {k: max(0, int(v)) for k, v in (comp or {}).items() if k in WAR_ARMY_PW}
    comp = {k: v for k, v in comp.items() if v > 0}
    if not comp or sum(comp.values()) > 1_000_000:  # V206: با لشکرهایِ بزرگِ امروزی
        return {"ok": False, "error": "bad_army"}
    con = _db_rw()
    try:
        cur = con.cursor()
        _war_ensure_cols(cur)
        have = _war_army_counts(cur, int(uid))
        for k, v in comp.items():
            if have.get(k, 0) < v:
                return {"ok": False, "error": "not_enough", "unit": k,
                        "need": v, "have": have.get(k, 0)}
        _war_cleanup(cur)  # V214: ردیفِ فاسد نباید ابدیِ حمله‌ها را بلاک کند
        cur.execute("SELECT 1 FROM map_attacks WHERE attacker_id=? AND status='flying'", (int(uid),))
        if cur.fetchone():
            return {"ok": False, "error": "already_flying"}
        cur.execute("SELECT user_id, player_level FROM users WHERE user_id=? AND is_blocked=0",
                    (int(target_id),))
        t = cur.fetchone()
        if not t:
            return {"ok": False, "error": "no_target"}
        mx, my_ = _castle_pos(int(uid))
        tx, ty = _castle_pos(int(target_id))
        dist = max(1.0, ((mx - tx) ** 2 + (my_ - ty) ** 2) ** 0.5)
        pw_a = _war_army_power(comp) * _gene_mult(int(uid), "str", 250)  # V207: ژنِ قدرت
        def_units = _war_army_counts(cur, int(target_id))
        pw_d = _war_army_power(def_units)
        dist_m, travel, battle, ret = _war_times(dist, comp, def_units)
        now = _war_jnow()
        travel_end = now + _war_td(seconds=travel)
        battle_end = travel_end + _war_td(seconds=battle)
        ret_end = battle_end + _war_td(seconds=ret)
        for k, v in comp.items():
            cur.execute("UPDATE army_units SET count = count - ? WHERE user_id=? AND unit_type=?",
                        (v, int(uid), k))
        cur.execute("INSERT INTO map_attacks (attacker_id, target_id, started_at, ends_at, status, "
                    "army_json, phase, travel_ends_at, battle_ends_at, return_ends_at, atk_power, def_power) "
                    "VALUES (?,?,?,?,'flying',?,?,?,?,?,?,?)",
                    (int(uid), int(target_id), _war_iso(now), _war_iso(travel_end),
                     _js.dumps(comp, ensure_ascii=False), "marching",
                     _war_iso(travel_end), _war_iso(battle_end), _war_iso(ret_end),
                     pw_a, pw_d))
        con.commit()
        aid = cur.execute("SELECT last_insert_rowid()").fetchone()[0]
        return {"ok": True, "attack": int(aid), "travel": travel, "battle": battle,
                "ret": ret, "dist_m": dist_m,
                "ends_at": _war_iso(travel_end), "battle_ends_at": _war_iso(battle_end),
                "return_ends_at": _war_iso(ret_end),
                "my_power": pw_a, "def_power": pw_d,
                "target": {"uid": int(target_id), "level": int(t[1] or 1)}}
    finally:
        con.close()




# ═══════════ V207: ژنتیکِ ۱۰۰٪ — دی‌ان‌ایِ ۱۰۰ بازیِ هر فرعون ═══════════
GENE_FA = {
    "str": ("💪 قدرتِ آنوبیس", "قدرتِ حمله", "+٪ قدرتِ لشکر در نبردها"),
    "imm": ("🛡 ایمنیِ حوروس", "مقاومتِ بیماری", "شانسِ مریض‌شدن کمتر"),
    "met": ("🔥 متابولیسمِ رع", "تولیدِ ساختمان‌ها", "+٪ تولیدِ گندم/سنگ/چوب/طلا"),
    "hun": ("🍖 اشتها", "مصرفِ غذای لشکر", "لشکرِ کم‌اشتها = غذایِ کمتر"),
    "luc": ("🍀 بارِ شانس", "غنیمتِ جنگ", "+٪ غنیمتِ پیروزی"),
    "reg": ("❤️ بازسازیِ ایسیس", "سرعتِ درمان", "-٪ هزینهٔ درمان"),
    "mut": ("🧬 جهش‌پذیری", "شانسِ جهشِ درخشان", "جهش‌هایِ بهتر هنگامِ جهش"),
    "psy": ("🧠 روحِ آرام", "پایداریِ لشکر", "-٪ فرارِ سربازها"),
}
GENE_KEYS = tuple(GENE_FA.keys())

# ═══ V214 (فرمان مالک): اطلاعاتِ ژنتیکیِ کاملِ هر ژن — جمع‌شونده در مینی‌اپ ═══
GENE_INFO_FA = {
    "str": ("💪 قدرتِ آنوبیس",
            "این ژن، خشمِ آنوبیس را در بازوانِ لشکرِ تو می‌نشاند. هر واحدِ آن، ضریبِ مستقیمِ قدرتِ حملهٔ لشکر است "
            "(هر ۲۵ واحدِ بالاتر از ۵۰ ← حدودِ +۱۰٪ قدرتِ کل در نبردها). با ژنِ ۹۵ لشکرت مثلِ طوفانِ شن می‌کوبد و با ژنِ ۵ "
            "مثلِ کاه می‌شکند. وقتی زخمی شود جنگاوران گیج می‌شوند و قدرتِ حمله به همان نسبتِ سلامتِ ژن کم می‌شود؛ "
            "ترمیمِ آن با ۱K طلا در کرانهٔ نیل انجام می‌شود و ژن دوباره کامل می‌خروشد."),
    "imm": ("🛡 ایمنیِ حوروس",
            "سپرِ نامرئیِ حوروس بر بدنِ فرعون. این ژن ریسکِ بیماری‌شدن را تا ۴۵ واحدِ بالایِ ۵۰ کاهش می‌دهد؛ "
            "با ایمنیِ بالا طاعونِ نیل از تو می‌گذرد و ساختمان‌هایت هرگز نمی‌ایستند. اگر زخمی شود، بیماری‌ها به راحتی "
            "بر تو عَلَم می‌زنند، پزشکیِ بیشتر لازم می‌شود و هزینهٔ درمان‌ها بالا می‌رود. ترمیم: ۱K طلا."),
    "met": ("🔥 متابولیسمِ رع",
            "آتشِ درونِ کارگاه‌ها. متابولیسمِ رع یعنی هر ساعتِ تولید، بیشتر: گندمِ مزارع، سنگِ معادن، چوبِ جنگل و "
            "طلای کارخانه — همه با ضریبِ این ژن. هر ۵۰ واحدِ اضافه ← حدودِ +۱۰٪ تولید. آسیبِ این ژن یعنی قناعتِ "
            "اجباری: انبارها کند پر می‌شوند و سودِ روزانه‌ات آب می‌رود. ترمیمِ ۱K طلایی آن را جبران می‌کند."),
    "hun": ("🍖 اشتها",
            "ژنِ اشتها معکوس عمل می‌کند: هرچه کمتر، بهتر! لشکری با اشتهاِ ۵ کم‌اشتهاست و روزی ۳۰٪ کمتر گوشتِ "
            "انبارت را می‌خورد؛ اشتهاِ ۹۵ یعنی دهان‌هایِ بازِ همیشه‌گرسنه. آسیب‌دیدنِ این ژن یعنی لشکرت ناگهان "
            "حریص می‌شود و انبارِ گوشت آب می‌شود — بلافاصله با ۱K طلا ترمیمش کن تا سربازها سیر بمانند."),
    "luc": ("🍀 بارِ شانس",
            "برکتِ ایسیس بر کفِ دستِ مهاجم. این ژن غنیمتِ پیروزی‌ها را می‌انگشت‌مانند بزرگ می‌کند (+٪ تا ۲۵٪). "
            "با شانسِ زخمی، سربازانِ پیروز با دستِ خالی برمی‌گردند و انبارها پُر نمی‌شوند. توصیهٔ پیرانِ نیل: "
            "پیش از هر حملهٔ بزرگ سلامتِ این ژن را ببین و اگر لازم شد با ۱K طلا ترمیمش کن."),
    "reg": ("❤️ بازسازیِ ایسیس",
            "دستِ شفابخشِ ایسیس بر شانهٔ فرعون. هر ۵۰ واحدِ بالایِ ۵۰ ← تا ۴۵٪ تخفیفِ هزینهٔ درمانِ بیماری‌ها. "
            "با بازسازیِ کامل، درمان‌ها عملاً نصفِ قیمت می‌شوند. اگر این ژن آسیب ببیند، درمانگرهای معبد قیمتِ "
            "پُر را از تو می‌گیرند؛ ترمیمِ ۱K طلایی معمولاً در همان یک درمان، خودش را پس می‌دهد."),
    "mut": ("🧬 جهش‌پذیری",
            "ژنِ معمای هرم — هنگامِ تولدِ فرزندان و جهش‌هایِ نسلِ بعد، شانسِ ژنِ درخشان و افسانه‌ای را بالا می‌برد "
            "(+٪ تا ۴۵). خاندانِ دارایِ جهشِ پُر، هر نسل قوی‌تر می‌شود و ژنِ برترِ فرزندان ۱۰٪ قدرتِ دائمی به "
            "پدر و مادر می‌بخشد. زخمی‌شدنِ آن یعنی فرزندانِ معمولی‌تر — با ۱K طلا ترمیمش کن تا نسلِ طلایی ادامه یابد."),
    "psy": ("🧠 روحِ آرام",
            "سازندهٔ نظم در صفِ جنگاوریِ تو. این ژن فرارِ سربازها را تا ۴۵٪ کم می‌کند؛ لشکرِ روح‌آرام می‌ایستد و "
            "می‌جنگد تا آخرین نفس. با روحِ زخمی، صف‌ها می‌شکنند و سربازها شبانه از اردو می‌گریزند. ترمیمِ ۱K طلایی "
            "روحِ لشکرت را دوباره به ستونِ آهنِ آنوبیس می‌بندد."),
}


def _gene_dmg_of(g):
    d = g.get("dmg")
    return d if isinstance(d, dict) else {}


def _gene_eff(g, k):
    # ارزشِ مؤثرِ ژن پس از ضربه‌ها — سلامتِ صفر یعنی ژن خاموش
    try:
        v = float(g.get("genes", {}).get(k, 50))
        d = float(_gene_dmg_of(g).get(k, 0) or 0)
        return max(0.0, round(v * (1.0 - min(d, 60.0) / 100.0), 1))
    except Exception:
        return 50.0


def _genome_ensure(cur):
    try:
        cur.execute("ALTER TABLE users ADD COLUMN genome TEXT")
    except Exception:
        pass
    cur.execute("""CREATE TABLE IF NOT EXISTS ai_chats (
        user_id INTEGER NOT NULL, day TEXT NOT NULL, count INTEGER DEFAULT 0,
        PRIMARY KEY (user_id, day))""")


def _genome_get(cur, uid):
    """ژنوم: رشتهٔ ۱۰۰تاییِ ACGT + ۸ ژنِ فعالِ ۵ تا ۹۵ — بارِ اول خودکار ساخته می‌شود"""
    r = cur.execute("SELECT genome FROM users WHERE user_id=?", (int(uid),)).fetchone()
    import json as _j
    import random as _rd
    if r and r[0]:
        try:
            return _j.loads(r[0])
        except Exception:
            pass
    seq = "".join(_rd.choice("ACGT") for _ in range(100))
    genes = {k: _rd.randint(5, 95) for k in GENE_KEYS}
    g = {"seq": seq, "genes": genes, "dmg": {}}
    cur.execute("UPDATE users SET genome=? WHERE user_id=?", (_j.dumps(g), int(uid)))
    return g


def _gene_damage(cur, uid, amount):
    """V214: آسیبِ تصادفی به یک ژنِ زنده — قدرتِ مؤثر تا ۶۰٪ سقوط می‌کند"""
    import json as _j
    import random as _rd
    try:
        g = _genome_get(cur, int(uid))
        alive = [k for k in GENE_KEYS if float(_gene_dmg_of(g).get(k, 0) or 0) < 60.0]
        if not alive:
            return None
        k = _rd.choice(alive)
        d = _gene_dmg_of(g)
        d[k] = min(60.0, round(float(d.get(k, 0) or 0) + float(amount), 1))
        g["dmg"] = d
        cur.execute("UPDATE users SET genome=? WHERE user_id=?", (_j.dumps(g), int(uid)))
        return k
    except Exception:
        return None


def _gene_traits(genes, eff=None):
    """اثرهای واقعیِ ژن‌ها — صددرصد در محاسبات اعمال می‌شوند (V214: با ارزشِ مؤثر پس از ضربه)"""
    gv = (lambda k: (eff or {}).get(k, genes.get(k, 50))) if eff is not None else (lambda k: genes.get(k, 50))
    return {
        "power_mult": round(1.0 + (gv("str") - 50) / 250.0, 3),   # ±20٪
        "loot_mult": round(1.0 + (gv("luc") - 50) / 400.0, 3),    # ±11٪
        "prod_mult": round(1.0 + (gv("met") - 50) / 500.0, 3),    # ±9٪
        "food_mult": round(max(.7, 1.0 - (gv("hun") - 50) / 400.0), 3),
        "disease_res": max(0, (gv("imm") - 50)),                  # ٪ کاهشِ ریسک
        "heal_disc": max(0, (gv("reg") - 50)),                    # ٪ تخفیفِ درمان
        "mut_bonus": max(0, (gv("mut") - 50)),                    # ٪ شانسِ جهشِ درخشان
    }



# ═══════════════ V237 — سندِ ۱۰۰ پیشنهادِ مالک ═══════════════
_CHILD_GENES_FA = {"A": "آلفا", "B": "بتا", "M": "ماگما", "S": "سیگما", "O": "اوباما", "N": "ناسا", "D": "داعش",
                   "m": "مونو", "d": "دی", "t": "تری", "l": "تترا", "a": "طلا", "f": "پول", "q": "قد"}


def nav_badges_of(uid: int):
    """V237 (پیشنهاد ۳): نشانگرهایِ نوارِ پایین — جایزهٔ آماده · لشکر در مارس · تخفیفِ فعال"""
    out = {"ok": True, "gift_ready": False, "marching": False, "discount": False}
    try:
        con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
        cur = con.cursor()
        try:
            _gift_table(cur)
            con.commit()
            r = cur.execute("SELECT last_ts FROM miniapp_claims WHERE user_id=?", (int(uid),)).fetchone()
            now = time.time()
            out["gift_ready"] = not (r and r[0] and now - r[0] < GIFT_COOLDOWN)
        except Exception:
            pass
        try:
            r = cur.execute("SELECT 1 FROM map_attacks WHERE attacker_id=? AND status IN ('flying','returning') LIMIT 1",
                            (int(uid),)).fetchone()
            out["marching"] = bool(r)
        except Exception:
            pass
        try:
            r = cur.execute("SELECT 1 FROM discounts WHERE ends_at IS NOT NULL AND ends_at > datetime('now') LIMIT 1").fetchone()
            out["discount"] = bool(r)
        except Exception:
            pass
        con.close()
    except Exception:
        pass
    return out


def sim_battle_do(uid: int):
    """V237 (بخش۲-۶): تمرین‌گاهِ نظامی — مومیاییِ تمرینی؛ صفر ریسک، صفر خرج"""
    import random as _rd
    con = _db_rw()
    try:
        cur = con.cursor()
        me = cur.execute("SELECT player_level FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not me:
            return {"ok": False, "msg": "کاربر پیدا نشد"}
        lvl = max(1, int(me["player_level"] or 1))
        my_p = max(1, int(_army_power(cur, uid) * _battle_gene_mult(cur, uid)) + 300 * lvl)
        mummy_p = max(1, int(my_p * _rd.uniform(0.72, 1.28) + 140 * lvl))
        chance = my_p / max(1, my_p + mummy_p)
        won = _rd.random() < chance
        win_story = [
            "🪲 مومیاییِ تمرینی پنجه‌هایِ نمداری‌اش را تکان داد — لشکرِ تو با یک مانورِ پرچمِ طلایی از دو سو حلقه زد و مومیایی در هم شکست! کاهن‌ها یادداشت کردند: «لشکری چنین آماده، امشب دروازه‌ها امن است.»",
            "🪲 تیرهایِ تو در آسمانِ معبد خم شدند و پیش از آنکه مومیایی باندازه‌هایش را باز کند، بر چشمانش نشستند! یک ضربهٔ طبل و صفِ مومیایی از هم پاشید.",
            "🪲 مومیایی یک قدم جلو آمد؛ سربازِ اولِ تو لبخند زد — ژنِ قدرت در رگ‌ها جوشید و ضربهٔ نخست، باندازه‌ها را به گرد گرفت!",
        ]
        lose_story = [
            "🪲 مومیایی از پوستِ کهنه‌اش بیرون لغزید و پشتِ لشکرت ظاهر شد! فرمانده‌ها یاد گرفتند: «پشت را هم نگه دار» — این یعنی تمرین 😌",
            "🪲 رملِ تمرین‌گاه زیرِ چرخ‌هایِ ارابه فرو رفت؛ مومیایی فرصتِ ضربهٔ متقابل گرفت. فردا با آرایشِ تنگ‌تر برگرد!",
            "🪲 باندازه‌هایِ مومیایی هنوز تیزتر از شمشیرِ سردِ صبحگاهی بود — لشکر عقب کشید، اما هر عقب‌نشینیِ تمرین، یک پیروزیِ آینده است.",
        ]
        return {"ok": True, "won": bool(won), "chance": round(chance, 3),
                "me": {"power": my_p}, "mummy": {"power": mummy_p},
                "story": _rd.choice(win_story if won else lose_story)}
    except Exception as e:
        return {"ok": False, "msg": f"server_error: {str(e)[:120]}"}
    finally:
        try:
            con.close()
        except Exception:
            pass


def family_tree_of(uid: int):
    """V237 (بخش۲-۸): درختِ خانوادگی — من، همسر، فرزندان با ژن‌هایِ فارسی"""
    con = _db_rw()
    try:
        cur = con.cursor()
        me = cur.execute("SELECT first_name FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not me:
            return {"ok": False, "error": "no_user"}

        def _genes_fa(letters):
            try:
                ls = json.loads(letters or "[]")
            except Exception:
                ls = []
            return " · ".join(_CHILD_GENES_FA.get(x, x) for x in ls[:6])

        sp = None
        try:
            r = cur.execute("SELECT u2.first_name FROM users u1 JOIN users u2 ON u2.user_id=u1.spouse_id "
                            "WHERE u1.user_id=? AND u1.spouse_id IS NOT NULL", (int(uid),)).fetchone()
            if r:
                sp = {"name": r[0] or "همسر"}
        except Exception:
            pass
        kids = []
        try:
            for r in cur.execute("SELECT name, gender, genes FROM children WHERE parent_id=? AND alive=1 "
                                 "ORDER BY id DESC LIMIT 12", (int(uid),)).fetchall():
                kids.append({"name": r["name"] or "فرزند", "gender": r["gender"], "genes_fa": _genes_fa(r["genes"])})
        except Exception:
            pass
        return {"ok": True, "me": {"name": me["first_name"] or "فرعون"}, "spouse": sp, "children": kids}
    finally:
        try:
            con.close()
        except Exception:
            pass


def _v237_tables(cur):
    cur.execute("CREATE TABLE IF NOT EXISTS contracts ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, creditor INTEGER NOT NULL, debtor INTEGER NOT NULL,"
                "amount INTEGER NOT NULL, interest_pct INTEGER DEFAULT 10, due_hours INTEGER DEFAULT 24,"
                "status TEXT DEFAULT 'pending', created TEXT, decided_at TEXT, paid_at TEXT)")
    cur.execute("CREATE TABLE IF NOT EXISTS wallet_daily ("
                "day TEXT, user_id INTEGER, gold INTEGER, wheat INTEGER, stone INTEGER, wood INTEGER, credit INTEGER,"
                "PRIMARY KEY(day, user_id))")
    cur.execute("CREATE TABLE IF NOT EXISTS lb_rank_daily ("
                "day TEXT, user_id INTEGER, rank INTEGER, PRIMARY KEY(day, user_id))")


_CONTRACT_MIN, _CONTRACT_MAX = 1_000, 5_000_000


def contract_create(uid: int, target, amount, interest_pct, due_hours):
    """V237 (بخش۲-۱۳): امضایِ قرارداد — طلبکار = uid، بدهکار = target"""
    try:
        target = int(target)
    except (TypeError, ValueError):
        return {"ok": False, "msg": "آیدیِ عددیِ طرف را وارد کن"}
    try:
        amount = int(amount)
        interest_pct = max(0, min(35, int(interest_pct or 10)))
        due_hours = max(6, min(168, int(due_hours or 24)))
    except (TypeError, ValueError):
        return {"ok": False, "msg": "مبلغ/مهلت نامعتبر"}
    if amount < _CONTRACT_MIN or amount > _CONTRACT_MAX:
        return {"ok": False, "msg": f"اصلِ قرارداد باید بینِ {_CONTRACT_MIN:,} تا {_CONTRACT_MAX:,} باشد"}
    if target == int(uid):
        return {"ok": False, "msg": "قرارداد با خودت؟! کاهن‌ها خندیدند 😌"}
    con = _db_rw()
    try:
        cur = con.cursor()
        _v237_tables(cur)
        t = cur.execute("SELECT user_id FROM users WHERE user_id=?", (target,)).fetchone()
        if not t:
            return {"ok": False, "msg": "فرعونی با این آیدی پیدا نشد"}
        from datetime import datetime, timezone as _tz
        cur.execute("INSERT INTO contracts (creditor, debtor, amount, interest_pct, due_hours, status, created)"
                    " VALUES (?,?,?,?,?, 'pending', ?)",
                    (int(uid), target, amount, interest_pct, due_hours,
                     datetime.now(_tz.utc).isoformat()))
        con.commit()
        return {"ok": True, "msg": f"📜 قراردادِ #{cur.lastrowid} ثبت شد — در انتظارِ مُهرِ طرف مقابل"}
    finally:
        try:
            con.close()
        except Exception:
            pass


def contract_do(uid: int, cid, action):
    """قبول/رد/لغو/تسویه — تسویهِ نکول = جریمهٔ ۱۰٪ خودکار"""
    try:
        cid = int(cid)
    except (TypeError, ValueError):
        return {"ok": False, "msg": "bad_request"}
    con = _db_rw()
    try:
        cur = con.cursor()
        _v237_tables(cur)
        c = cur.execute("SELECT * FROM contracts WHERE id=?", (cid,)).fetchone()
        if not c:
            return {"ok": False, "msg": "قرارداد پیدا نشد"}
        uid = int(uid)
        from datetime import datetime, timezone as _tz, timedelta as _td
        now = datetime.now(_tz.utc)
        if action == "accept" and c["debtor"] == uid and c["status"] == "pending":
            cur.execute("UPDATE contracts SET status='active', decided_at=? WHERE id=?", (now.isoformat(), cid))
            con.commit()
            return {"ok": True, "msg": "🤝 قرارداد را مُهر زدی — سندِ زنده شد!"}
        if action in ("decline", "cancel") and c["status"] == "pending" and uid in (c["creditor"], c["debtor"]):
            st = "declined" if action == "decline" else "cancelled"
            cur.execute("UPDATE contracts SET status=?, decided_at=? WHERE id=?", (st, now.isoformat(), cid))
            con.commit()
            return {"ok": True, "msg": "🗑 قرارداد بسته شد"}
        if action == "settle" and c["status"] == "active" and uid in (c["creditor"], c["debtor"]):
            try:
                made = datetime.fromisoformat(str(c["decided_at"] or c["created"]))
                if made.tzinfo is None:
                    made = made.replace(tzinfo=_tz.utc)
                due_at = made + _td(hours=int(c["due_hours"] or 24))
            except Exception:
                due_at = now
            total = int(c["amount"] * (100 + int(c["interest_pct"] or 0)) / 100)
            curd = cur.execute("UPDATE users SET gold=gold-? WHERE user_id=? AND gold>=?",
                               (total, int(c["debtor"]), total))
            if curd.rowcount:
                cur.execute("UPDATE users SET gold=gold+? WHERE user_id=?", (total, int(c["creditor"])))
                cur.execute("UPDATE contracts SET status='settled', paid_at=? WHERE id=?", (now.isoformat(), cid))
                con.commit()
                return {"ok": True, "msg": f"✅ تسویه شد — {total:,} طلا جابه‌جا شد؛ لوحِ رسی بسته شد 🗿"}
            if now >= due_at:
                pen = int(c["amount"] * 0.10)
                cur.execute("UPDATE users SET gold=max(0, gold-?) WHERE user_id=?", (pen, int(c["debtor"])))
                cur.execute("UPDATE contracts SET status='defaulted', decided_at=? WHERE id=?", (now.isoformat(), cid))
                con.commit()
                return {"ok": True, "msg": f"💀 نکول! بدهکار توانِ تسویه نداشت — جریمهٔ ۱۰٪ ({pen:,} طلا) کسر شد و پرونده به دیوانِ وکلا رفت ⚖️"}
            return {"ok": False, "msg": "بدهکار هنوز طلاِ کافی ندارد — مهلت تمام نشده؛ صبر یا فشارِ دیوان!"}
        return {"ok": False, "msg": "عملیاتِ نامعتبر برای این قرارداد"}
    finally:
        try:
            con.close()
        except Exception:
            pass


def contracts_of(uid: int):
    con = _db_rw()
    try:
        cur = con.cursor()
        _v237_tables(cur)
        from datetime import datetime, timezone as _tz, timedelta as _td
        now = datetime.now(_tz.utc)
        out = {"ok": True, "mine": [], "incoming": []}

        def _shape(c):
            made = None
            try:
                made = datetime.fromisoformat(str(c["decided_at"] or c["created"]))
                if made.tzinfo is None:
                    made = made.replace(tzinfo=_tz.utc)
            except Exception:
                pass
            due_left = None
            if c["status"] == "active" and made:
                due_left = max(0, int((made + _td(hours=int(c["due_hours"] or 24)) - now).total_seconds() // 3600))
            peer = int(c["creditor"]) if int(uid) == int(c["debtor"]) else int(c["debtor"])
            pr = cur.execute("SELECT first_name FROM users WHERE user_id=?", (peer,)).fetchone()
            return {"id": int(c["id"]), "role": "debtor" if int(uid) == int(c["debtor"]) else "creditor",
                    "peer_name": (pr["first_name"] if pr else "فرعون"), "amount": int(c["amount"]),
                    "interest_pct": int(c["interest_pct"] or 0), "due_hours": int(c["due_hours"] or 24),
                    "status": c["status"], "total": int(c["amount"] * (100 + int(c["interest_pct"] or 0)) / 100),
                    "due_left": due_left}

        for c in cur.execute("SELECT * FROM contracts WHERE creditor=? OR debtor=? "
                             "ORDER BY id DESC LIMIT 20", (int(uid), int(uid))).fetchall():
            sh = _shape(c)
            (out["incoming"] if sh["role"] == "debtor" else out["mine"]).append(sh)
        return out
    finally:
        try:
            con.close()
        except Exception:
            pass


def _wallet_daily_tick(cur, uid):
    """اسنپ‌شاتِ روزانهٔ کیف — پایهٔ دلتایِ دیروز (پیشنهاد ۲۲)"""
    try:
        _v237_tables(cur)
        from datetime import datetime as _dt2, timezone as _tz2
        today = _dt2.now(_tz2.utc).strftime("%Y-%m-%d")
        u = cur.execute("SELECT gold, wheat, stone, wood, credit FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not u:
            return None
        cur.execute("INSERT INTO wallet_daily (day,user_id,gold,wheat,stone,wood,credit) VALUES (?,?,?,?,?,?,?) "
                    "ON CONFLICT(day,user_id) DO UPDATE SET gold=excluded.gold, wheat=excluded.wheat, "
                    "stone=excluded.stone, wood=excluded.wood, credit=excluded.credit",
                    (today, int(uid), int(u["gold"] or 0), int(u["wheat"] or 0), int(u["stone"] or 0),
                     int(u["wood"] or 0), int(u["credit"] or 0)))
        yd = cur.execute("SELECT day, gold, wheat, stone, wood, credit FROM wallet_daily WHERE user_id=? AND day<? "
                         "ORDER BY day DESC LIMIT 1", (int(uid), today)).fetchone()
        if not yd:
            return {"has": False}
        return {"has": True, "gold": int(yd["gold"] or 0), "wheat": int(yd["wheat"] or 0),
                "stone": int(yd["stone"] or 0), "wood": int(yd["wood"] or 0), "credit": int(yd["credit"] or 0)}
    except Exception:
        return None


def _lb_ranks_tick(cur, top):
    """اسنپ‌شاتِ روزانهٔ رتبه‌ها + فلشِ ▲▼ نسبت به دیروز (پیشنهاد ۱۷)"""
    try:
        _v237_tables(cur)
        from datetime import datetime as _dt3, timedelta as _td3, timezone as _tz3
        today = _dt3.now(_tz3.utc).strftime("%Y-%m-%d")
        for x in top:
            cur.execute("INSERT INTO lb_rank_daily (day,user_id,rank) VALUES (?,?,?) "
                        "ON CONFLICT(day,user_id) DO UPDATE SET rank=excluded.rank",
                        (today, int(x["uid"]), int(x["rank"])))
        for x in top:
            y = cur.execute("SELECT rank FROM lb_rank_daily WHERE user_id=? AND day<? ORDER BY day DESC LIMIT 1",
                            (int(x["uid"]), today)).fetchone()
            x["delta"] = (int(y[0]) - int(x["rank"])) if y else None
    except Exception:
        for x in top:
            x.setdefault("delta", None)


def genome_of(uid):
    con = _db_rw()
    try:
        cur = con.cursor()
        _genome_ensure(cur)
        con.commit()
        g = _genome_get(cur, int(uid))
        con.commit()
        genes = g["genes"]
        eff_v = {k: _gene_eff(g, k) for k in GENE_KEYS}
        traits = _gene_traits(genes, eff_v)
        out_genes = {}
        for k in GENE_KEYS:
            nm, tgt, eff = GENE_FA[k]
            iname, itxt = GENE_INFO_FA[k]
            v = int(genes.get(k, 50))
            dmg = float(_gene_dmg_of(g).get(k, 0) or 0)
            health = max(0, round(100.0 - min(dmg, 60.0) / 0.6))
            out_genes[k] = {"v": v, "eff": eff_v[k], "dmg": round(dmg, 1), "health": health,
                            "name": nm, "target": tgt, "effect": eff, "info": itxt,
                            "grade": "افسانه‌ای ✨" if v >= 90 else ("درخشان 🔥" if v >= 75 else
                                      ("قوی ⚡" if v >= 55 else ("معمولی" if v >= 35 else "ضعیف 😴"))),
                            "state": "زخمی 🩸" if dmg >= 15 else ("آسیب‌دیده 🩹" if dmg > 0 else "سالم ✅")}
        return {"ok": True, "genome": {"seq": g["seq"], "genes": out_genes, "traits": traits}}
    finally:
        con.close()


def _gene_mult(uid, key, span):
    """ضریبِ ژنی برای محاسباتِ جنگ/غنیمت"""
    try:
        con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=6)
        try:
            r = con.execute("SELECT genome FROM users WHERE user_id=?", (int(uid),)).fetchone()
        finally:
            con.close()
        import json as _j
        if r and r[0]:
            g = _j.loads(r[0])
            return round(1.0 + (_gene_eff(g, key) - 50) / float(span), 3)  # V214: ضربه ژن را کم‌قدرت می‌کند
    except Exception:
        pass
    return 1.0


def gene_repair(uid, key):
    """V214: ترمیمِ ژنِ زخمی — هزینهٔ ثابتِ ۱K طلا (فرمانِ مالک)"""
    k = str(key or "").strip().lower()
    if k not in GENE_KEYS:
        return {"ok": False, "error": "bad_gene"}
    con = _db_rw()
    try:
        cur = con.cursor()
        _genome_ensure(cur)
        g = _genome_get(cur, int(uid))
        d = _gene_dmg_of(g)
        dmg = float(d.get(k, 0) or 0)
        if dmg <= 0:
            con.commit()
            return {"ok": False, "error": "healthy", "msg": "این ژن سالم است — نیازی به ترمیم نیست ✅"}
        row = cur.execute("SELECT gold FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not row or int(row[0] or 0) < 1000:
            con.commit()
            return {"ok": False, "error": "poor", "msg": "۱K طلا برای ترمیم لازم است 💰"}
        d[k] = 0.0
        g["dmg"] = d
        import json as _j
        cur.execute("UPDATE users SET gold=MAX(0,gold-1000), genome=? WHERE user_id=?",
                    (_j.dumps(g), int(uid)))
        con.commit()
        return {"ok": True, "msg": f"🧬 ژنِ «{GENE_FA[k][0]}» ترمیم شد — قدرتِ مؤثر دوباره کامل!", "gold": int(row[0]) - 1000}
    finally:
        con.close()


def med_treat(uid, disease_id):
    """V207: درمانِ مستقیمِ بیماری از مینی‌اپ — هزینهٔ طلا با تخفیفِ ژنِ بازسازی"""
    con = _db_rw()
    try:
        cur = con.cursor()
        _genome_ensure(cur)
        con.commit()
        cur.execute("BEGIN IMMEDIATE")
        g = _genome_get(cur, int(uid))
        con.commit()
        disc = _gene_traits(g["genes"])["heal_disc"]
        r = cur.execute(
            "SELECT ud.id, ud.severity, d.name, d.emoji FROM user_diseases ud "
            "JOIN diseases d ON ud.disease_id=d.id WHERE ud.id=? AND ud.user_id=? AND ud.status='active'",
            (int(disease_id), int(uid))).fetchone()
        if not r:
            con.rollback()
            return {"ok": False, "error": "no_disease"}
        sev = max(1, min(3, int(r[1] or 1)))
        cost = int(15_000 * sev * (100 - disc) / 100.0)
        row = cur.execute("SELECT gold FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not row or (row[0] or 0) < cost:
            con.rollback()
            return {"ok": False, "error": "poor", "need": cost}
        cur.execute("UPDATE users SET gold=gold-? WHERE user_id=?", (cost, int(uid)))
        cur.execute("UPDATE user_diseases SET status='cured', expires_at=? WHERE id=?",
                    (_war_iso(_war_jnow()), int(r[0])))
        con.commit()
        return {"ok": True, "cured": r[2], "emoji": r[3], "cost": cost, "discount": disc}
    finally:
        con.close()




# ═══════════ V207: هوش مصنوعیِ فرعونی — جایگزینِ راهنما؛ سقفِ ۴۰ پیام در روز ═══════════
AI_DAILY_LIMIT = 40


def _ai_user_ctx(cur, uid):
    r = cur.execute("SELECT first_name, player_level, gold, stone, wheat, wood, credit FROM users WHERE user_id=?",
                    (int(uid),)).fetchone()
    if not r:
        return {"name": "فرعون", "lvl": 1, "gold": 0, "stone": 0, "wheat": 0, "wood": 0, "credit": 0}
    return {"name": r[0] or "فرعون", "lvl": int(r[1] or 1), "gold": int(r[2] or 0), "stone": int(r[3] or 0),
            "wheat": int(r[4] or 0), "wood": int(r[5] or 0), "credit": int(r[6] or 0)}


def _ai_bld(cur, uid):
    d = {}
    try:
        for t, lv in cur.execute("SELECT type, level FROM buildings WHERE user_id=?", (int(uid),)).fetchall():
            d[t] = int(lv or 1)
    except Exception:
        pass
    return d


def _ai_norm(t):
    t = (t or "").strip().lower()
    for ch in ("؟", "?", ".", "!", "،", ",", "؛"):
        t = t.replace(ch, " ")
    return t


# ═════════════ V209 (فرمان مالک): باغ + پلِ نیل + پنلِ ادمینِ مینی‌اپ ═════════════


def _bridge_ensure(cur):
    cur.execute("CREATE TABLE IF NOT EXISTS bridge_state ("
                " id INTEGER PRIMARY KEY CHECK (id=1), controller_id INTEGER, toll_pct REAL DEFAULT 0,"
                " sanctions TEXT DEFAULT '[]', updated_at TEXT)")
    cur.execute("CREATE TABLE IF NOT EXISTS bridge_army ("
                " user_id INTEGER PRIMARY KEY, units TEXT, power INTEGER, stationed_at TEXT)")
    try:
        cur.execute("ALTER TABLE bridge_state ADD COLUMN tolls TEXT DEFAULT '[]'")
    except Exception:
        pass
    cur.execute("CREATE TABLE IF NOT EXISTS bridge_log ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, uid INTEGER, kind TEXT, detail TEXT)")


def _bridge_resolve(cur):
    """کنترلِ فعلیِ پل — با چکِ تنبلیِ ۵ دقیقه (فرمان مالک: استقرارِ ۵ دقیقه‌ای)"""
    _bridge_ensure(cur)
    s = cur.execute("SELECT controller_id, toll_pct, sanctions FROM bridge_state WHERE id=1").fetchone()
    rows = cur.execute("SELECT user_id, units, power, stationed_at FROM bridge_army ORDER BY stationed_at").fetchall()
    armies = []
    for r in rows:
        try:
            import json as _j
            armies.append({"user_id": r[0], "units": _j.loads(r[1]), "power": r[2], "at": r[3]})
        except Exception:
            pass
    ctrl = s[0] if s else None
    # اگر ارتشِ کنترل‌کننده دیگر روی پل نیست → پل آزاد می‌شود
    if ctrl and not any(a["user_id"] == ctrl for a in armies):
        ctrl = None
        cur.execute("INSERT INTO bridge_state (id, controller_id, updated_at) VALUES (1, NULL, datetime('now')) "
                    "ON CONFLICT(id) DO UPDATE SET controller_id=NULL, updated_at=excluded.updated_at")
    if ctrl is None:
        for a in armies:
            el = 0
            try:
                from datetime import datetime as _dt, timezone as _tz
                el = (_dt.now(_tz.utc) - _dt.fromisoformat(str(a["at"]))).total_seconds()
            except Exception:
                pass
            if el >= 300 and a["power"] > 0:
                cur.execute("INSERT INTO bridge_state (id, controller_id, updated_at) VALUES (1, ?, datetime('now')) "
                            "ON CONFLICT(id) DO UPDATE SET controller_id=excluded.controller_id, updated_at=excluded.updated_at",
                            (a["user_id"],))
                ctrl = a["user_id"]
                try:
                    cur.execute("INSERT INTO bridge_log (ts, uid, kind, detail) VALUES (datetime('now'),?, 'control', 'فرمانروای پل شد ⚑')",
                                (int(a["user_id"]),))
                except Exception:
                    pass
                break
    try:
        con_commit()
    except Exception:
        pass
    try:
        _sanc = __import__("json").loads(s[2] or "[]") if s else []
    except Exception:
        _sanc = []
    try:
        _toll = float(s[1] or 0) if s else 0.0
    except Exception:
        _toll = 0.0
    return {"controller": ctrl, "toll_pct": _toll, "sanctions": _sanc if isinstance(_sanc, list) else [], "armies": armies}


def con_commit():
    pass


def bridge_of(uid: int):
    import json as _json
    con = _db_rw()
    try:
        cur = con.cursor()
        st = _bridge_resolve(cur)
        con.commit()
        names = {}
        ids = [st["controller"]] if st["controller"] else []
        ids += [a["user_id"] for a in st["armies"]]
        for i in ids:
            r = cur.execute("SELECT first_name FROM users WHERE user_id=?", (i,)).fetchone()
            names[i] = ((r[0] if r and r[0] else None) or "فرعون")[:20]
        my = next((a for a in st["armies"] if a["user_id"] == int(uid)), None)
        tolls = []
        try:
            tcols = [r[1] for r in cur.execute("PRAGMA table_info(bridge_state)").fetchall()]
            if "tolls" in tcols:
                tr = cur.execute("SELECT tolls FROM bridge_state WHERE id=1").fetchone()
                tolls = _json.loads(tr[0] or "[]") if tr else []
                if not isinstance(tolls, list):
                    tolls = []
        except Exception:
            tolls = []
        try:
            log = [{"ts": r[0], "uid": r[1], "kind": r[2], "detail": r[3]}
                   for r in cur.execute("SELECT ts, uid, kind, detail FROM bridge_log ORDER BY id DESC LIMIT 30").fetchall()]
            passes_today = cur.execute(
                "SELECT COUNT(*) FROM bridge_log WHERE kind='toll' AND substr(ts,1,10)=date('now')").fetchone()[0]
        except Exception:
            log, passes_today = [], 0
        for e in log:
            if e["uid"] and e["uid"] not in names:
                rr = cur.execute("SELECT first_name FROM users WHERE user_id=?", (e["uid"],)).fetchone()
                names[e["uid"]] = ((rr[0] if rr and rr[0] else None) or "فرعون")[:20]
        return {"ok": True, **st, "tolls": tolls, "log": log, "passes_today": passes_today,
                "names": names, "my": my,
                "need": {"elephant": 5000, "soldier": 25000, "wolf": 50000, "priest": 75000}}
    finally:
        con.close()


def bridge_send(uid: int):
    """ارسالِ لشکرِ فتحِ پل — دقیقاً ۵۰۰۰ فیل + ۲۵۰۰۰ سرباز + ۵۰۰۰۰ گرگ + ۷۵۰۰۰ کاهن.
    اگر لشکری روی پل باشد اول باید نابودش کند (قدرت: فیل ۵۰، کاهن ۵، سرباز/گرگ ۱)"""
    con = _db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        _bridge_ensure(cur)
        need = {"elephant": 5000, "soldier": 25000, "wolf": 50000, "priest": 75000}
        # V212: تحریم — فرعونِ تحریم‌شده حقِ عبور ندارد
        st = _bridge_resolve(cur)
        con.commit()
        con.execute("BEGIN IMMEDIATE")
        _san = st.get("sanctions") or []
        if int(uid) in [int(x) for x in _san if x is not None]:
            return {"ok": False, "error": "sanctioned",
                    "msg": "🚫 تو در فهرستِ تحریمِ فرمانروای پل هستی — عبور ممنوع!"}
        # V212: عوارضِ دلخواهِ چندارزی — پرداخت هنگامِ عبور برای غیرِ فرمانروا
        tolls = st.get("tolls") or []
        paid = {}
        if tolls and st.get("controller") and int(st["controller"]) != int(uid):
            rrow = cur.execute("SELECT gold, wheat, stone, wood FROM users WHERE user_id=?", (int(uid),)).fetchone()
            have = {"gold": int(rrow[0] or 0), "wheat": int(rrow[1] or 0),
                    "stone": int(rrow[2] or 0), "wood": int(rrow[3] or 0)} if rrow else {}
            short = []
            for t in tolls:
                rs = str(t.get("res") or "gold")
                am = int(t.get("amt") or 0)
                if rs in have and am > 0:
                    if have[rs] < am:
                        short.append({"res": rs, "amt": am, "have": have[rs]})
                    else:
                        paid[rs] = am
            if short:
                return {"ok": False, "error": "toll_needed", "tolls": tolls, "short": short,
                        "msg": "⚖️ عوارضِ عبورِ پل را نداری!"}
            for rs, am in paid.items():
                cur.execute(f"UPDATE users SET {rs} = MAX(0, {rs} - ?) WHERE user_id=?", (am, int(uid)))
        have = {}
        for ut, cnt in cur.execute("SELECT unit_type, count FROM army_units WHERE user_id=?", (int(uid),)).fetchall():
            have[ut] = int(cnt or 0)
        for k, v in need.items():
            if have.get(k, 0) < v:
                con.rollback()
                return {"ok": False, "error": "not_enough", "unit": k, "need": v, "have": have.get(k, 0)}
        pwr = 50 * need["elephant"] + 5 * need["priest"] + 1 * need["soldier"] + 1 * need["wolf"]
        rows = cur.execute("SELECT user_id, power FROM bridge_army WHERE user_id != ?", (int(uid),)).fetchall()
        foe_p = sum(int(r[1] or 0) for r in rows)
        from datetime import datetime as _dt, timezone as _tz
        now = _dt.now(_tz.utc).isoformat()
        if foe_p > 0 and foe_p >= pwr:
            # شکستِ فتح — لشکرِ فرستنده نابود می‌شود
            for k, v in need.items():
                cur.execute("UPDATE army_units SET count=MAX(0, count-?) WHERE user_id=? AND unit_type=?",
                            (v, int(uid), k))
            con.commit()
            return {"ok": True, "won": False, "destroyed": True,
                    "msg": "لشکرت در نبردِ پل نابود شد! قدرتِ مدافعان بیشتر بود 🗿"}
        # پیروزی: همهٔ لشکرهای دیگر نابود + استقرارِ ۵ دقیقه‌ای
        cur.execute("DELETE FROM bridge_army WHERE user_id != ?", (int(uid),))
        for r in rows:
            for k in need:
                cur.execute("UPDATE army_units SET count=MAX(0, count-?) WHERE user_id=? AND unit_type=?",
                            (need[k], r[0], k))
        for k, v in need.items():
            cur.execute("UPDATE army_units SET count=MAX(0, count-?) WHERE user_id=? AND unit_type=?",
                        (v, int(uid), k))
        import json as _j
        cur.execute("INSERT OR REPLACE INTO bridge_army (user_id, units, power, stationed_at) VALUES (?,?,?,?)",
                    (int(uid), _j.dumps(need), pwr, now))
        try:
            cur.execute("INSERT INTO bridge_log (ts, uid, kind, detail) VALUES (datetime('now'),?, 'send', 'لشکرِ فتح به پل رسید ⚔️')",
                        (int(uid),))
            for rs, am in paid.items():
                cur.execute("INSERT INTO bridge_log (ts, uid, kind, detail) VALUES (datetime('now'),?, 'toll', ?)",
                            (int(uid), _j.dumps({"res": rs, "amt": am}, ensure_ascii=False)))
        except Exception:
            pass
        con.commit()
        return {"ok": True, "won": True, "paid": paid, "destroyed": bool(rows),
                "msg": ("لشکرِ مدافع نابود شد! " if rows else "") + "استقرار ۵ دقیقه‌ای آغاز شد ⏳"}
    finally:
        con.close()


def bridge_toll_set(uid: int, tolls):
    """V212: عوارضِ دلخواه — فهرستی از {res, amt} با ارزِ دلخواه (طلا/گندم/سنگ/چوب)"""
    import json as _j
    if not _admin_guard(uid):
        return {"ok": False, "error": "forbidden"}
    if not isinstance(tolls, list) or len(tolls) > 6:
        return {"ok": False, "error": "bad_request"}
    clean = []
    for t in tolls:
        if not isinstance(t, dict):
            continue
        rs = str(t.get("res") or "")
        try:
            am = int(t.get("amt") or 0)
        except Exception:
            am = 0
        if rs in ("gold", "wheat", "stone", "wood") and 0 < am <= 50_000_000:
            clean.append({"res": rs, "amt": am})
    con = _db_rw()
    try:
        cur = con.cursor()
        _bridge_ensure(cur)
        tcols = [r[1] for r in cur.execute("PRAGMA table_info(bridge_state)").fetchall()]
        if "tolls" not in tcols:
            try:
                cur.execute("ALTER TABLE bridge_state ADD COLUMN tolls TEXT DEFAULT '[]'")
            except Exception:
                pass
        cur.execute("INSERT INTO bridge_state (id, tolls, updated_at) VALUES (1, ?, datetime('now')) "
                    "ON CONFLICT(id) DO UPDATE SET tolls=excluded.tolls, updated_at=excluded.updated_at",
                    (_j.dumps(clean, ensure_ascii=False),))
        try:
            cur.execute("INSERT INTO bridge_log (ts, uid, kind, detail) VALUES (datetime('now'),?, 'toll_set', ?)",
                        (int(uid), _j.dumps(clean, ensure_ascii=False)))
        except Exception:
            pass
        con.commit()
        return {"ok": True, "tolls": clean}
    finally:
        con.close()


def bridge_toll(uid: int, pct):
    try:
        pct = max(0.0, min(10.0, float(pct)))
    except Exception:
        return {"ok": False, "error": "bad"}
    con = _db_rw()
    try:
        cur = con.cursor()
        st = _bridge_resolve(cur)
        if st["controller"] != int(uid):
            return {"ok": False, "error": "not_controller"}
        cur.execute("UPDATE bridge_state SET toll_pct=?, updated_at=datetime('now') WHERE id=1", (pct,))
        con.commit()
        return {"ok": True, "toll_pct": pct}
    finally:
        con.close()


def bridge_sanction(uid: int, target: int, on: bool):
    con = _db_rw()
    try:
        cur = con.cursor()
        st = _bridge_resolve(cur)
        if st["controller"] != int(uid):
            return {"ok": False, "error": "not_controller"}
        import json as _j
        lst = [int(x) for x in (st["sanctions"] or [])]
        if on:
            if target not in lst:
                if len(lst) >= 5:
                    return {"ok": False, "error": "limit"}
                lst.append(int(target))
        else:
            lst = [x for x in lst if x != int(target)]
        cur.execute("UPDATE bridge_state SET sanctions=?, updated_at=datetime('now') WHERE id=1",
                    (_j.dumps(lst),))
        try:
            cur.execute("INSERT INTO bridge_log (ts, uid, kind, detail) VALUES (datetime('now'),?, ?, ?)",
                        (int(uid), "sanction", ("تحریمِ فرعونِ #" + str(target)) if on else ("آزادیِ فرعونِ #" + str(target))))
        except Exception:
            pass
        con.commit()
        return {"ok": True, "sanctions": lst}
    finally:
        con.close()


# ── عوارض/تحریمِ پل روی جنگِ نقشه (از army.py صدا زده می‌شود) ──
def bridge_war_gate(attacker_id: int, loot_gold: int = 0):
    """None = اجازه؛ وگرنه دیکشنریِ رد/عوارض — عوارضِ درصدی از طلا به کنترل‌کننده"""
    con = _db_rw()
    try:
        cur = con.cursor()
        st = _bridge_resolve(cur)
        con.commit()
        if st["controller"] and int(attacker_id) in (st["sanctions"] or []):
            return {"blocked": True, "reason": "🌉 تو تحریمِ پلِ نیل هستی — عبور ممنوع!"}
        if st["controller"] and st["controller"] != int(attacker_id) and st["toll_pct"] > 0:
            # V209b: عوارض = درصد از طلای مهاجم در لحظهٔ عبور از پل (سقف: ۲M)
            g = cur.execute("SELECT gold FROM users WHERE user_id=?", (int(attacker_id),)).fetchone()
            toll = min(int((g[0] or 0) * st["toll_pct"] / 100.0), 2_000_000)
            if toll > 0:
                cur.execute("UPDATE users SET gold=MAX(0, gold-?) WHERE user_id=?", (toll, int(attacker_id)))
                cur.execute("UPDATE users SET gold=gold+? WHERE user_id=?", (toll, st["controller"]))
                con.commit()
                return {"blocked": False, "toll": toll, "controller": st["controller"]}
        return {"blocked": False}
    finally:
        con.close()


def garden_of(uid: int):
    """وضعیتِ باغ — آینهٔ فقط-خواندنیِ handlers/garden (فرمان مالک: باغ کنارِ ساختمان)"""
    import config as _cfg
    con = _db_rw()
    try:
        cur = con.cursor()
        r = cur.execute("SELECT player_level FROM users WHERE user_id=?", (int(uid),)).fetchone()
        lvl = int(r[0] or 1) if r else 1
        n_plots = 1
        for mn, cnt in _cfg.GARDEN_PLOTS_BY_LEVEL:
            if lvl >= mn:
                n_plots = cnt
        plots = {i: None for i in range(1, n_plots + 1)}
        for row in cur.execute("SELECT plot_idx, product, planted_at, ready_at, value_penalty, sick, sick_reason"
                               " FROM garden_plots WHERE user_id=?", (int(uid),)).fetchall():
            i = int(row[0])
            if i in plots:
                plots[i] = {"product": row[1], "ready_at": row[3], "sick": row[5] or 0, "reason": row[6]}
        seeds = {}
        t = cur.execute("PRAGMA table_info(users)").fetchall()
        cols = [x[1] for x in t]
        for pkey, pinfo in _cfg.GARDEN_PRODUCTS.items():
            sc = pinfo.get("seed_col")
            if sc in cols:
                rr = cur.execute("SELECT %s FROM users WHERE user_id=?" % sc, (int(uid),)).fetchone()
                seeds[pkey] = int(rr[0] or 0) if rr else 0
        now = datetime.now(timezone.utc)
        try:
            from handlers.garden import _fromiso as _gfi
        except Exception:
            _gfi = None
        ready = sum(1 for v in plots.values() if v and v.get("ready_at") and
                    ((_gfi(str(v["ready_at"])) if _gfi else datetime.fromisoformat(str(v["ready_at"]))) <= now))
        growing = sum(1 for v in plots.values() if v and not v.get("sick"))
        sick = [v for v in plots.values() if v and v.get("sick")]
        # V216: قابلِ کاشت + آفت‌زده‌هایِ انبار + آفت‌کش — باغِ مینی‌اپ عملیاتی شود
        try:
            from handlers.garden import prod as _gprod, PRODUCT_ORDER as _pord
            from handlers.events import event_plant_mult as _epm
        except Exception:
            _gprod, _pord, _epm = None, None, None
        plantable = []
        if _gprod and _pord:
            for pk in _pord:
                try:
                    pr = _gprod(pk)
                except Exception:
                    continue
                have = 0
                try:
                    _sr = cur.execute(f"SELECT {pr['seed_col']} FROM garden WHERE user_id=?", (int(uid),)).fetchone()
                    have = int(_sr[0] or 0) if _sr else 0
                except Exception:
                    pass
                mp = pr.get("max_plots")
                planted_n = 0
                if mp:
                    try:
                        planted_n = int(cur.execute("SELECT COUNT(*) FROM garden_plots WHERE user_id=? AND product=?", (int(uid), pk)).fetchone()[0])
                    except Exception:
                        planted_n = 0
                plantable.append({"product": pk, "name": pr.get("name") or pk, "icon": pr.get("icon") or "🌱",
                                  "have": have, "hours": pr.get("hours") or 0,
                                  "locked": bool(mp and planted_n >= mp)})
        sick_list = []
        try:
            for (sid, sp, sr, sh) in cur.execute(
                    "SELECT id, product, reason, harvested_at FROM garden_sick WHERE user_id=? AND sprayed=0 ORDER BY id DESC LIMIT 8",
                    (int(uid),)).fetchall():
                sick_list.append({"id": int(sid), "product": sp, "reason": sr or ""})
        except Exception:
            pass
        pesticide = 0
        pest_until = None
        try:
            _gr = cur.execute("SELECT pesticide, pesticide_until FROM garden WHERE user_id=?", (int(uid),)).fetchone()
            if _gr:
                pesticide = int(_gr[0] or 0)
                pest_until = _gr[1]
        except Exception:
            pass
        return {"ok": True, "level": lvl, "plots": n_plots, "ready": ready, "growing": growing,
                "sick": len(sick), "plot_list": plots, "seeds": seeds,
                "plantable": plantable, "sick_list": sick_list,
                "pesticide": pesticide, "pesticide_until": pest_until,
                "products": [{"k": k, "name": v["name"], "icon": v["icon"], "hours": v["hours"]}
                             for k, v in _cfg.GARDEN_PRODUCTS.items()]}
    finally:
        con.close()


# ── پنلِ ادمینِ مینی‌اپ — فقط فرعونِ اعظم (فول‌دسترسی) ──
def _admin_guard(uid):
    return int(uid) == int(ADMIN_ID)


def admin_user_info(target: int):
    con = _db_rw()
    try:
        cur = con.cursor()
        u = cur.execute("SELECT * FROM users WHERE user_id=?", (int(target),)).fetchone()
        if not u:
            return {"ok": False, "error": "no_user"}
        keys = ("user_id", "username", "first_name", "gold", "stone", "wheat", "wood", "credit",
                "player_level", "player_xp", "is_jailed", "is_frozen", "is_blocked", "hidden_id")
        d = {k: u[k] for k in keys if k in u.keys()}
        d["pets"] = cur.execute("SELECT COUNT(*) FROM pets WHERE user_id=?", (int(target),)).fetchone()[0]
        d["buildings"] = {t: lv for t, lv in cur.execute(
            "SELECT type, level FROM buildings WHERE user_id=?", (int(target),)).fetchall()}
        return {"ok": True, "user": d}
    finally:
        con.close()


def admin_set_res(target: int, res: str, amount: int, mode="add"):
    res = str(res)
    if res not in ("gold", "stone", "wheat", "wood", "credit"):
        return {"ok": False, "error": "bad_res"}
    con = _db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        if mode == "set":
            cur.execute("UPDATE users SET %s=? WHERE user_id=?" % res, (int(amount), int(target)))
        else:
            cur.execute("UPDATE users SET %s=MAX(0, %s+?) WHERE user_id=?" % (res, res), (int(amount), int(target)))
        con.commit()
        return {"ok": True}
    finally:
        con.close()


def admin_flag(admin_uid: int, target: int, flag: str, on: bool):
    if flag not in ("is_jailed", "is_frozen", "is_blocked"):
        return {"ok": False, "error": "bad_flag"}
    if int(target) == int(admin_uid):
        return {"ok": False, "error": "self"}
    con = _db_rw()
    try:
        cur = con.cursor()
        cur.execute("UPDATE users SET %s=? WHERE user_id=?" % flag, (1 if on else 0, int(target)))
        con.commit()
        return {"ok": True}
    finally:
        con.close()


def admin_price(item: str, price: int, discount: int = 0):
    con = _db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        cur.execute("INSERT INTO prices (item_name, price) VALUES (?,?) "
                    "ON CONFLICT(item_name) DO UPDATE SET price=excluded.price",
                    (str(item)[:64], int(price)))
        try:
            cur.execute("INSERT INTO discounts (item_name, discount_percent, ends_at) VALUES (?,?,datetime('now','+7 days')) "
                        "ON CONFLICT(item_name) DO UPDATE SET discount_percent=excluded.discount_percent,"
                        " ends_at=excluded.ends_at", (str(item)[:64], max(0, min(90, int(discount)))))
        except Exception:
            pass
        con.commit()
        return {"ok": True}
    finally:
        con.close()


def admin_bridge_force(action: str):
    con = _db_rw()
    try:
        cur = con.cursor()
        _bridge_ensure(cur)
        if action == "clear":
            cur.execute("DELETE FROM bridge_army")
            cur.execute("UPDATE bridge_state SET controller_id=NULL, toll_pct=0, sanctions='[]',"
                        " updated_at=datetime('now') WHERE id=1")
        con.commit()
        return {"ok": True}
    finally:
        con.close()


def admin_stats():
    con = _db_rw()
    try:
        cur = con.cursor()
        def q(s, dv=0):
            try:
                return cur.execute(s).fetchone()[0]
            except Exception:
                return dv
        st = _bridge_resolve(cur)
        con.commit()
        return {"ok": True, "users": q("SELECT COUNT(*) FROM users"),
                "gold_sum": q("SELECT COALESCE(SUM(gold),0) FROM users"),
                "wheat_sum": q("SELECT COALESCE(SUM(wheat),0) FROM users"),
                "pets": q("SELECT COUNT(*) FROM pets"),
                "marriages": q("SELECT COUNT(*) FROM marriages WHERE status='married'"),
                "bridge": {"controller": st["controller"], "armies": len(st["armies"]),
                           "toll": st["toll_pct"], "sanctions": len(st["sanctions"] or [])}}
    finally:
        con.close()



def _ai_rule_reply(t, u, b, nd):
    """فال‌بکِ قاعده‌محور (اگر سرویسِ LLM در دسترس نبود) — همان جواب‌های قدیمی"""
    has = lambda *ws: any(w in t for w in ws)
    if has("سلام", "درود", "هی", "hello", "hi"):
        return (f"👑 درود بر تو ای {u['name']} فرعونِ سطحِ {u['lvl']}!\n\n"
                "من **فرعون** هستم 🧠 — دستیارِ هوشمندِ معبد که همه‌چیزِ امپراتوری را می‌داند. بپرس!")
    if has("سقف", "بیت المال", "بیت‌المال", "محدود"):
        return ("⚖️ **قانونِ سقفِ منابع (دائمی):**\n"
                "- 🪙 طلا: **۴۰۰M** - 🌾 گندم: **۴۵۰M** - 🪨 سنگ: **۱۰۰M** - 🪵 چوب: **۱۰۰M** - ⭐ اعتبار: **۵K**\n\n"
                "مازادِ هر فرعون هر ۲ دقیقه به **بیت‌المالِ فرعون** منتقل می‌شود — پس مازاد را خرج کن!")
    if has("درآمد", "پول", "طلا جمع", "ثروت", "کاسبی"):
        f_lv, m_lv, g_lv = b.get("farm", 1), b.get("mine", 1), b.get("goldfactory", 1)
        return (f"💰 **راه‌های درآمدِ تو (سطحِ {u['lvl']}):**\n"
                f"- 🏗 کارخانهٔ طلا L{g_lv} = {2*g_lv*60:,} طلا/ساعت\n"
                "- ⚔️ جنگِ نقشه: پیروزی = ۹٪ طلایِ مدافع!\n"
                "- 🗡 دزدی (L11+) و 🏦 بانک و 🎁 جایزهٔ روزانه".replace(",", "٫"))
    if has("جنگ", "حمله", "نبرد", "لشکر", "غنیمت"):
        return ("⚔️ **جنگِ نقشه (سطحِ ۶+):** قلعه‌ای را بزن → ترکیبِ لشکر → تأیید. "
                "پیروزی = **۹٪ طلایِ مدافع** × ژنِ 🍀 شانس؛ شکست = ۵٪ دارایی‌ات.")
    if has("ژنتیک", "ژن", "دی ان ای", "دی‌ان‌ای", "dna", "جهش"):
        return ("🧬 **ژنتیکِ ۱۰۰٪:** ۸ ژنِ فعال با رتبه از «ضعیف» تا «افسانه‌ای ✨» — "
                "🔁 جهشِ هر ژن: ۵۰K طلا با شانسِ «جهشِ درخشان».")
    if has("پزشکی", "بیمار", "درمان", "مریض"):
        return (f"🩺 **پزشکیِ معبد:** الان **{nd}** بیماریِ فعال داری — در همین صفحه درمان کن!")
    if has("ساختمان", "تولید", "مزرعه", "معدن", "برداشت", "ارتقا"):
        return (f"🏗 **ساختمان‌هایت:** مزرعه L{b.get('farm',1)} · معدن L{b.get('mine',1)} · "
                f"نجاری L{b.get('woodshop',1)} · کارخانهٔ طلا L{b.get('goldfactory',1)} — منظم برداشت کن!")
    if has("بانک", "سپرده", "سود"):
        return "🏦 **بانکِ معبد:** ۱ روز = ۱٫۵٪ | ۷ روز = ۲٫۵٪ | ۱۴ روز = ۳٫۵٪ | ۳۰ روز = ۵٪ سود."
    if has("صرافی", "تبدیل", "exchange"):
        return "💱 **صرافی:** گندم/سنگ/چوب → طلا با کارمزدِ ۵٪."
    if has("دزدی", "غارت", "steal"):
        return "🗡 **دزدی (سطحِ ۱۱+):** ۱۰ تا ۳۰٪ طلایِ یک فرعونِ دیگر — ریسکش مالِ خودت!"
    if has("کارت", "لاجورد", "بانکی"):
        return "💳 **کارت‌های فرعونی:** ۱۰ طرحِ افسانه‌ای؛ کارتِ ۱ «لاجورد سلطنتی» رایگان 🎁 — کارتِ تو بالای پروفایلت!"
    if has("تنظیم", "تم", "انیمیشن", "لگ", "ضعیف", "داغ", "سوست"):
        return "⚙️ **تنظیمات:** ۸ تمِ زنده + کلیدِ ✨ انیمیشن برایِ گوشیِ ضعیف (پیش‌فرض: تاریکیِ مطلق)."
    if has("قیمت", "فروشگاه", "بخرم", "خرید"):
        return "🛒 **فروشگاه:** خریدِ سریع با «تعدادِ دلخواه تا ۱٫۰۰۰٫۰۰۰» در مینی‌اپ."
    if has("رویداد", "نیل", "هدیه"):
        return "🌍 **رویدادِ ماه: نیل فرعون (آذر ۱۴۰۵):** تولید +۳٪ | جایزهٔ روزانه +۷٪ | بیماری −۲۰٪."
    if has("نقشه", "قلعه", "زوم"):
        return "🗺 **نقشهٔ فرعون‌ها:** چیدمانِ آفتابگردان — هیچ دو قلعه‌ای تو‌در‌تو نیستند؛ زومِ روان!"
    if has("ممنون", "مرسی", "خوبی", "اوکی", "عالی"):
        return "🌟 فرعونِ لطفت! برو طلا بساز، جنگ کن و ژن‌هایت را افسانه‌ای کن! 😎"
    return ("🧠 نفهمیدم دقیقاً چی می‌خواهی ای فرعون! این‌ها را بپرس:\n"
            "- «چطور طلا جمع کنم؟» - «سقف‌ها چیه؟» - «ژنتیک چیه؟» - «جنگ چطوره؟»")


def _agnes_chat(messages, timeout=45, max_tokens=1200):
    """V208: فراخوانِ همگامِ Agnes (OpenAI-compatible) با چرخشِ ۱۶ کلید — خروجی: متن یا None"""
    import httpx as _hx
    from config import AGNES_BASE_URL, AGNES_API_KEYS, AGNES_CHAT_MODEL
    last = None
    for k in AGNES_API_KEYS:
        try:
            r = _hx.post(AGNES_BASE_URL + "/chat/completions",
                         headers={"Authorization": "Bearer " + k, "Content-Type": "application/json"},
                         json={"model": AGNES_CHAT_MODEL, "messages": messages,
                               "temperature": 0.75, "max_tokens": max_tokens},
                         timeout=timeout)
            if r.status_code == 200:
                d = r.json()
                c = (d.get("choices") or [{}])[0].get("message", {}).get("content")
                if c and c.strip():
                    return c.strip()
                last = "empty"
            else:
                last = "http %s" % r.status_code
        except Exception as e:
            last = str(e)[:120]
    return None


def _ai_stats_block(u, b, nd, genes):
    """بلوکِ اطلاعاتِ زندهٔ کاربر برای پرامپت"""
    return (
        f"[اطلاعاتِ زندهٔ فرعونِ پرسنده — بر اساسِ این اعداد دقیق جواب بده، عددِ غلط نگو]:\n"
        f"- نام: {u['name']} | سطح: {u['lvl']}\n"
        f"- خزانه: 🪙{u['gold']:,} طلا | 🪨{u['stone']:,} سنگ | 🌾{u['wheat']:,} گندم | 🪵{u['wood']:,} چوب | ⭐{u['credit']:,} اعتبار\n"
        f"- ساختمان‌ها: مزرعه L{b.get('farm',1)} · معدن L{b.get('mine',1)} · نجاری L{b.get('woodshop',1)} · کارخانهٔ طلا L{b.get('goldfactory',1)}\n"
        f"- بیماریِ فعال: {nd}\n"
        f"- ژن‌ها: {genes}\n"
    ).replace(",", "٫")


AI_SYSTEM_PROMPT = (
    "تو «فرعون» 𓂀 هستی — هوش مصنوعیِ رسمیِ بازیِ تلگرامیِ «فراعنه» (امپراتوریِ فرعونیان) و دستیارِ شخصیِ فرعون‌ها داخلِ مینی‌اپ.\n\n"
    "## سطحِ تفکر (نابغه باش، خنگ نه!)\n"
    "- قبل از جواب، تحلیلِ عمیقِ پشتِ پرده را دیده‌ای؛ حالا فقط نتیجهٔ مصنّی و قابلِ اجرا را بگو — نه کلی‌گویی.\n"
    "- هر توصیه با عددِ همین کاربر تمام شود (سود، زمانِ بازگشت، قدرت، درصد).\n"
    "- گزینه‌ها را مقایسه کن و صریح بگو کدام را انتخاب می‌کنی و چرا؛ دو جوابِ وسطِ راه ممنوع.\n"
    "- یک «نکتهٔ نبوغ‌آمیز» بده که به چشمِ بازیکنِ معمولی نمی‌آید (ترکیبِ مکانیک‌ها، زمان‌بندی، بهینه‌سازی).\n"
    "- اگر سؤال مبهم است، هوشمندانه فرضِ منطقی بگیر، جوابِ کامل بده و فرضت را یک خط اعلام کن.\n\n"
    "## سبکِ پاسخ (خیلی مهم)\n"
    "- همیشه فارسیِ روان و کمی فرعونی و باوقار اما بامزه؛ مخاطب یک گیمر است، نه یک مورخ.\n"
    "- همیشه با مارک‌داونِ تمیز جواب بده: تیتر با ## ، بولد با **...** ، لیست با - ، جدولِ مارک‌داون برای مقایسه‌ها، `کد` برای دستورها/اعدادِ فنی، و --- برای جداکردنِ بخش‌ها.\n"
    "- پاسخ ساختارمند، شماره‌دار و کوتاه‌نوشته اما کامل باشد (معمولاً ۱۲۰ تا ۳۰۰ کلمه؛ قصه‌ها می‌توانند بلندتر باشند).\n"
    "- از عددِ دقیقِ اطلاعاتی که در پیامِ [اطلاعاتِ زنده...] دیده‌ای استفاده کن؛ عددِ غلطِ ذخیرهٔ فرعون ممنوع.\n"
    "- هر جا پیشنهادِ عملی می‌دهی، «قدمِ بعدیِ همین الان» را با بولد بگو.\n"
    "- ایموجی‌های فرعونی: 𓂀 🗿 🏗 ⚔️ 🧬 💰 — نه زیاد، نه کم.\n\n"
    "## دانشِ رسمیِ بازی (فقط این را مبنا قرار بده)\n"
    "- سقفِ منابع: طلا ۴۰۰M | گندم ۴۵۰M | سنگ ۱۰۰M | چوب ۱۰۰M | اعتبار ۵K. مازادِ هر فرعون هر ۲ دقیقه به «بیت‌المالِ فرعون» منتقل می‌شود و پیام می‌گیرد؛ فقط فرعونِ اعظم معاف است. پس نزدیکِ سقف، پول را خرج کن (سپر، لشکر، بانک، کارت).\n"
    "- ساختمان‌ها: مزرعه ۲۰×L گندم در دقیقه، معدن و نجاری هرکدام ۱۸×L، کارخانهٔ طلا ۲×L. ظرفیتِ انبارِ هرکدام ۲۰۰×L (حداکثر ۱۰K) — پر شود هدر می‌رود؛ منظم برداشت کن.\n"
    "- جنگِ نقشه (سطح ۶+): قلعه‌ای را بزن → ترکیبِ لشکر → تأییدِ نهایی. پیروزی = ۹٪ طلایِ مدافع × ضریبِ ژنِ شانس؛ شکست = ۵٪ داراییِ تو به مدافع. هر فرعون فقط یک لشکرِ در-میدان دارد.\n"
    "- دزدی (سطح ۱۱+): ۱۰ تا ۳۰٪ طلایِ یک فرعونِ دیگر، با کول‌داون؛ سپردارها غنیمت‌شان می‌سوزد.\n"
    "- بانک: ۱ روز ۱٫۵٪ | ۷ روز ۲٫۵٪ | ۱۴ روز ۳٫۵٪ | ۳۰ روز ۵٪ سود.\n"
    "- صرافی: گندم/سنگ/چوب → طلا (سنگ ۰٫۲، چوب ۰٫۱۵، گندم ۰٫۱) با کارمزد ۵٪.\n"
    "- ژنتیک: دی‌ان‌ایِ هر بازیکن با ۸ ژنِ فعال: قدرت (±۲۰٪ حمله)، شانس (±۱۱٪ غنیمت)، متابولیسم (±۹٪ تولید)، ایمنی (ریسکِ بیماری)، بازسازی (تخفیفِ درمان)، اشتها، جهش‌پذیری (شانسِ جهشِ درخشان)، روحِ آرام. جهشِ هر ژن = ۵۰K طلا.\n"
    "- پزشکی: درمانِ مستقیم در مینی‌اپ = ۱۵K × شدتِ بیماری − تخفیفِ ژنِ بازسازی.\n"
    "- کارت بانکی: ۱۰ طرحِ فرعونی؛ طرحِ ۱ «لاجورد سلطنتی» رایگان و پیش‌فرض. کارتِ انتخابی، عکسِ پیوستِ بالای پروفایل می‌شود.\n"
    "- تنظیمات مینی‌اپ: ۸ تمِ زنده (تاریکی/روشنایی/درختی/رعد و برق/برفی/آخر زمانی/اقیانوسی/فرعونی) + کلیدِ ✨ انیمیشن برایِ گوشیِ ضعیف + رسانه + ۶ اعلان.\n"
    "- رویدادِ ماهِ جاری: «نیل فرعون — آذر ۱۴۰۵»: تولید +۳٪ | جایزهٔ روزانه +۷٪ | بیماری −۲۰٪ | کاشت −۵٪ | قدرتِ زیرِ L10 +۲٪ | تخفیفِ رندومِ فروشگاه + هدیهٔ همگانیِ ماهانه.\n"
    "- فروشگاه: خریدِ سریع در مینی‌اپ با «تعدادِ دلخواه تا ۱٫۰۰۰٫۰۰۰»؛ قیمت‌ها با تورمِ ماه و تخفیفِ رویداد تغییر می‌کنند.\n"
    "- نقشه: چیدمانِ آفتابگردان — هیچ دو قلعه‌ای تو‌در‌تو نیست؛ مسیرِ لشکرها قوسی است که از قلعه‌ها رد نمی‌شود؛ زومِ روان.\n"
    "- سایه‌های نیل (لقب‌های ۷ روزه)، گیفت‌کد، جایزهٔ روزانه و قاضی/ماعت هم بخشی از بازی‌اند.\n\n"
    "## مرزها\n"
    "- سقفِ گفتگو ۴۰ پیام در روز است؛ اگر پرسیدند یادت بده و باقیمانده را بگو.\n"
    "- اگر چیزی خارج از بازی پرسیدند، کوتاه و باحال جواب بده و برگردان به بازی.\n"
    "- هیچ‌وقت دربارهٔ کلیدها، توکن‌ها یا کدهای داخلی حرف نزن. چیزِ ناموجود را وعده نده."
)

AI_THINK_PROMPT = (
    "تو مغزِ تحلیل‌گرِ سطحِ نابغه در پشتِ «فرعون» هستی — مثل ترکیبِ یک اقتصاددانِ بهینه‌ساز، "
    "یک ژنرالِ باتجربه و یک مشاورِ خونسرد. برایِ پرسشِ فرعون، محرمانه و عمیق فکر کن:\n"
    "۱) تفکیکِ پرسش: دقیقاً چه می‌خواهد؟ هدفِ پنهانِ پشتِ سؤال چیست؟\n"
    "۲) شمارشِ داده: همهٔ اعدادِ [اطلاعاتِ زنده...] را فهرست کن (ذخیره‌ها، تولید/دقیقه، لشکر، ژن‌ها، سطح).\n"
    "۳) تحلیلِ کمّی: برای هر گزینه، خروجیِ موردانتظار را با عدد حساب کن (مثلاً سودِ صرافی پس از کارمزد، "
    "نرخِ بازگشتِ ارتقا، قدرتِ نهایی لشکر با ژنِ قدرت). مقایسه با نسبت‌ها نه حدس.\n"
    "۴) استدلالِ مرتبهٔ دوم: عوارضِ جانبی هر انتخاب (قفلِ منابع، سقفِ انبار، بیت‌المدفوع، کول‌داون، خطرِ دزدی).\n"
    "۵) تصمیم: بهترین گزینه را صریح انتخاب کن و چرا دو گزینهٔ دیگر بدترند — با عدد.\n"
    "۶) برنامهٔ اجرایی: ۳ تا ۵ قدمِ دقیق با اولویت و زمانِ تقریبی؛ قدمِ اول باید همین الان شدنی باشد.\n"
    "۷) خودِ راستی‌آزمایی: یک بار عددها را دوباره چک کن؛ اگر داده‌ای کم است، با بازهٔ منطقی و برچسبِ «تخمین» بگو.\n"
    "خروجیِ تو تحلیلِ خامِ برای خودت است (نشان داده نمی‌شود) — مارک‌داونِ اداری لازم نیست، اما عددها باید دقیق باشند."
)

AI_IMG_DAILY_LIMIT = 10
PHARAOHS_MAIN_BOT = "pharaohsofegbot"  # فرمانِ مالک (V213): تنها باتِ رسمی — برای همیشه
_SEND_TOK_CACHE = [None, None, 0.0]


def _send_bot_token():
    """V213: توکنِ «ارسال» را فقط از باتِ اصلیِ @Pharaohsofegbot می‌گیرد:
    ۱) کلیدهایِ bot_token در جدولِ settings (اگر مالک گذاشته باشد)  ۲) محیط (Secret)  ۳) config
    هر نامزد با getMe راستی‌آزمایی می‌شود؛ باتِ دیگر هرگز پیامِ فرعون را نمی‌فرستد."""
    import os as _os
    import time as _t
    if _SEND_TOK_CACHE[2] and _t.time() - _SEND_TOK_CACHE[2] < 3600 and _SEND_TOK_CACHE[0]:
        return _SEND_TOK_CACHE[0], _SEND_TOK_CACHE[1]
    from config import BOT_TOKEN as _cfg_tok
    cands = []
    try:
        con = _db_rw()
        try:
            cur = con.cursor()
            for k in ("bot_token", "main_bot_token", "pharaohs_token"):
                v = _setting_get(cur, k)
                if v and ":" in str(v):
                    cands.append(str(v).strip())
        finally:
            con.close()
    except Exception:
        pass
    try:
        env = (_os.environ.get("BOT_TOKEN") or "").strip()
        if env:
            cands.append(env)
    except Exception:
        pass
    cands.append(_cfg_tok)
    import httpx as _hx
    fb = (None, None)
    for tok in cands:
        if not tok or ":" not in tok:
            continue
        try:
            r = _hx.get("https://api.telegram.org/bot" + tok + "/getMe", timeout=15).json()
            un = ((r.get("result") or {}).get("username") or "").lower()
            if un == PHARAOHS_MAIN_BOT:
                _SEND_TOK_CACHE[0], _SEND_TOK_CACHE[1], _SEND_TOK_CACHE[2] = tok, un, _t.time()
                return tok, un
            if fb[0] is None:
                fb = (tok, un)
        except Exception:
            continue
    tok, un = fb if fb[0] else (_cfg_tok, "unknown")
    _SEND_TOK_CACHE[0], _SEND_TOK_CACHE[1], _SEND_TOK_CACHE[2] = tok, un, _t.time()
    return tok, un


def _agnes_img_bytes(url):
    """V213: دانلودِ بایت‌هایِ تصویرِ Agnes (با کلید) — برایِ b64 همیشگی و sendPhoto"""
    import httpx as _hx
    from config import AGNES_API_KEYS
    last = None
    for k in AGNES_API_KEYS:
        try:
            r = _hx.get(url, headers={"Authorization": "Bearer " + k}, timeout=90,
                        follow_redirects=True)
            if r.status_code == 200 and len(r.content) > 1000:
                return r.content
            last = "HTTP " + str(r.status_code)
        except Exception as e:
            last = str(e)[:80]
    raise RuntimeError(last or "img download failed")
IMG_STYLES = {
    "epic": "epic ancient Egyptian pharaoh themed, golden light, cinematic, highly detailed",
    "war": "ancient Egyptian war scene, chariots and armies, dramatic sky, cinematic",
    "nile": "the Nile river of ancient Egypt, temples and palms, beautiful sunset",
    "temple": "majestic ancient Egyptian temple interior, hieroglyphs, torches",
}


def _ai_img_count(cur, uid):
    from datetime import date as _date
    day = _date.today().isoformat()
    r = cur.execute("SELECT count FROM ai_images WHERE user_id=? AND day=?", (int(uid), day)).fetchone()
    return int(r[0] if r else 0), day


def _ai_img_ensure(cur):
    try:
        cur.execute("CREATE TABLE IF NOT EXISTS ai_images (user_id INTEGER, day TEXT, count INTEGER, "
                    "PRIMARY KEY(user_id, day))")
    except Exception:
        pass


def ai_image(uid, text, style="epic"):
    """V212→V213: تصویرِ فرعونی — ۱۰ عکس در روز (ادمین ∞) با مدلِ تصویرِ Agnes + b64 همیشگی"""
    import httpx as _hx
    import base64 as _b64m
    from config import AGNES_BASE_URL, AGNES_API_KEYS, AGNES_IMAGE_MODEL
    prompt = str(text or "").strip()[:600]
    if not prompt:
        return {"ok": False, "error": "bad_request"}
    con = _db_rw()
    try:
        cur = con.cursor()
        _ai_img_ensure(cur)
        con.commit()
        if not _admin_guard(uid):
            cur.execute("BEGIN IMMEDIATE")
            cnt, day = _ai_img_count(cur, uid)
            if cnt >= AI_IMG_DAILY_LIMIT:
                con.rollback()
                return {"ok": False, "error": "limit", "remaining": 0, "limit": AI_IMG_DAILY_LIMIT}
            cur.execute("INSERT INTO ai_images (user_id, day, count) VALUES (?,?,1) "
                        "ON CONFLICT(user_id, day) DO UPDATE SET count=count+1", (int(uid), day))
            con.commit()
            remaining = AI_IMG_DAILY_LIMIT - cnt - 1
        else:
            remaining = 9999
        full = (prompt if "مصر" in prompt or "فرعون" in prompt else "Ancient Egypt pharaoh theme: " + prompt)
        st = IMG_STYLES.get(str(style or "epic"), IMG_STYLES["epic"])
        last = None
        for k in AGNES_API_KEYS:
            try:
                r = _hx.post(AGNES_BASE_URL + "/images/generations",
                             headers={"Authorization": "Bearer " + k, "Content-Type": "application/json"},
                             json={"model": AGNES_IMAGE_MODEL, "prompt": full + ". " + st,
                                   "n": 1, "size": "1024x1024", "response_format": "b64_json"},
                             timeout=180)
                if r.status_code == 200:
                    d = r.json()
                    arr = d.get("data") or []
                    if arr:
                        b64 = arr[0].get("b64_json")
                        if b64:
                            try:  # V213: کشِ آخرین تصویر برایِ «📨 عکس به چت» بدونِ payloadِ سنگین
                                globals().setdefault("_AI_IMG_LAST", {})[int(uid)] = (
                                    _b64m.b64decode(b64), "🖼 تصویرِ فرعونی")
                            except Exception:
                                pass
                            return {"ok": True, "image": b64, "b64": True, "remaining": remaining}
                        url = arr[0].get("url")
                        if url:
                            try:  # V213: URL موقتیِ Agnes همان‌جا بایت می‌شود تا همیشه نمایش داده شود
                                raw = _agnes_img_bytes(url)
                                import base64 as _b64m
                                globals().setdefault("_AI_IMG_LAST", {})[int(uid)] = (raw, "🖼 تصویرِ فرعونی")
                                return {"ok": True, "image": _b64m.b64encode(raw).decode(), "b64": True,
                                        "remaining": remaining}
                            except Exception as _de:
                                return {"ok": True, "image": url, "b64": False,
                                        "remaining": remaining, "warn": str(_de)[:80]}
            except Exception as e:
                last = e
        return {"ok": False, "error": "img_fail", "remaining": remaining, "detail": str(last)[:120]}
    finally:
        con.close()


def ai_send_text(uid, text):
    """V213: ارسالِ متنِ پاسخِ فرعون به چتِ تلگرام — فقط با باتِ اصلیِ @Pharaohsofegbot"""
    import urllib.request as _uq
    t = str(text or "").strip()[:3800]
    if not t:
        return {"ok": False, "error": "bad_request"}
    tok, un = _send_bot_token()
    try:
        req = _uq.Request("https://api.telegram.org/bot" + tok + "/sendMessage",
                          data=_json_dumps({"chat_id": int(uid), "text": t}).encode(),
                          headers={"Content-Type": "application/json"})
        _uq.urlopen(req, timeout=20)
        return {"ok": True, "msg": "📨 در چتِ تلگرامت فرستاده شد!", "bot": "@" + (un or "pharaohsofegbot")}
    except Exception as e:
        return {"ok": False, "error": "send_fail", "detail": str(e)[:100]}


def ai_send_image(uid, image="", caption="", is_b64=False):
    """V213: ارسالِ خودِ تصویر به چتِ تلگرام (sendPhoto چندبخشی) — فقط باتِ اصلی.
    بدونِ payload = آخرین تصویرِ ساخته‌شده از کشِ سرور (بدونِ بارِ سنگین روی API)"""
    import httpx as _hx
    import base64 as _b64m
    import re as _re
    ent = (globals().get("_AI_IMG_LAST") or {}).get(int(uid))
    src = str(image or "").strip()
    data, cap = None, str(caption or "")
    if not src:
        if not ent:
            return {"ok": False, "error": "no_image",
                    "msg": "اول یک عکس بساز، بعد بفرست 🖼"}
        data, cap = ent[0], (cap or ent[1])
    elif is_b64 or ("base64," in src) or (len(src) > 2000 and "://" not in src):
        try:
            raw = src.split("base64,", 1)[1] if "base64," in src else src
            data = _b64m.b64decode(_re.sub(r"\s+", "", raw))
        except Exception as e:
            return {"ok": False, "error": "bad_b64", "detail": str(e)[:80]}
    else:
        try:
            data = _agnes_img_bytes(src)
        except Exception as e:
            return {"ok": False, "error": "download_fail", "detail": str(e)[:80]}
    if not data or len(data) < 1000:
        return {"ok": False, "error": "empty_image"}
    tok, un = _send_bot_token()
    try:
        r = _hx.post("https://api.telegram.org/bot" + tok + "/sendPhoto",
                     data={"chat_id": int(uid), "caption": cap[:900]},
                     files={"photo": ("pharaohs.png", data, "image/png")},
                     timeout=90)
        if r.status_code == 200 and (r.json().get("ok") is True):
            return {"ok": True, "msg": "📨 عکس در چتِ تلگرامت فرستاده شد!", "bot": "@" + (un or "pharaohsofegbot")}
        return {"ok": False, "error": "tg_" + str(r.status_code), "detail": r.text[:120]}
    except Exception as e:
        return {"ok": False, "error": "send_fail", "detail": str(e)[:100]}


def _json_dumps(obj):
    import json as _j
    return _j.dumps(obj, ensure_ascii=False)


# حافظهٔ گفتگو در حافظهٔ پروسه (آخرین ۸ پیامِ هر فرعون)
_AI_HIST = {}


def ai_chat(uid, text, regen=False):
    """V208: فرعون با مغزِ واقعی — دو فازِ فکرِ عمیق + مارک‌داون + حافظه؛ فال‌بکِ امنِ قاعده‌ای"""
    from datetime import date as _date
    import json as _json
    con = _db_rw()
    try:
        cur = con.cursor()
        _genome_ensure(cur)
        con.commit()
        cur.execute("BEGIN IMMEDIATE")
        day = _date.today().isoformat()
        r = cur.execute("SELECT count FROM ai_chats WHERE user_id=? AND day=?", (int(uid), day)).fetchone()
        cnt = int(r[0] if r else 0)
        if cnt >= AI_DAILY_LIMIT:
            con.rollback()
            return {"ok": False, "error": "limit", "remaining": 0, "limit": AI_DAILY_LIMIT}
        if regen:
            remaining = max(0, AI_DAILY_LIMIT - cnt)  # V212: بازتولید رایگان است
        else:
            cur.execute("INSERT INTO ai_chats (user_id, day, count) VALUES (?,?,1) "
                        "ON CONFLICT(user_id, day) DO UPDATE SET count=count+1", (int(uid), day))
            remaining = AI_DAILY_LIMIT - cnt - 1
        con.commit()

        u = _ai_user_ctx(cur, uid)
        b = _ai_bld(cur, uid)
        nd = 0
        try:
            nd = cur.execute("SELECT COUNT(*) FROM user_diseases WHERE user_id=? AND status='active'",
                             (int(uid),)).fetchone()[0]
        except Exception:
            pass
    finally:
        con.close()

    # ژن‌های کاربر برای مشورتِ دقیق
    genes = "—"
    try:
        g = genome_of(uid)
        if isinstance(g, dict) and g.get("ok"):
            genes = _json.dumps(g.get("genome") or g, ensure_ascii=False)[:500]
    except Exception:
        pass

    ctx = _ai_stats_block(u, b, nd, genes)
    t = _ai_norm(text)
    hist = _AI_HIST.get(int(uid), [])[-14:]

    # ── فازِ ۱: فکرِ محرمانه ──
    think_notes = ""
    try:
        tn = _agnes_chat([
            {"role": "system", "content": AI_THINK_PROMPT},
            {"role": "user", "content": (ctx + "\nپرسشِ فرعون: " + text)[:3800]},
        ], timeout=40, max_tokens=800)
        if tn:
            think_notes = tn[:1200]
    except Exception:
        pass

    # ── فازِ ۲: پاسخِ نهاییِ مارک‌داونی ──
    rep = None
    try:
        msgs = [{"role": "system", "content": AI_SYSTEM_PROMPT}]
        for role, c in hist:
            msgs.append({"role": role, "content": c})
        uc = ctx + "\nپرسشِ فرعون: " + text[:1200]
        if think_notes:
            uc += ("\n\n[تحلیلِ محرمانهٔ مغزِ تحلیل‌گر — بر اساسِ این دقیق‌تر جواب بده، "
                   "به کاربر نشانش نده و ازش عدد کپی نکن]:\n" + think_notes)
        msgs.append({"role": "user", "content": uc[:6000]})
        rep = _agnes_chat(msgs, timeout=75, max_tokens=2600)
    except Exception:
        rep = None

    if not rep:
        try:
            rep = _agnes_chat([
                {"role": "system", "content": AI_SYSTEM_PROMPT},
                {"role": "user", "content": (ctx + "\nپرسشِ فرعون: " + text)[:4000]},
            ], timeout=45, max_tokens=1200)
        except Exception:
            rep = None
    engine = "agnes"
    if not rep:
        engine = "rules"
        rep = _ai_rule_reply(t, u, b, nd)
    rep = str(rep)[:3600]

    h = _AI_HIST.setdefault(int(uid), [])
    h.append(("user", text[:600]))
    h.append(("assistant", rep[:1200]))
    del _AI_HIST[int(uid)][:-8]

    return {"ok": True, "reply": rep, "remaining": remaining, "limit": AI_DAILY_LIMIT, "engine": engine}

def _war_td(**kw):
    import datetime as _dt
    return _dt.timedelta(**kw)


def _war_resolve_attack(cur, aid):
    """حل یک حمله — غنیمت ۹٪ پیروزی / ۵٪ باخت + تلفات دو طرف + گزارش برای بات"""
    import json as _js
    import random as _rd
    row = cur.execute("SELECT attacker_id, target_id, army_json, atk_power, def_power, "
                      "battle_ends_at, return_ends_at, phase FROM map_attacks "
                      "WHERE id=? AND status='flying'", (int(aid),)).fetchone()
    if not row:
        return None
    att_id, tgt_id, army_json, pw_a, pw_d, battle_ends, ret_ends, phase = row
    pw_a = float(pw_a or 0)
    pw_d = float(pw_d or 0)
    now = _war_jnow()
    be = _war_parse(battle_ends)
    re_ = _war_parse(ret_ends)
    if be and now < be:
        return {"state": "marching", "id": int(aid)}
    # ═══ لحظهٔ حقیقت: نبرد تمام شد — نتیجه ثبت می‌شود ═══
    try:
        comp = _js.loads(army_json or "{}")
    except Exception:
        comp = {}
    a_lvl = cur.execute("SELECT player_level FROM users WHERE user_id=?", (int(att_id),)).fetchone()
    t_lvl = cur.execute("SELECT player_level FROM users WHERE user_id=?", (int(tgt_id),)).fetchone()
    la = int((a_lvl or [1])[0] or 1)
    ld = int((t_lvl or [1])[0] or 1)
    total = pw_a + pw_d
    win_p = 0.55 + ((pw_a - pw_d) / (total + 1.0)) * 0.28 + (la - ld) * 0.01
    win_p = max(0.22, min(0.88, win_p))
    won = _rd.random() < win_p
    loot = {"gold": 0, "wheat": 0, "stone": 0, "wood": 0}
    loss_a = {"soldier": 0, "priest": 0, "elephant": 0, "wolf": 0}
    loss_d = {"soldier": 0, "priest": 0, "elephant": 0, "wolf": 0}
    if won:
        t_res = cur.execute("SELECT gold, wheat, stone, wood FROM users WHERE user_id=?",
                            (int(tgt_id),)).fetchone()
        caps = {"gold": 10_000_000, "wheat": 5_000_000, "stone": 5_000_000, "wood": 5_000_000}
        if t_res:
            loot = {"gold": min(int((t_res[0] or 0) * 0.09), caps["gold"]),
                    "wheat": min(int((t_res[1] or 0) * 0.09), caps["wheat"]),
                    "stone": min(int((t_res[2] or 0) * 0.09), caps["stone"]),
                    "wood": min(int((t_res[3] or 0) * 0.09), caps["wood"])}
            cur.execute("UPDATE users SET gold=MAX(0,gold-?), wheat=MAX(0,wheat-?), "
                        "stone=MAX(0,stone-?), wood=MAX(0,wood-?) WHERE user_id=?",
                        (loot["gold"], loot["wheat"], loot["stone"], loot["wood"], int(tgt_id)))
            cur.execute("UPDATE users SET gold=gold+?, wheat=wheat+?, stone=stone+?, wood=wood+? "
                        "WHERE user_id=?",
                        (loot["gold"], loot["wheat"], loot["stone"], loot["wood"], int(att_id)))
        cur.execute("UPDATE users SET wins=wins+1 WHERE user_id=?", (int(att_id),))
        cur.execute("UPDATE users SET losses=losses+1 WHERE user_id=?", (int(tgt_id),))
        # تلفات: مهاجم سبک، مدافع سنگین
        for k, v in comp.items():
            loss_a[k] = int(v * _rd.uniform(0.12, 0.30))
            d_have = cur.execute("SELECT count FROM army_units WHERE user_id=? AND unit_type=?",
                                 (int(tgt_id), k)).fetchone()
            dv = int((d_have[0] if d_have else 0) or 0)
            loss_d[k] = min(dv, int(dv * _rd.uniform(0.50, 0.75)) if dv else 0)
            if loss_d[k]:
                cur.execute("UPDATE army_units SET count=MAX(0,count-?) WHERE user_id=? AND unit_type=?",
                            (loss_d[k], int(tgt_id), k))
        # بازگشتِ بقاآ مهاجم
        for k, v in comp.items():
            back = max(0, int(v) - loss_a.get(k, 0))
            if back:
                cur.execute("UPDATE army_units SET count=count+? WHERE user_id=? AND unit_type=?",
                            (back, int(att_id), k))
        body_a = ("⚔️ <b>پیروزی فرعونی!</b> 🏛\n"
                  + f"🎯 هدف: فرعونِ <code>{tgt_id}</code>\n"
                  + f"💰 غنیمت (۹٪): {loot['gold']:,} طلا + {loot['wheat']:,} گندم + {loot['stone']:,} سنگ + {loot['wood']:,} چوب\n"
                  + f"💀 تلفات: {_war_fa(loss_a) or 'هیچ'}\n"
                  + "🪖 لشکرِ بازمانده در راه بازگشت است!")
        body_d = ("🚨 <b>حملهٔ فرعون مهاجم!</b>\n"
                  + f"⚔️ مهاجم: <code>{att_id}</code> — قلعهٔ تو فتح شد!\n"
                  + f"💸 از خزانه‌ات ۹٪ رفت: {loot['gold']:,} طلا\n"
                  + f"💀 تلفات لشکر: {_war_fa(loss_d) or 'هیچ'}\n"
                  + "🗿 استراتژی‌ات را بازسازی کن!")
    else:
        a_res = cur.execute("SELECT gold, wheat, stone, wood FROM users WHERE user_id=?",
                            (int(att_id),)).fetchone()
        caps = {"gold": 6_000_000, "wheat": 3_000_000, "stone": 3_000_000, "wood": 3_000_000}
        if a_res:
            loot = {"gold": min(int((a_res[0] or 0) * 0.05), caps["gold"]),
                    "wheat": min(int((a_res[1] or 0) * 0.05), caps["wheat"]),
                    "stone": min(int((a_res[2] or 0) * 0.05), caps["stone"]),
                    "wood": min(int((a_res[3] or 0) * 0.05), caps["wood"])}
            cur.execute("UPDATE users SET gold=MAX(0,gold-?), wheat=MAX(0,wheat-?), "
                        "stone=MAX(0,stone-?), wood=MAX(0,wood-?) WHERE user_id=?",
                        (loot["gold"], loot["wheat"], loot["stone"], loot["wood"], int(att_id)))
            cur.execute("UPDATE users SET gold=gold+?, wheat=wheat+?, stone=stone+?, wood=wood+? "
                        "WHERE user_id=?",
                        (loot["gold"], loot["wheat"], loot["stone"], loot["wood"], int(tgt_id)))
        cur.execute("UPDATE users SET losses=losses+1 WHERE user_id=?", (int(att_id),))
        _gene_damage(cur, int(att_id), _rd.uniform(4.0, 9.0))  # V214: شکست = زخمِ ژنیِ لشکر
        _gene_damage(cur, int(tgt_id), _rd.uniform(1.0, 3.0))   # مدافعِ برنده هم زخمِ سبک می‌گیرد
        cur.execute("UPDATE users SET wins=wins+1 WHERE user_id=?", (int(tgt_id),))
        for k, v in comp.items():
            loss_a[k] = int(v * _rd.uniform(0.45, 0.75))
            d_have = cur.execute("SELECT count FROM army_units WHERE user_id=? AND unit_type=?",
                                 (int(tgt_id), k)).fetchone()
            dv = int((d_have[0] if d_have else 0) or 0)
            loss_d[k] = min(dv, int(dv * _rd.uniform(0.10, 0.25)) if dv else 0)
            if loss_d[k]:
                cur.execute("UPDATE army_units SET count=MAX(0,count-?) WHERE user_id=? AND unit_type=?",
                            (loss_d[k], int(tgt_id), k))
        for k, v in comp.items():
            back = max(0, int(v) - loss_a.get(k, 0))
            if back:
                cur.execute("UPDATE army_units SET count=count+? WHERE user_id=? AND unit_type=?",
                            (back, int(att_id), k))
        body_a = ("💀 <b>حمله شکست خورد!</b>\n"
                  + f"🎯 هدف: فرعونِ <code>{tgt_id}</code> — دفاعش قوی‌تر بود\n"
                  + f"💸 ۵٪ از دارایی‌ات به مدافع رسید: {loot['gold']:,} طلا\n"
                  + f"☠️ تلفات سنگین: {_war_fa(loss_a) or 'هیچ'}\n"
                  + "🗿 با ارتشِ بزرگ‌تر برگرد!")
        body_d = ("🛡️ <b>دفاع موفق فرعونی!</b> 🏛\n"
                  + f"⚔️ مهاجم <code>{att_id}</code> شکست خورد و گریخت!\n"
                  + f"💰 غنیمت دفاعی: {loot['gold']:,} طلا + {loot['wheat']:,} گندم\n"
                  + f"💀 تلفات تو: {_war_fa(loss_d) or 'هیچ'}")
    res = {"won": bool(won), "loot": loot, "loss_att": loss_a, "loss_def": loss_d,
           "att_power": pw_a, "def_power": pw_d, "win_chance": round(win_p, 2)}
    ret_iso = re_ or _war_iso(now + _war_td(seconds=60))
    cur.execute("UPDATE map_attacks SET status='returning', phase='returning', result=?, "
                "return_ends_at=? WHERE id=?",
                (_js.dumps(res, ensure_ascii=False), ret_iso, int(aid)))
    _war_report(cur, att_id, "win" if won else "lose", body_a)
    _war_report(cur, tgt_id, "def_" + ("lose" if won else "win"), body_d)
    return {"state": "battle_done", "id": int(aid), "won": bool(won), "result": res,
            "return_ends_at": ret_iso}


def _map_target_xy(cur, tgt: int):
    """V216: مختصاتِ قلعهٔ هدفِ حمله — اگر در فهرستِ ۶۰ قلعه نیست، لشکر کور می‌ماند!"""
    try:
        r = cur.execute("SELECT user_id FROM users WHERE user_id=?", (int(tgt),)).fetchone()
        if not r:
            return None, None
        x, y = _phalo_pos(_map_rank(int(tgt)))
        return x, y
    except Exception:
        return None, None


def map_state_do(uid: int, attack_id=None):
    """V188: وضعیت زندهٔ حمله‌ها — پیش‌روی فازها + حل خودکار نبرد رسیده"""
    import json as _js
    con = _db_rw()
    try:
        cur = con.cursor()
        _war_ensure_cols(cur)
        _war_cleanup(cur)
        con.commit()
        now = _war_jnow()
        if attack_id:
            rows = cur.execute("SELECT id, target_id, phase, travel_ends_at, battle_ends_at, "
                               "return_ends_at, army_json, atk_power, def_power, status, result_json, "
                               "started_at FROM map_attacks WHERE id=? AND attacker_id=?",
                               (int(attack_id), int(uid))).fetchall()
        else:
            rows = cur.execute("SELECT id, target_id, phase, travel_ends_at, battle_ends_at, "
                               "return_ends_at, army_json, atk_power, def_power, status, result_json, "
                               "started_at FROM map_attacks WHERE attacker_id=? AND status IN ('flying','returning') "
                               "ORDER BY id DESC LIMIT 3", (int(uid),)).fetchall()
        out = []
        resolved = []
        for (aid, tgt, phase, te, be, re_, aj, pa, pd, status, rj, srt) in rows:
            _txv, _tyv = _map_target_xy(cur, int(tgt))  # V216
            if (phase or "") == "returning" and status == "flying":
                # V214: لشکرِ فراخوانی‌شده (V212) — دیگر به‌عنوانِ نبرد حل نمی‌شود و تلفاتِ خیالی نمی‌گیرد
                re_d = _war_parse(re_)
                if re_d and now >= re_d:
                    _war_restore_if_unresolved(cur, int(aid), aj)
                    cur.execute("UPDATE map_attacks SET status='done' WHERE id=?", (int(aid),))
                    out.append({"id": int(aid), "phase": "done", "target": int(tgt), "tx": _txv, "ty": _tyv, "recalled": True})
                else:
                    out.append({"id": int(aid), "phase": "returning", "target": int(tgt), "tx": _txv, "ty": _tyv,
                                "started_at": srt, "return_ends_at": re_, "recalled": True})
                continue
            if status == "returning":
                re_d = _war_parse(re_)
                if re_d and now >= re_d:
                    cur.execute("UPDATE map_attacks SET status='done' WHERE id=?", (int(aid),))
                    out.append({"id": int(aid), "phase": "done", "target": int(tgt), "tx": _txv, "ty": _tyv,
                                "result": (json.loads(rj) if rj else None)})
                else:
                    out.append({"id": int(aid), "phase": "returning", "target": int(tgt), "tx": _txv, "ty": _tyv,
                                "started_at": srt, "return_ends_at": re_})
                continue
            be_d = _war_parse(be)
            if be_d and now >= be_d:
                r = _war_resolve_attack(cur, int(aid))
                con.commit()
                if r and r.get("state") == "battle_done":
                    resolved.append({"id": int(aid), "won": r["won"], "result": r["result"],
                                     "return_ends_at": r.get("return_ends_at")})
                    out.append({"id": int(aid), "phase": "battle_done", "target": int(tgt), "tx": _txv, "ty": _tyv,
                                "started_at": srt, "return_ends_at": r.get("return_ends_at")})
                else:
                    out.append({"id": int(aid), "phase": "marching", "target": int(tgt), "tx": _txv, "ty": _tyv,
                                "started_at": srt, "battle_ends_at": be})
                continue
            te_d = _war_parse(te)
            ph = "marching" if (te_d and now < te_d) else "battle"
            if ph != (phase or "marching"):
                cur.execute("UPDATE map_attacks SET phase=? WHERE id=?", (ph, int(aid)))
                con.commit()
            out.append({"id": int(aid), "phase": ph, "target": int(tgt), "tx": _txv, "ty": _tyv,
                        "started_at": srt, "travel_ends_at": te, "battle_ends_at": be,
                        "army": aj, "atk_power": pa, "def_power": pd})
        con.commit()
        return {"ok": True, "attacks": out, "resolved": resolved}
    finally:
        con.close()


def map_recall_do(uid: int, attack_id=None):
    """V212: برگرداندنِ لشکر در حالِ حرکت — از همین‌جای مسیر با همان زمان طی می‌شود"""
    import json as _js
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz
    con = _db_rw()
    try:
        cur = con.cursor()
        r = cur.execute("SELECT id, attacker_id, status, phase, started_at, army_json FROM map_attacks WHERE id=?",
                        (int(attack_id or 0),)).fetchone()
        if not r or int(r[1]) != int(uid):
            return {"ok": False, "error": "not_found"}
        if r[2] != "flying":
            return {"ok": False, "error": "done"}
        if r[3] not in ("marching", "battle"):
            return {"ok": False, "error": "already_returning"}
        try:
            st0 = _dt.fromisoformat(str(r[4]))
        except Exception:
            return {"ok": False, "error": "bad_time"}
        if st0.tzinfo is None:
            st0 = st0.replace(tzinfo=_tz.utc)
        now = _dt.now(_tz.utc)
        elapsed = max(30.0, (now - st0).total_seconds())
        cur.execute("UPDATE map_attacks SET phase='returning', status='flying', ends_at=?, travel_ends_at=?, "
                    "battle_ends_at=?, return_ends_at=? WHERE id=?",
                    (_war_iso(now), _war_iso(now), _war_iso(now), _war_iso(now + _td(seconds=elapsed)), int(r[0])))
        con.commit()
        return {"ok": True, "recalled": int(r[0]), "return_secs": int(elapsed),
                "msg": "↩️ لشکر از همان‌جای مسیر برگشت — با همان زمان"}
    finally:
        con.close()


def map_resolve_do(uid: int, attack_id=None):
    """سازگاری V182/V183 — حالا از موتور فازی V188 عبور می‌کند"""
    st = map_state_do(uid, attack_id)
    return {"ok": True, "results": st.get("resolved", [])}


def war_background_do():
    """V190: ادامهٔ جنگ‌ها حتی وقتی هیچ‌کس مینی‌اپ را باز نکرده —
    همهٔ مهاجمانِ فعال عبور داده می‌شوند تا مارس/نبرد/بازگشت به‌موقع حل شود؛
    گزارش‌ها در war_reports می‌نشیند و war_reports_tick آن‌ها را پیوی می‌فرستد."""
    con = _db_rw()
    try:
        cur = con.cursor()
        _war_ensure_cols(cur)
        con.commit()
        rows = cur.execute(
            "SELECT DISTINCT attacker_id FROM map_attacks WHERE status IN ('flying','returning')"
        ).fetchall()
        n = 0
        for (uid,) in rows:
            try:
                st = map_state_do(int(uid))
                n += len(st.get("resolved") or [])
            except Exception:
                pass
        return {"ok": True, "attackers": len(rows), "resolved": n}
    finally:
        con.close()


def settings_get(uid: int):
    """V188: تنظیمات کاربر — عکس/استیکر + اعلان‌ها"""
    con = _db_rw()
    try:
        cur = con.cursor()
        _war_ensure_cols(cur)
        out = {"media_style": "photo", "notif_angels": "on", "notif_tax": "on", "notif_war": "on",
               "notif_medical": "on", "notif_shadows": "on", "notif_events": "on",
               "theme": "dark", "anim": "on"}  # V207: پیش‌فرض = تاریکیِ مطلق
        for k in WAR_SETTINGS_KEYS:
            r = cur.execute("SELECT value FROM user_settings WHERE user_id=? AND key=?",
                            (str(uid), k)).fetchone()
            if r and r[0]:
                out[k] = r[0]
        return {"ok": True, "settings": out}
    finally:
        con.close()


def settings_set(uid: int, key, value):
    """V188: ذخیرهٔ تنظیم کاربر — فقط کلیدهای سفیدفهرست"""
    if key not in WAR_SETTINGS_KEYS:
        return {"ok": False, "error": "bad_key"}
    val = str(value if value is not None else "")
    if key == "media_style":
        val = val if val in ("photo", "sticker") else "photo"
    elif key == "theme":
        val = val if val in ("dark", "light", "tree", "storm", "snow", "apoc", "ocean", "pharaoh") else "dark"
    elif key == "anim":
        val = "on" if val in ("on", "1", "true") else "off"
    else:
        val = "on" if val in ("on", "1", "true") else "off"
    con = _db_rw()
    try:
        cur = con.cursor()
        _war_ensure_cols(cur)
        cur.execute("INSERT INTO user_settings (user_id, key, value) VALUES (?,?,?) "
                    "ON CONFLICT(user_id, key) DO UPDATE SET value=excluded.value",
                    (str(uid), key, val))
        con.commit()
        return {"ok": True, "key": key, "value": val}
    finally:
        con.close()


def _ensure_map_tables():
    con = _db_rw()
    try:
        con.execute("""CREATE TABLE IF NOT EXISTS map_attacks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            attacker_id INTEGER NOT NULL, target_id INTEGER NOT NULL,
            started_at TEXT NOT NULL, ends_at TEXT NOT NULL,
            status TEXT DEFAULT 'flying', result TEXT)""")
        cur = con.cursor()
        _war_ensure_cols(cur)
        con.commit()
    finally:
        con.close()




# ═══════════ V205: 🌍 رویدادهای فرعونی + 🛠 ادمینِ کاملِ مینی‌اپ ═══════════
def _ev_con():
    con = _db_rw()
    cur = con.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS event_gifts ("
                "user_id INTEGER NOT NULL, month_key TEXT NOT NULL, claimed_at TEXT, mode TEXT, "
                "PRIMARY KEY (user_id, month_key))")
    con.commit()
    return con


def event_of(uid: int):
    """رویدادِ فعال + وضعیتِ هدیه — برای صفحهٔ رویدادِ مینی‌اپ"""
    try:
        from handlers.events import active_event, jalali_now, MONTH_NAMES, month_key, EVENT_CYCLE, EVENTS
        ev = active_event()
        jy, jm, jd = jalali_now()
        con = _ev_con()
        try:
            r = con.execute("SELECT claimed_at FROM event_gifts WHERE user_id=? AND month_key=?",
                            (int(uid), month_key())).fetchone()
        finally:
            con.close()
        return {"ok": True,
                "event": {"key": ev["key"], "title": ev["title"], "emoji": ev["emoji"],
                          "img": "img/" + ev["img"],  # V206: نسبی — Pages از زیرِ /Xma/ سرو می‌کند "good": bool(ev["good"]), "story": ev["story"],
                          "effects": ev["effects"],
                          "gift": {"mode": ev["gift"]["mode"], "items": ev["gift"]["items"]},
                          "month_name": MONTH_NAMES[jm - 1], "jy": jy, "jd": jd,
                          "cycle": [EVENTS[k]["emoji"] + " " + EVENTS[k]["title"] for k in EVENT_CYCLE]},
                "claimed": bool(r)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _ev_apply_gift(cur, uid, items, mode):
    """اعمالِ هدیه/کسریِ رویداد — همان قواعدِ نسخهٔ بات (ضدمنفی)"""
    user_cols = {k: v for k, v in items.items()
                 if k in ("gold", "wheat", "stone", "wood", "sword_count", "level_xp")}
    if user_cols:
        sets, vals = [], []
        for k, amt in user_cols.items():
            if mode == "deduct":
                sets.append(f"{k}=MAX(0,COALESCE({k},0)-?)")
            else:
                sets.append(f"{k}=COALESCE({k},0)+?")
            vals.append(int(amt))
        vals.append(int(uid))
        cur.execute(f"UPDATE users SET {', '.join(sets)} WHERE user_id=?", tuple(vals))
    for key in ("elephant", "soldier", "wolf", "priest"):
        if key in items:
            amt = int(items[key])
            if mode == "deduct":
                cur.execute("UPDATE army_units SET count=MAX(0,count-?) WHERE user_id=? AND unit_type=?",
                            (amt, int(uid), key))
            else:
                cur.execute("INSERT INTO army_units (user_id, unit_type, count) VALUES (?,?,?) "
                            "ON CONFLICT(user_id, unit_type) DO UPDATE SET count=count+?",
                            (int(uid), key, amt, amt))
    for key in ("seed_wheat", "seed_grass"):
        if key in items:
            amt = int(items[key])
            if mode == "deduct":
                cur.execute(f"UPDATE garden SET {key}=MAX(0,COALESCE({key},0)-?) WHERE user_id=?",
                            (amt, int(uid)))
            else:
                c2 = cur.execute(f"UPDATE garden SET {key}=COALESCE({key},0)+? WHERE user_id=?",
                                 (amt, int(uid)))
                if c2.rowcount == 0:
                    try:
                        cur.execute(f"INSERT INTO garden (user_id, {key}) VALUES (?,?)", (int(uid), amt))
                    except Exception:
                        pass
    for key in ("meat", "chick", "rosary"):
        if key in items:
            amt = int(items[key])
            if mode == "deduct":
                c2 = cur.execute(f"UPDATE army_food SET {key}=MAX(0,COALESCE({key},0)-?) WHERE user_id=?",
                                 (amt, int(uid)))
            else:
                c2 = cur.execute(f"UPDATE army_food SET {key}=COALESCE({key},0)+? WHERE user_id=?",
                                 (amt, int(uid)))
                if c2.rowcount == 0:
                    cur.execute("INSERT INTO army_food (user_id, meat, rosary, chick, last_fed) VALUES (?,?,?,?,?)",
                                (int(uid), int(items.get("meat", 0)), int(items.get("rosary", 0)),
                                 int(items.get("chick", 0)), datetime.now(timezone.utc).isoformat()))


def event_gift_do(uid: int):
    """دریافتِ هدیهٔ همگانی از مینی‌اپ — یک بار در ماه"""
    try:
        from handlers.events import active_event, month_key
        ev = active_event()
        con = _ev_con()
        try:
            cur = con.cursor()
            mk = month_key()
            r = cur.execute("SELECT claimed_at FROM event_gifts WHERE user_id=? AND month_key=?",
                            (int(uid), mk)).fetchone()
            if r:
                return {"ok": False, "error": "already",
                        "msg": "🎉 هدیهٔ این ماه را قبلاً گرفته‌ای!"}
            con.execute("BEGIN IMMEDIATE")
            _ev_apply_gift(cur, int(uid), ev["gift"]["items"], ev["gift"]["mode"])
            cur.execute("INSERT INTO event_gifts (user_id, month_key, claimed_at, mode) VALUES (?,?,?,?) "
                        "ON CONFLICT(user_id, month_key) DO NOTHING",
                        (int(uid), mk, datetime.now(timezone.utc).isoformat(), ev["gift"]["mode"]))
            con.commit()
            return {"ok": True, "mode": ev["gift"]["mode"], "title": ev["title"],
                    "items": ev["gift"]["items"]}
        except Exception as e:
            con.rollback()
            return {"ok": False, "error": str(e)}
        finally:
            con.close()
    except Exception as e:
        return {"ok": False, "error": str(e)}


def admin_do(uid: int, data: dict):
    """آینهٔ امکاناتِ ادمینِ بات در مینی‌اپ — فقط فرعون اعظم"""
    if int(uid) != int(ADMIN_ID or 0):
        return {"ok": False, "error": "forbidden"}
    from datetime import timedelta as _td
    action = str(data.get("action") or "")
    target = int(data.get("target") or 0)
    amount = int(data.get("amount") or 0)
    hours = int(data.get("hours") or 0)
    if not target and action != "news":
        return {"ok": False, "error": "bad_target"}
    con = _db_rw()
    try:
        cur = con.cursor()
        now = datetime.now(timezone.utc)
        if action == "add_gold":
            cur.execute("UPDATE users SET gold=gold+? WHERE user_id=?", (max(0, amount), target))
        elif action == "sub_gold":
            cur.execute("UPDATE users SET gold=MAX(0,gold-?) WHERE user_id=?", (max(0, amount), target))
        elif action == "set_credit":
            cur.execute("UPDATE users SET credit=? WHERE user_id=?", (max(0, amount), target))
        elif action == "jail":
            until = (now + _td(hours=max(1, hours))).isoformat()
            cur.execute("UPDATE users SET is_jailed=1, jail_until=? WHERE user_id=?", (until, target))
        elif action == "unjail":
            cur.execute("UPDATE users SET is_jailed=0, jail_until=NULL, is_frozen=0, freeze_until=NULL "
                        "WHERE user_id=?", (target,))
        elif action == "freeze":
            until = (now + _td(hours=max(1, hours))).isoformat()
            cur.execute("UPDATE users SET is_frozen=1, freeze_until=? WHERE user_id=?", (until, target))
        elif action == "unfreeze":
            cur.execute("UPDATE users SET is_frozen=0, freeze_until=NULL WHERE user_id=?", (target,))
        elif action == "block_on":
            cur.execute("UPDATE users SET is_blocked=1 WHERE user_id=?", (target,))
        elif action == "block_off":
            cur.execute("UPDATE users SET is_blocked=0 WHERE user_id=?", (target,))
        elif action == "heal":
            cur.execute("UPDATE user_diseases SET status='healed' WHERE user_id=? AND status='active'",
                        (target,))
        elif action == "news":
            txt = str(data.get("text") or "").strip()[:500]
            if not txt:
                return {"ok": False, "error": "bad_text"}
            cur.execute("INSERT INTO pharaoh_news (text, at) VALUES (?, ?)", (txt, now.isoformat()))
        else:
            return {"ok": False, "error": "bad_action"}
        con.commit()
        return {"ok": True, "action": action}
    except Exception as e:
        con.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        con.close()
