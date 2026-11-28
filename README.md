# Pixel MV Studio

基于 [pixel-mv-maker](https://github.com/Nanping5/pixel-mv-maker) 像素渲染引擎构建的 Web 端像素风格音乐视频制作台。前端采用 **React + TypeScript + Vite** 粗犷主义（Brutalist）响应式多页面设计，后端基于 **FastAPI + SQLite** 提供轻量异步渲染队列与流式 AI 编排。

**核心原则：无预设主题、无固定镜头模板。** 每次上传音乐与 `.LRC` 歌词后，所有视觉主题提案与每一幕像素动画代码均由 AI 根据当前输入从零自主构思并生成。

---

## 核心功能

- **独立首页与分步工作台**：
  - 独立首页简洁呈现产品用途、核心能力与使用流程；
  - 工作台拆分为独立页面：**01 上传音轨与歌词 → 02 选择 AI 原创主题与规格 → 03 后台进度与成片下载**，提供清晰的上一步/下一步导航与进度指示。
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
| `PORT` | `8000` | Docker Compose 宿主机映射端口 |
| `RENDER_WORKERS` | `2` | 单个渲染任务的并行进程数 |
| `FILE_TTL_SECONDS` | `7200` | 成片自动清理周期（秒，默认 2 小时） |
| `MAX_UPLOAD_MB` | `30` | 单次上传音频大小上限（MB） |
| `MAX_AUDIO_DURATION_SEC` | `420` | 音频最大允许时长（秒） |

---

## License

MIT — see [LICENSE](LICENSE).
