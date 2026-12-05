# -*- coding: utf-8 -*-
"""V194.3 — سرپرستِ اجرا داخلِ وارک‌فلو (foreground) — خودترمیمِ سه‌لایه + چرخشِ تونل

• هر ۳۰ ثانیه: چکِ سلامتِ uvicorn (GET /health، پورت 7860) — مُرده بود → دوباره بالا
• هر ۳۰ ثانیه: چکِ حیاتِ cloudflared — مُرده بود → تونلِ «تازه» + URL جدید +
  setWebhook خودکار + آپدیتِ آدرسِ مینی‌اپ (public_url.txt)
• هر ۲ دقیقه: setWebhook --ensure — اگر تلگرام وبهوک را نگرفته باشد خودش ست می‌کند
• ★ V194.3: اگر ensure ۳ بار پشت‌سرهم شکست بخورد (کشِ نامیزبانِ NXDOMAIN روی
  سبدومینِ فعلی) → تونل را «عوض» می‌کند: سبدومینِ تازه = کشِ DNS هرگز مسموم نشده!
• هر ۱۰ دقیقه: اسنپ‌شاتِ رمزشدهٔ دیتابیس → Release
قراردادِ خاموشی: SIGTERM (لغوِ جاب) → آخرین اسنپ‌شات روی Release موجود است."""
import os
import signal
import subprocess
import sys
import time
import urllib.request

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


def main():
    proc = start_uvicorn()
    last_snap = 0.0
    last_ensure = 0.0
    ensure_streak = 0
    t0 = time.time()

    # --- وضعیتِ تونل: cloudflared در استپِ قبلِ وارک‌فلو بالا آمده — صاحبش را پیدا کن
    cf_proc, cf_pid = None, None
    pg = subprocess.run(["pgrep", "-f", "cloudflared tunnel"], capture_output=True, text=True)
    pids = [int(x) for x in (pg.stdout or "").split() if x.strip().isdigit()]
    if pids:
        cf_pid = pids[0]
        print(f"🌍 cloudflared بیرونی پیدا شد (pid {cf_pid}) — زیرِ نظرم")
    tunnel_url = (os.environ.get("TUNNEL_URL") or "").strip() or None
    tunnel_n = 0

    def restart_tunnel(reason):
        """تونلِ تازه (سبدومینِ تازه = رکوردِ DNS تازه = بدونِ کشِ مسموم) + setWebhook"""
        nonlocal cf_proc, cf_pid, tunnel_url, tunnel_n
        tunnel_n += 1
        print(f"🔄 [{(time.time() - t0) / 60:5.1f}m] {reason} — تونلِ تازه #{tunnel_n}...", flush=True)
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
                               env={**os.environ, "WEBHOOK_INITIAL_DELAY": "15"})
            out = (r.stdout or r.stderr or "").strip().replace("\n", " | ")
            print(f"   ↳ {out[:220]}", flush=True)
        else:
            print("❌ URL تونلِ تازه در لاگ پیدا نشد — دورهٔ بعد دوباره", flush=True)

    print(f"🧭 supervisor V194.3 شروع شد — snapshot هر {SNAP_EVERY} دقیقه، "
          f"وبهوکِ خودترمیم هر {ENSURE_EVERY}s، چرخشِ تونل بعد از {ROTATE_AFTER} شکستِ پیاپی")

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

        # ---------- ۲) واتچ‌داگِ تونلِ کلادفلر ----------
        if not tunnel_alive(cf_proc, cf_pid):
            restart_tunnel("cloudflared مُرد")

        # ---------- ۳) وبهوکِ خودترمیم (--ensure) ----------
        if tunnel_url and time.time() - last_ensure >= ENSURE_EVERY:
            last_ensure = time.time()
            r = subprocess.run([sys.executable, os.path.join(ROOT, "deploy", "set_webhook.py"),
                                tunnel_url, "--ensure"], capture_output=True, text=True,
                               env={**os.environ, "WEBHOOK_INITIAL_DELAY": "0"})
            out = (r.stdout or r.stderr or "").strip().replace("\n", " | ")
            if "ناموفق ماند" in out:
                ensure_streak += 1
                print(f"🔁 [{mins:5.1f}m] ensure شکست {ensure_streak}/{ROTATE_AFTER}: {out[:180]}", flush=True)
                if ensure_streak >= ROTATE_AFTER:
                    ensure_streak = 0
                    restart_tunnel("کشِ نامیزبانِ DNS روی این سبدومین")
            elif "موفق" in out:
                if ensure_streak:
                    print(f"✅ [{mins:5.1f}m] وبهوک ست شد — streak صفر شد", flush=True)
                ensure_streak = 0
            # خروجیِ خالی = همه‌چیز سالم — بی‌صدا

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
