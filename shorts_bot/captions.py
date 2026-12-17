"""ASS word-pop caption generator timed to exact beat durations."""

from __future__ import annotations

import re
from pathlib import Path

from shorts_bot.script_gen import ScriptBeat


ASS_HEADER = """[Script Info]
Title: Tech Shorts Captions
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: PopCaption,Impact,84,&H00FFFFFF,&H0000D7FF,&H00000000,&H96000000,-1,0,0,0,100,100,2,0,1,6,4,2,70,70,320,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _format_ass_time(seconds: float) -> str:
    total_cs = max(0, int(round(seconds * 100)))
    cs = total_cs % 100
    total_sec = total_cs // 100
    sec = total_sec % 60
    total_min = total_sec // 60
    minutes = total_min % 60
    hours = total_min // 60
    return f"{hours}:{minutes:02d}:{sec:02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _chunk_words(narration: str, max_words: int = 3, max_chars: int = 18) -> list[str]:
    words = re.findall(r"\S+", narration.strip())
    if not words:
        return []

    chunks: list[str] = []
    current: list[str] = []
    for word in words:
        candidate = " ".join(current + [word])
        if current and (len(current) >= max_words or len(candidate) > max_chars):
            chunks.append(" ".join(current))
            current = [word]
        else:
            current.append(word)
    if current:
        chunks.append(" ".join(current))
    return chunks


def build_ass_captions(
    beats: list[ScriptBeat],
    beat_durations: list[float],
    output_path: Path,
) -> Path:
    """Generate an all-caps bold ASS subtitle file with pop animation."""
    if len(beats) != len(beat_durations):
        raise ValueError("Mismatch between beats count and beat_durations count.")

    lines: list[str] = [ASS_HEADER.rstrip()]
    cursor = 0.0

    for beat, duration in zip(beats, beat_durations):
        display_text = getattr(beat, "caption_text", "") or beat.narration
        # Impact only supports ASCII/Latin glyphs; strip stray non-ASCII characters safely.
        display_text = re.sub(r"[^\x20-\x7E]", "", display_text)
        chunks = _chunk_words(display_text)
        if not chunks:
            cursor += duration
            continue

        # Weight each chunk by character length so timing follows speech rhythm.
        weights = [max(3, len(chunk)) for chunk in chunks]
        total_weight = float(sum(weights))

        beat_cursor = cursor
        for idx, (chunk, weight) in enumerate(zip(chunks, weights)):
            if idx == len(chunks) - 1:
                end_time = cursor + duration
            else:
                end_time = beat_cursor + duration * (weight / total_weight)

            # Subtle pop-in scale animation + golden highlight on numbers/currency
            pop_tag = r"{\fscx114\fscy114\t(0,95,\fscx100\fscy100)}"
            styled = _escape_ass_text(chunk.upper())
            styled = re.sub(
                r"(\$?\d[\d,\.%]*[BMK]?)",
                r"{\\c&H0037D4FF&}\1{\\c&H00FFFFFF&}",
                styled,
            )
            lines.append(
                "Dialogue: 0,"
                f"{_format_ass_time(beat_cursor)},"
                f"{_format_ass_time(end_time)},"
                f"PopCaption,,0,0,0,,{pop_tag}{styled}"
            )
            beat_cursor = end_time

        cursor += duration

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output_path
