# Pixel MV Studio

基于 [pixel-mv-maker](https://github.com/Nanping5/pixel-mv-maker) 像素渲染引擎构建的 Web 端像素风格音乐视频制作台。前端采用 **React + TypeScript + Vite** 粗犷主义（Brutalist）响应式多页面设计，后端基于 **FastAPI + SQLite** 提供轻量异步渲染队列与流式 AI 编排。

**核心原则：无预设主题、无固定镜头模板。** 每次上传音乐后，可以直接使用云端 ASR 自动生成带时间轴的 `.LRC`，也可以手动提供 `.LRC`。所有视觉主题提案与每一幕像素动画代码均由 AI 根据当前输入从零自主构思并生成。

---

## 核心功能

- **独立首页与分步工作台**：
  - 独立首页简洁呈现产品用途、核心能力与使用流程；
  - 工作台拆分为独立页面：**01 上传音轨（歌词可选）→ 02 选择 AI 原创主题与规格 → 03 后台进度与成片下载**，提供清晰的上一步/下一步导航与进度指示。
- **歌词双通道**：
  - 手动上传 `.LRC` 时继续走原有解析逻辑，手动歌词优先；
  - 未上传 `.LRC` 时调用可配置的云端 ASR，把带时间戳的分段或词级结果转换为标准 LRC，再交给同一套歌词解析与渲染流程。
- **全自主 AI 创意 Harness**：
  - 自动解析音频 BPM、时长、频段能量与 `.LRC` 时间轴歌词，过滤版权与制作人员行；
  - 由 AI 实时自主构思 5 套差异化原创主题方案（同时支持用户完全自定义主题与色卡）；
  - 后台由 AI 自主编写本曲专属像素渲染模块 `scenes.py`，通过严格 AST 白名单安全审查、极速冒烟验证与自动自愈重试闭环后执行渲染。
- **后台异步排队与自动回调**：
  - 支持 **16 / 24 / 32 分镜**预设、**16:9 / 9:16 / 1:1** 画面比例与明暗像素字幕风格；
  - 提交后立即进入后台 FIFO 队列，返回首页或浏览任务记录均不中断生成；通过设备级 SSE 实时推送进度，完成后自动弹出回调通知。
- **免登录、并发限制与自动清理**：
  - 无需注册登录，自动通过浏览器设备标识绑定本机任务记录；
  - 每设备同时最多并行 **1 个**视频生成任务；
  - 渲染完成后自动清理中间文件，仅保留任务记录与成片 MP4，成片默认保留 **2 小时**后自动删除。

---

## 技术栈

- **前端**：React 19、TypeScript、Vite 6、原生 CSS 粗犷主义响应式设计系统
- **后端**：Python 3.12、FastAPI、Uvicorn、SQLite（WAL 模式）、Server-Sent Events（SSE）
- **云端歌词识别**：OpenAI-compatible ASR HTTP API，默认 Groq `whisper-large-v3-turbo`
- **像素渲染与音视频**：NumPy、SciPy、OpenCV、Pillow、FFmpeg / FFprobe

---

## 目录结构

```text
pixel-mv-studio/
├── backend/            # FastAPI 接口、SQLite 存储、AI 自主 Harness、AST 安全守卫与异步队列
├── frontend/           # React + TypeScript + Vite 粗犷主义多页面前端
├── skill_engine/       # 内置 pixel-mv-maker 音频分析、像素引擎、多核渲染与质检脚本
├── Dockerfile          # 多阶段构建（前端静态编译 + Python 运行时）
├── docker-compose.yml  # Docker Compose 编排文件
├── requirements.txt    # Python 依赖清单
├── .env.example        # 环境变量示例
└── start.sh            # 本地后端快捷启动脚本
```

---

## 本地开发

### 前置依赖

- Python >= 3.10
- Node.js >= 20
- 系统 `PATH` 已安装 `ffmpeg` 与 `ffprobe`
- 大模型 API Key（支持通过 `LLM_PROTOCOL` 切换 OpenAI Chat Completions / OpenAI Responses / Anthropic Messages 三种协议）

### 1. 配置并启动后端

```bash
pip install -r requirements.txt
cp .env.example .env
# 编辑 .env，填入 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL
# 如需只传音频自动识别歌词，再填入 ASR_API_KEY 或 GROQ_API_KEY
./start.sh
```

后端默认运行在 `http://127.0.0.1:8000`。

### 2. 启动前端开发服务

```bash
cd frontend
npm install
npm run dev
```

前端默认运行在 `http://127.0.0.1:5173`，并自动将 `/api` 请求代理至后端 `8000` 端口。

### 3. 构建生产前端并一体运行

```bash
cd frontend && npm run build && cd ..
./start.sh
```

构建完成后可直接访问 `http://127.0.0.1:8000`。

---

## Docker 部署

```bash
cp .env.example .env
# 编辑 .env，填入 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL
# 如需自动歌词识别，再填入 ASR_API_KEY 或 GROQ_API_KEY
docker compose up -d --build
```

容器默认暴露 `8000` 端口（可通过 `.env` 中的 `PORT` 调整宿主机端口）。如需域名、HTTPS 或反向代理，请自行在网关中配置转发。

---

## 环境变量说明

| 变量名 | 默认值 | 说明 |
|---|---|---|
| `LLM_PROTOCOL` | `0` | 大模型接口协议：`0` = OpenAI Chat Completions (`/chat/completions`)，`1` = OpenAI Responses API (`/responses`)，`2` = Anthropic Messages (`/v1/messages`) |
| `LLM_API_KEY` | 必填 | 大模型接口密钥，驱动 AI 自主主题构思与原创像素镜头生成 |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | 模型接口 Base URL（Anthropic 协议可填 `https://api.anthropic.com` 或含 `/v1` 地址） |
| `LLM_MODEL` | `gpt-4o-mini` | 模型名称 |
| `LLM_TIMEOUT_SEC` | `120` | 单次模型调用超时时间（秒） |
| `ANTHROPIC_VERSION` | `2023-06-01` | 仅 `LLM_PROTOCOL=2` 时使用的 `anthropic-version` 请求头 |
| `ASR_ENABLED` | `1` | 是否允许只传音频时调用云端 ASR；设为 `0` 可完全关闭 |
| `ASR_PROVIDER` | `groq` | ASR 服务商标识，仅用于默认密钥回退和健康状态展示 |
| `ASR_API_KEY` | 未设置 | ASR 密钥，只从环境变量读取；默认 Groq 下也可改用 `GROQ_API_KEY` |
| `ASR_BASE_URL` | `https://api.groq.com/openai/v1` | OpenAI-compatible ASR API Base URL |
| `ASR_MODEL` | `whisper-large-v3-turbo` | 带时间戳能力的语音识别模型 |
| `ASR_TIMEOUT_SEC` | `120` | 单次 ASR 请求超时（秒） |
| `ASR_LANGUAGE` | 自动检测 | 可选语言代码，如中文歌曲填写 `zh` |
| `ASR_PROMPT` | 空 | 可选识别提示词，用于专有名词或歌曲语境 |
| `PORT` | `8000` | Docker Compose 宿主机映射端口 |
| `RENDER_WORKERS` | `2` | 单个渲染任务的并行进程数 |
| `FILE_TTL_SECONDS` | `7200` | 成片自动清理周期（秒，默认 2 小时） |
| `MAX_UPLOAD_MB` | `30` | 单次上传音频大小上限（MB） |
| `MAX_AUDIO_DURATION_SEC` | `420` | 音频最大允许时长（秒） |

## 云端 ASR

默认选择 Groq Whisper：接口与 OpenAI Audio Transcriptions 兼容，只需一次 multipart HTTP 请求；`verbose_json` 可返回分段或词级时间戳；`whisper-large-v3-turbo` 同时兼顾价格和速度，适合本项目 7 分钟以内的歌曲。Groq 通常提供免费额度，但额度与价格可能调整，部署前请以服务商当前页面为准。

配置方式：

```bash
ASR_ENABLED=1
ASR_PROVIDER=groq
ASR_API_KEY=your_key_here
# 或 GROQ_API_KEY=your_key_here
ASR_BASE_URL=https://api.groq.com/openai/v1
ASR_MODEL=whisper-large-v3-turbo
```

若换成其他 OpenAI-compatible 服务，只需调整 `ASR_BASE_URL`、`ASR_MODEL` 和 `ASR_API_KEY`。系统请求 `response_format=verbose_json` 与 segment 时间戳；如果响应只含 words，会自动按停顿、时长和标点分组为 LRC 行。手动上传 `.LRC` 时不会调用 ASR。

## 测试

```bash
python3 -m unittest -v backend.tests.test_asr
```

测试覆盖分段/词级时间戳转 LRC、错误处理，以及 multipart 请求参数。无 ASR Key 时测试会 mock 云端响应，不会产生真实识别费用。

---

## License

MIT — see [LICENSE](LICENSE).
