"""Beat-by-beat PCM WAV voiceover synthesis via Gemini TTS REST API."""

from __future__ import annotations

import base64
import wave
from dataclasses import dataclass
from pathlib import Path
import requests

from shorts_bot.config import Settings
from shorts_bot.script_gen import ScriptBeat


GEMINI_REST_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)
PCM_SAMPLE_RATE = 24000
PCM_CHANNELS = 1
PCM_SAMPLE_WIDTH = 2  # 16-bit signed little-endian


@dataclass(frozen=True)
class BeatAudio:
    beat_number: int
    wav_path: Path
    duration_seconds: float
    model_used: str


def _extract_audio_bytes(payload: dict) -> tuple[bytes, str]:
    candidates = payload.get("candidates") or []
    for candidate in candidates:
        content = candidate.get("content") or {}
        for part in content.get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                raw = base64.b64decode(inline["data"])
                mime = str(inline.get("mimeType") or inline.get("mime_type") or "")
                return raw, mime
    raise RuntimeError("No inline audio data found in Gemini TTS response.")


def _write_wav(raw_audio: bytes, dest_path: Path) -> float:
    """Write raw 24kHz PCM or RIFF WAV bytes to disk and return duration in seconds."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if raw_audio[:4] == b"RIFF":
        dest_path.write_bytes(raw_audio)
    else:
        with wave.open(str(dest_path), "wb") as wf:
            wf.setnchannels(PCM_CHANNELS)
            wf.setsampwidth(PCM_SAMPLE_WIDTH)
            wf.setframerate(PCM_SAMPLE_RATE)
            wf.writeframes(raw_audio)

    with wave.open(str(dest_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return frames / float(rate)


def _synthesize_single_beat(
    settings: Settings, text: str, dest_path: Path
) -> tuple[float, str]:
    headers = {
        "x-goog-api-key": settings.gemini_api_key,
        "Content-Type": "application/json",
    }
    body = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": settings.tts_voice}
                }
            },
        },
    }

    errors: list[str] = []
    for model in settings.tts_models:
        url = GEMINI_REST_ENDPOINT.format(model=model)
        try:
            resp = requests.post(
                url,
                headers=headers,
                json=body,
                timeout=settings.tts_timeout_seconds,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:400]}")
            raw_audio, _mime = _extract_audio_bytes(resp.json())
            duration = _write_wav(raw_audio, dest_path)
            return duration, model
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{model}: {exc}")

    raise RuntimeError("TTS synthesis failed across all models:\n" + "\n".join(errors))


def synthesize_beats(
    settings: Settings, beats: list[ScriptBeat], audio_dir: Path
) -> list[BeatAudio]:
    """Synthesize WAV voiceovers for each script beat with fallback models."""
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is required for TTS synthesis.")

    audio_dir.mkdir(parents=True, exist_ok=True)
    results: list[BeatAudio] = []
    for beat in beats:
        wav_path = audio_dir / f"beat_{beat.beat_number}.wav"
        duration, model_used = _synthesize_single_beat(
            settings, beat.narration.strip(), wav_path
        )
        results.append(
            BeatAudio(
                beat_number=beat.beat_number,
                wav_path=wav_path,
                duration_seconds=duration,
                model_used=model_used,
            )
        )
    return results
