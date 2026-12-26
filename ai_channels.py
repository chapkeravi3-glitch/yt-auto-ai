#!/usr/bin/env python3
"""
ai_channels.py - दो नए चैनलों का ऑटो-बॉट: बच्चों का कार्टून चैनल और इतिहास में घूमने (टाइम-ट्रैवल) वाला चैनल

हर रन में एक शॉर्ट (लगभग 45-60 सेकंड): Gemini से स्क्रिप्ट -> हिंदी आवाज़ -> सीन -> धीमा गाना -> अपलोड।
कोई AI-फ़ोटो साइट नहीं चाहिए, सब मुफ़्त और भरोसेमंद:

  बच्चों का चैनल: रंगीन बैकग्राउंड पर बड़े इमोजी-कार्टून जो उछलते और धड़कते हैं, नीचे बड़ा हिंदी शब्द
  इतिहास चैनल:   उस जगह की असली फ़ोटो (Wikipedia/Commons, फिर वेब), ऊपर जगह का नाम और नीचे कैप्शन;
                  फ़ोटो न मिले तो पिछली फ़ोटो को धुंधला कर बड़े अक्षरों वाला कार्ड

चलाने का तरीका:
    python ai_channels.py --channel kids
    python ai_channels.py --channel history --no-upload      # सिर्फ़ टेस्ट
सेटिंग: ai_channels.json (config.json को हाथ नहीं लगाना)
"""
import argparse
import json
import os
import random
import re
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

EMOJI_FONT_PATHS = ["/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
                    "/usr/share/fonts/noto/NotoColorEmoji.ttf",
                    "/usr/share/fonts/truetype/noto-color-emoji/NotoColorEmoji.ttf"]
NOTO_PNG = "https://raw.githubusercontent.com/googlefonts/noto-emoji/main/png/512/emoji_u{code}.png"
KIDS_TOPICS = [
    "a short moral story with one cute animal hero (kindness, sharing, honesty, helping)",
    "learning to count 1 to 10 with cute animals or fruits",
    "learning colours (लाल, नीला, पीला...) with funny characters",
    "learning animals and the sounds they make",
    "learning names of fruits and vegetables",
    "learning Hindi letters (अ आ इ ई...) with a picture for each letter",
    "good habits for kids: brushing teeth, washing hands, sleeping early, saying thank you",
]
HISTORY_TOPICS = [
    "Roman Empire: a walk through the Roman Forum and the Colosseum on a day of games",
    "Chola Empire: Thanjavur in the time of Rajaraja Chola and the Brihadeeswarar temple",
    "Pompeii on the last day before Vesuvius erupted",
    "Babylon: the city, its walls, the Ishtar Gate and daily life",
    "Lanka of Ravana as told in the Ramayana tradition (tell it as a legend, 'कथा के अनुसार')",
    "Pataliputra in the time of the Mauryan emperor Ashoka",
    "Mohenjo-daro and the Indus Valley: streets, drains and trade",
    "Vijayanagara (Hampi) at its peak, markets and temples",
    "Ancient Egypt: Giza when the pyramids were being built",
    "Nalanda university in its golden age",
    "Mughal Delhi / Fatehpur Sikri in the time of Akbar",
    "Ancient Athens: the Acropolis and the first democracy",
    "Maya city of Chichen Itza",
    "Persepolis, the capital of the Persian Empire",
]
PALS = [((255, 183, 77), (255, 112, 67)), ((129, 212, 250), (66, 165, 245)),
        ((165, 214, 167), (67, 160, 71)), ((244, 143, 177), (171, 71, 188)),
        ((255, 241, 118), (255, 167, 38)), ((128, 222, 234), (38, 166, 154))]


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- स्क्रिप्ट
def deva_ratio(text):
    """अक्षरों में देवनागरी का हिस्सा (0 से 1)"""
    dev = len(re.findall(r"[\u0900-\u097F]", text or ""))
    lat = len(re.findall(r"[A-Za-z]", text or ""))
    return dev / (dev + lat) if dev + lat else 0.0


def make_script(M, ch, key, models, recent):
    doy = datetime.utcnow().timetuple().tm_yday
    kids = ch.get("kind") == "kids"
    topics = KIDS_TOPICS if kids else HISTORY_TOPICS
    topic = topics[(doy + len(key)) % len(topics)]
    avoid = json.dumps(recent[-30:], ensure_ascii=False)
    if kids:
        who = ("Hindi YouTube Shorts channel for children aged 3 to 7. The visuals are big animated emoji "
               "cartoons with one big Hindi word on screen. Language: very simple, warm, cheerful Hindi "
               "(Devanagari), like a loving elder sister telling a story. Absolutely nothing scary, violent or sad.")
        scene_json = ('{"narration":"Hindi","caption":"the ONE key Hindi word or max 3 Hindi words shown big on screen",'
                      '"emoji":"1 to 3 emoji that show exactly what this scene talks about, like 🐘🍎"}')
        rules = ("Every scene needs 1 to 3 emoji that really match the scene. Prefer common animal, fruit, "
                 "vegetable, object and face emoji.")
    else:
        who = ("Hindi YouTube Shorts channel where the creator TIME-TRAVELS to a famous historic place or empire "
               "and tells the viewer what he sees there, in first person and present tense (like 'मैं अभी ... में खड़ा हूँ, "
               "यहाँ ... दिख रहा है'). Language: simple spoken Hindi (Devanagari). Use ONLY true, well-established "
               "historical facts; if unsure leave it out; never invent quotes or numbers. Legends and mythology "
               "(like Ravana's Lanka) must be told as a legend with words like 'कथा के अनुसार', never as proven fact.")
        scene_json = ('{"narration":"Hindi","caption":"Hindi, max 4 words",'
                      '"place_tag":"short Hindi place and era, like रोम, 80 ई. (only in scene 1 and when the place changes, otherwise empty)",'
                      '"entities":["0 to 2 exact English names of real places or people with a Wikipedia page, like Colosseum"],'
                      '"image_queries":["2 to 3 English search phrases for REAL photos of the place or monument shown in this scene, '
                      'like Colosseum Rome interior, Roman Forum ruins"]}')
        rules = ("Pick scenes around real, photographable places and monuments (ruins, temples, museums, landscapes), "
                 "because real photos will be shown. Do not ask for photos of crowds of people or of battles.")
    prompt = f"""You are the scriptwriter of a {who}
Channel name: "{ch['name']}".
Episode idea: {topic}.
Do NOT repeat these recent titles: {avoid}

Write ONE YouTube Short, 7 to 9 scenes, total narration 90-120 words (about 45-60 seconds).
Narration: short everyday sentences (5-12 words), exactly how a person talks, no brackets, no emojis, no quotes.
The scenes are ONE continuous story; do not restart or greet in each scene. Scene 1 is a hook. The last scene asks
viewers to subscribe/follow in one short line.
{rules}
IMPORTANT: write the title, description, narration, caption and place_tag ONLY in Devanagari script (हिंदी). Never write Hindi in Roman letters (no Hinglish, no transliteration). Only English names of people/places may stay in Latin letters.

Return ONLY valid JSON:
{{"title":"Hindi, under 70 chars","description":"2 short Hindi lines","tags":["8-10 Hindi and English tags"],
"hashtags":["#a","#b","#c"],
"scenes":[{scene_json}]}}"""
    for _ in range(3):
        s = M.gemini_json(prompt, models, 8192)
        scenes = [x for x in s.get("scenes", []) if x.get("narration")]
        sample = " ".join([str(s.get("title", ""))] + [str(x.get("narration", "")) for x in scenes])
        if len(scenes) >= 5 and s.get("title") and deva_ratio(sample) >= 0.6:
            s["scenes"] = scenes[:10]
            return s
        if len(scenes) >= 5 and deva_ratio(sample) < 0.6:
            log("  स्क्रिप्ट रोमन अक्षरों में आई (हिंदी देवनागरी में चाहिए), दोबारा माँग रहे हैं")
        else:
            log("  स्क्रिप्ट अधूरी आई, दोबारा माँग रहे हैं")
    raise RuntimeError("स्क्रिप्ट ठीक से नहीं बनी (या देवनागरी में नहीं आई)")


# ---------------------------------------------------------------- बच्चों का चैनल: उछलते इमोजी कार्टून
def split_emoji(text):
    out = []
    for c in str(text or ""):
        if ord(c) > 0x2000 and c not in ("\ufe0f", "\u200d", "\u20e3") and c not in out[-1:]:
            out.append(c)
    return out[:3] or ["⭐"]


def emoji_image(M, c, size):
    """एक इमोजी की तस्वीर (RGBA): पहले Noto की 512px PNG (साफ़), न मिले तो फ़ॉन्ट वाली छोटी बिटमैप"""
    work = Path(M.WORK)
    code = f"{ord(c):x}"
    for name in (code, code + "_fe0f"):
        cache = work / f"emoji_{name}.png"
        try:
            if not cache.exists():
                r = requests.get(NOTO_PNG.format(code=name), timeout=20)
                if r.status_code != 200:
                    continue
                cache.write_bytes(r.content)
            im = Image.open(cache).convert("RGBA")
            return im.resize((size, size), Image.LANCZOS)
        except Exception:
            continue
    for p in EMOJI_FONT_PATHS:
        if os.path.exists(p):
            try:
                f = ImageFont.truetype(p, 109)
                im = Image.new("RGBA", (136, 128), (0, 0, 0, 0))
                ImageDraw.Draw(im).text((0, 0), c, font=f, embedded_color=True)
                return im.crop(im.getbbox() or (0, 0, 136, 128)).resize((size, size), Image.LANCZOS)
            except Exception:
                pass
    return None


def emoji_row_png(M, chars, W, path):
    """पारदर्शी पट्टी पर 1-3 इमोजी साथ-साथ; इसी को वीडियो में उछाला जाता है"""
    n = len(chars)
    size = int(min(W * 0.60, W * 0.76 / n))
    gap = int(size * 0.06)
    row = Image.new("RGBA", (n * size + (n - 1) * gap, size), (0, 0, 0, 0))
    placed = 0
    for i, c in enumerate(chars):
        im = emoji_image(M, c, size)
        if im:
            row.paste(im, (i * (size + gap), 0), im)
            placed += 1
    if not placed:
        return False
    row.save(path)
    return True


def kids_bg(M, caption, W, H, seed, path):
    """रंगीन ग्रेडिएंट, गोल और तारे, नीचे बड़ा हिंदी शब्द"""
    c1, c2 = PALS[seed % len(PALS)]
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(c1[k] + (c2[k] - c1[k]) * t) for k in range(3)))
    r = random.Random(seed * 31 + 7)
    light = tuple(min(255, v + 28) for v in c1)
    for _ in range(12):
        x, y, rad = r.randint(0, W), r.randint(0, H), r.randint(int(W * 0.04), int(W * 0.15))
        d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=light)
    for _ in range(10):
        x, y, rad = r.randint(0, W), r.randint(0, int(H * 0.55)), r.randint(int(W * 0.012), int(W * 0.03))
        d.polygon([(x, y - rad * 2), (x + rad, y - rad), (x + rad * 2, y), (x + rad, y + rad),
                   (x, y + rad * 2), (x - rad, y + rad), (x - rad * 2, y), (x - rad, y - rad)],
                  fill=(255, 255, 255))
    if M.CAPTIONS_OK and caption:
        fs = int(W * 0.17)
        while True:
            font = ImageFont.truetype(M.FONT, fs, layout_engine=ImageFont.Layout.RAQM)
            lines = M.wrap(d, caption, font, W * 0.86)
            if len(lines) <= 2 or fs < int(W * 0.06):
                break
            fs = int(fs * 0.9)
        y = int(H * 0.60)
        for ln in lines[:2]:
            w = d.textlength(ln, font=font)
            d.text(((W - w) / 2, y), ln, font=font, fill=(255, 255, 255),
                   stroke_width=max(4, W // 90), stroke_fill=(70, 30, 10))
            y += int(fs * 1.35)
    im.save(path, quality=94)


def build_kids_scene(M, i, sc, dur, W, H):
    FPS = M.FPS
    frames = int(round(dur * FPS))
    work = Path(M.WORK)
    bg, em = work / f"kbg_{i:02d}.jpg", work / f"kem_{i:02d}.png"
    k = 1.25                                          # बैकग्राउंड बड़ा बनाते हैं ताकि ज़ूम में धुंधला न हो
    kids_bg(M, sc.get("caption", ""), int(W * k), int(H * k), i, bg)
    if not emoji_row_png(M, split_emoji(sc.get("emoji")), W, em):
        raise RuntimeError("इमोजी की तस्वीर नहीं बनी")
    out = work / f"scene_{i:02d}.mp4"
    fc = (f"[0:v]zoompan=z='1.0+0.05*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
          f"d={frames}:s={W}x{H}:fps={FPS},setsar=1,format=yuv420p[bg];"
          f"[1:v]scale=w='iw*(1+0.07*sin(2*PI*t*1.6))':h=-1:eval=frame,format=rgba[em];"
          f"[bg][em]overlay=x='(W-w)/2':y='H*0.31-h/2+24*sin(2*PI*t*1.6+1)':format=auto,"
          f"fade=t=in:st=0:d=0.1:color=white,format=yuv420p[v]")
    M.sh(["ffmpeg", "-y", "-loglevel", "error", "-i", str(bg),
          "-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.3f}", "-i", str(em),
          "-filter_complex", fc, "-map", "[v]", "-an", "-frames:v", str(frames),
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS),
          "-movflags", "+faststart", str(out)])
    return out


# ---------------------------------------------------------------- इतिहास चैनल: उस जगह की असली फ़ोटो
def history_photo(M, sc, i, used):
    work = Path(M.WORK)
    path = work / f"media_{i:02d}.jpg"
    names = [str(x).strip() for x in (sc.get("entities") or []) if str(x).strip()][:2]
    queries = [str(x).strip() for x in (sc.get("image_queries") or []) if str(x).strip()][:3]
    for name in names + queries[:2]:                       # 1) Wikipedia / Commons (मुफ़्त लाइसेंस, क्रेडिट के साथ)
        try:
            cands = M.IF.wiki_images(name)[:1] + M.IF.commons_entity_images(name)[:3]
        except Exception as e:
            log(f"    [warn] {name}: {str(e)[:70]}")
            continue
        for c in cands:
            if c["id"] in used:
                continue
            if M.IF._download(c["url"], path, max_mb=25) and M.IF._image_ok(path, "portrait", relaxed=True):
                used.add(c["id"])
                log(f"    ✔ असली फ़ोटो ({name}) - {c['credit']}")
                return {"path": str(path), "kind": "image", "credit": c["credit"]}
    try:                                                    # 2) वेब सर्च (Bing/DuckDuckGo)
        m = M.IF._try_web(names, queries, [], work, i, used, "portrait", {})
        if m:
            return m
    except Exception as e:
        log(f"    [warn] वेब से फ़ोटो नहीं मिली: {str(e)[:80]}")
    return None


def caption_with_tag(M, sc, W, H, path):
    """नीचे कैप्शन और ऊपर बाईं तरफ़ जगह का नाम (पिल)"""
    if sc.get("caption"):
        M.make_caption_png(sc["caption"], W, H, path)
    else:
        Image.new("RGBA", (W, H), (0, 0, 0, 0)).save(path)
    tag = str(sc.get("place_tag") or "").strip()
    if not tag:
        return
    im = Image.open(path).convert("RGBA")
    d = ImageDraw.Draw(im)
    font = ImageFont.truetype(M.FONT, int(W * 0.045), layout_engine=ImageFont.Layout.RAQM)
    tw = d.textlength(tag, font=font)
    x, y, ph = int(W * 0.05), int(H * 0.07), int(W * 0.045 * 1.9)
    d.rounded_rectangle([x, y, x + tw + 48, y + ph], radius=ph // 2, fill=(0, 0, 0, 175))
    d.ellipse([x + 16, y + ph // 2 - 7, x + 30, y + ph // 2 + 7], fill=(255, 235, 59))
    d.text((x + 40, y + ph * 0.16), tag, font=font, fill=(255, 255, 255))
    im.save(path)


# ---------------------------------------------------------------- गाना और जोड़ना
def pick_music(root, channel):
    for d in (Path(root) / "music" / channel, Path(root) / "music"):
        if d.is_dir():
            fs = [p for p in d.iterdir() if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac")]
            if fs:
                return random.choice(fs)
    return None


def final_mix(M, silent, voice_wav, music, out, vol=0.17):
    D = M.duration(voice_wav)
    fc = ("[1:a]highpass=f=70,acompressor=threshold=-18dB:ratio=2.5:attack=5:release=80,"
          f"loudnorm=I=-16:TP=-1.5:LRA=9,apad=whole_dur={D:.3f}[v];"
          f"[2:a]volume={vol},afade=t=in:d=0.5,afade=t=out:st={max(0, D - 1.5):.2f}:d=1.5[m];"
          "[v][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]")
    M.sh(["ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(voice_wav),
          "-stream_loop", "-1", "-i", str(music), "-filter_complex", fc,
          "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-ar", "44100", "-b:a", "160k",
          "-t", f"{D:.3f}", "-movflags", "+faststart", str(out)])


# ---------------------------------------------------------------- अपलोड (बच्चों वाली सेटिंग के साथ)
def upload(M, ch, video, s, credits):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(None, refresh_token=os.environ[ch["token_secret"]],
                        token_uri="https://oauth2.googleapis.com/token",
                        client_id=os.environ[ch["client_id_secret"]],
                        client_secret=os.environ[ch["client_secret_secret"]])
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    title = (str(s["title"]).strip()[:88].rstrip() + " #Shorts")[:100]
    desc = (str(s.get("description", "")).strip() + "\n\n" + " ".join(s.get("hashtags", [])[:5]) + " #Shorts")
    if credits:
        desc += "\n\nफ़ोटो क्रेडिट:\n" + "\n".join(credits[:10])
    tags, total = [], 0
    for t in s.get("tags", []):
        t = str(t).replace("<", "").replace(">", "")[:40]
        if total + len(t) + 1 > 450:
            break
        tags.append(t)
        total += len(t) + 1
    status = {"privacyStatus": ch.get("privacy", "public"),
              "selfDeclaredMadeForKids": bool(ch.get("made_for_kids", False))}
    body = {"snippet": {"title": title, "description": desc[:4800], "tags": tags,
                        "categoryId": ch.get("category", "27"),
                        "defaultLanguage": "hi", "defaultAudioLanguage": "hi"},
            "status": dict(status, containsSyntheticMedia=True)}
    for attempt in range(2):
        media = MediaFileUpload(str(video), chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
        req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
        resp, fails = None, 0
        try:
            while resp is None:
                try:
                    _, resp = req.next_chunk()
                except HttpError as e:
                    if e.resp.status in (500, 502, 503, 504) and fails < 5:
                        fails += 1
                        time.sleep(5 * fails)
                        continue
                    raise
        except HttpError as e:
            if attempt == 0 and e.resp.status == 400 and "containsSyntheticMedia" in str(e):
                log("  [warn] 'AI से बना' का लेबल API ने नहीं माना, उसके बिना अपलोड कर रहे हैं")
                body["status"] = status
                continue
            raise
        vid = resp["id"]
        log(f"✅ अपलोड हो गया: https://youtu.be/{vid}")
        return vid


# ---------------------------------------------------------------- मुख्य
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", required=True)
    ap.add_argument("--no-upload", action="store_true")
    args = ap.parse_args()

    import main as M                     # main.py के औज़ार: Gemini keys, आवाज़, ffmpeg, फ़ॉन्ट

    root = Path(M.ROOT)
    acfg = json.loads((root / "ai_channels.json").read_text(encoding="utf-8"))
    ch = acfg["channels"][args.channel]
    cfg = json.loads(M.CONFIG.read_text(encoding="utf-8"))
    models = cfg.get("gemini_models", ["gemini-2.5-flash"])
    kids = ch.get("kind") == "kids"
    W, H = 720, 1280

    shutil.rmtree(M.WORK, ignore_errors=True)
    M.WORK.mkdir()
    M.OUT.mkdir(exist_ok=True)
    used_topics = json.loads(M.USED.read_text(encoding="utf-8")) if M.USED.exists() else {}
    recent = used_topics.get(args.channel, [])
    if not args.no_upload:
        for k in ("client_id_secret", "client_secret_secret", "token_secret"):
            if not os.environ.get(ch[k], "").strip():
                raise RuntimeError(f"GitHub Secret '{ch[k]}' नहीं मिला या खाली है")
    if not M.CAPTIONS_OK:
        raise RuntimeError("हिंदी फ़ॉन्ट/raqm नहीं मिला, वीडियो नहीं बन सकता")

    log(f"▶ चैनल: {ch['name']} ({ch.get('kind')})")
    s = make_script(M, ch, args.channel, models, recent)
    log(f"  टॉपिक: {s['title']} | सीन: {len(s['scenes'])}")

    voice = M.check_voice(ch.get("voice", "hi-IN-SwaraNeural"), ch.get("gender", "Female"))
    voice_files, durs = M.make_voice_files(s["scenes"], ch, cfg, voice,
                                           ch.get("voice_rate", "+0%"), ch.get("voice_pitch", "+0Hz"))
    used, credits, scene_files, real_n, plain_n = set(), [], [], 0, 0
    last_photo = None
    for i, sc in enumerate(s["scenes"]):
        log(f"[सीन {i + 1}/{len(s['scenes'])}] {sc['narration'][:45]}...")
        if kids:
            try:
                scene_files.append(build_kids_scene(M, i, sc, durs[i], W, H))
                real_n += 1
                continue
            except Exception as e:
                log(f"    [warn] इमोजी सीन नहीं बना, सादा कार्ड: {str(e)[:120]}")
                card = Path(M.WORK) / f"card_{i:02d}.jpg"
                M.make_text_card(sc.get("caption") or sc["narration"][:30], W, H, card, i)
                scene_files.append(M.build_scene(i, {"path": str(card), "kind": "image", "textcard": True},
                                                 durs[i], W, H, None))
                plain_n += 1
                continue
        media = history_photo(M, sc, i, used)
        cap = Path(M.WORK) / f"cap_{i:02d}.png"
        if media:
            last_photo = media["path"]
            real_n += 1
            if media.get("credit") and media["credit"] not in credits:
                credits.append(media["credit"])
            try:
                caption_with_tag(M, sc, W, H, cap)
            except Exception as e:
                log(f"    [warn] कैप्शन नहीं बना: {str(e)[:80]}")
                cap = None
        else:
            card = Path(M.WORK) / f"card_{i:02d}.jpg"
            M.make_text_card(sc.get("caption") or sc["narration"][:40], W, H, card, i, bg=last_photo)
            media = {"path": str(card), "kind": "image", "credit": "", "textcard": True}
            cap = None
            plain_n += 1
            log("    फ़ोटो नहीं मिली, पिछली फ़ोटो पर बड़े अक्षरों वाला कार्ड लगाया")
        scene_files.append(M.build_scene(i, media, durs[i], W, H, cap))
    log(f"  असली/कार्टून सीन: {real_n}/{len(s['scenes'])} | सादे टेक्स्ट कार्ड: {plain_n}")

    silent = Path(M.WORK) / "silent.mp4"
    voice_all = Path(M.WORK) / "voice_all.wav"
    M.concat(scene_files, silent)
    M.concat(voice_files, voice_all)
    music = pick_music(root, args.channel)
    if music is None:
        import stat_video
        music = stat_video.synth_beat(M.duration(voice_all) + 2, Path(M.WORK) / "beat.wav",
                                      bpm=100 if kids else 90)
        log("  🎵 music/ फ़ोल्डर खाली है, अपनी बनाई बीट लगाई")
    else:
        log(f"  🎵 गाना: {music.name}")
    final = M.OUT / f"{args.channel}_{datetime.utcnow():%Y%m%d_%H%M}.mp4"
    final_mix(M, silent, voice_all, music, final)
    log(f"🎬 वीडियो तैयार: {final.name} ({M.duration(final):.0f} सेकंड)")

    if args.no_upload:
        log("(--no-upload: अपलोड छोड़ दिया)")
        return
    upload(M, ch, final, s, credits)
    try:                                              # वही वीडियो Facebook/Instagram रील पर भी
        import social
        social.post_all(args.channel, final, s["title"], str(s.get("description", "")), s.get("hashtags", []))
    except Exception as e:
        log(f"  [warn] Facebook/Instagram वाला हिस्सा नहीं चला: {str(e)[:150]}")
    used_topics.setdefault(args.channel, []).append(s["title"])
    used_topics[args.channel] = used_topics[args.channel][-100:]
    M.USED.write_text(json.dumps(used_topics, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log(f"❌ फेल: {e}")
        sys.exit(1)
