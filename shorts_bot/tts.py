"""PCM WAV voiceover synthesis via Gemini TTS REST API (single-call + beat split)."""

from __future__ import annotations

import base64
import math
import struct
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


def _request_tts_audio(settings: Settings, text: str) -> tuple[bytes, str]:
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
            return raw_audio, model
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{model}: {exc}")

    raise RuntimeError("TTS synthesis failed across all models:\n" + "\n".join(errors))


def _find_quietest_split(
    pcm_bytes: bytes,
    sample_rate: int,
    target_sample: int,
    min_sample: int,
    max_sample: int,
) -> int:
    """Locate the quietest 60ms pause window near target_sample for clean beat slicing."""
    win_samples = max(1, int(sample_rate * 0.06))
    step_samples = max(1, int(sample_rate * 0.02))
    lo = max(min_sample, target_sample - int(sample_rate * 1.4))
    hi = min(max_sample - win_samples, target_sample + int(sample_rate * 1.4))
    if lo >= hi:
        return max(min_sample, min(max_sample, target_sample))

    best_sample = target_sample
    best_rms = float("inf")
    for s_idx in range(lo, hi, step_samples):
        chunk = pcm_bytes[s_idx * 2 : (s_idx + win_samples) * 2]
        if len(chunk) < 4:
            continue
        vals = [v[0] for v in struct.iter_unpack("<h", chunk)][::4]
        rms = math.sqrt(sum(x * x for x in vals) / max(1, len(vals)))
        # Slight tie-breaker toward target_sample so cuts stay proportional
        dist_penalty = abs(s_idx - target_sample) / float(sample_rate) * 60.0
        score = rms + dist_penalty
        if score < best_rms:
            best_rms = score
            best_sample = s_idx + win_samples // 2

    return best_sample


def _split_combined_to_beats(
    raw_audio: bytes,
    beats: list[ScriptBeat],
    audio_dir: Path,
    model_used: str,
) -> list[BeatAudio]:
    """Slice one combined TTS audio response into aligned per-beat WAV files."""
    combined_path = audio_dir / "_combined.wav"
    _write_wav(raw_audio, combined_path)

    with wave.open(str(combined_path), "rb") as wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2:
            raise RuntimeError("Unexpected WAV format for single-call beat split.")
        sample_rate = wf.getframerate()
        total_samples = wf.getnframes()
        pcm_bytes = wf.readframes(total_samples)

    lengths = [max(1, len(b.narration.strip())) for b in beats]
    total_chars = float(sum(lengths))
    min_beat_samples = int(sample_rate * 1.2)

    cuts: list[int] = [0]
    acc_chars = 0
    for idx in range(len(beats) - 1):
        acc_chars += lengths[idx]
        target = int(round(total_samples * (acc_chars / total_chars)))
        remaining_beats = len(beats) - 1 - idx
        lo_bound = cuts[-1] + min_beat_samples
        hi_bound = total_samples - remaining_beats * min_beat_samples
        cut = _find_quietest_split(pcm_bytes, sample_rate, target, lo_bound, hi_bound)
        cuts.append(cut)
    cuts.append(total_samples)

    results: list[BeatAudio] = []
    for idx, beat in enumerate(beats):
        s0, s1 = cuts[idx], cuts[idx + 1]
        segment_pcm = pcm_bytes[s0 * 2 : s1 * 2]
        wav_path = audio_dir / f"beat_{beat.beat_number}.wav"
        dur = _write_wav(segment_pcm, wav_path)
        results.append(
            BeatAudio(
                beat_number=beat.beat_number,
                wav_path=wav_path,
                duration_seconds=dur,
                model_used=model_used,
            )
        )
    combined_path.unlink(missing_ok=True)
    return results


def synthesize_beats(
    settings: Settings, beats: list[ScriptBeat], audio_dir: Path
) -> list[BeatAudio]:
    """Synthesize beat WAV voiceovers in 1 TTS request (with per-beat fallback)."""
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is required for TTS synthesis.")

    audio_dir.mkdir(parents=True, exist_ok=True)

    # Single combined TTS request uses 1/4th of free-tier RPD quota (~20 videos/day).
    combined_text = "\n\n".join(b.narration.strip() for b in beats)
    try:
        raw_audio, model_used = _request_tts_audio(settings, combined_text)
        return _split_combined_to_beats(raw_audio, beats, audio_dir, model_used)
    except Exception as exc:  # noqa: BLE001
        print(f"[tts] Single-call split fallback triggered ({exc}); synthesizing per beat...")

    results: list[BeatAudio] = []
    for beat in beats:
        wav_path = audio_dir / f"beat_{beat.beat_number}.wav"
        raw_audio, model_used = _request_tts_audio(settings, beat.narration.strip())
        duration = _write_wav(raw_audio, wav_path)
        results.append(
            BeatAudio(
                beat_number=beat.beat_number,
                wav_path=wav_path,
                duration_seconds=duration,
                model_used=model_used,
            )
        )
    return results
