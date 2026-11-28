#!/usr/bin/env python3
"""Universal multiprocessing renderer & preview contact-sheet builder for pixel-mv-maker.

Loads any song project's `scenes.py` (exposing `build_router()` or `render_frame(t, feat)`)
and optional `lyrics.json`, validates frame dimensions/dtype, renders crisp integer-scaled
pixel frames in parallel, and muxes a clean H.264 + AAC MP4 with NO duplicate subtitles.
"""

import argparse
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
import cv2
import numpy as np

sys.dont_write_bytecode = True

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if THIS_DIR not in sys.path:
    sys.path.insert(0, THIS_DIR)

import pixel_engine as pe

_G_STATE = {}


def _load_scene_module(scenes_path: str):
    spec = importlib.util.spec_from_file_location("user_mv_scenes", os.path.abspath(scenes_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load scenes module: {scenes_path}")
    mod = importlib.util.module_from_spec(spec)
    scenes_dir = os.path.dirname(os.path.abspath(scenes_path))
    if scenes_dir not in sys.path:
        sys.path.insert(0, scenes_dir)
    spec.loader.exec_module(mod)
    return mod


def _load_lyrics(lyrics_path: str, include_unverified: bool = False):
    if not lyrics_path or not os.path.isfile(lyrics_path):
        return [], 0
    with open(lyrics_path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    items = raw.get("lyrics", raw) if isinstance(raw, dict) else raw
    parsed = []
    skipped = 0
    for it in items:
        if (not include_unverified) and bool(it.get("needs_review", False)):
            skipped += 1
            continue
        s = float(it["start"])
        e = float(it["end"])
        txt = str(it.get("text", "")).strip()
        if txt and e > s:
            parsed.append((s, e, txt))
    return sorted(parsed, key=lambda x: x[0]), skipped


def _init_worker(cfg: dict):
    global _G_STATE
    pe.configure_canvas(cfg["pw"], cfg["ph"], cfg["scale"])
    if cfg.get("font"):
        os.environ["PIXEL_MV_FONT"] = cfg["font"]

    d = np.load(cfg["features_npz"])
    low = d["low"].astype(np.float32)
    mid = d["mid"].astype(np.float32)
    high = d["high"].astype(np.float32)
    kick = d["kick"].astype(np.float32)

    low = np.clip(low / (np.percentile(low, 96) + 1e-6), 0.0, 1.0)
    mid = np.clip(mid / (np.percentile(mid, 96) + 1e-6), 0.0, 1.0)
    high = np.clip(high / (np.percentile(high, 96) + 1e-6), 0.0, 1.0)
    kick = np.clip(kick / (np.percentile(kick, 96) + 1e-6), 0.0, 1.0)

    mod = _load_scene_module(cfg["scenes_py"])
    if hasattr(mod, "build_router"):
        router = mod.build_router()
        render_fn = router.render
    elif hasattr(mod, "render_frame"):
        render_fn = mod.render_frame
    else:
        raise RuntimeError("scenes.py must define either `build_router()` or `render_frame(t, feat)`.")

    lyrics, skipped = _load_lyrics(cfg.get("lyrics_json"), cfg.get("include_unverified", False))
    _G_STATE = {
        "cfg": cfg,
        "fps": float(d["fps"]),
        "duration": float(d["duration"]),
        "bpm": float(d["bpm"]),
        "beat_period": 60.0 / max(30.0, float(d["bpm"])),
        "beat_phase": float(d["beat_phase"]),
        "low": low,
        "mid": mid,
        "high": high,
        "kick": kick,
        "n": len(low),
        "lyrics": lyrics,
        "skipped_unverified": skipped,
        "render_fn": render_fn,
    }


def _get_feat(frame_idx: int) -> dict:
    st = _G_STATE
    idx = min(max(0, frame_idx), st["n"] - 1)
    t = frame_idx / st["fps"]
    bpos = ((t - st["beat_phase"]) % st["beat_period"]) / st["beat_period"]
    beat_pulse = math.exp(-5.0 * bpos)
    return {
        "t": t,
        "frame_idx": frame_idx,
        "duration": st["duration"],
        "bpm": st["bpm"],
        "beat_pulse": beat_pulse,
        "low": float(st["low"][idx]),
        "mid": float(st["mid"][idx]),
        "high": float(st["high"][idx]),
        "kick": float(st["kick"][idx]),
    }


def _validate_frame(frame: np.ndarray):
    if not isinstance(frame, np.ndarray):
        raise TypeError(f"Scene must return a numpy.ndarray, got {type(frame).__name__}")
    expected = (pe.H, pe.W, 3)
    if frame.shape != expected:
        raise ValueError(
            f"Scene returned frame shape {frame.shape}, expected {expected}. "
            f"Did you forget to call pe.upscale_pixel_canvas(canvas)?"
        )
    if frame.dtype != np.uint8:
        raise ValueError(f"Scene returned frame dtype {frame.dtype}, expected uint8.")


def _render_composed_frame(frame_idx: int, validate: bool = False) -> np.ndarray:
    st = _G_STATE
    feat = _get_feat(frame_idx)
    t = feat["t"]
    frame = st["render_fn"](t, feat)
    if validate:
        _validate_frame(frame)

    cfg = st["cfg"]
    dur = st["duration"]
    title = (cfg.get("title") or "").strip()
    artist = (cfg.get("artist") or "").strip()
    theme_label = (cfg.get("theme_name") or "").strip()
    sub_theme = cfg.get("subtitle_theme", "light")
    font_path = cfg.get("font")
    native_px = cfg.get("native_pixel_font", False)

    # Deterministic cinematic pixel-art intro & outro track metadata cards
    if title or artist:
        first_lyric_t = st["lyrics"][0][0] if st["lyrics"] else 8.0
        intro_start = 0.45
        intro_end = min(5.6, max(3.6, first_lyric_t - 0.35))
        if intro_start <= t <= intro_end:
            ia = min(1.0, (t - intro_start) / 0.55) * min(1.0, (intro_end - t) / 0.65)
            intro_sub = f"THEME // {theme_label}" if theme_label else ""
            pe.draw_title_card(
                frame, title=title, artist=artist, subtitle=intro_sub,
                alpha=ia, theme=sub_theme, mode="intro",
                font_path=font_path, force_native_pixel=native_px,
            )

        outro_dur = min(5.2, max(3.4, dur * 0.06))
        outro_start = max(intro_end + 1.0, dur - outro_dur)
        outro_end = max(outro_start + 1.5, dur - 0.35)
        if dur >= 12.0 and outro_start <= t <= outro_end:
            oa = min(1.0, (t - outro_start) / 0.65) * min(1.0, (outro_end - t) / 0.85)
            outro_sub = theme_label if theme_label else "PIXEL MV STUDIO"
            pe.draw_title_card(
                frame, title=title, artist=artist, subtitle=outro_sub,
                alpha=oa, theme=sub_theme, mode="outro",
                font_path=font_path, force_native_pixel=native_px,
            )

    for s, e, txt in st["lyrics"]:
        if s <= t <= e:
            fa = min(1.0, (t - s) / 0.08) * min(1.0, (e - t) / 0.08)
            pe.draw_subtitle_box(
                frame, txt, fade_alpha=fa,
                theme=sub_theme,
                font_path=font_path,
                force_native_pixel=native_px,
            )
            break

    # Subtle cinematic fade-in (0.4s) & fade-out (0.9s) at track edges
    if t < 0.40:
        frame = np.clip(frame.astype(np.float32) * (t / 0.40), 0, 255).astype(np.uint8)
    elif dur - t < 0.90:
        fade = max(0.0, (dur - t) / 0.90)
        frame = np.clip(frame.astype(np.float32) * fade, 0, 255).astype(np.uint8)
    return frame


def _render_chunk(args):
    cid, start_f, end_f, out_path, cfg = args
    if not _G_STATE:
        _init_worker(cfg)
    fps = _G_STATE["fps"]
    cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{pe.W}x{pe.H}", "-pix_fmt", "rgb24", "-r", str(fps),
        "-i", "-",
        "-c:v", "libx264", "-preset", "slow", "-tune", "animation",
        "-crf", str(cfg["crf"]),
        "-g", "150", "-bf", "5",
        "-x264-params", "aq-mode=2:deblock=-1,-1",
        "-pix_fmt", "yuv420p", "-colorspace", "bt709",
        "-color_primaries", "bt709", "-color_trc", "bt709",
        "-movflags", "+faststart",
        out_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for idx_i, fi in enumerate(range(start_f, end_f)):
            fr = _render_composed_frame(fi, validate=(idx_i == 0))
            proc.stdin.write(fr.tobytes())
    finally:
        if proc.stdin:
            proc.stdin.close()
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"Chunk {cid} ffmpeg failed with exit code {ret}")
    return cid, end_f - start_f, out_path


def _ffmpeg_concat_escape(path: str) -> str:
    """Cross-platform path escaping for FFmpeg concat demuxer (Windows backslashes & single quotes)."""
    return path.replace("\\", "/").replace("'", "'\\''")


def run_preview(cfg: dict, preview_out: str, count: int = 12):
    _init_worker(cfg)
    dur = _G_STATE["duration"]
    fps = _G_STATE["fps"]
    if _G_STATE["skipped_unverified"] > 0:
        print(f"Note: skipped {_G_STATE['skipped_unverified']} lyric line(s) marked needs_review=true.")
    os.makedirs(os.path.dirname(os.path.abspath(preview_out)), exist_ok=True)

    times = np.linspace(dur * 0.03, dur * 0.96, count)
    tiles = []
    for idx_i, sec in enumerate(times):
        fi = int(round(float(sec) * fps))
        fr = _render_composed_frame(fi, validate=(idx_i == 0))
        bgr = cv2.cvtColor(fr, cv2.COLOR_RGB2BGR)
        th = cv2.resize(bgr, (480, int(round(480 * pe.H / pe.W))), interpolation=cv2.INTER_AREA)
        cv2.putText(th, f"{sec:05.1f}s", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (15, 15, 15), 3)
        cv2.putText(th, f"{sec:05.1f}s", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 1)
        tiles.append(th)

    cols = 4 if count >= 12 else 3
    rows_n = math.ceil(len(tiles) / cols)
    blank = np.zeros_like(tiles[0])
    while len(tiles) < cols * rows_n:
        tiles.append(blank)
    grid = np.vstack([np.hstack(tiles[r * cols:(r + 1) * cols]) for r in range(rows_n)])
    cv2.imwrite(preview_out, grid, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    print(f"Preview contact sheet ({count} frames) saved -> {preview_out}")


def run_render(cfg: dict, audio_path: str, output_mp4: str, workers: int = 4):
    _init_worker(cfg)
    dur = _G_STATE["duration"]
    fps = _G_STATE["fps"]
    if _G_STATE["skipped_unverified"] > 0:
        print(f"Note: skipped {_G_STATE['skipped_unverified']} lyric line(s) marked needs_review=true.")
    total_frames = int(math.ceil(dur * fps))
    workers = max(1, min(workers, total_frames))

    os.makedirs(os.path.dirname(os.path.abspath(output_mp4)), exist_ok=True)
    tmp_dir = tempfile.mkdtemp(prefix="pixel_mv_chunks_")
    t0 = time.time()
    try:
        chunk_size = math.ceil(total_frames / workers)
        tasks = []
        for ci in range(workers):
            sf = ci * chunk_size
            ef = min(total_frames, (ci + 1) * chunk_size)
            if sf >= ef:
                break
            tasks.append((ci, sf, ef, os.path.join(tmp_dir, f"part_{ci:02d}.mp4"), cfg))

        print(f"Rendering {total_frames} frames ({dur:.2f}s @ {fps}fps, {pe.W}x{pe.H}) with {len(tasks)} workers...")
        parts = [None] * len(tasks)
        if len(tasks) == 1:
            cid, nf, p = _render_chunk(tasks[0])
            parts[cid] = p
        else:
            with ProcessPoolExecutor(max_workers=len(tasks)) as ex:
                for cid, nf, p in ex.map(_render_chunk, tasks):
                    parts[cid] = p
                    print(f"  chunk {cid:02d} done ({nf} frames) [{time.time() - t0:.1f}s]")

        concat_txt = os.path.join(tmp_dir, "concat.txt")
        with open(concat_txt, "w", encoding="utf-8") as f:
            for p in parts:
                f.write(f"file '{_ffmpeg_concat_escape(p)}'\n")

        mux_cmd = [
            "ffmpeg", "-v", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", concat_txt,
            "-i", audio_path,
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", cfg.get("audio_bitrate", "128k"), "-ar", "44100",
            "-movflags", "+faststart",
            "-shortest",
            output_mp4,
        ]
        subprocess.check_call(mux_cmd)
        print(f"Rendered final MP4 -> {output_mp4} in {time.time() - t0:.1f}s")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description="Render a pixel-art music video from scenes.py + audio features.")
    ap.add_argument("--scenes", required=True, help="Path to song-specific scenes.py")
    ap.add_argument("--features", required=True, help="Path to music_features.npz from analyze_audio.py")
    ap.add_argument("--lyrics", default=None, help="Optional path to lyrics.json")
    ap.add_argument("--audio", default=None, help="Path to original audio (required for --output)")
    ap.add_argument("--output", default=None, help="Output MP4 path")
    ap.add_argument("--preview", default=None, help="Output preview contact-sheet JPG path")
    ap.add_argument("--preview-count", type=int, default=12, help="Number of preview frames (default: 12)")
    ap.add_argument("--pw", type=int, default=240, help="Logical pixel width (default: 240)")
    ap.add_argument("--ph", type=int, default=136, help="Logical pixel height (default: 136)")
    ap.add_argument("--scale", type=int, default=4, help="Integer upscale factor (default: 4 -> 960x544)")
    ap.add_argument("--crf", type=int, default=21, help="H.264 CRF quality (default: 21 with animation tune)")
    ap.add_argument("--audio-bitrate", default="128k", help="AAC audio bitrate (default: 128k)")
    ap.add_argument("--title", default="", help="Track title for cinematic intro/outro cards")
    ap.add_argument("--artist", default="", help="Track artist for cinematic intro/outro cards")
    ap.add_argument("--theme-name", default="", help="Visual theme subtitle for intro/outro cards")
    ap.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 4), help="Parallel worker count")
    ap.add_argument("--subtitle-theme", choices=["light", "dark"], default="light")
    ap.add_argument("--font", default=None, help="Optional explicit path to a TTF/OTF/TTC font")
    ap.add_argument("--native-pixel-font", action="store_true",
                    help="Treat --font as a native bitmap pixel font (skip 2x binarization)")
    ap.add_argument("--include-unverified", action="store_true",
                    help="Also render lyric entries marked needs_review=true (default: skipped)")
    args = ap.parse_args()

    cfg = {
        "scenes_py": os.path.abspath(args.scenes),
        "features_npz": os.path.abspath(args.features),
        "lyrics_json": os.path.abspath(args.lyrics) if args.lyrics else None,
        "pw": args.pw,
        "ph": args.ph,
        "scale": args.scale,
        "crf": args.crf,
        "audio_bitrate": args.audio_bitrate,
        "title": args.title,
        "artist": args.artist,
        "theme_name": args.theme_name,
        "subtitle_theme": args.subtitle_theme,
        "font": os.path.abspath(args.font) if args.font else None,
        "native_pixel_font": args.native_pixel_font,
        "include_unverified": args.include_unverified,
    }

    if args.preview:
        run_preview(cfg, args.preview, count=args.preview_count)
    if args.output:
        if not args.audio:
            raise SystemExit("--audio is required when --output is specified.")
        run_render(cfg, args.audio, args.output, workers=args.workers)
    if not args.preview and not args.output:
        raise SystemExit("Specify --preview <jpg> and/or --output <mp4>.")


if __name__ == "__main__":
    main()
