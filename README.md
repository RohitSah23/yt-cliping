# clip-reels — YouTube video → vertical Reels/Shorts with animated captions

A [Claude Code](https://claude.com/claude-code) skill (and a plain Python CLI). Paste a video link and
you get ready-to-post 9:16 clips with word-by-word captions in the style you choose, even **behind
the speaker**. It runs on your own computer, costs nothing, and adapts to it, from a gaming PC
with an NVIDIA GPU to an 8 GB laptop with no GPU.

```
link ─► original-language audio (yt-dlp) ─► Whisper word timestamps (local)
     ─► Claude picks the best self-contained moments
     ─► downloads ONLY those moments in up to 4K ─► 9:16 crop
     ─► captions (9 styles · any position · optional behind-you layering) ─► 1080×1920 MP4s
```

## Features
- **One prompt**: `clip this <link> — 5 clips, kinetic style, upper, behind me`
- **12 caption styles**: premium `stair` `dawgs` `poster` (bundled fonts, words on angles, giant hero words) +
  classic `bold_pop` `karaoke` `boxed` `one_word` `kinetic` `typewriter` `minimal` `neon` `comic`
- **Placement**: `top` `upper` `middle` `lower` `bottom` or any height (0–1), per clip if you like
- **Text behind you**: Robust Video Matting cut-out (soft, hair-level edges, no flicker); the words are
  auto-placed so they tuck behind your head and stay readable
- **Sharp output**: audio is fetched first; video is downloaded only for the chosen moments, in 4K, so
  the vertical crop is downscaled instead of stretched
- **Right model for your machine**: `setup` measures your computer and lets you pick
  fast / balanced / best speech-to-text, with the real time estimate for *your* computer
- **Handles real-world YouTube**: picks the original audio on videos with dubbed tracks, supports the
  challenge solver, and takes cookies when YouTube asks you to sign in
- H.264 High CRF 18, AAC 192k, loudness normalised to −14 LUFS (Reels/Shorts standard)

## Install (Claude Code)
```bash
# Windows (PowerShell / Git Bash)
git clone https://github.com/RohitSah23/yt-cliping "$HOME/.claude/skills/clip-reels"
# macOS / Linux
git clone https://github.com/RohitSah23/yt-cliping ~/.claude/skills/clip-reels
```
Then open Claude Code (terminal or desktop app) and type:

> **setup clip reels**

Claude checks Python, ffmpeg, Node.js, yt-dlp, faster-whisper and onnxruntime, installs what is
missing once you say yes, measures your computer, asks which speech model you want, and renders
test clips.

### Requirements
| | |
|---|---|
| Python | 3.9+ |
| ffmpeg | with libass (standard builds have it) |
| Node.js or Deno | YouTube's player needs a JavaScript runtime |
| Python packages | `pip install -r requirements.txt` |
| Disk | ~2 GB for models + a few hundred MB per video |
| GPU | optional (NVIDIA/CUDA makes speech-to-text ~10× faster) |

## Use
In Claude Code:
> clip this https://youtu.be/VIDEO_ID — 5 clips, dawgs style, behind me

Claude downloads and transcribes, shows you the moments it picked (timecode, first line, score),
renders the **best clip first** so you can check it, then the rest. Clips go to
`clips/<video-id>/out/`.

### CLI without Claude
```bash
python scripts/clipper.py setup --test                    # check + choose model + test render
python scripts/clipper.py fetch "<url>" clips/myvideo      # audio + transcript
# write clips/myvideo/clips.json  →  [{"title": "...", "start": 312.4, "end": 361.0}]
python scripts/clipper.py preview clips/myvideo --style kinetic --layer behind   # 6 s check
python scripts/clipper.py render  clips/myvideo --style kinetic --position upper --layer behind
python scripts/clipper.py styles                           # list styles
python scripts/clipper.py config --model large-v3-turbo --source-height 2160
```
`clips.json` entries can override `style`, `position`, `layer`, `framing` (`crop`/`blur`) and
`center_x` (0–1, where the speaker is horizontally) per clip.

## Caption styles
### Premium
| style | look |
|---|---|
| `stair` | staircase zig-zag stack: small white words step down the frame, one big **lime hero word** per phrase pops in (scale 130→100 %, blur 10→0, overshoot) and turns lime after it lands |
| `dawgs` | lyric-video lockup: words drop in from left/right with a **3D turn**, the hero **flips up from flat** at ~4× size, **every phrase on its own angle**, some heroes run vertically up the side |
| `poster` | one **giant ultra-condensed word** (half the frame tall) squashes in with a small caption row; made for text behind you |

Fonts (Anton, Kanit, Six Caps, Poppins, Permanent Marker) are bundled in `fonts/` with their open
licences, and every word is measured with the real font, so nothing runs off the frame.

### Classic
| style | look |
|---|---|
| `bold_pop` | big white UPPERCASE, 3 words, active word yellow and pops |
| `karaoke` | full line, words fill green as they're spoken |
| `boxed` | active word inside a coloured box |
| `one_word` | one huge word at a time |
| `kinetic` | words fly up one by one and stack; long words bigger, coloured, tilted |
| `typewriter` | words appear one after another and build the line |
| `minimal` | clean small subtitle on a dark bar |
| `neon` | glowing cyan, active word pink |
| `comic` | yellow comic font, thick outline, tilt |

Add your own: one entry in `STYLES` in `scripts/captions.py` (ASS colours are `&H00BBGGRR`), or a
builder in `scripts/premium.py`.

## How long does it take?
`setup` prints the estimate for your own computer. Typical, for a **50-minute video, 5 clips of ~45 s,
captions behind the speaker**:

| Computer | Speech model | Transcribe | Clips (4K source, cut-out) | Total |
|---|---|---|---|---|
| PC with NVIDIA GPU | large-v3 (best) | ~4–6 min | ~6–10 min | **~12–18 min** |
| 8 GB laptop, no GPU (e.g. i5-1235U) | large-v3-turbo (balanced) | ~20–30 min | ~20–30 min | **~45–60 min** |
| 8 GB laptop, no GPU | small (fast) | ~10–15 min | ~20–30 min | **~35–45 min** |

Captions in front (no cut-out) take roughly half the clip time. The transcript is made once, so
changing a style, position or clip later only re-renders.

| Speech model | Accuracy | RAM (CPU) | Download (once) |
|---|---|---|---|
| `small` | good | ~2 GB | ~0.5 GB |
| `large-v3-turbo` | very good, near best | ~3 GB | ~1.6 GB |
| `large-v3` | best | ~5.5 GB | ~3 GB |

## Troubleshooting
| Problem | Fix |
|---|---|
| `Sign in to confirm you're not a bot` | add `--cookies-from-browser firefox` (or `edge`/`chrome`) to `fetch` and `render` |
| `n challenge solving failed` / formats missing | `pip install -U yt-dlp` and install Node.js |
| Wrong language audio | it already prefers the original track; force with `--language en` for speech-to-text |
| Hindi or other scripts show boxes | `--font "Nirmala UI"` (Windows) / `"Noto Sans Devanagari"` |
| Text hidden behind the person | premium styles move a phrase to the front when the person is small; otherwise `--layer front` or `poster` |
| Very slow on a laptop | `config --model small`, `--source-height 1080`, keep it plugged in |
| A word is mis-heard | edit it in `transcript.json`, render again |

## Files
```
SKILL.md            instructions Claude follows ("clip this ...")
SETUP.md            what Claude does when you type "setup"
scripts/clipper.py  CLI: setup · config · fetch · render · preview · styles
scripts/captions.py classic caption styles (ASS) and 9:16 framing
scripts/premium.py  premium styles: stair, dawgs, poster
fonts/              bundled open-licence fonts (+ licence files)
requirements.txt    python packages
config.json         created by setup on your machine (not in git)
```

## Credits
[yt-dlp](https://github.com/yt-dlp/yt-dlp) · [faster-whisper](https://github.com/SYSTRAN/faster-whisper) ·
[Robust Video Matting](https://github.com/PeterL1n/RobustVideoMatting) · [FFmpeg](https://ffmpeg.org) + libass.

Only clip videos you own or have permission to repost.
