#!/usr/bin/env python3
"""clip-reels: video link -> best vertical clips with styled word-by-word captions.

Commands
  setup   [--install] [--test]       check this computer, pick the speech model for it, test render
  config  [--model M] [--source-height H]   show / change saved settings (config.json)
  fetch   <url> <workdir>            info + original-language audio (yt-dlp) -> transcript (faster-whisper)
  render  <workdir> [options]        each clip in <workdir>/clips.json -> 1080x1920 MP4 with captions
  preview <workdir> [options]        6 s of clip 1, to check a style fast
  styles                             list caption styles

Needs python 3.9+, ffmpeg (with libass), yt-dlp, faster-whisper; onnxruntime for captions behind the
speaker. Nothing is hard-coded to one computer; settings live in config.json next to SKILL.md.
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, time

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from captions import STYLES, build_ass, crop_filter  # noqa: E402

SKILL_DIR = os.path.dirname(HERE)
CONFIG = os.path.join(SKILL_DIR, "config.json")
CACHE = os.path.join(os.path.expanduser("~"), ".cache", "clip-reels")
OUT_W, OUT_H = 1080, 1920

# --------------------------------------------------------------------------- speech models
# cpu_min / gpu_min = minutes of work per HOUR of audio, measured on the reference CPU (4 threads,
# REF_SCORE below) and an RTX-class GPU. setup scales cpu_min by this computer's own speed.
MODELS = {
    "small":          dict(label="Fast",     quality="good",              ram=2.0, cpu_min=12.6, gpu_min=1.5),
    "large-v3-turbo": dict(label="Balanced", quality="very good (near best)", ram=3.0, cpu_min=24.0, gpu_min=2.5),
    "large-v3":       dict(label="Best",     quality="best",              ram=5.5, cpu_min=75.0, gpu_min=5.0),
}
REF_SCORE = 188.0      # cpu_score() of the reference machine with 4 threads (desktop-class CPU)
REF_RVM_FPS = 8.7      # person cut-out frames/s on the reference machine (1080x1920, 4 threads)
DEFAULTS = {"model": None, "source_height": 2160}

# --------------------------------------------------------------------------- helpers

def log(*a):
    print(*a, file=sys.stderr, flush=True)

def run(cmd, **kw):
    log("  $", " ".join(str(c) for c in cmd)[:220])
    return subprocess.run([str(c) for c in cmd], check=True, **kw)

def have(exe):
    return shutil.which(exe) is not None

COOKIES = {}

def ytdlp_cmd():
    base = ["yt-dlp"] if have("yt-dlp") else [sys.executable, "-m", "yt_dlp"]
    if not have("deno") and have("node"):          # yt-dlp enables only deno by default
        base += ["--js-runtimes", "node"]
    base += ["--remote-components", "ejs:github"]  # YouTube challenge solver (yt-dlp's recommended setting)
    if COOKIES.get("browser"):
        base += ["--cookies-from-browser", COOKIES["browser"]]
    elif COOKIES.get("file"):
        base += ["--cookies", COOKIES["file"]]
    return base

def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate:format=duration", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    j = json.loads(out)
    s = j["streams"][0]
    return int(s["width"]), int(s["height"]), float(j["format"]["duration"]), s["r_frame_rate"]

def has_cuda():
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False

def ram_gb():
    try:
        if os.name == "nt":
            import ctypes
            class M(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("avail", ctypes.c_ulonglong)] + [(f"x{i}", ctypes.c_ulonglong) for i in range(5)]
            m = M(); m.l = ctypes.sizeof(M)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.total / 2**30
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except Exception:
        return 8.0

def cpu_score(seconds=0.6, rounds=4):
    """Rough CPU speed: 1024x1024 float32 matrix multiplies per second (all threads), best of a few
    short rounds so a busy moment doesn't skew it. Close heavy apps for a fair number."""
    import numpy as np
    a = np.random.rand(1024, 1024).astype(np.float32)
    a @ a
    best = 0.0
    for _ in range(rounds):
        n, t = 0, time.time()
        while time.time() - t < seconds:
            a @ a; n += 1
        best = max(best, n / (time.time() - t))
    return best

def load_config():
    c = dict(DEFAULTS)
    try:
        c.update(json.load(open(CONFIG, encoding="utf-8")))
    except Exception:
        pass
    return c

def save_config(c):
    json.dump(c, open(CONFIG, "w", encoding="utf-8"), indent=1)

def recommend_model(gpu, ram):
    if gpu:
        return "large-v3"
    return "large-v3-turbo" if ram >= 6 else "small"

def est_minutes(model, gpu, score, audio_hours=1.0):
    m = MODELS[model]
    if gpu:
        return m["gpu_min"] * audio_hours
    return m["cpu_min"] * REF_SCORE / max(score, 1) * audio_hours

# --------------------------------------------------------------------------- setup / config

def cmd_setup(a):
    ok = True
    log("clip-reels setup\n")
    v = sys.version_info
    print(f"[{'ok' if v >= (3, 9) else 'XX'}] python {v.major}.{v.minor}")
    for exe in ("ffmpeg", "ffprobe"):
        f = have(exe); ok &= f
        print(f"[{'ok' if f else 'XX'}] {exe}" + ("" if f else
              "  -> Windows: winget install Gyan.FFmpeg | macOS: brew install ffmpeg | Linux: sudo apt install ffmpeg"))
    if have("ffmpeg"):
        lib = " ass " in subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
        ok &= lib
        print(f"[{'ok' if lib else 'XX'}] ffmpeg has libass (burns the captions)")
    js = have("deno") or have("node")
    print(f"[{'ok' if js else '!!'}] JavaScript runtime for YouTube (node or deno)" + ("" if js else
          "  -> Windows: winget install OpenJS.NodeJS | macOS: brew install node | Linux: sudo apt install nodejs"))
    pkgs = {"yt_dlp": "yt-dlp", "faster_whisper": "faster-whisper", "numpy": "numpy", "onnxruntime": "onnxruntime",
            "fontTools": "fonttools", "PIL": "pillow"}
    missing = []
    for mod, pipname in pkgs.items():
        try:
            __import__(mod); print(f"[ok] {pipname}")
        except Exception:
            missing.append(pipname)
            print(f"[XX] {pipname}" + ("  (only for captions behind the speaker)" if mod == "onnxruntime" else ""))
    if missing:
        ok = False
        if a.install:
            run([sys.executable, "-m", "pip", "install", "-U"] + missing)
            print("\ninstalled. Run setup again to continue.")
            return
        print(f"\nmissing python packages -> python {os.path.abspath(__file__)} setup --install")
    if not ok:
        sys.exit(1)

    # ---- this computer
    gpu, ram, score = has_cuda(), ram_gb(), cpu_score()
    print(f"\nThis computer: {'NVIDIA GPU' if gpu else 'no NVIDIA GPU (CPU mode)'}, RAM {ram:.0f} GB, "
          f"{os.cpu_count()} CPU threads, CPU speed score {score:.0f} (reference = {REF_SCORE:.0f})")
    rec = recommend_model(gpu, ram)
    cfg = load_config()
    print("\nSpeech-to-text model - time for a 1-hour video on THIS computer:")
    for i, (name, m) in enumerate(MODELS.items(), 1):
        mins = est_minutes(name, gpu, score)
        note = "  <- recommended" if name == rec else ""
        if not gpu and m["ram"] > ram * 0.6:
            note = "  (not enough RAM)"
        elif not gpu and name == "large-v3":
            note = note or "  (slow on CPU)"
        print(f"  {i}) {name:15s} {m['label']:9s} {m['quality']:22s} ~{mins:4.0f} min   RAM {m['ram']} GB{note}")
    rvm_fps = REF_RVM_FPS * score / REF_SCORE
    print(f"\nCaptions behind the speaker (person cut-out): ~{45 * 30 / rvm_fps / 60:.1f} min per 45 s clip")
    if cfg.get("model"):
        print(f"Saved choice: {cfg['model']}  (change: clipper.py config --model NAME)")
    else:
        cfg["model"] = rec; save_config(cfg)
        print(f"Saved the recommended model: {rec}  (change: clipper.py config --model NAME)")
    if a.test:
        print("\nTest render (synthetic video, no download) ...")
        selftest()
    print("\nSetup done. Paste a video link and say 'clip this'.")

def cmd_config(a):
    c = load_config()
    if a.model:
        c["model"] = a.model
    if a.source_height:
        c["source_height"] = a.source_height
    if a.model or a.source_height:
        save_config(c)
    print(json.dumps(c, indent=1))

def selftest():
    import tempfile
    d = tempfile.mkdtemp(prefix="clipreels_test_")
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30:duration=6",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-shortest", "-c:v", "libx264",
         "-pix_fmt", "yuv420p", "-c:a", "aac", os.path.join(d, "source.mp4")])
    words, t = [], 0.3
    for w in "this is a quick caption test for the clip reels skill it works".split():
        words.append({"word": w, "start": round(t, 2), "end": round(t + 0.35, 2)}); t += 0.42
    json.dump({"language": "en", "words": words}, open(os.path.join(d, "transcript.json"), "w"))
    json.dump([{"title": "Test", "start": 0, "end": 6}], open(os.path.join(d, "clips.json"), "w"))
    files = render_all(d, "dawgs")
    try:
        import onnxruntime  # noqa
        files += render_all(d, "poster", layer="behind")
    except ImportError:
        pass
    for f in files:
        print("  test clip:", f)

# --------------------------------------------------------------------------- fetch

def audio_selector():
    # original-language track first (videos with dubbed audio list many tracks)
    return "ba[format_note*=original]/ba[language!*=-]/ba/b"

def cmd_fetch(a):
    COOKIES.update(browser=a.cookies_from_browser, file=a.cookies)
    cfg = load_config()
    model = a.model or cfg.get("model") or recommend_model(has_cuda(), ram_gb())
    wd = os.path.abspath(a.workdir); os.makedirs(wd, exist_ok=True)
    t0 = time.time()
    meta_f = os.path.join(wd, "meta.json")
    if not os.path.exists(meta_f):
        info = json.loads(subprocess.run(ytdlp_cmd() + ["--no-playlist", "-J", a.url], capture_output=True,
                                         text=True, encoding="utf-8", check=True).stdout)
        json.dump({"url": a.url, "title": info.get("title"), "channel": info.get("channel"),
                   "duration": info.get("duration"), "width": info.get("width"), "height": info.get("height"),
                   "language": info.get("language")},
                  open(meta_f, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    meta = json.load(open(meta_f, encoding="utf-8"))
    log(f"  {meta['title']}  ({(meta.get('duration') or 0) / 60:.0f} min)")
    wav = os.path.join(wd, "audio.wav")
    if not os.path.exists(wav):
        if a.full_video:
            src = os.path.join(wd, "source.mp4")
            h = cfg["source_height"]
            run(ytdlp_cmd() + ["-f", f"bv*[height<={h}]+ba[format_note*=original]/bv*[height<={h}]+ba/b",
                               "--merge-output-format", "mp4", "--no-playlist", "-o", src, a.url])
            run(["ffmpeg", "-y", "-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", "16000", wav])
        else:   # audio only: small download; video is fetched later, only for the chosen clips
            raw = os.path.join(wd, "audio_src.%(ext)s")
            run(ytdlp_cmd() + ["-f", audio_selector(), "--no-playlist", "-o", raw, a.url])
            got = glob.glob(os.path.join(wd, "audio_src.*"))[0]
            run(["ffmpeg", "-y", "-v", "error", "-i", got, "-vn", "-ac", "1", "-ar", "16000", wav])
            os.remove(got)
    log(f"  download done in {time.time() - t0:.0f}s")
    t1 = time.time()
    transcribe(wav, os.path.join(wd, "transcript.json"), a.language, model)
    log(f"  transcript done in {(time.time() - t1) / 60:.1f} min (model {model})")
    write_readable(wd)
    print(f"\nready: {wd}\n  read transcript_readable.txt, write clips.json, then run render")

def load_whisper(model_name):
    for d in glob.glob(os.path.join(sys.prefix, "Lib", "site-packages", "nvidia", "*", "bin")):
        try:
            os.add_dll_directory(d)
        except Exception:
            pass
        os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]
    from faster_whisper import WhisperModel
    if has_cuda():
        try:
            return WhisperModel(model_name, device="cuda", compute_type="float16"), "GPU"
        except Exception as e:
            log(f"  GPU not usable ({str(e)[:80]}), using CPU")
    return WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4), "CPU"

def transcribe(wav, out, language, model_name):
    if os.path.exists(out):
        log("  transcript exists, skipping"); return
    m, dev = load_whisper(model_name)
    log(f"  transcribing with {model_name} on {dev} ...")
    try:
        segs, info = m.transcribe(wav, language=language, word_timestamps=True, vad_filter=True)
        segs = list(segs)
    except Exception as e:
        if dev != "GPU":
            raise
        log(f"  GPU failed mid-run ({str(e)[:80]}), retrying on CPU")
        from faster_whisper import WhisperModel
        m = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
        segs, info = m.transcribe(wav, language=language, word_timestamps=True, vad_filter=True)
        segs = list(segs)
    words, sentences = [], []
    for s in segs:
        sentences.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()})
        for w in (s.words or []):
            t = w.word.strip()
            if t:
                words.append({"word": t, "start": round(w.start, 2), "end": round(w.end, 2)})
    json.dump({"language": info.language, "model": model_name, "segments": sentences, "words": words},
              open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=0)

def write_readable(wd):
    t = json.load(open(os.path.join(wd, "transcript.json"), encoding="utf-8"))
    with open(os.path.join(wd, "transcript_readable.txt"), "w", encoding="utf-8") as f:
        for s in t.get("segments", []):
            f.write(f"[{s['start']:8.2f} - {s['end']:8.2f}] {s['text']}\n")

# --------------------------------------------------------------------------- clip source video

def read_pcm(path, start=None, dur=None, rate=8000):
    import numpy as np
    cmd = ["ffmpeg", "-v", "error"]
    if start is not None:
        cmd += ["-ss", f"{max(0, start):.3f}"]
    if dur is not None:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-i", path, "-vn", "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, np.float32)

def find_offset(seg_file, wav, guess, rate=8000):
    """Where (seconds, in the full audio) the downloaded section really starts: audio cross-correlation."""
    import numpy as np
    x = read_pcm(seg_file, 0, 12, rate)
    w0 = max(0.0, guess - 15)
    y = read_pcm(wav, w0, 45, rate)
    if len(x) < rate or len(y) < len(x):
        return guess
    x = x - x.mean(); y = y - y.mean()
    n = 1 << int(np.ceil(np.log2(len(x) + len(y))))
    c = np.fft.irfft(np.fft.rfft(y, n) * np.conj(np.fft.rfft(x, n)), n)[: len(y) - len(x)]
    return w0 + int(np.argmax(c)) / rate

def clip_source(wd, n, s, e, height):
    """Return (file, offset): a local video covering [s, e] and the absolute time of its first frame."""
    full = os.path.join(wd, "source.mp4")
    if os.path.exists(full):
        return full, 0.0
    meta = json.load(open(os.path.join(wd, "meta.json"), encoding="utf-8"))
    work = os.path.join(wd, "out", "_work"); os.makedirs(work, exist_ok=True)
    seg = os.path.join(work, f"src{n:02d}_{s:.0f}_{e:.0f}_{height}p.mkv")
    off_f = seg + ".offset"
    if not os.path.exists(seg):
        a, b = max(0, s - 3), e + 3
        run(ytdlp_cmd() + ["-f", f"bv*[height<={height}]+ba[format_note*=original]/bv*[height<={height}]+ba/b",
                           "--download-sections", f"*{a:.2f}-{b:.2f}", "--merge-output-format", "mkv",
                           "--no-playlist", "-o", seg, meta["url"]])
        if os.path.exists(off_f):
            os.remove(off_f)
    if not os.path.exists(off_f):
        off = find_offset(seg, os.path.join(wd, "audio.wav"), max(0, s - 3))
        open(off_f, "w").write(f"{off:.3f}")
    return seg, float(open(off_f).read())

# --------------------------------------------------------------------------- person cut-out (RVM)

RVM_URL = "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx"

def rvm_model():
    os.makedirs(CACHE, exist_ok=True)
    f = os.path.join(CACHE, "rvm_mobilenetv3_fp32.onnx")
    if not os.path.exists(f) or os.path.getsize(f) < 14_000_000:
        import urllib.request
        log("  downloading person cut-out model (15 MB, once) ...")
        urllib.request.urlretrieve(RVM_URL, f + ".part"); os.replace(f + ".part", f)
    return f

def make_alpha(video, out):
    """Robust Video Matting: soft alpha (hair-level edges), temporally stable. White = person."""
    import numpy as np
    import onnxruntime as ort
    W, H, _, fps = probe(video)
    so = ort.SessionOptions(); so.intra_op_num_threads = os.cpu_count() or 4
    sess = ort.InferenceSession(rvm_model(), so, providers=["CPUExecutionProvider"])
    ds = np.array([min(1.0, 512 / max(W, H))], np.float32)
    rec = [np.zeros([1, 1, 1, 1], np.float32)] * 4
    rd = subprocess.Popen(["ffmpeg", "-v", "error", "-i", video, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                          stdout=subprocess.PIPE)
    wr = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}",
                           "-r", fps, "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "10",
                           "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
    size, n, t = W * H * 3, 0, time.time()

    def step(x):
        nonlocal rec
        _, pha, *rec = sess.run(None, {"src": x, "r1i": rec[0], "r2i": rec[1], "r3i": rec[2], "r4i": rec[3],
                                       "downsample_ratio": ds})
        return pha

    while True:
        b = rd.stdout.read(size)
        if len(b) < size:
            break
        x = np.frombuffer(b, np.uint8).reshape(H, W, 3).transpose(2, 0, 1)[None].astype(np.float32) / 255
        if n == 0:
            for _ in range(6):   # warm up the recurrent state so the first frames are clean
                step(x)
        pha = step(x)
        wr.stdin.write((pha[0, 0] * 255).clip(0, 255).astype(np.uint8).tobytes())
        n += 1
        if n % 150 == 0:
            log(f"    cut-out {n} frames, {n / (time.time() - t):.1f} fps")
    wr.stdin.close(); wr.wait(); rd.wait()

def person_stats(alpha_video, fps=6):
    """Per sampled frame: (time, head-top fraction or None, person coverage fraction)."""
    import numpy as np
    w, h = 108, 192
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", alpha_video, "-vf", f"fps={fps},scale={w}:{h}",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, h, w)
    out = []
    for i, f in enumerate(fr):
        m = f > 128
        rows = np.where(m.mean(axis=1) > 0.06)[0]
        out.append((i / fps, rows[0] / h if len(rows) else None, float(m.mean())))
    return out

def head_top(alpha_video):
    tops = [t for _, t, _ in person_stats(alpha_video, 3) if t is not None]
    return sorted(tops)[len(tops) // 2] if tops else None

def placer(stats, min_cover=0.10):
    """place(a, b): put a phrase behind the person only while they are big in frame (talking head),
    in front during wide shots, and report where the head top is."""
    def place(a, b):
        sel = [(t, c) for (tt, t, c) in stats if a - 0.1 <= tt <= b + 0.1]
        if not sel:
            return {"front": True, "top": None}
        covs = sorted(c for _, c in sel)
        tops = sorted(t for t, _ in sel if t is not None)
        cov = covs[0]                                   # the person must stay big for the WHOLE phrase
        top = tops[len(tops) // 2] if tops else None
        steady = bool(tops) and (tops[-1] - tops[0]) < 0.18   # no cut / big jump inside the phrase
        return {"front": cov < min_cover or top is None or not steady, "top": top, "cover": cov}
    return place

def behind_y(requested, top, size):
    """Caption centre for 'behind' mode: the lower part of the words tucks behind the head, the rest shows."""
    if top is None:
        return requested
    tuck = top + 0.30 * size / OUT_H           # centre slightly below the head top
    y = tuck if requested is None else min(requested, tuck)
    return max(0.10, y)

# --------------------------------------------------------------------------- render

POSITIONS = {"top": 0.22, "upper": 0.38, "middle": 0.52, "lower": 0.66, "bottom": 0.80}

def pos_y(p, default):
    if p in (None, "", "auto"):
        return default
    if isinstance(p, (int, float)) or re.fullmatch(r"[0-9.]+", str(p)):
        return max(0.08, min(0.92, float(p)))
    return POSITIONS[p]

FINAL = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-profile:v", "high"]
AUDIO = ["-c:a", "aac", "-b:a", "192k", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-movflags", "+faststart"]

def fpath(p):
    """Path inside an ffmpeg filter argument (escape the Windows drive colon)."""
    return p.replace("\\", "/").replace(":", "\\:")

FONTS_OPT = f":fontsdir='{fpath(os.path.join(SKILL_DIR, 'fonts'))}'"

def render_all(wd, style, only_first_seconds=None, font=None, framing=None, position=None, layer=None,
               height=None):
    import premium
    wd = os.path.abspath(wd)
    height = height or load_config()["source_height"]
    words_all = json.load(open(os.path.join(wd, "transcript.json"), encoding="utf-8"))["words"]
    clips = json.load(open(os.path.join(wd, "clips.json"), encoding="utf-8"))
    out = os.path.join(wd, "out"); work = os.path.join(out, "_work"); os.makedirs(work, exist_ok=True)
    done = []
    for n, c in enumerate(clips, 1):
        if only_first_seconds and n > 1:
            break
        t0 = time.time()
        s, e = float(c["start"]), float(c["end"])
        if only_first_seconds:
            e = min(e, s + only_first_seconds)
        stname = c.get("style", style)
        st = dict(STYLES[stname])
        lay = c.get("layer", layer or "front")
        want = c.get("position", position)
        st["y"] = pos_y(want, st["y"])
        ws = [{"word": w["word"], "start": round(w["start"] - s, 2), "end": round(w["end"] - s, 2)}
              for w in words_all if w["start"] >= s - 0.05 and w["end"] <= e + 0.05]
        src, off = clip_source(wd, n, s, e, height)
        sw, sh, _, _ = probe(src)
        mode = c.get("framing", framing or ("blur" if sw / sh < 1.2 else "crop"))
        cx = float(c.get("center_x", 0.5))
        vf = crop_filter(sw, sh, OUT_W, OUT_H, mode, cx)
        cut = ["-ss", f"{s - off:.3f}", "-t", f"{e - s:.3f}", "-i", src]
        slug = re.sub(r"[^A-Za-z0-9]+", "_", c.get("title", f"clip{n}"))[:40].strip("_") or f"clip{n}"
        tag = stname + ("_behind" if lay == "behind" else "")
        dst = os.path.join(out, f"{n:02d}_{slug}_{tag}{'_preview' if only_first_seconds else ''}.mp4")
        ass_b = os.path.join(work, f"clip{n:02d}_{stname}_under.ass")
        ass_f = os.path.join(work, f"clip{n:02d}_{stname}_over.ass")

        def write(place=None):
            if st.get("premium"):
                under, over = premium.build(ws, st, OUT_W, OUT_H, place)
            else:
                under, over = build_ass(ws, st, OUT_W, OUT_H, font), None
            open(ass_b, "w", encoding="utf-8").write(under)
            if over is not None:
                open(ass_f, "w", encoding="utf-8").write(over)
            return over is not None

        if lay != "behind":
            has_over = write()
            chain = f"[0:v]{vf},ass='{fpath(ass_b)}'{FONTS_OPT}"
            if has_over:
                chain += f",ass='{fpath(ass_f)}'{FONTS_OPT}"
            run(["ffmpeg", "-y", "-v", "error"] + cut + ["-filter_complex", chain + "[v]",
                 "-map", "[v]", "-map", "0:a?"] + FINAL + AUDIO + [dst])
        else:   # captions under the cut-out person (and, for premium styles, over it in wide shots)
            key = f"{s:.2f}_{e:.2f}_{height}_{mode}_{cx:.2f}"
            base = os.path.join(work, f"clip{n:02d}_base_{key}.mkv")
            alpha = os.path.join(work, f"clip{n:02d}_alpha_{key}.mp4")
            if not (os.path.exists(base) and os.path.exists(alpha)):   # cut-out is cached across styles
                run(["ffmpeg", "-y", "-v", "error"] + cut + ["-filter_complex", f"[0:v]{vf}[v]", "-map", "[v]",
                     "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "10", "-pix_fmt", "yuv420p",
                     "-c:a", "flac", base])
                make_alpha(base, alpha + ".tmp.mp4"); os.replace(alpha + ".tmp.mp4", alpha)
            else:
                log("    reusing cached cut-out")
            if st.get("premium"):
                has_over = write(placer(person_stats(alpha)))
            else:
                top = head_top(alpha)
                req = None if want in (None, "", "auto") else st["y"]
                st["y"] = behind_y(req, top, st["size"])
                log(f"    head top at {top if top is None else round(top, 2)} -> captions at {st['y']:.2f}")
                has_over = write()
            over = f",ass='{fpath(ass_f)}'{FONTS_OPT}" if has_over else ""
            run(["ffmpeg", "-y", "-v", "error", "-i", base, "-i", alpha, "-filter_complex",
                 f"[0:v]split[a][b];[a]ass='{fpath(ass_b)}'{FONTS_OPT}[cap];[1:v]format=gray[m];[b][m]alphamerge[p];"
                 f"[cap][p]overlay=0:0:format=auto,format=yuv420p{over}[v]",
                 "-map", "[v]", "-map", "0:a?"] + FINAL + AUDIO + [dst])
        done.append(dst)
        log(f"  -> {dst}  ({time.time() - t0:.0f}s)")
    return done

def cmd_render(a, preview=False):
    COOKIES.update(browser=getattr(a, "cookies_from_browser", None), file=getattr(a, "cookies", None))
    files = render_all(a.workdir, a.style, only_first_seconds=6 if preview else None, font=a.font,
                       framing=a.framing, position=a.position, layer=a.layer, height=a.source_height)
    for f in files:
        print(f)

def cmd_styles(a):
    for k, v in STYLES.items():
        print(f"{k:11s} {v['desc']}")
    print("\npositions: " + ", ".join(POSITIONS) + "  (or a number 0-1)   layer: front | behind")

# --------------------------------------------------------------------------- main

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("setup", help="check this computer and pick the speech model")
    s.add_argument("--install", action="store_true", help="pip install missing python packages")
    s.add_argument("--test", action="store_true", help="render test clips (no download)")
    s.set_defaults(f=cmd_setup)
    s = sp.add_parser("config", help="show / change saved settings")
    s.add_argument("--model", choices=list(MODELS))
    s.add_argument("--source-height", type=int, choices=[720, 1080, 1440, 2160])
    s.set_defaults(f=cmd_config)
    s = sp.add_parser("fetch", help="download audio + transcribe")
    s.add_argument("url"); s.add_argument("workdir")
    s.add_argument("--language", default=None, help="e.g. en, hi; default auto-detect")
    s.add_argument("--model", default=None, choices=list(MODELS), help="override the saved model for this video")
    s.add_argument("--full-video", action="store_true", help="also download the whole video now (default: only clips later)")
    s.add_argument("--cookies-from-browser", default=None, help="if YouTube asks to sign in: firefox | edge | chrome")
    s.add_argument("--cookies", default=None, help="or a cookies.txt file")
    s.set_defaults(f=cmd_fetch)
    for name in ("render", "preview"):
        s = sp.add_parser(name, help="make the clips" if name == "render" else "6 s test of clip 1")
        s.add_argument("workdir")
        s.add_argument("--style", default="bold_pop", choices=list(STYLES))
        s.add_argument("--position", default=None, help="top | upper | middle | lower | bottom | 0-1")
        s.add_argument("--layer", default=None, choices=["front", "behind"], help="behind = text behind the speaker")
        s.add_argument("--font", default=None, help="e.g. 'Nirmala UI' for Hindi script")
        s.add_argument("--framing", default=None, choices=["crop", "blur"])
        s.add_argument("--source-height", type=int, default=None, choices=[720, 1080, 1440, 2160])
        s.add_argument("--cookies-from-browser", default=None); s.add_argument("--cookies", default=None)
        s.set_defaults(f=(lambda a, pv=(name == "preview"): cmd_render(a, pv)))
    sp.add_parser("styles", help="list caption styles").set_defaults(f=cmd_styles)
    a = p.parse_args(); a.f(a)

if __name__ == "__main__":
    main()
