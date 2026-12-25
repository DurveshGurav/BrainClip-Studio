<div align="center">

# 🧠 BrainClip Studio

### Drop a long video. Get viral clips.

**A free, local-first AI clip maker that scores every clip for engagement *before* it cuts — then lets you edit it in a built-in CapCut-style timeline editor.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Platform: Windows](https://img.shields.io/badge/Platform-Windows-0078D6.svg)](#-quick-start-windows)
[![GitHub stars](https://img.shields.io/github/stars/DurveshGurav/BrainClip-Studio?style=social)](https://github.com/DurveshGurav/BrainClip-Studio/stargazers)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](#-contributing)

No account · No license key · No credits · No watermark · Your videos never leave your PC

</div>

---

## ✨ Why BrainClip Studio?

Most auto-clippers cut first and hope. BrainClip Studio **thinks first**:

1. 🎯 An LLM finds candidate moments in your video.
2. 🧠 The **Engagement Brain** scores each one 0–100 for hook, emotion, pacing, payoff, audio, motion, and loop potential — with plain-English reasons, warnings, and fixes.
3. ✂️ Only clips that clear your quality bar get rendered as vertical 9:16 shorts.
4. 🎬 Every clip opens in a **built-in timeline editor** so you can move captions, reframe the camera, trim, and re-export.

Everything runs locally on your Windows PC. The only online call is to Groq's free API (with your own free key) to find candidate moments.

---

## 🚀 Feature Highlights

| | Feature | What it does |
|---|---|---|
| 🧠 | **Engagement Brain** | Scores every clip 0–100 (S–F grade) before rendering. Quality / Balanced / Quantity / Off modes, minimum-score filter, ranked results with reasons, warnings, and fixes |
| 🎙️ | **Podcast mode** | Camera hard-cuts to whoever is speaking (mouth-motion + face detection), punch-in zoom, captions placed clear of faces |
| 🎮 | **Gaming mode** | Facecam corner overlay, punch zoom on peak moments, bold captions |
| 🔴 | **Stream mode** | Facecam split layout, chat-safe caption placement, hook title |
| ✨ | **General mode** | Smart vertical crop for any video |
| 🎨 | **12 templates** | One-click style packs + save your own custom templates |
| 💬 | **28 caption styles** | Word-by-word karaoke captions with live preview gallery; captions OFF = fully clean video, zero burned text |
| 🪝 | **Hook tools** | 3 hook-rewrite suggestions, best-start finder, silence & filler removal, face zoom, per-second retention graph |
| 🎬 | **Timeline editor** | Multi-track editor (title / captions / video filmstrip / audio waveform), drag overlays, camera zoom & pan, trim, split, speed, music, undo/redo |
| 📡 | **Live dashboard** | Auto-clip YouTube / Twitch / Kick live streams chunk by chunk with Brain score badges |
| 🌗 | **Appearance** | Animated dark/light sliding toggle, accent colors, font & caption customization, live phone preview |
| 🏠 | **Home dashboard** | Paste-link quick start, real clip/project stats, recent projects, template & caption quick-pick |

---

## 🖥️ Interface Preview

A look at every main screen and mode, so you know the interface before you install:

### 🏠 Home — paste a link, pick a mode, create clips

![BrainClip Studio Home dashboard](docs/home.svg)

### 🎙️ Podcast Mode &nbsp;·&nbsp; 🎮 Gaming Mode

| Podcast — camera cuts to whoever is talking | Gaming — facecam overlay + peak punch-in zoom |
|---|---|
| ![Podcast mode with active-speaker camera and Brain score](docs/podcast-mode.svg) | ![Gaming mode with facecam corner overlay and peak detection](docs/gaming-mode.svg) |

### 🔴 Live Stream Dashboard

Auto-clip YouTube / Twitch / Kick streams while they run — session stats, auto-clip settings, live process, and a clip feed with Brain score badges.

![Live Stream dashboard with auto-clip settings and clip feed](docs/live-dashboard.svg)

### 🎬 Timeline Editor

CapCut-style multi-track editor: drag the caption, title, and camera; trim and split on the timeline; export the edited clip.

![Timeline editor with title, caption, video and audio tracks](docs/editor.svg)

### 🎨 Templates &nbsp;·&nbsp; 💬 Caption Styles

| 12 one-click templates (+ save your own) | 28 caption styles with live preview |
|---|---|
| ![Templates gallery](docs/templates.svg) | ![Caption Styles gallery](docs/caption-styles.svg) |

> Interface previews above are illustrated mockups of the real screens (same layout, colors, and controls).

---

## 🧠 The Engagement Brain

Every candidate clip is analyzed on seven signals and given a final score
(**60% Brain + 40% LLM virality score**), an S–F grade, and human-readable
feedback — for example *"Hook word in first 2s"*, *"Dead air detected"*, or
*"Add big hook text on screen for the first 2 seconds"*.

| Signal | What it measures | Balanced weight |
|---|---|---|
| 🪝 **Hook** | Hook words, questions, and numbers in the first 2.5 seconds; penalizes greetings and slow intros | 25% |
| ❤️ **Emotion** | Emotional and curiosity language people share | 15% |
| ⏱️ **Pacing** | Words per second and dead-air / silence ratio | 15% |
| 🎁 **Payoff** | Reveal language and a strong ending that rewards watching to the end | 15% |
| 🔊 **Audio** | Loudness energy, peaks, and silence (measured with FFmpeg) | 10% |
| 🎥 **Motion** | Scene changes and visual movement (measured with FFmpeg) | 10% |
| 🔁 **Loop** | Whether the ending echoes the opening, so the clip replays smoothly | 10% |

Weights adapt per content mode — Podcast cares more about hook and payoff,
Gaming cares more about motion and audio energy.

**Brain modes:**

| Mode | Minimum score | Best for |
|---|---|---|
| 🏆 Quality | 65+ | Only strong clips, fewer but better |
| ⚖️ Balanced *(default)* | 50+ | A good mix of quality and count |
| 📦 Quantity | No filter | See everything, decide yourself |
| ⏸️ Off | — | Pure LLM ranking, no Brain scoring |

Each result also includes a **retention graph** (per-second engagement with
boring moments marked), a **thumbnail**, a suggested **hook title**, and
**hashtags**.

---

## 🎨 Templates & Caption Styles

**12 one-click templates** apply mode, layout, captions, and Brain settings
in a single click:

`Podcast Pro` · `Gaming Viral` · `Stream Highlights` · `Campaign Clip` ·
`Minimal Clean` · `Motivation` · `Comedy Punch` · `Finance Talk` ·
`Fitness` · `News Bite` · `Reaction` · `Viral Pop`

You can also **save your current settings as a custom template** and reuse
them anytime.

**28 caption styles** with a live preview gallery — including Bold Pop,
Karaoke, Karaoke Gold, Neon Glow, Minimal White, Highlight Box, Typewriter,
Comic Burst, News Lower-Third, Podcast Clean, Gaming Bold, Stream Chat,
Motivation Serif, Subtitle Classic, Word-by-Word Pop, Background Pill, and
Rainbow Word. Customize caption **color, size, and position**, or turn
captions **OFF** to export a completely clean video with zero burned text.

---

## 🔄 How It Works

```text
  Paste link / pick file / live URL
                │
                ▼
  ┌─────────────────────────────┐
  │  yt-dlp downloads the video │
  └──────────────┬──────────────┘
                 ▼
  ┌─────────────────────────────┐
  │  faster-whisper transcribes │   ← runs locally on your PC
  │  with word-level timing     │
  └──────────────┬──────────────┘
                 ▼
  ┌─────────────────────────────┐
  │  Groq LLM finds candidate   │   ← your free API key
  │  moments + virality score   │
  └──────────────┬──────────────┘
                 ▼
  ┌─────────────────────────────┐
  │  🧠 Engagement Brain scores │   ← hook · emotion · pacing ·
  │  0–100, ranks, filters weak │     payoff · audio · motion · loop
  └──────────────┬──────────────┘
                 ▼
  ┌─────────────────────────────┐
  │  FFmpeg renders 9:16 clips  │   ← captions, titles, layouts,
  │  with karaoke captions      │     speaker switching, zoom
  └──────────────┬──────────────┘
                 ▼
     🎬 Edit in timeline editor → Export → Post
```

---

## ⚡ Quick Start (Windows)

> **Requirements:** Windows PC · [Python 3.10+](https://www.python.org/downloads/) · internet for first-run setup and downloads.
> FFmpeg is bundled automatically (via `imageio-ffmpeg`) — no separate install needed.

1. Install **Python 3.10+** and tick **"Add python.exe to PATH"** during setup.
2. Download this repo: **Code → Download ZIP**, then unzip it anywhere.
3. Double-click **`START_BRAINCLIP.bat`**.
   - First run creates the environment and installs packages (a few minutes).
   - Later runs start in seconds.
4. Paste your free Groq key when asked (see below).
5. The BrainClip Studio window opens automatically. Keep the black console
   window open while using the app; close the app window to stop.

📁 Finished clips are saved to your **Videos** folder under `GTClipper`.

---

## 🔑 Free Groq API Key (Bring Your Own Key)

The AI moment-finder uses Groq's free API. There is no shared key in this
repo — you use your own, so your usage and limits are yours.

1. Go to [console.groq.com/keys](https://console.groq.com/keys) and sign up (free, no card required).
2. Click **Create API Key** and copy it.
3. Paste it into BrainClip Studio on first launch.

🔒 Your key is stored **only on your PC** (`~/.gt_clipper/key.txt`), is used
only to call Groq, and can be changed anytime in **Settings**. Never share
your key or commit it to a repository.

---

## 📖 Usage Guide

### 🏠 Home
Paste a video link, pick a mode chip (General / Podcast / Gaming / Stream),
and hit **Create Clips** — settings open pre-filled. Home also shows your
real clip and project counts, recent projects, and quick-pick strips for
templates and caption styles.

### ✂️ New Clip
1. Paste a YouTube (or other supported) link, or pick a local video file.
2. Choose a **content mode** and a **template** (or set everything manually).
3. Set clip count, min/max length, layout, and caption style — or turn
   captions **OFF** for a clean export.
4. Pick a **Brain mode** (Quality / Balanced / Quantity / Off) and minimum score.
5. Start, and watch the live process: stage, real progress %, elapsed time,
   and a cancel button.
6. Results are ranked by Brain score with grade badges, reasons, warnings,
   retention graphs, hook suggestions, and hashtags.

### 🎨 Templates
Browse the 12 built-in templates, apply one in a click, or save your own
setup as a custom template.

### 💬 Caption Styles
Preview all 28 styles live, pick one, and fine-tune color, size, and
position. The preview matches the export.

### 📡 Live Stream
Paste a **YouTube, Twitch, or Kick** live URL — the platform is
auto-detected. Set chunk length (3/5/10 min), clips per chunk, Brain
minimum-score slider, content mode, and captions. BrainClip records each
chunk, transcribes, scores, and cuts clips automatically while you watch
the live process stages, session stats, and clip feed with Brain badges.

### ⚙️ Settings
Accent color, dark/light theme (animated sliding toggle), font size,
caption and hook appearance, compact sidebar, live phone preview, and your
Groq key.

---

## 🎬 Editor Guide

Click **✏️ Edit** on any clip (Results, Projects, or Live feed) to open the
built-in editor:

| Area | What you can do |
|---|---|
| **Top bar** | Back, clip name, Undo / Redo (`Ctrl+Z` / `Ctrl+Y`), big Export button |
| **Left tools** | Media · Text · Captions · Audio · Adjust · Speed |
| **Center preview** | 9:16 player, play/pause/seek, safe-zone guides, **drag the title, caption block, or text sticker anywhere** |
| **Right panel** | Properties for the selected tool/overlay — text, size, color, position, style |
| **Bottom timeline** | Time ruler, Title track, clickable Caption blocks, Video filmstrip, Audio waveform, playhead, zoom, trim handles, split-at-playhead |

**Editing powers:**

- ✏️ Rewrite caption text line by line (original timing kept), change style/size/color/position, or turn captions off
- 🪝 Move and restyle the hook title; add a text sticker (for example your @handle)
- 🎥 **Camera move** — zoom (1–2.5×) and pan X/Y to reframe the speaker, with live preview
- ✂️ Trim start/end, cut out a middle section, change speed (0.75× / 1× / 1.25× / 1.5×)
- 🔊 Volume (0–200%), mute, background music with its own volume
- 🧽 "Blur old title/caption" toggle so re-edited clips never show double text
- ⌨️ Keyboard: `Space` play/pause, `←`/`→` seek, `Ctrl+Z` undo
- 💾 Export renders `clip_N_edited.mp4` — **your original clip is never touched**

> Honest scope: this is a focused single-clip editor, not a full
> multi-track NLE like Premiere. No transitions or keyframes (yet — see Roadmap).

---

## ❓ FAQ

**Is it really free?**
Yes. The app is MIT-licensed, all features are unlocked, and there are no
credits or watermarks. The only external service is Groq's free API tier
with your own key.

**Do my videos get uploaded anywhere?**
No. Downloading, transcription (faster-whisper), Brain scoring, and
rendering (FFmpeg) all run on your PC. Only transcript text is sent to Groq
to find candidate moments.

**What do I need installed?**
Python 3.10+ on Windows. Everything else — including FFmpeg — is installed
automatically on first run.

**Which links work?**
Anything yt-dlp supports (YouTube and many other sites), plus local video
files. Live mode supports YouTube, Twitch, and Kick live URLs.

**Why did a clip get a low Brain score?**
Open its result card — the Brain explains itself with sub-scores, reasons,
warnings, and fixes (for example a slow intro, dead air, or no payoff).
Try the hook-rewrite suggestions and best-start finder.

**Can I export without captions?**
Yes. Turn captions OFF and the export is fully clean — zero burned text.
The title is controlled separately.

**Where are my clips saved?**
In your Videos folder under `GTClipper`, organized by project. Edited
exports are saved next to the original as `clip_N_edited.mp4`.

**Does it work on Mac/Linux or mobile?**
The launcher and tested flow are Windows desktop. The Python core is
cross-platform, but Mac/Linux are not officially supported yet.

**The first run is slow. Is that normal?**
Yes — it creates a virtual environment and downloads packages plus the
transcription model. Later runs start fast.

---

## 🗺️ Roadmap

- [ ] Image/logo stickers in the editor
- [ ] Transitions and keyframed zoom in the editor
- [ ] Multi-clip timeline (join clips, B-roll track)
- [ ] Auto-posting helpers for Shorts / Reels / TikTok
- [ ] Mac and Linux launchers
- [ ] More caption styles and templates from the community

Have an idea? Open an issue — see Contributing below.

---

## 🛠️ Tech Stack

| Layer | Technology |
|---|---|
| App server | Python (local only, `127.0.0.1`) |
| Interface | HTML / CSS / JavaScript in an Edge/Chrome app window — no Electron, no Qt |
| Downloads | yt-dlp |
| Transcription | faster-whisper (local, word-level timing) |
| Moment finding | Groq LLM API (bring your own free key) |
| Engagement Brain | Pure standard-library Python (`engagement_brain.py`) |
| Rendering | FFmpeg (bundled via imageio-ffmpeg) |
| Face detection | OpenCV (pinned `<5`) |

## 🧪 Tests

```bash
python test_engagement_brain.py
python test_brainclip.py
```

---

## 🤝 Contributing

Contributions are welcome!

1. Fork the repo and create a branch.
2. Make your change and run the tests above.
3. Open a pull request describing what changed and why.

Good first contributions: new caption styles, new templates, Brain scoring
improvements, and editor polish. Please never commit API keys or personal
media files.

---

## 📄 License

MIT — see [LICENSE](LICENSE). Free to use, modify, and share.

<div align="center">

**⭐ If BrainClip Studio helps your channel, star the repo — it really helps!**

Made with 🧠 by [DurveshGurav](https://github.com/DurveshGurav)

</div>
