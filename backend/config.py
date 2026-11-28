"""Configuration & environment settings for Pixel MV Studio."""

import os
import sys
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = STUDIO_ROOT / "backend"
FRONTEND_DIR = STUDIO_ROOT / "frontend"
DATA_DIR = Path(os.environ.get("PIXEL_MV_DATA_DIR", str(STUDIO_ROOT / "data"))).resolve()
JOBS_DIR = DATA_DIR / "jobs"
DB_PATH = DATA_DIR / "studio.db"

DATA_DIR.mkdir(parents=True, exist_ok=True)
JOBS_DIR.mkdir(parents=True, exist_ok=True)

# Application guardrails (configurable via environment variables)
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "30"))
MAX_AUDIO_DURATION_SEC = float(os.environ.get("MAX_AUDIO_DURATION_SEC", "420"))  # 7 min
RENDER_WORKERS = int(os.environ.get("RENDER_WORKERS", "2"))
MAX_CONCURRENT_RENDERS = int(os.environ.get("MAX_CONCURRENT_RENDERS", "1"))
PREVIEW_REGEN_LIMIT = int(os.environ.get("PREVIEW_REGEN_LIMIT", "3"))
FILE_TTL_SECONDS = int(os.environ.get("FILE_TTL_SECONDS", "7200"))  # 2 hours
CLEANUP_INTERVAL_SEC = int(os.environ.get("CLEANUP_INTERVAL_SEC", "300"))  # 5 min

# LLM API config for lightweight Agent Harness
# LLM_PROTOCOL:
#   0 = OpenAI Chat Completions (/chat/completions)
#   1 = OpenAI Responses API (/responses)
#   2 = Anthropic Messages API (/v1/messages)
LLM_PROTOCOL_MAP = {
    0: "openai_chat",
    1: "openai_responses",
    2: "anthropic_messages",
}
try:
    LLM_PROTOCOL = int(os.environ.get("LLM_PROTOCOL", "0").strip())
except ValueError:
    LLM_PROTOCOL = -1
if LLM_PROTOCOL not in LLM_PROTOCOL_MAP:
    raise RuntimeError(
        f"无效的 LLM_PROTOCOL={os.environ.get('LLM_PROTOCOL')!r}，请设置为 0 (OpenAI Chat Completions)、"
        "1 (OpenAI Responses API) 或 2 (Anthropic Messages)。"
    )
LLM_PROTOCOL_NAME = LLM_PROTOCOL_MAP[LLM_PROTOCOL]
LLM_API_KEY = os.environ.get("LLM_API_KEY", "").strip()
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-4o-mini").strip()
LLM_TIMEOUT_SEC = float(os.environ.get("LLM_TIMEOUT_SEC", "120"))
ANTHROPIC_VERSION = os.environ.get("ANTHROPIC_VERSION", "2023-06-01").strip()

# Cloud ASR (OpenAI-compatible transcription API; Groq Whisper by default).
# The key is read only from the process environment and is never persisted or returned by the API.
ASR_ENABLED = os.environ.get("ASR_ENABLED", "1").strip().lower() in ("1", "true", "yes", "on")
ASR_PROVIDER = os.environ.get("ASR_PROVIDER", "groq").strip() or "groq"
ASR_API_KEY = os.environ.get("ASR_API_KEY", "").strip()
if not ASR_API_KEY and ASR_PROVIDER.lower() == "groq":
    ASR_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
ASR_BASE_URL = os.environ.get("ASR_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
ASR_MODEL = os.environ.get("ASR_MODEL", "whisper-large-v3-turbo").strip()
ASR_TIMEOUT_SEC = float(os.environ.get("ASR_TIMEOUT_SEC", "120"))
ASR_LANGUAGE = os.environ.get("ASR_LANGUAGE", "").strip()
ASR_PROMPT = os.environ.get("ASR_PROMPT", "").strip()
ASR_CONFIGURED = bool(ASR_ENABLED and ASR_API_KEY)


def discover_skill_dir() -> Path:
    candidates = [
        os.environ.get("PIXEL_MV_SKILL_DIR"),
        str(STUDIO_ROOT / "skill_engine"),
        str(STUDIO_ROOT.parent / "pixel-mv-maker"),
        str(Path.home() / ".gemini" / "config" / "skills" / "pixel-mv-maker"),
        str(Path.home() / ".cc-switch" / "skills" / "pixel-mv-maker"),
        str(Path.home() / ".agents" / "skills" / "pixel-mv-maker"),
    ]
    for cand in candidates:
        if cand and (Path(cand) / "scripts" / "render_mv.py").is_file():
            return Path(cand).resolve()
    raise RuntimeError("Cannot locate pixel-mv-maker skill directory. Set PIXEL_MV_SKILL_DIR.")


def discover_pixel_font() -> str | None:
    candidates = [
        os.environ.get("PIXEL_MV_FONT"),
        str(STUDIO_ROOT / "assets" / "fonts" / "zpix.ttf"),
        str(Path.home() / ".cache" / "pixel-mv-maker" / "zpix.ttf"),
        str(Path.home() / ".local" / "share" / "fonts" / "zpix.ttf"),
    ]
    for cand in candidates:
        if cand and Path(cand).is_file():
            return str(Path(cand).resolve())
    return None


SKILL_DIR = discover_skill_dir()
SKILL_SCRIPTS_DIR = SKILL_DIR / "scripts"
DEFAULT_PIXEL_FONT = discover_pixel_font()

if str(SKILL_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SKILL_SCRIPTS_DIR))
