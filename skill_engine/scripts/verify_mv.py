#!/usr/bin/env python3
"""Automated QA verification gate for pixel-mv-maker outputs.

Checks:
1. MP4 exists, non-empty, valid H.264 (yuv420p) video + AAC audio, even dimensions
2. Strictly 1 video stream + 1 audio stream (0 embedded subtitle streams)
3. No sidecar subtitle files (.srt/.ass/.ssa/.vtt) in the same directory matching video stem
   (catches exact stem, `stem.lang.srt`, and `stem_*.srt` without false positives on unrelated files)
4. Audio/video/source duration sync within max_drift seconds (default 0.15s)
5. Full ffmpeg decode integrity check (0 errors)
6. Optional 3x3 encoded-frame contact sheet export for visual QA
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import cv2
import numpy as np

sys.dont_write_bytecode = True


def ffprobe_json(path: str) -> dict:
    raw = subprocess.check_output([
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", path
    ])
    return json.loads(raw)


def _is_matching_sidecar(sidecar_filename: str, vid_stem: str) -> bool:
    low = sidecar_filename.lower()
    if not low.endswith((".srt", ".ass", ".ssa", ".vtt")):
        return False
    stem = os.path.splitext(sidecar_filename)[0]
    return (
        stem == vid_stem
        or stem.startswith(vid_stem + ".")
        or stem.startswith(vid_stem + "_")
    )


def main():
    ap = argparse.ArgumentParser(description="Verify exported pixel MV against QA standards.")
    ap.add_argument("video", help="Path to rendered MP4 file")
    ap.add_argument("--audio", required=True, help="Path to source audio file")
    ap.add_argument("--ref-video", default=None, help="Optional reference video to compare FPS & resolution")
    ap.add_argument("--max-drift", type=float, default=0.15, help="Max allowed A/V duration drift in seconds")
    ap.add_argument("--contact-sheet", default=None, help="Optional output path for 3x3 encoded verification JPG")
    args = ap.parse_args()

    errors = []
    warnings = []

    if not os.path.isfile(args.video) or os.path.getsize(args.video) < 1024:
        print(json.dumps({"passed": False, "errors": [f"Missing or empty MP4: {args.video}"]}, indent=2))
        sys.exit(1)

    p_vid = ffprobe_json(args.video)
    p_aud = ffprobe_json(args.audio)

    streams = p_vid.get("streams", [])
    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]
    s_streams = [s for s in streams if s.get("codec_type") == "subtitle"]

    if len(v_streams) != 1:
        errors.append(f"Expected 1 video stream, got {len(v_streams)}")
    if len(a_streams) != 1:
        errors.append(f"Expected 1 audio stream, got {len(a_streams)}")
    if len(s_streams) != 0:
        errors.append(f"Found {len(s_streams)} embedded subtitle stream(s); must be 0 to avoid duplicate subtitles")

    vid_dir = os.path.dirname(os.path.abspath(args.video))
    vid_stem = os.path.splitext(os.path.basename(args.video))[0]
    sidecars = [fn for fn in os.listdir(vid_dir) if _is_matching_sidecar(fn, vid_stem)]
    if sidecars:
        errors.append(f"Sidecar subtitle file(s) detected in output dir (causes duplicate subtitles): {sidecars}")

    v_s = v_streams[0] if v_streams else {}
    a_s = a_streams[0] if a_streams else {}

    if v_s.get("codec_name") != "h264":
        errors.append(f"Video codec must be h264, got {v_s.get('codec_name')}")
    if v_s.get("pix_fmt") != "yuv420p":
        errors.append(f"Pixel format must be yuv420p for broad compatibility, got {v_s.get('pix_fmt')}")
    if a_s.get("codec_name") != "aac":
        errors.append(f"Audio codec must be aac, got {a_s.get('codec_name')}")

    vw, vh = int(v_s.get("width") or 0), int(v_s.get("height") or 0)
    if vw <= 0 or vh <= 0 or (vw % 2 != 0) or (vh % 2 != 0):
        errors.append(f"Video dimensions must be positive even integers, got {vw}x{vh}")

    v_dur = float(v_s.get("duration") or p_vid.get("format", {}).get("duration") or 0.0)
    a_dur = float(a_s.get("duration") or 0.0)
    src_dur = float(p_aud.get("format", {}).get("duration") or 0.0)

    va_delta = abs(v_dur - a_dur)
    src_delta = abs(v_dur - src_dur)
    if va_delta > args.max_drift:
        errors.append(f"Video/audio stream duration mismatch: {va_delta:.3f}s > {args.max_drift:.3f}s")
    if src_delta > args.max_drift:
        errors.append(f"Video/source-audio duration mismatch: {src_delta:.3f}s > {args.max_drift:.3f}s")

    if args.ref_video and os.path.isfile(args.ref_video):
        p_ref = ffprobe_json(args.ref_video)
        rv = next((s for s in p_ref.get("streams", []) if s.get("codec_type") == "video"), {})
        if rv:
            if rv.get("width") != vw or rv.get("height") != vh:
                warnings.append(f"Resolution {vw}x{vh} differs from ref {rv.get('width')}x{rv.get('height')}")
            if rv.get("r_frame_rate") != v_s.get("r_frame_rate"):
                warnings.append(f"FPS {v_s.get('r_frame_rate')} differs from ref {rv.get('r_frame_rate')}")

    dec = subprocess.run(["ffmpeg", "-v", "error", "-i", args.video, "-f", "null", "-"],
                         capture_output=True, text=True)
    if dec.returncode != 0 or dec.stderr.strip():
        errors.append(f"FFmpeg decode integrity error: {dec.stderr.strip() or dec.returncode}")

    sheet_path = None
    if args.contact_sheet and v_dur > 0.5:
        os.makedirs(os.path.dirname(os.path.abspath(args.contact_sheet)), exist_ok=True)
        with tempfile.TemporaryDirectory() as td:
            tiles = []
            for frac in np.linspace(0.05, 0.94, 9):
                sec = float(v_dur * frac)
                png = os.path.join(td, f"f_{sec:.2f}.png")
                subprocess.check_call([
                    "ffmpeg", "-v", "error", "-y", "-ss", f"{sec:.3f}",
                    "-i", args.video, "-frames:v", "1", png
                ])
                im = cv2.imread(png)
                if im is None:
                    errors.append(f"Failed to decode frame at {sec:.2f}s")
                    continue
                th = cv2.resize(im, (480, int(round(480 * im.shape[0] / im.shape[1]))), interpolation=cv2.INTER_AREA)
                cv2.putText(th, f"{sec:05.1f}s", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (15, 15, 15), 3)
                cv2.putText(th, f"{sec:05.1f}s", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 1)
                tiles.append(th)
            if len(tiles) == 9:
                grid = np.vstack([np.hstack(tiles[r * 3:(r + 1) * 3]) for r in range(3)])
                cv2.imwrite(args.contact_sheet, grid, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
                sheet_path = os.path.abspath(args.contact_sheet)

    report = {
        "passed": len(errors) == 0,
        "video": os.path.abspath(args.video),
        "size_mb": round(os.path.getsize(args.video) / (1024 * 1024), 2),
        "resolution": f"{vw}x{vh}",
        "fps": v_s.get("r_frame_rate"),
        "pix_fmt": v_s.get("pix_fmt"),
        "audio_codec": a_s.get("codec_name"),
        "durations": {"video": round(v_dur, 3), "audio": round(a_dur, 3), "source": round(src_dur, 3)},
        "sync_delta_sec": {"v_vs_a": round(va_delta, 3), "v_vs_src": round(src_delta, 3)},
        "streams": {"video": len(v_streams), "audio": len(a_streams), "subtitle": len(s_streams)},
        "contact_sheet": sheet_path,
        "warnings": warnings,
        "errors": errors,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
