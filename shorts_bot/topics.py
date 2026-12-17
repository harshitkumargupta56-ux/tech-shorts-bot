"""Topic queue management and non-repeating Tech/AI/Business topic generation."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from shorts_bot.config import Settings


class GeneratedTopic(BaseModel):
    topic: str = Field(
        description="A gripping, factual Tech, AI, or Business documentary story title."
    )


def load_history(settings: Settings) -> list[dict]:
    """Read uploaded topic history from data/history_log.json."""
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
    """Use Gemini to invent a dramatic Tech/AI/Business story not in history."""
    if not settings.gemini_api_key:
        raise RuntimeError(
            "Topic queue is empty and GEMINI_API_KEY is missing to auto-generate a topic."
        )

    client = genai.Client(api_key=settings.gemini_api_key)
    recent_list = "\n".join(f"- {t}" for t in sorted(used_topics)[-40:]) or "(none yet)"
    prompt = (
        "Generate ONE mind-blowing, curiosity-driven topic about an AI experiment, "
        "mind-bending technology, quantum/space science, or 'what if' futuristic mystery "
        "for a 40-50 second Hindi YouTube Short (FactTechz-inspired curiosity style).\n\n"
        "Requirements:\n"
        "- Must feel astonishing, mysterious, or experimental (e.g. testing AI limits, "
        "impossible dimensions, strange science, futuristic tech).\n"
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


def pick_topic(
    settings: Settings,
    override_topic: str | None = None,
    consume_queue: bool = True,
) -> str:
    """Pick the next unrepeated topic from topic_queue.txt or auto-generate one."""
    if override_topic and override_topic.strip():
        return override_topic.strip()

    history = load_history(settings)
    used = _normalized_used_topics(history)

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


def log_topic(
    settings: Settings,
    topic: str,
    title: str,
    video_id: str | None = None,
    model_used: str | None = None,
) -> None:
    """Append a completed topic entry to data/history_log.json."""
    history = load_history(settings)
    history.append(
        {
            "topic": topic,
            "title": title,
            "video_id": video_id,
            "model_used": model_used,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        }
    )
    settings.history_log_path.parent.mkdir(parents=True, exist_ok=True)
    settings.history_log_path.write_text(
        json.dumps(history, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
