"""Caption styles (ASS subtitles) and 9:16 framing for clip-reels."""
import re  # noqa: F401

# --------------------------------------------------------------------------- caption styles (ASS)
# colours in ASS are &HAABBGGRR
STYLES = {
    "stair": dict(desc="PREMIUM staircase stack: small white words zig-zag down, one big lime hero pops in",
        premium="stair", size=200, y=0.62),
    "dawgs": dict(desc="PREMIUM lyric lockup: words drop in with 3D turns, giant hero flips up, every phrase on its own angle",
        premium="dawgs", size=300, y=0.60),
    "poster": dict(desc="PREMIUM giant condensed hero word (half the frame) + small caption row; best behind the speaker",
        premium="poster", size=500, y=0.45),
    "bold_pop": dict(desc="Big white UPPERCASE, active word yellow + pops in (Hormozi-like)",
        font="Arial Black", size=88, primary="&H00FFFFFF", hi="&H0000E5FF", outline=6, shadow=2,
        upper=True, group=3, pop=True, box=False, y=0.70),
    "karaoke": dict(desc="Full line visible, words fill green as spoken",
        font="Arial", size=72, primary="&H00FFFFFF", hi="&H0055FF55", outline=5, shadow=1,
        upper=False, group=5, pop=False, box=False, y=0.72, karaoke=True),
    "boxed": dict(desc="Active word sits in a coloured box (TikTok highlight)",
        font="Arial Black", size=80, primary="&H00FFFFFF", hi="&H00FFFFFF", boxcol="&H00F03C8C",
        outline=0, shadow=0, upper=True, group=3, pop=False, box=True, y=0.70),
    "one_word": dict(desc="One huge word at a time, centre screen, punchy",
        font="Impact", size=140, primary="&H00FFFFFF", hi="&H0000D7FF", outline=8, shadow=3,
        upper=True, group=1, pop=True, box=False, y=0.55),
    "kinetic": dict(desc="Kinetic type: words fly up one by one, stack in lines, long words big + coloured",
        font="Arial Black", size=96, primary="&H00FFFFFF", hi="&H0000C8FF", outline=6, shadow=3,
        upper=True, group=4, pop=True, box=False, y=0.60, kinetic=True),
    "typewriter": dict(desc="Words appear one after another and build up the line, clean white",
        font="Arial", size=70, primary="&H00FFFFFF", hi="&H00FFFFFF", outline=4, shadow=2,
        upper=False, group=6, pop=False, box=False, y=0.74, typewriter=True),
    "minimal": dict(desc="Clean sentence-case subtitle, small, no highlight",
        font="Arial", size=58, primary="&H00FFFFFF", hi="&H00FFFFFF", outline=3, shadow=0,
        upper=False, group=6, pop=False, box=False, y=0.80, back=True),
    "neon": dict(desc="Glowing cyan words, active word pink glow",
        font="Arial Black", size=84, primary="&H00FFFF66", hi="&H00B469FF", outline=4, shadow=0,
        outcol="&H00FF8800", upper=True, group=3, pop=True, box=False, y=0.68, blur=3),
    "comic": dict(desc="Yellow bubble font, thick black outline, slight tilt",
        font="Comic Sans MS", size=86, primary="&H0000F0FF", hi="&H00FFFFFF", outline=7, shadow=4,
        upper=True, group=2, pop=True, box=False, y=0.66, tilt=-4),
}

def ass_time(t):
    t = max(0, t)
    h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"

def esc(s):
    return s.replace("\\", "").replace("{", "(").replace("}", ")")

def build_ass(words, st, W, H, font_override=None):
    font = font_override or st["font"]
    outcol = st.get("outcol", "&H00000000")
    back = 3 if st.get("back") else 1  # 3 = opaque box
    backcol = "&H80000000" if st.get("back") else "&H64000000"
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{st['size']},{st['primary']},{st['hi']},{outcol},{backcol},-1,0,0,0,100,100,0,{st.get('tilt',0)},{back},{st['outline']},{st['shadow']},5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    x, y = W // 2, int(H * st["y"])
    pos = f"\\pos({x},{y})" + (f"\\blur{st['blur']}" if st.get("blur") else "")
    ev = []
    g = st["group"]
    groups = [words[i:i + g] for i in range(0, len(words), g)]
    for gi, grp in enumerate(groups):
        gend = groups[gi + 1][0]["start"] if gi + 1 < len(groups) else grp[-1]["end"] + 0.4
        gend = min(gend, grp[-1]["end"] + 0.6)
        txt = [esc(w["word"].upper().rstrip(",.;:") if st["upper"] else w["word"]) for w in grp]
        if st.get("kinetic"):
            ev += kinetic_events(grp, txt, gend, st, W, H)
            continue
        if st.get("typewriter"):
            for i, w in enumerate(grp):
                e = grp[i + 1]["start"] if i + 1 < len(grp) else gend
                ev.append(f"Dialogue: 0,{ass_time(w['start'])},{ass_time(e)},Cap,,0,0,0,,{{{pos}}}" + " ".join(txt[:i + 1]))
            continue
        if st.get("karaoke"):
            # karaoke: one event, \kf fill
            parts = []
            for i, w in enumerate(grp):
                nxt = grp[i + 1]["start"] if i + 1 < len(grp) else w["end"]
                cs = max(1, int(round((nxt - w["start"]) * 100)))
                parts.append(f"{{\\kf{cs}}}{txt[i]}")
            # karaoke fills Secondary->Primary, so swap: show base white, fill colour = hi
            line = f"{{{pos}\\1c{st['hi']}\\2c{st['primary']}}}" + " ".join(parts)
            ev.append(f"Dialogue: 0,{ass_time(grp[0]['start'])},{ass_time(gend)},Cap,,0,0,0,,{line}")
            continue
        if st["hi"] == st["primary"] and not st["box"]:
            ev.append(f"Dialogue: 0,{ass_time(grp[0]['start'])},{ass_time(gend)},Cap,,0,0,0,,{{{pos}}}{' '.join(txt)}")
            continue
        for i, w in enumerate(grp):
            s = w["start"]
            e = grp[i + 1]["start"] if i + 1 < len(grp) else gend
            pieces = []
            for j, t in enumerate(txt):
                if j == i:
                    if st["box"]:
                        pieces.append(f"{{\\3c{st['boxcol']}\\bord14\\1c{st['hi']}}}{t}{{\\r}}")
                    else:
                        pop = "\\fscx118\\fscy118\\t(0,90,\\fscx100\\fscy100)" if st["pop"] else ""
                        pieces.append(f"{{\\1c{st['hi']}{pop}}}{t}{{\\r}}")
                else:
                    pieces.append(t)
            ev.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Cap,,0,0,0,,{{{pos}}}" + " ".join(pieces))
    return hdr + "\n".join(ev) + "\n"

def kinetic_events(grp, txt, gend, st, W, H):
    """Each word is its own event at a laid-out spot; it rises + scales in at its start and stays."""
    base = st["size"]
    sizes = [int(base * 1.35) if len(t) >= 6 else base for t in txt]
    widths = [len(t) * sz * 0.62 + sz * 0.3 for t, sz in zip(txt, sizes)]
    maxw = W - 160
    rows, cur, curw = [], [], 0
    for i, wd in enumerate(widths):
        if cur and curw + wd > maxw:
            rows.append(cur); cur, curw = [], 0
        cur.append(i); curw += wd
    rows.append(cur)
    lh = base * 1.25
    y0 = H * st["y"] - (len(rows) - 1) * lh / 2
    ev = []
    for r, row in enumerate(rows):
        roww = sum(widths[i] for i in row)
        x = (W - roww) / 2
        y = int(y0 + r * lh)
        for i in row:
            cx = int(x + widths[i] / 2); x += widths[i]
            w = grp[i]
            big = sizes[i] > base
            col = f"\\1c{st['hi']}" if big else ""
            ang = (-6, 0, 5, -3)[i % 4] if big else 0
            tag = (f"{{\\an5\\move({cx},{y + 90},{cx},{y},0,140)\\fs{sizes[i]}{col}\\frz{ang}"
                   f"\\fscx40\\fscy40\\alpha&HFF&\\t(0,140,\\fscx112\\fscy112\\alpha&H00&)"
                   f"\\t(140,220,\\fscx100\\fscy100)}}")
            ev.append(f"Dialogue: 1,{ass_time(w['start'])},{ass_time(gend)},Cap,,0,0,0,,{tag}{txt[i]}")
    return ev

# --------------------------------------------------------------------------- render

def crop_filter(sw, sh, W, H, mode, cx):
    if mode == "blur":  # fit whole frame, blurred fill behind
        return (f"split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase:flags=bicubic,crop={W}:{H},boxblur=30:5[bg];"
                f"[b]scale={W}:-2:flags=lanczos[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2")
    cw = min(sw, int(sh * W / H) // 2 * 2)
    x = int(max(0, min(sw - cw, cx * sw - cw / 2)))
    return f"crop={cw}:{sh}:{x}:0,scale={W}:{H}:flags=lanczos"

