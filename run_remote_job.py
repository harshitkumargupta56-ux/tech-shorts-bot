"""Remote multi-tenant worker entrypoint triggered by AutoShorts Studio web app."""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import shutil
import traceback
from pathlib import Path

import requests

from shorts_bot.channels import ChannelProfile
from shorts_bot.config import BASE_DIR, Settings, get_settings
from shorts_bot.images import generate_beat_images
from shorts_bot.instagram import upload_reel
from shorts_bot.script_gen import generate_script
from shorts_bot.topics import get_series_context
from shorts_bot.tts import synthesize_beats
from shorts_bot.video import render_video
from shorts_bot.youtube import upload_short


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Execute a claimed AutoShorts web job.")
    parser.add_argument("--job-id", required=True, help="Job UUID from AutoShorts Studio.")
    parser.add_argument(
        "--callback-base-url",
        required=True,
        help="Base URL of the AutoShorts web app (e.g. https://autoshorts.vercel.app).",
    )
    return parser.parse_args()


def _post_callback(url: str, secret: str, payload: dict) -> dict:
    res = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
            "User-Agent": "AutoShorts-Worker",
        },
        json=payload,
        timeout=30,
    )
    res.raise_for_status()
    return res.json()


def build_remote_settings(payload: dict, job_dir: Path) -> Settings:
    base_settings = get_settings("tech_hindi")
    cfg = payload["channel_config"]

    token_path = job_dir / "youtube_token.json"
    token_path.write_text(json.dumps(payload["youtube_token"]), encoding="utf-8")

    queue_path = job_dir / "topic_queue.txt"
    queue_path.write_text("", encoding="utf-8")

    history_path = job_dir / "history_log.json"
    history_items = [{"topic": t, "title": t} for t in (payload.get("history_topics") or [])]
    history_path.write_text(json.dumps(history_items, ensure_ascii=False), encoding="utf-8")

    channel = ChannelProfile(
        id=str(cfg["id"]),
        display_name=str(cfg["display_name"]),
        topic_queue_path=queue_path,
        history_log_path=history_path,
        youtube_token_path=token_path,
        tts_voice=str(cfg.get("tts_voice", "Charon")),
        enable_stickman=bool(cfg.get("enable_stickman", True)),
        stickman_style=str(cfg.get("stickman_style", "tech")),
        visual_mode=str(cfg.get("visual_mode", "standard")),
        visual_style=str(cfg.get("visual_style", "tech_noir")),
        caption_style=str(cfg.get("caption_style", "pop_bottom")),
        crossfade_seconds=float(cfg.get("crossfade_seconds", 0.35)),
        episodes_per_story=max(1, int(cfg.get("episodes_per_story", 1))),
        youtube_category_id=str(cfg.get("youtube_category_id", "28")),
        youtube_privacy_status=str(cfg.get("youtube_privacy_status", "public")),
        youtube_made_for_kids=bool(cfg.get("youtube_made_for_kids", False)),
        script_role=str(cfg["script_role"]),
        script_guidelines=str(cfg["script_guidelines"]),
        topic_gen_guidelines=str(cfg["topic_gen_guidelines"]),
        image_style_suffix=str(cfg["image_style_suffix"]),
        default_wikimedia_queries=[
            "abstract technology background",
            "science laboratory",
            "minimal geometric art",
            "night city lights",
        ],
        default_hashtags=str(cfg.get("default_hashtags", "#Shorts")),
    )

    return dataclasses.replace(
        base_settings,
        channel=channel,
        runs_dir=job_dir / "runs",
        topic_queue_path=queue_path,
        history_log_path=history_path,
        youtube_token_path=token_path,
        gemini_api_key=str(payload["gemini_api_key"]).strip(),
        tts_voice=channel.tts_voice,
        visual_mode=channel.visual_mode,
        visual_style=channel.visual_style,
        caption_style=channel.caption_style,
        crossfade_seconds=channel.crossfade_seconds,
        episodes_per_story=channel.episodes_per_story,
        youtube_privacy_status=channel.youtube_privacy_status,
        youtube_category_id=channel.youtube_category_id,
        youtube_made_for_kids=channel.youtube_made_for_kids,
        enable_stickman=channel.enable_stickman,
        stickman_style=channel.stickman_style,
        instagram_access_token=str(payload.get("instagram_access_token") or "").strip(),
        instagram_user_id=str(payload.get("instagram_user_id") or "").strip(),
    )


def main() -> None:
    args = parse_args()
    worker_secret = os.getenv("WORKER_SECRET", "").strip()
    if not worker_secret:
        raise RuntimeError("WORKER_SECRET environment variable is required.")

    base_url = args.callback_base_url.rstrip("/")
    claim_url = f"{base_url}/api/worker/claim"
    complete_url = f"{base_url}/api/worker/complete"

    job_dir = BASE_DIR / "runs" / f"remote_{args.job_id}"
    job_dir.mkdir(parents=True, exist_ok=True)

    topic_selected: str | None = None
    try:
        print(f"[worker] Claiming job {args.job_id}...")
        payload = _post_callback(claim_url, worker_secret, {"job_id": args.job_id})
        settings = build_remote_settings(payload, job_dir)
        print(f"[worker] Running channel: {settings.channel.display_name}")

        topic_selected, series_ctx = get_series_context(
            settings,
            override_topic=payload.get("topic_override"),
            consume_queue=False,
        )
        print(f"[worker] Selected topic: {topic_selected}")

        script = generate_script(settings, topic_selected, series_ctx=series_ctx)
        beat_audios = synthesize_beats(settings, script.beats, job_dir / "audio")
        if settings.visual_mode == "kids_cartoon":
            beat_images = []
        else:
            beat_images = generate_beat_images(settings, script.beats, job_dir / "images")

        output_mp4 = job_dir / "short.mp4"
        render_video(
            settings=settings,
            run_dir=job_dir,
            beats=script.beats,
            beat_images=beat_images,
            beat_audios=beat_audios,
            output_mp4=output_mp4,
            topic=topic_selected,
            banner_title=script.beats[0].data_callout if script.beats else script.title,
        )

        video_id = upload_short(settings, output_mp4, script)
        yt_url = f"https://youtube.com/shorts/{video_id}"
        print(f"[worker] Published: {yt_url}")

        ig_url = None
        if settings.instagram_access_token and settings.instagram_user_id:
            try:
                caption = f"{script.title}\n\n{' '.join(script.hashtags)}".strip()
                ig_media_id = upload_reel(settings, output_mp4, caption)
                if ig_media_id:
                    ig_url = f"https://www.instagram.com/reel/{ig_media_id}/"
            except Exception as ig_exc:
                print(f"[worker] Instagram upload skipped/failed: {ig_exc}")

        _post_callback(
            complete_url,
            worker_secret,
            {
                "job_id": args.job_id,
                "status": "completed",
                "topic": topic_selected,
                "youtube_video_id": video_id,
                "youtube_url": yt_url,
                "instagram_url": ig_url,
            },
        )
    except Exception as exc:
        traceback.print_exc()
        try:
            _post_callback(
                complete_url,
                worker_secret,
                {
                    "job_id": args.job_id,
                    "status": "failed",
                    "topic": topic_selected,
                    "error_message": str(exc)[:500],
                },
            )
        except Exception as cb_exc:
            print(f"[worker] Failed to report failure callback: {cb_exc}")
        raise
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
