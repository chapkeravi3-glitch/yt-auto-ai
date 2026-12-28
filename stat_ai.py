"""Kids और History चैनल का स्टैंड वीडियो: python stat_ai.py --channel kids [--no-upload]"""
import argparse
import json
import os
import random
import shutil
import sys
from pathlib import Path

import main as M
import stat_video as SV

SUBJECT = {
    "kids": "a child-friendly animal or planet (for example Cheetah, Blue whale, Jupiter). Nothing scary or violent",
    "history": "a famous historical person or monument (for example Shivaji, Taj Mahal, Ashoka)",
}
USED = Path("stat_used.json")


def pick_music(channel):
    d = M.ROOT / "music"
    songs = [p for p in d.iterdir() if p.suffix.lower() in SV.MUSIC_EXT
             and p.name.lower().startswith("kids") == (channel == "kids")] if d.is_dir() else []
    return random.choice(songs) if songs else None


def make_info(ch, channel, models, used):
    """विषय चुनता है और Wikipedia से कम से कम 3 सच्चे आँकड़े लाता है"""
    for attempt in range(3):
        try:
            p = (f"Pick {SUBJECT[channel]}, for a Hindi YouTube Short. It must have an English "
                 f"Wikipedia page. Do not pick: {json.dumps(used[-60:])}. "
                 'Return ONLY JSON: {"subject":"<exact Wikipedia title>"}')
            subject = M.gemini_json(p, models, 1024)["subject"]
            title, text = SV.wiki_text(subject)
            used.append(title)
            audience = "young children, very simple words" if channel == "kids" else "history lovers"
            p = (f"Write a Hindi stat card about {title} for {audience}.\nSource:\n<<<\n{text}\n>>>\n"
                 'Return ONLY JSON: {"name_hi":"","tagline_hi":"<max 6 Hindi words>",'
                 '"title_hi":"<under 70 chars>","description":"<2 Hindi lines>","tags":[],"hashtags":[],'
                 '"stats":[{"label_hi":"<max 4 Hindi words>","value":"<max 8 chars>"}]}\n'
                 "Give 5 stats. Every value must be a number or year copied exactly from the source.")
            s = M.gemini_json(p, models, 4096)
            stats = SV.valid_stats(s.get("stats"), text)
            if len(stats) >= 3:
                return title, s, stats
        except Exception as e:
            M.log(f"  कोशिश {attempt + 1} नहीं चली: {str(e)[:150]}")
    raise RuntimeError("3 कोशिश में सही आँकड़े नहीं मिले")


def upload(ch, video, s, credit):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(None, refresh_token=os.environ[ch["token_secret"]],
                        token_uri="https://oauth2.googleapis.com/token",
                        client_id=os.environ[ch["client_id_secret"]],
                        client_secret=os.environ[ch["client_secret_secret"]])
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    desc = f"{s.get('description', '')}\n\nआँकड़े: Wikipedia के अनुसार\n{' '.join(s.get('hashtags', [])[:4])} #Shorts"
    if credit:
        desc += f"\nफ़ोटो: {credit}"
    body = {"snippet": {"title": str(s.get("title_hi") or s["name_hi"])[:88] + " #Shorts",
                        "description": desc[:4800], "tags": [str(t)[:40] for t in s.get("tags", [])[:10]],
                        "categoryId": ch.get("category", "27"), "defaultLanguage": "hi"},
            "status": {"privacyStatus": ch.get("privacy", "public"),
                       "selfDeclaredMadeForKids": bool(ch.get("made_for_kids"))}}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(video), resumable=True, mimetype="video/mp4"))
    resp = None
    while resp is None:
        _, resp = req.next_chunk(num_retries=5)
    M.log(f"✅ अपलोड हो गया: https://youtu.be/{resp['id']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", required=True, choices=list(SUBJECT))
    ap.add_argument("--no-upload", action="store_true")
    a = ap.parse_args()
    ch = json.loads((M.ROOT / "ai_channels.json").read_text(encoding="utf-8"))["channels"][a.channel]
    cfg = json.loads(M.CONFIG.read_text(encoding="utf-8"))
    models = cfg.get("gemini_models", ["gemini-2.5-flash"])
    shutil.rmtree(M.WORK, ignore_errors=True)
    M.WORK.mkdir()
    M.OUT.mkdir(exist_ok=True)
    data = json.loads(USED.read_text(encoding="utf-8")) if USED.exists() else {}
    used = data.setdefault(a.channel, [])

    title, s, stats = make_info(ch, a.channel, models, used)
    media = M.IF.pick_media([title], f"photo of {title}", "portrait", M.WORK, 0, set(), False,
                            [], [], [title], True, str(M.ROOT / "photos"), a.channel, {}, [], {},
                            {"enabled": False})
    if not media:
        raise RuntimeError(f"{title} की फ़ोटो नहीं मिली")
    photo = media["path"] if media["kind"] == "image" else M.grab_frame(media["path"], M.WORK / "sf.jpg")
    music = pick_music(a.channel)
    if not music:
        music = SV.synth_beat(SV.INTRO + len(stats) * SV.PER_STAT + SV.OUTRO + 2, M.WORK / "beat.wav")
    M.log(f"🎵 गाना: {music.name}")
    out = M.OUT / f"{a.channel}_stat.mp4"
    SV.render(M, photo, str(s.get("name_hi") or title), str(s.get("tagline_hi", "")), stats, music, out)
    s.setdefault("name_hi", title)
    if not a.no_upload:
        upload(ch, out, s, media.get("credit", ""))
        USED.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        M.log(f"❌ फेल: {e}")
        sys.exit(1)
