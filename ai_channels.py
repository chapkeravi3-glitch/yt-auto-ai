#!/usr/bin/env python3
"""
ai_channels.py - दो नए चैनलों का ऑटो-बॉट: बच्चों का कार्टून चैनल और इतिहास में घूमने (टाइम-ट्रैवल) वाला चैनल

हर रन में एक शॉर्ट (लगभग 45-60 सेकंड): Gemini से स्क्रिप्ट -> हर सीन की AI फ़ोटो (मुफ़्त) ->
हिंदी आवाज़ -> हल्का मोशन + कैप्शन -> पीछे धीमा गाना -> यूट्यूब अपलोड।

फ़ोटो न मिले तो अपने-आप बैकअप चलता है, इसलिए रन कभी खाली नहीं जाता:
    बच्चों का चैनल: रंगीन बैकग्राउंड पर बड़े इमोजी वाले कार्टून कार्ड
    इतिहास चैनल:   Wikipedia/Commons की असली फ़ोटो, वरना रंगीन टेक्स्ट कार्ड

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
import urllib.parse
from datetime import datetime
from io import BytesIO
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

EMOJI_FONT_PATHS = ["/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
                    "/usr/share/fonts/noto/NotoColorEmoji.ttf",
                    "/usr/share/fonts/truetype/noto-color-emoji/NotoColorEmoji.ttf"]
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
        who = ("Hindi YouTube Shorts channel for children aged 3 to 7 with cartoon videos. "
               "Language: very simple, warm, cheerful Hindi (Devanagari), like a loving elder sister telling a story. "
               "Absolutely nothing scary, violent or sad.")
        extra = '"emoji": "1 to 3 emoji matching the scene, like 🐘🍎",\n'
        img_rule = ("Every image_prompt MUST begin with the character description and say: flat bright colourful 2D "
                    "cartoon for toddlers, simple shapes, clean background, no text, no letters in the picture.")
    else:
        who = ("Hindi YouTube Shorts channel where the creator TIME-TRAVELS to a famous historic place or empire "
               "and tells the viewer what he sees there, in first person and present tense (like 'मैं अभी ... में खड़ा हूँ, "
               "यहाँ ... दिख रहा है'). Language: simple spoken Hindi (Devanagari). Use ONLY true, well-established "
               "historical facts; if unsure leave it out; never invent quotes or numbers. Legends and mythology "
               "(like Ravana's Lanka) must be told as a legend with words like 'कथा के अनुसार', never as proven fact.")
        extra = '"entities": 0 to 2 exact English names of real places or people with a Wikipedia page (like "Colosseum"),\n'
        img_rule = ("Every image_prompt: cinematic photorealistic scene of that exact place and era, dramatic light, "
                    "detailed, vertical 9:16, no text, no letters, no modern objects, no close-up of a real person's face.")
    prompt = f"""You are the scriptwriter of a {who}
Channel name: "{ch['name']}".
Episode idea: {topic}.
Do NOT repeat these recent titles: {avoid}

Write ONE YouTube Short, 7 to 9 scenes, total narration 90-120 words (about 45-60 seconds).
Narration: short everyday sentences (5-12 words), exactly how a person talks, no brackets, no emojis, no quotes.
The scenes are ONE continuous story; do not restart or greet in each scene. Scene 1 is a hook. The last scene asks
viewers to subscribe/follow in one short line.
{img_rule}
IMPORTANT: write the title, description, narration and caption ONLY in Devanagari script (हिंदी). Never write Hindi in Roman letters (no Hinglish, no transliteration). Only English names of people/places may stay in Latin letters.

Return ONLY valid JSON:
{{"title":"Hindi, under 70 chars","description":"2 short Hindi lines","tags":["8-10 Hindi and English tags"],
"hashtags":["#a","#b","#c"],{('"character":"one-sentence English visual description of the main cartoon character with exact colours, e.g. a cute round orange baby elephant with big blue eyes and a red scarf",' if kids else '')}
"scenes":[{{"narration":"Hindi","caption":"Hindi, max 4 words","image_prompt":"English",
{extra.strip().rstrip(',')}}}]}}"""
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


# ---------------------------------------------------------------- फ़ोटो
_IMG = {"last": 0.0, "spent": 0.0}
IMG_GAP = 16            # Pollinations बिना key के लगभग 15 सेकंड में एक फ़ोटो देता है
IMG_BUDGET = 420        # पूरे रन में फ़ोटो के इंतज़ार की कुल सीमा (सेकंड); इसके बाद बैकअप कार्ड


def ai_image(prompt, W, H, seed, path):
    """मुफ़्त AI फ़ोटो (Pollinations)। चली तो True। सीमा (402) पर Retry-After तक रुकता है"""
    url = ("https://image.pollinations.ai/prompt/" + urllib.parse.quote(prompt[:600])
           + f"?width={W}&height={H}&seed={seed}&nologo=true&model=flux")
    for attempt in range(3):
        if _IMG["spent"] > IMG_BUDGET:
            return False
        t0 = time.time()
        gap = IMG_GAP - (t0 - _IMG["last"])
        if gap > 0:
            time.sleep(gap)
        _IMG["last"] = time.time()
        delay = 5
        try:
            r = requests.get(url, timeout=90, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code == 200 and len(r.content) > 15000:
                im = Image.open(BytesIO(r.content)).convert("RGB")
                if min(im.size) >= 400:
                    im.save(path, quality=94)
                    _IMG["spent"] += time.time() - t0
                    return True
            elif r.status_code in (402, 429):
                ra = r.headers.get("Retry-After", "")
                delay = min(int(ra) if ra.isdigit() else 20, 60)
                log(f"    [warn] AI फ़ोटो की मुफ़्त सीमा ({r.status_code}), {delay} सेकंड रुककर दोबारा")
            else:
                log(f"    [warn] AI फ़ोटो: {r.status_code}, {len(r.content)} बाइट")
        except Exception as e:
            log(f"    [warn] AI फ़ोटो नहीं आई: {str(e)[:80]}")
        time.sleep(delay)
        _IMG["spent"] += time.time() - t0 + delay
    return False


PALS = [((255, 183, 77), (255, 112, 67)), ((129, 212, 250), (66, 165, 245)),
        ((165, 214, 167), (67, 160, 71)), ((244, 143, 177), (171, 71, 188)),
        ((255, 241, 118), (255, 167, 38)), ((128, 222, 234), (38, 166, 154))]


def emoji_card(M, text, emoji, W, H, seed, path):
    """बच्चों का बैकअप: रंगीन बैकग्राउंड, बीच में बड़े इमोजी, नीचे बड़ा हिंदी शब्द"""
    c1, c2 = PALS[seed % len(PALS)]
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(c1[k] + (c2[k] - c1[k]) * t) for k in range(3)))
    for _ in range(14):                                   # सजावट के गोल
        r = random.Random(seed * 31 + _)
        x, y, rad = r.randint(0, W), r.randint(0, H), r.randint(30, 110)
        d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=tuple(min(255, v + 25) for v in c1))
    efont = None
    for p in EMOJI_FONT_PATHS:
        if os.path.exists(p):
            try:
                efont = ImageFont.truetype(p, 109)
                break
            except Exception:
                pass
    chars = [c for c in re.findall(r"[^\s]", emoji or "")][:3]
    if efont and chars:
        n = len(chars)
        size = int(min(W * 0.62, W * 0.9 / n))
        row = Image.new("RGBA", (n * 140, 140), (0, 0, 0, 0))
        rd = ImageDraw.Draw(row)
        for i, c in enumerate(chars):
            rd.text((i * 140 + 5, 5), c, font=efont, embedded_color=True)
        row = row.resize((int(row.width * size / 140), size), Image.LANCZOS)
        im.paste(row, ((W - row.width) // 2, int(H * 0.26)), row)
    if M.CAPTIONS_OK and text:
        fs = int(W * 0.15)
        while True:
            font = ImageFont.truetype(M.FONT, fs, layout_engine=ImageFont.Layout.RAQM)
            lines = M.wrap(d, text, font, W * 0.86)
            if len(lines) <= 2 or fs < 50:
                break
            fs = int(fs * 0.9)
        y = int(H * 0.62)
        for ln in lines[:2]:
            w = d.textlength(ln, font=font)
            d.text(((W - w) / 2, y), ln, font=font, fill=(255, 255, 255), stroke_width=6, stroke_fill=(60, 30, 0))
            y += int(fs * 1.35)
    im.save(path, quality=94)


def pick_image(M, ch, s, sc, i, W, H, used):
    work = Path(M.WORK)
    path = work / f"img_{i:02d}.jpg"
    kids = ch.get("kind") == "kids"
    prompt = str(sc.get("image_prompt", "")).strip()
    if kids and s.get("character") and s["character"].lower()[:30] not in prompt.lower():
        prompt = f"{s['character']}. {prompt}"
    if prompt and ai_image(prompt, W, H, random.randint(1, 99999), path):
        return {"path": str(path), "kind": "image", "credit": "", "ai": True}
    if kids:
        emoji_card(M, sc.get("caption", ""), sc.get("emoji", "🐻"), W, H, i, path)
        return {"path": str(path), "kind": "image", "credit": "", "card": True}
    for name in (sc.get("entities") or [])[:2]:                 # इतिहास: असली फ़ोटो
        try:
            for c in M.IF.wiki_images(name)[:1] + M.IF.commons_entity_images(name)[:2]:
                if c["id"] in used:
                    continue
                if M.IF._download(c["url"], path, max_mb=25) and M.IF._image_ok(path, "portrait", relaxed=True):
                    used.add(c["id"])
                    return {"path": str(path), "kind": "image", "credit": c["credit"]}
        except Exception as e:
            log(f"    [warn] {name}: {str(e)[:70]}")
    M.make_text_card(sc.get("caption") or sc["narration"][:40], W, H, path, i)
    return {"path": str(path), "kind": "image", "credit": "", "card": True}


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
    if ch.get("kind") != "kids":
        desc += "\n\nयह वीडियो AI की मदद से बनाया गया है।"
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

    log(f"▶ चैनल: {ch['name']} ({ch.get('kind')})")
    s = make_script(M, ch, args.channel, models, recent)
    log(f"  टॉपिक: {s['title']} | सीन: {len(s['scenes'])}")

    voice = M.check_voice(ch.get("voice", "hi-IN-SwaraNeural"), ch.get("gender", "Female"))
    voice_files, durs = M.make_voice_files(s["scenes"], ch, cfg, voice,
                                           ch.get("voice_rate", "+0%"), ch.get("voice_pitch", "+0Hz"))
    used, credits, scene_files, ai_n, card_n = set(), [], [], 0, 0
    for i, sc in enumerate(s["scenes"]):
        log(f"[सीन {i + 1}/{len(s['scenes'])}] {sc['narration'][:45]}...")
        media = pick_image(M, ch, s, sc, i, W, H, used)
        ai_n += bool(media.get("ai"))
        card_n += bool(media.get("card"))
        if media.get("credit") and media["credit"] not in credits:
            credits.append(media["credit"])
        cap = None
        if M.CAPTIONS_OK and sc.get("caption") and not media.get("card"):
            cap = Path(M.WORK) / f"cap_{i:02d}.png"
            try:
                M.make_caption_png(sc["caption"], W, H, cap)
            except Exception:
                cap = None
        scene_files.append(M.build_scene(i, media, durs[i], W, H, cap))
    log(f"  AI फ़ोटो: {ai_n}/{len(s['scenes'])} | बैकअप कार्ड/असली फ़ोटो: {len(s['scenes']) - ai_n}")
    if ai_n == 0:
        log("⚠ एक भी AI फ़ोटो नहीं बनी: Pollinations चालू नहीं लगता, ऊपर के [warn] देखो")

    silent = Path(M.WORK) / "silent.mp4"
    voice_all = Path(M.WORK) / "voice_all.wav"
    M.concat(scene_files, silent)
    M.concat(voice_files, voice_all)
    music = pick_music(root, args.channel)
    if music is None:
        import stat_video
        music = stat_video.synth_beat(M.duration(voice_all) + 2, Path(M.WORK) / "beat.wav",
                                      bpm=100 if ch.get("kind") == "kids" else 90)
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
