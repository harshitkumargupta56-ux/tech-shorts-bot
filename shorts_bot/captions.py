"""ASS caption generator supporting pop Hinglish and centered Devanagari styles."""

from __future__ import annotations

import re
from pathlib import Path

from shorts_bot.script_gen import ScriptBeat


ASS_POP_HEADER = """[Script Info]
Title: Shorts Captions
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

ASS_MYTHOLOGY_HEADER = """[Script Info]
Title: Hindi Mythology Captions
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: MythCaption,Noto Sans Devanagari,64,&H001CE0FF,&H001CE0FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,5,3,2,70,70,260,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


ASS_ANIME_HEADER = """[Script Info]
Title: Anime Series Captions
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: AnimeBanner,Impact,52,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,1,0,1,4,2,8,60,60,175,1
Style: AnimeVhs,Impact,30,&H00B8E8FF,&H00B8E8FF,&H00000000,&H00000000,0,0,0,0,100,100,2,0,1,2,1,7,48,48,330,1
Style: PopCaption,Impact,76,&H00FFFFFF,&H0000D7FF,&H00000000,&H96000000,-1,0,0,0,100,100,2,0,1,6,4,2,70,70,220,1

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
    caption_style: str = "pop_bottom",
    banner_title: str = "",
) -> Path:
    """Generate an ASS subtitle file in pop_bottom, mythology_center, or anime_meme style."""
    if len(beats) != len(beat_durations):
        raise ValueError("Mismatch between beats count and beat_durations count.")

    is_mythology = caption_style == "mythology_center"
    is_anime = caption_style == "anime_meme"
    if is_mythology:
        header = ASS_MYTHOLOGY_HEADER
    elif is_anime:
        header = ASS_ANIME_HEADER
    else:
        header = ASS_POP_HEADER
    lines: list[str] = [header.rstrip()]
    cursor = 0.0

    if is_anime:
        total_dur = sum(beat_durations)
        clean_banner = re.sub(r"[^\x20-\x7E]", "", banner_title or "").strip()[:58]
        if clean_banner:
            lines.append(
                f"Dialogue: 1,0:00:00.00,{_format_ass_time(total_dur)},AnimeBanner,,0,0,0,,{_escape_ass_text(clean_banner)}"
            )
        lines.append(
            f"Dialogue: 1,0:00:00.00,{_format_ass_time(total_dur)},AnimeVhs,,0,0,0,,PLAY  //  18+ ANIME SERIES"
        )

    for beat, duration in zip(beats, beat_durations):
        if is_mythology:
            display_text = beat.narration.strip()
            chunks = _chunk_words(display_text, max_words=4, max_chars=24)
        else:
            display_text = getattr(beat, "caption_text", "") or beat.narration
            # Impact only supports ASCII/Latin glyphs; strip stray non-ASCII characters safely.
            display_text = re.sub(r"[^\x20-\x7E]", "", display_text)
            chunks = _chunk_words(display_text, max_words=3, max_chars=18)

        if not chunks:
            cursor += duration
            continue

        weights = [max(3, len(chunk)) for chunk in chunks]
        total_weight = float(sum(weights))

        beat_cursor = cursor
        for idx, (chunk, weight) in enumerate(zip(chunks, weights)):
            if idx == len(chunks) - 1:
                end_time = cursor + duration
            else:
                end_time = beat_cursor + duration * (weight / total_weight)

            if is_mythology:
                styled = _escape_ass_text(chunk)
                lines.append(
                    "Dialogue: 0,"
                    f"{_format_ass_time(beat_cursor)},"
                    f"{_format_ass_time(end_time)},"
                    f"MythCaption,,0,0,0,,{styled}"
                )
            else:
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
