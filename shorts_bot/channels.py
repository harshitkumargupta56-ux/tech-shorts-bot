"""Per-channel profile loader for multi-channel Shorts automation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ChannelProfile:
    """Configuration defining a single YouTube channel's niche, voice, style, and files."""

    id: str
    display_name: str
    topic_queue_path: Path
    history_log_path: Path
    youtube_token_path: Path
    tts_voice: str
    enable_stickman: bool
    stickman_style: str
    visual_mode: str
    visual_style: str
    caption_style: str
    crossfade_seconds: float
    episodes_per_story: int
    youtube_category_id: str
    youtube_privacy_status: str
    youtube_made_for_kids: bool
    script_role: str
    script_guidelines: str
    topic_gen_guidelines: str
    image_style_suffix: str
    default_wikimedia_queries: list[str]
    default_hashtags: str


def _resolve_repo_path(base_dir: Path, rel_or_abs: str) -> Path:
    p = Path(rel_or_abs)
    return p if p.is_absolute() else (base_dir / p)


def load_channel_profile(base_dir: Path, channel_id: str = "tech_hindi") -> ChannelProfile:
    """Load channels/<channel_id>.json into a validated ChannelProfile."""
    clean_id = (channel_id or "tech_hindi").strip()
    profile_path = base_dir / "channels" / f"{clean_id}.json"
    if not profile_path.exists():
        available = ", ".join(list_channel_ids(base_dir)) or "(none)"
        raise FileNotFoundError(
            f"Unknown channel '{clean_id}' (missing {profile_path}). "
            f"Available channels: {available}"
        )

    data = json.loads(profile_path.read_text(encoding="utf-8"))
    return ChannelProfile(
        id=str(data["id"]),
        display_name=str(data["display_name"]),
        topic_queue_path=_resolve_repo_path(base_dir, data["topic_queue_path"]),
        history_log_path=_resolve_repo_path(base_dir, data["history_log_path"]),
        youtube_token_path=_resolve_repo_path(base_dir, data["youtube_token_path"]),
        tts_voice=str(data["tts_voice"]),
        enable_stickman=bool(data["enable_stickman"]),
        stickman_style=str(data.get("stickman_style", "tech")),
        visual_mode=str(data.get("visual_mode", "standard")),
        visual_style=str(data["visual_style"]),
        caption_style=str(data.get("caption_style", "pop_bottom")),
        crossfade_seconds=float(data.get("crossfade_seconds", 0.0)),
        episodes_per_story=max(1, int(data.get("episodes_per_story", 1))),
        youtube_category_id=str(data["youtube_category_id"]),
        youtube_privacy_status=str(data.get("youtube_privacy_status", "public")),
        youtube_made_for_kids=bool(data["youtube_made_for_kids"]),
        script_role=str(data["script_role"]),
        script_guidelines=str(data["script_guidelines"]),
        topic_gen_guidelines=str(data["topic_gen_guidelines"]),
        image_style_suffix=str(data["image_style_suffix"]),
        default_wikimedia_queries=[str(q) for q in data["default_wikimedia_queries"]],
        default_hashtags=str(data["default_hashtags"]),
    )


def list_channel_ids(base_dir: Path) -> list[str]:
    """Return sorted channel IDs found in channels/*.json."""
    channels_dir = base_dir / "channels"
    if not channels_dir.exists():
        return []
    return sorted(p.stem for p in channels_dir.glob("*.json") if p.is_file())
