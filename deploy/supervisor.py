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
import shutil
import signal
import subprocess
import sys
import time
import urllib.request

import requests

PORT = os.environ.get("PORT") or "7860"
SNAP_EVERY = int(os.environ.get("SNAPSHOT_EVERY_MIN") or 10)
ENSURE_EVERY = int(os.environ.get("WEBHOOK_ENSURE_EVERY_SEC") or 30)  # V220: کیپ‌الایوِ ۳۰ ثانیه‌ای ضدِ شبحِ پولینگ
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


BOT_VERSION_TAG = None  # در main() از env می‌آید


MY_RUN_ID = os.environ.get("GITHUB_RUN_ID") or "local"


def ngrok_state():
    """V219.1: وضعیتِ دامنه با شناسهٔ ران — همان نسخه ولی رانِ دیگر = شبح!"""
    if not NGROK_DOMAIN:
        return "disabled", None
    try:
        r = requests.get(f"https://{NGROK_DOMAIN}/api/health",
                         headers={"ngrok-skip-browser-warning": "1"}, timeout=15)
        if r.status_code != 200:
            return "free", None  # لبه پاسخِ بک‌اند نمی‌دهد (offline) → قابلِ تصاحب
        try:
            j = r.json() or {}
        except Exception:
            j = {}
        ver = j.get("version") or "?"
        rid = str(j.get("run_id") or "?")
        if str(MY_RUN_ID) != "local" and rid != str(MY_RUN_ID):
            return "ghost", f"{ver}/{rid}"
        return "ours", f"{ver}/{rid}"
    except Exception:
        return "free", None


def ngrok_alive():
    """سازگاریِ قدیمی — فقط برایِ چکِ لبه"""
    st, _ = ngrok_state()
    return st in ("ours", "ghost")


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
    import urllib.request as _u
    def _health_version(timeout=15):
        try:
            _rq = _u.Request(f"https://{NGROK_DOMAIN}/api/health",
                             headers={"ngrok-skip-browser-warning": "1"}) if NGROK_DOMAIN else None
            if not _rq:
                return None
            with _u.urlopen(_rq, timeout=timeout) as _r:
                return (_u_addjson(_r) or {}).get("version")
        except Exception:
            return None

    def _u_addjson(r):
        try:
            import json as _j
            return _j.loads(r.read().decode())
        except Exception:
            return {}

    # V219.2: مدلِ دو-تونلی — بازویِ دوم (کلادفلرِ Quick از استپِ وارک‌فلو) همیشه در دسترس
    cf_url = (os.environ.get("CF_TUNNEL_URL") or "").strip()
    if cf_url:
        print(f"🌐 بازویِ دومِ کلادفلر از وارک‌فلو: {cf_url}", flush=True)

    def activate_tunnel(url, tag):
        """تونلِ فعال: وبهوک + api_base — بازگشتِ موفقیت"""
        nonlocal tunnel_url
        tunnel_url = url
        os.environ["TUNNEL_URL"] = url
        time.sleep(10)
        r1 = subprocess.run([sys.executable, os.path.join(ROOT, "deploy", "set_webhook.py"),
                             url, "--force"], capture_output=True, text=True,
                            env={**os.environ, "WEBHOOK_INITIAL_DELAY": "10", "WEBHOOK_RETRY_MAX": "5"})
        r2 = subprocess.run([sys.executable, os.path.join(ROOT, "deploy", "tunnel_url.py"),
                             "/tmp/cf_always.log"], capture_output=True, text=True,
                            env={**os.environ, "TUNNEL_URL": url, "TUNNEL_URL_FORCE": "1"})
        print(f"✅ تونلِ فعال: {tag} {url} | وبهوک: {(r1.stdout or r1.stderr or '').strip()[:80]}", flush=True)
        return True

    ngrok_ready = False
    if NGROK_DOMAIN and NGROK_TOKEN:
        st, gver = ngrok_state()
        if st == "ghost":
            print(f"👻 دامنهٔ ثابت در دستِ یک جلسهٔ قدیمی است ({gver}) — تونلِ اختصاصیِ خودم:", flush=True)
            # V220.4: اولویت با ngrok تصادفی — تلگرام ngrok-free.app را resolve می‌کند؛ کلادفلر را نه!
            _env_t = (os.environ.get("TUNNEL_URL") or "").strip()
            if _env_t and "ngrok-free.app" in _env_t and not _env_t.endswith(NGROK_DOMAIN):
                activate_tunnel(_env_t, "ngrokِ تصادفی")
            elif cf_url:
                activate_tunnel(cf_url, "کلادفلر")
            else:
                print("⚠️ هیچ تونلِ اختصاصی‌ای از وارک‌فلو نیامده — Polling + پروبِ دامنه", flush=True)
            else:
                print("⚠️ CF_TUNNEL_URL نیامده — هر ۱۰ دقیقه دامنه را می‌پرسم", flush=True)
        else:
            start_ngrok()
            st2, _v2 = ngrok_state()
            ngrok_ready = (st2 == "ours")
        if ngrok_ready:
            tunnel_url = f"https://{NGROK_DOMAIN}"
            os.environ["TUNNEL_URL"] = tunnel_url
            print(f"🚇 ngrok ثابت فعال: {tunnel_url}", flush=True)
        elif not cf_url:
            # هیچ‌کدام؟ کلادفلرِ داخلی را همین‌جا بالا بیاور
            try:
                if shutil.which("cloudflared") is None:
                    subprocess.run(["wget", "-q", "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64",
                                    "-O", "/usr/local/bin/cloudflared"], timeout=120)
                    subprocess.run(["chmod", "+x", "/usr/local/bin/cloudflared"], timeout=15)
                if shutil.which("cloudflared"):
                    log = "/tmp/cf_boot.log"
                    _p = subprocess.Popen(["cloudflared", "tunnel", "--url", f"http://localhost:{PORT}",
                                           "--logfile", log],
                                          stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
                    cf_pid = _p.pid
                    cf_url = get_tunnel_url(log, timeout=60) or ""
                    if cf_url:
                        activate_tunnel(cf_url, "کلادفلرِ داخلی")
            except Exception as _e:
                print(f"⚠️ کلادفلرِ داخلی نشد: {_e} — فال‌بکِ Pollingِ بات زنده است", flush=True)
    tunnel_n = 0
    no_url_cycles = 0
    last_probe = 0.0
    _ver = None
    try:
        import sys as _sys
        if ROOT not in _sys.path:
            _sys.path.insert(0, ROOT)
        from config import BOT_VERSION as _bv
        _ver = _bv
    except Exception:
        pass
    BOT_VERSION_TAG = os.environ.get("BOT_VER") or _ver
    globals()["BOT_VERSION_TAG"] = BOT_VERSION_TAG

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

        # ---------- ۲) واتچ‌داگِ تونل — نسخه‌آگاه ضدِ شبح (V219) ----------
        if NGROK_DOMAIN and NGROK_TOKEN:
            st, gver = ngrok_state()
            if st == "ghost":
                # دامنه در دستِ شبح — اگر فعالِ ما ngrok نیست، کلادفلر را مطمئن کن
                if tunnel_url and tunnel_url.endswith(NGROK_DOMAIN):
                    if cf_url and tunnel_alive(cf_proc, cf_pid):
                        activate_tunnel(cf_url, "کلادفلر (سوییچِ ضدِ شبح)")
                    else:
                        start_ngrok()
                        st2, _ = ngrok_state()
                        if st2 != "ours":
                            restart_tunnel("شبح روی دامنه")
                if time.time() - last_probe >= 600:
                    last_probe = time.time()
                    print(f"👻 پروبِ دامنهٔ ثابت: هنوز شبح ({gver}) — تونلِ خودم کار می‌کند: {tunnel_url}", flush=True)
            elif st == "free":
                # لبه بی‌صاحب — تلاش برایِ تصاحب
                start_ngrok()
                st2, _ = ngrok_state()
                if st2 == "ours":
                    try:
                        if cf_pid:
                            os.kill(cf_pid, signal.SIGTERM)
                    except Exception:
                        pass
                    activate_tunnel(f"https://{NGROK_DOMAIN}", "ngrokِ ثابت (تصاحب)")
                    print("🚇 دامنهٔ ثابت آزاد شد و از آنِ ما شد — برگشت از کلادفلر", flush=True)
            elif st == "ours" and (not tunnel_url or not tunnel_url.endswith(NGROK_DOMAIN)):
                # تونلِ فعالِ ما کلادفلر است ولی دامنهٔ ثابت از آنِ ماست → برگشتِ دائمی به ثابت
                try:
                    if cf_pid:
                        os.kill(cf_pid, signal.SIGTERM)
                except Exception:
                    pass
                activate_tunnel(f"https://{NGROK_DOMAIN}", "ngrokِ ثابت (برگشت از کلادفلر)")
                print("🚇 برگشتِ دائمی به دامنهٔ ثابت", flush=True)
            # st == "ours" و فعال=ngrok → همه‌چیز سالم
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

        # ---------- ۳) وبهوکِ خودترمیم (--ensure هر ۳۰ ثانیه) + فال‌بکِ Polling ----------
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

    print("👋 supervisor خاموش شد (SIGTERM) — آخرین اسنپ‌شات روی Release موجود است", flush=True)
    try:
        proc.terminate()
        proc.wait(timeout=15)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    # V219: هیچ یتیمی نماند — ngrok/cloudflared/uvicorn همه با گروه می‌میرند
    try:
        subprocess.run(["pkill", "-g", str(os.getpgrp()), "-f", "ngrok"], capture_output=True)
    except Exception:
        pass
    try:
        if cf_pid:
            os.kill(cf_pid, signal.SIGKILL)
    except Exception:
        pass
    try:
        if cf_proc is not None:
            cf_proc.kill()
    except Exception:
        pass
    print("🧹 همهٔ فرزندان بسته شدند — دامنه آزاد برایِ رانِ بعدی", flush=True)
    try:
        os.killpg(os.getpgrp(), signal.SIGKILL)
    except Exception:
        os._exit(0)


if __name__ == "__main__":
    main()
