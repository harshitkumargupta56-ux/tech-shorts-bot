"""Topic queue management, episodic series state, and non-repeating topic generation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from shorts_bot.config import Settings


class GeneratedTopic(BaseModel):
    topic: str = Field(
        description="A gripping, unique topic or storyline title matching the channel guidelines."
    )


@dataclass(frozen=True)
class SeriesContext:
    """Continuity metadata for multi-episode storyline channels."""

    arc_number: int
    episode_number: int
    episodes_total: int
    storyline: str
    previous_summaries: list[str]


def _series_state_path(settings: Settings) -> Path:
    return settings.data_dir / "series" / f"{settings.channel.id}.json"


def load_history(settings: Settings) -> list[dict]:
    """Read uploaded topic history from the channel's history JSON."""
    if not settings.history_log_path.exists():
        return []
    raw = settings.history_log_path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    data = json.loads(raw)
    return data if isinstance(data, list) else []


def _normalized_used_topics(history: list[dict]) -> set[str]:
    return {
        str(entry.get("topic", "")).strip().lower()
        for entry in history
        if isinstance(entry, dict) and entry.get("topic")
    }


def _generate_fresh_topic(settings: Settings, used_topics: set[str]) -> str:
    """Use Gemini to invent a fresh topic/storyline not in history."""
    if not settings.gemini_api_key:
        raise RuntimeError(
            "Topic queue is empty and GEMINI_API_KEY is missing to auto-generate a topic."
        )

    client = genai.Client(api_key=settings.gemini_api_key)
    recent_list = "\n".join(f"- {t}" for t in sorted(used_topics)[-40:]) or "(none yet)"
    prompt = (
        f"{settings.channel.topic_gen_guidelines}\n\n"
        "Requirements:\n"
        "- Return a punchy, non-generic single topic title.\n"
        "- Must NOT repeat or closely overlap with any of these previously covered topics:\n"
        f"{recent_list}\n"
    )

    last_error: Exception | None = None
    for model in settings.script_models:
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=GeneratedTopic,
                    temperature=0.9,
                ),
            )
            parsed = GeneratedTopic.model_validate_json(response.text)
            candidate = parsed.topic.strip()
            if candidate and candidate.lower() not in used_topics:
                return candidate
        except Exception as exc:  # noqa: BLE001
            last_error = exc

    raise RuntimeError(f"Failed to auto-generate topic across models: {last_error}")


def _pop_next_queue_item(settings: Settings, used: set[str], consume_queue: bool) -> str:
    queued: list[str] = []
    if settings.topic_queue_path.exists():
        queued = [
            line.strip()
            for line in settings.topic_queue_path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]

    selected: str | None = None
    remaining: list[str] = []
    for item in queued:
        if selected is None and item.lower() not in used:
            selected = item
        elif item.lower() not in used:
            remaining.append(item)

    if selected is not None:
        if consume_queue:
            settings.topic_queue_path.write_text(
                "\n".join(remaining) + ("\n" if remaining else ""),
                encoding="utf-8",
            )
        return selected

    return _generate_fresh_topic(settings, used)


def get_series_context(
    settings: Settings,
    override_topic: str | None = None,
    consume_queue: bool = True,
) -> tuple[str, SeriesContext | None]:
    """Return (topic, SeriesContext) for episodic channels or (topic, None) for standalone."""
    if override_topic and override_topic.strip():
        return override_topic.strip(), None

    history = load_history(settings)
    used = _normalized_used_topics(history)

    if settings.episodes_per_story <= 1:
        return _pop_next_queue_item(settings, used, consume_queue), None

    state_path = _series_state_path(settings)
    state: dict | None = None
    if state_path.exists():
        raw = state_path.read_text(encoding="utf-8").strip()
        if raw:
            state = json.loads(raw)

    if not state or int(state.get("current_episode", 1)) > int(
        state.get("episodes_total", settings.episodes_per_story)
    ):
        next_arc = int(state.get("arc_number", 0)) + 1 if state else 1
        storyline = _pop_next_queue_item(settings, used, consume_queue=consume_queue)
        state = {
            "arc_number": next_arc,
            "storyline": storyline,
            "current_episode": 1,
            "episodes_total": settings.episodes_per_story,
            "previous_summaries": [],
        }
        if consume_queue:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(
                json.dumps(state, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )

    ctx = SeriesContext(
        arc_number=int(state["arc_number"]),
        episode_number=int(state["current_episode"]),
        episodes_total=int(state["episodes_total"]),
        storyline=str(state["storyline"]),
        previous_summaries=[str(s) for s in state.get("previous_summaries", [])],
    )
    topic_label = f"{ctx.storyline} (Part {ctx.episode_number}/{ctx.episodes_total})"
    return topic_label, ctx


def pick_topic(
    settings: Settings,
    override_topic: str | None = None,
    consume_queue: bool = True,
) -> str:
    """Pick the next unrepeated topic from the channel queue or auto-generate one."""
    topic, _ctx = get_series_context(
        settings, override_topic=override_topic, consume_queue=consume_queue
    )
    return topic


def log_topic(
    settings: Settings,
    topic: str,
    title: str,
    video_id: str | None = None,
    model_used: str | None = None,
    episode_summary: str | None = None,
    series_ctx: SeriesContext | None = None,
) -> None:
    """Append an uploaded Short entry to history and advance multi-episode arc state."""
    history = load_history(settings)
    history.append(
        {
            "topic": topic,
            "title": title,
            "video_id": video_id,
            "model_used": model_used,
            "episode_summary": episode_summary or "",
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        }
    )
    settings.history_log_path.parent.mkdir(parents=True, exist_ok=True)
    settings.history_log_path.write_text(
        json.dumps(history, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    if series_ctx is not None and settings.episodes_per_story > 1:
        state_path = _series_state_path(settings)
        summaries = list(series_ctx.previous_summaries)
        if episode_summary:
            summaries.append(f"Ep {series_ctx.episode_number}: {episode_summary.strip()}")
        updated_state = {
            "arc_number": series_ctx.arc_number,
            "storyline": series_ctx.storyline,
            "current_episode": series_ctx.episode_number + 1,
            "episodes_total": series_ctx.episodes_total,
            "previous_summaries": summaries[-10:],
        }
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(
            json.dumps(updated_state, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
