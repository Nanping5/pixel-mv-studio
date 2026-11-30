"""FastAPI application for asynchronous AI-native Pixel MV Studio (device-bound, no login)."""

import asyncio
import json
import re
from contextlib import asynccontextmanager
from fastapi import FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .config import (
    ASR_ENABLED,
    ASR_MAX_FILE_MB,
    ASR_MODEL,
    ASR_READY,
    DEFAULT_PIXEL_FONT,
    FILE_TTL_SECONDS,
    FRONTEND_DIR,
    LLM_API_KEY,
    LLM_MODEL,
    LLM_PROTOCOL,
    LLM_PROTOCOL_NAME,
    MAX_AUDIO_DURATION_SEC,
    MAX_UPLOAD_MB,
    ONLINE_MUSIC_ENABLED,
    RENDER_WORKERS,
    SKILL_DIR,
)
from .db import db
from .music_search import fetch_online_track_audio, get_available_music_sources, search_online_music
from .pipeline import pipeline
from .schemas import SubmitRenderRequest, UpdateLyricsRequest

_DEVICE_RE = re.compile(r"^[a-zA-Z0-9_-]{8,64}$")


def _validate_device_id(device_id: str | None) -> str:
    if not device_id or not _DEVICE_RE.match(device_id):
        raise HTTPException(status_code=400, detail="Missing or invalid X-Device-Id header.")
    return device_id


@asynccontextmanager
async def lifespan(_app: FastAPI):
    pipeline.start_background_workers()
    yield
    await pipeline.stop_background_workers()


app = FastAPI(title="Pixel MV Studio API", version="4.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "skill_dir": str(SKILL_DIR),
        "font": DEFAULT_PIXEL_FONT or "system-bitmap-fallback",
        "llm_harness_enabled": bool(LLM_API_KEY),
        "llm_protocol": LLM_PROTOCOL,
        "llm_protocol_name": LLM_PROTOCOL_NAME,
        "llm_model": LLM_MODEL if LLM_API_KEY else "UNCONFIGURED",
        "features": {
            "asr_enabled": ASR_ENABLED,
            "asr_ready": ASR_READY,
            "asr_model": ASR_MODEL if ASR_READY else None,
            "asr_max_file_mb": ASR_MAX_FILE_MB,
            "online_music_enabled": ONLINE_MUSIC_ENABLED,
            "online_music_sources": get_available_music_sources(),
        },
        "limits": {
            "max_upload_mb": MAX_UPLOAD_MB,
            "max_duration_sec": int(MAX_AUDIO_DURATION_SEC),
            "max_concurrent_per_device": 1,
            "file_ttl_hours": round(FILE_TTL_SECONDS / 3600.0, 1),
            "render_workers": RENDER_WORKERS,
            "queue_length": len(pipeline.queued_ids) + (1 if pipeline.current_job_id else 0),
        },
    }


@app.get("/api/jobs")
def list_device_jobs(x_device_id: str | None = Header(default=None)):
    device_id = _validate_device_id(x_device_id)
    jobs = db.list_device_jobs(device_id, limit=20)
    for j in jobs:
        if j["status"] in ("queued", "generating", "rendering", "verifying"):
            j["queue_position"] = pipeline.get_queue_position(j["job_id"])
    return {"jobs": jobs}


def _decode_optional_lrc(raw_lrc: bytes | None) -> str | None:
    if raw_lrc is None:
        return None
    if not raw_lrc.strip():
        raise HTTPException(status_code=400, detail="上传的 .LRC 歌词文件内容为空。")
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw_lrc.decode(enc)
        except UnicodeDecodeError:
            continue
    raise HTTPException(status_code=400, detail=".LRC 歌词文件编码无法识别，请使用 UTF-8 编码。")


@app.post("/api/jobs/upload")
async def upload_audio(
    audio: UploadFile = File(...),
    lrc: UploadFile | None = File(default=None),
    x_device_id: str | None = Header(default=None),
):
    """Step 1: Upload audio + optional .lrc lyrics.
    Priority: uploaded .lrc is used first when provided; otherwise Cloud ASR generates timestamped LRC.
    """
    device_id = _validate_device_id(x_device_id)
    if db.count_active_device_renders(device_id) >= 1:
        raise HTTPException(status_code=409, detail="当前设备已有正在生成中的视频任务（每设备最多并行 1 个），请等待其完成后再新建任务。")
    if not audio.filename:
        raise HTTPException(status_code=400, detail="请上传音频文件。")
    audio_bytes = await audio.read()
    if len(audio_bytes) < 1024:
        raise HTTPException(status_code=400, detail="音频文件为空或损坏。")

    lrc_text: str | None = None
    if lrc is not None and lrc.filename:
        raw_lrc = await lrc.read()
        lrc_text = _decode_optional_lrc(raw_lrc)

    try:
        return await asyncio.to_thread(
            pipeline.create_and_analyze, device_id, audio.filename, audio_bytes, lrc_text
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except RuntimeError as re_err:
        raise HTTPException(status_code=503, detail=str(re_err))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/music/search")
async def music_search(
    q: str = Query(..., min_length=1, max_length=100),
    source: str = Query(default="all"),
    limit: int = Query(default=8, ge=1, le=15),
    x_device_id: str | None = Header(default=None),
):
    """Optional legal online music search (Audius / iTunes 30s preview / Jamendo CC)."""
    _validate_device_id(x_device_id)
    try:
        return await asyncio.to_thread(search_online_music, q, source, limit)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except RuntimeError as re_err:
        raise HTTPException(status_code=503, detail=str(re_err))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/jobs/import-online")
async def import_online_track(
    source: str = Form(...),
    track_id: str = Form(...),
    lrc: UploadFile | None = File(default=None),
    x_device_id: str | None = Header(default=None),
):
    """Import audio from a searched legal online music track + optional .LRC file."""
    device_id = _validate_device_id(x_device_id)
    if db.count_active_device_renders(device_id) >= 1:
        raise HTTPException(status_code=409, detail="当前设备已有正在生成中的视频任务（每设备最多并行 1 个），请等待其完成后再新建任务。")

    lrc_text: str | None = None
    if lrc is not None and lrc.filename:
        raw_lrc = await lrc.read()
        lrc_text = _decode_optional_lrc(raw_lrc)

    try:
        filename, audio_bytes, meta = await asyncio.to_thread(fetch_online_track_audio, source, track_id)
        return await asyncio.to_thread(
            pipeline.create_and_analyze,
            device_id,
            filename,
            audio_bytes,
            lrc_text,
            title_override=meta.get("title"),
            artist_override=meta.get("artist"),
            audio_source={
                "type": "online",
                "source": meta.get("source"),
                "track_id": meta.get("track_id"),
                "audio_type": meta.get("audio_type"),
            },
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except RuntimeError as re_err:
        raise HTTPException(status_code=503, detail=str(re_err))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.put("/api/jobs/{job_id}/lyrics")
def update_job_lyrics(
    job_id: str,
    req: UpdateLyricsRequest,
    x_device_id: str | None = Header(default=None),
):
    """Save user-edited timestamped LRC lyrics (e.g. proofreading cloud ASR output)."""
    device_id = _validate_device_id(x_device_id)
    try:
        return pipeline.update_job_lyrics(job_id, device_id, req.lrc_text)
    except KeyError as ke:
        raise HTTPException(status_code=404, detail=str(ke))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str, x_device_id: str | None = Header(default=None)):
    device_id = _validate_device_id(x_device_id)
    job = db.get_job(job_id)
    if not job or job["device_id"] != device_id:
        raise HTTPException(status_code=404, detail="任务不存在")
    if job["status"] in ("queued", "generating", "rendering", "verifying"):
        job["queue_position"] = pipeline.get_queue_position(job_id)
    return job


@app.post("/api/jobs/{job_id}/submit")
async def submit_render(job_id: str, req: SubmitRenderRequest, x_device_id: str | None = Header(default=None)):
    """Step 2 -> 3: Pick theme + shot count + aspect ratio and enqueue background generation immediately."""
    device_id = _validate_device_id(x_device_id)
    try:
        return await pipeline.submit_to_queue(job_id, device_id, req.model_dump())
    except KeyError as ke:
        raise HTTPException(status_code=404, detail=str(ke))
    except ValueError as ve:
        raise HTTPException(status_code=409 if "最多并行" in str(ve) else 400, detail=str(ve))


@app.get("/api/devices/events")
async def stream_device_events(device_id: str = Query(...)):
    """Persistent device-level SSE stream: delivers live progress & auto-completion callbacks across all pages."""
    _validate_device_id(device_id)
    q = pipeline.subscribe_device(device_id)

    async def _gen():
        try:
            active = db.get_active_device_job(device_id)
            if active:
                snap = {
                    "job_id": active["job_id"],
                    "title": active.get("title") or active.get("audio_filename"),
                    "status": active["status"],
                    "progress": active["progress"],
                    "queue_position": pipeline.get_queue_position(active["job_id"]),
                    "stage": active["stage"],
                    "theme_name": active.get("theme_name"),
                    "shot_count": active.get("shot_count"),
                    "aspect_ratio": active.get("aspect_ratio"),
                    "video_url": active.get("video_url"),
                    "expires_at": active.get("expires_at"),
                    "verify_report": active.get("verify_report"),
                    "storyboard": active.get("storyboard"),
                    "error": active.get("error"),
                }
                yield f"data: {json.dumps(snap, ensure_ascii=False)}\n\n"
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=20.0)
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            pipeline.unsubscribe_device(device_id, q)

    return StreamingResponse(_gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/jobs/{job_id}/video")
def get_video(job_id: str, device_id: str = Query(...), download: bool = False):
    _validate_device_id(device_id)
    job = db.get_job(job_id)
    if not job or job["device_id"] != device_id:
        raise HTTPException(status_code=404, detail="视频不存在")
    if job.get("files_deleted"):
        raise HTTPException(status_code=410, detail="视频已超过 2 小时自动清理")
    p = pipeline.job_dir(job_id) / "output_pixel_mv.mp4"
    if not p.is_file():
        raise HTTPException(status_code=404, detail="成片尚未渲染完成")
    fname = f"{job.get('title') or job_id}_pixel_mv.mp4"
    if download:
        return FileResponse(p, media_type="video/mp4", filename=fname)
    return FileResponse(p, media_type="video/mp4")


_DIST_DIR = FRONTEND_DIR / "dist"
if (_DIST_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(_DIST_DIR / "assets")), name="frontend_assets")

    @app.get("/")
    def serve_index():
        return FileResponse(_DIST_DIR / "index.html")
elif FRONTEND_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIR)), name="frontend_assets")

    @app.get("/")
    def serve_index():
        return FileResponse(FRONTEND_DIR / "index.html")
