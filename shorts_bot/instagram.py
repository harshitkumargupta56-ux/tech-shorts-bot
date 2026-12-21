"""Instagram Reels cross-poster via Meta/Instagram Graph API + temp GitHub Release host."""

from __future__ import annotations

import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
import requests

from shorts_bot.config import Settings
from shorts_bot.script_gen import ShortScript


def _api_base(token: str) -> str:
    override = os.getenv("INSTAGRAM_API_BASE", "").strip()
    if override:
        return override.rstrip("/")
    if token.startswith("IG"):
        return "https://graph.instagram.com/v22.0"
    return "https://graph.facebook.com/v22.0"


@contextmanager
def _temp_github_release_url(video_path: Path, channel_id: str) -> Iterator[str]:
    """Upload MP4 to a temporary public GitHub Release asset and clean it up after."""
    gh_token = os.getenv("GITHUB_TOKEN", "").strip()
    gh_repo = os.getenv("GITHUB_REPOSITORY", "").strip()
    if not gh_token or not gh_repo:
        raise RuntimeError(
            "GITHUB_TOKEN and GITHUB_REPOSITORY are required to stage a public MP4 URL for Instagram."
        )

    headers = {
        "Authorization": f"Bearer {gh_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    tag = f"temp-ig-{channel_id}-{uuid.uuid4().hex[:8]}"
    release_id: int | None = None

    try:
        rel_resp = requests.post(
            f"https://api.github.com/repos/{gh_repo}/releases",
            headers=headers,
            json={
                "tag_name": tag,
                "name": tag,
                "body": "Temporary asset for Instagram Reels upload",
                "draft": False,
                "prerelease": True,
            },
            timeout=30,
        )
        rel_resp.raise_for_status()
        rel_data = rel_resp.json()
        release_id = int(rel_data["id"])
        upload_url = str(rel_data["upload_url"]).split("{", 1)[0]

        upload_headers = {
            **headers,
            "Content-Type": "video/mp4",
        }
        with video_path.open("rb") as fh:
            up_resp = requests.post(
                f"{upload_url}?name={video_path.name}",
                headers=upload_headers,
                data=fh,
                timeout=120,
            )
        up_resp.raise_for_status()
        download_url = str(up_resp.json()["browser_download_url"])
        yield download_url
    finally:
        if release_id is not None:
            requests.delete(
                f"https://api.github.com/repos/{gh_repo}/releases/{release_id}",
                headers=headers,
                timeout=20,
            )
        requests.delete(
            f"https://api.github.com/repos/{gh_repo}/git/refs/tags/{tag}",
            headers=headers,
            timeout=20,
        )


def _format_reel_caption(script: ShortScript) -> str:
    clean_title = script.title.replace("#Shorts", "").replace("#shorts", "").strip()
    desc = script.description.strip()
    caption = f"{clean_title}\n\n{desc}".strip()
    return caption[:2100]


def upload_reel(
    settings: Settings,
    video_path: Path,
    script: ShortScript,
    public_video_url: str | None = None,
) -> str:
    """Publish rendered MP4 to Instagram Reels and return the published media ID."""
    token = settings.instagram_access_token
    ig_user_id = settings.instagram_user_id
    if not token or not ig_user_id:
        raise RuntimeError(
            "INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_USER_ID are required for Instagram Reels."
        )

    base = _api_base(token)
    caption = _format_reel_caption(script)

    def _publish_from_url(video_url: str) -> str:
        create_resp = requests.post(
            f"{base}/{ig_user_id}/media",
            data={
                "media_type": "REELS",
                "video_url": video_url,
                "caption": caption,
                "share_to_feed": "true",
                "access_token": token,
            },
            timeout=45,
        )
        if create_resp.status_code >= 400:
            raise RuntimeError(
                f"Instagram container create failed ({create_resp.status_code}): {create_resp.text}"
            )
        creation_id = str(create_resp.json()["id"])

        for _ in range(36):
            time.sleep(5)
            st_resp = requests.get(
                f"{base}/{creation_id}",
                params={"fields": "status_code,status", "access_token": token},
                timeout=30,
            )
            st_resp.raise_for_status()
            st_data = st_resp.json()
            status_code = str(st_data.get("status_code", "")).upper()
            if status_code == "FINISHED":
                break
            if status_code in {"ERROR", "EXPIRED"}:
                raise RuntimeError(f"Instagram container processing failed: {st_data}")
        else:
            raise RuntimeError("Instagram container timed out waiting for FINISHED status.")

        pub_resp = requests.post(
            f"{base}/{ig_user_id}/media_publish",
            data={"creation_id": creation_id, "access_token": token},
            timeout=45,
        )
        if pub_resp.status_code >= 400:
            raise RuntimeError(
                f"Instagram publish failed ({pub_resp.status_code}): {pub_resp.text}"
            )
        return str(pub_resp.json()["id"])

    if public_video_url:
        return _publish_from_url(public_video_url)

    with _temp_github_release_url(video_path, settings.channel.id) as staged_url:
        print("[instagram] Staged temporary public MP4 asset; creating Reel container...")
        return _publish_from_url(staged_url)
