# -*- coding: utf-8 -*-
"""V194.2 — سرپرستِ اجرا داخلِ وارک‌فلو (foreground) — حالا خودترمیم!

• هر ۳۰ ثانیه: چکِ سلامتِ uvicorn (GET /health، پورت 7860) — مُرده بود → دوباره بالا
• هر ۳۰ ثانیه: چکِ حیاتِ cloudflared — مُرده بود → تونلِ «تازه» + URL جدید +
  setWebhook خودکار + آپدیتِ آدرسِ مینی‌اپ (public_url.txt)
• هر ۲ دقیقه: setWebhook --ensure — اگر تلگرام وبهوک را نگرفته باشد (تأخیرِ DNS
  «Failed to resolve host» یا تغییرِ URL) خودش ست می‌کند → باتِ «کِر» نداریم!
• هر ۱۰ دقیقه: اسنپ‌شاتِ رمزشدهٔ دیتابیس → Release (حداکثرِ ۱۰ دقیقه دیتا در خطر است)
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
    """آیا cloudflaredِ در حالِ اجرا زنده است؟ (مدیریت‌شده = proc؛ بیرونی = pid از pgrep)"""
    if cf_proc is not None:
        return cf_proc.poll() is None
    if cf_pid:
        try:
            os.kill(cf_pid, 0)
            return True
        except (ProcessLookupError, PermissionError):
            return False
    return False


def start_tunnel(n):
    """تونلِ تازه با لاگِ جدید (URLِ قبلی با مرگِ کلادفلر می‌میرد)"""
    log = f"/tmp/cloudflared_{n}.log"
    print(f"🌍 cloudflared تازه شروع می‌شود (log: {log})...")
    p = subprocess.Popen(["cloudflared", "tunnel", "--url", f"http://localhost:{PORT}",
                          "--logfile", log],
                         stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    return p, log


def get_tunnel_url(log, timeout=90):
    r = subprocess.run([sys.executable, os.path.join(ROOT, "deploy", "tunnel_url.py"), log],
                       capture_output=True, text=True, timeout=timeout)
    u = (r.stdout or "").strip()
    return u if u.startswith("https://") else None


def main():
    proc = start_uvicorn()
    last_snap = 0.0
    last_ensure = 0.0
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

    print(f"🧭 supervisor V194.2 شروع شد — snapshot هر {SNAP_EVERY} دقیقه، "
          f"وبهوکِ خودترمیم هر {ENSURE_EVERY}s، واتچ‌داگِ تونل هر ۳۰s")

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
            tunnel_n += 1
            print(f"⚠️ [{mins:5.1f}m] cloudflared مُرد — تونلِ تازه #{tunnel_n}...", flush=True)
            try:
                if cf_proc is not None:
                    cf_proc.terminate()
            except Exception:
                pass
            cf_pid = None
            cf_proc, log = start_tunnel(tunnel_n)
            new_url = get_tunnel_url(log)
            if new_url and new_url != tunnel_url:
                tunnel_url = new_url
                os.environ["TUNNEL_URL"] = tunnel_url  # فرزندهای بعدی همان را ببینند
                print(f"🌐 [{mins:5.1f}m] تونلِ جدید: {tunnel_url} — setWebhook فوری...", flush=True)
                r = subprocess.run([sys.executable, os.path.join(ROOT, "deploy", "set_webhook.py"),
                                    tunnel_url, "--force"], capture_output=True, text=True)
                print("   ↳", (r.stdout or r.stderr or "").strip().replace("\n", " | ")[:200], flush=True)
            elif new_url:
                tunnel_url = new_url
                os.environ["TUNNEL_URL"] = tunnel_url
            else:
                print(f"❌ [{mins:5.1f}m] URL تونلِ تازه در لاگ پیدا نشد — دورهٔ بعد دوباره", flush=True)

        # ---------- ۳) وبهوکِ خودترمیم (--ensure) ----------
        if tunnel_url and time.time() - last_ensure >= ENSURE_EVERY:
            last_ensure = time.time()
            r = subprocess.run([sys.executable, os.path.join(ROOT, "deploy", "set_webhook.py"),
                                tunnel_url, "--ensure"], capture_output=True, text=True)
            out = (r.stdout or r.stderr or "").strip().replace("\n", " | ")
            if out and ("موفق" not in out and "سالم" not in out):
                print(f"🔁 [{mins:5.1f}m] ensure: {out[:200]}", flush=True)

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
