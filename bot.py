"""
ربات امپراطوری مصر فرعونیان - فایل اصلی
"""
import asyncio, logging, aiosqlite, os, sys, pathlib, time, re
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import (Application, CommandHandler, CallbackQueryHandler, TypeHandler,
                          MessageHandler, ContextTypes, filters)
from config import BOT_TOKEN, ADMIN_ID, PRODUCTION_TICK_SECONDS, TELEGRAM_PROXY_URL
# V194.1: توکن اول از محیطِ گیت‌هاب (Secret: BOT_TOKEN) — config.py فقط fallback
BOT_TOKEN = (os.environ.get("BOT_TOKEN") or "").strip() or BOT_TOKEN
import config as _cfg  # V146: دسترسی به MAIN_GROUP_ID و کش تنظیمات
from db import init_db, get_db, close_db, get_user, ensure_user, update_user, register_group_db, get_all_groups
from utils.helpers import touch_user, is_jailed, is_frozen, is_blocked, to_persian_num, esc
from utils.keyboards import back_button, IKB

from handlers.common import (cmd_start, cmd_help, cmd_rules, cmd_commands, cmd_profile, cmd_ref,
                             ref_menu_callback,
                              cmd_resources, cmd_rank, cmd_top, main_menu_callback,
                              close_menu_callback, help_menu_callback, marry_menu_callback,
                              respond, cmd_ping, safe_edit_send)  # V149-FIX: safe_edit_send برای دکمه‌های امن
from handlers.build import (cmd_build, building_detail, upgrade_building,
                             collect_building, collect_all, production_tick)
from handlers.shop import cmd_shop, show_category, view_item, buy_item, buy_custom_start
async def caps_enforce_tick(ctx):
    """V206: جاروی سقفِ منابع (هر ۲ دقیقه) + رساندنِ پیام‌های بیت‌المال (هر ۱۰ دقیقه)"""
    try:
        db = await get_db()
        try:
            from db import enforce_caps, pending_cap_notices, mark_cap_notice_sent
            await enforce_caps(db, ADMIN_ID)
            _every6 = getattr(caps_enforce_tick, "_n", 0) + 1
            caps_enforce_tick._n = _every6
            if _every6 % 5 == 0:  # هر ۵ چرخ = ۱۰ دقیقه
                for nid, uid, body in await pending_cap_notices(db):
                    try:
                        await ctx.bot.send_message(uid, body, parse_mode="HTML")
                    except Exception:
                        pass
                    await mark_cap_notice_sent(db, nid)
        finally:
            await db.close()
    except Exception as _ce:
        logger.error(f"caps tick: {_ce}")


from handlers.events import (cmd_event, event_info_cb, event_claim_cb,
                             event_back_cb, event_refresh_cb, event_gift_tick)
from handlers.battle import (cmd_battle, battle_attack_handler, battle_destroy_handler,
                              battle_cancel_handler)
from handlers.social import (cmd_marry, marry_accept, marry_reject, cmd_children,
                              cmd_reproduce, cmd_steal, change_hidden_id_handler,
                              do_change_hidden_id_handler, cmd_divorce, divorce_confirm_handler)
from handlers.games import (cmd_games, play_dice, play_hippo, play_wheel,
                             play_snake, cmd_daily_reward, play_egg,
                             cmd_pharaoh_box, pharaoh_box_select)
from handlers.army import (cmd_attack, army_menu_callback, army_view_callback,
                            army_attack_help_callback)
from handlers.defense import (defense_tower_menu_callback, defense_upgrade_callback)
from handlers.assets import (assets_menu_callback, bank_menu_callback, bank_deposit_menu_callback,
                              bank_deposit_select_duration, bank_deposit_amount_received,
                              bank_list_callback, bank_withdraw_menu_callback, bank_withdraw_received,
                              exchange_menu_callback, exchange_select_callback, exchange_amount_received)
from handlers.add import cmd_add
from handlers.features import (cmd_loan, cmd_take_loan, cmd_repay,
                                cmd_craft, do_craft,
                                daily_news_tick, cmd_pact, pact_accept_handler, cmd_tournament)
from handlers.slogan import (slogan_info_callback, check_slogan_message)
from handlers.pyramids import (cmd_start_ahrom, cmd_end_ahrom, pyramids_start_callback,
                                pyramid_choice_handler, pyramids_path_callback)  # V130: انتخاب مسیر
from handlers.medical import (cmd_medical, medical_menu_callback, medical_certificate_callback,
                               medical_buy_certificate, medical_my_diseases_callback,
                               medical_find_doctor_callback, medical_do_search_callback,
                               medical_treat_free_callback, medical_treat_paid_callback,
                               medical_treat_ignore_callback, medical_review_callback,
                               medical_insurance_callback, medical_buy_insurance_callback,
                               medical_my_clinic_callback, medical_upgrade_clinic_callback,
                               medical_achievements_callback, medical_top_doctors_callback,
                               medical_rules_callback, medical_sickness_tick,
                               admin_start_epidemic, medical_pharmacy_callback,
                               medical_buy_medicine_callback, medical_immunity_callback,
                               medical_set_price_callback, medical_pay_callback,
                               medical_reject_pay_callback, medical_mercy_free_callback)
from handlers.adv219_bot import (lab219_menu_cb, lab219_ronavisi_cb, lab219_tarjome_pick_cb,
    lab219_tlev_cb, lab219_tgo_cb, lab219_clone_cb, cmd_tarjome,
    lawyer_menu_cb, lawyer_join_cb, lawyer_cases_cb, lawyer_case_cb, lawyer_fine_cb,
    lawyer_close_cb, lawyer_escalate_cb, lawyer_escalate_info_cb, lawyer_my_cb, lawyer_lb_cb,
    pyramid_menu_cb, pyramid_build_cb, pyramid_move_cb,
    productions_menu_cb, productions_collect_cb, productions_sell_menu_cb, productions_sell_cb,
    warshop_menu_cb, warshop_buy_cb, etree_menu_cb, etree_build_cb,
    trip_menu_cb, trip_create_cb, trip_start_cb, v219_tick, on_text_router)
from handlers.genetics import (genetics_panel_cb, gene_my_cb, gene_info_cb, gene_info_tab_cb,
                               gene_request_decide_cb, cmd_gene_permit, gender_gate)
from handlers.v95_features import (cmd_gharatgari, cmd_gold_machine, cmd_wheat_machine,
                                    cmd_stone_machine, cmd_wood_machine, cmd_treasury,
                                    cmd_conjugal, cmd_blessing, cmd_market, cmd_temple,
                                    machine_upgrade_callback, machine_repair_callback,
                                    treasury_callback, cmd_sell, cmd_buy,
                                    cmd_merchant, cmd_scorpion,
                                    cmd_navigator, cmd_treasure_hunter, cmd_pyramid_digger,
                                    cmd_diplomat, cmd_pharaoh_council, cmd_divine_blessing)
from handlers.poetry import (poem_menu_cb, poem_write_cb, poem_cancel_cb, handle_poem_input,
                             poem_decide_cb, poem_list_cb, poem_page_cb, poem_rate_cb,
                             poem_top_cb, poem_about_cb, poem_monthly_job,
                             POEM_WAIT, PENDING_POEMS)  # V214: تالارِ شعرِ نیل
from handlers.quiz import quiz_answer_handler, load_quiz_questions, quiz_tick
from handlers.admin import (cmd_setxp, cmd_admin, admin_users, admin_reset, admin_jail,
                             admin_jail_duration, admin_unjail, admin_freeze,
                             admin_mortal_panel,  # V147: بخش «دنیای فانی» پنل ادمین
                             admin_freeze_duration, admin_block_menu, admin_block_on, admin_block_off,
                             admin_hidden_profile, admin_resources, admin_add_gold_start,
                             admin_add_gold_amount, admin_sub_gold_start, admin_sub_gold_amount,
                             admin_set_credit_start, admin_set_credit_amount,
                             admin_add_wheat_start, admin_add_wheat_amount,
                             admin_add_stone_start, admin_add_stone_amount,
                             admin_add_wood_start, admin_add_wood_amount,
                             admin_game, admin_flood, admin_festival, admin_apophis, admin_wrath,
                             admin_stats, handle_admin_input, is_admin, ADMIN_OPS,
                             admin_feedback_menu, feedback_read, feedback_review, feedback_close,
                             feedback_submit_handler,
                             admin_discount_menu, admin_discount_delete, cmd_discount,
                             admin_make_sick, admin_heal_user, admin_xp, admin_xp_action,
                             cmd_users_list_text,
                             admin_commands_help, admin_commands_cat)  # V143: دفترچهٔ دستورات ادمین
from handlers.league import (admin_league_menu, league_create_start, league_type_selected,
                              league_prize_selected, league_duration_selected, league_do_create,
                              league_list_admin, league_delete_handler, league_do_delete_handler,
                              leagues_view_handler, admin_broadcast_menu,
                              broadcast_target_selected, broadcast_do_send,
                              league_join_handler, league_update_handler,
                              league_end_check_tick)
# V105: حیوانات و وصیت‌نامه
from handlers.pets import (cmd_pets_menu, pet_feed_menu, pet_feed_do, pet_mission_start,
                            pet_mission_check, pet_release_confirm, pet_release_do,
                            shop_pets_menu, pet_buy, shop_pet_food_menu, pet_food_buy,
                            pet_hp_tick)
from handlers.will import (cmd_will_menu, will_write_start, will_content_received,
                            will_set_public, will_set_private, will_password_received,
                            will_convert_private,
                            will_view_own, will_view_own_pwd_received,
                            will_view_other, will_view_other_pwd_received,
                            will_change_pwd_start, will_change_pwd_old_received,
                            will_change_pwd_new_received,
                            will_delete_confirm, will_delete_do,
                            will_view_other_command)

# V111: فقط ارور‌ها در ترمینال نشون داده بشن
# V117: فرشته‌ها
from handlers.angels import (cmd_angels_menu, angel_stop, angel_start,
                              angel_release_confirm, angel_release_do,
                              shop_angels_menu, angel_buy, angels_tick, angels_xp_tick)
# V120: جعبه فرعونی XP
from handlers.xp_box import xp_box_tick, xp_box_claim
from handlers.hell import (hell_pageant_tick, hell_auto_check, cmd_hellmates, hell_report,
                            hell_vote, hell_free_one, hell_admin_quick, admin_hell_send,
                            admin_unhell_send, HELL_TICK_HOURS)  # V130: جهنم فرعون

# V131: هوش مصنوعی فرعون (Agnes AI)
from handlers.ai import cmd_ask, cmd_image, cmd_video

# V136: حکومت در قبیله
from handlers.clan_government import gov_callback_router, gov_input_received
from handlers.sepaat_law import (
    sepaat_gate_callback, sepaat_gate_command, sepaat_lock_msg, sepaat_lock_kb,
    SEPAAT_ALLOWED_COMMANDS, SEPAAT_ALLOWED_CALLBACK_EXACT, SEPAAT_ALLOWED_CALLBACK_PREFIX,
)

# V163: کارت بانکی امپراتوری (۱۰ طرح) — فرمان مالک
from handlers.pharaoh_card import cmd_card, card_cb

# V142: سایه‌های نیل — بازی مخفی جمعی امپراتوری
from handlers.shadows import (
    cmd_shadow_panel, shadow_panel_callback, shadow_info_callback,
    shadow_vote_callback, shadow_vote_do, shadow_treasury_callback,
    shadow_treasury_gift, shadow_fund_withdraw, shadow_surrender_callback,
    shadow_surrender_confirm, shadow_input_received,
    shadow_week_check_tick, shadow_weekly_reset_tick, shadow_daily_reward_tick,
    shadow_clue_tick, shadow_attack_tick, shadow_message_cleanup_tick,
    shadow_title_expiry_tick, shadow_satisfaction_tick,
    shadow_low_satisfaction_report_tick,
)
from handlers.shadow_chat import cmd_shadow_chat, shadow_chat_menu_callback, \
    shadow_send_message_callback, shadow_view_members_callback
from handlers.shadow_combat import shadow_attack_callback, shadow_powers_callback, \
    shadow_power_callback
from handlers.shadow_hunter import (cmd_find, find_panel_callback,
                                     find_confirm_callback, find_cancel_callback)
from handlers.shadow_admin import (cmd_shadow_admin, cmd_shadow_reset, admin_shadow_panel,
                                    admin_shadow_list, admin_shadow_chats, admin_shadow_live,
                                    admin_shadow_intervene, admin_shadow_intervene_do,
                                    admin_shadow_set_rewards, admin_shadow_set_mult,
                                    admin_shadow_send_anon, admin_shadow_end_week,
                                    admin_shadow_end_week_confirm, admin_shadow_reset,
                                    admin_shadow_reset_confirm)

# ==================== V181 موج ۳۰: سیستم‌های پورت‌شده از جاویدان به فانی ====================
from handlers.entity_common import (
    load_settings_cache, get_main_group_id, bind_main_group,  # بایند گروه اصلی + کش تنظیمات
)
from handlers.entities import (
    entity_race_menu, erace_info, erace_choose, erace_confirm,
    hunt_menu, erace_shop, erace_buy,
    entity_evolution_menu, entity_evolve, cmd_entity_evolution_text,
    erace_traveler_teaser,  # V193: تیزرِ مسافر
)
from handlers.garden import (
    garden_menu, plots_view, plant_menu, plant_do, harvest, garden_shop,
    garden_shop_buy, pond_view, pond_refill, pond_upgrade, barn_view, barn_spray,
    sell_view, sell_one, sell_all, garden_guide, garden_tick, cmd_tavarom,
    cmd_garden_text,
)
from handlers.leaderboard import (
    mortal_lb_view, activity_hour_tick, close_expired_periods, ensure_periods,
)
from handlers.entity_blood import (
    esleep_menu, esleep_do, esleep_wake, eblood_menu, eblood_sell,
    eblood_noble, eblood_satiate, vampire_thirst_tick,
)
from handlers.entity_compulsion import (
    entity_compel_cmd, compulsion_help, compulsion_pick,
    compulsion_sentence_received, COMPULSION_STATE,
)
from handlers.entity_wizard import wizard_spell_entry, wizard_status_cmd

logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.WARNING)
for n in ("httpx", "telegram", "apscheduler", "urllib3"):
    logging.getLogger(n).setLevel(logging.ERROR)
logger = logging.getLogger(__name__)
logger.setLevel(logging.WARNING)

BOT_VERSION = "V235"  # V235 = رفعِ کرشِ آزمایشگاهِ ژنتیک (KB+KB) + پیام‌هایِ خفنِ رونویسی/ترجمه/همانندسازی + قانونِ توقفِ ۲ ساعتهٔ فرشته‌ها با اعلانِ زنده — پایه: V232

# V148: مرجع جهانی بات — برای قلاب‌های db (مثل دعوت‌نامهٔ سطح ۲۰) که به bot نیاز دارند
BOT_REF = None

# ==================== V138: پاسخ امن سراسری برای «همهٔ» دکمه‌های بات ====================
from telegram import CallbackQuery as _CallbackQuery
_orig_cq_answer = _CallbackQuery.answer


async def _safe_cq_answer(self, text=None, show_alert=None, url=None, cache_time=None):
    """V138: ریشه‌کن‌کردن قطعی ارور «Query is too old and response timeout expired
    or query id is invalid» در کل بات — با یک تیر و دو هزار نشان.

    تلگرام فقط ~۱ دقیقه به callback اجازهٔ جواب می‌دهد؛ اگر کاربر روی دکمهٔ پیام
    قدیمی بزند (یا بات مدتی آفلاین بوده و آپدیت‌های عقب‌افتاده را یک‌جا بخواند)
    این خطا رخ می‌دهد. قبلاً ۴۰۰+ نقطهٔ q.answer در بات داشتیم و هر کدام
    بالقوه می‌توانست traceback بدهد. حالا در «کلاس پایه» پچ شده — هر q.answer
    در هر هندلری خودکار امن است و خطا بی‌صدا بلعیده می‌شود (بازی تحت تأثیر نیست)."""
    try:
        return await _orig_cq_answer(self, text=text, show_alert=show_alert,
                                     url=url, cache_time=cache_time)
    except Exception as e:
        logger.debug(f"safe answer ignored: {e}")
        return None


_CallbackQuery.answer = _safe_cq_answer
# V133-FIX: اتصال دائمی مشترک دیتابیس (۱ ترد برای کل بات)؛ درمان کامل «can't start new thread»

# V126: سیستم قبیله - بازسازی کامل طبق طراحی اصلی کارفرما
from handlers.clan import (cmd_clan, clan_menu_callback, clan_callback_router,
                           clan_create_name_received, clan_create_tag_received,
                           clan_create_logo_received, clan_daily_tick, get_clan_profile_info)
from utils.keyboards import KB  # V131

# ==================== V134: جدول دستورات — مشترک بین تلگرام و سروش ====================
# (بعد از همهٔ importها تعریف شده تا همهٔ هندلرها در دسترس باشند؛
#  سروش هم از همین جدول استفاده می‌کند تا هر دو پلتفرم همیشه هماهنگ باشند)
BOT_COMMANDS = [
    ("start", cmd_start), ("help", cmd_help), ("rules", cmd_rules),
    ("commands", cmd_commands), ("profile", cmd_profile), ("ref", cmd_ref),
    ("resources", cmd_resources), ("rank", cmd_rank), ("top", cmd_top),
    ("battle", cmd_battle), ("shop", cmd_shop), ("build", cmd_build),
    ("marry", cmd_marry), ("children", cmd_children), ("reproduce", cmd_reproduce),
    ("gene_permit", cmd_gene_permit),  # V203: مجوزِ ازدواجِ ژنتیکی
    ("steal", cmd_steal), ("games", cmd_games),
    ("daily", cmd_daily_reward), ("daily_reward", cmd_daily_reward),
    ("admin", cmd_admin), ("stats", cmd_admin),
    ("league", leagues_view_handler), ("divorce", cmd_divorce),
    ("attack", cmd_attack), ("add", cmd_add),
    ("ahrom", cmd_start_ahrom), ("end", cmd_end_ahrom),
    ("loan", cmd_take_loan), ("repay", cmd_repay),
    ("craft", cmd_craft),
    ("pact", cmd_pact),
    ("tournament", cmd_tournament),
    ("med", cmd_medical), ("medical", cmd_medical), ("heal", cmd_medical),
    ("card", cmd_card),  # V163: کارت بانکی ۱۰ طرح
    # V96: بازار
    ("sell", cmd_sell), ("buy", cmd_buy), ("market", cmd_market),
    # V97: خزانه
    ("treasury", cmd_treasury),
    ("clan", cmd_clan),  # V126: قبیله
    # V131: هوش مصنوعی فرعون (Agnes AI)
    ("ask", cmd_ask), ("image", cmd_image), ("video", cmd_video),
    # V142: سایه‌های نیل
    ("shadow", cmd_shadow_panel), ("shadow_chat", cmd_shadow_chat),
    ("find", cmd_find),
]
ADMIN_COMMANDS = ["reset", "jail", "unjail", "freeze", "block", "unblock", "hidden",
                  "addgold", "subgold", "setcredit", "addwheat", "addstone", "addwood",
                  "gift", "inflation", "seize", "forcebattle", "epidemic", "infect",
                  "hell", "unhell",  # V130: جهنم فرعون
                  "tavarom"]  # V152: تورم باغ فرعون

# پیگیری پیام‌های /start در گروه‌ها - {message_id: user_id}
# فقط صاحب پیام می‌تواند دکمه‌ها را بزند
# نگه‌داری تا ۵۰۰ پیام آخر برای جلوگیری از نشت حافظه (V124-FIX: کامنت قدیمی اشتباهی ۵۰ نوشته بود)
GROUP_START_OWNERS = {}
GROUP_START_MAX = 500

# V144: کش کاربران ensure شده در طول عمر پروسه — برای کاربران شناخته‌شده
# message_router به‌جای get_user + ۴×INSERT OR IGNORE + get_user فقط یک SELECT می‌زند
_ensured_users = set()


# V144: ضداسپم اعلان خطا — هر چت حداکثر هر ۹۰ ثانیه یک پیام «خطایی رخ داد»
_error_notice_at = {}


async def error_handler(update, ctx):
    """هندلر خطای سراسری - هیچ خطایی خاموش نماند
    V144: برنامه‌ریزی برای خطاهای حین اجرا — بات هرگز از خطا نمی‌افتد:
    ۱) خودِ لاگ‌گیری در try است (خطای دوم ممکن نیست)
    ۲) خطاهای job/تیک پس‌زمینه (update=None) فقط لاگ می‌شوند
    ۳) اعلان به چت ضداسپم است (۹۰ ثانیه) — در گروه شلوغ سیّال پیام خطا نمی‌ریزد
    ۴) ارسال اعلان هم در try است — خرابیِ اعلان هیچ‌وقت مشکلی جدید نمی‌سازد"""
    try:
        logger.error(f"Exception: {ctx.error}", exc_info=True)
    except Exception:
        pass
    try:
        chat = update.effective_chat if update else None
        if chat is None:
            return  # خطای job/تیک پس‌زمینه — فقط لاگ کافی است
        now = time.monotonic()
        if now - _error_notice_at.get(chat.id, 0) < 90:
            return
        _error_notice_at[chat.id] = now
        if len(_error_notice_at) > 5000:  # ضد نشت حافظه
            _error_notice_at.clear()
            _error_notice_at[chat.id] = now
        await ctx.bot.send_message(chat.id, "❌ خطایی رخ داد. دوباره تلاش کنید.")
    except Exception:
        pass


async def is_group_admin(update, ctx, user_id=None):
    """بررسی اینکه آیا کاربر ادمین گروه است"""
    chat = update.effective_chat
    if not chat or chat.type not in ("group", "supergroup"):
        return False
    user_id = user_id or update.effective_user.id
    try:
        member = await ctx.bot.get_chat_member(chat.id, user_id)
        return member.status in ("administrator", "creator")
    except:
        return False


async def is_bot_group_admin(ctx, chat_id):
    """بررسی اینکه آیا ربات در گروه ادمین است"""
    try:
        me = await ctx.bot.get_chat_member(chat_id, ctx.bot.id)
        return me.status in ("administrator", "creator")
    except:
        return False


# V237: وضعیتِ ضدِ اسپم + راهنمایِ زمینه‌ای
_CB_LAST_237 = {}
HOWTO_237 = {
    "sword": "🛠 چطور شمشیر بگیرم؟\n"
             "۱️⃣ ساخت: ساختمانِ «آهنگری» — هر ۲۴ ساعت شمشیرِ تازه\n"
             "۲️⃣ فروشگاهِ جنگی (بخشِ پیشرفته، لولِ ۲۹) — با طلا بخر\n"
             "۳️⃣ غنیمتِ نبردهایِ برده\n"
             "💡 شمشیر یک‌بارمصرف است — فقط در نبردِ تک‌به‌تک.",
    "gold": "🛠 چطور طلا زیاد کنم؟\n"
            "۱️⃣ برداشتِ ساختمان‌ها — به home برگرد\n"
            "۲️⃣ جایزهٔ معبد: مینی‌اپ، هر ۲۰ ساعت\n"
            "۳️⃣ غنیمتِ نبرد + مالیاتِ پیروزی\n"
            "۴️⃣ صرافی: فروشِ شبِ تورمِ پایین\n"
            "۵️⃣ آزمایشگاه (لولِ ۲۱+): رونویسیِ طلا 🧬",
    "army": "🛠 چطور لشکرِ قوی بسازم؟\n"
            "۱️⃣ غذای لشکر از فروشگاه — لشکرِ گرسنه نمی‌جنگد\n"
            "۲️⃣ شمشیرِ ابرقدرتی (+۷۰٪ قدرت) از فروشگاهِ جنگی\n"
            "۳️⃣ ژنِ برترِ قدرت 🧬\n"
            "۴️⃣ تمرین‌گاهِ مینی‌اپ: بدونِ ریسک بجنگ و یاد بگیر!",
}
async def callback_router(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """مسیریاب callback - همه دکمه‌ها
    V91: در گروه فقط صاحب پیام می‌تونه دکمه‌ها رو بزنه"""
    try:
        q = update.callback_query
        data = q.data
        user = update.effective_user
        chat = update.effective_chat
        # ═══ V237 (پیشنهاد ۱۳): ضدِ اسپمِ محترمانه — لحنِ درست حتی برایِ محدودیت ═══
        global _CB_LAST_237
        _t237 = time.time()
        _k237 = (getattr(user, "id", 0) or 0, str(data)[:14])
        if _t237 - _CB_LAST_237.get(_k237, 0) < 0.7:
            try:
                await q.answer("⏳ کمی آرام باش فرعون — نیل هم قطره‌قطره می‌آید 😌", show_alert=False)
            except Exception:
                pass
            return
        _CB_LAST_237[_k237] = _t237
        if len(_CB_LAST_237) > 4000:
            _CB_LAST_237.clear()
        # ═══ V237 (پیشنهاد ۹): راهنمایِ زمینه‌ای — حلقهٔ «خطا → سردرگمی → رها کردن» را می‌بندد ═══
        if str(data).startswith("howto_"):
            _how = HOWTO_237.get(str(data)[6:])
            try:
                await q.answer(_how or "راهنمایی پیدا نشد", show_alert=True)
            except Exception:
                pass
            return
        logger.debug(f"CB: user={user.id} data={data}")  # V144: info→debug (لاگِ هر کلیک = فشار IO)
        # ═══ V221: قفلِ واقعیِ سطح — برایِ همه حتی ادمین؛ فرمانِ مالک: قفل باید جدی باشد ═══
        if data.startswith("adv_locked:"):
            try:
                _min = int(data.split(":", 1)[1])
            except Exception:
                _min = 0
            # ═══ V226: دکمه‌هایِ 🔒 در پیام‌هایِ قدیمی = دامِ قفلِ همیشگی نباشند! ═══
            # اگر سطحِ واقعیِ کاربر به آستانه رسیده باشد، منویِ تازهِ پیشرفته با چینشِ درست فرستاده می‌شود.
            _lvl = 1
            _u = None
            try:
                _db = await get_db()
                try:
                    _u = await ensure_user(_db, user.id, user.username, user.first_name)
                finally:
                    await _db.close()
                try:
                    _lvl = int(_u.get("player_level") or 1) if _u else 1
                except (TypeError, ValueError):
                    _lvl = 1
            except Exception:
                _lvl = 1
            if _min > 0 and _lvl >= _min:
                try:
                    await q.answer("✅ این بخش الان باز است — منویِ تازه آمد!")
                except Exception:
                    pass
                from utils.keyboards import advanced_menu_kb as _adv_kb
                from db import get_level_progress as _glp, get_next_unlock as _gnu, FEATURE_INFO as _FI
                _xp_cur, _xp_need, _xp_pct = _glp(int(_u.get("level_xp") or 0), _lvl)
                _info = (
                    f"📊 <b>سطح شما:</b> {to_persian_num(_lvl)}/20\n"
                    f"✨ <b>XP:</b> {to_persian_num(_xp_cur)}/{to_persian_num(_xp_need)} ({to_persian_num(_xp_pct)}٪)\n"
                )
                _nf, _nl = _gnu(_lvl)
                if _nf:
                    _fi = _FI.get(_nf, ("قابلیت", ""))
                    _info += f"🔒 <b>قابلیت بعدی:</b> {_fi[0]} - سطح {to_persian_num(_nl)}\n"
                await respond(update, ctx,
                              "🏛 <b>منویِ پیشرفته</b> — تازه‌سازیِ خودکارِ دکمه‌هایِ قدیمی\n" + _info,
                              _adv_kb(_lvl), is_important=True)
                return
            await q.answer(f"🔒 این بخش در سطحِ {to_persian_num(_min)} باز می‌شود — الان سطحِ {to_persian_num(_lvl)}", show_alert=True)
            return
        _LVL_GATES = (("pyr219", 24), ("prod219", 27), ("war219", 29), ("etree219", 33),
                      ("trip219", 34), ("lawyer", 23), ("entity_", 30), ("pyramids", 19))
        for _pfx, _minlv in _LVL_GATES:
            if data == _pfx or data.startswith(_pfx):
                try:
                    from handlers.adv219_bot import _player_level
                    _gdb = await get_db()
                    try:
                        _lv = await _player_level(_gdb, user.id)
                    finally:
                        await _gdb.close()
                    if _lv < _minlv:
                        await q.answer(f"🔒 این بخش در سطحِ {to_persian_num(_minlv)} باز می‌شود — الان سطحِ {to_persian_num(_lv)}", show_alert=True)
                        return
                except Exception as _ge:
                    logger.debug(f"level gate skip: {_ge}")
                break
        # V163: کارت بانکی — مسیر مستقل قبل از قوانین گروه
        if data.startswith("card:"):
            return await card_cb(update, ctx)

        # V191: کال‌بکِ بدون message — در تلگرامِ واقعی برای پیام‌های اینلاین/خیلی قدیمی (۴۸ ساعت+)
        # message به callback_query الصاق نمی‌شود → effective_chat=None → قبلاً اینجا روی
        # chat.type می‌ترکید و کاربر فقط «خطا در اجرای این دکمه» می‌دید. حالا منوی تازه می‌فرستد.
        if chat is None:
            try:
                await q.answer("⌛ این منو دیگر معتبر نیست — منوی تازه برایت فرستادم", show_alert=True)
            except Exception:
                pass
            if getattr(q, "inline_message_id", None):
                return
            try:
                from handlers.common import WELCOME
                from utils.keyboards import main_menu_pm
                from db import get_player_level_safe
                _db = await get_db()
                try:
                    _u = await ensure_user(_db, user.id, user.username, user.first_name)
                finally:
                    await _db.close()
                _is_admin = (user.id == ADMIN_ID) or bool(_u and _u.get("is_admin"))
                await ctx.bot.send_message(
                    user.id, WELCOME, parse_mode=None,
                    reply_markup=main_menu_pm(_is_admin, get_player_level_safe(_u, user.id)))
            except Exception as _oc_e:
                logger.debug(f"V191 orphan-callback menu resend skipped: {_oc_e}")
            return

        if chat.type in ("group", "supergroup"):
            await register_group_db(chat.id, chat.title)
            # V93: مالکیت دکمه‌ها در گروه
            interactive_prefixes = (
                "marry_accept_", "marry_reject_",
                "pact_accept_", "pact_reject",
                "quiz_", "close_menu",
                # V94: دکمه‌های نبرد و سایر پیام‌های مستقل
                "battle_attack", "battle_destroy", "battle_cancel",
                "med_treat_free_", "med_treat_paid_", "med_treat_ignore_",
                "med_setprice_", "med_pay_", "med_reject_pay_", "med_mercy_free_",
                "med_review_", "med_do_search",
                "gene_req_yes_", "gene_req_no_",
                "divorce_confirm",
                "lootbox_", "craft_",
                # V130-FIX: جعبه XP و رویداد جهنم فرعون - پیام‌های باتی که همه حق فشار دارند
                "xpbox_", "hell_", "pyrchoice_",
                # V131-FIX: انتخاب مسیر اهرام مصر - کاربر خودش مسیر رو انتخاب می‌کنه؛
                # پیامِ انتخاب مسیر پیامِ خودِ باته (owner ندارد) و در گروه برای همه
                # جز ادمین بلاک می‌شد → خطای «این دکمه‌ها مال شخص دیگه‌ایه»
                "pyrpath_",
                # V150-FIX (فرمان مالک: «باران طلا و... برای بقیه کاربران جز ادمین کار نمیکنه»):
                # رویدادهای گروهی (پاک‌شده در موج ۳۰)
                # owner ثبت نمی‌شود → غیرادمین‌ها به «مال شخص دیگه» می‌خوردند!
                # + فال‌های شوم آخر زمان (موج پنجم) — آخر زمان حذف شد (V178)
                # V176: ee_join_ (رویدادها) حذف شد
                # V178: eend_ / apoc_ (آخر زمان فرعون) حذف شد — فرمان مالک
                # V132: پنل تنظیمات به درخواست صاحب ربات حذف شد — همهٔ اعلان‌ها همیشه فعال‌اند
            )
            is_interactive = any(data.startswith(p) for p in interactive_prefixes)
            if not is_interactive and user.id != ADMIN_ID:
                msg_id = q.message.message_id if q.message else None
                owner_id = GROUP_START_OWNERS.get(msg_id) if msg_id else None
                # دیباگ
                logger.debug(f"V93 OWNERSHIP: msg_id={msg_id} owner_id={owner_id} user_id={user.id} data={data}")  # V144: info->debug
                if owner_id is not None and user.id != owner_id:
                    await q.answer(
                        "🤭 این دکمه‌ها مال شخص دیگه‌ایه!\n"
                        "اگه می‌خوای خودت استفاده کنی /start رو بزن",
                        show_alert=True
                    )
                    return
                elif owner_id is None:
                    # پیام ثبت نشده - چک reply_to
                    if q.message and q.message.reply_to_message:
                        replied_user_id = q.message.reply_to_message.from_user.id if q.message.reply_to_message.from_user else None
                        logger.debug(f"V93 REPLY_TO: replied_user_id={replied_user_id} user_id={user.id}")  # V144: info->debug
                        if replied_user_id is not None and replied_user_id != user.id:
                            await q.answer(
                                "🤭 این دکمه‌ها مال شخص دیگه‌ایه!\n"
                                "اگه می‌خوای خودت استفاده کنی /start رو بزن",
                                show_alert=True
                            )
                            return
                    else:
                        logger.debug(f"V93 BLOCKED: no owner, no reply_to")  # V144: info->debug
                        await q.answer(
                            "🤭 این دکمه‌ها مال شخص دیگه‌ایه!\n"
                            "اگه می‌خوای خودت استفاده کنی /start رو بزن",
                            show_alert=True
                        )
                        return

        # یک اتصال برای بررسی‌های اولیه - بلافاصله بسته می‌شه
        db = await get_db()
        u = await ensure_user(db, user.id, user.username, user.first_name)
        await touch_user(db, user.id)

        # V136: قانون سپات — ترتیب بخش ۲۵: اول سپات، بعد زندان/فریز، بعد ادامه
        if user.id != ADMIN_ID:
            allowed_cb = (data in SEPAAT_ALLOWED_CALLBACK_EXACT or
                          any(data.startswith(p) for p in SEPAAT_ALLOWED_CALLBACK_PREFIX))
            if not allowed_cb:
                if await sepaat_gate_callback(update, ctx, user.id):
                    await db.close()
                    return

        # چک زندان/فریز/مسدودیت
        if user.id != ADMIN_ID:
            if u and is_blocked(u):
                await db.close()
                from utils.messages import BLOCKED_RESPONSE
                await q.answer(BLOCKED_RESPONSE, show_alert=True)
                return
            if u and (is_jailed(u) or is_frozen(u)):
                if data not in ("main_menu", "help", "rules", "close_menu", "profile", "commands", "miniapp_wait"):
                    await db.close()
                    await q.answer("⛔ دسترسی شما محدود است!", show_alert=True)
                    return

        # اتصال اولیه رو ببند - هر هندلر اتصال خودش رو باز می‌کنه
        await db.close()

        # عمومی
        if data == "main_menu": await main_menu_callback(update, ctx); return
        if data == "close_menu": await close_menu_callback(update, ctx); return
        # V160: دکمهٔ مینی‌اپ برگشت (فرمان مالک)
        if data == "miniapp_wait":
            from handlers.common import miniapp_wait_callback
            await miniapp_wait_callback(update, ctx)
            return
        # V108: زیرمنوی «دیگر»
        if data == "more_menu":
            from utils.keyboards import more_menu_kb
            from db import get_player_level_safe
            db = await get_db()
            u = await get_user(db, user.id)
            plevel = get_player_level_safe(u, user.id)
            await db.close()
            await respond(update, ctx, "📂 <b>منوی دیگر</b>\n\nیک گزینه رو انتخاب کن:", more_menu_kb(plevel), is_important=True)
            return
        # V198: زیرمنوهایِ گروهیِ «دیگر» — همهٔ دیتاهایِ دکمه‌ها دست‌نخورده
        if data in ("more_assets", "more_power", "more_media"):
            from utils.keyboards import more_assets_kb, more_power_kb, more_media_kb
            from db import get_player_level_safe
            db = await get_db()
            u = await get_user(db, user.id)
            plevel = get_player_level_safe(u, user.id)
            await db.close()
            if data == "more_assets":
                _t = "🏘️ <b>املاک و قبیله</b>\n\nسرمایه‌ات، خانه‌ات و قبیله‌ات:"
                _k = more_assets_kb(plevel)
            elif data == "more_power":
                _t = "⚔️ <b>قدرت و ماوراء</b>\n\nنیرویِ نظامی، سلامت و قدرت‌هایِ پنهانِ نیل:"
                _k = more_power_kb(plevel)
            else:
                _t = "📢 <b>رسانه و راهنما</b>\n\nاخبارِ امپراتوری و راهنمایی:"
                _k = more_media_kb(plevel)
            await respond(update, ctx, _t, _k, is_important=True)
            return
        # ==================== V214: تالارِ شعرِ نیل ====================
        if data == "poem_menu": await poem_menu_cb(update, ctx); return
        if data == "poem_write": await poem_write_cb(update, ctx); return
        if data == "poem_cancel": await poem_cancel_cb(update, ctx); return
        if data == "poem_list":
            import handlers.poetry as _poetry_mod  # V216fix: POEM_PAGE باید از ماژولِ شعر بیاید
            _poetry_mod.POEM_PAGE.pop(user.id, None)
            await poem_list_cb(update, ctx); return
        if data == "poem_top": await poem_top_cb(update, ctx); return
        if data == "poem_about": await poem_about_cb(update, ctx); return
        if data in ("poem_yes", "poem_no"):
            await poem_decide_cb(update, ctx, data == "poem_yes"); return
        if data.startswith("poem_del_"):
            from handlers.poetry import poem_del_cb
            await poem_del_cb(update, ctx, int(data.split("_")[-1])); return
        if data.startswith("poem_pg_"):
            await poem_page_cb(update, ctx, int(data.split("_")[-1])); return
        if data.startswith("poem_rate_"):
            p = data.split("_")
            await poem_rate_cb(update, ctx, int(p[2]), int(p[3])); return
        # ==================== V214: پنلِ فرزندان ====================
        if data == "children_menu":
            from handlers.children import children_panel
            await children_panel(update, ctx); return
        if data == "child_build_menu":
            from handlers.children import child_build_menu_cb
            await child_build_menu_cb(update, ctx); return
        if data == "child_heal_menu":
            from handlers.children import child_heal_menu_cb
            await child_heal_menu_cb(update, ctx); return
        if data == "child_treasury":
            from handlers.children import child_treasury_cb
            await child_treasury_cb(update, ctx); return
        if data == "child_deposit_help":
            from handlers.children import child_deposit_help_cb
            await child_deposit_help_cb(update, ctx); return
        if data == "child_noop":
            from handlers.children import child_heal_menu_cb as _noop
            await update.callback_query.answer("🤒 تا سلامتِ فرزند، ارتقاء ممنوع است!", show_alert=True); return
        if data.startswith("child_up_"):
            p = data.split("_")
            from handlers.children import child_upgrade_cb
            await child_upgrade_cb(update, ctx, int(p[2]), p[3]); return
        if data.startswith("child_heal_"):
            p = data.split("_")
            from handlers.children import child_heal_cb
            await child_heal_cb(update, ctx, int(p[2])); return
        # V195: فرعون‌نشنال + خبررسانی/گیفتِ ادمین
        if data == "pharaoh_national":
            from handlers.news_gifts import cmd_national
            await cmd_national(update, ctx); return
        if data == "adm_news":
            from handlers.news_gifts import news_admin_guide
            await news_admin_guide(update, ctx); return
        if data == "adm_gifts":
            from handlers.news_gifts import gift_guide
            await gift_guide(update, ctx); return
        # V187 (فرمان مالک): خزانهٔ بیت‌المال — مالیات، عدالت و درخواست کمک
        if data == "beyt_menu":
            from handlers.beyt import beyt_menu_cb
            await beyt_menu_cb(update, ctx); return
        if data == "beyt_request":
            from handlers.beyt import beyt_request_cb
            await beyt_request_cb(update, ctx); return
        if data.startswith("beyt_approve_") or data.startswith("beyt_deny_"):
            from handlers.beyt import beyt_decide_cb
            await beyt_decide_cb(update, ctx); return
        # V89: help_menu به help_submenu_kb میره (با راهنما و دستورات)
        if data == "help": await cmd_help(update, ctx); return
        if data == "rules": await cmd_rules(update, ctx); return
        if data == "commands": await cmd_commands(update, ctx); return
        if data == "profile": await cmd_profile(update, ctx); return
        if data == "daily_reward": await cmd_daily_reward(update, ctx); return
        # V99: resources, reproduce, steal, bank, exchange, social در LOCKED_FEATURES چک می‌شن
        if data == "rank": await cmd_rank(update, ctx); return
        if data == "top_users": await cmd_top(update, ctx); return
        if data == "daily_reward": await cmd_daily_reward(update, ctx); return

        # ساختمان
        if data == "build_menu": await cmd_build(update, ctx); return
        if data == "collect_all": await collect_all(update, ctx); return
        if data.startswith("build_"):
            await building_detail(update, ctx, data[6:]); return
        if data.startswith("upgrade_"):
            await upgrade_building(update, ctx, data[8:]); return
        if data.startswith("collect_"):
            await collect_building(update, ctx, data[8:]); return

        # فروشگاه
        if data == "shop_menu": await cmd_shop(update, ctx); return
        if data in ("shop_shields", "shop_weapons", "shop_potions", "shop_luxury", "shop_army", "shop_food"):
            await show_category(update, ctx, data[5:]); return
        # V105: فروشگاه‌های جدید حیوانات
        if data == "shop_pets": await shop_pets_menu(update, ctx); return
        if data == "shop_pet_food": await shop_pet_food_menu(update, ctx); return
        if data.startswith("pet_buy_"):
            await pet_buy(update, ctx, data[8:]); return
        if data.startswith("pet_food_buy_"):
            await pet_food_buy(update, ctx, data[13:]); return
        if data.startswith("viewitem_"):
            await view_item(update, ctx, data[9:]); return
        if data.startswith("buy_"):
            # پشتیبانی از buy_item، buy_item_1، buy_item_10، buy_item_100
            parts = data[4:].rsplit("_", 1)
            if len(parts) == 2 and parts[1] in ("1", "10", "100"):
                await buy_item(update, ctx, parts[0], int(parts[1]))
            else:
                await buy_item(update, ctx, data[4:], 1)
            return

        # نبرد
        if data in ("battle_menu", "battle_new"): await cmd_battle(update, ctx); return
        if data == "battle_attack": await battle_attack_handler(update, ctx); return
        if data == "battle_destroy": await battle_destroy_handler(update, ctx); return
        if data == "battle_cancel": await battle_cancel_handler(update, ctx); return

        # اجتماعی
        if data == "marry_menu": await marry_menu_callback(update, ctx); return
        if data == "marry_action": await cmd_marry(update, ctx); return
        if data.startswith("marry_accept_"):
            p = data.split("_"); await marry_accept(update, ctx, int(p[2]), int(p[3])); return
        if data.startswith("marry_reject_"):
            p = data.split("_"); await marry_reject(update, ctx, int(p[2]), int(p[3])); return
        if data == "children_menu": await cmd_children(update, ctx); return
        # V99: reproduce_menu, steal_menu در LOCKED_FEATURES چک می‌شن
        if data == "divorce_menu": await cmd_divorce(update, ctx); return
        if data == "divorce_confirm": await divorce_confirm_handler(update, ctx); return
        # V195: طلاقِ انتخابیِ هر همسر (چند-همسری)
        if data.startswith("divorce_with_"):
            from handlers.social import divorce_with_handler
            try:
                await divorce_with_handler(update, ctx, int(data.split("divorce_with_")[1]))
            except Exception:
                pass
            return

        # بازی‌ها و حیوانات
        if data == "games_menu": await cmd_games(update, ctx); return
        if data == "game_dice": await play_dice(update, ctx); return
        # V114: حذف چرخ شانس، اسب آبی، مار
        if data == "game_egg": await play_egg(update, ctx); return
        # V114: جعبه فرعونی
        if data == "game_pharaoh_box": await cmd_pharaoh_box(update, ctx); return
        if data.startswith("pbox_"):
            # V124-FIX (امنیت): فرمت جدید بدون position برنده؛ سرور خودش بلده!
            parts = data.split("_")
            if len(parts) == 4:
                box_id = f"{parts[1]}_{parts[2]}"
                selected_pos = int(parts[3])
                await pharaoh_box_select(update, ctx, box_id, selected_pos)
            return
        # V105: pets_menu به handlers/pets.py منتقل شد (در بخش V105 پایین‌تر)

        # لشکر - V90: army_menu در LOCKED_FEATURES چک می‌شه
        if data == "army_view": await army_view_callback(update, ctx); return
        if data == "army_attack_help": await army_attack_help_callback(update, ctx); return

        # برج دفاعی
        if data == "defense_tower_menu": await defense_tower_menu_callback(update, ctx); return
        if data == "defense_upgrade_base": await defense_upgrade_callback(update, ctx, "base"); return
        if data == "defense_upgrade_wall": await defense_upgrade_callback(update, ctx, "wall"); return
        if data == "defense_upgrade_tower": await defense_upgrade_callback(update, ctx, "tower"); return

        # دارایی و تبدیل
        # V89: assets_menu حذف شد - بانک و صرافی مستقیم از پیشرفته
        if data == "help_menu":
            from utils.keyboards import help_submenu_kb
            await respond(update, ctx, "📜 <b>راهنما</b>\n\nیک بخش را انتخاب کن:", help_submenu_kb(), is_important=True)
            return
        # V197: دعوتِ دوستان
        if data == "ref_menu":
            await ref_menu_callback(update, ctx); return
        # V99: bank_menu, exchange_menu, social_menu در LOCKED_FEATURES چک می‌شن
        if data == "bank_deposit_menu": await bank_deposit_menu_callback(update, ctx); return
        if data == "bank_list": await bank_list_callback(update, ctx); return
        if data == "bank_withdraw_menu": await bank_withdraw_menu_callback(update, ctx); return
        if data.startswith("bank_dep_"):
            try:
                duration = int(data[9:])
                await bank_deposit_select_duration(update, ctx, duration)
            except:
                pass
            return
        if data.startswith("ex_"):
            await exchange_select_callback(update, ctx, data); return

        # شعار
        if data == "slogan_info": await slogan_info_callback(update, ctx); return

        # V99: social_menu در LOCKED_FEATURES چک می‌شن
        # V110: سطوح جدید 1-20 - لشکر و وصیت‌نامه قفل شدن
        LOCKED_FEATURES = {
            "advanced_menu": 3,      # پیشرفته
            "games_menu": 3,         # بازی‌ها
            "lootbox_menu": 99,       # V113: حذف باکس شانسی
            "shop_army": 2,          # خرید لشکر (سطح 2)
            "shop_food": 1,          # خرید غذا (همیشه)
            "army_menu": 2,          # لشکر (سطح 2) - V110: قفل شد
            "will_menu": 2,          # وصیت‌نامه (سطح 2) - V110: قفل شد
            "pact_menu": 5,          # پیمان
            "resources": 7,          # دارایی
            "bank_menu": 7,          # بانک
            "exchange_menu": 8,      # صرافی
            "loan_menu": 10,         # قرض
            "steal_menu": 11,        # دزدی
            "craft_menu": 12,        # ساخت
            "social_menu": 15,       # اجتماعی (ازدواج/طلاق)
            "pyramids_start": 19,    # اهرام
            "reproduce_menu": 17,    # تولید مثل
            "marry_menu": 15,        # ازدواج
            "divorce_menu": 15,      # طلاق
            "children_menu": 15,     # فرزندان
            "med_certificate": 8,    # مدرک پزشکی
            "med_pharmacy": 5,       # داروخانه
            "med_my_clinic": 8,      # مطب من
            "med_insurance": 1,      # بیمه (همیشه)
            "med_achievements": 10,  # دستاوردها
            "med_immunity": 6,       # ایمنی‌ها
            "market": 11,           # بازار - V124-FIX: قبلاً ۳ بود ولی /sell و /buy سطح ۱۱ لازم داشتن؛
                                   # دیدن لیست بدون امکان خرید فقط گیج‌کننده بود. همه‌ی مجموعه بازار الان ۱۱.
            "pets_menu": 4,          # حیوانات
            "clan_menu": 6,          # V126: قبیله (سطح ۶) - دکمه «دیگر ← قبیله»
        }
        if data in LOCKED_FEATURES:
            required_level = LOCKED_FEATURES[data]
            db = await get_db()
            u = await get_user(db, user.id)
            await db.close()
            # V83: ادمین کل همیشه دسترسی کامل
            is_admin_user = (user.id == ADMIN_ID) or (u and u.get("is_admin"))
            if is_admin_user:
                player_level = 70  # V186: ادمین کل همیشه حداکثر سطح (۷۰ — مطابق MAX_PLAYER_LEVEL)
            else:
                player_level = u.get("player_level", 1) if u else 1
            if player_level < required_level:
                from utils.messages import ADVANCED_LOCKED_MSG
                await q.answer(
                    ADVANCED_LOCKED_MSG.format(
                        required_level=to_persian_num(required_level),
                        current_level=to_persian_num(player_level)
                    ),
                    show_alert=True
                )
                return

        # V136: حکومت در قبیله — همه callbackهای gov_/pharaoh_/admin_clan_/admin_election_
        if data.startswith(("gov_", "pharaoh_", "admin_clan_", "admin_election_")):
            await gov_callback_router(update, ctx, data)
            return

        # V102: callback\u0647\u0627\u06cc \u0642\u0627\u0628\u0644\u06cc\u062a\u200c\u0647\u0627\u06cc \u0642\u0641\u0644 \u0634\u062f\u0647 - \u0628\u0639\u062f \u0627\u0632 LOCKED_FEATURES
        # V126: قبیله - همه callbackهای clan_ بعد از گیت سطح ۶
        if data == "clan_menu" or data.startswith("clan_"):
            await clan_callback_router(update, ctx, data)
            return

        # V180: خانهٔ فرعونی — همه callbackهای house_ (گیت سطح ۲ فانی داخل ماژول)
        if data == "house_menu" or data.startswith("house_"):
            from handlers.house import house_cb_router
            await house_cb_router(update, ctx)
            return
        if data == "resources": await cmd_resources(update, ctx); return
        if data == "bank_menu": await bank_menu_callback(update, ctx); return
        if data == "exchange_menu": await exchange_menu_callback(update, ctx); return
        if data == "steal_menu": await cmd_steal(update, ctx); return
        if data == "reproduce_menu": await cmd_reproduce(update, ctx); return
        if data == "social_menu":
            from utils.keyboards import social_menu_kb
            await respond(update, ctx, "\U0001f465 <b>\u0628\u062e\u0634 \u0627\u062c\u062a\u0645\u0627\u0639\u06cc</b>\n\n\u06cc\u06a9 \u06af\u0632\u06cc\u0646\u0647 \u0627\u0646\u062a\u062e\u0627\u0628 \u06a9\u0646:", social_menu_kb(), is_important=True)
            return

        # V88: \u0632\u06cc\u0631\u0645\u0646\u0648\u06cc \u062c\u0627\u06cc\u0632\u0647 - \u0628\u0631 \u0627\u0633\u0627\u0633 \u0633\u0637\u062d
        if data == "rewards_menu":
            from utils.keyboards import rewards_menu_kb
            from utils.messages import REWARDS_MENU_MSG
            db = await get_db()
            u = await ensure_user(db, update.effective_user.id, update.effective_user.username, update.effective_user.first_name)
            from db import get_player_level_safe
            plevel = get_player_level_safe(u, update.effective_user.id)
            await db.close()
            await respond(update, ctx, REWARDS_MENU_MSG, rewards_menu_kb(plevel), is_important=True)
            return
        # V88: زیرمنوی لشکر
        if data == "army_menu":
            from utils.keyboards import army_menu_kb
            from utils.messages import ARMY_MENU_MSG
            db = await get_db()
            await ensure_user(db, update.effective_user.id, update.effective_user.username, update.effective_user.first_name)
            await touch_user(db, update.effective_user.id)
            await db.close()
            await respond(update, ctx, ARMY_MENU_MSG, army_menu_kb(), is_important=True)
            return
        # V82: منوی پیشرفته
        if data == "advanced_menu":
            from utils.keyboards import advanced_menu_kb
            from utils.messages import ADVANCED_MENU_MSG, ADVANCED_LOCKED_MSG
            from db import get_unlocked_features, get_next_unlock, FEATURE_INFO, get_level_progress, MAX_PLAYER_LEVEL, get_player_level_safe
            db = await get_db()
            u = await ensure_user(db, update.effective_user.id, update.effective_user.username, update.effective_user.first_name)
            await touch_user(db, update.effective_user.id)
            # V83: ادمین کل همیشه سطح 50
            is_admin_user = (update.effective_user.id == ADMIN_ID) or (u and u.get("is_admin"))
            if is_admin_user:
                player_level = MAX_PLAYER_LEVEL
                level_xp = 0
            else:
                # V223: کلیدِ موجود با مقدارِ NULL → .get مقدارِ None برمی‌گرداند نه پیش‌فرض!
                try:
                    player_level = int(u.get("player_level") or 1) if u else 1
                except (TypeError, ValueError):
                    player_level = 1
                try:
                    level_xp = int(u.get("level_xp") or 0) if u else 0
                except (TypeError, ValueError):
                    level_xp = 0
            await db.close()
            # بررسی دسترسی به advanced_menu (سطح 3)
            if player_level < 3:
                # قفل - پیام مناسب نشون بده
                await q.answer(
                    f"🔒 به سطح 3 برس!",
                    show_alert=True
                )
                await respond(update, ctx,
                    ADVANCED_LOCKED_MSG.format(
                        required_level=to_persian_num(3),
                        current_level=to_persian_num(player_level)
                    ),
                    back_button("main_menu"), is_important=True)
                return
            # ساخت اطلاعات سطح
            xp_cur, xp_needed, xp_percent = get_level_progress(level_xp, player_level)
            level_info = (
                f"📊 <b>سطح شما:</b> {to_persian_num(player_level)}/20\n"
                f"✨ <b>XP:</b> {to_persian_num(xp_cur)}/{to_persian_num(xp_needed)} ({to_persian_num(xp_percent)}٪)\n"
            )
            # قابلیت بعدی
            next_feature, next_level = get_next_unlock(player_level)
            if next_feature:
                next_info = FEATURE_INFO.get(next_feature, ("قابلیت", ""))
                level_info += f"🔒 <b>قابلیت بعدی:</b> {next_info[0]} - سطح {to_persian_num(next_level)}\n"
            elif player_level >= MAX_PLAYER_LEVEL:
                level_info += f"👑 <b>شما به حداکثر سطح رسیدید! همه قابلیت‌ها باز است!</b>\n"
            text = ADVANCED_MENU_MSG.format(level_info=level_info)
            try:
                await respond(update, ctx, text, advanced_menu_kb(player_level), is_important=True)
            except Exception as e:
                logger.error(f"advanced_menu respond error: {e}")
            return
        if data == "pact_menu":
            from utils.keyboards import pact_menu_kb
            try:
                # دریافت پیمان‌های فعال کاربر
                db = await get_db()
                from datetime import datetime, timezone
                async with db.execute(
                    "SELECT p.*, u1.first_name AS u1_name, u2.first_name AS u2_name "
                    "FROM pacts p "
                    "LEFT JOIN users u1 ON p.user1_id = u1.user_id "
                    "LEFT JOIN users u2 ON p.user2_id = u2.user_id "
                    "WHERE (p.user1_id = ? OR p.user2_id = ?) AND p.status = 'active' "
                    "ORDER BY p.created_at DESC",
                    (update.effective_user.id, update.effective_user.id)
                ) as cur:
                    active_pacts = [dict(zip([d[0] for d in cur.description], r)) for r in await cur.fetchall()]
                await db.close()
                text = "🤝 <b>پیمان عدم حمله</b>\n\n"
                if active_pacts:
                    text += "📋 <b>پیمان‌های فعال شما:</b>\n\n"
                    for p in active_pacts[:5]:
                        partner_name = p["u2_name"] if p["user1_id"] == update.effective_user.id else p["u1_name"]
                        try:
                            expires = datetime.fromisoformat(p["expires_at"])
                            days_left = (expires - datetime.now(timezone.utc)).days
                        except:
                            days_left = 0
                        text += f"• 🤝 با <b>{esc(partner_name or 'نامشخص')}</b> - {to_persian_num(days_left)} روز باقی‌مانده\n"
                else:
                    text += "❌ شما هیچ پیمان فعالی ندارید.\n\n"
                text += (
                    "\n📌 <b>برای پیشنهاد پیمان جدید:</b>\n"
                    "روی پیام طرف ریپلای کن و <code>/pact</code> بزن.\n"
                    "⏰ مدت پیمان: 7 روز\n"
                    "💀 جریمه شکستن: 1000 طلا"
                )
                await respond(update, ctx, text, pact_menu_kb(), is_important=True)
            except Exception as e:
                logger.error(f"pact_menu error: {e}")
                await respond(update, ctx,
                    "🤝 <b>پیمان عدم حمله</b>\n\n"
                    "📌 برای پیشنهاد پیمان، روی پیام طرف ریپلای کن و <code>/pact</code> بزن.\n"
                    "⏰ مدت پیمان: 7 روز\n"
                    "💀 جریمه شکستن: 1000 طلا",
                    back_button("main_menu"), is_important=True)
            return
        if data == "pact_list":
            # همون pact_menu رو نشون بده
            from telegram.ext import ContextTypes as _CT
            await respond(update, ctx, "🤝 برای دیدن پیمان‌ها، دکمه «پیمان» رو دوباره بزن.", back_button("pact_menu"))
            return

        # ویژگی‌های جدید V66
        if data == "loan_menu": await cmd_loan(update, ctx); return
        if data == "loan_repay_menu": await cmd_repay(update, ctx); return
        # V113: باکس شانسی حذف شد
        if data == "craft_menu": await cmd_craft(update, ctx); return
        # V117: فرشته‌ها - callbacks
        if data == "angels_menu": await cmd_angels_menu(update, ctx); return
        if data == "angel_stop": await angel_stop(update, ctx); return
        if data == "angel_start": await angel_start(update, ctx); return
        if data == "angel_release_confirm": await angel_release_confirm(update, ctx); return
        if data == "angel_release_do": await angel_release_do(update, ctx); return
        if data == "angel_already_owned":
            await q.answer("✅ این فرشته رو الان داری!", show_alert=True); return
        if data == "angel_swap_blocked":
            await q.answer("❌ اول فرشته فعلی رو ول کن!", show_alert=True); return
        if data == "angel_locked":
            await q.answer("🔒 سطحت کافی نیست!", show_alert=True); return
        if data == "shop_angels": await shop_angels_menu(update, ctx); return
        if data.startswith("angel_buy_"):
            await angel_buy(update, ctx, data[10:]); return
        # V120: جعبه فرعونی XP - format: xpbox_{box_id}_{xp_amount}
        if data.startswith("xpbox_") and "claim" not in data:
            parts = data.split("_")
            if len(parts) == 3:
                box_id = parts[1]
                try:
                    # V124-FIX (امنیت): مقدار XP دیگه از callback_data قابل دستکاری نیست؛
                    # تابع خودش از ACTIVE_XP_BOXES مقدار واقعی سرور رو میخونه.
                    await xp_box_claim(update, ctx, box_id)
                except:
                    pass
            return
        if data.startswith("craft_") and data != "craft_menu":
            _rk = data[6:]
            _rq = 1
            if "_" in _rk:
                _rk2, _qs = _rk.rsplit("_", 1)
                if _qs.isdigit():
                    _rk, _rq = _rk2, max(1, min(10_000, int(_qs)))
            await do_craft(update, ctx, _rk, _rq)
            return
        if data.startswith("pact_accept_"):
            try:
                parts = data[12:].split("_")
                u1 = int(parts[0])
                u2 = int(parts[1])
                await pact_accept_handler(update, ctx, u1, u2)
            except:
                pass
            return
        if data == "pact_reject":
            try:
                await update.callback_query.answer("رد شد!", show_alert=False)
                await update.callback_query.edit_message_text("❌ پیمان رد شد.")
            except:
                pass
            return
        if data == "tour_join":
            try:
                await update.callback_query.answer("✅ ثبت شد!", show_alert=True)
            except:
                pass
            return

        # اهرام
        if data == "pyramids_start": await pyramids_start_callback(update, ctx); return
        # V130: انتخاب مسیر اهرام توسط کاربر (به‌جای انتخاب تصادفی سرور)
        if data.startswith("pyrpath_"):
            try:
                await pyramids_path_callback(update, ctx, int(data[8:]))
            except (ValueError, IndexError):
                try:
                    await q.answer("⛔ دکمه نامعتبر است!", show_alert=True)
                except Exception:
                    pass
            except Exception as e:
                logger.error(f"pyrpath route error: {e}", exc_info=True)
            return
        # V130: جهنم فرعون
        if data.startswith("hellfree_"):
            try:
                await hell_free_one(update, ctx, int(data[9:]))
            except (ValueError, IndexError):
                try:
                    await q.answer("⛔ دکمه نامعتبر است!", show_alert=True)
                except Exception:
                    pass
            except Exception as e:
                logger.error(f"hellfree route error: {e}", exc_info=True)
            return
        if data.startswith("helladminquick_"):
            try:
                await hell_admin_quick(update, ctx, int(data[15:]))
            except (ValueError, IndexError):
                try:
                    await q.answer("⛔ دکمه نامعتبر است!", show_alert=True)
                except Exception:
                    pass
            except Exception as e:
                logger.error(f"helladminquick route error: {e}", exc_info=True)
            return
        if data.startswith("hell_"):
            try:
                rest = data[5:]
                eid, action = rest.rsplit("_", 1)
                await hell_vote(update, ctx, eid, update.effective_chat.id, action)
            except (ValueError, IndexError):
                try:
                    await q.answer("⛔ دکمه نامعتبر است!", show_alert=True)
                except Exception:
                    pass
            except Exception as e:
                logger.error(f"hell route error: {e}", exc_info=True)
            return
        # V124-FIX: مسیرهای pyramid_chest_/pyramid_collect_/pyramid_riddle_ حذف شدن —
        # هیچ دکمه‌ای هیچوقت این callbackها رو تولید نمی‌کرد (کد میراث مرده)!
        if data.startswith("pychoice_"):
            try:
                parts = data[9:].split("_")
                run_id = int(parts[0])
                choice_idx = int(parts[1])
                event_idx = int(parts[2])
                await pyramid_choice_handler(update, ctx, run_id, choice_idx, event_idx)
            except:
                pass
            return

        # ادمین - تخفیف
        if data == "admin_discount": await admin_discount_menu(update, ctx); return
        if data.startswith("discount_del_"):
            item_name = data[13:]
            await admin_discount_delete(update, ctx, item_name)
            return

        # کوییز
        if data.startswith("quiz_"):
            p = data.split("_")
            if len(p) >= 3:
                await quiz_answer_handler(update, ctx, p[1], p[2])
            return

        # ادمین - کاربران
        if data == "admin_panel": await cmd_admin(update, ctx); return
        # ==================== پنل ادمین (V181: تک‌دنیایی) ====================
        if data == "admin_root": await cmd_admin(update, ctx); return
        if data == "admin_mortal": await admin_mortal_panel(update, ctx); return
        # V181: پنل ادمین جاویدان حذف شد — پنل ادمین تک‌دنیایی است
        # V143: دفترچهٔ دستورات ادمین — صفر تا صد
        if data == "admin_commands_help": await admin_commands_help(update, ctx); return
        if data.startswith("admin_cmdcat_"):
            await admin_commands_cat(update, ctx, data[len("admin_cmdcat_"):]); return
        if data == "admin_users": await admin_users(update, ctx); return
        # V199: «📥 دریافت دیتابیس» — زیپِ دیتابیس‌ها برای فرعون اعظم
        if data == "admin_getdb":
            from handlers.admin_backup import send_db_backup
            try:
                await q.answer("🗄 در حال آماده‌سازی…")
            except Exception:
                pass
            await send_db_backup(ctx, update.effective_chat.id, manual=True)
            return
        if data == "admin_reset": await admin_reset(update, ctx); return
        if data == "admin_jail": await admin_jail(update, ctx); return
        if data.startswith("jail_"):
            await admin_jail_duration(update, ctx, int(data[5:])); return
        if data == "admin_unjail": await admin_unjail(update, ctx); return
        if data == "admin_freeze": await admin_freeze(update, ctx); return
        if data.startswith("freeze_"):
            await admin_freeze_duration(update, ctx, int(data[7:])); return
        if data == "admin_block": await admin_block_menu(update, ctx); return
        if data == "admin_block_on": await admin_block_on(update, ctx); return
        if data == "admin_block_off": await admin_block_off(update, ctx); return
        if data == "admin_hidden_profile": await admin_hidden_profile(update, ctx); return
        if data == "admin_make_sick": await admin_make_sick(update, ctx); return
        if data == "admin_heal_user": await admin_heal_user(update, ctx); return
        # V96: دکمه noop - پیام قفل
        if data == "noop":
            await q.answer("🔒 این قابلیت هنوز باز نشده! سطحت رو بالاتر ببر!", show_alert=True)
            return
        # V105: حیوانات - callbacks
        if data == "pets_menu": await cmd_pets_menu(update, ctx); return
        if data == "pet_feed_menu": await pet_feed_menu(update, ctx); return
        if data == "pet_feed_do": await pet_feed_do(update, ctx); return
        if data == "pet_mission_start": await pet_mission_start(update, ctx); return
        if data == "pet_mission_check": await pet_mission_check(update, ctx); return
        if data == "pet_release_confirm": await pet_release_confirm(update, ctx); return
        if data == "pet_release_do": await pet_release_do(update, ctx); return
        # V106: پیام‌های مناسب برای حیوان موجود
        if data == "pet_already_owned":
            await q.answer("✅ این حیوان رو الان داری!", show_alert=True); return
        if data == "pet_swap_blocked":
            await q.answer("❌ اول حیوان فعلی‌ت رو از منوی حیوانات ول کن!", show_alert=True); return
        # V106: کانال بات
        if data == "channel_join": await channel_join_callback(update, ctx); return
        if data == "channel_check": await channel_check_callback(update, ctx); return
        # V105: وصیت‌نامه - callbacks
        if data == "will_menu": await cmd_will_menu(update, ctx); return
        if data == "will_write": await will_write_start(update, ctx); return
        if data == "will_view_own": await will_view_own(update, ctx); return
        if data == "will_set_public": await will_set_public(update, ctx); return
        if data == "will_set_private": await will_set_private(update, ctx); return
        if data == "will_convert_private": await will_convert_private(update, ctx); return  # V195
        if data == "will_change_pwd": await will_change_pwd_start(update, ctx); return
        if data == "will_delete_confirm": await will_delete_confirm(update, ctx); return
        if data == "will_delete_do": await will_delete_do(update, ctx); return
        if data == "admin_xp": await admin_xp(update, ctx); return
        # V102: لیست کاربران حذف شد - حالا فقط با دستور متنی «لیست کاربران» در پیوی
        # V95: دستگاه‌ها
        if data.startswith("machine_upgrade_"):
            machine_type = data[16:]
            await machine_upgrade_callback(update, ctx, machine_type)
            return
        if data.startswith("machine_repair_"):
            machine_type = data[15:]
            await machine_repair_callback(update, ctx, machine_type)
            return
        # V96: خزانه فرعونی
        if data.startswith("treasury_add_") or data.startswith("treasury_take_"):
            from handlers.v95_features import treasury_callback
            await treasury_callback(update, ctx, data)
            return
        if data.startswith("admin_xp_"):
            action = data[9:]  # بعد از "admin_xp_"
            if action in ("add_100", "add_500", "add_1000", "sub_100", "sub_500", "sub_1000",
                          "level_up", "level_down", "set_level"):
                await admin_xp_action(update, ctx, action)
                return

        # ادمین - منابع
        if data == "admin_resources": await admin_resources(update, ctx); return
        if data == "admin_add_gold": await admin_add_gold_start(update, ctx); return
        if data == "admin_sub_gold": await admin_sub_gold_start(update, ctx); return
        if data == "admin_set_credit": await admin_set_credit_start(update, ctx); return
        if data == "admin_add_wheat": await admin_add_wheat_start(update, ctx); return
        if data == "admin_add_stone": await admin_add_stone_start(update, ctx); return
        if data == "admin_add_wood": await admin_add_wood_start(update, ctx); return
        if data.startswith("addgold_"):
            await admin_add_gold_amount(update, ctx, int(data[8:])); return
        if data.startswith("subgold_"):
            await admin_sub_gold_amount(update, ctx, int(data[8:])); return
        if data.startswith("setcredit_"):
            await admin_set_credit_amount(update, ctx, int(data[10:])); return
        if data.startswith("addwheat_"):
            await admin_add_wheat_amount(update, ctx, int(data[9:])); return
        if data.startswith("addstone_"):
            await admin_add_stone_amount(update, ctx, int(data[9:])); return
        if data.startswith("addwood_"):
            await admin_add_wood_amount(update, ctx, int(data[8:])); return

        # ادمین - بازی
        if data == "admin_game": await admin_game(update, ctx); return
        if data == "admin_flood": await admin_flood(update, ctx); return
        if data == "admin_festival": await admin_festival(update, ctx); return
        if data == "admin_apophis": await admin_apophis(update, ctx); return
        if data == "admin_wrath": await admin_wrath(update, ctx); return

        # ادمین - پیام همگانی
        if data == "admin_broadcast": await admin_broadcast_menu(update, ctx); return
        if data in ("broadcast_pm", "broadcast_group", "broadcast_both"):
            await broadcast_target_selected(update, ctx, data.split("_")[1]); return
        if data.startswith("broadcast_do_"):
            target = data[13:]
            await broadcast_do_send(update, ctx, target); return

        # ادمین - لیگ
        if data == "admin_league": await admin_league_menu(update, ctx); return
        if data == "league_create": await league_create_start(update, ctx); return
        if data == "league_list": await league_list_admin(update, ctx); return
        if data.startswith("league_type_"):
            parts = data.split("_", 3)
            if len(parts) >= 4:
                await league_type_selected(update, ctx, parts[2], parts[3])
            return
        if data.startswith("league_prize_"):
            parts = data.split("_", 4)
            if len(parts) >= 5:
                await league_prize_selected(update, ctx, parts[2], parts[3], parts[4])
            return
        if data.startswith("league_dur_"):
            rest = data[len("league_dur_"):]
            rest_split = rest.split("_")
            if len(rest_split) >= 4:
                duration = int(rest_split[0])
                ltype = rest_split[-2]
                prize = rest_split[-1]
                name = "_".join(rest_split[1:-2])
                await league_duration_selected(update, ctx, duration, name, ltype, prize)
            return
        if data.startswith("league_do_create_"):
            rest = data[len("league_do_create_"):]
            rest_split = rest.split("_")
            if len(rest_split) >= 4:
                duration = int(rest_split[-1])
                prize = rest_split[-2]
                ltype = rest_split[-3]
                name = "_".join(rest_split[:-3])
                await league_do_create(update, ctx, name, ltype, prize, duration)
            return
        if data.startswith("league_do_delete_"):
            try:
                league_id = int(data[18:])
                await league_do_delete_handler(update, ctx, league_id)
            except:
                pass
            return
        if data.startswith("league_delete_"):
            try:
                league_id = int(data[14:])
                await league_delete_handler(update, ctx, league_id)
            except:
                pass
            return

        # نمایش لیگ برای کاربران
        if data == "leagues_view": await leagues_view_handler(update, ctx); return
        # شرکت در لیگ
        if data.startswith("league_join_"):
            try:
                league_id = int(data[12:])
                await league_join_handler(update, ctx, league_id)
            except:
                pass
            return
        # بروزرسانی لیگ
        if data.startswith("league_update_"):
            try:
                league_id = int(data[14:])
                await league_update_handler(update, ctx, league_id)
            except:
                pass
            return

        # تغییر آیدی مخفی
        if data == "change_hidden_id": await change_hidden_id_handler(update, ctx); return
        if data == "do_change_hidden_id": await do_change_hidden_id_handler(update, ctx); return

        # ادمین - آمار
        if data == "admin_stats": await admin_stats(update, ctx); return
        if data == "admin_feedback": await admin_feedback_menu(update, ctx); return
        if data == "feedback_read": await feedback_read(update, ctx); return
        if data.startswith("feedback_review_"):
            fid = int(data.split("_")[-1]); await feedback_review(update, ctx, fid); return
        if data.startswith("feedback_close_"):
            fid = int(data.split("_")[-1]); await feedback_close(update, ctx, fid); return
        if data == "feedback_submit": await feedback_submit_handler(update, ctx); return

        # ==================== سیستم پزشکی V73 ====================
        if data == "med_menu": await medical_menu_callback(update, ctx); return
        if data == "med_certificate": await medical_certificate_callback(update, ctx); return
        if data == "med_my_diseases": await medical_my_diseases_callback(update, ctx); return
        if data == "med_find_doctor": await medical_find_doctor_callback(update, ctx); return
        if data == "med_do_search": await medical_do_search_callback(update, ctx); return
        if data == "med_top_doctors": await medical_top_doctors_callback(update, ctx); return
        if data == "med_insurance": await medical_insurance_callback(update, ctx); return
        if data == "med_buy_insurance": await medical_buy_insurance_callback(update, ctx); return
        if data == "med_my_clinic": await medical_my_clinic_callback(update, ctx); return
        if data == "med_upgrade_clinic": await medical_upgrade_clinic_callback(update, ctx); return
        if data == "med_achievements": await medical_achievements_callback(update, ctx); return
        if data == "med_rules": await medical_rules_callback(update, ctx); return
        # V75: داروخانه و ایمنی
        if data == "med_pharmacy": await medical_pharmacy_callback(update, ctx); return
        if data == "med_immunity": await medical_immunity_callback(update, ctx); return
        # ==================== ژنتیک V203 (فرمان مالک) ====================
        if data == "med_genetics": await genetics_panel_cb(update, ctx); return
        if data == "event_info": await event_info_cb(update, ctx); return
        if data == "event_claim": await event_claim_cb(update, ctx); return
        if data == "event_back": await event_back_cb(update, ctx); return
        if data == "event_refresh": await event_refresh_cb(update, ctx); return
        if data.startswith("buyq_"): await buy_custom_start(update, ctx, data[5:]); return
        # ═══ V219 (فرمان مالک) ═══
        if data == "lab219_menu": await lab219_menu_cb(update, ctx); return
        if data == "lab219_ronavisi": await lab219_ronavisi_cb(update, ctx); return
        if data == "lab219_tarjome_pick": await lab219_tarjome_pick_cb(update, ctx); return
        if data.startswith("lab219_tlev_"):
            _p = data[12:].split("_"); await lab219_tlev_cb(update, ctx, int(_p[0])); return
        if data.startswith("lab219_tgo_"):
            _p = data[11:].split("_"); await lab219_tgo_cb(update, ctx, int(_p[0]), int(_p[1])); return
        if data.startswith("lab219_clone_"):
            await lab219_clone_cb(update, ctx, int(data[13:])); return
        if data == "lawyer_menu": await lawyer_menu_cb(update, ctx); return
        if data == "lawyer_join": await lawyer_join_cb(update, ctx); return
        if data == "lawyer_cases": await lawyer_cases_cb(update, ctx); return
        if data.startswith("lawyer_case_"):
            await lawyer_case_cb(update, ctx, int(data[12:])); return
        if data.startswith("lawyer_fine_"):
            _p = data[12:].split("_"); await lawyer_fine_cb(update, ctx, int(_p[0]), _p[1], int(_p[2])); return
        if data.startswith("lawyer_close_"):
            await lawyer_close_cb(update, ctx, int(data[13:])); return
        if data.startswith("lawyer_escalate_"):
            await lawyer_escalate_cb(update, ctx, int(data[16:])); return
        if data == "lawyer_escalate_info": await lawyer_escalate_info_cb(update, ctx); return
        if data == "lawyer_my": await lawyer_my_cb(update, ctx); return
        if data == "lawyer_lb": await lawyer_lb_cb(update, ctx); return
        if data == "pyr219_menu": await pyramid_menu_cb(update, ctx); return
        if data == "pyr219_build": await pyramid_build_cb(update, ctx); return
        if data.startswith("pyr219_dep_"):
            await pyramid_move_cb(update, ctx, data[11:], "deposit"); return
        if data.startswith("pyr219_wd_"):
            await pyramid_move_cb(update, ctx, data[10:], "withdraw"); return
        if data == "prod219_menu": await productions_menu_cb(update, ctx); return
        if data == "prod219_collect": await productions_collect_cb(update, ctx); return
        if data == "prod219_sell_menu": await productions_sell_menu_cb(update, ctx); return
        if data.startswith("prod219_sell_"):
            _p = data[13:].split("_"); await productions_sell_cb(update, ctx, _p[0], int(_p[1])); return
        if data == "war219_menu": await warshop_menu_cb(update, ctx); return
        if data.startswith("war219_buy_"):
            await warshop_buy_cb(update, ctx, data[11:]); return
        if data == "etree219_menu": await etree_menu_cb(update, ctx); return
        if data.startswith("etree219_"):
            await etree_build_cb(update, ctx, data[9:]); return
        if data == "trip219_menu": await trip_menu_cb(update, ctx); return
        if data.startswith("trip219_group_"):
            await trip_create_cb(update, ctx, int(data[14:])); return
        if data == "trip219_solo": await trip_create_cb(update, ctx, 1); return
        if data == "trip219_start": await trip_start_cb(update, ctx); return
        if data == "gene_my": await gene_my_cb(update, ctx); return
        if data == "gene_info": await gene_info_cb(update, ctx); return
        if data in ("gene_info_m", "gene_info_f", "gene_info_r", "gene_info_p", "gene_info_s"):
            await gene_info_tab_cb(update, ctx, data.split("_")[-1]); return
        if data == "gene_back": await medical_menu_callback(update, ctx); return
        if data.startswith("gene_req_yes_") or data.startswith("gene_req_no_"):
            await gene_request_decide_cb(update, ctx); return
        if data.startswith("med_buy_medicine_"):
            try:
                medicine_key = data[17:]
                await medical_buy_medicine_callback(update, ctx, medicine_key)
            except:
                pass
            return
        if data.startswith("med_buy_cert_"):
            try:
                level = int(data[13:])
                await medical_buy_certificate(update, ctx, level)
            except:
                pass
            return
        if data.startswith("med_treat_free_"):
            try:
                treatment_id = int(data[15:])
                await medical_treat_free_callback(update, ctx, treatment_id)
            except:
                pass
            return
        if data.startswith("med_treat_paid_"):
            try:
                treatment_id = int(data[15:])
                await medical_treat_paid_callback(update, ctx, treatment_id)
            except:
                pass
            return
        if data.startswith("med_treat_ignore_"):
            try:
                treatment_id = int(data[17:])
                await medical_treat_ignore_callback(update, ctx, treatment_id)
            except:
                pass
            return
        # V79: درمان پولی جدید
        if data.startswith("med_setprice_"):
            try:
                parts = data[13:].split("_")
                treatment_id = int(parts[0])
                price = int(parts[1])
                await medical_set_price_callback(update, ctx, treatment_id, price)
            except:
                pass
            return
        if data.startswith("med_pay_"):
            try:
                treatment_id = int(data[8:])
                await medical_pay_callback(update, ctx, treatment_id)
            except:
                pass
            return
        if data.startswith("med_reject_pay_"):
            try:
                treatment_id = int(data[14:])
                await medical_reject_pay_callback(update, ctx, treatment_id)
            except:
                pass
            return
        # V80: مرحمت فرعونی - دکتر رایگان درمان می‌کنه
        if data.startswith("med_mercy_free_"):
            try:
                treatment_id = int(data[15:])
                await medical_mercy_free_callback(update, ctx, treatment_id)
            except:
                pass
            return
        if data.startswith("med_review_"):
            try:
                parts = data[11:].split("_")
                rating = int(parts[0])
                treatment_id = int(parts[1])
                await medical_review_callback(update, ctx, treatment_id, rating)
            except:
                pass
            return

        # ==================== V142: سایه‌های نیل ====================
        if data == "shadow_info": await shadow_info_callback(update, ctx); return
        if data == "shadow_panel": await shadow_panel_callback(update, ctx); return
        if data == "shadow_chat_menu": await shadow_chat_menu_callback(update, ctx); return
        if data == "shadow_send_message": await shadow_send_message_callback(update, ctx); return
        if data == "shadow_view_members": await shadow_view_members_callback(update, ctx); return
        if data == "shadow_attack": await shadow_attack_callback(update, ctx); return
        if data == "shadow_powers": await shadow_powers_callback(update, ctx); return
        if data.startswith("shadow_power_"):
            await shadow_power_callback(update, ctx, data[len("shadow_power_"):]); return
        if data.startswith("shadow_vote_"):
            try:
                await shadow_vote_do(update, ctx, int(data[len("shadow_vote_"):]))
            except ValueError:
                pass
            return
        if data == "shadow_vote": await shadow_vote_callback(update, ctx); return
        # ==================== V178: راهنمای پیشرفت دنیای فانی — فیکس «گزینه ناشناخته» ====================
        # (باگ موج ۲۷: دکمه «🧭 چگونه پیشرفت کنیم؟» در دنیای فانی callback_data=progress_guide
        #  می‌فرستد ولی روتر آن را نمی‌شناخت → «گزینه ناشناخته!»)
        if data == "progress_guide":
            from handlers.common import progress_guide
            await progress_guide(update, ctx); return
        # ==================== V181: موجودیت / شکار / لیدربورد / خون / اجبار ====================
        if data == "entity_race_menu": await entity_race_menu(update, ctx); return
        if data == "erace_info": await erace_info(update, ctx); return
        if data == "erace_choose_werewolf": await erace_choose(update, ctx, "werewolf"); return
        if data == "erace_choose_vampire": await erace_choose(update, ctx, "vampire"); return
        if data == "erace_choose_wizard": await erace_choose(update, ctx, "wizard"); return
        if data == "erace_choose_hunter": await erace_choose(update, ctx, "hunter"); return  # V193
        if data == "erace_confirm_werewolf": await erace_confirm(update, ctx, "werewolf"); return
        if data == "erace_confirm_vampire": await erace_confirm(update, ctx, "vampire"); return
        if data == "erace_confirm_wizard": await erace_confirm(update, ctx, "wizard"); return
        if data == "erace_confirm_hunter": await erace_confirm(update, ctx, "hunter"); return  # V193
        if data == "erace_traveler_teaser": await erace_traveler_teaser(update, ctx); return  # V193
        if data == "erace_shop": await erace_shop(update, ctx); return
        if data.startswith("erace_buy_"): await erace_buy(update, ctx, data[len("erace_buy_"):]); return
        if data in ("hunt_menu", "hunt_result"): await hunt_menu(update, ctx); return
        if data == "entity_evolution": await entity_evolution_menu(update, ctx); return
        if data == "entity_evolve_go": await entity_evolve(update, ctx); return
        if data == "entity_evo_lock":
            if update.callback_query:
                try:
                    await update.callback_query.answer(
                        "🧬 تکامل فقط برای سطح فانی ۴۵ به بالا رخ می‌دهد...\n"
                        "🩸 خونت هنوز نازک است — صعود کن! 🗿", show_alert=True)
                except Exception:
                    pass
            return
        if data == "mortal_lb": await mortal_lb_view(update, ctx); return
        # ==================== V155: تابوت + انبار خون (خون‌آشام) ====================
        if data == "esleep_menu":
            await esleep_menu(update, ctx); return
        if data.startswith("esleep_do_"):
            try:
                await esleep_do(update, ctx, int(data[len("esleep_do_"):]))
            except ValueError:
                pass
            return
        if data == "esleep_wake":
            await esleep_wake(update, ctx); return
        if data == "eblood_menu":
            await eblood_menu(update, ctx); return
        if data.startswith("eblood_sell_"):
            try:
                await eblood_sell(update, ctx, int(data[len("eblood_sell_"):]))
            except ValueError:
                pass
            return
        if data == "eblood_noble":
            await eblood_noble(update, ctx); return
        if data == "eblood_satiate":
            await eblood_satiate(update, ctx); return
        # ==================== V155: اجبار خون‌آشام (قدرت ذهنی) ====================
        if data.startswith("ecompel_"):
            parts = data.split("_")  # ecompel_{victim}_{kind}
            if len(parts) >= 3:
                try:
                    await compulsion_pick(update, ctx, int(parts[1]), parts[2])
                except ValueError:
                    pass
            return
        # ==================== پایان V146 ====================
        # V176 (فرمان مالک): باس‌ها به‌طور کامل حذف شدند
        # ==================== V152: باغ فرعون 🌱 ====================
        if data == "eg_menu":
            await garden_menu(update, ctx); return
        if data == "eg_plots":
            await plots_view(update, ctx); return
        if data.startswith("eg_plot_plant_"):
            try:
                await plant_menu(update, ctx, int(data[len("eg_plot_plant_"):]))
            except ValueError:
                pass
            return
        if data.startswith("eg_plant_do_"):
            parts = data.split("_")  # eg_plant_do_{idx}_{product}
            if len(parts) == 5:
                await plant_do(update, ctx, int(parts[3]), parts[4])
            return
        if data.startswith("eg_harvest_"):
            try:
                await harvest(update, ctx, int(data[len("eg_harvest_"):]))
            except ValueError:
                pass
            return
        if data == "eg_shop":
            await garden_shop(update, ctx); return
        if data.startswith("eg_shop_buy_"):
            await garden_shop_buy(update, ctx, data[len("eg_shop_buy_"):]); return
        if data == "eg_pond":
            await pond_view(update, ctx); return
        if data == "eg_pond_refill":
            await pond_refill(update, ctx); return
        if data == "eg_pond_up":
            await pond_upgrade(update, ctx); return
        if data == "eg_barn":
            await barn_view(update, ctx); return
        if data.startswith("eg_spray_"):
            try:
                await barn_spray(update, ctx, int(data[len("eg_spray_"):]))
            except ValueError:
                pass
            return
        if data == "eg_sell":
            await sell_view(update, ctx); return
        if data.startswith("eg_sellone_"):
            await sell_one(update, ctx, data[len("eg_sellone_"):]); return
        if data.startswith("eg_sellall_"):
            await sell_all(update, ctx, data[len("eg_sellall_"):]); return
        if data == "eg_guide":
            await garden_guide(update, ctx); return
        if data == "noop_eg":
            # V232 فیکس: قبلاً بدون answer برمی‌گشت → ساعت شنیِ بی‌پایان روی دکمهٔ «—»
            try:
                await q.answer("—")
            except Exception:
                pass
            return
        if data == "shadow_treasury": await shadow_treasury_callback(update, ctx); return
        # ==================== V150/V151 — آخر زمان فرعون 🗿 حذف کامل (فرمان مالک موج ۲۷) ====================
        # ==================== V149 موج چهارم ====================
        # V176 (فرمان مالک): بازار سیاه و جعبه‌های فصلی به‌طور کامل حذف شدند
        # V181: ادمین جاویدان/قدرت‌های سایه/لقب‌های جاویدان — کلاً حذف شدند
        if data == "shadow_treasury_gift": await shadow_treasury_gift(update, ctx); return
        if data == "shadow_fund_withdraw": await shadow_fund_withdraw(update, ctx); return
        if data == "shadow_surrender_confirm": await shadow_surrender_confirm(update, ctx); return
        if data == "shadow_surrender": await shadow_surrender_callback(update, ctx); return
        if data == "find_panel": await find_panel_callback(update, ctx); return
        if data == "find_confirm": await find_confirm_callback(update, ctx); return
        if data == "find_cancel": await find_cancel_callback(update, ctx); return
        # ---- ادمین ----
        if data.startswith("admin_shadow_intervene_"):
            try:
                await admin_shadow_intervene_do(update, ctx, int(data[len("admin_shadow_intervene_"):]))
            except ValueError:
                pass
            return
        if data == "admin_shadow_panel": await admin_shadow_panel(update, ctx); return
        if data == "admin_shadow_list": await admin_shadow_list(update, ctx); return
        if data == "admin_shadow_chats": await admin_shadow_chats(update, ctx); return
        if data == "admin_shadow_live": await admin_shadow_live(update, ctx); return
        if data == "admin_shadow_set_rewards": await admin_shadow_set_rewards(update, ctx); return
        if data == "admin_shadow_set_mult": await admin_shadow_set_mult(update, ctx); return
        if data == "admin_shadow_send_anon": await admin_shadow_send_anon(update, ctx); return
        if data == "admin_shadow_end_week_confirm": await admin_shadow_end_week_confirm(update, ctx); return
        if data == "admin_shadow_end_week": await admin_shadow_end_week(update, ctx); return
        if data == "admin_shadow_reset_confirm": await admin_shadow_reset_confirm(update, ctx); return
        if data == "admin_shadow_reset": await admin_shadow_reset(update, ctx); return
        if data == "admin_shadow_intervene": await admin_shadow_intervene(update, ctx); return

        await q.answer("گزینه ناشناخته!", show_alert=True)
    except Exception as e:
        # V138: «Query is too old» دیگر خطای واقعی نیست (در کلاس پایه هم پچ شده)
        # — به‌جای ERROR با traceback، یک هشدار تک‌خطی؛ لاگ تمیز می‌ماند
        if "Query is too old" in str(e) or "query id is invalid" in str(e):
            logger.warning(f"callback_router: stale query ignored ({e})")
            return
        if "Message is not modified" in str(e):
            return
        logger.error(f"callback_router error: {e}", exc_info=True)
        # V127-FIX: خطا برای کاربر هم نمایش داده می‌شه - دیگه «دکمه‌ی مرده» بی‌صدا نمی‌مونه
        try:
            await update.callback_query.answer(
                "❌ خطا در اجرای این دکمه!\n" + str(e)[:180], show_alert=True)
        except Exception:
            pass


# ==================== دستورات متنی ادمین ====================
async def admin_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """پردازش دستورات متنی ادمین"""
    if not is_admin(update.effective_user.id):
        return
    user = update.effective_user
    text = update.message.text or ""
    parts = text.split()
    if len(parts) < 2:
        return
    cmd = parts[0].lower().lstrip("/")
    try:
        if cmd == "reset" and len(parts) >= 2:
            tid = int(parts[1])
            db = await get_db()
            await db.execute("UPDATE users SET gold=100, dbn=200, wheat=50, stone=50, wood=0, credit=0, "
                             "wins=0, losses=0, pure_wins=0, political_rank=0, military_rank=0, "
                             "is_married=0, spouse_id=NULL, sword_count=1, shield_count=0, "
                             "shield_type=NULL, shield_until=NULL, "
                             "shield_destroy_type=NULL, shield_destroy_until=NULL, "
                             "shield_attack_type=NULL, shield_attack_until=NULL, "
                             "prestige=0 WHERE user_id = ?", (tid,))
            await db.execute("DELETE FROM buildings WHERE user_id = ?", (tid,))
            await db.execute("DELETE FROM pets WHERE user_id = ?", (tid,))
            await db.execute("DELETE FROM inventory WHERE user_id = ?", (tid,))
            await db.execute("DELETE FROM children WHERE parent_id = ?", (tid,))
            await db.commit()
            await update.message.reply_text(f"✅ کاربر <code>{tid}</code> ریست شد!", parse_mode="HTML")
            await db.close()

        elif cmd == "jail" and len(parts) >= 3:
            tid, hours = int(parts[1]), int(parts[2])
            until = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()
            db = await get_db()
            await db.execute("UPDATE users SET is_jailed=1, jail_until=? WHERE user_id=?", (until, tid))
            await db.commit()
            from utils.messages import JAIL_MSG
            try:
                await ctx.bot.send_message(tid, JAIL_MSG.format(hours=to_persian_num(hours)), parse_mode="HTML")
            except:
                pass
            await update.message.reply_text(f"⛓️ کاربر <code>{tid}</code> زندانی شد!", parse_mode="HTML")
            await db.close()

        elif cmd == "unjail" and len(parts) >= 2:
            tid = int(parts[1])
            db = await get_db()
            await db.execute("UPDATE users SET is_jailed=0, jail_until=NULL WHERE user_id=?", (tid,))
            await db.commit()
            await update.message.reply_text(f"🔓 کاربر <code>{tid}</code> آزاد شد!", parse_mode="HTML")
            await db.close()

        # V130: جهنم فرعون
        elif cmd == "hell" and len(parts) >= 2:
            from handlers.hell import admin_hell_send as _ahs
            await _ahs(update, ctx, parts)

        elif cmd == "unhell" and len(parts) >= 2:
            from handlers.hell import admin_unhell_send as _aus
            await _aus(update, ctx, parts)

        elif cmd == "freeze" and len(parts) >= 3:
            tid, hours = int(parts[1]), int(parts[2])
            until = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()
            db = await get_db()
            await db.execute("UPDATE users SET is_frozen=1, freeze_until=? WHERE user_id=?", (until, tid))
            await db.commit()
            from utils.messages import FROZEN_MSG
            try:
                await ctx.bot.send_message(tid, FROZEN_MSG.format(hours=to_persian_num(hours)), parse_mode="HTML")
            except:
                pass
            await update.message.reply_text(f"❄️ کاربر <code>{tid}</code> فریز شد!", parse_mode="HTML")
            await db.close()

        elif cmd == "delete" and len(parts) >= 2:
            tid = int(parts[1])
            db = await get_db()
            await db.execute("DELETE FROM users WHERE user_id = ?", (tid,))
            await db.execute("DELETE FROM buildings WHERE user_id = ?", (tid,))
            await db.execute("DELETE FROM pets WHERE user_id = ?", (tid,))
            await db.execute("DELETE FROM inventory WHERE user_id = ?", (tid,))
            await db.execute("DELETE FROM children WHERE parent_id = ?", (tid,))
            await db.commit()
            await update.message.reply_text(f"🗑️ کاربر <code>{tid}</code> حذف شد!", parse_mode="HTML")
            await db.close()

        elif cmd == "makeadmin" and len(parts) >= 2:
            tid = int(parts[1])
            db = await get_db()
            await db.execute("UPDATE users SET is_admin=1 WHERE user_id=?", (tid,))
            await db.commit()
            await update.message.reply_text(f"👑 کاربر <code>{tid}</code> ادمین شد!", parse_mode="HTML")
            await db.close()

        elif cmd == "hidden" and len(parts) >= 2:
            tid = int(parts[1])
            db = await get_db()
            async with db.execute("SELECT * FROM users WHERE user_id = ?", (tid,)) as cur:
                row = await cur.fetchone()
            if not row:
                await update.message.reply_text("❌ کاربر یافت نشد!")
                await db.close()  # V124-FIX: این مسیر زودهنگام کانکشن لیک می‌کرد!
                return
            cols = [d[0] for d in cur.description]
            u = dict(zip(cols, row))
            text = (f"📊 <b>پروفایل مخفی - <code>{u['user_id']}</code></b>\n\n"
                    f"👤 نام: {esc(u.get('first_name'))}\n🤫 آیدی مخفی: <code>{u.get('hidden_id')}</code>\n"
                    f"🪙 طلا: {u.get('gold', 0)}\n⭐ اعتبار: {u.get('credit', 0)}\n"
                    f"🏆 پیروزی خالص: {u.get('pure_wins', 0)}\n👑 ادمین: {'بله' if u.get('is_admin') else 'خیر'}\n"
                    f"⛓️ زندان: {'بله' if u.get('is_jailed') else 'خیر'}\n"
                    f"❄️ فریز: {'بله' if u.get('is_frozen') else 'خیر'}\n"
                    f"💍 متأهل: {'بله' if u.get('is_married') else 'خیر'}")
            await update.message.reply_text(text, parse_mode="HTML")
            await db.close()

        elif cmd == "addgold" and len(parts) >= 3:
            tid, amt = int(parts[1]), int(parts[2])
            db = await get_db()
            u = await get_user(db, tid)
            if u:
                # V124-FIX: سقف SQLite INT برای جلوگیری از OverflowError
                await update_user(db, tid, gold=min(9223372036854775807, u["gold"] + amt))
                await db.commit()
            await update.message.reply_text(f"💰 {to_persian_num(amt)} طلا به <code>{tid}</code> اضافه شد!", parse_mode="HTML")
            await db.close()

        elif cmd == "subgold" and len(parts) >= 3:
            tid, amt = int(parts[1]), int(parts[2])
            db = await get_db()
            u = await get_user(db, tid)
            if u:
                await update_user(db, tid, gold=max(0, u["gold"] - amt))
                await db.commit()
            await update.message.reply_text(f"💸 {to_persian_num(amt)} طلا کم شد از <code>{tid}</code>!", parse_mode="HTML")
            await db.close()

        elif cmd == "setcredit" and len(parts) >= 3:
            tid, amt = int(parts[1]), int(parts[2])
            db = await get_db()
            await update_user(db, tid, credit=amt)
            await db.commit()
            await update.message.reply_text(f"⭐ اعتبار <code>{tid}</code> = {to_persian_num(amt)}!", parse_mode="HTML")
            await db.close()

        elif cmd == "addwheat" and len(parts) >= 3:
            tid, amt = int(parts[1]), int(parts[2])
            db = await get_db()
            u = await get_user(db, tid)
            if u:
                await update_user(db, tid, wheat=min(9223372036854775807, u["wheat"] + amt))
                await db.commit()
            await update.message.reply_text(f"🌾 {to_persian_num(amt)} گندم به <code>{tid}</code>!", parse_mode="HTML")
            await db.close()

        elif cmd == "addstone" and len(parts) >= 3:
            tid, amt = int(parts[1]), int(parts[2])
            db = await get_db()
            u = await get_user(db, tid)
            if u:
                await update_user(db, tid, stone=min(9223372036854775807, u["stone"] + amt))
                await db.commit()
            await update.message.reply_text(f"🪨 {to_persian_num(amt)} سنگ به <code>{tid}</code>!", parse_mode="HTML")
            await db.close()

        elif cmd == "addwood" and len(parts) >= 3:
            tid, amt = int(parts[1]), int(parts[2])
            db = await get_db()
            u = await get_user(db, tid)
            if u:
                await update_user(db, tid, wood=min(9223372036854775807, u["wood"] + amt))
                await db.commit()
            await update.message.reply_text(f"🪵 {to_persian_num(amt)} چوب به <code>{tid}</code>!", parse_mode="HTML")
            await db.close()

        elif cmd == "gift" and len(parts) >= 6:
            tid = int(parts[1])
            g, c, w, s = int(parts[2]), int(parts[3]), int(parts[4]), int(parts[5])
            db = await get_db()
            u = await get_user(db, tid)
            if u:
                # V124-FIX: clamp ضد-Overflow برای هدیه چندمنبعی
                await update_user(db, tid,
                                  gold=min(9223372036854775807, u["gold"]+g),
                                  credit=min(9223372036854775807, u["credit"]+c),
                                  wheat=min(9223372036854775807, u["wheat"]+w),
                                  stone=min(9223372036854775807, u["stone"]+s))
                await db.commit()
            await update.message.reply_text(f"🎁 هدیه به <code>{tid}</code> داده شد!", parse_mode="HTML")
            await db.close()

        elif cmd == "tavarom":
            await cmd_tavarom(update, ctx)

        elif cmd == "inflation" and len(parts) >= 2:
            pct = int(parts[1])
            db = await get_db()
            await db.execute("UPDATE prices SET inflation = inflation + ?", (pct,))
            await db.commit()
            await update.message.reply_text(f"📈 تورم {to_persian_num(pct)}٪ اعمال شد!", parse_mode="HTML")
            await db.close()

        elif cmd == "seize" and len(parts) >= 4:
            from_id, to_id, amt = int(parts[1]), int(parts[2]), int(parts[3])
            db = await get_db()
            f = await get_user(db, from_id)
            t = await get_user(db, to_id)
            if f and t and f["gold"] >= amt:
                await update_user(db, from_id, gold=f["gold"] - amt)
                # V124-FIX: clamp دریافت‌کننده
                await update_user(db, to_id, gold=min(9223372036854775807, t["gold"] + amt))
                await db.commit()
                await update.message.reply_text(f"💰 {to_persian_num(amt)} طلا منتقل شد!", parse_mode="HTML")
                await db.close()  # V124-FIX: مسیر موفق close نداشت!
            else:
                await update.message.reply_text("❌ منابع کافی نیست!")
                await db.close()

        elif cmd == "forcebattle" and len(parts) >= 3:
            u1, u2 = int(parts[1]), int(parts[2])
            await update.message.reply_text(f"⚔️ نبرد اجباری بین <code>{u1}</code> و <code>{u2}</code>!", parse_mode="HTML")

        elif cmd == "epidemic":
            # /epidemic [name] [duration_hours]
            name = parts[1] if len(parts) >= 2 else None
            duration = int(parts[2]) if len(parts) >= 3 else 24
            await admin_start_epidemic(update, ctx, name, duration)

        elif cmd == "infect" and len(parts) >= 2:
            # /infect <user_id> [disease_id] - آلوده کردن کاربر به بیماری
            tid = int(parts[1])
            disease_id = int(parts[2]) if len(parts) >= 3 else None
            db = await get_db()
            from handlers.medical_db import infect_user, get_disease
            result = await infect_user(db, tid, disease_id)
            if result:
                disease = result["disease"]
                # ارسال پیام به کاربر
                from handlers.medical_db import get_disease_debuff_description
                from utils.messages import MEDICAL_SICK_MSG
                u_inf = await get_user(db, tid)
                name = u_inf.get("first_name") if u_inf else "رفیق"
                debuff_desc = get_disease_debuff_description(disease["debuff_type"], disease["debuff_value"])
                from utils.keyboards import medical_find_doctor_kb
                try:
                    await ctx.bot.send_message(
                        tid,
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
                await update.message.reply_text(
                    f"🦠 کاربر <code>{tid}</code> به بیماری «{disease['name']}» آلوده شد!",
                    parse_mode="HTML"
                )
            else:
                await update.message.reply_text("❌ آلوده کردن ناموفق بود!")
            await db.close()

    except Exception as e:
        await update.message.reply_text(f"❌ خطا: {e}")


async def message_router(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """مسیریاب پیام‌های بدون دستور"""
    try:
        user = update.effective_user
        chat = update.effective_chat
        # V142: هیچ پیامی از بات‌ها پردازش نمی‌شود (به‌خصوص خودِ بات و بات‌های دیگر و
        # پیام‌های ناشناس ادمینِ گروه = GroupAnonymousBot) — ریشه‌کنی قطعی «به خودش جواب میده»
        if user is None or getattr(user, "is_bot", False):
            return
        logger.debug(f"MSG: user={user.id} text={((update.message.text or '') if update.message else '')[:50]}")  # V144: info→debug
        if chat.type in ("group", "supergroup"):
            await register_group_db(chat.id, chat.title)
            # V154: فعالیت کاربر → کول‌داون تطبیقی گاز گرفتن (۶ تا ۱۰ دقیقه)
            try:
                from handlers.entity_bite import note_activity
                note_activity(user.id)
            except Exception:
                pass
        db = await get_db()
        # V144: کش ensure — برای کاربرانِ شناخته‌شده فقط یک SELECT (قبلاً در «هر»
        # پیام: get_user + ۴×INSERT OR IGNORE buildings + get_user + کامیت)
        if user.id in _ensured_users:
            u = await get_user(db, user.id)
        else:
            u = await ensure_user(db, user.id, user.username, user.first_name)
            _ensured_users.add(user.id)
            if len(_ensured_users) > 50000:  # ضد نشت حافظه در مقیاس ۱۰۰ هزار کاربر
                _ensured_users.clear()
                _ensured_users.add(user.id)
        await touch_user(db, user.id)  # V144: خودش ضداسپمِ ۶۰ ثانیه‌ای شد
        # V205: مسیریابِ متن — «رویداد» + خریدِ تعدادِ دلخواه
        _raw = (update.message.text or "").strip() if update.message else ""
        if _raw:
            try:
                from handlers.events import maybe_handle_event_word
                if await maybe_handle_event_word(update, ctx, _raw):
                    await db.close()
                    return
            except Exception as _ev_e:
                logger.debug(f"event word skip: {_ev_e}")
            try:
                from handlers.shop import maybe_pending_buy
                if await maybe_pending_buy(update, ctx, db, _raw):
                    await db.close()
                    return
            except Exception as _pb_e:
                logger.debug(f"pending buy skip: {_pb_e}")
        # V146: امتیازهای ساعتی لیدربورد — ضد CPU (فقط وقتی کلید ساعت عوض شد کوئری می‌زند)
        try:
            await activity_hour_tick(db, user.id)                  # ۲ امتیاز/ساعت فعالیت (V181 تک‌دنیایی)
        except Exception as _score_e:
            logger.debug(f"leaderboard score skip: {_score_e}")
        # V146: بایند خودکار گروه اصلی — اولین پیام گروهیِ ادمین (یک بار)
        if (chat.type in ("group", "supergroup") and user.id == ADMIN_ID
                and not get_main_group_id() and not getattr(_cfg, "MAIN_GROUP_ID", None)):
            try:
                await bind_main_group(chat.id)
                try:
                    await ctx.bot.send_message(
                        ADMIN_ID, "🌍 <b>گروه اصلی فرعون ثبت شد!</b>\n🏛 امپراتوری فراعنه این‌جا زنده است — امتیاز فعالیت همه در همین‌جا جمع می‌شود. 🗿",
                        parse_mode="HTML")
                except Exception:
                    pass
            except Exception:
                pass
        await db.close()
        # اگر کاربر مسدود است
        if user.id != ADMIN_ID and u and is_blocked(u):
            from utils.messages import BLOCKED_RESPONSE
            await update.message.reply_text(BLOCKED_RESPONSE, parse_mode="HTML")
            return
        # V91: دریافت متن پیام
        user_msg_lower = ((update.message.text or "") if update.message else "").strip().lower()
        # ==================== V214: شعر در انتظار ====================
        if user.id in POEM_WAIT and update.effective_chat.type == "private":
            if not user_msg_lower.startswith("/"):
                _poem_done = await handle_poem_input(update, ctx)
                if _poem_done:
                    return
        # V187 (فرمان مالک): دریافت مبلغ درخواستِ بیت‌المال
        try:
            from handlers.beyt import BEYT_OPS, beyt_request_text
            if user.id in BEYT_OPS:
                if await beyt_request_text(update, ctx):
                    return
        except Exception as _beyt_t:
            logger.warning(f"beyt input error: {_beyt_t}")
        # V176 (فرمان مالک): دریافت اتهام/لایحهٔ دادگاه حذف شد
        # V155: جملهٔ «سخن بگو» اجبار
        if user.id in COMPULSION_STATE:
            try:
                if await compulsion_sentence_received(update, ctx):
                    return
            except Exception as _ec_c:
                logger.warning(f"compulsion sentence error: {_ec_c}")
        # V180: خانهٔ فرعونی — دعوت مهمانی «تشریف به خانه کد» + ورودی‌های اسم/زمین
        try:
            from handlers.house import house_text
            if await house_text(update, ctx):
                return
        except Exception as _house_t:
            logger.warning(f"house_text error: {_house_t}")
        # V102: دستور متنی «لیست کاربران» - فقط ادمین، فقط پیوی
        if user_msg_lower == "لیست کاربران":
            await cmd_users_list_text(update, ctx)
            return
        # V130: جهنم فرعون - لیست و گزارش
        if user_msg_lower == "جهنمیان":
            await cmd_hellmates(update, ctx)
            return
        if user_msg_lower == "گزارش جهنمی":
            await hell_report(update, ctx)
            return
        # V95: دستورات فارسی
        if user_msg_lower == "غارتگری":
            await cmd_gharatgari(update, ctx)
            return
        if user_msg_lower in ("دستگاه فرعونی", "دستگاه طلا", "دستگاه_فرعونی", "دستگاه_طلا"):
            await cmd_gold_machine(update, ctx)
            return
        if user_msg_lower in ("دستگاه گندمی", "دستگاه_گندمی"):
            await cmd_wheat_machine(update, ctx)
            return
        if user_msg_lower in ("دستگاه سنگی", "دستگاه_سنگی"):
            await cmd_stone_machine(update, ctx)
            return
        if user_msg_lower in ("دستگاه چوبی", "دستگاه_چوبی"):
            await cmd_wood_machine(update, ctx)
            return
        if user_msg_lower in ("خزانه فرعونی", "خزانه", "خزانه_فرعونی"):
            await cmd_treasury(update, ctx)
            return
        if user_msg_lower == "قرابت":
            await cmd_conjugal(update, ctx)
            return
        if user_msg_lower in ("برکت رع", "برکت", "برکت_رع"):
            await cmd_blessing(update, ctx)
            return
        if user_msg_lower in ("بازار فرعونی", "بازار", "بازار_فرعونی"):
            await cmd_market(update, ctx)
            return
        if user_msg_lower in ("معبد", "معبد ایزیس", "معبد_ایزیس"):
            await cmd_temple(update, ctx)
            return
        # V97: دستورات فارسی جدید
        if user_msg_lower == "تجارت":
            await cmd_merchant(update, ctx); return
        if user_msg_lower in ("ساخت پیشرفته", "ساخت_پیشرفته", "عقرب فرعونی", "عقرب_فرعونی", "عقرب"):
            await cmd_scorpion(update, ctx); return
        if user_msg_lower == "ناوبر":
            await cmd_navigator(update, ctx); return
        if user_msg_lower == "گنج":
            await cmd_treasure_hunter(update, ctx); return
        if user_msg_lower == "حفار":
            await cmd_pyramid_digger(update, ctx); return
        if user_msg_lower == "دیپلمات":
            await cmd_diplomat(update, ctx); return
        if user_msg_lower == "شورا":
            await cmd_pharaoh_council(update, ctx); return
        if user_msg_lower in ("برکت الهی", "برکت_الهی"):
            await cmd_divine_blessing(update, ctx); return
        # ==================== V181: دستورات متنی سیستم‌های پورت‌شده ====================
        if user_msg_lower == "شکار انفرادی":
            # V146: نسخهٔ متنی — هستهٔ دکمه با q=None خودش پیام می‌دهد (_ans)
            await hunt_menu(update, ctx)
            return
        # ==================== V214: فرزندان + واریز ====================
        if user_msg_lower == "فرزندان" and update.effective_chat.type == "private":
            from handlers.children import children_panel
            await children_panel(update, ctx)
            return
        _dep = re.match(r"^واریز\s+(?:(\d+)\s+)?(طلا|گندم|سنگ|چوب)\s+به\s+(\d{8})$", user_msg_lower)
        if _dep and update.effective_chat.type == "private":
            from handlers.children import child_deposit_cmd
            await child_deposit_cmd(update, ctx, _dep.group(2), _dep.group(3),
                                    int(_dep.group(1)) if _dep.group(1) else None)
            return
        # ---- V154: گاز گرفتن خون‌آشام/گرگینه (ریپلای در گروه — فرمان مالک) ----
        if user_msg_lower in ("گاز گرفتن", "گاز گرفتن!"):
            from handlers.entity_bite import entity_bite_cmd, bite_help
            rtm = update.message.reply_to_message if update.message else None
            if rtm and rtm.from_user and not rtm.from_user.is_bot:
                await entity_bite_cmd(update, ctx, rtm.from_user.id); return
            await bite_help(update, ctx); return
        # ---- V193: شکارِ شکارچی — ریپلای روی هدف (فرمان مالک) ----
        if user_msg_lower in ("شکار شکارچی", "شکار شکارچی!"):
            from handlers.entity_hunter import cmd_hunter_hunt, hunter_hunt_help
            rtm = update.message.reply_to_message if update.message else None
            if rtm and rtm.from_user and not rtm.from_user.is_bot:
                await cmd_hunter_hunt(update, ctx, rtm.from_user.id); return
            await hunter_hunt_help(update, ctx); return
        # ---- V193: تیزرِ مسافر (متنی) ----
        if user_msg_lower in ("مسافر", "مسافران"):
            await erace_traveler_teaser(update, ctx); return
        # ---- V195: فرعون‌نشنال + خبررسانیِ ادمین + گیفت‌کد ----
        if user_msg_lower in ("فرعون‌نشنال", "فرعون نشنال", "اخبار فرعون", "اخبار", "خبرها"):
            from handlers.news_gifts import cmd_national
            await cmd_national(update, ctx); return
        if user_msg_lower.startswith("خبر فرعون"):
            from handlers.news_gifts import news_add
            await news_add(update, ctx, user_msg_lower); return
        if user_msg_lower.startswith("کدساز فرعون"):
            from handlers.news_gifts import gift_create
            await gift_create(update, ctx, user_msg_lower); return
        if user_msg_lower.startswith("کد فرعون"):
            from handlers.news_gifts import gift_redeem
            await gift_redeem(update, ctx, user_msg_lower); return
        # ---- V155: اجبار خون‌آشام — ریپلای روی کاربر (پیشنهاد 18، قدرت ذهنی) ----
        if user_msg_lower in ("اجبار", "اجبار!"):
            rtm = update.message.reply_to_message if update.message else None
            if rtm and rtm.from_user and not rtm.from_user.is_bot:
                await entity_compel_cmd(update, ctx, rtm.from_user.id); return
            await compulsion_help(update, ctx); return
        # ---- V176: جادوگر — ریپلای روی کاربر + «جادو» ----
        if user_msg_lower in ("جادو", "جادو!"):
            await wizard_spell_entry(update, ctx); return
        if user_msg_lower == "وضعیت جادو":
            await wizard_status_cmd(update, ctx); return
        if user_msg_lower == "تکامل موجودیت":
            await cmd_entity_evolution_text(update, ctx); return
        if user_msg_lower in ("موجودیت", "موجودیت‌ها", "موجودیت ها"):
            await entity_race_menu(update, ctx); return
        if user_msg_lower in ("باغ", "باغ فرعون"):
            await cmd_garden_text(update, ctx); return
        if user_msg_lower in ("لیدربورد فانی", "لیدربورد", "لیدربورد امپراطوری"):
            await mortal_lb_view(update, ctx); return
        # ---- V176: چگونه پیشرفت کنیم؟ ----
        if user_msg_lower in ("چگونه پیشرفت کنیم", "چگونه پیشرفت کنیم؟"):
            from handlers.common import progress_guide
            await progress_guide(update, ctx)
            return
        # بایند دستی گروه اصلی: ادمین در گروه بنویسد «گروه اصلی»
        if user_msg_lower == "گروه اصلی" and user.id == ADMIN_ID and chat.type in ("group", "supergroup"):
            await bind_main_group(chat.id)
            await update.message.reply_text("🌍 این گروه به‌عنوان گروه اصلی فرعون ثبت شد.", parse_mode="HTML")
            return
        # V105: دستورات حیوانات و وصیت‌نامه
        if user_msg_lower in ("حیوانات", "حیوان", "پت"):
            await cmd_pets_menu(update, ctx); return
        # V117: دستور متنی فرشته‌ها
        if user_msg_lower in ("فرشته", "فرشته‌ها", "فرشته ها"):
            await cmd_angels_menu(update, ctx); return
        if user_msg_lower in ("وصیت نامه فرعونی", "وصیت_نامه_فرعونی", "وصیت نامه", "وصیت"):
            await cmd_will_menu(update, ctx); return
        if user_msg_lower in ("وصیت من", "وصیت منم"):
            await cmd_will_menu(update, ctx); return
        if user_msg_lower in ("ویرایش وصیت", "ویرایش وصیت نامه"):
            # این دستور فقط در صورتی کار می‌کنه که کاربر وصیت داشته باشه
            await cmd_will_menu(update, ctx); return
        if user_msg_lower in ("حذف وصیت", "حذف وصیت نامه"):
            await cmd_will_menu(update, ctx); return
        if user_msg_lower in ("تغییر رمز وصیت", "تغییر رمز"):
            await cmd_will_menu(update, ctx); return
        # V105: «وصیت فرعون» با ریپلای برای دیدن وصیت دیگران
        if user_msg_lower in ("وصیت فرعون", "وصیت_فرعون") and update.message and update.message.reply_to_message:
            await will_view_other_command(update, ctx); return
        # V91: دستور تاریخ و ساعت
        if user_msg_lower in ("تاریخ", "ساعت", "تاریخ و ساعت", "time", "date", "clock", "چند شد", "ساعت چند شد"):
            from datetime import datetime as _dt, timezone as _tz, timedelta as _td
            # ایران (UTC+3:30)
            iran_tz = _tz(_td(hours=3, minutes=30))
            now_iran = _dt.now(_tz.utc).astimezone(iran_tz)
            # V93: الگوریتم دقیق شمسی
            def gregorian_to_jalali(gy, gm, gd):
                g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
                if gm > 2:
                    gy2 = gy
                    gm2 = gm - 3
                else:
                    gy2 = gy - 1
                    gm2 = gm + 9
                days = 365 * gy2 + gy2 // 4 - gy2 // 100 + gy2 // 400 + g_d_m[gm2] + gd - 1
                jy = days - 120062
                jp = jy // 33
                jr = jy % 33
                if jr < 0:
                    jr += 33
                    jp -= 1
                jy = jp * 33 + jr
                if jr < 3:
                    jp = jr
                    jr = 3
                else:
                    jp = 0
                    jr = jr - 3 + 1
                # محاسبه ماه و روز
                if jy % 33 == 0 or (jy % 33 != 0 and jy % 4 == 3):
                    sal = 366
                else:
                    sal = 365
                # استفاده از روش ساده‌تر
                jy2 = days - 1948320  # 621 March 22 (1 Farvardin 1)
                jp_cycles = jy2 // 12053
                jy3 = jy2 % 12053
                jy = jp_cycles * 33 + jy3 // 365
                # روش جایگزین ساده‌تر
                # الگوریتم UCD
                gy3 = gy - 1600
                gm3 = gm - 1
                gd3 = gd - 1
                g_day_no = 365 * gy3 + (gy3 + 3) // 4 - (gy3 + 99) // 100 + (gy3 + 399) // 400
                for i in range(gm3):
                    g_day_no += [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][i]
                if gm3 > 1 and ((gy % 4 == 0 and gy % 100 != 0) or (gy % 400 == 0)):
                    g_day_no += 1
                g_day_no += gd3
                j_day_no = g_day_no - 79
                j_np = j_day_no // 12053
                j_day_no %= 12053
                jy = 979 + 33 * j_np + 4 * (j_day_no // 1461)
                j_day_no %= 1461
                if j_day_no >= 366:
                    jy += (j_day_no - 1) // 365
                    j_day_no = (j_day_no - 1) % 365
                jm = 0
                while j_day_no >= [31, 31, 31, 31, 31, 31, 30, 30, 30, 30, 30, 29][jm]:
                    j_day_no -= [31, 31, 31, 31, 31, 31, 30, 30, 30, 30, 30, 29][jm]
                    jm += 1
                jd = j_day_no + 1
                return jy, jm + 1, jd
            # V93: الگوریتم دقیق قمری (Kuwaiti)
            def gregorian_to_hijri(gy, gm, gd):
                if gy < 1700:
                    jd = int((11 * gy + 3) // 4) + 354 * gy + 30 * (gm - 1) + gd + 1948439 - 1
                    # روش ساده‌تر
                    jd = (1461 * (gy + 4800 + (gm - 14) // 12)) // 4 + (367 * (gm - 2 - 12 * ((gm - 14) // 12))) // 12 - (3 * ((gy + 4900 + (gm - 14) // 12) // 100)) // 4 + gd - 32075
                    l = jd - 1948440 + 10632
                    n = (l - 1) // 10631
                    l = l - 10631 * n + 354
                    j = (10985 - l) // 5316 * (50 * l) // 17719 + l // 5670 * (43 * l) // 15238
                    l = l - (30 - j) // 15 * (17719 * j) // 50 - j // 16 * (15238 * j) // 43 + 29
                    hm = (24 * l) // 709
                    hd = l - (709 * hm) // 24
                    hy = 30 * n + j - 30
                    return hy, hm, hd
                else:
                    # برای سال‌های بزرگ‌تر
                    jd = (1461 * (gy + 4800 + (gm - 14) // 12)) // 4 + (367 * (gm - 2 - 12 * ((gm - 14) // 12))) // 12 - (3 * ((gy + 4900 + (gm - 14) // 12) // 100)) // 4 + gd - 32075
                    l = jd - 1948440 + 10632
                    n = (l - 1) // 10631
                    l = l - 10631 * n + 354
                    j = (10985 - l) // 5316 * (50 * l) // 17719 + l // 5670 * (43 * l) // 15238
                    l = l - (30 - j) // 15 * (17719 * j) // 50 - j // 16 * (15238 * j) // 43 + 29
                    hm = (24 * l) // 709
                    hd = l - (709 * hm) // 24
                    hy = 30 * n + j - 30
                    return hy, hm, hd
            jy, jm, jd = gregorian_to_jalali(now_iran.year, now_iran.month, now_iran.day)
            hy, hm, hd = gregorian_to_hijri(now_iran.year, now_iran.month, now_iran.day)
            # نام روزهای هفته
            week_days_fa = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه", "شنبه", "یک‌شنبه"]
            week_day_fa = week_days_fa[now_iran.weekday()]
            months_fa = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
                        "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]
            month_fa = months_fa[jm - 1] if 0 < jm <= 12 else ""
            months_ar = ["محرم", "صفر", "ربیع‌الاول", "ربیع‌الثانی", "جمادی‌الاول", "جمادی‌الثانی",
                        "رجب", "شعبان", "رمضان", "شوال", "ذی‌القعده", "ذی‌الحجه"]
            month_ar = months_ar[hm - 1] if 0 < hm <= 12 else ""
            # نام روز میلادی
            week_days_en = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
            week_day_en = week_days_en[now_iran.weekday()]
            time_str = now_iran.strftime("%H:%M:%S")
            text = (
                f"📅 <b>تاریخ و ساعت</b> 📅\n\n"
                f"🕐 <b>ساعت:</b> <code>{to_persian_num(time_str)}</code>\n\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"☀ <b>شمسی (هجری خورشیدی):</b>\n"
                f"   📅 {to_persian_num(jy)}/{to_persian_num(jm)}/{to_persian_num(jd)}\n"
                f"   📆 {week_day_fa}، {to_persian_num(jd)} {month_fa} {to_persian_num(jy)}\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🌙 <b>قمری (هجری قمری):</b>\n"
                f"   📅 {to_persian_num(hy)}/{to_persian_num(hm)}/{to_persian_num(hd)}\n"
                f"   📆 {to_persian_num(hd)} {month_ar} {to_persian_num(hy)}\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🌍 <b>میلادی:</b>\n"
                f"   📅 {to_persian_num(now_iran.year)}/{to_persian_num(now_iran.month)}/{to_persian_num(now_iran.day)}\n"
                f"   📆 {week_day_en}\n"
                f"━━━━━━━━━━━━━━━━━━━━━━"
            )
            try:
                await update.message.reply_text(text, parse_mode="HTML")
            except:
                pass
            return
        # V142: «پروفایل فرعون» با ریپلای — پروفایل کاربرِ ریپلای‌شده (یا خود فرستنده)
        if user_msg_lower in ("پروفایل فرعون", "پروفایل_فرعون", "پروفایل  فرعون"):
            await cmd_profile(update, ctx)
            return
        # بررسی شعار (فقط در گروه)
        slogan_handled = await check_slogan_message(update, ctx)
        if slogan_handled:
            return
        # V142: جشن پیروزی سایه‌ها — در مدت جشن هر پیام گروه +۳۵۰۰ طلا
        if chat.type in ("group", "supergroup") and update.message and (update.message.text or update.message.caption or update.message.sticker):
            try:
                from handlers.shadows import celebration_gold_for_message
                _gdb = await get_db()
                await celebration_gold_for_message(_gdb, user.id)
                await _gdb.close()
            except Exception as _ce:
                logger.debug(f"celebration gold skip: {_ce}")
        # بررسی ADMIN_OPS برای همه کاربران (کلن برای همه، ادمین برای ادمین)
        op = ADMIN_OPS.get(user.id)
        if op:
            # بررسی timeout - اگه 5 دقیقه از آخرین فعالیت گذشته، پاک کن
            op_time = op.get("time")
            if op_time:
                try:
                    elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(op_time)).total_seconds()
                    if elapsed > 300:  # 5 دقیقه
                        ADMIN_OPS.pop(user.id, None)
                        op = None
                except:
                    pass
        if op:
            # به‌روزرسانی زمان آخرین فعالیت
            op["time"] = datetime.now(timezone.utc).isoformat()
            action = op.get("action")
            # V136: الزام ریپلای روی پیام سوال — درخواست صاحب ربات:
            # هر عملیاتی که نیاز به جواب دارد باید «روی پیام بات ریپلای» بشود (پیوی و گروه)
            prompt_msg_id = op.get("prompt_msg_id")
            if prompt_msg_id and update.message:
                rtm = update.message.reply_to_message
                if not (rtm and rtm.message_id == prompt_msg_id):
                    _warn = await update.message.reply_text(
                        "📝 لطفاً «روی پیام سوال بات ریپلای کن» و جوابت را همان‌جا بنویس 😌",
                        parse_mode="HTML")
                    # V138: ضد اسپم — یادآور خودش پاک می‌شود؛
                    # V139: فقط ۵ ثانیه (قبلاً ۱۰ ثانیه)؛
                    # راهنمای اصلی از الان داخل خودِ پیام سوال بات هست (ask_for_input)
                    async def _del_warn(_m=_warn):
                        try:
                            await asyncio.sleep(5)
                            await _m.delete()
                        except Exception:
                            pass
                    asyncio.create_task(_del_warn())
                    return
            # V136: ورودی‌های متنی حکومت در قبیله
            if action and (action.startswith("gov_") or action.startswith("pharaoh_")):
                handled = await gov_input_received(update, ctx, op)
                if handled:
                    return
            # V142: ورودی‌های متنی سایه‌های نیل (پیام مخفی / پیام ناشناس ادمین / ضریب پاداش)
            if action and action.startswith("shadow_"):
                handled = await shadow_input_received(update, ctx, op)
                if handled:
                    return
            # نظر دهی - برای همه
            if action == "feedback_submit":
                user = update.effective_user
                text = update.message.text or ""
                if text.strip():
                    db = await get_db()
                    await db.execute(
                        "INSERT INTO feedback (user_id, username, first_name, message, created_at) VALUES (?, ?, ?, ?, ?)",
                        (user.id, user.username, user.first_name, text[:1000], datetime.now(timezone.utc).isoformat())
                    )
                    await db.commit()
                    await db.close()
                    # پیام به ادمین
                    try:
                        await ctx.bot.send_message(ADMIN_ID,
                            f"📝 <b>نظر جدید!</b>\n👤 {user.first_name} (<code>{user.id}</code>)\n💬 {text[:500]}",
                            parse_mode="HTML")
                    except:
                        pass
                    await update.message.reply_text("✅ نظر شما ثبت شد! فرعون به زودی بررسی خواهد کرد.", parse_mode="HTML")
                ADMIN_OPS.pop(user.id, None)
                return
            # بانک - سپرده‌گذاری (مقدار طلا)
            if action == "bank_deposit":
                handled = await bank_deposit_amount_received(update, ctx)
                if handled:
                    return
            # بانک - برداشت (شناسه سپرده)
            if action == "bank_withdraw":
                handled = await bank_withdraw_received(update, ctx)
                if handled:
                    return
            # صرافی - مقدار تبدیل
            if action == "exchange":
                handled = await exchange_amount_received(update, ctx)
                if handled:
                    return
            # V124: مسیر چیستان قدیمی اهرام حذف شد (بخشی از هندلرهای legacy مرده)
            # V105: وصیت‌نامه - دریافت متن، رمز و...
            if action in ("will_content", "will_visibility", "will_password",
                          "will_view_own_pwd", "will_view_other_pwd",
                          "will_change_pwd_old", "will_change_pwd_new"):
                # ترتیب مهم: اول will_password چون may overlap با will_view_own_pwd
                if action == "will_content":
                    handled = await will_content_received(update, ctx)
                elif action == "will_password":
                    handled = await will_password_received(update, ctx)
                elif action == "will_view_own_pwd":
                    handled = await will_view_own_pwd_received(update, ctx)
                elif action == "will_view_other_pwd":
                    handled = await will_view_other_pwd_received(update, ctx)
                elif action == "will_change_pwd_old":
                    handled = await will_change_pwd_old_received(update, ctx)
                elif action == "will_change_pwd_new":
                    handled = await will_change_pwd_new_received(update, ctx)
                else:
                    handled = False
                if handled:
                    return
            # V126: قبیله - دریافت نام/تگ/لوگو برای ساخت قبیله (برای همه کاربران)
            if action in ("clan_create_name", "clan_create_tag", "clan_create_logo"):
                if action == "clan_create_name":
                    handled = await clan_create_name_received(update, ctx)
                elif action == "clan_create_tag":
                    handled = await clan_create_tag_received(update, ctx)
                else:
                    handled = await clan_create_logo_received(update, ctx)
                if handled:
                    return
            # تخفیف ادمین - حذف شد، حالا با /discount کار می‌کنه
            if is_admin(user.id):
                handled = await handle_admin_input(update, ctx)
                if handled:
                    return
    except Exception as e:
        logger.error(f"message_router error: {e}", exc_info=True)
        # V127-FIX: نمایش خطا به کاربر - دیگه پیام‌های بی‌پاسخ بی‌صدا نمی‌مونن
        try:
            if update.message:
                await update.message.reply_text(
                    "❌ خطا در پردازش پیام!\n" + esc(str(e))[:180])
        except Exception:
            pass


# ==================== V106: کانال بات ====================

async def channel_join_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دکمه کانال بات - نمایش لینک و دکمه بررسی جوین"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        db = await get_db()
        # بررسی اینکه آیا قبلاً جایزه گرفته
        async with db.execute("SELECT reward_given FROM channel_joins WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
        await db.close()
        already_rewarded = row and row["reward_given"]
        from config import CHANNEL_URL
        from utils.helpers import to_persian_num
        from utils.keyboards import IKB, COLOR_GREEN, COLOR_BLUE
        if already_rewarded:
            text = (
                "📢 <b>کانال بات</b>\n\n"
                f"🔗 لینک کانال: {CHANNEL_URL}\n\n"
                "✅ شما قبلاً جایزه جوین رو گرفته‌اید!\n"
                "💡 می‌تونی برای اخبار و آپدیت‌های بات عضو بمونی."
            )
            kb = KB([
                [IKB("🔗 ورود به کانال", url=CHANNEL_URL)],
                [IKB("🔙 برگشت", "main_menu", COLOR_BLUE)],
            ])
        else:
            text = (
                "📢 <b>کانال بات</b>\n\n"
                f"🔗 لینک کانال: {CHANNEL_URL}\n\n"
                "🎁 <b>جوین اولین بار:</b>\n"
                f"💰 {to_persian_num(5000)} طلا\n"
                f"🌾 {to_persian_num(10000)} گندم\n\n"
                "👇 روی «ورود به کانال» بزن، جوین شو، بعد «بررسی جوین» رو بزن!"
            )
            kb = KB([
                [IKB("🔗 ورود به کانال", url=CHANNEL_URL)],
                [IKB("✅ بررسی جوین", "channel_check", COLOR_GREEN)],
                [IKB("🔙 برگشت", "main_menu", COLOR_BLUE)],
            ])
        try:
            await q.edit_message_text(text, reply_markup=kb, parse_mode="HTML")
        except:
            await q.message.reply_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception as e:
        logger.error(f"channel_join_callback error: {e}", exc_info=True)


async def channel_check_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """بررسی جوین کاربر به کانال - V108: مقاوم‌تر با fallback"""
    q = update.callback_query
    try:
        user_id = q.from_user.id
        from config import CHANNEL_ID, CHANNEL_USERNAME, CHANNEL_JOIN_REWARD_GOLD, CHANNEL_JOIN_REWARD_WHEAT
        # V108: بررسی عضویت با چند روش (fallback)
        member = None
        is_member = False
        # روش 1: با آیدی عددی
        try:
            member = await ctx.bot.get_chat_member(CHANNEL_ID, user_id)
            is_member = member.status in ("member", "administrator", "creator")
            logger.info(f"channel_check (ID): user={user_id} status={member.status}")
        except Exception as e:
            logger.error(f"channel_check ID failed: {e}")
        # روش 2: با username اگه روش 1 خطا داد یا عضو نبود
        if not is_member:
            try:
                member = await ctx.bot.get_chat_member(CHANNEL_USERNAME, user_id)
                is_member = member.status in ("member", "administrator", "creator")
                logger.info(f"channel_check (username): user={user_id} status={member.status}")
            except Exception as e:
                logger.error(f"channel_check username failed: {e}")
        # بررسی نهایی
        if not is_member:
            await q.answer("❌ شما هنوز جوین نشدید! اول جوین شو بعد دوباره بزن!", show_alert=True)
            return
        # جوین شده - بررسی جایزه
        db = await get_db()
        async with db.execute("SELECT reward_given FROM channel_joins WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
        if row and row["reward_given"]:
            await q.answer("✅ شما قبلاً جایزه رو گرفتی!", show_alert=True)
            await db.close()
            return
        # ثبت جایزه
        now_iso = datetime.now(timezone.utc).isoformat()
        if row:
            await db.execute(
                "UPDATE channel_joins SET joined_at = ?, reward_given = 1 WHERE user_id = ?",
                (now_iso, user_id)
            )
        else:
            await db.execute(
                "INSERT INTO channel_joins (user_id, joined_at, reward_given) VALUES (?, ?, 1)",
                (user_id, now_iso)
            )
        # دادن جایزه
        u = await get_user(db, user_id)
        if u:
            await update_user(db, user_id,
                gold=u["gold"] + CHANNEL_JOIN_REWARD_GOLD,
                wheat=u["wheat"] + CHANNEL_JOIN_REWARD_WHEAT)
        await db.commit()
        await db.close()
        from utils.helpers import to_persian_num
        await q.answer(
            f"🎉 تبریک! جایزه جوین: {to_persian_num(CHANNEL_JOIN_REWARD_GOLD)} طلا + {to_persian_num(CHANNEL_JOIN_REWARD_WHEAT)} گندم!",
            show_alert=True
        )
        # نمایش پیام موفقیت
        text = (
            "🎉 <b>جوین موفق!</b>\n\n"
            f"✅ شما با موفقیت در کانال جوین شدید!\n\n"
            f"🎁 <b>جایزه:</b>\n"
            f"💰 {to_persian_num(CHANNEL_JOIN_REWARD_GOLD)} طلا\n"
            f"🌾 {to_persian_num(CHANNEL_JOIN_REWARD_WHEAT)} گندم\n\n"
            f"💡 برای اخبار و آپدیت‌های بات عضو بمون!"
        )
        from utils.keyboards import IKB, COLOR_BLUE
        kb = KB([
            [IKB("🔙 برگشت", "main_menu", COLOR_BLUE)],
        ])
        try:
            await q.edit_message_text(text, reply_markup=kb, parse_mode="HTML")
        except:
            await q.message.reply_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception as e:
        logger.error(f"channel_check_callback error: {e}", exc_info=True)


async def inactivity_xp_tick(ctx):
    """V110: کاهش XP برای عدم فعالیت روزانه - هر شب ساعت 00:00
    کاربرانی که در 24 ساعت گذشته با بات کار نکردن، 15- XP می‌گیرن"""
    try:
        from db import add_player_xp, get_player_level_safe
        db = await get_db()
        now = datetime.now(timezone.utc)
        # کاربرانی که آخرین فعالیتشون بیش از 24 ساعت پیش بوده
        cutoff = (now - timedelta(hours=24)).isoformat()
        async with db.execute(
            "SELECT user_id, first_name FROM users WHERE last_active < ? AND is_blocked = 0 AND user_id != ?",
            (cutoff, ADMIN_ID)
        ) as cur:
            inactive_users = await cur.fetchall()
        await db.close()
        count = 0
        for row in inactive_users:
            user_id = row["user_id"]
            try:
                db = await get_db()
                u = await get_user(db, user_id)
                if u:
                    plevel = get_player_level_safe(u, user_id)
                    if plevel > 1:  # فقط کاربرانی که بالای سطح 1 هستن
                        new_level, _, _ = await add_player_xp(db, user_id, -15)
                        await db.commit()
                        # اطلاع به کاربر
                        try:
                            await ctx.bot.send_message(user_id,
                                "⚠️ <b>هشدار عدم فعالیت!</b>\n\n"
                                "😴 شما در 24 ساعت گذشته با بات کار نکردید!\n"
                                "💔 15- XP کسر شد!\n\n"
                                "💡 برای جلوگیری از کاهش XP، هر روز با بات کار کنید!",
                                parse_mode="HTML")
                        except:
                            pass
                        count += 1
                await db.close()
            except Exception as e:
                logger.error(f"inactivity_xp user {user_id}: {e}")
        if count > 0:
            logger.info(f"inactivity_xp: {count} users lost XP")
    except Exception as e:
        logger.error(f"inactivity_xp_tick error: {e}", exc_info=True)


async def cleanup_jail_freeze(ctx):
    try:
        now = datetime.now(timezone.utc).isoformat()
        db = await get_db()
        await db.execute("UPDATE users SET is_jailed=0, jail_until=NULL "
                         "WHERE is_jailed=1 AND jail_until IS NOT NULL AND jail_until < ?", (now,))
        await db.execute("UPDATE users SET is_frozen=0, freeze_until=NULL "
                         "WHERE is_frozen=1 AND freeze_until IS NOT NULL AND freeze_until < ?", (now,))
        await db.commit()
        await db.close()
    except Exception as e:
        logger.error(f"cleanup error: {e}")


async def army_food_tick(ctx):
    """هر ساعت مصرف مواد غذایی لشکر رو کنترل می‌کنه
    اگه غذا نباشه، 10 دقیقه قبل هشدار می‌ده و بعد لشکر به صاحب حمله می‌کنه"""
    try:
        db = await get_db()
        from db import consume_army_food, get_army_units, ARMY_UNIT_INFO, get_user
        async with db.execute("SELECT user_id FROM users WHERE 1=1") as cur:
            rows = await cur.fetchall()
        for row in rows:
            user_id = row["user_id"]
            try:
                result = await consume_army_food(db, user_id)
                if result:
                    # لشکر گرسنه است - هشدار بده
                    hungry = result.get("hungry", [])
                    needed = result.get("needed", {})
                    have = result.get("have", {})
                    u = await get_user(db, user_id)
                    if u:
                        hungry_names = []
                        for ut in hungry:
                            info = ARMY_UNIT_INFO.get(ut)
                            if info:
                                hungry_names.append(info["name"])
                        warning_text = (
                            "⚠️ <b>هشدار: لشکر شما گرسنه است!</b> ⚠️\n\n"
                            f"💀 واحدهای گرسنه: {', '.join(hungry_names)}\n\n"
                            "🍽️ <b>مواد غذایی لازم:</b>\n"
                        )
                        for ftype, amt in needed.items():
                            if amt > 0:
                                food_names = {"meat": "🍖 گوشت", "rosary": "📿 تسبیح", "chick": "🐣 جوجه"}
                                warning_text += f"   {food_names.get(ftype, ftype)}: {to_persian_num(amt)} (موجودی: {to_persian_num(have.get(ftype, 0))})\n"
                        warning_text += (
                            "\n⏰ <b>20 دقیقه فرصت دارید مواد غذایی بخرید!</b>\n"
                            "💀 اگه نخرید، لشکر به شما حمله می‌کنه و می‌میرن!\n"
                            "🛒 از فروشگاه → مواد غذایی بخرید"
                        )
                        try:
                            await ctx.bot.send_message(user_id, warning_text, parse_mode="HTML")
                        except:
                            pass
                        # زمان‌بندی حمله بعد از 20 دقیقه
                        ctx.job_queue.run_once(
                            army_attack_owner_job, 1200,
                            data={"user_id": user_id, "hungry": hungry},
                            name=f"army_attack_{user_id}"
                        )
            except Exception as e:
                logger.error(f"army_food_tick user {user_id}: {e}")
        await db.close()
    except Exception as e:
        logger.error(f"army_food_tick error: {e}")


async def army_attack_owner_job(ctx):
    """بعد از 10 دقیقه، اگه هنوز گرسنه باشند، لشکر به صاحب حمله می‌کنه"""
    try:
        data = ctx.job.data
        user_id = data["user_id"]
        hungry = data.get("hungry", [])
        db = await get_db()
        from db import consume_army_food, get_army_units, set_army_unit_count, get_user, ARMY_UNIT_INFO
        # دوباره چک کن - شاید غذا خریده
        result = await consume_army_food(db, user_id)
        if not result:
            # غذا خریداری شده - حمله لغو شد
            await db.close()
            try:
                await ctx.bot.send_message(user_id,
                    "✅ <b>لشکر شما غذا خورد و آرام شد!</b>\n"
                    "🎉 حمله لغو شد.",
                    parse_mode="HTML")
            except:
                pass
            return
        # لشکر هنوز گرسنه است - حمله می‌کنه
        u = await get_user(db, user_id)
        if not u:
            await db.close()
            return
        # محاسبه ضرر - بر اساس نوع لشکر گرسنه
        # مقادیر ثابت برای هر نوع لشکر
        ARMY_HUNGER_DAMAGE = {
            "wolf":    {"gold": 10, "wheat": 50, "stone": 30, "wood": 20},
            "soldier": {"gold": 20, "wheat": 70, "stone": 40, "wood": 30},
            "elephant":{"gold": 40, "wheat": 100, "stone": 50, "wood": 60},
            "priest":  {"gold": 15, "wheat": 45, "stone": 24, "wood": 10},
        }
        gold_lost = 0
        wheat_lost = 0
        stone_lost = 0
        wood_lost = 0
        units = await get_army_units(db, user_id)
        for ut in hungry:
            if ut in units and units[ut] > 0:
                damage = ARMY_HUNGER_DAMAGE.get(ut, {"gold": 0, "wheat": 0, "stone": 0, "wood": 0})
                gold_lost += damage["gold"]
                wheat_lost += damage["wheat"]
                stone_lost += damage["stone"]
                wood_lost += damage["wood"]
        await db.execute(
            "UPDATE users SET gold = ?, wheat = ?, stone = ?, wood = ? WHERE user_id = ?",
            (max(0, u["gold"] - gold_lost), max(0, u["wheat"] - wheat_lost),
             max(0, u["stone"] - stone_lost), max(0, u["wood"] - wood_lost), user_id)
        )
        # حذف واحدهای گرسنه
        units = await get_army_units(db, user_id)
        for ut in hungry:
            if ut in units:
                # 50٪ از واحدهای گرسنه می‌میرن
                lost = units[ut] // 2
                await set_army_unit_count(db, user_id, ut, units[ut] - lost)
        await db.commit()
        await db.close()
        attack_text = (
            "💀 <b>لشکر شما حمله کرد!</b> 💀\n\n"
            "😱 لشکر گرسنه شما به شما حمله کرد!\n\n"
            "💸 <b>ضررها:</b>\n"
            f"   🪙 -{to_persian_num(gold_lost)} طلا\n"
            f"   🌾 -{to_persian_num(wheat_lost)} گندم\n"
            f"   🪨 -{to_persian_num(stone_lost)} سنگ\n"
            f"   🪵 -{to_persian_num(wood_lost)} چوب\n\n"
            "💀 <b>نصف واحدهای گرسنه مردند!</b>\n"
            "⚠️ دفعه بعد زودتر غذا بخر!"
        )
        try:
            await ctx.bot.send_message(user_id, attack_text, parse_mode="HTML")
        except:
            pass
    except Exception as e:
        logger.error(f"army_attack_owner_job error: {e}")


async def check_blocked_middleware(handler):
    """wrapper برای رد کردن کاربران مسدود شده و چک سطح دستورات"""
    # V90: نقشه دستورات به سطح مورد نیاز
    COMMAND_LEVELS = {
        "loan": 10, "repay": 10,        # قرض
        "steal": 11,                     # دزدی
        "craft": 12,                     # ساخت
        "pact": 5,                       # پیمان
        "reproduce": 17,                 # تولید مثل
        "marry": 15,                     # ازدواج
        "divorce": 15,                   # طلاق
        "children": 15,                  # فرزندان
        "ahrom": 19,                     # اهرام
        "attack": 2,                     # حمله لشکری
        "lootbox": 99,                   # V113: حذف شد
        "sell": 11, "buy": 11, "market": 11,  # بازار - V124-FIX: همه‌ی مجموعه یکسانِ ۱۱
        "clan": 6,                        # V126: قبیله (سطح ۶)
    }
    async def wrapper(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if user and user.id != ADMIN_ID:
            try:
                # چک مسدودیت
                db = await get_db()
                u = await get_user(db, user.id)
                await db.close()
                if u and is_blocked(u):
                    from utils.messages import BLOCKED_RESPONSE
                    if update.callback_query:
                        await update.callback_query.answer(BLOCKED_RESPONSE, show_alert=True)
                    elif update.message:
                        await update.message.reply_text(BLOCKED_RESPONSE, parse_mode="HTML")
                    return
                # V90: چک سطح دستور
                if update.message and update.message.text and update.message.text.startswith("/"):
                    cmd = update.message.text.split()[0].lstrip("/").lower().split("@")[0]
                    # V136: قانون سپات — بعد مسدودیت، قبل سطح دستور (بخش ۲۵ پرامپت حکومت)
                    if cmd not in SEPAAT_ALLOWED_COMMANDS:
                        if await sepaat_gate_command(update, ctx, user.id, cmd):
                            return
                    required_level = COMMAND_LEVELS.get(cmd)
                    if required_level:
                        from db import get_player_level_safe
                        plevel = get_player_level_safe(u, user.id)
                        if plevel < required_level:
                            from utils.helpers import to_persian_num
                            await update.message.reply_text(
                                f"🔒 <b>عشق داش!</b>\n\n"
                                f"این دستور در سطح <b>{to_persian_num(required_level)}</b> باز می‌شه!\n"
                                f"📊 سطح فعلی شما: <b>{to_persian_num(plevel)}</b>\n\n"
                                f"💪 ادامه بده تلاش کن!",
                                parse_mode="HTML")
                            return
            except:
                pass
        return await handler(update, ctx)
    return wrapper


async def cleanup_bot_messages(ctx):
    """V124-FIX: این job قبلاً از ctx.bot.get_chat_history(...) استفاده می‌کرد که
    اصلاً در python-telegram-bot وجود نداره (متد کتابخانه Telethon است!)؛ یعنی
    هر نیم ساعت exception می‌خورد و بی‌صدا خورده می‌شد = کار بیهوده.
    API رسمی Bot امکان شمارش/پاکسازی گروهی تاریخچه را نمی‌دهد، پس job الان
    صرفاً no-op با لاگ است تا اسپم exception هم نداشته باشیم."""
    logger.debug("cleanup_bot_messages: no-op (Bot API history access not possible)")


async def welcome_new_group(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """V87: پیام خوش‌آمدگویی خفن وقتی ربات به گروه اضافه می‌شود"""
    try:
        if update.message and update.message.new_chat_members:
            for member in update.message.new_chat_members:
                if member.id == ctx.bot.id:
                    chat = update.effective_chat
                    await register_group_db(chat.id, chat.title)
                    from utils.messages import WELCOME_NEW_GROUP
                    try:
                        # V154 (فرمان مالک): هدر بالا بدون HTML
                        await update.message.reply_text(WELCOME_NEW_GROUP, parse_mode=None)
                    except:
                        pass
    except Exception as e:
        logger.error(f"welcome_new_group error: {e}")


def _pid_is_bot(pid):
    """V135: آیا این pid واقعاً یک پروسهٔ bot.py است؟
    روی هاست (کانتینر/Pterodactyl) بعد از هر ری‌استارت pidها دوباره استفاده می‌شوند؛
    یک pidfile قدیمی می‌توانست به اشتباه بات تازه را با «بات قبلاً روشن است!» بکشد —
    درحالی‌که هیچ باتی روشن نبود (علت واقعیِ «ری‌استارت می‌کنم ولی باز متوقف است»!)."""
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            cmd = f.read().decode("utf-8", "ignore")
        return "bot.py" in cmd
    except FileNotFoundError:
        return False  # پروسه بین چک و خواندن مُرد → pidfile کهنه است
    except Exception:
        return True  # اگر /proc در دسترس نیست (سازگاری) — همان رفتار محتاط قبلی


_PIDFILE = pathlib.Path(__file__).resolve().parent / "bot.pid"

_polling_conflict_logged = False


def _polling_error_cb(exc):
    """V135: callback خطاهای حلقهٔ دریافت آپدیت‌ها (getUpdates).
    PTB خطاهای پولینگ را تا بی‌نهایت retry می‌کند و بات «زنده ولی غافل» می‌ماند؛
    رایج‌ترین علتِ کشنده کانفلیکت است: دو بات با یک توکن. اینجا پیام روشن می‌دهیم."""
    global _polling_conflict_logged
    if exc is not None and "Conflict" in type(exc).__name__:
        if not _polling_conflict_logged:
            _polling_conflict_logged = True
            logger.error("⛔ CONFLICT: یک باتِ دیگر با همین توکن در حال getUpdates است! "
                         "همهٔ نسخه‌ها را ببند (pkill -f bot.py) بعد فقط یکی را روشن کن.")
            print("⛔ دو بات با یک توکن همزمان روشن است! بزن: pkill -f bot.py — بعد فقط یکی را روشن کن.")
    else:
        logger.warning(f"polling error: {exc}")


async def _run_bot_once():
    """V135: یک دورهٔ کامل اجرای بات. هر خطایی که بالا بیاید main را وادار به
    ری‌استارت کامل می‌کند — بات دیگر هرگز «مرده ولی روشن» نمی‌ماند."""
    global _polling_conflict_logged
    _polling_conflict_logged = False

    await init_db()
    # V142: دیتابیس چت مخفی سایه‌ها (shadow_chats.db — جدا از اصلی)
    from shadow_db import init_shadow_db
    await init_shadow_db()
    # V181: کش تنظیمات + دورهٔ لیدربورد فانی + قلاب سطح
    try:
        await load_settings_cache()
        if get_main_group_id() and not getattr(_cfg, "MAIN_GROUP_ID", None):
            _cfg.MAIN_GROUP_ID = int(get_main_group_id())
        _hook_db = await get_db()
        try:
            await ensure_periods(_hook_db)
        finally:
            await _hook_db.close()
        import db as _dbm
        from handlers.leaderboard import mortal_level_up_score
        _dbm.DB_HOOKS["on_level_up"] = mortal_level_up_score
    except Exception as _e6:
        logger.warning(f"boot hooks skip: {_e6}")
    # V136: حافظهٔ هوش مصنوعی (ai_memory.db) طبق دستور صاحب ربات کاملاً حذف شد —
    # /ask حالا هر بار مستقل و هوشمندتر جواب می‌دهد (پرامپت دو مرحله‌ای: تحلیل ← پاسخ)

    # تست دیتابیس - آیا ذخیره‌سازی کار می‌کنه؟
    db = await get_db()
    test_user_id = 88888888
    await db.execute("INSERT OR REPLACE INTO users (user_id, gold, first_name, registered_at, last_active, hidden_id, sword_count) VALUES (?, 12345, 'TEST', ?, ?, 'test', 1)",
                     (test_user_id, datetime.now(timezone.utc).isoformat(), datetime.now(timezone.utc).isoformat()))
    await db.commit()
    await db.execute("UPDATE users SET gold = 99999 WHERE user_id = ?", (test_user_id,))
    await db.commit()
    async with db.execute("SELECT gold FROM users WHERE user_id = ?", (test_user_id,)) as cur:
        row = await cur.fetchone()
    await db.execute("DELETE FROM users WHERE user_id = ?", (test_user_id,))
    await db.commit()
    await db.close()
    if not (row and row[0] == 99999):
        # V135: قبلاً فقط return می‌شد (بات بی‌صدا خارج می‌شد و «متوقف» به نظر می‌رسید)؛
        # حالا خطا می‌دهد تا حلقهٔ ری‌استارت دوباره تلاش کند
        raise RuntimeError(f"DATABASE TEST FAILED: gold={row[0] if row else 'None'} — "
                           "database broken/locked; check disk full and permissions")

    await load_quiz_questions()

    # V138: تایم‌اوت‌های طولانی + «استخر اتصال واقعی» برای ۱۰۰٬۰۰۰ کاربر.
    # قبلاً connection_pool_size پیش‌فرض = ۱ بود! یعنی همهٔ صدها درخواست همزمان
    # (با concurrent_updates) از «یک» کانکشن HTTP رد می‌شدند و صف می‌شدند —
    # عامل پنهان فشار روی بات وقتی چند نفر همزمان کلیک می‌کنند.
    from telegram.request import HTTPXRequest
    _req_kw = dict(connection_pool_size=64, connect_timeout=30.0, read_timeout=30.0,
                   write_timeout=30.0, pool_timeout=30.0, media_write_timeout=120.0)
    request = HTTPXRequest(**_req_kw)
    get_updates_request = HTTPXRequest(**{**_req_kw, "connection_pool_size": 8, "media_write_timeout": 20.0})
    builder = (Application.builder().token(BOT_TOKEN)
               .request(request)
               .get_updates_request(get_updates_request)
               # V138: همزمانیِ محدود — True یعنی بی‌نهایت تسک همزمان (فشار حافظه در اوج)،
               # ۱۰۲۴ سقفِ امن است: برای ده‌ها هزار کلیک همزمان کافی و هیچ‌وقت پرحجم نمی‌شود.
               .concurrent_updates(1024))
    # V137: پروکسی اختیاری — در ایران api.telegram.org بدون فیلترشکن باز نمی‌شود.
    # اگر TELEGRAM_PROXY_URL در config.py تنظیم شده باشد، همهٔ ترافیک از آن رد می‌شود.
    _proxy = (TELEGRAM_PROXY_URL or "").strip()
    if _proxy:
        try:
            builder = builder.proxy(_proxy).get_updates_proxy(_proxy)
            print(f"🔒 پروکسی فعال شد: {_proxy}")
        except Exception as _pe:
            logger.error(f"proxy setup failed ({_proxy}): {_pe} — بدون پروکسی ادامه می‌دهم")
            print(f"⚠️ فعال‌سازی پروکسی ناموفق بود ({_pe}) — بدون پروکسی ادامه می‌دهم")
    app = builder.build()
    # V148: ثبت مرجع جهانی بات برای قلاب‌های db
    globals()["BOT_REF"] = app.bot

    # دستورات اصلی (با بررسی مسدودیت) — V134: جدول مشترک تلگرام/سروش
    for cmd, handler in BOT_COMMANDS:
        app.add_handler(CommandHandler(cmd, await check_blocked_middleware(handler)))

    # دستورات ادمین
    for cmd in ADMIN_COMMANDS:
        app.add_handler(CommandHandler(cmd, admin_cmd))
    # دستور تخفیف
    app.add_handler(CommandHandler("discount", cmd_discount))
    # V142: پنل نظارت و ریست سایه‌ها (چک ادمین داخل هندلر)
    app.add_handler(CommandHandler("shadow_admin", cmd_shadow_admin))
    app.add_handler(CommandHandler("shadow_reset", cmd_shadow_reset))
    # V208 (فرمان مالک): زیپِ سورسِ با توضیحات — فقط فرعون اعظم
    from handlers.admin_backup import cmd_vzip
    app.add_handler(CommandHandler("vzip", cmd_vzip))
    # V128: /ping بدون هیچ middleware و بدون دیتابیس - عیب‌یاب مطلق
    app.add_handler(CommandHandler("ping", cmd_ping))
    app.add_handler(CommandHandler("tarjome", cmd_tarjome))  # V219: ترجمهٔ رونوشت

    # callback router
    app.add_handler(CallbackQueryHandler(callback_router))

    # V219: ریپلایِ «شکایت» + جوینِ کدِ ۱۵ رقمیِ سفر — گروهِ جدا
    async def _v219_text(update, ctx):
        try:
            await on_text_router(update, ctx)
        except Exception as _e:
            logger.error(f"v219 text: {_e}")
    # V220: در گروه‌ها هم — شکایت با ریپلایِ بازیکن همان‌جاست!
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, _v219_text), group=2)

    # welcome handler - وقتی ربات به گروه اضافه می‌شود
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome_new_group))

    # message router
    app.add_handler(CommandHandler("setxp", cmd_setxp))
    app.add_handler(CommandHandler("event", await check_blocked_middleware(cmd_event)))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, message_router))
    # V203 (فرمان مالک): گیتِ جنسیت — تا ثبتِ جنسیت، هیچ دستور/دکمه‌ای پاسخ نمی‌گیرد
    app.add_handler(TypeHandler(Update, gender_gate), group=-1)

    # ═══ V226: شمارندهٔ اولین‌لمسِ آپدیت (گروهِ -۲ = قبلِ همه) — تشخیصِ «آپدیت می‌آید یا نه» ═══
    async def _upd_first_touch(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        try:
            _UPD_STATS["n"] += 1
            _UPD_STATS["last"] = ("msg:" + (update.message.text[:28] if (update.message and update.message.text) else "")
                                  or ("cb:" + (update.callback_query.data[:24] if update.callback_query else ""))
                                  or "upd")
        except Exception:
            _UPD_STATS["last"] = "upd?"
        logger.info(f"📩 آپدیتِ #‌{_UPD_STATS['n']} رسید: {_UPD_STATS['last']}")
    app.add_handler(TypeHandler(Update, _upd_first_touch), group=-2)

    # error handler
    app.add_error_handler(error_handler)

    # Jobs
    app.job_queue.run_repeating(production_tick, interval=PRODUCTION_TICK_SECONDS, first=10)
    app.job_queue.run_repeating(v219_tick, interval=60, first=90)  # V219: آزمایشگاه/سفر/وکیل
    app.job_queue.run_repeating(cleanup_jail_freeze, interval=3600, first=60)
    # V82: کوییز هر 2 ساعت (7200 ثانیه) - قبلاً 20 دقیقه بود
    app.job_queue.run_repeating(quiz_tick, interval=7200, first=60)
    # پاکسازی پیام‌های ربات هر 30 دقیقه
    app.job_queue.run_repeating(cleanup_bot_messages, interval=1800, first=600)
    # مصرف مواد غذایی لشکر هر 8 ساعت
    app.job_queue.run_repeating(army_food_tick, interval=28800, first=600)
    # تیکِ روزانهٔ پیمان‌های منقضی (خبرنامهٔ فرعون V203 حذف شد — فرمان مالک)
    app.job_queue.run_repeating(daily_news_tick, interval=86400, first=3600)
    # سیستم پزشکی: چک مریضی هفتگی هر 24 ساعت
    app.job_queue.run_repeating(medical_sickness_tick, interval=86400, first=300)
    # V81: چک پایان لیگ‌ها هر 10 دقیقه
    app.job_queue.run_repeating(league_end_check_tick, interval=600, first=30)
    # V95: تیک تولید دستگاه‌ها هر 60 ثانیه
    async def machines_tick(ctx):
        try:
            from handlers.v95_features import machine_production_tick
            await machine_production_tick(ctx)
        except:
            pass
    app.job_queue.run_repeating(machines_tick, interval=60, first=120)
    # V139: تیک دستگاه‌های تولید طلا قبیله — هر 60 ثانیه، طلا به خزانهٔ قبیله می‌ریزد
    # (یک UPDATE تجمیعی برای همهٔ قبیله‌ها — بدون حلقه، مقیاس‌پذیر تا ۱۰۰ هزار کاربر)
    async def clan_machine_tick(ctx):
        try:
            from db import clan_gold_machines_tick, get_db
            _db = await get_db()
            await clan_gold_machines_tick(_db)
            await _db.close()
        except Exception as _e:
            logging.getLogger(__name__).error(f"clan_machine_tick error: {_e}")
    app.job_queue.run_repeating(clan_machine_tick, interval=60, first=90)
    # V105: تیک خودکار HP حیوانات هر 1 ساعت
    app.job_queue.run_repeating(pet_hp_tick, interval=3600, first=300)
    # V193: تیکِ ساعتیِ شکارچی‌ها — زوالِ بی‌صدای خالکوبی + کول‌داونِ داینامیک + برکتِ گروهِ کامل
    from handlers.entity_hunter import hunter_hourly_tick
    app.job_queue.run_repeating(hunter_hourly_tick, interval=3600, first=900)
    # V110: تیک عدم فعالیت روزانه - هر 24 ساعت (بررسی هر ساعت)
    app.job_queue.run_repeating(inactivity_xp_tick, interval=86400, first=3600)
    # V117: تیک فرشته‌ها - هر 1 دقیقه
    app.job_queue.run_repeating(angels_tick, interval=60, first=120)
    # V123: تیک XP فرشته‌ها - هر 1 ساعت
    app.job_queue.run_repeating(angels_xp_tick, interval=3600, first=300)
    # V120: جعبه فرعونی XP - هر 5 ساعت (V122)
    app.job_queue.run_repeating(xp_box_tick, interval=18000, first=1800)
    # V130: جهنم فرعون - رویداد ۴۸ ساعته + چک روزانهٔ بی‌فعال‌ها
    app.job_queue.run_repeating(hell_pageant_tick, interval=HELL_TICK_HOURS * 3600, first=3600)
    app.job_queue.run_repeating(hell_auto_check, interval=86400, first=7200)
    # V126: جایزه روزانه قبیله (معبد رع + سطح + بونوس فتح) - هر ۲۴ ساعت
    app.job_queue.run_repeating(clan_daily_tick, interval=86400, first=7200)

    # ==================== V187 (فرمان مالک): مالیات شبانهٔ ۰۰:۰۰ + خزانهٔ بیت‌المال ====================
    from handlers.beyt import beyt_hourly_check, angels_digest_tick
    # مالیات: تیک ساعتی با نگهبانِ روزِ ایرانی — روی ۰۰:۰۰ تهران وصول می‌شود؛
    # اگر بات آن لحظه خاموش بود، اولین ساعتیِ بعد جبران می‌کند (هر روز فقط یک‌بار)
    app.job_queue.run_repeating(beyt_hourly_check, interval=3600, first=1800)
    # گزارش فرشته‌ها: هر روز دقیقاً ساعت ۱۲:۰۰ تهران — یک پیام تجمعی برای هر کاربر
    from datetime import time as _dtime, timezone as _dtz, timedelta as _dtd
    app.job_queue.run_daily(
        angels_digest_tick,
        time=_dtime(12, 0, tzinfo=_dtz(_dtd(hours=3, minutes=30))),
        name="angels_digest_noon")
    # ==================== V188 (فرمان مالک): پمپ گزارش‌های جنگ نقشه ====================
    from handlers.war_reports import war_reports_tick
    app.job_queue.run_repeating(war_reports_tick, interval=60, first=90)

    # V190: رزولوی پس‌زمینهٔ جنگ‌ها — جنگ/حرکت ادامه دارد حتی وقتی مینی‌اپ باز نیست
    async def war_background_tick(_ctx):
        try:
            from miniapp.webapi import war_background_do
            await asyncio.to_thread(war_background_do)
        except Exception as _e:
            logging.getLogger("war").warning(f"war_background_tick: {_e}")
    app.job_queue.run_repeating(war_background_tick, interval=60, first=120)

    # V190: انقضای درخواست‌های مهمانی (۳ ساعت) + خبر ۱۰۰٪ به مهمان
    async def house_party_expiry_tick(_ctx):
        try:
            from handlers.house import house_party_expiry_tick as _hpt
            await _hpt(_ctx.bot)
        except Exception as _e:
            logging.getLogger("house").warning(f"house_party_expiry_tick: {_e}")
    app.job_queue.run_repeating(house_party_expiry_tick, interval=600, first=300)

    # ==================== V136: حکومت در قبیله — ۱۸ تیک + تولد نوزاد ====================
    from handlers.clan_government import (
        gov_tax_tick, gov_salary_tick, gov_satisfaction_tick, gov_coup_check_tick,
        gov_slavery_check_tick, gov_eye_report_tick, gov_forgive_reminder_tick,
        gov_installment_check_tick, gov_clan_health_check_tick,
    )
    from handlers.clan_shop import gov_shop_expire_tick
    from handlers.clan_elections import (
        gov_election_start_tick, election_phase_scan,
        gov_election_live_update_tick, gov_election_reminder_tick,
    )
    from handlers.admin_oversight import gov_low_satisfaction_report_tick
    from handlers.social import baby_due_check_tick  # V136: تولد نوزاد بدون افتادن job
    app.job_queue.run_repeating(gov_tax_tick, interval=864000, first=900)              # ۱: مالیات هر ۱۰ روز
    app.job_queue.run_repeating(gov_salary_tick, interval=1296000, first=1200)         # ۲: حقوق هر ۱۵ روز
    app.job_queue.run_repeating(gov_satisfaction_tick, interval=3600, first=120)       # ۳: رضایت ساعتی
    app.job_queue.run_repeating(gov_coup_check_tick, interval=21600, first=300)        # ۴: چک کودتا
    app.job_queue.run_repeating(gov_shop_expire_tick, interval=3600, first=180)        # ۵: انقضای فروشگاه
    app.job_queue.run_repeating(gov_slavery_check_tick, interval=86400, first=600)     # ۶: بردگی روزانه
    app.job_queue.run_repeating(gov_eye_report_tick, interval=604800, first=1800)      # ۷: چشم فرعون هفتگی
    app.job_queue.run_repeating(gov_forgive_reminder_tick, interval=86400, first=900)  # ۹: یادآور بخشش
    app.job_queue.run_repeating(gov_installment_check_tick, interval=86400, first=1500) # ۱۰: چک اقساط
    app.job_queue.run_repeating(gov_low_satisfaction_report_tick, interval=21600, first=420)  # ۱۱: گزارش رضایت پایین
    app.job_queue.run_repeating(gov_clan_health_check_tick, interval=43200, first=600) # ۱۲: سلامت قبیله‌ها
    app.job_queue.run_repeating(gov_election_start_tick, interval=1296000, first=600)  # ۱۳: شروع انتخابات
    app.job_queue.run_repeating(gov_election_reminder_tick, interval=3600, first=900)  # ۱۷: یادآور انتخابات
    app.job_queue.run_repeating(gov_election_live_update_tick, interval=1800, first=1200)  # ۱۶: نتایج زنده
    # ۱۴+۱۵+۱۸: گذار فازهای انتخابات هر ۵ دقیقه (مقاوم به ری‌استارت — از timestamp دیتابیس)
    app.job_queue.run_repeating(election_phase_scan, interval=300, first=150)
    # V136-FIX: تولد نوزاد — اگر job زندهٔ حاملگی با ری‌استارت بات افتاده باشد، این تیک نجاتش می‌دهد
    app.job_queue.run_repeating(baby_due_check_tick, interval=600, first=90)

    # ==================== V199 (فرمان مالک): پشتیبانِ روزانهٔ دیتابیس ====================
    # ساعت ۱۲:۰۰ تهران + catchupِ بوت (اگر بات ظهر خاموش بود، اولین بوتِ بعد می‌فرستد؛
    # مارکرِ روزانه در user_settings جلوی ارسالِ تکراری را می‌گیرد)
    from handlers.admin_backup import db_backup_tick   # V199: پشتیبانِ روزانه
    from handlers.xp_box import sweep_xp_boxes         # V199: جاروی جعبه‌های منقضی
    app.job_queue.run_daily(
        db_backup_tick,
        time=_dtime(12, 0, tzinfo=_dtz(_dtd(hours=3, minutes=30))),
        name="db_backup_noon")
    app.job_queue.run_once(db_backup_tick, when=300, name="db_backup_boot_catchup")
    # V199: جاروی جعبه‌های منقضیِ XP — تایمرهای asyncio با هر ری‌استارت می‌میرند
    app.job_queue.run_repeating(sweep_xp_boxes, interval=300, first=120)

    # ==================== V142: سایه‌های نیل — ۹ تیک ====================
    app.job_queue.run_repeating(event_gift_tick, interval=21600, first=900)                  # V205: هدیهٔ همگانیِ رویداد
    app.job_queue.run_repeating(caps_enforce_tick, interval=120, first=60)                   # V206: سقفِ منابع + بیت‌المال
    app.job_queue.run_repeating(shadow_week_check_tick, interval=3600, first=150)             # ۱: چک هفته
    app.job_queue.run_repeating(shadow_daily_reward_tick, interval=3600, first=210)          # ۲: پاداش/مجازات روزانه
    app.job_queue.run_repeating(shadow_clue_tick, interval=3600, first=270)                  # ۳: سرنخ ۱۲:۰۰
    app.job_queue.run_repeating(shadow_attack_tick, interval=3600, first=330)                # ۴: حمله‌های خودکار
    app.job_queue.run_repeating(shadow_message_cleanup_tick, interval=3600, first=390)       # ۵: پاکسازی چت مخفی
    app.job_queue.run_repeating(shadow_weekly_reset_tick, interval=3600, first=450)          # ۶: ایمنی شنبه ۰۰:۰۰
    app.job_queue.run_repeating(shadow_title_expiry_tick, interval=3600, first=510)          # ۷: انقضای لقب‌ها
    app.job_queue.run_repeating(shadow_satisfaction_tick, interval=3600, first=570)          # ۸: رضایت سایه‌ها
    app.job_queue.run_repeating(shadow_low_satisfaction_report_tick, interval=21600, first=630)  # ۹: گزارش ناراضی‌ها

    # ==================== V181: تیک ساعتی جهان (باغ + عطش + لیدربورد) ====================
    async def world_tick(ctx):
        """هر ساعت: باغ فرعون (آب/مرگ/آماده‌شد/سم‌پاشی/تورم) + عطش خون‌آشام‌ها + بستن دوره‌های لیدربورد
        همه idempotent و سقف‌دار (ضد CPU)"""
        db = await get_db()
        try:
            await garden_tick(db, ctx)                        # باغ فرعون — V181 فانی
            await vampire_thirst_tick(db, ctx)                # عطش انبار خون
            from handlers.entity_common import entity_energy_tick  # V214: انرژیِ ۱۰۰۰٪
            await entity_energy_tick(db, ctx)                 # زوالِ ساعتیِ ۵-۲۵٪ + قفل‌ها + بازگشت
            await close_expired_periods(db, ctx.bot)          # لیدربورد ۳۰ روزهٔ فانی
        except Exception as e:
            logger.error(f"world_tick error: {e}", exc_info=True)
        finally:
            await db.close()

    app.job_queue.run_repeating(world_tick, interval=3600, first=150)

    # ==================== V214: تیکِ فرزندان — چرخهٔ ساختمان/بیماری/مرگ/سودِ ۴٪ ====================
    async def children_tick_job(ctx):
        db = await get_db()
        try:
            from handlers.children import children_tick
            await children_tick(db, ctx)
        except Exception as _e:
            logger.error(f"children_tick_job: {_e}")
        finally:
            await db.close()

    app.job_queue.run_repeating(children_tick_job, interval=300, first=90)

    # ==================== V214: جوایزِ ماهانهٔ شاعرانِ نیل ====================
    app.job_queue.run_daily(poem_monthly_job,
                            time=_dtime(0, 5, tzinfo=_dtz(_dtd(hours=3, minutes=30))))  # V213fix: run_daily «first» ندارد

    # ==================== V181: پیام عذرخواهی مهاجرت (یک‌بار برای هر جاویدان) ====================
    async def migration_apology_job(ctx):
        """ارسال DM عذرخواهی + توضیح مهاجرت به همهٔ کاربرانی که هنوز پیام نگرفته‌اند"""
        db = await get_db()
        try:
            async with db.execute(
                "SELECT m.user_id, m.old_eternal_level, m.gold_grant, m.converted, u.username, u.first_name "
                "FROM mortal_migration_log m LEFT JOIN users u ON u.user_id = m.user_id "
                "WHERE m.apology_sent = 0 LIMIT 200") as cur:
                rows = await cur.fetchall()
        finally:
            await db.close()
        for uid, old_lvl, gold_grant, converted, _un, _fn in rows:
            try:
                import json as _json
                conv = _json.loads(converted or "{}")
                cur_map = {"gold": "💰 طلا", "stone": "🪨 سنگ", "credit": "⭐ اعتبار", "wheat": "🌾 گندم"}
                conv_lines = "\n".join(
                    f"  {cur_map.get(k, k)}: <code>+{v:,}</code>" for k, v in conv.items() if v) or "  (دارایی جاویدانی صفر بود)"
                msg = (
                    "👑 <b>فرمان فرعون اعظم — پایان دنیای جاویدان</b> 👑\n\n"
                    "از این ساعت، امپراطوری <b>یک دنیا</b> دارد: <b>فانیِ ۷۰ سطحی!</b> 🗿\n\n"
                    "◌ به رسم عذرخواهی، تو خودکار به <b>سطح ۲۰ فانی</b> ارتقا یافتی\n"
                    f"◌ هدیهٔ عذرخواهی: <code>{gold_grant:,}</code> طلا 💰\n"
                    "◌ دارایی‌های جاویدانت به معادل فانی تبدیل شد:\n"
                    f"{conv_lines}\n\n"
                    "🧬 <b>موجودیت‌ها برگشتند:</b> از سطح ۳۰ در «پیشرفته» خون‌آشام/گرگینه/جادوگر شو (تکامل از ۴۵)\n"
                    "🏹 <b>شکار انفرادی:</b> صفحهٔ اصلی، از سطح ۳۰\n"
                    "🌱 <b>باغ فرعون:</b> منوی «دیگر»، از سطح ۱۰\n\n"
                    "بخشیدنت؟ امپراطوری بزرگ‌تر و تمیزتر منتظرت است! 😌")
                try:
                    await ctx.bot.send_message(uid, msg, parse_mode="HTML")
                except Exception:
                    pass
                _db2 = await get_db()
                try:
                    await _db2.execute("UPDATE mortal_migration_log SET apology_sent = 1 WHERE user_id = ?", (uid,))
                    await _db2.commit()
                finally:
                    await _db2.close()
            except Exception as _me:
                logger.warning(f"migration apology skip uid={uid}: {_me}")

    app.job_queue.run_once(migration_apology_job, when=90)

    # V112: پیام شروع ساده — V137: پیام شفافِ «در حال اتصال» تا کاربر بداند الان
    # دقیقاً کجا هستیم (اگر اینجا گیر کند یعنی نت/فیلترشکن مشکل دارد، نه بات)
    print("Pharaohs started...")
    print("📡 در حال اتصال به تلگرام... (اگر طول کشید = اینترنت یا فیلترشکن خاموش است)")
    await app.initialize()
    print("✅ به تلگرام وصل شد!")
    # ---------- V154 (فرمان مالک): هدر بالا = توضیحات بات — بدون هیچ مارک‌داونی ----------
    # تلگرام در «هدر بالا» (توضیحات بات) مارک‌داون/HTML نمی‌پذیرد؛ پس متن کاملاً ساده است.
    try:
        from config import BOT_DESCRIPTION_FA, BOT_SHORT_DESCRIPTION_FA
        await app.bot.set_my_description(BOT_DESCRIPTION_FA)
        await app.bot.set_my_short_description(BOT_SHORT_DESCRIPTION_FA)
        print("✅ هدر بالا (توضیحات بات) متن ساده شد — بدون مارک‌داون")
    except Exception as e:
        logger.warning(f"set description skipped: {e}")
    # V135: وبهوکِ سرگردانی پاکسازی شود — وبهوکِ فعال getUpdates را برای همیشه با ۴۰۹ می‌بندد
    try:
        await app.bot.delete_webhook(drop_pending_updates=False)
    except Exception as wh_e:
        logger.warning(f"delete_webhook skipped: {wh_e}")

    # ---------- V194.1: مینی‌اپ حالا مستقیم توسط FastAPI سرو می‌شود ----------
    # سرورِ داخلی/تونلِ miniapp حذف شد؛ وارک‌فلوِ گیت‌هاب آدرسِ تونل را در
    # miniapp/public_url.txt می‌نویسد و FastAPI پوشهٔ miniapp را روی /miniapp سرو می‌کند.

    await app.start()

    # ---------- V194.1: حالت Webhook — بدونِ Polling ----------
    # آپدیت‌ها از طریق POST /webhook (FastAPI در پایینِ همین فایل) می‌آیند.
    globals()["_PTB_APP"] = app
    return app


# ══════════════════════════════════════════════════════════════════════════
# V194.1: سرورِ Webhook — FastAPI + uvicorn (مهاجرت به GitHub Actions)
# اجرا:  uvicorn bot:app --host 0.0.0.0 --port 7860
# تلگرام آپدیت‌ها را به POST /webhook می‌فرستد؛ مینی‌اپ روی /miniapp سرو می‌شود.
# ══════════════════════════════════════════════════════════════════════════
from contextlib import asynccontextmanager as _acm
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

_PTB_APP = None  # پس از استارتِ uvicorn در lifespan پر می‌شود


@_acm
async def _lifespan(_fastapi_app):
    """استارتِ کاملِ بات (دیتابیس + هندلرها + جاب‌ها) هنگام بالا آمدنِ uvicorn.
    فلسفهٔ V137 حفظ شده: بات هرگز نمی‌میرد — خطای شبکه/توکن گذری = تلاشِ دوباره."""
    global _PTB_APP
    # ═══ V199: وب‌سرورِ داخلیِ مینی‌اپ (پورت 8765) — پروکسیِ /api/* وابسته به همین است ═══
    try:
        from miniapp.webapi import ensure_server
        ensure_server()
    except Exception as _e:
        print(f"⚠️ webapi server نشد: {_e}")
    from telegram.error import NetworkError, InvalidToken
    restart_delay, net_delay = 10, 15
    while True:
        try:
            _PTB_APP = await _run_bot_once()
            break
        except asyncio.CancelledError:
            raise
        except InvalidToken:
            logger.error("⛔ INVALID TOKEN (401) — retry in 60s")
            print("⛔ توکن بات رد شد (401) — سِکرِتِ BOT_TOKEN را در گیت‌هاب چک کن؛ ۶۰ ثانیه بعد دوباره تلاش می‌کنم.")
            await asyncio.sleep(60)
        except NetworkError as e:
            logger.warning(f"🌐 NETWORK WAIT: {type(e).__name__}: {e} — retry in {net_delay}s")
            print(f"🌐 اتصال به تلگرام برقرار نشد ({type(e).__name__}) — {net_delay} ثانیه بعد دوباره تلاش می‌کنم...")
            try:
                await close_db()
            except Exception:
                pass
            await asyncio.sleep(net_delay)
            net_delay = min(net_delay * 2, 60)
        except Exception as e:
            net_delay = 15
            logger.error(f"💥 BOT START CRASHED: {e} — retry in {restart_delay}s", exc_info=True)
            print(f"💥 استارتِ بات خطا خورد: {e} — {restart_delay} ثانیه بعد دوباره تلاش می‌کنم...")
            try:
                await close_db()
            except Exception:
                pass
            await asyncio.sleep(restart_delay)
    logger.info(f"🚀 Webhook mode ready — {BOT_VERSION}")
    try:
        if _WD_TASK["t"] is None or _WD_TASK["t"].done():
            _WD_TASK["t"] = asyncio.create_task(_poll_watchdog())  # V217
    except Exception as _e:
        logger.error(f"watchdog start: {_e}")
    try:
        yield
    finally:
        try:
            await _PTB_APP.stop()
            await _PTB_APP.shutdown()
        except Exception:
            pass
        try:
            await close_db()
        except Exception:
            pass


app = FastAPI(title="Pharaoh Empire Bot", version=BOT_VERSION, lifespan=_lifespan)

# V195 — CORS: مینی‌اپِ Pages (github.io) از مرورگر به تونلِ بک‌اند fetch می‌زند؛ باید مجاز باشد
from fastapi.middleware.cors import CORSMiddleware
# ═══ V199 — پروکسیِ /api/* به وب‌سرورِ داخلیِ مینی‌اپ (127.0.0.1:8765) ═══
# ریشهٔ «در حال اتصال» : تونل فقط 7860 را به بیرون می‌داد و FastAPI هیچ روتِ /api نداشت
# → همهٔ fetchهای مینی‌اپ 404 می‌خوردند. حالا تک‌درِ همهٔ مسیرها از همین‌جاست.
@app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"])
async def _api_proxy(rest: str, request: Request):
    # V199-FIX: کلاینتِ per-request — مقاوم به هر تغییرِ event-loop (تست/uvicorn/ری‌استارت)
    import httpx as _httpx
    try:
        body = await request.body()
        hdrs = {k: v for k, v in request.headers.items()
                if k.lower() not in ("host", "content-length", "connection", "accept-encoding")}
        async with _httpx.AsyncClient(base_url="http://127.0.0.1:8765", timeout=25.0) as cl:
            r = await cl.request(request.method, f"/api/{rest}",
                                 params=dict(request.query_params), content=body, headers=hdrs)
        return Response(content=r.content, status_code=r.status_code,
                        media_type=r.headers.get("content-type", "application/json"))
    except Exception as _e:
        return JSONResponse({"ok": False, "error": f"backend unreachable ({type(_e).__name__})"},
                            status_code=502)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=False,
                   allow_methods=["*"], allow_headers=["*"])

# ---------- سروِ مینی‌اپ فرعون (استاتیک — ساختار پوشه حفظ شده) ----------
_MINIAPP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "miniapp")
if os.path.isdir(_MINIAPP_DIR):
    app.mount("/miniapp", StaticFiles(directory=_MINIAPP_DIR, html=True), name="miniapp")


_UPD_STATS = {"n": 0, "last": ""}  # V225: تشخیصِ زنده — تعدادِ آپدیتِ دریافتی


@app.get("/")
@app.get("/health")
async def _health():
    """سلامتِ سرویس — وارک‌فلو و تونل با همین چک می‌کنند بات زنده است"""
    return JSONResponse({"ok": True, "service": "pharaoh-empire-bot",
                         "version": BOT_VERSION, "mode": "webhook",
                         "run_id": os.environ.get("GITHUB_RUN_ID") or "local",
                         "ptb_ready": _PTB_APP is not None,
                         "upd_n": _UPD_STATS["n"], "upd_last": _UPD_STATS["last"][:60],
                         "updater_running": bool(getattr(getattr(_PTB_APP, "updater", None), "running", False)) if _PTB_APP else False,
                         "sends": dict(__import__("handlers.common", fromlist=["_SEND_STATS"])._SEND_STATS),
                         "mode_live": _RUN_MODE.get("mode"),
                         # V232 فیکس: در حالتِ polling (V217 watchdog) مقدارِ polling_task ست نمی‌شود
                         # → «poll_alive:false» گمراه‌کننده بود؛ الان پولرِ واقعی (updater) ملاک است
                         "poll_alive": (bool(_RUN_MODE.get("polling_task") and getattr(_RUN_MODE["polling_task"], "done", lambda: True)() is False)
                                        or (_RUN_MODE.get("mode") == "polling" and bool(getattr(getattr(_PTB_APP, "updater", None), "running", False))))})


@app.post("/webhook")
async def telegram_webhook(request: Request):
    """دریافت آپدیت‌های تلگرام — تحویل به Application.process_update
    (concurrent_updates=1024 فعال است؛ dispatch سریع، بدونِ صفِ سنگین)"""
    _LAST_UPD["ts"] = time.time()  # V217: هر تماسِ تلگرام یعنی وبهوک زنده است
    ptb_app = _PTB_APP
    if ptb_app is None:
        return JSONResponse({"ok": False, "error": "bot starting"}, status_code=503)
    _secret = (os.environ.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
    if _secret and request.headers.get("X-Telegram-Bot-Api-Secret-Token") != _secret:
        raise HTTPException(status_code=403, detail="invalid secret token")
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="invalid json")
    update = Update.de_json(payload, ptb_app.bot)
    if update is None:
        return {"ok": True}
    try:
        _UPD_STATS["n"] += 1
        _UPD_STATS["last"] = (update.message.text[:40] if (update.message and update.message.text)
                              else f"cb:{update.callback_query.data[:30]}" if update.callback_query else "other")
    except Exception:
        pass
    try:
        await ptb_app.process_update(update)
    except Exception as _e:
        logger.error(f"webhook process_update: {_e}", exc_info=True)
    return {"ok": True}


# ════════════════════════════════════════════════════════════════════
# V194.4: فال‌بکِ خودکارِ Polling — تضمینِ «باتِ هرگز-کِر-نمی‌ماند»
# باگِ شناخته‌شده: چکرِ تلگرام اغلب دامنهٔ *.trycloudflare.com را resolve نمی‌کند
# («Failed to resolve host») حتی وقتی تونل کاملاً سالم است. راهِ تضمینی: Polling
# (بدونِ هیچ URL عمومی — رانر مستقیم از api.telegram.org می‌کشد). supervisor
# وقتی وبهوک بعد از چند چرخش هم ست نشد، اینجا را صدا می‌زند؛ هر وقت تلگرام
# قبول کرد، برگشتِ خودکار به webhook انجام می‌شود. مینی‌اپ سالم می‌ماند (DNS کاربر).
# ════════════════════════════════════════════════════════════════════
_RUN_MODE = {"mode": "webhook", "polling_task": None}
_LAST_UPD = {"ts": time.time()}  # V217: زمانِ آخرین تماسِ تلگرام با وبهوک
_WD_TASK = {"t": None}


async def _poll_watchdog():
    """V217 (فرمان مالک): «باتِ هرگز-خاموش-نمی‌ماند» — اگر تلگرام ۳ دقیقه هیچ
    آپدیتی به وبهوک نفرستاد (وبهوکِ گم‌شده / تونلِ خفته / backoff تلگرام)، خودِ بات
    سوییچ می‌کند به Polling که به هیچ تونلی نیاز ندارد. دیگر هرگز خاموش نمی‌ماند."""
    await asyncio.sleep(150)
    while True:
        try:
            if _RUN_MODE["mode"] == "webhook" and _PTB_APP is not None:
                idle = time.time() - _LAST_UPD["ts"]
                if idle > 180:
                    logger.warning(f"🛟 V217: {int(idle)}s هیچ آپدیتی از وبهوک نرسید — سوییچِ خودکار به Polling")
                    print("🛟 هیچ آپدیتی از وبهوک نرسید — Pollingِ خودکار فعال شد؛ بات زنده است!", flush=True)
                    try:
                        await _PTB_APP.bot.delete_webhook(drop_pending_updates=False)
                    except Exception:
                        pass
                    await _PTB_APP.updater.start_polling(drop_pending_updates=True)
                    _RUN_MODE["mode"] = "polling"
                    _LAST_UPD["ts"] = time.time()
        except Exception as _e:
            logger.error(f"🛟 watchdog خطا: {_e}")
        await asyncio.sleep(60)


def _internal_ok(request: Request) -> bool:
    """فقط از خودِ رانر (localhost) + هدرِ سکرتِ وبهوک (اگر تنظیم شده باشد)"""
    host = getattr(getattr(request, "client", None), "host", "") or ""
    if host not in ("127.0.0.1", "::1", "localhost"):
        return False
    _sec = (os.environ.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
    return (not _sec) or request.headers.get("X-Telegram-Bot-Api-Secret-Token") == _sec


@app.post("/internal/poke")
async def _internal_poke(request: Request):
    """V226-تشخیص: تزریقِ مستقیمِ یک آپدیتِ واقعی به Application — جدا از وبهوک/پولر"""
    if not _internal_ok(request):
        raise HTTPException(status_code=403, detail="internal only")
    ptb_app = _PTB_APP
    if ptb_app is None:
        return JSONResponse({"ok": False, "error": "bot starting"}, status_code=503)
    try:
        payload = await request.json()
        update = Update.de_json(payload, ptb_app.bot)
        if update is None:
            return JSONResponse({"ok": False, "error": "de_json None"})
        await ptb_app.process_update(update)
        try:
            _UPD_STATS["n"] += 1
            _UPD_STATS["last"] = "poke:" + ((update.message.text[:30] if (update.message and update.message.text) else "cb"))
        except Exception:
            pass
        return JSONResponse({"ok": True, "processed": True})
    except Exception as _e:
        return JSONResponse({"ok": False, "error": str(_e)[:200]})


@app.get("/internal/mode")
async def _internal_mode(request: Request):
    if not _internal_ok(request):
        raise HTTPException(status_code=403, detail="internal only")
    return JSONResponse({"mode": _RUN_MODE["mode"], "version": BOT_VERSION})


@app.post("/internal/mode")
async def _internal_set_mode(request: Request):
    """{"mode": "polling"} → استارتِ getUpdates | {"mode": "webhook"} → قطعِ polling + setWebhook"""
    if not _internal_ok(request):
        raise HTTPException(status_code=403, detail="internal only")
    body = await request.json()
    mode = (body.get("mode") or "").strip().lower()
    ptb_app = _PTB_APP
    if ptb_app is None:
        return JSONResponse({"ok": False, "error": "bot starting"}, status_code=503)
    global _RUN_MODE
    if mode == "polling" and _RUN_MODE["mode"] != "polling":
        # تلگرام وبهوک را قبول نکرده → خودمان می‌کشیم (تضمینِ دریافتِ آپدیت‌ها)
        await ptb_app.bot.delete_webhook(drop_pending_updates=False)
        await ptb_app.updater.start_polling(drop_pending_updates=True)
        _RUN_MODE["mode"] = "polling"
        logger.warning("🔁 V194.4: Fallback Polling فعال شد (وبهوک توسط تلگرام ست نشد) — بات کامل است!")
        print("🔁 حالتِ Polling فعال شد — بات ۱۰۰٪ کار می‌کند؛ هر وقت تلگرام وبهوک را قبول کند برمی‌گردیم")
    elif mode == "webhook" and _RUN_MODE["mode"] != "webhook":
        # تلگرام بالاخره قبول کرد → برگشتِ تمیز به webhook
        try:
            await ptb_app.updater.stop()
        except Exception:
            pass
        _url = (os.environ.get("TUNNEL_URL") or "").rstrip("/")
        _sec = (os.environ.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
        if _url:
            kw = {"url": _url + "/webhook", "allowed_updates": ["message", "edited_message", "callback_query", "inline_query", "chat_member", "my_chat_member", "chat_join_request", "pre_checkout_query"], "max_connections": 40}
            if _sec:
                kw["secret_token"] = _sec
            d = await ptb_app.bot.set_webhook(**kw)
            _RUN_MODE["mode"] = "webhook" if d else _RUN_MODE["mode"]
            _LAST_UPD["ts"] = time.time()  # V217
            logger.info(f"✅ برگشت به Webhook: {_url}/webhook → {d}")
            print(f"✅ برگشت به حالتِ Webhook: {d}")
        else:
            return JSONResponse({"ok": False, "error": "TUNNEL_URL missing"}, status_code=400)
    return JSONResponse({"ok": True, "mode": _RUN_MODE["mode"]})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT") or 7860))