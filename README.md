# BrainClip Studio

**Drop a long video. Get viral clips.**

BrainClip Studio is a free, local-first desktop app that turns long videos,
podcasts, gaming videos, and live streams into engaging vertical clips
(9:16) — scored by an Engagement Brain before anything is cut.

Everything runs on your own PC. No account, no license key, no credits,
no upload of your videos.

## Features

- **Engagement Brain** — every candidate clip is scored 0–100 (S–F grade)
  on hook strength in the first seconds, emotion, pacing and dead air,
  payoff, audio energy, motion, and loop potential, with plain-English
  reasons, warnings, and fixes. Quality / Balanced / Quantity / Off modes.
- **Content modes** — Podcast (camera follows the talking speaker),
  Gaming (facecam overlay + peak zoom), Stream (facecam split + chat-safe
  captions), and General.
- **12 one-click templates** — Podcast Pro, Gaming Viral, Stream
  Highlights, Campaign Clip, Minimal Clean, Motivation, Comedy Punch,
  Finance Talk, Fitness, News Bite, Reaction, Viral Pop — plus save your
  own custom templates.
- **28 caption styles** — karaoke word-by-word captions with a live
  preview gallery, customizable color, size, and position. Captions OFF
  exports a fully clean video with zero burned text.
- **Hook tools** — hook rewrite suggestions, best-start finder, silence
  and filler removal, face zoom, per-second retention graph.
- **Built-in clip editor** — after clips are made, click **Edit** for a
  professional editor: multi-track timeline (title, captions, video
  filmstrip, audio waveform), draggable caption/title/sticker overlays,
  camera zoom and pan, trim, middle-section cut, speed, volume, music,
  undo/redo, and export that keeps the original untouched.
- **Live Stream dashboard** — paste a YouTube, Twitch, or Kick live URL;
  platform auto-detect, auto-clipping per chunk, Brain minimum-score
  slider, live process stages, and a clip feed with Brain score badges.
- **Appearance** — dark/light theme with an animated sliding toggle,
  accent colors, font and caption customization, live phone preview.
- **Full English interface** and a Home dashboard with quick-start,
  real stats, and recent projects.

## How it works

1. Paste a video link (or pick a file) and choose a mode.
2. Local transcription (faster-whisper) + an LLM finds candidate moments.
3. The Engagement Brain scores and ranks them; weak clips are filtered.
4. FFmpeg renders vertical clips with captions, titles, and layout.
5. Edit any clip in the built-in editor, then post.

## Run it (Windows)

1. Install Python 3.10+ from https://www.python.org/downloads/
   (tick **"Add python.exe to PATH"**).
2. Download this repository (Code → Download ZIP) and unzip it.
3. Double-click **`START_BRAINCLIP.bat`**. The first run creates the
   environment and installs packages (a few minutes, internet needed).
4. The BrainClip Studio window opens automatically. Keep the black
   console window open while using the app; close the app to stop.

Clips are saved to your Videos folder under `GTClipper`.

## Bring your own Groq key (free)

The AI moment-finder uses Groq's free API. Create a free key at
https://console.groq.com/keys (no card required) and paste it into the
app on first launch — it is stored only on your PC
(`~/.gt_clipper/key.txt`) and is used only to call Groq. You can change
it anytime in Settings.

## Tech

- Python local server (127.0.0.1 only) + HTML/CSS/JS desktop UI
  opened in an Edge/Chrome app window — no Electron, no Qt.
- yt-dlp for downloads, faster-whisper for local transcription,
  FFmpeg for rendering, OpenCV for face detection.
- Engagement Brain is pure standard-library Python.

## Tests

```bash
python test_engagement_brain.py
python test_brainclip.py
```

## License

MIT — see [LICENSE](LICENSE).
