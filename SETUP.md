# clip-reels setup (Claude follows this when the user says "setup")

Goal: in a few minutes everything works, the right speech model is chosen for this computer, and
the user has seen test clips.

1. Run `python <skill>/scripts/clipper.py setup` (`python3` on macOS/Linux if `python` is missing).
2. For every `[XX]` / `[!!]` line, explain it in one line, **ask**, then install:
   - **Python missing or older than 3.9**: Windows `winget install Python.Python.3.11`
     (python.org installer: tick "Add to PATH"); macOS `brew install python`.
   - **ffmpeg / ffprobe / libass**: Windows `winget install Gyan.FFmpeg` (then reopen the terminal),
     macOS `brew install ffmpeg`, Linux `sudo apt install ffmpeg`.
   - **JavaScript runtime** (YouTube needs it): Windows `winget install OpenJS.NodeJS`,
     macOS `brew install node`, Linux `sudo apt install nodejs`.
   - **Python packages**: `python <skill>/scripts/clipper.py setup --install`
     (yt-dlp, faster-whisper, numpy, onnxruntime).
   Show each command before running it. Then run `setup` again.
3. Setup measures the computer and prints a menu like:
   ```
   Speech-to-text model - time for a 1-hour video on THIS computer:
     1) small           Fast      good                   ~ 15 min   RAM 2 GB
     2) large-v3-turbo  Balanced  very good (near best)  ~ 30 min   RAM 3 GB  <- recommended
     3) large-v3        Best      best                   ~ 95 min   RAM 5.5 GB (slow on CPU)
   ```
   Show it to the user and **ask which one** (recommended first). Save the answer:
   `python <skill>/scripts/clipper.py config --model <name>`.
   Ask also about clip sharpness vs download size: `--source-height 2160` (4K, sharpest, default),
   `1440`, or `1080` (smallest downloads, slow internet).
4. Run `python <skill>/scripts/clipper.py setup --test`: renders test clips with no download
   (dawgs in front, poster behind). Grab a frame (`ffmpeg -ss 2 -i <file> -frames:v 1 t.png`)
   and look at it.
5. Tell the user: the first `fetch` downloads the chosen model once (small ~0.5 GB, turbo ~1.6 GB,
   large-v3 ~3 GB). On laptops: keep it plugged in, close heavy apps while transcribing.
6. Finish with: "Setup done. Paste a video link and say 'clip this'. Premium styles: stair, dawgs,
   poster. Classic: bold_pop, karaoke, boxed, one_word, kinetic, typewriter, minimal, neon, comic. Position: top/upper/middle/lower/
   bottom. Add 'behind me' to put the text behind you."
