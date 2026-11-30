"""Pydantic v2 schemas for asynchronous AI-native Pixel MV Studio API."""

from typing import Literal, Optional
from pydantic import BaseModel, Field


class CustomThemeConfig(BaseModel):
    name: str = "自定义主题"
    prompt: str = ""
    sky_top: str = "#161838"
    sky_mid: str = "#423268"
    sky_bot: str = "#e89878"
    accent: str = "#64e2ff"
    accent2: str = "#ff688c"
    subtitle_theme: Literal["light", "dark"] = "dark"


class SubmitRenderRequest(BaseModel):
    """Select theme + shot count + aspect ratio and enqueue background generation immediately."""
    theme_id: str = Field(..., description="AI-ideated theme ID from upload analysis, or 'custom'")
    custom_theme: Optional[CustomThemeConfig] = None
    shot_count: Literal[16, 24, 32] = 16
    aspect_ratio: Literal["16:9", "9:16", "1:1"] = "16:9"
    subtitle_theme: Optional[Literal["light", "dark"]] = None
    title: Optional[str] = None
    artist: Optional[str] = None
    bpm_override: Optional[float] = Field(None, gt=30.0, lt=260.0)
    crf: int = Field(21, ge=15, le=26)
    lrc_text: Optional[str] = None


class UpdateLyricsRequest(BaseModel):
    """Allow users to inspect and edit LRC lyrics (including cloud ASR results) before rendering."""
    lrc_text: str = Field(..., description="Standard timestamped LRC content")
