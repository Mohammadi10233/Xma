#!/data/data/com.termux/files/usr/bin/bash
# V127: لانچر امن بات - جلوگیری از اجرای دوباره + نصب وابستگی‌ها
cd "$(dirname "$0")" || exit 1

echo "𓋾 Pharaoh Empire launcher..."

# کشتن نسخه‌های قبلی (علت رایج «هیچ دکمه‌ای کار نمی‌کنه»: دو بات همزمان!)
pkill -f "python bot.py" 2>/dev/null && {
    echo "𓎚 نسخهٔ قبلی بات بسته شد - ۳ ثانیه صبر..."
    sleep 3
}

# نصب وابستگی‌ها در صورت نبود
python -m pip install -q -r requirements.txt 2>/dev/null

# اجرا با لاگ
mkdir -p logs
echo "𓇳 شروع بات... (Ctrl+C برای توقف)"
python bot.py 2>&1 | tee -a "logs/bot_$(date +%Y%m%d).log"
