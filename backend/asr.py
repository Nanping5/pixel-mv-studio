"""OpenAI-compatible cloud speech recognition and timestamped LRC conversion.

The default deployment targets Groq's Whisper endpoint, while every request detail
remains configurable through environment variables for other compatible providers.
"""

import json
import mimetypes
import re
import ssl
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from .config import (
    ASR_API_KEY,
    ASR_BASE_URL,
    ASR_LANGUAGE,
    ASR_MODEL,
    ASR_PROMPT,
    ASR_PROVIDER,
    ASR_TIMEOUT_SEC,
)


class AsrError(RuntimeError):
    """A cloud transcription or timestamp-normalization failure."""


def _build_ssl_context() -> ssl.SSLContext:
    try:
        import truststore  # type: ignore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        pass
    try:
        import certifi  # type: ignore

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _transcription_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    return base if base.endswith("/audio/transcriptions") else f"{base}/audio/transcriptions"


def _multipart_body(
    audio_path: Path,
    audio_bytes: bytes,
    fields: dict[str, str],
) -> tuple[bytes, str]:
    boundary = f"----pixel-mv-asr-{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                str(value).encode("utf-8"),
                b"\r\n",
            ]
        )

    filename = audio_path.name.replace('"', "_")
    mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    chunks.extend(
        [
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode("utf-8"),
            f"Content-Type: {mime}\r\n\r\n".encode(),
            audio_bytes,
            b"\r\n",
            f"--{boundary}--\r\n".encode(),
        ]
    )
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def request_transcription(
    audio_path: str | Path,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    language: str | None = None,
    prompt: str | None = None,
    timeout_sec: float | None = None,
) -> dict[str, Any]:
    """Upload audio and return a verbose OpenAI-compatible transcription response."""
    path = Path(audio_path).resolve()
    if not path.is_file():
        raise AsrError(f"ASR 输入音频不存在: {path}")

    key = (ASR_API_KEY if api_key is None else api_key).strip()
    if not key:
        raise AsrError("未配置 ASR_API_KEY（Groq 也可使用 GROQ_API_KEY），无法执行云端歌词识别。")

    fields = {
        "model": (ASR_MODEL if model is None else model).strip(),
        "response_format": "verbose_json",
        "timestamp_granularities[]": "segment",
    }
    selected_language = (ASR_LANGUAGE if language is None else language).strip()
    if selected_language:
        fields["language"] = selected_language
    selected_prompt = (ASR_PROMPT if prompt is None else prompt).strip()
    if selected_prompt:
        fields["prompt"] = selected_prompt

    try:
        body, content_type = _multipart_body(path, path.read_bytes(), fields)
    except OSError as exc:
        raise AsrError(f"无法读取 ASR 输入音频: {exc}") from exc
    request = urllib.request.Request(
        _transcription_url(ASR_BASE_URL if base_url is None else base_url),
        data=body,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": content_type,
        },
        method="POST",
    )
    timeout = ASR_TIMEOUT_SEC if timeout_sec is None else timeout_sec
    try:
        with urllib.request.urlopen(
            request,
            timeout=timeout,
            context=_build_ssl_context(),
        ) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:800]
        raise AsrError(f"云端语音识别请求失败 (HTTP {exc.code}): {detail}") from exc
    except Exception as exc:
        raise AsrError(f"云端语音识别请求异常: {exc}") from exc

    try:
        payload = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise AsrError("云端语音识别返回了无法解析的 JSON。") from exc
    if not isinstance(payload, dict):
        raise AsrError("云端语音识别返回格式无效。")
    return payload


def _clean_text(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return "".join(ch for ch in text if ch >= " " or ch == "\t")


def _timed_items(payload: dict[str, Any], key: str) -> list[dict[str, Any]]:
    raw = payload.get(key)
    if not isinstance(raw, list):
        return []
    items: list[dict[str, Any]] = []
    for value in raw:
        if not isinstance(value, dict):
            continue
        try:
            start = max(0.0, float(value.get("start")))
            end = max(start, float(value.get("end")))
        except (TypeError, ValueError):
            continue
        text = _clean_text(value.get("text") or value.get("word"))
        if text:
            items.append({"start": start, "end": end, "text": text})
    items.sort(key=lambda item: (item["start"], item["end"]))
    return items


def _group_words(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []

    def flush() -> None:
        if not current:
            return
        joined = ""
        for item in current:
            text = item["text"]
            if joined and not (
                re.search(r"[\u3400-\u9fff]$", joined)
                or re.match(r"^[\u3400-\u9fff]", text)
            ):
                joined += " "
            joined += text
        lines.append(
            {
                "start": current[0]["start"],
                "end": current[-1]["end"],
                "text": joined.strip(),
            }
        )
        current.clear()

    for word in words:
        if current:
            gap = word["start"] - current[-1]["end"]
            duration = word["end"] - current[0]["start"]
            text_len = sum(len(item["text"]) for item in current)
            if gap > 0.8 or duration > 6.0 or text_len >= 28:
                flush()
        current.append(word)
        if re.search(r"[。！？!?；;]$", word["text"]):
            flush()
    flush()
    return [line for line in lines if line["text"]]


def normalize_transcription(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize segment or word timestamps into sorted lyric lines."""
    segments = _timed_items(payload, "segments")
    if segments:
        return segments
    words = _timed_items(payload, "words")
    if words:
        return _group_words(words)
    raise AsrError("云端语音识别结果没有带时间戳的 segments 或 words，无法生成 LRC。")


def _lrc_timestamp(seconds: float) -> str:
    centiseconds = max(0, int(round(float(seconds) * 100)))
    minutes, remainder = divmod(centiseconds, 6000)
    return f"{minutes:02d}:{remainder / 100:05.2f}"


def segments_to_lrc(segments: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    previous: tuple[int, str] | None = None
    for segment in segments:
        text = _clean_text(segment.get("text"))
        if not text:
            continue
        try:
            start = max(0.0, float(segment.get("start")))
        except (TypeError, ValueError):
            continue
        marker = (int(round(start * 100)), text)
        if marker == previous:
            continue
        lines.append(f"[{_lrc_timestamp(start)}]{text}")
        previous = marker
    if not lines:
        raise AsrError("云端语音识别结果没有可写入 LRC 的歌词。")
    return "\n".join(lines) + "\n"


def transcribe_to_lrc(audio_path: str | Path, **request_options: Any) -> str:
    """Transcribe audio with timestamps, then convert the result to standard LRC."""
    payload = request_transcription(audio_path, **request_options)
    provider = str(payload.get("x_provider") or ASR_PROVIDER)
    language = str(payload.get("language") or "auto")
    segments = normalize_transcription(payload)
    lrc = segments_to_lrc(segments)
    if not lrc.strip():
        raise AsrError(f"{provider} ({language}) 未返回有效歌词。")
    return lrc
