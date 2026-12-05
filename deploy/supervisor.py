# -*- coding: utf-8 -*-
"""V194.1 — سرپرستِ اجرا داخلِ وارک‌فلو (foreground)
• هر ۱۰ دقیقه: اسنپ‌شاتِ رمزشدهٔ دیتابیس → Release (حداکثرِ ۱۰ دقیقه دیتا در خطر است)
• هر ۳۰ ثانیه: چکِ سلامتِ uvicorn (GET /health) — اگر مُرده بود دوباره بالا می‌آورد
خروجی‌اش یعنی جابِ وارک‌فلو زنده می‌ماند تا سقفِ timeout (۳۵۵ دقیقه).
قراردادِ خاموشی: SIGTERM (لغوِ جاب) → بدونِ کارِ اضافه، آخرین اسنپ‌شات روی Release است."""
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

PORT = os.environ.get("PORT") or "7860"
SNAP_EVERY = int(os.environ.get("SNAPSHOT_EVERY_MIN") or 10)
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
    print("▶️ uvicorn bot:app بالا می‌آید...")
    return subprocess.Popen(
        ["uvicorn", "bot:app", "--host", "0.0.0.0", "--port", str(PORT)],
        cwd=ROOT, stdout=open("/tmp/bot_uvicorn.log", "ab"), stderr=subprocess.STDOUT)


def main():
    proc = start_uvicorn()
    last_snap = 0.0
    t0 = time.time()
    print(f"🧭 supervisor شروع شد — snapshot هر {SNAP_EVERY} دقیقه")
    while not stop:
        time.sleep(30)
        if not healthy():
            print("💀 uvicorn پاسخ نمی‌دهد — ری‌استارت...", flush=True)
            try:
                proc.terminate()
                proc.wait(timeout=15)
            except Exception:
                proc.kill()
            time.sleep(5)
            proc = start_uvicorn()
            continue
        if time.time() - last_snap >= SNAP_EVERY * 60:
            last_snap = time.time()
            r = subprocess.run([sys.executable, os.path.join(ROOT, "deploy", "db_sync.py"), "snapshot"],
                               capture_output=True, text=True)
            mins = (time.time() - t0) / 60
            print(f"💾 [{mins:5.1f}m] snapshot: {(r.stdout or r.stderr or '').strip()[:120]}", flush=True)
    print("👋 supervisor خاموش شد (SIGTERM) — آخرین اسنپ‌شات روی Release موجود است")
    try:
        proc.terminate()
        proc.wait(timeout=15)
    except Exception:
        proc.kill()


if __name__ == "__main__":
    main()
