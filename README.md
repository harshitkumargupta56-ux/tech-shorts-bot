# Tech, AI & Business Documentary Shorts Pipeline

Automated 30–50 second vertical (`1080x1920`, 30 fps) YouTube Shorts pipeline tailored for **dramatic, cinematic documentary stories** in tech, AI, and business.

## Architecture

- `run_pipeline.py`: End-to-end CLI runner (`--dry-run` by default, `--upload` to publish).
- `shorts_bot/topics.py`: Pops unrepeated topics from `data/topic_queue.txt`, logs uploads to `data/history_log.json`, and auto-generates fresh non-repeating topics via Gemini when the queue empties.
- `shorts_bot/script_gen.py`: Generates a dramatic 4-beat documentary script in structured JSON (`google-genai` Interactions API with `generate_content` fallback).
- `shorts_bot/tts.py`: Beat-by-beat 24 kHz PCM WAV voiceover synthesis via direct Gemini TTS REST calls (`gemini-3.8-flash-tts` with `gemini-3.8-flash-lite-tts` fallback).
- `shorts_bot/images.py`: Generates 9:16 AI illustrations per beat via Gemini/Imagen (`gemini-3.1-flash-image` / `gemini-nano-banana-2.1` / `imagen-4.0-generate-001`) with resilient fallback (`Pollinations` -> `Wikimedia Commons` -> procedural card) and frames each card with a lower-third vignette.
- `shorts_bot/captions.py`: Builds all-caps bold word-pop ASS subtitles (`Impact`) synced to exact beat frame durations.
- `shorts_bot/video.py`: Renders `1080x1920` 30 fps MP4 via FFmpeg inside `run_dir` with relative `fontsdir=fonts` for Windows/Linux compatibility.
- `shorts_bot/youtube.py` & `auth_youtube.py`: YouTube Data API v3 (`youtube.upload`) OAuth setup and resumable uploader.
- `.github/workflows/shorts_schedule.yml`: Cloud runner triggered via `workflow_dispatch`.

---

## 1. Local Testing First

1. Create and activate a virtual environment, then install dependencies:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and add your `GEMINI_API_KEY`:
   ```powershell
   Copy-Item .env.example .env
   ```
3. Run a local dry-run (generates `runs/<timestamp>/short.mp4` without uploading):
   ```powershell
   python -u run_pipeline.py
   ```
   Or test a custom topic:
   ```powershell
   python -u run_pipeline.py --topic "How Sony Lost The Walkman Empire To Apple"
   ```

---

## 2. Google Cloud & YouTube OAuth Setup

1. Open **Google Cloud Console** and create/select a project.
2. Enable **YouTube Data API v3**.
3. Configure **Google Auth Platform -> Branding**:
   - Fill in App Name, support email, developer contact email, and optional homepage/privacy links.
   - Set **Audience** to **External**.
   - Add your YouTube channel Google account email under test users if needed, then **Publish App** from **Testing** to **In production** (critical so your OAuth refresh token does not expire after 7 days).
4. Under **Clients**, create an OAuth Client ID of type **Desktop app** and download the JSON to:
   `credentials/client_secret.json`
5. Run the local one-time OAuth script:
   ```powershell
   python auth_youtube.py
   ```
   Sign in with your YouTube channel account and approve upload permission. This saves `credentials/youtube_token.json` with a long-lived `refresh_token`.
6. Verify a live upload locally:
   ```powershell
   python -u run_pipeline.py --upload
   ```

---

## 3. Cloud Automation (GitHub Actions + cron-job.org)

1. Push this project to a **private** GitHub repository (`.gitignore` automatically excludes `.env` and `credentials/`).
2. In your GitHub repo **Settings -> Secrets and variables -> Actions**, add 3 repository secrets:
   - `GEMINI_API_KEY`: your Gemini API key
   - `YOUTUBE_CLIENT_SECRETS_JSON`: full contents of `credentials/client_secret.json`
   - `YOUTUBE_TOKEN_JSON`: full contents of `credentials/youtube_token.json`
3. Test manual cloud execution under **Actions -> Automated Tech Shorts Pipeline -> Run workflow**.
4. For reliable twice-daily scheduling (e.g. `30 5,17 * * *` UTC = 11:00 AM & 11:00 PM IST):
   - Create a GitHub **Fine-grained Personal Access Token** scoped to this repository with **Actions: Read and write** permission.
   - In **cron-job.org**, create a job hitting:
     - **URL**: `https://api.github.com/repos/<OWNER>/<REPO>/actions/workflows/shorts_schedule.yml/dispatches`
     - **Method**: `POST`
     - **Headers**:
       - `Authorization: Bearer <YOUR_GITHUB_PAT>`
       - `Accept: application/vnd.github+json`
       - `X-GitHub-Api-Version: 2022-11-28`
     - **Body**: `{"ref":"main"}`
