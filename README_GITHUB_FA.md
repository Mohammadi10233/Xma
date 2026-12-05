# 🏛 امپراطوری فرعونیان — اجرای بات روی GitHub Actions (V194.1)

این نسخه از **Polling** به **Webhook** مهاجرت کرده است:

```
تلگرام ──POST /webhook──▶ تونلِ کلادفلر ──▶ uvicorn (FastAPI, پورت 7860) ──▶ باتِ فرعونی
                                   │
                                   └─ مینی‌اپ:  {tunnel}/miniapp/  (استاتیک، سروِ FastAPI)
```

## 🚀 راه‌اندازی در ۶ قدم

1. **ریپو بساز** (پیشنهاد: **Private** — امن‌تر؛ اگر Public می‌سازی، دیتابیسِ همگام‌شده
   «رمزنگاری‌شده» است و بدونِ سکرتِ DB_PASS قابلِ خواندن نیست، ولی کدت با توکنِ داخلِ
   `config.py` برای همه دیده می‌شود → توکن از کد «همین حالا» پاک شده — config.py خالی است و همه‌چیز از Secret می‌آید).
2. **سکرت‌ها** ← `Settings → Secrets and variables → Actions → New repository secret`:
   | Secret | مقدار | توضیح |
   |---|---|---|
   | `BOT_TOKEN` | توکن بات (از @BotFather) | وارک‌فلو و `bot.py` اول از محیط می‌خوانند |
   | `DB_PASS` | یک عبارتِ طولانیِ تصادفی | کلیدِ رمزِ دیتابیس — **هرگز عوضش نکن** چون اسنپ‌شات‌های قبلی باز نمی‌شوند! |
   | `TELEGRAM_WEBHOOK_SECRET` | (اختیاری) عبارتِ تصادفی | اگر بگذاری، تلگرام هدرِ secret می‌فرستد و /webhook فقط همان را قبول می‌کند |
3. **وارک‌فلو** ← تبِ `Actions` ← `Pharaoh Bot Runtime` ← `Run workflow` (اجرای دستیِ اول).
4. **چکِ سلامت**: داخلِ لاگِ جاب، خطِ `🌐 تونل: https://xxxx.trycloudflare.com` و
   `✅ setWebhook موفق` را ببین. بات آنلاین است — تلگرام تا سقفِ جاب (۳۵۵ دقیقه) آپدیت‌ها
   را به همین آدرس می‌فرستد.
5. **دیتابیس**: هر ۱۰ دقیقه یک اسنپ‌شاتِ **رمزشده** (AES-256-CBC/PBKDF2) روی
   `Releases → runtime-db → db.enc` گذاشته می‌شود؛ اجرای بعدی اول آن را restore می‌کند →
   حداکثرِ ۱۰ دقیقه دیتا بین اجراها در خطر است، نه همه‌چیز!
6. **مینی‌اپ**: آدرسِ تونل در `miniapp/public_url.txt` نوشته می‌شود → دکمهٔ
   «🏛 ورود به مینی‌اپ فرعون» خودکار به آدرسِ `{tunnel}/miniapp/` می‌رود.

## ⏱ چرا هر ۵ ساعت خاموش/روشن می‌شود؟

- رانرِ گیت‌هاب‌ها **۶ ساعت** سقفِ هر جاب دارد؛ پس جابِ ما **۳۵۵ دقیقه** کار می‌کند و
  بعدش `cron: 0 */5 * * *` (هر ۵ ساعت) اجرای تازه را بالا می‌آورد — دو اجرا همزمان نمی‌شوند
  (`concurrency: cancel-in-progress` قبلی را می‌کشد و setWebhook آپدیت‌ها را به اجرای
  تازه می‌فرستد) → **قطعیِ زیرِ ~۱ دقیقه**، مثل یک ری‌استارتِ عادی.
- ⚠️ اگر ریپو **۶۰ روز** هیچ activity (کامیت/استار/ایسو) نداشته باشد، گیت‌هاب وارک‌فلوی
  زمان‌بندی‌شده را **خودکار خاموش** می‌کند — هر ماه یک بار چیزی commit کن.

## 💰 هزینه

| ریپو | قیمت رانر | مینیت در ماه (۲۴/۷) |
|---|---|---|
| **Public** | **رایگان و نامحدود** (رسمیِ docs) | $0 |
| Private | ۲۰۰۰ دقیقهٔ رایگان + مابقی ~$0.008/دقیقه | ~۴۳٫۲۰۰ دقیقه → حدود **$330/ماه** ❌ |

## 🖥 مشخصات رانر (ubuntu-latest)

- رانرِ استانداردِ لینوکس: **۲ هسته / ۸GB رم** (برای ریپوی خصوصی) — ریپوی **پابلیک**:
  **۴ هسته / ۱۶GB رم** و رایگان
- دیسک ~۱۴GB، شبکه ۷۰kbps حداقل — برای باتِ ما (SQLite + چند ده همزمانی) کاملاً کافی
- هر اجرا: checkout + pip install (~۱.۵ دقیقه) → بات تا ۵ ساعت و ۵۵ دقیقه کار می‌کند

## 🧰 فایل‌های دیپلوی

| فایل | کار |
|---|---|
| `bot.py` | `app = FastAPI(...)` + `POST /webhook` + `GET /health` + mountِ `/miniapp` — بدونِ Polling |
| `deploy/tunnel_url.py` | از لاگِ کلادفلر `https://xxx.trycloudflare.com` را درمی‌آورد + `miniapp/public_url.txt` |
| `deploy/set_webhook.py` | `setWebhook` به `{tunnel}/webhook` (با `--dry-run` برای تستِ امن) |
| `deploy/db_sync.py` | `restore` / `snapshot` دیتابیسِ رمزشده روی Releaseِ `runtime-db` |
| `deploy/supervisor.py` | uvicorn را بالا می‌آورد، هر ۳۰ثانیه `/health` چک، هر ۱۰دقیقه snapshot |
| `Dockerfile` | `python:3.10-slim` + `EXPOSE 7860` + `CMD uvicorn bot:app` (اختیاری — برای خودت) |
| `.github/workflows/deploy.yml` | cron هر ۵ ساعت + کلادفلر + setWebhook + supervisor |

## 🐳 اجرای محلی/سرور با Docker

```bash
docker build -t pharaoh-bot .
docker run -d --name pharaoh \
  -e BOT_TOKEN="123:ABC" \
  -e TELEGRAM_WEBHOOK_SECRET="my-secret" \
  -p 7860:7860 pharaoh-bot
# سپس webhook را یک بار دستی ست کن (روی دامنه/تونلِ خودت):
python deploy/set_webhook.py https://your-domain --dry-run   # اول تست
python deploy/set_webhook.py https://your-domain
```

## 🔁 برگشت به Polling محلی

`bot.py` دیگر Polling ندارد؛ برای اجرای محلیِ قدیمی، `V193` (پوشهٔ قبل) را نگه دار —
یا محلی هم با تونلِ دستی اجرا کن:

```bash
cloudflared tunnel --url http://localhost:7860 &   # آدرس را از لاگ بردار
python deploy/tunnel_url.py cloudflared.log        # public_url.txt ست می‌شود
python deploy/set_webhook.py https://xxx.trycloudflare.com
uvicorn bot:app --host 0.0.0.0 --port 7860
```
