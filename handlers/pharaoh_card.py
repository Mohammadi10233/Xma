#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V167 — کارت بانکی امپراتوری فراعنه — ۱۰ کارت افسانه‌ای با عکس هنری واقعی

فرمان مالک (V164/V165/V167):
• V181: تک‌دنیایی — همهٔ طرح‌ها با طلا + سنگ فانی (۲ میلیارد تا
  ۱۰۰ میلیارد طلا + ۵۰ میلیون تا ۵ میلیارد سنگ — بر اساس زیبایی طرح (پله‌ای).
• کارتِ انتخابیِ هر کاربر بالای پروفایلش نمایش داده می‌شود (پروفایل و ریپلای، هر دو دنیا).
• اگر کاربر هنوز کارتی نخریده، طرح ۰ (لاجورد سلطنتی) به‌عنوان کارت پیش‌فرض نشان داده می‌شود.
• اعداد روی کارت با K/M/B (هزار=K، میلیون=M، میلیارد=B).
• خرید اتمیک (BEGIN IMMEDIATE + rowcount==1) — بابتِ موجودیِ ناکافی هیچ بدهی نیست.
• دارای مالکیت: pharaoh_cards(user_id, world, design, first_at) — صدور دوبارهٔ طرحِ خریده‌شده رایگان.
• برچسب‌های کارت: 🪨 سنگ + 💰 طلا (V181: دنیای جاویدان حذف شد).
• نوشتن فارسی با RAQM (direction=rtl) و در نبودش fallback به arabic_reshaper.
• V167 — فرمان مالک: ۱۰ کارت (ساده تا آخر زمانی!) — هر کارت عکس هنری فرعونیِ
  اختصاصی دارد (miniapp/img/cards/c1..c10.webp) که زیر لایهٔ رنگ/الگو/متن می‌نشیند؛
  نبودِ عکس هرگز خطا نمی‌دهد (fallback به رندر برنامه‌ای قبلی).
"""
import os, sqlite3, time, logging
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger("pharaoh_card")

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
except Exception:
    arabic_reshaper = None
    get_display = None

_B = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(_B, "assets", "fonts")
OUT = os.path.join(_B, "data", "cards")
DBF = os.path.join(_B, "pharaoh_empire.db")
try:
    # V165: همیشه DB رسمیِ پروژه — اگر config در دسترس بود
    import config as _cfg
    DBF = getattr(_cfg, "DB_PATH", DBF)
except Exception:
    pass

# ---------- دنیاها ----------
WORLD_FA = "دنیای فانی"  # V181: تنها دنیا
_WKEY = {WORLD_FA: "fa"}

# ---------- قیمت پله‌ای (فرمان مالک — بر اساس زیبایی) — V181: فقط طلا+سنگ ----------
PRICES_MORTAL = [  # V188 (فرمان مالک): طلا ۵۰K تا ۳M / سنگ ۵K تا ۴۵K بر اساس ارزش
    (0, 0),                # کارت ۱ لاجورد سلطنتی — V206: رایگان و پیش‌فرضِ همه (فرمان مالک)
    (90_000, 8_000),       # کارت ۲ طلای اورئوس
    (150_000, 12_000),     # کارت ۳ زمرد نیل
    (250_000, 17_000),     # کارت ۴ گرانیت هرم
    (400_000, 23_000),     # کارت ۵ پاپیروس سلطنتی
    (650_000, 30_000),     # کارت ۶ شهاب آتشین
    (1_000_000, 36_000),   # کارت ۷ نیل آبی
    (1_600_000, 40_000),   # کارت ۸ خنجر آنوبیس
    (2_200_000, 43_000),   # کارت ۹ چشم حوروس
    (3_000_000, 45_000),   # کارت ۱۰ تاج فرعون اعظم
]


def _big(n):
    """K/M/B/T/Q — فرمان مالک: به‌جای هزار/میلیون"""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "0"
    neg = n < 0
    n = abs(n)
    suf = "Q" if n >= 1e15 else "T" if n >= 1e12 else "B" if n >= 1e9 else "M" if n >= 1e6 else "K" if n >= 1e3 else ""
    if suf:
        div = {"Q": 1e15, "T": 1e12, "B": 1e9, "M": 1e6, "K": 1e3}[suf]
        s = f"{n / div:.2f}".rstrip("0").rstrip(".") + suf
    else:
        s = f"{int(n)}"
    return ("-" + s) if neg else s


def fa(t):
    """fallback بدون RAQM — در صورت وجود RAQM از مسیر _txt استفاده می‌شود"""
    if arabic_reshaper and get_display:
        try:
            return get_display(arabic_reshaper.reshape(str(t)))
        except Exception:
            return str(t)
    return str(t)


_HAS_RAQM = False
try:
    from PIL import features
    _HAS_RAQM = features.check("raqm")
except Exception:
    _HAS_RAQM = False


def _txt(dr, xy, s, font, fill):
    """نوشتن فارسی: RAQM (rtl) اگر هست وگرنه reshaper"""
    if _HAS_RAQM:
        try:
            dr.text(xy, str(s), font=font, fill=fill, direction="rtl", language="fa")
            return
        except Exception:
            pass
    dr.text(xy, fa(s), font=font, fill=fill)


def _f(name, size):
    for d in (FONTS, "/home/z/my-project/download"):
        p = os.path.join(d, name)
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


# ---------- ۱۰ کارت افسانه‌ای (V167): (نام، رنگ۱، رنگ۲، تاکیدی، متن روشن؟، الگو) ----------
DESIGNS = [
    ("لاجورد سلطنتی",   (16, 34, 92),   (8, 12, 40),    (212, 175, 55),  True,  "pyramid"),
    ("طلای اورئوس",     (222, 168, 46), (140, 96, 16),  (60, 38, 6),     False, "sun"),
    ("زمرد نیل",        (10, 92, 66),   (4, 40, 30),    (240, 210, 120), True,  "wave"),
    ("گرانیت هرم",      (58, 58, 64),   (22, 22, 26),   (230, 190, 90),  True,  "dots"),
    ("پاپیروس سلطنتی",  (238, 222, 176),(206, 184, 128),(94, 62, 18),    False, "stripe"),
    ("شهاب آتشین",      (128, 26, 16),  (44, 8, 8),     (255, 190, 80),  True,  "zigzag"),
    ("نیل آبی",         (10, 74, 100),  (4, 34, 50),    (140, 230, 220), True,  "scarab"),
    ("خنجر آنوبیس",     (46, 16, 66),   (14, 4, 24),    (255, 200, 80),  True,  "stripe"),
    ("چشم حوروس",       (18, 60, 120),  (6, 20, 52),    (255, 230, 130), True,  "dots"),
    ("تاج فرعون اعظم",  (88, 60, 10),   (30, 18, 4),    (255, 240, 180), True,  "pyramid"),
]
NCARDS = len(DESIGNS)  # ۱۰ کارت — فرمان مالک V167
W, H = 1000, 600


def _art(d_i):
    """V167: عکس هنری اختصاصی هر کارت — نبودش امن است (None)"""
    p = os.path.join(_B, "miniapp", "img", "cards", "c%d.webp" % (int(d_i) + 1))
    return p if os.path.exists(p) else None


def _cover(im):
    """عکس هنری را دقیقاً ۱۰۰۰×۶۰۰ پوشش می‌دهد (crop مرکزی)"""
    r = max(W / im.width, H / im.height)
    im = im.resize((int(im.width * r) + 1, int(im.height * r) + 1), Image.LANCZOS)
    x = (im.width - W) // 2
    y = (im.height - H) // 2
    return im.crop((x, y, x + W, y + H))


def _grad(dr, c1, c2):
    for y in range(H):
        t = y / (H - 1)
        dr.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(c1, c2)))


def _pattern(dr, kind, ac):
    col = ac + (36,)
    if kind == "pyramid":
        for x in range(-100, W + 200, 170):
            dr.polygon([(x, 600), (x + 80, 440), (x + 160, 600)], fill=col)
    elif kind == "sun":
        for x in range(60, W, 220):
            dr.ellipse([x - 60, 60, x + 60, 180], outline=col, width=6)
            dr.ellipse([x - 26, 94, x + 26, 146], fill=col)
    elif kind == "wave":
        for y in range(430, H, 40):
            pts = [(x, y + (14 if (x // 30) % 2 else -14)) for x in range(0, W + 30, 30)]
            dr.line(pts, fill=col, width=5)
    elif kind == "dots":
        for x in range(50, W, 70):
            for y in range(430, H, 60):
                r = 9; dr.ellipse([x - r, y - r, x + r, y + r], fill=col)
    elif kind == "stripe":
        for x in range(0, W, 56):
            dr.line([(x, 440), (x + 40, H)], fill=col, width=10)
    elif kind == "zigzag":
        pts = []
        for i, x in enumerate(range(0, W + 40, 40)):
            pts.append((x, 480 + (36 if i % 2 else 0)))
        dr.line(pts, fill=col, width=8); dr.line([(x0, y0 + 50) for x0, y0 in pts], fill=col, width=8)
    elif kind == "scarab":
        for x in range(80, W, 240):
            dr.ellipse([x - 34, 470, x + 34, 540], outline=col, width=5)
            dr.line([(x, 470), (x, 540)], fill=col, width=4)
            for k in (-30, 30):
                dr.line([(x, 500), (x + k, 460)], fill=col, width=4)


def _glyph(dr, kind, x, y, s, col):
    if kind == "ankh":
        dr.ellipse([x + s * .3, y, x + s * .7, y + s * .42], outline=col, width=4)
        dr.line([(x + s * .5, y + s * .42), (x + s * .5, y + s)], fill=col, width=4)
        dr.line([(x + s * .22, y + s * .62), (x + s * .78, y + s * .62)], fill=col, width=4)
    elif kind == "eye":
        dr.arc([x, y + s * .25, x + s, y + s * .8], 200, 340, fill=col, width=4)
        dr.ellipse([x + s * .4, y + s * .45, x + s * .6, y + s * .65], fill=col)
    elif kind == "sun":
        dr.ellipse([x + s * .2, y + s * .2, x + s * .8, y + s * .8], outline=col, width=4)
        dr.ellipse([x + s * .44, y + s * .44, x + s * .56, y + s * .56], fill=col)
    elif kind == "scarab":
        dr.ellipse([x + s * .3, y + s * .3, x + s * .7, y + s * .9], outline=col, width=4)
        dr.line([(x + s * .2, y + s * .2), (x + s * .4, y + s * .45)], fill=col, width=3)
        dr.line([(x + s * .8, y + s * .2), (x + s * .6, y + s * .45)], fill=col, width=3)
    elif kind == "pyramid":
        dr.polygon([(x + s * .5, y + s * .15), (x + s * .05, y + s * .9), (x + s * .95, y + s * .9)], outline=col, width=4)


GLYPHS = ["ankh", "eye", "sun", "scarab", "pyramid"]


def gen_card(uid, d_i, world, name, gold, sec, wheat=0, wood=0, credit=0):
    """V207 (فرمان مالک): کارتِ مینیمال — فقط این‌ها:
    • شماره کارت = آیدیِ عددی  • اسم زیرِ شماره  • نشانکِ طلایی بالای شماره
    • منابع (طلا/سنگ/گندم/چوب/اعتبار) در ستونِ چپ  • PHARAOH CARD عمودیِ خفن در لبهٔ راست
    هیچ متنِ دیگری وجود ندارد."""
    d_i = max(0, min(NCARDS - 1, int(d_i)))
    nm, c1, c2, ac, light, pat = DESIGNS[d_i]
    img = Image.new("RGB", (W, H), c1)
    ap = _art(d_i)
    if ap:
        try:
            art = _cover(Image.open(ap).convert("RGB"))
            img.paste(art, (0, 0))
        except Exception:
            pass
    dr = ImageDraw.Draw(img, "RGBA")
    if ap:
        dr.rectangle([0, 0, W, H], fill=c1 + (110,))
        for y in range(H // 3, H):
            t = (y - H // 3) / (H - H // 3 - 1)
            dr.line([(0, y), (W, y)], fill=(0, 0, 0, int(165 * t)))
    else:
        _grad(dr, c1, c2)
    _pattern(dr, pat, ac)
    tcol = (250, 246, 232) if light else (52, 34, 10)
    acol = ac if light else tuple(max(0, c - 30) for c in ac)
    for i in range(16):
        _glyph(dr, GLYPHS[i % 5], 30 + i * 60, 8, 40, acol + (100,))
        _glyph(dr, GLYPHS[(i + 2) % 5], 30 + i * 60, H - 52, 40, acol + (100,))
    dr.rounded_rectangle([10, 10, W - 10, H - 10], 34, outline=ac + (235,), width=5)

    f_num = _f("Vazirmatn-Bold.ttf", 58)
    f_nm = _f("Vazirmatn-Bold.ttf", 42)
    f_rv = _f("Vazirmatn-Bold.ttf", 30)
    f_rl = _f("Vazirmatn-Regular.ttf", 25)
    f_ph = _f("Vazirmatn-Bold.ttf", 40)

    # ── ستونِ چپ: منابع زیر هم (مرتب و تمیز) ──
    rows = [("طلا", _big(gold), (255, 224, 120)),
            ("سنگ", _big(sec), (205, 212, 222)),
            ("گندم", _big(wheat), (240, 205, 105)),
            ("چوب", _big(wood), (218, 178, 128)),
            ("اعتبار", _big(credit), (150, 228, 190))]
    px, py, rh = 96, 148, 76
    dr.rounded_rectangle([px - 26, py - 30, px + 390, py + rh * len(rows) + 6],
                         26, fill=(0, 0, 0, 92), outline=ac + (95,), width=2)
    yy = py
    for lbl, val, col in rows:
        _txt(dr, (px, yy + 2), lbl, f_rl, tcol)
        _txt(dr, (px + 105, yy - 4), val, f_rv, col)
        yy += rh

    # ── نشانکِ طلایی (بالا-راست) بالای شماره کارت ──
    chx0, chx1, chy0, chy1 = W - 330, W - 170, 88, 172
    dr.rounded_rectangle([chx0, chy0, chx1, chy1], 16, fill=(232, 193, 90, 255),
                         outline=(120, 86, 20, 255), width=4)
    for yy2 in (chy0 + 26, chy0 + 48, chy0 + 70):
        dr.line([(chx0 + 10, yy2), (chx1 - 10, yy2)], fill=(120, 86, 20, 220), width=3)
    dr.ellipse([chx0 + 58, chy0 + 14, chx0 + 92, chy0 + 48], fill=(120, 86, 20, 255))

    # ── شماره کارت (آیدی عددی) + اسم زیرش — راست‌چین ──
    s = str(uid).rjust(10, "0")
    num = s[:4] + " " + s[4:7] + " " + s[7:]
    try:  # V207: عدد = LTR خام تا گروه‌ها برعکس نشوند
        dr.text((W - 560, 208), num, font=f_num, fill=acol)
    except Exception:
        _txt(dr, (W - 560, 208), num, f_num, acol)
    _txt(dr, (W - 560, 292), (name or "فرعون")[:24], f_nm, tcol)

    # ── PHARAOH CARD — عمودی در لبهٔ راست، حرف‌به‌حرف با درخشش طلایی ──
    word = "PHARAOH CARD"
    shades = [(255, 224, 120), (232, 193, 90), (212, 165, 60), (250, 240, 200)]
    x_ph = W - 62
    y0 = 66
    for i2, ch in enumerate(word):
        if ch == " ":
            continue
        col = shades[i2 % len(shades)]
        try:
            dr.text((x_ph + 3, y0 + i2 * 38 + 3), ch, font=f_ph, fill=(0, 0, 0, 160))
            dr.text((x_ph, y0 + i2 * 38), ch, font=f_ph, fill=col + (255,))
        except Exception:
            dr.text((x_ph, y0 + i2 * 38), ch, font=f_ph, fill=col)
    dr.line([(x_ph - 16, y0 - 18), (x_ph + 22, y0 - 18)], fill=ac + (200,), width=3)
    dr.line([(x_ph - 16, y0 + len(word) * 38 - 6), (x_ph + 22, y0 + len(word) * 38 - 6)],
            fill=ac + (200,), width=3)

    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, "card_%d_%d_%s.png" % (uid, d_i + 1, _WKEY.get(world, "fa")))
    img.save(p, "PNG")
    return p


def _full_res(uid):
    """V207: موجودیِ کامل + نام واقعی برای کارت"""
    try:
        con = _con()
        try:
            r = con.execute("SELECT first_name, gold, stone, wheat, wood, credit FROM users WHERE user_id=?",
                            (int(uid),)).fetchone()
        finally:
            con.close()
    except Exception:
        r = None
    if not r:
        return ("فرعون", 0, 0, 0, 0, 0)
    return (r[0] or "فرعون", int(r[1] or 0), int(r[2] or 0), int(r[3] or 0), int(r[4] or 0), int(r[5] or 0))


# ==================== مالکیت و خرید (V165) ====================

def _con():
    return sqlite3.connect(DBF, timeout=15)


def _ensure(con):
    con.execute("""CREATE TABLE IF NOT EXISTS pharaoh_cards(
        user_id INTEGER NOT NULL,
        world TEXT NOT NULL,
        design INTEGER NOT NULL,
        first_at TEXT NOT NULL,
        PRIMARY KEY(user_id, world, design))""")


def _now():
    # میکروثانیه — جلوگیری از گره خوردن ترتیب انتخاب در خریدهای هم‌ثانیه
    return time.strftime("%Y-%m-%d %H:%M:%S.%f")


def owned_designs(uid, world):
    try:
        con = _con(); _ensure(con)
        rows = con.execute("SELECT design FROM pharaoh_cards WHERE user_id=? AND world=?",
                           (uid, world)).fetchall()
        con.close()
        return {int(r[0]) for r in rows}
    except Exception:
        return set()


def selected_design(uid, world):
    """آخرین طرح خریداری‌شده = طرح انتخابی (هیچ؟ اگر مالک نیست)"""
    try:
        con = _con(); _ensure(con)
        r = con.execute("SELECT design FROM pharaoh_cards WHERE user_id=? AND world=? "
                        "ORDER BY first_at DESC, rowid DESC LIMIT 1", (uid, world)).fetchone()
        con.close()
        return int(r[0]) if r else None
    except Exception:
        return None


def select_design(uid, world, d_i):
    """انتخابِ دوبارهٔ طرحِ خریده‌شده — فقط طرح‌های مالک‌شده"""
    try:
        con = _con(); _ensure(con)
        cur = con.execute("UPDATE pharaoh_cards SET first_at=? WHERE user_id=? AND world=? AND design=?",
                          (_now(), uid, world, int(d_i)))
        con.commit(); con.close()
        return cur.rowcount == 1
    except Exception:
        return False


def buy_design(uid, world, d_i):
    """خرید اتمیک — اگر موجودی نبود هیچ کم نمی‌شود | طرحِ خریده‌شده دوباره رایگان است"""
    d_i = max(0, min(NCARDS - 1, int(d_i)))
    if d_i in owned_designs(uid, world):
        select_design(uid, world, d_i)
        return {"ok": True, "already": True}
    con = _con(); _ensure(con)
    try:
        con.execute("BEGIN IMMEDIATE")
        pg, ps = PRICES_MORTAL[d_i]
        if pg <= 0:
            # V206: طرحِ رایگان — بدونِ پرداخت، مستقیم مالکیت
            con.execute("INSERT OR IGNORE INTO pharaoh_cards(user_id, world, design, first_at) VALUES(?,?,?,?)",
                        (uid, world, d_i, _now()))
            con.execute("UPDATE pharaoh_cards SET first_at=? WHERE user_id=? AND world=? AND design=?",
                        (_now(), uid, world, d_i))
            con.commit()
            return {"ok": True, "free": True}
        row = con.execute("SELECT gold, stone FROM users WHERE user_id=?", (uid,)).fetchone()
        if not row or (row[0] or 0) < pg or (row[1] or 0) < ps:
            con.rollback()
            return {"ok": False, "err": "موجودی کافی نیست! این طرح %s می‌خواهد." % _price_txt(d_i, world)}
        cur = con.execute("UPDATE users SET gold=gold-?, stone=stone-? WHERE user_id=? AND gold>=? AND stone>=?",
                          (pg, ps, uid, pg, ps))
        if cur.rowcount != 1:
            con.rollback()
            return {"ok": False, "err": "موجودی کافی نیست!"}
        con.execute("INSERT OR IGNORE INTO pharaoh_cards(user_id, world, design, first_at) VALUES(?,?,?,?)",
                    (uid, world, d_i, _now()))
        con.execute("UPDATE pharaoh_cards SET first_at=? WHERE user_id=? AND world=? AND design=?",
                    (_now(), uid, world, d_i))
        con.commit()
        return {"ok": True}
    except Exception as e:
        try:
            con.rollback()
        except Exception:
            pass
        return {"ok": False, "err": "خطای سرور: %s" % e}
    finally:
        con.close()


def _price_txt(d_i, world):
    pg, ps = PRICES_MORTAL[d_i]
    if pg <= 0:
        return "رایگان 🎁"
    return "%s💰 + %s🪨" % (_big(pg), _big(ps))


def _bal(uid, world):
    """موجودی امن — طلا و سنگ فانی"""
    g, s = 0, 0
    try:
        con = _con()
        r = con.execute("SELECT gold, stone FROM users WHERE user_id=?", (uid,)).fetchone()
        if r:
            g, s = int(r[0] or 0), int(r[1] or 0)
        con.close()
    except Exception:
        pass
    return g, s


def card_page_data(uid, world):
    """دادهٔ صفحهٔ کارت در مینی‌اپ — طرح‌ها + قیمت + مالکیت + انتخاب"""
    owned = owned_designs(uid, world)
    sel = selected_design(uid, world)
    g, s = _bal(uid, world)
    ds = []
    for i, d in enumerate(DESIGNS):
        ds.append({"i": i, "name": d[0], "price": _price_txt(i, world),
                   "owned": i in owned, "sel": i == sel})
    return {"ok": True, "world": world, "designs": ds, "gold": _big(g), "sec": _big(s),
            "sec_lbl": ("سنگ" if world == WORLD_FA else "سیاه‌نما"),
            "has_card": sel is not None}


# ==================== تلگرام — منو و کالبک ====================

def _kb(d_i, world, uid=0):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    owned = owned_designs(uid, world) if uid else set()
    sel = selected_design(uid, world) if uid else None
    rows = []
    for r in range(0, NCARDS, 2):
        row = []
        for i in (r, r + 1):
            if i < NCARDS:
                mark = "✅" if i == sel else ("💳" if i in owned else "▫️")
                row.append(InlineKeyboardButton(f"{mark} {DESIGNS[i][0]} — {_price_txt(i, world)}",
                                                callback_data=f"card:d{i}"))
        rows.append(row)
    rows.append([InlineKeyboardButton("🌍 دنیا: " + world, callback_data="card:w"),
                 InlineKeyboardButton("💳 صدور و ارسال", callback_data="card:get")])
    return InlineKeyboardMarkup(rows)


async def cmd_card(update, ctx):
    u = update.effective_user
    await update.effective_message.reply_text(
        fa("💳 کارت بانکی امپراتوری — ۱۰ کارت افسانه‌ای از ساده تا آخر زمانی!\n"
           "همهٔ طرح‌ها با 💰 طلا + 🪨 سنگ (V181 — یک دنیا)"),
        reply_markup=_kb(0, WORLD_FA, u.id))


async def _issue(q, uid, d_i, world, st):
    """صدور کارت: اگر مالک نیست اول خرید اتمیک — سپس ارسال فایل"""
    owned = owned_designs(uid, world)
    if d_i not in owned:
        r = buy_design(uid, world, d_i)
        if not r.get("ok"):
            await q.message.reply_text("🚫 " + r.get("err", "خرید نشد"))
            return
        await q.message.reply_text("✅ خرید موفق! کارت سلطنتیِ تو ضرب شد:")
    else:
        select_design(uid, world, d_i)
        await q.message.reply_text("💳 صدور دوبارهٔ طرحِ خریده‌شده — رایگان:")
    g, s = _bal(uid, world)
    name = ""
    try:
        name = q.from_user.first_name or "فرعون"
    except Exception:
        pass
    p = gen_card(uid, d_i, world, name, g, s)
    cap = f"💳 کارت بانکی «{DESIGNS[d_i][0]}» | {world}\n🆔 {uid}\n⬇️ فایل را Save کن"
    await q.message.reply_document(document=open(p, "rb"), filename=os.path.basename(p), caption=cap)


async def card_cb(update, ctx):
    from telegram.error import BadRequest
    q = update.callback_query
    d = q.data or ""
    u = update.effective_user
    st = getattr(ctx, "user_data", {}) or {}
    d_i = st.get("card_d", 0)
    world = st.get("card_w", WORLD_FA)
    if d.startswith("card:d"):
        d_i = int(d.split("d")[-1])
        st["card_d"] = d_i
        # V178 (فرمان مالک: «همون لاجورد فقط میاد در حالی که من دیگری انتخاب کردم»):
        # انتخابِ طرح در منوی تلگرام باید «ذخیره» شود — قبلاً فقط در حافظهٔ لحظه‌ای بود
        # و پروفایل همان طرح قبلی (لاجورد) را نشان می‌داد. اگر طرح مالک‌شده است → همون لحظه ثبت.
        try:
            if d_i in owned_designs(u.id, world):
                select_design(u.id, world, d_i)
        except Exception:
            pass
    elif d == "card:w":
        # V181: یک دنیا داریم — سوییچر حذف شد
        await q.answer("🗿 تنها یک دنیا داریم: امپراطوری فانیِ ۷۰ سطحی!", show_alert=True)
        world = WORLD_FA
    elif d == "card:get":
        await q.answer(fa("در حال ضرب کارت سلطنتی…"), show_alert=False)
        await _issue(q, u.id, d_i, world, st)
        return
    elif d.startswith("card:b"):
        i = int(d.split("b")[-1])
        await q.answer(fa("در حال خرید…"), show_alert=False)
        await _issue(q, u.id, i, world, st)
        return
    elif d.startswith("card:s"):
        i = int(d.split("s")[-1])
        ok = select_design(u.id, world, i)
        await q.answer(fa("✅ طرح انتخابی شد") if ok else fa("اول باید این طرح را بخری!"),
                       show_alert=not ok)
        if ok:
            d_i = i
    try:
        await q.answer()
    except BadRequest:
        pass
    try:
        await q.edit_message_text(
            fa("💳 کارت بانکی امپراتوری — کارت: %s | %s\nقیمت‌ها: ۲B-۵۰۰B طلا + سنگ (V181 — یک دنیا)" %
               (DESIGNS[d_i][0], world)),
            reply_markup=_kb(d_i, world, u.id))
    except Exception:
        pass


# ==================== کارت بالای پروفایل (V165 — همیشه!) ====================

async def send_profile_card(bot, chat_id, uid, world, reply_to=None):
    """کارتِ انتخابیِ کاربر را بالای پیام می‌فرستد.
    اگر کاربر هیچ کارتی نخریده → طرح ۰ (لاجورد سلطنتی) به‌عنوان پیش‌فرض.
    هرگز خطا به پروفایل نشت نمی‌دهد."""
    try:
        world = world or "دنیای فانی"  # V183: world=None دیگر کارت را نمی‌شکند
        d = selected_design(uid, world)
        if d is None:
            d = 0  # کارت پیش‌فرض — فرمان مالک V165
        _rn, _g, _s, _w, _wd, _cr = _full_res(uid)
        p = gen_card(uid, d, world, _rn, _g, _s, _w, _wd, _cr)
        cap = "💳 کارت بانکی «%s» — فرعون %s" % (DESIGNS[d][0], uid)
        kw = {}
        if reply_to:
            kw["reply_to_message_id"] = reply_to
        with open(p, "rb") as fh:
            await bot.send_photo(chat_id, photo=fh, caption=cap, **kw)
        return True
    except Exception as _ce:
        # V183: دیگر بی‌صدا نیست — پروفایل بداند کارت نیامده تا متن بفرستد
        try:
            import logging
            logging.getLogger("pharaoh_card").error("send_profile_card: %s", _ce, exc_info=True)
        except Exception:
            pass
        return False


# ==================== V178: پروفایل تک‌پیامی — کارت بالا + متن پروفایل زیر آن ====================
# فرمان مالک: «عکس کارت باید در پیام پروفایل قسمت بالاش باشه نه اینکه در پیام جداگانه! 🗽»

_EMOJI_RANGES = (
    (0x1F000, 0x1FAFF), (0x2600, 0x27BF), (0x2B00, 0x2BFF), (0x2190, 0x21FF),
    (0xFE00, 0xFE0F), (0x200D, 0x200D), (0x20E3, 0x20E3), (0x2705, 0x2705),
    (0x274C, 0x274C), (0x2757, 0x2757),
)

def _strip_emoji(t):
    """ایموجی‌ها را می‌اندازد (فونت پیل آنها را مربع می‌کشد) — ساختار متن می‌ماند"""
    out = []
    for ch in str(t):
        cp = ord(ch)
        if any(a <= cp <= b for a, b in _EMOJI_RANGES) or cp in (0x200D, 0x20E3, 0xFE0F):
            continue
        out.append(ch)
    return "".join(out).replace("  ", " ").strip()

def render_profile_composite(uid, world, text):
    """تصویر واحد پروفایل: کارتِ انتخابی (۱۰۰۰×۶۰۰) بالای تصویر + متن کامل پروفایل زیر آن.
    قالب: پوستهٔ تیرهٔ فرعونی + متن روشن؛ هر خط RTL با reshaper. خروجی: مسیر PNG."""
    import re as _re
    d = selected_design(uid, world)
    if d is None:
        d = 0
    _rn, _g, _s, _w, _wd, _cr = _full_res(uid)
    card_p = gen_card(uid, d, world, _rn, _g, _s, _w, _wd, _cr)
    plain = _re.sub(r"<[^>]+>", "", text or "")
    plain = plain.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    plain = _strip_emoji(plain)
    W2 = 1000
    MARG = 36
    f_body = _f("Vazirmatn-Regular.ttf", 30)
    f_h = _f("Vazirmatn-Bold.ttf", 34)
    # شکستن خط‌ها بر اساس پهنای واقعی (RTL: رشتهٔ نمایشی reshape می‌شود)
    disp_lines = []
    for raw in plain.split("\n"):
        raw = raw.rstrip()
        if not raw.strip():
            disp_lines.append(("", f_body))
            continue
        font = f_h if raw.strip().startswith("━") or raw.strip().startswith("👑") else f_body
        words = raw.split(" ")
        cur = ""
        for w in words:
            cand = (cur + " " + w).strip()
            try:
                wide = f_body.getlength(fa(cand)) > (W2 - 2 * MARG)
            except Exception:
                wide = len(cand) > 58
            if wide and cur:
                disp_lines.append((cur, font))
                cur = w
            else:
                cur = cand
        if cur:
            disp_lines.append((cur, font))
    LH = 44
    top_pad = 26
    H2 = 600 + top_pad + len(disp_lines) * LH + 40
    img = Image.new("RGB", (W2, H2), (16, 13, 10))
    dr = ImageDraw.Draw(img)
    card = Image.open(card_p).convert("RGB")
    img.paste(card, (0, 0))
    dr = ImageDraw.Draw(img)
    # خط طلایی جداکننده
    dr.rectangle([0, 600, W2, 606], fill=(212, 175, 55))
    y = 600 + top_pad
    for txt, font in disp_lines:
        if txt:
            try:
                wpx = font.getlength(fa(txt))
            except Exception:
                wpx = None
            x = (W2 - wpx) / 2 if wpx else MARG
            dr.text((x, y), fa(txt), font=font, fill=(238, 230, 212))
        y += LH
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, "profile_%d_%s.png" % (uid, _WKEY.get(world, "fa")))
    img.save(p, "PNG")
    return p

async def send_profile_message(bot, chat_id, uid, world, text, keyboard=None, reply_to=None):
    """V178: پروفایل در «یک پیام» — عکسِ مرکب (کارت بالا + متن پروفایل زیر آن) + کیبورد.
    هر خطایی → fallback به رفتار قبلی (کارت جدا + متن جدا) تا هیچ‌وقت پروفایل از دست نرود."""
    try:
        d = selected_design(uid, world)
        if d is None:
            d = 0
        p = render_profile_composite(uid, world, text)
        cap = "💳 کارت بانکی «%s» — پروفایل فرعون %s" % (DESIGNS[d][0], uid)
        kw = {}
        if reply_to:
            kw["reply_to_message_id"] = reply_to
        if keyboard is not None:
            kw["reply_markup"] = keyboard
        with open(p, "rb") as fh:
            await bot.send_photo(chat_id, photo=fh, caption=cap, **kw)
        logger.info("profile composite sent: uid=%s world=%s design=%s", uid, world, d)
        return True
    except Exception as e:
        logger.error("profile composite failed (%s) — fallback به دو پیام", e)
    # V207 (فرمان مالک): هیچ‌وقت دو پیام! فال‌بک = خودِ کارتِ عکس با متنِ کامل در کپشن
    import re as _re2
    _plain = _re2.sub(r"<[^>]+>", "", text or "").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    _plain = _strip_emoji(_plain)[:900]
    _rn, _g, _s, _w, _wd, _cr = _full_res(uid)
    d2 = selected_design(uid, world)
    if d2 is None:
        d2 = 0
    try:
        p2 = gen_card(uid, d2, world, _rn, _g, _s, _w, _wd, _cr)
        kw2 = {"caption": _plain, "parse_mode": "HTML"}
        if keyboard is not None:
            kw2["reply_markup"] = keyboard
        if reply_to:
            kw2["reply_to_message_id"] = reply_to
        with open(p2, "rb") as fh:
            await bot.send_photo(chat_id, photo=fh, **kw2)
        return True
    except Exception:
        pass
    kw = {"parse_mode": "HTML"}
    if keyboard is not None:
        kw["reply_markup"] = keyboard
    if reply_to:
        kw["reply_to_message_id"] = reply_to
    await bot.send_message(chat_id, text, **kw)
    return False
