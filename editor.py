"""BrainClip Studio v12 - post-clip Editor engine (original code).

Design ideas (concepts only, no copied code) are documented in
EDITOR_RESEARCH.md: timeline with trim handles + cut segments
(LosslessCut-style), draggable text/title layers over a preview
(OpenShot/OpenCut-style), and a single JSON edit document that the
frontend sends to the backend for an ffmpeg re-render.

The editor works on an already-made clip (1080x1920). It never touches
the original file: export writes ``<name>_edited.mp4`` next to it.
"""
import os
import re
import subprocess

from caption_styles import CAPTION_STYLES, DEFAULT_CAPTION_STYLE

W, H = 1080, 1920
HOME = os.path.expanduser("~")


def output_roots():
    roots = []
    env = os.environ.get("GT_CLIPPER_OUT")
    if env:
        roots.append(env)
    roots.append(os.path.join(HOME, "Videos", "GTClipper"))
    return [os.path.abspath(r) for r in roots]


def validate_clip_path(path):
    """Only clips inside the output folder may be edited/served.
    Returns the absolute path or raises ValueError."""
    if not path or not isinstance(path, str):
        raise ValueError("Clip path is missing.")
    p = os.path.abspath(os.path.expanduser(path.strip().strip('"')))
    if not p.lower().endswith(".mp4"):
        raise ValueError("Only .mp4 clips can be edited.")
    if not any(p == r or p.startswith(r + os.sep) for r in output_roots()):
        raise ValueError("This clip is outside the output folder - the editor only opens BrainClip output clips.")
    if not os.path.isfile(p):
        raise ValueError("Clip file not found.")
    return p


def clamp(v, lo, hi, default=None):
    try:
        v = float(v)
    except (TypeError, ValueError):
        v = default if default is not None else lo
    return max(lo, min(hi, v))


def frac_to_px(fx, fy):
    """Preview fraction (0..1, 0..1) -> export pixels on 1080x1920."""
    return (int(round(clamp(fx, 0.02, 0.98, 0.5) * W)),
            int(round(clamp(fy, 0.02, 0.98, 0.5) * H)))


def _ass_time(t):
    t = max(float(t), 0.0)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def _parse_ass_time(s):
    m = re.match(r"(\d+):(\d+):([\d.]+)", s or "")
    if not m:
        return 0.0
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def _hex_to_ass(hex_color, default="&H00FFFFFF"):
    h = (hex_color or "").strip().lstrip("#")
    if len(h) == 6 and all(c in "0123456789abcdefABCDEF" for c in h):
        return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()
    return default


def _clean_text(t):
    t = re.sub(r"[\U00010000-\U0010FFFF\u2600-\u27BF\uFE0F]", "", t or "")
    t = t.replace("{", "(").replace("}", ")").replace("\\", " ")
    return re.sub(r"\s+", " ", t).strip()


def parse_existing_ass(ass_path):
    """Read the clip's sibling .ass: caption lines (plain text + timing,
    consecutive duplicates from karaoke word-steps merged) and title."""
    lines, title = [], ""
    if not ass_path or not os.path.isfile(ass_path):
        return {"lines": lines, "title": title}
    try:
        raw = open(ass_path, encoding="utf-8", errors="replace").read()
    except Exception:
        return {"lines": lines, "title": title}
    for row in raw.splitlines():
        if not row.startswith("Dialogue:"):
            continue
        parts = row.split(",", 9)
        if len(parts) < 10:
            continue
        start, end, style, text = parts[1], parts[2], parts[3], parts[9]
        plain = _clean_text(re.sub(r"\{[^}]*\}", "", text).replace("\\N", " "))
        if style == "Title":
            if plain:
                title = plain
        elif style == "Cap" and plain:
            s, e = _parse_ass_time(start), _parse_ass_time(end)
            if lines and lines[-1]["text"] == plain:
                lines[-1]["end"] = max(lines[-1]["end"], e)
            else:
                lines.append({"text": plain, "start": round(s, 2), "end": round(e, 2)})
    return {"lines": lines, "title": title}


def map_time(t, trim_start, trim_end, cut_start, cut_end, speed):
    """Original clip time -> edited output time, or None if removed."""
    if t < trim_start or t > trim_end:
        return None
    if cut_end > cut_start and cut_start <= t < cut_end:
        return None
    out = t - trim_start
    if cut_end > cut_start and t >= cut_end:
        out -= (cut_end - cut_start)
    return out / speed


def output_duration(duration, p):
    ts = clamp(p.get("trim_start", 0), 0, max(duration - 0.2, 0), 0)
    te = clamp(p.get("trim_end", duration), ts + 0.2, duration, duration)
    cs, ce = _cut_range(p, ts, te)
    speed = clamp(p.get("speed", 1), 0.5, 2.0, 1)
    return max(0.2, (te - ts - max(0.0, ce - cs)) / speed)


def _cut_range(p, ts, te):
    cs = clamp(p.get("cut_start", 0), 0, te, 0)
    ce = clamp(p.get("cut_end", 0), 0, te, 0)
    if ce <= cs or cs <= ts or ce >= te:
        return 0.0, 0.0  # cut must be a middle section
    return cs, ce


def keep_intervals(duration, p):
    """[(start,end), ...] of the original clip that survives trim+cut."""
    ts = clamp(p.get("trim_start", 0), 0, max(duration - 0.2, 0), 0)
    te = clamp(p.get("trim_end", duration), ts + 0.2, duration, duration)
    cs, ce = _cut_range(p, ts, te)
    if ce > cs:
        return [(ts, cs), (ce, te)]
    return [(ts, te)]


def make_editor_ass(out_path, duration, p):
    """Regenerate captions/title/sticker ASS at dragged positions.
    Returns True if any event was written."""
    style_id = p.get("caption_style") or DEFAULT_CAPTION_STYLE
    st = CAPTION_STYLES.get(style_id) or CAPTION_STYLES[DEFAULT_CAPTION_STYLE]
    speed = clamp(p.get("speed", 1), 0.5, 2.0, 1)
    ts = clamp(p.get("trim_start", 0), 0, max(duration - 0.2, 0), 0)
    te = clamp(p.get("trim_end", duration), ts + 0.2, duration, duration)
    cs, ce = _cut_range(p, ts, te)
    out_dur = output_duration(duration, p)

    cap_size = int(92 * st.get("size_scale", 1) * clamp(p.get("caption_size", 100), 50, 200, 100) / 100)
    cap_font = st.get("font", "Arial")
    cap_primary = _hex_to_ass(p.get("caption_color")) if p.get("caption_color") else "&H00FFFFFF"
    title_primary = _hex_to_ass(p.get("title_color")) if p.get("title_color") else "&H00FFFFFF"
    sticker_primary = _hex_to_ass(p.get("sticker_color")) if p.get("sticker_color") else "&H0000D7FF"
    title_size = int(96 * clamp(p.get("title_size", 100), 50, 200, 100) / 100)
    sticker_size = int(72 * clamp(p.get("sticker_size", 100), 40, 250, 100) / 100)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Title,Arial,{title_size},{title_primary},&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,6,3,5,50,50,0,1
Style: Cap,{cap_font},{cap_size},{cap_primary},&H000000FF,&H00000000,{st['back']},-1,0,0,0,100,100,0,0,{st['border_style']},{st['outline']},{st['shadow']},5,40,40,0,1
Style: Sticker,Arial,{sticker_size},{sticker_primary},&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,6,3,5,40,40,0,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    ev = []
    # hook title at dragged position
    title = _clean_text(p.get("title", "")) if p.get("title_on", True) else ""
    if title:
        import textwrap
        txt = "\\N".join(textwrap.wrap(title, width=17) or [title])
        x, y = frac_to_px(p.get("title_x", 0.5), p.get("title_y", 0.10))
        ev.append(f"Dialogue: 1,{_ass_time(0)},{_ass_time(out_dur)},Title,,0,0,0,,"
                  f"{{\\an5\\pos({x},{y})\\fad(200,0)}}{txt}")
    # text sticker / logo text
    sticker = _clean_text(p.get("sticker_text", ""))
    if sticker:
        x, y = frac_to_px(p.get("sticker_x", 0.5), p.get("sticker_y", 0.88))
        ev.append(f"Dialogue: 3,{_ass_time(0)},{_ass_time(out_dur)},Sticker,,0,0,0,,"
                  f"{{\\an5\\pos({x},{y})}}{sticker}")
    # captions: edited lines keep original timing when count matches the
    # loaded lines; otherwise spread evenly over the kept range.
    if p.get("captions_on", True):
        raw_lines = [ln for ln in (p.get("caption_lines") or []) if _clean_text(
            ln.get("text", "") if isinstance(ln, dict) else str(ln))]
        cx, cy = frac_to_px(p.get("caption_x", 0.5), p.get("caption_y", 0.72))
        timed = []
        for ln in raw_lines:
            if isinstance(ln, dict) and ln.get("start") is not None and ln.get("end") is not None:
                timed.append((_clean_text(ln["text"]), float(ln["start"]), float(ln["end"])))
            else:
                timed.append((_clean_text(ln.get("text", "") if isinstance(ln, dict) else str(ln)), None, None))
        if timed and any(s is None for _, s, _ in timed):
            span = (te - ts) / len(timed)
            timed = [(t, ts + i * span, ts + (i + 1) * span) for i, (t, _, _) in enumerate(timed)]
        for text, s, e in timed:
            ms = map_time(s, ts, te, cs, ce, speed)
            me = map_time(min(e, te), ts, te, cs, ce, speed)
            if ms is None:
                continue
            if me is None or me <= ms:
                me = min(out_dur, ms + 0.8 / speed)
            words = text.upper().split()
            body = " ".join(f"{st['active']}{w}{{\\r}}" if i == 0 else
                            (f"{st['idle']}{w}{{\\r}}" if st["idle"] else w)
                            for i, w in enumerate(words))
            ev.append(f"Dialogue: 2,{_ass_time(ms)},{_ass_time(me)},Cap,,0,0,0,,"
                      f"{{\\an5\\pos({cx},{cy})}}{body}")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(head + "\n".join(ev) + "\n")
    return bool(ev)


def build_editor_filter(duration, p, ass_name=None, has_music=False, has_audio=True):
    """Pure ffmpeg filter_complex builder for the editor export.
    ass_name=None (captions+title+sticker all off) => no subtitles filter."""
    intervals = keep_intervals(duration, p)
    speed = clamp(p.get("speed", 1), 0.5, 2.0, 1)
    zoom = clamp(p.get("zoom", 1), 1.0, 2.5, 1)
    pan_x = clamp(p.get("pan_x", 0), -0.5, 0.5, 0)
    pan_y = clamp(p.get("pan_y", 0), -0.5, 0.5, 0)
    volume = 0.0 if p.get("mute") else clamp(p.get("volume", 100), 0, 200, 100) / 100.0
    music_vol = clamp(p.get("music_volume", 30), 0, 100, 30) / 100.0

    parts, vlabels, alabels = [], [], []
    for i, (s, e) in enumerate(intervals):
        parts.append(f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS[v{i}]")
        vlabels.append(f"[v{i}]")
        if has_audio:
            parts.append(f"[0:a]atrim=start={s:.3f}:end={e:.3f},asetpts=PTS-STARTPTS[a{i}]")
            alabels.append(f"[a{i}]")
    if len(intervals) > 1:
        parts.append("".join(vlabels) + f"concat=n={len(intervals)}:v=1:a=0[vc]")
        vcur = "[vc]"
        if has_audio:
            parts.append("".join(alabels) + f"concat=n={len(intervals)}:v=0:a=1[ac]")
            acur = "[ac]"
    else:
        vcur, acur = vlabels[0], (alabels[0] if alabels else None)

    # camera: normalize to 1080x1920, zoom in, pan crop window
    zw, zh = int(W * zoom) // 2 * 2, int(H * zoom) // 2 * 2
    cam = (f"fps=30,scale={W}:{H},scale={zw}:{zh},"
           f"crop={W}:{H}:x='(iw-{W})*{0.5 + pan_x:.3f}':y='(ih-{H})*{0.5 + pan_y:.3f}',setsar=1")
    if speed != 1:
        cam += f",setpts=PTS/{speed:.3f}"
    sub = f",subtitles=filename='{os.path.basename(ass_name)}'" if ass_name else ""
    if p.get("blur_old"):
        # blur the old burned-in title (top band) + captions (lower band),
        # then the new ASS goes on top - no double text
        parts.append(f"{vcur}{cam}[vcam]")
        parts.append("[vcam]split=3[va][vb][vc2]")
        parts.append(f"[vb]crop={W}:360:0:0,boxblur=28:5[bt]")
        parts.append(f"[vc2]crop={W}:560:0:{H-700},boxblur=28:5[bc]")
        parts.append(f"[va][bt]overlay=0:0[vt]")
        parts.append(f"[vt][bc]overlay=0:{H-700}{sub}[vout]")
    else:
        parts.append(f"{vcur}{cam}{sub}[vout]")

    if has_audio:
        achain = f"atempo={speed:.3f},volume={volume:.3f}" if speed != 1 else f"volume={volume:.3f}"
        if has_music:
            parts.append(f"{acur}{achain}[amain]")
            parts.append(f"[1:a]aresample=44100,volume={music_vol:.3f}[amus]")
            parts.append("[amain][amus]amix=inputs=2:duration=first:dropout_transition=0[aout]")
        else:
            parts.append(f"{acur}{achain}[aout]")
    elif has_music:
        parts.append(f"[1:a]aresample=44100,volume={music_vol:.3f}[aout]")

    fc = ";".join(parts)
    maps = ["-map", "[vout]"]
    if has_audio or has_music:
        maps += ["-map", "[aout]"]
    return ["-filter_complex", fc] + maps


def probe_duration(ffmpeg, path):
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-i", path], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=60)
        err = r.stderr or ""
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
        dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
        return dur, ("Audio:" in err)
    except Exception:
        return 0.0, False


_ASSETS_CACHE = {}


def timeline_assets(ffmpeg, path, duration, has_audio=True, n_thumbs=10, n_peaks=120):
    """Timeline visuals: filmstrip thumbnails (jpeg data URIs) +
    audio waveform peaks (0..1 RMS buckets). Best-effort: any failure
    returns empty lists and the UI falls back to gradient/empty lane."""
    import base64, math, struct
    try:
        key = (path, os.path.getmtime(path), round(duration, 1))
    except Exception:
        key = (path, 0, round(duration or 0, 1))
    if key in _ASSETS_CACHE:
        return _ASSETS_CACHE[key]
    thumbs, peaks = [], []
    if duration and duration > 0:
        for i in range(n_thumbs):
            t = duration * (i + 0.5) / n_thumbs
            try:
                r = subprocess.run(
                    [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{t:.2f}",
                     "-i", path, "-frames:v", "1", "-vf", "scale=72:-2",
                     "-f", "image2pipe", "-vcodec", "mjpeg", "-"],
                    capture_output=True, timeout=30)
                if r.returncode == 0 and r.stdout[:2] == b"\xff\xd8":
                    thumbs.append("data:image/jpeg;base64," +
                                  base64.b64encode(r.stdout).decode())
            except Exception:
                pass
        if has_audio:
            try:
                r = subprocess.run(
                    [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", path,
                     "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                    capture_output=True, timeout=120)
                raw = r.stdout or b""
                total = len(raw) // 2
                if total >= n_peaks:
                    samples = struct.unpack(f"<{total}h", raw[:total * 2])
                    per = total // n_peaks
                    for i in range(n_peaks):
                        chunk = samples[i * per:(i + 1) * per]
                        rms = math.sqrt(sum(x * x for x in chunk) / max(len(chunk), 1))
                        peaks.append(round(min(1.0, rms / 9000.0), 3))
            except Exception:
                peaks = []
    out = {"thumbs": thumbs, "peaks": peaks}
    _ASSETS_CACHE[key] = out
    return out



def export_editor(ffmpeg, src, p, progress_cb=None):
    """Re-render src with edit params. Original untouched.
    Returns (ok, out_path_or_error). progress_cb(stage, pct)."""
    duration, has_audio = probe_duration(ffmpeg, src)
    if duration <= 0:
        return False, "Could not read the clip length."
    folder = os.path.dirname(src)
    base = os.path.splitext(os.path.basename(src))[0]
    out_name = base + "_edited.mp4"
    out_path = os.path.join(folder, out_name)
    n = 2
    while os.path.exists(out_path):
        out_name = f"{base}_edited{n}.mp4"
        out_path = os.path.join(folder, out_name)
        n += 1

    if progress_cb:
        progress_cb("Preparing captions/title", 5)
    ass_name = None
    want_text = bool(p.get("captions_on", True) or (p.get("title_on", True) and _clean_text(p.get("title", "")))
                     or _clean_text(p.get("sticker_text", "")))
    if want_text:
        ass_path = os.path.join(folder, base + "_edited.ass")
        if make_editor_ass(ass_path, duration, p):
            ass_name = ass_path

    music = (p.get("music_file") or "").strip()
    has_music = bool(music and os.path.isfile(music))
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", src]
    if has_music:
        cmd += ["-stream_loop", "-1", "-i", music]
    cmd += build_editor_filter(duration, p, ass_name, has_music, has_audio)
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-r", "30"]
    if has_audio or has_music:
        cmd += ["-c:a", "aac", "-b:a", "128k", "-shortest"]
    cmd += ["-movflags", "+faststart", "-progress", "pipe:1", out_name]

    expected = max(output_duration(duration, p), 0.2)
    if progress_cb:
        progress_cb("Rendering the video", 10)
    try:
        proc = subprocess.Popen(cmd, cwd=folder, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True,
                                encoding="utf-8", errors="replace")
        for line in proc.stdout:
            m = re.match(r"out_time_ms=(\d+)", line.strip())
            if m and progress_cb:
                pct = min(97, 10 + int(int(m.group(1)) / 1e6 / expected * 87))
                progress_cb("Rendering the video", pct)
        err = proc.stderr.read() if proc.stderr else ""
        rc = proc.wait()
    except Exception as ex:
        return False, f"ffmpeg did not run: {ex}"
    if rc != 0 or not os.path.isfile(out_path):
        return False, "Export failed: " + (err or "")[-400:].replace("\n", " ")
    if progress_cb:
        progress_cb("Edited clip ready!", 100)
    return True, out_path
