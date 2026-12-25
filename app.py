"""BrainClip Studio v12 - desktop app entry point.
Design (Qt / pywebview were removed; they kept failing on Windows):
  * Python runs a small local server (this PC only, 127.0.0.1)
  * The UI is the web/ folder (HTML/CSS/JS), opened in an Edge/Chrome
    '--app' window (Edge is always present on Windows)
  * No Qt / PySide6 / pythonnet / pywebview dependency.
Backend: the clipper.py pipeline runs as a subprocess (VC_GUI=1 mode).
"""
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import caption_styles as cs
import editor as ed
from clipper import FFMPEG

NT = os.name == "nt"
HERE = os.path.dirname(os.path.abspath(__file__))

VERSION = "12.0"


def _update_ytdlp():
    """Silently refresh yt-dlp in the background, at most once a day."""
    import time
    stamp_file = os.path.join(BASE, ".ytdlp_updated")
    try:
        last = float(open(stamp_file).read().strip()) if os.path.exists(stamp_file) else 0
        if time.time() - last < 86400:  # 24 hours
            return
        if os.path.exists(UV):
            subprocess.run([UV, "pip", "install", "--python", PY,
                            "--only-binary", ":all:", "-U", "yt-dlp"],
                           capture_output=True, creationflags=CREATE_NO_WINDOW if NT else 0)
        else:
            subprocess.run([PY, "-m", "pip", "install", "--only-binary", ":all:", "-U", "yt-dlp"],
                           capture_output=True, creationflags=CREATE_NO_WINDOW if NT else 0)
        open(stamp_file, "w").write(str(time.time()))
    except Exception:
        pass

WEB_DIR = os.path.join(HERE, "web")
HOME = os.path.expanduser("~")
CFG_DIR = os.path.join(HOME, ".gt_clipper")
KEY_FILE = os.path.join(CFG_DIR, "key.txt")
SETTINGS_FILE = os.path.join(CFG_DIR, "settings.json")
BASE = os.environ.get("VC_BASE") or os.path.join(os.environ.get("LOCALAPPDATA", HOME), "GTClipper")
UV = os.environ.get("VC_UV") or os.path.join(BASE, "tools", "uv.exe" if NT else "uv")
REQ = os.path.join(HERE, "requirements.txt")
CLIPPER = os.environ.get("VC_CLIPPER") or os.path.join(HERE, "clipper.py")
CREATE_NO_WINDOW = 0x08000000 if NT else 0
READY_FILE = os.environ.get("GTC_GUI_READY_FILE")

PY = sys.executable
if PY.lower().endswith("pythonw.exe"):
    cand = PY[:-len("pythonw.exe")] + "python.exe"
    if os.path.exists(cand):
        PY = cand

TOKEN = secrets.token_urlsafe(18)
STATE = {"last_seen": 0.0, "page_seen": False, "ready_written": False, "started": time.time(), "bye_at": 0.0}


# ---------------------------------------------------------------- event bus (Python -> page)
class Bus:
    def __init__(self):
        self.cv = threading.Condition()
        self.items = []  # (id, event, data)
        self.next_id = 1

    def push(self, event, data=None):
        with self.cv:
            self.items.append((self.next_id, event, data))
            self.next_id += 1
            if len(self.items) > 800:
                del self.items[:200]
            self.cv.notify_all()

    def wait(self, since, timeout=25):
        end = time.time() + timeout
        with self.cv:
            while True:
                out = [i for i in self.items if i[0] > since]
                if out or time.time() >= end:
                    return out
                self.cv.wait(timeout=max(0.1, end - time.time()))


bus = Bus()


def push(event, data=None):
    bus.push(event, data)


# ---------------------------------------------------------------- helpers
def child_env(extra=None):
    env = dict(os.environ)
    env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "UV_CACHE_DIR": os.path.join(BASE, "cache"),
                "UV_PYTHON_INSTALL_DIR": os.path.join(BASE, "python"), "UV_LINK_MODE": "copy"})
    env.update(extra or {})
    return env


def read_groq_key():
    try:
        return open(KEY_FILE, encoding="utf-8").read().strip()
    except Exception:
        return ""


def check_groq_key(k):
    """True / False / None (could not be checked)"""
    try:
        req = urllib.request.Request("https://api.groq.com/openai/v1/models",
                                     headers={"Authorization": "Bearer " + k, "User-Agent": f"BrainClipStudio/{VERSION}"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        return False if e.code in (401, 403) else None
    except Exception:
        return None


def load_settings():
    try:
        return json.load(open(SETTINGS_FILE, encoding="utf-8"))
    except Exception:
        return {}


def save_settings(d):
    os.makedirs(CFG_DIR, exist_ok=True)
    cur = load_settings()
    cur.update(d)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(cur, f)
    return cur


def parse_results(text):
    out = []
    for blk in re.split(r"(?m)^=== CLIP ", text or ""):
        m = re.match(r"(\d+): (\S+) ===", blk)
        if not m:
            continue
        d = re.search(r"DESCRIPTION[^\n]*\n(.*?)\n\nTAGS[^\n]*\n(.*)$", blk, re.S)
        title = re.search(r"Title: (.*)", blk)
        score = re.search(r"Virality Score: (\d+)", blk)
        bscore = re.search(r"Engagement Brain: (\d+)/100 grade (\S+)", blk)
        breasons = re.search(r"Brain reasons: (.*)", blk)
        bwarn = re.search(r"Brain warnings: (.*)", blk)
        bfixes = re.search(r"Brain fixes: (.*)", blk)
        bsub = re.search(r"subscores (\{.*\})", blk)
        hooks = re.search(r"Hook options: (\[.*\])", blk)
        reten = re.search(r"Retention: (\[.*\])", blk)
        bshift = re.search(r"Best start shift: ([\d.+-]+)s \| Tightened saved: ([\d.]+)s \| Face zoom: (\S+)", blk)
        cm = re.search(r"Content mode: (\S+) \| (.*)", blk)
        if d:
            out.append({
                "n": int(m.group(1)), "name": m.group(2),
                "title": title.group(1).strip() if title else "",
                "score": int(score.group(1)) if score else 0,
                "description": d.group(1).strip(), "tags": d.group(2).strip(),
                "brain_score": int(bscore.group(1)) if bscore else None,
                "brain_grade": bscore.group(2) if bscore else "",
                "brain_reasons": breasons.group(1).strip() if breasons else "",
                "brain_warnings": bwarn.group(1).strip() if bwarn else "",
                "brain_fixes": bfixes.group(1).strip() if bfixes else "",
                "brain_subscores": bsub.group(1).strip() if bsub else "",
                "hook_options": hooks.group(1).strip() if hooks else "[]",
                "retention": reten.group(1).strip() if reten else "[]",
                "best_start_shift": float(bshift.group(1)) if bshift else 0,
                "tightened_saved": float(bshift.group(2)) if bshift else 0,
                "face_mode": bshift.group(3) if bshift else "off",
                "content_mode": cm.group(1) if cm else "general",
                "mode_note": cm.group(2).strip() if cm else "",
            })
    return out


def build_args(src, clips, mn, mx, layout, model, no_title, caption_style, music_file=None, music_volume=30, no_captions=False, ratio="9:16", brain_mode="balanced", brain_preset="balanced", min_score=None, remove_pauses=True, remove_fillers=False, face_zoom=False, content_mode="general", facecam_corner="tr", stream_split="top", speaker_switch=True, peak_zoom=True, chat_hook=False, caption_color="", caption_size=100, caption_y=0, title_color="", title_size=100):
    a = [PY, "-u", CLIPPER, src, "-n", str(clips), "--min", str(mn), "--max", str(mx),
         "--model", model, "--caption-style", caption_style, "--ratio", ratio]
    if layout == "fill":
        a.append("--fill")
    elif layout == "blur":
        a.append("--blur")
    if no_title:
        a.append("--no-title")
    if no_captions:
        a.append("--no-captions")
    if brain_mode:
        a += ["--brain-mode", str(brain_mode), "--brain-preset", str(brain_preset or "balanced")]
    if min_score not in (None, ""):
        a += ["--min-score", str(int(min_score))]
    if not remove_pauses:
        a.append("--no-remove-pauses")
    if remove_fillers:
        a.append("--remove-fillers")
    if face_zoom:
        a.append("--face-zoom")
    if content_mode and content_mode != "general":
        a += ["--content-mode", str(content_mode),
              "--facecam-corner", str(facecam_corner or "tr"),
              "--stream-split", str(stream_split or "top")]
        if not speaker_switch:
            a.append("--no-speaker-switch")
        if not peak_zoom:
            a.append("--no-peak-zoom")
        if chat_hook:
            a.append("--chat-hook")
    if caption_color:
        a += ["--caption-color", str(caption_color)]
    if caption_size and int(caption_size) != 100:
        a += ["--caption-size", str(int(caption_size))]
    if caption_y:
        a += ["--caption-y", str(int(caption_y))]
    if title_color:
        a += ["--title-color", str(title_color)]
    if title_size and int(title_size) != 100:
        a += ["--title-size", str(int(title_size))]
    if music_file:
        a += ["--music", music_file, "--music-volume", str(music_volume)]
    return a


# ---------------------------------------------------------------- API (page -> Python)
class Api:
    def __init__(self):
        self.proc = None
        self.outdir = ""
        self.running = False
        self.last_error = ""
        self.ready = False
        self._setup_started = False
        self.live_stop = False
        self._cap_proc = None
        self._clip_proc = None

    def get_version(self):
        return {"version": VERSION}

    def open_url(self, url):
        import webbrowser
        webbrowser.open(url)
        return {"ok": True}

    def get_music_list(self):
        music_dir = os.path.join(WEB_DIR, "assets", "music")
        tracks = []
        if os.path.isdir(music_dir):
            for f in sorted(os.listdir(music_dir)):
                if f.lower().endswith((".mp3", ".wav", ".aac", ".m4a", ".ogg")):
                    # display name: remove artist prefix and trailing number
                    parts = f.replace(".mp3","").replace(".wav","").replace(".m4a","").split("-")
                    if parts[-1].isdigit(): parts = parts[:-1]
                    name = " ".join(parts[1:]).replace("_"," ").title() if len(parts) > 1 else parts[0].title()
                    tracks.append({"file": os.path.join(music_dir, f), "name": name, "web": f"assets/music/{f}"})
        return {"tracks": tracks}

    def pick_music_file(self):
        res = {"p": ""}
        def work():
            try:
                import tkinter as tk
                from tkinter import filedialog
                root = tk.Tk(); root.withdraw()
                try: root.attributes("-topmost", True)
                except Exception: pass
                res["p"] = filedialog.askopenfilename(
                    title="Choose a music file",
                    filetypes=[("Audio files", "*.mp3 *.wav *.aac *.m4a *.ogg *.flac"), ("All files", "*.*")]
                )
                root.destroy()
            except Exception: pass
        import threading
        t = threading.Thread(target=work); t.start(); t.join(timeout=120)
        return {"path": res["p"]}

    # ---------- groq key ----------
    def groq_status(self):
        return {"saved": read_groq_key().startswith("gsk_")}

    def save_groq_key(self, key):
        key = (key or "").strip().strip('"').strip("'")
        if not key.startswith("gsk_"):
            return {"ok": False, "message": "That does not look like a Groq key. Keys start with 'gsk_'."}
        ok = check_groq_key(key)
        if ok is False:
            return {"ok": False, "message": "Groq did not accept this key. Did you copy the whole key?"}
        os.makedirs(CFG_DIR, exist_ok=True)
        open(KEY_FILE, "w", encoding="utf-8").write(key)
        msg = "Key saved!" if ok else "Key saved (could not be checked online right now)."
        return {"ok": True, "message": msg}

    def open_groq_signup(self):
        import webbrowser
        webbrowser.open("https://console.groq.com/keys")
        return True

    # ---------- settings ----------
    def get_settings(self):
        s = load_settings()
        s.setdefault("theme", "dark")
        return s

    def set_theme(self, theme):
        return save_settings({"theme": theme})

    def brain_presets(self):
        return {"modes": ["quality", "balanced", "quantity", "off"],
                "presets": ["balanced", "podcast", "gaming", "stream", "reaction"]}

    def home_stats(self):
        """Home: real counts + recent projects from the output folder.
        Output root mirrors clipper.OUT_ROOT (~/Videos/GTClipper or GT_CLIPPER_OUT)."""
        root = os.environ.get("GT_CLIPPER_OUT") or os.path.join(HOME, "Videos", "GTClipper")
        projects = []
        total_clips = 0
        try:
            names = os.listdir(root) if os.path.isdir(root) else []
        except Exception:
            names = []
        for name in names:
            path = os.path.join(root, name)
            if not os.path.isdir(path):
                continue
            clips = 0
            latest = 0.0
            for dirpath, _dirs, files in os.walk(path):
                # project dir + one level (live session chunks), no deeper
                if os.path.relpath(dirpath, path).count(os.sep) > 1:
                    continue
                for f in files:
                    if re.fullmatch(r"clip_\d+\.mp4", f):
                        clips += 1
                        try:
                            latest = max(latest, os.path.getmtime(os.path.join(dirpath, f)))
                        except Exception:
                            pass
            if clips or os.path.exists(os.path.join(path, "results.txt")):
                if not latest:
                    try:
                        latest = os.path.getmtime(path)
                    except Exception:
                        latest = 0.0
                projects.append({"name": name, "path": path, "clips": clips,
                                 "mtime": latest,
                                 "date": time.strftime("%d %b %Y", time.localtime(latest)) if latest else ""})
                total_clips += clips
        projects.sort(key=lambda x: x["mtime"], reverse=True)
        return {"clips": total_clips, "projects": len(projects),
                "recent": projects[:6]}

    def caption_styles(self):
        # No plan/limit gating - all 28 caption styles are unlocked.
        return [{"id": k, "label": v["label"], "locked": False,
                 "preview": v.get("preview", {})}
                for k, v in cs.CAPTION_STYLES.items()]

    # ---------- setup (libraries) ----------
    def start_setup(self):
        if self._setup_started:
            return
        self._setup_started = True
        threading.Thread(target=self._setup_worker, daemon=True).start()

    def _run_logged(self, cmd):
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace", env=child_env(), cwd=HERE,
                             creationflags=CREATE_NO_WINDOW)
        for line in p.stdout:
            push("log", line)
        return p.wait()

    def _setup_worker(self):
        try:
            push("status", {"text": "Checking libraries (the first run takes 5-10 minutes)...", "busy": True})
            if os.path.exists(UV):
                rc = self._run_logged([UV, "pip", "install", "--python", PY, "--only-binary", ":all:",
                                       "--upgrade-package", "yt-dlp", "-r", REQ])
            else:
                rc = self._run_logged([PY, "-m", "pip", "install", "--only-binary", ":all:", "-U", "-r", REQ])
            if rc != 0:
                push("setup_fail", {"text": "Libraries could not be installed. Check your internet connection and reopen the app."})
                return
            rc = self._run_logged([PY, CLIPPER, "--check"])
            if rc != 0 and NT:
                push("status", {"text": "Installing the required Windows runtime (click YES if permission is asked)...", "busy": True})
                dest = os.path.join(BASE, "vc_redist.x64.exe")
                try:
                    urllib.request.urlretrieve("https://aka.ms/vs/17/release/vc_redist.x64.exe", dest)
                    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                                    f"Start-Process -FilePath '{dest}' -ArgumentList '/install','/quiet','/norestart' -Verb RunAs -Wait"],
                                   creationflags=CREATE_NO_WINDOW)
                except Exception as e:
                    push("log", f"runtime install error: {e}\n")
                rc = self._run_logged([PY, CLIPPER, "--check"])
            if rc != 0:
                push("setup_fail", {"text": "Setup did not finish. Please send a screenshot of the Progress log."})
                return
            self.ready = True
            push("ready", {})
        except Exception as e:
            push("setup_fail", {"text": f"Setup error: {e}"})

    # ---------- file picker (Tk dialog, file selection only) ----------
    def pick_file(self):
        res = {"p": ""}

        def work():
            try:
                import tkinter as tk
                from tkinter import filedialog
                root = tk.Tk()
                root.withdraw()
                try:
                    root.attributes("-topmost", True)
                except Exception:
                    pass
                res["p"] = filedialog.askopenfilename(
                    title="Choose a video file",
                    filetypes=[("Video files", "*.mp4 *.mkv *.mov *.webm *.avi *.m4v"), ("All files", "*.*")]) or ""
                root.destroy()
            except Exception as e:
                push("log", f"File dialog error: {e}\n")
        t = threading.Thread(target=work)
        t.start()
        t.join()
        return res["p"]

    # ---------- run job ----------
    def start_job(self, params):
        if self.running:
            return {"ok": False, "message": "A job is already running."}
        if not self.ready:
            return {"ok": False, "message": "Setup is still running, please wait a moment."}
        # No credit limit
        # resolve music path: prebuilt assets are relative, custom are absolute
        raw_music = params.get("music_file", "")
        if raw_music:
            if not os.path.isabs(raw_music):
                raw_music = os.path.join(WEB_DIR, raw_music.lstrip("/").replace("/", os.sep))
            params["music_file"] = raw_music if os.path.exists(raw_music) else ""
        if not read_groq_key().startswith("gsk_"):
            return {"ok": False, "message": "Save your Groq key first."}
        src = (params.get("src") or "").strip().strip('"')
        if not src:
            return {"ok": False, "message": "Paste a video link or choose a video file."}
        try:
            n, mn, mx = int(params.get("n", 4)), int(params.get("min", 50)), int(params.get("max", 60))
            assert 1 <= n <= 10 and 10 <= mn <= mx
        except Exception:
            return {"ok": False, "message": "Enter valid numbers for clip count and length."}
        args = build_args(src, n, mn, mx, params.get("layout", "stack"), params.get("model", "base"),
                          not params.get("title_on", True), params.get("caption_style", cs.DEFAULT_CAPTION_STYLE),
                          params.get("music_file"), params.get("music_volume", 30),
                          not params.get("captions_on", True), params.get("ratio", "9:16"),
                          params.get("brain_mode", "balanced"), params.get("brain_preset", "balanced"),
                          params.get("min_score"),
                          remove_pauses=params.get("remove_pauses", True),
                          remove_fillers=params.get("remove_fillers", False),
                          face_zoom=params.get("face_zoom", False),
                          content_mode=params.get("content_mode", "general"),
                          facecam_corner=params.get("facecam_corner", "tr"),
                          stream_split=params.get("stream_split", "top"),
                          speaker_switch=params.get("speaker_switch", True),
                          peak_zoom=params.get("peak_zoom", True),
                          chat_hook=params.get("chat_hook", False),
                          caption_color=params.get("caption_color", ""),
                          caption_size=params.get("caption_size", 100),
                          caption_y=params.get("caption_y", 0),
                          title_color=params.get("title_color", ""),
                          title_size=params.get("title_size", 100))

        env = child_env({"VC_GUI": "1"})
        if params.get("browser_cookies"):
            env["VC_BROWSER_COOKIES"] = "1"
        self.running = True
        self.last_error = ""
        self.outdir = ""
        threading.Thread(target=self._run_worker, args=(args, env, src), daemon=True).start()
        return {"ok": True}

    def _run_worker(self, args, env, src):
        marker = None
        try:
            self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                         encoding="utf-8", errors="replace", env=env, cwd=HERE,
                                         creationflags=CREATE_NO_WINDOW)
            for line in self.proc.stdout:
                line = line.rstrip("\n")
                if line.startswith("@@STEP@@"):
                    push("status", {"text": line[8:].strip()})
                elif line.startswith("@@OUTDIR@@"):
                    self.outdir = line[10:].strip()
                elif line.startswith("@@"):
                    marker = line
                else:
                    if line.startswith("ERROR:"):
                        self.last_error = line
                    push("log", line + "\n")
            rc = self.proc.wait()
        except Exception as e:
            rc, marker = 1, None
            push("log", f"Run error: {e}\n")
        self.running = False
        self._finish(rc, marker, src)

    def _finish(self, rc, marker, src):
        if marker and marker.startswith("@@NEED_KEY@@"):
            push("need_key", {})
            return
        if marker and marker.startswith("@@DOWNLOAD_BLOCKED@@"):
            push("blocked", {"failed": False})
            return
        if marker and marker.startswith("@@DOWNLOAD_FAILED@@"):
            push("blocked", {"failed": True})
            return
        if rc == 0 and self.outdir:
            rp = os.path.join(self.outdir, "results.txt")
            txt = open(rp, encoding="utf-8", errors="replace").read() if os.path.exists(rp) else ""
            push("results", {"clips": parse_results(txt), "outdir": self.outdir})
            return
        push("job_error", {"message": self.last_error or "Something went wrong. Check the Progress tab."})

    # ---------- LIVE STREAM (chunk capture + auto clipping) ----------
    def _kill_proc(self, p):
        if p and p.poll() is None:
            try:
                if NT:
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], creationflags=CREATE_NO_WINDOW,
                                   capture_output=True)
                else:
                    p.kill()
            except Exception:
                pass

    def _has_audio(self, src, timeout=40):
        """Use ffmpeg -i to check whether a file/stream URL has an audio track."""
        try:
            r = subprocess.run([FFMPEG, "-hide_banner", "-i", src], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW,
                               env=child_env(), timeout=timeout)
            return "Audio:" in (r.stderr or "")
        except Exception:
            return False

    def _media_seconds(self, path):
        """Actual media length of the file in seconds (not wall-clock time)."""
        try:
            r = subprocess.run([FFMPEG, "-hide_banner", "-i", path], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW,
                               env=child_env(), timeout=60)
            m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr or "")
            if m:
                return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
        except Exception:
            pass
        return 0.0

    def _ytdlp_urls(self, url, fmt):
        """Try different YouTube clients to get the direct URL(s) for `fmt`."""
        pre = []
        try:
            import deno
            pre = ["--js-runtimes", "deno:" + deno.find_deno_bin()]
        except Exception:
            pass
        clients = [None, "web_safari", "ios", "tv", "mweb", "android"]
        tries = []
        for c in clients:
            ex = ["--extractor-args", "youtube:player_client=" + c] if c else []
            if pre:
                tries.append(pre + ex)
            tries.append(ex)
        g, seen = None, set()
        for extra in tries:
            key = tuple(extra)
            if key in seen or self.live_stop:
                continue
            seen.add(key)
            cmd = [PY, "-m", "yt_dlp", "--no-playlist", "--no-warnings"] + extra + ["-f", fmt, "-g", url]
            try:
                g = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   creationflags=CREATE_NO_WINDOW, env=child_env(), timeout=90)
            except subprocess.TimeoutExpired:
                continue
            if (g.stdout or "").strip().startswith("http"):
                break
        if g is None:
            return [], "yt-dlp did not run"
        urls = [x.strip() for x in (g.stdout or "").splitlines() if x.strip().startswith("http")]
        return urls, (g.stderr or "")[-300:]

    def _live_resolve(self, url):
        """Get the stream URL(s) and make sure AUDIO is included (sometimes video and audio come separately)."""
        urls, err = self._ytdlp_urls(url, "b[height<=720]/bv*[height<=720]+ba/b/bv*+ba/best")
        if not urls and re.match(r"^(https?://)", url, re.I) and (".m3u8" in url or ".mp4" in url):
            urls = [url]  # a direct stream link was given
        if not urls or self.live_stop:
            return urls[:2], err
        if any(self._has_audio(u) for u in urls):
            return urls[:2], err
        # no audio found -> try separate video + audio formats
        push("log", "ℹ️ This stream link had no audio - looking for a separate audio track...\n")
        split, err2 = self._ytdlp_urls(url, "bv*[height<=720]+ba/bv*+ba")
        if len(split) >= 2 and any(self._has_audio(u) for u in split):
            return split[:2], err2
        aud, err3 = self._ytdlp_urls(url, "ba/bestaudio")
        if aud and self._has_audio(aud[0]):
            return [urls[0], aud[0]], err3
        push("log", "⚠️ No audio track found - captions/clips cannot be made from this stream.\n")
        return urls[:2], err

    def _live_capture(self, urls, seconds, out_path):
        """Record a `seconds`-long chunk with ffmpeg. True if the file was created."""
        cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error"]
        for u in urls:
            if u.lower().startswith("http"):
                cmd += ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5"]
                if ".m3u8" in u.lower() or "hls" in u.lower():
                    cmd += ["-live_start_index", "-1"]  # start at the live edge, not old DVR footage
            cmd += ["-i", u]
        cmd += ["-t", str(seconds), "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
                "-movflags", "+frag_keyframe+empty_moov", out_path]
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                             encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW, env=child_env())
        self._cap_proc = p
        try:
            _, err = p.communicate(timeout=seconds + 120)
        except subprocess.TimeoutExpired:
            self._kill_proc(p)
            err = ""
            try:
                p.communicate(timeout=10)
            except Exception:
                pass
        self._cap_proc = None
        ok = os.path.exists(out_path) and os.path.getsize(out_path) > 20000
        if not ok and err:
            push("log", "ffmpeg: " + err.strip()[-300:] + "\n")
        return ok

    def _live_process_chunk(self, chunk, chunk_dir, cap_path, params):
        """Clip one chunk using the same settings as New Clip."""
        layout = params.get("layout", "stack")
        args = build_args(cap_path,
                          int(params.get("n") or 3), int(params.get("min") or 30), int(params.get("max") or 90),
                          layout, params.get("model", "base"),
                          not params.get("title_on", True),
                          params.get("caption_style") or cs.DEFAULT_CAPTION_STYLE,
                          None, 30,
                          not params.get("captions_on", True), params.get("ratio", "9:16"),
                          params.get("brain_mode", "balanced"), params.get("brain_preset", "balanced"),
                          params.get("min_score"),
                          remove_pauses=params.get("remove_pauses", True),
                          remove_fillers=params.get("remove_fillers", False),
                          face_zoom=params.get("face_zoom", False),
                          content_mode=params.get("content_mode", "general"),
                          facecam_corner=params.get("facecam_corner", "tr"),
                          stream_split=params.get("stream_split", "top"),
                          speaker_switch=params.get("speaker_switch", True),
                          peak_zoom=params.get("peak_zoom", True),
                          chat_hook=params.get("chat_hook", False),
                          caption_color=params.get("caption_color", ""),
                          caption_size=params.get("caption_size", 100),
                          caption_y=params.get("caption_y", 0),
                          title_color=params.get("title_color", ""),
                          title_size=params.get("title_size", 100))

        args += ["--outdir", chunk_dir]
        env = child_env({"VC_GUI": "1"})
        p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace", env=env, cwd=HERE,
                             creationflags=CREATE_NO_WINDOW)
        self._clip_proc = p
        marker = ""
        for line in p.stdout:
            line = line.rstrip("\n")
            if line.startswith("@@STEP@@"):
                push("status", {"text": f"🔴 Chunk {chunk}: " + line[8:].strip()})
            elif line.startswith("@@OUTDIR@@"):
                pass
            elif line.startswith("@@"):
                marker = line
            elif line.strip():
                push("log", line + "\n")
        rc = p.wait()
        self._clip_proc = None
        if marker.startswith("@@NEED_KEY@@"):
            push("need_key", {})
            push("log", "❌ Groq key is missing or invalid - enter your key in Settings.\n")
            return "need_key"
        clips = sorted(f for f in os.listdir(chunk_dir)
                       if f.lower().endswith(".mp4") and not f.startswith(("chunk", "source")))
        if rc != 0 and not clips:
            push("log", f"⚠️ Chunk {chunk}: clipping failed (code {rc}).\n")
        scores = {}
        try:
            rp = os.path.join(chunk_dir, "results.txt")
            if os.path.exists(rp):
                for r in parse_results(open(rp, encoding="utf-8", errors="replace").read()):
                    scores[r.get("name", "")] = r
        except Exception:
            scores = {}
        for i, f in enumerate(clips):
            self.outdir = chunk_dir
            r = scores.get(f) or {}
            push("live_clip", {"title": r.get("title") or f"Live Clip {chunk}-{i + 1}",
                               "file": os.path.join(chunk_dir, f), "folder": chunk_dir,
                               "brain_score": r.get("brain_score"), "brain_grade": r.get("brain_grade", "")})
        if clips:
            push("log", f"✅ Chunk {chunk}: {len(clips)} clips ready! ({chunk_dir})\n")
        else:
            push("log", f"⚠️ Chunk {chunk}: no clip was created.\n")
        return "ok"

    def start_live(self, params):
        if self.running:
            return {"ok": False, "message": "The previous job is still running."}
        if not self.ready:
            return {"ok": False, "message": "Setup is still running, please wait a moment."}
        url = (params.get("src") or "").strip().strip('"')
        if not url:
            return {"ok": False, "message": "Enter a live stream URL."}
        if not read_groq_key().startswith("gsk_"):
            return {"ok": False, "message": "Save your Groq key first."}
        try:
            chunk_min = max(1, min(30, int(params.get("chunk_min") or 5)))
        except Exception:
            chunk_min = 5
        # Live capture has no limits either
        import queue
        self.live_stop = False
        self.running = True
        self._cap_proc = None
        self._clip_proc = None
        q = queue.Queue()
        session = os.path.join(HOME, "Videos", "GTClipper", "live_" + time.strftime("%Y%m%d_%H%M%S"))
        os.makedirs(session, exist_ok=True)
        self.outdir = session
        seconds = chunk_min * 60

        def capture_loop():
            chunk, fails = 0, 0
            try:
                push("status", {"text": f"🔴 Live capture started - recording a chunk every {chunk_min} min"})
                while not self.live_stop:
                    chunk += 1
                    chunk_dir = os.path.join(session, f"chunk_{chunk}")
                    os.makedirs(chunk_dir, exist_ok=True)
                    push("log", f"⏺ Chunk {chunk}: resolving the stream link...\n")
                    try:
                        urls, err = self._live_resolve(url)
                    except Exception as e:
                        urls, err = [], str(e)
                    if self.live_stop:
                        break
                    if not urls:
                        fails += 1
                        push("log", f"⚠️ Chunk {chunk}: stream link not found (stream offline or restricted?) {err}\n")
                        if fails >= 3:
                            push("log", "❌ Failed 3 times in a row - the stream seems to have ended. Live capture stopped.\n")
                            break
                        time.sleep(10)
                        chunk -= 1
                        continue
                    push("status", {"text": f"🔴 Recording chunk {chunk} ({chunk_min} min)..."})
                    push("log", f"⏺ Chunk {chunk}: recording for {chunk_min} min...\n")
                    raw = os.path.join(chunk_dir, "chunk_raw.mp4")
                    t0 = time.time()
                    got = self._live_capture(urls, seconds, raw)
                    if self.live_stop:
                        break
                    if not got:
                        fails += 1
                        push("log", f"⚠️ Chunk {chunk} could not be recorded.\n")
                        if fails >= 3:
                            push("log", "❌ Failed 3 times in a row. Live capture stopped.\n")
                            break
                        time.sleep(10)
                        chunk -= 1
                        continue
                    if not self._has_audio(raw):
                        fails += 1
                        push("log", f"⚠️ Chunk {chunk}: no audio in the recording - trying again.\n")
                        if fails >= 3:
                            push("log", "❌ No audio found 3 times. This stream does not seem to have an audio track. Live capture stopped.\n")
                            break
                        time.sleep(5)
                        chunk -= 1
                        continue
                    fails = 0
                    final = os.path.join(chunk_dir, "chunk.mp4")
                    try:  # convert the fragmented mp4 to a normal mp4 (safe for whisper/ffmpeg)
                        r = subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", raw,
                                            "-c", "copy", "-movflags", "+faststart", final],
                                           capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=300)
                        if r.returncode != 0 or not os.path.exists(final):
                            final = raw
                    except Exception:
                        final = raw
                    push("log", f"✅ Chunk {chunk} recorded - sent to the clipping queue.\n")
                    q.put((chunk, chunk_dir, final))
                    got_secs = self._media_seconds(final)
                    if got_secs and got_secs < seconds * 0.6:
                        push("log", "ℹ️ The stream ended before the chunk finished - live capture stopped.\n")
                        break
            except Exception as e:
                push("log", f"❌ Live capture error: {e}\n")
            finally:
                q.put(None)

        def process_loop():
            try:
                while True:
                    item = q.get()
                    if item is None:
                        break
                    if self.live_stop:
                        continue
                    chunk, chunk_dir, path = item
                    try:
                        if self._live_process_chunk(chunk, chunk_dir, path, params) == "need_key":
                            self.live_stop = True
                            self._kill_proc(self._cap_proc)
                    except Exception as e:
                        push("log", f"❌ Chunk {chunk} clipping error: {e}\n")
            finally:
                self.running = False
                self._cap_proc = self._clip_proc = None
                push("status", {"text": "🛑 Live capture stopped."})
                push("live_done", {})

        threading.Thread(target=capture_loop, daemon=True).start()
        threading.Thread(target=process_loop, daemon=True).start()
        return {"ok": True}

    def stop_live(self):
        self.live_stop = True
        self._kill_proc(getattr(self, "_cap_proc", None))
        self._kill_proc(getattr(self, "_clip_proc", None))
        return {"ok": True}

    def open_live_folder(self, path):
        if path and os.path.isdir(path):
            self.outdir = path
        return self.open_folder()

    def stop_job(self):
        p = self.proc
        if p and p.poll() is None:
            try:
                if NT:
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], creationflags=CREATE_NO_WINDOW)
                else:
                    p.terminate()
            except Exception:
                pass
        self.running = False
        return {"ok": True}


    # ---------- post-clip EDITOR ----------
    def editor_load(self, path):
        try:
            clip = ed.validate_clip_path(path)
        except ValueError as e:
            return {"ok": False, "message": str(e)}
        duration, has_audio = ed.probe_duration(FFMPEG, clip)
        ass = os.path.splitext(clip)[0] + ".ass"
        parsed = ed.parse_existing_ass(ass)
        assets = ed.timeline_assets(FFMPEG, clip, duration, has_audio)
        return {"ok": True, "path": clip, "name": os.path.basename(clip),
                "folder": os.path.dirname(clip), "duration": round(duration, 2),
                "has_audio": has_audio, "caption_lines": parsed["lines"],
                "title": parsed["title"], "thumbs": assets["thumbs"],
                "peaks": assets["peaks"]}

    def editor_export(self, params):
        if getattr(self, "_editor_running", False):
            return {"ok": False, "message": "An editor export is already running."}
        params = dict(params or {})
        try:
            src = ed.validate_clip_path(params.get("src", ""))
        except ValueError as e:
            return {"ok": False, "message": str(e)}
        raw_music = params.get("music_file", "")
        if raw_music:
            if not os.path.isabs(raw_music):
                raw_music = os.path.join(WEB_DIR, raw_music.lstrip("/").replace("/", os.sep))
            params["music_file"] = raw_music if os.path.exists(raw_music) else ""
        self._editor_running = True
        started = time.time()

        def work():
            def cb(stage, pct):
                push("editor_progress", {"stage": stage, "pct": pct,
                                         "elapsed": round(time.time() - started, 1)})
            try:
                ok, result = ed.export_editor(FFMPEG, src, params, cb)
            except Exception as e:
                ok, result = False, f"Editor error: {e}"
            self._editor_running = False
            if ok:
                self.outdir = os.path.dirname(result)
                push("editor_done", {"file": result, "name": os.path.basename(result),
                                     "folder": os.path.dirname(result),
                                     "elapsed": round(time.time() - started, 1)})
            else:
                push("editor_error", {"message": result})

        threading.Thread(target=work, daemon=True).start()
        return {"ok": True}

    def project_clips(self, path):
        """Projects page: clips in one project folder (for the Edit button)."""
        folder = os.path.abspath(os.path.expanduser((path or "").strip().strip('"')))
        if not any(folder == r or folder.startswith(r + os.sep) for r in ed.output_roots()):
            return {"ok": False, "message": "This folder is outside the output folder.", "clips": []}
        clips = []
        if os.path.isdir(folder):
            for f in sorted(os.listdir(folder)):
                if f.lower().endswith(".mp4") and not f.startswith(("chunk", "source")):
                    fp = os.path.join(folder, f)
                    clips.append({"name": f, "path": fp,
                                  "size_mb": round(os.path.getsize(fp) / 1e6, 1)})
        return {"ok": True, "folder": folder, "clips": clips}

    def open_folder(self):
        d = self.outdir or os.path.join(HOME, "Videos", "GTClipper")
        os.makedirs(d, exist_ok=True)
        try:
            if NT:
                os.startfile(d)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", d])
            else:
                subprocess.Popen(["xdg-open", d])
        except Exception:
            pass
        return {"path": d}


api = Api()
PUBLIC = {n for n in dir(Api) if not n.startswith("_") and callable(getattr(Api, n))}


# ---------------------------------------------------------------- HTTP server
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=WEB_DIR, **k)

    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _host_ok(self):
        return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

    def _token_ok(self):
        t = self.headers.get("X-GTC-Token", "")
        if not t:
            t = (parse_qs(urlparse(self.path).query).get("t") or [""])[0]
        return secrets.compare_digest(t, TOKEN)

    def _json(self, obj, code=200):
        data = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._host_ok():
            return self._json({"error": "forbidden"}, 403)
        u = urlparse(self.path)
        if u.path == "/poll":
            if not self._token_ok():
                return self._json({"error": "forbidden"}, 403)
            STATE["last_seen"] = time.time()
            STATE["bye_at"] = 0.0
            if not STATE["page_seen"]:
                STATE["page_seen"] = True
            if READY_FILE and not STATE["ready_written"]:
                try:
                    with open(READY_FILE, "w", encoding="utf-8") as f:
                        f.write("page-loaded-and-polling")
                    STATE["ready_written"] = True
                except OSError:
                    pass
            try:
                since = int(parse_qs(u.query).get("since", ["0"])[0])
            except ValueError:
                since = 0
            items = bus.wait(since, 20)
            STATE["last_seen"] = time.time()
            return self._json({"events": [{"id": i, "event": e, "data": d} for i, e, d in items]})

        if u.path == "/media":
            if not self._token_ok():
                return self._json({"error": "forbidden"}, 403)
            try:
                clip = ed.validate_clip_path((parse_qs(u.query).get("path") or [""])[0])
            except ValueError:
                return self._json({"error": "forbidden"}, 403)
            size = os.path.getsize(clip)
            start, end = 0, size - 1
            rng = self.headers.get("Range", "")
            m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                if m.group(2):
                    end = min(int(m.group(2)), size - 1)
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
            length = end - start + 1
            self.send_response(206 if rng else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            if rng:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            try:
                with open(clip, "rb") as f:
                    f.seek(start)
                    left = length
                    while left > 0:
                        chunk = f.read(min(262144, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        return super().do_GET()

    def do_POST(self):
        if not self._host_ok() or not self._token_ok():
            return self._json({"error": "forbidden"}, 403)
        STATE["last_seen"] = time.time()
        u = urlparse(self.path)
        if u.path == "/bye":
            STATE["bye_at"] = time.time()  # on reload, the new page starts polling within 6 seconds
            return self._json({"ok": True})
        if not u.path.startswith("/api/"):
            return self._json({"error": "not found"}, 404)
        name = u.path[5:]
        if name not in PUBLIC:
            return self._json({"error": "unknown method"}, 404)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            res = getattr(api, name)(*body.get("args", []))
            return self._json({"result": res})
        except Exception as e:
            import traceback
            traceback.print_exc()
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)


# ---------------------------------------------------------------- window (Edge/Chrome app mode)
def find_browser():
    names = [r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe",
             r"BraveSoftware\Brave-Browser\Application\brave.exe"]
    for n in names:
        for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if base:
                p = os.path.join(base, n)
                if os.path.exists(p):
                    return p
    return None


def open_window(url):
    print(f"[BrainClipStudio] UI: {url}", flush=True)
    if os.environ.get("GTC_NO_BROWSER") == "1":
        return
    b = find_browser() if NT else None
    if b:
        prof = os.path.join(BASE, "browser_profile")
        subprocess.Popen([b, f"--app={url}", f"--user-data-dir={prof}", "--window-size=1180,820",
                          "--no-first-run", "--no-default-browser-check", "--disable-extensions"])
        print("[BrainClipStudio] Opened the Edge/Chrome app window", flush=True)
    else:
        import webbrowser
        webbrowser.open(url)
        print("[BrainClipStudio] Opened in the default browser", flush=True)


def main():
    try:
        if NT:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    api.start_setup()
    threading.Thread(target=_update_ytdlp, daemon=True).start()
    open_window(f"http://127.0.0.1:{port}/?t={TOKEN}")
    # when the page closes (polling stops) the app exits on its own; it waits while a job is running
    while True:
        time.sleep(1)
        now = time.time()
        if not STATE["page_seen"]:
            if now - STATE["started"] > 120:
                print("[BrainClipStudio] UI window did not open within 120 seconds. Shutting down.", flush=True)
                break
            continue
        if STATE["bye_at"] and now - STATE["bye_at"] > 6 and not api.running:
            print("[BrainClipStudio] Window closed (bye), shutting down.", flush=True)
            break
        if now - STATE["last_seen"] > 25 and not api.running:
            print("[BrainClipStudio] Window closed, shutting down.", flush=True)
            break
    try:
        api.stop_job()
        srv.shutdown()
    except Exception:
        pass


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        import traceback
        traceback.print_exc()
        raise
