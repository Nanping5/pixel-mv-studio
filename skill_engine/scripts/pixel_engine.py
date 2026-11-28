"""Platform-independent Pixel Art MV Rendering Core.

Provides:
- Configurable integer-scaled pixel canvas (default 240x136 * 4 = 960x544; supports 16:9, 9:16, 1:1)
- Bayer 4x4 ordered dithering gradients
- Crisp pixel primitives (rect, blend_rect, circle, line, star, cloud, tree, skyline)
- Aspect-ratio-adaptive full-res post layers (radial bloom, sunbeams, bokeh, letterbox, vignette)
- 4 signature transitions (dissolve, warm white flash, scale-aware wavy curtain wipe, hard cut)
- Clean, star-free centered pixel RPG subtitle box with auto-fit sizing/wrapping and
  consistent cross-platform bitmap typography fallback
- Generic TimelineRouter for declarative multi-scene assembly
"""

import math
import os
import platform
import sys
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.dont_write_bytecode = True

PW, PH = 240, 136
SCALE = 4
W, H = PW * SCALE, PH * SCALE

_BAYER4 = (
    np.array([
        [0,  8,  2, 10],
        [12, 4, 14,  6],
        [3, 11,  1,  9],
        [15, 7, 13,  5],
    ], dtype=np.float32) + 0.5
) / 16.0

_BAYER_GRID = np.tile(_BAYER4, (PH // 4 + 2, PW // 4 + 2))[:PH, :PW]
_VIGNETTE_CACHE = {}
_SUB_CACHE = {}
_FONT_CACHE = {}
_PIXEL_FONT_KEYWORDS = ("pixel", "zpix", "fusion", "unifont", "bitmap", "dotgothic", "galmuri", "boutique")


def configure_canvas(pw: int = 240, ph: int = 136, scale: int = 4):
    """Configure logical pixel canvas and integer upscale factor (ensuring even H.264 dims)."""
    global PW, PH, SCALE, W, H, _BAYER_GRID
    PW, PH, SCALE = int(pw), int(ph), int(scale)
    W, H = PW * SCALE, PH * SCALE
    if W % 2 != 0 or H % 2 != 0:
        raise ValueError(f"Output dimensions {W}x{H} must be even for yuv420p H.264.")
    _BAYER_GRID = np.tile(_BAYER4, (PH // 4 + 2, PW // 4 + 2))[:PH, :PW]
    _VIGNETTE_CACHE.clear()
    _SUB_CACHE.clear()


BASE_PAL = {
    "outline":      (44, 39, 54),
    "warm_white":   (250, 248, 242),
    "night_deep":   (25, 26, 45),
    "sky_day_top":  (103, 152, 186),
    "sky_day_mid":  (152, 185, 206),
    "window_lit":   (246, 208, 132),
    "window_lit2":  (252, 230, 172),
    "window_night": (56, 64, 88),
    "wood_dark":    (96, 72, 56),
    "wood_mid":     (132, 100, 76),
    "wood_light":   (174, 138, 104),
    "tree_green":   (92, 130, 92),
    "tree_green_d": (64, 94, 70),
    "tree_green_l": (128, 166, 116),
    "tree_gold":    (226, 164, 86),
    "tree_gold_l":  (244, 198, 116),
    "tree_gold_d":  (178, 114, 58),
    "tree_pink":    (224, 166, 178),
    "gold_star":    (248, 208, 92),
    "gold_bright":  (255, 236, 152),
}


def _looks_like_pixel_font(path: str) -> bool:
    name = os.path.basename(path).lower()
    return any(k in name for k in _PIXEL_FONT_KEYWORDS)


def _discover_font_path(explicit_path: str = None, force_native_pixel: bool = False):
    """Find a native pixel CJK font first, else fall back to OS CJK font rendered as crisp bitmap."""
    if explicit_path and os.path.isfile(explicit_path):
        return explicit_path, (True if force_native_pixel else _looks_like_pixel_font(explicit_path))

    env_p = os.environ.get("PIXEL_MV_FONT")
    if env_p and os.path.isfile(env_p):
        return env_p, (True if force_native_pixel else _looks_like_pixel_font(env_p))

    here = os.path.dirname(os.path.abspath(__file__))
    local_candidates = [
        os.path.normpath(os.path.join(here, "..", "assets", "fonts", "zpix.ttf")),
        os.path.join(os.path.expanduser("~"), ".cache", "pixel-mv-maker", "zpix.ttf"),
        os.path.join(os.path.expanduser("~"), ".local", "share", "fonts", "zpix.ttf"),
    ]
    for p in local_candidates:
        if os.path.isfile(p):
            return p, True

    sys_name = platform.system()
    if sys_name == "Darwin":
        sys_fonts = [
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/System/Library/Fonts/Hiragino Sans GB.ttc",
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/Supplemental/Songti.ttc",
        ]
    elif sys_name == "Windows":
        wdir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        sys_fonts = [
            os.path.join(wdir, "msyh.ttc"),
            os.path.join(wdir, "simhei.ttf"),
            os.path.join(wdir, "simsun.ttc"),
        ]
    else:
        sys_fonts = [
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    for p in sys_fonts:
        if os.path.isfile(p):
            return p, False

    return None, False


def _render_crisp_text_rgba(text: str, size: int, color, shadow=None,
                            font_path: str = None, force_native_pixel: bool = False) -> Image.Image:
    """Render crisp pixel-style text RGBA image (native pixel font or 2x binarized bitmap fallback)."""
    fpath, is_native_pixel = _discover_font_path(font_path, force_native_pixel=force_native_pixel)
    key = (fpath, size if is_native_pixel else max(9, size // 2))
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = ImageFont.truetype(fpath, key[1]) if fpath else ImageFont.load_default()
    font = _FONT_CACHE[key]

    if is_native_pixel or fpath is None:
        dummy = Image.new("RGBA", (10, 10))
        d = ImageDraw.Draw(dummy)
        bbox = d.textbbox((0, 0), text, font=font)
        tw, th = max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1])
        pad = 4
        img = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        tx, ty = pad - bbox[0], pad - bbox[1]
        if shadow is not None:
            draw.text((tx + 2, ty + 2), text, font=font, fill=shadow)
        draw.text((tx, ty), text, font=font, fill=color)
        return img

    dummy = Image.new("L", (10, 10), 0)
    d = ImageDraw.Draw(dummy)
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1])
    pad = 2
    mask_img = Image.new("L", (tw + pad * 2, th + pad * 2), 0)
    md = ImageDraw.Draw(mask_img)
    md.text((pad - bbox[0], pad - bbox[1]), text, font=font, fill=255)
    mask_arr = (np.array(mask_img) > 105).astype(np.uint8) * 255

    big_mask = cv2.resize(mask_arr, (mask_arr.shape[1] * 2, mask_arr.shape[0] * 2), interpolation=cv2.INTER_NEAREST)
    bh, bw = big_mask.shape
    out = np.zeros((bh + 2, bw + 2, 4), dtype=np.uint8)
    m_bool = big_mask > 0
    if shadow is not None:
        out[2:2 + bh, 2:2 + bw][m_bool] = shadow
    out[0:bh, 0:bw][m_bool] = color
    return Image.fromarray(out, mode="RGBA")


# =====================================================================
# Pixel Canvas Primitives
# =====================================================================

def new_canvas(color=(25, 26, 45)) -> np.ndarray:
    arr = np.empty((PH, PW, 3), dtype=np.uint8)
    arr[:, :] = color
    return arr


def lerp_color(c1, c2, t: float):
    t = max(0.0, min(1.0, float(t)))
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )


def dither_vgrad(canvas: np.ndarray, y0: int, y1: int, stops: list, x0: int = 0, x1: int = None):
    if x1 is None:
        x1 = PW
    y0, y1 = max(0, int(y0)), min(PH, int(y1))
    x0, x1 = max(0, int(x0)), min(PW, int(x1))
    if y1 <= y0 or x1 <= x0:
        return
    h, w = y1 - y0, x1 - x0
    ys = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    bayer = _BAYER_GRID[y0:y1, x0:x1]
    out = np.empty((h, w, 3), dtype=np.uint8)
    for i in range(len(stops) - 1):
        p0, c0 = stops[i]
        p1, c1 = stops[i + 1]
        mask = (ys >= p0) & (ys <= p1 + 1e-4) if i == len(stops) - 2 else (ys >= p0) & (ys < p1)
        if not np.any(mask):
            continue
        local = np.clip((ys - p0) / max(1e-5, (p1 - p0)), 0.0, 1.0)
        choose_c1 = local > bayer
        row_idx = np.where(mask[:, 0])[0]
        c0_arr = np.array(c0, dtype=np.uint8)
        c1_arr = np.array(c1, dtype=np.uint8)
        out[row_idx] = np.where(choose_c1[row_idx, :, None], c1_arr, c0_arr)
    canvas[y0:y1, x0:x1] = out


def fill_rect(canvas: np.ndarray, x: int, y: int, w: int, h: int, color, border=None):
    x0, y0 = max(0, int(x)), max(0, int(y))
    x1, y1 = min(PW, int(x + w)), min(PH, int(y + h))
    if x1 <= x0 or y1 <= y0:
        return
    canvas[y0:y1, x0:x1] = color
    if border is not None:
        iy, ix, ih, iw = int(y), int(x), int(h), int(w)
        if 0 <= iy < PH:
            canvas[iy, x0:x1] = border
        if 0 <= iy + ih - 1 < PH:
            canvas[iy + ih - 1, x0:x1] = border
        if 0 <= ix < PW:
            canvas[y0:y1, ix] = border
        if 0 <= ix + iw - 1 < PW:
            canvas[y0:y1, ix + iw - 1] = border


def blend_rect(canvas: np.ndarray, x: int, y: int, w: int, h: int, color, alpha: float):
    x0, y0 = max(0, int(x)), max(0, int(y))
    x1, y1 = min(PW, int(x + w)), min(PH, int(y + h))
    if x1 <= x0 or y1 <= y0 or alpha <= 0:
        return
    a = min(1.0, max(0.0, float(alpha)))
    roi = canvas[y0:y1, x0:x1].astype(np.float32)
    c = np.array(color, dtype=np.float32)
    canvas[y0:y1, x0:x1] = np.clip(roi * (1.0 - a) + c * a, 0, 255).astype(np.uint8)


def put_px(canvas: np.ndarray, x: float, y: float, color):
    ix, iy = int(round(x)), int(round(y))
    if 0 <= ix < PW and 0 <= iy < PH:
        canvas[iy, ix] = color


def draw_circle_px(canvas: np.ndarray, cx: int, cy: int, r: int, color, border=None):
    cx, cy, r = int(cx), int(cy), int(r)
    y0, y1 = max(0, cy - r - 1), min(PH, cy + r + 2)
    x0, x1 = max(0, cx - r - 1), min(PW, cx + r + 2)
    if x1 <= x0 or y1 <= y0:
        return
    yy, xx = np.ogrid[y0:y1, x0:x1]
    d2 = (xx - cx) ** 2 + (yy - cy) ** 2
    if border is not None:
        canvas[y0:y1, x0:x1][d2 <= (r + 0.6) ** 2] = border
        canvas[y0:y1, x0:x1][d2 <= max(0.0, r - 0.6) ** 2] = color
    else:
        canvas[y0:y1, x0:x1][d2 <= (r + 0.3) ** 2] = color


def draw_line_px(canvas: np.ndarray, x0: int, y0: int, x1: int, y1: int, color):
    x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx - dy
    while True:
        if 0 <= x0 < PW and 0 <= y0 < PH:
            canvas[y0, x0] = color
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x0 += sx
        if e2 < dx:
            err += dx
            y0 += sy


def draw_star_px(canvas: np.ndarray, cx: int, cy: int, size: int, color, core=(255, 250, 220)):
    if size <= 1:
        put_px(canvas, cx, cy, color)
        return
    put_px(canvas, cx, cy, core)
    for d in range(1, size + 1):
        c = core if d == 1 and size >= 3 else color
        put_px(canvas, cx - d, cy, c)
        put_px(canvas, cx + d, cy, c)
        put_px(canvas, cx, cy - d, c)
        put_px(canvas, cx, cy + d, c)


def draw_cloud_px(canvas: np.ndarray, cx: int, cy: int, scale: int = 1,
                  color=(244, 242, 236), shade=(214, 216, 224)):
    s = scale
    fill_rect(canvas, cx - 10 * s, cy + 1 * s, 20 * s, 3 * s, shade)
    draw_circle_px(canvas, cx - 6 * s, cy, 4 * s, shade)
    draw_circle_px(canvas, cx + 6 * s, cy, 4 * s, shade)
    fill_rect(canvas, cx - 9 * s, cy - 1 * s, 18 * s, 4 * s, color)
    draw_circle_px(canvas, cx - 5 * s, cy - 1 * s, 4 * s, color)
    draw_circle_px(canvas, cx + 1 * s, cy - 3 * s, 5 * s, color)
    draw_circle_px(canvas, cx + 6 * s, cy - 1 * s, 3 * s, color)


def draw_skyline_px(canvas: np.ndarray, y_base: int, offset_x: float = 0.0,
                    night: bool = True, seed: int = 42,
                    base_col=None, hi_col=None, win_col=None):
    rng = np.random.RandomState(seed)
    buildings = []
    cx = 0
    while cx < max(480, PW * 2):
        bw = int(rng.randint(14, 28))
        bh = int(rng.randint(18, 48))
        buildings.append((cx, bw, bh))
        cx += bw + int(rng.randint(1, 5))
    loop_w = cx
    shift = int(offset_x) % loop_w

    c_b = base_col or ((32, 34, 56) if night else (112, 126, 152))
    c_hi = hi_col or ((44, 46, 72) if night else (136, 152, 178))
    c_w = win_col or (BASE_PAL["window_lit"] if night else (146, 166, 192))

    for idx, (bx0, bw, bh) in enumerate(buildings):
        for rep in (0, loop_w):
            bx = bx0 + rep - shift
            if bx + bw < -4 or bx > PW + 4:
                continue
            fill_rect(canvas, bx, y_base - bh, bw, bh, c_b)
            fill_rect(canvas, bx, y_base - bh, 2, bh, c_hi)
            if idx % 3 == 0:
                fill_rect(canvas, bx + bw // 2 - 2, y_base - bh - 3, 5, 3, c_b)
            elif idx % 3 == 1:
                draw_line_px(canvas, bx + bw // 2, y_base - bh - 6, bx + bw // 2, y_base - bh, c_hi)
            if night:
                for wy in range(y_base - bh + 4, y_base - 4, 5):
                    for wx in range(bx + 3, bx + bw - 3, 4):
                        if ((wx * 7 + wy * 13 + idx) % 11) < 3:
                            fill_rect(canvas, wx, wy, 2, 2, c_w)
            else:
                for wy in range(y_base - bh + 5, y_base - 5, 6):
                    for wx in range(bx + 3, bx + bw - 3, 5):
                        fill_rect(canvas, wx, wy, 3, 3, c_w)


def draw_tree_px(canvas: np.ndarray, cx: int, base_y: int, season: str = "summer",
                 size: int = 1, sway: float = 0.0):
    out = BASE_PAL["outline"]
    trunk_h = 12 * size
    trunk_w = max(2, 3 * size)
    fill_rect(canvas, cx - trunk_w // 2, base_y - trunk_h, trunk_w, trunk_h, BASE_PAL["wood_dark"], border=out)
    sx = int(round(sway))
    cy = base_y - trunk_h - 4 * size
    if season == "winter":
        draw_line_px(canvas, cx, base_y - trunk_h + 2, cx - 6 * size + sx, cy - 2 * size, BASE_PAL["wood_dark"])
        draw_line_px(canvas, cx, base_y - trunk_h + 2, cx + 6 * size + sx, cy - 3 * size, BASE_PAL["wood_dark"])
        draw_line_px(canvas, cx, base_y - trunk_h, cx + sx, cy - 6 * size, BASE_PAL["wood_dark"])
        return
    if season == "autumn":
        c_d, c_m, c_l = BASE_PAL["tree_gold_d"], BASE_PAL["tree_gold"], BASE_PAL["tree_gold_l"]
    elif season == "spring":
        c_d, c_m, c_l = (196, 132, 152), BASE_PAL["tree_pink"], (246, 208, 218)
    else:
        c_d, c_m, c_l = BASE_PAL["tree_green_d"], BASE_PAL["tree_green"], BASE_PAL["tree_green_l"]

    r = 7 * size
    for ox, oy, rr in [(-5 * size, 2 * size, r - 1), (5 * size, 2 * size, r - 1), (0, -4 * size, r)]:
        draw_circle_px(canvas, cx + ox + sx, cy + oy, rr + 1, out)
    for ox, oy, rr in [(-5 * size, 2 * size, r - 1), (5 * size, 2 * size, r - 1), (0, -4 * size, r)]:
        draw_circle_px(canvas, cx + ox + sx, cy + oy, rr, c_d)
    for ox, oy, rr in [(-4 * size, 1 * size, r - 2), (4 * size, 1 * size, r - 2), (0, -4 * size, r - 1)]:
        draw_circle_px(canvas, cx + ox + sx, cy + oy, rr, c_m)
    draw_circle_px(canvas, cx - 2 * size + sx, cy - 5 * size, max(2, r - 3), c_l)


def draw_starfield_px(canvas: np.ndarray, t: float, y_max: int = None, count: int = 34,
                      seed: int = 10, col_a=(186, 208, 248), col_b=(246, 232, 198)):
    """Draw twinkling layered pixel stars across the upper sky."""
    ym = min(PH, int(y_max)) if y_max is not None else max(16, int(PH * 0.55))
    rng = np.random.default_rng(seed)
    xs = rng.integers(2, max(3, PW - 2), size=count)
    ys = rng.integers(2, max(3, ym), size=count)
    phs = rng.uniform(0.0, 6.283, size=count)
    for i in range(count):
        tw = 0.5 + 0.5 * math.sin(t * 2.4 + float(phs[i]))
        col = col_a if (i % 2 == 0) else col_b
        if tw > 0.78:
            draw_star_px(canvas, int(xs[i]), int(ys[i]), 1, col)
        elif tw > 0.25:
            put_px(canvas, int(xs[i]), int(ys[i]), col)


def draw_rich_cloud_px(canvas: np.ndarray, cx: int, cy: int, w: int = 56, h: int = 14,
                       top_col=(252, 248, 242), mid_col=(224, 218, 228),
                       bot_col=(166, 158, 184), seed: int = 1):
    """Draw a multi-layered volumetric 16-bit pixel cloud with shaded underside."""
    rng = np.random.default_rng(seed)
    n_puffs = max(4, int(w) // 9)
    for i in range(n_puffs):
        u = i / max(1, n_puffs - 1)
        px = int(cx - w // 2 + u * w)
        arch = math.sin(u * math.pi)
        r = max(3, int(h * (0.42 + 0.52 * arch) + int(rng.integers(-1, 2))))
        py = int(cy - arch * (h * 0.35))
        draw_circle_px(canvas, px, py + 2, r, bot_col)
        draw_circle_px(canvas, px, py, r, mid_col)
        draw_circle_px(canvas, px - 1, py - max(1, r // 3), max(2, int(r * 0.72)), top_col)
    fill_rect(canvas, cx - w // 2 - 2, cy + h // 3, w + 4, max(2, h // 4), bot_col)


def draw_mountain_range_px(canvas: np.ndarray, base_y: int, amp: float = 28.0,
                           freq: float = 0.035, phase: float = 0.5,
                           col_body=(38, 48, 78), col_hi=(68, 86, 124),
                           col_snow=None, snow_line: float = 0.62, offset_x: float = 0.0):
    """Draw jagged parallax pixel mountains with sunlit ridge shading and optional snow caps."""
    for x in range(PW):
        sx = x + offset_x
        v1 = math.sin(sx * freq + phase)
        v2 = 0.45 * math.sin(sx * freq * 2.3 + phase * 1.7)
        v3 = 0.22 * math.cos(sx * freq * 5.1 - phase)
        h_norm = max(0.0, min(1.0, 0.5 + 0.38 * v1 + 0.25 * v2 + 0.12 * v3))
        h = int(amp * h_norm)
        if h <= 0:
            continue
        top_y = int(base_y) - h
        slope = (math.cos(sx * freq + phase) * freq
                 + 0.45 * math.cos(sx * freq * 2.3 + phase * 1.7) * freq * 2.3)
        col = col_hi if slope > 0 else col_body
        fill_rect(canvas, x, top_y, 1, h, col)
        if slope > 0:
            put_px(canvas, x, top_y, lerp_color(col_hi, (255, 246, 232), 0.24))
        if col_snow is not None and h_norm > snow_line:
            snow_h = max(1, int((h_norm - snow_line) * amp * 0.55))
            scol = col_snow if slope > 0 else lerp_color(col_snow, col_body, 0.42)
            fill_rect(canvas, x, top_y, 1, min(h, snow_h), scol)


def draw_ocean_waves_px(canvas: np.ndarray, t: float, y_start: int = 74, layers: int = 3,
                        colors=None, foam_col=(214, 238, 255), amp: float = 6.0):
    """Draw multi-layered rolling pixel ocean swells with animated whitecap foam."""
    if colors is None:
        colors = [(36, 62, 102), (24, 46, 82), (14, 30, 60)]
    span = max(8, (PH - y_start) // max(1, layers))
    for i in range(layers):
        y0 = y_start + i * span
        wcol = colors[min(i, len(colors) - 1)]
        freq = 0.042 + i * 0.012
        spd = 2.6 + i * 1.3
        la = amp * (0.75 + 0.25 * i)
        for x in range(PW):
            wy = int(y0 + math.sin(x * freq + t * spd + i * 1.5) * la
                     + math.cos(x * freq * 2.0 - t * spd) * (la * 0.3))
            fill_rect(canvas, x, wy, 1, PH - wy, wcol)
            if (x + int(t * (18 + i * 6))) % 5 < 3:
                fill_rect(canvas, x, wy, 1, 2, foam_col)


def draw_water_reflection_px(canvas: np.ndarray, cx: int, y_start: int, y_end: int = None,
                             t: float = 0.0, color=(236, 232, 206), base_w: int = 12):
    """Draw shimmering horizontal pixel light reflection bands across water."""
    ye = min(PH, int(y_end)) if y_end is not None else PH - 2
    for ry in range(max(0, int(y_start)), ye, 2):
        sw = max(2, int(base_w + (ry - y_start) * 0.35))
        sh = int(round(math.sin(t * 2.6 + ry * 0.35) * 3.0))
        fill_rect(canvas, cx - sw // 2 + sh, ry, sw, 1, color)


def draw_branch_px(canvas: np.ndarray, x0: int, y0: int, length: float, angle: float,
                   thickness: int = 3, depth: int = 3, color=(18, 16, 28), hi_col=None):
    """Recursively draw crisp pixelated organic tree branches for foreground framing."""
    if depth <= 0 or length < 4:
        return
    x1 = int(round(x0 + math.cos(angle) * length))
    y1 = int(round(y0 + math.sin(angle) * length))
    for off in range(-thickness // 2, thickness // 2 + 1):
        draw_line_px(canvas, x0 + off, y0, x1 + off, y1, color)
        draw_line_px(canvas, x0, y0 + off, x1, y1 + off, color)
    if hi_col is not None and thickness >= 2:
        draw_line_px(canvas, x0, y0 - 1, x1, y1 - 1, hi_col)
    draw_branch_px(canvas, x1, y1, length * 0.68, angle - 0.42, max(1, thickness - 1), depth - 1, color, hi_col)
    draw_branch_px(canvas, x1, y1, length * 0.64, angle + 0.36, max(1, thickness - 1), depth - 1, color, hi_col)


def draw_gear_px(canvas: np.ndarray, cx: int, cy: int, r_out: int = 18, r_in: int = 5,
                 teeth: int = 10, angle: float = 0.0, col_main=(186, 144, 72),
                 col_hi=(242, 212, 134), col_sh=(78, 54, 28), hole_col=(20, 16, 26)):
    """Draw a rotating detailed pixel cogwheel (useful for clockwork, steampunk, sci-fi)."""
    for i in range(teeth):
        a = angle + i * (2.0 * math.pi / max(3, teeth))
        tx = cx + int(round(math.cos(a) * (r_out + 2)))
        ty = cy + int(round(math.sin(a) * (r_out + 2)))
        fill_rect(canvas, tx - 2, ty - 2, 4, 4, col_sh)
        fill_rect(canvas, tx - 1, ty - 1, 3, 3, col_main)
        put_px(canvas, tx - 1, ty - 1, col_hi)
    draw_circle_px(canvas, cx, cy, r_out, col_main, border=col_sh)
    draw_circle_px(canvas, cx, cy, max(2, r_out - 3), col_sh)
    draw_circle_px(canvas, cx, cy, max(2, r_out - 4), hole_col)
    for sp_i in range(4):
        a = angle + sp_i * (math.pi / 2.0)
        x2 = cx + int(round(math.cos(a) * max(2, r_out - 3)))
        y2 = cy + int(round(math.sin(a) * max(2, r_out - 3)))
        draw_line_px(canvas, cx, cy, x2, y2, col_main)
        draw_line_px(canvas, cx, cy - 1, x2, y2 - 1, col_hi)
    draw_circle_px(canvas, cx, cy, r_in, col_hi, border=col_sh)
    draw_circle_px(canvas, cx, cy, max(1, r_in - 2), col_sh)


# =====================================================================
# Full-Resolution Post Layers & Transitions
# =====================================================================

def upscale_pixel_canvas(px_canvas: np.ndarray) -> np.ndarray:
    return cv2.resize(px_canvas, (W, H), interpolation=cv2.INTER_NEAREST)


def add_radial_glow(frame: np.ndarray, px_x: float, px_y: float, radius_px: float,
                    color, intensity: float = 0.5):
    if intensity <= 0.01 or radius_px <= 1:
        return
    cx, cy = int(round(px_x * SCALE)), int(round(px_y * SCALE))
    r = int(round(radius_px * SCALE))
    x0, x1 = max(0, cx - r), min(W, cx + r + 1)
    y0, y1 = max(0, cy - r), min(H, cy + r + 1)
    if x1 <= x0 or y1 <= y0:
        return
    yy, xx = np.ogrid[y0:y1, x0:x1]
    dist2 = ((xx - cx) ** 2 + (yy - cy) ** 2).astype(np.float32) / float(r * r)
    falloff = np.exp(-3.4 * dist2) * np.clip(1.0 - dist2, 0.0, 1.0) * intensity
    roi = frame[y0:y1, x0:x1].astype(np.float32)
    c = np.array(color, dtype=np.float32)
    frame[y0:y1, x0:x1] = np.clip(roi + falloff[:, :, None] * c, 0, 255).astype(np.uint8)


def add_sunbeams(frame: np.ndarray, t: float, intensity: float = 0.22,
                 color=(255, 232, 168), origin_x: float = 0.15):
    """Aspect-ratio-adaptive diagonal sunbeams (works cleanly for 16:9, 9:16, 1:1)."""
    if intensity <= 0.01:
        return
    sw = max(60, PW // 2)
    sh = max(60, PH // 2)
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    ox, oy = origin_x * sw, -max(8.0, sh * 0.15)
    ang = np.arctan2(yy - oy, xx - ox)
    rays = (0.5 + 0.5 * np.sin(ang * 14.0 + t * 0.6)) ** 3
    diag = math.hypot(sw, sh)
    dist = np.sqrt((xx - ox) ** 2 + (yy - oy) ** 2) / max(1.0, diag * 0.85)
    mask = rays * np.exp(-1.5 * dist) * intensity
    mask_full = cv2.resize(mask, (W, H), interpolation=cv2.INTER_LINEAR)
    c = np.array(color, dtype=np.float32)
    frame[:, :] = np.clip(frame.astype(np.float32) + mask_full[:, :, None] * c, 0, 255).astype(np.uint8)


def add_bokeh_particles(frame: np.ndarray, t: float, count: int = 14, seed: int = 1,
                        colors=None, alpha: float = 0.32, speed: float = 1.0):
    if colors is None:
        colors = [(255, 224, 128), (255, 178, 198), (176, 224, 255), (255, 246, 210)]
    rng = np.random.RandomState(seed)
    xs = rng.uniform(0.05, 0.95, count)
    ys = rng.uniform(0.08, 0.92, count)
    rs = rng.uniform(3.5, 8.5, count)
    vys = rng.uniform(0.015, 0.045, count) * speed
    phs = rng.uniform(0, 6.28, count)
    for i in range(count):
        px = ((xs[i] + 0.03 * math.sin(t * 0.7 + phs[i])) % 1.0) * PW
        py = ((ys[i] - t * vys[i]) % 1.0) * PH
        pulse = 0.65 + 0.35 * math.sin(t * 2.2 + phs[i])
        add_radial_glow(frame, px, py, rs[i], colors[i % len(colors)], intensity=alpha * pulse)


def add_letterbox(frame: np.ndarray, bar_h: int = 26, color=(25, 26, 45)):
    if bar_h <= 0:
        return
    frame[:bar_h, :] = color
    frame[H - bar_h:, :] = color


def add_vignette(frame: np.ndarray, strength: float = 0.16):
    if strength <= 0.005:
        return
    key = (W, H)
    if key not in _VIGNETTE_CACHE:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        nx = (xx - W * 0.5) / (W * 0.5)
        ny = (yy - H * 0.5) / (H * 0.5)
        _VIGNETTE_CACHE[key] = np.clip((nx * nx + ny * ny) * 0.5, 0.0, 1.0)
    factor = (1.0 - _VIGNETTE_CACHE[key] * strength)[:, :, None]
    frame[:, :] = np.clip(frame.astype(np.float32) * factor, 0, 255).astype(np.uint8)


def transition_dissolve(f1: np.ndarray, f2: np.ndarray, p: float) -> np.ndarray:
    p = max(0.0, min(1.0, p))
    s = p * p * (3.0 - 2.0 * p)
    return cv2.addWeighted(f1, 1.0 - s, f2, s, 0)


def transition_white_flash(f1: np.ndarray, f2: np.ndarray, p: float,
                           flash_color=(252, 248, 238)) -> np.ndarray:
    p = max(0.0, min(1.0, p))
    white = np.empty_like(f1)
    white[:, :] = flash_color
    if p < 0.45:
        a = (p / 0.45) ** 1.5
        return cv2.addWeighted(f1, 1.0 - a, white, a, 0)
    a = ((1.0 - p) / 0.55) ** 1.5
    return cv2.addWeighted(f2, 1.0 - a, white, a, 0)


def transition_wavy_wipe(f1: np.ndarray, f2: np.ndarray, p: float,
                         direction: str = "lr", edge_color=None,
                         border_color=None) -> np.ndarray:
    """Scale-aware pixelated wavy curtain wipe transition."""
    p = max(0.0, min(1.0, p))
    s = p * p * (3.0 - 2.0 * p)
    out = f1.copy()
    ys_px = np.arange(PH)
    wave_px = np.sin(ys_px * 0.28 + s * 6.0) * 3.0 + np.cos(ys_px * 0.14) * 2.0
    ec1 = edge_color or (250, 248, 242)
    ec2 = (max(0, ec1[0] - 22), max(0, ec1[1] - 24), max(0, ec1[2] - 24))
    bc = border_color or BASE_PAL["outline"]
    bw_thick = max(2, SCALE * 2)
    bw_thin = max(1, SCALE)

    if direction == "lr":
        bound_px = (s * (PW + 24) - 12 + wave_px).astype(int)
        for py in range(PH):
            bx = bound_px[py]
            y0, y1 = py * SCALE, (py + 1) * SCALE
            if bx > 0:
                out[y0:y1, :min(W, bx * SCALE)] = f2[y0:y1, :min(W, bx * SCALE)]
            ex = bx * SCALE
            if 0 <= ex < W:
                e0, e1 = max(0, ex - bw_thick), min(W, ex + bw_thin)
                out[y0:y1, e0:e1] = ec1 if py % 2 == 0 else ec2
                if e0 >= bw_thin:
                    out[y0:y1, max(0, e0 - bw_thin):e0] = bc
    else:
        bound_px = ((1.0 - s) * (PW + 24) - 12 + wave_px).astype(int)
        for py in range(PH):
            bx = bound_px[py]
            y0, y1 = py * SCALE, (py + 1) * SCALE
            if bx < PW:
                out[y0:y1, max(0, bx * SCALE):] = f2[y0:y1, max(0, bx * SCALE):]
            ex = bx * SCALE
            if 0 <= ex < W:
                e0, e1 = max(0, ex - bw_thin), min(W, ex + bw_thick)
                out[y0:y1, e0:e1] = ec1 if py % 2 == 0 else ec2
                if e1 + bw_thin <= W:
                    out[y0:y1, e1:min(W, e1 + bw_thin)] = bc
    return out


# =====================================================================
# Clean Centered Pixel Subtitle Box (Auto-Fit & Wrap for 16:9 / 9:16 / 1:1)
# =====================================================================

def _split_two_lines(text: str) -> list[str]:
    if " " in text.strip():
        parts = text.strip().split()
        if len(parts) >= 2:
            mid = len(text) // 2
            best_i, best_diff = 1, 9999
            cur = 0
            for i in range(1, len(parts)):
                cur += len(parts[i - 1]) + 1
                if abs(cur - mid) < best_diff:
                    best_diff, best_i = abs(cur - mid), i
            return [" ".join(parts[:best_i]), " ".join(parts[best_i:])]
    mid = len(text) // 2
    return [text[:mid], text[mid:]]


def draw_subtitle_box(frame: np.ndarray, text: str, fade_alpha: float = 1.0,
                      theme: str = "light", font_path: str = None,
                      force_native_pixel: bool = False):
    """Draw clean, centered, star-free retro RPG pixel subtitle box with auto-fit & wrap."""
    if not text or fade_alpha <= 0.02:
        return

    cache_key = (text, theme, W, H, font_path, force_native_pixel)
    if cache_key not in _SUB_CACHE:
        if theme == "dark":
            txt_col = (244, 246, 255, 255)
            txt_shd = (18, 20, 34, 220)
            top_c, bot_c = (44, 48, 72), (28, 30, 50)
            border_c, hi_c, low_c = (176, 194, 224, 255), (96, 108, 146, 255), (20, 22, 36, 255)
        else:
            txt_col = (32, 39, 56, 255)
            txt_shd = (255, 255, 255, 200)
            top_c, bot_c = (248, 251, 255), (206, 228, 246)
            border_c, hi_c, low_c = (46, 56, 78, 255), (255, 255, 255, 255), (156, 192, 222, 255)

        pad_x = 20
        max_box_w = W - 36
        max_inner_w = max_box_w - pad_x * 2

        # Step 1: Try single line while stepping down font size to fit canvas width
        rendered_lines = None
        for fsz in (24, 20, 18, 16):
            cand = _render_crisp_text_rgba(text, fsz, txt_col, txt_shd, font_path, force_native_pixel)
            if cand.size[0] <= max_inner_w:
                rendered_lines = [cand]
                break

        # Step 2: If still too wide (e.g. narrow 9:16 portrait), wrap cleanly into 2 centered lines
        if rendered_lines is None:
            two = _split_two_lines(text)
            for fsz in (20, 18, 16, 14):
                c1 = _render_crisp_text_rgba(two[0], fsz, txt_col, txt_shd, font_path, force_native_pixel)
                c2 = _render_crisp_text_rgba(two[1], fsz, txt_col, txt_shd, font_path, force_native_pixel)
                rendered_lines = [c1, c2]
                if max(c1.size[0], c2.size[0]) <= max_inner_w:
                    break

        line_gap = 4
        max_tw = max(im.size[0] for im in rendered_lines)
        total_th = sum(im.size[1] for im in rendered_lines) + line_gap * (len(rendered_lines) - 1)

        box_w = min(max_box_w, ((max_tw + pad_x * 2) // 2) * 2)
        box_h = max(44, ((total_th + 16) // 2) * 2)

        img = Image.new("RGBA", (box_w + 6, box_h + 6), (0, 0, 0, 0))
        px = img.load()
        for y in range(4, box_h + 4):
            for x in range(4, box_w + 4):
                px[x, y] = (18, 22, 36, 95)
        for y in range(box_h):
            ratio = (y / max(1, box_h - 1)) ** 1.3
            r = int(top_c[0] + (bot_c[0] - top_c[0]) * ratio)
            g = int(top_c[1] + (bot_c[1] - top_c[1]) * ratio)
            b = int(top_c[2] + (bot_c[2] - top_c[2]) * ratio)
            for x in range(box_w):
                if x < 2 or x >= box_w - 2 or y < 2 or y >= box_h - 2:
                    px[x, y] = border_c
                elif y == 2 or x == 2:
                    px[x, y] = hi_c
                elif y >= box_h - 4:
                    px[x, y] = low_c
                else:
                    px[x, y] = (r, g, b, 250)

        cur_y = (box_h - total_th) // 2
        for lim in rendered_lines:
            lx = (box_w - lim.size[0]) // 2
            img.alpha_composite(lim, (max(4, lx), max(2, cur_y)))
            cur_y += lim.size[1] + line_gap

        _SUB_CACHE[cache_key] = (np.array(img, dtype=np.uint8), box_w, box_h)

    arr, box_w, box_h = _SUB_CACHE[cache_key]
    ih, iw = arr.shape[:2]
    x0 = (W - box_w) // 2
    y0 = H - box_h - 14
    x1, y1 = min(W, x0 + iw), min(H, y0 + ih)
    sw, sh = x1 - x0, y1 - y0
    if sw <= 0 or sh <= 0:
        return
    src = arr[:sh, :sw]
    a = (src[:, :, 3:4].astype(np.float32) / 255.0) * fade_alpha
    dst = frame[y0:y1, x0:x1].astype(np.float32)
    frame[y0:y1, x0:x1] = np.clip(dst * (1.0 - a) + src[:, :, :3].astype(np.float32) * a, 0, 255).astype(np.uint8)


def draw_pixel_text_hd(frame: np.ndarray, text: str, cx: int, cy: int, size: int = 48,
                       color=(244, 242, 236), shadow=(20, 22, 38), alpha: float = 1.0,
                       align: str = "center", font_path: str = None,
                       force_native_pixel: bool = False):
    if alpha <= 0.01 or not text:
        return
    shd = (*shadow, int(220 * alpha)) if shadow is not None else None
    txt_img = _render_crisp_text_rgba(
        text, size, (*color, int(255 * alpha)), shd,
        font_path=font_path, force_native_pixel=force_native_pixel
    )
    arr = np.array(txt_img, dtype=np.uint8)
    ih, iw = arr.shape[:2]
    x0 = cx - iw // 2 if align == "center" else (cx if align == "left" else cx - iw)
    y0 = cy - ih // 2
    sx0, sy0 = max(0, -x0), max(0, -y0)
    dx0, dy0 = max(0, x0), max(0, y0)
    dx1, dy1 = min(W, x0 + iw), min(H, y0 + ih)
    if dx1 <= dx0 or dy1 <= dy0:
        return
    sub = arr[sy0:sy0 + (dy1 - dy0), sx0:sx0 + (dx1 - dx0)]
    a = sub[:, :, 3:4].astype(np.float32) / 255.0
    dst = frame[dy0:dy1, dx0:dx1].astype(np.float32)
    frame[dy0:dy1, dx0:dx1] = np.clip(dst * (1.0 - a) + sub[:, :, :3].astype(np.float32) * a, 0, 255).astype(np.uint8)


def _fit_text_size(text: str, candidates: tuple[int, ...], max_w: int,
                   font_path: str = None, force_native_pixel: bool = False) -> int:
    for sz in candidates:
        im = _render_crisp_text_rgba(
            text, sz, (255, 255, 255, 255), None,
            font_path=font_path, force_native_pixel=force_native_pixel,
        )
        if im.size[0] <= max_w:
            return sz
    return candidates[-1]


def draw_title_card(frame: np.ndarray, title: str, artist: str = "", subtitle: str = "",
                    alpha: float = 1.0, theme: str = "dark", mode: str = "intro",
                    font_path: str = None, force_native_pixel: bool = False):
    """Draw a cinematic pixel-art intro/outro title card with track metadata.

    Auto-adapts to 16:9, 9:16, and 1:1 canvases and stays safely above the bottom subtitle zone.
    """
    if alpha <= 0.02 or not (title or artist):
        return

    a = float(np.clip(alpha, 0.0, 1.0))
    is_dark = (theme == "dark")
    max_text_w = int(W * 0.80)
    cy = int(H * (0.36 if mode == "intro" else 0.42))

    title_str = (title or "").strip()
    artist_str = (artist or "").strip()
    sub_str = (subtitle or "").strip()

    t_sz = _fit_text_size(title_str or artist_str, (44, 38, 32, 26, 22), max_text_w, font_path, force_native_pixel)
    a_sz = _fit_text_size(artist_str or " ", (22, 18, 16, 14), max_text_w, font_path, force_native_pixel)
    s_sz = _fit_text_size(sub_str or " ", (16, 14), max_text_w, font_path, force_native_pixel)

    # Soft cinematic translucent band sized snugly to actual text metrics
    t_im_w = _render_crisp_text_rgba(title_str or " ", t_sz, (255, 255, 255, 255), None, font_path, force_native_pixel).size[0] if title_str else 0
    a_im_w = _render_crisp_text_rgba(artist_str or " ", a_sz, (255, 255, 255, 255), None, font_path, force_native_pixel).size[0] if artist_str else 0
    s_im_w = _render_crisp_text_rgba(sub_str or " ", s_sz, (255, 255, 255, 255), None, font_path, force_native_pixel).size[0] if sub_str else 0
    content_w = max(t_im_w, a_im_w, s_im_w, 220 if mode == "outro" else 160)
    band_h = int(
        (24 if mode == "outro" else 0)
        + (t_sz * 1.25 + 10 if title_str else 0)
        + 14
        + (a_sz + 10 if artist_str else 0)
        + (s_sz + 10 if sub_str else 0)
        + 36
    )
    band_w = min(W - 64, max(int(W * 0.42), content_w + 84))
    bx0 = (W - band_w) // 2
    by0 = max(20, cy - band_h // 2)
    bx1 = min(W, bx0 + band_w)
    by1 = min(H - 76, by0 + band_h)
    if by1 <= by0 + 20:
        return

    bg_col = np.array([14, 16, 28], dtype=np.float32) if is_dark else np.array([248, 245, 238], dtype=np.float32)
    band_alpha = (0.64 if is_dark else 0.72) * a
    region = frame[by0:by1, bx0:bx1].astype(np.float32)
    frame[by0:by1, bx0:bx1] = np.clip(region * (1.0 - band_alpha) + bg_col * band_alpha, 0, 255).astype(np.uint8)

    # Crisp 2px pixel double-frame border & accent divider lines
    border_col = (218, 224, 244) if is_dark else (32, 38, 54)
    accent_col = (255, 214, 118) if is_dark else (210, 68, 48)
    ba = 0.88 * a
    for (y_s, y_e, x_s, x_e) in [
        (by0, by0 + 2, bx0, bx1),
        (by1 - 2, by1, bx0, bx1),
        (by0, by1, bx0, bx0 + 2),
        (by0, by1, bx1 - 2, bx1),
    ]:
        seg = frame[y_s:y_e, x_s:x_e].astype(np.float32)
        frame[y_s:y_e, x_s:x_e] = np.clip(seg * (1.0 - ba) + np.array(border_col, dtype=np.float32) * ba, 0, 255).astype(np.uint8)

    # Corner pixel accents
    for (cx_p, cy_p) in [(bx0 + 6, by0 + 6), (bx1 - 10, by0 + 6), (bx0 + 6, by1 - 10), (bx1 - 10, by1 - 10)]:
        seg = frame[cy_p:cy_p + 4, cx_p:cx_p + 4].astype(np.float32)
        frame[cy_p:cy_p + 4, cx_p:cx_p + 4] = np.clip(seg * (1.0 - ba) + np.array(accent_col, dtype=np.float32) * ba, 0, 255).astype(np.uint8)

    txt_main = (250, 248, 240) if is_dark else (24, 28, 42)
    txt_sub = (206, 216, 236) if is_dark else (68, 76, 98)
    txt_shd = (12, 14, 24) if is_dark else (255, 255, 255)

    cur_y = by0 + 22
    if mode == "outro":
        draw_pixel_text_hd(
            frame, "THANKS FOR WATCHING", W // 2, cur_y + 6, size=14,
            color=accent_col, shadow=txt_shd, alpha=a * 0.92,
            font_path=font_path, force_native_pixel=force_native_pixel,
        )
        cur_y += 24

    if title_str:
        draw_pixel_text_hd(
            frame, title_str, W // 2, cur_y + t_sz // 2, size=t_sz,
            color=txt_main, shadow=txt_shd, alpha=a,
            font_path=font_path, force_native_pixel=force_native_pixel,
        )
        cur_y += int(t_sz * 1.18) + 8

    # Thin center accent rule
    rule_w = min(band_w - 64, 140)
    rx0, rx1 = W // 2 - rule_w // 2, W // 2 + rule_w // 2
    if cur_y + 2 < by1 - 8:
        seg = frame[cur_y:cur_y + 2, rx0:rx1].astype(np.float32)
        frame[cur_y:cur_y + 2, rx0:rx1] = np.clip(seg * (1.0 - ba) + np.array(accent_col, dtype=np.float32) * ba, 0, 255).astype(np.uint8)
        cur_y += 12

    if artist_str and cur_y + a_sz // 2 < by1 - 6:
        draw_pixel_text_hd(
            frame, artist_str, W // 2, cur_y + a_sz // 2, size=a_sz,
            color=txt_sub, shadow=txt_shd, alpha=a * 0.95,
            font_path=font_path, force_native_pixel=force_native_pixel,
        )
        cur_y += a_sz + 10

    if sub_str and cur_y + s_sz // 2 < by1 - 4:
        draw_pixel_text_hd(
            frame, sub_str, W // 2, cur_y + s_sz // 2, size=s_sz,
            color=accent_col if mode == "intro" else txt_sub, shadow=txt_shd, alpha=a * 0.88,
            font_path=font_path, force_native_pixel=force_native_pixel,
        )


class TimelineRouter:
    """Declarative multi-scene timeline router with built-in transition blending.

    timeline items: (start_sec, scene_fn, transition_type, transition_dur)
    transition_type in {'cut', 'dissolve', 'flash', 'wipe_lr', 'wipe_rl'}
    """

    def __init__(self, timeline: list, wipe_edge_color=None, flash_color=(252, 248, 238)):
        self.timeline = sorted(timeline, key=lambda x: x[0])
        self.wipe_edge_color = wipe_edge_color
        self.flash_color = flash_color

    def render(self, t: float, feat: dict) -> np.ndarray:
        idx = 0
        for i, item in enumerate(self.timeline):
            if t >= item[0]:
                idx = i
            else:
                break
        s_start, fn, tr_type, tr_dur = self.timeline[idx]
        cur = fn(t, t - s_start, feat)
        if idx > 0 and tr_dur > 0.0 and (t - s_start) < tr_dur:
            p_start, p_fn, _, _ = self.timeline[idx - 1]
            prev = p_fn(t, t - p_start, feat)
            p = (t - s_start) / tr_dur
            if tr_type == "dissolve":
                return transition_dissolve(prev, cur, p)
            if tr_type == "flash":
                return transition_white_flash(prev, cur, p, flash_color=self.flash_color)
            if tr_type == "wipe_lr":
                return transition_wavy_wipe(prev, cur, p, direction="lr", edge_color=self.wipe_edge_color)
            if tr_type == "wipe_rl":
                return transition_wavy_wipe(prev, cur, p, direction="rl", edge_color=self.wipe_edge_color)
        return cur
