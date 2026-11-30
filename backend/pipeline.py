"""Pure AI-native async pipeline (Direct-to-Queue Background Generation + Device Callback SSE):
Upload Audio & LRC -> AI Autonomous Theme Ideation -> User picks theme / shot_count / aspect
-> Instant FIFO Queue (max 1 active job per device) -> Background AI CodeGen + AST Guard
-> Multiprocessing Render -> Verify Gate -> Prune intermediates (keep only record + MP4 for 2h).
"""

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any
import numpy as np

from .asr import lyrics_list_to_lrc, transcribe_audio_to_lrc
from .code_guard import validate_generated_scenes_code
from .config import (
    ALLOWED_AUDIO_EXTS,
    CLEANUP_INTERVAL_SEC,
    DEFAULT_PIXEL_FONT,
    FILE_TTL_SECONDS,
    JOBS_DIR,
    MAX_AUDIO_DURATION_SEC,
    MAX_UPLOAD_MB,
    RENDER_WORKERS,
    SKILL_SCRIPTS_DIR,
)
from .db import db
from .harness import generate_custom_scenes_with_ai, ideate_themes_with_ai

ASPECT_PRESETS = {
    "16:9": (240, 136, 4),
    "9:16": (136, 240, 4),
    "1:1":  (160, 160, 4),
}

_LRC_META_RE = re.compile(
    r"^(词|曲|作词|作曲|编曲|制作|混音|母带|监制|统筹|出品|发行|OP|SP|企划|宣传|和声|吉他|钢琴|贝斯|鼓|录音|配唱|封面|文案|演唱|歌手|原唱)\s*[:：]|"
    r"未经.*许可|翻录|音乐人|星曜计划|版权|Studio|Music",
    re.IGNORECASE,
)


def parse_lrc_text(lrc_content: str, duration: float) -> list[dict]:
    raw_items: list[tuple[float, str]] = []
    time_re = re.compile(r"\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]")
    for line in lrc_content.splitlines():
        tags = list(time_re.finditer(line))
        if not tags:
            continue
        text = time_re.sub("", line).strip()
        if not text or _LRC_META_RE.search(text):
            continue
        for m in tags:
            mm, ss = int(m.group(1)), int(m.group(2))
            ms = int((m.group(3) or "0").ljust(3, "0")[:3])
            t_sec = round(mm * 60.0 + ss + ms / 1000.0, 2)
            if t_sec < 1.5 and ("-" in text or "—" in text):
                continue
            raw_items.append((t_sec, text))
    raw_items.sort(key=lambda x: x[0])
    lyrics: list[dict] = []
    for i, (st, txt) in enumerate(raw_items):
        if i + 1 < len(raw_items):
            end = round(min(raw_items[i + 1][0] - 0.08, st + 6.5), 2)
        else:
            end = round(min(duration - 0.3, st + 5.0), 2)
        if end <= st + 0.25:
            end = round(min(duration, st + 1.2), 2)
        lyrics.append({"start": st, "end": end, "text": txt, "needs_review": False})
    return lyrics


def compute_waveform_peaks(audio_path: Path, num_bars: int = 120) -> list[float]:
    cmd = ["ffmpeg", "-v", "error", "-i", str(audio_path), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0 or not proc.stdout:
        return [0.2] * num_bars
    samples = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    if len(samples) < num_bars:
        return [0.2] * num_bars
    chunks = np.array_split(np.abs(samples), num_bars)
    peaks = np.array([float(np.percentile(c, 92)) for c in chunks], dtype=np.float32)
    mx = float(np.max(peaks)) or 1.0
    return [round(float(v / mx), 3) for v in peaks]


class StudioPipeline:
    """Single-container async job manager with device-scoped callback SSE, FIFO queue & 2h TTL."""

    def __init__(self):
        self.device_subscribers: dict[str, list[asyncio.Queue]] = {}
        self.render_queue: asyncio.Queue[str] = asyncio.Queue()
        self.queued_ids: list[str] = []
        self.current_job_id: str | None = None
        self._bg_tasks: list[asyncio.Task] = []

    def job_dir(self, job_id: str) -> Path:
        return JOBS_DIR / job_id

    def start_background_workers(self):
        if self._bg_tasks:
            return
        self._bg_tasks.append(asyncio.create_task(self._worker_loop(), name="mv-fifo-worker"))
        self._bg_tasks.append(asyncio.create_task(self._cleanup_loop(), name="ttl-2h-cleaner"))

    async def stop_background_workers(self):
        for t in self._bg_tasks:
            t.cancel()
        self._bg_tasks.clear()

    def subscribe_device(self, device_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self.device_subscribers.setdefault(device_id, []).append(q)
        return q

    def unsubscribe_device(self, device_id: str, q: asyncio.Queue):
        lst = self.device_subscribers.get(device_id, [])
        if q in lst:
            lst.remove(q)

    async def emit_job_event(self, job: dict[str, Any]):
        """Push lightweight live state update / completion callback to all tabs of this device."""
        device_id = job["device_id"]
        payload = {
            "job_id": job["job_id"],
            "title": job.get("title") or job.get("audio_filename"),
            "status": job["status"],
            "progress": job["progress"],
            "queue_position": self.get_queue_position(job["job_id"]),
            "stage": job["stage"],
            "theme_name": job.get("theme_name"),
            "shot_count": job.get("shot_count"),
            "aspect_ratio": job.get("aspect_ratio"),
            "video_url": job.get("video_url"),
            "expires_at": job.get("expires_at"),
            "verify_report": job.get("verify_report"),
            "storyboard": job.get("storyboard"),
            "error": job.get("error"),
        }
        for q in list(self.device_subscribers.get(device_id, [])):
            await q.put(payload)

    def get_queue_position(self, job_id: str) -> int:
        if self.current_job_id == job_id:
            return 0
        try:
            idx = self.queued_ids.index(job_id)
            return idx + (1 if self.current_job_id else 0)
        except ValueError:
            return 0

    def create_and_analyze(
        self,
        device_id: str,
        audio_filename: str,
        audio_bytes: bytes,
        lrc_text: str | None = None,
        *,
        title_override: str | None = None,
        artist_override: str | None = None,
        audio_source: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if len(audio_bytes) > MAX_UPLOAD_MB * 1024 * 1024:
            raise ValueError(f"音频文件超过上限（最大 {MAX_UPLOAD_MB} MB）")

        ext = Path(audio_filename).suffix.lower() or ".mp3"
        if ext not in ALLOWED_AUDIO_EXTS:
            raise ValueError(
                f"不支持的音频格式 {ext}。支持的格式：{', '.join(sorted(ALLOWED_AUDIO_EXTS))}"
            )

        job_id = uuid.uuid4().hex[:10]
        jdir = self.job_dir(job_id)
        jdir.mkdir(parents=True, exist_ok=True)

        audio_path = jdir / f"source_audio{ext}"
        audio_path.write_bytes(audio_bytes)

        analysis_dir = jdir / "audio_analysis"
        res = subprocess.run(
            [sys.executable, str(SKILL_SCRIPTS_DIR / "analyze_audio.py"),
             str(audio_path), "-o", str(analysis_dir), "--fps", "30"],
            capture_output=True, text=True, check=False,
        )
        if res.returncode != 0:
            shutil.rmtree(jdir, ignore_errors=True)
            raise RuntimeError(f"音频分析失败，请确认文件为有效音频格式: {(res.stderr or res.stdout)[:300]}")

        aj = json.loads((analysis_dir / "audio_analysis.json").read_text(encoding="utf-8"))
        duration = float(aj.get("duration") or aj["metadata"]["duration"])
        if duration > MAX_AUDIO_DURATION_SEC:
            shutil.rmtree(jdir, ignore_errors=True)
            raise ValueError(f"音频时长 {duration:.0f}s 超过限制（最长 {int(MAX_AUDIO_DURATION_SEC)}s）")

        # Priority rule:
        # 1. If user uploaded an LRC file (even alongside audio), strictly prefer the uploaded LRC
        #    and skip cloud ASR (saves free quota & honors user-verified timestamps).
        # 2. If only audio was provided, invoke Cloud ASR to transcribe & generate timestamped LRC.
        asr_meta: dict[str, Any] | None = None
        if lrc_text and lrc_text.strip():
            lyrics_source = "uploaded_lrc"
            effective_lrc = lrc_text.strip()
            lyrics = parse_lrc_text(effective_lrc, duration)
            if not lyrics:
                shutil.rmtree(jdir, ignore_errors=True)
                raise ValueError("未在上传的 .LRC 文件中解析到带时间轴的有效歌词，请检查格式（如 [00:15.63] 歌词内容）。")
            normalized_lrc = lyrics_list_to_lrc(lyrics)
        else:
            lyrics_source = "cloud_asr"
            try:
                asr_lrc, asr_meta = transcribe_audio_to_lrc(audio_path, duration=duration)
            except Exception:
                shutil.rmtree(jdir, ignore_errors=True)
                raise
            lyrics = parse_lrc_text(asr_lrc, duration)
            if not lyrics:
                shutil.rmtree(jdir, ignore_errors=True)
                raise ValueError("云端语音识别未解析到带有效时间戳的歌词句，请手动上传 .LRC 或更换清晰人声音频。")
            normalized_lrc = lyrics_list_to_lrc(lyrics)

        (jdir / "lyrics.json").write_text(json.dumps(lyrics, ensure_ascii=False, indent=2), encoding="utf-8")

        waveform = compute_waveform_peaks(audio_path, num_bars=120)
        tags = aj.get("metadata", {}).get("tags", {}) or {}
        stem = Path(audio_filename).stem
        title = (title_override or "").strip() or tags.get("TITLE") or tags.get("title") or stem
        artist = (artist_override or "").strip() or tags.get("ARTIST") or tags.get("artist") or ""
        if not artist and "-" in stem and not title_override:
            parts = [p.strip() for p in stem.split("-", 1)]
            artist, title = parts[0], parts[1]

        try:
            suggested_themes = ideate_themes_with_ai(
                title=title, artist=artist, duration=duration,
                bpm=float(aj["bpm"]), lyrics=lyrics, energy_profile=aj.get("energy_profile", []),
            )
        except Exception:
            shutil.rmtree(jdir, ignore_errors=True)
            raise

        now = round(time.time(), 2)
        job = {
            "job_id": job_id,
            "device_id": device_id,
            "status": "analyzed",
            "progress": 0,
            "stage": (
                "云端 ASR 已生成 LRC 歌词，AI 已自主构思 5 套主题（可先校对歌词再提交生成）"
                if lyrics_source == "cloud_asr"
                else "AI 已自主构思 5 套主题，请选择主题、分镜数与导出比例"
            ),
            "created_at": now,
            "expires_at": round(now + FILE_TTL_SECONDS, 2),
            "files_deleted": False,
            "audio_filename": audio_filename,
            "audio_path": str(audio_path),
            "audio_source": audio_source or {"type": "local_upload", "source": "local"},
            "title": title,
            "artist": artist,
            "duration": round(duration, 2),
            "bpm": aj["bpm"],
            "bpm_candidates": aj.get("bpm_candidates", []),
            "bar_4beats_sec": aj["bar_4beats_sec"],
            "energy_profile": aj.get("energy_profile", []),
            "waveform": waveform,
            "lyrics": lyrics,
            "lrc_text": normalized_lrc,
            "lyrics_source": lyrics_source,
            "asr_meta": asr_meta,
            "suggested_themes": suggested_themes,
            "theme_id": None,
            "theme_name": None,
            "selected_theme": None,
            "shot_count": 16,
            "aspect_ratio": "16:9",
            "subtitle_theme": "dark",
            "crf": 21,
            "storyboard": None,
            "video_url": None,
            "verify_report": None,
            "queue_position": 0,
            "error": None,
        }
        db.upsert_job(job)
        return job

    def update_job_lyrics(self, job_id: str, device_id: str, lrc_text: str) -> dict[str, Any]:
        """Parse and save user-edited LRC text before rendering."""
        job = db.get_job(job_id)
        if not job or job["device_id"] != device_id:
            raise KeyError("工程不存在或无访问权限")
        if job.get("files_deleted"):
            raise ValueError("该工程资源文件已超过 2 小时被自动清理，请重新上传。")
        if job["status"] in ("queued", "generating", "rendering", "verifying"):
            raise ValueError("任务正在生成中，无法修改歌词。")

        raw = (lrc_text or "").strip()
        duration = float(job.get("duration") or 300.0)
        if not raw:
            lyrics: list[dict] = []
            normalized = ""
        else:
            lyrics = parse_lrc_text(raw, duration)
            if not lyrics:
                raise ValueError("未能解析到带时间轴的歌词，请确保每行包含 [MM:SS.xx] 格式时间戳（例如 [00:12.50] 歌词内容）。")
            normalized = lyrics_list_to_lrc(lyrics)

        jdir = self.job_dir(job_id)
        if jdir.is_dir():
            (jdir / "lyrics.json").write_text(json.dumps(lyrics, ensure_ascii=False, indent=2), encoding="utf-8")

        job["lyrics"] = lyrics
        job["lrc_text"] = normalized
        job["lyrics_source"] = "edited_lrc"
        db.upsert_job(job)
        return job

    def _resolve_selected_theme(self, job: dict, theme_id: str, custom_theme: dict | None) -> dict:
        if theme_id == "custom":
            ct = custom_theme or {}
            return {
                "id": "custom",
                "name": (ct.get("name") or "自定义像素主题").strip(),
                "tagline": (ct.get("prompt") or "按用户自定义意象与色彩自主创作").strip(),
                "visual_direction": (ct.get("prompt") or "围绕用户自定义主题与色卡自主设计多元原创像素画面").strip(),
                "subtitle_theme": ct.get("subtitle_theme") or "dark",
                "swatches": [
                    ct.get("sky_top", "#141838"),
                    ct.get("sky_mid", "#462b68"),
                    ct.get("sky_bot", "#e08874"),
                    ct.get("accent", "#5ae8ff"),
                    ct.get("accent2", "#ff5c8a"),
                ],
                "ai_generated": False,
            }
        for t in job.get("suggested_themes") or []:
            if t.get("id") == theme_id:
                return t
        raise ValueError("未找到所选主题，请重新选择或使用自定义主题。")

    async def submit_to_queue(self, job_id: str, device_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate max-1 concurrent job per device, save config, and enqueue for background generation."""
        job = db.get_job(job_id)
        if not job or job["device_id"] != device_id:
            raise KeyError("工程不存在或无访问权限")
        if job.get("files_deleted"):
            raise ValueError("该工程资源文件已超过 2 小时被自动清理，请重新上传。")
        if job["status"] in ("queued", "generating", "rendering", "verifying"):
            job["queue_position"] = self.get_queue_position(job_id)
            return job
        if db.count_active_device_renders(device_id) >= 1:
            raise ValueError("每个设备同时最多并行 1 个视频任务，请等待当前任务完成后再提交。")

        theme = self._resolve_selected_theme(job, payload["theme_id"], payload.get("custom_theme"))

        if payload.get("title") is not None:
            job["title"] = payload["title"]
        if payload.get("artist") is not None:
            job["artist"] = payload["artist"]
        if payload.get("bpm_override"):
            job["bpm_override"] = float(payload["bpm_override"])

        # Apply unsaved edited LRC text if provided inline on submit
        if payload.get("lrc_text") is not None and payload["lrc_text"] != job.get("lrc_text"):
            job = self.update_job_lyrics(job_id, device_id, str(payload["lrc_text"]))

        job["theme_id"] = theme["id"]
        job["theme_name"] = theme["name"]
        job["selected_theme"] = theme
        job["shot_count"] = int(payload.get("shot_count") or 16)
        job["aspect_ratio"] = payload.get("aspect_ratio") or "16:9"
        job["subtitle_theme"] = payload.get("subtitle_theme") or theme.get("subtitle_theme") or "dark"
        job["crf"] = int(payload.get("crf") or 21)

        self.queued_ids.append(job_id)
        pos = self.get_queue_position(job_id)
        job["status"] = "queued"
        job["progress"] = 2
        job["queue_position"] = pos
        job["stage"] = f"已加入后台生成队列（前方还有 {pos} 个任务）" if pos > 0 else "已进入队列，即将启动 AI 自主创作..."
        job["error"] = None
        db.upsert_job(job)

        await self.render_queue.put(job_id)
        await self.emit_job_event(job)
        return job

    async def _broadcast_queue_positions(self):
        for qid in list(self.queued_ids):
            pos = self.get_queue_position(qid)
            j = db.get_job(qid)
            if j and j["status"] == "queued":
                j["queue_position"] = pos
                j["stage"] = f"排队等待中（前方还有 {pos} 个任务）" if pos > 0 else "即将轮到本任务..."
                db.upsert_job(j)
                await self.emit_job_event(j)

    def _fast_smoke_validate(self, job_id: str, scenes_code: str, aspect_ratio: str,
                             subtitle_theme: str, title: str = "", artist: str = "",
                             theme_name: str = "") -> tuple[bool, str]:
        """Render 8 sample frames (~1.5s) to verify runtime safety AND 16-bit visual richness density."""
        jdir = self.job_dir(job_id)
        scenes_path = jdir / "scenes.py"
        smoke_jpg = jdir / "_smoke.jpg"
        scenes_path.write_text(scenes_code, encoding="utf-8")

        pw, ph, sc = ASPECT_PRESETS.get(aspect_ratio, (240, 136, 4))
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        cmd = [
            sys.executable, str(SKILL_SCRIPTS_DIR / "render_mv.py"),
            "--scenes", str(scenes_path),
            "--features", str(jdir / "audio_analysis" / "music_features.npz"),
            "--lyrics", str(jdir / "lyrics.json"),
            "--subtitle-theme", subtitle_theme,
            "--title", title,
            "--artist", artist,
            "--theme-name", theme_name,
            "--pw", str(pw), "--ph", str(ph), "--scale", str(sc),
            "--preview", str(smoke_jpg),
            "--preview-count", "8",
        ]
        if DEFAULT_PIXEL_FONT:
            cmd.extend(["--font", DEFAULT_PIXEL_FONT])
        try:
            res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60, check=False)
        except subprocess.TimeoutExpired:
            return False, "单帧校验超时（>60s），请避免像素级双重 Python 循环（优先用 NumPy 切片或 pixel_engine 内置原语）。"
        if res.returncode != 0:
            smoke_jpg.unlink(missing_ok=True)
            return False, (res.stderr or res.stdout or "unknown error")[-1200:]

        # Visual Density Gate: reject sparse geometric minimalism (empty gradient + single circle/lines)
        density_err = ""
        try:
            import cv2
            img = cv2.imread(str(smoke_jpg))
            if img is not None:
                # Sample 8 tiles from the 3x3 contact grid (480px wide each)
                gh, gw = img.shape[:2]
                cols, rows = 3, 3
                tw, th = gw // cols, gh // rows
                sparse_tiles = 0
                for idx in range(8):
                    r_i, c_i = divmod(idx, cols)
                    tile = img[r_i * th + 28:(r_i + 1) * th - 10, c_i * tw + 6:(c_i + 1) * tw - 6]
                    if tile.size == 0:
                        continue
                    # Downsample to ~logical pixel grid to inspect real art density
                    small = cv2.resize(tile, (120, 68), interpolation=cv2.INTER_AREA)
                    gx = np.abs(np.diff(small.astype(np.int16), axis=1)).mean(axis=2)
                    gy = np.abs(np.diff(small.astype(np.int16), axis=0)).mean(axis=2)
                    edge_ratio = float(((gx[:-1, :] > 12) | (gy[:, :-1] > 12)).mean())
                    # Quantize to 5-bit color buckets to measure palette richness
                    q = (small // 16).reshape(-1, 3)
                    uniq_colors = len(np.unique(q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2]))
                    if edge_ratio < 0.055 or uniq_colors < 12:
                        sparse_tiles += 1
                if sparse_tiles >= 4:
                    density_err = (
                        f"画面视觉密度过低（8 帧抽样中有 {sparse_tiles} 帧过于空旷/单薄，疑似仅有渐变背景+孤立圆或细线）。"
                        "请严格遵循高密度 16-bit 像素工艺：每幕叠加远景(星野/云海/山脉/天际线) + 中景立体建筑/自然/微距纹理(带阴影与高光描边) + 前景树枝/窗棂/粒子框景 + 电影光效。"
                    )
        except Exception:
            pass
        finally:
            smoke_jpg.unlink(missing_ok=True)

        if density_err:
            return False, density_err
        return True, ""

    def _prune_intermediates_keep_mp4(self, job_id: str):
        """After successful completion, keep ONLY output_pixel_mv.mp4 on disk for 2h (drop temp audio/analysis/code)."""
        jdir = self.job_dir(job_id)
        if not jdir.is_dir():
            return
        for child in list(jdir.iterdir()):
            if child.name == "output_pixel_mv.mp4":
                continue
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)

    async def _worker_loop(self):
        while True:
            job_id = await self.render_queue.get()
            if job_id in self.queued_ids:
                self.queued_ids.remove(job_id)
            self.current_job_id = job_id
            await self._broadcast_queue_positions()
            try:
                await self._execute_full_job(job_id)
            finally:
                self.current_job_id = None
                self.render_queue.task_done()
                await self._broadcast_queue_positions()

    async def _execute_full_job(self, job_id: str):
        job = db.get_job(job_id)
        if not job or job.get("files_deleted"):
            return
        jdir = self.job_dir(job_id)
        audio_path = Path(job["audio_path"])
        if not audio_path.is_file():
            return

        try:
            # Optional BPM override recalculation before AI codegen & rendering
            bpm_ov = job.get("bpm_override")
            if bpm_ov and abs(float(bpm_ov) - float(job["bpm"])) > 0.2:
                analysis_dir = jdir / "audio_analysis"
                res = await asyncio.to_thread(
                    subprocess.run,
                    [sys.executable, str(SKILL_SCRIPTS_DIR / "analyze_audio.py"),
                     str(audio_path), "-o", str(analysis_dir), "--fps", "30", "--bpm", str(bpm_ov)],
                    capture_output=True, text=True, check=False,
                )
                if res.returncode == 0:
                    aj = json.loads((analysis_dir / "audio_analysis.json").read_text(encoding="utf-8"))
                    job["bpm"] = aj["bpm"]
                    job["bar_4beats_sec"] = aj["bar_4beats_sec"]

            # Stage 1: AI Autonomous Storyboard & Bespoke Pixel CodeGen (10% -> 36%)
            job["status"] = "generating"
            job["queue_position"] = 0
            job["progress"] = 14
            job["stage"] = f"AI 正在自主构思 {job['shot_count']} 幕原创像素画面并编写渲染引擎..."
            db.upsert_job(job)
            await self.emit_job_event(job)

            shots, scenes_code = await asyncio.to_thread(
                generate_custom_scenes_with_ai,
                title=job["title"],
                artist=job["artist"],
                duration=float(job["duration"]),
                bpm=float(job["bpm"]),
                bar_sec=float(job["bar_4beats_sec"]),
                aspect_ratio=job["aspect_ratio"],
                shot_count=int(job["shot_count"]),
                theme=job["selected_theme"],
                lyrics=job.get("lyrics", []),
                energy_profile=job.get("energy_profile", []),
                variant_idx=0,
                previous_shots_summary=None,
                preview_validator=lambda code: self._fast_smoke_validate(
                    job_id, code, job["aspect_ratio"], job["subtitle_theme"],
                    title=job.get("title", ""), artist=job.get("artist", ""),
                    theme_name=job.get("theme_name", ""),
                ),
            )

            safe_ok, safe_err = validate_generated_scenes_code(scenes_code)
            if not safe_ok:
                raise RuntimeError(f"安全审查拦截: {safe_err}")

            scenes_path = jdir / "scenes.py"
            scenes_path.write_text(scenes_code, encoding="utf-8")
            job["storyboard"] = {
                "theme_id": job["theme_id"],
                "theme_name": job["theme_name"],
                "title": job["title"],
                "artist": job["artist"],
                "shots": shots,
            }

            # Stage 2: Multiprocessing Render MP4 (38% -> 88%)
            workers = RENDER_WORKERS
            job["status"] = "rendering"
            job["progress"] = 38
            job["stage"] = f"原创代码校验通过 · 启动 {workers} 核并行渲染像素帧..."
            db.upsert_job(job)
            await self.emit_job_event(job)

            out_mp4 = jdir / "output_pixel_mv.mp4"
            pw, ph, sc = ASPECT_PRESETS.get(job["aspect_ratio"], (240, 136, 4))
            env = os.environ.copy()
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            cmd = [
                sys.executable, "-u", str(SKILL_SCRIPTS_DIR / "render_mv.py"),
                "--scenes", str(scenes_path),
                "--features", str(jdir / "audio_analysis" / "music_features.npz"),
                "--lyrics", str(jdir / "lyrics.json"),
                "--subtitle-theme", job["subtitle_theme"],
                "--title", job.get("title") or "",
                "--artist", job.get("artist") or "",
                "--theme-name", job.get("theme_name") or "",
                "--pw", str(pw), "--ph", str(ph), "--scale", str(sc),
                "--audio", str(audio_path),
                "--output", str(out_mp4),
                "--workers", str(workers),
                "--crf", str(job.get("crf", 21)),
                "--audio-bitrate", "128k",
            ]
            if DEFAULT_PIXEL_FONT:
                cmd.extend(["--font", DEFAULT_PIXEL_FONT])

            proc = await asyncio.create_subprocess_exec(
                *cmd, env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            chunks_done = 0
            logs = []
            assert proc.stdout is not None
            while True:
                raw = await proc.stdout.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                logs.append(line)
                if "chunk" in line and "done" in line:
                    chunks_done += 1
                    pct = min(88, 40 + int((chunks_done / max(1, workers)) * 48))
                    job["progress"] = pct
                    job["stage"] = f"正在渲染像素帧分片 ({chunks_done}/{workers})..."
                    db.upsert_job(job)
                    await self.emit_job_event(job)

            rc = await proc.wait()
            if rc != 0 or not out_mp4.is_file():
                raise RuntimeError("视频渲染失败:\n" + "\n".join(logs[-10:]))

            # Stage 3: FFmpeg QA Gate (92%)
            job["status"] = "verifying"
            job["progress"] = 92
            job["stage"] = "正在执行 FFmpeg 音画同步与编码门禁校验..."
            db.upsert_job(job)
            await self.emit_job_event(job)

            v_proc = await asyncio.create_subprocess_exec(
                sys.executable, str(SKILL_SCRIPTS_DIR / "verify_mv.py"),
                str(out_mp4), "--audio", str(audio_path),
                env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            v_out, _ = await v_proc.communicate()
            report = json.loads(v_out.decode("utf-8", errors="replace") or "{}")

            # Prune intermediate source/analysis/code files — retain ONLY task record + MP4 for 2 hours
            self._prune_intermediates_keep_mp4(job_id)

            now = round(time.time(), 2)
            job["status"] = "completed"
            job["progress"] = 100
            job["expires_at"] = round(now + FILE_TTL_SECONDS, 2)
            job["stage"] = "视频生成与质检全部完成（成片保留 2 小时后自动清理）"
            job["video_url"] = f"/api/jobs/{job_id}/video?v={int(now * 1000)}"
            job["verify_report"] = report
            db.upsert_job(job)
            await self.emit_job_event(job)

        except Exception as exc:
            job["status"] = "failed"
            job["stage"] = "视频生成失败"
            job["error"] = str(exc)
            db.upsert_job(job)
            await self.emit_job_event(job)

    def sweep_expired_files(self, now_ts: float | None = None) -> int:
        ts = now_ts if now_ts is not None else time.time()
        expired = db.list_expired_with_files(ts)
        cleaned = 0
        for job in expired:
            jdir = self.job_dir(job["job_id"])
            if jdir.exists():
                shutil.rmtree(jdir, ignore_errors=True)
            job["files_deleted"] = True
            job["status"] = "expired"
            job["video_url"] = None
            job["stage"] = "成片文件已满 2 小时自动清理"
            db.upsert_job(job)
            cleaned += 1
        return cleaned

    async def _cleanup_loop(self):
        while True:
            try:
                await asyncio.to_thread(self.sweep_expired_files)
            except Exception:
                pass
            await asyncio.sleep(CLEANUP_INTERVAL_SEC)


pipeline = StudioPipeline()
