#!/usr/bin/env python3
"""
upgrade.py - एडिटिंग सुधार + खिलाड़ी प्रोफ़ाइल शॉट (main.py को बदले बिना जुड़ता है)

क्या करता है:
  1. हर फ़ोटो वाला सीन 2-3 तेज़ कट में बँटता है (अलग ज़ूम/पैन, हर कट पर हल्की सफ़ेद चमक, हल्का रंग निखार)
  2. स्क्रिप्ट में किसी एक असली इंसान की बात हो तो एक "प्रोफ़ाइल शॉट" बनता है:
     उसकी फ़ोटो कार्ड में, नाम की पट्टी, और 3-4 ख़ास बातें एक-एक करके आती हैं
  3. (सिर्फ़ तब जब चैनल की सेटिंग में "voice_oneshot": true हो) Gemini आवाज़ एक ही कॉल में, हर वीडियो पर 7-8 की जगह 1:
     पूरी स्क्रिप्ट एक साथ बोलवाकर चुप्पी पर सीनों में काटता है। कॉल फेल हो तो edge आवाज़ पर लौट आता है।
  4. (सिर्फ़ तब जब Secret META_CONFIG बना हो) शॉर्ट अपलोड के बाद वही वीडियो Facebook/Instagram रील पर भी।
बिना इन दो सेटिंग के पुराने चैनल बिल्कुल पहले जैसे चलते हैं।
कुछ भी फेल हो तो पुराना तरीका अपने-आप चलता है।

(साथ में: शॉर्ट अपलोड के बाद वही वीडियो social.py से Facebook/Instagram पर भी जाता है, अगर META_CONFIG बना हो)

main.py में इस लाइन के नीचे जोड़ना है:   thumbnail_agent.install(sys.modules[__name__])
    import upgrade
    upgrade.install(sys.modules[__name__])
"""
import os
import re
import time
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

EXTRA = """

EXTRA RULES FOR VARIETY (follow them, add these optional keys to the scene objects):
- Keep every narration sentence short so the editor can cut fast.
- If the video is about ONE specific real person (a player, actor etc.) and there are at least 6 scenes, make exactly ONE scene in the middle (not the first, not the last) a PROFILE scene: set "scene_type":"profile", "person":"<exact English name>", put the same name as the FIRST item of "entities", set "prefer_video":false, and add "facts": 3 or 4 very short TRUE Hindi facts (max 5 words each, like age, record, team, a number). The narration of that scene must speak those same facts.
- Every other scene has "scene_type":"normal".
"""

# (zoom, x) - हर कट में अलग हरकत
VARIANTS = [
    ("min(1+0.0030*on,1.35)", "iw/2-(iw/zoom/2)"),
    ("max(1.30-0.0030*on,1.0)", "iw/2-(iw/zoom/2)"),
    ("min(1.05+0.0026*on,1.35)", "(iw-iw/zoom)*0.15"),
    ("min(1.05+0.0026*on,1.35)", "(iw-iw/zoom)*0.85"),
]
YELLOW = (255, 235, 59)


def install(m):
    if getattr(m, "_upgrade_installed", False):
        return
    m._upgrade_installed = True
    state = {"scenes": []}
    orig_build, orig_gj, orig_ms = m.build_scene, m.gemini_json, m.make_script
    orig_pm = m.IF.pick_media

    def gj(prompt, models, max_tokens):
        if "scriptwriter" in prompt and "image_queries" in prompt:
            prompt += EXTRA
        return orig_gj(prompt, models, max_tokens)

    def ms(*a, **k):
        s = orig_ms(*a, **k)
        state["scenes"] = s.get("scenes", [])
        return s

    def pm(*a, **k):
        a = list(a)
        try:
            if state["scenes"][a[4]].get("scene_type") == "profile" and len(a) > 6:
                a[6] = False                      # प्रोफ़ाइल में इंसान की फ़ोटो चाहिए, क्लिप नहीं
        except Exception:
            pass
        return orig_pm(*a, **k)

    def bs(i, media, dur, W, H, cap_png):
        sc = state["scenes"][i] if i < len(state["scenes"]) else {}
        try:
            if media.get("textcard") or media.get("kind") == "video":
                return orig_build(i, media, dur, W, H, cap_png)
            facts = sc.get("facts")
            if (m.CAPTIONS_OK and sc.get("scene_type") == "profile"
                    and isinstance(facts, list) and len([f for f in facts if str(f).strip()]) >= 2):
                try:
                    r = build_profile(m, i, media, dur, W, H, sc)
                    m.log("  🧑 प्रोफ़ाइल शॉट बना: " + str(sc.get("person") or ""))
                    return r
                except Exception as e:
                    m.log(f"  [warn] प्रोफ़ाइल शॉट नहीं बना, सामान्य सीन: {str(e)[:150]}")
            r = build_fast(m, i, media, dur, W, H, cap_png)
            m.log("  ✂ तेज़ कट वाला सीन बना")
            return r
        except Exception as e:
            m.log(f"  [warn] नई एडिटिंग नहीं चली, पुराना तरीका: {str(e)[:150]}")
            return orig_build(i, media, dur, W, H, cap_png)

    m.gemini_json, m.make_script, m.build_scene = gj, ms, bs
    orig_mvf = getattr(m, "make_voice_files", None)
    if orig_mvf:
        m.make_voice_files = lambda scenes, ch, cfg, edge_voice, rate, pitch: oneshot_voice(
            m, orig_mvf, scenes, ch, cfg, edge_voice, rate, pitch)
    orig_upload = getattr(m, "upload", None)
    if orig_upload:
        def up(ch, video, thumb, s, kind, credits):
            vid = orig_upload(ch, video, thumb, s, kind, credits)
            if kind == "short" and os.environ.get("META_CONFIG", "").strip():   # रील: सिर्फ़ शॉर्ट, और तभी जब META_CONFIG बना हो
                try:
                    import social
                    social.post_all(ch.get("library_category") or "", video, s.get("title", ""),
                                    str(s.get("description", "")), s.get("hashtags", []))
                except Exception as e:
                    m.log(f"  [warn] Facebook/Instagram वाला हिस्सा नहीं चला: {str(e)[:150]}")
            return vid
        m.upload = up
    m.IF.pick_media = pm
    m.log("✨ upgrade.py चालू: तेज़ कट + प्रोफ़ाइल शॉट")


# ---------------------------------------------------------------- Gemini आवाज़: एक कॉल, फिर सीनों में बँटवारा
VOICE_GROUP_CHARS = 1500       # एक कॉल में इतने अक्षर तक (छोटा शॉर्ट एक ही कॉल में आ जाता है)


def _chars(text):
    return max(1, len(re.sub(r"\s+", "", str(text))))


def _silences(path):
    """ffmpeg से चुप्पियों की (बीच का समय, लंबाई) सूची"""
    p = subprocess.run(["ffmpeg", "-i", str(path), "-af", "silencedetect=noise=-35dB:d=0.15",
                        "-f", "null", "-"], capture_output=True, text=True)
    out, start = [], None
    for line in p.stderr.splitlines():
        a = re.search(r"silence_start: ([\d.]+)", line)
        b = re.search(r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", line)
        if a:
            start = float(a.group(1))
        elif b and start is not None:
            end, dur = float(b.group(1)), float(b.group(2))
            out.append(((start + end) / 2, dur))
            start = None
    return out


def split_by_silence(m, raw, scenes, tag):
    """एक लंबी आवाज़ को सीनों के अक्षर-अनुपात के हिसाब से, पास की सबसे लंबी चुप्पी पर काटता है।
    हर टुकड़े को prepare_voice से पूरे फ़्रेम की लंबाई पर लाता है। लौटाता है (फ़ाइलें, लंबाइयाँ)"""
    work = Path(m.WORK)
    whole = work / f"vo_{tag}.wav"
    trim = ("silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.02,areverse,"
            "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.02,areverse")
    m.sh(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af", trim,
          "-ar", "44100", "-ac", "1", str(whole)])
    total = m.duration(whole)
    n = len(scenes)
    w = [_chars(sc["narration"]) for sc in scenes]
    cands = [(t, d) for t, d in _silences(whole) if 0.4 < t < total - 0.4]
    cuts, prev = [0.0], 0.0
    acc = 0
    for k in range(n - 1):
        acc += w[k]
        exp = total * acc / sum(w)
        seg = total * w[k] / sum(w)
        lo, hi = max(prev + 0.8, exp - 0.45 * seg), min(total - 0.8 * (n - 1 - k), exp + 0.45 * seg)
        pool = [(abs(t - exp) - 1.2 * min(d, 1.0), t) for t, d in cands if lo <= t <= hi]
        c = min(pool)[1] if pool else min(max(exp, prev + 0.8), total - 0.8 * (n - 1 - k))
        cuts.append(c)
        prev = c
    cuts.append(total)
    files, durs = [], []
    for i in range(n):
        piece = work / f"vp_{tag}_{i:02d}.wav"
        m.sh(["ffmpeg", "-y", "-loglevel", "error", "-i", str(whole), "-ss", f"{cuts[i]:.3f}",
              "-to", f"{cuts[i + 1]:.3f}", "-ar", "44100", "-ac", "1", str(piece)])
        wav = work / f"a_{tag}_{i:02d}.wav"
        durs.append(m.prepare_voice(piece, wav))
        files.append(wav)
    return files, durs


def oneshot_voice(m, orig, scenes, ch, cfg, edge_voice, rate, pitch):
    engine = ch.get("tts_engine", cfg.get("tts_engine", "gemini"))
    if not ch.get("voice_oneshot") or engine != "gemini" or len(scenes) < 2:   # बिना इस सेटिंग के पुराना तरीका
        return orig(scenes, ch, cfg, edge_voice, rate, pitch)
    model = ch.get("tts_model", cfg.get("tts_model", "gemini-2.5-flash-preview-tts"))
    vname = ch.get("gemini_voice", "Charon")
    groups, cur, size = [], [], 0
    for sc in scenes:
        c = _chars(sc["narration"])
        if cur and size + c > VOICE_GROUP_CHARS:
            groups.append(cur)
            cur, size = [], 0
        cur.append(sc)
        size += c
    groups.append(cur)
    files, durs, ok = [], [], True
    work = Path(m.WORK)
    for gi, grp in enumerate(groups):
        m.log(f"  आवाज़ {gi + 1}/{len(groups)} (Gemini {vname}, {len(grp)} सीन एक साथ)")
        raw = work / f"g_all_{gi}.wav"
        text = "\n\n".join(str(sc["narration"]).strip() for sc in grp)
        try:
            if not m.tts_gemini(text, vname, model, raw):
                ok = False
                break
            f, d = split_by_silence(m, raw, grp, str(gi))
        except Exception as e:
            m.log(f"  [warn] आवाज़ बाँटने में दिक्कत: {str(e)[:150]}")
            ok = False
            break
        files += f
        durs += d
        if gi < len(groups) - 1:
            time.sleep(3)
    if ok:
        m.log(f"🎙 Gemini की आवाज़ इस्तेमाल हुई ({len(groups)} कॉल में {len(scenes)} सीन)")
        return files, durs
    m.log("  Gemini आवाज़ नहीं चली; एक जैसी आवाज़ के लिए पूरी वीडियो edge-tts में बनेगी")
    ch2 = dict(ch)
    ch2["tts_engine"] = "edge"
    return orig(scenes, ch2, cfg, edge_voice, rate, pitch)


# ---------------------------------------------------------------- तेज़ कट
def build_fast(m, i, media, dur, W, H, cap_png):
    FPS = m.FPS
    frames = int(round(dur * FPS))
    n = max(1, int(round(dur / 2.2)))
    parts = [frames // n] * n
    parts[-1] += frames - sum(parts)
    big = m.WORK / f"big_{i:02d}.jpg"
    m.cover(Image.open(media["path"]).convert("RGB"), int(W * 1.5), int(H * 1.5)).save(big, quality=94)
    files = []
    for k, fr in enumerate(parts):
        z, x = VARIANTS[(i + k) % len(VARIANTS)]
        out = m.WORK / f"scene_{i:02d}_{k}.mp4"
        base = (f"[0:v]zoompan=z='{z}':x='{x}':y='ih/2-(ih/zoom/2)':d={fr}:s={W}x{H}:fps={FPS},"
                f"setsar=1,eq=contrast=1.06:saturation=1.15,"
                f"fade=t=in:st=0:d=0.09:color=white,format=yuv420p")
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(big)]
        if cap_png:
            cmd += ["-i", str(cap_png)]
            fc = base + "[bg];[bg][1:v]overlay=0:0:format=auto,format=yuv420p[v]"
        else:
            fc = base + "[v]"
        cmd += ["-filter_complex", fc, "-map", "[v]", "-an", "-frames:v", str(fr),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS),
                "-movflags", "+faststart", str(out)]
        m.sh(cmd)
        files.append(out)
    if len(files) == 1:
        return files[0]
    final = m.WORK / f"scene_{i:02d}.mp4"
    m.concat(files, final)
    return final


# ---------------------------------------------------------------- प्रोफ़ाइल शॉट
def _font(m, size):
    return ImageFont.truetype(m.FONT, size, layout_engine=ImageFont.Layout.RAQM)


def _fit(m, d, text, max_w, start, minimum=24):
    size = start
    while size > minimum:
        f = _font(m, size)
        if d.textlength(text, font=f) <= max_w:
            return f
        size -= 2
    return _font(m, minimum)


def _card(img, w, h, m):
    c = m.cover(img, w, h).convert("RGBA")
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=30, fill=255)
    c.putalpha(mask)
    return c


def build_profile(m, i, media, dur, W, H, sc):
    FPS = m.FPS
    photo = media["path"]
    facts = [str(f).strip() for f in sc["facts"] if str(f).strip()][:4]
    name = str(sc.get("person") or (sc.get("entities") or [""])[0]).strip()
    src = Image.open(photo).convert("RGB")
    bg = m.cover(src, W, H).filter(ImageFilter.GaussianBlur(26))
    im = ImageEnhance.Brightness(bg).enhance(0.35).convert("RGBA")
    d = ImageDraw.Draw(im)
    portrait = H > W
    if portrait:
        cx, cy, cw, ch = int(W * 0.08), int(H * 0.07), int(W * 0.84), int(H * 0.37)
        nx, ny, nw, nh = cx, int(H * 0.455), cw, int(H * 0.065)
        px, pw, ph = cx, cw, int(H * 0.07)
        py0, step = int(H * 0.545), int(H * 0.082)
    else:
        cx, cy, cw, ch = int(W * 0.04), int(H * 0.10), int(W * 0.40), int(H * 0.80)
        nx, ny, nw, nh = int(W * 0.48), int(H * 0.10), int(W * 0.48), int(H * 0.13)
        px, pw, ph = nx, nw, int(H * 0.11)
        py0, step = int(H * 0.30), int(H * 0.15)
    im.alpha_composite(_card(src, cw, ch, m), (cx, cy))
    d.rounded_rectangle([cx, cy, cx + cw, cy + ch], radius=30, outline=YELLOW, width=6)
    if name:
        d.rounded_rectangle([nx, ny, nx + nw, ny + nh], radius=16, fill=YELLOW)
        f = _fit(m, d, name, nw - 40, int(nh * 0.62))
        tw = d.textlength(name, font=f)
        d.text((nx + (nw - tw) / 2, ny + nh * 0.12), name, font=f, fill=(20, 20, 20))
    base = m.WORK / f"prof_base_{i:02d}.png"
    im.convert("RGB").save(base)

    layers = []
    for k, fact in enumerate(facts):
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        y = py0 + k * step
        ld.rounded_rectangle([px, y, px + pw, y + ph], radius=18, fill=(0, 0, 0, 185))
        ld.rectangle([px, y + 8, px + 10, y + ph - 8], fill=YELLOW)
        f = _fit(m, ld, fact, pw - 60, int(ph * 0.52))
        tw = ld.textlength(fact, font=f)
        ld.text((px + 28 + max(0, (pw - 60 - tw) / 2), y + ph * 0.16), fact, font=f,
                fill=(255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0))
        p = m.WORK / f"prof_fact_{i:02d}_{k}.png"
        layer.save(p)
        layers.append(p)

    n = len(layers)
    frames = int(round(dur * FPS))
    span = max(0.5, (dur - 1.2) / n)
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for p in [base] + layers:
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.3f}", "-i", str(p)]
    fc = "[0:v]format=yuv420p[b0];"
    for k in range(n):
        t0 = 0.4 + k * span
        fc += f"[b{k}][{k + 1}:v]overlay=0:0:format=auto:enable='gte(t,{t0:.2f})'[b{k + 1}];"
    fc += f"[b{n}]fade=t=in:st=0:d=0.1:color=white,format=yuv420p[v]"
    out = m.WORK / f"scene_{i:02d}.mp4"
    cmd += ["-filter_complex", fc, "-map", "[v]", "-an", "-frames:v", str(frames),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS),
            "-movflags", "+faststart", str(out)]
    m.sh(cmd)
    return out
