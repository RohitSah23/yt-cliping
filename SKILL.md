---
name: clip-reels
description: >-
  Turn any YouTube (or other yt-dlp supported) video link into ready-to-post
  vertical Reels/Shorts/TikToks: download the original-language audio,
  transcribe locally with faster-whisper (free, word timestamps), pick the best
  self-contained moments, download only those moments in up to 4K, crop to
  9:16 and burn animated word-by-word captions in a chosen style (premium:
  stair, dawgs, poster; classic: bold_pop, karaoke, boxed, one_word, kinetic,
  typewriter, minimal, neon, comic), placed
  top/middle/bottom, optionally BEHIND the speaker (video matting), then export
  MP4s. Adapts to the computer: GPU or CPU-only laptop. Use when the user
  pastes a video link and says "clip this", "make reels/shorts from this",
  "find best clips", "auto captions", names a caption style, or asks for text
  behind the person. Also use when the user says "setup", "setup clip reels"
  or "install clip-reels": follow SETUP.md.
---

# clip-reels

Everything runs on the user's own computer and is free. Script: `scripts/clipper.py` in this
skill's folder; call it by its full path as `python <skill>/scripts/clipper.py ...`.
Work folder: `./clips/<video-id>/` in the current directory unless the user names one.

## "setup"
Read `SETUP.md` in this folder and follow it. Stop after setup.

## Flow: link -> clips

1. **Ask only what has no default** (one short message; skip what the user already said):
   style (default `bold_pop`), position (default: the style's own), layer front/behind (default
   front), number of clips (default 5), length (default 30-60 s), language (default auto).
   If `config.json` has no `model` yet, run `setup` first (it picks the model for this computer).
2. **Fetch**: `python clipper.py fetch "<url>" <workdir> [--language en|hi|...]`
   Downloads only the original-language audio (dubbed tracks are skipped), transcribes with the
   model saved by setup, writes `transcript.json`, `transcript_readable.txt`, `meta.json`.
   Tell the user the expected time first (setup printed it; CPU-only laptop ~25-35 min per hour of
   video with large-v3-turbo). Run it in the background and wait for it to finish.
3. **Pick clips yourself** from `transcript_readable.txt`. A good clip:
   - opens on a complete thought that hooks (claim, question, surprising number, conflict) and
     does not need the previous minute;
   - has a turn (claim -> proof, problem -> answer, setup -> punchline);
   - ends on a finished line. Start ~0.2 s before the first word, end ~0.4 s after the last.
   - no overlaps; spread across the video; score 1-10; **sort best first**.
   Write `<workdir>/clips.json`:
   ```json
   [{"title": "Why most people stay broke", "start": 312.4, "end": 361.0,
     "hook": "first line + why it works", "score": 9}]
   ```
   Optional per clip: `style`, `position`, `layer`, `framing` (`crop`|`blur`), `center_x` (0-1:
   where the speaker is horizontally, for the crop).
4. **Show the list** (timecode, title, first line, score). If the user said "just do it", go on.
5. **Best clip first, fast**: render only clip 1 (write a one-item clips file or use `preview`
   for a 6 s look), grab 2-3 frames and look at them: captions readable, inside the frame, sync
   right, cut-out clean. Show the user clip 1, then render the rest.
6. **Render**: `python clipper.py render <workdir> --style <s> [--position p] [--layer behind]`
   For each clip it downloads only that moment (+3 s each side) at the saved `source_height`
   (default 2160 = 4K, so the 9:16 crop is downscaled and sharp), aligns it to the transcript by
   audio, crops, captions and encodes -> `<workdir>/out/NN_<title>_<style>[_behind].mp4`
   (1080x1920, H.264 high CRF 18, AAC, -14 LUFS).
7. Report the out folder, files and titles. Offer a post caption + title per clip.

## Caption styles (`clipper.py styles`)
Premium (default suggestion; real bundled fonts, measured layout, phrase-by-phrase):
| style | look |
|---|---|
| stair | staircase zig-zag stack: small white words (some italic), one big lime hero word per phrase pops in (130->100 %, blur, overshoot) and turns lime; stack builds, then wipes |
| dawgs | lyric-video lockup: support rows drop in from left/right with a 3D turn, the hero flips up from flat at ~4x size, every phrase on its own angle, some heroes run vertically up the side |
| poster | one giant ultra-condensed hero word (about half the frame tall) squashes in, small caption row under it; best with `--layer behind` |

Hero word = the strongest word of each phrase (content word, numbers, long/held words). With
`--layer behind`, each phrase goes behind the person only while they stay big in frame for the
whole phrase (talking head); in wide shots or across a cut it stays in front, so nothing is chopped.

Classic:
| style | look |
|---|---|
| bold_pop | big white UPPERCASE, 3 words, active word yellow and pops |
| karaoke | full line, words fill green as they are spoken |
| boxed | active word inside a coloured box |
| one_word | one huge word at a time |
| kinetic | words fly up one by one and stack; long words bigger, coloured, tilted |
| typewriter | words appear one after another and build the line |
| minimal | clean small subtitle on a dark bar |
| neon | glowing cyan, active word pink |
| comic | yellow comic font, thick outline, tilt |

## Position and layering
- `--position top|upper|middle|lower|bottom` or a number 0-1 (fraction of the height).
- `--layer behind`: Robust Video Matting cuts the person out (soft, hair-level edges, stable over
  time) and lays them back over the captions. The script finds the top of the head and places the
  words so their lower part tucks behind the head and the rest stays readable; a requested
  position that would hide the words is moved up just enough. Best with big text (kinetic,
  one_word, bold_pop). Needs `onnxruntime`; the 15 MB model downloads once.
- Talking head -> `bold_pop` at `lower`, or `kinetic` + `behind`. Screen recording or 2 people ->
  `--framing blur` + `minimal`/`karaoke` at `bottom`.

## Speed on this computer
`setup` measures the computer and saves `config.json` (`model`, `source_height`). Change with
`python clipper.py config --model small|large-v3-turbo|large-v3 --source-height 1080|1440|2160`.
The transcript is made once: new styles, positions or clips only re-render (1-5 min per clip).

## Notes
- Hindi/other scripts: pass `--font` with a font that has the glyphs ("Nirmala UI" on Windows,
  "Noto Sans Devanagari" elsewhere). For Hinglish in Roman letters, transliterate the `word`
  fields in `transcript.json` (keep timings) before rendering.
- Fix a mis-heard word in `transcript.json`, then render again.
- "Sign in to confirm you're not a bot": add `--cookies-from-browser firefox` (or edge/chrome)
  to fetch and render; ask the user first, it reads their browser login.
- No meta labels on screen ("example", "placeholder").
- Clip only videos the user owns or has rights to repost; say so once if it is clearly someone
  else's. Nothing is uploaded anywhere.
