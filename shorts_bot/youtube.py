"""YouTube Data API v3 uploader with OAuth token refresh."""

from __future__ import annotations

import time
from pathlib import Path
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from shorts_bot.config import Settings
from shorts_bot.script_gen import ShortScript


YOUTUBE_UPLOAD_SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def _load_credentials(token_path: Path) -> Credentials:
    if not token_path.exists():
        raise RuntimeError(
            f"YouTube token file not found at {token_path}. "
            "Run `python auth_youtube.py` locally first."
        )

    creds = Credentials.from_authorized_user_file(
        str(token_path), scopes=YOUTUBE_UPLOAD_SCOPES
    )
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")
    elif not creds.valid:
        raise RuntimeError(
            "YouTube OAuth credentials are invalid and cannot be refreshed. "
            "Re-run `python auth_youtube.py`."
        )
    return creds


def upload_short(
    settings: Settings,
    video_path: Path,
    script: ShortScript,
) -> str:
    """Upload the rendered Short MP4 to YouTube and return the video ID."""
    creds = _load_credentials(settings.youtube_token_path)
    youtube = build("youtube", "v3", credentials=creds)

    title = script.title.strip()
    if "#shorts" not in title.lower():
        title = f"{title[:92].rstrip()} #Shorts"
    title = title[:100]

    description = script.description.strip()
    if "#shorts" not in description.lower():
        description = f"{description}\n\n#Shorts"

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": script.tags[:15],
            "categoryId": settings.youtube_category_id,
        },
        "status": {
            "privacyStatus": settings.youtube_privacy_status,
            "selfDeclaredMadeForKids": settings.youtube_made_for_kids,
        },
    }

    media = MediaFileUpload(
        str(video_path),
        chunksize=4 * 1024 * 1024,
        resumable=True,
        mimetype="video/mp4",
    )

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    response = None
    consecutive_errors = 0
    while response is None:
        try:
            status, response = request.next_chunk(num_retries=5)
            consecutive_errors = 0
            if status:
                print(f"[youtube] Upload progress: {int(status.progress() * 100)}%")
        except (ConnectionError, TimeoutError, OSError, HttpError) as exc:
            if isinstance(exc, HttpError) and exc.resp.status < 500:
                raise
            consecutive_errors += 1
            if consecutive_errors > 5:
                raise
            wait_sec = min(30, 2 ** consecutive_errors)
            print(
                f"[youtube] Transient upload error ({exc}); retrying in {wait_sec}s..."
            )
            time.sleep(wait_sec)

    video_id = str(response.get("id", ""))
    if not video_id:
        raise RuntimeError(f"Unexpected YouTube upload response: {response}")
    return video_id
