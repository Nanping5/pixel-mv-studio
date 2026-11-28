"""Pure AI-Native Skill-Driven Cinema Agent Harness (Zero Preset Themes, Zero Preset Scene Templates).

Directly loads the official `pixel-mv-maker` Skill craft specifications (`visual-design-guide.md`
and `engine-api.md`) and orchestrates a multi-stage high-density generation pipeline:
  - Phase 1: Autonomous Original Theme Ideation (5 fresh, contrasting visual worlds)
  - Phase 2A: Cinema Director & Layered Art Blueprint (8 distinct rich scenes + full shot timeline)
  - Phase 2B: Concurrent 2-Batch High-Density 16-bit Pixel Art CodeGen (500-850 lines total)
  - Phase 3: Deterministic Router Assembly + Strict AST Guard + Live Smoke Render & Visual Density Gate
"""

from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import ssl
import urllib.error
import urllib.request
from functools import lru_cache
from typing import Any, Callable

from .code_guard import validate_generated_scenes_code
from .config import (
    ANTHROPIC_VERSION,
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MODEL,
    LLM_PROTOCOL,
    LLM_TIMEOUT_SEC,
    SKILL_DIR,
)


def _build_ssl_context() -> ssl.SSLContext:
    """Build a strict TLS context using explicit CA, OS native trust store, or certifi."""
    ca_file = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
    if ca_file and os.path.isfile(ca_file):
        return ssl.create_default_context(cafile=ca_file)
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


@lru_cache(maxsize=1)
def _load_skill_visual_craft_guide() -> str:
    """Load cinema-grade visual design & anti-monotony rules directly from the pixel-mv-maker Skill."""
    guide_path = SKILL_DIR / "references" / "visual-design-guide.md"
    if guide_path.is_file():
        text = guide_path.read_text(encoding="utf-8")
        # Extract Section 2 (Anti-Monotony & Non-Character Storytelling) & Section 3 (High-Density 16-Bit Checklist)
        m = re.search(r"(## 2\. Anti-Monotony[\s\S]*)", text)
        if m:
            return m.group(1).strip()
        return text[-3500:].strip()
    return (
        "Enforce 3-layer 16-bit visual depth on every frame (sky/backdrop + textured mid-ground architecture/nature/macro + "
        "foreground framing & dynamic particles). Strictly avoid sparse geometric minimalism (empty gradient + single circle/thin lines)."
    )


@lru_cache(maxsize=1)
def _load_skill_engine_api_doc() -> str:
    """Load the official pixel_engine.py API reference & high-density example from the Skill."""
    api_path = SKILL_DIR / "references" / "engine-api.md"
    if api_path.is_file():
        return api_path.read_text(encoding="utf-8").strip()
    return """Available low-level pixel-art drawing primitives in `import pixel_engine as pe`:
Canvas globals: pe.PW, pe.PH, pe.W, pe.H, pe.SCALE (never hardcode 240/136).
Logical primitives: pe.new_canvas, pe.lerp_color, pe.dither_vgrad, pe.fill_rect, pe.blend_rect,
pe.put_px, pe.draw_circle_px, pe.draw_line_px, pe.draw_star_px, pe.draw_starfield_px,
pe.draw_rich_cloud_px, pe.draw_mountain_range_px, pe.draw_ocean_waves_px, pe.draw_water_reflection_px,
pe.draw_branch_px, pe.draw_gear_px, pe.draw_tree_px, pe.draw_skyline_px.
Post-processing (after frame = pe.upscale_pixel_canvas(c)):
pe.add_radial_glow, pe.add_sunbeams, pe.add_bokeh_particles, pe.add_letterbox, pe.add_vignette."""


def _require_llm_config():
    if not LLM_API_KEY:
        raise RuntimeError(
            "未配置 LLM_API_KEY。本系统不套用预设主题或固定画面模板，所有主题构思与每一幕像素代码均由 AI 实时自主生成，请在 .env 中配置 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL。"
        )


def _split_system_and_turns(messages: list[dict], merge_consecutive: bool = False) -> tuple[str, list[dict]]:
    """Extract system prompts and optionally merge consecutive same-role messages (required by Anthropic)."""
    sys_parts: list[str] = []
    turns: list[dict] = []
    for m in messages:
        role = str(m.get("role") or "user").strip()
        content = str(m.get("content") or "")
        if role == "system":
            if content:
                sys_parts.append(content)
            continue
        norm_role = "assistant" if role == "assistant" else "user"
        if merge_consecutive and turns and turns[-1]["role"] == norm_role:
            turns[-1]["content"] = f"{turns[-1]['content']}\n\n{content}".strip()
        else:
            turns.append({"role": norm_role, "content": content})
    if merge_consecutive and (not turns or turns[0]["role"] != "user"):
        turns.insert(0, {"role": "user", "content": "请按系统要求开始执行。"})
    return "\n\n".join(sys_parts).strip(), turns


def _build_protocol_url(base_url: str, protocol: int) -> str:
    b = base_url.rstrip("/")
    if protocol == 0:
        return b if b.endswith("/chat/completions") else f"{b}/chat/completions"
    if protocol == 1:
        return b if b.endswith("/responses") else f"{b}/responses"
    if protocol == 2:
        if b.endswith("/messages"):
            return b
        if b.endswith("/v1"):
            return f"{b}/messages"
        return f"{b}/v1/messages"
    raise RuntimeError(f"不支持的 LLM_PROTOCOL: {protocol}")


def _call_openai_chat_stream(messages: list[dict], temperature: float, json_mode: bool,
                             max_tokens: int, disable_thinking: bool,
                             base_url: str, api_key: str, model: str,
                             timeout_sec: float) -> tuple[str, str, int]:
    """Protocol 0: OpenAI Chat Completions (/chat/completions) via SSE streaming."""
    url = _build_protocol_url(base_url, 0)

    def _post_stream(tok_limit: int, use_disable_thinking: bool, use_temp: bool) -> tuple[str, str, int]:
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": tok_limit,
            "stream": True,
            "messages": messages,
        }
        if use_temp:
            body["temperature"] = temperature
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if use_disable_thinking:
            body["thinking"] = {"type": "disabled"}
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        ctx = _build_ssl_context()
        chunks: list[str] = []
        reasoning_chars = 0
        finish_reason = "stop"
        with urllib.request.urlopen(req, timeout=timeout_sec, context=ctx) as resp:
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    ev = json.loads(payload)
                except Exception:
                    continue
                choices = ev.get("choices") or []
                if not choices:
                    continue
                c0 = choices[0]
                if c0.get("finish_reason"):
                    finish_reason = str(c0["finish_reason"])
                delta = c0.get("delta") or {}
                txt = delta.get("content")
                if txt:
                    chunks.append(txt)
                rtxt = delta.get("reasoning_content")
                if rtxt:
                    reasoning_chars += len(rtxt)
        return "".join(chunks).strip(), finish_reason, reasoning_chars

    tok_candidates = [max_tokens]
    for fallback_tok in (16384, 8192):
        if fallback_tok < tok_candidates[-1]:
            tok_candidates.append(fallback_tok)

    use_dt = disable_thinking
    use_temp = True
    idx = 0
    while idx < len(tok_candidates):
        tok_limit = tok_candidates[idx]
        try:
            return _post_stream(tok_limit, use_dt, use_temp)
        except urllib.error.HTTPError as he:
            detail = he.read().decode("utf-8", errors="replace")[:400]
            low = detail.lower()
            if he.code == 400 and use_dt and ("thinking" in low or "unknown" in low or "extra" in low or "unrecognized" in low):
                use_dt = False
                continue
            if he.code == 400 and use_temp and "temperature" in low:
                use_temp = False
                continue
            if he.code == 400 and "max_tokens" in low and idx + 1 < len(tok_candidates):
                idx += 1
                continue
            raise RuntimeError(f"LLM API 请求失败 [Protocol 0 / OpenAI Chat] (HTTP {he.code}): {detail}")
        except Exception as exc:
            raise RuntimeError(f"LLM API 调用异常 [Protocol 0 / OpenAI Chat]: {exc}")

    raise RuntimeError("LLM API 请求失败 [Protocol 0]: 无法匹配可用的 max_tokens 配置")


def _call_openai_responses_stream(messages: list[dict], temperature: float, json_mode: bool,
                                  max_tokens: int, disable_thinking: bool,
                                  base_url: str, api_key: str, model: str,
                                  timeout_sec: float) -> tuple[str, str, int]:
    """Protocol 1: OpenAI Responses API (/responses) via SSE streaming."""
    url = _build_protocol_url(base_url, 1)
    instructions, turns = _split_system_and_turns(messages, merge_consecutive=False)

    def _post_stream(tok_limit: int, use_temp: bool, use_json_fmt: bool) -> tuple[str, str, int]:
        body: dict[str, Any] = {
            "model": model,
            "input": turns,
            "max_output_tokens": tok_limit,
            "stream": True,
        }
        if instructions:
            body["instructions"] = instructions
        if use_temp:
            body["temperature"] = temperature
        if use_json_fmt:
            body["text"] = {"format": {"type": "json_object"}}
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        ctx = _build_ssl_context()
        chunks: list[str] = []
        fallback_completed_chunks: list[str] = []
        reasoning_chars = 0
        finish_reason = "stop"
        with urllib.request.urlopen(req, timeout=timeout_sec, context=ctx) as resp:
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    ev = json.loads(payload)
                except Exception:
                    continue
                ev_type = str(ev.get("type") or "")
                if ev_type == "response.output_text.delta":
                    d = ev.get("delta")
                    if isinstance(d, str):
                        chunks.append(d)
                elif ev_type in ("response.reasoning_text.delta", "response.reasoning_summary_text.delta"):
                    d = ev.get("delta")
                    if isinstance(d, str):
                        reasoning_chars += len(d)
                elif ev_type in ("response.completed", "response.incomplete"):
                    r_obj = ev.get("response") or {}
                    status = str(r_obj.get("status") or "")
                    inc_reason = str((r_obj.get("incomplete_details") or {}).get("reason") or "")
                    if status == "incomplete" or inc_reason == "max_output_tokens":
                        finish_reason = "length"
                    else:
                        finish_reason = "stop"
                    # Fallback extraction if a proxy omits delta events and only emits completed output
                    if not chunks:
                        for item in r_obj.get("output") or []:
                            if item.get("type") == "message":
                                for part in item.get("content") or []:
                                    if part.get("type") in ("output_text", "text") and part.get("text"):
                                        fallback_completed_chunks.append(str(part["text"]))
                elif ev_type in ("response.failed", "error"):
                    err_info = ev.get("error") or (ev.get("response") or {}).get("error") or ev
                    raise RuntimeError(f"Responses API 流式返回错误: {err_info}")
        text = "".join(chunks or fallback_completed_chunks).strip()
        return text, finish_reason, reasoning_chars

    tok_candidates = [max_tokens]
    for fallback_tok in (16384, 8192):
        if fallback_tok < tok_candidates[-1]:
            tok_candidates.append(fallback_tok)

    use_temp = True
    use_json_fmt = json_mode
    idx = 0
    while idx < len(tok_candidates):
        tok_limit = tok_candidates[idx]
        try:
            return _post_stream(tok_limit, use_temp, use_json_fmt)
        except urllib.error.HTTPError as he:
            detail = he.read().decode("utf-8", errors="replace")[:400]
            low = detail.lower()
            if he.code == 400 and use_temp and "temperature" in low:
                use_temp = False
                continue
            if he.code == 400 and use_json_fmt and ("text" in low or "format" in low or "json_object" in low):
                use_json_fmt = False
                continue
            if he.code == 400 and "max_output_tokens" in low and idx + 1 < len(tok_candidates):
                idx += 1
                continue
            raise RuntimeError(f"LLM API 请求失败 [Protocol 1 / OpenAI Responses] (HTTP {he.code}): {detail}")
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(f"LLM API 调用异常 [Protocol 1 / OpenAI Responses]: {exc}")

    raise RuntimeError("LLM API 请求失败 [Protocol 1]: 无法匹配可用的 max_output_tokens 配置")


def _call_anthropic_messages_stream(messages: list[dict], temperature: float, json_mode: bool,
                                    max_tokens: int, disable_thinking: bool,
                                    base_url: str, api_key: str, model: str,
                                    timeout_sec: float) -> tuple[str, str, int]:
    """Protocol 2: Anthropic Messages API (/v1/messages) via SSE streaming."""
    url = _build_protocol_url(base_url, 2)
    system_text, turns = _split_system_and_turns(messages, merge_consecutive=True)

    def _post_stream(tok_limit: int, use_temp: bool) -> tuple[str, str, int]:
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": tok_limit,
            "stream": True,
            "messages": turns,
        }
        if system_text:
            body["system"] = system_text
        if use_temp:
            body["temperature"] = temperature
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": ANTHROPIC_VERSION,
            },
            method="POST",
        )
        ctx = _build_ssl_context()
        chunks: list[str] = []
        reasoning_chars = 0
        finish_reason = "stop"
        with urllib.request.urlopen(req, timeout=timeout_sec, context=ctx) as resp:
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if not payload or payload == "[DONE]":
                    continue
                try:
                    ev = json.loads(payload)
                except Exception:
                    continue
                ev_type = str(ev.get("type") or "")
                if ev_type == "content_block_delta":
                    delta = ev.get("delta") or {}
                    dtype = delta.get("type")
                    if dtype == "text_delta" and delta.get("text"):
                        chunks.append(str(delta["text"]))
                    elif dtype == "thinking_delta" and delta.get("thinking"):
                        reasoning_chars += len(str(delta["thinking"]))
                elif ev_type == "message_delta":
                    delta = ev.get("delta") or {}
                    stop_r = delta.get("stop_reason")
                    if stop_r == "max_tokens":
                        finish_reason = "length"
                    elif stop_r:
                        finish_reason = "stop"
                elif ev_type == "error":
                    raise RuntimeError(f"Anthropic Messages 流式返回错误: {ev.get('error') or ev}")
        return "".join(chunks).strip(), finish_reason, reasoning_chars

    tok_candidates = [max_tokens]
    for fallback_tok in (16384, 8192, 4096):
        if fallback_tok < tok_candidates[-1]:
            tok_candidates.append(fallback_tok)

    use_temp = True
    idx = 0
    while idx < len(tok_candidates):
        tok_limit = tok_candidates[idx]
        try:
            return _post_stream(tok_limit, use_temp)
        except urllib.error.HTTPError as he:
            detail = he.read().decode("utf-8", errors="replace")[:400]
            low = detail.lower()
            if he.code == 400 and use_temp and "temperature" in low:
                use_temp = False
                continue
            if he.code == 400 and "max_tokens" in low and idx + 1 < len(tok_candidates):
                idx += 1
                continue
            raise RuntimeError(f"LLM API 请求失败 [Protocol 2 / Anthropic Messages] (HTTP {he.code}): {detail}")
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(f"LLM API 调用异常 [Protocol 2 / Anthropic Messages]: {exc}")

    raise RuntimeError("LLM API 请求失败 [Protocol 2]: 无法匹配可用的 max_tokens 配置")


def _call_llm_raw(messages: list[dict], temperature: float = 0.8,
                  json_mode: bool = False, max_tokens: int = 8192,
                  disable_thinking: bool = False,
                  *,
                  protocol: int | None = None,
                  base_url: str | None = None,
                  api_key: str | None = None,
                  model: str | None = None) -> tuple[str, str, int]:
    """Unified streaming LLM dispatcher supporting 3 protocols configured via LLM_PROTOCOL:
      0 = OpenAI Chat Completions (/chat/completions)
      1 = OpenAI Responses API (/responses)
      2 = Anthropic Messages API (/v1/messages)

    Returns (content_text, finish_reason, reasoning_chars).
    """
    eff_key = api_key if api_key is not None else LLM_API_KEY
    if not eff_key:
        _require_llm_config()
    eff_proto = LLM_PROTOCOL if protocol is None else protocol
    eff_base = (base_url if base_url is not None else LLM_BASE_URL).rstrip("/")
    eff_model = model if model is not None else LLM_MODEL
    timeout_sec = max(120.0, LLM_TIMEOUT_SEC)

    if eff_proto == 0:
        return _call_openai_chat_stream(
            messages, temperature, json_mode, max_tokens, disable_thinking,
            eff_base, eff_key, eff_model, timeout_sec,
        )
    if eff_proto == 1:
        return _call_openai_responses_stream(
            messages, temperature, json_mode, max_tokens, disable_thinking,
            eff_base, eff_key, eff_model, timeout_sec,
        )
    if eff_proto == 2:
        return _call_anthropic_messages_stream(
            messages, temperature, json_mode, max_tokens, disable_thinking,
            eff_base, eff_key, eff_model, timeout_sec,
        )
    raise RuntimeError(f"不支持的 LLM_PROTOCOL={eff_proto}，仅支持 0 (OpenAI Chat)、1 (OpenAI Responses)、2 (Anthropic Messages)。")


def _parse_json_lenient(text: str) -> Any:
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\n?", "", s)
        s = re.sub(r"\n?```$", "", s.strip())
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        m = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", s)
        if m:
            return json.loads(m.group(1))
        raise


def _valid_hex(val: Any, fallback: str) -> str:
    if isinstance(val, str):
        v = val.strip()
        if re.match(r"^#[0-9a-fA-F]{6}$", v):
            return v
    return fallback


def ideate_themes_with_ai(title: str, artist: str, duration: float, bpm: float,
                          lyrics: list[dict], energy_profile: list[dict]) -> list[dict]:
    """Phase 1: Autonomously ideate 5 fresh, contrasting visual themes solely from this track's input."""
    lyric_lines = "\n".join(f"[{l['start']:.1f}s] {l['text']}" for l in lyrics[:40] if l.get("text"))
    energy_brief = ", ".join(
        f"{int(e['start'])}s:{e.get('db', -50):.0f}dB" for e in energy_profile[:20]
    )

    sys_prompt = (
        "你是一名遵循 pixel-mv-maker 电影级 16-bit 像素美学标准的音乐视频创意总监。"
        "严禁套用固定预设模板。请根据当前歌曲的歌名、BPM、能量走势与歌词意象，从零自主构思 5 个风格、世界观、色调与空间形态截然不同的原创电影级像素艺术主题。\n"
        "要求：\n"
        "1. 5 个主题彼此差异极大，且都具备丰富的建筑/自然/微距机械/室内光影等具象可绘制像素世界（拒绝过于抽象空洞的“纯线条/纯光点”主题）；\n"
        "2. 打破每幕放人物局限：优先使用壮丽景观、精致微距静物、建筑夜景、海浪山河、雨窗室内、蒸汽齿轮、星云奇观等高密度 16-bit 场景；\n"
        "3. 文案精炼紧凑，严格仅输出合法 JSON 对象（不要多余说明）：\n"
        '{"themes":[{"name":"原创中文名(≤14字)","tagline":"核心具象场景与氛围(20~42字)",'
        '"visual_direction":"多幕色彩弧线与6个以上具象可绘制像素建筑/自然/器物意象(50~110字)","subtitle_theme":"dark或light",'
        '"swatches":["#hex1","#hex2","#hex3","#hex4","#hex5"]}]}'
    )
    user_prompt = (
        f"歌曲名：{title}\n歌手：{artist or '未知'}\n时长：{duration:.1f}s\nBPM：{bpm}\n"
        f"能量走势：{energy_brief or '无'}\n歌词：\n{lyric_lines}"
    )

    last_err = ""
    for attempt in range(2):
        content, finish_reason, reasoning_chars = _call_llm_raw(
            [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}],
            temperature=0.85 if attempt == 0 else 0.5,
            json_mode=True,
            max_tokens=16384,
            disable_thinking=(attempt > 0),
        )
        try:
            parsed = _parse_json_lenient(content)
            items = parsed.get("themes") if isinstance(parsed, dict) else None
            if not isinstance(items, list) or len(items) < 3:
                raise ValueError("返回的 themes 数量不足")
            result = []
            for idx, it in enumerate(items[:5]):
                sw = it.get("swatches") or []
                result.append({
                    "id": f"orig_theme_{idx + 1}",
                    "name": str(it.get("name") or f"原创主题 {idx + 1}").strip()[:28],
                    "tagline": str(it.get("tagline") or "").strip()[:90],
                    "visual_direction": str(it.get("visual_direction") or it.get("tagline") or "").strip()[:280],
                    "subtitle_theme": "light" if it.get("subtitle_theme") == "light" else "dark",
                    "swatches": [
                        _valid_hex(sw[0] if len(sw) > 0 else "", "#121426"),
                        _valid_hex(sw[1] if len(sw) > 1 else "", "#3c2a58"),
                        _valid_hex(sw[2] if len(sw) > 2 else "", "#c85a68"),
                        _valid_hex(sw[3] if len(sw) > 3 else "", "#5ae0ff"),
                        _valid_hex(sw[4] if len(sw) > 4 else "", "#ffd468"),
                    ],
                    "ai_generated": True,
                })
            return result
        except Exception as exc:
            last_err = f"{exc} (finish_reason={finish_reason}, len={len(content)}, reasoning={reasoning_chars})"

    raise RuntimeError(f"AI 主题构思输出解析失败，请重试：{last_err}")


def compute_beat_aligned_shot_times(duration: float, bar_sec: float, shot_count: int) -> list[float]:
    target = max(8, min(32, int(shot_count)))
    bar = max(1.0, min(4.0, float(bar_sec or 2.0)))
    raw_step = duration / float(target)
    starts = [0.0]
    for i in range(1, target):
        t_raw = i * raw_step
        t_snap = round(t_raw / bar) * bar
        if t_snap <= starts[-1] + max(1.6, raw_step * 0.45):
            t_snap = round(t_raw, 2)
        if duration - t_snap >= 1.8:
            starts.append(round(t_snap, 2))
    return starts


def _extract_python_code(raw_text: str) -> str:
    """Robustly extract Python code from <SCENES_PY>...</SCENES_PY> or markdown fence."""
    code = ""
    m_py = re.search(r"<SCENES_PY>([\s\S]*?)</SCENES_PY>", raw_text, re.IGNORECASE)
    if m_py:
        code = m_py.group(1).strip()
    else:
        py_blocks = re.findall(r"```(?:python|py)?\n([\s\S]*?)```", raw_text)
        if py_blocks:
            code = max(py_blocks, key=len).strip()
        else:
            m_open = re.search(r"<SCENES_PY>([\s\S]+)$", raw_text, re.IGNORECASE)
            if m_open and "def scene_" in m_open.group(1):
                code = m_open.group(1).strip()

    if code.startswith("```"):
        code = re.sub(r"^```[a-zA-Z]*\n?", "", code)
        code = re.sub(r"\n?```$", "", code.strip())

    if not code:
        raise ValueError("回复中未找到 <SCENES_PY>...</SCENES_PY> Python 代码块。")
    return code


def _plan_cinema_storyboard_with_ai(
    *,
    title: str,
    artist: str,
    duration: float,
    bpm: float,
    aspect_ratio: str,
    starts: list[float],
    theme: dict,
    lyrics: list[dict],
    energy_profile: list[dict],
    variant_idx: int,
    previous_shots_summary: list[str] | None,
) -> tuple[list[dict], list[dict], list[int], list[int]]:
    """Stage 2A: Cinema Director plans 8 deeply layered 16-bit scenes + full beat-locked shot map."""
    actual_n = len(starts)
    skill_guide = _load_skill_visual_craft_guide()
    lyric_lines = "\n".join(f"[{l['start']:.1f}s - {l['end']:.1f}s] {l['text']}" for l in lyrics[:55] if l.get("text"))
    energy_brief = ", ".join(f"{int(e['start'])}s:{e.get('db', -50):.0f}dB" for e in energy_profile[:20])

    regen_directive = ""
    if variant_idx > 0 and previous_shots_summary:
        regen_directive = f"\n这是第 {variant_idx} 次重新构思，请彻底避开上一版画面：{'; '.join(previous_shots_summary[:8])}\n"

    sys_prompt = f"""你是顶级 16-bit 像素艺术电影导演，严格遵循以下 pixel-mv-maker Skill 视觉设计规范：

{skill_guide}

你的任务是先为本曲制定一份【高密度电影级像素美术蓝图（JSON）】，不要写 Python 代码：
1. 设计 **8 个结构、空间、机位与色彩氛围截然不同的具象 16-bit 电影级场景**（`scene_0` 至 `scene_7`）：
   - **严禁抽象空洞画面**（绝不要“空背景+圆”“几根线”“飘点”）；每个场景必须有具体的可绘制像素地标/建筑/自然奇观/室内光影/微距机械静物！
   - 涵盖多元视角：如广角建筑群/山海夜景、雨窗室内书桌/钢琴厅、微距齿轮/时钟/沙漏/水滴花蕊、石桥湖畔水面倒影、仰拍树冠星月/飞鸟、霓虹雨巷/灯塔悬崖、破晓云海/极光雪峰等（全部紧扣当前歌曲歌词与所选主题从零原创）。
   - 每个场景必须明确规划 **far_layer（远景天空/天体/云海/山脉/天际线）**、**mid_layer（中景多层立体主体+光影描边+纹理细节）**、**fg_layer（前景树枝/窗棂/栏杆/拱门遮挡+雨雪花瓣余烬动态粒子）**、**palette_hex（6个从极暗阴影到最亮高光的丰富色阶，打破单一5色限制）**、**post_fx（光晕/体积光束/虚化/暗角组合）**。
2. 将全曲 {actual_n} 个节拍起始时间点 `{starts}` 映射到这 8 个场景上：
   - **相邻两幕的 `scene_idx` 严禁相同**；
   - 结合歌词情绪与能量起伏安排转场（`cut`/`dissolve`/`flash`/`wipe_lr`/`wipe_rl`）和每幕情绪强度 `mood`（0.1~1.0）。

严格仅输出合法 JSON：
{{
  "wipe_edge_rgb": [240, 190, 120],
  "flash_rgb": [252, 246, 232],
  "scenes": [
    {{
      "idx": 0,
      "name": "场景中文名(≤10字)",
      "camera": "机位视角(如广角远景/雨窗室内/微距特写/极低仰拍)",
      "palette_hex": ["#暗影", "#深调", "#中暗", "#主调", "#亮面", "#高光点缀"],
      "far_layer": "具体远景元素与天体/山海/天际线安排",
      "mid_layer": "具体中景高密度主体与明暗纹理细节",
      "fg_layer": "具体前景框景遮挡物与节拍联动动态粒子",
      "post_fx": "全分辨率光晕/光束/景深虚化/暗角方案"
    }}
  ],
  "shots": [
    {{"start": 0.0, "scene_idx": 0, "label": "短镜头名(≤10字)", "description": "本幕情绪与变化(≤24字)", "transition": "cut", "transition_dur": 0.0, "mood": 0.35}}
  ]
}}"""

    user_prompt = (
        f"歌曲名：{title}\n歌手：{artist or '未知'}\n时长：{duration:.2f}s\nBPM：{bpm}\n"
        f"画幅：{aspect_ratio}\n分镜数：{actual_n}\n起始时间点：{starts}\n"
        f"选定主题：{theme.get('name')}\n"
        f"主题视觉方向：{theme.get('visual_direction') or theme.get('tagline')}\n"
        f"参考主色卡：{theme.get('swatches')}\n"
        f"{regen_directive}"
        f"音频能量：{energy_brief or '无'}\n"
        f"歌词时间轴：\n{lyric_lines}"
    )

    last_err = ""
    for attempt in range(2):
        content, finish_reason, _ = _call_llm_raw(
            [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}],
            temperature=0.78 if attempt == 0 else 0.4,
            json_mode=True,
            max_tokens=16384,
            disable_thinking=True,
        )
        try:
            data = _parse_json_lenient(content)
            raw_scenes = data.get("scenes") if isinstance(data, dict) else None
            raw_shots = data.get("shots") if isinstance(data, dict) else None
            if not isinstance(raw_scenes, list) or len(raw_scenes) < 6:
                raise ValueError("规划的场景蓝图数量不足 6 个")

            # Normalize exactly 8 scene blueprints
            scenes: list[dict] = []
            for i in range(8):
                src = raw_scenes[i % len(raw_scenes)]
                scenes.append({
                    "idx": i,
                    "fn_name": f"scene_{i}",
                    "name": str(src.get("name") or f"电影场景 {i + 1}")[:14],
                    "camera": str(src.get("camera") or "电影广角")[:24],
                    "palette_hex": src.get("palette_hex") or theme.get("swatches") or [],
                    "far_layer": str(src.get("far_layer") or "多层抖动渐变天空、闪烁星野与体积云团"),
                    "mid_layer": str(src.get("mid_layer") or "远近错落山脉/建筑天际线、反光水面与发光细节"),
                    "fg_layer": str(src.get("fg_layer") or "四角有机树枝剪影与节拍联动漂浮粒子"),
                    "post_fx": str(src.get("post_fx") or "主光源径向辉光 + 体积光束 + 柔焦散景 + 暗角"),
                })

            # Normalize all `actual_n` shots with strict anti-consecutive-duplicate guarantee
            shots: list[dict] = []
            prev_sidx = -1
            for i, st in enumerate(starts):
                it = raw_shots[i] if (isinstance(raw_shots, list) and i < len(raw_shots)) else {}
                sidx = int(it.get("scene_idx", i % 8)) % 8
                if sidx == prev_sidx:
                    sidx = (sidx + 1) % 8
                prev_sidx = sidx
                tr = it.get("transition")
                if tr not in ("cut", "dissolve", "flash", "wipe_lr", "wipe_rl"):
                    tr = "cut" if i == 0 else ("wipe_lr" if i % 4 == 0 else "dissolve")
                tdur = float(it.get("transition_dur", 0.0 if tr == "cut" else 0.65))
                if tr == "cut":
                    tdur = 0.0
                else:
                    tdur = max(0.35, min(1.1, tdur))
                mood = max(0.1, min(1.0, float(it.get("mood", 0.3 + 0.6 * (i / max(1, actual_n - 1))))))
                shots.append({
                    "start": st,
                    "scene_idx": sidx,
                    "label": str(it.get("label") or scenes[sidx]["name"])[:14],
                    "description": str(it.get("description") or scenes[sidx]["mid_layer"])[:48],
                    "transition": tr,
                    "transition_dur": round(tdur, 2),
                    "mood": round(mood, 2),
                })

            def _norm_rgb(v, fb):
                if isinstance(v, list) and len(v) == 3:
                    try:
                        return [max(0, min(255, int(c))) for c in v]
                    except Exception:
                        pass
                return fb

            wipe_rgb = _norm_rgb(data.get("wipe_edge_rgb"), [240, 198, 128])
            flash_rgb = _norm_rgb(data.get("flash_rgb"), [252, 248, 238])
            return scenes, shots, wipe_rgb, flash_rgb
        except Exception as exc:
            last_err = f"{exc} (finish_reason={finish_reason})"

    raise RuntimeError(f"AI 电影分镜蓝图规划失败：{last_err}")


def _generate_scene_batch_with_ai(
    *,
    batch_tag: str,
    scene_specs: list[dict],
    title: str,
    artist: str,
    theme: dict,
    aspect_ratio: str,
    bpm: float,
    extra_feedback: str = "",
) -> str:
    """Stage 2B worker: Generate 4 cinema-grade, high-density 16-bit pixel scene functions."""
    skill_guide = _load_skill_visual_craft_guide()
    engine_api = _load_skill_engine_api_doc()
    expected_fns = [s["fn_name"] for s in scene_specs]
    prefix = f"_{batch_tag}_"

    sys_prompt = f"""你是一名顶级 16-bit 像素艺术插画师与 Python 渲染工程师，严格执行 `pixel-mv-maker` Skill 最高美术工艺标准！

=== Skill 视觉工艺规范 ===
{skill_guide}

=== pixel_engine.py 完整渲染 API ===
{engine_api}

=== 本批次高密度编程铁律（务必逐条落实）===
1. 你需要专注实现以下 **4 个独立电影级场景函数**：`{expected_fns}`。
   每个函数的函数签名必须严格为：
   `def scene_X(t: float, local_t: float, feat: dict, mood: float = 0.5) -> np.ndarray:`
2. **拒绝简陋！电影级 16-bit 高密度美术标准（核心！）**：
   - 每个场景函数必须编写 **50–85 行高密度绘制代码**，构建至少 **5 个完整视觉层**：
     - **Layer 1（天穹/底景）**：多段色彩 `pe.dither_vgrad`（至少 3-4 个色标，丰富色阶，绝不单调死灰）+ 天体/星野 `pe.draw_starfield_px` / 体积云 `pe.draw_rich_cloud_px` / 光环或极光带；
     - **Layer 2（远景结构）**：多层视差远山 `pe.draw_mountain_range_px`（近山深、远山浅带雾气）、亮灯城市天际线 `pe.draw_skyline_px`、或远景海岸线/拱廊轮廓；
     - **Layer 3（中景高密度主体）**：紧密贴合本场景蓝图绘制**具象丰富的 16-bit 主体**——例如：带屋檐/砖缝/暖光窗格的建筑楼阁、多重海浪 `pe.draw_ocean_waves_px` + 碎光水面倒影 `pe.draw_water_reflection_px`、多枚咬合旋转齿轮 `pe.draw_gear_px` + 金属铆钉光泽、四季树群 `pe.draw_tree_px`、石桥栏杆与灯笼、雨夜落地窗棂与室内灯具钢琴等；所有主体必须具备**阴影面 + 主色调 + 1px 亮高光描边**！
     - **Layer 4（前景框景与动态氛围）**：利用屏幕四角或边缘绘制 `pe.draw_branch_px` 有机树枝/窗框剪影/铁艺柱体形成电影景深纵深，叠加响应 `feat["beat_pulse"]` / `feat["kick"]` / `feat["mid"]` / `feat["high"]` 的动态雨丝、雪片、花瓣、星火、光尘或海雾；
     - **Layer 5（全分辨率电影后期）**：必须调用 `frame = pe.upscale_pixel_canvas(c)`，然后叠加 **至少 2–3 种**全分辨率电影大气特效（`pe.add_radial_glow`、`pe.add_sunbeams`、`pe.add_bokeh_particles`、`pe.add_vignette`，视情况加 `pe.add_letterbox(frame, bar_h=12, ...)`），让像素画瞬间具备电影胶片感！
   - **严格禁止**：“空荡渐变背景 + 1 个大圆”、“几根弯曲细线”、“孤立的几个像素点”！
   - **不要在画面中手写歌名/歌手文字**（引擎会自动在片头片尾绘制精美像素标题卡）。
3. **动态画幅与安全边界**：
   - 严禁写死 240/136，所有坐标均按 `pe.PW`、`pe.PH` 比例计算；底部 16%（`int(pe.PH * 0.84)` 以下）预留字幕安全区，核心焦点放在 `0.15 * pe.PH ~ 0.78 * pe.PH`。
   - 性能要求：优先使用 `pixel_engine` 内置向量化原语与 NumPy 切片，**严禁在 `for y in range(pe.PH): for x in range(pe.PW):` 中做逐像素 Python 双重循环**（会渲染超时）。
4. **命名隔离与安全沙箱**：
   - 仅允许导入 `math`, `random`, `colorsys`, `numpy as np`, `pixel_engine as pe`；严禁 `os/sys/open/eval/exec` 和双下划线魔术属性。
   - 任何你自定义的私有辅助函数或常量请统一以 `{prefix}` 开头（如 `{prefix}draw_lantern`、`{prefix}rain`），避免与其他批次冲突。
   - **不要写 `build_router()`**（系统将自动把各批次拼接组装成完整路由）。

请直接输出 `<SCENES_PY>...</SCENES_PY>` 代码块，不要附加长篇解释。"""

    specs_json = json.dumps(scene_specs, ensure_ascii=False, indent=2)
    user_prompt = (
        f"歌曲：{title} - {artist or '未知'} | BPM：{bpm} | 画幅：{aspect_ratio}\n"
        f"选定主题：{theme.get('name')}（{theme.get('visual_direction') or theme.get('tagline')}）\n"
        f"本批次需实现的 4 个电影级高密度 16-bit 场景蓝图：\n{specs_json}\n"
        f"{extra_feedback}\n"
        f"请立即输出包含 `{expected_fns}` 全部 4 个高密度场景函数的 <SCENES_PY>...</SCENES_PY>！"
    )

    allow_thinking = os.environ.get("LLM_CODEGEN_THINKING", "0").strip().lower() in ("1", "true", "yes")
    base_messages = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": user_prompt},
    ]
    messages = list(base_messages)

    last_err = ""
    for attempt in range(3):
        raw_text, finish_reason, r_chars = _call_llm_raw(
            messages,
            temperature=0.72 if attempt == 0 else 0.3,
            json_mode=False,
            max_tokens=32768,
            disable_thinking=(not allow_thinking) or (attempt > 0),
        )
        if finish_reason == "length" and "<SCENES_PY>" in raw_text.upper() and "</SCENES_PY>" not in raw_text.upper():
            cont_msgs = list(messages) + [
                {"role": "assistant", "content": raw_text},
                {"role": "user", "content": "输出被截断，请紧接着上一行末尾继续补全剩余 Python 代码并以 </SCENES_PY> 结束，不要重复前面内容。"},
            ]
            cont_text, cont_finish, _ = _call_llm_raw(
                cont_msgs, temperature=0.2, json_mode=False, max_tokens=16384, disable_thinking=True
            )
            raw_text = raw_text + "\n" + cont_text
            finish_reason = cont_finish

        try:
            code = _extract_python_code(raw_text)
        except Exception as exc:
            last_err = f"批次 {batch_tag} 提取失败 (finish={finish_reason}, reasoning={r_chars}): {exc}"
            messages = list(base_messages) + [{
                "role": "user",
                "content": f"上次回复未正确包含 <SCENES_PY>...</SCENES_PY>（{last_err}）。请直接输出合法完整的 Python 代码块。",
            }]
            continue

        # Strip any accidental build_router if the model still wrote one
        safe_ok, safe_err = validate_generated_scenes_code(code, require_build_router=False)
        if not safe_ok:
            last_err = f"批次 {batch_tag} 安全/语法错误: {safe_err}"
            messages = list(base_messages) + [
                {"role": "assistant", "content": f"<SCENES_PY>\n{code}\n</SCENES_PY>"},
                {"role": "user", "content": f"你的代码未通过安全或语法校验：{safe_err}。请修复并完整输出 <SCENES_PY>...</SCENES_PY>。"},
            ]
            continue

        missing_fns = [fn for fn in expected_fns if f"def {fn}(" not in code]
        if missing_fns:
            last_err = f"批次 {batch_tag} 缺少场景函数: {missing_fns}"
            messages = list(base_messages) + [
                {"role": "assistant", "content": f"<SCENES_PY>\n{code}\n</SCENES_PY>"},
                {"role": "user", "content": f"代码中缺少必须定义的函数：{missing_fns}。请补全全部 4 个函数 `{expected_fns}` 并输出完整 <SCENES_PY>...</SCENES_PY>。"},
            ]
            continue

        return code

    raise RuntimeError(f"AI 高密度场景批次 {batch_tag} 生成失败：{last_err}")


def _strip_imports(code: str) -> str:
    """Remove duplicate standard imports from batch code before unified assembly."""
    kept = []
    for line in code.splitlines():
        s = line.strip()
        if re.match(r"^(import\s+(math|random|colorsys|numpy|pixel_engine)\b|from\s+(math|random|colorsys|numpy|pixel_engine)\s+import\b)", s):
            continue
        kept.append(line)
    return "\n".join(kept).strip()


def _assemble_scenes_module(batch1_code: str, batch2_code: str, shots: list[dict],
                            wipe_rgb: list[int], flash_rgb: list[int]) -> str:
    """Deterministically assemble Batch 1 + Batch 2 + beat-synced TimelineRouter into `scenes.py`."""
    b1 = _strip_imports(batch1_code)
    b2 = _strip_imports(batch2_code)

    timeline_lines = []
    for sh in shots:
        sidx = int(sh["scene_idx"]) % 8
        mood = float(sh.get("mood", 0.5))
        tr = sh["transition"]
        tdur = float(sh["transition_dur"])
        timeline_lines.append(
            f"        ({float(sh['start']):.2f}, _bind_mood(scene_{sidx}, {mood:.2f}), {tr!r}, {tdur:.2f}),"
        )
    tl_body = "\n".join(timeline_lines)

    return f"""import math
import random
import colorsys
import numpy as np
import pixel_engine as pe


# ======================== BATCH 1: SCENES 0..3 ========================
{b1}


# ======================== BATCH 2: SCENES 4..7 ========================
{b2}


def _bind_mood(fn, mood_val):
    def _wrapped(t, local_t, feat):
        return fn(t, local_t, feat, mood_val)
    return _wrapped


def build_router():
    timeline = [
{tl_body}
    ]
    return pe.TimelineRouter(
        timeline,
        wipe_edge_color=({wipe_rgb[0]}, {wipe_rgb[1]}, {wipe_rgb[2]}),
        flash_color=({flash_rgb[0]}, {flash_rgb[1]}, {flash_rgb[2]}),
    )
"""


def generate_custom_scenes_with_ai(
    *,
    title: str,
    artist: str,
    duration: float,
    bpm: float,
    bar_sec: float,
    aspect_ratio: str,
    shot_count: int,
    theme: dict,
    lyrics: list[dict],
    energy_profile: list[dict],
    variant_idx: int,
    previous_shots_summary: list[str] | None,
    preview_validator: Callable[[str], tuple[bool, str]],
    max_heal_attempts: int = 2,
) -> tuple[list[dict], str]:
    """Full Skill-Driven Cinema Harness:
    Stage 2A (Director Blueprint) -> Stage 2B (Concurrent 2-Batch High-Density CodeGen)
    -> Deterministic Router Assembly -> AST Guard + Live Smoke Render & Visual Density Gate.
    """
    starts = compute_beat_aligned_shot_times(duration, bar_sec, shot_count)

    # Stage 2A: Cinema director plans 8 deeply layered scenes & beat-aligned shot timeline
    scene_specs, shots, wipe_rgb, flash_rgb = _plan_cinema_storyboard_with_ai(
        title=title,
        artist=artist,
        duration=duration,
        bpm=bpm,
        aspect_ratio=aspect_ratio,
        starts=starts,
        theme=theme,
        lyrics=lyrics,
        energy_profile=energy_profile,
        variant_idx=variant_idx,
        previous_shots_summary=previous_shots_summary,
    )

    batch1_specs = scene_specs[:4]
    batch2_specs = scene_specs[4:8]

    # Stage 2B: Generate both high-density 16-bit scene batches concurrently
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(
            _generate_scene_batch_with_ai,
            batch_tag="b1",
            scene_specs=batch1_specs,
            title=title,
            artist=artist,
            theme=theme,
            aspect_ratio=aspect_ratio,
            bpm=bpm,
        )
        f2 = pool.submit(
            _generate_scene_batch_with_ai,
            batch_tag="b2",
            scene_specs=batch2_specs,
            title=title,
            artist=artist,
            theme=theme,
            aspect_ratio=aspect_ratio,
            bpm=bpm,
        )
        batch1_code = f1.result()
        batch2_code = f2.result()

    full_code = _assemble_scenes_module(batch1_code, batch2_code, shots, wipe_rgb, flash_rgb)

    last_err = ""
    for attempt in range(max_heal_attempts + 1):
        safe_ok, safe_err = validate_generated_scenes_code(full_code, require_build_router=True)
        if safe_ok:
            exec_ok, exec_err = preview_validator(full_code)
            if exec_ok:
                clean_shots = [
                    {
                        "start": s["start"],
                        "label": s["label"],
                        "description": s["description"],
                        "transition": s["transition"],
                        "transition_dur": s["transition_dur"],
                    }
                    for s in shots
                ]
                return clean_shots, full_code
            last_err = f"运行/画质校验未通过: {exec_err}"
        else:
            last_err = f"合并代码安全/语法校验未通过: {safe_err}"

        if attempt >= max_heal_attempts:
            break

        # Targeted self-healing: identify whether error belongs to batch 1, batch 2, or both (e.g. density gate)
        err_low = last_err.lower()
        fix_b1 = any(f"scene_{i}" in err_low or "_b1_" in err_low for i in range(4))
        fix_b2 = any(f"scene_{i}" in err_low or "_b2_" in err_low for i in range(4, 8))
        if not fix_b1 and not fix_b2:
            fix_b1 = fix_b2 = True

        fb = f"\n【必须修复的问题】上一次验证未通过：\n{last_err}\n请针对性修复错误并确保每帧具备高密度 16-bit 电影级画面细节！\n"
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(
                _generate_scene_batch_with_ai,
                batch_tag="b1", scene_specs=batch1_specs, title=title, artist=artist,
                theme=theme, aspect_ratio=aspect_ratio, bpm=bpm, extra_feedback=fb,
            ) if fix_b1 else None
            f2 = pool.submit(
                _generate_scene_batch_with_ai,
                batch_tag="b2", scene_specs=batch2_specs, title=title, artist=artist,
                theme=theme, aspect_ratio=aspect_ratio, bpm=bpm, extra_feedback=fb,
            ) if fix_b2 else None
            if f1 is not None:
                batch1_code = f1.result()
            if f2 is not None:
                batch2_code = f2.result()

        full_code = _assemble_scenes_module(batch1_code, batch2_code, shots, wipe_rgb, flash_rgb)

    raise RuntimeError(f"AI 自主生成电影级场景代码经 {max_heal_attempts + 1} 轮自愈后仍未通过：{last_err}")
