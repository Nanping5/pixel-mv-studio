"""Pure AI-Native Lightweight Agent Harness (Zero Preset Themes, Zero Preset Scene Templates).

Supports reasoning/thinking models (e.g. deepseek-flash, deepseek-reasoner, o-series)
where `max_tokens` covers both internal reasoning tokens and final output.
Uses strict JSON for compact theme ideation and a robust dual-block `<SHOTS_JSON>` + `<SCENES_PY>`
protocol for bespoke pixel-art code generation (eliminating JSON string escaping/truncation bugs).
"""

import json
import os
import re
import ssl
import urllib.error
import urllib.request
from typing import Any, Callable

from .code_guard import validate_generated_scenes_code
from .config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_TIMEOUT_SEC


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


ENGINE_PRIMITIVES_DOC = """Available low-level pixel-art drawing primitives in `import pixel_engine as pe`:
Canvas globals (read dynamically inside scene functions, never hardcode 240/136):
  pe.PW, pe.PH (logical pixel width & height, e.g. 240x136, 136x240, or 160x160)
  pe.W, pe.H, pe.SCALE (upscaled full-res output width & height)

Logical pixel-space primitives (draw on `c = pe.new_canvas((r, g, b))`):
- pe.new_canvas(color=(16, 18, 34)) -> np.ndarray (uint8 RGB, shape (pe.PH, pe.PW, 3))
- pe.lerp_color(c1, c2, t) -> (r, g, b)
- pe.dither_vgrad(c, y0, y1, [(0.0, rgb0), (0.5, rgb1), (1.0, rgb2)], x0=0, x1=None)
- pe.fill_rect(c, x, y, w, h, color, border=None)
- pe.blend_rect(c, x, y, w, h, color, alpha)
- pe.put_px(c, x, y, color)
- pe.draw_circle_px(c, cx, cy, r, color, border=None)
- pe.draw_line_px(c, x0, y0, x1, y1, color)
- pe.draw_star_px(c, cx, cy, size, color, core=(255, 250, 220))
- pe.draw_starfield_px(c, t, y_max=None, count=34, seed=10, col_a=..., col_b=...)
- pe.draw_rich_cloud_px(c, cx, cy, w=56, h=14, top_col=..., mid_col=..., bot_col=..., seed=1)
- pe.draw_mountain_range_px(c, base_y, amp=28.0, freq=0.035, phase=0.5, col_body=..., col_hi=..., col_snow=None, snow_line=0.62, offset_x=0.0)
- pe.draw_ocean_waves_px(c, t, y_start=74, layers=3, colors=None, foam_col=..., amp=6.0)
- pe.draw_water_reflection_px(c, cx, y_start, y_end=None, t=0.0, color=..., base_w=12)
- pe.draw_branch_px(c, x0, y0, length, angle, thickness=3, depth=3, color=..., hi_col=None)
- pe.draw_gear_px(c, cx, cy, r_out=18, r_in=5, teeth=10, angle=0.0, col_main=..., col_hi=..., col_sh=...)
- pe.draw_tree_px(c, cx, base_y, season="summer", size=1, sway=0.0)
- pe.draw_skyline_px(c, y_base, offset_x=0.0, night=True, seed=42, base_col=None, hi_col=None, win_col=None)

Upscale & full-resolution atmospheric post-processing (MUST call upscale_pixel_canvas before returning):
- frame = pe.upscale_pixel_canvas(c)  # returns (pe.H, pe.W, 3) uint8 RGB
- pe.add_radial_glow(frame, px_x, px_y, radius_px, color, intensity=0.5)
- pe.add_sunbeams(frame, t, intensity=0.22, color=(255, 232, 168), origin_x=0.15)
- pe.add_bokeh_particles(frame, t, count=14, seed=1, colors=None, alpha=0.32, speed=1.0)
- pe.add_letterbox(frame, bar_h=16, color=(14, 14, 24))
- pe.add_vignette(frame, strength=0.22)
- pe.draw_pixel_text_hd(frame, text, cx, cy, size=48, color=..., shadow=..., alpha=1.0, align="center")

Timeline router:
- pe.TimelineRouter([(start_sec, scene_fn, transition_type, transition_dur), ...], wipe_edge_color=(r,g,b), flash_color=(r,g,b))
  where transition_type in {'cut', 'dissolve', 'flash', 'wipe_lr', 'wipe_rl'},
  and scene_fn(t: float, local_t: float, feat: dict) -> np.ndarray.
  feat keys: t, frame_idx, duration, bpm, beat_pulse (0..1), low, mid, high, kick (0..1).
"""


def _require_llm_config():
    if not LLM_API_KEY:
        raise RuntimeError(
            "未配置 LLM_API_KEY。本系统不套用预设主题或固定画面模板，所有主题构思与每一幕像素代码均由 AI 实时自主生成，请在 .env 中配置 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL。"
        )


def _call_llm_raw(messages: list[dict], temperature: float = 0.8,
                  json_mode: bool = False, max_tokens: int = 8192,
                  disable_thinking: bool = False) -> tuple[str, str, int]:
    """Call OpenAI-compatible endpoint using streaming (prevents idle socket timeouts on reasoning models).

    Returns (content_text, finish_reason, reasoning_chars).
    Automatically strips unsupported `thinking` parameter and steps down `max_tokens` on HTTP 400
    to stay 100% compatible with any OpenAI-compatible provider.
    """
    _require_llm_config()
    url = f"{LLM_BASE_URL}/chat/completions"

    def _post_stream(tok_limit: int, use_disable_thinking: bool) -> tuple[str, str, int]:
        body: dict[str, Any] = {
            "model": LLM_MODEL,
            "temperature": temperature,
            "max_tokens": tok_limit,
            "stream": True,
            "messages": messages,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if use_disable_thinking:
            body["thinking"] = {"type": "disabled"}
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {LLM_API_KEY}",
            },
            method="POST",
        )
        ctx = _build_ssl_context()
        chunks: list[str] = []
        reasoning_chars = 0
        finish_reason = "stop"
        with urllib.request.urlopen(req, timeout=max(120.0, LLM_TIMEOUT_SEC), context=ctx) as resp:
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
    idx = 0
    while idx < len(tok_candidates):
        tok_limit = tok_candidates[idx]
        try:
            return _post_stream(tok_limit, use_dt)
        except urllib.error.HTTPError as he:
            detail = he.read().decode("utf-8", errors="replace")[:400]
            low = detail.lower()
            if he.code == 400 and use_dt and ("thinking" in low or "unknown" in low or "extra" in low or "unrecognized" in low):
                use_dt = False
                continue
            if he.code == 400 and "max_tokens" in low and idx + 1 < len(tok_candidates):
                idx += 1
                continue
            raise RuntimeError(f"LLM API 请求失败 (HTTP {he.code}): {detail}")
        except Exception as exc:
            raise RuntimeError(f"LLM API 调用异常: {exc}")

    raise RuntimeError("LLM API 请求失败: 无法匹配可用的 max_tokens 配置")


def _parse_json_lenient(text: str) -> Any:
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\n?", "", s)
        s = re.sub(r"\n?```$", "", s.strip())
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        # Extract outermost JSON object or array if surrounded by prose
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
        "你是一名顶级 16-bit 像素艺术音乐视频创意总监。"
        "严禁套用固定预设模板。请根据当前歌曲的歌名、BPM、能量走势与歌词意象，从零自主构思 5 个风格、世界观、色调与镜头叙事方式截然不同的原创像素艺术主题。\n"
        "要求：\n"
        "1. 5 个主题彼此差异极大（多采用纯风景空镜、微距静物、自然奇观、超现实象征、建筑空间、抽象律动等，不要每幕局限于放人物）；\n"
        "2. 文案精炼紧凑，严格仅输出合法 JSON 对象（不要多余说明）：\n"
        '{"themes":[{"name":"原创中文名(≤14字)","tagline":"核心画面与氛围(20~42字)",'
        '"visual_direction":"色彩弧线与代表意象(40~90字)","subtitle_theme":"dark或light",'
        '"swatches":["#hex1","#hex2","#hex3","#hex4","#hex5"]}]}'
    )
    user_prompt = (
        f"歌曲名：{title}\n歌手：{artist or '未知'}\n时长：{duration:.1f}s\nBPM：{bpm}\n"
        f"能量走势：{energy_brief or '无'}\n歌词：\n{lyric_lines}"
    )

    last_err = ""
    for attempt in range(2):
        # Allocate generous token budget (reasoning tokens + final JSON output);
        # if attempt 0 truncates or fails parsing, disable verbose thinking on attempt 1 for fast convergence.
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


def _extract_shots_and_python(raw_text: str) -> tuple[list[dict], str]:
    """Robustly extract <SHOTS_JSON> and <SCENES_PY> blocks (with markdown-fence fallback)."""
    shots_meta: list[dict] = []
    code = ""

    m_shots = re.search(r"<SHOTS_JSON>([\s\S]*?)</SHOTS_JSON>", raw_text, re.IGNORECASE)
    if m_shots:
        try:
            parsed = _parse_json_lenient(m_shots.group(1))
            if isinstance(parsed, list):
                shots_meta = parsed
            elif isinstance(parsed, dict) and isinstance(parsed.get("shots"), list):
                shots_meta = parsed["shots"]
        except Exception:
            shots_meta = []

    m_py = re.search(r"<SCENES_PY>([\s\S]*?)</SCENES_PY>", raw_text, re.IGNORECASE)
    if m_py:
        code = m_py.group(1).strip()
    else:
        # Fallback 1: extract largest ```python ... ``` code fence
        py_blocks = re.findall(r"```(?:python|py)?\n([\s\S]*?)```", raw_text)
        if py_blocks:
            code = max(py_blocks, key=len).strip()
        else:
            # Fallback 2: unclosed <SCENES_PY> block (e.g. closing tag dropped at boundary)
            m_open = re.search(r"<SCENES_PY>([\s\S]+)$", raw_text, re.IGNORECASE)
            if m_open and ("def build_router" in m_open.group(1) or "pixel_engine" in m_open.group(1)):
                code = m_open.group(1).strip()

    # Clean accidental nested markdown fences inside <SCENES_PY>
    if code.startswith("```"):
        code = re.sub(r"^```[a-zA-Z]*\n?", "", code)
        code = re.sub(r"\n?```$", "", code.strip())

    if not code:
        raise ValueError("回复中未找到 <SCENES_PY>...</SCENES_PY> Python 代码块。")
    return shots_meta, code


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
    """Phase 2 + 3: Autonomously design EVERY shot and write bespoke `scenes.py` from scratch,
    validate via strict AST guard & real preview execution, and self-heal on errors.
    """
    starts = compute_beat_aligned_shot_times(duration, bar_sec, shot_count)
    actual_n = len(starts)
    lyric_lines = "\n".join(f"[{l['start']:.1f}s - {l['end']:.1f}s] {l['text']}" for l in lyrics[:55] if l.get("text"))
    energy_brief = ", ".join(f"{int(e['start'])}s:{e.get('db', -50):.0f}dB" for e in energy_profile[:20])

    regen_directive = ""
    if variant_idx > 0 and previous_shots_summary:
        regen_directive = (
            f"\n这是第 {variant_idx} 次重新构思！请彻底跳出上一版分镜思路，从全新视角与意象体系重新创作全部镜头。\n"
            f"上一版镜头摘要（请避免雷同）：{'; '.join(previous_shots_summary[:10])}\n"
        )

    sys_prompt = f"""你是一名顶级 16-bit 像素艺术动画导演与 Python 图形工程师。
请完全根据当前歌曲与选定主题，从零自主构思全部 {actual_n} 个镜头，并编写一份完整、原创、电影级高密度像素质感的 `scenes.py`。

核心创作原则：
1. **绝不套用固定模板、绝不简陋**：每一幕紧扣歌词与主题，构建远景（天空/星云/山脉/建筑）+ 中景（主体意象/水波/光束/机械/自然奇观）+ 前景氛围（雨雪/余烬/枝叶/光晕/粒子）三层纵深。
2. **打破人物局限与视角多样**：至少 60% 以上镜头使用纯风景空镜、微距静物特写、仰拍/俯拍极景、室内光影或抽象意象；连续两幕严禁构图雷同。
3. **动态适配任意画幅**：坐标均基于 `pe.PW`、`pe.PH`、`pe.W`、`pe.H` 按比例计算，不得写死 240/136；底部预留 16% 高度作为字幕安全区。
4. **节拍强耦合**：光晕、波浪、粒子、闪烁、旋转等动画响应 `feat["beat_pulse"]`、`feat["kick"]`、`feat["low"]`、`feat["mid"]`、`feat["high"]`。
5. **精炼高效、安全纯粹（务必控制篇幅以保证快速出图）**：
   - 只允许导入 `math`, `random`, `colorsys`, `numpy as np`, `pixel_engine as pe`；严禁 os/sys/open/eval/exec；
   - **架构技巧**：为本曲原创编写 6–8 个构图完全不同的专属场景渲染函数（结合本曲主题独创，每函数 15–28 行），并通过每幕差异化参数字典（专属天空渐变色、主体色、粒子/天气类型、光晕色、镜头视角、文字卡片）驱动全部 {actual_n} 幕，整份 `scenes.py` 精炼控制在 **160–240 行**以内，确保秒级生成且 0 截断！
   - 必须导出 `build_router() -> pe.TimelineRouter`，严格包含 {actual_n} 个起始时间点：{starts}；
   - 每个 `scene_fn(t, local_t, feat)` 必须先绘制逻辑画布，调用 `frame = pe.upscale_pixel_canvas(c)` 后返回 `(pe.H, pe.W, 3)` `uint8` 数组。

{ENGINE_PRIMITIVES_DOC}

严格按以下两个 XML 标签区块输出（不要将 Python 代码包在 JSON 字符串里）：
<SHOTS_JSON>
[
  {{"start": 0.0, "label": "短镜头名(≤10字)", "description": "画面创意(≤24字)", "transition": "cut", "transition_dur": 0.0}}
]
</SHOTS_JSON>
<SCENES_PY>
import math
import numpy as np
import pixel_engine as pe
...
def build_router():
    ...
</SCENES_PY>"""

    user_prompt = (
        f"歌曲名：{title}\n歌手：{artist or '未知'}\n时长：{duration:.2f}s\nBPM：{bpm}\n"
        f"画幅：{aspect_ratio}\n分镜数：{actual_n}\n"
        f"选定主题：{theme.get('name')}\n"
        f"主题视觉方向：{theme.get('visual_direction') or theme.get('tagline')}\n"
        f"色卡：{theme.get('swatches')}\n"
        f"{regen_directive}"
        f"音频能量：{energy_brief or '无'}\n"
        f"歌词时间轴：\n{lyric_lines}\n\n"
        f"请立即输出 <SHOTS_JSON> 和完整的 <SCENES_PY>。"
    )

    base_messages = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": user_prompt},
    ]
    messages = list(base_messages)

    # Reasoning/thinking models (e.g. deepseek-flash) can spend 10k-16k tokens on internal CoT
    # before writing code, causing finish_reason=length truncation. Disable verbose thinking for
    # long codegen by default (overridable via LLM_CODEGEN_THINKING=1); unsupported endpoints
    # automatically strip the field in _call_llm_raw.
    allow_codegen_thinking = os.environ.get("LLM_CODEGEN_THINKING", "0").strip().lower() in ("1", "true", "yes")

    last_err = ""
    for attempt in range(max_heal_attempts + 1):
        use_disable_thinking = (not allow_codegen_thinking) or (attempt > 0)
        raw_text, finish_reason, reasoning_chars = _call_llm_raw(
            messages,
            temperature=0.78 if attempt == 0 else 0.35,
            json_mode=False,
            max_tokens=32768,
            disable_thinking=use_disable_thinking,
        )

        # If truncated mid-<SCENES_PY>, attempt one seamless continuation instead of discarding everything
        if finish_reason == "length" and "<SCENES_PY>" in raw_text.upper() and "</SCENES_PY>" not in raw_text.upper():
            cont_msgs = list(messages) + [
                {"role": "assistant", "content": raw_text},
                {"role": "user", "content": "输出被截断，请紧接着上一行末尾继续补全剩余的 Python 代码并以 </SCENES_PY> 结束，不要重复前面已写内容。"},
            ]
            cont_text, cont_finish, _ = _call_llm_raw(
                cont_msgs,
                temperature=0.2,
                json_mode=False,
                max_tokens=16384,
                disable_thinking=True,
            )
            raw_text = raw_text + "\n" + cont_text
            finish_reason = cont_finish

        try:
            shots_meta, code = _extract_shots_and_python(raw_text)
        except Exception as parse_err:
            last_err = f"输出格式提取失败 (finish_reason={finish_reason}, content_len={len(raw_text)}, reasoning={reasoning_chars}): {parse_err}"
            if finish_reason == "length":
                # Reset to clean base prompt (do not bloat history with truncated fragments)
                messages = list(base_messages) + [{
                    "role": "user",
                    "content": "请务必简洁紧凑（scenes.py 控制在 160-220 行，使用 6 个原创场景函数 + 参数表驱动全部分镜），直接输出完整的 <SHOTS_JSON>...</SHOTS_JSON> 与 <SCENES_PY>...</SCENES_PY>。",
                }]
            else:
                messages.append({"role": "assistant", "content": raw_text[-1500:]})
                messages.append({
                    "role": "user",
                    "content": f"上一次输出未正确闭合 <SHOTS_JSON> 与 <SCENES_PY> 标签（{last_err}）。请保持代码精炼完整（约 200 行）并完整闭合标签后重新输出。",
                })
            continue

        safe_ok, safe_err = validate_generated_scenes_code(code)
        if not safe_ok:
            last_err = f"代码安全/语法校验未通过: {safe_err}"
            messages = list(base_messages) + [
                {"role": "assistant", "content": f"<SCENES_PY>\n{code}\n</SCENES_PY>"},
                {
                    "role": "user",
                    "content": f"你的 <SCENES_PY> 未通过安全或语法校验：{safe_err}。请修复后重新输出完整的 <SHOTS_JSON> 和 <SCENES_PY>。",
                },
            ]
            continue

        exec_ok, exec_err = preview_validator(code)
        if exec_ok:
            norm_shots = []
            for idx, st in enumerate(starts):
                item = shots_meta[idx] if idx < len(shots_meta) else {}
                tr = item.get("transition")
                if tr not in ("cut", "dissolve", "flash", "wipe_lr", "wipe_rl"):
                    tr = "cut" if idx == 0 else "dissolve"
                norm_shots.append({
                    "start": st,
                    "label": str(item.get("label") or f"原创镜 #{idx + 1}")[:14],
                    "description": str(item.get("description") or "")[:50],
                    "transition": tr,
                    "transition_dur": float(item.get("transition_dur", 0.0 if tr == "cut" else 0.6)),
                })
            return norm_shots, code

        last_err = f"运行预览渲染报错: {exec_err}"
        messages = list(base_messages) + [
            {"role": "assistant", "content": f"<SCENES_PY>\n{code}\n</SCENES_PY>"},
            {
                "role": "user",
                "content": f"你的 <SCENES_PY> 在执行渲染预览时报错：\n{exec_err}\n请修复该错误，并重新输出完整的 <SHOTS_JSON> 与 <SCENES_PY>。",
            },
        ]

    raise RuntimeError(f"AI 自主生成场景代码经 {max_heal_attempts + 1} 轮自愈后仍未通过：{last_err}")
