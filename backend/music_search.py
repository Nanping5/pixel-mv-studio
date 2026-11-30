"""Optional legal, ToS-compliant Online Music Search & Audio Import module.

Independently toggleable via `ONLINE_MUSIC_ENABLED`. Disabling it has zero effect on local uploads.

Supported legal sources:
1. Audius Public API (keyless, official independent music platform — full-length streamable tracks)
2. Apple iTunes Search API (keyless, official catalog — 30s M4A legal previews; clearly labeled as 30s preview)
3. Jamendo API v3 (optional free `JAMENDO_CLIENT_ID` — Creative Commons full-length tracks with
   `audiodownload_allowed=true` strictly enforced per Jamendo ToS)

Security: Frontend never supplies arbitrary download URLs. Search results are cached server-side
keyed by `(source, track_id)`, and downloads enforce HTTPS allowlisted hosts + non-private IP checks
+ streaming byte cap (`MAX_UPLOAD_MB`).
"""

from collections import OrderedDict
import ipaddress
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .config import (
    ITUNES_COUNTRY,
    JAMENDO_CLIENT_ID,
    MAX_AUDIO_DURATION_SEC,
    MAX_UPLOAD_MB,
    ONLINE_MUSIC_ENABLED,
    ONLINE_MUSIC_SOURCES,
    ONLINE_MUSIC_TIMEOUT_SEC,
)
from .harness import _build_ssl_context


_CACHE_LOCK = threading.Lock()
_TRACK_CACHE: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
_CACHE_TTL_SEC = 1800  # 30 min
_CACHE_MAX_ITEMS = 600


def get_available_music_sources() -> list[dict[str, Any]]:
    """Return active legal music sources and their transparent usage notes."""
    if not ONLINE_MUSIC_ENABLED:
        return []
    sources: list[dict[str, Any]] = []
    for key in ONLINE_MUSIC_SOURCES:
        if key == "audius":
            sources.append({
                "id": "audius",
                "name": "Audius 独立音乐",
                "type": "full",
                "ready": True,
                "note": "公开独立音乐平台（免密钥），提供允许流式播放的完整曲目。",
            })
        elif key == "itunes":
            sources.append({
                "id": "itunes",
                "name": "iTunes 官方试听",
                "type": "preview_30s",
                "ready": True,
                "note": "Apple iTunes 官方曲库（免密钥），受版权与地区限制仅提供 30 秒官方试听片段。",
            })
        elif key == "jamendo":
            sources.append({
                "id": "jamendo",
                "name": "Jamendo CC 曲库",
                "type": "full_cc",
                "ready": bool(JAMENDO_CLIENT_ID),
                "note": (
                    "Creative Commons 开放授权完整音乐库，严格遵循作者下载许可与署名要求。"
                    if JAMENDO_CLIENT_ID
                    else "需在后端 .env 配置免费 JAMENDO_CLIENT_ID 后启用。"
                ),
            })
    return sources


def _cache_put(source: str, track_id: str, internal_record: dict[str, Any]):
    key = f"{source}:{track_id}"
    now = time.time()
    with _CACHE_LOCK:
        _TRACK_CACHE[key] = (now, internal_record)
        _TRACK_CACHE.move_to_end(key)
        while len(_TRACK_CACHE) > _CACHE_MAX_ITEMS:
            _TRACK_CACHE.popitem(last=False)


def _cache_get(source: str, track_id: str) -> dict[str, Any] | None:
    key = f"{source}:{track_id}"
    now = time.time()
    with _CACHE_LOCK:
        item = _TRACK_CACHE.get(key)
        if not item:
            return None
        ts, rec = item
        if now - ts > _CACHE_TTL_SEC:
            _TRACK_CACHE.pop(key, None)
            return None
        return rec


_BLOCKED_NETS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


def _assert_safe_public_https_url(url: str):
    """Validate HTTPS URL and block localhost / RFC1918 / link-local SSRF targets.

    Explicitly permits RFC 2544 (198.18.0.0/15) TUN/Fake-IP ranges commonly used by
    transparent developer proxies while still blocking private LAN and loopback addresses.
    """
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("仅允许从合法的 HTTPS 官方音乐端点获取音频。")
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local") or host.endswith(".internal"):
        raise ValueError("拒绝访问本地或内网地址。")
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if any(ip in net for net in _BLOCKED_NETS):
                raise ValueError("目标音乐节点解析为受限内网地址，已拦截。")
    except socket.gaierror:
        raise RuntimeError(f"无法解析音乐源域名：{host}")


def _http_get_json(url: str) -> Any:
    _assert_safe_public_https_url(url)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "PixelMVStudio/1.0 (LegalMusicSearch)",
            "Accept": "application/json",
        },
        method="GET",
    )
    ctx = _build_ssl_context()
    with urllib.request.urlopen(req, timeout=ONLINE_MUSIC_TIMEOUT_SEC, context=ctx) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _search_audius(query: str, limit: int = 8) -> tuple[list[dict[str, Any]], str | None]:
    params = urllib.parse.urlencode({
        "query": query,
        "app_name": "PixelMVStudio",
        "limit": max(limit * 2, 12),
    })
    url = f"https://api.audius.co/v1/tracks/search?{params}"
    try:
        data = _http_get_json(url)
    except Exception as exc:
        return [], f"Audius 搜索暂不可用：{exc}"

    results: list[dict[str, Any]] = []
    for item in (data.get("data") or []):
        tid = str(item.get("id") or "").strip()
        if not tid:
            continue
        title = str(item.get("title") or "Untitled").strip()
        user = item.get("user") or {}
        artist = str(user.get("name") or user.get("handle") or "Independent Artist").strip()
        dur = float(item.get("duration") or 0)
        is_streamable = bool(item.get("is_streamable"))
        artwork = item.get("artwork") or {}
        cover = artwork.get("150x150") or artwork.get("480x480") or ""
        permalink = str(item.get("permalink") or "")
        source_url = f"https://audius.co{permalink}" if permalink.startswith("/") else "https://audius.co"

        importable = True
        unavailable_reason = None
        if not is_streamable:
            importable = False
            unavailable_reason = "该曲目被创作者设为受限流，不支持第三方导入"
        elif dur > MAX_AUDIO_DURATION_SEC:
            importable = False
            unavailable_reason = f"时长 {int(dur)}s 超过系统上限（{int(MAX_AUDIO_DURATION_SEC)}s）"
        elif dur < 8:
            importable = False
            unavailable_reason = "音频时长过短（< 8 秒）"

        stream_url = f"https://api.audius.co/v1/tracks/{urllib.parse.quote(tid)}/stream?app_name=PixelMVStudio"
        if importable:
            _cache_put("audius", tid, {
                "source": "audius",
                "track_id": tid,
                "title": title,
                "artist": artist,
                "download_url": stream_url,
                "ext": ".mp3",
                "audio_type": "full",
                "duration": dur,
            })

        results.append({
            "source": "audius",
            "source_label": "Audius 独立音乐",
            "track_id": tid,
            "title": title,
            "artist": artist,
            "album": str(item.get("genre") or ""),
            "duration": round(dur, 1),
            "cover_url": cover,
            "preview_url": stream_url if importable else None,
            "audio_type": "full",
            "audio_badge": "完整版 · 独立音乐",
            "license_note": "Audius 公开流式曲目（署名创作者与 Audius）",
            "attribution_url": source_url,
            "importable": importable,
            "unavailable_reason": unavailable_reason,
        })
        if len(results) >= limit:
            break
    return results, None


def _search_itunes(query: str, limit: int = 8) -> tuple[list[dict[str, Any]], str | None]:
    params = urllib.parse.urlencode({
        "term": query,
        "media": "music",
        "entity": "song",
        "country": ITUNES_COUNTRY,
        "limit": limit,
    })
    url = f"https://itunes.apple.com/search?{params}"
    try:
        data = _http_get_json(url)
    except Exception as exc:
        return [], f"iTunes 官方曲库搜索暂不可用：{exc}"

    results: list[dict[str, Any]] = []
    for item in (data.get("results") or []):
        tid = str(item.get("trackId") or "").strip()
        if not tid:
            continue
        title = str(item.get("trackName") or "Untitled").strip()
        artist = str(item.get("artistName") or "Unknown Artist").strip()
        album = str(item.get("collectionName") or "").strip()
        preview_url = str(item.get("previewUrl") or "").strip()
        cover = str(item.get("artworkUrl100") or "").strip()
        track_view = str(item.get("trackViewUrl") or "https://music.apple.com").strip()

        # Verify preview URL is an official Apple CDN HTTPS URL
        parsed = urllib.parse.urlparse(preview_url) if preview_url else None
        host_ok = bool(
            parsed
            and parsed.scheme == "https"
            and parsed.hostname
            and (parsed.hostname.endswith(".apple.com") or parsed.hostname.endswith(".mzstatic.com"))
        )
        importable = host_ok
        unavailable_reason = None if importable else "受版权或地区限制，Apple 未提供可获取的官方试听音频"

        if importable:
            _cache_put("itunes", tid, {
                "source": "itunes",
                "track_id": tid,
                "title": title,
                "artist": artist,
                "download_url": preview_url,
                "ext": ".m4a",
                "audio_type": "preview_30s",
                "duration": 30.0,
            })

        results.append({
            "source": "itunes",
            "source_label": "iTunes 官方试听",
            "track_id": tid,
            "title": title,
            "artist": artist,
            "album": album,
            "duration": 30.0,  # Transparently reflect the actual ~30s preview clip duration
            "full_track_duration": round(float(item.get("trackTimeMillis") or 0) / 1000.0, 1),
            "cover_url": cover,
            "preview_url": preview_url if importable else None,
            "audio_type": "preview_30s",
            "audio_badge": "30s 官方试听片段",
            "license_note": f"Apple iTunes ({ITUNES_COUNTRY.upper()}) 官方 30 秒试听 M4A，仅限体验/短片预览，非完整版",
            "attribution_url": track_view,
            "importable": importable,
            "unavailable_reason": unavailable_reason,
        })
    return results, None


def _build_jamendo_track_entry(
    tid: str, title: str, artist: str, album: str, dur: float, cover: str,
    dl_allowed: bool, dl_url: str, stream_preview: str, share_url: str, cc_url: str
) -> dict[str, Any]:
    parsed = urllib.parse.urlparse(dl_url) if dl_url else None
    host_ok = bool(
        parsed
        and parsed.scheme == "https"
        and parsed.hostname
        and parsed.hostname.endswith("jamendo.com")
    )

    importable = True
    unavailable_reason = None
    if not dl_allowed or not host_ok:
        importable = False
        unavailable_reason = "按 Jamendo 服务条款，作者未开放该曲目的第三方下载权限"
    elif dur > MAX_AUDIO_DURATION_SEC:
        importable = False
        unavailable_reason = f"时长 {int(dur)}s 超过系统上限（{int(MAX_AUDIO_DURATION_SEC)}s）"
    elif dur < 8:
        importable = False
        unavailable_reason = "音频时长过短（< 8 秒）"

    if importable:
        _cache_put("jamendo", tid, {
            "source": "jamendo",
            "track_id": tid,
            "title": title,
            "artist": artist,
            "download_url": dl_url,
            "ext": ".mp3",
            "audio_type": "full_cc",
            "duration": dur,
        })

    return {
        "source": "jamendo",
        "source_label": "Jamendo CC 曲库",
        "track_id": tid,
        "title": title,
        "artist": artist,
        "album": album,
        "duration": round(dur, 1),
        "cover_url": cover,
        "preview_url": stream_preview or None,
        "audio_type": "full_cc",
        "audio_badge": "完整版 · CC 开放授权",
        "license_note": f"Creative Commons 授权（{cc_url or '详见 Jamendo 曲目页'}），请保留作者与 Jamendo 署名",
        "attribution_url": share_url,
        "importable": importable,
        "unavailable_reason": unavailable_reason,
    }


def _search_jamendo(query: str, limit: int = 8) -> tuple[list[dict[str, Any]], str | None]:
    if not JAMENDO_CLIENT_ID:
        return [], None

    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    # 1. Primary endpoint: /v3.0/tracks/?search=...
    params = urllib.parse.urlencode({
        "client_id": JAMENDO_CLIENT_ID,
        "format": "json",
        "limit": limit,
        "search": query,
        "audioformat": "mp32",
    })
    try:
        data = _http_get_json(f"https://api.jamendo.com/v3.0/tracks/?{params}")
        for item in (data.get("results") or []):
            tid = str(item.get("id") or "").strip()
            if not tid or tid in seen_ids:
                continue
            seen_ids.add(tid)
            results.append(_build_jamendo_track_entry(
                tid=tid,
                title=str(item.get("name") or "Untitled").strip(),
                artist=str(item.get("artist_name") or "Unknown Artist").strip(),
                album=str(item.get("album_name") or "").strip(),
                dur=float(item.get("duration") or 0),
                cover=str(item.get("album_image") or item.get("image") or "").strip(),
                dl_allowed=bool(item.get("audiodownload_allowed")),
                dl_url=str(item.get("audiodownload") or "").strip(),
                stream_preview=str(item.get("audio") or "").strip(),
                share_url=str(item.get("shareurl") or f"https://www.jamendo.com/track/{tid}").strip(),
                cc_url=str(item.get("license_ccurl") or "").strip(),
            ))
    except Exception as exc:
        return [], f"Jamendo CC 曲库搜索暂不可用：{exc}"

    # 2. Fallback: Jamendo's /tracks fulltext index occasionally returns 0 on free apps;
    #    query /albums/tracks and /artists/tracks using namesearch (>= 2 chars) to retrieve real CC tracks.
    if len(results) < limit:
        token = query.strip()
        # Use first meaningful word if multi-word phrase returned nothing
        tokens_to_try = [token]
        words = [w for w in re.split(r"\s+", token) if len(w) >= 2]
        if len(words) > 1:
            tokens_to_try.append(words[0])

        for kw in tokens_to_try:
            if len(kw) < 2 or len(results) >= limit:
                continue
            for ep in ("albums/tracks", "artists/tracks"):
                if len(results) >= limit:
                    break
                ep_params = urllib.parse.urlencode({
                    "client_id": JAMENDO_CLIENT_ID,
                    "format": "json",
                    "namesearch": kw,
                    "limit": 4,
                    "audioformat": "mp32",
                })
                try:
                    fb = _http_get_json(f"https://api.jamendo.com/v3.0/{ep}/?{ep_params}")
                except Exception:
                    continue
                for group in (fb.get("results") or []):
                    g_artist = str(group.get("artist_name") or group.get("name") or "Unknown Artist").strip()
                    g_album = str(group.get("name") or "").strip() if ep == "albums/tracks" else ""
                    g_cover = str(group.get("image") or "").strip()
                    for tr in (group.get("tracks") or [])[:3]:
                        tid = str(tr.get("id") or "").strip()
                        if not tid or tid in seen_ids:
                            continue
                        seen_ids.add(tid)
                        results.append(_build_jamendo_track_entry(
                            tid=tid,
                            title=str(tr.get("name") or "Untitled").strip(),
                            artist=g_artist,
                            album=str(tr.get("album_name") or g_album).strip(),
                            dur=float(tr.get("duration") or 0),
                            cover=str(tr.get("album_image") or tr.get("image") or g_cover).strip(),
                            dl_allowed=bool(tr.get("audiodownload_allowed")),
                            dl_url=str(tr.get("audiodownload") or "").strip(),
                            stream_preview=str(tr.get("audio") or "").strip(),
                            share_url=f"https://www.jamendo.com/track/{tid}",
                            cc_url=str(tr.get("license_ccurl") or "").strip(),
                        ))
                        if len(results) >= limit:
                            break
            if results:
                break

    return results[:limit], None


def search_online_music(query: str, source: str = "all", limit: int = 8) -> dict[str, Any]:
    """Search configured legal online music sources by song title / artist keywords."""
    if not ONLINE_MUSIC_ENABLED:
        raise RuntimeError("在线音乐搜索功能已在服务端配置中关闭（ONLINE_MUSIC_ENABLED=false），请使用本地上传。")

    q = (query or "").strip()
    if len(q) < 1:
        raise ValueError("请输入歌曲名、歌手名或风格关键词。")
    if len(q) > 100:
        raise ValueError("搜索关键词过长（最多 100 字符）。")

    active_ids = [s["id"] for s in get_available_music_sources() if s["ready"]]
    if not active_ids:
        raise RuntimeError("当前未启用任何可用的在线音乐来源，请检查服务端 ONLINE_MUSIC_SOURCES 配置或使用本地上传。")

    req_src = (source or "all").strip().lower()
    if req_src != "all":
        if req_src not in active_ids:
            raise ValueError(f"音乐来源 {req_src!r} 未启用或未配置密钥。")
        target_sources = [req_src]
    else:
        target_sources = active_ids

    all_tracks: list[dict[str, Any]] = []
    warnings: list[str] = []
    per_source_limit = limit if len(target_sources) == 1 else max(4, min(6, limit))

    for src in target_sources:
        if src == "jamendo":
            items, warn = _search_jamendo(q, limit=per_source_limit)
        elif src == "audius":
            items, warn = _search_audius(q, limit=per_source_limit)
        elif src == "itunes":
            items, warn = _search_itunes(q, limit=per_source_limit)
        else:
            continue
        all_tracks.extend(items)
        if warn:
            warnings.append(warn)

    return {
        "query": q,
        "source": req_src,
        "tracks": all_tracks,
        "warnings": warnings,
        "sources": get_available_music_sources(),
    }


def _safe_filename_stem(title: str, artist: str) -> str:
    base = f"{artist} - {title}" if artist else title
    cleaned = re.sub(r'[\\/:*?"<>|\r\n]+', "_", base).strip(" ._")
    return (cleaned or "online_track")[:80]


def fetch_online_track_audio(source: str, track_id: str) -> tuple[str, bytes, dict[str, Any]]:
    """Download audio bytes for a previously searched & verified legal track.

    Returns `(suggested_filename, audio_bytes, track_meta)`.
    Never accepts raw arbitrary URLs from clients and fails loudly if audio cannot be retrieved.
    """
    if not ONLINE_MUSIC_ENABLED:
        raise RuntimeError("在线音乐搜索与获取功能已关闭，请使用本地上传。")

    src = (source or "").strip().lower()
    tid = (track_id or "").strip()
    if not src or not tid:
        raise ValueError("缺少有效的曲目来源或曲目 ID。")

    cached = _cache_get(src, tid)
    if not cached:
        raise ValueError("该曲目的搜索会话已过期或不可导入，请重新搜索后再选择导入。")

    download_url = cached["download_url"]
    _assert_safe_public_https_url(download_url)

    max_bytes = MAX_UPLOAD_MB * 1024 * 1024
    req = urllib.request.Request(
        download_url,
        headers={"User-Agent": "PixelMVStudio/1.0 (LegalMusicImport)"},
        method="GET",
    )
    ctx = _build_ssl_context()

    try:
        with urllib.request.urlopen(req, timeout=max(30.0, ONLINE_MUSIC_TIMEOUT_SEC * 2), context=ctx) as resp:
            # Verify post-redirect URL stays safe HTTPS & public
            final_url = resp.geturl()
            if final_url:
                _assert_safe_public_https_url(final_url)

            ctype = (resp.headers.get("Content-Type") or "").lower()
            clen = resp.headers.get("Content-Length")
            if clen and clen.isdigit() and int(clen) > max_bytes:
                raise ValueError(f"在线音频文件超过系统上限（最大 {MAX_UPLOAD_MB} MB），请更换较短曲目或本地裁剪后上传。")

            buf = bytearray()
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                buf.extend(chunk)
                if len(buf) > max_bytes:
                    raise ValueError(f"在线音频下载超出大小限制（最大 {MAX_UPLOAD_MB} MB），已中止。")
    except urllib.error.HTTPError as he:
        if he.code in (401, 403, 451):
            raise RuntimeError(f"该曲目当前受版权或地区访问限制无法获取（HTTP {he.code}），请选择其他曲目或使用本地上传。")
        if he.code == 404:
            raise RuntimeError("该曲目音频源已下架或不存在（HTTP 404），请更换其他曲目。")
        raise RuntimeError(f"在线音频获取失败（HTTP {he.code}），请稍后重试或使用本地上传。")
    except urllib.error.URLError as ue:
        raise RuntimeError(f"无法连接音乐源服务器获取音频（网络异常或地区不可达）：{ue.reason}")
    except TimeoutError:
        raise RuntimeError("在线音频下载超时，请稍后重试或使用本地上传。")

    if len(buf) < 4096:
        raise RuntimeError("获取到的在线音频数据为空或不完整，无法导入。请更换曲目或使用本地上传。")

    # Validate audio magic bytes (some CDNs such as Jamendo return audio bytes with text/html headers)
    head = bytes(buf[:32])
    head_low = head.lstrip().lower()
    if head_low.startswith((b"<!doctype", b"<html", b"<?xml", b"{")):
        raise RuntimeError("音乐来源返回了网页或错误信息而非音频流，可能受版权或地区限制，请更换曲目或使用本地上传。")

    ext = cached.get("ext") or ".mp3"
    if head[:3] == b"ID3" or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):
        ext = ".mp3"
    elif b"ftyp" in head[:16]:
        ext = ".m4a"
    elif head[:4] == b"fLaC":
        ext = ".flac"
    elif head[:4] == b"OggS":
        ext = ".ogg"
    elif head[:4] == b"RIFF":
        ext = ".wav"
    elif "mp4" in ctype or "m4a" in ctype:
        ext = ".m4a"
    elif "mpeg" in ctype:
        ext = ".mp3"
    elif "ogg" in ctype:
        ext = ".ogg"
    elif "wav" in ctype:
        ext = ".wav"

    filename = f"{_safe_filename_stem(cached['title'], cached['artist'])}{ext}"
    return filename, bytes(buf), cached
