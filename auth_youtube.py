"""One-time local OAuth flow to generate credentials/youtube_token.json."""

from __future__ import annotations

from google_auth_oauthlib.flow import InstalledAppFlow

from shorts_bot.config import get_settings
from shorts_bot.youtube import YOUTUBE_UPLOAD_SCOPES


def main() -> None:
    settings = get_settings()
    if not settings.client_secret_path.exists():
        raise FileNotFoundError(
            f"Missing OAuth client file: {settings.client_secret_path}\n"
            "Download your Desktop App OAuth JSON from Google Cloud Console "
            "and save it as credentials/client_secret.json."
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

    settings.credentials_dir.mkdir(parents=True, exist_ok=True)
    settings.youtube_token_path.write_text(creds.to_json(), encoding="utf-8")
    print(f"Saved YouTube OAuth token to: {settings.youtube_token_path}")


if __name__ == "__main__":
    main()
