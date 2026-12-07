# -*- coding: utf-8 -*-
"""V194.2 — ثبتِ Webhook تلگرام با حلقهٔ retry خودترمیم

مشکلِ V194.1: تلگرام بلافاصله بعد از ساختِ تونلِ Quick Cloudflare هنوز نمی‌تواند
دامنهٔ تازهٔ *.trycloudflare.com را در DNS بشناسد («Failed to resolve host») و
setWebhook با ۴۰۰ رد می‌شد → وارک‌فلو می‌مُرد و بات اصلاً بالا نمی‌آمد.

حلقهٔ جدید:
• حداکثر ۱۵ تلاش با فاصلهٔ ۱۰ ثانیه (env: WEBHOOK_RETRY_MAX / WEBHOOK_RETRY_SECS)
• اگر پاسخ «ok": true بود → موفق، ادامه
• اگر بعد از همهٔ تلاش‌ها رد شد → خطا چاپ می‌شود ولی exit code = 0
  (وارک‌فلو نباید بمیرد — supervisor هر ۲ دقیقه با --ensure دوباره تلاش می‌کند)

حالت‌ها:
  python deploy/set_webhook.py <tunnel_url>            ← ثبت با retry (پیش‌فرض)
  python deploy/set_webhook.py <tunnel_url> --ensure   ← فقط اگر لازم باشد ست می‌کند (getWebhookInfo)
  python deploy/set_webhook.py <tunnel_url> --force    ← بدونِ چک، مستقیم ست (بعد از تونلِ تازه)
  python deploy/set_webhook.py <tunnel_url> --dry-run  ← بدونِ تماسِ API (تست)
محیط: BOT_TOKEN (Secret گیت‌هاب)، TELEGRAM_WEBHOOK_SECRET (اختیاری)"""
import os
import sys
import time

import requests

RETRY_MAX = int(os.environ.get("WEBHOOK_RETRY_MAX") or 15)
RETRY_SECS = float(os.environ.get("WEBHOOK_RETRY_SECS") or 10)
# V194.3: رکوردِ DNS سبدومینِ تازه چند ثانیه بعد از خطِ لاگ ساخته می‌شود؛ اگر تلگرام
# در این خلأ بپرسد، NXDOMAIN را کش می‌کند (تا ~۵-۱۵ دقیقه!). پس اولین ست را عمداً
# بعد از تأخیرِ اولیه می‌زنیم تا کشِ نامیزبان هرگز شکل نگیرد.
INITIAL_DELAY = float(os.environ.get("WEBHOOK_INITIAL_DELAY") or 30)


def _api(token, method, payload=None, timeout=30):
    r = requests.post(f"https://api.telegram.org/bot{token}/{method}",
                      json=payload or {}, timeout=timeout)
    try:
        return r.json()
    except Exception:
        return {"ok": False, "error_code": r.status_code, "description": f"HTTP {r.status_code}"}


def _payload(base, secret):
    p = {
        "url": base.rstrip("/") + "/webhook",
        "drop_pending_updates": True,
        "allowed_updates": ["message", "edited_message", "callback_query",
                            "inline_query", "chat_member", "my_chat_member",
                            "chat_join_request", "pre_checkout_query"],
        "max_connections": 40,
    }
    if secret:
        p["secret_token"] = secret
    return p


def set_with_retry(token, payload, why=""):
    """حلقهٔ retry — هرگز exit(1) نمی‌دهد؛ True/False برمی‌گرداند"""
    for attempt in range(1, RETRY_MAX + 1):
        d = _api(token, "setWebhook", payload)
        if d.get("ok"):
            print(f"✅ setWebhook موفق (تلاش {attempt}/{RETRY_MAX}){(' — ' + why) if why else ''}:", d.get("result"))
            return True
        desc = d.get("description", str(d))
        # خطای DNS تلگرام روی دامنهٔ تازهٔ تونل → عادی است، صبر و تلاشِ دوباره
        print(f"⏳ تلاش {attempt}/{RETRY_MAX} رد شد: {desc} — {int(RETRY_SECS)} ثانیه صبر...")
        if attempt < RETRY_MAX:
            time.sleep(RETRY_SECS)
    print(f"❌ setWebhook بعد از {RETRY_MAX} تلاش ناموفق ماند{(' — ' + why) if why else ''} —"
          f" supervisor هر ۲ دقیقه دوباره تلاش می‌کند (بات می‌تواند بالا بیاید)")
    return False  # ← بدونِ sys.exit(1): وارک‌فلو ادامه پیدا کند


def ensure(token, base, secret):
    """حالتِ --ensure برای supervisor: فقط وقتی لازم است ست می‌کند"""
    info = _api(token, "getWebhookInfo")
    if not info.get("ok"):
        print(f"⚠️ getWebhookInfo ناموفق: {info.get('description')} — ستِ مستقیم را امتحان می‌کنم")
        return set_with_retry(token, _payload(base, secret), why="ensure→direct")
    res = info.get("result") or {}
    cur = (res.get("url") or "").rstrip("/")
    want = base.rstrip("/") + "/webhook"
    last_err = res.get("last_error_message") or ""
    if cur == want and not last_err:
        return True  # همه‌چیز سالم — هیچ کاری لازم نیست
    if cur == want and last_err:
        print(f"🔁 وبهوک ست است ولی تلگرام خطا دارد: «{last_err}» — دوباره ست می‌کنم (idempotent)")
        return set_with_retry(token, _payload(base, secret), why="ensure: last_error")
    print(f"🔁 وبهوکِ فعلی «{cur or '(خالی)'}» ≠ موردِ انتظار «{want}» — ست می‌کنم")
    return set_with_retry(token, _payload(base, secret), why="ensure: url changed")


def _set_menu_button(token):
    """V200 — دکمهٔ منوی چت (برگرِ پایین): web_app با URLِ پایدارِ Pages؛
    تلگرام هنگام بازکردن initData می‌دهد — ورودیِ دومِ همیشه‌زندهٔ مینی‌اپ"""
    pages = ""
    try:
        _p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "miniapp", "pages_url.txt")
        with open(_p, encoding="utf-8") as f:
            pages = (f.read() or "").strip()
    except Exception:
        pages = ""
    if not pages.startswith("https://"):
        print("⚠️ menu button: pages_url.txt معتبر نیست — ست نشد", file=sys.stderr)
        return
    d = _api(token, "setChatMenuButton",
             {"menu_button": {"type": "web_app", "text": "PHARAOH",  # V201: متنِ مقدسِ مالک — بدونِ اجازهٔ خودش تغییر نکنید!
                              "web_app": {"url": pages}}})
    if d.get("ok"):
        print(f"✅ دکمهٔ منو = {pages}", file=sys.stderr)
    else:
        print(f"⚠️ setChatMenuButton: {d.get('description')}", file=sys.stderr)


def main():
    argv = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    if not argv:
        print("usage: python deploy/set_webhook.py <tunnel_url> [--ensure|--force|--dry-run]", file=sys.stderr)
        sys.exit(2)
    base = argv[0]
    token = (os.environ.get("BOT_TOKEN") or "").strip()
    if not token:
        print("❌ BOT_TOKEN در محیط نیست! (Secret گیت‌هاب را چک کن)", file=sys.stderr)
        sys.exit(0)  # ← حتی اینجا هم وارک‌فلو را نمی‌کشیم؛ supervisor بعداً دوباره تلاش می‌کند
    secret = (os.environ.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
    payload = _payload(base, secret)
    print("🔗 Webhook URL:", payload["url"])
    if "--dry-run" in flags:
        print("🧪 dry-run — تماسی زده نشد:", payload)
        return
    if INITIAL_DELAY > 0:
        print(f"⏱ {int(INITIAL_DELAY)} ثانیه صبر برای انتشارِ DNS رکوردِ تازه (ضدِ کشِ NXDOMAIN)...")
        time.sleep(INITIAL_DELAY)
    if "--ensure" in flags:
        ensure(token, base, secret)
    else:  # پیش‌فرض و --force هر دو: ست با حلقهٔ retry
        set_with_retry(token, payload, why="force (تونلِ تازه)" if "--force" in flags else "")
    # V200: دکمهٔ منو (برگرِ پایین) همیشه = Pagesِ پایدار — ورودیِ دومِ همیشه‌زنده
    try:
        _set_menu_button(token)
    except Exception as _e:
        print(f"⚠️ menu button: {_e}", file=sys.stderr)
    # exit code همیشه ۰ — ادامهٔ وارک‌فلو (استارتِ بات) مقدس است!


if __name__ == "__main__":
    main()
