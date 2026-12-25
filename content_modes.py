"""Content Modes for BrainClip Studio: Podcast / Gaming / Stream / General.

Research basis: MODES_RESEARCH.md (viral podcast = active-speaker full-screen
switching; gaming/stream = facecam + gameplay split, peak punch zoom).

Pure planning functions are unit-testable with synthetic data; OpenCV face
sampling degrades gracefully (opencv is already a BrainClip Studio dependency).
Diarization here is "lite": mouth-region motion + transcript segments decide
who is probably talking. It is NOT true speaker identification.
"""
import os

MODES = ("general", "podcast", "gaming", "stream")
# mode -> brain preset name (weights live in engagement_brain.PRESETS)
MODE_PRESET = {"general": "balanced", "podcast": "podcast",
               "gaming": "gaming", "stream": "stream"}
# caption vertical position (fraction of height) per mode
CAP_Y_FRAC = {"general": 0.767, "podcast": 0.68, "gaming": 0.82, "stream": 0.44}
CORNERS = ("tl", "tr", "bl", "br")


def normalize_mode(m):
    m = (m or "general").strip().lower()
    return m if m in MODES else "general"


# ---------------------------------------------------------- speaker switching
def _cluster_faces(samples):
    """Cluster face centres across samples into speaker slots (by x position).
    Returns list of dicts {cx, cy} sorted left->right (max 3 speakers)."""
    pts = []
    for s in samples:
        for f in s.get("faces", []):
            pts.append((f["cx"], f.get("cy", 0.42)))
    if not pts:
        return []
    pts.sort()
    clusters = [[pts[0]]]
    for p in pts[1:]:
        if abs(p[0] - sum(c[0] for c in clusters[-1]) / len(clusters[-1])) < 0.18:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    # keep clusters seen in >=15% of samples, max 3 biggest
    need = max(1, int(len(samples) * 0.15))
    keep = [c for c in clusters if len(c) >= need] or clusters
    keep = sorted(keep, key=len, reverse=True)[:3]
    out = [{"cx": round(sum(c[0] for c in cl) / len(cl), 3),
            "cy": round(sum(c[1] for c in cl) / len(cl), 3)} for cl in keep]
    return sorted(out, key=lambda d: d["cx"])


def speaker_switch_plan(samples, segments, start, end, min_shot=1.2,
                        peak_times=()):
    """Decide active speaker per moment -> shot list for hard-cut switching.

    samples: [{t, faces:[{cx,cy,motion}]}] times relative to clip start.
    segments: [(s,e,text)] relative to clip start (speech present or not).
    Returns dict(shots=[{start,end,cx,cy,zoom,speaker}], switches=int,
                 speakers=int, note=str). Times relative to clip start.
    """
    dur = max(0.1, end - start)
    speakers = _cluster_faces(samples)
    if not speakers:
        return dict(shots=[dict(start=0.0, end=round(dur, 2), cx=0.5, cy=0.42,
                                zoom=1.0, speaker=0)],
                    switches=0, speakers=0,
                    note="No face found - centre crop (single-speaker fallback)")
    if len(speakers) == 1:
        sp = speakers[0]
        return dict(shots=[dict(start=0.0, end=round(dur, 2), cx=sp["cx"],
                                cy=sp["cy"], zoom=1.0, speaker=0)],
                    switches=0, speakers=1,
                    note="1 speaker detected - crop stays on them")

    def nearest(cx):
        return min(range(len(speakers)), key=lambda i: abs(speakers[i]["cx"] - cx))

    # score each speaker's mouth motion in 0.5s bins
    bins = []
    t = 0.0
    while t < dur:
        scores = [0.0] * len(speakers)
        for s in samples:
            if t <= s["t"] < t + 0.5:
                for f in s.get("faces", []):
                    scores[nearest(f["cx"])] += float(f.get("motion", 0.0))
        bins.append((t, scores))
        t += 0.5

    def speaking_at(tt):
        return any(s <= tt < e for s, e, _ in segments) if segments else True

    # pick active speaker per bin; hold previous during silence / weak motion
    active, cur = [], 0
    for bt, scores in bins:
        best = max(range(len(scores)), key=lambda i: scores[i])
        if speaking_at(bt + 0.25) and scores[best] > 0 and \
                scores[best] >= 1.4 * max(scores[cur], 1e-9):
            cur = best
        elif speaking_at(bt + 0.25) and scores[best] > 0 and scores[cur] == 0:
            cur = best
        active.append(cur)

    # bins -> shots, merge shots shorter than min_shot into neighbour
    shots = []
    for i, sp in enumerate(active):
        s0, e0 = i * 0.5, min(dur, (i + 1) * 0.5)
        if shots and shots[-1]["speaker"] == sp:
            shots[-1]["end"] = round(e0, 2)
        else:
            shots.append(dict(start=round(s0, 2), end=round(e0, 2), speaker=sp))
    changed = True
    while changed and len(shots) > 1:
        changed = False
        for i, sh in enumerate(shots):
            if sh["end"] - sh["start"] < min_shot:
                # absorb into previous (or next if first)
                if i > 0:
                    shots[i - 1]["end"] = sh["end"]
                    del shots[i]
                else:
                    shots[1]["start"] = sh["start"]
                    del shots[0]
                changed = True
                break
    # re-merge neighbours that became same speaker
    merged = []
    for sh in shots:
        if merged and merged[-1]["speaker"] == sh["speaker"]:
            merged[-1]["end"] = sh["end"]
        else:
            merged.append(dict(sh))
    for sh in merged:
        sp = speakers[sh["speaker"]]
        sh["cx"], sh["cy"] = sp["cx"], sp["cy"]
        # punch-in zoom when an emotion peak falls inside this shot
        sh["zoom"] = 1.18 if any(sh["start"] <= p < sh["end"]
                                 for p in peak_times) else 1.0
    return dict(shots=merged, switches=max(0, len(merged) - 1),
                speakers=len(speakers),
                note=f"{len(speakers)} speakers, {max(0, len(merged)-1)} "
                     f"camera switches (mouth-motion diarization-lite)")


def detect_speaker_samples(video, start, end, step=0.5):
    """Sample faces + mouth-region motion with OpenCV Haar. [] on any failure.
    Times in returned samples are relative to `start`."""
    samples = []
    try:
        import cv2
        cascade_path = os.path.join(cv2.data.haarcascades,
                                    "haarcascade_frontalface_default.xml")
        if not os.path.exists(cascade_path):
            return []
        cascade = cv2.CascadeClassifier(cascade_path)
        cap = cv2.VideoCapture(video)
        if not cap.isOpened():
            return []
        t = start
        while t < end:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, frame = cap.read()
            cap.set(cv2.CAP_PROP_POS_MSEC, (t + 0.14) * 1000)
            ok2, frame2 = cap.read()
            faces = []
            if ok and frame is not None:
                h, w = frame.shape[:2]
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                gray2 = cv2.cvtColor(frame2, cv2.COLOR_BGR2GRAY) \
                    if ok2 and frame2 is not None else gray
                for (x, y, fw, fh) in cascade.detectMultiScale(
                        gray, 1.1, 5, minSize=(40, 40)):
                    # mouth ROI = lower third of face; motion = mean abs diff
                    my0, my1 = y + int(fh * 0.62), y + fh
                    roi1 = gray[my0:my1, x:x + fw]
                    roi2 = gray2[my0:my1, x:x + fw]
                    motion = float(cv2.absdiff(roi1, roi2).mean()) \
                        if roi1.size and roi1.shape == roi2.shape else 0.0
                    faces.append(dict(cx=round((x + fw / 2) / w, 3),
                                      cy=round((y + fh / 2) / h, 3),
                                      motion=round(motion, 2)))
            samples.append(dict(t=round(t - start, 2), faces=faces))
            t += step
        cap.release()
    except Exception:
        return []
    return samples


# --------------------------------------------------------------- filter graphs
def _sub(ass_name):
    return f"subtitles=filename='{os.path.basename(ass_name)}'" if ass_name else ""


def podcast_filter(shots, W=1080, H=1920, ass_name=None):
    """Hard-cut between speaker crops (viral podcast style), then captions.
    Captions OFF (ass_name None) => no subtitles/drawtext in graph."""
    if not shots:
        shots = [dict(start=0.0, end=1.0, cx=0.5, cy=0.42, zoom=1.0)]
    parts, labels = [], []
    for i, sh in enumerate(shots):
        z = float(sh.get("zoom", 1.0))
        cx = float(sh.get("cx", 0.5))
        # crop width for target aspect, shrunk by punch zoom; x centred on speaker
        cw = f"min(iw,ih*{W}/{H})/{z}"
        parts.append(
            f"[0:v]trim=start={sh['start']:.2f}:end={sh['end']:.2f},"
            f"setpts=PTS-STARTPTS,fps=30,"
            f"crop=w='{cw}':h='ih/{z}':"
            f"x='max(0,min(iw-({cw}),{cx}*iw-({cw})/2))':"
            f"y='max(0,(ih-ih/{z})/2)',"
            f"scale={W}:{H},setsar=1[v{i}]")
        labels.append(f"[v{i}]")
    fc = ";".join(parts) + ";" + "".join(labels) + \
        f"concat=n={len(shots)}:v=1:a=0[vcat]"
    sub = _sub(ass_name)
    fc += f";[vcat]{sub}[o]" if sub else ";[vcat]null[o]"
    return ["-filter_complex", fc, "-map", "[o]", "-map", "0:a?"]


def gaming_filter(corner="tr", W=1080, H=1920, ass_name=None, peak_zoom=True):
    """Gameplay fills frame (centre crop), facecam cropped from chosen corner
    of source overlaid as rounded-corner-sized box top area. Peak punch zoom
    is applied by caller via shot plan; here layout only."""
    corner = corner if corner in CORNERS else "tr"
    cam_w, cam_h = int(W * 0.42), int(W * 0.42 * 9 / 16)
    src_x = {"tl": "0", "bl": "0", "tr": "iw-iw*0.34", "br": "iw-iw*0.34"}[corner]
    src_y = {"tl": "0", "tr": "0", "bl": "ih-ih*0.34", "br": "ih-ih*0.34"}[corner]
    ov_x = "24" if corner in ("tl", "bl") else f"W-w-24"
    ov_y = "90" if corner in ("tl", "tr") else f"H-h-{int(H*0.22)}"
    sub = _sub(ass_name)
    fc = (f"[0:v]fps=30,split=2[game][cam];"
          f"[game]crop=w='min(iw,ih*{W}/{H})':h=ih,scale={W}:{H},setsar=1[bg];"
          f"[cam]crop=w='iw*0.34':h='ih*0.34':x='{src_x}':y='{src_y}',"
          f"scale={cam_w}:{cam_h},setsar=1,"
          f"drawbox=x=0:y=0:w=iw:h=ih:color=white@0.85:t=4[cambox];"
          f"[bg][cambox]overlay={ov_x}:{ov_y}" +
          (f",{sub}" if sub else "") + "[o]")
    return ["-filter_complex", fc, "-map", "[o]", "-map", "0:a?"]


def stream_filter(split="top", W=1080, H=1920, ass_name=None):
    """Bigger facecam split: facecam top 40% / gameplay bottom 60%
    (or reversed). Facecam cropped from source top-centre region."""
    face_h = int(H * 0.40)
    game_h = H - face_h
    sub = _sub(ass_name)
    face = (f"[0:v]fps=30,split=2[a][b];"
            f"[a]crop=w='iw*0.62':h='ih*0.62':x='iw*0.19':y='0',"
            f"scale={W}:{face_h}:force_original_aspect_ratio=increase,"
            f"crop={W}:{face_h},setsar=1[face];"
            f"[b]crop=w='min(iw,ih*{W}/{game_h})':h=ih,scale={W}:{game_h},setsar=1[game];")
    stack = "[face][game]vstack=inputs=2" if split != "bottom" \
        else "[game][face]vstack=inputs=2"
    fc = face + stack + (f",{sub}" if sub else "") + "[o]"
    return ["-filter_complex", fc, "-map", "[o]", "-map", "0:a?"]


def mode_filter(mode, plan=None, corner="tr", split="top",
                W=1080, H=1920, ass_name=None):
    mode = normalize_mode(mode)
    if mode == "podcast":
        return podcast_filter((plan or {}).get("shots", []), W, H, ass_name)
    if mode == "gaming":
        return gaming_filter(corner, W, H, ass_name)
    if mode == "stream":
        return stream_filter(split, W, H, ass_name)
    return None  # general: caller uses existing build_filter unchanged


def peak_zoom_shots(duration, peak_times, window=0.9, zoom=1.25):
    """Shot list alternating normal / punched-in around peak seconds."""
    cuts = {0.0, round(float(duration), 2)}
    for p in peak_times or []:
        cuts.add(round(max(0.0, p - 0.15), 2))
        cuts.add(round(min(duration, p - 0.15 + window), 2))
    pts = sorted(c for c in cuts if 0 <= c <= duration)
    shots = []
    for a, b in zip(pts, pts[1:]):
        if b - a < 0.05:
            continue
        hot = any(a >= p - 0.16 and a < p - 0.15 + window for p in peak_times or [])
        shots.append(dict(start=a, end=b, cx=0.5, cy=0.45,
                          zoom=zoom if hot else 1.0))
    return shots or [dict(start=0.0, end=round(duration, 2), cx=0.5, cy=0.45, zoom=1.0)]


def peak_zoom_filter(shots):
    """Centre punch-in concat filter (video only; caller maps audio)."""
    parts, labels = [], []
    for i, sh in enumerate(shots):
        z = float(sh.get("zoom", 1.0))
        parts.append(
            f"[0:v]trim=start={sh['start']:.2f}:end={sh['end']:.2f},"
            f"setpts=PTS-STARTPTS,fps=30,"
            f"crop=w='iw/{z}':h='ih/{z}':x='(iw-iw/{z})/2':y='(ih-ih/{z})/2',"
            f"scale=w='trunc(iw*{z}/2)*2':h='trunc(ih*{z}/2)*2',setsar=1[v{i}]")
        labels.append(f"[v{i}]")
    return ";".join(parts) + ";" + "".join(labels) + \
        f"concat=n={len(shots)}:v=1:a=0[o]"
