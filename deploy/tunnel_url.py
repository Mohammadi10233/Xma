# -*- coding: utf-8 -*-
"""V194.1 — استخراجِ URL تونلِ کلادفلر از لاگ + نوشتنِ آدرسِ مینی‌اپ
استفاده:  python deploy/tunnel_url.py /tmp/cloudflared.log
خروجی:   آدرس https://XXXX.trycloudflare.com چاپ می‌شود (وارک‌فلو آن را GITHUB_ENV می‌ریزد)
همچنین آدرسِ مینی‌اپ ({url}/miniapp/) در miniapp/public_url.txt نوشته می‌شود."""
import os
import re
import sys
import time

log_path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/cloudflared.log"
deadline = time.time() + 120  # V194.4.1: حداکثر ۱۲۰ ثانیه صبر
pat = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")

url = None
while time.time() < deadline and not url:
    try:
        with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
            ms = pat.findall(f.read())
        if ms:
            url = ms[-1]  # V194.4.1: آخرین URL (تونل ممکن است دوباره ثبت شود)
    except FileNotFoundError:
        pass
    if not url:
        time.sleep(2)

if not url:
    print("❌ TUNNEL URL NOT FOUND — کلادفلر بالا نیامده؟", file=sys.stderr)
    sys.exit(1)

# آدرسِ مینی‌اپ: دکمهٔ «ورود به مینی‌اپ فرعون» از همین فایل می‌خواند
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
miniapp_dir = os.path.join(root, "miniapp")
os.makedirs(miniapp_dir, exist_ok=True)
with open(os.path.join(miniapp_dir, "public_url.txt"), "w", encoding="utf-8") as f:
    f.write(url.rstrip("/") + "/miniapp/\n")

print(url)
