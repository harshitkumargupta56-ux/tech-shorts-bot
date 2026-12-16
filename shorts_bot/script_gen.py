"""Catchy English children's rhyme 4-beat script generator using google-genai."""

from __future__ import annotations

import time
from google import genai
from google.genai import types
from pydantic import BaseModel, Field, field_validator

from shorts_bot.config import Settings


class ScriptBeat(BaseModel):
    beat_number: int = Field(description="Verse / beat index from 1 to 4.")
    narration: str = Field(
        description=(
            "Bouncy, catchy English children's rhyme verse (20-30 words, 4 short "
            "rhyming lines in AABB or ABCB meter with playful sound words like "
            "'choo-choo', 'ribbit', 'zoom'). Plain spoken/chanted words only."
        )
    )
    caption_text: str = Field(
        description=(
            "Exact same cheerful English rhyme text for bold word-pop captions on screen."
        )
    )
    image_prompt: str = Field(
        description=(
            "Bright, colorful vertical 9:16 3D Pixar-style / children's picture-book "
            "illustration: sunny warm lighting, adorable smiling characters, vivid colors, "
            "strictly family-friendly, no text, no letters, no watermarks."
        )
    )
    visual_keywords: str = Field(
        description=(
            "2-3 simple English nouns for colorful child-friendly illustrations/animals/toys "
            "(e.g. 'cartoon frog pond illustration', 'colorful rainbow illustration', "
            "'cute puppy cartoon')."
        )
    )


class ShortScript(BaseModel):
    title: str = Field(
        description="Cheerful kids YouTube Shorts title under 75 chars (include #Shorts)."
    )
    description: str = Field(
        description="2-sentence parent-friendly YouTube description with #Shorts #KidsRhymes #NurseryRhymes #KidsSongs."
    )
    tags: list[str] = Field(
        description="6 to 10 family-friendly YouTube tags (nursery rhymes, kids songs, phonics, preschool)."
    )
    beats: list[ScriptBeat] = Field(
        description="Exactly 4 sequential rhyming verses totaling 30-45 seconds."
    )
    model_used: str = Field(default="", exclude=True)

    @field_validator("beats")
    @classmethod
    def validate_four_beats(cls, beats: list[ScriptBeat]) -> list[ScriptBeat]:
        if len(beats) != 4:
            raise ValueError(f"Expected exactly 4 beats, got {len(beats)}")
        return beats


def _build_prompt(topic: str) -> str:
    return (
        "You are an award-winning children's songwriter creating super catchy, bouncy "
        "educational nursery rhymes for kids ages 2-6 on YouTube Shorts.\n\n"
        f"Theme: {topic}\n\n"
        "Write an irresistible, rhythmic 4-verse English rhyme (30 to 45 seconds total):\n"
        "- Beat 1 (Catchy Hook): Start immediately with a joyful chant, sound effect word, "
        "or call-and-response rhythm that grabs a child's attention in 2 seconds.\n"
        "- Beat 2 (Playful Verse): Build the fun with simple actions, animals, numbers, "
        "colors, or phonics in crisp AABB rhyming couplets.\n"
        "- Beat 3 (Sing-Along Chorus): Super memorable repeating rhythm kids can clap or "
        "bounce along to.\n"
        "- Beat 4 (Happy Ending): Cheerful climax and warm, smiling closing rhyme.\n\n"
        "Strict rules:\n"
        "- Every beat MUST rhyme cleanly with short, punchy lines and strong meter.\n"
        "- Total words across all 4 beats MUST be 85 to 115 words.\n"
        "- `narration` and `caption_text` must contain ONLY spoken words (no brackets, "
        "no stage directions, no emojis).\n"
        "- Each beat's `image_prompt` must describe a bright, sunny, colorful 9:16 "
        "children's storybook/3D cartoon scene with zero text or letters inside the art.\n"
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
            temperature=0.85,
        ),
    )
    script = ShortScript.model_validate_json(response.text)
    script.model_used = model
    return script


def generate_script(settings: Settings, topic: str) -> ShortScript:
    """Generate a 4-beat structured JSON rhyme script using Interactions API with fallback."""
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is required to generate scripts.")

    client = genai.Client(api_key=settings.gemini_api_key)
    prompt = _build_prompt(topic)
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
                    errors.append(f"{model} (generate_content#{attempt + 1}): {fallback_exc}")
                    if "503" in str(fallback_exc) or "UNAVAILABLE" in str(fallback_exc):
                        time.sleep(3 * (attempt + 1))
                    else:
                        break

    raise RuntimeError(
        "Script generation failed for all configured models:\n" + "\n".join(errors)
    )
