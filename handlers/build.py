"""ساختوساز و تولید"""
import logging, aiosqlite, random
from datetime import datetime, timezone
from telegram import Update
from telegram.ext import ContextTypes
from db import (get_user, ensure_user, get_all_buildings, get_building, update_user,
                production_rate, storage_capacity, upgrade_cost, BUILDING_INFO, get_db)
from utils.keyboards import build_menu_kb, building_actions_kb, back_button
from utils.helpers import touch_user, to_persian_num, progress_bar_unified, esc  # V124-FIX: esc ایمپورت نشده بود و Notify انقضای بیماری NameError میداد!
from utils.messages import COLLECT_MSGS
from handlers.common import safe_edit_send

logger = logging.getLogger(__name__)


async def _get_user_disease_debuffs(db, user_id):
    """دریافت debuff بیماری‌های فعال کاربر"""
    try:
        from handlers.medical_db import get_user_disease_debuffs
        return await get_user_disease_debuffs(db, user_id)
    except Exception:
        return {"production_penalty": 0, "build_penalty": 0, "diseases_count": 0}


async def cmd_build(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
        if is_command:
            from utils.helpers import send_typing_action, send_command_sticker
            await send_typing_action(update, ctx)
            await send_command_sticker(update, "build")
        db = await get_db()
        await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        buildings = await get_all_buildings(db, user.id)
        # دریافت debuff بیماری‌های فعال
        debuffs = await _get_user_disease_debuffs(db, user.id)
        prod_debuff = debuffs.get("production_penalty", 0)
        build_debuff = debuffs.get("build_penalty", 0)
        diseases_count = debuffs.get("diseases_count", 0)
        lines = ["🏗️ <b>ساختوساز امپراطوری</b> 🏗️\n"]
        # هشدار بیماری
        if diseases_count > 0:
            lines.append(f"🦠 <b>شما {to_persian_num(diseases_count)} بیماری فعال دارید!</b>")
            if prod_debuff > 0:
                lines.append(f"   ⚠️ تولید منابع: -{to_persian_num(prod_debuff)}٪")
            if build_debuff > 0:
                lines.append(f"   ⚠️ هزینه ارتقا: +{to_persian_num(build_debuff)}٪")
            lines.append(f"   💡 برای درمان: /med\n")
        for btype, info in BUILDING_INFO.items():
            b = buildings.get(btype)
            if b:
                stored = b["stored"] or 0
                cap = storage_capacity(b["level"])
                rate = production_rate(btype, b["level"])
                # اعمال debuff برای نمایش
                display_rate = rate
                if prod_debuff > 0:
                    from handlers.medical_db import apply_production_debuff
                    display_rate = apply_production_debuff(rate, prod_debuff)
                lines.append(f"{info['name']} - سطح {to_persian_num(b['level'])}")
                lines.append(f"   📦 انبار: {to_persian_num(stored)}/{to_persian_num(cap)}")
                # نوار پیشرفت انبار
                lines.append(f"   {progress_bar_unified(stored, cap, width=20)}")
                if display_rate < rate:
                    lines.append(f"   ⚡ تولید: {to_persian_num(display_rate)}/دقیقه ⚠️ (بدون بیماری: {to_persian_num(rate)})\n")
                else:
                    lines.append(f"   ⚡ تولید: {to_persian_num(rate)}/دقیقه\n")
        text = "\n".join(lines)
        await safe_edit_send(update, text, build_menu_kb())
        await db.close()
    except Exception as e:
        logger.error(f"cmd_build error: {e}", exc_info=True)


async def building_detail(update: Update, ctx: ContextTypes.DEFAULT_TYPE, btype: str):
    try:
        user = update.effective_user
        db = await get_db()
        await ensure_user(db, user.id, user.username, user.first_name)
        b = await get_building(db, user.id, btype)
        if not b:
            await update.callback_query.answer("ساختمان یافت نشد!", show_alert=True)
            return
        info = BUILDING_INFO[btype]
        stored = b["stored"] or 0
        cap = storage_capacity(b["level"])
        rate = production_rate(btype, b["level"])
        cost = upgrade_cost(btype, b["level"])
        # دریافت debuff بیماری‌های فعال
        debuffs = await _get_user_disease_debuffs(db, user.id)
        prod_debuff = debuffs.get("production_penalty", 0)
        build_debuff = debuffs.get("build_penalty", 0)
        # محاسبه rate و cost با اعمال debuff
        display_rate = rate
        if prod_debuff > 0:
            from handlers.medical_db import apply_production_debuff
            display_rate = apply_production_debuff(rate, prod_debuff)
        display_cost = cost
        if build_debuff > 0:
            from handlers.medical_db import apply_build_cost_penalty
            display_cost = {k: apply_build_cost_penalty(v, build_debuff) for k, v in cost.items()}
        # نوار پیشرفت انبار
        storage_bar = progress_bar_unified(stored, cap, width=25)
        text = (
            f"{info['name']}\n\n"
            f"📊 <b>سطح فعلی:</b> {to_persian_num(b['level'])}/50\n"
        )
        if display_rate < rate:
            text += f"⚡ <b>تولید:</b> {to_persian_num(display_rate)} در دقیقه ⚠️ (بدون بیماری: {to_persian_num(rate)})\n"
        else:
            text += f"⚡ <b>تولید:</b> {to_persian_num(rate)} در دقیقه\n"
        text += (
            f"📦 <b>انبار:</b> {to_persian_num(stored)}/{to_persian_num(cap)}\n"
            f"{storage_bar}\n\n"
            f"⬆️ <b>ارتقا به سطح {to_persian_num(b['level'] + 1)}:</b>\n"
        )
        if display_cost["gold"] > cost["gold"]:
            text += f"🪙 طلا: {to_persian_num(display_cost['gold'])} ⚠️ (بدون بیماری: {to_persian_num(cost['gold'])})\n"
        else:
            text += f"🪙 طلا: {to_persian_num(display_cost['gold'])}\n"
        if display_cost.get("stone"): text += f"🪨 سنگ: {to_persian_num(display_cost['stone'])}\n"
        if display_cost.get("wood"): text += f"🪵 چوب: {to_persian_num(display_cost['wood'])}\n"
        if display_cost.get("wheat"): text += f"🌾 گندم: {to_persian_num(display_cost['wheat'])}\n"
        # هشدار بیماری
        if prod_debuff > 0 or build_debuff > 0:
            text += f"\n🦠 <b>بیماری فعال:</b>\n"
            if prod_debuff > 0:
                text += f"   ⚠️ تولید: -{to_persian_num(prod_debuff)}٪\n"
            if build_debuff > 0:
                text += f"   ⚠️ هزینه ارتقا: +{to_persian_num(build_debuff)}٪\n"
            text += f"   💡 برای درمان: /med\n"
        await safe_edit_send(update, text, building_actions_kb(btype))
        await db.close()
    except Exception as e:
        logger.error(f"building_detail error: {e}", exc_info=True)


async def upgrade_building(update: Update, ctx: ContextTypes.DEFAULT_TYPE, btype: str):
    try:
        user = update.effective_user
        q = update.callback_query
        db = await get_db()
        b = await get_building(db, user.id, btype)
        if not b:
            await q.answer("ساختمان یافت نشد!", show_alert=True)
            return
        if b["level"] >= 50:
            await q.answer("به حداکثر سطح رسیدی!", show_alert=True)
            return
        u = await get_user(db, user.id)
        cost = upgrade_cost(btype, b["level"])
        # اعمال debuff بیماری‌های فعال - افزایش هزینه ساخت
        debuffs = await _get_user_disease_debuffs(db, user.id)
        build_debuff = debuffs.get("build_penalty", 0)
        if build_debuff > 0:
            from handlers.medical_db import apply_build_cost_penalty
            original_gold = cost["gold"]
            cost = {k: apply_build_cost_penalty(v, build_debuff) for k, v in cost.items()}
            # اگه هزینه افزایش پیدا کرده، به کاربر اطلاع بده
            if cost["gold"] > original_gold:
                pass  # در ادامه بهش پیام داده می‌شه
        if u["gold"] < cost["gold"]:
            if build_debuff > 0:
                await q.answer(
                    f"🪙 طلا کافی نیست!\n"
                    f"⚠️ بیماری باعث افزایش {to_persian_num(build_debuff)}٪ هزینه شده!",
                    show_alert=True
                )
            else:
                await q.answer("🪙 طلا کافی نیست!", show_alert=True)
            return
        if cost.get("stone", 0) and u["stone"] < cost["stone"]:
            await q.answer("🪨 سنگ کافی نیست!", show_alert=True)
            return
        if cost.get("wood", 0) and u["wood"] < cost["wood"]:
            await q.answer("🪵 چوب کافی نیست!", show_alert=True)
            return
        if cost.get("wheat", 0) and u["wheat"] < cost["wheat"]:
            await q.answer("🌾 گندم کافی نیست!", show_alert=True)
            return
        await update_user(db, user.id,
                          gold=u["gold"] - cost["gold"],
                          stone=u["stone"] - cost.get("stone", 0),
                          wood=u["wood"] - cost.get("wood", 0),
                          wheat=u["wheat"] - cost.get("wheat", 0))
        await db.execute("UPDATE buildings SET level = level + 1 WHERE id = ?", (b["id"],))
        await db.commit()
        success_msg = f"🎉 ارتقا به سطح {to_persian_num(b['level'] + 1)}!"
        if build_debuff > 0:
            success_msg += f"\n⚠️ بیماری {to_persian_num(build_debuff)}٪ هزینه رو افزایش داد!"
        await q.answer(success_msg, show_alert=True)
        await building_detail(update, ctx, btype)
        await db.close()
    except Exception as e:
        logger.error(f"upgrade_building error: {e}", exc_info=True)


async def collect_building(update: Update, ctx: ContextTypes.DEFAULT_TYPE, btype: str):
    try:
        user = update.effective_user
        q = update.callback_query
        db = await get_db()
        b = await get_building(db, user.id, btype)
        if not b:
            await q.answer("ساختمان یافت نشد!", show_alert=True)
            return
        stored = b["stored"] or 0
        cap = storage_capacity(b["level"])
        # فقط مقدار ذخیره شده رو میده - محاسبه زمانی حذف شد چون production_tick خودکار اضافه میکنه
        total = stored
        if total <= 0:
            await q.answer("📦 هنوز چیزی برای جمع‌آوری نیست!", show_alert=True)
            return
        u = await get_user(db, user.id)
        if not u:
            await db.close()
            return
        res_map = {"farm": "wheat", "mine": "stone", "woodshop": "wood", "goldfactory": "gold"}
        res_key = res_map.get(btype)
        if res_key:
            await update_user(db, user.id, **{res_key: u[res_key] + total})
            # V136: نهر طلا — ۳٪ طلای جمع‌شده به خزانهٔ قبیله
            if res_key == "gold":
                try:
                    await gov_gold_stream_hook(ctx, user.id, total)
                except Exception:
                    pass
        # stored رو صفر کن و last_collected رو آپدیت کن
        await db.execute("UPDATE buildings SET stored = 0, last_collected = ? WHERE id = ?",
                         (datetime.now(timezone.utc).isoformat(), b["id"]))
        # V146: امتیاز لیدربورد فانی — برداشت ساختمان (ساعتی، ضداسپم)
        try:
            from handlers.leaderboard import mortal_collect_score
            await mortal_collect_score(db, user.id)
        except Exception as _me:
            logger.debug(f"mortal collect score skip: {_me}")
        await db.commit()
        info = BUILDING_INFO[btype]
        template = random.choice(COLLECT_MSGS)
        text = template.format(amount=to_persian_num(total), building=info["name"])
        # نوار پیشرفت بعد از جمع‌آوری (انبار خالی شد)
        text += f"\n\n📦 انبار بعد از جمع‌آوری:\n{progress_bar_unified(0, cap, width=25)}"
        await safe_edit_send(update, text, building_actions_kb(btype))
        await db.close()
    except Exception as e:
        logger.error(f"collect_building error: {e}", exc_info=True)


async def collect_all(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        q = update.callback_query
        db = await get_db()
        buildings = await get_all_buildings(db, user.id)
        u = await get_user(db, user.id)
        if not u:
            await db.close()
            return
        res_map = {"farm": "wheat", "mine": "stone", "woodshop": "wood", "goldfactory": "gold"}
        total_collected = {}
        for btype, b in buildings.items():
            stored = b["stored"] or 0
            if stored > 0:
                res_key = res_map.get(btype)
                if res_key:
                    total_collected[res_key] = total_collected.get(res_key, 0) + stored
                await db.execute("UPDATE buildings SET stored = 0, last_collected = ? WHERE id = ?",
                                 (datetime.now(timezone.utc).isoformat(), b["id"]))
        if total_collected:
            updates = {k: u[k] + v for k, v in total_collected.items()}
            await update_user(db, user.id, **updates)
            # V136: نهر طلا — ۳٪ طلای جمع‌شده به خزانهٔ قبیله
            gold_gained = total_collected.get("gold", 0)
            if gold_gained > 0:
                try:
                    await gov_gold_stream_hook(ctx, user.id, gold_gained)
                except Exception:
                    pass
        await db.commit()
        if not total_collected:
            text = "📦 <b>هیچ چیزی برای جمع‌آوری نیست!</b>"
        else:
            lines = ["🎉 <b>برو ببین! همه رو جمع کردی!</b> 🎉\n"]
            emojis = {"wheat": "🌾", "stone": "🪨", "wood": "🪵", "gold": "🪙"}
            for k, v in total_collected.items():
                lines.append(f"{emojis.get(k, '')} {to_persian_num(v)}")
            text = "\n".join(lines)
        await safe_edit_send(update, text, build_menu_kb())
        await db.close()
    except Exception as e:
        logger.error(f"collect_all error: {e}", exc_info=True)


async def production_tick(ctx):
    try:
        db = await get_db()
        # ابتدا بیماری‌های منقضی رو علامت بزن (این کار جریمه 5000 تایی هم اعمال می‌کنه)
        # و notifications برمی‌گردونه
        try:
            from handlers.medical_db import expire_diseases
            notifications = await expire_diseases(db)
            # ارسال اعلان به کاربرانی که بیماریشون منقضی شده
            if notifications and hasattr(ctx, 'bot'):
                for user_id, diseases in notifications.items():
                    try:
                        disease_names = "، ".join(
                            f"{d['disease_emoji']} {d['disease_name']}" for d in diseases
                        )
                        penalty_per_disease = 5000
                        total_penalty = penalty_per_disease * len(diseases)
                        try:
                            await ctx.bot.send_message(
                                user_id,
                                f"⚠️ <b>بیماری منقضی شد!</b> ⚠️\n\n"
                                f"🦠 شما بیماری‌های زیر رو درمان نکردید و خودبخود منقضی شدن:\n"
                                f"{esc(disease_names)}\n\n"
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
        # کش debuff کاربران برای جلوگیری از query مکرر
        debuff_cache = {}
        # V136: کش حکومت — عصای تولید (×۲.۵) و قانون برکت ازدواج (+۱۰٪) و رضایت نگران (−۵٪)
        gov_cache = {}
        async def _gov_mult(user_id):
            if user_id not in gov_cache:
                mult = 1.0
                try:
                    # عصای تولید — آیتم فروشگاه حکومت
                    async with db.execute(
                        "SELECT 1 FROM clan_shop_purchases WHERE user_id = ? AND item_key = 'prod_staff' "
                        "AND is_active = 1 AND expires_at > ? LIMIT 1",
                        (user_id, datetime.now(timezone.utc).isoformat())) as cur:
                        if await cur.fetchone():
                            mult *= 2.5
                    # برکت ازدواج — قانون ۴ قبیله
                    async with db.execute(
                        "SELECT 1 FROM clan_holy_laws l JOIN clan_members cm ON cm.clan_id = l.clan_id AND cm.user_id = ? "
                        "WHERE l.law_num = 4 AND l.is_active = 1 LIMIT 1",
                        (user_id,)) as cur:
                        married_mult_applied = await cur.fetchone()
                    if married_mult_applied:
                        u_row = await get_user(db, user_id)
                        if u_row and u_row.get("is_married"):
                            mult *= 1.1
                    # رضایت نگران قبیله (۳۰-۴۹) → −۵٪ تولید (بخش ۹)
                    async with db.execute(
                        "SELECT s.satisfaction FROM clan_satisfaction s JOIN clan_members cm ON cm.clan_id = s.clan_id "
                        "WHERE cm.user_id = ? LIMIT 1", (user_id,)) as cur:
                        sat_row = await cur.fetchone()
                    if sat_row and sat_row[0] is not None and 30 <= float(sat_row[0]) < 50:
                        mult *= 0.95
                except Exception as ge:
                    logger.debug(f"gov production mult: {ge}")
                gov_cache[user_id] = mult
            return gov_cache[user_id]
        async with db.execute("SELECT * FROM buildings") as cur:
            rows = await cur.fetchall()
        for b in rows:
            stored = b["stored"] or 0
            cap = storage_capacity(b["level"])
            if stored >= cap:
                continue
            rate = production_rate(b["type"], b["level"])
            # اعمال debuff بیماری‌های فعال
            user_id = b["user_id"]
            if user_id not in debuff_cache:
                debuff_cache[user_id] = await _get_user_disease_debuffs(db, user_id)
            debuffs = debuff_cache[user_id]
            if debuffs["production_penalty"] > 0:
                from handlers.medical_db import apply_production_debuff
                original_rate = rate
                rate = apply_production_debuff(rate, debuffs["production_penalty"])
                if rate < original_rate and original_rate > 0:
                    # اگه تولید کاهش یافته، لاگ بزن
                    logger.debug(f"User {user_id} production debuff: {original_rate} -> {rate} (-{debuffs['production_penalty']}%)")
            # V136: اثرهای حکومت (عصای تولید/برکت ازدواج/رضایت)
            try:
                rate = int(rate * await _gov_mult(user_id))
            except Exception:
                pass
            # اگه rate صفر شد، چیزی اضافه نکن
            if rate <= 0:
                continue
            await db.execute("UPDATE buildings SET stored = ? WHERE id = ?",
                             (min(stored + rate, cap), b["id"]))
        await db.commit()
        await db.close()
    except Exception as e:
        logger.error(f"production_tick error: {e}")


async def gov_gold_stream_hook(ctx, user_id, gold_gained):
    """V136: قانون «نهر طلا» — ۳٪ طلای جمع‌آشدهٔ عضو قبیله به خزانهٔ قبیله می‌ریزد"""
    if not gold_gained or gold_gained <= 0:
        return
    try:
        db = await get_db()
        async with db.execute(
            "SELECT l.clan_id FROM clan_holy_laws l JOIN clan_members cm ON cm.clan_id = l.clan_id "
            "WHERE cm.user_id = ? AND l.law_num = 1 AND l.is_active = 1 LIMIT 1", (user_id,)) as cur:
            row = await cur.fetchone()
        if row:
            share = max(1, int(gold_gained * 0.03))
            await db.execute("UPDATE clans SET gold = COALESCE(gold,0) + ? WHERE id = ?", (share, row[0]))
            await db.commit()
        await db.close()
    except Exception as e:
        logger.debug(f"gold_stream_hook: {e}")
