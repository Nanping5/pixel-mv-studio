#!/usr/bin/env python3
"""Universal audio analyzer for pixel music video production.

Extracts:
1. Exact duration and audio metadata (via ffprobe)
2. BPM & beat phase estimation (re-computes accurate phase when --bpm is overridden)
3. Per-frame (default 30 fps) normalized frequency band energies (low/mid/high/kick)
   saved as an `.npz` file to drive beat-reactive pixel animations
4. Section energy profile & 100ms center-vocal activity profile (covers full duration)
5. Optional short listening chunks with safe step/overlap guards
"""

import argparse
import json
import math
import os
import subprocess
import sys
import numpy as np
from scipy import signal

sys.dont_write_bytecode = True


def probe_audio(audio_path: str) -> dict:
    raw = subprocess.check_output([
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", audio_path
    ])
    data = json.loads(raw)
    a_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if a_stream is None:
        raise RuntimeError(f"No audio stream found in {audio_path}")
    dur = float(data.get("format", {}).get("duration") or a_stream.get("duration") or 0.0)
    return {
        "duration": dur,
        "sample_rate": int(a_stream.get("sample_rate", 44100)),
        "channels": int(a_stream.get("channels", 2)),
        "codec": a_stream.get("codec_name", "unknown"),
        "tags": data.get("format", {}).get("tags", {}),
    }


def decode_stereo_pcm(audio_path: str, sr: int = 22050) -> np.ndarray:
    cmd = [
        "ffmpeg", "-v", "error", "-i", audio_path,
        "-ac", "2", "-ar", str(sr), "-f", "f32le", "-"
    ]
    raw = subprocess.check_output(cmd)
    arr = np.frombuffer(raw, dtype=np.float32)
    n = (len(arr) // 2) * 2
    return arr[:n].reshape(-1, 2)


def _search_best_phase(onset: np.ndarray, t: np.ndarray, fps: float,
                       bpm: float, dur: float, bins: int = 64) -> tuple[float, float]:
    """Find best beat phase offset (in [0, 60/bpm)) for a fixed BPM."""
    seg_s = min(max(0.0, dur * 0.15), max(0.0, dur - 10.0))
    seg_e = min(dur, seg_s + 60.0)
    mask = (t >= seg_s) & (t <= seg_e)
    o_seg = onset[mask]
    if len(o_seg) < 10:
        return 0.0, 0.0
    t0 = float(t[mask][0])
    period = 60.0 / max(30.0, float(bpm))
    best_sc, best_ph = -1.0, 0.0
    for ph in np.linspace(0.0, period, bins, endpoint=False):
        n0 = int(math.ceil((t0 - ph) / period))
        n1 = int(math.floor((seg_e - ph) / period))
        if n1 <= n0:
            continue
        bts = ph + np.arange(n0, n1 + 1) * period
        idx = np.clip(np.round((bts - t0) * fps).astype(int), 0, len(o_seg) - 1)
        sc = float(np.mean(o_seg[idx]))
        if sc > best_sc:
            best_sc, best_ph = sc, float(ph)
    return best_sc, round(best_ph, 4)


def estimate_bpm_and_phase(mono: np.ndarray, sr: int, bpm_min: float = 65.0,
                           bpm_max: float = 175.0, override_bpm: float = None):
    hop = 256
    n_fft = 2048
    f, t, Zxx = signal.stft(mono, fs=sr, nperseg=n_fft, noverlap=n_fft - hop)
    mag = np.abs(Zxx)
    fps = sr / hop

    log_mag = np.log1p(12.0 * mag)
    flux = np.maximum(0.0, np.diff(log_mag, axis=1, prepend=log_mag[:, :1])).mean(axis=0)
    kick = np.mean(mag[(f >= 45) & (f <= 150)], axis=0)
    kick_onset = np.maximum(0.0, np.diff(np.log1p(40.0 * kick), prepend=0.0))

    onset = 0.6 * (flux / (np.std(flux) + 1e-6)) + 0.4 * (kick_onset / (np.std(kick_onset) + 1e-6))
    onset = np.maximum(0.0, onset - np.convolve(onset, np.ones(25) / 25.0, mode="same"))
    dur = len(mono) / sr

    if len(onset) < 40 or np.max(onset) < 1e-5:
        bpm_val = float(override_bpm) if override_bpm else 100.0
        return round(bpm_val, 2), 0.0, [], (f, t, mag, kick_onset)

    ac = np.correlate(onset, onset, mode="full")[len(onset) - 1:]
    min_lag = max(1, int(fps * 60.0 / bpm_max))
    max_lag = min(len(ac) - 1, int(fps * 60.0 / bpm_min))
    candidates = []
    if max_lag > min_lag:
        sub = ac[min_lag:max_lag]
        top_idx = np.argsort(sub)[-6:][::-1] + min_lag
        for lag in top_idx:
            candidates.append((round(60.0 * fps / lag, 2), round(float(ac[lag] / (ac[0] + 1e-9)), 4)))

    if override_bpm is not None:
        _, best_ph = _search_best_phase(onset, t, fps, override_bpm, dur, bins=64)
        return round(float(override_bpm), 2), best_ph, candidates, (f, t, mag, kick_onset)

    coarse_bpm = candidates[0][0] if candidates else 100.0
    best_score, best_bpm, best_phase = -1.0, coarse_bpm, 0.0
    for bpm in np.arange(max(bpm_min, coarse_bpm - 2.5), min(bpm_max, coarse_bpm + 2.5), 0.1):
        sc, ph = _search_best_phase(onset, t, fps, bpm, dur, bins=32)
        if sc > best_score:
            best_score, best_bpm, best_phase = sc, float(bpm), ph

    return round(best_bpm, 2), round(best_phase, 4), candidates, (f, t, mag, kick_onset)


def export_listening_chunks(audio_path: str, duration: float, out_dir: str,
                            chunk_sec: float = 40.0, overlap_sec: float = 3.0):
    chunk_sec = max(5.0, float(chunk_sec))
    overlap_sec = max(0.0, min(float(overlap_sec), chunk_sec * 0.25))
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    cur = 0.0
    idx = 1
    while cur < duration - 0.5:
        end = min(duration, cur + chunk_sec)
        p = os.path.join(out_dir, f"chunk_{idx:02d}_{int(cur):03d}_{int(math.ceil(end)):03d}.mp3")
        subprocess.check_call([
            "ffmpeg", "-v", "error", "-y",
            "-ss", f"{cur:.2f}", "-to", f"{end:.2f}",
            "-i", audio_path, "-ac", "1", "-ar", "24000", "-b:a", "64k", p
        ])
        paths.append({"index": idx, "start": round(cur, 2), "end": round(end, 2), "path": p})
        if end >= duration:
            break
        next_cur = end - overlap_sec
        if next_cur <= cur:
            break
        cur = next_cur
        idx += 1
    return paths


def main():
    ap = argparse.ArgumentParser(description="Analyze audio for pixel MV production.")
    ap.add_argument("audio", help="Path to input audio file (mp3/wav/m4a/flac/etc.)")
    ap.add_argument("-o", "--out-dir", required=True, help="Output directory for features & analysis JSON")
    ap.add_argument("--fps", type=float, default=30.0, help="Target video FPS (default: 30.0)")
    ap.add_argument("--bpm", type=float, default=None, help="Override BPM manually (re-estimates beat phase)")
    ap.add_argument("--export-chunks", action="store_true", help="Export short MP3 chunks for lyric listening")
    ap.add_argument("--chunk-sec", type=float, default=40.0, help="Duration of each listening chunk (min 5.0s)")
    args = ap.parse_args()

    if args.chunk_sec < 5.0:
        raise SystemExit("--chunk-sec must be >= 5.0 seconds.")

    os.makedirs(args.out_dir, exist_ok=True)
    meta = probe_audio(args.audio)
    sr = 22050
    stereo = decode_stereo_pcm(args.audio, sr=sr)
    mono = 0.5 * (stereo[:, 0] + stereo[:, 1])
    side = 0.5 * (stereo[:, 0] - stereo[:, 1])
    dur = len(mono) / sr
    if meta["duration"] <= 0:
        meta["duration"] = dur

    bpm, beat_phase, candidates, (f, t, mag, kick_onset) = estimate_bpm_and_phase(
        mono, sr, override_bpm=args.bpm
    )

    low_e = np.mean(mag[(f >= 40) & (f <= 150)], axis=0)
    mid_e = np.mean(mag[(f >= 250) & (f <= 3400)], axis=0)
    high_e = np.mean(mag[(f >= 5000) & (f <= 10500)], axis=0)

    n_frames = int(math.ceil(meta["duration"] * args.fps))
    t_vid = np.arange(n_frames) / args.fps
    low_f = np.interp(t_vid, t, low_e).astype(np.float32)
    mid_f = np.interp(t_vid, t, mid_e).astype(np.float32)
    high_f = np.interp(t_vid, t, high_e).astype(np.float32)
    kick_f = np.interp(t_vid, t, kick_onset).astype(np.float32)

    beat_period = 60.0 / max(30.0, bpm)
    beats = np.arange(beat_phase, meta["duration"], beat_period)

    npz_path = os.path.join(args.out_dir, "music_features.npz")
    np.savez(
        npz_path,
        fps=args.fps,
        duration=meta["duration"],
        bpm=bpm,
        beat_phase=beat_phase,
        beats=beats,
        low=low_f,
        mid=mid_f,
        high=high_f,
        kick=kick_f,
    )

    rms_all = np.sqrt(np.mean(mag ** 2, axis=0))
    sections = []
    win = 5.0 if meta["duration"] >= 45.0 else 2.0
    s_cur = 0.0
    while s_cur < meta["duration"]:
        s_end = min(meta["duration"], s_cur + win)
        m = (t >= s_cur) & (t < s_end)
        if np.any(m):
            db = float(20.0 * math.log10(float(np.mean(rms_all[m])) + 1e-8))
            sections.append({
                "start": round(s_cur, 2),
                "end": round(s_end, 2),
                "db": round(db, 1),
                "low": round(float(np.mean(low_e[m])), 4),
                "mid": round(float(np.mean(mid_e[m])), 4),
                "high": round(float(np.mean(high_e[m])), 4),
            })
        s_cur = s_end

    # 100ms center-vocal activity profile (ceil ensures trailing fractional second is included)
    b_v, a_v = signal.butter(4, [280.0 / (sr / 2.0), 3400.0 / (sr / 2.0)], btype="band")
    vm = signal.filtfilt(b_v, a_v, mono)
    vs = signal.filtfilt(b_v, a_v, side)
    step = int(0.1 * sr)
    n_bins = max(1, len(mono) // step)
    em = np.array([math.sqrt(float(np.mean(vm[i * step:(i + 1) * step] ** 2))) for i in range(n_bins)])
    es = np.array([math.sqrt(float(np.mean(vs[i * step:(i + 1) * step] ** 2))) for i in range(n_bins)])
    v_iso = np.maximum(0.0, em - 0.75 * es)
    mx = float(np.percentile(v_iso, 96) + 1e-6)
    vocal_timeline = []
    for sec in range(int(math.ceil(meta["duration"]))):
        vals = v_iso[sec * 10:min(len(v_iso), (sec + 1) * 10)]
        if len(vals) == 0:
            continue
        bar = "".join(" .:-=+*#%@"[min(9, int(v / mx * 9))] for v in vals)
        vocal_timeline.append(f"{sec:3d}s |{bar:<10s}|")

    chunks = []
    if args.export_chunks:
        chunks = export_listening_chunks(
            args.audio, meta["duration"], os.path.join(args.out_dir, "chunks"),
            chunk_sec=args.chunk_sec
        )

    summary = {
        "audio_path": os.path.abspath(args.audio),
        "metadata": meta,
        "bpm": bpm,
        "beat_period_sec": round(beat_period, 5),
        "bar_4beats_sec": round(beat_period * 4.0, 5),
        "beat_phase_sec": beat_phase,
        "bpm_candidates": candidates,
        "total_frames": n_frames,
        "fps": args.fps,
        "features_npz": npz_path,
        "energy_profile": sections,
        "chunks": chunks,
    }
    summary_path = os.path.join(args.out_dir, "audio_analysis.json")
    with open(summary_path, "w", encoding="utf-8") as f_out:
        json.dump(summary, f_out, ensure_ascii=False, indent=2)

    vocal_path = os.path.join(args.out_dir, "vocal_activity_100ms.txt")
    with open(vocal_path, "w", encoding="utf-8") as f_out:
        f_out.write("\n".join(vocal_timeline) + "\n")

    print(json.dumps({
        "duration": round(meta["duration"], 3),
        "bpm": bpm,
        "beat_phase_sec": beat_phase,
        "beat_period_sec": round(beat_period, 4),
        "bar_4beats_sec": round(beat_period * 4.0, 4),
        "total_frames": n_frames,
        "features_npz": npz_path,
        "audio_analysis_json": summary_path,
        "vocal_activity_txt": vocal_path,
        "chunks_count": len(chunks),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
