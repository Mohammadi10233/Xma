# -*- coding: utf-8 -*-
"""V181 موج ۳۰ — کیبوردهای سیستم‌های منتقل‌شده (موجودیت/تکامل/باغ/شکار)
کیبوردهای تازهٔ فانی موج ۳۰."""
from utils.keyboards import KB, IKB, COLOR_BLUE, COLOR_GREEN, COLOR_RED, COLOR_YELLOW


def entity_race_menu_kb(race=None, level=1):
    """منوی موجودیت — گیت: انتخاب از سطح ۳۰ فانی (فرمان مالک V181)"""
    if race:
        rows = [
            [IKB("🏹 شکار انفرادی", "hunt_menu", COLOR_GREEN),
             IKB("🛒 فروشگاه موجودیت", "erace_shop", COLOR_GREEN)],
            [IKB("🧬 تکامل موجودیت", "entity_evolution", COLOR_RED),
             IKB("ℹ️ توانایی‌های من", "erace_info", COLOR_BLUE)],
        ]
        if race == "vampire":
            # V155 (پیشنهاد 17+20): تابوت + انبار خون — مخصوص خون‌آشام‌ها
            rows.append([IKB("🌊 خواب ابدی", "esleep_menu", COLOR_BLUE),
                         IKB("🩸 انبار خون", "eblood_menu", COLOR_RED)])
        if race == "wizard":
            # V181: پک‌های انرژی در فروشگاه فانی — دستهٔ «موجودیت»
            rows.append([IKB("🛒 پک‌های انرژی (فروشگاه)", "shop_menu", COLOR_GREEN)])
        rows.append([IKB("🔙", "main_menu", COLOR_BLUE)])
        return KB(rows)
    if level >= 30:
        return KB([
            [IKB("🐺 گرگینه می‌شوم", "erace_choose_werewolf", COLOR_RED),
             IKB("🦇 خون‌آشام می‌شوم", "erace_choose_vampire", COLOR_RED)],
            [IKB("🧙 جادوگر می‌شوم", "erace_choose_wizard", COLOR_YELLOW),
             IKB("🏹 شکارچی می‌شوم (۵ نفر)", "erace_choose_hunter", COLOR_RED)],
            [IKB("🐫 مسافر — به زودی…", "erace_traveler_teaser", COLOR_YELLOW)],
            [IKB("ℹ️ تفاوت‌ها", "erace_info", COLOR_BLUE)],
            [IKB("🔙", "main_menu", COLOR_BLUE)],
        ])
    return KB([
        [IKB("ℹ️ تفاوت‌ها", "erace_info", COLOR_BLUE)],
        [IKB("🔙", "main_menu", COLOR_BLUE)],
    ])


def entity_race_confirm_kb(race):
    return KB([
        [IKB("✅ قبول نهایی (دائمی!)", f"erace_confirm_{race}", COLOR_RED)],
        [IKB("🔙", "entity_race_menu", COLOR_BLUE)],
    ])


def entity_race_shop_kb(race, items, level=1):
    rows = []
    row = []
    for it in items:
        price = it.get("price_gold")
        label = f"{it['name']} — {price}💰" if price else f"{it['name']} — {it.get('price', 0)}🪨"
        row.append(IKB(label, f"erace_buy_{it['key']}", COLOR_GREEN))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([IKB("🔙", "entity_race_menu", COLOR_BLUE)])
    return KB(rows)


def entity_evolution_kb(race=None, evolved=False, level=1):
    """منوی تکامل — گیت ۴۵ فانی (فرمان مالک V181)"""
    if evolved:
        return KB([[IKB("🔙", "entity_race_menu", COLOR_BLUE)]])
    can = race and level >= 45
    rows = []
    if can:
        rows.append([IKB("🧬 تکامل می‌کنم!", "entity_evolve_go", COLOR_RED)])
    rows.append([IKB("🔙", "entity_race_menu", COLOR_BLUE)])
    return KB(rows)
