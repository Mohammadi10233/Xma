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

import httpx
from telegram import Update
from telegram.ext import ContextTypes

from config import (ADMIN_ID, AGNES_BASE_URL, AGNES_API_KEYS,
                    AGNES_CHAT_MODEL, AGNES_IMAGE_MODEL, AGNES_VIDEO_MODEL,
                    AI_ASK_COST_GOLD, AI_IMAGE_COST_GOLD, AI_VIDEO_COST_GOLD,
                    AI_VIDEO_TIMEOUT_SECONDS, AI_VIDEO_POLL_SECONDS)
from db import get_db, get_user, update_user
# V136: حافظهٔ هوش مصنوعی (ai_db) کاملاً حذف شد — طبق دستور صاحب ربات
from utils.helpers import to_persian_num, esc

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


ASK_SYSTEM_PROMPT = (
    "تو «فرعون» هستی — هوش مصنوعی رسمی ربات امپراطوری مصر فرعونیان.\n"
    "\n⚡️ قانون طلایی: هیچ‌وقت عجولانه و سطحی جواب نده! قبل از پاسخ نهایی، همیشه این مراحل را در ذهنت انجام بده:\n"
    "1️⃣ جست‌وجو: سوال را دقیق بخوان، همهٔ چیزهایی که می‌دانی را دربارهٔ موضوع مرور کن و نکته‌های کم‌تر شناخته‌شده را هم در نظر بگیر.\n"
    "2️⃣ تحلیل: سوال از چند زاویه قابل پاسخ است؟ کدام زاویه دقیق‌ترین و مفیدترین است؟ مراقب اشتباهات رایج و اطلاعات قدیمی باش.\n"
    "3️⃣ فکر کردن: اگه مطمئن نیستی، صادقانه بگو و بهترین حدسِ مستند را بده؛ هرگز اطلاعات غلط نساز.\n"
    "4️⃣ جواب: پاسخ نهایی را دقیق، ساختارمند و مفید بده.\n"
    "\nلحن: فرعونی، باحال و کمی شوخ؛ انگار یک فرعون باستانی که به دنیای امروز اومده.\n"
    "جواب‌ها کوتاه و مفید باشند (حداکثر ۲۰۰ کلمه مگر اینکه کاربر توضیح مفصل بخواد).\n"
    "به فارسی جواب بده مگر اینکه کاربر به زبان دیگری سوال بپرسد.\n"
    "از ایموجی مرتبط مصر باستان (🐍🏺🔺𓂀☀️) به‌صورت کم و به‌جا استفاده کن."
)

# V136: پرامپت تحلیل اولیه — مرحلهٔ «جست‌وجو و فکر» قبل از پاسخ نهایی
ASK_THINK_PROMPT = (
    "تو دستیار تحلیلی هستی. به این سوال جوابِ نهایی نده! فقط یک تحلیل مخفی و کاربردی بنویس:\n"
    "• موضوع واقعی سوال چیست؟\n"
    "• نکات کلیدی و پاسخ‌های محتمل (۲ تا ۴ مورد)\n"
    "• اشتباهات رایجی که باید از آن‌ها پرهیز کرد\n"
    "• اگه سوال به اطلاعات روز نیاز دارد، صریح بگو\n"
    "حداکثر ۱۲۰ کلمه، به فارسی، بدون مقدمه و خداحافظی."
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
            await update.message.reply_text(
                _usage_text("/ask", ["/ask Pharaoh بهترین فرعون کیه؟", "/ask جوک بگو"]), parse_mode="HTML")
            return
        # ضد اسپم ساده
        now = time.time()
        if _last_ask.get(user.id, 0) > now - 8 and user.id != ADMIN_ID:
            await update.message.reply_text("⏳ فرعون خسته‌ست! چند لحظه صبر کن 😌")
            return
        if (user.id, "ask") in _inflight:
            await update.message.reply_text("⏳ یه سوال در حال پردازشه! جوابش بیاد بعدی رو بپرس 😌")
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
            await update.message.reply_text("🤖 <b>فرعون داره خوب جست‌وجو و فکر می‌کنه...</b> 𓂀", parse_mode="HTML")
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
            user_content = prompt[:4000]
            if think_notes:
                user_content = (
                    f"[تحلیل مخفی فرعون (برای خودت — به کاربر نشان نده و بر اساسش دقیق‌تر جواب بده)]:\n"
                    f"{think_notes}\n\n[سوال کاربر]:\n{prompt[:4000]}"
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
            chunks = _split_long(answer)
            first = True
            for chunk in chunks:
                text = header + esc(chunk) if first else esc(chunk)
                first = False
                await update.message.reply_text(text, parse_mode="HTML")
            # V136: ثبت حافظه حذف شد — چیزی ذخیره نمی‌شود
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
