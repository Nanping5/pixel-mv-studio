---
name: pixel-mv-maker
description: >-
  End-to-end, platform-independent workflow for creating beat-synchronized,
  lyric-aligned, cinema-grade pixel-art music videos (MP4) from any audio track
  using a deterministic Python/NumPy/OpenCV/Pillow pixel rendering engine and FFmpeg.
  Covers diverse genres, non-character scenic/abstract/macro visual storytelling,
  narrative MVs, instrumental visualizers, and short-form vertical/landscape videos.
  IMPORTANT INVOCATION GATE: Before starting production, ALWAYS ask the user which
  visual theme they want to create by presenting distinct, contrasting theme options
  plus a custom-theme option, and WAIT for their selection before executing.
---

# pixel-mv-maker：通用像素风格音乐视频制作指南

本 Skill 提供一套**平台无关、可复用、电影级高密度像素美学**的音乐视频（MV）制作规范与工具链，适用于 macOS / Linux / Windows。它将任意音频的时长、节拍（BPM）、频段能量与歌词时间轴转化为高质感、整数倍锐利像素、多层景深氛围与精准同步字幕的 H.264 MP4 成片。

---

## 0. 调用前置门禁：主题询问与确认（强制执行）

> **强制规则（未确认主题前严禁开工）：**
> 在正式开始音频制作、编写分镜或渲染任何像素画面之前，**必须先向用户确认本次创作的主题风格**。如果用户尚未明确指定主题，**请先停止执行后续制作步骤**，主动向用户提问并提供清晰的主题选项。

### 询问规范（无预设清单、每次现场原创）
1. **根据当前输入自主构思 4–5 个截然不同的原创主题选项**：
   - **严禁照搬或套用固定的主题菜单或预设模板**；每次必须先读取或结合当前歌曲的曲名、音频风格、情绪、节奏或歌词线索，从零构思 4–5 个彼此在世界观、色调、空间形态与镜头叙事方式（含纯风景空镜、微距静物、超现实象征、建筑空间、抽象律动等）上差异显著的原创方案供用户挑选；
   - 每个选项简要说明其原创主题名、核心视觉意象、色彩方向与人物出现策略。
2. **明确允许用户自定义主题**：告知用户可直接输入任意自定义的世界观、配色、镜头偏好（例如“全程不要人物”、“竖屏 9:16”、“自定义故事/意象”等）。
3. **等待用户回复后再继续**：
   - 收到用户明确选择的选项或自定义主题描述后，再正式进入 **Step 1** 执行全流程，并由 AI 为本曲从零自主构思全部镜头画面与专属 `scenes.py` 代码，绝不套用固定分镜模板。
   - 仅当用户在初始请求中**已经明确写明具体主题方向**，或**明确指示由代理自行决定主题**时，方可视为已完成本门禁检查并直接推进。

---

## 1. 适用场景（广泛覆盖）

**适用：**
- **多流派歌曲像素 MV / 歌词视频**：流行、抒情、都市 Hip-Hop、暗黑哥特/暗黑童话、摇滚/金属、电子/Synthwave、古风/国风、民谣/独立治愈、二次元动漫 OP/ED 等。
- **纯器乐 / BGM / Lo-fi / 古典视觉化视频**：无歌词音频（`lyrics = []`），以纯环境空镜、微距静物、自然演变或抽象频谱律动表达音乐情绪。
- **多形态与多画幅内容**：横屏 16:9 完整 MV（默认 `960×544`）、竖屏 9:16 短视频/切片（`544×960`）、方形 1:1 专辑封面动态视觉（`640×640`）、播客/电台/活动暖场动态背景。
- **参考视频质感迁移**：提取参考像素视频的粒度、抖动渐变、光影、转场与字幕样式，为新音频创作**全新原创画面**。

**不适用：**
- 实拍真人剪辑、写实 3D 渲染或照片级 AI 生成视频。
- 直接复制参考视频原画面像素的换音轨套壳。

---

## 2. 所需输入

| 输入项 | 必需 / 可选 | 说明 |
|---|---|---|
| **目标音频文件** | **必需** | 支持 `mp3 / wav / m4a / flac / ogg` 等任意 FFmpeg 可解码音频。 |
| **输出 MP4 路径** | **必需** | 最终成片导出路径（例如 `./output_pixel_mv.mp4`）。 |
| **用户确认的视觉主题** | **必需（经 Step 0 确认）** | 由用户从提供的差异化主题选项中选择或自定义；未确认前不进入制作。 |
| **参考视频** | 可选 | 若提供，先拆解其分辨率、帧率、色彩、转场与字幕样式，复用质感但原创画面。 |
| **歌词文本或时间轴** | 可选 | 若未提供，需通过短音频切片听写 + 100ms 人声包络精确校准；纯器乐留空 `[]`。 |
| **画幅比例与字幕配色** | 可选 | 默认 `960×544`（`240×136 × 4 @ 30fps`），支持 9:16 / 1:1；字幕可选 `light` 或 `dark`。 |

---

## 3. 所用工具与前置条件

在 Step 0 确认主题后，先运行前置条件检测脚本（`<SKILL_DIR>` 为本 Skill 所在目录）：

```bash
python3 <SKILL_DIR>/scripts/check_env.py
```

**必需依赖：**
- **Python** ≥ 3.10
- **FFmpeg & FFprobe**（`ffmpeg`、`ffprobe` 均在 `PATH` 中，支持 `libx264` 与 `aac`）
- **Python 包**：`numpy`、`scipy`、`opencv-python-headless`（或 `opencv-python`）、`Pillow`
  ```bash
  pip install numpy scipy opencv-python-headless Pillow
  ```

**可选增强：**
- **开源中文点阵像素字体**（如 `zpix.ttf` / `fusion-pixel`，可通过 `--font` 或环境变量 `PIXEL_MV_FONT` 指定）。若未安装，引擎会自动探测系统 CJK 字体并以小号点阵二值化 + `2×` 最近邻放大生成锐利像素汉字，**无需联网亦可离线工作**。
- **参考视频拆解工具**（如 `rea-video`）：有参考视频时用于系统化提取切镜、节奏与字幕几何。

---

## 4. 执行步骤（标准 SOP）

### Step 0：主题询问与确认（门禁）
- 按第 0 节规范，向用户展示彼此迥异的主题选项并允许自定义；**等待用户明确选择后再执行 Step 1**。

### Step 1：环境自检与工作目录准备
1. 运行 `python3 <SKILL_DIR>/scripts/check_env.py`，确认 `ok: true`。
2. 在用户指定的工作区或独立工作目录中创建项目目录（例如 `./mv_project/`），将临时分析文件、预览图与最终成品分离，**切勿将音频/视频临时产物放进 Skill 目录**。

### Step 2：参考视频分析（若提供参考视频）
- 使用 `ffprobe` 读取参考视频的分辨率、帧率与色彩空间；如已安装 `rea-video`，可运行 `rea-video decompose` 并结合人工看图复核，提取像素块尺度、配色、抖动渐变方式、转场与字幕样式。
- **硬原则**：仅复用视觉质感与镜头语言，**绝不复制参考视频的具体画面元素或剧情**。

### Step 3：音频分析与歌词精准对齐
运行通用音频分析脚本：

```bash
python3 <SKILL_DIR>/scripts/analyze_audio.py "<AUDIO_PATH>" \
  -o "<WORK_DIR>/audio_analysis" \
  --fps 30 \
  --export-chunks --chunk-sec 40
```

产出：
- `music_features.npz`：30fps 逐帧 `low / mid / high / kick` 能量、精确 `bpm`、`beat_phase`、`duration`。
- `audio_analysis.json`：分段能量曲线与 BPM 候选（若自动检测命中倍频/三分频，亲耳核听后传 `--bpm <精确值>` 重跑锁定相位）。
- `vocal_activity_100ms.txt`：100ms 精度中置人声活动轮廓。
- `chunks/*.mp3`：分段听写切片。

**歌词核对与时间轴规范（保存为 `<WORK_DIR>/lyrics.json`）：**
```json
[
  {"start": 12.40, "end": 16.10, "text": "第一句实际演唱歌词"},
  {"start": 16.20, "end": 19.80, "text": "第二句实际演唱歌词"}
]
```
- 必须逐段核对实际音频演唱内容（即便已有 `.lrc`，也必须核对间奏停顿结束时间、移除制作人员/版权声明行并校正错字），结合 `vocal_activity_100ms.txt` 与小节网格（`bar_4beats_sec`）对齐起止时间。
- **严禁编造歌词**：无法可靠听清的片段不要猜测编造；可在 `lyrics.json` 中标记 `"needs_review": true`（`render_mv.py` 默认自动跳过未核对条目；仅在显式传 `--include-unverified` 时才渲染），并在交付报告中明确列出需要人工核对的时间段。
- 纯器乐歌曲使用空数组 `[]`。
- 过长乐句建议按演唱停顿拆分为单行短句（≤ 20 汉字或 ≤ 40 英文字符）；引擎在窄幅或竖屏画布下也会自动缩放字号或两行居中换行以防裁切。

### Step 4：高密度电影级像素分镜设计（拒绝简陋与人物局限）
阅读 [references/visual-design-guide.md](references/visual-design-guide.md)，紧扣**用户选定主题**与**本曲独有的情绪弧线、节奏段落与意象**设计多元分镜：
- **不局限于“每幕都要有人物”**：打破“画面正中反复放一个小方块人偶”的模板惯性！广泛采用**无人物风景空镜、微距机械/静物特写（如齿轮、钢琴、沙漏、花蕊、铁链）、超现实象征空间、建筑夜景广角、俯拍/仰拍极景、自然奇观与抽象律动**；建议非纯剧情曲目中**无人物意象/空镜占比达 40%–80%**，人物仅在关键情绪节点以电影剪影、动漫眼神切条特写或远景比例优雅亮相。
- **高密度 16-bit 像素美术质感**：杜绝“空荡背景 + 几个单色方块/细线”的简陋画面！每幕至少构建**远景（天空/星云/山脉/建筑群）+ 中景（主体意象/水波/光柱/植被）+ 前景/动态氛围层（枝叶剪影/雨雪/余烬/星火/光晕）**三层纵深。
- **场景配额与视角变化**：
  - 短曲（< 90s）：至少 **5 种以上**截然不同的空间与机位；
  - 完整曲目（≥ 90s）：至少 **10–18 幕**截然不同的空间、机位与色彩氛围；连续两幕严禁复用相同构图。
- **节拍与意象强耦合**：转场、闪电、浪峰、花朵绽放、光束脉冲、机械运转与粒子爆发必须绑定 `feat["beat_pulse"]`、`feat["kick"]`、`feat["low"]`、`feat["mid"]`、`feat["high"]`。

### Step 5：编写歌曲专属 `scenes.py`（建议拆分 `art_layers.py`）
完整 API 签名、高密度环境绘图原语与示例模板请阅读 [references/engine-api.md](references/engine-api.md)。

在 `<WORK_DIR>/scenes.py` 中直接 `import pixel_engine as pe`（渲染器会自动将 `<SKILL_DIR>/scripts` 加入 `sys.path`），并实现以下入口之一：
- **方式 A（推荐）**：实现 `build_router() -> pe.TimelineRouter`，声明 `(start_sec, scene_fn, transition_type, transition_dur)` 时间线（支持 `wipe_edge_color` 与 `flash_color` 定制主题转场色），每个 `scene_fn(t, local_t, feat) -> np.ndarray` 经 `pe.upscale_pixel_canvas(canvas)` 返回 `(pe.H, pe.W, 3)` RGB `uint8` 帧。
- **方式 B**：实现 `render_frame(t: float, feat: dict) -> np.ndarray`。

`feat` 字典由引擎自动注入每帧实时参数：
`t`, `frame_idx`, `duration`, `bpm`, `beat_pulse` (0..1 拍点脉冲), `low`, `mid`, `high`, `kick` (均已归一化到 0..1)。

### Step 6：快速预览审片（先审片，再全片渲染）
```bash
python3 <SKILL_DIR>/scripts/render_mv.py \
  --scenes "<WORK_DIR>/scenes.py" \
  --features "<WORK_DIR>/audio_analysis/music_features.npz" \
  --lyrics "<WORK_DIR>/lyrics.json" \
  --subtitle-theme light \
  --preview "<WORK_DIR>/preview_grid.jpg" \
  --preview-count 16
```
**常用可选参数（`render_mv.py`）**：
- `--subtitle-theme light|dark`：浅色/暖色调曲目用 `light`（默认白蓝像素盒），暗色/哥特/赛博/摇滚曲目推荐 `dark`（深靛蓝高对比像素盒）。
- `--pw 240 --ph 136 --scale 4`：自定义逻辑画布与整数缩放倍数（如竖屏 9:16 设 `--pw 136 --ph 240 --scale 4` 输出 `544×960`；方形 1:1 设 `--pw 160 --ph 160 --scale 4` 输出 `640×640`；注意 `pw*scale` 与 `ph*scale` 必须为偶数）。
- `--font <path>` 与 `--native-pixel-font`：指定自定义字体（非像素文件名默认走 2× 锐利二值像素化；若传入原生点阵字体且文件名不含 pixel/zpix 关键词可加 `--native-pixel-font`）。
- `--crf 17`：H.264 画质控制（默认 17，越小画质越高）。
- `--workers 8`：并行工作进程数。

打开 `preview_grid.jpg` 逐格目视审片，重点排查：
1. **丰富度与去模板化**：画面是否具有足够像素层次感与景深，是否避免了“简陋单调”或“每幕正中重复站着同一个简陋小人”；
2. **构图与遮挡**：是否存在纯色空屏、天际线截断、标题与前景物体碰撞、或主体落入底部字幕区；
3. **字幕规范**：像素字幕是否清晰居中、**无多余装饰符号（如 `🌟`）**、无超宽裁切、与背景对比度充足。
发现任何简陋或瑕疵之处，**先迭代精修 `scenes.py` 并重跑预览图确认无误后**，再进入全片渲染。

### Step 7：多进程渲染导出 MP4
```bash
python3 <SKILL_DIR>/scripts/render_mv.py \
  --scenes "<WORK_DIR>/scenes.py" \
  --features "<WORK_DIR>/audio_analysis/music_features.npz" \
  --lyrics "<WORK_DIR>/lyrics.json" \
  --audio "<AUDIO_PATH>" \
  --output "<OUTPUT_MP4>" \
  --workers 8
```
- 渲染器仅向 MP4 封装 `0:v:0`（H.264 `yuv420p`）与 `1:a:0`（AAC `44100Hz`），**严禁在 MP4 同目录生成 `.srt / .ass / .vtt` 外挂字幕文件**，避免播放器叠加重复字幕。

### Step 8：自动化质量门禁 + 实拍抽帧终审
```bash
python3 <SKILL_DIR>/scripts/verify_mv.py "<OUTPUT_MP4>" \
  --audio "<AUDIO_PATH>" \
  --contact-sheet "<WORK_DIR>/final_verify_3x3.jpg"
```
查看命令退出码、JSON 报告以及 `final_verify_3x3.jpg`，确认全部通过第 6 节的质量检查标准后再交付用户。

---

## 5. 输出内容

- **主交付物**：完整覆盖全曲时长、音画同步、烧录纯净像素字幕（或纯器乐无字幕）的 MP4 文件（H.264 `yuv420p` + AAC）。
- **过程文件（按需）**：场景与美术源码（`scenes.py` / `art_layers.py` / `lyrics.json`）、预览与终审接触表（存放于独立工作目录，不污染最终交付目录或 Skill 源码目录）。

---

## 6. 质量检查标准（QA Gate）

交付前必须同时通过以下**流程门禁**、**技术门禁**与**视觉门禁**：

### 流程门禁
- [ ] 在开始执行前已向用户提供清晰、有区别的主题选项（含自定义入口）并获得用户确认（或用户首轮已明确指定主题/授权自由决定）。

### 技术门禁（`verify_mv.py` 必须返回退出码 `0`）
- [ ] 文件存在且可正常播放，编码为 `h264 (yuv420p)` + `aac`，分辨率为偶数尺寸（默认 `960×544 @ 30fps`）。
- [ ] 容器内严格仅含 **1 条视频流 + 1 条音频流 + 0 条内嵌字幕流**。
- [ ] 成片同目录**不存在**同名或同前缀 `.srt / .ass / .vtt` 外挂字幕文件（杜绝双重字幕）。
- [ ] 视频流时长、音频流时长与源音频时长三者误差均 `<= 0.15s`。
- [ ] 全片 `ffmpeg -v error -i <mp4> -f null -` 解码 **0 errors**。

### 视觉与内容门禁（逐格查看 `preview_grid.jpg` 与 `final_verify_3x3.jpg`）
- [ ] **高密度像素质感**：底层图形保持整数倍锐利像素、Bayer 4×4 抖动渐变与多层景深肌理，无亚像素模糊、无简陋单薄画面或损坏帧。
- [ ] **多元场景与去人物局限**：视觉世界契合用户选定主题与音乐情绪；场景数量达标（短曲 ≥ 5 幕、长曲 ≥ 10 幕不同空间/机位），合理融入无人物空镜、微距静物、风光/抽象奇观，绝不每幕重复居中站立同一小人或重复街景走路。
- [ ] **字幕规范**：仅保留单一像素风格字幕（纯器乐留空），居中易读、无多余星标/表情符号、无被界面元素遮挡、与真实演唱歌词一致（未确认段已如实标注，无编造）。
- [ ] **节拍与衔接自然**：转场无黑闪撕裂，关键动画与音乐节拍、能量起伏及歌词意象紧密呼应。

---

## 7. 常见失败情况与处理方式

详细排查与修复指南见 [references/troubleshooting.md](references/troubleshooting.md)。高频问题速查：

| 常见失败现象 | 原因 | 标准处理方式 |
|---|---|---|
| 未问主题就直接按单一风格开工 | 跳过 Step 0 主题确认门禁 | 立即暂停，先给出 5–6 个差异化主题选项 + 自定义入口，待用户选择后再执行 |
| 画面单调简陋、每幕都是居中方块小人 | 过度依赖单调对称角色构图、缺乏环境景深 | 引入无人物风景/微距静物/抽象空镜（占 40%–80%），叠加远中近三层视差与肌理细节 |
| 播放器出现**双重/重复字幕** | 输出目录残留同前缀 `.srt` 或 MP4 含字幕轨 | 删除同目录 `.srt/.ass/.vtt`，重新运行 `verify_mv.py` 校验 `streams.subtitle == 0` |
| 字幕中文变成方框乱码 | 未配置中文字体或缺少系统 CJK 字体 | 运行 `check_env.py` 查看可用字体；传入 `--font <ttf/ttc>` 或设置 `PIXEL_MV_FONT` |
| BPM 识别为实际值的倍频或 2/3 | 切分鼓点、Half-time Trap 或柔和前奏干扰 | 亲耳核听节拍与小节间隔后通过 `analyze_audio.py --bpm <精确值>` 覆盖重跑 |
| 某段歌词含糊无法可靠听清 | 人声被伴奏掩盖或特效失真 | **严禁编造**；标记 `"needs_review": true` 并在交付报告中提醒用户核对 |
| 远景滚动建筑/背景出现半屏空白 | 负数取模偏移计算错误 | 直接调用 `pe.draw_skyline_px()` 或 `pe.draw_mountain_range_px()` |
| `ffmpeg` 报错奇数宽高 | 自定义 `pw * scale` 或 `ph * scale` 为奇数 | 调整画布尺寸确保输出宽和高均为偶数 |
