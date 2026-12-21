"""FFmpeg 1080x1920 30fps MP4 renderer running inside run_dir with fontsdir=fonts."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from shorts_bot.captions import build_ass_captions
from shorts_bot.config import Settings
from shorts_bot.images import BeatImage
from shorts_bot.kids_animator import (
    KIDS_FPS,
    generate_nursery_music_wav,
    render_kids_cartoon_sequence,
)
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


def _run_ffmpeg(ffmpeg_exe: str, cmd: list[str], run_dir: Path, output_mp4: Path) -> Path:
    result = subprocess.run(
        [ffmpeg_exe, *cmd],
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


def _render_kids_cartoon_video(
    ffmpeg_exe: str,
    run_dir: Path,
    topic: str,
    beats: list[ScriptBeat],
    beat_audios: list[BeatAudio],
    exact_durations: list[float],
    ass_path: Path,
    output_mp4: Path,
) -> Path:
    total_dur = sum(exact_durations)
    frames_dir = render_kids_cartoon_sequence(
        topic=topic,
        beats=beats,
        beat_audios=beat_audios,
        beat_durations=exact_durations,
        frames_dir=run_dir / "kids_frames",
    )
    music_wav = generate_nursery_music_wav(run_dir / "kids_music.wav", total_dur + 0.5)

    cmd: list[str] = [
        "-y",
        "-framerate",
        str(KIDS_FPS),
        "-i",
        f"{frames_dir.relative_to(run_dir).as_posix()}/frame_%04d.png",
    ]
    for audio in beat_audios:
        cmd.extend(["-i", audio.wav_path.relative_to(run_dir).as_posix()])
    cmd.extend(["-i", music_wav.relative_to(run_dir).as_posix()])

    n_beats = len(beats)
    music_idx = 1 + n_beats
    filter_parts: list[str] = [
        f"[0:v]scale={WIDTH}:{HEIGHT}:flags=lanczos,fps={FPS},setsar=1,"
        f"trim=duration={total_dur:.4f},setpts=PTS-STARTPTS[vcat]"
    ]
    for idx, dur in enumerate(exact_durations):
        aud_idx = 1 + idx
        filter_parts.append(
            f"[{aud_idx}:a]apad,atrim=duration={dur:.4f},asetpts=PTS-STARTPTS[a{idx}]"
        )

    voice_concat = "".join(f"[a{i}]" for i in range(n_beats))
    rel_ass = ass_path.relative_to(run_dir).as_posix()
    filter_parts.extend(
        [
            f"{voice_concat}concat=n={n_beats}:v=0:a=1[vvoice]",
            f"[{music_idx}:a]volume=0.22,atrim=duration={total_dur:.4f},asetpts=PTS-STARTPTS[vmusic]",
            "[vvoice][vmusic]amix=inputs=2:duration=first:dropout_transition=0,"
            "loudnorm=I=-14:TP=-1.5:LRA=11[aout]",
            f"[vcat]ass={rel_ass}:fontsdir=fonts,format=yuv420p[vout]",
        ]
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
    return _run_ffmpeg(ffmpeg_exe, cmd, run_dir, output_mp4)


def render_video(
    settings: Settings,
    run_dir: Path,
    beats: list[ScriptBeat],
    beat_images: list[BeatImage],
    beat_audios: list[BeatAudio],
    output_mp4: Path,
    topic: str = "",
    banner_title: str = "",
) -> Path:
    """Render 1080x1920 30fps MP4 with channel-appropriate visuals, audio, and ASS captions."""
    ffmpeg_exe = resolve_ffmpeg(settings)
    _stage_fonts_dir(settings, run_dir)

    # Snap each beat duration to an exact frame count so video, audio, and captions stay locked.
    frame_counts = [max(FPS, round(audio.duration_seconds * FPS)) for audio in beat_audios]
    exact_durations = [frames / float(FPS) for frames in frame_counts]

    ass_path = build_ass_captions(
        beats=beats,
        beat_durations=exact_durations,
        output_path=run_dir / "captions.ass",
        caption_style=settings.caption_style,
        banner_title=banner_title or topic,
    )

    if settings.visual_mode == "kids_cartoon":
        return _render_kids_cartoon_video(
            ffmpeg_exe=ffmpeg_exe,
            run_dir=run_dir,
            topic=topic,
            beats=beats,
            beat_audios=beat_audios,
            exact_durations=exact_durations,
            ass_path=ass_path,
            output_mp4=output_mp4,
        )

    stickman_dir: Path | None = None
    if settings.enable_stickman:
        stickman_dir = render_stickman_sequence(
            settings=settings,
            beats=beats,
            beat_audios=beat_audios,
            beat_durations=exact_durations,
            stickman_dir=run_dir / "stickman",
            beat_images=beat_images,
        )

    cmd: list[str] = ["-y"]
    for img in beat_images:
        cmd.extend(["-i", img.image_path.relative_to(run_dir).as_posix()])
    for audio in beat_audios:
        cmd.extend(["-i", audio.wav_path.relative_to(run_dir).as_posix()])
    if stickman_dir is not None:
        cmd.extend(["-framerate", str(STICKMAN_FPS), "-i", "stickman/frame_%04d.png"])

    n_beats = len(beats)
    filter_parts: list[str] = []
    xf = max(0.0, float(settings.crossfade_seconds))
    xf_frames = round(xf * FPS) if xf > 0 else 0

    for idx, (frames, dur) in enumerate(zip(frame_counts, exact_durations)):
        extra_f = xf_frames if (xf_frames > 0 and idx < n_beats - 1) else 0
        clip_frames = frames + extra_f
        clip_dur = clip_frames / float(FPS)

        if idx % 2 == 0:
            z_expr = "min(zoom+0.0006,1.15)"
        else:
            z_expr = "if(lte(on,1),1.14,max(1.0,zoom-0.0005))"

        filter_parts.append(
            f"[{idx}:v]scale=1620:2880:flags=lanczos,"
            f"zoompan=z='{z_expr}':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={clip_frames}:s={WIDTH}x{HEIGHT}:fps={FPS},"
            f"setsar=1,trim=duration={clip_dur:.4f},setpts=PTS-STARTPTS[v{idx}]"
        )
        audio_input_idx = n_beats + idx
        filter_parts.append(
            f"[{audio_input_idx}:a]apad,atrim=duration={dur:.4f},asetpts=PTS-STARTPTS[a{idx}]"
        )

    rel_ass = ass_path.relative_to(run_dir).as_posix()
    audio_concat = "".join(f"[a{i}]" for i in range(n_beats))

    if xf > 0 and n_beats > 1:
        offset = 0.0
        prev_v = "v0"
        for idx in range(1, n_beats):
            offset += exact_durations[idx - 1]
            out_v = "vcat" if idx == n_beats - 1 else f"vx{idx}"
            filter_parts.append(
                f"[{prev_v}][v{idx}]xfade=transition=fade:duration={xf:.3f}:offset={offset:.4f}[{out_v}]"
            )
            prev_v = out_v
        filter_parts.append(f"{audio_concat}concat=n={n_beats}:v=0:a=1[acat]")
    else:
        concat_inputs = "".join(f"[v{i}][a{i}]" for i in range(n_beats))
        filter_parts.append(f"{concat_inputs}concat=n={n_beats}:v=1:a=1[vcat][acat]")

    if stickman_dir is not None:
        stick_idx = n_beats * 2
        filter_parts.append(
            f"[vcat][{stick_idx}:v]overlay=60:1010:shortest=1[vstick];"
            f"[vstick]ass={rel_ass}:fontsdir=fonts,format=yuv420p[vout];"
            f"[acat]loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
        )
    else:
        filter_parts.append(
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

    return _run_ffmpeg(ffmpeg_exe, cmd, run_dir, output_mp4)
