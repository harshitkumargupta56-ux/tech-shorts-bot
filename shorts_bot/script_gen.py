"""Hindi AI-experiment & mind-blowing tech curiosity 4-beat script generator."""

from __future__ import annotations

import time
from google import genai
from google.genai import types
from pydantic import BaseModel, Field, field_validator

from shorts_bot.config import Settings
from shorts_bot.topics import SeriesContext


class ScriptBeat(BaseModel):
    beat_number: int = Field(description="Beat index from 1 to 4.")
    narration: str = Field(
        description=(
            "Fast, punchy spoken Hindi voiceover in Devanagari script (15-22 words), "
            "mixing natural Hindi with English tech terms (AI, Quantum, CPU, GPU, RSA). "
            "Zero filler words, crisp documentary/explainer energy."
        )
    )
    caption_text: str = Field(
        description=(
            "Exact Hinglish transliteration of narration using ONLY plain ASCII Roman "
            "letters (A-Z, a-z, 0-9, basic punctuation) — NEVER Devanagari characters."
        )
    )
    image_prompt: str = Field(
        description=(
            "Detailed vertical 9:16 visual prompt: vibrant cosmic/sci-fi or surreal "
            "AI-experiment artwork, dramatic chiaroscuro & neon glow lighting, "
            "hyper-detailed documentary style, strictly no text, no logos, no watermarks."
        )
    )
    visual_keywords: str = Field(
        description=(
            "2-3 concrete English photography nouns describing a real-world scene "
            "(e.g. 'artificial intelligence robot neon', 'deep space nebula galaxy', "
            "'quantum computer laboratory')."
        )
    )
    data_callout: str = Field(
        description=(
            "Short punchy 2-4 word English tech stat/headline for the explainer stickman's "
            "data board (e.g. '1,000,000x FASTER', '2048-BIT RSA BROKEN', '0.001 SEC LATENCY')."
        )
    )
    data_detail: str = Field(
        description=(
            "Concise 5-8 word English explanation shown under the headline on the tech data card."
        )
    )


class ShortScript(BaseModel):
    title: str = Field(
        description="Punchy Hindi/Hinglish/English YouTube Shorts title under 75 chars (include #Shorts)."
    )
    description: str = Field(
        description="2-3 sentence Hindi/English YouTube description with 4-5 hashtags (#Shorts #AI #TechFacts #HindiFacts)."
    )
    tags: list[str] = Field(
        description="6 to 10 relevant YouTube tags (Hindi tech facts, AI experiment, science shorts)."
    )
    beats: list[ScriptBeat] = Field(
        description="Exactly 4 sequential narrative beats."
    )
    episode_summary: str = Field(
        default="",
        description="1 concise sentence summarizing what happened in this episode for next-episode continuity.",
    )
    model_used: str = Field(default="", exclude=True)

    @field_validator("beats")
    @classmethod
    def validate_four_beats(cls, beats: list[ScriptBeat]) -> list[ScriptBeat]:
        if len(beats) != 4:
            raise ValueError(f"Expected exactly 4 beats, got {len(beats)}")
        return beats


def _build_prompt(
    settings: Settings, topic: str, series_ctx: SeriesContext | None = None
) -> str:
    ch = settings.channel
    series_block = ""
    if series_ctx is not None:
        recap = "\n".join(f"- {s}" for s in series_ctx.previous_summaries) or "(Opening Episode 1 — introduce the characters and premise!)"
        finale_note = (
            "This is the FINAL Episode 10/10 — resolve the arc with a huge romantic/dramatic payoff!"
            if series_ctx.episode_number >= series_ctx.episodes_total
            else f"End on a spicy/dramatic cliffhanger leading directly into Episode {series_ctx.episode_number + 1}!"
        )
        series_block = (
            f"\nCONTINUING SERIES CONTEXT:\n"
            f"- Storyline (Arc #{series_ctx.arc_number}): {series_ctx.storyline}\n"
            f"- Current Episode: {series_ctx.episode_number} of {series_ctx.episodes_total}\n"
            f"- Previous Episodes Recap:\n{recap}\n"
            f"- Continuity Rule: Continue directly from the previous episodes with the SAME characters and plot. {finale_note}\n"
        )

    return (
        f"{ch.script_role}\n\n"
        f"Topic: {topic}\n"
        f"{series_block}\n"
        f"{ch.script_guidelines}\n\n"
        "Universal strict rules:\n"
        "- `narration` must contain ONLY spoken words (no brackets, no SFX notes, no emojis).\n"
        "- `caption_text` MUST use ONLY plain ASCII Roman letters (A-Z, a-z, 0-9, basic "
        "punctuation) — NEVER Devanagari characters.\n"
        f"- Include relevant hashtags in `description` such as {ch.default_hashtags}.\n"
        f"- Each beat's `image_prompt` must match this aesthetic: {ch.image_style_suffix}\n"
    )


def _call_interactions_api(
    client: genai.Client, model: str, prompt: str
) -> ShortScript:
    interaction = client.interactions.create(
        model=model,
        input=prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": ShortScript.model_json_schema(),
        },
    )
    raw_text = getattr(interaction, "output_text", None)
    if not raw_text and getattr(interaction, "outputs", None):
        for item in interaction.outputs:
            text = getattr(item, "text", None)
            if text:
                raw_text = text
                break
    if not raw_text:
        raise RuntimeError(f"Empty output from Interactions API for {model}")
    script = ShortScript.model_validate_json(raw_text)
    script.model_used = model
    return script


def _call_generate_content_api(
    client: genai.Client, model: str, prompt: str
) -> ShortScript:
    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ShortScript,
            temperature=0.8,
        ),
    )
    script = ShortScript.model_validate_json(response.text)
    script.model_used = model
    return script


def generate_script(
    settings: Settings, topic: str, series_ctx: SeriesContext | None = None
) -> ShortScript:
    """Generate a 4-beat structured JSON script using Interactions API with fallback."""
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is required to generate scripts.")

    client = genai.Client(api_key=settings.gemini_api_key)
    prompt = _build_prompt(settings, topic, series_ctx=series_ctx)
    errors: list[str] = []

    for model in settings.script_models:
        for attempt in range(2):
            try:
                return _call_interactions_api(client, model, prompt)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{model} (interactions#{attempt + 1}): {exc}")
                try:
                    return _call_generate_content_api(client, model, prompt)
                except Exception as fallback_exc:  # noqa: BLE001
                    errors.append(
                        f"{model} (generate_content#{attempt + 1}): {fallback_exc}"
                    )
                    if "503" in str(fallback_exc) or "UNAVAILABLE" in str(fallback_exc):
                        time.sleep(3 * (attempt + 1))
                    else:
                        break

    raise RuntimeError(
        "Script generation failed for all configured models:\n" + "\n".join(errors)
    )
