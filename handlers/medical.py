"""
سیستم پزشکی کامل V73 - امپراطوری مصر فرعونیان
شامل: مدرک پزشکی، 75 بیماری، جستجوی دکتر، درمان، ریویو، رتبه‌بندی، بیمه، مطب، دستاوردها، همه‌گیری
"""
import logging, random, asyncio
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import get_db, ensure_user, get_user, update_user
from utils.helpers import format_big, touch_user, to_persian_num, esc, send_typing_action
from utils.keyboards import (medical_menu_kb, medical_certificate_levels_kb,
                              medical_back_kb, medical_find_doctor_kb,
                              medical_doctor_actions_kb, medical_review_kb,
                              medical_insurance_kb, medical_clinic_kb, back_button,
                              medical_pharmacy_kb, IKB, COLOR_GREEN, COLOR_BLUE, COLOR_RED, COLOR_YELLOW)
from utils.messages import *
from handlers.common import respond, safe_reply, _register_group_owner
from handlers.medical_db import *
from config import ADMIN_ID
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)

# تایم‌های درمان (دقیقه)
FREE_TREATMENT_MINUTES = 10
PAID_TREATMENT_MINUTES = 7
DOCTOR_RESPONSE_TIMEOUT_MINUTES = 60  # 1 ساعت برای جواب دکتر
TREATMENT_PROGRESS_INTERVAL_SECONDS = 90  # پیام پیشرفت هر 1.5 دقیقه


# ==================== منوی اصلی پزشکی ====================

async def medical_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش منوی اصلی پزشکی V88 - بر اساس سطح"""
    try:
        q = update.callback_query
        await q.answer()
        db = await get_db()
        u = await ensure_user(db, update.effective_user.id, update.effective_user.username,
                              update.effective_user.first_name)
        await touch_user(db, update.effective_user.id)
        from db import get_player_level_safe
        player_level = get_player_level_safe(u, update.effective_user.id)
        # دریافت آمار سریع
        stats = await get_medical_quick_stats(db, update.effective_user.id)
        # ساخت بلوک آمار
        cert_text = f"سطح {to_persian_num(stats['cert_level'])}" if stats['cert_level'] > 0 else "ندارد"
        insurance_text = "✅ فعال" if stats['has_insurance'] else "❌ ندارد"
        epidemic_line = ""
        if stats['epidemic_active'] and stats['epidemic_name']:
            epidemic_line = MEDICAL_EPIDEMIC_ACTIVE_LINE.format(name=esc(stats['epidemic_name']))
        stats_block = MEDICAL_QUICK_STATS_MSG.format(
            active_diseases=to_persian_num(stats['active_diseases']),
            insurance_status=insurance_text,
            cert_level=cert_text,
            total_treatments=to_persian_num(stats['total_treatments']),
            total_earned=stats['total_earned'],
            immunity_count=to_persian_num(stats['immunity_count']),
            epidemic_line=epidemic_line,
        )
        extra_warning = ""
        if stats['active_diseases'] > 0:
            extra_warning = f"\n🚨 <b>شما {to_persian_num(stats['active_diseases'])} بیماری فعال دارید!</b>\n💡 برای درمان، «جستجوی دکتر» بزن!\n"
        text = MEDICAL_MENU_WITH_STATS_MSG.format(stats_block=stats_block) + extra_warning
        await db.close()
        from utils.keyboards import medical_menu_kb
        await safe_reply(update, ctx, text, medical_menu_kb(player_level))
    except Exception as e:
        logger.error(f"medical_menu_callback error: {e}", exc_info=True)


# ==================== فروشگاه مدرک پزشکی ====================

async def medical_certificate_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش فروشگاه مدرک پزشکی"""
    try:
        q = update.callback_query
        await q.answer()
        db = await get_db()
        u = await get_user(db, update.effective_user.id)
        cert = await get_medical_certificate(db, update.effective_user.id)
        await db.close()
        text = MEDICAL_CERTIFICATE_SHOP_MSG
        if cert and cert.get("level", 0) > 0:
            text += f"\n\n✅ <b>مدرک فعلی شما:</b> سطح {to_persian_num(cert['level'])}"
        await safe_reply(update, ctx, text, medical_certificate_levels_kb())
    except Exception as e:
        logger.error(f"medical_certificate_callback error: {e}", exc_info=True)


async def medical_buy_certificate(update: Update, ctx: ContextTypes.DEFAULT_TYPE, level: int):
    """خرید مدرک پزشکی"""
    try:
        q = update.callback_query
        user = update.effective_user
        await q.answer()
        db = await get_db()
        u = await get_user(db, user.id)
        if not u:
            await db.close()
            await q.answer("ابتدا /start بزن!", show_alert=True)
            return
        cert_info = MEDICAL_CERTIFICATE_LEVELS.get(level)
        if not cert_info:
            await db.close()
            await q.answer("سطح نامعتبر!", show_alert=True)
            return
        # بررسی مدرک فعلی
        current_cert = await get_medical_certificate(db, user.id)
        current_level = current_cert.get("level", 0) if current_cert else 0
        if current_level == level:
            await db.close()
            await safe_reply(update, ctx,
                MEDICAL_CERTIFICATE_ALREADY_MSG.format(current_level=to_persian_num(current_level)),
                medical_back_kb("med_certificate"))
            return
        if current_level > level:
            await db.close()
            await safe_reply(update, ctx,
                MEDICAL_CERTIFICATE_LOWER_MSG.format(current_level=to_persian_num(current_level)),
                medical_back_kb("med_certificate"))
            return
        # بررسی شرایط (ادمین کل نیازی نداره)
        if user.id != ADMIN_ID and not u.get("is_admin"):
            ok, reason = await check_medical_conditions(db, user.id)
            if not ok:
                await db.close()
                await safe_reply(update, ctx,
                    MEDICAL_CONDITIONS_FAIL_MSG.format(reason=reason),
                    medical_back_kb("med_certificate"))
                return
        # بررسی طلا
        price = cert_info["price"]
        if u["gold"] < price:
            await db.close()
            await safe_reply(update, ctx,
                MEDICAL_NO_GOLD_MSG.format(needed=to_persian_num(price)),
                medical_back_kb("med_certificate"))
            return
        # کسر طلا و ثبت مدرک
        await update_user(db, user.id, gold=u["gold"] - price)
        await set_medical_certificate(db, user.id, level)
        await db.close()
        treats = "، ".join(str(l) for l in cert_info["treats_levels"])
        await safe_reply(update, ctx,
            MEDICAL_CERTIFICATE_SUCCESS_MSG.format(
                level=to_persian_num(level),
                cert_name=cert_info["name"],
                treats=to_persian_num(treats),
                reward_min=to_persian_num(cert_info["reward_min"]),
                reward_max=to_persian_num(cert_info["reward_max"]),
            ),
            medical_back_kb("med_menu"))
        # بررسی دستاوردها
        try:
            db = await get_db()
            await check_medical_achievements(db, user.id)
            await db.close()
        except:
            pass
    except Exception as e:
        logger.error(f"medical_buy_certificate error: {e}", exc_info=True)


# ==================== بیماری‌های من ====================

async def medical_my_diseases_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش بیماری‌های فعال کاربر
    V84: اگه بیمار در حال درمانه، نشون بده و دکمه جستجوی دکتر رو مخفی کن"""
    try:
        q = update.callback_query
        await q.answer()
        db = await get_db()
        diseases = await get_user_active_diseases(db, update.effective_user.id)
        # V84: بررسی درمان‌های فعال
        active_treatments = []
        try:
            async with db.execute(
                "SELECT t.*, d.name AS disease_name, d.emoji AS disease_emoji, d.level AS disease_level "
                "FROM medical_treatments t "
                "LEFT JOIN diseases d ON t.disease_id = d.id "
                "WHERE t.patient_id = ? AND t.status = 'pending' AND t.treatment_type IN ('free', 'paid')",
                (update.effective_user.id,)
            ) as cur:
                rows = await cur.fetchall()
                cols = [d[0] for d in cur.description]
                active_treatments = [dict(zip(cols, r)) for r in rows]
        except:
            pass
        await db.close()
        if not diseases and not active_treatments:
            await safe_reply(update, ctx, MEDICAL_NO_DISEASES_MSG, medical_back_kb("med_menu"))
            return
        lines = []
        # V84: نمایش درمان‌های فعال
        if active_treatments:
            lines.append("💉 <b>درمان‌های در حال انجام:</b>\n")
            for t in active_treatments:
                try:
                    ends = datetime.fromisoformat(t["ends_at"])
                    now = datetime.now(timezone.utc)
                    remaining = ends - now
                    mins_left = int(remaining.total_seconds() // 60)
                    secs_left = int(remaining.total_seconds() % 60)
                    time_left = f"{to_persian_num(mins_left)} دقیقه و {to_persian_num(secs_left)} ثانیه"
                except:
                    time_left = "نامشخص"
                treatment_type_text = "رایگان" if t.get("treatment_type") == "free" else "پولی"
                disease_name = t.get("disease_name") or t.get("disease_name") or "نامشخص"
                disease_emoji = t.get("disease_emoji") or "🦠"
                doctor_name = t.get("doctor_name") or "دکتر"
                lines.append(
                    f"💉 {disease_emoji} <b>{esc(disease_name)}</b>\n"
                    f"   🩺 دکتر: {esc(doctor_name)}\n"
                    f"   💊 نوع درمان: {treatment_type_text}\n"
                    f"   ⏰ زمان باقی‌مانده: {time_left}\n"
                    f"   ✅ صبر کن تا درمان تموم بشه!\n"
                    f"━━━━━━━━━━━━━━━\n"
                )
            lines.append("\n🦠 <b>بیماری‌های فعال:</b>\n")
        for d in diseases:
            # زمان باقی‌مانده
            try:
                expires = datetime.fromisoformat(d["expires_at"])
                now = datetime.now(timezone.utc)
                remaining = expires - now
                hours = int(remaining.total_seconds() // 3600)
                mins = int((remaining.total_seconds() % 3600) // 60)
                time_left = f"{to_persian_num(hours)} ساعت و {to_persian_num(mins)} دقیقه"
            except:
                time_left = "نامشخص"
            debuff_desc = get_disease_debuff_description(d["debuff_type"], d["debuff_value"])
            lines.append(MEDICAL_DISEASE_ITEM_MSG.format(
                emoji=d["emoji"],
                name=esc(d["name"]),
                level=to_persian_num(d["level"]),
                description=esc(d["description"]),
                debuff_desc=debuff_desc,
                time_left=time_left,
            ))
        text = MEDICAL_MY_DISEASES_MSG.format(diseases_list="".join(lines))
        # V84: اگه درمان فعال داره، دکمه جستجوی دکتر رو نشون نده
        if active_treatments:
            text += "\n💡 <i>شما در حال درمان هستید! صبر کنید تا درمان تمام شود.</i>"
            kb = KB([
                [IKB("🔙 برگشت", "med_menu", COLOR_BLUE)],
            ])
        else:
            kb = KB([
                [IKB("🔎 جستجوی دکتر فوری", "med_do_search", COLOR_GREEN)],
                [IKB("🔙 برگشت", "med_menu", COLOR_BLUE)],
            ])
        await safe_reply(update, ctx, text, kb)
    except Exception as e:
        logger.error(f"medical_my_diseases_callback error: {e}", exc_info=True)


# ==================== جستجوی دکتر ====================

async def medical_find_doctor_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش منوی جستجوی دکتر
    V84: اگه بیمار در حال درمانه، اجازه نده دکتر جدید بگرده"""
    try:
        q = update.callback_query
        await q.answer()
        db = await get_db()
        diseases = await get_user_active_diseases(db, update.effective_user.id)
        # V84: بررسی درمان فعال
        active_treatment = None
        try:
            async with db.execute(
                "SELECT * FROM medical_treatments WHERE patient_id = ? AND status = 'pending' "
                "AND treatment_type IN ('free', 'paid') LIMIT 1",
                (update.effective_user.id,)
            ) as cur:
                row = await cur.fetchone()
                if row:
                    cols = [d[0] for d in cur.description]
                    active_treatment = dict(zip(cols, row))
        except:
            pass
        await db.close()
        if active_treatment:
            # بیمار در حال درمانه
            await safe_reply(update, ctx,
                "💉 <b>شما در حال درمان هستید!</b>\n\n"
                "⏳ صبر کنید تا درمان فعلی تمام شود.\n"
                "💡 می‌تونی از بخش «بیماری‌های من» وضعیت درمان رو ببینی.",
                medical_back_kb("med_menu"))
            return
        if not diseases:
            await safe_reply(update, ctx, MEDICAL_NO_DISEASE_FIND_MSG, medical_back_kb("med_menu"))
            return
        await safe_reply(update, ctx, MEDICAL_FIND_DOCTOR_MSG, medical_find_doctor_kb())
    except Exception as e:
        logger.error(f"medical_find_doctor_callback error: {e}", exc_info=True)


async def medical_do_search_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """جستجوی دکتر و شروع درمان
    V84: اگه بیمار در حال درمانه، اجازه نده دکتر جدید بگرده"""
    try:
        q = update.callback_query
        user = update.effective_user
        await q.answer()
        db = await get_db()
        u = await get_user(db, user.id)
        if not u:
            await db.close()
            await q.answer("ابتدا /start بزن!", show_alert=True)
            return
        # V84: بررسی درمان فعال
        active_treatment = None
        try:
            async with db.execute(
                "SELECT 1 FROM medical_treatments WHERE patient_id = ? AND status = 'pending' "
                "AND treatment_type IN ('free', 'paid', 'paid_wait_payment', 'paid_wait_price') LIMIT 1",
                (user.id,)
            ) as cur:
                if await cur.fetchone():
                    active_treatment = True
        except:
            pass
        if active_treatment:
            await db.close()
            await q.answer("💉 شما در حال درمان هستید! صبر کنید!", show_alert=True)
            await safe_reply(update, ctx,
                "💉 <b>شما در حال درمان هستید!</b>\n\n"
                "⏳ صبر کنید تا درمان فعلی تمام شود.\n"
                "💡 می‌تونی از بخش «بیماری‌های من» وضعیت درمان رو ببینی.",
                medical_back_kb("med_menu"))
            return
        # دریافت بیماری فعال
        diseases = await get_user_active_diseases(db, user.id)
        if not diseases:
            await db.close()
            await safe_reply(update, ctx, MEDICAL_NO_DISEASE_FIND_MSG, medical_back_kb("med_menu"))
            return
        # انتخاب اولین بیماری فعال
        disease = diseases[0]
        # پیدا کردن حداقل سطح دکتر لازم (سطح بیماری)
        disease_level = disease["level"]
        # پیدا کردن دکتر تصادفی با حداقل سطح بیماری
        doctor = await find_random_doctor(db, disease_level, exclude_user_id=user.id)
        if not doctor:
            await db.close()
            await safe_reply(update, ctx, MEDICAL_NO_DOCTOR_FOUND_MSG, medical_back_kb("med_menu"))
            return
        # محاسبه پاداش
        cert_info = MEDICAL_CERTIFICATE_LEVELS.get(doctor["level"], MEDICAL_CERTIFICATE_LEVELS[1])
        reward = random.randint(cert_info["reward_min"], cert_info["reward_max"])
        # دریافت سطح مدرک بیمار
        patient_cert = await get_medical_certificate(db, user.id)
        patient_cert_level = patient_cert.get("level", 0) if patient_cert else 0
        # ایجاد رکورد درمان موقت (status=pending)
        chat_id = update.effective_chat.id
        # ابتدا پیام به دکتر ارسال می‌شه، بعداً treatment_id ثبت می‌شه
        # برای ثبت در دیتابیس، message_id رو موقتاً 0 می‌گذاریم
        patient_name = u.get("first_name") or str(user.id)
        doctor_name = doctor.get("first_name") or str(doctor["user_id"])
        # ایجاد رکورد درمان با وضعیت pending
        treatment_id = await create_treatment(
            db, user.id, doctor["user_id"], disease["disease_id"], disease["name"],
            "pending", reward, chat_id, 0, patient_name, doctor_name, 0
        )
        # پیام به دکتر (در پیوی دکتر)
        doctor_msg_text = MEDICAL_DOCTOR_NEW_PATIENT_MSG.format(
            doctor_name=esc(doctor_name),
            patient_name=esc(patient_name),
            disease_name=esc(disease["name"]),
            disease_level=to_persian_num(disease["level"]),
            disease_desc=esc(disease["description"]),
            patient_cert_level=to_persian_num(patient_cert_level),
            reward=to_persian_num(reward),
        )
        doctor_kb = medical_doctor_actions_kb(treatment_id)
        try:
            doctor_msg = await ctx.bot.send_message(
                doctor["user_id"], doctor_msg_text,
                reply_markup=doctor_kb, parse_mode="HTML"
            )
            # به‌روزرسانی message_id درمان
            await db.execute(
                "UPDATE medical_treatments SET message_id = ? WHERE id = ?",
                (doctor_msg.message_id, treatment_id)
            )
            await db.commit()
        except Exception as e:
            logger.warning(f"Failed to send message to doctor {doctor['user_id']}: {e}")
            await db.execute("DELETE FROM medical_treatments WHERE id = ?", (treatment_id,))
            await db.commit()
            await db.close()
            await safe_reply(update, ctx, MEDICAL_NO_DOCTOR_FOUND_MSG, medical_back_kb("med_menu"))
            return
        # پیام به بیمار
        await safe_reply(update, ctx,
            MEDICAL_DOCTOR_FOUND_MSG.format(
                doctor_name=esc(doctor_name),
                doctor_level=to_persian_num(doctor["level"]),
                clinic_level=to_persian_num(doctor.get("clinic_level", 1)),
            ),
            medical_back_kb("med_menu"))
        # زمان‌بندی انقضای جستجوی دکتر (1 ساعت)
        ctx.job_queue.run_once(
            medical_treatment_timeout_job,
            DOCTOR_RESPONSE_TIMEOUT_MINUTES * 60,
            data={"treatment_id": treatment_id, "patient_id": user.id},
            name=f"med_timeout_{treatment_id}"
        )
        await db.close()
    except Exception as e:
        logger.error(f"medical_do_search_callback error: {e}", exc_info=True)


# ==================== اقدامات دکتر ====================

async def medical_treat_free_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, treatment_id: int):
    """شروع درمان رایگان توسط دکتر
    V90: چک تعداد بیمار همزمان بر اساس سطح مطب"""
    try:
        q = update.callback_query
        doctor = update.effective_user
        await q.answer()
        db = await get_db()
        treatment = await get_treatment(db, treatment_id)
        if not treatment:
            await db.close()
            await q.answer("درمان یافت نشد!", show_alert=True)
            return
        if treatment["doctor_id"] != doctor.id:
            await db.close()
            await q.answer(MEDICAL_NOT_YOUR_TREATMENT_MSG, show_alert=True)
            return
        if treatment["status"] != "pending":
            await db.close()
            await q.answer("این درمان قبلاً شروع شده یا تمام شده!", show_alert=True)
            return
        # V90: چک تعداد بیمار همزمان
        cert = await get_medical_certificate(db, doctor.id)
        clinic_level = cert.get("clinic_level", 1) if cert else 1
        max_concurrent = clinic_level  # سطح 1=1، سطح 2=2، ... سطح 5=5
        async with db.execute(
            "SELECT COUNT(*) FROM medical_treatments WHERE doctor_id = ? AND status = 'pending' AND treatment_type IN ('free', 'paid')",
            (doctor.id,)
        ) as cur:
            active_count = (await cur.fetchone())[0]
        if active_count >= max_concurrent:
            await db.close()
            await q.answer(
                f"⏳ شما در حال درمان {to_persian_num(active_count)} بیمار هستید!\n"
                f"🏥 سطح مطب شما: {to_persian_num(clinic_level)} (حداکثر {to_persian_num(max_concurrent)} بیمار همزمان)\n"
                f"💡 صبر کنید تا یکی تموم بشه یا مطب رو ارتقا بدید!",
                show_alert=True
            )
            return
        # به‌روزرسانی نوع درمان
        await db.execute(
            "UPDATE medical_treatments SET treatment_type = 'free', "
            "started_at = ?, ends_at = ? WHERE id = ?",
            (datetime.now(timezone.utc).isoformat(),
             (datetime.now(timezone.utc) + timedelta(minutes=FREE_TREATMENT_MINUTES)).isoformat(),
             treatment_id)
        )
        await db.commit()
        patient_name = treatment.get("patient_name") or "بیمار"
        doctor_name = treatment.get("doctor_name") or "دکتر"
        # پیام به دکتر
        await q.edit_message_text(
            MEDICAL_TREATMENT_FREE_START_MSG.format(
                doctor_name=esc(doctor_name),
                patient_name=esc(patient_name),
            ),
            parse_mode="HTML"
        )
        # پیام به بیمار
        try:
            await ctx.bot.send_message(
                treatment["patient_id"],
                MEDICAL_TREATMENT_FREE_START_MSG.format(
                    doctor_name=esc(doctor_name),
                    patient_name=esc(patient_name),
                ),
                parse_mode="HTML"
            )
        except:
            pass
        # زمان‌بندی پیام‌های پیشرفت و پایان درمان
        # پیام پیشرفت هر 1.5 دقیقه
        for i in range(1, int(FREE_TREATMENT_MINUTES * 60 // TREATMENT_PROGRESS_INTERVAL_SECONDS)):
            ctx.job_queue.run_once(
                medical_treatment_progress_job,
                i * TREATMENT_PROGRESS_INTERVAL_SECONDS,
                data={"treatment_id": treatment_id, "patient_id": treatment["patient_id"]},
                name=f"med_progress_{treatment_id}_{i}"
            )
        # پایان درمان بعد از 10 دقیقه
        ctx.job_queue.run_once(
            medical_treatment_complete_job,
            FREE_TREATMENT_MINUTES * 60,
            data={"treatment_id": treatment_id, "is_free": True},
            name=f"med_complete_{treatment_id}"
        )
        await db.close()
    except Exception as e:
        logger.error(f"medical_treat_free_callback error: {e}", exc_info=True)


async def medical_treat_paid_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, treatment_id: int):
    """دکتر پولی رو انتخاب می‌کنه - باید قیمت تعیین کنه
    V90: چک تعداد بیمار همزمان"""
    try:
        q = update.callback_query
        doctor = update.effective_user
        await q.answer()
        db = await get_db()
        treatment = await get_treatment(db, treatment_id)
        if not treatment:
            await db.close()
            await q.answer("درمان یافت نشد!", show_alert=True)
            return
        if treatment["doctor_id"] != doctor.id:
            await db.close()
            await q.answer(MEDICAL_NOT_YOUR_TREATMENT_MSG, show_alert=True)
            return
        if treatment["status"] != "pending":
            await db.close()
            await q.answer("این درمان قبلاً شروع شده یا تمام شده!", show_alert=True)
            return
        # V90: چک تعداد بیمار همزمان
        cert = await get_medical_certificate(db, doctor.id)
        clinic_level = cert.get("clinic_level", 1) if cert else 1
        max_concurrent = clinic_level
        async with db.execute(
            "SELECT COUNT(*) FROM medical_treatments WHERE doctor_id = ? AND status = 'pending' AND treatment_type IN ('free', 'paid')",
            (doctor.id,)
        ) as cur:
            active_count = (await cur.fetchone())[0]
        if active_count >= max_concurrent:
            await db.close()
            await q.answer(
                f"⏳ شما در حال درمان {to_persian_num(active_count)} بیمار هستید!\n"
                f"🏥 سطح مطب: {to_persian_num(clinic_level)} (حداکثر {to_persian_num(max_concurrent)} همزمان)\n"
                f"💡 صبر کنید یا مطب رو ارتقا بدید!",
                show_alert=True
            )
            return
        # علامت‌گذاری درمان به عنوان paid_wait_price (منتظر تعیین قیمت)
        await db.execute(
            "UPDATE medical_treatments SET treatment_type = 'paid_wait_price' WHERE id = ?",
            (treatment_id,)
        )
        await db.commit()
        patient_name = treatment.get("patient_name") or "بیمار"
        # نمایش دکمه‌های قیمت به دکتر
        kb = KB([
            [IKB("5,000 🪙", f"med_setprice_{treatment_id}_5000", COLOR_GREEN),
             IKB("10,000 🪙", f"med_setprice_{treatment_id}_10000", COLOR_GREEN),
             IKB("15,000 🪙", f"med_setprice_{treatment_id}_15000", COLOR_GREEN)],
            [IKB("20,000 🪙", f"med_setprice_{treatment_id}_20000", COLOR_GREEN)],
            [IKB("❌ انصراف", f"med_treat_ignore_{treatment_id}", COLOR_RED)],
        ])
        try:
            await q.edit_message_text(
                f"💰 <b>درمان پولی</b>\n\n"
                f"🩺 دکتر عزیز، قیمت درمان رو تعیین کن!\n"
                f"👤 بیمار: <b>{esc(patient_name)}</b>\n"
                f"🦠 بیماری: {esc(treatment.get('disease_name') or '')}\n\n"
                f"💡 محدوده قیمت: 5,000 تا 20,000 طلا\n"
                f"⏰ مهلت پرداخت بیمار: 15 دقیقه",
                reply_markup=kb,
                parse_mode="HTML"
            )
        except:
            pass
        await db.close()
    except Exception as e:
        logger.error(f"medical_treat_paid_callback error: {e}", exc_info=True)


async def medical_set_price_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, treatment_id: int, price: int):
    """دکتر قیمت رو تعیین می‌کنه - به بیمار اطلاع داده می‌شه با دکمه پرداخت"""
    try:
        q = update.callback_query
        doctor = update.effective_user
        await q.answer()
        db = await get_db()
        treatment = await get_treatment(db, treatment_id)
        if not treatment:
            await db.close()
            await q.answer("درمان یافت نشد!", show_alert=True)
            return
        if treatment["doctor_id"] != doctor.id:
            await db.close()
            await q.answer(MEDICAL_NOT_YOUR_TREATMENT_MSG, show_alert=True)
            return
        # بررسی قیمت مجاز
        if price < 5000 or price > 20000:
            await db.close()
            await q.answer("قیمت باید بین 5,000 و 20,000 طلا باشد!", show_alert=True)
            return
        # ثبت قیمت و تغییر وضعیت به paid_wait_payment
        now = datetime.now(timezone.utc)
        payment_deadline = now + timedelta(minutes=15)  # 15 دقیقه مهلت پرداخت
        await db.execute(
            "UPDATE medical_treatments SET treatment_type = 'paid_wait_payment', "
            "paid_price = ?, started_at = ?, ends_at = ? WHERE id = ?",
            (price, now.isoformat(), payment_deadline.isoformat(), treatment_id)
        )
        await db.commit()
        patient_name = treatment.get("patient_name") or "بیمار"
        doctor_name = treatment.get("doctor_name") or "دکتر"
        disease_name = treatment.get("disease_name") or ""
        # پیام به دکتر
        try:
            await q.edit_message_text(
                f"✅ <b>قیمت تعیین شد!</b>\n\n"
                f"💰 قیمت: <b>{to_persian_num(price)} طلا</b>\n"
                f"👤 بیمار: <b>{esc(patient_name)}</b>\n"
                f"🦠 بیماری: {esc(disease_name)}\n\n"
                f"⏳ منتظر پرداخت بیمار (15 دقیقه مهلت)...",
                parse_mode="HTML"
            )
        except:
            pass
        # پیام به بیمار با دکمه پرداخت
        pay_kb = KB([
            [IKB(f"💳 پرداخت {to_persian_num(price)} طلا", f"med_pay_{treatment_id}", COLOR_GREEN)],
            [IKB("❌ رد می‌کنم", f"med_reject_pay_{treatment_id}", COLOR_RED)],
        ])
        try:
            await ctx.bot.send_message(
                treatment["patient_id"],
                f"💰 <b>درمان پولی - درخواست پرداخت</b>\n\n"
                f"🩺 دکتر: <b>{esc(doctor_name)}</b>\n"
                f"🦠 بیماری: {esc(disease_name)}\n"
                f"💰 هزینه درمان: <b>{to_persian_num(price)} طلا</b>\n\n"
                f"⏰ مهلت پرداخت: <b>15 دقیقه</b>\n"
                f"⚡ پس از پرداخت، درمان خودکار شروع می‌شه (7 دقیقه)\n\n"
                f"👇 برای پرداخت روی دکمه بزن:",
                reply_markup=pay_kb,
                parse_mode="HTML"
            )
        except:
            pass
        # زمان‌بندی انقضای پرداخت (15 دقیقه)
        ctx.job_queue.run_once(
            medical_payment_timeout_job,
            15 * 60,
            data={"treatment_id": treatment_id, "patient_id": treatment["patient_id"]},
            name=f"med_pay_timeout_{treatment_id}"
        )
        await db.close()
    except Exception as e:
        logger.error(f"medical_set_price_callback error: {e}", exc_info=True)


async def medical_pay_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, treatment_id: int):
    """بیمار پرداخت رو انجام می‌ده - درمان شروع می‌شه
    اگه پول نداشت، به دکتر اطلاع داده می‌شه با دکمه‌های رایگان درمان/ولش کن"""
    try:
        q = update.callback_query
        patient = update.effective_user
        await q.answer()
        db = await get_db()
        treatment = await get_treatment(db, treatment_id)
        if not treatment:
            await db.close()
            await q.answer("درمان یافت نشد!", show_alert=True)
            return
        if treatment["patient_id"] != patient.id:
            await db.close()
            await q.answer(MEDICAL_NOT_YOUR_TREATMENT_MSG, show_alert=True)
            return
        if treatment["treatment_type"] != "paid_wait_payment":
            await db.close()
            await q.answer("این درمان دیگه فعال نیست!", show_alert=True)
            return
        price = treatment.get("paid_price", 0)
        # بررسی طلا
        u = await get_user(db, patient.id)
        if not u:
            await db.close()
            await q.answer("ابتدا /start بزن!", show_alert=True)
            return
        # V80: اگه بیمار پول نداشت - به دکتر اطلاع بده با دکمه‌های مرحمت فرعونی
        if u["gold"] < price:
            # تغییر وضعیت به paid_insufficient (منتظر تصمیم دکتر)
            await db.execute(
                "UPDATE medical_treatments SET treatment_type = 'paid_insufficient' WHERE id = ?",
                (treatment_id,)
            )
            await db.commit()
            doctor_name = treatment.get("doctor_name") or "دکتر"
            patient_name = treatment.get("patient_name") or "بیمار"
            disease_name = treatment.get("disease_name") or ""
            # پیام به بیمار - پنل بسته می‌شه
            try:
                await q.edit_message_text(
                    f"💸 <b>طلای کافی نداری!</b>\n\n"
                    f"💰 نیاز: {to_persian_num(price)} طلا\n"
                    f"💵 موجودی شما: {format_big(u['gold'])} طلا\n\n"
                    f"🩺 به دکتر اطلاع داده شد تا تصمیم بگیره...\n"
                    f"💡 ممکنه دکتر مهربون باشه و رایگان درمانت کنه! 🤭",
                    parse_mode="HTML"
                )
            except:
                pass
            # پیام به دکتر با دکمه‌های مرحمت فرعونی
            mercy_kb = KB([
                [IKB("❤ رایگان درمانش کنم", f"med_mercy_free_{treatment_id}", COLOR_GREEN)],
                [IKB("😶 ولش کنم", f"med_treat_ignore_{treatment_id}", COLOR_RED)],
            ])
            try:
                await ctx.bot.send_message(
                    treatment["doctor_id"],
                    f"💸 <b>بیمار پول نداشت!</b>\n\n"
                    f"👤 بیمار: <b>{esc(patient_name)}</b>\n"
                    f"🦠 بیماری: {esc(disease_name)}\n"
                    f"💰 قیمت تعیین شده: {to_persian_num(price)} طلا\n"
                    f"💵 موجودی بیمار: {format_big(u['gold'])} طلا\n\n"
                    f"🤭 مرحمت فرعونی داشته باش؟\n\n"
                    f"👇 تصمیمت چیه قهرمان؟",
                    reply_markup=mercy_kb,
                    parse_mode="HTML"
                )
            except:
                pass
            await db.close()
            return
        # کسر طلا از بیمار
        await update_user(db, patient.id, gold=u["gold"] - price)
        # ثبت پرداخت و شروع درمان
        now = datetime.now(timezone.utc)
        ends = now + timedelta(minutes=PAID_TREATMENT_MINUTES)
        await db.execute(
            "UPDATE medical_treatments SET treatment_type = 'paid', "
            "paid_at = ?, started_at = ?, ends_at = ?, status = 'pending' WHERE id = ?",
            (now.isoformat(), now.isoformat(), ends.isoformat(), treatment_id)
        )
        await db.commit()
        doctor_name = treatment.get("doctor_name") or "دکتر"
        patient_name = treatment.get("patient_name") or "بیمار"
        # محاسبه نرخ موفقیت
        cert = await get_medical_certificate(db, treatment["doctor_id"])
        cert_level = cert.get("level", 1) if cert else 1
        clinic_level = cert.get("clinic_level", 1) if cert else 1
        cert_info = MEDICAL_CERTIFICATE_LEVELS.get(cert_level, MEDICAL_CERTIFICATE_LEVELS[1])
        success_rate = cert_info["success_rate"] + get_clinic_success_bonus(clinic_level)
        success_rate = min(0.99, success_rate + 0.05)
        # پیام به بیمار
        try:
            await q.edit_message_text(
                f"✅ <b>پرداخت موفق!</b>\n\n"
                f"💰 {to_persian_num(price)} طلا پرداخت شد\n"
                f"🩺 دکتر {esc(doctor_name)} درمان رو شروع کرد!\n"
                f"⏰ زمان درمان: 7 دقیقه\n"
                f"📊 احتمال موفقیت: {to_persian_num(int(success_rate * 100))}٪\n\n"
                f"⏳ صبر کنید...",
                parse_mode="HTML"
            )
        except:
            pass
        # پیام به دکتر
        try:
            await ctx.bot.send_message(
                treatment["doctor_id"],
                f"✅ <b>بیمار پرداخت کرد!</b>\n\n"
                f"💰 {to_persian_num(price)} طلا دریافت شد\n"
                f"🩺 درمان {esc(patient_name)} رو شروع کن!\n"
                f"⏰ زمان درمان: 7 دقیقه\n"
                f"📊 احتمال موفقیت: {to_persian_num(int(success_rate * 100))}٪",
                parse_mode="HTML"
            )
        except:
            pass
        # حذف job انقضای پرداخت
        for j in ctx.job_queue.get_jobs_by_name(f"med_pay_timeout_{treatment_id}"):
            j.schedule_removal()
        # زمان‌بندی پیام‌های پیشرفت و پایان درمان
        for i in range(1, int(PAID_TREATMENT_MINUTES * 60 // TREATMENT_PROGRESS_INTERVAL_SECONDS)):
            ctx.job_queue.run_once(
                medical_treatment_progress_job,
                i * TREATMENT_PROGRESS_INTERVAL_SECONDS,
                data={"treatment_id": treatment_id, "patient_id": treatment["patient_id"]},
                name=f"med_progress_{treatment_id}_{i}"
            )
        # پایان درمان بعد از 7 دقیقه
        ctx.job_queue.run_once(
            medical_treatment_complete_job,
            PAID_TREATMENT_MINUTES * 60,
            data={"treatment_id": treatment_id, "is_free": False, "paid_price": price},
            name=f"med_complete_{treatment_id}"
        )
        await db.close()
    except Exception as e:
        logger.error(f"medical_pay_callback error: {e}", exc_info=True)


async def medical_mercy_free_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, treatment_id: int):
    """V80: دکتر مرحمت می‌کنه و رایگان درمان می‌کنه - وقتی بیمار پول نداشت"""
    try:
        q = update.callback_query
        doctor = update.effective_user
        await q.answer()
        db = await get_db()
        treatment = await get_treatment(db, treatment_id)
        if not treatment:
            await db.close()
            await q.answer("درمان یافت نشد!", show_alert=True)
            return
        if treatment["doctor_id"] != doctor.id:
            await db.close()
            await q.answer(MEDICAL_NOT_YOUR_TREATMENT_MSG, show_alert=True)
            return
        if treatment["treatment_type"] != "paid_insufficient":
            await db.close()
            await q.answer("این درمان دیگه فعال نیست!", show_alert=True)
            return
        # تبدیل به درمان رایگان - شروع درمان
        now = datetime.now(timezone.utc)
        ends = now + timedelta(minutes=FREE_TREATMENT_MINUTES)
        await db.execute(
            "UPDATE medical_treatments SET treatment_type = 'free', "
            "paid_price = 0, started_at = ?, ends_at = ?, status = 'pending' WHERE id = ?",
            (now.isoformat(), ends.isoformat(), treatment_id)
        )
        await db.commit()
        doctor_name = treatment.get("doctor_name") or "دکتر"
        patient_name = treatment.get("patient_name") or "بیمار"
        # محاسبه نرخ موفقیت
        cert = await get_medical_certificate(db, doctor.id)
        cert_level = cert.get("level", 1) if cert else 1
        clinic_level = cert.get("clinic_level", 1) if cert else 1
        cert_info = MEDICAL_CERTIFICATE_LEVELS.get(cert_level, MEDICAL_CERTIFICATE_LEVELS[1])
        success_rate = cert_info["success_rate"] + get_clinic_success_bonus(clinic_level)
        # پیام به دکتر
        try:
            await q.edit_message_text(
                f"❤ <b>مرحمت کردی!</b>\n\n"
                f"🩺 شما {esc(patient_name)} رو رایگان درمان می‌کنی!\n"
                f"⏰ زمان درمان: 10 دقیقه\n"
                f"📊 احتمال موفقیت: {to_persian_num(int(success_rate * 100))}٪\n\n"
                f"⏳ صبر کنید...",
                parse_mode="HTML"
            )
        except:
            pass
        # پیام به بیمار - خبر خوش!
        try:
            await ctx.bot.send_message(
                treatment["patient_id"],
                f"❤ <b>خبر خوش!</b>\n\n"
                f"🩺 دکتر {esc(doctor_name)} مرحمت کرد و رایگان درمانت می‌کنه!\n"
                f"🎁 مرحمت فرعونی!\n"
                f"⏰ زمان درمان: 10 دقیقه\n\n"
                f"⏳ صبر کنید...",
                parse_mode="HTML"
            )
        except:
            pass
        # حذف job انقضای پرداخت (اگه هست)
        for j in ctx.job_queue.get_jobs_by_name(f"med_pay_timeout_{treatment_id}"):
            j.schedule_removal()
        # زمان‌بندی پیام‌های پیشرفت و پایان درمان
        for i in range(1, int(FREE_TREATMENT_MINUTES * 60 // TREATMENT_PROGRESS_INTERVAL_SECONDS)):
            ctx.job_queue.run_once(
                medical_treatment_progress_job,
                i * TREATMENT_PROGRESS_INTERVAL_SECONDS,
                data={"treatment_id": treatment_id, "patient_id": treatment["patient_id"]},
                name=f"med_progress_{treatment_id}_{i}"
            )
        # پایان درمان بعد از 10 دقیقه
        ctx.job_queue.run_once(
            medical_treatment_complete_job,
            FREE_TREATMENT_MINUTES * 60,
            data={"treatment_id": treatment_id, "is_free": True},
            name=f"med_complete_{treatment_id}"
        )
        await db.close()
    except Exception as e:
        logger.error(f"medical_mercy_free_callback error: {e}", exc_info=True)


async def medical_reject_pay_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, treatment_id: int):
    """بیمار پرداخت رو رد می‌کنه - پنل بسته می‌شه و به دکتر اطلاع داده می‌شه"""
    try:
        q = update.callback_query
        patient = update.effective_user
        await q.answer("رد کردی! ❌")
        db = await get_db()
        treatment = await get_treatment(db, treatment_id)
        if not treatment:
            await db.close()
            return
        if treatment["patient_id"] != patient.id:
            await db.close()
            return
        if treatment["treatment_type"] != "paid_wait_payment":
            await db.close()
            return
        # به‌روزرسانی وضعیت
        await db.execute(
            "UPDATE medical_treatments SET status = 'rejected_payment', treatment_type = 'paid_rejected' WHERE id = ?",
            (treatment_id,)
        )
        await db.commit()
        # حذف job انقضای پرداخت
        for j in ctx.job_queue.get_jobs_by_name(f"med_pay_timeout_{treatment_id}"):
            j.schedule_removal()
        doctor_name = treatment.get("doctor_name") or "دکتر"
        patient_name = treatment.get("patient_name") or "بیمار"
        # پیام به بیمار - پنل بسته می‌شه
        try:
            await q.edit_message_text(
                f"❌ <b>پرداخت رد شد!</b>\n\n"
                f"💳 شما درخواست درمان پولی رو رد کردید.\n"
                f"💡 می‌تونی دوباره جستجوی دکتر بزنی!",
                parse_mode="HTML"
            )
        except:
            pass
        # پیام به دکتر
        try:
            await ctx.bot.send_message(
                treatment["doctor_id"],
                f"❌ <b>بیمار پرداخت رو رد کرد!</b>\n\n"
                f"👤 بیمار: {esc(patient_name)}\n"
                f"💡 می‌تونی بیمار دیگه‌ای قبول کنی.",
                parse_mode="HTML"
            )
        except:
            pass
        await db.close()
    except Exception as e:
        logger.error(f"medical_reject_pay_callback error: {e}", exc_info=True)


async def medical_payment_timeout_job(ctx):
    """انقضای مهلت پرداخت بیمار"""
    try:
        data = ctx.job.data
        treatment_id = data["treatment_id"]
        patient_id = data["patient_id"]
        db = await get_db()
        treatment = await get_treatment(db, treatment_id)
        if not treatment:
            await db.close()
            return
        if treatment["treatment_type"] != "paid_wait_payment":
            await db.close()
            return
        # به‌روزرسانی وضعیت
        await db.execute(
            "UPDATE medical_treatments SET status = 'payment_timeout', treatment_type = 'paid_timeout' WHERE id = ?",
            (treatment_id,)
        )
        await db.commit()
        doctor_name = treatment.get("doctor_name") or "دکتر"
        # پیام به بیمار
        try:
            await ctx.bot.send_message(
                patient_id,
                f"⏰ <b>مهلت پرداخت تمام شد!</b>\n\n"
                f"💳 شما درخواست درمان پولی دکتر {esc(doctor_name)} رو پرداخت نکردید.\n"
                f"💡 می‌تونی دوباره جستجوی دکتر بزنی!",
                parse_mode="HTML",
                reply_markup=medical_find_doctor_kb()
            )
        except:
            pass
        # پیام به دکتر
        try:
            await ctx.bot.send_message(
                treatment["doctor_id"],
                f"⏰ <b>بیمار پرداخت نکرد!</b>\n\n"
                f"⏱ مهلت 15 دقیقه تمام شد.\n"
                f"💡 می‌تونی بیمار دیگه‌ای قبول کنی.",
                parse_mode="HTML"
            )
        except:
            pass
        await db.close()
    except Exception as e:
        logger.error(f"medical_payment_timeout_job error: {e}")


async def medical_treat_ignore_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, treatment_id: int):
    """رد کردن بیمار توسط دکتر"""
    try:
        q = update.callback_query
        doctor = update.effective_user
        await q.answer("ولش کردی! 😶")
        db = await get_db()
        treatment = await get_treatment(db, treatment_id)
        if not treatment:
            await db.close()
            return
        if treatment["doctor_id"] != doctor.id:
            await db.close()
            return
        if treatment["status"] != "pending":
            await db.close()
            return
        # به‌روزرسانی وضعیت
        await db.execute(
            "UPDATE medical_treatments SET status = 'ignored' WHERE id = ?",
            (treatment_id,)
        )
        await db.commit()
        # پیام به دکتر
        try:
            await q.edit_message_text(
                "😔 <b>بیمار رو ول کردی!</b>\n\n"
                "💔 امیدوارم دفعه بعد حال بهتری داشته باشی!",
                parse_mode="HTML"
            )
        except:
            pass
        # پیام به بیمار
        try:
            await ctx.bot.send_message(
                treatment["patient_id"],
                MEDICAL_TREATMENT_IGNORED_MSG,
                parse_mode="HTML",
                reply_markup=medical_find_doctor_kb()
            )
        except:
            pass
        await db.close()
    except Exception as e:
        logger.error(f"medical_treat_ignore_callback error: {e}", exc_info=True)


# ==================== Job های درمان ====================

async def medical_treatment_progress_job(ctx):
    """ارسال پیام پیشرفت درمان
    V85: پیام‌ها به دکتر هم ارسال می‌شه - 70٪ نگران‌کننده، 30٪ خوشحال‌کننده"""
    try:
        data = ctx.job.data
        treatment_id = data["treatment_id"]
        patient_id = data["patient_id"]
        # دریافت اطلاعات درمان برای دکتر
        db = await get_db()
        treatment = await get_treatment(db, treatment_id)
        doctor_id = treatment["doctor_id"] if treatment else None
        await db.close()
        # V85: پیام‌های پیشرفت - 70٪ نگران‌کننده، 30٪ خوشحال‌کننده
        import random as _rnd
        if _rnd.random() < 0.70:
            # نگران‌کننده
            concerning_msgs = [
                "😰 بیمار به شدت بی‌حال شد... نبضش ضعیف شده!",
                "🩸 خونریزی کنترل نشدنی! باید سریع کاری کنم!",
                "💔 حال بیمار بدتر شد... خدایا کمکم کن!",
                "⚠️ تب بیمار بالاتر رفت! دارو جواب نمی‌ده!",
                "😱 بیمار بیهوش شد! باید فوری کاری کنم!",
                "🤮 بیمار استفراغ کرد! حالش بد شد!",
                "💥 یه عفونت جدید ظاهر شد! اوضاع خراب می‌شه!",
                "🆘 بیمار نفس‌نفس می‌زنه! نمی‌تونم درست تنفس کنه!",
                "🌡️ دما به 40 درجه رسید! خطرناک!",
                "💀 برای یه لحظه نبض بیمار قطع شد! ولی برگشت!",
                "😰 دست‌هام می‌لرزه... بیمار رو از دست نمی‌دم!",
                "⚠️ بیمار داره از هوش می‌ره! باید سریع باشم!",
                "🩺 صدای قلب بیمار ضعیف شده... نگرانم!",
                "🔥 التهاب بیشتر شد! باید مراقب باشم!",
                "😵 بیمار هذیان می‌گه! تب داره مغزش رو تحت تاثیر قرار می‌ده!",
                "🐍 یه مار سمی از پنجره درمانگاه وارد شد! بیمار پرید بالا و دوباره غش کرد!",
                "🦂 یه عقرب فرعونی توی تخت بیمار خوابیده بود! مأموریت: نجات تخت!",
                "🏺 کوزه شربت مقدس شکست! بوش کل اتاق رو گرفته و بیمار خمیازه می‌کشه!",
                "👻 بیمار با هذیان می‌گه روح یه فرعون بالای سرش وایساده! پرده رو ببند!",
                "📜 نسخه مومیایی‌شده قدیمی رو پیدا کردم... بوی نعنا می‌ده!",
                "🦗 ملخ‌ها به درمانگاه حمله کردن! بیمار با بالش داره دفاع هوایی می‌کنه!",
                "🪤 یه موش وسط راهرو جلوی ویلچر بیمار رد شد! پرستار فریاد زد!",
                "🧻 دستمال کاغذی تموم شد! بیمار آبریزش‌بینی وحشتناک پیدا کرد!",
                "🚿 شیر آب درمانگاه ترکید! بیمار با کیسه یخ داره شنا می‌کنه!",
                "🕯️ برق رفت! بیمار تو تاریکی صدای ترسناک می‌زنه... فقط کبریت آوردم!",
                "🐀 موش‌ها داروها رو بردن! حالا باید با دندان روی هم بیمار رو نگه دارم!",
                "🌪️ طوفان شنی رسید! پنجره بازه و بیمار زیر تخت قایم شده!",
                "🪑 صندلی دکتر شکست! بیمار خندید و دردش امتحان کرد... این یعنی پیشرفت؟!",
                "🍲 سوپ بیمار سوخت! بوی دود همه درمانگاه رو برداشته و بیمار سرفه می‌کنه!",
                "🐝 زنبور وارد اتاق عمل شد! با تابلوی «تعویض تخت فوری» معامله کردم!",
                "📱 بیمار ول کرد گوشی رو تو سوپ! حالا باید با ظرف بشورمش!",
                "🪩 بیمار دیشب تو عروسی رقصیده و پاش پیچ خورده! میگه «دکتر من دیگه نمی‌رقصم!»",
                "🛏️ پایه تخت بیمار شکست و بیمار با شیب ۳۰ درجه می‌خوابه!",
                "🪞 بیمار آینه رو دید و گفت «منم؟!» و دوباره غش کرد!",
                "🐫 شتر تحویل‌دهنده دارو دیر کرد! بیمار دارو نداره و داره قهقهه می‌زنه!",
                "🔥 داغ‌ترین روز ساله! یخ‌ها آب شدن و بیمار داره به نیل فکر می‌کنه!",
                "🩹 ۱۲۰ باند مصرف شد! بیمار شبیه مومیایی شده که راه می‌ره!",
            ]  # V131: اتفاق‌های جدید (۲۲ نگران‌کننده)
            progress_msg = _rnd.choice(concerning_msgs)
            emoji = "😰"
        else:
            # خوشحال‌کننده
            happy_msgs = [
                "😊 بیمار داره لبخند می‌زنه! داره بهتر می‌شه!",
                "✨ تب داره میاد پایین! دارو جواب داد!",
                "💪 بیمار قدرت پیدا کرد! حالش خوبه!",
                "🌟 معجزه! بیمار یهو بهتر شد!",
                "🎉 نبض بیما قوی شد! نگران نباش!",
                "💖 بیمار چشماشو باز کرد! حالش خوبه!",
                "🌸 رنگ صورت بیمار برگشت! داره خوب می‌شه!",
                "😎 بیمار شوخی کرد! یعنی حالش خوبه!",
                "🥰 بیمار از من تشکر کرد! دلگرمی داد!",
                "💎 درمان عالی پیش می‌ره! بیمار بهتره!",
                "🌈 نور امید! بیمار داره سالم می‌شه!",
                "🦋 مثل پروانه! بیمار از بیماری در می‌آد!",
                "🎊 بیمار بلند شد و زنگ زندگی رو زد! تخت رو ردیف کردم!",
                "🎵 بیمار زیر نفسش آهنگ می‌خونه! یعنی روحیه‌ش برگشته!",
                "🍕 اشتهاش برگشته! دو تا پرس کباب نخورد ولی یه پرس خورد!",
                "💧 آب نیل رو با حوصله خورد! همه چی داره خوب پیش می‌ره!",
                "🏋️ بیمار نشست و بلند شد بدون کمک! عضله‌ها دارن بیدار می‌شن!",
                "😄 شوخی کرد و خندید! خنده بهترین داروی دنیاست!",
                "🕊️ یه کبوتر سفید به پنجره نشست! بیمار گفت «این نشونه‌ی شفاست!» — قبوله!",
                "📈 نمودار تب فقط پایین می‌ره! دارو داره عالی جواب می‌ده!",
                "🧦 جوراب‌های ناجورش رو درآورد و جفت‌ش کرد! داره مرتب می‌شه!",
                "🛌 شب اولین بار کامل خوابید! صبح با انرژی بیدار شد!",
                "🎨 شروع کرد به کشیدن نقشه اهرام روی دفترش! خلاقیت برگشته!",
                "💪 خودش ایستاد و گفت «من فرعونم، نه بیمار!» — اینه روح فرعونی!",
                "🍰 مادرش اومد و کیک آورد! به همه پرستارها رسید!",
                "☀️ اولین بار آفتاب رو تحمل کرد! رنگش برگشته!",
                "🤝 با همسایه تخت آشتی کرد! دعوای قبلی یادش رفت!",
            ]  # V131: اتفاق‌های جدید (۱۵ خوشحال‌کننده)
            progress_msg = _rnd.choice(happy_msgs)
            emoji = "😊"
        # V131: احترام به تنظیم «پیشرفت درمان» هر دو طرف (بیمار/دکتر)
        try:
            from utils.helpers import user_setting_on
            send_to_patient = await user_setting_on(patient_id, "notif_treatment")
            send_to_doctor = bool(doctor_id) and await user_setting_on(doctor_id, "notif_treatment")
        except Exception:
            send_to_patient, send_to_doctor = True, bool(doctor_id)
        # ارسال به بیمار
        if send_to_patient:
            try:
                await ctx.bot.send_message(
                    patient_id,
                    f"🩺 <b>پیشرفت درمان شما</b>\n\n{progress_msg}",
                    parse_mode="HTML"
                )
            except:
                pass
        # V90: ارسال به دکتر - پیام جداگانه و واضح
        if send_to_doctor:
            try:
                await ctx.bot.send_message(
                    doctor_id,
                    f"👨‍⚕️ <b>پیشرفت درمان شما</b>\n\n"
                    f"📊 وضعیت بیمار: {progress_msg}",
                    parse_mode="HTML"
                )
            except:
                pass
    except Exception as e:
        logger.error(f"medical_treatment_progress_job error: {e}")


async def medical_treatment_complete_job(ctx):
    """اتمام درمان و اعلام نتیجه"""
    try:
        data = ctx.job.data
        treatment_id = data["treatment_id"]
        is_free = data.get("is_free", True)
        paid_price = data.get("paid_price", 0)  # V79: قیمت پرداختی بیمار
        db = await get_db()
        treatment = await get_treatment(db, treatment_id)
        if not treatment:
            await db.close()
            return
        if treatment["status"] in ("success", "failed", "ignored", "timeout"):
            await db.close()
            return
        # محاسبه نرخ موفقیت
        cert = await get_medical_certificate(db, treatment["doctor_id"])
        cert_level = cert.get("level", 1) if cert else 1
        clinic_level = cert.get("clinic_level", 1) if cert else 1
        cert_info = MEDICAL_CERTIFICATE_LEVELS.get(cert_level, MEDICAL_CERTIFICATE_LEVELS[1])
        success_rate = cert_info["success_rate"] + get_clinic_success_bonus(clinic_level)
        if not is_free:
            success_rate = min(0.99, success_rate + 0.05)
        # نتیجه
        success = random.random() < success_rate
        # نسخه پزشکی
        prescription = None
        if success:
            prescription = get_random_prescription(treatment.get("disease_name", ""), treatment.get("disease_id", 1))
            # اگه بیماری سطح 3+ بود، سطح بیماری رو از disease_id تشخیص بده
            disease = await get_disease(db, treatment.get("disease_id"))
            if disease:
                prescription = get_random_prescription(disease["name"], disease["level"])
        # تکمیل درمان
        await complete_treatment(db, treatment_id, success, prescription)
        # V84: 25 XP برای درمان موفق بیماری (به دکتر)
        if success:
            try:
                from db import add_player_xp, MAX_PLAYER_LEVEL
                new_level, leveled_up, _ = await add_player_xp(db, treatment["doctor_id"], 50)  # V109: 30 -> 50
                if leveled_up:
                    from handlers.v95_features import send_level_up_notification
                    u_updated = await get_user(db, treatment["doctor_id"])
                    total_xp = u_updated.get("level_xp", 0) if u_updated else 0
                    await send_level_up_notification(ctx, treatment["doctor_id"], new_level, total_xp)
            except Exception as e:
                logger.error(f"XP add for treatment success error: {e}")
        # V79: پاداش به دکتر - اگه درمان پولی بود، قیمت پرداختی بیمار به دکتر داده می‌شه
        # + پاداش پایه هم به دکتر داده می‌شه (پاداش جایزه از سیستم)
        doctor_reward = treatment["reward"]
        if success:
            doctor = await get_user(db, treatment["doctor_id"])
            if doctor:
                total_reward = doctor["gold"] + doctor_reward
                # اگه درمان پولی بود و بیمار پرداخت کرده، اون مبلغ هم به دکتر داده می‌شه
                if paid_price > 0:
                    total_reward += paid_price
                await update_user(db, treatment["doctor_id"], gold=total_reward)
        # پیام به دکتر
        doctor_name = treatment.get("doctor_name") or "دکتر"
        patient_name = treatment.get("patient_name") or "بیمار"
        if success:
            if paid_price > 0:
                # درمان پولی موفق
                doctor_msg = (
                    f"🎉 <b>درمان پولی موفق!</b> 🎉\n\n"
                    f"🩺 شما <b>{esc(patient_name)}</b> رو با موفقیت درمان کردید!\n"
                    f"💰 مبلغ دریافتی از بیمار: <b>{to_persian_num(paid_price)} طلا</b>\n"
                    f"🎁 پاداش جایزه سیستم: <b>{to_persian_num(doctor_reward)} طلا</b>\n"
                    f"📊 مجموع: <b>{to_persian_num(paid_price + doctor_reward)} طلا</b> به حسابتون اضافه شد!\n\n"
                    f"📋 <b>نسخه‌ای که دادید:</b>\n<blockquote>{esc(prescription)}</blockquote>"
                )
                patient_msg = (
                    f"🎉 <b>معجزه شد رفیق!</b> 🎉\n\n"
                    f"🩺 دکتر <b>{esc(doctor_name)}</b> با عشق و علاقه <b>{esc(patient_name)}</b> رو درمان کرد! ❤\n\n"
                    f"💰 هزینه پرداختی: {to_persian_num(paid_price)} طلا\n"
                    f"⭐ اعتبار دکتر: +1\n\n"
                    f"📋 <b>نسخه پزشکی دلنشین:</b>\n"
                    f"<blockquote>{esc(prescription)}</blockquote>\n\n"
                    f"🌸 زود خوب شو که امپراتوری بهت نیاز داره!"
                )
            else:
                # درمان رایگان موفق
                doctor_msg = (
                    f"🎉 <b>درمان موفق!</b> 🎉\n\n"
                    f"🩺 شما <b>{esc(patient_name)}</b> رو با موفقیت درمان کردید!\n"
                    f"💰 پاداش: <b>{to_persian_num(doctor_reward)} طلا</b> به حسابتون اضافه شد!\n\n"
                    f"📋 <b>نسخه‌ای که دادید:</b>\n<blockquote>{esc(prescription)}</blockquote>"
                )
                patient_msg = MEDICAL_TREATMENT_SUCCESS_MSG.format(
                    doctor_name=esc(doctor_name),
                    patient_name=esc(patient_name),
                    reward=to_persian_num(doctor_reward),
                    prescription=esc(prescription),
                )
            # دکمه ریویو برای بیمار
            review_kb = medical_review_kb(treatment_id)
        else:
            if paid_price > 0:
                # درمان پولی ناموفق - بیمار پولش رو پس می‌گیره (یا نصفش)
                refund = int(paid_price * 0.5)  # 50٪ برگشت
                if refund > 0:
                    patient = await get_user(db, treatment["patient_id"])
                    if patient:
                        await update_user(db, treatment["patient_id"], gold=patient["gold"] + refund)
                doctor_msg = (
                    f"💔 <b>درمان پولی ناموفق!</b>\n\n"
                    f"🩺 متأسفانه درمان <b>{esc(patient_name)}</b> جواب نداد...\n"
                    f"🦠 بیماری خیلی قوی بود!\n"
                    f"💡 50٪ مبلغ به بیمار برگشت داده شد.\n"
                    f"💪 دفعه بعد موفق میشی!"
                )
                patient_msg = (
                    f"💔 <b>متأسفانه درمان جواب نداد...</b> 💔\n\n"
                    f"🩺 دکتر {esc(doctor_name)} تمام تلاشش رو کرد ولی...\n"
                    f"🦠 بیماری خیلی قوی بود!\n\n"
                    f"💰 50٪ مبلغ پرداختی ({to_persian_num(refund)} طلا) به شما برگشت داده شد.\n\n"
                    f"💡 می‌تونی دوباره جستجوی دکتر بزنی!"
                )
            else:
                doctor_msg = (
                    f"💔 <b>درمان ناموفق!</b>\n\n"
                    f"🩺 متأسفانه درمان <b>{esc(patient_name)}</b> جواب نداد...\n"
                    f"🦠 بیماری خیلی قوی بود!\n"
                    f"💪 دفعه بعد موفق میشی!"
                )
                patient_msg = MEDICAL_TREATMENT_FAILED_MSG.format(doctor_name=esc(doctor_name))
            review_kb = medical_back_kb("med_menu")
        # ارسال به دکتر
        try:
            await ctx.bot.send_message(treatment["doctor_id"], doctor_msg, parse_mode="HTML")
        except:
            pass
        # ارسال به بیمار
        try:
            await ctx.bot.send_message(
                treatment["patient_id"], patient_msg,
                parse_mode="HTML", reply_markup=review_kb
            )
        except:
            pass
        # بررسی دستاوردها برای دکتر
        try:
            earned = await check_medical_achievements(db, treatment["doctor_id"])
            for ach in earned:
                try:
                    await ctx.bot.send_message(
                        treatment["doctor_id"],
                        MEDICAL_ACHIEVEMENT_EARNED_MSG.format(
                            emoji=ach["emoji"],
                            name=ach["name"],
                            description=ach["description"],
                        ),
                        parse_mode="HTML"
                    )
                except:
                    pass
        except:
            pass
        await db.close()
    except Exception as e:
        logger.error(f"medical_treatment_complete_job error: {e}", exc_info=True)


async def medical_treatment_timeout_job(ctx):
    """انقضای زمان پاسخ دکتر"""
    try:
        data = ctx.job.data
        treatment_id = data["treatment_id"]
        patient_id = data["patient_id"]
        db = await get_db()
        treatment = await get_treatment(db, treatment_id)
        if not treatment:
            await db.close()
            return
        if treatment["status"] != "pending":
            await db.close()
            return
        # به‌روزرسانی وضعیت
        await db.execute(
            "UPDATE medical_treatments SET status = 'timeout' WHERE id = ?",
            (treatment_id,)
        )
        await db.commit()
        # پیام به بیمار
        try:
            await ctx.bot.send_message(
                patient_id,
                MEDICAL_TREATMENT_TIMEOUT_MSG,
                parse_mode="HTML",
                reply_markup=medical_find_doctor_kb()
            )
        except:
            pass
        # پیام به دکتر
        try:
            await ctx.bot.send_message(
                treatment["doctor_id"],
                "⏰ <b>زمان پاسخ به بیمار تمام شد!</b>\n"
                "🤭 بیمار دیگه منتظر نمونه...",
                parse_mode="HTML"
            )
        except:
            pass
        await db.close()
    except Exception as e:
        logger.error(f"medical_treatment_timeout_job error: {e}")


# ==================== ریویو دکتر ====================

async def medical_review_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, treatment_id: int, rating: int):
    """ثبت ریویو دکتر توسط بیمار"""
    try:
        q = update.callback_query
        user = update.effective_user
        await q.answer()
        db = await get_db()
        treatment = await get_treatment(db, treatment_id)
        if not treatment:
            await db.close()
            await q.answer("درمان یافت نشد!", show_alert=True)
            return
        if treatment["patient_id"] != user.id:
            await db.close()
            await q.answer(MEDICAL_NOT_YOUR_TREATMENT_MSG, show_alert=True)
            return
        # بررسی اینکه قبلاً ریویو داده یا نه
        async with db.execute(
            "SELECT 1 FROM doctor_reviews WHERE treatment_id = ?", (treatment_id,)
        ) as cur:
            if await cur.fetchone():
                await db.close()
                await q.answer(MEDICAL_REVIEW_ALREADY_MSG, show_alert=True)
                return
        # افزودن ریویو
        await add_doctor_review(db, treatment["doctor_id"], user.id, rating,
                                "خیلی ممنون از درمان!", treatment_id)
        # بررسی دستاوردها برای دکتر
        earned = await check_medical_achievements(db, treatment["doctor_id"])
        await db.close()
        await safe_reply(update, ctx,
            MEDICAL_REVIEW_THANK_MSG.format(rating=to_persian_num(rating)),
            medical_back_kb("med_menu"))
        # ارسال پیام دستاورد به دکتر
        for ach in earned:
            try:
                await ctx.bot.send_message(
                    treatment["doctor_id"],
                    MEDICAL_ACHIEVEMENT_EARNED_MSG.format(
                        emoji=ach["emoji"],
                        name=ach["name"],
                        description=ach["description"],
                    ),
                    parse_mode="HTML"
                )
            except:
                pass
    except Exception as e:
        logger.error(f"medical_review_callback error: {e}", exc_info=True)


# ==================== بیمه درمانی ====================

async def medical_insurance_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش منوی بیمه درمانی"""
    try:
        q = update.callback_query
        await q.answer()
        db = await get_db()
        u = await get_user(db, update.effective_user.id)
        insurance = await get_insurance(db, update.effective_user.id)
        await db.close()
        status = "❌ بیمه فعال نداری"
        if insurance:
            try:
                expires = datetime.fromisoformat(insurance["expires_at"])
                now = datetime.now(timezone.utc)
                days_left = (expires - now).days
                status = MEDICAL_INSURANCE_ACTIVE_MSG.format(
                    expires_at=f"{to_persian_num(days_left)} روز دیگر"
                )
            except:
                pass
        text = MEDICAL_INSURANCE_MSG.format(status=status)
        await safe_reply(update, ctx, text, medical_insurance_kb())
    except Exception as e:
        logger.error(f"medical_insurance_callback error: {e}", exc_info=True)


async def medical_buy_insurance_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """خرید بیمه درمانی"""
    try:
        q = update.callback_query
        user = update.effective_user
        await q.answer()
        db = await get_db()
        u = await get_user(db, user.id)
        if not u:
            await db.close()
            await q.answer("ابتدا /start بزن!", show_alert=True)
            return
        if u["gold"] < MEDICAL_INSURANCE_COST:
            await db.close()
            await safe_reply(update, ctx,
                MEDICAL_NO_GOLD_MSG.format(needed=to_persian_num(MEDICAL_INSURANCE_COST)),
                medical_back_kb("med_insurance"))
            return
        await update_user(db, user.id, gold=u["gold"] - MEDICAL_INSURANCE_COST)
        await buy_insurance(db, user.id)
        await db.close()
        await safe_reply(update, ctx, MEDICAL_INSURANCE_BOUGHT_MSG, medical_back_kb("med_menu"))
    except Exception as e:
        logger.error(f"medical_buy_insurance_callback error: {e}", exc_info=True)


# ==================== مطب من ====================

async def medical_my_clinic_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش اطلاعات مطب دکتر"""
    try:
        q = update.callback_query
        await q.answer()
        db = await get_db()
        cert = await get_medical_certificate(db, update.effective_user.id)
        if not cert or cert.get("level", 0) == 0:
            await db.close()
            await safe_reply(update, ctx, MEDICAL_NO_CERT_MSG, medical_back_kb("med_certificate"))
            return
        rating, rating_count = await get_doctor_rating(db, update.effective_user.id)
        cert_level = cert.get("level", 1)
        clinic_level = cert.get("clinic_level", 1)
        bonus = get_clinic_success_bonus(clinic_level) * 100
        text = MEDICAL_CLINIC_MSG.format(
            cert_level=to_persian_num(cert_level),
            clinic_level=to_persian_num(clinic_level),
            bonus=to_persian_num(int(bonus)),
            total_treatments=to_persian_num(cert.get("total_treatments", 0)),
            successful_treatments=to_persian_num(cert.get("successful_treatments", 0)),
            total_earned=cert.get("total_earned", 0),
            rating=rating,
            rating_count=to_persian_num(rating_count),
        )
        await safe_reply(update, ctx, text, medical_clinic_kb(clinic_level))
        await db.close()
    except Exception as e:
        logger.error(f"medical_my_clinic_callback error: {e}", exc_info=True)


async def medical_upgrade_clinic_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """ارتقای مطب دکتر"""
    try:
        q = update.callback_query
        user = update.effective_user
        await q.answer()
        db = await get_db()
        u = await get_user(db, user.id)
        cert = await get_medical_certificate(db, user.id)
        if not cert or cert.get("level", 0) == 0:
            await db.close()
            await safe_reply(update, ctx, MEDICAL_NO_CERT_MSG, medical_back_kb("med_certificate"))
            return
        current_level = cert.get("clinic_level", 1)
        if current_level >= 5:
            await db.close()
            await q.answer("مطب شما در بالاترین سطح است!", show_alert=True)
            return
        cost = current_level * 1_000_000
        if u["gold"] < cost:
            await db.close()
            await safe_reply(update, ctx,
                MEDICAL_NO_GOLD_MSG.format(needed=to_persian_num(cost)),
                medical_back_kb("med_my_clinic"))
            return
        await update_user(db, user.id, gold=u["gold"] - cost)
        success, result = await upgrade_clinic(db, user.id)
        await db.close()
        if success:
            await safe_reply(update, ctx,
                MEDICAL_CLINIC_UPGRADED_MSG.format(
                    new_level=to_persian_num(current_level + 1),
                    cost=cost,
                ),
                medical_back_kb("med_my_clinic"))
        else:
            await safe_reply(update, ctx, f"❌ {result}", medical_back_kb("med_my_clinic"))
    except Exception as e:
        logger.error(f"medical_upgrade_clinic_callback error: {e}", exc_info=True)


# ==================== دستاوردهای پزشکی ====================

async def medical_achievements_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش دستاوردهای پزشکی کاربر"""
    try:
        q = update.callback_query
        await q.answer()
        db = await get_db()
        # بررسی دستاوردهای جدید
        await check_medical_achievements(db, update.effective_user.id)
        user_achievements = await get_user_medical_achievements(db, update.effective_user.id)
        await db.close()
        earned_ids = {a["achievement_id"] for a in user_achievements}
        lines = []
        for ach_id, ach in MEDICAL_ACHIEVEMENTS.items():
            if ach_id in earned_ids:
                lines.append(f"✅ {ach['emoji']} <b>{ach['name']}</b>\n   📝 {ach['description']}\n")
            else:
                lines.append(f"❌ {ach['emoji']} <b>{ach['name']}</b>\n   📝 {ach['description']}\n")
        text = MEDICAL_ACHIEVEMENTS_MSG.format(achievements_list="\n".join(lines))
        await safe_reply(update, ctx, text, medical_back_kb("med_menu"))
    except Exception as e:
        logger.error(f"medical_achievements_callback error: {e}", exc_info=True)


# ==================== رتبه‌بندی دکترها ====================

async def medical_top_doctors_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش رتبه‌بندی دکترها"""
    try:
        q = update.callback_query
        await q.answer()
        db = await get_db()
        doctors = await get_top_doctors(db, limit=10)
        await db.close()
        if not doctors:
            await safe_reply(update, ctx,
                "📊 <b>هنوز هیچ دکتری ثبت نشده!</b>\n\nاولین دکتر امپراطوری باش!",
                medical_back_kb("med_menu"))
            return
        lines = ["🏆 <b>تاپ 10 دکتر امپراطوری</b> 🏆\n"]
        medals = ["🥇", "🥈", "🥉"] + ["🔹"] * 7
        for i, d in enumerate(doctors[:10]):
            rating = d.get("rating_sum", 0) / d.get("rating_count", 1) if d.get("rating_count", 0) > 0 else 0
            name = esc(d.get("first_name") or str(d["user_id"]))
            cert_emoji = MEDICAL_CERTIFICATE_LEVELS.get(d.get("level", 1), {}).get("emoji", "📜")
            lines.append(
                f"{medals[i]} {name}\n"
                f"   {cert_emoji} مدرک: سطح {to_persian_num(d.get('level', 0))} | "
                f"🏥 مطب: سطح {to_persian_num(d.get('clinic_level', 1))}\n"
                f"   🎯 درمان موفق: <code>{to_persian_num(d.get('successful_treatments', 0))}</code> | "
                f"💰 درآمد: <code>{to_persian_num(d.get('total_earned', 0))}</code> طلا | "
                f"⭐ {rating:.1f}\n"
            )
        text = MEDICAL_TOP_DOCTORS_MSG.format(doctors_list="\n".join(lines))
        await safe_reply(update, ctx, text, medical_back_kb("med_menu"))
    except Exception as e:
        logger.error(f"medical_top_doctors_callback error: {e}", exc_info=True)


# ==================== قوانین پزشکی ====================

async def medical_rules_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش قوانین پزشکی"""
    try:
        q = update.callback_query
        await q.answer()
        await safe_reply(update, ctx, MEDICAL_RULES_MSG, medical_back_kb("med_menu"))
    except Exception as e:
        logger.error(f"medical_rules_callback error: {e}", exc_info=True)


# ==================== Job های تیک سیستم پزشکی ====================

async def medical_sickness_tick(ctx):
    """چک روزانه مریضی هفتگی کاربران"""
    try:
        db = await get_db()
        # اول بیماری‌های منقضی رو علامت بزن (این کار جریمه 5000 تایی هم اعمال می‌کنه)
        # و notifications برمی‌گردونه
        try:
            notifications = await expire_diseases(db)
            # ارسال اعلان به کاربرانی که بیماریشون منقضی شده
            if notifications and hasattr(ctx, 'bot'):
                for user_id, diseases in notifications.items():
                    try:
                        disease_names = "، ".join(
                            f"{d['disease_emoji']} {esc(d['disease_name'])}" for d in diseases
                        )
                        penalty_per_disease = 5000
                        total_penalty = penalty_per_disease * len(diseases)
                        try:
                            await ctx.bot.send_message(
                                user_id,
                                f"⚠️ <b>بیماری منقضی شد!</b> ⚠️\n\n"
                                f"🦠 شما بیماری‌های زیر رو درمان نکردید و خودبخود منقضی شد:\n"
                                f"{disease_names}\n\n"
                                f"💸 جریمه: <b>{to_persian_num(total_penalty)} طلا</b> "
                                f"({to_persian_num(penalty_per_disease)} طلا برای هر بیماری)\n"
                                f"🛡️ 24 ساعت به این بیماری‌ها ایمن هستید\n\n"
                                f"💡 دفعه بعد زودتر درمان کن!\n"
                                f"🩺 با /med می‌تونی از داروخانه استفاده کنی",
                                parse_mode="HTML"
                            )
                        except Exception:
                            pass
                    except Exception:
                        pass
        except Exception:
            pass
        # پاکسازی ایمنی‌های منقضی
        await cleanup_expired_immunity(db)
        # همه‌گیری‌های منقضی رو هم ببند
        await end_expired_epidemics(db)
        # چک مریضی برای همه کاربران فعال (آخرین فعالیت در 7 روز اخیر)
        week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
        async with db.execute(
            "SELECT user_id FROM users WHERE is_blocked = 0 AND is_jailed = 0 AND last_active > ?",
            (week_ago,)
        ) as cur:
            rows = await cur.fetchall()
        for row in rows:
            user_id = row[0]
            try:
                result = await check_weekly_sickness(db, user_id)
                if result:
                    disease = result["disease"]
                    # ارسال پیام مریضی به کاربر
                    u = await get_user(db, user_id)
                    if u:
                        name = u.get("first_name") or "رفیق"
                        debuff_desc = get_disease_debuff_description(disease["debuff_type"], disease["debuff_value"])
                        _ok_med = True
                        try:
                            from handlers.events import user_notif_on
                            _ok_med = await user_notif_on(db, user_id, "notif_medical")
                        except Exception:
                            _ok_med = True
                        if not _ok_med:
                            continue
                        try:
                            await ctx.bot.send_message(
                                user_id,
                                MEDICAL_SICK_MSG.format(
                                    name=esc(name),
                                    disease_name=esc(disease["name"]),
                                    disease_level=to_persian_num(disease["level"]),
                                    disease_desc=esc(disease["description"]),
                                    debuff_desc=debuff_desc,
                                ),
                                parse_mode="HTML",
                                reply_markup=medical_find_doctor_kb()
                            )
                        except:
                            pass
            except Exception as e:
                logger.error(f"sickness check user {user_id}: {e}")
        await db.close()
    except Exception as e:
        logger.error(f"medical_sickness_tick error: {e}")


# ==================== دستور /med ====================

async def cmd_medical(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دستور /med - نمایش منوی پزشکی"""
    try:
        user = update.effective_user
        is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
        if is_command:
            await send_typing_action(update, ctx)
        db = await get_db()
        await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        # بررسی بیماری‌های فعال
        diseases = await get_user_active_diseases(db, user.id)
        diseases_count = len(diseases)
        await db.close()
        extra_msg = ""
        if diseases_count > 0:
            extra_msg = f"\n🚨 <b>شما {to_persian_num(diseases_count)} بیماری فعال دارید!</b>\n💡 برای درمان، «جستجوی دکتر» بزن!\n"
        text = MEDICAL_MENU_MSG + extra_msg
        await respond(update, ctx, text, medical_menu_kb(), is_important=True)
    except Exception as e:
        logger.error(f"cmd_medical error: {e}", exc_info=True)


# ==================== دستیار ادمین: شروع همه‌گیری ====================

async def admin_start_epidemic(update: Update, ctx: ContextTypes.DEFAULT_TYPE, name: str = None, duration: int = 24):
    """شروع همه‌گیری توسط ادمین"""
    try:
        if update.effective_user.id != ADMIN_ID and not is_admin_user(update.effective_user.id):
            return
        if not name:
            epidemic_names = [
                "طاعون فرعون", "تب خونریزی‌دهنده", "وبای نیل",
                "طاعون سیاه", "تب طلایی", "همه‌گیری لعنتی"
            ]
            name = random.choice(epidemic_names)
        db = await get_db()
        epidemic_id = await start_epidemic(db, name, duration)
        await db.close()
        # ارسال پیام به همه گروه‌ها
        from db import get_all_groups
        groups = await get_all_groups()
        for chat_id in groups:
            try:
                await ctx.bot.send_message(
                    chat_id,
                    MEDICAL_EPIDEMIC_STARTED_MSG.format(
                        name=esc(name),
                        duration=to_persian_num(duration),
                    ),
                    parse_mode="HTML"
                )
                await asyncio.sleep(0.3)
            except:
                pass
        # ارسال به همه کاربران پیوی
        db = await get_db()
        async with db.execute("SELECT user_id FROM users WHERE is_blocked = 0") as cur:
            users = [r[0] for r in await cur.fetchall()]
        await db.close()
        for uid in users:
            try:
                await ctx.bot.send_message(
                    uid,
                    MEDICAL_EPIDEMIC_STARTED_MSG.format(
                        name=esc(name),
                        duration=to_persian_num(duration),
                    ),
                    parse_mode="HTML"
                )
                await asyncio.sleep(0.05)
            except:
                pass
        try:
            await update.message.reply_text(
                f"🦠 همه‌گیری «{name}» شروع شد!\n⏰ مدت: {duration} ساعت",
                parse_mode="HTML"
            )
        except:
            pass
    except Exception as e:
        logger.error(f"admin_start_epidemic error: {e}")


def is_admin_user(user_id):
    """بررسی ادمین بودن"""
    return user_id == ADMIN_ID


# ==================== اطلاعات پروفایل پزشکی ====================

async def get_medical_profile_info(db, user_id):
    """دریافت اطلاعات پزشکی برای نمایش در پروفایل"""
    cert = await get_medical_certificate(db, user_id)
    diseases = await get_user_active_diseases(db, user_id)
    insurance = await get_insurance(db, user_id)
    cert_level = cert.get("level", 0) if cert else 0
    cert_text = f"سطح {to_persian_num(cert_level)}" if cert_level > 0 else "ندارد"
    diseases_count = len(diseases)
    if insurance:
        try:
            expires = datetime.fromisoformat(insurance["expires_at"])
            days_left = (expires - datetime.now(timezone.utc)).days
            insurance_status = f"✅ فعال ({to_persian_num(days_left)} روز)"
        except:
            insurance_status = "✅ فعال"
    else:
        insurance_status = "❌ ندارد"
    if cert:
        rating, rating_count = await get_doctor_rating(db, user_id)
        successful = cert.get("successful_treatments", 0)
        earned = cert.get("total_earned", 0)
    else:
        rating = 0
        rating_count = 0
        successful = 0
        earned = 0
    return MEDICAL_PROFILE_INFO_MSG.format(
        cert_level=cert_text,
        active_diseases=to_persian_num(diseases_count),
        insurance_status=insurance_status,
        successful_treatments=to_persian_num(successful),
        total_earned=earned,
        rating=rating,
        rating_count=to_persian_num(rating_count),
    )


# ==================== V75: داروخانه و خوددرمانی ====================

async def medical_pharmacy_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش داروخانه"""
    try:
        q = update.callback_query
        await q.answer()
        await safe_reply(update, ctx, MEDICAL_PHARMACY_MSG, medical_pharmacy_kb())
    except Exception as e:
        logger.error(f"medical_pharmacy_callback error: {e}", exc_info=True)


async def medical_buy_medicine_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, medicine_key: str):
    """خرید و استفاده از دارو"""
    try:
        q = update.callback_query
        user = update.effective_user
        await q.answer()
        db = await get_db()
        u = await get_user(db, user.id)
        if not u:
            await db.close()
            await q.answer("ابتدا /start بزن!", show_alert=True)
            return
        medicine = SELF_TREATMENT_MEDICINES.get(medicine_key)
        if not medicine:
            await db.close()
            await q.answer("دارو یافت نشد!", show_alert=True)
            return
        # بررسی طلا
        price = medicine["price"]
        if u["gold"] < price:
            await db.close()
            await safe_reply(update, ctx,
                MEDICAL_NO_GOLD_MSG.format(needed=to_persian_num(price)),
                medical_back_kb("med_pharmacy"))
            return
        # بررسی بیماری فعال
        diseases = await get_user_active_diseases(db, user.id)
        if not diseases:
            await db.close()
            await safe_reply(update, ctx, MEDICAL_NO_DISEASE_PHARMACY_MSG, medical_back_kb("med_pharmacy"))
            return
        # بررسی اینکه دارو برای سطح بیماری مناسب باشه
        target_disease = None
        for d in diseases:
            if d["level"] in medicine["treats_levels"]:
                target_disease = d
                break
        if not target_disease:
            await db.close()
            await safe_reply(update, ctx, MEDICAL_WRONG_MEDICINE_MSG, medical_back_kb("med_pharmacy"))
            return
        # کسر طلا
        await update_user(db, user.id, gold=u["gold"] - price)
        # خوددرمانی
        success, message, disease_name = await self_treat(db, user.id, medicine_key)
        await db.close()
        if success:
            await safe_reply(update, ctx,
                MEDICAL_PHARMACY_SUCCESS_MSG.format(
                    medicine_name=medicine["name"],
                    disease_name=esc(disease_name or ""),
                ),
                medical_back_kb("med_menu"))
            # بررسی دستاوردها
            try:
                db = await get_db()
                await check_medical_achievements(db, user.id)
                await db.close()
            except:
                pass
        else:
            await safe_reply(update, ctx,
                MEDICAL_PHARMACY_FAIL_MSG.format(
                    medicine_name=medicine["name"],
                    disease_name=esc(disease_name or ""),
                ),
                medical_back_kb("med_pharmacy"))
    except Exception as e:
        logger.error(f"medical_buy_medicine_callback error: {e}", exc_info=True)


async def medical_immunity_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """نمایش ایمنی‌های فعال کاربر"""
    try:
        q = update.callback_query
        await q.answer()
        db = await get_db()
        # پاکسازی ایمنی‌های منقضی
        await cleanup_expired_immunity(db)
        immunities = await get_user_immunities(db, update.effective_user.id)
        await db.close()
        if not immunities:
            await safe_reply(update, ctx, MEDICAL_NO_IMMUNITY_MSG, medical_back_kb("med_menu"))
            return
        lines = []
        for im in immunities:
            try:
                expires = datetime.fromisoformat(im["expires_at"])
                now = datetime.now(timezone.utc)
                hours_left = int((expires - now).total_seconds() // 3600)
                mins_left = int(((expires - now).total_seconds() % 3600) // 60)
                time_left = f"{to_persian_num(hours_left)} ساعت و {to_persian_num(mins_left)} دقیقه"
            except:
                time_left = "نامشخص"
            lines.append(f"{im['emoji']} <b>{esc(im['name'])}</b>\n   ⏰ زمان باقی‌مانده: {time_left}\n")
        text = MEDICAL_IMMUNITY_LIST_MSG.format(immunities_list="\n".join(lines))
        await safe_reply(update, ctx, text, medical_back_kb("med_menu"))
    except Exception as e:
        logger.error(f"medical_immunity_callback error: {e}", exc_info=True)

