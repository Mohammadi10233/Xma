# -*- coding: utf-8 -*-
"""V219 — هندلرهایِ بات: آزمایشگاهِ ژنتیک + وکیل + هرمِ کوچک + تولیدات +
فروشگاهِ جنگی + درختِ موجودیت + گردشگری (همه با دکمه‌هایِ فرمانِ مالک)"""
import asyncio
import json
import logging

from telegram import Update
from telegram.ext import ContextTypes

from db import get_db, get_user, update_user, ensure_user
from utils.keyboards import IKB, KB, safe_edit_or_reply, COLOR_GREEN, COLOR_BLUE, COLOR_RED, COLOR_YELLOW
from utils.helpers import touch_user, to_persian_num, esc
from handlers.common import respond
from handlers import adv219
from handlers.adv219 import RONAVISI_CD_H, TARJOME_CD_H, CLONE_CD_H  # V235: اعدادِ واقعیِ کول‌داون در منو

logger = logging.getLogger(__name__)


def _fa(n):
    return to_persian_num(int(n))


async def _lvl_of(db, uid):
    from db import get_player_level_safe
    from config import ADMIN_ID
    if int(uid) == int(ADMIN_ID):
        return 999  # فرعونِ اعظم — عبور از همهٔ گیت‌ها (فرمانِ مالک)
    try:
        return await get_player_level_safe(db, uid)
    except Exception:
        u = await get_user(db, uid)
        return int((u or {}).get("player_level") or 1)


# ═══════════ آزمایشگاهِ ژنتیک ═══════════
# V235 (فرمانِ مالک): بازطراحیِ خفن + رفعِ کرشِ «KB + KB» (ریشهٔ خطایِ آزمایشگاه!)
LAB_QUOTE = ("«زندگی یک نسخهٔ خطیِ ژنتیکی است؛ هر رونویسی درصدی خطا دارد — "
             "و همان خطاها هستند که سرنوشت را می‌سازند.» — سنگ‌نوشتهٔ درگاهِ آزمایشگاه 🗿")


async def lab219_menu_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    msgs = await asyncio.to_thread(adv219.deliver_all_jobs, uid)
    st = await asyncio.to_thread(adv219.lab_status, uid)
    if not st:
        await q.answer("کاربر پیدا نشد!", show_alert=True)
        return
    lines = [
        "🧬 <b>آزمایشگاهِ ژنتیکِ فرعونی</b> 🧬",
        "<i>اینجا ژنِ ثروت را می‌نویسیم، ترجمه می‌کنیم و همانند می‌سازیم 😌</i>",
        "",
        f"<blockquote expandable>{LAB_QUOTE}</blockquote>",
        "",
        f"💰 طلا: <b>{_fa(st['gold'])}</b> · 🏅 سطحِ تو: <b>{_fa(st['level'])}</b>",
    ]
    cds = []
    if st["cd_left_h"] > 0:
        cds.append(f"🧬 رونویسی: {_fa(st['cd_left_h'])} ساعت")
    if st["tarjome_cd_h"] > 0:
        cds.append(f"📜 ترجمه: {_fa(st['tarjome_cd_h'])} ساعت")
    if st["clone_cd_h"] > 0:
        cds.append(f"🧪 همانندسازی: {_fa(st['clone_cd_h'])} ساعت")
    if cds:
        lines.append("⏳ کول‌داونِ فعال — " + " · ".join(cds))
    lines.append("")
    for m in msgs:
        # V235: پیام‌هایِ تحویل خودشان HTML دارند (متنِ داخلیِ بات — بدونِ ورودیِ کاربر) — خام تزریق می‌شود
        lines.append(f"<blockquote expandable>{m}</blockquote>")
    if st["jobs"]:
        lines.append("🧾 <b>کارهایِ در-جریانِ آزمایشگاه:</b>")
        for j in st["jobs"][:8]:
            lines.append(f"   • <i>{esc(j['kind'])}</i>: {esc(str(j['note'])[:60])}")
        lines.append("")
    lines.append(
        "🧬 <b>رونویسی — Transcription</b> (لولِ ۲۱+)\n"
        "<i>RNAِ پیام‌رسان، نسخهٔ خامِ ثروتت را از DNA برمی‌دارد؛ ولی ویرایشگرِ خشن است:</i>\n"
        "   🗑 ۵۰٪ حذف · ⚠️ ۲۵٪ خطا · 🏛 ۱۰٪ بیت‌المال · 🧾 ۵٪ مالیات · 🔒 ۱۰٪ قفل با کدِ ۲۰ حرفی\n"
        f"   ⏱ ۷۰-۱۴۰ دقیقه · ⏳ کول‌داونِ {_fa(RONAVISI_CD_H)} ساعت\n")
    lines.append(
        "📜 <b>ترجمه — Translation</b> (لولِ ۲۲+)\n"
        "<i>ریبوزومِ فرعونی، رنایِ قفل‌شده را کدگشایی می‌کند — سطحِ دقتِ هر رنا هنگامِ ساختِ خودش قلم می‌خورد:</i>\n"
        "   🎲 سطحِ ۱: ۱٪ خطا (۵۰٪ شانس) · ۲: ۲٪ (۴۱٪) · ۳: ۴٪ (۲۹٪) · ۴: ۵٪ (۱۳٪) · ۵: رنا کلاً خراب می‌شود! (۲٪)\n"
        f"   ⏱ ۲۵-۶۰ دقیقه · ⏳ کول‌داونِ {_fa(TARJOME_CD_H)} ساعت · دکمه یا <code>/tarjome کد</code>\n")
    lines.append(
        "🧪 <b>همانندسازی — Replication</b> (لولِ ۲۵+)\n"
        "<i>هلیسِ دنا باز می‌شود و پنج ارزِ تو همانند می‌شوند — سطحِ خطایِ یاخته‌ها همان لحظه که دنا ساخته شود، خودکار رقم می‌خورد:</i>\n"
        "   🎲 سطحِ ۱: ۱٪ خطا (۵۵٪ شانس) · ۲: ۳٪ (۴۶٪) · ۳: ۶٪ (۳۹٪) · ۴: ۱۱٪ (۲۷٪) · ۵: ۱۵٪ (۱۲٪) · ۶: دنا می‌سوزد! (۴٪)\n"
        "   🗑 ۵۰٪ هدر · 🏛 ۳۰٪ بیت‌المال · 🧫 ۲۰٪ سهمِ تو\n"
        f"   ⏱ ۱۳۵-۲۴۴ دقیقه + 🔬 ۴۰ دقیقه بررسیِ یاخته‌ها · ⏳ کول‌داونِ {_fa(CLONE_CD_H)} ساعت\n")
    rows = [
        [IKB("🧬 رونویسی", "lab219_ronavisi", COLOR_YELLOW),
         IKB("📜 ترجمه‌هایِ آماده", "lab219_tarjome_pick", COLOR_GREEN)],
        [IKB("🧪 همانندسازی", "lab219_clone_1", COLOR_GREEN)],  # V236: سطحِ خودکار — طبق پرامپتِ مالک «فقط دکمه»
        [IKB("🛠 چطور طلا زیاد کنم؟", "howto_gold", COLOR_YELLOW)],  # V237 (پیشنهاد ۹)
        [IKB("🔙 ژنتیک", "med_genetics", COLOR_BLUE)],
    ]
    # V235fix: کرشِ «KB + KB» حذف شد — دکمهٔ برگشت داخلِ همان ردیف‌هاست
    await safe_edit_or_reply(q, "\n".join(lines), KB(rows))


async def lab219_ronavisi_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    r = await asyncio.to_thread(adv219.ronavisi_start, uid)
    await q.answer(r.get("msg", ""), show_alert=True)
    if r.get("ok"):
        await lab219_menu_cb(update, ctx)


async def lab219_tarjome_pick_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    picks = await asyncio.to_thread(adv219.tarjome_pick, uid)
    if not picks:
        await q.answer("هنوز رنایِ قفلِ آماده‌ای نداری — اول رونویسی کن و صبر کن!", show_alert=True)
        return
    # V236: سطحِ ترجمه از خودِ رنا می‌آید (خودکار) — مستقیم شروع می‌شود، بدونِ گامِ انتخابِ سطح
    rows = [[IKB(p["label"][:60], f"lab219_tgo_{p['id']}_1", COLOR_GREEN)] for p in picks[:6]]
    rows.append([IKB("🔙 آزمایشگاه", "lab219_menu", COLOR_BLUE)])
    await safe_edit_or_reply(q, "📜 <b>کدام رنا را ترجمه کنیم؟</b> 😌\n<i>ریبوزومِ فرعونی آماده است — بعد از انتخاب، سطحِ دقتِ ترجمه را می‌چینی</i>", KB(rows))


async def lab219_tlev_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, jid: int):
    q = update.callback_query
    rows = [
        [IKB("سطحِ ۱ — ریسکِ کم (۱٪/۵۰٪)", f"lab219_tgo_{jid}_1", COLOR_GREEN)],
        [IKB("سطحِ ۲ — (۲٪/۴۱٪)", f"lab219_tgo_{jid}_2", COLOR_GREEN)],
        [IKB("سطحِ ۳ — (۴٪/۲۹٪)", f"lab219_tgo_{jid}_3", COLOR_YELLOW)],
        [IKB("سطحِ ۴ — (۵٪/۱۳٪)", f"lab219_tgo_{jid}_4", COLOR_YELLOW)],
        [IKB("سطحِ ۵ — 💀 خرابیِ کامل با ۲٪", f"lab219_tgo_{jid}_5", COLOR_RED)],
        [IKB("🔙", "lab219_tarjome_pick", COLOR_BLUE)],
    ]
    await safe_edit_or_reply(q, "📜 <b>سطحِ ترجمه را انتخاب کن</b>\n<i>سطحِ بالاتر = خطایِ کمتر، ولی یک اشتباهِ ریبوزوم یعنی از دست رفتنِ همه‌چیز!</i>", KB(rows))


async def lab219_tgo_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, jid: int, lvl: int):
    q = update.callback_query
    uid = q.from_user.id
    r = await asyncio.to_thread(adv219.tarjome_start, uid, str(jid), lvl)
    await q.answer(r.get("msg", ""), show_alert=True)
    if r.get("ok"):
        await lab219_menu_cb(update, ctx)


async def lab219_clone_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, lvl: int):
    q = update.callback_query
    uid = q.from_user.id
    r = await asyncio.to_thread(adv219.hamanandsazi_start, uid, lvl)
    await q.answer(r.get("msg", ""), show_alert=True)
    if r.get("ok"):
        await lab219_menu_cb(update, ctx)


async def cmd_tarjome(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دستورِ /tarjome کد — ترجمه با انتخابِ سطحِ ۱"""
    user = update.effective_user
    db = await get_db()
    try:
        await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
    finally:
        await db.close()
    args = ctx.args or []
    code = args[0] if args else None
    r = await asyncio.to_thread(adv219.tarjome_start, user.id, code, 1)
    await update.message.reply_text(r.get("msg", "خطا"), parse_mode="HTML")
    if r.get("ok"):
        ctx.application.create_task(_deliver_later(user.id))


async def _deliver_later(uid):
    """وقتی کارِ آزمایشگاه تمام شد، خودش پیامِ نتیجه را می‌فرستد"""
    import time as _t
    for _ in range(int(60 * 4)):  # تا ۴ ساعت
        await asyncio.sleep(300)
        msgs = await asyncio.to_thread(adv219.deliver_all_jobs, uid)
        if msgs:
            try:
                await ctx_app.bot.send_message(int(uid), "\n\n".join(msgs), parse_mode="HTML")
            except Exception:
                pass
            return


ctx_app = {"bot": None}


def set_app(app):
    ctx_app["bot"] = app


# ═══════════ وکیل ═══════════
async def lawyer_menu_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    st = await asyncio.to_thread(adv219.lawyer_status, uid)
    if not st:
        await q.answer("کاربر پیدا نشد!", show_alert=True)
        return
    lines = ["⚖️ <b>دیوانِ وکلایِ امپراتوری — V219</b>\n",
             f"🎖 وضعیت: {'✅ وکیلِ رسمی' if st['is_lawyer'] else '⛔ مدرکِ وکیلی نداری'} · لولِ {_fa(st['level'])}\n",
             "📄 <b>مدرک وکیل شدن:</b> هر کاربرِ لولِ ۲۳+ با پرداختِ "
             f"{_fa(100000)} طلا + {_fa(100000)} گندم وکیلِ رسمی می‌شود.\n",
             "🧾 <b>شکایت:</b> روی پیامِ طرف ریپلای کن و بنویس <code>شکایت</code> + متن (حداکثر ۵۰۰ کاراکتر). "
             "وکیل‌ها جریمهٔ ارزی (سقفِ ۲۵۰K از هر ارز) از گناهکار به طرفِ مقابل تعیین می‌کنند؛ "
             "پرونده‌هایِ خطرناک به فرعونِ اعظم گزارش می‌شود 🗿",
             "🎁 هر بررسی: ۵-۲۰K طلا + گندم · لیدربوردِ ماهانه — نفرِ اول: "
             "175K طلا، 200K گندم، 20K سنگ و چوب، ۲۵۰ اعتبار، 2K XP\n"]
    if st["open_cases"]:
        lines.append("📂 <b>پرونده‌هایِ باز:</b>")
        for c in st["open_cases"][:6]:
            lines.append(f"   • #{c['id']} · کدِ {c['code']} — از {c['complainant']} علیه {c['accused']}: {esc((c['text'] or '')[:50])}")
        lines.append("")
    rows = []
    if st["is_lawyer"]:
        rows.append([IKB("📂 شکایت‌ها", "lawyer_cases", COLOR_GREEN),
                     IKB("📣 ارتباط با فرعونِ اعظم", "lawyer_escalate_info", COLOR_RED)])
    else:
        rows.append([IKB("📜 گرفتنِ مدرکِ وکیلی", "lawyer_join", COLOR_GREEN)])
    rows.append([IKB("📊 وضعیتِ من", "lawyer_my", COLOR_BLUE),
                 IKB("🏆 لیدربورد", "lawyer_lb", COLOR_YELLOW)])
    rows.append([IKB("🔙 پیشرفته", "advanced_menu", COLOR_BLUE)])
    await safe_edit_or_reply(q, "\n".join(lines), KB(rows))


async def lawyer_join_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    r = await asyncio.to_thread(adv219.lawyer_join, q.from_user.id)
    await q.answer(r.get("msg", ""), show_alert=True)
    if r.get("ok"):
        await lawyer_menu_cb(update, ctx)


async def lawyer_cases_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    st = await asyncio.to_thread(adv219.lawyer_status, uid)
    if not (st and st["is_lawyer"]):
        await q.answer("⚖️ فقط وکلایِ رسمی!", show_alert=True)
        return
    rows = []
    for c in st["open_cases"][:8]:
        rows.append([IKB(f"#{c['id']} — {esc((c['text'] or '')[:38])}", f"lawyer_case_{c['id']}", COLOR_YELLOW)])
    if not rows:
        await safe_edit_or_reply(q, "✅ هیچ پروندهٔ بازی نیست!", KB([[IKB("🔙", "lawyer_menu", COLOR_BLUE)]]))
        return
    rows.append([IKB("🔙", "lawyer_menu", COLOR_BLUE)])
    await safe_edit_or_reply(q, "📂 <b>پرونده‌هایِ باز — یکی را بزن تا داوری کنی:</b>", KB(rows))


async def lawyer_case_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, cid: int):
    q = update.callback_query
    uid = q.from_user.id
    db = await get_db()
    try:
        from handlers.adv219 import _con
        case = await asyncio.to_thread(_lawyer_get_case, cid)
    finally:
        await db.close()
    if not case:
        await q.answer("پرونده پیدا نشد!", show_alert=True)
        return
    fa_cur = {"gold": "طلا", "wheat": "گندم", "stone": "سنگ", "wood": "چوب"}
    rows = [
        [IKB("⚖️ جریمهٔ متهم — 250K طلا", f"lawyer_fine_{cid}_gold_250000", COLOR_RED),
         IKB("50K طلا", f"lawyer_fine_{cid}_gold_50000", COLOR_YELLOW)],
        [IKB("⚖️ جریمهٔ متهم — 250K گندم", f"lawyer_fine_{cid}_wheat_250000", COLOR_RED),
         IKB("50K گندم", f"lawyer_fine_{cid}_wheat_50000", COLOR_YELLOW)],
        [IKB("🕊 تبرئه (بدونِ جریمه)", f"lawyer_close_{cid}", COLOR_GREEN)],
        [IKB("📣 گزارش به فرعونِ اعظم", f"lawyer_escalate_{cid}", COLOR_RED)],
        [IKB("🔙 شکایت‌ها", "lawyer_cases", COLOR_BLUE)],
    ]
    txt = (f"⚖️ <b>پروندهٔ #{cid}</b> — کدِ {case['code']}\n"
           f"🧾 شاکی: <code>{case['complainant']}</code>\n👤 متهم: <code>{case['accused']}</code>\n\n"
           f"متنِ شکایت:\n<i>{esc(case['text'])}</i>\n\n"
           "جریمه از «متهم» به «شاکی» می‌رود — اگر شاکی گناهکار بود، با دکمه‌هایِ مبالغِ کم جبران کن "
           "یا به فرعونِ اعظم گزارش بده 🗿\n")
    await safe_edit_or_reply(q, txt, KB(rows))


def _lawyer_get_case(cid):
    con = adv219._con()
    try:
        adv219.ensure_tables(con)
        r = con.execute("SELECT * FROM lawyer_cases WHERE id=?", (int(cid),)).fetchone()
        return dict(r) if r else None
    finally:
        con.close()


async def lawyer_fine_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, cid: int, cur: str, amt: int):
    q = update.callback_query
    uid = q.from_user.id
    r = await asyncio.to_thread(adv219.lawyer_review, uid, cid, cur, amt, "guilty")
    await q.answer(r.get("msg", ""), show_alert=True)
    if r.get("ok"):
        await lawyer_menu_cb(update, ctx)


async def lawyer_close_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, cid: int):
    q = update.callback_query
    uid = q.from_user.id
    r = await asyncio.to_thread(adv219.lawyer_review, uid, cid, None, 0, "acquitted")
    await q.answer(r.get("msg", ""), show_alert=True)
    if r.get("ok"):
        await lawyer_menu_cb(update, ctx)


async def lawyer_escalate_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, cid: int):
    from config import ADMIN_ID
    q = update.callback_query
    uid = q.from_user.id
    case = await asyncio.to_thread(_lawyer_get_case, cid)
    if not case:
        await q.answer("پرونده پیدا نشد!", show_alert=True)
        return
    try:
        await ctx.bot.send_message(int(ADMIN_ID),
                                   f"📣 <b>پروندهٔ خطرناک — گزارشِ وکیلِ {uid}</b>\n\n"
                                   f"⚖️ پروندهٔ #{cid} (کدِ {case['code']})\n"
                                   f"شاکی: <code>{case['complainant']}</code>\nمتهم: <code>{case['accused']}</code>\n\n"
                                   f"{esc(case['text'])}\n\nفرعونِ اعظم تصمیم می‌گیرد 🗿", parse_mode="HTML")
        await q.answer("📣 به فرعونِ اعظم گزارش شد — او تصمیم می‌گیرد!", show_alert=True)
    except Exception:
        await q.answer("❌ ارسال نشد", show_alert=True)


async def lawyer_escalate_info_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await safe_edit_or_reply(q,
                             "📣 <b>ارتباط با فرعونِ اعظم</b>\n\nپرونده‌ای که جریمهٔ عادی حلش نمی‌کند (تقلب، تهدید، "
                             "سوءاستفاده و…) را با دکمهٔ «گزارش به فرعونِ اعظم» داخلِ پرونده بفرست — "
                             "تصمیمِ نهایی با اوست 🗿",
                             KB([[IKB("🔙", "lawyer_menu", COLOR_BLUE)]]))


async def lawyer_my_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    st = await asyncio.to_thread(adv219.lawyer_status, uid)
    if not st:
        return
    lines = ["📊 <b>وضعیتِ من در دیوان</b>\n",
             f"🎖 وکیلِ رسمی: {'✅ بله' if st['is_lawyer'] else '⛔ نه'}",
             f"🧾 بررسی‌ها: کلِ {_fa(st['reviews_total'])} · این‌ماه {_fa(st['reviews_month'])}"]
    if st["my_cases"]:
        lines.append("\n📂 پرونده‌هایِ من:")
        for c in st["my_cases"][:6]:
            lines.append(f"   • #{c['id']} — {esc((c['text'] or '')[:40])} ({c['status']})")
    await safe_edit_or_reply(q, "\n".join(lines), KB([[IKB("🔙", "lawyer_menu", COLOR_BLUE)]]))


async def lawyer_lb_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    lb = await asyncio.to_thread(adv219.lawyer_leaderboard)
    lines = ["🏆 <b>لیدربوردِ وکلایِ این‌ماه</b>\n"]
    if not lb:
        lines.append("هنوز بررسی‌ای این‌ماه نشده")
    for i, r in enumerate(lb, 1):
        lines.append(f"{'🥇' if i == 1 else f'{i}.'} {esc(r['name'])} — {_fa(r['count'])} بررسی")
    lines.append("\n🎁 پایانِ ماه: نفرِ اول — 175K طلا، 200K گندم، 20K سنگ و چوب، ۲۵۰ اعتبار، 2K XP")
    await safe_edit_or_reply(q, "\n".join(lines), KB([[IKB("🔙", "lawyer_menu", COLOR_BLUE)]]))


# ═══════════ هرمِ کوچک ═══════════
async def pyramid_menu_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    st = await asyncio.to_thread(adv219.pyramid_status, uid)
    if not st:
        return
    if not st["built"]:
        txt = ("🗿 <b>هرمِ کوچک — لولِ ۲۴</b>\n\n"
               "خزانهٔ شخصیِ داخلِ هرم — سقفِ ۵۰۰M طلا، ۶۰۰M گندم، ۱۵۰M سنگ و چوب\n"
               "🧾 واریز با مالیاتِ ۳٪ (به بیت‌المال)\n"
               f"🏗 هزینهٔ ساخت: {_fa(3000000)} طلا + {_fa(3000000)} گندم + {_fa(4000000)} سنگ\n"
               f"💰 موجودیِ تو: {_fa(st['balances']['gold'])} طلا")
        await safe_edit_or_reply(q, txt, KB([[IKB("🗿 ساختِ هرمِ کوچک", "pyr219_build", COLOR_GREEN)],
                                            [IKB("🔙", "advanced_menu", COLOR_BLUE)]]))
        return
    s = st["store"]
    txt = ("🗿 <b>هرمِ کوچکت</b>\n\n"
           f"💰 طلا: {_fa(s['gold'])}/{_fa(500000000)}\n🌾 گندم: {_fa(s['wheat'])}/{_fa(600000000)}\n"
           f"🪨 سنگ: {_fa(s['stone'])}/{_fa(150000000)}\n🪵 چوب: {_fa(s['wood'])}/{_fa(150000000)}\n\n"
           "واریز با ۳٪ مالیات · برداشت هم با ۳٪")
    rows = []
    for cur, ic in (("gold", "💰"), ("wheat", "🌾"), ("stone", "🪨"), ("wood", "🪵")):
        rows.append([IKB(f"{ic} واریزِ {cur}", f"pyr219_dep_{cur}", COLOR_GREEN),
                     IKB("برداشت", f"pyr219_wd_{cur}", COLOR_YELLOW)])
    rows.append([IKB("🔙", "advanced_menu", COLOR_BLUE)])
    await safe_edit_or_reply(q, txt, KB(rows))


async def pyramid_build_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    r = await asyncio.to_thread(adv219.pyramid_build, q.from_user.id)
    await q.answer(r.get("msg", ""), show_alert=True)
    if r.get("ok"):
        await pyramid_menu_cb(update, ctx)


async def pyramid_move_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, cur: str, direction: str):
    q = update.callback_query
    uid = q.from_user.id
    amt = 100_000 if direction == "deposit" else 50_000
    r = await asyncio.to_thread(adv219.pyramid_move, uid, cur, amt, direction)
    await q.answer(r.get("msg", ""), show_alert=True)
    if r.get("ok"):
        await pyramid_menu_cb(update, ctx)


# ═══════════ تولیدات ═══════════
async def productions_menu_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    r = await asyncio.to_thread(adv219.productions_collect, uid)
    st = await asyncio.to_thread(adv219.productions_status, uid)
    if not st:
        return
    inv = st["inv"]
    lines = ["🏭 <b>کارگاهِ تولیدات — لولِ ۲۷</b>\n",
             f"⚔️ شمشیر: {_fa(inv['sword'])} (هر ۲ ساعت یک شمشیر — افسانه‌ای: ۵٪)",
             f"🛡 سپرِ نبرد: {_fa(inv['shield'])} (هر ۳ ساعت)",
             f"🌸 گلِ شاه‌پسند: {_fa(inv['pasand'])} (هر ۵ ساعت)",
             f"⭐️ شمشیرِ افسانه‌ای: {_fa(inv['legendary'])}\n"]
    if r.get("ok") and r.get("msg"):
        lines.insert(1, esc(r["msg"]) + "\n")
    lines.append("💰 فروش به سیستم با قیمتِ فروشگاه − ۵٪ مالیات")
    rows = [
        [IKB("🏭 تولید", "prod219_collect", COLOR_GREEN),
         IKB("📦 انبار و فروش", "prod219_sell_menu", COLOR_YELLOW)],
        [IKB("🔙", "advanced_menu", COLOR_BLUE)],
    ]
    await safe_edit_or_reply(q, "\n".join(lines), KB(rows))


async def productions_sell_menu_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    st = await asyncio.to_thread(adv219.productions_status, uid)
    if not st:
        return
    inv = st["inv"]
    pr = st["prices"] or {}
    fa = {"sword": "⚔️ شمشیر", "legendary": "⭐️ شمشیرِ افسانه‌ای", "shield": "🛡 سپر", "pasand": "🌸 گلِ شاه‌پسند"}
    rows = []
    for k, nm in fa.items():
        p = pr.get("sword_iron" if k == "sword" else "sword_legendary" if k == "legendary" else "shield_bronze" if k == "shield" else "shah_pasand")
        rows.append([IKB(f"{nm} ×{_fa(inv.get(k, 0))} — فروشِ {_fa((p or 0))}", f"prod219_sell_{k}_1", COLOR_YELLOW),
                     IKB("×۵", f"prod219_sell_{k}_5", COLOR_GREEN)])
    rows.append([IKB("🔙", "prod219_menu", COLOR_BLUE)])
    await safe_edit_or_reply(q, "📦 <b>انبارِ کارگاه و فروش</b> — هر فروش ۵٪ مالیات دارد:", KB(rows))


async def productions_sell_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, item: str, qty: int):
    q = update.callback_query
    uid = q.from_user.id
    r = await asyncio.to_thread(adv219.productions_sell, uid, item, qty)
    await q.answer(r.get("msg", ""), show_alert=True)
    if r.get("ok"):
        await productions_sell_menu_cb(update, ctx)


async def productions_collect_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    r = await asyncio.to_thread(adv219.productions_collect, q.from_user.id)
    await q.answer(r.get("msg", ""), show_alert=True)
    if r.get("ok"):
        await productions_menu_cb(update, ctx)


# ═══════════ فروشگاهِ جنگی ═══════════
async def warshop_menu_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    st = await asyncio.to_thread(adv219.warshop_status, uid)
    if not st:
        return
    inv = st["inv"]
    lines = ["⚔️ <b>فروشگاهِ جنگی — لولِ ۲۹</b> — مؤثر در نبردِ تک‌به‌تک\n",
             f"<b>📢 «هر آیتمی که میخری در اولین عملِ مشخص، آیتمِ خریده‌شده مصرف خواهد شد»</b>\n"]
    for k, it in st["items"].items():
        cost = " + ".join(f"{_fa(v)} {fa_cur(k2)}" for k2, v in it["cost"].items())
        lines.append(f"{it['name']} — {it['desc']}\n   💰 {cost} · 🎒 داری: {_fa(inv.get(k, 0))}\n")
    rows = [[IKB(f"🛒 {it['name'][:24]}", f"war219_buy_{k}", COLOR_GREEN)] for k, it in st["items"].items()]
    rows.append([IKB("🛠 چطور شمشیر بگیرم؟", "howto_sword", COLOR_YELLOW),   # V237 (پیشنهاد ۹)
                 IKB("🛠 چطور لشکر قوی کنم؟", "howto_army", COLOR_YELLOW)])
    rows.append([IKB("🔙", "advanced_menu", COLOR_BLUE)])
    await safe_edit_or_reply(q, "\n".join(lines), KB(rows))


def fa_cur(k):
    return {"gold": "طلا", "wheat": "گندم", "stone": "سنگ", "wood": "چوب"}[k]


async def warshop_buy_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, item: str):
    q = update.callback_query
    r = await asyncio.to_thread(adv219.warshop_buy, q.from_user.id, item)
    await q.answer(r.get("msg", ""), show_alert=True)
    if r.get("ok"):
        await warshop_menu_cb(update, ctx)


# ═══════════ درختِ موجودیت ═══════════
async def etree_menu_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    msgs = await asyncio.to_thread(adv219.deliver_all_jobs, uid)
    st = await asyncio.to_thread(adv219.etree_status, uid)
    if not st:
        return
    race_fa = {"vampire": "🦇 خون‌آشام", "werewolf": "🐺 گرگینه", "wizard": "🧙 جادوگر"}
    lines = ["🌱 <b>درختِ موجودیت — لولِ ۳۳</b>\n"]
    if st["race"] not in adv219.TREE_RACES:
        lines.append("🌙 فقط خون‌آشام/گرگینه/جادوگر می‌توانند شاخه بسازند — اول نژادت را از «موجودیت» انتخاب کن.")
        await safe_edit_or_reply(q, "\n".join(lines), KB([[IKB("🔙", "advanced_menu", COLOR_BLUE)]]))
        return
    lines.append(f"نژادت: {race_fa.get(st['race'], st['race'])} · ⚡ انرژی: {_fa(st['energy'] or 0)} · شاخه‌هایِ رشد کرده: {_fa(st['builds'])}\n")
    for m in msgs:
        lines.append(f"<b>{esc(m)}</b>\n")
    for bk, b in st["branches"].items():
        cost = " + ".join(f"{_fa(v)} {fa_cur(k2)}" for k2, v in b["cost"].items())
        lines.append(f"{b['name']}: انرژی +{_fa(b['pct'])}٪ · {cost} · {_fa(b['minutes'])} دقیقه · شکست {_fa(b['fail'])}٪")
    lines.append("\nپس از ساختِ کامل، انرژی درجا اضافه می‌شود 😌")
    rows = [[IKB("🌿 شاخهٔ T (+۵۰٪)", "etree219_T", COLOR_GREEN),
             IKB("X (+۱۱۰٪)", "etree219_X", COLOR_YELLOW)],
            [IKB("Y (+۲۵۰٪)", "etree219_Y", COLOR_YELLOW),
             IKB("🔙", "advanced_menu", COLOR_BLUE)]]
    await safe_edit_or_reply(q, "\n".join(lines), KB(rows))


async def etree_build_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, branch: str):
    q = update.callback_query
    r = await asyncio.to_thread(adv219.etree_build, q.from_user.id, branch)
    await q.answer(r.get("msg", ""), show_alert=True)
    if r.get("ok"):
        await etree_menu_cb(update, ctx)


# ═══════════ گردشگری ═══════════
async def trip_menu_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    st = await asyncio.to_thread(adv219.trip_status, uid)
    if not st:
        return
    c = st["city"]["alexandria"]
    cost = " + ".join(f"{_fa(v)} {fa_cur(k)}" for k, v in c["cost"].items())
    lines = ["✈️ <b>گردشگریِ فرعونی — لولِ ۳۴</b>\n",
             f"🏛 <b>{c['name']}</b> — فعلاً همین شهر؛ شهرهایِ بعدی در راه‌اند 🙏🏿",
             f"💰 هزینه: {cost} · 🕐 {c['travel_h']} ساعت رفت + {c['tour_h']} ساعت گردش + {c['back_h']} ساعت برگشت",
             f"📣 {_fa(250)} اتفاق در راه (هر {c['travel_event_min']} دقیقه) و {_fa(150)} اتفاق در گردش (هر {c['tour_event_min']} دقیقه)",
             "🎁 گنجِ گردش: ۰-۱۰۰K طلا · ۰-۲۵۰K گندم · ۰-۲۵K چوب · ۰-۲۶K سنگ · ۰-۸ شمشیر · تخم‌ها و میوه‌ها\n",
             "👥 تا ۱۰ نفر می‌توانید باهم بروید — کدهایِ ۱۵ رقمیِ یکبارِ مصرف: کاربر کد را به بات می‌فرستد و جوین می‌شود."]
    for t in st["my_trips"][:2]:
        lines.append(f"🧳 سفرِ فعالِ تو — فازِ: {t['phase']} (کدِ #{t['id']})")
    rows = [[IKB("✈️ سفرِ انفرادی + شروع", "trip219_solo", COLOR_GREEN)],
            [IKB("👥 سفرِ گروهی (۲ نفر)", "trip219_group_2", COLOR_YELLOW),
             IKB("۵ نفر", "trip219_group_5", COLOR_YELLOW),
             IKB("۱۰ نفر", "trip219_group_10", COLOR_YELLOW)]]
    my = next((t for t in st["my_trips"] if t["phase"] == "wait"), None)
    if my:
        rows.insert(0, [IKB("🚩 شروعِ سفر", "trip219_start", COLOR_GREEN)])
    rows.append([IKB("🔙", "advanced_menu", COLOR_BLUE)])
    await safe_edit_or_reply(q, "\n".join(lines), KB(rows))


async def trip_create_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE, group: int):
    q = update.callback_query
    uid = q.from_user.id
    r = await asyncio.to_thread(adv219.trip_create, uid, group > 1, group)
    await q.answer("🧳", show_alert=False)
    if r.get("ok") and group > 1:
        await update.effective_message.reply_text(r["msg"], parse_mode="HTML")
        await trip_menu_cb(update, ctx)
    elif r.get("ok"):
        r2 = await asyncio.to_thread(adv219.trip_start, uid)
        await q.answer(r2.get("msg", r["msg"]), show_alert=True)
        await trip_menu_cb(update, ctx)
    else:
        await q.answer(r.get("msg", ""), show_alert=True)


async def trip_start_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    r = await asyncio.to_thread(adv219.trip_start, uid)
    await q.answer(r.get("msg", ""), show_alert=True)
    if r.get("ok"):
        await trip_menu_cb(update, ctx)


# ═══════════ تیکِ پس‌زمینه (هر ۶۰ ثانیه) ═══════════
async def v219_tick(ctx: ContextTypes.DEFAULT_TYPE):
    """تحویلِ آزمایشگاه/درخت + اتفاق‌هایِ سفر + جایزهٔ ماهانهٔ وکلا"""
    db = await get_db()
    try:
        cur = await db.execute("SELECT user_id FROM users")
        uids = [r[0] for r in await cur.fetchall()]
    finally:
        await db.close()
    for uid in uids:
        try:
            msgs = await asyncio.to_thread(adv219.deliver_all_jobs, int(uid))
            for m in msgs:
                try:
                    await ctx.bot.send_message(int(uid), m, parse_mode="HTML")
                except Exception:
                    pass
        except Exception:
            pass

    def _notify(tuid, text):
        import asyncio as _a
        try:
            loop = _a.get_event_loop()
            loop.create_task(_safe_send(ctx, tuid, text))
        except Exception:
            pass
    try:
        await asyncio.to_thread(adv219.trips_tick, _notify)
    except Exception:
        pass
    try:
        prize = await asyncio.to_thread(adv219.lawyer_monthly_prize)
        if prize:
            try:
                await ctx.bot.send_message(prize["uid"],
                                           f"🏆 <b>بهترین وکیلِ ماهِ {prize['month']} شدی!</b>\n"
                                           f"{_fa(175000)} طلا + {_fa(200000)} گندم + {_fa(20000)} سنگ و چوب + "
                                           f"{_fa(250)} اعتبار + {_fa(2000)} XP — {_fa(prize['count'])} بررسی 🗿",
                                           parse_mode="HTML")
            except Exception:
                pass
    except Exception:
        pass


async def _safe_send(ctx, uid, text):
    try:
        await ctx.bot.send_message(int(uid), text, parse_mode="HTML")
    except Exception:
        pass


# ═══════════ ریپلایِ «شکایت» + جوینِ کدِ سفر ═══════════
async def on_text_router(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V220: شکایت — سه راه: ریپلایِ بازیکن (گروه) · «شکایت آیدی متن» · ریپلای روی پیامِ بات با آیدی
    + جوینِ کدِ ۱۵ رقمیِ سفر"""
    msg = update.effective_message
    user = update.effective_user
    if not msg or not user:
        return False
    txt = (msg.text or "").strip()
    if txt.startswith("شکایت"):
        try:
            body = txt[len("شکایت"):].strip()
            target_id = None
            # ۱) سینتکسِ مستقیم: «شکایت <آیدی> <متن>»
            if body:
                parts = body.split(None, 1)
                if parts and parts[0].isdigit():
                    target_id = int(parts[0])
                    body = parts[1] if len(parts) > 1 else ""
            # ۲) ریپلای — روی بازیکن (گروه) یا روی پیامِ بات با ذکرِ آیدی
            if target_id is None and msg.reply_to_message:
                t = msg.reply_to_message.from_user
                if t and t.id != user.id and not t.is_bot:
                    target_id = t.id
            if target_id is None:
                await msg.reply_text(
                    "📄 <b>نحوهٔ ثبتِ شکایت:</b>\n"
                    "• در گروه: روی پیامِ بازیکن ریپلای کن و بنویس <code>شکایت</code> + متن\n"
                    "• یا مستقیم بفرست: <code>شکایت &lt;آیدی‌عددی&gt; &lt;متن‌تا۵۰۰کاراکتر&gt;</code>\n"
                    "• یا در مینی‌اپ ← ⚖️ وکیل ← ثبتِ شکایت",
                    parse_mode="HTML")
                return True
            body = (body or "").strip()
            if not body:
                await msg.reply_text("❌ متنِ شکایت را هم بنویس (حداکثر ۵۰۰ کاراکتر) — مثال:\n<code>شکایت ۱۲۳۴۵۶۷۸۹ دلیلِ شکایت</code>", parse_mode="HTML")
                return True
            r = await asyncio.to_thread(adv219.lawyer_file_case, user.id, target_id, body)
            await msg.reply_text(r.get("msg", ""), parse_mode="HTML")
            return True
        except Exception as _e:
            logger.error(f"complaint flow: {_e}")
            await msg.reply_text("❌ خطا در ثبتِ شکایت — دوباره تلاش کن")
            return True
    if txt.isdigit() and len(txt) == 15:
        r = await asyncio.to_thread(adv219.trip_join, user.id, txt)
        await msg.reply_text(r.get("msg", ""))
        return True
    return False
