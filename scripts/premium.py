"""Premium kinetic caption styles for clip-reels (ASS / libass, rendered by ffmpeg).

stair   staircase zig-zag stack: small white connectors, one big lime hero per phrase that pops in
        (130->100 %, blur 10->0, overshoot) and turns lime after it lands; stack builds, then wipes.
dawgs   lyric-video lockup: rows almost touching, support words drop in from left/right with a 3D
        turn (rotY 35 -> 0), the hero flips up from flat (rotX 80 -> 0) at ~4x size filling the width,
        a bell tilt on the hero, and every phrase on its own angle (some heroes run vertically).
poster  one giant ultra-condensed hero word (about half the frame tall) that squashes in, with a small
        caption row; made for captions behind the speaker.

Text is measured with the real font files (fonts/ next to SKILL.md), so nothing runs off the frame.
Per-phrase placement: place(a, b) -> {"front": bool, "top": head-top fraction or None}.
"""
import os, re

FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts")
FONTS = {  # ASS family name -> file
    "Kanit ExtraBold": "Kanit-ExtraBold.ttf",
    "Anton": "Anton-Regular.ttf",
    "Six Caps": "SixCaps-Regular.ttf",
    "Poppins Black": "Poppins-Black.ttf",
    "Permanent Marker": "PermanentMarker-Regular.ttf",
}
_cache = {}

def _font(fam):
    if fam not in _cache:
        from fontTools.ttLib import TTFont
        from PIL import ImageFont
        path = os.path.join(FONT_DIR, FONTS[fam])
        t = TTFont(path)
        os2 = t["OS/2"]
        k = t["head"].unitsPerEm / (os2.usWinAscent + os2.usWinDescent)   # libass sizes by win metrics
        cap = getattr(os2, "sCapHeight", 0) or int(t["head"].unitsPerEm * 0.7)
        _cache[fam] = (path, k, cap / t["head"].unitsPerEm * k, ImageFont)
    return _cache[fam]

def text_w(fam, text, fs):
    path, k, _, IF = _font(fam)
    key = (fam, round(fs * k))
    f = _cache.get(key) or _cache.setdefault(key, IF.truetype(path, max(1, round(fs * k))))
    return f.getlength(text)

CAP = {"Anton": 0.505, "Kanit ExtraBold": 0.42, "Six Caps": 0.655, "Poppins Black": 0.415,
       "Permanent Marker": 0.525}   # cap height / ASS font size, measured from libass renders

def cap_h(fam, fs):
    return CAP.get(fam, _font(fam)[2]) * fs

def fit_fs(fam, text, max_w, max_fs):
    w = text_w(fam, text, 100)
    return max(20, min(max_fs, 100 * max_w / max(w, 1)))

# --------------------------------------------------------------------------- words -> phrases

STOP = set("""a an the and or but so of to in on at by for with from as is are was were be been am i
you he she it we they me him her us them my your his its our their this that these those there here
if then than just very really oh yeah okay ok um uh like do does did have has had will would can could
should gonna wanna got get not no yes all what who how when where why which you're i'm it's that's
we're they're he's she's don't can't won't didn't isn't aren't y'all let's there's what's gotta""".split())

def clean(w):
    return re.sub(r"[^\w'!?$%&-]", "", w)

def phrases(words, max_words=5, gap=0.32):
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        end = (nxt is None or nxt["start"] - w["end"] > gap or re.search(r"[.!?]$", w["word"])
               or len(cur) >= max_words or (re.search(r",$", w["word"]) and len(cur) >= 3))
        if end:
            out.append(cur); cur = []
    return [p for p in out if p]

def hero_of(ph):
    best, bi = -1, 0
    for i, w in enumerate(ph):
        t = clean(w["word"]).lower()
        s = len(t) + (6 if t and t not in STOP else 0) + (4 if re.search(r"\d", t) else 0) \
            + (3 if w["word"].endswith("!") else 0) + (w["end"] - w["start"]) * 2
        if s > best:
            best, bi = s, i
    return bi

# --------------------------------------------------------------------------- ASS helpers

WHITE, BLACK = "&H00FFFFFF", "&H00000000"
LIME, RED, CYAN, YELLOW = "&H0000FCCF", "&H000A00C8", "&H00D1A113", "&H0000E6FF"

def ts(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"

def ms(x):
    return int(round(x * 1000))

def dlg(layer, a, b, tags, text):
    return f"Dialogue: {layer},{ts(a)},{ts(b)},P,,0,0,0,,{{{tags}}}{text}"

def header(W, H):
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: P,Kanit ExtraBold,80,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

def esc(s):
    return s.replace("\\", "").replace("{", "(").replace("}", ")")

# --------------------------------------------------------------------------- placement

def block_y(place_info, req_y, block_h, H, hero_cap):
    """Centre of a text block. Behind mode: the bottom of the block tucks behind the head top."""
    top = place_info.get("top") if place_info else None
    if place_info and not place_info.get("front") and top is not None:
        y = top * H - block_h / 2 + 0.45 * hero_cap
    else:
        y = req_y * H
    return max(150 + block_h / 2, min(H - 330 - block_h / 2, y))   # keep clear of reel UI

# --------------------------------------------------------------------------- style: stair

def build_stair(words, st, W, H, place):
    out_b, out_f = [], []
    S_SMALL, S_NORM, HERO_MAX = st.get("small", 96), st.get("norm", 150), st.get("hero", 330)
    fam = "Kanit ExtraBold"
    hero_col = st.get("hero_color", LIME)
    zig = [0, 150, 55, 205, 20, 170]
    phs = phrases(words, max_words=6)
    for pi, ph in enumerate(phs):
        hi = hero_of(ph)
        items = []
        for i, w in enumerate(ph):
            raw = esc(w["word"])
            t = raw.upper().rstrip(",.") if i == hi else raw.lower().rstrip(",.")
            if i == hi:
                fs = fit_fs(fam, t, 900, HERO_MAX)
            else:
                fs = S_SMALL if clean(raw).lower() in STOP else S_NORM
            items.append(dict(w=w, t=t, fs=fs, hero=i == hi))
        # rows: hero alone; small words ride with the next word when it fits
        rows, cur = [], []
        for it in items:
            if it["hero"]:
                if cur: rows.append(cur); cur = []
                rows.append([it]); continue
            cur.append(it)
            width = sum(text_w(fam, x["t"] + " ", x["fs"]) for x in cur)
            if len(cur) == 2 or width > 760:
                rows.append(cur); cur = []
        if cur: rows.append(cur)
        heights = [max(cap_h(fam, x["fs"]) for x in r) for r in rows]
        # space below each row: room for descenders + the next row's ascenders, plus a little air
        gaps = [0.34 * h + 0.30 * (heights[i + 1] if i + 1 < len(heights) else 0) + 14 for i, h in enumerate(heights)]
        block_h = sum(heights) + sum(gaps[:-1])
        a, b = ph[0]["start"], ph[-1]["end"] + 0.35
        if pi + 1 < len(phs):
            b = min(b, phs[pi + 1][0]["start"] - 0.02)
        b = max(b, ph[-1]["end"] + 0.12)
        info = place(a, b) if place else {"front": True}
        cy = block_y(info, st["y"], block_h, H, max(heights))
        out = out_f if info.get("front", True) else out_b
        y = cy - block_h / 2
        side = pi % 2  # alternate the stack's anchor side per phrase
        for ri, (r, h) in enumerate(zip(rows, heights)):
            row_w = sum(text_w(fam, x["t"], x["fs"]) for x in r) + 22 * (len(r) - 1)
            x0 = 70 + zig[ri % len(zig)] if side == 0 else W - 70 - row_w - zig[ri % len(zig)]
            x0 = max(50, min(W - 50 - row_w, x0))
            base = y + h          # baseline of this row
            x = x0
            for it in r:
                wdt = text_w(fam, it["t"], it["fs"])
                s0 = max(a, it["w"]["start"] + 0.07)     # ~2 frames after the spoken onset
                col = WHITE
                pos = f"\\an1\\pos({x:.0f},{base:.0f})\\fn{fam}\\fs{it['fs']:.0f}"
                pop = (f"\\fscx130\\fscy130\\blur10\\alpha&HFF&\\t(0,100,\\fscx96\\fscy96\\blur0\\alpha&H00&)"
                       f"\\t(100,150,\\fscx100\\fscy100)")
                recol = f"\\t(130,240,\\1c{hero_col})" if it["hero"] else ""
                fade = f"\\fad(0,90)"
                ital = "\\i1" if (not it["hero"] and ri % 2) else ""
                shadow(out, s0, b, f"{pos}{ital}\\1c{col}{pop}{recol}{fade}",
                       f"{pos}{ital}\\1c{BLACK}\\alpha&HFF&\\blur9\\t(0,100,\\alpha&H70&){fade}", it["t"], x, base)
                x += wdt + 22
            y += h + gaps[ri]
    return out_b, out_f

def shadow(out, a, b, tags_text, tags_shadow, text, x, base, dy=7):
    tags_shadow = tags_shadow.replace(f"\\pos({x:.0f},{base:.0f})", f"\\pos({x:.0f},{base + dy:.0f})")
    out.append(dlg(0, a, b, tags_shadow, text))
    out.append(dlg(1, a, b, tags_text, text))

# --------------------------------------------------------------------------- style: dawgs

ANGLES = [-6, 5, -3, 7, 0, -8, 4]

def build_dawgs(words, st, W, H, place):
    import math
    out_b, out_f = [], []
    SUP, SFAM, HFAM = st.get("support", 124), "Kanit ExtraBold", "Anton"
    hero_col = st.get("hero_color", WHITE)
    phs = phrases(words, max_words=4)
    for pi, ph in enumerate(phs):
        hi = hero_of(ph)
        ht = esc(clean(ph[hi]["word"]).upper()) or esc(ph[hi]["word"].upper())
        vertical = (pi % 4 == 3 and len(ht) >= 4)
        ang = 90 if vertical else ANGLES[pi % len(ANGLES)]
        sup_words = [(i, esc(w["word"].upper().rstrip(",."))) for i, w in enumerate(ph) if i != hi]
        if vertical:
            hfs = fit_fs(HFAM, ht, 1150, 520)
        else:
            hfs = fit_fs(HFAM, ht, 940, 4.2 * SUP)
        hcap = cap_h(HFAM, hfs)
        # rows: words before the hero above it, after the hero below it (2 per row max)
        before = [x for x in sup_words if x[0] < hi]
        after = [x for x in sup_words if x[0] > hi]
        def pack(lst):
            rows, cur = [], []
            for x in lst:
                cur.append(x)
                if len(cur) == 2 or text_w(SFAM, " ".join(t for _, t in cur), SUP) > 760:
                    rows.append(cur); cur = []
            if cur: rows.append(cur)
            return rows
        rb, ra = pack(before), pack(after)
        scap = cap_h(SFAM, SUP)
        gap = 0.22 * scap
        a, b = ph[0]["start"] - 0.03, ph[-1]["end"] + 0.4
        if pi + 1 < len(phs):
            b = min(b, phs[pi + 1][0]["start"] - 0.02)
        b = max(b, ph[-1]["end"] + 0.12)
        info = place(a, b) if place else {"front": True}
        out = out_f if info.get("front", True) else out_b
        # local layout (unrotated), centre (0,0); items: (x_center, baseline, text, fam, fs, word, kind)
        items = []
        if vertical:
            # hero runs up the left edge; support rows stack in the right column
            col_h = len(rb + ra) * (scap + gap)
            hx = -W / 2 + 60 + hcap / 2
            colx = (60 + hcap + W) / 2 - W / 2            # centre of the right column
            y = -col_h / 2
            for r in rb + ra:
                y += scap
                for j, (i, t) in enumerate(r):
                    rw = text_w(SFAM, " ".join(tt for _, tt in r), SUP)
                    xs = colx - rw / 2 + text_w(SFAM, " ".join(tt for _, tt in r[:j]) + (" " if j else ""), SUP)
                    items.append((xs + text_w(SFAM, t, SUP) / 2, y, t, SFAM, SUP, ph[i], "sup"))
                y += gap
            cx, cy0 = 0, block_y(info, st["y"], max(col_h, 900), H, hcap * 0) - H / 2
            hero_item = (hx, 0, ht, HFAM, hfs, ph[hi], "hero_v")
        else:
            total = len(rb) * (scap + gap) + hcap + len(ra) * (scap + gap)
            y = -total / 2
            for r in rb:
                y += scap
                line = " ".join(t for _, t in r); rw = text_w(SFAM, line, SUP)
                for j, (i, t) in enumerate(r):
                    pre = text_w(SFAM, " ".join(tt for _, tt in r[:j]) + (" " if j else ""), SUP)
                    items.append((-rw / 2 + pre + text_w(SFAM, t, SUP) / 2, y, t, SFAM, SUP, ph[i], "sup"))
                y += gap
            y += hcap
            hero_item = (0, y, ht, HFAM, hfs, ph[hi], "hero")
            y += gap
            for r in ra:
                y += scap
                line = " ".join(t for _, t in r); rw = text_w(SFAM, line, SUP)
                for j, (i, t) in enumerate(r):
                    pre = text_w(SFAM, " ".join(tt for _, tt in r[:j]) + (" " if j else ""), SUP)
                    items.append((-rw / 2 + pre + text_w(SFAM, t, SUP) / 2, y, t, SFAM, SUP, ph[i], "sup"))
                y += gap
            cy0 = block_y(info, st["y"], total, H, hcap) - H / 2
        items.append(hero_item)
        rad = math.radians(-ang if not vertical else 0)
        for k, (lx, ly, t, fam, fs, w, kind) in enumerate(items):
            # rotate the board (ASS \frz is counter-clockwise; screen y points down)
            if vertical:
                px, py = W / 2 + lx, H / 2 + cy0 + ly
                rot = 90 if kind == "hero_v" else 0
            else:
                rx = lx * math.cos(rad) - ly * math.sin(rad)
                ry = lx * math.sin(rad) + ly * math.cos(rad)
                px, py, rot = W / 2 + rx, H / 2 + cy0 + ry, ang
            s0 = max(a, w["start"] + 0.05)
            fade = "\\fad(0,100)"
            if kind == "hero_v":
                tag = (f"\\an5\\fn{fam}\\fs{fs:.0f}\\move({px - 160:.0f},{py:.0f},{px:.0f},{py:.0f},0,260)"
                       f"\\frz90\\fry-50\\blur8\\alpha&HFF&\\t(0,240,\\fry4\\blur0\\alpha&H00&)\\t(240,320,\\fry0)")
                out.append(dlg(0, s0, b, tag.replace("\\alpha&H00&", "\\alpha&H80&").replace("\\blur0", "\\blur12")
                               + f"\\1c{BLACK}" + fade, t))
                out.append(dlg(1, s0, b, tag + f"\\1c{hero_col}" + fade, t))
                continue
            if kind == "sup":
                d = -1 if k % 2 == 0 else 1
                dxp, dyp = d * 90 * math.cos(rad), d * 90 * math.sin(rad)
                tag = (f"\\an2\\fn{fam}\\fs{fs:.0f}\\move({px + dxp:.0f},{py + dyp:.0f},{px:.0f},{py:.0f},0,230)"
                       f"\\frz{rot}\\fry{-d * 35}\\blur8\\alpha&HFF&"
                       f"\\t(0,200,\\fry{d * 4}\\blur0\\alpha&H00&)\\t(200,260,\\fry0)")
                out.append(dlg(0, s0, b, tag.replace("\\blur8", "\\blur10").replace("\\alpha&H00&", "\\alpha&H80&")
                               + f"\\1c{BLACK}" + fade, t))
                out.append(dlg(1, s0, b, tag + f"\\1c{WHITE}" + fade, t))
            else:
                s0 = max(a, w["start"] - 0.02)
                drop = 150
                ox, oy = (-drop if kind == "hero_v" else drop * math.sin(math.radians(rot))), \
                         (0 if kind == "hero_v" else -drop * math.cos(math.radians(rot)))
                if kind == "hero_v":
                    ox, oy = -drop, 0
                tilt = rot + (4 if rot <= 0 else -4) if kind == "hero" else rot
                tag = (f"\\an2\\fn{fam}\\fs{fs:.0f}\\move({px + ox:.0f},{py + oy:.0f},{px:.0f},{py:.0f},0,260)"
                       f"\\frz{tilt}\\frx80\\blur6\\alpha&HFF&"
                       f"\\t(0,240,\\frx-6\\blur0\\alpha&H00&)\\t(240,330,\\frx0)\\t(260,760,\\frz{rot})")
                out.append(dlg(0, s0, b, tag.replace("\\alpha&H00&", "\\alpha&H80&").replace("\\blur0", "\\blur12")
                               + f"\\blur12\\1c{BLACK}" + fade, t))
                out.append(dlg(1, s0, b, tag + f"\\1c{hero_col}" + fade, t))
    return out_b, out_f

# --------------------------------------------------------------------------- style: poster

def build_poster(words, st, W, H, place):
    out_b, out_f = [], []
    PFAM, CFAM = "Six Caps", "Kanit ExtraBold"
    cols = [WHITE, LIME, WHITE, st.get("hero_color", LIME)]
    phs = phrases(words, max_words=5)
    for pi, ph in enumerate(phs):
        hi = hero_of(ph)
        ht = esc(clean(ph[hi]["word"]).upper()) or esc(ph[hi]["word"].upper())
        fs = min(fit_fs(PFAM, ht, 1000, 3000), 0.46 * H / max(cap_h(PFAM, 1), 1e-6))
        hcap = cap_h(PFAM, fs)
        a, b = ph[0]["start"] - 0.05, ph[-1]["end"] + 0.35
        if pi + 1 < len(phs):
            b = min(b, phs[pi + 1][0]["start"] - 0.02)
        b = max(b, ph[-1]["end"] + 0.12)
        info = place(a, b) if place else {"front": True}
        cy = block_y(info, st["y"], hcap + 140, H, hcap)
        out = out_b if (info and not info.get("front", True)) else out_f
        base = cy + hcap / 2 - 50
        s0 = max(a, ph[hi]["start"] - 0.10)          # poster lands just before its word
        tag = (f"\\an2\\pos({W / 2:.0f},{base:.0f})\\fn{PFAM}\\fs{fs:.0f}\\fscx80\\fscy250\\blur8\\alpha&HFF&"
               f"\\t(0,150,\\fscx102\\fscy94\\blur0\\alpha&H00&)\\t(150,220,\\fscx100\\fscy100)\\fad(0,110)")
        out.append(dlg(0, s0, b, tag + f"\\1c{cols[pi % len(cols)]}", ht))
        # small caption row with the whole phrase (always in front, readable)
        cap_line = [esc(w["word"].lower()) for w in ph]
        cfs = 70
        while text_w(CFAM, " ".join(cap_line), cfs) > 960 and cfs > 44:
            cfs -= 4
        lw = text_w(CFAM, " ".join(cap_line), cfs)
        x = W / 2 - lw / 2
        yb = base + cap_h(CFAM, cfs) + 40
        for j, w in enumerate(ph):
            t = cap_line[j]
            sw = max(a, w["start"] + 0.05)
            tg = (f"\\an1\\pos({x:.0f},{yb:.0f})\\fn{CFAM}\\fs{cfs}\\fscx125\\fscy125\\blur8\\alpha&HFF&"
                  f"\\t(0,100,\\fscx100\\fscy100\\blur0\\alpha&H00&)\\fad(0,90)")
            out_f.append(dlg(0, sw, b, tg.replace("\\alpha&H00&", "\\alpha&H70&").replace(f"pos({x:.0f},{yb:.0f})", f"pos({x:.0f},{yb + 5:.0f})") + f"\\1c{BLACK}\\blur9", t))
            out_f.append(dlg(1, sw, b, tg + f"\\1c{WHITE}", t))
            x += text_w(CFAM, t + " ", cfs)
    return out_b, out_f

BUILDERS = {"stair": build_stair, "dawgs": build_dawgs, "poster": build_poster}

def build(words, st, W, H, place=None):
    """Return (ass_behind, ass_front): text to draw under the cut-out person, and over everything."""
    b, f = BUILDERS[st["premium"]](words, st, W, H, place)
    hdr = header(W, H)
    return hdr + "\n".join(b) + "\n", hdr + "\n".join(f) + "\n"
