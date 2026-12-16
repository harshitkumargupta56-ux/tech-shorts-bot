"""Offline smoke test verifying WAV framing, 9:16 cards, ASS captions, and FFmpeg render."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from shorts_bot.config import get_settings
from shorts_bot.images import BeatImage, _frame_card_9x16, _render_procedural_card
from shorts_bot.script_gen import ScriptBeat
from shorts_bot.tts import BeatAudio, PCM_SAMPLE_RATE, _write_wav
from shorts_bot.video import render_video


def run_smoke_test() -> Path:
    settings = get_settings()
    tmp_dir = Path(tempfile.mkdtemp(prefix="shorts_smoke_"))
    try:
        beats = [
            ScriptBeat(
                beat_number=i,
                narration="One two three, look at the frogs! Jumping up high over five green logs!",
                caption_text="One two three, look at the frogs! Jumping up high over five green logs!",
                image_prompt="Bright colorful cartoon frogs jumping on green lily pads",
                visual_keywords="green frog cartoon illustration",
            )
            for i in range(1, 5)
        ]

        # 1. Generate 1-second silent 24kHz mono PCM WAV per beat
        silent_pcm = b"\x00\x00" * PCM_SAMPLE_RATE
        beat_audios: list[BeatAudio] = []
        beat_images: list[BeatImage] = []

        for beat in beats:
            wav_path = tmp_dir / "audio" / f"beat_{beat.beat_number}.wav"
            dur = _write_wav(silent_pcm, wav_path)
            beat_audios.append(
                BeatAudio(
                    beat_number=beat.beat_number,
                    wav_path=wav_path,
                    duration_seconds=dur,
                    model_used="smoke-pcm",
                )
            )

            raw_img, src = _render_procedural_card(beat.beat_number)
            img_path = tmp_dir / "images" / f"beat_{beat.beat_number}.png"
            _frame_card_9x16(raw_img, img_path)
            beat_images.append(
                BeatImage(
                    beat_number=beat.beat_number,
                    image_path=img_path,
                    source_used=src,
                )
            )

        out_mp4 = tmp_dir / "smoke_short.mp4"
        render_video(
            settings=settings,
            run_dir=tmp_dir,
            beats=beats,
            beat_images=beat_images,
            beat_audios=beat_audios,
            output_mp4=out_mp4,
        )
        size = out_mp4.stat().st_size
        if size < 10_000:
            raise AssertionError(f"Rendered MP4 unexpectedly small: {size} bytes")
        print(f"SMOKE TEST PASSED: {out_mp4} ({size} bytes)")
        return out_mp4
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    run_smoke_test()
