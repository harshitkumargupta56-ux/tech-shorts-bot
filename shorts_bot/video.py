"""FFmpeg 1080x1920 30fps MP4 renderer running inside run_dir with fontsdir=fonts."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from shorts_bot.captions import build_ass_captions
from shorts_bot.config import Settings
from shorts_bot.images import BeatImage
from shorts_bot.script_gen import ScriptBeat
from shorts_bot.stickman import STICKMAN_FPS, render_stickman_sequence
from shorts_bot.tts import BeatAudio


FPS = 30
WIDTH = 1080
HEIGHT = 1920


def resolve_ffmpeg(settings: Settings) -> str:
    """Locate ffmpeg via explicit config, system PATH, or imageio-ffmpeg."""
    if settings.ffmpeg_path:
        return settings.ffmpeg_path
    on_path = shutil.which("ffmpeg")
    if on_path:
        return on_path
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "FFmpeg executable not found. Install FFmpeg or imageio-ffmpeg."
        ) from exc


def _stage_fonts_dir(settings: Settings, run_dir: Path) -> None:
    """Copy bundled fonts into <run_dir>/fonts so relative fontsdir=fonts works cross-platform."""
    target_fonts = run_dir / "fonts"
    target_fonts.mkdir(parents=True, exist_ok=True)
    if not settings.fonts_dir.exists():
        raise RuntimeError(f"Bundled fonts directory missing: {settings.fonts_dir}")
    for font_file in settings.fonts_dir.glob("*"):
        if font_file.is_file():
            shutil.copy2(font_file, target_fonts / font_file.name)


def render_video(
    settings: Settings,
    run_dir: Path,
    beats: list[ScriptBeat],
    beat_images: list[BeatImage],
    beat_audios: list[BeatAudio],
    output_mp4: Path,
) -> Path:
    """Render 1080x1920 30fps MP4 with Ken Burns zoom, stickman explainer, and ASS captions."""
    ffmpeg_exe = resolve_ffmpeg(settings)
    _stage_fonts_dir(settings, run_dir)

    # Snap each beat duration to an exact frame count so video, audio, and captions stay locked.
    frame_counts = [max(FPS, round(audio.duration_seconds * FPS)) for audio in beat_audios]
    exact_durations = [frames / float(FPS) for frames in frame_counts]

    ass_path = build_ass_captions(
        beats=beats,
        beat_durations=exact_durations,
        output_path=run_dir / "captions.ass",
    )

    stickman_dir: Path | None = None
    if settings.enable_stickman:
        stickman_dir = render_stickman_sequence(
            settings=settings,
            beats=beats,
            beat_audios=beat_audios,
            beat_durations=exact_durations,
            stickman_dir=run_dir / "stickman",
        )

    cmd: list[str] = [ffmpeg_exe, "-y"]
    for img in beat_images:
        rel_img = img.image_path.relative_to(run_dir).as_posix()
        cmd.extend(["-i", rel_img])
    for audio in beat_audios:
        rel_aud = audio.wav_path.relative_to(run_dir).as_posix()
        cmd.extend(["-i", rel_aud])
    if stickman_dir is not None:
        cmd.extend(["-framerate", str(STICKMAN_FPS), "-i", "stickman/frame_%04d.png"])

    n_beats = len(beats)
    filter_parts: list[str] = []

    for idx, (frames, dur) in enumerate(zip(frame_counts, exact_durations)):
        filter_parts.append(
            f"[{idx}:v]scale=1620:2880:flags=lanczos,"
            f"zoompan=z='min(zoom+0.0007,1.15)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS},"
            f"setsar=1,trim=duration={dur:.4f},setpts=PTS-STARTPTS[v{idx}]"
        )
        audio_input_idx = n_beats + idx
        filter_parts.append(
            f"[{audio_input_idx}:a]apad,atrim=duration={dur:.4f},asetpts=PTS-STARTPTS[a{idx}]"
        )

    concat_inputs = "".join(f"[v{i}][a{i}]" for i in range(n_beats))
    rel_ass = ass_path.relative_to(run_dir).as_posix()

    if stickman_dir is not None:
        stick_idx = n_beats * 2
        filter_parts.append(
            f"{concat_inputs}concat=n={n_beats}:v=1:a=1[vcat][acat];"
            f"[vcat][{stick_idx}:v]overlay=60:1010:shortest=1[vstick];"
            f"[vstick]ass={rel_ass}:fontsdir=fonts,format=yuv420p[vout];"
            f"[acat]loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
        )
    else:
        filter_parts.append(
            f"{concat_inputs}concat=n={n_beats}:v=1:a=1[vcat][acat];"
            f"[vcat]ass={rel_ass}:fontsdir=fonts,format=yuv420p[vout];"
            f"[acat]loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
        )

    rel_out = output_mp4.relative_to(run_dir).as_posix()
    cmd.extend(
        [
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-r",
            str(FPS),
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-movflags",
            "+faststart",
            rel_out,
        ]
    )

    result = subprocess.run(
        cmd,
        cwd=str(run_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"FFmpeg render failed (exit {result.returncode}):\n{result.stderr[-2500:]}"
        )

    return output_mp4
