"""y2k_overlay.py — composite hand-built Y2K / 「990 사주아이」 PIXEL sprites onto a rendered MV cut.

Why this exists (PD 2026-12-12, 태풍이 MV)
------------------------------------------
The 태풍이 MV 「철조망 사이, 코끝으로 인사해」 tone is "도트(픽셀) 미감의 귀여운 활기" with the
reference feel of 「990 사주아이」(saju-kid.com). Analysed from the ACTUAL service assets
(reference_analysis_must_be_actual_media), that look = **pixel/dot cat emoticon sprites + hot-pink/
glitter kitsch + kaomoji/ASCII speech bubbles**. Its own sprites are tiny HAND-DRAWN pixel art, not
AI-generated — so we build the pixel layer here with PIL + the Galmuri pixel font (free, crisp, exactly
on-brand), the same family as the MV's existing dot title (make_pixel_card). fal/Seedance stays for the
occasional photoreal glam burst only (c06 gate-bloom, c13 climax) — the "둘 블렌드" PD picked.

Design (shares overlay_fx.py's discipline: aspect-preserved, face-clear, animates — a static stamp is dead):
  - Sprites are drawn on a SMALL grid then NEAREST-upscaled → crisp fat dots (true pixel look, no blur).
  - Transparent RGBA PNG (alpha), composited directly (no black-crush/lumakey — these are clean sprites).
  - Placement avoids the face: corners / around the subject. CU cuts (face fills frame) → corners only.
  - Motion = a short pre-rendered frame LOOP (pulse / twinkle / pop) kept pixel-crisp, or a gentle ffmpeg
    pop-in. Beat-synced via `at` (seconds into the cut).

Usage
-----
  # one sprite onto a cut, popping at t=0.6s, lower-left
  python -m scripts.y2k_overlay --base i2v/c04_nose_touch.mp4 --out c04_fx.mp4 \
      --sprite heart --at 0.6 --pos bl --size 180

  # list the sprite library
  python -m scripts.y2k_overlay --list

Cost: $0 (all PIL + ffmpeg). Reuse built sprite PNGs freely.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GALMURI = Path.home() / "Library/Fonts/Galmuri11.ttf"
SPRITE_CACHE = ROOT / "data/tmp/mv/y2k_sprites"

# 「990 사주아이」 palette (sampled from the service: hot pink, black, cream, soft pink, gold sparkle).
PINK = (255, 92, 158, 255)      # hot pink (captions/hearts)
PINK_SOFT = (255, 173, 205, 255)
CREAM = (250, 247, 242, 255)
BLACK = (24, 24, 24, 255)
GOLD = (255, 214, 120, 255)
WHITE = (255, 255, 255, 255)

# ── pixel bitmaps (1 = filled). Drawn small, NEAREST-upscaled for crisp dots. ──
HEART = [
    "..XX...XX..",
    ".XXXX.XXXX.",
    "XXXXXXXXXXX",
    "XXXXXXXXXXX",
    "XXXXXXXXXXX",
    ".XXXXXXXXX.",
    "..XXXXXXX..",
    "...XXXXX...",
    "....XXX....",
    ".....X.....",
]
# 4-point sparkle ✦
SPARK = [
    "....X....",
    "....X....",
    "...XXX...",
    "X.XXXXX.X",
    "XXXXXXXXX",
    "X.XXXXX.X",
    "...XXX...",
    "....X....",
    "....X....",
]
# small star (pixel ★)
STAR = [
    "....X....",
    "....X....",
    "...XXX...",
    ".XXXXXXX.",
    "XXXXXXXXX",
    "..XXXXX..",
    ".XXX.XXX.",
    ".XX...XX.",
    ".X.....X.",
]
# teardrop (ㅠ-ish longing drop for 태풍이 애탐)
DROP = [
    "....X....",
    "...XXX...",
    "...XXX...",
    "..XXXXX..",
    "..XXXXX..",
    ".XXXXXXX.",
    ".XXXXXXX.",
    "..XXXXX..",
    "...XXX...",
]
# pixel cat-face emoticon (사주아이 face sprite): 'o' = dark detail (ears/eyes), 'X' = fill.
CATFACE = [
    "o.......o",
    "oo.....oo",
    "oXXXXXXXo",
    "XXXXXXXXX",
    "XoXXXoXXX",
    "XXXXXXXXX",
    "XoXXXXXoX",
    "XXoXXXoXX",
    ".XXXXXXX.",
]
# music note ♪
NOTE = [
    ".....ooo",
    ".....oXo",
    "....ooXo",
    "..o.oXXo",
    ".ooooXo.",
    "oXXXoo..",
    "oXXXo...",
    ".ooo....",
]
# exclamation !!
EXCL = [
    "X..X",
    "X..X",
    "X..X",
    "X..X",
    "X..X",
    "....",
    "X..X",
    "X..X",
]
# ribbon bow (리본)
BOW = [
    "oo.....oo",
    "oXoo.ooXo",
    "oXXXoXXXo",
    "oXXXoXXXo",
    "oXoo.ooXo",
    "oo.....oo",
]
# tiny plus twinkle +
PLUS = [
    ".o.",
    "oXo",
    ".o.",
]
# crown (왕관) — 'o' = jewel/edge
CROWN = [
    "o..o..o",
    "oo.o.oo",
    "oXoXoXo",
    "XXXXXXX",
    "XXXXXXX",
    "XoXoXoX",
]
# flower (꽃) — 5 petals, dark center
FLOWER = [
    ".XX.XX.",
    "XXXXXXX",
    "XXoooXX",
    "XXoooXX",
    "XXoooXX",
    "XXXXXXX",
    ".XX.XX.",
]
# crescent moon (달)
MOON = [
    "..XXX..",
    ".XX....",
    "XX.....",
    "XX.....",
    "XX.....",
    ".XX....",
    "..XXX..",
]
# ribbon candy / lollipop swirl (별사탕 느낌)
CANDY = [
    ".oXXo.",
    "oXoXXo",
    "XXoXXX",
    "XXXoXX",
    "oXXoXo",
    ".oXXo.",
]
# ── Y2K pixel OBJECTS (PD ref: shutterstock "pixels y2k funny playful" — cassette/floppy/CD/rocket/
#    ghost/lightning/play, 1-bit black pixel). 'o' = dark detail, 'X' = fill. ──
CASSETTE = [
    "XXXXXXXXXXXX",
    "Xoooooooooo X".replace(" ", ""),
    "XXXXXXXXXXXX",
    "Xo.o....o.oX",
    "Xoo......ooX",
    "Xo.o....o.oX",
    "XXXXXXXXXXXX",
    "X.XXXXXXXX.X",
    "XX........XX",
]
FLOPPY = [
    "XXXXXXXXXX",
    "Xo.....XoX",
    "Xo.....XoX",
    "Xo.....XXX",
    "XXXXXXXXXX",
    "X.XXXXXX.X",
    "X.XoooX..X",
    "X.XoooX..X",
    "XXXXXXXXXX",
]
DISC = [
    "...XXXXX...",
    ".XXXXXXXXX.",
    "XXXXoooXXXX",
    "XXXo...oXXX",
    "XXoo...ooXX",
    "XXXo...oXXX",
    "XXXXoooXXXX",
    ".XXXXXXXXX.",
    "...XXXXX...",
]
ROCKET = [
    "...X...",
    "..XoX..",
    "..XoX..",
    ".XXXXX.",
    ".XXXXX.",
    ".XoXoX.",
    ".XXXXX.",
    "X.XXX.X",
    "X.X.X.X",
    "..XXX..",
    "...X...",
]
GHOST = [
    ".XXXXX.",
    "XXXXXXX",
    "XoXXoXX",
    "XoXXoXX",
    "XXXXXXX",
    "XXXXXXX",
    "XXXXXXX",
    "X.X.X.X",
]
BOLT = [
    "...XX",
    "..XX.",
    ".XX..",
    "XXXXX",
    "..XX.",
    ".XX..",
    "XX...",
]
# triple play ▶▶▶
PLAY = [
    "X..X..X..",
    "XX.XX.XX.",
    "XXXXXXXXX",
    "XX.XX.XX.",
    "X..X..X..",
]
SMILEY = [
    ".XXXXX.",
    "XXXXXXX",
    "XoXXoXX",
    "XXXXXXX",
    "XoXXoXX",
    "XXoooXX",
    ".XXXXX.",
]
# ── more cute objects (PD: 강아지·눈·눈사람·트리·벨·입술·리본·썬글라스) ──
DOG = [
    "XX.....XX",
    "XX.....XX",
    "XXXXXXXXX",
    "XoXXXXXoX",
    "XXXXXXXXX",
    "XXXoooXXX",
    "XXXoooXXX",
    ".XXXXXXX.",
    "..XXXXX..",
]
EYE = [
    "..XXXXX..",
    ".XXXXXXX.",
    "XXXoooXXX",
    "XXooXooXX",
    "XXXoooXXX",
    ".XXXXXXX.",
    "..XXXXX..",
]
SNOWMAN = [
    "...XXX...",
    "..XXXXX..",
    "..XoXoX..",
    "..XXXXX..",
    "...XoX...",
    "..XXXXX..",
    ".XXXXXXX.",
    ".XoXXXoX.",
    ".XXXXXXX.",
    "XXXXXXXXX",
    "XoXXXXXoX",
    "XXXXXXXXX",
]
TREE = [
    "....X....",
    "...XoX...",
    "..XXXXX..",
    "..XoXoX..",
    ".XXXXXXX.",
    ".XoXXXoX.",
    "XXXXXXXXX",
    "XXoXXXoXX",
    "XXXXXXXXX",
    "...XXX...",
    "...XXX...",
]
BELL = [
    "....X....",
    "...XXX...",
    "..XXXXX..",
    "..XXXXX..",
    ".XXXXXXX.",
    ".XXXXXXX.",
    "XXXXXXXXX",
    "XXXoXoXXX",
    "...XXX...",
    "....X....",
]
LIPS = [
    "XX..X..XX",
    "XXXXoXXXX",
    "XXXXXXXXX",
    ".XXXXXXX.",
    "..XXXXX..",
]
RIBBON = [
    "XX.....XX",
    "XXo...oXX",
    "XXXo.oXXX",
    ".XXXoXXX.",
    "..XoXoX..",
    ".XXXXXXX.",
    ".XoX.XoX.",
    ".XX...XX.",
    ".X.....X.",
]
SHADES = [
    ".XXXX.XXXX.",
    "XXXXXXXXXXX",
    "XoooX.XoooX",
    "XoooX.XoooX",
    "XXXXX.XXXXX",
    ".XXX...XXX.",
]
BITMAPS = {"heart": HEART, "spark": SPARK, "star": STAR, "drop": DROP,
           "catface": CATFACE, "note": NOTE, "excl": EXCL, "bow": BOW, "plus": PLUS,
           "crown": CROWN, "flower": FLOWER, "moon": MOON, "candy": CANDY,
           "cassette": CASSETTE, "floppy": FLOPPY, "disc": DISC, "rocket": ROCKET,
           "ghost": GHOST, "bolt": BOLT, "play": PLAY, "smiley": SMILEY,
           "dog": DOG, "eye": EYE, "snowman": SNOWMAN, "tree": TREE, "bell": BELL,
           "lips": LIPS, "ribbon": RIBBON, "shades": SHADES}
GREEN = (90, 195, 120, 255)
RED = (235, 70, 100, 255)
BITMAP_COLORS = {"heart": PINK, "spark": GOLD, "star": GOLD, "drop": PINK_SOFT,
                 "catface": CREAM, "note": PINK, "excl": PINK, "bow": PINK, "plus": WHITE,
                 "crown": GOLD, "flower": PINK_SOFT, "moon": GOLD, "candy": PINK,
                 "tree": GREEN, "bell": GOLD, "lips": RED, "ribbon": PINK}

# Galmuri-supported symbol glyphs rendered as COLOUR pixel stickers (instant graphic variety, PD "별 등
# 더 다양한 이미지 비주얼"). Each → themed colour + dark edge. Multi-char kaomoji faces stay black/white.
SYMBOL_COLOR = {"★": GOLD, "☆": GOLD, "♥": PINK, "♡": PINK, "♪": PINK, "♬": PINK, "♩": PINK,
                "◕": PINK, "♦": PINK, "♧": (120, 200, 140, 255), "♣": (120, 200, 140, 255),
                "◆": PINK, "●": PINK, "○": WHITE, "■": PINK, "□": WHITE, "☀": GOLD, "※": GOLD,
                "△": PINK_SOFT, "▽": PINK_SOFT, "☺": GOLD, "☻": PINK}


def _render_bitmap(mat, color, scale: int, outline=BLACK, detail=BLACK):
    """Bitmap → crisp pixel RGBA with a 1-cell dark outline (사주아이 sprites all have a dark edge).
    'X' cells = `color`; 'o' cells = `detail` (ears/eyes/edges drawn in a dark tone)."""
    from PIL import Image
    h, w = len(mat), len(mat[0])
    # 1-cell padding for the outline
    img = Image.new("RGBA", (w + 2, h + 2), (0, 0, 0, 0))
    px = img.load()
    fill = {(x, y) for y, row in enumerate(mat) for x, ch in enumerate(row) if ch == "X"}
    dets = {(x, y) for y, row in enumerate(mat) for x, ch in enumerate(row) if ch == "o"}
    for (x, y) in fill:
        px[x + 1, y + 1] = color
    for (x, y) in dets:
        px[x + 1, y + 1] = detail
    if outline:
        solid = fill | dets
        for (x, y) in solid:                        # dark edge on empty neighbours
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if (nx, ny) not in solid:
                    cx, cy = nx + 1, ny + 1
                    if px[cx, cy][3] == 0:
                        px[cx, cy] = outline
    return img.resize((img.width * scale, img.height * scale), Image.NEAREST)


# Y2K OBJECT sprites read as black line-art on a white halo (PD ref) → black fill, WHITE detail (eyes/
# reels as cutouts), WHITE outline. Cute sprites keep pink/gold fill + black edge (default).
_OBJECT_STYLE = {n: dict(color=BLACK, detail=WHITE, outline=WHITE)
                 for n in ("cassette", "floppy", "disc", "rocket", "ghost", "bolt", "play", "smiley",
                           "dog", "shades")}
# white-bodied objects with black detail (snowman, eye) — black edge, no white halo
_OBJECT_STYLE.update({n: dict(color=WHITE, detail=BLACK, outline=BLACK) for n in ("snowman", "eye")})


def build_sprite(name: str, size: int = 160, color=None) -> Path:
    """Build a pixel sprite PNG sized to ~`size` px wide. Cached by (name,size,color)."""
    mat = BITMAPS.get(name)
    if not mat:
        raise SystemExit(f"unknown sprite '{name}' — have {list(BITMAPS)} + kaomoji/pill (see --list)")
    st = _OBJECT_STYLE.get(name, {})
    col = color or st.get("color") or BITMAP_COLORS.get(name, PINK)
    scale = max(4, round(size / (len(mat[0]) + 2)))
    img = _render_bitmap(mat, col, scale, outline=st.get("outline", BLACK), detail=st.get("detail", BLACK))
    SPRITE_CACHE.mkdir(parents=True, exist_ok=True)
    out = SPRITE_CACHE / f"{name}_{size}_{col[0]}{col[1]}{col[2]}.png"
    img.save(out)
    return out


def build_kaomoji(text: str, size: int = 44, fg=BLACK, bg=CREAM, border=PINK) -> Path:
    """A rounded speech-bubble with a kaomoji / short text in the Galmuri pixel font (사주아이 chat bubble)."""
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(str(GALMURI), size) if GALMURI.exists() else ImageFont.load_default()
    pad, tail = size // 2, size // 2
    tmp = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    l, t, r, b = tmp.textbbox((0, 0), text, font=font)
    tw, th = r - l, b - t
    W, H = tw + pad * 2, th + pad * 2 + tail
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    rad = size // 2
    d.rounded_rectangle([0, 0, W - 1, H - tail - 1], radius=rad, fill=bg, outline=border, width=max(3, size // 12))
    # little tail (bottom-left)
    tx = W // 4
    d.polygon([(tx, H - tail - 2), (tx + tail, H - tail - 2), (tx, H - 1)], fill=bg, outline=border)
    d.text((pad - l, pad - t), text, font=font, fill=fg)
    SPRITE_CACHE.mkdir(parents=True, exist_ok=True)
    out = SPRITE_CACHE / f"kaomoji_{abs(hash((text, size))) % 10**8}.png"
    img.save(out)
    return out


EMOJI_FONT = Path("/System/Library/Fonts/Apple Color Emoji.ttc")


def build_emoji(char: str, size: int = 120) -> Path:
    """Render a real Apple colour emoji to a transparent sticker PNG (the '이모지 모양' layer PD wants).
    Apple Color Emoji only has fixed strike sizes → render at 160 then LANCZOS-resize."""
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.truetype(str(EMOJI_FONT), 160)
    img = Image.new("RGBA", (220, 220), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((16, 16), char, font=f, embedded_color=True)
    bb = img.getbbox()
    if bb:
        img = img.crop(bb)
    if img.width != size:
        img = img.resize((size, max(1, round(img.height * size / img.width))), Image.LANCZOS)
    SPRITE_CACHE.mkdir(parents=True, exist_ok=True)
    out = SPRITE_CACHE / f"emoji_{abs(hash((char, size))) % 10**8}.png"
    img.save(out)
    return out


# ★The 사주아이 "emoji" = ASCII / kaomoji TEXT faces (^----^, (♥ω♥), ㅠㅠ, \(^o^)/), NOT colour emoji
# (PD 2026-12-12). Rendered in the Galmuri pixel font with a dark pixel outline. Only glyphs Galmuri has
# are used — these are all verified present (✦/✧/✌/‿ etc. tofu in Galmuri and are avoided).
def build_kaotext(text: str, size: int = 60, fg=BLACK, outline=WHITE) -> Path:
    """A BARE floating pixel-text kaomoji face (no bubble) with a 1px outline so it reads over any footage.
    fg = face colour (black/pink), outline = halo (white/cream). The 사주아이 chat-face look."""
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(str(GALMURI), size) if GALMURI.exists() else ImageFont.load_default()
    pad = max(4, size // 4)
    tmp = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    l, t, r, b = tmp.textbbox((0, 0), text, font=font, stroke_width=max(2, size // 16))
    img = Image.new("RGBA", (r - l + pad * 2, b - t + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((pad - l, pad - t), text, font=font, fill=fg,
                             stroke_width=max(2, size // 16), stroke_fill=outline)
    SPRITE_CACHE.mkdir(parents=True, exist_ok=True)
    out = SPRITE_CACHE / f"kao_{abs(hash((text, size, fg, outline))) % 10**8}.png"
    img.save(out)
    return out


def anchor_bubble(png: Path, target, frame=(720, 1280)) -> tuple:
    """Return the CENTER xy fraction so a speech-bubble's TAIL tip lands just above `target` (the speaking
    pet's head) — the bubble sits ON the character, tail pointing down at it (PD 2026-12-12 "말풍선은 실제
    캐릭터 위에 붙여줘야지"). build_kaomoji draws the tail at ~0.25*width from the left, at the bubble bottom."""
    from PIL import Image
    W, H = frame
    im = Image.open(png)
    pw, ph = im.width, im.height
    tx, ty = target[0] * W, target[1] * H          # head point in px
    # tail tip ≈ (0.25*pw, ph) within the png → center = tail + (0.25*pw, -ph/2)
    cx = tx + 0.25 * pw
    cy = ty - ph / 2
    # clamp so the whole bubble stays on-screen (edge pets would otherwise push it off-frame)
    cx = min(W - pw / 2 - 6, max(pw / 2 + 6, cx))
    cy = min(H - ph / 2 - 6, max(ph / 2 + 6, cy))
    return (round(cx / W, 3), round(cy / H, 3))


def sticker(token, size: int = 100) -> Path:
    """Dispatch one sticker token → PNG. token = a BITMAPS name ('heart'…), 'bub:텍스트' (speech bubble),
    'pill:텍스트' (pink pill), 'emo:🐾' (colour emoji, rarely), or ANYTHING ELSE = a bare kaomoji text face
    (the default — PD's '^----^' 사주아이 emoticons). Cut recipes read as plain token lists."""
    if token in BITMAPS:
        return build_sprite(token, size)
    if isinstance(token, str) and token.startswith("bub:"):
        return build_kaomoji(token[4:], size=max(22, size // 3))
    if isinstance(token, str) and token.startswith("pill:"):
        return build_pill(token[5:], size=max(22, size // 3))
    if isinstance(token, str) and token.startswith("emo:"):
        return build_emoji(token[4:], size)
    # NOTE: saju/divination iconography (태극/음양, 부적, 별자리-as-fortune) is intentionally NOT in the
    # vocabulary (PD 2026-12-12 "태극 문양을 넣으면 어째"). The reference 사주아이/사주토끼 is for their
    # CUTE Y2K STICKER feel (kaomoji faces, hearts, stars, sparkles, cat faces), not their fortune symbols.
    # build_taegeuk() stays available but is never used by default recipes.
    if isinstance(token, str) and token in SYMBOL_COLOR:      # colour pixel symbol (★ ♥ ♪ ◆ …)
        return build_kaotext(token, size=max(30, int(size * 0.7)), fg=SYMBOL_COLOR[token], outline=BLACK)
    return build_kaotext(token, size=max(26, int(size * 0.62)))


# deterministic jitter (Math.random is banned project-wide; vary by index only).
def _perimeter_xy(t: float, band: float):
    """Point at fraction t∈[0,1) around a rectangle inset `band` from the frame edges."""
    x0 = y0 = band
    x1 = y1 = 1.0 - band
    w, h = x1 - x0, y1 - y0
    per = 2 * (w + h)
    d = (t % 1.0) * per
    if d < w:
        return x0 + d, y0
    d -= w
    if d < h:
        return x1, y0 + d
    d -= h
    if d < w:
        return x1 - d, y1
    d -= w
    return x0, y1 - d


def scatter_ring(tokens, *, base_size=100, size_jit=0.3, bands=(0.065, 0.155),
                 ats=(0.1, 0.22, 0.34, 0.46, 0.58, 0.7, 0.82, 0.94, 1.08, 1.22, 1.36, 1.5), bob=12,
                 clear=None, avoid=None):
    """Lay `tokens` in dense concentric BORDER bands around the frame — the centre (pet's face/body) stays
    fully clear by construction. Two bands (outer+inner) interleave for a packed 사주아이-sticker look.
    Deterministic (same tokens → same layout). `clear` is accepted for call-compatibility but unused
    (border placement already avoids the centre)."""
    import math
    layers = []
    n = len(tokens)
    half = max(1, n // len(bands))
    for i, tok in enumerate(tokens):
        band = bands[(i // half) % len(bands)]
        # offset alternate bands by half a step so they don't stack radially
        k = i % half
        t = (k + (0.5 if (i // half) % 2 else 0.0)) / max(1, half)
        fx, fy = _perimeter_xy(t, band)
        # nudge off the bubble's box (avoid = (x0,y0,x1,y1) frac) so deco never crowds/covers it
        if avoid:
            ax0, ay0, ax1, ay1 = avoid
            for _ in range(8):
                if not (ax0 < fx < ax1 and ay0 < fy < ay1):
                    break
                t += 0.07
                fx, fy = _perimeter_xy(t, band)
        fx = min(0.95, max(0.05, fx))
        fy = min(0.95, max(0.05, fy))
        sz = int(base_size * (1 + size_jit * math.sin(i * 1.7)))
        layers.append({"png": sticker(tok, sz), "xy": (round(fx, 3), round(fy, 3)),
                       "at": ats[i % len(ats)], "bob": bob if i % 2 == 0 else bob // 2})
    return layers


def build_taegeuk(size: int = 100, top=PINK, bot=(60, 70, 130, 255)) -> Path:
    """음양/태극 swirl (the saju motif seen on 사주토끼/사주마녀/사주아이) — a pixel two-tone yin-yang.
    Drawn vector then NEAREST-downscaled-up so it still reads as a chunky pixel sticker."""
    from PIL import Image, ImageDraw
    s = 48
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([1, 1, s - 2, s - 2], fill=top, outline=BLACK, width=2)
    d.pieslice([1, 1, s - 2, s - 2], 90, 270, fill=bot)                 # left half
    d.ellipse([s // 4, 1, 3 * s // 4, s // 2], fill=top)                 # top swirl lobe
    d.ellipse([s // 4, s // 2, 3 * s // 4, s - 2], fill=bot)             # bottom swirl lobe
    r = s // 10
    d.ellipse([s // 2 - r, s // 4 - r, s // 2 + r, s // 4 + r], fill=bot)   # dots
    d.ellipse([s // 2 - r, 3 * s // 4 - r, s // 2 + r, 3 * s // 4 + r], fill=top)
    d.ellipse([1, 1, s - 2, s - 2], outline=BLACK, width=2)
    img = img.resize((s * 2, s * 2), Image.NEAREST).resize((size, size), Image.NEAREST)
    SPRITE_CACHE.mkdir(parents=True, exist_ok=True)
    out = SPRITE_CACHE / f"taegeuk_{size}.png"
    img.save(out)
    return out


def build_pill(text: str, size: int = 40, fg=WHITE, bg=PINK) -> Path:
    """A hot-pink pill caption label (사주아이 button/label), Galmuri pixel font."""
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(str(GALMURI), size) if GALMURI.exists() else ImageFont.load_default()
    pad = size
    tmp = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    l, t, r, b = tmp.textbbox((0, 0), text, font=font)
    tw, th = r - l, b - t
    W, H = tw + pad * 2, th + pad
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=H // 2, fill=bg)
    d.text((pad - l, (H - th) // 2 - t), text, font=font, fill=fg)
    SPRITE_CACHE.mkdir(parents=True, exist_ok=True)
    out = SPRITE_CACHE / f"pill_{abs(hash((text, size))) % 10**8}.png"
    img.save(out)
    return out


# position presets → (x_expr, y_expr) for ffmpeg overlay (W,H=base; w,h=sprite). Margin ~6%.
_POS = {
    "tl": ("0.06*W", "0.08*H"), "tr": ("W-w-0.06*W", "0.08*H"),
    "bl": ("0.06*W", "H-h-0.10*H"), "br": ("W-w-0.06*W", "H-h-0.10*H"),
    "tc": ("(W-w)/2", "0.07*H"), "bc": ("(W-w)/2", "H-h-0.10*H"),
    "cl": ("0.06*W", "(H-h)/2"), "cr": ("W-w-0.06*W", "(H-h)/2"),
}


def composite(base: Path, sprite_png: Path, out: Path, *, at: float = 0.0, pos: str = "br",
              pop: bool = True, bob: float = 0.0) -> Path:
    """Composite a sprite onto `base` from t=`at`, with a bouncy pop-in and optional idle bob.

    pop  : scale 0→1 overshoot in the first ~0.25s (a sprite that just appears reads dead).
    bob  : px of gentle vertical idle bob (pixel hearts/sparkles float a little)."""
    x, y = _POS.get(pos, _POS["br"])
    yb = f"{y}" if not bob else f"({y})+{bob}*sin(2*PI*1.3*(t-{at}))"
    # pop: overlay a time-varying scaled copy. Simpler + crisp: fade the alpha-pop via a quick scale ramp.
    # Keep pixels crisp → NEAREST on the sprite's own scale ramp.
    pop_expr = (f"scale=w='iw*min(1,0.55+0.65*sin(min(1,(t-{at})/0.22)*PI/2))'"
                f":h='ih*min(1,0.55+0.65*sin(min(1,(t-{at})/0.22)*PI/2))':eval=frame:flags=neighbor,")
    fc = (
        f"[1:v]{pop_expr if pop else ''}setsar=1[s];"
        f"[0:v][s]overlay=x={x}:y={yb}:enable='gte(t,{at})'[v]"
    )
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(base), "-i", str(sprite_png),
           "-filter_complex", fc, "-map", "[v]", "-map", "0:a?",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19", "-c:a", "copy", str(out), "-y"]
    subprocess.run(cmd, check=True)
    print(f"  composited {sprite_png.name} @ {pos} t={at} → {out}")
    return out


def composite_many(base: Path, layers: list[dict], out: Path) -> Path:
    """Composite several sprite layers in one ffmpeg pass. Each layer: {png, pos, at, pop, bob}."""
    inputs = ["-i", str(base)]
    for ly in layers:
        inputs += ["-i", str(ly["png"])]
    chains, last = [], "[0:v]"
    for i, ly in enumerate(layers, start=1):
        if "xy" in ly:                               # explicit fractional placement (dense scatter)
            fx, fy = ly["xy"]
            x, y = f"{fx}*W-w/2", f"{fy}*H-h/2"
        else:
            x, y = _POS.get(ly.get("pos", "br"), _POS["br"])
        at = ly.get("at", 0.0)
        bob = ly.get("bob", 0.0)
        yb = f"{y}" if not bob else f"({y})+{bob}*sin(2*PI*1.3*(t-{at}))"
        pop = ly.get("pop", True)
        pop_expr = (f"scale=w='iw*min(1,0.55+0.65*sin(min(1,(t-{at})/0.22)*PI/2))'"
                    f":h='ih*min(1,0.55+0.65*sin(min(1,(t-{at})/0.22)*PI/2))':eval=frame:flags=neighbor,") if pop else ""
        chains.append(f"[{i}:v]{pop_expr}setsar=1[s{i}]")
        chains.append(f"{last}[s{i}]overlay=x={x}:y={yb}:enable='gte(t,{at})'[v{i}]")
        last = f"[v{i}]"
    fc = ";".join(chains)
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", *inputs,
           "-filter_complex", fc, "-map", last, "-map", "0:a?",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19", "-c:a", "copy", str(out), "-y"]
    subprocess.run(cmd, check=True)
    print(f"  composited {len(layers)} layers → {out}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Composite Y2K/사주아이 pixel sprites onto an MV cut")
    ap.add_argument("--base"); ap.add_argument("--out")
    ap.add_argument("--sprite", help="heart|spark|star|drop")
    ap.add_argument("--kaomoji"); ap.add_argument("--pill")
    ap.add_argument("--at", type=float, default=0.0)
    ap.add_argument("--pos", default="br", choices=list(_POS))
    ap.add_argument("--size", type=int, default=160)
    ap.add_argument("--bob", type=float, default=0.0)
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list:
        print("bitmap sprites:", list(BITMAPS))
        print("text sprites  : --kaomoji '(♥ᴗ♥)'  |  --pill '내일 또 봐'")
        print("positions     :", list(_POS))
        return 0
    if not (a.base and a.out):
        print("need --base and --out (or --list)"); return 2
    if a.kaomoji:
        png = build_kaomoji(a.kaomoji, size=max(24, a.size // 3))
    elif a.pill:
        png = build_pill(a.pill, size=max(24, a.size // 3))
    else:
        png = build_sprite(a.sprite, size=a.size)
    composite(Path(a.base), png, Path(a.out), at=a.at, pos=a.pos, bob=a.bob)
    print("Y2K_OVERLAY_OUT:", a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
