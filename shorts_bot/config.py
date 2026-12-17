"""Centralized configuration loaded from environment variables and .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv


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

    youtube_privacy_status: str
    youtube_category_id: str
    youtube_made_for_kids: bool
    enable_stickman: bool
    ffmpeg_path: str | None


def get_settings() -> Settings:
    """Load .env from the project root and return validated Settings."""
    load_dotenv(BASE_DIR / ".env", override=False)

    data_dir = BASE_DIR / "data"
    fonts_dir = BASE_DIR / "fonts"
    credentials_dir = BASE_DIR / "credentials"
    runs_dir = BASE_DIR / "runs"

    return Settings(
        base_dir=BASE_DIR,
        data_dir=data_dir,
        fonts_dir=fonts_dir,
        credentials_dir=credentials_dir,
        runs_dir=runs_dir,
        topic_queue_path=data_dir / "topic_queue.txt",
        history_log_path=data_dir / "history_log.json",
        client_secret_path=credentials_dir / "client_secret.json",
        youtube_token_path=credentials_dir / "youtube_token.json",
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
        tts_voice=os.getenv("TTS_VOICE", "Charon").strip() or "Charon",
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
        youtube_privacy_status=os.getenv("YOUTUBE_PRIVACY_STATUS", "public").strip()
        or "public",
        youtube_category_id=os.getenv("YOUTUBE_CATEGORY_ID", "28").strip() or "28",
        youtube_made_for_kids=_parse_bool(
            os.getenv("YOUTUBE_MADE_FOR_KIDS", "false"), default=False
        ),
        enable_stickman=_parse_bool(
            os.getenv("ENABLE_STICKMAN", "true"), default=True
        ),
        ffmpeg_path=os.getenv("FFMPEG_PATH", "").strip() or None,
    )
