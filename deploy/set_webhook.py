# -*- coding: utf-8 -*-
"""V194.1 — ثبتِ Webhook تلگرام روی تونلِ کلادفلر
استفاده:  python deploy/set_webhook.py https://XXXX.trycloudflare.com [--dry-run]
محیط:     BOT_TOKEN (توکن بات — از Secret گیت‌هاب)، TELEGRAM_WEBHOOK_SECRET (اختیاری)
نکته:     --dry-run فقط پلن را چاپ می‌کند و هیچ تماسِ API نمی‌زند (برای تست)."""
import os
import sys

import requests


def main():
    if len(sys.argv) < 2:
        print("usage: python deploy/set_webhook.py <tunnel_url> [--dry-run]", file=sys.stderr)
        sys.exit(2)
    base = sys.argv[1].rstrip("/")
    dry = "--dry-run" in sys.argv
    token = (os.environ.get("BOT_TOKEN") or "").strip()
    if not token:
        print("❌ BOT_TOKEN در محیط نیست!", file=sys.stderr)
        sys.exit(1)
    secret = (os.environ.get("TELEGRAM_WEBHOOK_SECRET") or "").strip()
    payload = {
        "url": base + "/webhook",
        "drop_pending_updates": True,
        "allowed_updates": ["message", "edited_message", "callback_query",
                            "inline_query", "chat_member", "my_chat_member",
                            "chat_join_request", "pre_checkout_query"],
        "max_connections": 40,
    }
    if secret:
        payload["secret_token"] = secret
    print("🔗 Webhook URL:", payload["url"])
    if dry:
        print("🧪 dry-run — تماسی زده نشد:", payload)
        return
    r = requests.post(f"https://api.telegram.org/bot{token}/setWebhook",
                      json=payload, timeout=30)
    data = r.json()
    if data.get("ok"):
        print("✅ setWebhook موفق:", data.get("result"))
    else:
        print("❌ setWebhook رد شد:", data, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
