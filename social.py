#!/usr/bin/env python3
"""
social.py - तैयार शॉर्ट वीडियो को Facebook Page की रील और Instagram रील पर भी डालता है।

सेटिंग सिर्फ़ एक GitHub Secret में: META_CONFIG  (setup_tools.py meta उसे बनाकर देता है), जैसे
    {"kids": {"fb_page_id": "123", "ig_user_id": "456", "token": "EAAB..."},
     "history": {"fb_page_id": "789", "ig_user_id": "", "token": "EAAB..."}}
चैनल की चाबी वही है जो बॉट में है: fact, movies, cricket, kids, history.
किसी चैनल की एंट्री न हो, या fb_page_id/ig_user_id खाली हो, तो उस जगह चुपचाप छोड़ देता है।
यहाँ कुछ भी फेल हो तो YouTube का अपलोड कभी नहीं रुकता, सिर्फ़ लॉग में [warn] दिखता है।
"""
import json
import os
import time

import requests

VER = os.environ.get("META_API_VERSION", "v26.0")
G = f"https://graph.facebook.com/{VER}"


def log(*a):
    print(*a, flush=True)


def _err(r):
    try:
        j = r.json()
        return json.dumps(j.get("error", j), ensure_ascii=False)[:350]
    except Exception:
        return f"{r.status_code} {r.text[:200]}"


def _hdr(token):
    return {"Authorization": f"OAuth {token}"}


def fb_reel(page_id, token, video, caption):
    """Facebook Page पर रील: start -> फ़ाइल अपलोड -> finish"""
    size = os.path.getsize(video)
    r = requests.post(f"{G}/{page_id}/video_reels",
                      json={"upload_phase": "start", "access_token": token}, timeout=60)
    if r.status_code != 200:
        raise RuntimeError("Facebook (start): " + _err(r))
    d = r.json()
    vid = d["video_id"]
    up = d.get("upload_url") or f"https://rupload.facebook.com/video-upload/{VER}/{vid}"
    with open(video, "rb") as f:
        r = requests.post(up, headers={**_hdr(token), "offset": "0", "file_size": str(size)},
                          data=f, timeout=900)
    ok = False
    try:
        ok = r.status_code == 200 and bool(r.json().get("success"))
    except Exception:
        pass
    if not ok:
        raise RuntimeError("Facebook (अपलोड): " + _err(r))
    r = requests.post(f"{G}/{page_id}/video_reels",
                      json={"access_token": token, "video_id": vid, "upload_phase": "finish",
                            "video_state": "PUBLISHED", "description": caption}, timeout=120)
    if r.status_code != 200:
        raise RuntimeError("Facebook (finish): " + _err(r))
    return vid


def ig_reel(ig_id, token, video, caption):
    """Instagram रील: कंटेनर बनाओ -> फ़ाइल अपलोड -> तैयार होने तक रुको -> publish"""
    size = os.path.getsize(video)
    r = requests.post(f"{G}/{ig_id}/media",
                      json={"media_type": "REELS", "upload_type": "resumable",
                            "caption": caption, "access_token": token}, timeout=60)
    if r.status_code != 200:
        raise RuntimeError("Instagram (कंटेनर): " + _err(r))
    d = r.json()
    cid = d["id"]
    up = d.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{VER}/{cid}"
    with open(video, "rb") as f:
        r = requests.post(up, headers={**_hdr(token), "offset": "0", "file_size": str(size)},
                          data=f, timeout=900)
    if r.status_code != 200:
        raise RuntimeError("Instagram (अपलोड): " + _err(r))
    status = ""
    for _ in range(40):                                  # ज़्यादा से ज़्यादा ~6-7 मिनट
        time.sleep(10)
        r = requests.get(f"{G}/{cid}", params={"fields": "status_code,status"},
                         headers=_hdr(token), timeout=60)
        status = (r.json().get("status_code") if r.status_code == 200 else "") or ""
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError("Instagram ने वीडियो नहीं माना: " + str(r.json().get("status", ""))[:200])
    if status != "FINISHED":
        raise RuntimeError("Instagram पर वीडियो तैयार होने में बहुत देर लगी")
    r = requests.post(f"{G}/{ig_id}/media_publish",
                      json={"creation_id": cid, "access_token": token}, timeout=60)
    if r.status_code != 200:
        raise RuntimeError("Instagram (publish): " + _err(r))
    return r.json().get("id")


def _config(channel_key):
    raw = os.environ.get("META_CONFIG", "").strip()
    if not raw:
        return None
    try:
        return json.loads(raw).get(channel_key)
    except Exception as e:
        log(f"  [warn] META_CONFIG पढ़ने में दिक्कत (JSON गलत होगा): {str(e)[:80]}")
        return None


def post_all(channel_key, video, title, description, hashtags):
    c = _config(channel_key)
    if not c or not c.get("token"):
        return
    caption = (f"{title}\n\n{description}\n\n{' '.join(list(hashtags or [])[:8])}").strip()[:2100]
    token = c["token"]
    for name, key, fn in (("Facebook", "fb_page_id", fb_reel), ("Instagram", "ig_user_id", ig_reel)):
        target = str(c.get(key, "")).strip()
        if not target:
            continue
        try:
            log(f"  📣 {name} पर डाल रहे हैं...")
            fn(target, token, str(video), caption)
            log(f"  ✅ {name} पर रील चली गई")
        except Exception as e:
            log(f"  [warn] {name} पर नहीं गया: {str(e).replace(token, '***')[:400]}")
