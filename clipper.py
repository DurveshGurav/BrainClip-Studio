"""BrainClip Studio v12 - link/video -> vertical captioned clips + score, title, description, tags.
Free stack: yt-dlp + faster-whisper (local) + ffmpeg (auto) + Groq (or Gemini) free API key.
Usage: python clipper.py "https://youtube.com/..." [-n 3] [--min 45] [--max 60] [--blur] [--model base]
       [--no-title] [--caption-style bold_pop]
"""
import argparse, json, os, re, subprocess, sys, time

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")  # avoid OpenMP DLL conflicts
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
import requests
try:
    import engagement_brain as brain
except Exception:
    brain = None
try:
    import content_modes as cmode
except Exception:
    cmode = None
try:
    import imageio_ffmpeg
except Exception:  # even if libraries are partly installed, do not crash; show a clear error
    imageio_ffmpeg = None

HERE = os.path.dirname(os.path.abspath(__file__))
def _find_ffmpeg():
    try:
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.exists(exe):
            return exe
    except Exception:
        pass
    import shutil
    return shutil.which("ffmpeg") or "ffmpeg"


FFMPEG = _find_ffmpeg()
LAST_FFMPEG_ERR = ""
HOME = os.path.expanduser("~")
APP_DIR = os.path.join(HOME, ".gt_clipper")          # key and error log live here (outside the shared folder)
KEY_FILE = os.path.join(APP_DIR, "key.txt")
OLD_KEY_FILE = os.path.join(HERE, "key.txt")
OUT_ROOT = os.environ.get("GT_CLIPPER_OUT") or os.path.join(HOME, "Videos", "GTClipper")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
_KEY = None


GUI = os.environ.get("VC_GUI") == "1"   # when run from the GUI there is no input(), only @@markers


def say(step):
    if GUI:
        print("@@STEP@@ " + step, flush=True)


def gui_exit(marker, code, msg=""):
    print(marker + (" " + msg.replace("\n", " | ") if msg else ""), flush=True)
    os._exit(code)


class DownloadFail(Exception):
    def __init__(self, msg, blocked=False):
        super().__init__(msg)
        self.blocked = blocked


def _groq_ok(k):
    """True = key works, False = invalid, None = could not be checked (internet/limit)."""
    try:
        r = requests.get("https://api.groq.com/openai/v1/models", headers={"Authorization": f"Bearer {k}"}, timeout=20)
        if r.status_code == 200:
            return True
        if r.status_code in (401, 403):
            return False
    except Exception:
        pass
    return None


LEGACY_APP_DIR = os.path.join(HOME, ".viral_clipper")  # key from the old "Viral Clipper" name, so it still works after the rebrand


def _saved_key():
    os.makedirs(APP_DIR, exist_ok=True)
    k = os.environ.get("GROQ_API_KEY", "").strip()
    if not k and os.path.exists(KEY_FILE):
        k = open(KEY_FILE, encoding="utf-8").read().strip()
    if not k:  # if a saved key from before the rebrand (Viral Clipper) exists, use it
        legacy = os.path.join(LEGACY_APP_DIR, "key.txt")
        if os.path.exists(legacy):
            k = open(legacy, encoding="utf-8").read().strip()
            if k:
                open(KEY_FILE, "w", encoding="utf-8").write(k)
    if not k and os.path.exists(OLD_KEY_FILE):  # move the old key out of the folder (to avoid leaking it)
        k = open(OLD_KEY_FILE, encoding="utf-8").read().strip()
        if k:
            open(KEY_FILE, "w", encoding="utf-8").write(k)
        try:
            os.remove(OLD_KEY_FILE)
        except Exception:
            pass
    return k


def get_key():
    """Asks for the Groq key once, checks it and saves it. Never asks again."""
    global _KEY
    if _KEY:
        return _KEY
    k = _saved_key()
    if k.startswith("gsk_"):
        if _groq_ok(k) is not False:
            _KEY = k
            return k
        print("The saved key no longer works. A new key is needed.\n")
        try:
            os.remove(KEY_FILE)
        except Exception:
            pass
    if GUI:
        gui_exit("@@NEED_KEY@@", 4)
    print("=" * 60)
    print(" First time only: you need a FREE Groq key (for the AI, no card required)")
    print("  1) console.groq.com/keys  (opening in your browser now)")
    print("  2) Log in with Google")
    print("  3) Click 'Create API Key' and copy the key (it starts with gsk_)")
    print("  4) Right-click here to paste it, then press Enter")
    print("=" * 60)
    try:
        import webbrowser
        webbrowser.open("https://console.groq.com/keys")
    except Exception:
        pass
    for _ in range(5):
        k = input("\nPaste your Groq key: ").strip().strip('"').strip("'")
        if not k.startswith("gsk_"):
            print("That does not look like a Groq key (it should start with gsk_). Try again.")
            continue
        ok = _groq_ok(k)
        if ok is False:
            print("Groq did not accept this key. Did you copy the whole key? Try again.")
            continue
        open(KEY_FILE, "w", encoding="utf-8").write(k)
        print("Key saved (you will not be asked again).\n")
        _KEY = k
        return k
    sys.exit("No valid Groq key. Create a new key at console.groq.com/keys and run again.")


def _blocked(msg):
    m = msg.lower()
    return any(x in m for x in ("sign in", "not a bot", "429", "too many requests", "cookies", "confirm you"))


def download(src, workdir):
    if os.path.exists(src):
        return os.path.abspath(src)
    if not re.match(r"^(https?://|www\.|youtu)", src.strip(), re.I):
        raise DownloadFail("Link or file not found. Enter a full link (https://...) or a valid file path.")
    import yt_dlp
    base = {
        "format": "bv*[height<=1080]+ba/b[height<=1080]/b",
        "merge_output_format": "mp4",
        "outtmpl": os.path.join(workdir, "source.%(ext)s"),
        "ffmpeg_location": FFMPEG,
        "noplaylist": True,
        "retries": 10,
        "fragment_retries": 10,
        "extractor_retries": 5,
        "socket_timeout": 60,
        "no_check_certificate": True,
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        },
    }
    try:  # YouTube needs a JavaScript runtime (deno); use the pip-installed deno
        import deno
        base["js_runtimes"] = {"deno": {"path": deno.find_deno_bin()}}
    except Exception:
        pass
    attempts = []
    for cf in (os.path.join(HERE, "cookies.txt"), os.path.join(APP_DIR, "cookies.txt")):
        if os.path.exists(cf):
            attempts.append(("cookies.txt", {"cookiefile": cf}))
            break
    attempts.append(("normal", {}))
    if not GUI or os.environ.get("VC_BROWSER_COOKIES") == "1":
        for b in ("firefox", "edge", "chrome", "brave"):
            attempts.append((f"{b} browser login", {"cookiesfrombrowser": (b,)}))
    last = ""
    for name, extra in attempts:
        try:
            if name != "normal":
                print(f"  (YouTube blocked it, retrying with {name}...)")
            with yt_dlp.YoutubeDL({**base, **extra}) as y:
                y.download([src])
            for f in os.listdir(workdir):
                if f.startswith("source.") and not f.endswith((".part", ".json", ".ytdl")):
                    return os.path.join(workdir, f)
        except Exception as ex:
            last = str(ex)
            if name == "normal" and not _blocked(last):
                break  # a private/removed-video type problem; cookies will not help
            time.sleep(2)
    if _blocked(last):
        raise DownloadFail(
            "YouTube blocked the download (bot check or limit). Try this:\n"
            "  1) Wait 10-15 minutes, then run again (retrying too often makes YouTube block you)\n"
            "  2) Log in to YouTube in Firefox, close Firefox, then run again\n"
            "  3) Or download the video yourself and enter its file path below", blocked=True)
    raise DownloadFail("Video download failed: " + (last[:300] or "unknown error") +
                       "\n  Is the link correct? Is the video private/removed? Or download it yourself and enter the file path.")


def load_audio(path):
    import numpy as np
    r = subprocess.run([FFMPEG, "-nostdin", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                       capture_output=True)
    if r.returncode != 0 or not r.stdout:
        sys.exit("Could not extract audio: " + r.stderr.decode(errors="ignore")[-400:])
    return np.frombuffer(r.stdout, dtype=np.float32)


_whisper_cache = {}


def transcribe(path, model_name):
    try:
        from faster_whisper import WhisperModel
    except Exception as ex:
        sys.exit("Whisper failed to load (DLL problem). Install the Microsoft Visual C++ runtime: "
                 "https://aka.ms/vs/17/release/vc_redist.x64.exe  then run again.  (" + str(ex)[:150] + ")")
    audio = load_audio(path)
    print("Transcribing (the AI model downloads the first time, 1-3 min)...")
    if model_name not in _whisper_cache:
        try:
            _whisper_cache[model_name] = WhisperModel(model_name, device="cpu", compute_type="int8",
                                 num_workers=4, cpu_threads=max(4, os.cpu_count() or 4))
        except Exception as ex:
            sys.exit("Whisper model download/load failed. Check your internet connection and run again. (" + str(ex)[:200] + ")")
    model = _whisper_cache[model_name]
    segs, info = model.transcribe(audio, word_timestamps=True, vad_filter=True,
                                  beam_size=1, best_of=1, temperature=0,
                                  condition_on_previous_text=False,
                                  vad_parameters={"min_silence_duration_ms": 500})
    total = info.duration or 1
    segments, words = [], []
    for s in segs:
        t = s.text.strip()
        if t:
            segments.append((s.start, s.end, t))
        for w in (s.words or []):
            words.append((w.start, w.end, w.word.strip()))
        print(f"  {int(s.end / total * 100)}%", end="\r")
    print(f"Done. Language: {info.language}, duration: {int(total)}s")
    return segments, words, total


def build_prompt(transcript, n, mn, mx, total, wrap):
    shape = '{"clips": [ ... ]}' if wrap else "a JSON array"
    return f"""You are an expert short-form video editor who has studied thousands of viral YouTube Shorts / Reels / TikToks.
From this timestamped transcript (full video length {total:.0f}s) pick the {n} parts with the HIGHEST real viral potential.

What makes a part viral:
- HOOK: the first 3 seconds grab instantly (shocking claim, mystery, danger, conflict, big question, strong emotion). Never start with greetings, intros, sponsors or filler.
- ARC: a mini story with build-up and a payoff - twist, reveal, punchline or cliffhanger. Ending on a cliffhanger or punchline is best.
- EMOTION: peaks of fear, suspense, humor, shock, awe, anger or surprise.
- STANDALONE: makes full sense without the rest of the video.
- DENSITY: no dead air, rambling, repetition or slow explanation.
Skip: intros/outros, recaps, subscribe/like requests, anything needing earlier context.

Rules: each clip {mn}-{mx} seconds (never longer than {mx}); start exactly where a sentence begins; end exactly where a sentence ends; clips must not overlap; use only timestamps that exist in the transcript.
Return ONLY {shape} of {n} objects with keys:
start (number), end (number), virality_score (0-100 integer, honest and varied), score_reason (one short line),
title (catchy, curiosity-driven, under 60 chars, no emojis), description (2-3 punchy lines + a call to action),
tags (array of 8-12 hashtag words without #), youtube_tags (array of 15-20 search keyword phrases, lowercase, no #, total under 450 characters).
Write everything in English.

TRANSCRIPT:
{transcript}"""


def parse_json(txt):
    txt = re.sub(r"<think>.*?</think>", "", txt, flags=re.S)
    txt = re.sub(r"^```(?:json)?|```$", "", txt.strip()).strip()
    i = min([x for x in (txt.find("["), txt.find("{")) if x >= 0] or [0])
    j = max(txt.rfind("]"), txt.rfind("}")) + 1
    data = json.loads(txt[i:j])
    if isinstance(data, dict):
        data = data.get("clips") or next(iter(data.values()))
    return data


GROQ_PREFS = ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b", "qwen/qwen3-32b", "llama-3.1-8b-instant"]
_groq_cands = None


def groq_candidates(key):
    global _groq_cands
    if _groq_cands is None:
        ids = []
        try:
            r = requests.get("https://api.groq.com/openai/v1/models", headers={"Authorization": f"Bearer {key}"}, timeout=60)
            ids = [m["id"] for m in r.json().get("data", [])]
        except Exception:
            pass
        bad = ("whisper", "guard", "tts", "orpheus", "playai", "safeguard", "embed", "compound", "distil")
        c = [m for m in GROQ_PREFS if m in ids]
        c += [i for i in ids if i not in c and not any(x in i for x in bad)]
        _groq_cands = c or GROQ_PREFS
        if os.environ.get("GROQ_MODEL"):
            _groq_cands.insert(0, os.environ["GROQ_MODEL"])
    return _groq_cands


def call_groq(prompt, key):
    url = "https://api.groq.com/openai/v1/chat/completions"
    last = ""
    for model in list(groq_candidates(key)):
        for json_mode in (True, False):
            body = {"model": model, "temperature": 0.6,
                    "messages": [{"role": "user", "content": prompt}]}
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            if "gpt-oss" in model:
                body["reasoning_effort"] = "low"
            for attempt in range(5):
                r = requests.post(url, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=180)
                if r.status_code in (429, 503):
                    time.sleep(20 * (attempt + 1))
                    continue
                break
            if r.status_code == 200:
                try:
                    out = parse_json(r.json()["choices"][0]["message"]["content"])
                except Exception as ex:
                    last = f"{model}: parse fail {ex}"
                    continue
                _groq_cands.remove(model)
                _groq_cands.insert(0, model)
                return out
            last = f"{model}: {r.status_code} {r.text[:200]}"
            if r.status_code in (401, 403):
                sys.exit("Groq key is invalid or blocked. Delete key.txt and enter a new key. " + last)
    sys.exit("No Groq model worked. " + last)


def call_gemini(prompt, key):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.7}}
    for attempt in range(4):
        r = requests.post(url, params={"key": key}, json=body, timeout=180)
        if r.status_code in (429, 503):
            time.sleep(15 * (attempt + 1))
            continue
        if r.status_code != 200:
            sys.exit(f"Gemini error {r.status_code}: {r.text[:300]}")
        return parse_json(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    sys.exit("Gemini is busy/rate-limited. Run again in a little while.")


def chunk_segments(segments, max_chars=8000):
    chunks, cur, size = [], [], 0
    for s in segments:
        line = f"[{s[0]:.1f}-{s[1]:.1f}] {s[2]}"
        if cur and size + len(line) > max_chars:
            chunks.append(cur)
            cur, size = [], 0
        cur.append(line)
        size += len(line) + 1
    if cur:
        chunks.append(cur)
    return chunks


def pick_top(clips, n, total, mn):
    good = []
    for c in sorted(clips, key=lambda c: -float(c.get("virality_score", 0))):
        try:
            s, e = float(c["start"]), min(float(c["end"]), total)
        except Exception:
            continue
        if e - s < max(10, mn - 15):
            continue
        if any(s < float(g["end"]) and e > float(g["start"]) for g in good):
            continue
        good.append(c)
        if len(good) == n:
            break
    return good


def snap_clip(c, segments, total, mn, mx):
    """Move start/end to sentence (segment) boundaries, duration <= mx."""
    try:
        s, e = float(c["start"]), float(c["end"])
    except Exception:
        return None
    starts = [x[0] for x in segments]
    s = min(starts, key=lambda x: abs(x - s))
    cand = [x[1] for x in segments if x[1] > s + 5 and x[1] - s <= mx]
    if not cand:
        return None
    e = min(cand, key=lambda x: abs(x - e))
    s, e = max(0.0, s - 0.1), min(total, e + 0.3)
    if e - s > mx:
        e = s + mx
    c["start"], c["end"] = round(s, 2), round(e, 2)
    return c


def excerpt(segments, s, e):
    t = " ".join(x[2] for x in segments if x[0] >= s - 0.5 and x[1] <= e + 0.5)
    return t if len(t) < 900 else t[:600] + " ... " + t[-300:]


def llm(prompt, key):
    return call_groq(prompt, key) if key.startswith("gsk_") else call_gemini(prompt, key)


def ask_llm(segments, n, mn, mx, total):
    key = get_key()
    groq = key.startswith("gsk_")
    if groq:
        chunks = chunk_segments(segments)
    else:
        chunks = [[f"[{s:.1f}-{e:.1f}] {t}" for s, e, t in segments]]
    target = max(n * 2, 8)
    per = max(2, -(-target // len(chunks)))
    found = []
    for i, ch in enumerate(chunks, 1):
        print(f"  AI analysis {i}/{len(chunks)}...")
        found += llm(build_prompt("\n".join(ch), per, mn, mx, total, True), key)
        if groq and i < len(chunks):
            time.sleep(30)
    cands = []
    for c in found:
        c = snap_clip(c, segments, total, mn, mx)
        if c:
            cands.append(c)
    cands = pick_top(cands, max(n + 4, 8), total, mn)
    if len(cands) > 1:
        print("  AI final judging (picking the most viral parts)...")
        if groq:
            time.sleep(20)
        lines = "\n\n".join(
            f"ID {i}: [{c['start']:.0f}s-{c['end']:.0f}s] \"{c.get('title', '')}\"\n{excerpt(segments, c['start'], c['end'])}"
            for i, c in enumerate(cands))
        jp = ("You are a strict viral-content analyst. Score each candidate short clip 0-100 for REAL viral potential: "
              "hook in the first 3 seconds, emotional peak, payoff/cliffhanger, standalone clarity, shareability. "
              "Be harsh and use the full range; most clips should score below 80.\n"
              'Return ONLY {"scores": [{"id": 0, "virality_score": 0, "score_reason": "short reason"}, ...]} for every ID.\n\n' + lines)
        try:
            for r in llm(jp, key):
                c = cands[int(r["id"])]
                c["virality_score"] = int(r["virality_score"])
                if r.get("score_reason"):
                    c["score_reason"] = r["score_reason"]
        except (Exception, SystemExit) as ex:
            print("  (final judging skipped, using the earlier scores)", ex if not isinstance(ex, SystemExit) else "")
    return pick_top(cands, n, total, mn)


def ass_time(t):
    t = max(t, 0)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def clean_title(t):
    t = re.sub(r"[\U00010000-\U0010FFFF\u2600-\u27BF\uFE0F]", "", t or "")
    t = t.replace("{", "(").replace("}", ")").replace("\\", " ").strip()
    return re.sub(r"\s+", " ", t)


def wrap_title(t, width=17):
    import textwrap
    lines = textwrap.wrap(t, width=width) or [t]
    return lines


from caption_styles import CAPTION_STYLES, DEFAULT_CAPTION_STYLE  # noqa: E402


def _hex_to_ass(hex_color, default="&H00FFFFFF"):
    h=(hex_color or "").strip().lstrip("#")
    if len(h)==6 and all(c in "0123456789abcdefABCDEF" for c in h):
        r,g,b=h[0:2],h[2:4],h[4:6]
        return f"&H00{b}{g}{r}".upper()
    return default

def make_ass(words, start, end, out, title="", style=DEFAULT_CAPTION_STYLE, show_title=True, ratio="9:16", cap_y_frac=0.767,
             caption_color="", caption_size=100, title_color="", title_size=100):
    W, H = _ratio_dims(ratio)
    CAP_Y = int(H * cap_y_frac)  # caption height for the content mode
    st = CAPTION_STYLES.get(style) or CAPTION_STYLES[DEFAULT_CAPTION_STYLE]
    ws = [(max(a - start, 0), min(b, end) - start, w) for a, b, w in words if a >= start - 0.05 and a < end]
    merged = []
    for a, b, w in ws:  # attach fragments like ",000" / "'s" / "." to the previous word
        if merged and re.match(r"^[,.;:!?%)'\u2019]", w):
            merged[-1] = (merged[-1][0], b, merged[-1][2] + w)
        else:
            merged.append((a, b, w))
    groups, cur = [], []
    for w in merged:
        if cur and (len(cur) >= 3 or w[0] - cur[-1][1] > 0.6):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)

    lines = wrap_title(clean_title(title)) if show_title else []
    tsize = int((96 if len(lines) <= 2 else (84 if len(lines) == 3 else 72)) * max(50,min(200,title_size or 100))/100)
    cap_size = int(92 * st.get("size_scale",1) * max(50,min(200,caption_size or 100))/100)
    cap_font = st.get("font","Arial")
    cap_primary = _hex_to_ass(caption_color) if caption_color else "&H00FFFFFF"
    title_primary = _hex_to_ass(title_color) if title_color else "&H00FFFFFF"
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Title,Arial,{tsize},{title_primary},&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,8,50,50,150,1
Style: Cap,{cap_font},{cap_size},{cap_primary},&H000000FF,&H00000000,{st['back']},-1,0,0,0,100,100,0,0,{st['border_style']},{st['outline']},{st['shadow']},5,40,40,0,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    evs = []  # [start, end, text]
    for g in groups:
        for i, w in enumerate(g):
            s0 = w[0]
            e0 = g[i + 1][0] if i + 1 < len(g) else w[1] + 0.1
            parts = []
            for j, x in enumerate(g):
                word = x[2].upper().replace("{", "").replace("}", "")
                if j == i:
                    parts.append(f"{st['active']}{word}{{\\r}}")
                else:
                    parts.append(f"{st['idle']}{word}{{\\r}}" if st['idle'] else word)
            evs.append([s0, e0, " ".join(parts)])
    # never overlap: the previous caption disappears as soon as the next arrives
    for i in range(1, len(evs)):
        if evs[i][0] < evs[i - 1][0] + 0.06:
            evs[i][0] = evs[i - 1][0] + 0.06
        evs[i - 1][1] = min(evs[i - 1][1], evs[i][0])
    for ev_ in evs:
        if ev_[1] < ev_[0] + 0.06:
            ev_[1] = ev_[0] + 0.06
    ev = []
    if lines:
        txt = "\\N".join(lines)
        ev.append(f"Dialogue: 1,{ass_time(0)},{ass_time(end - start)},Title,,0,0,0,,{{\\fad(250,0)}}{txt}")
    for s0, e0, text in evs:
        ev.append(f"Dialogue: 2,{ass_time(s0)},{ass_time(e0)},Cap,,0,0,0,,{{\\an5\\pos({W // 2},{CAP_Y})}}{text}")
    with open(out, "w", encoding="utf-8") as f:
        f.write(head + "\n".join(ev) + "\n")


def _ratio_dims(ratio):
    """Return (W, H, crop_filter) for given ratio string."""
    r = {"9:16": (1080,1920), "16:9": (1920,1080), "1:1": (1080,1080), "4:5": (1080,1350)}.get(ratio, (1080,1920))
    return r[0], r[1]


def build_filter(mode="stack", ratio="9:16", ass_name=None, zoom=""):
    """Pure ffmpeg filter builder. ass_name=None (captions OFF) => the filter
    graph contains NO subtitles/drawtext at all. Unit-tested."""
    W, H = _ratio_dims(ratio)
    sub = f"subtitles=filename='{os.path.basename(ass_name)}'" if ass_name else ""
    half_h = H // 2
    pre = (zoom + ",") if zoom else ""
    if mode == "fill":
        vf = f"{pre}crop=ih*{W}/{H}:ih,scale={W}:{H},setsar=1" + (f",{sub}" if sub else "")
        return ["-vf", vf]
    if mode == "blur":
        vfilt = (f"[0:v]{pre}fps=30,split=2[a][b];"
                 f"[b]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=25:5[bg];"
                 f"[a]scale={W}:{half_h}:force_original_aspect_ratio=decrease[fg];"
                 f"[bg][fg]overlay=(W-w)/2:(H-h)/2" + (f",{sub}" if sub else "") + "[o]")
    else:
        vfilt = (f"color=c=black:s={W}x{H}:r=30[bg];"
                 f"[0:v]{pre}fps=30,scale={W}:{half_h}:force_original_aspect_ratio=decrease[v];"
                 f"[bg][v]overlay=(W-w)/2:(H-h)/2:shortest=1" + (f",{sub}" if sub else "") + "[o]")
    return ["-filter_complex", vfilt, "-map", "[o]", "-map", "0:a?"]


def render_tightened(src, intervals, out_path, outdir):
    """Concat keep-intervals into one tightened file (A/V sync kept).
    Returns True on success; caller falls back to the original on False."""
    if len(intervals) <= 1:
        return False
    parts, labels = [], []
    for i, (s, e) in enumerate(intervals):
        parts.append(f"[0:v]trim=start={s:.2f}:end={e:.2f},setpts=PTS-STARTPTS[v{i}];"
                     f"[0:a]atrim=start={s:.2f}:end={e:.2f},asetpts=PTS-STARTPTS[a{i}]")
        labels.append(f"[v{i}][a{i}]")
    fc = ";".join(parts) + ";" + "".join(labels) + f"concat=n={len(intervals)}:v=1:a=1[v][a]"
    cmd = [FFMPEG, "-y", "-i", src, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", out_path]
    r = subprocess.run(cmd, cwd=outdir, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.returncode == 0 and os.path.exists(os.path.join(outdir, out_path))


def cut(src, start, end, ass_name, out_name, outdir, mode="stack", ratio="9:16", zoom="", filter_args=None):
    dur = end - start
    fc = filter_args if filter_args else build_filter(mode, ratio, ass_name, zoom)
    inputs = [FFMPEG, "-y", "-ss", f"{start:.2f}", "-i", src, "-t", f"{dur:.2f}"]
    cmd = inputs + fc + ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "26",
                         "-pix_fmt", "yuv420p", "-r", "30", "-threads", "0",
                         "-c:a", "aac", "-b:a", "128k",
                         "-movflags", "+faststart", out_name]
    global LAST_FFMPEG_ERR
    try:
        r = subprocess.run(cmd, cwd=outdir, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except Exception as ex:
        LAST_FFMPEG_ERR = f"ffmpeg did not run: {ex}"
        print("ERROR: " + LAST_FFMPEG_ERR)
        return False
    if r.returncode != 0:
        LAST_FFMPEG_ERR = (r.stderr or "")[-700:]
        print("ERROR: ffmpeg failed. Details:\n" + LAST_FFMPEG_ERR)
        return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", nargs="?")
    ap.add_argument("-n", type=int, default=4, help="number of clips")
    ap.add_argument("--min", type=int, default=50)
    ap.add_argument("--max", type=int, default=60)
    ap.add_argument("--fill", action="store_true", help="centre-crop the clip to fill the screen (no title/layout)")
    ap.add_argument("--blur", action="store_true", help="clip in the middle with a blurred background")
    ap.add_argument("--model", default="base", help="tiny/base/small (small = better Hindi, slow)")
    ap.add_argument("--no-title", action="store_true", help="do not show the clip title on screen")
    ap.add_argument("--caption-style", default=DEFAULT_CAPTION_STYLE, choices=list(CAPTION_STYLES), help="caption look")
    ap.add_argument("--no-captions", action="store_true", help="turn captions off")
    ap.add_argument("--ratio", default="9:16", help="output aspect ratio: 9:16, 16:9, 1:1, 4:5")
    ap.add_argument("--outdir", default=None, help="create clips in this folder (for live stream chunks)")
    ap.add_argument("--brain-mode", default="balanced", choices=["quality","balanced","quantity","off"],
                    help="Engagement Brain: quality=only strong clips, balanced=default, quantity=keep all, off=old behaviour")
    ap.add_argument("--brain-preset", default="balanced",
                    choices=["balanced","podcast","gaming","stream","reaction"], help="scoring tuned for the content type")
    ap.add_argument("--min-score", type=int, default=None, help="reject clips below this engagement score (0-100)")
    ap.add_argument("--no-trim-dead-air", action="store_true", help="do not trim silence at the clip start/end")
    ap.add_argument("--no-best-start", action="store_true", help="Brain: do not shift the start to the strongest hook second")
    ap.add_argument("--no-hook-rewrite", action="store_true", help="Brain: do not generate 3 hook options")
    ap.add_argument("--no-remove-pauses", action="store_true", help="Brain: do not cut long pauses inside the clip")
    ap.add_argument("--remove-fillers", action="store_true", help="Brain: also cut um/uh filler words")
    ap.add_argument("--face-zoom", action="store_true", help="Brain: zoom on the speaker face (centre punch-in if no face is found)")
    ap.add_argument("--content-mode", default="general", choices=["general","podcast","gaming","stream"],
                    help="Content mode: podcast=active-speaker switching, gaming=facecam corner+gameplay, stream=big facecam split")
    ap.add_argument("--facecam-corner", default="tr", choices=["tl","tr","bl","br"], help="Gaming mode facecam corner")
    ap.add_argument("--stream-split", default="top", choices=["top","bottom"], help="Stream mode facecam at the top or bottom")
    ap.add_argument("--no-speaker-switch", action="store_true", help="disable camera switching in Podcast mode")
    ap.add_argument("--no-peak-zoom", action="store_true", help="disable punch zoom on emotion peaks")
    ap.add_argument("--caption-color", default="", help="caption colour hex #RRGGBB (empty = style default)")
    ap.add_argument("--caption-size", type=int, default=100, help="caption size percent 50-200")
    ap.add_argument("--caption-y", type=int, default=0, help="caption height percent 10-95 (0 = mode default)")
    ap.add_argument("--title-color", default="", help="hook title colour hex #RRGGBB")
    ap.add_argument("--title-size", type=int, default=100, help="hook title size percent 50-200")
    ap.add_argument("--chat-hook", action="store_true", help="Stream mode: chat-style hook overlay (hook text instead of the title)")
    a = ap.parse_args()
    if cmode is not None:
        a.content_mode = cmode.normalize_mode(a.content_mode)
        if a.content_mode != "general" and a.brain_preset == "balanced":
            a.brain_preset = cmode.MODE_PRESET[a.content_mode]  # Brain weights for the mode
    get_key()  # key first (once), then the link
    src = a.source or input("\nPaste the video link (or file path): ").strip().strip('"')

    outdir = os.path.abspath(a.outdir) if a.outdir else os.path.join(OUT_ROOT, time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(outdir, exist_ok=True)
    say("Loading the video..." if os.path.exists(src) else "Downloading the video...")
    try:
        video = download(src, outdir)
    except DownloadFail as ex:
        if GUI:
            import shutil
            shutil.rmtree(outdir, ignore_errors=True)
            gui_exit("@@DOWNLOAD_BLOCKED@@" if ex.blocked else "@@DOWNLOAD_FAILED@@", 3, str(ex))
        print("\n" + str(ex))
        p = input("\nEnter the video file path (or press Enter to quit): ").strip().strip('"')
        if not p or not os.path.exists(p):
            sys.exit("Video not found. Try again later.")
        video = os.path.abspath(p)
    say("Building the transcript (the AI is listening to the video)...")
    segments, words, total = transcribe(video, a.model)
    if not segments:
        say("No speech found, cutting by scenes instead...")
        print("No speech found — cutting the video into equal parts...")
        # scene-based: divide video into n equal clips
        clip_dur = max(a.min, min(a.max, total / max(a.n, 1)))
        clips = []
        for i in range(a.n):
            s = i * clip_dur
            e = min(s + clip_dur, total - 0.5)
            if e - s < a.min:
                break
            clips.append({"start": s, "end": e, "title": f"Clip {i+1}", "virality_score": 70,
                           "hook": "", "description": "", "tags": [], "youtube_tags": []})
    else:
        print("AI is finding the best moments...")
        say("AI is finding the most viral parts...")
        want = a.n if (brain is None or a.brain_mode == "off") else min(10, a.n + 4)
        clips = ask_llm(segments, want, a.min, a.max, total)
    clips = sorted(clips, key=lambda c: -c.get("virality_score", 0))
    if brain is not None and a.brain_mode != "off" and segments:
        say("Engagement Brain is scoring every clip...")
        if not a.no_trim_dead_air:
            for c in clips:
                c["start"], c["end"] = brain.trim_dead_air(segments, float(c["start"]), float(c["end"]))
        if not a.no_best_start:
            for c in clips:
                ns, ne, shift, _hs = brain.best_start(segments, float(c["start"]), float(c["end"]),
                                                      ffmpeg=FFMPEG, video=video)
                if shift and 0 <= ns and ne <= total:
                    c["start"], c["end"], c["best_start_shift"] = ns, ne, shift
                    print(f"  Best Start: {shift:+.1f}s shift (stronger hook)")
        clips = brain.rank_clips(clips, segments, FFMPEG, video,
                                 preset=a.brain_preset, mode=a.brain_mode,
                                 min_score=a.min_score)[:a.n]
        for c in clips:
            sug = brain.suggest_title_tags(segments, float(c["start"]), float(c["end"]), a.brain_preset)
            c.setdefault("hook_text", brain.suggest_hook(segments, float(c["start"]), float(c["end"])))
            if not a.no_hook_rewrite:
                c["hook_options"] = brain.hook_options(segments, float(c["start"]), float(c["end"]), c.get("title", ""))
            c["retention"] = brain.retention_curve(segments, float(c["start"]), float(c["end"]))
            if a.face_zoom:
                c["face_plan"] = brain.face_focus(video, float(c["start"]), float(c["end"]), segments)
            if not c.get("tags"):
                c["tags"] = [t.lstrip("#") for t in sug["hashtags"]]
            print(f"  Brain {c['brain']['score']}/100 ({c['brain']['grade']}) "
                  f"{c['start']:.0f}s-{c['end']:.0f}s {c.get('title','')}")
        if not a.no_hook_rewrite and clips:
            try:  # LLM hook rewrite if a key is already configured; rule-based fallback stays
                _k = _saved_key()
                if _k:
                    _lines = "\n".join(f"ID {i}: {excerpt(segments, float(c['start']), float(c['end']))[:400]}"
                                       for i, c in enumerate(clips))
                    _out = llm("Rewrite each clip opening into 3 short scroll-stopping hook texts "
                               "(max 8 words each, curiosity, no invented facts, English only). "
                               'Return ONLY {"hooks": [{"id": 0, "hooks": ["..","..",".."]}]} for every ID.\n' + _lines, _k)
                    for _r in _out:
                        _hooks = [str(h).strip()[:80] for h in _r.get("hooks", []) if str(h).strip()][:3]
                        if len(_hooks) == 3:
                            clips[int(_r["id"])]["hook_options"] = _hooks
            except (Exception, SystemExit):
                pass  # rule-based hooks already set

    report = []
    for i, c in enumerate(clips, 1):
        s = max(0.0, float(c["start"]))
        e = min(total, float(c["end"]))
        if e - s < 5:
            continue
        ass, name = f"clip_{i}.ass", f"clip_{i}.mp4"
        src_video, cs, ce, cwords = video, s, e, words
        c["tightened_saved"] = 0.0
        if brain is not None and a.brain_mode != "off" and words and (not a.no_remove_pauses or a.remove_fillers):
            plan = brain.tighten_plan(words, s, e, remove_pauses=not a.no_remove_pauses,
                                      remove_fillers=a.remove_fillers)
            if plan["saved"] > 0.3 and len(plan["intervals"]) > 1:
                tmp = f"clip_{i}_tight.mp4"
                if render_tightened(video, plan["intervals"], tmp, outdir):
                    src_video = os.path.join(outdir, tmp)
                    cwords = brain.remap_words(words, plan["intervals"])
                    cs, ce = 0.0, plan["new_duration"]
                    c["tightened_saved"] = plan["saved"]
                    print(f"  Silence/Filler Remover: cut {plan['saved']:.1f}s")
        # ---- Content Mode plan (podcast/gaming/stream); general = standard flow
        mode_args, cap_frac = None, 0.767
        c["mode_note"] = ""
        if cmode is not None and a.content_mode != "general":
            cap_frac = cmode.CAP_Y_FRAC[a.content_mode]
            rel_segments = [(max(0.0, ss - cs), max(0.0, ee - cs), tt)
                            for ss, ee, tt in (segments or []) if ee > cs and ss < ce] \
                if src_video == video else \
                [(w0, w1, w) for w0, w1, w in (cwords or [])]
            peaks = [] if a.no_peak_zoom or brain is None else \
                brain.emotion_peaks(rel_segments, 0, ce - cs)
            if a.content_mode == "podcast" and not a.no_speaker_switch:
                samples = cmode.detect_speaker_samples(src_video, cs, ce)
                plan = cmode.speaker_switch_plan(samples, rel_segments, cs, ce,
                                                 peak_times=peaks)
                c["mode_plan"] = plan
                c["mode_note"] = plan["note"]
                print(f"  Podcast mode: {plan['note']}")
            elif a.content_mode in ("gaming", "stream") and peaks:
                # peak punch zoom: zoomed intermediate first, then layout
                shots = cmode.peak_zoom_shots(ce - cs, peaks)
                if any(sh["zoom"] > 1.0 for sh in shots):
                    tmpz = f"clip_{i}_peakzoom.mp4"
                    zcmd = [FFMPEG, "-y", "-ss", f"{cs:.2f}", "-i", src_video,
                            "-t", f"{ce-cs:.2f}", "-filter_complex",
                            cmode.peak_zoom_filter(shots) + ";[0:a]anull[a]",
                            "-map", "[o]", "-map", "[a]", "-c:v", "libx264",
                            "-preset", "ultrafast", "-crf", "20",
                            "-pix_fmt", "yuv420p", "-c:a", "aac", tmpz]
                    zr = subprocess.run(zcmd, cwd=outdir, capture_output=True,
                                        text=True, encoding="utf-8", errors="replace")
                    if zr.returncode == 0 and os.path.exists(os.path.join(outdir, tmpz)):
                        if cwords:
                            cwords = [(w0 - cs, w1 - cs, w) for w0, w1, w in cwords]
                        src_video, cs, ce = os.path.join(outdir, tmpz), 0.0, ce - cs
                        c["mode_note"] = f"Peak punch zoom x{len(peaks)}"
            if a.chat_hook and a.content_mode == "stream" and c.get("hook_text"):
                c["title"] = c["hook_text"]  # chat-style hook overlay on top
        # CAPTIONS OFF = strictly no burned captions (and no .ass file left behind).
        # Title overlay is separate: it only renders when title is ON, via its own
        # title-only ASS with zero caption events.
        ass_path = None
        if not a.no_captions and cwords:
            make_ass(cwords, cs, ce, os.path.join(outdir, ass), c.get('title', ''),
                     style=a.caption_style, show_title=not a.no_title, ratio=a.ratio, cap_y_frac=(a.caption_y/100 if a.caption_y else cap_frac), caption_color=a.caption_color, caption_size=a.caption_size, title_color=a.title_color, title_size=a.title_size)
            ass_path = os.path.join(outdir, ass)
        elif not a.no_title and c.get('title'):
            make_ass([], cs, ce, os.path.join(outdir, ass), c.get('title', ''),
                     style=a.caption_style, show_title=True, ratio=a.ratio, cap_y_frac=(a.caption_y/100 if a.caption_y else cap_frac), caption_color=a.caption_color, caption_size=a.caption_size, title_color=a.title_color, title_size=a.title_size)
            ass_path = os.path.join(outdir, ass)
        print(f"Cutting clip {i} ({s:.0f}s-{e:.0f}s)...")
        say(f"Making clip {i} / {len(clips)}...")
        if cmode is not None and a.content_mode != "general":
            W, H = _ratio_dims(a.ratio)
            mode_args = cmode.mode_filter(a.content_mode, c.get("mode_plan"),
                                          corner=a.facecam_corner,
                                          split=a.stream_split, W=W, H=H,
                                          ass_name=ass_path)
            if not c["mode_note"]:
                c["mode_note"] = {"podcast": "Speaker crop (switching off)",
                                  "gaming": f"Facecam {a.facecam_corner.upper()} + gameplay",
                                  "stream": f"Facecam {a.stream_split} split"}[a.content_mode]
        zoom = brain.zoom_filter(c.get("face_plan")) if (brain is not None and a.face_zoom) else ""
        ok = cut(src_video, cs, ce, ass_path, name, outdir,
                 "fill" if a.fill else ("blur" if a.blur else "stack"),
                 ratio=a.ratio, zoom=zoom, filter_args=mode_args)
        if not ok:
            continue
        c["file"] = name
        b = c.get("brain") or {}
        if b.get("thumbnail_time") is not None:
            subprocess.run([FFMPEG, "-y", "-ss", f"{b['thumbnail_time']:.2f}", "-i", video,
                            "-frames:v", "1", "-q:v", "3", f"clip_{i}_thumb.jpg"],
                           cwd=outdir, capture_output=True)
        hashtags = " ".join("#" + re.sub(r"\W+", "", str(t)) for t in c.get("tags", []) if re.sub(r"\W+", "", str(t)))
        yt, seen, total_len = [], set(), 0
        for t in (c.get("youtube_tags") or c.get("tags") or []):
            t = re.sub(r"\s+", " ", str(t).lstrip("#").strip().lower())
            if t and t not in seen and total_len + len(t) + 2 <= 480:
                seen.add(t)
                yt.append(t)
                total_len += len(t) + 2
        report.append(f"""=== CLIP {i}: {name} ===
Virality Score: {c.get('virality_score')}/100  ({c.get('score_reason', '')})
Engagement Brain: {(c.get('brain') or {}).get('score','-')}/100 grade {(c.get('brain') or {}).get('grade','-')}  subscores {(c.get('brain') or {}).get('subscores',{})}
Brain reasons: {"; ".join((c.get('brain') or {}).get('reasons',[]))}
Brain warnings: {"; ".join((c.get('brain') or {}).get('warnings',[]))}
Brain fixes: {"; ".join((c.get('brain') or {}).get('fixes',[]))}
Hook text: {c.get('hook_text','')}
Hook options: {json.dumps(c.get('hook_options', []), ensure_ascii=False)}
Retention: {json.dumps([r['score'] for r in c.get('retention', [])])}
Content mode: {a.content_mode} | {c.get('mode_note','')}
Best start shift: {c.get('best_start_shift', 0)}s | Tightened saved: {c.get('tightened_saved', 0)}s | Face zoom: {(c.get('face_plan') or {}).get('mode','off')} {(c.get('face_plan') or {}).get('note','')}
Time: {s:.0f}s - {e:.0f}s
Title: {c.get('title')}

DESCRIPTION (with hashtags, ready to paste):
{c.get('description')}

{hashtags}

TAGS (for the YouTube upload "Tags" box, comma-separated):
{", ".join(yt)}
""")
    if not report:
        sys.exit("No clip could be created (ffmpeg problem). " + (LAST_FFMPEG_ERR.strip().splitlines() or ["Details are in the log."])[-1][:300])
    if brain is not None:
        try:
            brain.write_reports(clips, outdir)
        except Exception as ex:
            print("Brain report could not be created:", ex)
    txt = "\n".join(report)
    open(os.path.join(outdir, "results.txt"), "w", encoding="utf-8").write(txt)
    print("\n" + txt)
    print("Output folder:", outdir)
    if GUI:
        print("@@OUTDIR@@ " + outdir, flush=True)
    else:
        try:
            os.startfile(outdir)
        except Exception:
            pass


def flush_keys():
    try:
        import msvcrt
        while msvcrt.kbhit():
            msvcrt.getch()
    except Exception:
        pass


def wait_key():
    flush_keys()
    print("\nPress any key to close...")
    try:
        import msvcrt
        msvcrt.getch()
    except Exception:
        input()


def selfcheck():
    import tempfile
    errs = []
    for mod in ("requests", "yt_dlp", "imageio_ffmpeg", "numpy", "ctranslate2", "onnxruntime", "faster_whisper"):
        try:
            __import__(mod)
        except BaseException as ex:
            errs.append(f"{mod}: {str(ex)[:160]}")
    try:
        r = subprocess.run([FFMPEG, "-version"], capture_output=True, text=True, timeout=30, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            errs.append("ffmpeg did not run")
        else:
            print("ffmpeg:", (r.stdout.splitlines() or ["?"])[0][:80])
    except Exception as ex:
        errs.append(f"ffmpeg: {str(ex)[:120]}")
    if not errs:  # real mini-render: check captions (subtitles filter) + x264 + aac actually work
        try:
            d = tempfile.mkdtemp()
            make_ass([(0.1, 0.4, "test"), (0.5, 0.9, "check")], 0, 1.0, os.path.join(d, "t.ass"), "Check")
            r = subprocess.run([FFMPEG, "-y", "-f", "lavfi", "-i", "color=c=black:s=360x640:r=30:d=1", "-f", "lavfi",
                                "-i", "sine=frequency=440:d=1", "-vf", "subtitles=t.ass", "-c:v", "libx264", "-c:a", "aac",
                                "-t", "1", "out.mp4"], cwd=d, capture_output=True, text=True, timeout=120,
                               encoding="utf-8", errors="replace")
            if r.returncode != 0 or not os.path.exists(os.path.join(d, "out.mp4")):
                errs.append("ffmpeg mini-render fail (captions/encoder): " + (r.stderr or "")[-300:].replace("\n", " | "))
        except Exception as ex:
            errs.append(f"ffmpeg test: {str(ex)[:150]}")
    if errs:
        print("CHECK FAIL:")
        for e in errs:
            print("  -", e)
        return 1
    print("CHECK OK")
    return 0


def log_error(text):
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        open(os.path.join(APP_DIR, "error.txt"), "w", encoding="utf-8").write(text)
    except Exception:
        pass


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(selfcheck())
    try:
        main()
    except SystemExit as e:
        if e.code not in (None, 0):
            print("\nERROR:", e.code)
            log_error(str(e.code))
    except BaseException:
        import traceback
        tb = traceback.format_exc()
        print(tb)
        print("\nSomething went wrong. Please send a screenshot of this screen.")
        log_error(tb)
    if not GUI:
        wait_key()
