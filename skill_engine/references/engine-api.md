# `pixel_engine.py` API Reference & High-Density Template

When `render_mv.py` loads your song-specific `scenes.py`, `<SKILL_DIR>/scripts` is automatically added to `sys.path`, so you can simply write:

```python
import pixel_engine as pe
```

---

## 1. Canvas Globals & Basic Primitives (Logical Pixel Space: `pe.PW × pe.PH`)

Default logical canvas is `240 × 136` upscaled `4×` to `960 × 544` (supports 9:16 via `--pw 136 --ph 240 --scale 4` -> `544×960`, or 1:1 via `--pw 160 --ph 160 --scale 4` -> `640×640`).

| Function | Signature / Purpose |
|---|---|
| `pe.new_canvas(color=(25, 26, 45))` | Create a fresh `(pe.PH, pe.PW, 3)` `uint8` RGB canvas. |
| `pe.lerp_color(c1, c2, t)` | Linear RGB color interpolation (`t` in `[0, 1]`). |
| `pe.dither_vgrad(canvas, y0, y1, stops, x0=0, x1=None)` | Bayer 4×4 ordered dithering vertical gradient. `stops = [(0.0, rgb0), (0.6, rgb1), (1.0, rgb2)]`. |
| `pe.fill_rect(canvas, x, y, w, h, color, border=None)` | Crisp pixel rectangle with optional 1px outline. |
| `pe.blend_rect(canvas, x, y, w, h, color, alpha)` | Semi-transparent pixel rectangle (glass reflections, sunbeam shafts, shadows). |
| `pe.put_px(canvas, x, y, color)` | Set single logical pixel safely (auto-clipped). |
| `pe.draw_circle_px(canvas, cx, cy, r, color, border=None)` | Crisp pixel circle with optional 1px border. |
| `pe.draw_line_px(canvas, x0, y0, x1, y1, color)` | Bresenham crisp pixel line. |
| `pe.draw_star_px(canvas, cx, cy, size, color, core=(255,250,220))` | Retro cross/diamond pixel star. |
| `pe.draw_cloud_px(canvas, cx, cy, scale=1, color=..., shade=...)` | Simple retro pixel cloud. |
| `pe.draw_tree_px(canvas, cx, base_y, season="summer", size=1, sway=0.0)` | Multi-tone pixel tree (`summer / autumn / spring / winter`). |
| `pe.draw_skyline_px(canvas, y_base, offset_x=0.0, night=True, seed=42, base_col=None, hi_col=None, win_col=None)` | Seamless full-width scrolling pixel cityscape. |

---

## 2. High-Density 16-Bit Environmental & Scenic Primitives (Character-Free Friendly)

Use these layered helpers to build rich, cinema-grade landscapes, waterscapes, and macro mechanical scenes without relying on repetitive character sprites:

| Function | Signature / Purpose |
|---|---|
| `pe.draw_starfield_px(canvas, t, y_max=None, count=34, seed=10, col_a=..., col_b=...)` | Twinkling multi-tone pixel starfield across upper sky. |
| `pe.draw_rich_cloud_px(canvas, cx, cy, w=56, h=14, top_col=..., mid_col=..., bot_col=..., seed=1)` | Volumetric 3-tone 16-bit shaded pixel cloud. |
| `pe.draw_mountain_range_px(canvas, base_y, amp=28.0, freq=0.035, phase=0.5, col_body=..., col_hi=..., col_snow=None, snow_line=0.62, offset_x=0.0)` | Jagged parallax pixel mountain range with directional ridge lighting & optional snow caps. |
| `pe.draw_ocean_waves_px(canvas, t, y_start=74, layers=3, colors=None, foam_col=..., amp=6.0)` | Multi-layered surging pixel ocean swells with animated whitecap foam. |
| `pe.draw_water_reflection_px(canvas, cx, y_start, y_end=None, t=0.0, color=..., base_w=12)` | Shimmering horizontal moon/sun reflection bands on lakes or seas. |
| `pe.draw_branch_px(canvas, x0, y0, length, angle, thickness=3, depth=3, color=..., hi_col=None)` | Recursive organic pixel branches for dramatic foreground depth framing. |
| `pe.draw_gear_px(canvas, cx, cy, r_out=18, r_in=5, teeth=10, angle=0.0, col_main=..., col_hi=..., col_sh=..., hole_col=...)` | Detailed rotating pixel cogwheel (music boxes, steampunk, clocktowers, sci-fi). |

---

## 3. Upscaling & Full-Resolution Atmospheric Post Layers (`pe.W × pe.H`)

Always upscale the logical canvas before applying post-processing and returning from your scene function:

```python
frame = pe.upscale_pixel_canvas(canvas)
```

| Function | Signature / Purpose |
|---|---|
| `pe.upscale_pixel_canvas(canvas)` | Strict integer `INTER_NEAREST` upscale to `(pe.H, pe.W, 3)`. **Required before returning.** |
| `pe.add_radial_glow(frame, px_x, px_y, radius_px, color, intensity=0.5)` | Additive soft bloom in logical coordinates `(px_x, px_y)`. |
| `pe.add_sunbeams(frame, t, intensity=0.22, color=(255,232,168), origin_x=0.15)` | Aspect-ratio-adaptive diagonal light shafts. |
| `pe.add_bokeh_particles(frame, t, count=14, seed=1, colors=None, alpha=0.32, speed=1.0)` | Floating soft bokeh lights. |
| `pe.add_letterbox(frame, bar_h=26, color=(25,26,45))` | Cinematic top/bottom bars. |
| `pe.add_vignette(frame, strength=0.16)` | Subtle edge darkening. |
| `pe.draw_pixel_text_hd(frame, text, cx, cy, size=48, color=..., shadow=..., alpha=1.0, align="center")` | Crisp pixel title/card text in full-res pixel coords `(cx, cy)`. |

---

## 4. Declarative Timeline & Transitions

`pe.TimelineRouter(timeline, wipe_edge_color=None, flash_color=(252, 248, 238))`

Each entry in `timeline` is `(start_sec, scene_fn, transition_type, transition_dur)`:
- `scene_fn(t: float, local_t: float, feat: dict) -> np.ndarray`
- `transition_type`: `"cut"` | `"dissolve"` | `"flash"` | `"wipe_lr"` | `"wipe_rl"`
- `feat` keys: `t`, `frame_idx`, `duration`, `bpm`, `beat_pulse` (0..1), `low`, `mid`, `high`, `kick` (0..1).

---

## 5. Minimal High-Density Scenic `scenes.py` Template

```python
import math
import pixel_engine as pe


def scene_clockwork_intro(t, local_t, feat):
    c = pe.new_canvas((18, 12, 24))
    pe.dither_vgrad(c, 0, pe.PH, [(0.0, (20, 12, 26)), (0.55, (48, 18, 36)), (1.0, (16, 10, 20))])
    pe.draw_gear_px(c, 186, 82, r_out=24, r_in=6, teeth=12, angle=t * 0.6)
    pe.draw_gear_px(c, 148, 98, r_out=14, r_in=4, teeth=9, angle=-t * 0.95)
    frame = pe.upscale_pixel_canvas(c)
    pe.add_radial_glow(frame, 186, 82, 34, (255, 206, 122), 0.35 + 0.15 * feat["beat_pulse"])
    pe.draw_pixel_text_hd(frame, "MY TRACK", pe.W // 2, 72, size=56)
    return frame


def scene_alpine_lake(t, local_t, feat):
    c = pe.new_canvas((20, 32, 58))
    pe.dither_vgrad(c, 0, 76, [(0.0, (16, 28, 54)), (0.6, (52, 82, 122)), (1.0, (198, 212, 196))])
    pe.draw_starfield_px(c, t, y_max=48, count=28, seed=7)
    pe.draw_circle_px(c, 168, 26, 11, (242, 246, 228))
    pe.draw_rich_cloud_px(c, int((52 + t * 2) % 260), 28, w=56, h=14)
    pe.draw_mountain_range_px(c, 76, amp=26, col_body=(38, 56, 88), col_hi=(68, 96, 134), col_snow=(226, 238, 250))
    pe.dither_vgrad(c, 76, pe.PH, [(0.0, (66, 98, 134)), (1.0, (16, 26, 48))])
    pe.draw_water_reflection_px(c, 168, 78, pe.PH - 4, t=t)
    pe.draw_branch_px(c, -2, 86, 36, -0.45, thickness=3, depth=3, color=(16, 18, 32))
    frame = pe.upscale_pixel_canvas(c)
    pe.add_radial_glow(frame, 168, 26, 30, (226, 240, 214), 0.4 + 0.15 * feat["beat_pulse"])
    pe.add_sunbeams(frame, t, intensity=0.2, color=(216, 236, 255), origin_x=0.7)
    return frame


def build_router():
    return pe.TimelineRouter([
        (0.0,  scene_clockwork_intro, "cut",     0.0),
        (10.0, scene_alpine_lake,     "wipe_lr", 0.65),
    ])
```
