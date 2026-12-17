"""One-time local OAuth flow to generate per-channel YouTube OAuth tokens."""

from __future__ import annotations

import argparse
from google_auth_oauthlib.flow import InstalledAppFlow

from shorts_bot.channels import list_channel_ids
from shorts_bot.config import BASE_DIR, get_settings
from shorts_bot.youtube import YOUTUBE_UPLOAD_SCOPES


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Authorize a YouTube channel and save its OAuth token."
    )
    parser.add_argument(
        "--channel",
        type=str,
        default="tech_hindi",
        help="Channel profile ID to authorize (default: tech_hindi).",
    )
    parser.add_argument(
        "--list-channels",
        action="store_true",
        help="Show all channels and whether their OAuth token exists.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.list_channels:
        for cid in list_channel_ids(BASE_DIR):
            s = get_settings(cid)
            exists = s.youtube_token_path.exists()
            print(f"- {cid:16s} | {s.channel.display_name:28s} | token={s.youtube_token_path.name} (exists={exists})")
        return

    settings = get_settings(args.channel)
    if not settings.client_secret_path.exists():
        raise FileNotFoundError(
            f"Missing OAuth client file: {settings.client_secret_path}\n"
            "Download your Desktop App OAuth JSON from Google Cloud Console "
            "and save it as credentials/client_secret.json."
        )

    print(
        f"Authorizing channel '{settings.channel.id}' ({settings.channel.display_name})...\n"
        "In your browser, select the Google account / YouTube Brand Account for THIS channel."
    )
    flow = InstalledAppFlow.from_client_secrets_file(
        str(settings.client_secret_path),
        scopes=YOUTUBE_UPLOAD_SCOPES,
    )
    creds = flow.run_local_server(
        port=0,
        access_type="offline",
        prompt="consent",
    )

    settings.youtube_token_path.parent.mkdir(parents=True, exist_ok=True)
    settings.youtube_token_path.write_text(creds.to_json(), encoding="utf-8")
    print(f"Saved YouTube OAuth token to: {settings.youtube_token_path}")


if __name__ == "__main__":
    main()
