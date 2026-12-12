# -*- coding: utf-8 -*-
"""V194.4 — سرپرستِ اجرا داخلِ وارک‌فلو (foreground) — خودترمیمِ چهارلایه

• هر ۳۰ ثانیه: چکِ سلامتِ uvicorn (GET /health، پورت 7860) — مُرده بود → دوباره بالا
• هر ۳۰ ثانیه: چکِ حیاتِ cloudflared — مُرده بود → تونلِ «تازه» + URL جدید +
  setWebhook خودکار + آپدیتِ آدرسِ مینی‌اپ (public_url.txt)
• هر ۲ دقیقه: setWebhook --ensure — اگر تلگرام وبهوک را نگرفته باشد خودش ست می‌کند
• بعد از ۳ شکستِ پیاپی: چرخشِ تونل (سبدومینِ تازه = کشِ DNS تمیز)
• ★ V194.4: بعد از ۲ چرخشِ ناموفق هم → «فال‌بکِ Polling»: بات مستقیم getUpdates
  می‌کشد (هیچ URL عمومی نمی‌خواهد!) → تضمینِ مطلقِ «باتِ هرگز-کِر-نمی‌ماند» —
  باگِ شناخته‌شده: چکرِ تلگرام اغلب *.trycloudflare.com را resolve نمی‌کند؛
  هر وقت قبول کرد، خودکار برمی‌گردیم به webhook. مینی‌اپ سالم می‌ماند (DNS کاربر).
• هر ۱۰ دقیقه: اسنپ‌شاتِ رمزشدهٔ دیتابیس → Release
قراردادِ خاموشی: SIGTERM (لغوِ جاب) → آخرین اسنپ‌شات روی Release موجود است."""
import os
import signal
import subprocess
import sys
import time
import urllib.request

import requests

PORT = os.environ.get("PORT") or "7860"
SNAP_EVERY = int(os.environ.get("SNAPSHOT_EVERY_MIN") or 10)
ENSURE_EVERY = int(os.environ.get("WEBHOOK_ENSURE_EVERY_SEC") or 120)
ROTATE_AFTER = int(os.environ.get("WEBHOOK_ROTATE_AFTER") or 3)  # شکستِ پیاپیِ ensure → تونلِ تازه
URL = f"http://127.0.0.1:{PORT}/health"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

stop = False


def _sigterm(_s, _f):
    global stop
    stop = True


signal.signal(signal.SIGTERM, _sigterm)
signal.signal(signal.SIGINT, _sigterm)


def healthy():
    try:
        with urllib.request.urlopen(URL, timeout=8) as r:
            return r.status == 200
    except Exception:
        return False


def start_uvicorn():
    # دقیقاً همان فرمانِ نهایی: uvicorn bot:app --host 0.0.0.0 --port 7860
    print("▶️ uvicorn bot:app --host 0.0.0.0 --port 7860 بالا می‌آید...")
    return subprocess.Popen(
        ["uvicorn", "bot:app", "--host", "0.0.0.0", "--port", str(PORT)],
        cwd=ROOT, stdout=open("/tmp/bot_uvicorn.log", "ab"), stderr=subprocess.STDOUT)


def tunnel_alive(cf_proc, cf_pid):
    if cf_proc is not None:
        return cf_proc.poll() is None
    if cf_pid:
        try:
            os.kill(cf_pid, 0)
            return True
        except (ProcessLookupError, PermissionError):
            return False
    return False


def get_tunnel_url(log, timeout=90):
    try:
        r = subprocess.run([sys.executable, os.path.join(ROOT, "deploy", "tunnel_url.py"), log],
                           capture_output=True, text=True, timeout=timeout)
        u = (r.stdout or "").strip()
        return u if u.startswith("https://") else None
    except Exception as e:
        print(f"   ↳ tunnel_url خطا: {e}", flush=True)
        return None


# ═══ V202-NGROK: دامنهٔ ثابتِ رایگان (فرمان مالک) ═══
NGROK_DOMAIN = (os.environ.get("NGROK_DOMAIN") or "").strip()
NGROK_TOKEN = (os.environ.get("NGROK_AUTHTOKEN") or "").strip()


def ngrok_alive():
    """تونلِ ثابتِ ngrok زنده است؟ هر پاسخِ HTTP (حتی 502ِ بک‌اندِ خاموش) یعنی لبه زنده است"""
    if not NGROK_DOMAIN:
        return False
    try:
        requests.get(f"https://{NGROK_DOMAIN}/api/health",
                     headers={"ngrok-skip-browser-warning": "1"}, timeout=15)
        return True
    except Exception:
        return False


def start_ngrok():
    """ngrok با «همان» دامنهٔ ثابت بالا می‌آید — URL هرگز عوض نمی‌شود"""
    subprocess.run(["pkill", "-f", "ngrok http"], capture_output=True)
    subprocess.Popen(["ngrok", "http", str(PORT), f"--url=https://{NGROK_DOMAIN}",
                      "--log", "/tmp/ngrok.log", "--log-format", "logfmt"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=ROOT)
    time.sleep(8)


def main():
    proc = start_uvicorn()
    last_snap = 0.0
    last_ensure = 0.0
    total_fails = 0
    polling_on = False
    t0 = time.time()

    def set_bot_mode(mode):
        """سوییچِ حالتِ دریافتِ آپدیت‌ها در بات (polling/webhook) از طریقِ روتِ داخلی"""
        hdrs = {}
        _sec = (os.environ.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
        if _sec:
            hdrs["X-Telegram-Bot-Api-Secret-Token"] = _sec
        try:
            r = requests.post(f"http://127.0.0.1:{PORT}/internal/mode",
                              json={"mode": mode}, headers=hdrs, timeout=30)
            print(f"   ↳ mode→{mode}: HTTP {r.status_code} {r.text[:120]}", flush=True)
            return r.status_code == 200
        except Exception as e:
            print(f"   ↳ mode→{mode} خطا: {e}", flush=True)
            return False

    # --- وضعیتِ تونل: cloudflared در استپِ قبلِ وارک‌فلو بالا آمده — صاحبش را پیدا کن
    cf_proc, cf_pid = None, None
    pg = subprocess.run(["pgrep", "-f", "cloudflared tunnel"], capture_output=True, text=True)
    pids = [int(x) for x in (pg.stdout or "").split() if x.strip().isdigit()]
    if pids:
        cf_pid = pids[0]
        print(f"🌍 cloudflared بیرونی پیدا شد (pid {cf_pid}) — زیرِ نظرم")
    tunnel_url = (os.environ.get("TUNNEL_URL") or "").strip() or None
    if not tunnel_url:
        # استپِ وارک‌فلو URL نداد؟ شاید فقط کند بود — از لاگِ استاندارد بخوان
        tunnel_url = get_tunnel_url("/tmp/cloudflared.log", timeout=45) or None
        if tunnel_url:
            print(f"🌐 URL از لاگِ استاندارد: {tunnel_url}", flush=True)
    if NGROK_DOMAIN and NGROK_TOKEN:
        # V202: ngrok ثابت — URL همیشه یکی است؛ فقط سلامتِ لبه را چک کن
        tunnel_url = f"https://{NGROK_DOMAIN}"
        os.environ["TUNNEL_URL"] = tunnel_url
        if not ngrok_alive():
            start_ngrok()
        print(f"🚇 ngrok ثابت فعال: {tunnel_url}", flush=True)
    tunnel_n = 0
    no_url_cycles = 0

    def restart_tunnel(reason):
        """تونلِ تازه (سبدومینِ تازه = رکوردِ DNS تازه = بدونِ کشِ مسموم) + setWebhook"""
        nonlocal cf_proc, cf_pid, tunnel_url, tunnel_n
        tunnel_n += 1
        print(f"🔄 [{(time.time() - t0) / 60:5.1f}m] {reason} — تونلِ تازه #{tunnel_n}...", flush=True)
        if NGROK_DOMAIN and NGROK_TOKEN:
            # V202: ngrok — همان دامنهٔ ثابت، بدونِ نگرانیِ DNS/کش
            start_ngrok()
            tunnel_url = f"https://{NGROK_DOMAIN}"
            os.environ["TUNNEL_URL"] = tunnel_url
            time.sleep(5)
            r = subprocess.run([sys.executable, os.path.join(ROOT, "deploy", "set_webhook.py"),
                                tunnel_url, "--force"], capture_output=True, text=True,
                               env={**os.environ, "WEBHOOK_INITIAL_DELAY": "10",
                                    "WEBHOOK_RETRY_MAX": "5"})
            print(f"   ↳ ngrok + وبهوک: {((r.stdout or r.stderr or '').strip())[:180]}", flush=True)
            return
        try:
            if cf_proc is not None:
                cf_proc.terminate()
        except Exception:
            pass
        try:
            if cf_pid:
                os.kill(cf_pid, signal.SIGTERM)
        except Exception:
            pass
        cf_pid = None
        log = f"/tmp/cloudflared_{tunnel_n}.log"
        cf_proc = subprocess.Popen(["cloudflared", "tunnel", "--url", f"http://localhost:{PORT}",
                                    "--logfile", log],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        new_url = get_tunnel_url(log)
        if new_url:
            tunnel_url = new_url
            os.environ["TUNNEL_URL"] = tunnel_url
            print(f"🌐 تونلِ جدید: {tunnel_url}", flush=True)
            time.sleep(15)  # زمان برای انتشارِ رکوردِ DNS (ضدِ کشِ NXDOMAIN)
            r = subprocess.run([sys.executable, os.path.join(ROOT, "deploy", "set_webhook.py"),
                                tunnel_url, "--force"], capture_output=True, text=True,
                               env={**os.environ, "WEBHOOK_INITIAL_DELAY": "15",
                                    "WEBHOOK_RETRY_MAX": "5"})
            out = (r.stdout or r.stderr or "").strip().replace("\n", " | ")
            print(f"   ↳ {out[:220]}", flush=True)
        else:
            print("❌ URL تونلِ تازه در لاگ پیدا نشد — دورهٔ بعد دوباره", flush=True)

    print(f"🧭 supervisor V194.4 شروع شد — snapshot هر {SNAP_EVERY} دقیقه، "
          f"وبهوکِ خودترمیم هر {ENSURE_EVERY}s، چرخشِ تونل بعد از {ROTATE_AFTER} شکست، فال‌بکِ Polling بعد از {ROTATE_AFTER * 2}")

    while not stop:
        time.sleep(30)
        mins = (time.time() - t0) / 60

        # ---------- ۱) سلامتِ uvicorn (بات) ----------
        if not healthy():
            print(f"💀 [{mins:5.1f}m] uvicorn پاسخ نمی‌دهد — ری‌استارت...", flush=True)
            try:
                proc.terminate()
                proc.wait(timeout=15)
            except Exception:
                proc.kill()
            time.sleep(5)
            proc = start_uvicorn()
            continue

        # ---------- ۲) واتچ‌داگِ تونل (ngrok ثابت / کلادفلرِ چرخان) ----------
        if NGROK_DOMAIN and NGROK_TOKEN:
            if not ngrok_alive():
                restart_tunnel("ngrok پاسخ نمی‌دهد")
        elif not tunnel_alive(cf_proc, cf_pid):
            restart_tunnel("cloudflared مُرد")

        # ---------- ۲.۵) اگر هیچ URLی نداریم (تونل نیامده) → تلاشِ تازه + فال‌بکِ مطلق
        if not tunnel_url:
            no_url_cycles += 1
            if no_url_cycles % 2 == 0:
                restart_tunnel("بدونِ URL — تونلِ تازه")
            if no_url_cycles >= 8 and not polling_on:
                print("🛟 بعد از ۸ دوره هیچ تونلی نیامد — فال‌بکِ Polling (بدونِ مینی‌اپ)", flush=True)
                if set_bot_mode("polling"):
                    polling_on = True

        # ---------- ۳) وبهوکِ خودترمیم (--ensure) + فال‌بکِ Polling ----------
        if tunnel_url and time.time() - last_ensure >= ENSURE_EVERY:
            last_ensure = time.time()
            # V217: اگر بات در حالتِ Polling است، وبهوک را دست نزن (جلوگیری از 409)
            _skip = False
            try:
                _hdrs = {}
                _sec = (os.environ.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
                if _sec:
                    _hdrs["X-Telegram-Bot-Api-Secret-Token"] = _sec
                _mr = requests.get(f"http://127.0.0.1:{PORT}/internal/mode", headers=_hdrs, timeout=8).json()
                if (_mr or {}).get("mode") == "polling":
                    print(f"✅ [{mins:5.1f}m] بات با Polling زنده است — وبهوک دست نمی‌خورد", flush=True)
                    total_fails = 0
                    _skip = True
            except Exception:
                pass
            if not _skip:
                # V217: --force هر ۲ دقیقه — ریسِتِ backoff تلگرام؛ ستِ تکراری بی‌خطر است
                r = subprocess.run([sys.executable, os.path.join(ROOT, "deploy", "set_webhook.py"),
                                    tunnel_url, "--force"], capture_output=True, text=True,
                                   env={**os.environ, "WEBHOOK_INITIAL_DELAY": "0",
                                        "WEBHOOK_RETRY_MAX": "2"})
                out = (r.stdout or r.stderr or "").strip().replace("\n", " | ")
                if "ناموفق ماند" in out:
                    total_fails += 1
                    print(f"🔁 [{mins:5.1f}m] ensure شکست #{total_fails}: {out[:180]}", flush=True)
                    if total_fails == ROTATE_AFTER:
                        restart_tunnel("کشِ نامیزبانِ DNS روی این سبدومین")
                    elif total_fails >= ROTATE_AFTER * 2 and not polling_on:
                        # تلگرام با این تونلِ Quick هم وبهوک را قبول نکرد → فال‌بکِ تضمینی
                        print("🛟 تلگرام وبهوک را بعد از ۲ چرخش هم قبول نکرد — فال‌بکِ Polling فعال می‌شود", flush=True)
                        if set_bot_mode("polling"):
                            polling_on = True
                elif "موفق" in out:
                    total_fails = 0
                    if polling_on:
                        print("✅ تلگرام وبهوک را قبول کرد — برگشت از Polling به Webhook...", flush=True)
                        if set_bot_mode("webhook"):
                            polling_on = False
                    else:
                        print(f"✅ [{mins:5.1f}m] وبهوک ست شد", flush=True)
                elif (not out) and polling_on:
                    # وبهوک سالم است ولی بات هنوز polling می‌کشد → برگشت به webhook
                    print("✅ وبهوک سالم — برگشت از Polling به Webhook...", flush=True)
                    if set_bot_mode("webhook"):
                        polling_on = False
                # خروجیِ خالی و polling خاموش = همه‌چیز سالم — بی‌صدا

        # ---------- ۴) اسنپ‌شاتِ دیتابیس ----------
        if time.time() - last_snap >= SNAP_EVERY * 60:
            last_snap = time.time()
            r = subprocess.run([sys.executable, os.path.join(ROOT, "deploy", "db_sync.py"), "snapshot"],
                               capture_output=True, text=True)
            print(f"💾 [{mins:5.1f}m] snapshot: {(r.stdout or r.stderr or '').strip()[:120]}", flush=True)

    print("👋 supervisor خاموش شد (SIGTERM) — آخرین اسنپ‌شات روی Release موجود است")
    try:
        proc.terminate()
        proc.wait(timeout=15)
    except Exception:
        proc.kill()


if __name__ == "__main__":
    main()
