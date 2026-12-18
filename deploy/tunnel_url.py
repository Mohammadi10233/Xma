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
deadline = time.time() + int(os.environ.get('CF_WAIT') or 120)  # V219.2: صبرِ قابلِ تنظیم
pat = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")

# V202-NGROK: دامنهٔ ثابتِ ngrok — URL از محیطِ وارک‌فلو می‌آید و پارسِ لاگ لازم نیست.
# شرطِ endswith برای اینکه ری‌استارتِ کلادفلر در supervisor با TUNNEL_URLِ قدیمی اشتباه نشود.
_ngrok_domain = (os.environ.get("NGROK_DOMAIN") or "").strip()
if (os.environ.get("TUNNEL_URL_FORCE") or "").strip() == "1" and (os.environ.get("TUNNEL_URL") or "").strip().startswith("https://"):
    url = os.environ["TUNNEL_URL"].strip()  # V219: فال‌بکِ ضدِ شبح — URLِ صریح
elif _ngrok_domain and (os.environ.get("TUNNEL_URL") or "").strip().endswith(_ngrok_domain):
    url = os.environ["TUNNEL_URL"].strip()
else:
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

# V195 — میزبانیِ ترکیبی: فرانت‌اند روی GitHub Pages، بک‌اند روی تونل
# ۱) نسخهٔ محلی (سرو از تونل): هم‌مبدأ — API_BASE خالی تا stale-commit دکّه نزند
with open(os.path.join(miniapp_dir, "api_base.js"), "w", encoding="utf-8") as f:
    f.write("// V195: نسخهٔ تونل — هم‌مبدأ\nwindow.API_BASE='';\n")
# ۲) آدرسِ ثابتِ Pages برای دکمهٔ web_app (همیشه بالاست حتی وسطِ ری‌استارت)
pages_url = "https://mohammadi10233.github.io/Xma/"  # ریشهٔ Pages (artifact = محتوای miniapp)
with open(os.path.join(miniapp_dir, "pages_url.txt"), "w", encoding="utf-8") as f:
    f.write(pages_url + "\n")
# ۳) نسخهٔ Pages: آدرسِ تونلِ زندهٔ همین لحظه داخل api_base.js کامیت می‌شود
#    (GITHUB_TOKEN با contents:write در ورک‌فلو موجود است؛ شکست = فال‌بکِ امن به نسخهٔ قبلی)
_repo = os.environ.get("GITHUB_REPOSITORY") or "Mohammadi10233/Xma"
_tok = os.environ.get("GH_PAT") or os.environ.get("GITHUB_TOKEN") or ""  # V199: PAT تریگر می‌کند!
_js = ("// V195: تولیدِ خودکار هنگام هر بوت — آدرسِ تونلِ زندهٔ بک‌اند\n"
       f"window.API_BASE='{url.rstrip('/')}';\n"
       + f"window.API_RUN='{os.environ.get('GITHUB_RUN_ID', '')}';\n")
# V225: منیفستِ چندِ URL روی Pages — فرانت فقط run_idدارها را قبول می‌کند
try:
    _hh = {"Authorization": f"Bearer {_tok}", "Accept": "application/vnd.github+json"}
    _mf_url = f"https://api.github.com/repos/{_repo}/contents/miniapp/api_bases.json"
    _rq = urllib.request.Request(_mf_url, headers=_hh, timeout=30)
    _cur, _sha = [], None
    try:
        _rp = json.loads(urllib.request.urlopen(_rq, timeout=30).read().decode())
        _sha = _rp.get("sha")
        _cur = json.loads(base64.b64decode(_rp.get("content", "")).decode())
    except Exception:
        _cur = []
    _ent = {"url": url.rstrip("/"), "run_id": os.environ.get("GITHUB_RUN_ID", ""),
            "at": int(_t.time())}
    _cur = [x for x in _cur if isinstance(x, dict) and x.get("url") != _ent["url"]]
    _cur.append(_ent)
    _cur = _cur[-8:]
    _bd = json.dumps(_cur, ensure_ascii=False)
    _rq2 = urllib.request.Request(_mf_url, method="PUT", headers=_hh, timeout=30,
        data=json.dumps({"message": "V225 api_bases manifest",
                         "content": base64.b64encode(_bd.encode()).decode(),
                         "sha": _sha}).encode())
    urllib.request.urlopen(_rq2, timeout=30)
    print("✅ api_bases.json روی ریپو به‌روز شد")
except Exception as _e:
    print(f"⚠️ api_bases.json: {_e}", file=sys.stderr)
# V198: سه تلاش با فاصله — کامیتِ ناموفق یعنی مینی‌اپِ Pages به تونلِ مرده چفت می‌ماند!
import json as _json
import base64 as _b64
import time as _t
import urllib.request as _u
_hdr = {"Authorization": f"Bearer {_tok}", "Accept": "application/vnd.github+json"}
_committed = False
for _try in range(1, 4):
    try:
        _sha = None
        try:
            with _u.urlopen(_u.Request(
                    f"https://api.github.com/repos/{_repo}/contents/miniapp/api_base.js",
                    headers=_hdr), timeout=20) as r:
                _sha = (_json.load(r) or {}).get("sha")
        except Exception:
            _sha = None  # فایل هنوز نیست — ساختِ تازه
        _body = {"message": "V195⚡ آدرسِ تونلِ زندهٔ بک‌اند برای مینی‌اپِ Pages",
                 "content": _b64.b64encode(_js.encode()).decode()}
        if _sha:
            _body["sha"] = _sha
        with _u.urlopen(_u.Request(
                f"https://api.github.com/repos/{_repo}/contents/miniapp/api_base.js",
                method="PUT", headers=_hdr, data=_json.dumps(_body).encode()), timeout=30) as r:
            print(f"✅ api_base.js روی ریپو به‌روز شد ({r.status}) — Pages به تونلِ جدید وصل شد",
                  file=sys.stderr)
            _committed = True
        break
    except Exception as _e:
        print(f"⚠️ تلاش {_try}/3 کامیتِ api_base.js: {_e}", file=sys.stderr)
        if _try == 3:
            print("⚠️ کامیتِ api_base.js نشد (Pages تا بوتِ بعد نسخهٔ قبلی را دارد)", file=sys.stderr)
        else:
            _t.sleep(6)

# V199: کامیتِ GITHUB_TOKEN هرگز workflow تریگر نمی‌کند → Pages ماه‌ها آدرسِ مرده نگه می‌داشت!
# با PAT کامیتِ خودش تریگر می‌شود؛ dispatchِ صریح فقط وقتی PAT نداریم (ضدِ تداخلِ دو دیپلوی)
_used_pat = bool(os.environ.get("GH_PAT"))
if _committed and not _used_pat:
    try:
        _rq = _u.Request(
            f"https://api.github.com/repos/{_repo}/actions/workflows/pages.yml/dispatches",
            method="POST", headers={**_hdr, "Content-Type": "application/json"},
            data=_json.dumps({"ref": "main"}).encode())
        with _u.urlopen(_rq, timeout=30) as r:
            print(f"✅ دیپلویِ Pages dispatch شد ({r.status})", file=sys.stderr)
    except Exception as _e:
        print(f"⚠️ dispatchِ Pages: {_e}", file=sys.stderr)

print(url)
