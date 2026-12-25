"""
نبرد PvP - کامل و بی نقص
"""
import logging, aiosqlite, random
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from db import get_user, ensure_user, update_user, get_db
from utils.keyboards import back_button, IKB, COLOR_GREEN, COLOR_BLUE, COLOR_RED
from utils.helpers import touch_user, is_online, is_jailed, is_frozen, to_persian_num, esc, format_big
from utils.messages import (BATTLE_START_MSG, BATTLE_WIN_ATTACKER, BATTLE_WIN_DEFENDER_DESTROY,
                            BATTLE_CANCEL_MSG, BATTLE_TIMEOUT_MSG, NO_SWORD_MSG, NOT_ONLINE_MSG,
                            JAILED_MSG, FROZEN_MSG_USER)
from config import ADMIN_ID
from handlers.common import respond
from utils.keyboards import KB  # V131

logger = logging.getLogger(__name__)
ACTIVE_BATTLES = {}


async def cmd_battle(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        chat = update.effective_chat

        # استیکر فقط برای دستور (نه callback)
        is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
        if is_command:
            from utils.helpers import send_typing_action, send_command_sticker
            await send_typing_action(update, ctx)
            await send_command_sticker(update, "battle")

        # در پیوی - راهنما
        if chat.type == "private":
            text = (
                "⚔️ <b>نبرد فرعونی</b> ⚔️\n\n"
                "📍 <b>نبرد فقط در گروه امکان‌پذیر است.</b>\n"
                "🏛️ به گروه برو و روی پیام حریف reply کن و /battle بزن.\n\n"
                "🎯 <b>قوانین نبرد:</b>\n"
                "• حداقل 1 شمشیر لازم داری\n"
                "• حریف نباید سپر یا زندان داشته باشه\n"
                "• هر دو باید در 5 دقیقه اخیر فعال بوده باشند\n"
                "• حمله بعد از 30 ثانیه فعال می‌شود\n"
                "• مدافع 1 دقیقه فرصت منهدم دارد"
            )
            await respond(update, ctx, text, back_button("main_menu"), is_important=True)
            return

        # در گروه - بررسی شرایط مهاجم
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)
        if user.id != ADMIN_ID:
            if is_jailed(u):
                await db.close()
                await respond(update, ctx, JAILED_MSG, back_button("main_menu"))
                return
            if is_frozen(u):
                await db.close()
                await respond(update, ctx, FROZEN_MSG_USER, back_button("main_menu"))
                return
        if user.id != ADMIN_ID and (not u or (u.get("sword_count") or 0) < 1):
            await db.close()
            await respond(update, ctx, NO_SWORD_MSG, back_button("main_menu"))
            return
        # V155 (پیشنهاد 18): اجبار خون‌آشام «آرام باش» — فانی 1 ساعت نمی‌تواند نبرد بدهد
        try:
            from handlers.entity_compulsion import is_calm_locked
            if await is_calm_locked(db, user.id):
                await db.close()
                await respond(update, ctx,
                              "🧠 <b>اجبار خون‌آشامی بر توست!</b> 🧠\n\n"
                              "😶 «آرام باش...» — ذهنت را تسخیر کرده‌اند و یک ساعت نمی‌توانی نبرد بدهی.\n"
                              "🌸 گل شاه‌پسند (فروشگاه ← سپرها) از دفعهٔ بعد جلوی اجبار را می‌گیرد!",
                              back_button("main_menu"))
                return
        except Exception:
            pass
        await db.close()

        # پیدا کردن حریف از reply یا mention
        target = None
        if update.message and update.message.reply_to_message:
            target = update.message.reply_to_message.from_user
            if target.is_bot:
                await respond(update, ctx, "🤖 <b>ای فرعون!</b> با ربات‌ها نمی‌توان نبرد کرد! ربات‌ها جنگجو ندارند و ارتش ندارند! 🤭\nبرو یک کاربر واقعی پیدا کن!", back_button("main_menu"))
                return
        elif ctx.args:
            uname = ctx.args[0].lstrip("@")
            db = await get_db()
            async with db.execute("SELECT * FROM users WHERE username = ?", (uname,)) as cur:
                row = await cur.fetchone()
            await db.close()
            if row:
                class Tmp:
                    pass
                t = Tmp()
                t.id = row["user_id"]
                t.first_name = row["first_name"] or uname
                t.username = row["username"]
                t.is_bot = False
                target = t
            else:
                await respond(update, ctx,
                    f"🔍 <b>کاربری با یوزرنیم <code>@{esc(uname)}</code> یافت نشد!</b>\n\n"
                    f"👤 این کاربر هنوز در بازی ثبت‌نام نکرده است.\n"
                    f"💡 راهنما: روی پیام حریف reply کن و /battle بزن.",
                    back_button("main_menu"))
                return

        if target is None or target.id == user.id:
            text = (
                "⚔️ <b>نبرد فرعونی</b> ⚔️\n\n"
                "🎯 برای شروع نبرد:\n"
                "• روی پیام حریف reply کن و /battle بزن\n"
                "• یا /battle @username بزن\n\n"
                "<i>حریف باید در گروه باشد.</i>"
            )
            await respond(update, ctx, text, back_button("main_menu"))
            return

        # V136: قانون «صلح داخلی» — حمله به اعضای همین قبیله ممنوع (بخش ۱۱)
        try:
            _db_ip = await get_db()
            async with _db_ip.execute(
                "SELECT 1 FROM clan_holy_laws l "
                "JOIN clan_members a ON a.clan_id = l.clan_id AND a.user_id = ? "
                "JOIN clan_members t ON t.clan_id = l.clan_id AND t.user_id = ? "
                "WHERE l.law_num = 3 AND l.is_active = 1 LIMIT 1",
                (user.id, target.id)) as cur:
                if await cur.fetchone():
                    await _db_ip.close()
                    await respond(update, ctx,
                        "🕊️ <b>قانون صلح داخلی فعال است!</b>\n"
                        "فرعون قبیله حمله به هم‌قبیله‌ای‌ها را ممنوع کرده.",
                        back_button("main_menu"))
                    return
            await _db_ip.close()
        except Exception as ip_e:
            logger.debug(f"inner peace check: {ip_e}")

        # جلوگیری از نبرد با بات‌ها
        if target.is_bot:
            await respond(update, ctx,
                "🤖 <b>ای فرعون!</b> نبرد با بات؟! 🤣\nبات‌ها رو یه جیب بذار، با آدم‌ها بجنگ!\n🗿 نیل به تو خندید...",
                back_button("main_menu"))
            return

        # بررسی حریف
        db = await get_db()
        t = await ensure_user(db, target.id, target.username, target.first_name)
        # بررسی پیمان عدم حمله
        async with db.execute(
            "SELECT * FROM pacts WHERE (user1_id = ? AND user2_id = ? OR user1_id = ? AND user2_id = ?) AND status = 'active'",
            (user.id, target.id, target.id, user.id)
        ) as cur:
            pact = await cur.fetchone()
        if pact:
            # پیمان شکسته می‌شه
            await db.execute("UPDATE pacts SET status = 'broken' WHERE id = ?", (pact[0],))
            # V195 (فرمان مالک): جریمهٔ شکستنِ پیمان 25K تا 100K — سیستم تعیین می‌کند
            from config import PACT_BREAK_FINE_MIN, PACT_BREAK_FINE_MAX
            pact_fine = random.randint(PACT_BREAK_FINE_MIN, PACT_BREAK_FINE_MAX)
            await update_user(db, user.id, gold=max(0, u["gold"] - pact_fine))
            # جایزه 500 طلا به مدافع
            await update_user(db, target.id, gold=t["gold"] + 500)
            await db.commit()
            await db.close()
            await respond(update, ctx,
                "💔 <b>پیمان شکسته شد!</b>\n"
                "💀 شما به طرف مقابل حمله کردید!\n"
                f"💸 جریمهٔ شکستنِ پیمان: <code>{format_big(pact_fine)}</code> طلا! (سیستم بین 25K تا 100K تعیین کرد)\n"
                "🎁 500 طلا به طرف مقابل داده شد!",
                back_button("main_menu"))
            try:
                await ctx.bot.send_message(target.id,
                    f"💔 <b>پیمان شما شکسته شد!</b>\n"
                    f"🦁 {esc(u.get('first_name',''))} به شما حمله کرد!\n"
                    f"💸 1000 طلا از اون کسر شد!\n"
                    f"🎁 500 طلا به شما داده شد!",
                    parse_mode="HTML")
            except:
                pass
            return
        await db.close()
        if not is_online(t) and target.id != ADMIN_ID:
            await respond(update, ctx, NOT_ONLINE_MSG, back_button("main_menu"))
            return
        if is_jailed(t):
            await respond(update, ctx, "⛓️ حریف در زندان است!", back_button("main_menu"))
            return
        # بررسی سپر حمله‌ای حریف (نقره‌ای/طلایی رع/الماسی) - جلوگیری از حمله
        from utils.helpers import get_attack_shield_status
        attack_shield_active, attack_shield_name, attack_shield_hours, _ = get_attack_shield_status(t)
        if attack_shield_active:
            await respond(update, ctx,
                f"🛡️ حریف سپر حمله‌ای <b>{esc(attack_shield_name)}</b> فعال دارد ({to_persian_num(attack_shield_hours)} ساعت باقی‌مانده)!\nنمی‌توانید به او حمله کنید!",
                back_button("main_menu"))
            return

        # شروع نبرد - V120: پیام خفن جدید
        attacker_name = esc(u.get("first_name"))
        defender_name = esc(t.get("first_name"))
        text = (
            f"⚔️ <b>نبرد ابر فرعونی دو فرعون آغاز شد!</b> ⚔️\n"
            f"- تماشاگران منتظر نبردند\n\n"
            f"🦁 <b>مهاجم:</b> {attacker_name}\n"
            f"🛡️ <b>مدافع:</b> {defender_name}\n\n"
            f"⏳ حمله بعد از 5 ثانیه فعال می‌شود.\n"
            f"💥 مدافع 30 ثانیه فرصت «منهدم» دارد.\n"
            f"🏃 مهاجم می‌تواند لغو کند."
        )
        kb = KB([
            [IKB("⚔️ حمله", "battle_attack", COLOR_RED),
             IKB("💥 منهدم (مدافع)", "battle_destroy", COLOR_RED)],
            [IKB("🏃 لغو", "battle_cancel", COLOR_BLUE)],
        ])
        msg = await update.effective_chat.send_message(text, reply_markup=kb, parse_mode="HTML")

        db = await get_db()
        cur = await db.execute(
            "INSERT INTO battles (attacker_id, defender_id, chat_id, status, message_id, started_at) "
            "VALUES (?, ?, ?, 'pending', ?, ?)",
            (user.id, target.id, chat.id, msg.message_id, datetime.now(timezone.utc).isoformat())
        )
        battle_id = cur.lastrowid
        await db.commit()
        await db.close()

        ACTIVE_BATTLES[battle_id] = {
            "attacker_id": user.id, "defender_id": target.id,
            "chat_id": chat.id, "message_id": msg.message_id,
            "started_at": datetime.now(timezone.utc), "status": "pending",
        }
        ctx.job_queue.run_once(battle_timeout_job, 35, data={"battle_id": battle_id},
                           name=f"battle_timeout_{battle_id}")
        # V124-FIX: db.close اضافه حذف شد (پس از بستن قبلی در خط بالاتر دوباره صدا زده می‌شد)
    except Exception as e:
        logger.error(f"cmd_battle error: {e}", exc_info=True)
        await respond(update, ctx, f"❌ خطا: {e}", back_button("main_menu"))


async def battle_attack_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        q = update.callback_query
        user = update.effective_user
        battle = bid = None
        for k, b in list(ACTIVE_BATTLES.items()):
            if b["attacker_id"] == user.id and b["status"] == "pending":
                battle, bid = b, k
                break
        if not battle:
            await q.answer("نبرد فعالی برای شما یافت نشد!", show_alert=True)
            return
        elapsed = (datetime.now(timezone.utc) - battle["started_at"]).total_seconds()
        if elapsed < 5 and user.id != ADMIN_ID:
            await q.answer(f"⏳ هنوز {int(5 - elapsed)} ثانیه صبر کن!", show_alert=True)
            return
        attacker_id, defender_id = battle["attacker_id"], battle["defender_id"]
        db = await get_db()
        a = await get_user(db, attacker_id)
        d = await get_user(db, defender_id)
        if not a or not d:
            await db.close()
            await q.answer("❌ کاربر یافت نشد!", show_alert=True)
            return
        # بررسی بیماری‌های فعال مهاجم - کاهش شانس پیروزی
        attacker_debuff = 0
        defender_debuff = 0
        try:
            from handlers.medical_db import get_user_disease_debuffs
            a_debuffs = await get_user_disease_debuffs(db, attacker_id)
            d_debuffs = await get_user_disease_debuffs(db, defender_id)
            # debuff production = کاهش قدرت جنگی
            attacker_debuff = a_debuffs.get("production_penalty", 0) + a_debuffs.get("build_penalty", 0)
            defender_debuff = d_debuffs.get("production_penalty", 0) + d_debuffs.get("build_penalty", 0)
        except Exception:
            pass
        # احتمال پیروزی مهاجم: 50٪ + (debuff مدافع - debuff مهاجم) / 200
        # اگه مهاجم بیمارتره، شانسش کمتره
        base_win_chance = 0.55  # 55٪ پایه
        win_chance = base_win_chance + (defender_debuff - attacker_debuff) / 200
        # V193: برکتِ گروهِ شکارچی‌ها — هر ۵ شکارچیِ ۱۰۰٪+ = +۱۰٪ قدرت در همهٔ نبردها
        try:
            from handlers.entity_hunter import hunter_battle_bonus
            win_chance += await hunter_battle_bonus(db, attacker_id)
            win_chance -= await hunter_battle_bonus(db, defender_id)
        except Exception:
            pass
        # V203 (فرمان مالک): ژنِ برتر — قدرتِ دائمی در نبرد
        try:
            from handlers.genetics import gene_battle_bonus
            win_chance += await gene_battle_bonus(db, attacker_id)
            win_chance -= await gene_battle_bonus(db, defender_id)
        except Exception:
            pass
        # V220: مصرفِ خودکارِ آیتم‌هایِ جنگی در اولینِ عمل + پیامِ شفاف
        _war_notes = ""
        try:
            from handlers.adv219 import warshop_consume
            if await warshop_consume(int(attacker_id), "super_sword"):
                win_chance += 0.17  # شمشیرِ ابرقدرتی: قدرت ۷۰٪ بیشتر
                _war_notes = "\n⚡ <b>شمشیرِ ابرقدرتی مصرف شد!</b> — قدرتِ تو ۷۰٪ بیشتر بود"
        except Exception:
            pass
        win_chance = max(0.20, min(0.85, win_chance))  # حداقل 20٪، حداکثر 85٪
        _war_deadly = False
        try:
            from handlers.adv219 import warshop_consume as _wc
            _war_deadly = await _wc(int(attacker_id), "deadly_potion")
        except Exception:
            pass
        attacker_wins = random.random() < win_chance
        if not attacker_wins:
            # مهاجم باخت - مدافع پیروز می‌شه
            await update_user(db, defender_id,
                              gold=d["gold"] + 30,
                              wins=d["wins"] + 1, pure_wins=d["pure_wins"] + 1)
            # V124-FIX: در دو مسیر دیگه (نابودی/تایماوت) pure_wins مهاجم -1 میشه
            # ولی اینجا فراموش شده بود؛ الان یکسان شد.
            await update_user(db, attacker_id,
                              gold=max(0, a["gold"] - 20),
                              losses=a["losses"] + 1,
                              sword_count=max(0, a["sword_count"] - 1),
                              pure_wins=max(0, a["pure_wins"] - 1))
            # V110: 2- XP برای باخت نبرد
            try:
                from db import add_player_xp
                await add_player_xp(db, attacker_id, -2)
            except Exception as e:
                logger.error(f"XP remove for battle loss error: {e}")
            await db.execute(
                "UPDATE battles SET status='attack_failed', winner_id=?, ended_at=? WHERE id=?",
                (defender_id, datetime.now(timezone.utc).isoformat(), bid))
            await db.commit()
            await db.close()
            battle["status"] = "ended"
            ACTIVE_BATTLES.pop(bid, None)
            for j in ctx.job_queue.get_jobs_by_name(f"battle_timeout_{bid}"):
                j.schedule_removal()
            debuff_msg = ""
            if attacker_debuff > 0:
                debuff_msg = f"\n🦠 <b>بیماری شما قدرت جنگیتون رو {to_persian_num(attacker_debuff)}٪ کم کرد!</b>\n💡 برای درمان: /med"
            text = (
                f"💔 <b>حریف شما رو دفع کرد!</b>\n"
                f"💸 -20 طلا، -1 شمشیر"
                f"{debuff_msg}"
            )
            try:
                await q.edit_message_text(text, parse_mode="HTML")
                from config import RESULT_STICKERS
                try:
                    await q.message.reply_sticker(RESULT_STICKERS["battle_lose"])
                except Exception:
                    pass
            except:
                pass
            return
        # مهاجم پیروز شد
        loot_gold = random.randint(40, min(10000, 40 + d.get("pure_wins", 0) * 5))
        loot_wheat = random.randint(20, min(5000, 20 + d.get("pure_wins", 0) * 3))
        loot_stone = int(loot_gold * 0.3)
        loot_wood = int(loot_gold * 0.2)
        win_gold = random.randint(20, 50)
        # اگه مهاجم بیمار بود، غارت کمتر
        if attacker_debuff > 0:
            loot_gold = int(loot_gold * (100 - attacker_debuff) / 100)
            loot_wheat = int(loot_wheat * (100 - attacker_debuff) / 100)
            loot_stone = int(loot_stone * (100 - attacker_debuff) / 100)
            loot_wood = int(loot_wood * (100 - attacker_debuff) / 100)
        # V124-FIX (اقتصاد): غارت از هوا نبود! قبلاً مهاجم کامل غارت می‌گرفت حتی وقتی
        # مدافع هیچ نداشت (max(0,...) فقط طرف مدافع را صفر می‌کرد) = چاپ طلای بی‌سروصدا.
        loot_gold = min(loot_gold, d.get("gold", 0))
        loot_wheat = min(loot_wheat, d.get("wheat", 0))
        loot_stone = min(loot_stone, d.get("stone", 0))
        loot_wood = min(loot_wood, d.get("wood", 0))
        # V220: معجونِ کشنده — ۱۵٪ اضافه از داراییِ مدافع (سقف: ۱۰M طلا، ۱۵M گندم، ۵M سنگ و چوب)
        if _war_deadly:
            st_gold = min(int(d.get("gold", 0) * 0.15), 10_000_000)
            st_wheat = min(int(d.get("wheat", 0) * 0.15), 15_000_000)
            st_stone = min(int(d.get("stone", 0) * 0.15), 5_000_000)
            st_wood = min(int(d.get("wood", 0) * 0.15), 5_000_000)
            loot_gold += st_gold
            loot_wheat += st_wheat
            loot_stone += st_stone
            loot_wood += st_wood
            _war_notes = "\n🧪 <b>معجونِ کشنده مصرف شد!</b> — ۱۵٪ از داراییِ حریف: " + \
                f"{st_gold:,} طلا · {st_wheat:,} گندم · {st_stone:,} سنگ · {st_wood:,} چوب"
        await update_user(db, attacker_id,
                          gold=a["gold"] + win_gold + loot_gold,
                          wheat=a["wheat"] + loot_wheat,
                          stone=a["stone"] + loot_stone,
                          wood=a["wood"] + loot_wood,
                          wins=a["wins"] + 1, pure_wins=a["pure_wins"] + 1,
                          sword_count=max(0, a["sword_count"] - 1))
        # V146: امتیاز لیدربورد فانی — هر نبرد برده = ۱۰
        try:
            from handlers.leaderboard import mortal_battle_win_score
            await mortal_battle_win_score(db, attacker_id)
        except Exception as _me:
            logger.debug(f"mortal battle score skip: {_me}")
        # V84: 7 XP برای پیروزی نبرد
        try:
            from db import add_player_xp, MAX_PLAYER_LEVEL
            new_level, leveled_up, _ = await add_player_xp(db, attacker_id, 20)  # V109: 15 -> 20
            if leveled_up:
                from handlers.v95_features import send_level_up_notification
                u_updated = await get_user(db, attacker_id)
                total_xp = u_updated.get("level_xp", 0) if u_updated else 0
                await send_level_up_notification(ctx, attacker_id, new_level, total_xp)
        except Exception as e:
            logger.error(f"XP add for battle win error: {e}")
        await update_user(db, defender_id,
                          gold=max(0, d["gold"] - loot_gold),
                          wheat=max(0, d["wheat"] - loot_wheat),
                          stone=max(0, d["stone"] - loot_stone),
                          wood=max(0, d["wood"] - loot_wood),
                          losses=d["losses"] + 1)
        await db.execute(
            "UPDATE battles SET status='attack', winner_id=?, ended_at=?, gold_looted=? WHERE id=?",
            (attacker_id, datetime.now(timezone.utc).isoformat(), win_gold + loot_gold, bid))
        await db.commit()
        await db.close()
        battle["status"] = "ended"
        ACTIVE_BATTLES.pop(bid, None)
        for j in ctx.job_queue.get_jobs_by_name(f"battle_timeout_{bid}"):
            j.schedule_removal()
        # V237 (پیشنهاد ۷): هر پیروزی یک کتیبهٔ رواییِ متفاوت — قصه در گروه می‌چرخد
        try:
            from utils.messages import BATTLE_WIN_STORIES
            import random as _rnd237
            text = _rnd237.choice(BATTLE_WIN_STORIES).format(gold=to_persian_num(win_gold + loot_gold))
        except Exception:
            text = BATTLE_WIN_ATTACKER.format(gold=to_persian_num(win_gold + loot_gold))
        if _war_notes:
            text += "\n" + _war_notes
        if attacker_debuff > 0:
            text += f"\n\n🦠 <b>با وجود بیماری پیروزی گرفتید!</b>\n💡 غارت به دلیل بیماری کمتر شد. برای درمان: /med"
        try:
            await q.edit_message_text(text, parse_mode="HTML")
            # استیکر پیروزی برای مهاجم (ریپلای روی پیام نبرد)
            from config import RESULT_STICKERS
            try:
                await q.message.reply_sticker(RESULT_STICKERS["battle_win"])
            except Exception:
                pass
        except:
            pass
    except Exception as e:
        logger.error(f"battle_attack error: {e}", exc_info=True)
        try:
            await update.callback_query.answer("❌ خطا در حمله!", show_alert=True)
        except:
            pass


async def battle_destroy_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        q = update.callback_query
        user = update.effective_user
        battle = bid = None
        for k, b in list(ACTIVE_BATTLES.items()):
            if b["defender_id"] == user.id and b["status"] == "pending":
                battle, bid = b, k
                break
        if not battle:
            await q.answer("شما مدافع هیچ نبردی نیستید!", show_alert=True)
            return
        # بررسی سپر مدافع - فقط کاهی/برنزی (سپر منهدم‌کننده) می‌تواند منهدم کند
        db = await get_db()
        d = await get_user(db, user.id)
        from utils.helpers import get_destroy_shield_status
        shield_active, shield_type_name, shield_hours, can_destroy = get_destroy_shield_status(d)
        if not shield_active:
            await db.close()
            await q.answer("🛡️ شما سپر منهدم‌کننده فعال ندارید! برای منهدم کردن باید سپر کاهی یا برنزی داشته باشی. از فروشگاه بخر!", show_alert=True)
            return
        if not can_destroy:
            await db.close()
            await q.answer(f"🛡️ سپر {shield_type_name} نمی‌تواند منهدم کند! فقط سپر کاهی/برنزی قابلیت منهدم دارند.", show_alert=True)
            return
        elapsed = (datetime.now(timezone.utc) - battle["started_at"]).total_seconds()
        if elapsed > 60:
            await db.close()
            await q.answer("⏰ زمان منهدم به پایان رسید!", show_alert=True)
            return
        attacker_id, defender_id = battle["attacker_id"], battle["defender_id"]
        a = await get_user(db, attacker_id)
        if not a:
            await db.close()
            await q.answer("❌ مهاجم یافت نشد!", show_alert=True)
            return
        await update_user(db, defender_id, gold=d["gold"] + 30,
                          wins=d["wins"] + 1, pure_wins=d["pure_wins"] + 1)
        await update_user(db, attacker_id, gold=max(0, a["gold"] - 20),
                          losses=a["losses"] + 1, pure_wins=max(0, a["pure_wins"] - 1),
                          sword_count=max(0, a["sword_count"] - 1))
        await db.execute("UPDATE battles SET status='destroy', winner_id=?, ended_at=? WHERE id=?",
                         (defender_id, datetime.now(timezone.utc).isoformat(), bid))
        await db.commit()
        await db.close()
        battle["status"] = "ended"
        ACTIVE_BATTLES.pop(bid, None)
        for j in ctx.job_queue.get_jobs_by_name(f"battle_timeout_{bid}"):
            j.schedule_removal()
        try:
            await q.edit_message_text(BATTLE_WIN_DEFENDER_DESTROY, parse_mode="HTML")
            # استیکر شکست برای مهاجم (مدافع منهدم کرد - مهاجم باخت)
            from config import RESULT_STICKERS
            try:
                await q.message.reply_sticker(RESULT_STICKERS["battle_lose"])
            except Exception:
                pass
        except:
            pass
    except Exception as e:
        logger.error(f"battle_destroy error: {e}", exc_info=True)
        try:
            await update.callback_query.answer("❌ خطا!", show_alert=True)
        except:
            pass


async def battle_cancel_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        q = update.callback_query
        user = update.effective_user
        battle = bid = None
        for k, b in list(ACTIVE_BATTLES.items()):
            if b["attacker_id"] == user.id and b["status"] == "pending":
                battle, bid = b, k
                break
        if not battle:
            await q.answer("نبردی برای لغو کردن ندارید!", show_alert=True)
            return
        db = await get_db()
        await db.execute("UPDATE battles SET status='cancel', ended_at=? WHERE id=?",
                         (datetime.now(timezone.utc).isoformat(), bid))
        await db.commit()
        battle["status"] = "ended"
        ACTIVE_BATTLES.pop(bid, None)
        for j in ctx.job_queue.get_jobs_by_name(f"battle_timeout_{bid}"):
            j.schedule_removal()
        # V124-FIX: قبلاً close داخل except بود یعنی فقط موقع خطا اجرا می‌شد (لیک روی مسیر موفق)!
        await db.close()
        try:
            await q.edit_message_text(BATTLE_CANCEL_MSG, parse_mode="HTML")
        except:
            pass
    except Exception as e:
        logger.error(f"battle_cancel error: {e}", exc_info=True)


async def battle_timeout_job(ctx):
    try:
        data = ctx.job.data
        bid = data["battle_id"]
        battle = ACTIVE_BATTLES.get(bid)
        if not battle or battle["status"] != "pending":
            return
        attacker_id, defender_id = battle["attacker_id"], battle["defender_id"]
        chat_id, message_id = battle["chat_id"], battle["message_id"]
        db = await get_db()
        a = await get_user(db, attacker_id)
        d = await get_user(db, defender_id)
        if not a or not d:
            await db.close()
            return
        await update_user(db, defender_id, gold=d["gold"] + 15,
                          wins=d["wins"] + 1, pure_wins=d["pure_wins"] + 1)
        await update_user(db, attacker_id, gold=max(0, a["gold"] - 15),
                          losses=a["losses"] + 1, pure_wins=max(0, a["pure_wins"] - 1))
        await db.execute("UPDATE battles SET status='timeout', winner_id=?, ended_at=? WHERE id=?",
                         (defender_id, datetime.now(timezone.utc).isoformat(), bid))
        await db.commit()
        battle["status"] = "ended"
        ACTIVE_BATTLES.pop(bid, None)
        # V124-FIX: همین باگ لیک اینجا هم بود — close فقط در مسیر خطا اجرا می‌شد!
        await db.close()
        try:
            await ctx.bot.edit_message_text(BATTLE_TIMEOUT_MSG, chat_id=chat_id, message_id=message_id, parse_mode="HTML")
        except:
            pass
    except Exception as e:
        logger.error(f"battle_timeout error: {e}")
