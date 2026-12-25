#!/usr/bin/env python3
"""
setup_tools.py - एक बार का सेटअप: टोकन निकालना (सिर्फ़ फ़ोन से, GitHub Actions में)

    python setup_tools.py youtube --label YT_REFRESH_TOKEN_KIDS
        YouTube चैनल का refresh token। लॉग में एक कोड और लिंक आता है, फ़ोन में google.com/device खोलकर कोड डालो,
        चैनल चुनो, Allow दबाओ। लॉग में टोकन और चैनल का नाम छप जाता है।
        चाहिए: Secrets YT_CLIENT_ID_TV, YT_CLIENT_SECRET_TV (OAuth क्लाइंट "TVs and Limited Input devices" वाला)

    python setup_tools.py meta --short-token EAAB... --mapping "kids=Kids Cartoon,history=Time Travel"
        Facebook Pages और उनसे जुड़े Instagram अकाउंट की ID, Page टोकन और तैयार META_CONFIG JSON।
        चाहिए: Secrets META_APP_ID, META_APP_SECRET

टोकन कहाँ जाते हैं:
  - Secret GH_PAT हो (रिपो पब्लिक हो तब यही चाहिए): टोकन सीधे GitHub Secret में अपने-आप लिख जाता है, लॉग में कुछ नहीं छपता।
  - GH_PAT न हो और रिपो प्राइवेट हो: टोकन लॉग में छपता है (कॉपी करके खुद Secret बनाओ)।
  - GH_PAT न हो और रिपो पब्लिक हो: कुछ नहीं छापता, रुक जाता है (वरना टोकन सबको दिख जाता)।
"""
import argparse
import base64
import json
import os
import sys
import time

import requests

G = f"https://graph.facebook.com/{os.environ.get('META_API_VERSION', 'v26.0')}"


def p(*a):
    print(*a, flush=True)


def repo_is_private():
    repo, tok = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if not repo or not tok:
        return False
    try:
        r = requests.get(f"https://api.github.com/repos/{repo}",
                         headers={"Authorization": f"Bearer {tok}"}, timeout=20)
        return r.status_code == 200 and r.json().get("private") is True
    except Exception:
        return False


def store_secret(name, value):
    """GitHub Secret सीधे बनाता/बदलता है (GH_PAT से)। सफल हो तो True"""
    pat, repo = os.environ.get("GH_PAT", "").strip(), os.environ.get("GITHUB_REPOSITORY", "")
    h = {"Authorization": f"Bearer {pat}", "Accept": "application/vnd.github+json"}
    r = requests.get(f"https://api.github.com/repos/{repo}/actions/secrets/public-key", headers=h, timeout=30)
    if r.status_code != 200:
        p(f"❌ GH_PAT से Secret की चाबी नहीं मिली ({r.status_code}): {r.text[:200]}")
        p("   GH_PAT में इस रिपो के लिए 'Secrets: Read and write' की अनुमति होनी चाहिए।")
        return False
    k = r.json()
    from nacl import encoding, public
    box = public.SealedBox(public.PublicKey(k["key"].encode(), encoding.Base64Encoder()))
    enc = base64.b64encode(box.encrypt(value.encode())).decode()
    r = requests.put(f"https://api.github.com/repos/{repo}/actions/secrets/{name}", headers=h, timeout=30,
                     json={"encrypted_value": enc, "key_id": k["key_id"]})
    if r.status_code not in (201, 204):
        p(f"❌ Secret {name} नहीं बना ({r.status_code}): {r.text[:200]}")
        return False
    return True


def deliver(name, value):
    """टोकन को सुरक्षित जगह पहुँचाता है: GH_PAT हो तो सीधे Secret में, वरना प्राइवेट रिपो में लॉग में"""
    if os.environ.get("GH_PAT", "").strip():
        if store_secret(name, value):
            p(f"✅ GitHub Secret '{name}' अपने-आप बन गया। कुछ कॉपी करने की ज़रूरत नहीं।")
            return
        sys.exit(1)
    if not repo_is_private():
        p("❌ रिपो पब्लिक है और Secret GH_PAT भी नहीं है, इसलिए टोकन नहीं छापा (सबको दिख जाता)।")
        p("   GH_PAT बनाओ (फ़ोन में GitHub Settings -> Developer settings -> Fine-grained tokens,")
        p("   सिर्फ़ इस रिपो पर 'Secrets: Read and write') और उसे Secret GH_PAT नाम से डालो।")
        sys.exit(1)
    p(f"GitHub Secret का नाम:  {name}")
    p("Secret की कीमत (नीचे की पूरी लाइन कॉपी करो):")
    p(value)
    p("")
    p("कॉपी करने के बाद इस रन को Delete कर दो (रन के पेज पर ⋯ → Delete workflow run)।")


def can_deliver():
    """टोकन बनाने से पहले ही जाँच: पहुँचाने का कोई सुरक्षित रास्ता है या नहीं"""
    if os.environ.get("GH_PAT", "").strip() or repo_is_private():
        return
    deliver("X", "x")        # रास्ता नहीं: यही समझाकर रुक जाता है


# ---------------------------------------------------------------- YouTube
def youtube(label):
    cid = os.environ.get("YT_CLIENT_ID_TV", "").strip()
    cs = os.environ.get("YT_CLIENT_SECRET_TV", "").strip()
    if not cid or not cs:
        p("❌ Secrets YT_CLIENT_ID_TV और YT_CLIENT_SECRET_TV नहीं मिले")
        sys.exit(1)
    can_deliver()
    r = requests.post("https://oauth2.googleapis.com/device/code",
                      data={"client_id": cid, "scope": "https://www.googleapis.com/auth/youtube"}, timeout=30)
    if r.status_code != 200:
        p(f"❌ Google ने कोड नहीं दिया ({r.status_code}): {r.text[:300]}")
        p("   OAuth क्लाइंट का प्रकार 'TVs and Limited Input devices' होना चाहिए।")
        sys.exit(1)
    d = r.json()
    url = d.get("verification_url") or d.get("verification_uri") or "https://www.google.com/device"
    p("=" * 60)
    p("1) फ़ोन में यह लिंक खोलो:  " + url)
    p("2) यह कोड डालो:  " + d["user_code"])
    p("3) जिस YouTube चैनल का टोकन चाहिए, वही अकाउंट/चैनल चुनो और Allow दबाओ")
    p(f"   (कोड {int(d.get('expires_in', 1800)) // 60} मिनट चलेगा, मैं यहीं इंतज़ार कर रहा हूँ)")
    p("=" * 60)
    interval = int(d.get("interval", 5))
    end = time.time() + min(int(d.get("expires_in", 1800)), 780)
    tok = None
    while time.time() < end:
        time.sleep(interval)
        t = requests.post("https://oauth2.googleapis.com/token", timeout=30, data={
            "client_id": cid, "client_secret": cs, "device_code": d["device_code"],
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
        j = t.json()
        if "refresh_token" in j:
            tok = j
            break
        err = j.get("error", "")
        if err == "slow_down":
            interval += 5
        elif err not in ("authorization_pending",):
            p(f"❌ Google ने मना किया: {err} {j.get('error_description', '')}")
            sys.exit(1)
    if not tok:
        p("❌ समय खत्म हो गया, किसी ने Allow नहीं दबाया। रन दोबारा चलाओ।")
        sys.exit(1)
    try:
        c = requests.get("https://www.googleapis.com/youtube/v3/channels",
                         params={"part": "snippet", "mine": "true"},
                         headers={"Authorization": "Bearer " + tok["access_token"]}, timeout=30).json()
        name = c["items"][0]["snippet"]["title"]
    except Exception:
        name = "(चैनल का नाम नहीं मिला)"
    p("")
    p(f"✅ यह टोकन इस YouTube चैनल का है:  {name}")
    deliver(label, tok["refresh_token"])


# ---------------------------------------------------------------- Meta (Facebook + Instagram)
def meta(short, mapping):
    app_id = os.environ.get("META_APP_ID", "").strip()
    secret = os.environ.get("META_APP_SECRET", "").strip()
    if not app_id or not secret:
        p("❌ Secrets META_APP_ID और META_APP_SECRET नहीं मिले")
        sys.exit(1)
    short = (os.environ.get("META_SHORT_TOKEN", "") or short).strip()
    if not short:
        p("❌ टोकन नहीं मिला: Secret META_SHORT_TOKEN में Graph API Explorer वाला टोकन डालो")
        sys.exit(1)
    can_deliver()
    r = requests.get(f"{G}/oauth/access_token", timeout=30, params={
        "grant_type": "fb_exchange_token", "client_id": app_id, "client_secret": secret,
        "fb_exchange_token": short.strip()})
    if r.status_code != 200:
        p(f"❌ लंबा टोकन नहीं बना: {r.text[:300]}")
        sys.exit(1)
    long_tok = r.json()["access_token"]
    r = requests.get(f"{G}/me/accounts", timeout=30, headers={"Authorization": f"OAuth {long_tok}"},
                     params={"fields": "id,name,access_token,instagram_business_account{id,username}",
                             "limit": 100})
    if r.status_code != 200:
        p(f"❌ Pages की लिस्ट नहीं मिली: {r.text[:300]}")
        sys.exit(1)
    pages = r.json().get("data", [])
    p(f"आपके {len(pages)} Facebook Page मिले:")
    for pg in pages:
        ig = (pg.get("instagram_business_account") or {})
        p(f"  - {pg['name']}  | Page ID {pg['id']}  | Instagram: {ig.get('username', 'जुड़ा नहीं')}")
    cfg = {}
    for part in [x for x in mapping.split(",") if "=" in x]:
        key, name = part.split("=", 1)
        key, name = key.strip(), name.strip().lower()
        hit = next((pg for pg in pages if name and name in pg["name"].lower()), None)
        if not hit:
            p(f"⚠ '{key}' के लिए नाम '{name}' वाला Page नहीं मिला")
            continue
        ig = (hit.get("instagram_business_account") or {})
        cfg[key] = {"fb_page_id": hit["id"], "ig_user_id": ig.get("id", ""), "token": hit["access_token"]}
        p(f"✔ {key} -> Page '{hit['name']}', Instagram: {ig.get('username', 'जुड़ा नहीं')}")
    if not cfg:
        p("mapping में कोई मेल नहीं बैठा, इसलिए META_CONFIG नहीं बना। ऊपर की लिस्ट से सही नाम लिखकर दोबारा चलाओ।")
        return
    p("")
    deliver("META_CONFIG", json.dumps(cfg, ensure_ascii=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    y = sub.add_parser("youtube")
    y.add_argument("--label", default="YT_REFRESH_TOKEN")
    m = sub.add_parser("meta")
    m.add_argument("--short-token", default="")   # पब्लिक रिपो में इसकी जगह Secret META_SHORT_TOKEN रखो
    m.add_argument("--mapping", default="")
    a = ap.parse_args()
    if a.cmd == "youtube":
        youtube(a.label)
    else:
        meta(a.short_token, a.mapping)
