# -*- coding: utf-8 -*-
"""V162 — ویژگی‌های فانی مینی‌اپ (V181: بخش‌های جاویدانی حذف شدند)
بیمهٔ نبرد • ساخت • چت قبیله • حیوانات • آموزش اولیه • بازی‌ها • نمودار طلا • آمار • کتیبهٔ رویدادها • دعوت دوئل"""
import json
import os
import random
import sqlite3
import time
from datetime import datetime, timedelta, timezone

# ─────────────────────────── وضعیت ماژول ───────────────────────────
_TABLES_READY = False
_rl = {}  # ضد اسپم مستقل V162
_RL_SECS = {"chat": 3.0, "board": 5.0, "feed": 1.0, "story": 1.0,
            "craft": 1.5, "egift": 2.0, "ebox": 2.0, "garden": 1.0,
            "erace": 1.5, "onb": 5.0, "sands": 10.0}


def _w():
    """دسترسی تنبل به webapi (جلوگیری از import چرخشی)"""
    from miniapp import webapi
    return webapi


def _rl_ok(kind, uid):
    now = time.time()
    secs = _RL_SECS.get(kind, 1.5)
    d = _rl.setdefault(kind, {})
    if now - d.get(uid, 0) < secs:
        return False
    d[uid] = now
    if len(d) > 5000:
        for k in [k for k, v in d.items() if v < now - 3600]:
            d.pop(k, None)
    return True


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat()


# ─────────────────────────── جدول‌ها ───────────────────────────
_DDL = """
CREATE TABLE IF NOT EXISTS clan_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_id TEXT NOT NULL, user_id INTEGER NOT NULL,
    name TEXT, role TEXT, text TEXT NOT NULL, ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_clanmsg_clan ON clan_messages(clan_id, id);
CREATE TABLE IF NOT EXISTS clan_board (
    clan_id TEXT PRIMARY KEY, text TEXT NOT NULL,
    author_id INTEGER, author_name TEXT, ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS miniapp_pets (
    user_id INTEGER NOT NULL, pet_type TEXT NOT NULL,
    stage INTEGER DEFAULT 0, feeds INTEGER DEFAULT 0,
    last_fed TEXT, acquired_at TEXT,
    PRIMARY KEY (user_id, pet_type)
);
CREATE TABLE IF NOT EXISTS miniapp_sands (
    user_id INTEGER PRIMARY KEY,
    bank INTEGER DEFAULT 0, bag INTEGER DEFAULT 0, army INTEGER DEFAULT 0,
    plays INTEGER DEFAULT 0, best_bank INTEGER DEFAULT 0,
    items TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS miniapp_rates (
    day TEXT PRIMARY KEY,
    avg_inflation REAL DEFAULT 0,
    gold_wheat REAL, gold_stone REAL, gold_wood REAL,
    ts TEXT
);
CREATE TABLE IF NOT EXISTS miniapp_fx_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL, from_res TEXT, to_res TEXT,
    amount INTEGER, received INTEGER, fee INTEGER, ts TEXT
);
CREATE INDEX IF NOT EXISTS idx_fx_user ON miniapp_fx_log(user_id, id);
CREATE TABLE IF NOT EXISTS miniapp_stats (
    user_id INTEGER NOT NULL, day TEXT NOT NULL,
    gold INTEGER DEFAULT 0, xp INTEGER DEFAULT 0, battles INTEGER DEFAULT 0,
    level INTEGER DEFAULT 1, ts TEXT,
    PRIMARY KEY (user_id, day)
);
"""


def ensure_tables():
    """ساخت جدول‌های V162 — یک بار در هر فرایند؛ هرگز خطا بالا نمی‌دهد"""
    global _TABLES_READY
    if _TABLES_READY:
        return
    W = _w()
    con = sqlite3.connect(W.DB_PATH, timeout=15)
    try:
        con.executescript(_DDL)
        con.commit()
        _TABLES_READY = True
        print("[miniapp] V162 جدول‌های تازه آماده است ✅")
    except Exception as e:
        print(f"[miniapp] V162 tables skip: {e}")
    finally:
        con.close()


# ═══════════════ ۵) ساخت — آینهٔ features.py ═══════════════
def _craft_data():
    from handlers.features import CRAFT_RECIPES
    return CRAFT_RECIPES


CRAFT_LVL = 12


def _crafts_ensure(con):
    con.execute("""CREATE TABLE IF NOT EXISTS crafts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
        recipe TEXT NOT NULL, qty INTEGER NOT NULL DEFAULT 1,
        ready_at TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0)""")


def craft_deliver(uid):
    """V218: تحویلِ ساخته‌هایِ آماده — خروجی: [(نام, تعداد)]"""
    from datetime import datetime as _dtm, timezone as _tz
    W = _w()
    recipes = _craft_data()
    con = W._db_rw()
    try:
        cur = con.cursor()
        _crafts_ensure(con)
        now = _dtm.now(_tz.utc)
        rows = cur.execute("SELECT id, recipe, qty FROM crafts WHERE user_id=? AND done=0 AND ready_at<=?",
                           (int(uid), now.isoformat())).fetchall()
        out = []
        for rid, rkey, qty in rows:
            recipe = recipes.get(rkey)
            if not recipe:
                continue
            out_type, out_name, out_qty = recipe["output"]
            total = int(out_qty) * int(qty)
            if out_type == "army":
                cur.execute("INSERT INTO army_units (user_id, unit_type, count) VALUES (?,?,?)"
                            " ON CONFLICT(user_id, unit_type) DO UPDATE SET count = count + ?",
                            (int(uid), out_name, total, total))
            elif out_type == "food":
                cur.execute("INSERT INTO army_food (user_id, food_type, count) VALUES (?,?,?)"
                            " ON CONFLICT(user_id, food_type) DO UPDATE SET count = count + ?"
                            " WHERE true",
                            (int(uid), out_name, total, total))
            else:
                cur.execute("INSERT INTO inventory (user_id, item_type, item_name, quantity)"
                            " VALUES (?,?,?,?) ON CONFLICT(user_id, item_type, item_name)"
                            " DO UPDATE SET quantity = quantity + ?",
                            (int(uid), out_type, out_name, total, total))
            cur.execute("UPDATE crafts SET done=1 WHERE id=?", (rid,))
            out.append((recipe["name"], total))
        con.commit()
        return out
    except Exception as e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] craft_deliver skip: {e}")
        return []
    finally:
        con.close()


def craft_of(uid):
    """کاتالوگ ساخت + منابع کاربر + صفِ ساخت (V218)"""
    from datetime import datetime as _dtm, timezone as _tz
    W = _w()
    recipes = _craft_data()
    con = sqlite3.connect(f"file:{W.DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        u = con.execute("SELECT player_level, gold, wheat, stone, wood, credit FROM users"
                        " WHERE user_id=?", (int(uid),)).fetchone()
        if not u:
            return None
        inv = {}
        for r in con.execute("SELECT item_type, item_name, quantity FROM inventory WHERE user_id=?",
                             (int(uid),)):
            inv[f"{r['item_type']}:{r['item_name']}"] = r["quantity"]
        now = _dtm.now(_tz.utc)
        pend = []
        for r in con.execute("SELECT recipe, qty, ready_at FROM crafts WHERE user_id=? AND done=0 ORDER BY ready_at",
                             (int(uid),)).fetchall():
            rc = recipes.get(r["recipe"], {})
            try:
                ra = _dtm.fromisoformat(r["ready_at"])
                if ra.tzinfo is None:
                    ra = ra.replace(tzinfo=_tz.utc)
                left = max(0, int((ra - now).total_seconds() // 60)) + 1
            except Exception:
                left = int(rc.get("minutes", 5))
            pend.append({"recipe": r["recipe"], "name": rc.get("name", r["recipe"]),
                         "qty": int(r["qty"]), "left_min": left})
        return {"level": u["player_level"] or 1, "need_level": CRAFT_LVL,
                "balance": {"gold": u["gold"], "wheat": u["wheat"], "stone": u["stone"],
                            "wood": u["wood"], "credit": u["credit"]},
                "inventory": inv, "recipes": {k: dict(v) for k, v in recipes.items()},
                "pending": pend}
    except Exception as e:
        print(f"[miniapp] craft_of skip: {e}")
        return None
    finally:
        con.close()


def craft_do(uid, recipe_key, qty=1):
    """انجام ساخت — V218: چندتایی + صفِ ۵ تا ۱۵ دقیقه‌ای"""
    from datetime import datetime as _dtm, timedelta as _tdd, timezone as _tz
    recipes = _craft_data()
    recipe = recipes.get(recipe_key)
    if not recipe:
        return {"ok": False, "error": "bad_request"}
    qty = max(1, min(10_000, int(qty or 1)))
    if not _rl_ok("craft", uid):
        return {"ok": False, "error": "rate"}
    W = _w()
    con = W._db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        u = cur.execute("SELECT user_id, player_level, wheat, stone, wood, is_jailed, is_frozen,"
                        " is_blocked FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not u:
            con.rollback()
            return {"ok": False, "error": "no_user"}
        if (u["player_level"] or 1) < CRAFT_LVL:
            con.rollback()
            return {"ok": False, "error": "level", "need": CRAFT_LVL}
        if u["is_jailed"] or u["is_frozen"] or u["is_blocked"]:
            con.rollback()
            return {"ok": False, "error": "locked"}
        for res, amt in recipe["inputs"].items():
            if (u[res] if res in ("wheat", "stone", "wood") else 0) < amt * qty:
                con.rollback()
                return {"ok": False, "error": "no_resource", "res": res, "need": amt * qty}
        sets = ", ".join(f"{res}={res}-?" for res in recipe["inputs"])
        cur.execute(f"UPDATE users SET {sets} WHERE user_id=?",
                    (*[v * qty for v in recipe["inputs"].values()], int(uid)))
        # V218: واردِ صفِ کارگاه — بعد از minutes دقیقه تحویل می‌شود
        _crafts_ensure(con)
        ready_at = (_dtm.now(_tz.utc) + _tdd(minutes=int(recipe.get("minutes", 5)))).isoformat()
        cur.execute("INSERT INTO crafts (user_id, recipe, qty, ready_at, done) VALUES (?,?,?,?,0)",
                    (int(uid), recipe_key, qty, ready_at))
        con.commit()
        return {"ok": True, "recipe": recipe_key, "name": recipe["name"], "qty": qty,
                "minutes": int(recipe.get("minutes", 5))}
    except Exception as e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] craft_do skip: {e}")
        return {"ok": False, "error": "server"}
    finally:
        con.close()


# ═══════════════ ۶) بیمهٔ نبرد — پیشنهاد ۲۳ ═══════════════
INS_BASE = 4        # حق بیمهٔ پایه (طلا)
INS_SCALE = 16      # + سابقهٔ باخت × ۱۶
INS_MIN, INS_MAX = 4, 14
INS_PAYOUT = 0.5    # ۵۰٪ غرامت


def insurance_premium(wins, losses):
    total = max(0, int(wins or 0)) + max(0, int(losses or 0))
    loss_rate = (losses / total) if total else 0.0
    return max(INS_MIN, min(INS_MAX, INS_BASE + int(loss_rate * INS_SCALE))), round(loss_rate, 2)


# ═══════════════ ۷) پیام‌رسان قبیله + تابلوی اعلانات — پیشنهاد ۱۳ ═══════════════
CHAT_MAX = 300
CHAT_HISTORY = 50


def _my_clan(cur, uid):
    cur.execute("SELECT c.id, c.name, c.tag, m.role FROM clan_members m"
                " JOIN clans c ON m.clan_id=c.id WHERE m.user_id=? LIMIT 1", (int(uid),))
    return cur.fetchone()


def clan_chat_of(uid):
    """آخرین ۵۰ پیام قبیله + تابلوی اعلانات (فقط-خواندنی)"""
    W = _w()
    con = sqlite3.connect(f"file:{W.DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        cur = con.cursor()
        clan = _my_clan(cur, int(uid))
        if not clan:
            return {"clan": None}
        msgs = []
        for m in con.execute(
                "SELECT id, user_id, name, role, text, ts FROM clan_messages"
                " WHERE clan_id=? ORDER BY id DESC LIMIT ?", (clan["id"], CHAT_HISTORY)):
            msgs.append(dict(m))
        msgs.reverse()
        board = con.execute("SELECT text, author_name, ts FROM clan_board WHERE clan_id=?",
                            (clan["id"],)).fetchone()
        members = con.execute("SELECT COUNT(*) FROM clan_members WHERE clan_id=?",
                              (clan["id"],)).fetchone()[0]
        return {"clan": {"id": clan["id"], "name": clan["name"], "tag": clan["tag"],
                         "role": clan["role"], "members": members},
                "messages": msgs, "board": dict(board) if board else None,
                "me_id": int(uid)}
    except Exception as e:
        print(f"[miniapp] clan_chat_of skip: {e}")
        return {"clan": None}
    finally:
        con.close()


def clan_chat_post(uid, text):
    """ارسال پیام قبیله — عضو فقط، ضد اسپم ۳ ثانیه"""
    if not isinstance(text, str) or not (1 <= len(text.strip()) <= CHAT_MAX):
        return {"ok": False, "error": "bad_request"}
    text = text.strip()
    if not _rl_ok("chat", uid):
        return {"ok": False, "error": "rate"}
    W = _w()
    con = W._db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        clan = _my_clan(cur, int(uid))
        if not clan:
            con.rollback()
            return {"ok": False, "error": "no_clan"}
        u = cur.execute("SELECT first_name, username FROM users WHERE user_id=?",
                        (int(uid),)).fetchone()
        name = (u["first_name"] or u["username"] or "فرعون")[:32] if u else "فرعون"
        cur.execute("INSERT INTO clan_messages (clan_id, user_id, name, role, text, ts)"
                    " VALUES (?,?,?,?,?,?)",
                    (clan["id"], int(uid), name, clan["role"], text, time.time()))
        con.commit()
        return {"ok": True}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            print('[miniapp] V162 op fail:', _e)
        except Exception:
            pass
        return {"ok": False, "error": "server"}
    finally:
        con.close()


def clan_board_post(uid, text):
    """تابلوی اعلانات — فقط رهبر"""
    if not isinstance(text, str) or not (1 <= len(text.strip()) <= CHAT_MAX):
        return {"ok": False, "error": "bad_request"}
    text = text.strip()
    if not _rl_ok("board", uid):
        return {"ok": False, "error": "rate"}
    W = _w()
    con = W._db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        clan = _my_clan(cur, int(uid))
        if not clan:
            con.rollback()
            return {"ok": False, "error": "no_clan"}
        if clan["role"] != "leader":
            con.rollback()
            return {"ok": False, "error": "not_leader"}
        u = cur.execute("SELECT first_name, username FROM users WHERE user_id=?",
                        (int(uid),)).fetchone()
        name = (u["first_name"] or u["username"] or "رهبر")[:32] if u else "رهبر"
        cur.execute("INSERT INTO clan_board (clan_id, text, author_id, author_name, ts)"
                    " VALUES (?,?,?,?,?) ON CONFLICT(clan_id) DO UPDATE SET"
                    " text=excluded.text, author_id=excluded.author_id,"
                    " author_name=excluded.author_name, ts=excluded.ts",
                    (clan["id"], text, int(uid), name, time.time()))
        con.commit()
        return {"ok": True}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            print('[miniapp] V162 op fail:', _e)
        except Exception:
            pass
        return {"ok": False, "error": "server"}
    finally:
        con.close()


# ═══════════════ ۸) تکامل حیوان خانگی — پیشنهاد ۶ ═══════════════
PET_STAGE_NAMES = ("🥚 تخم", "🐣 بچه", "🐾 بالغ", "🐉 افسانه‌ای")
PET_STAGE_FEEDS = (0, 3, 10, 25)   # حداقل تغذیه برای هر مرحله
PET_FOOD_MAP = {  # آینهٔ PET_TYPES ربات
    "cat": {"name": "گربهٔ باستت", "emoji": "🐈", "food": "chick", "food_name": "جوجه"},
    "falcon": {"name": "شاهین", "emoji": "🦅", "food": "pigeon", "food_name": "کبوتر"},
    "camel": {"name": "شتر", "emoji": "🐪", "food": "grass", "food_name": "علف"},
    "scorpion": {"name": "عقرب", "emoji": "🦂", "food": "pharaoh_water", "food_name": "آب فرعون"},
    "dragon": {"name": "اژدهای نیل", "emoji": "🐉", "food": "dragon_energy", "food_name": "انرژی اژدها"},
}
FEED_CD = 8 * 3600


def pets_of(uid):
    """حیوانات مقدس + مرحلهٔ تکامل (فقط-خواندنی)"""
    W = _w()
    con = sqlite3.connect(f"file:{W.DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        out = {"pets": [], "food": {}}
        for r in con.execute("SELECT pet_type, hp, max_hp, status FROM user_pets WHERE user_id=?",
                             (int(uid),)):
            pt = r["pet_type"]
            meta = PET_FOOD_MAP.get(pt, {"name": pt, "emoji": "🐾", "food": "", "food_name": "غذا"})
            evo = con.execute("SELECT stage, feeds, last_fed FROM miniapp_pets"
                              " WHERE user_id=? AND pet_type=?", (int(uid), pt)).fetchone()
            stage, feeds, last_fed = (0, 0, None)
            if evo:
                stage, feeds, last_fed = evo["stage"] or 0, evo["feeds"] or 0, evo["last_fed"]
            next_in = 0
            if last_fed:
                try:
                    el = (_now() - datetime.fromisoformat(last_fed)).total_seconds()
                    next_in = max(0, int(FEED_CD - el))
                except Exception:
                    pass
            out["pets"].append({"type": pt, "name": meta["name"], "emoji": meta["emoji"],
                                "food": meta["food"], "food_name": meta["food_name"],
                                "hp": r["hp"], "max_hp": r["max_hp"], "status": r["status"],
                                "stage": stage, "stage_name": PET_STAGE_NAMES[min(stage, 3)],
                                "feeds": feeds, "next_stage_in_feeds":
                                    max(0, PET_STAGE_FEEDS[min(stage + 1, 3)] - feeds),
                                "feed_next_in": next_in})
        for r in con.execute("SELECT chick, pigeon, grass, pharaoh_water, dragon_energy"
                             " FROM pet_food WHERE user_id=?", (int(uid),)):
            out["food"] = {"chick": r["chick"], "pigeon": r["pigeon"], "grass": r["grass"],
                           "pharaoh_water": r["pharaoh_water"], "dragon_energy": r["dragon_energy"]}
        return out
    except Exception as e:
        print(f"[miniapp] pets_of skip: {e}")
        return {"pets": [], "food": {}}
    finally:
        con.close()


def pet_feed(uid, pet_type):
    """تغذیه — یک وعده هر ۸ ساعت؛ هر وعده = +۱ رشد (تکامل)"""
    meta = PET_FOOD_MAP.get(pet_type)
    if not meta:
        return {"ok": False, "error": "bad_request"}
    if not _rl_ok("feed", uid):
        return {"ok": False, "error": "rate"}
    W = _w()
    con = W._db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        p = cur.execute("SELECT pet_type FROM user_pets WHERE user_id=? AND pet_type=?",
                        (int(uid), pet_type)).fetchone()
        if not p:
            con.rollback()
            return {"ok": False, "error": "no_pet"}
        cur.execute("SELECT stage, feeds, last_fed FROM miniapp_pets WHERE user_id=? AND pet_type=?",
                    (int(uid), pet_type))
        evo = cur.fetchone()
        if not evo:
            cur.execute("INSERT INTO miniapp_pets (user_id, pet_type, stage, feeds, acquired_at)"
                        " VALUES (?,?,0,0,?)", (int(uid), pet_type, _iso(_now())))
            stage, feeds, last_fed = 0, 0, None
        else:
            stage, feeds, last_fed = evo[0] or 0, evo[1] or 0, evo[2]
        if last_fed:
            try:
                el = (_now() - datetime.fromisoformat(last_fed)).total_seconds()
                if el < FEED_CD:
                    con.rollback()
                    return {"ok": False, "error": "cooldown", "next_in": int(FEED_CD - el)}
            except Exception:
                pass
        if stage >= 3:
            con.rollback()
            return {"ok": False, "error": "max_stage"}
        food_col = meta["food"]
        cur.execute(f"SELECT {food_col} FROM pet_food WHERE user_id=?", (int(uid),))
        fr = cur.fetchone()
        have = fr[0] if fr else 0
        if not have or have < 1:
            con.rollback()
            return {"ok": False, "error": "no_food", "food_name": meta["food_name"]}
        cur.execute(f"UPDATE pet_food SET {food_col}={food_col}-1 WHERE user_id=?", (int(uid),))
        new_feeds = feeds + 1
        new_stage = stage
        while new_stage < 3 and new_feeds >= PET_STAGE_FEEDS[new_stage + 1]:
            new_stage += 1
        cur.execute("UPDATE miniapp_pets SET stage=?, feeds=?, last_fed=? WHERE user_id=? AND pet_type=?",
                    (new_stage, new_feeds, _iso(_now()), int(uid), pet_type))
        # هر وعده کمی هم HP حیوان را پر می‌کند (آینهٔ روح فید ربات)
        cur.execute("UPDATE user_pets SET hp=MIN(max_hp, hp+25) WHERE user_id=? AND pet_type=?",
                    (int(uid), pet_type))
        con.commit()
        evolved = new_stage > stage
        return {"ok": True, "pet": pet_type, "stage": new_stage,
                "stage_name": PET_STAGE_NAMES[new_stage], "feeds": new_feeds,
                "evolved": evolved,
                "next_stage_in_feeds": max(0, PET_STAGE_FEEDS[min(new_stage + 1, 3)] - new_feeds)}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            print('[miniapp] V162 op fail:', _e)
        except Exception:
            pass
        return {"ok": False, "error": "server"}
    finally:
        con.close()


# ═══════════════ ۱۰) آموزش تعاملی اولیه — پیشنهاد ۳۰ ═══════════════
ONB_REWARD = {"gold": 500, "wheat": 250}
ONB_XP = 30


def onboard_status(uid):
    con = sqlite3.connect(f"file:{_w().DB_PATH}?mode=ro", uri=True, timeout=6)
    try:
        r = con.execute("SELECT ts FROM miniapp_cooldowns WHERE user_id=? AND key='onboard'",
                        (int(uid),)).fetchone()
        return {"done": bool(r)}
    except Exception:
        return {"done": True}
    finally:
        con.close()


def onboard_done(uid):
    """پایان آموزش — جایزهٔ یک‌بارهٔ خوش‌آمد"""
    if not _rl_ok("onb", uid):
        return {"ok": False, "error": "rate"}
    W = _w()
    con = W._db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        me = cur.execute("SELECT user_id, is_admin FROM users WHERE user_id=?",
                         (int(uid),)).fetchone()
        if not me:
            con.rollback()
            return {"ok": False, "error": "no_user"}
        r = cur.execute("SELECT ts FROM miniapp_cooldowns WHERE user_id=? AND key='onboard'",
                        (int(uid),)).fetchone()
        if r:
            con.rollback()
            return {"ok": False, "error": "already"}
        cur.execute("UPDATE users SET gold=gold+?, wheat=wheat+? WHERE user_id=?",
                    (ONB_REWARD["gold"], ONB_REWARD["wheat"], int(uid)))
        if not me["is_admin"]:
            W._player_xp_delta(cur, int(uid), ONB_XP)
        cur.execute("INSERT INTO miniapp_cooldowns (user_id, key, ts) VALUES (?,'onboard',?)"
                    " ON CONFLICT(user_id, key) DO UPDATE SET ts=excluded.ts",
                    (int(uid), _iso(_now())))
        con.commit()
        return {"ok": True, "reward": dict(ONB_REWARD), "xp": ONB_XP}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            print('[miniapp] V162 op fail:', _e)
        except Exception:
            pass
        return {"ok": False, "error": "server"}
    finally:
        con.close()


# ═══════════════ ۱۱) بازی «شن‌های فرعون» — ذخیرهٔ نشست ═══════════════
def sands_save(uid, bank, bag, army, items=None):
    """ذخیرهٔ پیشرفت بازی — طلا بر اساس انبار در نسخهٔ بعد (فرمان مالک: بعداً)"""
    try:
        bank = max(0, min(int(bank or 0), 9_000_000_000_000))
        bag = max(0, min(int(bag or 0), 9_000_000_000))
        army = max(0, min(int(army or 0), 9_000_000))
    except Exception:
        return {"ok": False, "error": "bad_request"}
    if not _rl_ok("sands", uid):
        return {"ok": True, "skipped": "rate"}
    W = _w()
    con = W._db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        cur.execute(
            "INSERT INTO miniapp_sands (user_id, bank, bag, army, plays, best_bank, items,"
            " updated_at) VALUES (?,?,?,?,1,?,?,?)"
            " ON CONFLICT(user_id) DO UPDATE SET bank=excluded.bank, bag=excluded.bag,"
            " army=excluded.army, plays=plays+1,"
            " best_bank=MAX(best_bank, excluded.best_bank), items=excluded.items,"
            " updated_at=excluded.updated_at",
            (int(uid), bank, bag, army, max(bank, 0),
             json.dumps(items or {})[:2000], _iso(_now())))
        con.commit()
        return {"ok": True}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            print('[miniapp] V162 op fail:', _e)
        except Exception:
            pass
        return {"ok": False, "error": "server"}
    finally:
        con.close()


def sands_of(uid):
    con = sqlite3.connect(f"file:{_w().DB_PATH}?mode=ro", uri=True, timeout=6)
    try:
        r = con.execute("SELECT bank, bag, army, plays, best_bank, updated_at FROM miniapp_sands"
                        " WHERE user_id=?", (int(uid),)).fetchone()
        if not r:
            return {"bank": 0, "bag": 0, "army": 0, "plays": 0, "best_bank": 0}
        return {"bank": r[0], "bag": r[1], "army": r[2], "plays": r[3],
                "best_bank": r[4], "updated": r[5]}
    except Exception:
        return None
    finally:
        con.close()


# ═══════════════ ۱۲) نمودار قیمت طلا — پیشنهاد ۱۰ ═══════════════
def _today():
    return _now().strftime("%Y-%m-%d")


def rate_snapshot():
    """ثبت نرخ روزانهٔ واقعی صرافی + شاخص تورم (یک ردیف در روز)"""
    W = _w()
    rates = getattr(W, "EXCH_RATES", {}) or {}
    con = W._db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        avg_infl = 0.0
        try:
            r = cur.execute("SELECT AVG(inflation) FROM prices").fetchone()
            avg_infl = float(r[0] or 0)
        except Exception:
            pass
        cur.execute("INSERT INTO miniapp_rates (day, avg_inflation, gold_wheat, gold_stone,"
                    " gold_wood, ts) VALUES (?,?,?,?,?,?)"
                    " ON CONFLICT(day) DO UPDATE SET avg_inflation=excluded.avg_inflation,"
                    " ts=excluded.ts",
                    (_today(), avg_infl, rates.get("wheat"), rates.get("stone"),
                     rates.get("wood"), _iso(_now())))
        con.commit()
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            print('[miniapp] V162 op fail:', _e)
        except Exception:
            pass
    finally:
        con.close()


def fx_log(uid, from_res, to_res, amount, received, fee):
    """ثبت معاملهٔ کاربر برای تاریخچهٔ صرافی"""
    try:
        W = _w()
        con = W._db_rw()
        try:
            con.execute("INSERT INTO miniapp_fx_log (user_id, from_res, to_res, amount,"
                        " received, fee, ts) VALUES (?,?,?,?,?,?,?)",
                        (int(uid), from_res, to_res, int(amount), int(received),
                         int(fee), _iso(_now())))
            con.commit()
        finally:
            con.close()
    except Exception:
        pass


def goldchart_of(uid):
    """تاریخچهٔ نرخ ۳۰ روزه + معاملات من + هشدار زمان فروش"""
    W = _w()
    out = {"days": [], "trades": [], "advice": None, "avg_inflation": None}
    con = sqlite3.connect(f"file:{W.DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        for r in con.execute("SELECT day, avg_inflation, gold_wheat, gold_stone, gold_wood"
                             " FROM miniapp_rates ORDER BY day DESC LIMIT 30"):
            out["days"].append(dict(r))
        out["days"].reverse()
        for t in con.execute("SELECT from_res, to_res, amount, received, fee, ts"
                             " FROM miniapp_fx_log WHERE user_id=? ORDER BY id DESC LIMIT 20",
                             (int(uid),)):
            out["trades"].append(dict(t))
        if out["days"]:
            cur = out["days"][-1]["avg_inflation"] or 0
            out["avg_inflation"] = cur
            if len(out["days"]) >= 4:
                old = out["days"][0]["avg_inflation"] or 0
                if cur < old - 5:
                    out["advice"] = "sell"    # تورم پایین آمده = قیمت‌ها واقعی‌تر → زمان فروش
                elif cur > old + 5:
                    out["advice"] = "hold"    # تورم بالا رفته = طلا می‌ارزد، نفروش
                else:
                    out["advice"] = "calm"
            else:
                out["advice"] = "calm"
    except Exception as e:
        print(f"[miniapp] goldchart skip: {e}")
    finally:
        con.close()
    return out


# ═══════════════ ۱۳) پیشخوان آمار من — پیشنهاد ۲۹ ═══════════════
def stats_snapshot(uid):
    """اسنپ‌شات روزانهٔ طلا/XP/نبردها — با هر باز شدن پروفایل ثبت می‌شود"""
    W = _w()
    con = W._db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        u = cur.execute("SELECT gold, level_xp, player_level, wins, losses FROM users"
                        " WHERE user_id=?", (int(uid),)).fetchone()
        if not u:
            con.rollback()
            return
        battles = (u["wins"] or 0) + (u["losses"] or 0)
        cur.execute("INSERT INTO miniapp_stats (user_id, day, gold, xp, battles, level, ts)"
                    " VALUES (?,?,?,?,?,?,?)"
                    " ON CONFLICT(user_id, day) DO UPDATE SET gold=excluded.gold,"
                    " xp=excluded.xp, battles=excluded.battles, level=excluded.level,"
                    " ts=excluded.ts",
                    (int(uid), _today(), u["gold"] or 0, u["level_xp"] or 0, battles,
                     u["player_level"] or 1, _iso(_now())))
        con.commit()
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            print('[miniapp] V162 op fail:', _e)
        except Exception:
            pass
    finally:
        con.close()


def stats_of(uid):
    """تاریخچهٔ ۳۰ روزه + مقایسه با هفتهٔ پیش"""
    out = {"days": [], "week_delta": None, "growth": 0}
    con = sqlite3.connect(f"file:{_w().DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in con.execute(
            "SELECT day, gold, xp, battles, level FROM miniapp_stats"
            " WHERE user_id=? ORDER BY day DESC LIMIT 30", (int(uid),))]
        rows.reverse()
        out["days"] = rows
        if len(rows) >= 2:
            first, last = rows[0], rows[-1]
            out["week_delta"] = {
                "gold": (last["gold"] or 0) - (first["gold"] or 0),
                "xp": (last["xp"] or 0) - (first["xp"] or 0),
                "battles": (last["battles"] or 0) - (first["battles"] or 0)}
            if (first["gold"] or 0) > 0:
                out["growth"] = round(((last["gold"] or 0) - first["gold"]) * 100.0 / first["gold"], 1)
    except Exception as e:
        print(f"[miniapp] stats_of skip: {e}")
    finally:
        con.close()
    return out


# ═══════════════ ۱۴) کتیبهٔ رویدادها — پیشنهاد ۳۲ ═══════════════
def ticker_of(uid):
    """رویدادهای زنده: تخفیف فعال، باس زنده، پایان دورهٔ لیدربورد، هدیهٔ آماده"""
    W = _w()
    out = {"items": []}
    con = sqlite3.connect(f"file:{W.DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        cur = con.cursor()
        # ۱) بزرگ‌ترین تخفیف فعال
        try:
            d = cur.execute(
                "SELECT di.item_name, di.discount_percent, di.ends_at FROM discounts di"
                " WHERE di.discount_percent > 0 ORDER BY di.discount_percent DESC LIMIT 1").fetchone()
            if d:
                valid = True
                if d["ends_at"]:
                    try:
                        valid = datetime.fromisoformat(str(d["ends_at"])) > _now()
                    except Exception:
                        valid = True
                if valid:
                    nm = str(d["item_name"])
                    out["items"].append(f"🏷️ تخفیف {int(d['discount_percent'])}٪ فعال شد")
                    _ = nm
        except Exception:
            pass
        # ۳) پایان دورهٔ لیدربورد فانی (V181)
        try:
            p = cur.execute("SELECT ends_at FROM mortal_periods WHERE kind='mortal' AND status='active'"
                            " ORDER BY id DESC LIMIT 1").fetchone()
            if p and p["ends_at"]:
                ends = datetime.fromisoformat(str(p["ends_at"]))
                days = max(0, (ends - _now()).days)
                out["items"].append(f"🏆 لیدربورد فانی: {days} روز تا پایان دوره")
        except Exception:
            pass
        # ۴) هدیهٔ آمادهٔ من (معبد)
        try:
            m = cur.execute("SELECT 1 FROM users WHERE user_id=?", (int(uid),)).fetchone()
            gd = cur.execute("SELECT last_ts FROM miniapp_claims WHERE user_id=?",
                             (int(uid),)).fetchone()
            if m:
                ready = True
                if gd and gd[0]:
                    try:
                        ready = (time.time() - float(gd[0])) >= 20 * 3600
                    except Exception:
                        pass
                if ready:
                    out["items"].append("🎁 هدیهٔ روزانهٔ معبد آماده است!")
        except Exception:
            pass
    except Exception as e:
        print(f"[miniapp] ticker skip: {e}")
    finally:
        con.close()
    if not out["items"]:
        out["items"] = ["🏛 معبد فرعون آمادهٔ فرمان توست — PHARAOHS EMPIRE"]
    return out

# ═════════ V183: پورت فانی از V178 — ساخت (craft) + چت و تابلوی قبیله ═════════
def craft_of(uid):
    """کاتالوگ ساخت + منابع کاربر (فقط-خواندنی)"""
    W = _w()
    recipes = _craft_data()
    con = sqlite3.connect(f"file:{W.DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        u = con.execute("SELECT player_level, gold, wheat, stone, wood, credit FROM users"
                        " WHERE user_id=?", (int(uid),)).fetchone()
        if not u:
            return None
        inv = {}
        for r in con.execute("SELECT item_type, item_name, quantity FROM inventory WHERE user_id=?",
                             (int(uid),)):
            inv[f"{r['item_type']}:{r['item_name']}"] = r["quantity"]
        return {"level": u["player_level"] or 1, "need_level": CRAFT_LVL,
                "balance": {"gold": u["gold"], "wheat": u["wheat"], "stone": u["stone"],
                            "wood": u["wood"], "credit": u["credit"]},
                "inventory": inv, "recipes": {k: dict(v) for k, v in recipes.items()}}
    except Exception as e:
        print(f"[miniapp] craft_of skip: {e}")
        return None
    finally:
        con.close()



def craft_do(uid, recipe_key):
    """انجام ساخت — آینهٔ دقیق do_craft ربات"""
    recipes = _craft_data()
    recipe = recipes.get(recipe_key)
    if not recipe:
        return {"ok": False, "error": "bad_request"}
    if not _rl_ok("craft", uid):
        return {"ok": False, "error": "rate"}
    W = _w()
    con = W._db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        u = cur.execute("SELECT user_id, player_level, wheat, stone, wood, is_jailed, is_frozen,"
                        " is_blocked FROM users WHERE user_id=?", (int(uid),)).fetchone()
        if not u:
            con.rollback()
            return {"ok": False, "error": "no_user"}
        if (u["player_level"] or 1) < CRAFT_LVL:
            con.rollback()
            return {"ok": False, "error": "level", "need": CRAFT_LVL}
        if u["is_jailed"] or u["is_frozen"] or u["is_blocked"]:
            con.rollback()
            return {"ok": False, "error": "locked"}
        for res, amt in recipe["inputs"].items():
            if (u[res] if res in ("wheat", "stone", "wood") else 0) < amt:
                con.rollback()
                return {"ok": False, "error": "no_resource", "res": res, "need": amt}
        sets = ", ".join(f"{res}={res}-?" for res in recipe["inputs"])
        cur.execute(f"UPDATE users SET {sets} WHERE user_id=?",
                    (*recipe["inputs"].values(), int(uid)))
        out_type, out_name, out_qty = recipe["output"]
        if out_type == "army":
            cur.execute("INSERT INTO army_units (user_id, unit_type, count) VALUES (?,?,?)"
                        " ON CONFLICT(user_id, unit_type) DO UPDATE SET count = count + ?",
                        (int(uid), out_name, out_qty, out_qty))
        elif out_type == "food":
            cur.execute("INSERT INTO army_food (user_id, food_type, count) VALUES (?,?,?)"
                        " ON CONFLICT(user_id, food_type) DO UPDATE SET count = count + ?"
                        " WHERE true",
                        (int(uid), out_name, out_qty, out_qty))
        else:
            cur.execute("INSERT INTO inventory (user_id, item_type, item_name, quantity)"
                        " VALUES (?,?,?,?) ON CONFLICT(user_id, item_type, item_name)"
                        " DO UPDATE SET quantity = quantity + ?",
                        (int(uid), out_type, out_name, out_qty, out_qty))
        con.commit()
        return {"ok": True, "recipe": recipe_key, "name": recipe["name"], "qty": out_qty}
    except Exception as e:
        try:
            con.rollback()
        except Exception:
            pass
        print(f"[miniapp] craft_do skip: {e}")
        return {"ok": False, "error": "server"}
    finally:
        con.close()



def clan_chat_of(uid):
    """آخرین ۵۰ پیام قبیله + تابلوی اعلانات (فقط-خواندنی)"""
    W = _w()
    con = sqlite3.connect(f"file:{W.DB_PATH}?mode=ro", uri=True, timeout=6)
    con.row_factory = sqlite3.Row
    try:
        cur = con.cursor()
        clan = _my_clan(cur, int(uid))
        if not clan:
            return {"clan": None}
        msgs = []
        for m in con.execute(
                "SELECT id, user_id, name, role, text, ts FROM clan_messages"
                " WHERE clan_id=? ORDER BY id DESC LIMIT ?", (clan["id"], CHAT_HISTORY)):
            msgs.append(dict(m))
        msgs.reverse()
        board = con.execute("SELECT text, author_name, ts FROM clan_board WHERE clan_id=?",
                            (clan["id"],)).fetchone()
        members = con.execute("SELECT COUNT(*) FROM clan_members WHERE clan_id=?",
                              (clan["id"],)).fetchone()[0]
        return {"clan": {"id": clan["id"], "name": clan["name"], "tag": clan["tag"],
                         "role": clan["role"], "members": members},
                "messages": msgs, "board": dict(board) if board else None,
                "me_id": int(uid)}
    except Exception as e:
        print(f"[miniapp] clan_chat_of skip: {e}")
        return {"clan": None}
    finally:
        con.close()



def clan_chat_post(uid, text):
    """ارسال پیام قبیله — عضو فقط، ضد اسپم ۳ ثانیه"""
    if not isinstance(text, str) or not (1 <= len(text.strip()) <= CHAT_MAX):
        return {"ok": False, "error": "bad_request"}
    text = text.strip()
    if not _rl_ok("chat", uid):
        return {"ok": False, "error": "rate"}
    W = _w()
    con = W._db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        clan = _my_clan(cur, int(uid))
        if not clan:
            con.rollback()
            return {"ok": False, "error": "no_clan"}
        u = cur.execute("SELECT first_name, username FROM users WHERE user_id=?",
                        (int(uid),)).fetchone()
        name = (u["first_name"] or u["username"] or "فرعون")[:32] if u else "فرعون"
        cur.execute("INSERT INTO clan_messages (clan_id, user_id, name, role, text, ts)"
                    " VALUES (?,?,?,?,?,?)",
                    (clan["id"], int(uid), name, clan["role"], text, time.time()))
        con.commit()
        return {"ok": True}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            print('[miniapp] V162 op fail:', _e)
        except Exception:
            pass
        return {"ok": False, "error": "server"}
    finally:
        con.close()



def clan_board_post(uid, text):
    """تابلوی اعلانات — فقط رهبر"""
    if not isinstance(text, str) or not (1 <= len(text.strip()) <= CHAT_MAX):
        return {"ok": False, "error": "bad_request"}
    text = text.strip()
    if not _rl_ok("board", uid):
        return {"ok": False, "error": "rate"}
    W = _w()
    con = W._db_rw()
    try:
        cur = con.cursor()
        con.execute("BEGIN IMMEDIATE")
        clan = _my_clan(cur, int(uid))
        if not clan:
            con.rollback()
            return {"ok": False, "error": "no_clan"}
        if clan["role"] != "leader":
            con.rollback()
            return {"ok": False, "error": "not_leader"}
        u = cur.execute("SELECT first_name, username FROM users WHERE user_id=?",
                        (int(uid),)).fetchone()
        name = (u["first_name"] or u["username"] or "رهبر")[:32] if u else "رهبر"
        cur.execute("INSERT INTO clan_board (clan_id, text, author_id, author_name, ts)"
                    " VALUES (?,?,?,?,?) ON CONFLICT(clan_id) DO UPDATE SET"
                    " text=excluded.text, author_id=excluded.author_id,"
                    " author_name=excluded.author_name, ts=excluded.ts",
                    (clan["id"], text, int(uid), name, time.time()))
        con.commit()
        return {"ok": True}
    except Exception as _e:
        try:
            con.rollback()
        except Exception:
            print('[miniapp] V162 op fail:', _e)
        except Exception:
            pass
        return {"ok": False, "error": "server"}
    finally:
        con.close()


