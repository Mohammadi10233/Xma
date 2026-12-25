# طراحی موج ۳۰ — V181 «مرگ دنیای جاویدان و تولد فانیِ ۷۰ سطحی»

فرمان مالک: دنیای جاویدان کلاً حذف؛ فانی ۷۰ سطح؛ فقط ۴ چیز جاویدان به فانی منتقل می‌شود.

## ۱. اصول
- یک دنیا: فانی. هر ارجاع `eternal`/«جاویدان» از کد/DB/مینی‌اپ صفر می‌شود (گیت تست: grep=0).
- قرمز-لاین مینی‌اپ (game_m.html، game_sands.html، three.min.js) دست‌نخورده.
- مهاجرت عادلانه: هر کاربر با ردیف جاویدان → سطح فانی max(فعلی، ۲۰) + ۲٬۰۰۰٬۰۰۰ طلا + تبدیل دارایی‌ها + DM عذرخواهی رسمی.

## ۲. پیکربندی (config.py)
- حذف: ETERNAL_ENTRY/PACT، ETERNAL_SCORE/ETERNAL_LB_، ETERNAL_BUILDING/MAAT، ETERNAL_SHOP/ cats، ETERNAL_REALM*، ETERNAL_SHADOW*، CURRENCY_VALUES، متن جاویدانی توضیحات بات.
- جدید: ENTITY_LEVEL_REQ=30، ENTITY_EVOLVE_LEVEL=45، ENTITY_HUNT_* (عین اعداد شکار قبلی)، GARDEN_GATE_LEVEL=10.
- باغ (فانی): کرت‌ها (10→2),(20→4),(30→7),(45→10),(60→15)؛ حوض فقط با طلا (۱۰۰ طلا هر ۱٪)؛ ارتقاء حوض 300k طلا؛ فروشگاه باغ: تخم گندم 50k / تخم علف 90k / ریشه انار 890k / آفت‌کش 60k؛ فروش هم‌ارز ارزشی قبلی فقط طلا.
- دانه انگور: جوایز نبرد فانی (سطح ۸+، ۱۵-۲۵٪).

## ۳. جدول ارزها (مهاجرت + پورت)
| جاویدان | فانی |
|---|---|
| طلا eternal_users | طلا (1:1) |
| سیاه‌نما (ارزش 495) | طلا ×990 |
| سنگ الهی (7) | سنگ ×14 |
| اعتبار الهی (25) | اعتبار ×50 |
| درخت (5) | گندم ×10 |
| آب (56) | طلا ×112 |
| هوا (79) | طلا ×158 |
| آتش (96) | طلا ×192 |

ضریب‌ها = ارزش‌حفظی (ارزش/0.5). پورت‌ها: جوایز شکار/گاز/جادو → طلا/گندم/سنگ/چوب/XP فانی + خون.

## ۴. دیتابیس (db.py)
- MAX_PLAYER_LEVEL=70؛ LEVEL_XP_TABLE +21..70 (ادامهٔ منحنی، ~۶-۱۰٪ رشد هر سطح، گرد به ۱۰).
- FEATURE_LEVEL_REQUIREMENTS: garden_menu=10، hunt_menu=30، entities_menu=30، evolution_menu=45.
- جدول‌های جدید: entity_users (بدون ارزهای جاویدانی؛ race + hunt fields)، entity_wizards/spells/race_items/evolutions/bites/wolf_wounds/sleep/blood_bank/compulsions، garden/garden_plots/garden_sick، hunt_log، mortal_periods/mortal_scores.
- migrate_v181: کپی از جدول‌های legacy (eternal_*) با نگاشت ستون‌ها → DROP؛ مهاجرت کاربران + mortal_migration_log برای DM.

## ۵. پورت ماژول‌ها
| جدید | از | تغییرات کلیدی |
|---|---|---|
| handlers/garden.py | eternal_garden.py | ارز→فانی، گیت ۱۰، حوض طلا-تنها، فرمان /garden، دکمه در «دیگر» |
| handlers/entities.py | eternal_races+evolution+data | گیت ۳۰/۴۵ با player_level؛ منو در «پیشرفته»؛ جوایز فانی |
| handlers/entity_bite.py (+events) | eternal_bite(+events) | هدف/مهاجم فانی؛ ارز→فانی |
| handlers/entity_wizard.py (+events) | eternal_wizard(+events) | همان |
| handlers/entity_blood.py | eternal_blood | زخم/خواب/انبار خون — ارز→فانی |
| handlers/entity_compulsion.py | eternal_compulsion | هزینه اعتبار فانی |
| handlers/leaderboard.py | eternal_leaderboard | فقط بخش فانی (mortal_*) + دورهٔ ۳۰ روزه |
| handlers/entity_common.py | eternal.py (قطعات) | get_display_name + announce گروه اصلی + night |

## ۶. حذفیات کامل (فایل)
admin_eternal، eternal، eternal_book، eternal_buildings، eternal_data، eternal_duel، eternal_leaderboard (بعد از پورت)، eternal_maat، eternal_profile، eternal_races (بعد از پورت)، eternal_shadow+shadow_powers، eternal_shop، eternal_titles، eternal_v163، eternal_bite/blood/compulsion/evolution/garden/wizard/wizard_events/bite_events (بعد از پورت)، economy_value، utils/eternal_keyboards.py، miniapp/features_v162.py (اگر فقط v163)، miniapp/v163_convert.py، imgهای eternal.

## ۷. ادغام‌های ظریف
- common.py /start: شاخهٔ جاویدان حذف — همه فانی.
- medical.py: معافیت جاویدان حذف.
- pharaoh_card.py: فقط فانی (طلا+سنگ)؛ طرح «نیل جاویدان» → «نیل آبی».
- battle.py: is_calm_locked از entity_compulsion؛ امتیاز برد از leaderboard؛ دانهٔ انگور.
- build.py: mortal_collect_score از leaderboard.
- shadows.py: شاخهٔ سایهٔ جاویدان حذف.
- admin.py: دکمهٔ «دنیای جاویدان» حذف — پنل ادمین تک‌دنیایی.
- sepaat_law.py: معافیت جاویدان حذف؛ پیشوندهای مجاز جدید.
- v95_features.py: پیام سطح ۲۰ بازنویسی + ۳۰/۴۵/۶۰/۷۰.
- utils/keyboards.py: دکمهٔ جاویدان حذف؛ «🏹 شکار» صفحهٔ اصلی (۳۰)؛ «🌱 باغ فرعون» در «دیگر» (۱۰)؛ «🧬 موجودیت» در «پیشرفته» (۳۰).
- bot.py: ایمپورت‌ها/کالبک‌ها/فرمان‌ها/جاب‌ها/هوک‌ها؛ گاز/جادو/اجبار ریپلای حفظ؛ job باغ (مصرف آب ساعتی + تورم ۴۸ ساعته) + خون ساعتی موجودیت؛ DM مهاجرت در boot.

## ۸. مینی‌اپ
- webapi.py: فقط اندپوینت‌های فانی + باغ/شکار/موجودیت؟ → فاز ۱ فقط پاکسازی (باغ/موجودیت/شکار فقط در بات — اپ بعداً).
- index.html: حذف تب‌ها/سوییچر جاویدان؛ ۱۲ دروازهٔ فانی + ۲ بازی حفظ.
- حذف کامل ردپا از features_v162.py (حذف فایل) و imgهای eternal.

## ۹. پیام عذرخواهی مهاجرت (DM)
سطح ۲۰ + ۲M طلا + تبدیل دارایی + توضیح گیت‌های جدید (۳۰/۴۵/۱۰).

## ۱۰. تست (gates)
compile all؛ grep صفر ردپا؛ سناریوها: مهاجرت، XP 21-70، گیت‌های ۱۰/۳۰/۴۵، باغ کاشت/آبیاری/برداشت/فروش/آفت، موجودیت انتخاب/شکار/تکامل، گاز/جادو/اجبار/خون، لیدربورد فانی، منوها بدون دکمهٔ مرد، مینی‌اپ بدون اندپوینت جاویدانی، اجرای زندهٔ بات + Chromium روی اپ.
