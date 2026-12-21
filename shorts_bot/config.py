"""Centralized configuration loaded from environment variables and .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

from shorts_bot.channels import ChannelProfile, load_channel_profile


BASE_DIR = Path(__file__).resolve().parent.parent


def _split_csv(value: str, default: list[str]) -> list[str]:
    items = [item.strip() for item in value.split(",") if item.strip()]
    return items or default


def _parse_bool(value: str, default: bool = False) -> bool:
    if not value:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """Runtime configuration for the Shorts pipeline."""

    channel: ChannelProfile
    base_dir: Path
    data_dir: Path
    fonts_dir: Path
    credentials_dir: Path
    runs_dir: Path
    topic_queue_path: Path
    history_log_path: Path
    client_secret_path: Path
    youtube_token_path: Path

    gemini_api_key: str
    script_models: list[str]
    tts_models: list[str]
    tts_voice: str
    tts_timeout_seconds: int

    image_provider: str
    image_models: list[str]
    image_fallback_pollinations: bool

    visual_mode: str
    visual_style: str
    caption_style: str
    crossfade_seconds: float
    episodes_per_story: int
    youtube_privacy_status: str
    youtube_category_id: str
    youtube_made_for_kids: bool
    enable_stickman: bool
    stickman_style: str
    instagram_access_token: str
    instagram_user_id: str
    ffmpeg_path: str | None


def get_settings(channel_id: str | None = None) -> Settings:
    """Load .env from the project root and merge with the selected channel profile."""
    load_dotenv(BASE_DIR / ".env", override=False)

    resolved_channel = (channel_id or os.getenv("CHANNEL_ID", "tech_hindi")).strip() or "tech_hindi"
    channel = load_channel_profile(BASE_DIR, resolved_channel)

    data_dir = BASE_DIR / "data"
    fonts_dir = BASE_DIR / "fonts"
    credentials_dir = BASE_DIR / "credentials"
    runs_dir = BASE_DIR / "runs"

    return Settings(
        channel=channel,
        base_dir=BASE_DIR,
        data_dir=data_dir,
        fonts_dir=fonts_dir,
        credentials_dir=credentials_dir,
        runs_dir=runs_dir,
        topic_queue_path=channel.topic_queue_path,
        history_log_path=channel.history_log_path,
        client_secret_path=credentials_dir / "client_secret.json",
        youtube_token_path=channel.youtube_token_path,
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        script_models=_split_csv(
            os.getenv("SCRIPT_MODELS", ""),
            [
                "gemini-3.5-flash-lite",
                "gemini-3.5-flash",
                "gemini-3.8-flash",
                "gemini-3.1-flash-lite",
            ],
        ),
        tts_models=_split_csv(
            os.getenv("TTS_MODELS", ""),
            ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"],
        ),
        tts_voice=channel.tts_voice,
        tts_timeout_seconds=int(os.getenv("TTS_TIMEOUT_SECONDS", "90")),
        image_provider=os.getenv("IMAGE_PROVIDER", "gemini").strip().lower() or "gemini",
        image_models=_split_csv(
            os.getenv("IMAGE_MODELS", ""),
            [
                "gemini-3.1-flash-lite-image",
                "gemini-3.1-flash-image",
                "gemini-3-pro-image",
            ],
        ),
        image_fallback_pollinations=_parse_bool(
            os.getenv("IMAGE_FALLBACK_POLLINATIONS", "true"), default=True
        ),
        visual_mode=channel.visual_mode,
        visual_style=channel.visual_style,
        caption_style=channel.caption_style,
        crossfade_seconds=channel.crossfade_seconds,
        episodes_per_story=channel.episodes_per_story,
        youtube_privacy_status=channel.youtube_privacy_status,
        youtube_category_id=channel.youtube_category_id,
        youtube_made_for_kids=channel.youtube_made_for_kids,
        enable_stickman=channel.enable_stickman,
        stickman_style=channel.stickman_style,
        instagram_access_token=os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip(),
        instagram_user_id=os.getenv("INSTAGRAM_USER_ID", "").strip(),
        ffmpeg_path=os.getenv("FFMPEG_PATH", "").strip() or None,
    )
