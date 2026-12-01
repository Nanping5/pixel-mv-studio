"""Optional Cloud ASR service integration for automatic timestamped .LRC generation.

Default provider: Groq Whisper Free Tier (`whisper-large-v3-turbo`, OpenAI Audio Transcriptions
multipart protocol). Because it uses the standard `/audio/transcriptions` endpoint, operators can
also point `ASR_BASE_URL` / `ASR_API_KEY` / `ASR_MODEL` to SiliconFlow, OpenAI Whisper, or any
OpenAI-compatible cloud ASR endpoint without code changes.
"""

from pathlib import Path
from typing import Any
import json
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
import uuid

from .config import (
    ALLOWED_AUDIO_EXTS,
    ASR_API_KEY,
    ASR_BASE_URL,
    ASR_ENABLED,
    ASR_LANGUAGE,
    ASR_MAX_FILE_MB,
    ASR_MODEL,
    ASR_PROXY,
    ASR_TIMEOUT_SEC,
)
from .harness import _build_ssl_context


# Common Whisper hallucination phrases on instrumental intros/outros (EN & ZH music credits/subtitles)
_HALLUCINATION_RE = re.compile(
    r"^(thank you for watching|thanks for watching|subscribe|subtitles by|amara\.org|"
    r"字幕由|请不吝点赞|感谢观看|谢谢观看|由.*提供字幕|mbc|www\.|"
    r"(?:作词|作曲|编曲|词曲|填词|谱曲|演唱|原唱|翻唱|制作|监制|混音|母带|字幕|歌词|鸣谢|出品|发行)(?:\s+|[:：]|$))",
    re.IGNORECASE,
)


def format_lrc_timestamp(seconds: float) -> str:
    sec = max(0.0, float(seconds))
    mm = int(sec // 60)
    ss = sec - mm * 60
    return f"[{mm:02d}:{ss:05.2f}]"


def lyrics_list_to_lrc(lyrics: list[dict]) -> str:
    """Serialize structured lyrics entries back into standard editable .LRC text."""
    lines: list[str] = []
    for item in lyrics:
        txt = str(item.get("text") or "").strip()
        if not txt:
            continue
        ts = format_lrc_timestamp(float(item.get("start", 0.0)))
        lines.append(f"{ts} {txt}")
    return "\n".join(lines)


def _segments_to_lrc(segments: list[dict], duration: float) -> str:
    """Convert cloud ASR verbose_json segments to clean, monotonic timestamped LRC lines."""
    cleaned: list[tuple[float, str]] = []
    last_txt = ""
    last_t = -10.0
    repeat_streak = 0

    for seg in segments:
        txt = re.sub(r"\s+", " ", str(seg.get("text") or "")).strip()
        if not txt:
            continue
        # Drop pure punctuation or obvious Whisper silence/music-credit hallucinations
        if re.fullmatch(r"[\s.,!?;:…—\-♪♫~·。，！？；：]+", txt):
            continue
        if _HALLUCINATION_RE.search(txt):
            continue
        no_speech = seg.get("no_speech_prob")
        avg_logprob = seg.get("avg_logprob")
        comp_ratio = seg.get("compression_ratio")
        if isinstance(no_speech, (int, float)) and no_speech > 0.80:
            continue
        if isinstance(comp_ratio, (int, float)) and comp_ratio > 2.45:
            continue
        if (
            isinstance(no_speech, (int, float)) and no_speech > 0.45
            and isinstance(avg_logprob, (int, float)) and avg_logprob < -1.15
        ):
            continue

        st = max(0.0, float(seg.get("start", 0.0)))
        if duration > 0 and st >= duration - 0.15:
            continue

        # Suppress Whisper phantom repetition loops on instrumental sections (same text repeating every 1-6s)
        if txt == last_txt and (st - last_t) < 6.0:
            repeat_streak += 1
            if repeat_streak >= 2 and cleaned and cleaned[-1][1] == txt:
                # 3+ identical consecutive loops in rapid succession indicates a pure hallucination loop
                cleaned.pop()
            last_t = st
            continue

        repeat_streak = 0
        if st <= last_t:
            st = round(last_t + 0.12, 2)
        cleaned.append((st, txt))
        last_txt = txt
        last_t = st

    return "\n".join(f"{format_lrc_timestamp(st)} {txt}" for st, txt in cleaned)


def _prepare_asr_upload_file(audio_path: Path, max_bytes: int) -> tuple[Path, bool]:
    """Ensure audio file fits cloud ASR size limit (e.g. 25MB on Groq free tier).

    If the original lossless file (FLAC/WAV) exceeds `max_bytes`, transcode a lightweight
    16kHz mono 64kbps MP3 solely for speech recognition while preserving the high-quality
    original audio for MV rendering.
    """
    ext = audio_path.suffix.lower()
    if ext not in ALLOWED_AUDIO_EXTS:
        raise ValueError(
            f"不支持的音频格式 {ext or '(无扩展名)'}。请上传 MP3 / WAV / FLAC / M4A / OGG / AAC / WEBM 文件。"
        )
    size = audio_path.stat().st_size
    if size <= max_bytes and ext in (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".webm"):
        return audio_path, False

    tmp = Path(tempfile.mkstemp(prefix="pixel_asr_", suffix=".mp3")[1])
    cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-i", str(audio_path),
        "-ac", "1", "-ar", "16000", "-b:a", "64k",
        str(tmp),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not tmp.is_file() or tmp.stat().st_size < 256:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"音频预处理转码失败，请确认音频文件未损坏：{proc.stderr[:240]}")
    if tmp.stat().st_size > max_bytes:
        tmp.unlink(missing_ok=True)
        raise ValueError(f"音频压缩后仍超过云端 ASR 单文件限制（{ASR_MAX_FILE_MB:.0f} MB），请裁剪后重试或手动上传 .LRC。")
    return tmp, True


def _build_multipart_body(fields: list[tuple[str, str]], file_field: str,
                          filename: str, file_bytes: bytes, content_type: str) -> tuple[bytes, str]:
    boundary = f"----PixelMVStudioBoundary{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for k, v in fields:
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
            f"{v}\r\n".encode("utf-8")
        )
    safe_name = filename.replace('"', "")
    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{file_field}"; filename="{safe_name}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n".encode("utf-8")
    )
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def transcribe_audio_to_lrc(
    audio_path: Path,
    duration: float,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    language: str | None = None,
) -> tuple[str, dict]:
    """Call cloud ASR endpoint to transcribe audio into timestamped LRC text.

    Returns `(lrc_text, meta_dict)`.
    """
    if not ASR_ENABLED and api_key is None:
        raise RuntimeError("云端语音识别（ASR）已在服务端配置中关闭。请直接上传 .LRC 歌词文件，或启用 ASR_ENABLED=true。")

    eff_key = (api_key if api_key is not None else ASR_API_KEY).strip()
    if not eff_key:
        raise RuntimeError(
            "未配置云端 ASR 密钥（ASR_API_KEY）。请直接在上传页提供 .LRC 歌词文件，"
            "或在后端 .env 中配置免费云端 ASR（推荐 Groq 免费套餐 whisper-large-v3-turbo）后重试。"
        )

    eff_base = (base_url if base_url is not None else ASR_BASE_URL).rstrip("/")
    eff_model = (model if model is not None else ASR_MODEL).strip() or "whisper-large-v3-turbo"
    eff_lang = (language if language is not None else ASR_LANGUAGE).strip()
    url = eff_base if eff_base.endswith("/audio/transcriptions") else f"{eff_base}/audio/transcriptions"

    max_bytes = int(ASR_MAX_FILE_MB * 1024 * 1024)
    upload_path, is_temp = _prepare_asr_upload_file(audio_path, max_bytes=max_bytes)

    try:
        file_bytes = upload_path.read_bytes()
        mime_map = {
            ".mp3": "audio/mpeg",
            ".wav": "audio/wav",
            ".m4a": "audio/mp4",
            ".flac": "audio/flac",
            ".ogg": "audio/ogg",
            ".webm": "audio/webm",
        }
        ctype = mime_map.get(upload_path.suffix.lower(), "application/octet-stream")

        fields: list[tuple[str, str]] = [
            ("model", eff_model),
            ("response_format", "verbose_json"),
            ("temperature", "0"),
            ("timestamp_granularities[]", "segment"),
        ]
        if eff_lang:
            fields.append(("language", eff_lang))

        body, content_type = _build_multipart_body(
            fields, "file", upload_path.name, file_bytes, ctype
        )
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {eff_key}",
                "Content-Type": content_type,
                "Accept": "application/json",
                "User-Agent": "OpenAI/Python 1.50.0",
            },
            method="POST",
        )
        ctx = _build_ssl_context()
        handlers: list[Any] = [urllib.request.HTTPSHandler(context=ctx)]
        if ASR_PROXY:
            handlers.insert(0, urllib.request.ProxyHandler({"http": ASR_PROXY, "https": ASR_PROXY}))
        opener = urllib.request.build_opener(*handlers)
        try:
            with opener.open(req, timeout=max(30.0, ASR_TIMEOUT_SEC)) as resp:
                raw_resp = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as he:
            detail = he.read().decode("utf-8", errors="replace")[:400]
            low = detail.lower()
            if he.code == 401:
                raise RuntimeError("云端 ASR 鉴权失败（HTTP 401）：请检查后端 .env 中的 ASR_API_KEY 是否正确有效。")
            if he.code == 403:
                if "1010" in low:
                    raise RuntimeError(
                        "云端 ASR 被 Cloudflare 拦截（HTTP 403 / Error 1010）：请求客户端签名被拒绝，请检查代理或中转网关配置。"
                    )
                if any(k in low for k in ("permission", "model_permission", "organization")):
                    raise RuntimeError(
                        f"云端 ASR 模型权限受限（HTTP 403）：请在服务商控制台检查模型 `{eff_model}` 访问权限。详情：{detail[:180]}"
                    )
                raise RuntimeError(
                    "云端 ASR 拒绝访问（HTTP 403）：当前服务器出口 IP 可能位于 Groq/Cloudflare 受限地区（如中国大陆、香港或受限机房 IP）。"
                    "解决方式：① 在 .env 配置 ASR_PROXY（受支持地区 HTTP 代理，如美/日/新节点）；"
                    "② 将 ASR_BASE_URL 切换为可直连的兼容端点；③ 直接上传本地 .LRC 歌词文件。"
                )
            if he.code == 413:
                raise ValueError(f"音频文件超过云端 ASR 单文件大小限制（HTTP 413）：{detail}")
            if he.code == 429:
                raise RuntimeError("云端 ASR 免费额度或请求频率已达上限（HTTP 429），请稍后重试或直接上传 .LRC 文件。")
            if he.code >= 500:
                raise RuntimeError(f"云端 ASR 服务暂时不可用（HTTP {he.code}），请稍后重试或上传 .LRC 文件。")
            raise RuntimeError(f"云端 ASR 识别请求失败（HTTP {he.code}）：{detail}")
        except urllib.error.URLError as ue:
            raise RuntimeError(f"无法连接云端 ASR 服务（网络异常或超时）：{ue.reason}")
        except TimeoutError:
            raise RuntimeError("云端 ASR 识别超时，请稍后重试或直接上传 .LRC 文件。")

        try:
            data = json.loads(raw_resp)
        except json.JSONDecodeError:
            raise RuntimeError("云端 ASR 返回了无法解析的响应格式。")

        segments = data.get("segments")
        lrc_text = ""
        if isinstance(segments, list) and segments:
            lrc_text = _segments_to_lrc(segments, duration=duration)
        elif isinstance(data.get("text"), str) and data["text"].strip():
            # Fallback if a compatible ASR endpoint returns plain text without segments
            plain_lines = [ln.strip() for ln in re.split(r"[。\n!?！？]+", data["text"]) if ln.strip()]
            step = max(2.5, (duration * 0.85) / max(1, len(plain_lines)))
            lrc_text = "\n".join(
                f"{format_lrc_timestamp(min(duration - 0.5, 1.0 + i * step))} {ln}"
                for i, ln in enumerate(plain_lines)
            )

        if not lrc_text.strip():
            raise ValueError(
                "云端语音识别未检测到清晰的人声歌词（可能是纯器乐或伴奏过强）。"
                "请手动上传 .LRC 歌词文件，或更换人声更清晰的音频。"
            )

        meta = {
            "provider_url": eff_base,
            "model": eff_model,
            "detected_language": data.get("language") or eff_lang or "auto",
            "transcoded_for_asr": is_temp,
        }
        return lrc_text, meta
    finally:
        if is_temp:
            upload_path.unlink(missing_ok=True)
