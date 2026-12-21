"""Main CLI runner for the automated Tech, AI & Business YouTube Shorts pipeline."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from shorts_bot.channels import list_channel_ids
from shorts_bot.config import BASE_DIR, get_settings
from shorts_bot.images import generate_beat_images
from shorts_bot.instagram import upload_reel
from shorts_bot.script_gen import generate_script
from shorts_bot.topics import get_series_context, log_topic
from shorts_bot.tts import synthesize_beats
from shorts_bot.video import render_video
from shorts_bot.youtube import upload_short


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate (and optionally upload) a multi-channel YouTube Short."
    )
    parser.add_argument(
        "--channel",
        type=str,
        default="tech_hindi",
        help="Channel profile ID from channels/*.json (default: tech_hindi).",
    )
    parser.add_argument(
        "--list-channels",
        action="store_true",
        help="List all configured channels and exit.",
    )
    parser.add_argument(
        "--upload",
        action="store_true",
        help="Upload the rendered MP4 to YouTube and update the channel's history log.",
    )
    parser.add_argument(
        "--topic",
        type=str,
        default=None,
        help="Optional explicit topic override instead of reading the channel topic queue.",
    )
    parser.add_argument(
        "--consume-queue",
        action="store_true",
        help="Pop the chosen topic from the channel queue even without --upload.",
    )
    parser.add_argument(
        "--upload-run",
        type=Path,
        default=None,
        help="Upload an already-rendered run directory (e.g. runs/tech_hindi/20261213_200407).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.list_channels:
        print("Available channels:", ", ".join(list_channel_ids(BASE_DIR)))
        return

    settings = get_settings(args.channel)
    print(f"[channel] {settings.channel.id} ({settings.channel.display_name})")

    if args.upload_run is not None:
        run_dir = args.upload_run.resolve()
        script_file = run_dir / "script.json"
        output_mp4 = run_dir / "short.mp4"
        if not script_file.exists() or not output_mp4.exists():
            raise FileNotFoundError(
                f"Expected script.json and short.mp4 inside {run_dir}"
            )
        from shorts_bot.script_gen import ShortScript

        script = ShortScript.model_validate_json(
            script_file.read_text(encoding="utf-8")
        )
        print(f"[upload] Uploading existing render: {output_mp4}")
        video_id = upload_short(settings, output_mp4, script)
        log_topic(
            settings=settings,
            topic=script.title,
            title=script.title,
            video_id=video_id,
            model_used="existing-run",
        )
        print(f"[upload] Published: https://youtube.com/shorts/{video_id}")
        return

    consume_queue = bool(args.upload or args.consume_queue)
    topic, series_ctx = get_series_context(
        settings,
        override_topic=args.topic,
        consume_queue=consume_queue,
    )
    print(f"[1/6] Selected topic: {topic}")

    run_stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    run_dir: Path = settings.runs_dir / settings.channel.id / run_stamp
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"[2/6] Run workspace: {run_dir}")

    print("[3/6] Generating 4-beat script...")
    script = generate_script(settings, topic, series_ctx=series_ctx)
    (run_dir / "script.json").write_text(
        json.dumps(script.model_dump(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"      Title: {script.title} (model={script.model_used})")

    print("[4/6] Synthesizing beat-by-beat Gemini TTS voiceovers...")
    beat_audios = synthesize_beats(settings, script.beats, run_dir / "audio")
    total_audio = sum(b.duration_seconds for b in beat_audios)
    print(
        f"      Audio ready: {total_audio:.1f}s across {len(beat_audios)} beats "
        f"(model={beat_audios[0].model_used})"
    )

    if settings.visual_mode == "kids_cartoon":
        print("[5/6] Using built-in animated 3D-shaded kids cartoon engine...")
        beat_images = []
    else:
        print("[5/6] Generating 9:16 AI illustrations & framing lower-third cards...")
        beat_images = generate_beat_images(settings, script.beats, run_dir / "images")
        sources = ", ".join(f"b{img.beat_number}:{img.source_used}" for img in beat_images)
        print(f"      Images ready: {sources}")

    output_mp4 = run_dir / "short.mp4"
    print("[6/6] Rendering 1080x1920 30fps MP4 via FFmpeg...")
    render_video(
        settings=settings,
        run_dir=run_dir,
        beats=script.beats,
        beat_images=beat_images,
        beat_audios=beat_audios,
        output_mp4=output_mp4,
        topic=topic,
        banner_title=script.beats[0].data_callout if script.beats else script.title,
    )
    print(f"      Video rendered: {output_mp4}")

    if args.upload:
        print("[upload] Uploading MP4 to YouTube...")
        video_id = upload_short(settings, output_mp4, script)
        log_topic(
            settings=settings,
            topic=topic,
            title=script.title,
            video_id=video_id,
            model_used=script.model_used,
            episode_summary=getattr(script, "episode_summary", ""),
            series_ctx=series_ctx,
        )
        print(f"[upload] Published: https://youtube.com/shorts/{video_id}")

        if settings.instagram_access_token and settings.instagram_user_id:
            try:
                print("[instagram] Cross-posting MP4 as Instagram Reel...")
                ig_id = upload_reel(settings, output_mp4, script)
                print(f"[instagram] Published Reel ID: {ig_id}")
            except Exception as exc:  # noqa: BLE001
                print(f"[instagram] Warning: Reel upload failed ({exc})")
        else:
            print("[instagram] Skipped (INSTAGRAM_ACCESS_TOKEN / INSTAGRAM_USER_ID not set).")
    else:
        print("[dry-run] Skipped YouTube upload and history_log.json update.")


if __name__ == "__main__":
    main()
