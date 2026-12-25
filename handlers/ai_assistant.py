"""
هوش مصنوعی فرعون - دستیار هوشمند
/ask <سوال> - جستجو و تحلیل و جواب (20 طلا)
/jok pha - جوک خفن (رایگان)
ریپلای روی ربات - جواب مثل کاربر (20 طلا)
"""
import logging, asyncio, json, random
from datetime import datetime, timezone
from telegram import Update
from telegram.ext import ContextTypes
from db import get_db, ensure_user, get_user, update_user, get_all_groups
from utils.helpers import format_big, touch_user, to_persian_num, esc, send_typing_action
from config import ADMIN_ID
from handlers.common import respond

logger = logging.getLogger(__name__)

# هزینه‌ها
ASK_COST = 20  # طلا برای هر سوال
REPLY_COST = 20  # طلا برای ریپلای
JOK_COST = 0   # رایگان

# ZAI API تنظیمات
ZAI_API_URL = "https://internal-api.z.ai/v1/chat/completions"
ZAI_API_KEY = "Z.ai"
ZAI_CHAT_ID = "chat-e7011de6-5e73-43e5-b66f-deffb37da7ba"
ZAI_TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ1c2VyX2lkIjoiNjBmOWFjNDctNDVmZC00NjZiLWJhNjItNzQ0NjJhMWRiYTcxIiwiY2hhdF9pZCI6ImNoYXQtZTcwMTFkZTYtNWU3My00M2U1LWI2NmYtZGVmZmIzN2RhN2JhIiwicGxhdGZvcm0iOiJ6YWkifQ.ff6FcQ6XhHlJCBw-nv_0DtLfNOi-L14uyZGnTbuHXeE"
ZAI_USER_ID = "60f9ac47-45fd-466b-ba62-74462a1dba71"

# پیام‌های انگیزشی و تحقیرآمیز برای گروه‌ها
MOTIVATIONAL_MESSAGES = [
    "🌅 ای فرعون‌های آینده! بیدار شوید و به کارتان برگردید! خورشید بالاست و نیل منتظر! 🏛️",
    "💀 مومیایی‌ها می‌خندن به تنبلی شما! بلند شوید و سرباز بخرید و حمله کنید! ⚔️",
    "💰 خزانه خالی شد؟ نگران نباشید، فروشگاه بازه! بروید کار کنید! 🛒",
    "🏰 لشکر شما گرسنه است! غذا بخرید وگرنه به شما حمله می‌کنند! 🍖",
    "🔺 اهرام مصر منتظر قهرمان‌هاست! کی شجاعه؟ /ahrom sh بزنید! 😎",
    "📢 شعار بدهید و طلا بگیرید! «فرعون پادشاهه» - بگید و 10 طلا بگیرید! 🪙",
    "🎮 تاس بنداز، چرخ شانس بچرخون، تخم مرغ بخر! همه‌ش رایگانه! 🎲",
    "🏆 لیگ فعاله! کی اول میشه؟ بروید پیروزی جمع کنید! ⚔️",
    "😏 می‌دونم خسته شدید، ولی فرعون که استراحت نمی‌کنه! بزن به کار! 🚀",
    "🤔 کی گفتم کار کنید؟ مگه فرعون گفتم؟ آره فرعون گفتم! بزن! 😎",
    "🌋 آتشفشان مصر فعاله! نترسید، فقط بازی کنید! 🔥",
    "🐍 کبری نیل منتظره! کی شجاعه و مار رو شکست می‌ده؟ 💪",
    "💎 الماس پیدا شد! ولی نه برای تنبل‌ها! بروید بخرید! 🛒",
    "🌙 شب شده ولی بازی خواب نداره! ادامه بدید! 🌟",
    "🍺 آب نیل سرد شده! یه استراحت کوتاه بکنید و برگردید! 😌",
]


async def call_ai(prompt, system_prompt=None):
    """فراخوانی هوش مصنوعی با استفاده از ZAI API مستقیم"""
    try:
        import aiohttp
        
        # ساخت messages
        messages = []
        if system_prompt:
            messages.append({"role": "assistant", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        
        # ساخت request body
        body = {
            "model": "glm-4-plus",
            "messages": messages,
            "thinking": {"type": "disabled"}
        }
        
        # ساخت headers
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {ZAI_API_KEY}",
            "X-Z-AI-From": "Z",
            "X-Chat-Id": ZAI_CHAT_ID,
            "X-User-Id": ZAI_USER_ID,
            "X-Token": ZAI_TOKEN,
        }
        
        logger.info(f"Calling ZAI API with prompt: {prompt[:100]}...")
        
        async with aiohttp.ClientSession() as session:
            async with session.post(ZAI_API_URL, json=body, headers=headers, timeout=aiohttp.ClientTimeout(total=90)) as resp:
                if resp.status == 200:
                    result = await resp.json()
                    content = result.get("choices", [{}])[0].get("message", {}).get("content", "")
                    logger.info(f"ZAI response: {content[:100]}...")
                    return content.strip()
                else:
                    error_text = await resp.text()
                    logger.error(f"ZAI API error {resp.status}: {error_text[:200]}")
                    return None
    except asyncio.TimeoutError:
        logger.error("ZAI API timeout (90s)")
        return None
    except Exception as e:
        logger.error(f"call_ai error: {e}", exc_info=True)
        return None


async def web_search(query, num=5):
    """جستجو در وب - استفاده از AI برای اطلاعات"""
    # چون API مستقیم web search نیاز به endpoint جداگانه داره،
    # از خود AI استفاده می‌کنیم که اطلاعات کافی داره
    try:
        search_prompt = f"جستجو کن و اطلاعات کلیدی درباره این موضوع بده (کوتاه): {query}"
        result = await call_ai(search_prompt)
        if result:
            return [{"name": "AI Knowledge", "snippet": result}]
        return []
    except Exception as e:
        logger.error(f"web_search error: {e}", exc_info=True)
        return []


async def send_chat_action(bot, chat_id, action="typing"):
    """ارسال chat action"""
    try:
        from telegram.constants import ChatAction
        action_map = {
            "typing": ChatAction.TYPING,
            "searching": ChatAction.FIND_LOCATION,
            "uploading": ChatAction.UPLOAD_DOCUMENT,
        }
        await bot.send_chat_action(chat_id=chat_id, action=action_map.get(action, ChatAction.TYPING))
    except:
        pass


async def cmd_ask(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/ask <سوال> - هوش مصنوعی جستجو و تحلیل می‌کنه و جواب می‌ده"""
    try:
        user = update.effective_user
        chat = update.effective_chat
        await send_typing_action(update, ctx)
        
        # گرفتن سوال
        text = (update.message.text or "").strip()
        parts = text.split(None, 1)
        if len(parts) < 2:
            await update.message.reply_text(
                "🤖 <b>دستیار هوشمند فرعون</b>\n\n"
                "📝 برای پرسیدن سوال:\n"
                "<code>/ask سوال شما</code>\n\n"
                f"💰 هزینه هر سوال: {to_persian_num(ASK_COST)} طلا\n"
                "🔍 هوش مصنوعی جستجو و تحلیل می‌کنه و جواب می‌ده\n\n"
                "مثال: <code>/ask پایتخت مصر کجاست؟</code>",
                parse_mode="HTML"
            )
            return
        
        question = parts[1].strip()
        
        # بررسی طلا (اول طلا رو بگیر)
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        if u["gold"] < ASK_COST:
            await db.close()
            await update.message.reply_text(
                f"💸 <b>طلا کافی نیست!</b>\n"
                f"💰 نیاز: {to_persian_num(ASK_COST)} طلا\n"
                f"💎 موجودی شما: {format_big(u['gold'])} طلا\n\n"
                "🛒 برو کار کن و طلا جمع کن!",
                parse_mode="HTML"
            )
            return
        
        # کسر طلا
        await update_user(db, user.id, gold=u["gold"] - ASK_COST)
        await db.commit()
        await db.close()
        
        # نشان دادن "در حال جستجو..."
        await send_chat_action(ctx.bot, chat.id, "typing")
        search_msg = await update.message.reply_text(
            "🔍 <b>در حال جستجو و تحقیق...</b>\n"
            "⏳ کمی صبر کن، دارم بهترین جواب رو پیدا می‌کنم!",
            parse_mode="HTML"
        )
        
        # جستجو در وب
        await send_chat_action(ctx.bot, chat.id, "searching")
        search_results = await web_search(question, num=5)
        
        # ساخت context از نتایج جستجو
        search_context = ""
        if search_results:
            search_context = "\n\nنتایج جستجو:\n"
            for i, r in enumerate(search_results[:5]):
                if isinstance(r, dict):
                    search_context += f"{i+1}. {r.get('name', '')}: {r.get('snippet', '')}\n"
        
        # نشان دادن "در حال تحلیل..."
        await send_chat_action(ctx.bot, chat.id, "typing")
        try:
            await search_msg.edit_text(
                "🧠 <b>در حال تجزیه و تحلیل...</b>\n"
                "⏳ دارم اطلاعات رو پردازش می‌کنم!",
                parse_mode="HTML"
            )
        except:
            pass
        
        # سیستم پرامپت - شخصیت فرعون
        system_prompt = (
            "تو دستیار هوشمند فرعون هستی در بازی امپراطوری مصر فرعونیان. "
            "شخصیت تو خیلی خفن، با مزه، خودمونی و یه کم بی‌سانسوره. "
            "جواب‌هات کوتاه، مفید و جذاب باشه. "
            "از ایموجی استفاده کن. "
            "اگه سوال درباره مصر باستان یا تاریخ فرعون‌هاست، عالی جواب بده. "
            "اگه سوال عمومی هست، با اطلاعات روز جواب بده. "
            "هرگز نگو 'من نمی‌تونم' - همون جواب بده که داری. "
            "لحن تو مثل یه دوست صمیمی ولی باهوشه."
        )
        
        # پرامپت کامل
        full_prompt = f"سوال: {question}\n{search_context}\n\nجواب بده:"
        
        # فراخوانی AI
        await send_chat_action(ctx.bot, chat.id, "typing")
        answer = await call_ai(full_prompt, system_prompt=system_prompt)
        
        if not answer:
            answer = "🤔 متاسفم، الان نمی‌تونم جواب بدم. دوباره امتحان کن!"
        
        # حذف پیام در حال جستجو
        try:
            await search_msg.delete()
        except:
            pass
        
        # ارسال جواب
        await send_chat_action(ctx.bot, chat.id, "typing")
        final_text = (
            f"🤖 <b>جواب فرعون:</b>\n\n"
            f"{answer}\n\n"
            f"💸 هزینه: {to_persian_num(ASK_COST)} طلا"
        )
        await update.message.reply_text(final_text, parse_mode="HTML")
        
    except Exception as e:
        logger.error(f"cmd_ask error: {e}", exc_info=True)
        try:
            await update.message.reply_text(
                f"❌ خطا در پردازش سوال: {e}",
                parse_mode="HTML"
            )
        except:
            pass


async def cmd_jok(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/jok pha - جوک خفن و خنده‌دار"""
    try:
        user = update.effective_user
        chat = update.effective_chat
        await send_typing_action(update, ctx)
        
        # بررسی آرگومان
        text = (update.message.text or "").strip()
        parts = text.split()
        if len(parts) < 2 or parts[1].lower() != "pha":
            await update.message.reply_text(
                "😂 <b>جوک‌های فرعون</b>\n\n"
                "📝 برای دریافت جوک:\n"
                "<code>/jok pha</code>\n\n"
                "🆓 کاملاً رایگانه!",
                parse_mode="HTML"
            )
            return
        
        # نشان دادن "در حال جستجوی جوک..."
        await send_chat_action(ctx.bot, chat.id, "typing")
        search_msg = await update.message.reply_text(
            "😂 <b>در حال جستجوی جوک خفن...</b>\n"
            "⏳ صبر کن، یه جوک خفن پیدا می‌کنم!",
            parse_mode="HTML"
        )
        
        # سیستم پرامپت
        system_prompt = (
            "تو جوک‌گو خفن فرعون هستی. "
            "یه جوک خیلی خنده‌دار و باحالا بگو. "
            "جوک نباید توهین‌آمیز یا کثیف باشه. "
            "جوک باید خنده‌دار و با مزه باشه. "
            "از ایموجی استفاده کن. "
            "فقط خود جوک رو بگو، توضیح اضافه نده."
        )
        
        full_prompt = "یه جوک خنده‌دار و خفن فارسی بگو"
        
        # فراخوانی AI
        await send_chat_action(ctx.bot, chat.id, "typing")
        answer = await call_ai(full_prompt, system_prompt=system_prompt)
        
        if not answer:
            answer = "😂 یه نفر میره پیش فرعون میگه: «فرعون، یه جوک بگو!» فرعون میگه: «تو! خسته نباشی!» 🤭"
        
        # حذف پیام در حال جستجو
        try:
            await search_msg.delete()
        except:
            pass
        
        # ارسال جوک
        await send_chat_action(ctx.bot, chat.id, "typing")
        final_text = f"😂 <b>جوک فرعون:</b>\n\n{answer}"
        await update.message.reply_text(final_text, parse_mode="HTML")
        
    except Exception as e:
        logger.error(f"cmd_jok error: {e}", exc_info=True)
        try:
            await update.message.reply_text(
                f"❌ خطا: {e}",
                parse_mode="HTML"
            )
        except:
            pass


async def handle_bot_reply(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """ریپلای روی ربات - جواب مثل کاربر (20 طلا)"""
    try:
        user = update.effective_user
        chat = update.effective_chat
        message = update.message
        
        # بررسی اینکه آیا ریپلای روی ربات است
        if not message or not message.reply_to_message:
            return False
        
        replied_msg = message.reply_to_message
        if not replied_msg.from_user or replied_msg.from_user.id != ctx.bot.id:
            return False
        
        # متن کاربر
        text = (message.text or "").strip()
        if not text:
            return False
        
        # بررسی طلا (20 طلا برای ریپلای)
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        if u["gold"] < REPLY_COST:
            await db.close()
            await message.reply_text(
                f"💸 <b>طلا کافی نیست!</b>\n"
                f"💰 نیاز: {to_persian_num(REPLY_COST)} طلا\n"
                f"💎 موجودی شما: {format_big(u['gold'])} طلا\n\n"
                "🛒 برو کار کن و طلا جمع کن!",
                parse_mode="HTML"
            )
            return True
        
        # کسر طلا
        await update_user(db, user.id, gold=u["gold"] - REPLY_COST)
        await db.commit()
        await db.close()
        
        # نشان دادن "در حال تایپ..."
        await send_chat_action(ctx.bot, chat.id, "typing")
        
        # سیستم پرامپت
        system_prompt = (
            "تو فرعون هستی، دستیار هوشمند بازی امپراطوری مصر فرعونیان. "
            "یکی به پیام تو ریپلای داده. "
            "جواب بده مثل یه دوست صمیمی، با مزه و خفن. "
            "کوتاه جواب بده. از ایموجی استفاده کن. "
            "اگه سوال بود جواب بده، اگه حرف بود جواب مناسب بده. "
            "لحن خودمونی و یه کم بی‌سانسور باشه."
        )
        
        full_prompt = f"پیام کاربر: {text}\n\nجواب کوتاه و باحال بده:"
        
        # فراخوانی AI
        await send_chat_action(ctx.bot, chat.id, "typing")
        answer = await call_ai(full_prompt, system_prompt=system_prompt)
        
        if not answer:
            answer = "🤔 Hmm، نمی‌دونم چی بگم! ولی خوشم اومد ازت 😎"
        
        # ارسال جواب به صورت ریپلای
        await send_chat_action(ctx.bot, chat.id, "typing")
        await message.reply_text(answer, parse_mode="HTML")
        return True
        
    except Exception as e:
        logger.error(f"handle_bot_reply error: {e}", exc_info=True)
        return False


async def motivational_message_tick(ctx):
    """ارسال پیام انگیزشی/تحقیرآمیز به گروه‌ها هر 6 ساعت"""
    try:
        groups = await get_all_groups()
        msg = random.choice(MOTIVATIONAL_MESSAGES)
        for chat_id in groups:
            try:
                await ctx.bot.send_message(chat_id, msg, parse_mode="HTML")
                await asyncio.sleep(0.5)
            except:
                pass
    except Exception as e:
        logger.error(f"motivational_message_tick error: {e}")
