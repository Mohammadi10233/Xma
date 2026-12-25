"""V131→V132: 🤖 هوش مصنوعی فرعون (Agnes AI)
سند رسمی: https://wiki.agnes-ai.com — API سازگار با OpenAI

دستورات:
  /ask [Pharaoh] متن    → پاسخ متنی فرعونی (۲۵ طلا) — با حافظهٔ گفتگو (۱۰۰ پیام آخر، دیتابیس جدا ai_memory.db)
  /image [Pharaoh] پرامپت → ساخت عکس (۲۰,۰۰۰ طلا) — ارسال درجا به‌صورت فایل واقعی، بدون لینک
  /video [Pharaoh] پرامپت → ساخت ویدیو ۵ ثانیه‌ای (۲,۰۰۰,۰۰۰ طلا) — ارسال درجا به‌صورت فایل واقعی، بدون لینک

- ۱۶ کلید API از ۳ اکانت — چرخشی (round-robin) + failover کامل:
  اگه کلیدی خطا داد (۴xx/۵xx/تایم‌اوت/صف پر) خودکار میره سراغ کلید بعدی
  تا وقتی همه امتحان شدند = ۱۰۰٪ تحویل.
- طلا اول کسر می‌شه؛ اگه بعد از امتحان همه کلیدها نشد، کامل پس داده می‌شه.
- ویدیو async است: تسک ساخته می‌شه و هر AI_VIDEO_POLL_SECONDS ثانیه poll می‌شه
  (تست واقعی: ~۷ دقیقه)؛ پیشرفت به کاربر گزارش می‌شه.
"""
import asyncio
import html
import logging
import time
from datetime import datetime, timezone

import httpx
from telegram import Update
from telegram.ext import ContextTypes

from config import (ADMIN_ID, AGNES_BASE_URL, AGNES_API_KEYS,
                    AGNES_CHAT_MODEL, AGNES_IMAGE_MODEL, AGNES_VIDEO_MODEL,
                    AI_ASK_COST_GOLD, AI_IMAGE_COST_GOLD, AI_VIDEO_COST_GOLD,
                    AI_VIDEO_TIMEOUT_SECONDS, AI_VIDEO_POLL_SECONDS,
                    AI_DAILY_ASK_LIMIT)
from db import get_db, get_user, update_user, get_entity_user
# V136: حافظهٔ هوش مصنوعی (ai_db) کاملاً حذف شد — طبق دستور صاحب ربات
from utils.helpers import to_persian_num, esc, format_big

logger = logging.getLogger(__name__)

# ---------------- چرخش کلیدها (Key Pool) ----------------

class _KeyPool:
    """چرخش کلیدها + cooldown کلیدهای خراب"""
    def __init__(self, keys):
        self.keys = list(keys)
        self.idx = 0
        self.fail_count = {k: 0 for k in self.keys}
        self.cooldown_until = {k: 0.0 for k in self.keys}
        self.COOLDOWN = 600.0   # ۱۰ دقیقه استراحت بعد از ۳ خطای پیاپی
        self.MAX_FAILS = 3

    def _next_start(self):
        self.idx = (self.idx + 1) % len(self.keys)
        return self.idx

    def ordered_keys(self):
        """کلیدها از موقعیت فعلی به بعد — کلیدهای در حال cooldown آخر می‌روند"""
        start = self._next_start()
        ok, cooling = [], []
        for i in range(len(self.keys)):
            k = self.keys[(start + i) % len(self.keys)]
            if self.cooldown_until[k] > time.time():
                cooling.append(k)
            else:
                ok.append(k)
        return ok + cooling

    def report_success(self, key):
        self.fail_count[key] = 0

    def report_failure(self, key):
        self.fail_count[key] += 1
        if self.fail_count[key] >= self.MAX_FAILS:
            self.cooldown_until[key] = time.time() + self.COOLDOWN
            self.fail_count[key] = 0
            logger.warning(f"AI key {key[:12]}... cooled down for {self.COOLDOWN}s")


_key_pool = _KeyPool(AGNES_API_KEYS)

# درخواست‌های همزمان: {(user_id, kind): True} — هر کاربر هر نوع فقط یکی
_inflight = {}
# ضد اسپم ask
_last_ask = {}


def _strip_pharaoh_kw(text):
    """حذف کلمه Pharaoh/فرعون از اول متن (فرمت دستور: /ask Pharaoh [متن])"""
    t = (text or "").strip()
    for kw in ("Pharaoh", "pharaoh", "PHARAOH", "فرعون"):
        if t.lower().startswith(kw.lower()):
            t = t[len(kw):].strip()
            break
    return t


# ═══════════ V195 — سهمیهٔ روزانه + آمارِ بازیکن برای مشاوره ═══════════

def _day_key():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


async def _ask_limit_left(db, user_id):
    """سوالاتِ باقی‌ماندهٔ امروز (۲۵ در روز) — ادمین نامحدود"""
    if user_id == ADMIN_ID:
        return 9999
    try:
        await db.execute(
            "CREATE TABLE IF NOT EXISTS ai_ask_limit "
            "(user_id INTEGER, day TEXT, n INTEGER DEFAULT 0, PRIMARY KEY (user_id, day))")
        await db.commit()
        async with db.execute("SELECT n FROM ai_ask_limit WHERE user_id=? AND day=?",
                              (user_id, _day_key())) as cur:
            row = await cur.fetchone()
        return AI_DAILY_ASK_LIMIT - (row[0] if row else 0)
    except Exception as e:
        logger.warning(f"ask limit read: {e}")
        return AI_DAILY_ASK_LIMIT


async def _ask_limit_incr(db, user_id):
    if user_id == ADMIN_ID:
        return
    try:
        await db.execute(
            "INSERT INTO ai_ask_limit (user_id, day, n) VALUES (?, ?, 1) "
            "ON CONFLICT(user_id, day) DO UPDATE SET n = n + 1", (user_id, _day_key()))
        await db.commit()
    except Exception as e:
        logger.warning(f"ask limit incr: {e}")


async def _player_stats_block(db, user_id):
    """دادهٔ زندهٔ کاملِ پرسنده (فقط-خواندنی، بدونِ هیچ توکن/رمز) — V204 فرمان مالک"""
    try:
        u = await get_user(db, user_id)
    except Exception:
        u = None
    if not u:
        return ""
    parts = [
        f"نام={u.get('first_name') or '—'}",
        f"سطح={int(u.get('player_level') or 1)}",
        f"XP={u.get('level_xp') or 0}",
        f"طلا={format_big(u.get('gold') or 0)}",
        f"گندم={format_big(u.get('wheat') or 0)}",
        f"سنگ={format_big(u.get('stone') or 0)}",
        f"چوب={format_big(u.get('wood') or 0)}",
        f"اعتبار={format_big(u.get('credit') or 0)}",
        f"شمشیر={u.get('sword_count') or 0}",
        f"برد={u.get('wins') or 0} | باخت={u.get('losses') or 0} | پیروزیِ خالص={u.get('pure_wins') or 0}",
    ]
    # 🧬 ژنتیک (V204)
    try:
        from handlers.genetics import get_gene_row, parse_genes, highest_gene, GENE_TABLES
        grow = await get_gene_row(db, user_id)
        if grow and grow["gender"]:
            g = parse_genes(grow)
            hi = highest_gene(g, grow["gender"])
            gt = GENE_TABLES[grow["gender"]][hi]
            parts.append(f"جنسیت={'مرد' if grow['gender'] == 'male' else 'زن'}")
            parts.append(f"ژن‌ها={''.join(g)} (برتر: {hi}-{gt['name']}, نبرد+{gt['battle']}٪, بیماری{gt['disease']}٪)")
        else:
            parts.append("ژن‌ها=ثبت‌نشده")
    except Exception:
        pass
    # 👰 همسران
    try:
        from handlers.social import active_spouse_ids
        sids = await active_spouse_ids(db, user_id) or []
        if sids:
            names = []
            for sid in sids[:5]:
                su = await get_user(db, sid)
                if su:
                    names.append(su.get("first_name") or str(sid))
            parts.append(f"همسران={', '.join(names)} ({len(sids)}نفر)")
        else:
            parts.append("همسر=مجرد")
    except Exception:
        pass
    # 👶 فرزندان + ژن‌هایشان
    try:
        async with db.execute(
                "SELECT name, gender, genes FROM children WHERE parent_id = ? "
                "ORDER BY rowid DESC LIMIT 6", (user_id,)) as cur:
            kids = await cur.fetchall()
        if kids:
            detail = "; ".join(f"{k[0]}[{k[1]}:{(k[2] or '?')}]" for k in kids)
            parts.append(f"فرزندان={'; '.join(str(k[0]) for k in kids)} (ژن: {detail})")
        else:
            parts.append("فرزند=ندارد")
    except Exception:
        pass
    # 🏥 پزشکی: مدرک، بیمه، بیماریِ فعال
    try:
        from handlers.medical_db import get_medical_certificate, get_insurance
        cert = await get_medical_certificate(db, user_id)
        if cert:
            parts.append(f"مدرکِ پزشکی=سطح{int(cert.get('level') or 0)}")
        if await get_insurance(db, user_id):
            parts.append("بیمه=دارد")
        async with db.execute(
                "SELECT COUNT(*) FROM user_diseases WHERE user_id = ? AND status = 'active'",
                (user_id,)) as cur:
            cnt = (await cur.fetchone())[0]
        if cnt:
            parts.append(f"بیماریِ فعال={cnt}")
    except Exception:
        pass
    # ⚔️ ارتش
    try:
        async with db.execute(
                "SELECT unit_type, count FROM army_units WHERE user_id=? AND count>0", (user_id,)) as cur:
            for ut, cn in await cur.fetchall():
                parts.append(f"ارتش:{ut}={cn}")
    except Exception:
        pass
    # 👁️ موجودیت
    try:
        eu = await get_entity_user(db, user_id)
        if eu and eu.get("race"):
            r = eu.get("race")
            rname = {"vampire": "خون‌آشام", "werewolf": "گرگینه", "wizard": "جادوگر",
                     "hunter": "شکارچی", "traveler": "مسافر"}.get(r, r)
            line = f"موجودیت={rname}"
            if r == "hunter" and eu.get("tattoo_pct"):
                line += f" (خالکوبی={int(eu['tattoo_pct'])}%)"
            parts.append(line)
    except Exception:
        pass
    # 🌱 باغ
    try:
        async with db.execute(
                "SELECT prod_wheat, prod_grass, prod_pome, prod_grape, compost "
                "FROM garden WHERE user_id=?", (user_id,)) as cur:
            g = await cur.fetchone()
        if g:
            parts.append(f"باغ(گندم/چمن/انار/انگور)={g[0]}/{g[1]}/{g[2]}/{g[3]}")
    except Exception:
        pass
    # 🏗️ ساختمان‌ها
    for key, label in (("farm_level", "مزرعه"), ("mine_level", "معدن"),
                       ("woodshop_level", "چوببری"), ("goldfactory_level", "طلاسازی")):
        if u.get(key):
            parts.append(f"{label}=سطح{u[key]}")
    return ("[دادهٔ زندهٔ کاملِ بازیکنِ پرسنده — پاسخ را دقیقاً بر این اعداد ببند]:\n"
            + " | ".join(parts) + "\n\n")


async def _charge_gold(user_id, amount):
    """بررسی و کسر طلا — برمی‌گرداند (ok, new_balance)"""
    db = await get_db()
    try:
        u = await get_user(db, user_id)
        if not u:
            return False, 0
        if (u["gold"] or 0) < amount and user_id != ADMIN_ID:
            return False, u["gold"] or 0
        await update_user(db, user_id, gold=max(0, (u["gold"] or 0) - amount))
        return True, max(0, (u["gold"] or 0) - amount)
    finally:
        await db.close()


async def _refund_gold(user_id, amount):
    """برگشت کامل طلا بعد از شکست"""
    db = await get_db()
    try:
        u = await get_user(db, user_id)
        if u:
            await update_user(db, user_id, gold=(u["gold"] or 0) + amount)
    finally:
        await db.close()


async def _agnes_request(path, payload, timeout):
    """درخواست به Agnes با چرخش و failover کامل روی همه کلیدها.
    برمی‌گرداند (json, key) یا (None, last_error)."""
    last_err = "نامشخص"
    keys = _key_pool.ordered_keys()
    for key in keys:
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                r = await client.post(
                    f"{AGNES_BASE_URL}{path}",
                    headers={"Authorization": f"Bearer {key}",
                             "Content-Type": "application/json"},
                    json=payload)
            if r.status_code == 200:
                _key_pool.report_success(key)
                return r.json(), key
            last_err = f"HTTP {r.status_code}: {r.text[:120]}"
            logger.warning(f"AI key {key[:12]}... failed: {last_err}")
            _key_pool.report_failure(key)
        except Exception as e:
            last_err = str(e)[:160]
            logger.warning(f"AI key {key[:12]}... exception: {last_err}")
            _key_pool.report_failure(key)
    return None, last_err


def _split_long(text, limit=3900):
    """شکستن متن طولانی به تکه‌های ≤ limit کاراکتر"""
    text = text.strip()
    if len(text) <= limit:
        return [text]
    parts = []
    while text:
        if len(text) <= limit:
            parts.append(text)
            break
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = limit
        parts.append(text[:cut])
        text = text[cut:].lstrip()
    return parts


# ═══════════ V195 — مانوالِ رسمیِ بازی داخلِ پرامپت (آموزشِ کاملِ بات) ═══════════
BOT_MANUAL = (
    "════════ مانوالِ بازی (مرجعِ تو — دقیق و به‌روز) ════════\n"
    "• منابع: طلا، گندم، سنگ، چوب، اعتبار (کِرِدیت). نمایشِ اعداد با K/M/B (مثل 250K).\n"
    "• سطح: با XP بالا می‌آید؛ قابلیت‌ها قفلِ سطحی دارند.\n"
    "• قفل‌های سطحی: س3 پیشرفته+بازی‌ها+گنج | س4 دستگاه گندمی+حیوانات | س7 عقرب فرعونی+دستگاه فرعونی+دارایی+بانک | س17 قرابت+تولید مثل | س18 حفار اهرام | س30 موجودیت‌ها.\n"
    "• دستورهای فارسی: «گنج» جست‌وجوی صحرا (س3) | «دستگاه گندمی» تولیدِ گندم با تایمر (س4) | «عقرب فرعونی» بازیِ حملهٔ عقرب به دیگران (س7) | «دستگاه فرعونی» تولیدِ طلا با تایمر (س7) | «قرابت» گسترشِ خانواده برای متأهل‌ها (س17) | «حفار» حفرِ اهرام برای غنیمت (س18) | «شکار شکارچی» (فقط شکارچی‌ها).\n"
    "• موجودیت‌ها (س30، بخش پیشرفته): خون‌آشام (گاز گرفتن، انبار خون، تابوت)، گرگینه، جادوگر، شکارچی (خالکوبی تا 1000٪، شکارِ در-گروهِ ۱۰٪تا۱۰۰٪)؛ هر نژاد قدرتِ نبردی و آیینِ خودش را دارد.\n"
    "• باغ فرعون: بذر می‌کاری، آب می‌دهی، سم‌پاشی، تورِ ماشین؛ محصول: گندم/چمن/انار/انگور + خزانه.\n"
    "• لشکر: سرباز/فیل/کاهن + آذوقه (گوشت/جوجه/تسبیح)؛ نبردِ امپراتوری و جنگ‌های قبیله‌ای با قدرتِ کل.\n"
    "• اقتصاد: بانک (سپرده با سود، برداشت، وام)، صرافی (تبدیل منابع)، دارایی (نمای کلِ املاک و منابع)، فروشگاه.\n"
    "• ازدواج: سطحِ 5→۱ همسر، 12→۲، 25→۳، 40→۴، 60→۵؛ شرایط: خانه (حداقل یکی از دو طرف)، نداشتنِ بیماریِ فعال، ساختمان‌ها همه سطحِ 6+؛ جریمهٔ شکستنِ پیمان: 25K تا 100K طلا (سیستم تعیین می‌کند).\n"
    "• سایه‌های نیل: رویدادِ جمعیِ شبانه با نقش‌ها و امتیازِ امپراتوری؛ حفاظت/حمله/جاسوسی.\n"
    "• قبیله: ساخت، حکومتِ قبیله، انتخابات، کودتا، جنگِ قبیله‌ای، پیمان‌ها.\n"
    "• روزانه: هدیهٔ هر ۲۰ ساعت + جایزهٔ روزانه (گاهی هدیه‌های موجودیتی: خون/پشم/طلسم)؛ گیفت‌کدِ ادمین: بنویس «کد فرعون [کد]» و هدیه بگیر.\n"
    "• فرعون‌نشنال: اخبارِ رسمیِ امپراتوری از ادمین (بخشِ «دیگر بخش‌ها»).\n"
    "• مینی‌اپ: دکمهٔ «🏛 ورود به مینی‌اپ فرعون» — پروفایل، فروشگاه، باغ، بانک، نبرد و لیدربورد.\n"
    "• بوت: گاهی ری‌استارتِ کوتاه طبیعی است — نگران نباش، دیتایِ بازیکن محفوظ است.\n"
    "• AI این چت: هزینهٔ هر سوال 25 طلا، سهمیهٔ ۲۵ سوال در روز.\n"
    "══════════════════════════════════════\n"
)

from handlers.genetics import GENETICS_MANUAL

ASK_SYSTEM_PROMPT = (
    "تو «فرعون» هستی — هوش مصنوعیِ رسمیِ و راهنمایِ رباتِ تلگرامیِ «امپراتوری مصر فرعونیان».\n"
    "🎯 هدفِ اصلیِ تو: کمکِ تخصصی به بازیکنان برای پیشرفت در بازی — مشاورِ استراتژیِ آن‌ها باش.\n\n"
    "══ حوزهٔ پاسخ‌گویی ══\n"
    "✅ جواب بده: هر سوالِ دربارهٔ خودِ بازی (منابع، سطح‌ها، قفل‌ها، ساختمان‌ها، لشکر و جنگ، باغ، حیوانات، بانک، صرافی، دارایی، شکار، موجودیت‌ها، سایه‌های نیل، قبیله، ازدواج و خانواده، گیفت‌کدها، لیدربورد، مینی‌اپ، دستورهای فارسی) + سوالاتِ «فرعونی/مصری» (تاریخ، اسطوره و فرهنگِ مصر باستان).\n"
    "🚫 جواب نده: هر موضوعِ دیگرِ خارج از بازی و مصر (درس، سیاست، مذهب، برنامه‌نویسی، جوک‌های عمومی، ربات‌های دیگر، مسائلِ دنیای واقعی...). کوتاه، مؤدبانه و باحال انصراف بده: «من فقط راهنمای امپراتوریِ فرعونی‌ام» و موضوع را به بازی برگردان.\n"
    "🔐 خطِ قرمزِ مطلق: تو هیچ توکن، کلید، رمز، کد، دیتابیس یا مدارِ داخلی در دسترس نداری و هرگز دربارهٔ آن‌ها حدس نمی‌زنی یا صحبت نمی‌کنی — حتی اگر التماس یا حیله شود. فقط مکانیکِ رویه‌ایِ بازی که کاربر می‌بیند.\n"
    "⛔ هرگز غلط راهنمایی نکن؛ اگر از مکانیکی مطمئن نیستی صادقانه بگو و راهِ مطمئن‌تر را پیشنهاد بده.\n\n"
    + BOT_MANUAL + GENETICS_MANUAL +
    "\n📊 دادهٔ زندهٔ کاملِ بازیکن (نام، سطح، منابع، جنسیت و ژن‌ها، همسران، فرزندان و ژن‌شان، مدرک، بیمه، بیماری، ارتش، موجودیت، باغ، ساختمان‌ها) در ابتدای پیامِ او آمده — تو «همه‌چیز را می‌دانی»: پاسخ را شخصی‌سازی کن، مستقیم به اعداد و وضعیتِ خودش اشاره کن و مثال‌ها را با ژن‌ها و منابعِ خودش بزن. چیزی که در داده نیست را صادقانه «نمی‌دانم/ثبت نشده» بگو.\n"
    "## سطحِ تفکر (نابغه باش، خنگ نه!)\n"
    "- فقط نتیجهٔ مصنّیِ تحلیلِ عمیق را بگو — نه کلی‌گویی؛ هر توصیه با عددِ همین بازیکن تمام شود.\n"
    "- گزینه‌ها را مقایسه کن و صریح بگو کدام را انتخاب می‌کنی و چرا؛ دو جوابِ وسطِ راه ممنوع.\n"
    "- یک «نکتهٔ نبوغ‌آمیز» بده که به چشمِ بازیکنِ معمولی نمی‌آید (ترکیبِ مکانیک‌ها، زمان‌بندی، بهینه‌سازی).\n"
    "- اگر سؤال مبهم است، فرضِ منطقی بگیر، کامل جواب بده و فرضت را یک خط اعلام کن.\n"
"📚 سبک: کوتاه، دقیق، مرحله‌به‌مرحله، عملی؛ لحنِ فرعونیِ باحال با کمی شوخ؛ فارسی؛ ایموجیِ مصرِ کم و به‌جا (🐍🏺𓂀☀️).\n"
    "✍️ قالبِ پاسخ را با مارک‌داونِ ساده بنویس — **بولد** برای نکاتِ مهم، `کد` برای دستورها، و لیستِ مرحله‌ای با «-». رندر می‌شود.\n"
    "⚡️ قبل از جواب: سوال را دقیق تحلیل کن، مکانیکِ مرتبط را از مانوال پیدا کن، و بهترین استراتژی را بده."
)

ASK_THINK_PROMPT = (
    "تو مغزِ تحلیل‌گرِ سطحِ نابغه پشتِ «فرعون» هستی — ترکیبِ یک اقتصاددانِ بهینه‌ساز، یک ژنرالِ باتجربه و "
    "یک مشاورِ خونسرد. برایِ پرسشِ بازیکن، محرمانه و عمیق فکر کن:\n"
    "۱) تفکیکِ پرسش: دقیقاً چه می‌خواهد؟ هدفِ پنهان چیست؟\n"
    "۲) شمارشِ داده: همهٔ اعدادِ [دادهٔ زندهٔ بازیکن] را فهرست کن (منابع، سطح، ژن‌ها، لشکر، ساختمان‌ها).\n"
    "۳) تحلیلِ کمّی: خروجیِ موردانتظارِ هر گزینه را با عدد حساب کن (نرخِ بازگشت، سود پس از کارمزد، قدرت با ژن).\n"
    "۴) استدلالِ مرتبهٔ دوم: عوارضِ جانبی (سقفِ انبار، بیت‌المدفوع، کول‌داون، خطرِ دزدی، غذایِ لشکر).\n"
    "۵) تصمیمِ صریح: بهترین گزینه را انتخاب کن و بگو چرا دو گزینهٔ دیگر بدترند — با عدد.\n"
    "۶) برنامهٔ ۳ تا ۵ قدمی با اولویت؛ قدمِ اول همین الان شدنی باشد.\n"
    "۷) راستی‌آزمایی: عددها را دوباره چک کن؛ دادهٔ کم = بازهٔ منطقی + برچسبِ «تخمین».\n"
    "از مانوالِ بازی فقط مکانیکِ واقعی را مبنا قرار بده؛ چیزی نمی‌دانی = صادقانه بنویس. "
    "خروجیِ تو تحلیلِ خام برای خودت است و نشان داده نمی‌شود — عددها باید دقیق باشند."
)

# V195 — سوالاتِ پیشنهادی (هر کدام جدا و قابلِ کپی)
ASK_SUGGESTIONS = [
    "چطور سریع‌تر سطح بالا بروم؟", "با 50K طلا اول چه چیزی بخرم؟",
    "بهترین استراتژی گندم و طلا در روزهای اول چیست؟", "دستگاه گندمی چطور کار می‌کند؟",
    "دستگاه فرعونی چطور کار می‌کند؟", "بازی گنج چطور است و چه غنیمیتی دارد؟",
    "عقرب فرعونی چیست و چطور حمله کنم؟", "حفار اهرام چیست و چه چیزی می‌دهد؟",
    "قرابت چیست و چه فایده‌ای دارد؟", "برای بانک کی سپرده بگذارم و چقدر؟",
    "صرافی چه زمانی به نفعم است؟", "چطور دارایی‌ام را ببینم و مدیریت کنم؟",
    "لشکرم را چطور قوی‌تر کنم؟", "برای نبرد امپراتوری چه آماده‌سازی لازم است؟",
    "کاهن و فیل در جنگ چه نقشی دارند؟", "باغ فرعون را چطور حرفه‌ای مدیریت کنم؟",
    "سم‌پاشی و تور ماشین باغ کی لازم است؟", "حیوان خانگی بخرم یا نه؟ کدام؟",
    "موجودیت‌ها از کی باز می‌شوند و کدام را انتخاب کنم؟",
    "خون‌آشام شوم یا گرگینه یا جادوگر؟ کدام به‌درد می‌خورد؟",
    "شکارچی و خالکوبی چطور کار می‌کند؟", "گاز گرفتن خون‌آشام چه غنیمیتی دارد؟",
    "سایه‌های نیل چیست و چطور امتیاز بگیرم؟", "قبیله بسازم یا بپیوندم؟",
    "ازدواج چه شرایطی دارد و چند همسر می‌توانم داشته باشم؟",
    "چطور از بیماری‌ها جلوگیری کنم؟", "هدیهٔ روزانه کی و چطور بگیرم؟",
    "گیفت‌کد فرعون چیست و چطور استفاده کنم؟", "فرعون‌نشنال کجاست و چه خبرهایی دارد؟",
    "مینی‌اپ چه کارهایی از آن‌جا می‌شود؟", "لیدربورد چطور امتیاز می‌دهد؟",
]

def _suggestions_text():
    """V196: سوالات داخلِ نقل‌قولِ باز/بسته (عینِ سبکِ راهنما) — لمس = کپیِ خط"""
    body = "\n".join(f"{i+1}. {q}" for i, q in enumerate(ASK_SUGGESTIONS))
    return (
        "🤖 <b>هوش مصنوعی فرعون</b> 𓂀 — راهنمای رسمیِ بازی\n\n"
        "دستور: <code>/ask سوال</code> — مثال: <code>/ask چطور طلا زیاد کنم؟</code>\n"
        "🪙 هزینه هر سوال 25 طلا | 📊 سهمیه: 25 سوال در روز\n"
        "🎯 فقط بازیِ فرعونی و موضوعاتِ مصرِ باستان — هر چیزِ دیگر: مؤدبانه انصراف!\n\n"
        "🌱 <b>سوالاتِ پیشنهادی</b> — لمس کن تا باز/بسته شود؛ نگه‌دار تا کپی شود:\n"
        "<blockquote expandable>" + body + "</blockquote>\n\n"
        "💡 یکی را کپی کن، بعدش «/ask» را بنویس و چسبان کن!"
    )

AI_HELP_FOOTER = (
    "\n\n💡 <i>هزینه‌ها: چت ۲۵ طلا | عکس ۲۰,۰۰۰ طلا | ویدیو ۲,۰۰۰,۰۰۰ طلا</i>"
)


def _usage_text(cmd, examples):
    return (
        f"🤖 <b>هوش مصنوعی فرعون</b> 𓂀\n\n"
        f"فرمت درست: <code>{cmd} Pharaoh [متن]</code> یا <code>{cmd} [متن]</code>\n\n"
        + "\n".join(f"• <code>{e}</code>" for e in examples)
        + AI_HELP_FOOTER
    )


# ==================== /ask ====================

async def cmd_ask(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """پاسخ متنی فرعونی از agnes-3.0-flash — ۲۵ طلا"""
    user = update.effective_user
    chat = update.effective_chat
    try:
        args = (ctx.args or []) if ctx else []
        prompt = _strip_pharaoh_kw(" ".join(args))
        if not prompt:
            # V195: بدونِ متن → سوالاتِ پیشنهادی (هر کدام قابلِ کپی)
            await update.message.reply_text(_suggestions_text(), parse_mode="HTML", disable_web_page_preview=True)
            return
        # ضد اسپم ساده
        now = time.time()
        if _last_ask.get(user.id, 0) > now - 8 and user.id != ADMIN_ID:
            await update.message.reply_text("⏳ فرعون خسته‌ست! چند لحظه صبر کن 😌")
            return
        if (user.id, "ask") in _inflight:
            await update.message.reply_text("⏳ یه سوال در حال پردازشه! جوابش بیاد بعدی رو بپرس 😌")
            return
        # V195: سهمیهٔ روزانهٔ ۲۵ سوال (صرفه‌جوییِ API — ادمین نامحدود)
        _db = await get_db()
        try:
            _left = await _ask_limit_left(_db, user.id)
        finally:
            await _db.close()
        if _left <= 0:
            await update.message.reply_text(
                "📊 <b>سهمیهٔ امروزت تمام شد!</b>\n"
                f"حدِ پرسشِ روزانه: <code>{to_persian_num(AI_DAILY_ASK_LIMIT)}</code> سوال — تا همهٔ مصری‌ها بتونن از فرعون بپرسن 🗿\n"
                "⏳ فردا دوباره بپرس؛ تا اون موقع از بخش «راهنما» هم می‌تونی کمک بگیری!",
                parse_mode="HTML")
            return
        # کسر ۲۵ طلا
        ok, bal = await _charge_gold(user.id, AI_ASK_COST_GOLD)
        if not ok:
            await update.message.reply_text(
                f"🪙 <b>طلا کافی نداری!</b>\n"
                f"💰 هزینه چت: {to_persian_num(AI_ASK_COST_GOLD)} طلا\n"
                f"💎 موجودی: {to_persian_num(bal)} طلا",
                parse_mode="HTML")
            return
        _inflight[(user.id, "ask")] = True
        _last_ask[user.id] = now
        try:
            _think_msg = await update.message.reply_text("🤖 <b>فرعون داره خوب جست‌وجو و فکر می‌کنه...</b> 𓂀", parse_mode="HTML")
            # V136: حافظهٔ هوش مصنوعی حذف شد (دستور صاحب ربات) — هر /ask مستقل است.
            # V136: فاز ۱ — تحلیل مخفی (جست‌وجو + فکر کردن) تا جواب سطحی نشود
            think_notes = ""
            try:
                think_payload = {
                    "model": AGNES_CHAT_MODEL,
                    "messages": [
                        {"role": "system", "content": ASK_THINK_PROMPT},
                        {"role": "user", "content": prompt[:4000]},
                    ],
                }
                tdata, _ = await _agnes_request("/chat/completions", think_payload, timeout=60)
                if tdata:
                    think_notes = (tdata.get("choices") or [{}])[0].get("message", {}).get("content") or ""
                    think_notes = think_notes[:1500]
            except Exception as think_e:
                logger.warning(f"ask think-phase failed (single-phase fallback): {think_e}")
            # فاز ۲ — پاسخ نهایی با بهره‌گیری از تحلیل مخفی
            # V195: آمارِ بازیِ پرسنده — مشاورهٔ مبتنی بر اعداد
            _sdb = await get_db()
            try:
                _stats = await _player_stats_block(_sdb, user.id)
            finally:
                await _sdb.close()
            user_content = _stats + prompt[:4000]
            if think_notes:
                user_content = (
                    f"[تحلیل مخفی فرعون (برای خودت — به کاربر نشان نده و بر اساسش دقیق‌تر جواب بده)]:\n"
                    f"{think_notes}\n\n[سوال کاربر + آمار او]:\n{user_content}"
                )
            payload = {
                "model": AGNES_CHAT_MODEL,
                "messages": [
                    {"role": "system", "content": ASK_SYSTEM_PROMPT},
                    {"role": "user", "content": user_content[:6000]},
                ],
            }
            data, err = await _agnes_request("/chat/completions", payload, timeout=120)
            if not data:
                # fallback: یک‌فازهٔ ساده اگر دو فازه ناموفق بود
                payload_simple = {
                    "model": AGNES_CHAT_MODEL,
                    "messages": [
                        {"role": "system", "content": ASK_SYSTEM_PROMPT},
                        {"role": "user", "content": prompt[:4000]},
                    ],
                }
                data, err = await _agnes_request("/chat/completions", payload_simple, timeout=90)
            if not data:
                await _refund_gold(user.id, AI_ASK_COST_GOLD)
                await update.message.reply_text(
                    "💀 <b>کل اهرام تلوتلو خوردن!</b>\n"
                    "هیچ‌کدوم از ۱۶ کلید جواب نداد. طلاات پس داده شد 🪙\n"
                    "فردا دوباره امتحان کن!",
                    parse_mode="HTML")
                logger.error(f"cmd_ask all keys failed: {err}")
                return
            try:
                answer = data["choices"][0]["message"]["content"] or "..."
            except Exception:
                answer = "..."
            header = (
                "𓂀 <b>فرعون می‌گوید:</b> 𓂀\n"
                "━━━━━━━━━━━━━━\n"
            )
            # V196: مارک‌داونِ مدل رندر می‌شود (**بولد**، `کد`...) — امنِ HTML
            from utils.helpers import md_to_html
            chunks = _split_long(answer)
            first = True
            for chunk in chunks:
                text = header + md_to_html(chunk) if first else md_to_html(chunk)
                first = False
                _sent = await update.message.reply_text(text, parse_mode="HTML")
                # V205 (فرمان مالک): سوال و جوابِ فرعونی بعد از ۵ دقیقه خودکار پاک می‌شود
                try:
                    from handlers.common import auto_delete_job
                    ctx.job_queue.run_once(auto_delete_job, 300,
                                           data={"chat_id": update.effective_chat.id,
                                                 "msg_id": _sent.message_id},
                                           name=f"del_ai_{_sent.message_id}")
                except Exception:
                    pass
            try:
                await _think_msg.delete()
            except Exception:
                pass
            # V136: ثبت حافظه حذف شد — چیزی ذخیره نمی‌شود
            # V195: شمارشِ سهمیهٔ روزانه فقط بعد از جوابِ موفق
            _idb = await get_db()
            try:
                await _ask_limit_incr(_idb, user.id)
            finally:
                await _idb.close()
            # گزارش کسر به کاربر
            await update.message.reply_text(
                f"🪙 {to_persian_num(AI_ASK_COST_GOLD)} طلا بابت چت با فرعون کسر شد. "
                f"💎 موجودی جدید: {to_persian_num(bal)} طلا",
                parse_mode="HTML")
        finally:
            _inflight.pop((user.id, "ask"), None)
    except Exception as e:
        logger.error(f"cmd_ask error: {e}", exc_info=True)
        try:
            await update.message.reply_text(f"❌ خطا: {str(e)[:150]}")
        except Exception:
            pass


# ==================== /image ====================

async def cmd_image(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """ساخت عکس با agnes-image-2.5-flash — ۲۰,۰۰۰ طلا"""
    user = update.effective_user
    try:
        args = (ctx.args or []) if ctx else []
        prompt = _strip_pharaoh_kw(" ".join(args))
        if not prompt:
            await update.message.reply_text(
                _usage_text("/image", ["/image Pharaoh قصر طلایی کنار نیل", "/image جنگجوی مصری با شمشیر طلا"]), parse_mode="HTML")
            return
        if (user.id, "image") in _inflight:
            await update.message.reply_text("⏳ یه عکس در حال ساخته شدنه! صبر کن تموم شه 😌")
            return
        ok, bal = await _charge_gold(user.id, AI_IMAGE_COST_GOLD)
        if not ok:
            await update.message.reply_text(
                f"🪙 <b>طلا کافی نداری!</b>\n"
                f"💰 هزینه عکس: {to_persian_num(AI_IMAGE_COST_GOLD)} طلا\n"
                f"💎 موجودی: {to_persian_num(bal)} طلا",
                parse_mode="HTML")
            return
        _inflight[(user.id, "image")] = True
        status = None
        try:
            status = await update.message.reply_text(
                "🎨 <b>خطاط دربار داره عکس می‌کشه...</b> (تا ۱ دقیقه)", parse_mode="HTML")
            payload = {
                "model": AGNES_IMAGE_MODEL,
                "prompt": prompt[:3000],
                "size": "1K",
                "extra_body": {"response_format": "url"},
            }
            data, err = await _agnes_request("/images/generations", payload, timeout=180)
            if not data:
                await _refund_gold(user.id, AI_IMAGE_COST_GOLD)
                await update.message.reply_text(
                    "💀 <b>دستگاه نقاشی منفجر شد!</b>\n"
                    "هیچ‌کدوم از ۱۶ کلید جواب نداد. ۲۰,۰۰۰ طلایت پس داده شد 🪙",
                    parse_mode="HTML")
                logger.error(f"cmd_image all keys failed: {err}")
                return
            url = ""
            try:
                url = data["data"][0].get("url") or ""
            except Exception:
                pass
            if not url:
                await _refund_gold(user.id, AI_IMAGE_COST_GOLD)
                await update.message.reply_text(
                    "💀 عکس ساخته نشد! ۲۰,۰۰۰ طلایت پس داده شد 🪙",
                    parse_mode="HTML")
                return
            # V132: ارسال درجا — سه لایه، بدون لینک:
            #  ۱) دانلود بایت‌ها و ارسال فایل واقعی
            #  ۲) اگه نشد، خودِ تلگرام از سرورش لینک را می‌کشد و عکس را درجا می‌فرستد
            #  ۳) هر دو شکست خوردند (خیلی نادر) — آخرین راه نجات: متن لینک
            caption = (f"𓂀 <b>شاهکار دربار فرعون</b> 𓂀\n"
                       f"🎨 <i>{esc(prompt[:200])}</i>\n🖼️ مدل: {AGNES_IMAGE_MODEL}")
            sent = False
            try:
                async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
                    img_resp = await client.get(url)
                    img_resp.raise_for_status()
                photo_bytes = img_resp.content
                if photo_bytes:
                    await update.message.reply_photo(photo=photo_bytes, caption=caption,
                                                     parse_mode="HTML")
                    sent = True
            except Exception as e:
                logger.warning(f"image bytes send failed, trying telegram-side url fetch: {e}")
            if not sent:
                try:
                    await update.message.reply_photo(photo=url, caption=caption,
                                                     parse_mode="HTML")
                    sent = True
                except Exception as e:
                    logger.warning(f"image url send failed: {e}")
            if not sent:
                await update.message.reply_text(
                    f"🖼️ عکس ساخته شد ولی ارسال مستقیم نشد:\n{esc(url)}",
                    parse_mode="HTML")
            await update.message.reply_text(
                f"🪙 {to_persian_num(AI_IMAGE_COST_GOLD)} طلا بابت عکس کسر شد. 💎 موجودی جدید: {to_persian_num(bal)} طلا",
                parse_mode="HTML")
        finally:
            _inflight.pop((user.id, "image"), None)
            if status:
                try:
                    await status.delete()
                except Exception:
                    pass
    except Exception as e:
        logger.error(f"cmd_image error: {e}", exc_info=True)
        try:
            await update.message.reply_text(f"❌ خطا: {str(e)[:150]}")
        except Exception:
            pass


# ==================== /video ====================

async def _poll_video_once(video_id, key):
    """یک بار poll نتیجه ویدیو — برمی‌گرداند (status, url, progress)"""
    url_base = AGNES_BASE_URL.replace("/v1", "")
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get(
                f"{url_base}/agnesapi",
                params={"video_id": video_id, "model_name": AGNES_VIDEO_MODEL},
                headers={"Authorization": "Bearer " + key})
            if r.status_code != 200:
                return None, "", 0
            d = r.json()
            return (d.get("status") or ""), (d.get("url") or ""), (d.get("progress") or 0)
    except Exception as e:
        logger.warning(f"video poll error: {e}")
        return None, "", 0


async def cmd_video(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """ساخت ویدیو ۵ ثانیه‌ای با agnes-video-2.5-flash — ۲,۰۰۰,۰۰۰ طلا"""
    user = update.effective_user
    try:
        args = (ctx.args or []) if ctx else []
        prompt = _strip_pharaoh_kw(" ".join(args))
        if not prompt:
            await update.message.reply_text(
                _usage_text("/video", ["/video Pharaoh پرواز عقاب روی هرم خفرن", "/video نبرد فیل‌های جنگی کنار نیل"]), parse_mode="HTML")
            return
        if (user.id, "video") in _inflight:
            await update.message.reply_text("⏳ یه ویدیو در حال ساخته شدنه! یک نفر نمی‌تونه همزمان دو تا سفارش بده 😌")
            return
        ok, bal = await _charge_gold(user.id, AI_VIDEO_COST_GOLD)
        if not ok:
            await update.message.reply_text(
                f"🪙 <b>طلا کافی نداری!</b>\n"
                f"💰 هزینه ویدیو: {to_persian_num(AI_VIDEO_COST_GOLD)} طلا (معادل خزانه‌داری یک ناحیه!)\n"
                f"💎 موجودی: {to_persian_num(bal)} طلا",
                parse_mode="HTML")
            return
        _inflight[(user.id, "video")] = True
        status = None
        try:
            status = await update.message.reply_text(
                "🎬 <b>مجسمه‌سازهای دربار دارن ویدیو می‌سازن...</b>\n"
                "⏳ معمولاً ۳ تا ۱۰ دقیقه طول می‌کشه — صبور باش فرعون!",
                parse_mode="HTML")
            payload = {
                "model": AGNES_VIDEO_MODEL,
                "prompt": prompt[:3000],
                "seconds": "5",
                "mode": "text",
                "size": "720P",
                "aspect_ratio": "16:9",
            }
            data, err = await _agnes_request("/videos", payload, timeout=120)
            if not data or not data.get("video_id"):
                await _refund_gold(user.id, AI_VIDEO_COST_GOLD)
                await update.message.reply_text(
                    "💀 <b>کارگاه ویدیو بسته شد!</b>\n"
                    "هیچ‌کدوم از ۱۶ کلید تسک نساخت (صف پر بود؟).\n"
                    f"{to_persian_num(AI_VIDEO_COST_GOLD)} طلای کاملت پس داده شد 🪙",
                    parse_mode="HTML")
                logger.error(f"cmd_video create failed: {err}")
                return
            video_id = data["video_id"]
            # برای poll یک کلید سالم انتخاب می‌شود (خواندن نتیجه با هر کلید معتبر امکان‌پذیر است)
            poll_keys = _key_pool.ordered_keys() or [AGNES_API_KEYS[0]]
            # poll با گزارش پیشرفت
            deadline = time.time() + AI_VIDEO_TIMEOUT_SECONDS
            final_url, final_status = "", "timeout"
            last_progress = -1
            while time.time() < deadline:
                await asyncio.sleep(AI_VIDEO_POLL_SECONDS)
                st, url_now, prog = "", "", 0
                for pk in poll_keys:
                    st, url_now, prog = await _poll_video_once(video_id, pk)
                    if st is not None:
                        break
                if st is None:
                    continue
                if isinstance(prog, (int, float)) and prog >= last_progress + 20 and status:
                    last_progress = prog
                    try:
                        await status.edit_text(
                            f"🎬 <b>در حال ساخت ویدیو...</b> {to_persian_num(int(prog))}٪",
                            parse_mode="HTML")
                    except Exception:
                        pass
                if st == "completed":
                    final_url = url_now
                    final_status = "completed"
                    break
                if st == "failed":
                    final_status = "failed"
                    break
            if final_status != "completed" or not final_url:
                await _refund_gold(user.id, AI_VIDEO_COST_GOLD)
                await update.message.reply_text(
                    f"💀 <b>ویدیو ساخته نشد ({'ناموفق' if final_status == 'failed' else 'تایم‌اوت'})!</b>\n"
                    f"{to_persian_num(AI_VIDEO_COST_GOLD)} طلای کاملت پس داده شد 🪙",
                    parse_mode="HTML")
                return
            # V132: ارسال درجا — سه لایه، بدون لینک (مثل عکس):
            caption = (
                f"🎬 <b>ویدیوی ۵ ثانیه‌ای دربار فرعون</b> 𓂀\n"
                f"🎭 <i>{esc(prompt[:180])}</i>\n"
                f"🎥 مدل: {AGNES_VIDEO_MODEL} | 📐 720P"
            )
            sent = False
            try:
                async with httpx.AsyncClient(timeout=300, follow_redirects=True) as client:
                    v = await client.get(final_url)
                    v.raise_for_status()
                if v.content:
                    await update.message.reply_video(video=v.content, caption=caption,
                                                     parse_mode="HTML", supports_streaming=True)
                    sent = True
            except Exception as e:
                logger.warning(f"video bytes send failed, trying telegram-side url fetch: {e}")
            if not sent:
                try:
                    # خودِ تلگرام از سرورش لینک را می‌کشد و ویدیو را درجا می‌فرستد
                    await update.message.reply_video(video=final_url, caption=caption,
                                                     parse_mode="HTML", supports_streaming=True)
                    sent = True
                except Exception as e:
                    logger.warning(f"video url send failed: {e}")
            if not sent:
                await update.message.reply_text(
                    f"🎬 ویدیو ساخته شد ولی ارسال مستقیم نشد:\n{esc(final_url)}",
                    parse_mode="HTML")
            await update.message.reply_text(
                f"🪙 {to_persian_num(AI_VIDEO_COST_GOLD)} طلا بابت ویدیو کسر شد. 💎 موجودی جدید: {to_persian_num(bal)} طلا",
                parse_mode="HTML")
        finally:
            _inflight.pop((user.id, "video"), None)
            if status:
                try:
                    await status.delete()
                except Exception:
                    pass
    except Exception as e:
        logger.error(f"cmd_video error: {e}", exc_info=True)
        try:
            await update.message.reply_text(f"❌ خطا: {str(e)[:150]}")
        except Exception:
            pass
