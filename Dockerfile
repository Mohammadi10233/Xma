# V194.1 — امپراطوری فرعونیان — ایمیج اجرایی بات (Webhook mode)
# ساخت:  docker build -t pharaoh-bot .
# اجرا:  docker run -e BOT_TOKEN="123:ABC" -p 7860:7860 pharaoh-bot
FROM python:3.10-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=7860

WORKDIR /app

# openssl برای رمزنگاریِ اسنپ‌شاتِ دیتابیس (db_sync) + curl برای سلامت‌سنجی
RUN apt-get update && apt-get install -y --no-install-recommends openssl curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ساختار پوشه‌ها حفظ می‌شود (bot.py، handlers/، utils/، miniapp/، deploy/، ...)
COPY . .

EXPOSE 7860

# سرور Webhook: تلگرام → POST /webhook | مینی‌اپ → /miniapp | سلامت → /health
CMD ["uvicorn", "bot:app", "--host", "0.0.0.0", "--port", "7860"]
