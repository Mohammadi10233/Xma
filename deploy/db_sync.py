# -*- coding: utf-8 -*-
"""V194.1 — همگام‌سازیِ دیتابیس بین اجرای وارک‌فلوها (حافظهٔ بازی از ری‌استارتِ ۵ ساعته!)
رانرِ گیت‌هاب هر بار «تازه» است؛ این اسکریپت دیتابیس را:
  • restore: از آخرین Release «runtime-db» می‌گیرد، با کلیدِ سِکرِت رمزگشایی و جای‌گذاری می‌کند
  • snapshot: دیتابیس را tar می‌زند، رمز می‌کند (AES-256-CBC/PBKDF2) و روی همان Release می‌گذارد
محیط:  GITHUB_TOKEN (خودکار)، GITHUB_REPOSITORY (خودکار owner/repo)، DB_PASS (Secret)،
       TELEGRAM_WEBHOOK_SECRET فقط برای امنیت؛ فایل‌ها: pharaoh_empire.db، shadow_chats.db
نکتهٔ امنیتی: اسنپ‌شاتِ «رمزشده» آپلود می‌شود — ریپوی پابلیک هم محتوای بازی را لو نمی‌دهد."""
import io
import os
import subprocess
import sys
import tarfile
import tempfile

import requests

REPO = os.environ.get("GITHUB_REPOSITORY", "")
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
PASS = os.environ.get("DB_PASS") or ""
TAG = "runtime-db"
API = f"https://api.github.com/repos/{REPO}"
DB_FILES = ["pharaoh_empire.db", "shadow_chats.db"]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEAD = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json"}


def _check():
    if not REPO or not TOKEN:
        print("❌ GITHUB_REPOSITORY / GITHUB_TOKEN در محیط نیست (این اسکریپت برای وارک‌فلوست)", file=sys.stderr)
        sys.exit(1)
    if not PASS:
        print("❌ سِکرِتِ DB_PASS تنظیم نشده — در گیت‌هاب: Settings ← Secrets ← Actions", file=sys.stderr)
        sys.exit(1)


def _get_release():
    r = requests.get(f"{API}/releases/tags/{TAG}", headers=HEAD, timeout=30)
    if r.status_code == 200:
        return r.json()
    return None


def _create_release():
    r = requests.post(f"{API}/releases", headers=HEAD, timeout=30,
                      json={"tag_name": TAG, "name": "runtime-db (خودکار)",
                            "body": "اسنپ‌شاتِ رمزشدهٔ دیتابیس بازی — توسط وارک‌فلو آپلود می‌شود.",
                            "prerelease": False})
    r.raise_for_status()
    return r.json()


def _upload_asset(release, path, name):
    up = release["upload_url"].split("{")[0] + f"?name={name}"
    with open(path, "rb") as f:
        r = requests.post(up, headers={**HEAD, "Content-Type": "application/octet-stream"},
                          data=f.read(), timeout=180)
    if r.status_code not in (201, 202):
        print(f"❌ آپلود ناموفق: {r.status_code} {r.text[:200]}", file=sys.stderr)
        sys.exit(1)


def _download_asset(release, name):
    for a in release.get("assets", []):
        if a["name"] == name:
            r = requests.get(a["url"], headers={**HEAD, "Accept": "application/octet-stream"},
                             timeout=300, stream=True)
            buf = io.BytesIO()
            for chunk in r.iter_content(1 << 20):
                buf.write(chunk)
            return buf.getvalue()
    return None


def _encrypt(tar_bytes, out_path):
    p = subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt",
                        "-pass", f"env:DB_PASS", "-out", out_path],
                       input=tar_bytes, capture_output=True, check=True)
    return p.returncode == 0


def _decrypt(enc_path):
    p = subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2",
                        "-pass", f"env:DB_PASS"],
                       input=open(enc_path, "rb").read(), capture_output=True)
    if p.returncode != 0:
        print("❌ رمزگشایی ناموفق — DB_PASS همین سِکرِت قبلی است؟", file=sys.stderr)
        sys.exit(1)
    return p.stdout


def restore():
    _check()
    rel = _get_release()
    if not rel:
        print("🆕 Release اولیه نیست — بات با دیتابیسِ خالی شروع می‌کند (اولین اجرا)")
        return
    blob = _download_asset(rel, "db.enc")
    if not blob:
        print("🆕 اسنپ‌شات نیست — شروعِ تازه")
        return
    with tempfile.NamedTemporaryFile(suffix=".enc", delete=False) as f:
        f.write(blob)
        enc = f.name
    tar_bytes = _decrypt(enc)
    os.unlink(enc)
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tf:
        tf.extractall(ROOT)
    print(f"✅ دیتابیس بازگردانی شد ({', '.join(DB_FILES)})")


def snapshot():
    _check()
    missing = [f for f in DB_FILES if not os.path.exists(os.path.join(ROOT, f))]
    if missing and len(missing) == len(DB_FILES):
        print("⚠️ هیچ دیتابیسی نیست — snapshot بی‌اثر")
        return
    # tar.gz فقط فایل‌های موجود
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for f in DB_FILES:
            p = os.path.join(ROOT, f)
            if os.path.exists(p):
                tf.add(p, arcname=f)
    with tempfile.NamedTemporaryFile(suffix=".enc", delete=False) as f:
        enc = f.name
    ok = _encrypt(buf.getvalue(), enc)
    if not ok:
        print("❌ رمزنگاری ناموفق", file=sys.stderr)
        sys.exit(1)
    rel = _get_release() or _create_release()
    # حذفِ asset قبلی (چون upload تکراری خطا می‌دهد)
    for a in rel.get("assets", []):
        if a["name"] == "db.enc":
            requests.delete(f"{API}/releases/assets/{a['id']}", headers=HEAD, timeout=30)
    _upload_asset(rel, enc, "db.enc")
    os.unlink(enc)
    print("✅ اسنپ‌شاتِ رمزشده آپلود شد")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "restore":
        restore()
    elif cmd == "snapshot":
        snapshot()
    else:
        print("usage: python deploy/db_sync.py [restore|snapshot]", file=sys.stderr)
        sys.exit(2)
