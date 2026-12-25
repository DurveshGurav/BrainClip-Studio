"""Engagement Brain for BrainClip Studio.

Predicts how engaging a candidate clip will be BEFORE it is cut, using only
signals we can measure locally and cheaply:

  * transcript  - hook words in the first 2s, questions, numbers, emotion,
                  curiosity gaps, payoff/reveal at the end, filler, pacing
  * timing      - dead air (gaps between words), words/sec, start/end silence
  * audio       - loudness energy + peaks + silence ratio (ffmpeg, optional)
  * motion      - scene changes / visual movement (ffmpeg, optional)

Every clip gets an Engagement Score 0-100, subscores, plain-language reasons,
warnings and concrete fix suggestions. Pure functions are unit-testable with
no video at all; ffmpeg analysis degrades gracefully to transcript-only.

No network, no API key, no new dependencies (stdlib only).
"""
import csv
import io
import json
import math
import os
import re
import subprocess

# ---------------------------------------------------------------- lexicons
HOOK_WORDS = {
    "stop", "wait", "never", "nobody", "everyone", "secret", "truth", "wrong",
    "mistake", "shocking", "insane", "crazy", "impossible", "free", "money",
    "million", "billion", "dangerous", "dead", "died", "kill", "killed",
    "warning", "beware", "hidden", "banned", "illegal", "fail", "failed",
    "win", "won", "lose", "lost", "first", "last", "only", "biggest",
    "worst", "best", "fastest", "rich", "poor", "scam", "lie", "lied",
    "real", "actually", "finally", "suddenly", "imagine", "listen", "look",
    "watch", "guess", "why", "how", "what", "watch", "proof", "exposed",
    # Hindi/Hinglish hook words speakers in these videos actually say (detection data)
    "ruk", "ruko", "suno", "dekho", "socho", "galti", "sach", "jhooth",
    "paisa", "crore", "lakh", "khatra", "khatarnak", "kabhi", "koi",
}
EMOTION_WORDS = {
    "love", "hate", "scared", "afraid", "fear", "angry", "happy", "sad",
    "cry", "crying", "laugh", "laughing", "funny", "amazing", "awesome",
    "terrible", "horrible", "beautiful", "proud", "ashamed", "excited",
    "shocked", "surprised", "wow", "omg", "damn", "hell", "god", "please",
    "sorry", "thank", "believe", "dream", "hope", "pain", "hurt", "die",
}
CURIOSITY_PHRASES = (
    "but then", "and then", "until", "because of that", "what happened",
    "you won't believe", "you wont believe", "turns out", "the reason",
    "here's why", "heres why", "wait for", "at the end", "in the end",
    "lekin", "phir kya", "uske baad", "pata hai", "malum hai",
)
PAYOFF_WORDS = {
    "finally", "result", "revealed", "reveal", "answer", "so", "therefore",
    "that's why", "thats why", "lesson", "learned", "won", "solved",
    "finished", "done", "yes", "exactly", "see", "dekha", "samjha",
    "isliye", "matlab", "toh", "phir",
}
FILLER_WORDS = {"um", "uh", "er", "hmm", "like", "basically", "actually",
                "you know", "matlab", "toh", "woh", "yeh", "na", "bhai"}
WEAK_OPENERS = (
    "hello", "hi guys", "hey guys", "welcome", "today we", "in this video",
    "namaste", "assalam", "good morning", "good evening", "so today",
    "subscribe", "like and", "channel", "intro",
)
STOPWORDS = set("""the a an and or but if then else of at by for with about into
through after over between out against during without before under around among
is are was were be been being have has had do does did will would shall should
can could may might must i you he she it we they me him her us them my your his
its our their this that these those am an as so too very just""".split())

PRESETS = {
    # weights: hook, emotion, pacing, payoff, audio, motion, loop
    "balanced": dict(hook=25, emotion=15, pacing=15, payoff=15, audio=10, motion=10, loop=10),
    "podcast":  dict(hook=30, emotion=15, pacing=15, payoff=20, audio=10, motion=0,  loop=10),
    "gaming":   dict(hook=20, emotion=20, pacing=10, payoff=10, audio=15, motion=20, loop=5),
    "stream":   dict(hook=25, emotion=20, pacing=10, payoff=10, audio=15, motion=10, loop=10),
    "reaction": dict(hook=20, emotion=30, pacing=10, payoff=15, audio=15, motion=5,  loop=5),
}
MODES = {  # brain mode -> (min_score default, ask_llm multiplier)
    "quality":  (65, 3),
    "balanced": (50, 2),
    "quantity": (0, 1),
}


def _words(text):
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def _clamp(x, lo=0.0, hi=100.0):
    return max(lo, min(hi, float(x)))


def grade(score):
    return ("S" if score >= 85 else "A" if score >= 75 else "B" if score >= 65
            else "C" if score >= 50 else "D" if score >= 35 else "F")


# ------------------------------------------------------------ transcript brain
def analyze_transcript(segments, start, end):
    """segments: [(s,e,text), ...] full-video transcript. Returns dict."""
    dur = max(0.1, end - start)
    inside = [(s, e, t) for s, e, t in segments if e > start and s < end]
    text = " ".join(t for _, _, t in inside)
    ws = _words(text)
    first = " ".join(t for s, e, t in inside if s < start + 2.5)
    first_ws = _words(first)[:14]
    last = " ".join(t for s, e, t in inside if e > end - 4)
    last_ws = _words(last)
    reasons, warnings, fixes = [], [], []

    # --- hook (first 2.5s) ---
    hook = 30.0
    hits = [w for w in first_ws if w in HOOK_WORDS]
    hook += min(35, len(hits) * 14)
    if "?" in first:
        hook += 18; reasons.append("Opens with a question - instant curiosity")
    if re.search(r"\d", first):
        hook += 12; reasons.append("Number in the opening makes it concrete")
    if hits:
        reasons.append(f"Hook word in first 2s: '{hits[0]}'")
    low_first = first.lower().strip()
    if any(low_first.startswith(w) for w in WEAK_OPENERS):
        hook -= 35
        warnings.append("Starts with greeting/intro - viewers swipe away")
        fixes.append("Start the clip at the first strong sentence, skip the intro")
    if not first_ws:
        hook = 5
        warnings.append("No speech in first 2.5s - dead opening")
        fixes.append("Trim leading silence so speech starts at frame 1")
    if len(first_ws) >= 4 and hook < 55:
        fixes.append("Add big hook text on screen for the first 2 seconds")
    hook = _clamp(hook)

    # --- emotion / curiosity ---
    emo_hits = [w for w in ws if w in EMOTION_WORDS]
    emo = _clamp(25 + min(55, len(emo_hits) * 9) + text.count("!") * 6)
    if emo_hits:
        reasons.append(f"Emotion present ('{emo_hits[0]}') - people share feelings")
    cur = sum(1 for p in CURIOSITY_PHRASES if p in text.lower())
    if cur:
        emo = _clamp(emo + cur * 7)
        reasons.append("Curiosity gap ('but then...') keeps viewers watching")
    if "?" in text:
        emo = _clamp(emo + 6)

    # --- pacing + dead air ---
    wps = len(ws) / dur
    if 2.2 <= wps <= 3.4:
        pacing = 92
    elif 1.7 <= wps < 2.2 or 3.4 < wps <= 4.0:
        pacing = 72
    elif 1.2 <= wps < 1.7 or 4.0 < wps <= 4.6:
        pacing = 50
    else:
        pacing = 28
    gaps, prev_end = [], None
    for s, e, _ in inside:
        if prev_end is not None and s - prev_end > 0.7:
            gaps.append(s - prev_end)
        prev_end = max(prev_end or e, e)
    dead = sum(gaps)
    dead_ratio = dead / dur
    pacing = _clamp(pacing - dead_ratio * 160)
    if dead_ratio > 0.12:
        warnings.append(f"{dead:.1f}s dead air inside clip ({dead_ratio*100:.0f}%)")
        fixes.append("Cut pauses longer than 0.7s or pick a tighter moment")
    if wps < 1.4 and ws:
        warnings.append(f"Slow speech ({wps:.1f} words/sec) - feels draggy")
    fillers = sum(1 for w in ws if w in FILLER_WORDS)
    if ws and fillers / len(ws) > 0.06:
        pacing = _clamp(pacing - 10)
        warnings.append("Lots of filler words")

    # --- payoff at end ---
    payoff = 35.0
    pay_hits = [w for w in last_ws if w in PAYOFF_WORDS]
    payoff += min(35, len(pay_hits) * 13)
    if "!" in last:
        payoff += 15; reasons.append("Ends on an exclamation - payoff lands")
    if "?" in last:
        payoff += 12; reasons.append("Ends on a question - drives comments")
    if last.strip().endswith((".", "!", "?")):
        payoff += 8
    else:
        warnings.append("Clip may end mid-sentence")
        fixes.append("Extend to the end of the sentence / reaction")
    if pay_hits:
        reasons.append("Payoff/reveal language near the end")
    payoff = _clamp(payoff)

    # --- loopability: end echoes start ---
    loop = 30.0
    shared = set(first_ws) & set(last_ws) - STOPWORDS
    loop += min(40, len(shared) * 16)
    if shared:
        reasons.append(f"Loopable: end echoes opening ('{sorted(shared)[0]}')")
    if "?" in first and pay_hits:
        loop += 20
    loop = _clamp(loop)

    return dict(hook=round(hook), emotion=round(emo), pacing=round(pacing),
                payoff=round(payoff), loop=round(loop), words=len(ws),
                wps=round(wps, 2), dead_air=round(dead, 1),
                text=text, reasons=reasons, warnings=warnings, fixes=fixes)


# ------------------------------------------------------------ ffmpeg signals
def _run(cmd, timeout=60):
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout, encoding="utf-8", errors="replace")
    except Exception:
        return None


def analyze_audio(ffmpeg, video, start, end):
    """Loudness energy, peak and silence ratio for the clip window."""
    dur = max(0.1, end - start)
    r = _run([ffmpeg, "-nostdin", "-ss", f"{start:.2f}", "-t", f"{dur:.2f}",
              "-i", video, "-vn", "-af",
              "volumedetect,silencedetect=noise=-35dB:d=0.7", "-f", "null", "-"])
    if not r:
        return None
    err = r.stderr or ""
    mean = re.search(r"mean_volume:\s*(-?[\d.]+) dB", err)
    peak = re.search(r"max_volume:\s*(-?[\d.]+) dB", err)
    sil = sum(float(x) for x in re.findall(r"silence_duration:\s*([\d.]+)", err))
    if not mean:
        return None
    mean_db, peak_db = float(mean.group(1)), float(peak.group(1)) if peak else -99
    # -30dB mean = quiet/flat, -14dB = loud/energetic; big peak-mean gap = dynamics
    energy = _clamp((mean_db + 32) / 18 * 70 + min(30, max(0, peak_db - mean_db - 6) * 3))
    energy = _clamp(energy - (sil / dur) * 70)
    return dict(score=round(energy), mean_db=mean_db, peak_db=peak_db,
                silence=round(sil, 1))


def analyze_motion(ffmpeg, video, start, end):
    """Scene changes per 10s + frame-difference movement, sampled cheaply."""
    dur = max(0.1, end - start)
    r = _run([ffmpeg, "-nostdin", "-ss", f"{start:.2f}", "-t", f"{dur:.2f}",
              "-i", video, "-an", "-vf",
              "fps=2,scale=160:-2,select='gt(scene,0.35)',metadata=print",
              "-f", "null", "-"], timeout=90)
    if not r:
        return None
    cuts = len(re.findall(r"lavfi\.scene_score", r.stderr or ""))
    per10 = cuts / dur * 10
    # 0 cuts in a talk clip is normal (neutral 45); frequent cuts = visual energy
    score = 45 if cuts == 0 else _clamp(45 + per10 * 14)
    return dict(score=round(score), scene_cuts=cuts)


def best_thumbnail_time(ffmpeg, video, start, end):
    """Time of the most 'interesting' frame (largest scene change), else 1s in."""
    dur = max(0.1, end - start)
    r = _run([ffmpeg, "-nostdin", "-ss", f"{start:.2f}", "-t", f"{dur:.2f}",
              "-i", video, "-an", "-vf",
              "fps=2,scale=160:-2,select='gt(scene,0.25)',metadata=print",
              "-f", "null", "-"], timeout=90)
    best_t, best_s = start + min(1.0, dur / 2), 0.0
    if r:
        times = re.findall(r"pts_time:([\d.]+).*?lavfi\.scene_score=([\d.]+)",
                           r.stderr or "", re.S)
        for t, s in times:
            if float(s) > best_s:
                best_s, best_t = float(s), start + float(t)
    return round(best_t, 2)


# ------------------------------------------------------------ combined score
def score_clip(segments, start, end, ffmpeg=None, video=None,
               preset="balanced", llm_score=None):
    """Full Engagement Brain verdict for one candidate clip."""
    t = analyze_transcript(segments, start, end)
    sub = dict(hook=t["hook"], emotion=t["emotion"], pacing=t["pacing"],
               payoff=t["payoff"], loop=t["loop"], audio=None, motion=None)
    reasons, warnings, fixes = list(t["reasons"]), list(t["warnings"]), list(t["fixes"])
    thumb = None
    if ffmpeg and video and os.path.exists(video):
        a = analyze_audio(ffmpeg, video, start, end)
        if a:
            sub["audio"] = a["score"]
            if a["score"] >= 70:
                reasons.append("High audio energy - voice has punch")
            if a["silence"] > (end - start) * 0.15:
                warnings.append(f"{a['silence']}s silence in audio")
        m = analyze_motion(ffmpeg, video, start, end)
        if m:
            sub["motion"] = m["score"]
            if m["scene_cuts"] >= 3:
                reasons.append(f"{m['scene_cuts']} scene changes - picture keeps moving")
        thumb = best_thumbnail_time(ffmpeg, video, start, end)
    w = PRESETS.get(preset, PRESETS["balanced"])
    num = den = 0.0
    for k, weight in w.items():
        if sub.get(k) is not None and weight:
            num += sub[k] * weight; den += weight
    brain = num / den if den else 0
    # Blend with the LLM's virality judgement when we have it: brain is the
    # measured signal, LLM is taste. 60/40 keeps measurements in charge.
    if llm_score is not None:
        try:
            final = 0.6 * brain + 0.4 * float(llm_score)
        except Exception:
            final = brain
    else:
        final = brain
    final = int(round(_clamp(final)))
    if sub["hook"] < 50:
        fixes.append("Weak first 2s: start later, at the strongest line")
    if sub["payoff"] < 50:
        fixes.append("No clear payoff: extend to the reveal/reaction")
    return dict(score=final, grade=grade(final), subscores=sub,
                reasons=reasons[:5], warnings=warnings[:4],
                fixes=list(dict.fromkeys(fixes))[:4],
                words=t["words"], wps=t["wps"], dead_air=t["dead_air"],
                thumbnail_time=thumb, preset=preset)


def rank_clips(clips, segments, ffmpeg=None, video=None, preset="balanced",
               mode="balanced", min_score=None):
    """Score + sort candidate clip dicts (start/end[/virality_score]).
    Attaches clip['brain']. Quality mode drops clips under the threshold
    (but always keeps the single best so a run never returns empty)."""
    for c in clips:
        c["brain"] = score_clip(segments, float(c["start"]), float(c["end"]),
                                ffmpeg, video, preset,
                                llm_score=c.get("virality_score"))
        c["engagement_score"] = c["brain"]["score"]
    ranked = sorted(clips, key=lambda c: -c["engagement_score"])
    floor = MODES.get(mode, MODES["balanced"])[0] if min_score is None else min_score
    kept = [c for c in ranked if c["engagement_score"] >= floor]
    return kept or ranked[:1]


def trim_dead_air(segments, start, end, pad_start=0.05, pad_end=0.35):
    """Snap clip bounds to actual speech so it never opens/closes on silence."""
    inside = [(s, e) for s, e, _ in segments if e > start and s < end]
    if not inside:
        return start, end
    ns = max(start, inside[0][0] - pad_start)
    ne = min(end, inside[-1][1] + pad_end)
    return (round(ns, 2), round(ne, 2)) if ne - ns >= 5 else (start, end)


# ------------------------------------------------------------ text generation
def keywords(text, n=8):
    freq = {}
    for w in _words(text):
        if len(w) > 3 and w not in STOPWORDS:
            freq[w] = freq.get(w, 0) + 1
    return [w for w, _ in sorted(freq.items(), key=lambda kv: -kv[1])[:n]]


def suggest_hook(segments, start, end):
    """Big on-screen hook text from the strongest opening line."""
    inside = [t.strip() for s, e, t in segments if e > start and s < start + 6]
    line = " ".join(inside)
    line = re.sub(r"\s+", " ", line).strip(" .")
    if len(line) > 52:
        line = line[:52].rsplit(" ", 1)[0] + "..."
    return line[:1].upper() + line[1:] if line else ""


def suggest_title_tags(segments, start, end, preset="balanced"):
    text = " ".join(t for s, e, t in segments if e > start and s < end)
    kw = keywords(text)
    hook = suggest_hook(segments, start, end)
    title = (hook[:57] + "...") if len(hook) > 60 else hook
    base = {"podcast": ["podcast", "podcastclips"], "gaming": ["gaming", "gameplay"],
            "stream": ["stream", "livestream"], "reaction": ["reaction", "viral"],
            "balanced": ["shorts", "viral"]}.get(preset, ["shorts", "viral"])
    tags = list(dict.fromkeys(kw[:6] + base + ["fyp", "trending"]))[:10]
    return dict(title=title, hashtags=["#" + t for t in tags], keywords=kw)


# ------------------------------------------------------------ report export
def report_rows(clips):
    rows = []
    for i, c in enumerate(clips, 1):
        b = c.get("brain", {})
        sub = b.get("subscores", {})
        rows.append({
            "clip": i, "file": c.get("file", f"clip_{i}.mp4"),
            "start": c.get("start"), "end": c.get("end"),
            "engagement_score": b.get("score"), "grade": b.get("grade"),
            "hook": sub.get("hook"), "emotion": sub.get("emotion"),
            "pacing": sub.get("pacing"), "payoff": sub.get("payoff"),
            "audio": sub.get("audio"), "motion": sub.get("motion"),
            "loop": sub.get("loop"), "title": c.get("title", ""),
            "hook_options": "; ".join(c.get("hook_options", [])),
            "best_start_shift": c.get("best_start_shift", 0),
            "tightened_saved": c.get("tightened_saved", 0),
            "face_mode": (c.get("face_plan") or {}).get("mode", ""),
            "reasons": "; ".join(b.get("reasons", [])),
            "warnings": "; ".join(b.get("warnings", [])),
            "fixes": "; ".join(b.get("fixes", [])),
        })
    return rows


def write_reports(clips, outdir):
    rows = report_rows(clips)
    with open(os.path.join(outdir, "brain_report.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2, ensure_ascii=False)
    if rows:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
        with open(os.path.join(outdir, "brain_report.csv"), "w", encoding="utf-8", newline="") as f:
            f.write(buf.getvalue())
    return rows

# ------------------------------------------------------------ Brain v3
FILLER_SINGLE = {"um", "uh", "er", "erm", "hmm", "uhh", "umm"}

def hook_options(segments, start, end, title=""):
    """3 rule-based hook rewrites from the clip's own words. No invented facts:
    templates only reframe keywords / the strongest opening line."""
    text = " ".join(t for s, e, t in segments if e > start and s < end)
    kw = keywords(text, 5)
    topic = kw[0] if kw else "this"
    opening = suggest_hook(segments, start, end).rstrip(".")
    num = re.search(r"\b\d[\d,.]*\s*(?:lakh|crore|million|billion|k|%|rupees?|dollars?)?\b", text, re.I)
    opts = []
    if opening and len(opening) >= 12:
        opts.append(opening if opening.endswith(("?", "!")) else opening + " 👀")
    if num:
        opts.append(f"Nobody talks about this {num.group(0).strip()} {topic} secret 😳")
    opts.append(f"Wait — the truth about {topic} nobody told you 👀")
    opts.append(f"Stop scrolling. This {topic} moment changes everything 🔥")
    if title:
        t = clean_hook(title)
        if t and t.lower() not in [o.lower() for o in opts]:
            opts.insert(1, t)
    out = []
    for o in opts:
        o = re.sub(r"\s+", " ", o).strip()
        if o and o.lower() not in [x.lower() for x in out]:
            out.append(o[:80])
    return out[:3]

def clean_hook(t):
    return re.sub(r"\s+", " ", str(t or "")).strip()

def best_start(segments, start, end, window=5.0, ffmpeg=None, video=None,
               min_gain=8):
    """Scan segment starts in ±window, pick strongest hook second.
    Shifts end by the same delta so duration is preserved.
    Returns (new_start, new_end, shift_seconds, hook_score)."""
    dur = end - start
    cands = sorted({round(max(0.0, s), 2) for s, e, _ in segments
                    if start - window <= s <= start + window})
    if round(start, 2) not in cands:
        cands.append(round(start, 2))
    def hook_at(s):
        t = analyze_transcript(segments, s, s + dur)
        score = t["hook"]
        if ffmpeg and video and os.path.exists(video):
            a = analyze_audio(ffmpeg, video, s, s + 2.5)
            if a:
                score = 0.8 * score + 0.2 * a["score"]
        return score
    base = hook_at(start)
    best_s, best_score = start, base
    for s in cands:
        if s + dur <= 0:
            continue
        sc = hook_at(s)
        # small penalty for moving, so we only shift for a real gain
        if sc - abs(s - start) * 1.5 > best_score:
            best_s, best_score = s, sc
    if best_s != start and best_score - base >= min_gain:
        shift = round(best_s - start, 2)
        return round(best_s, 2), round(end + shift, 2), shift, round(best_score)
    return start, end, 0.0, round(base)

def tighten_plan(words, start, end, remove_pauses=True, remove_fillers=False,
                 pause_threshold=0.7, keep_pause=0.25):
    """Keep-intervals (absolute times) with long pauses / filler words cut.
    words: [(s,e,word)]. Returns dict(intervals, saved, new_duration)."""
    inside = [(max(s, start), min(e, end), w) for s, e, w in words
              if e > start and s < end]
    if not inside or (not remove_pauses and not remove_fillers):
        return dict(intervals=[(start, end)], saved=0.0,
                    new_duration=round(end - start, 2))
    intervals = []
    cur_s, cur_e = start, None
    prev_e = start
    for s, e, w in inside:
        is_filler = remove_fillers and w.strip().lower().strip(".,!?") in FILLER_SINGLE
        gap = s - prev_e
        if remove_pauses and gap > pause_threshold and cur_e is not None:
            intervals.append((cur_s, prev_e + keep_pause / 2))
            cur_s = s - keep_pause / 2
        if is_filler:
            if cur_e is not None and s > cur_s:
                intervals.append((cur_s, s))
            cur_s = e
            cur_e = None
        else:
            cur_e = e
        prev_e = max(prev_e, e)
    tail = end if cur_e is not None else cur_s
    if tail > cur_s:
        intervals.append((cur_s, tail))
    # merge overlaps / tiny slivers
    merged = []
    for s, e in sorted(intervals):
        s, e = max(start, s), min(end, e)
        if e - s < 0.08:
            continue
        if merged and s <= merged[-1][1] + 0.05:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((round(s, 2), round(e, 2)))
    if not merged:
        merged = [(start, end)]
    new_dur = sum(e - s for s, e in merged)
    return dict(intervals=merged, saved=round((end - start) - new_dur, 2),
                new_duration=round(new_dur, 2))

def remap_words(words, intervals):
    """Map word timestamps onto the tightened timeline (for captions)."""
    out, offset = [], 0.0
    for s, e in intervals:
        for ws, we, w in words:
            if we > s and ws < e:
                out.append((round(offset + max(ws, s) - s, 2),
                            round(offset + min(we, e) - s, 2), w))
        offset += e - s
    return out

def retention_curve(segments, start, end):
    """Second-by-second predicted retention 0-100 + boring-second marks."""
    dur = int(math.ceil(end - start))
    curve, level = [], 96.0
    for i in range(dur):
        t0, t1 = start + i, start + i + 1
        seg = [t for s, e, t in segments if e > t0 and s < t1]
        text = " ".join(seg).lower()
        ws = _words(text)
        if not ws:
            level -= 9  # dead second: viewers leave
        else:
            level -= 1.2  # natural decay
            if any(w in HOOK_WORDS or w in EMOTION_WORDS for w in ws):
                level += 4
            if "?" in text or "!" in text:
                level += 3
            if len(ws) >= 3:
                level += 1.5
            if any(w in FILLER_SINGLE for w in ws):
                level -= 3
        level = max(5.0, min(99.0, level))
        curve.append(dict(t=i, score=round(level), boring=bool(level < 55 or not ws)))
    return curve

def emotion_peaks(segments, start, end, n=3):
    peaks = []
    for s, e, t in segments:
        if e > start and s < end:
            ws = _words(t)
            hits = sum(1 for w in ws if w in EMOTION_WORDS or w in HOOK_WORDS)
            if hits or "!" in t:
                peaks.append((hits + t.count("!"), round(s - start, 1)))
    return [t for _, t in sorted(peaks, reverse=True)[:n]]

def face_focus(video, start, end, segments=None):
    """Speaker focus plan. Uses OpenCV Haar face detection when opencv is
    installed (it is already a BrainClip Studio dependency); otherwise falls back
    to a centre punch-in zoom on emotion peaks. Never raises."""
    peaks = emotion_peaks(segments or [], start, end)
    plan = dict(mode="punch-in", cx=0.5, cy=0.42, zoom=1.15, peaks=peaks,
                faces=0, note="Centre punch-in zoom (face detection unavailable)")
    try:
        import cv2  # optional at runtime; in requirements.txt
        cascade_path = os.path.join(cv2.data.haarcascades,
                                    "haarcascade_frontalface_default.xml")
        if not os.path.exists(cascade_path):
            return plan
        face_cascade = cv2.CascadeClassifier(cascade_path)
        cap = cv2.VideoCapture(video)
        if not cap.isOpened():
            return plan
        centers, dur = [], max(0.1, end - start)
        for frac in (0.15, 0.35, 0.55, 0.75, 0.9):
            cap.set(cv2.CAP_PROP_POS_MSEC, (start + dur * frac) * 1000)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            h, w = frame.shape[:2]
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = face_cascade.detectMultiScale(gray, 1.1, 5, minSize=(40, 40))
            if len(faces):
                x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
                centers.append(((x + fw / 2) / w, (y + fh / 2) / h))
        cap.release()
        if centers:
            cx = sorted(c[0] for c in centers)[len(centers) // 2]
            cy = sorted(c[1] for c in centers)[len(centers) // 2]
            plan.update(mode="face", cx=round(cx, 3), cy=round(cy, 3),
                        zoom=1.25, faces=len(centers),
                        note=f"Face detected in {len(centers)}/5 sampled frames - zoom centred on speaker")
    except Exception:
        pass
    return plan

def zoom_filter(plan):
    """ffmpeg crop centred on (cx,cy) at plan zoom; safe for any input size."""
    if not plan:
        return ""
    z = float(plan.get("zoom", 1.15))
    cx, cy = float(plan.get("cx", 0.5)), float(plan.get("cy", 0.42))
    return (f"crop=w='iw/{z}':h='ih/{z}'"
            f":x='max(0,min(iw-iw/{z},{cx}*iw-iw/{z}/2))'"
            f":y='max(0,min(ih-ih/{z},{cy}*ih-ih/{z}/2))'")
