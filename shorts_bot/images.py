"""9:16 visual generator: Gemini/Imagen AI art with smart Wikimedia Commons fallback."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote
import requests
from google import genai
from google.genai import types
from PIL import Image, ImageDraw, ImageEnhance

from shorts_bot.config import Settings
from shorts_bot.script_gen import ScriptBeat


TARGET_WIDTH = 1080
TARGET_HEIGHT = 1920

_NOISE_WORDS = {
    "dark",
    "glowing",
    "shadows",
    "shadow",
    "dramatic",
    "futuristic",
    "cinematic",
    "moody",
    "intense",
    "massive",
    "cyberpunk",
    "illustration",
    "vertical",
}


@dataclass(frozen=True)
class BeatImage:
    beat_number: int
    image_path: Path
    source_used: str


def _generate_via_gemini(settings: Settings, prompt: str) -> tuple[bytes, str]:
    """Generate a 9:16 illustration using Gemini or Imagen models."""
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is missing.")

    client = genai.Client(api_key=settings.gemini_api_key)
    styled_prompt = (
        f"{prompt}. Vertical 9:16 cinematic composition, dramatic documentary lighting, "
        "high-contrast shadows, rich atmosphere, ultra-detailed editorial illustration, "
        "strictly no text, no letters, no numbers, no watermarks."
    )

    errors: list[str] = []
    for model in settings.image_models:
        try:
            if model.startswith("imagen-"):
                result = client.models.generate_images(
                    model=model,
                    prompt=styled_prompt,
                    config=types.GenerateImagesConfig(
                        number_of_images=1,
                        aspect_ratio="9:16",
                        output_mime_type="image/png",
                    ),
                )
                for generated in result.generated_images or []:
                    if generated.image and generated.image.image_bytes:
                        return generated.image.image_bytes, model
                raise RuntimeError("Imagen returned no image bytes.")

            response = client.models.generate_content(
                model=model,
                contents=styled_prompt,
                config=types.GenerateContentConfig(
                    response_modalities=["IMAGE"],
                    image_config=types.ImageConfig(aspect_ratio="9:16"),
                ),
            )
            for part in response.parts or []:
                if getattr(part, "inline_data", None) and part.inline_data.data:
                    return part.inline_data.data, model
            raise RuntimeError("Gemini image response contained no inline image.")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{model}: {exc}")

    raise RuntimeError("All Gemini/Imagen models failed:\n" + "\n".join(errors))


def _fetch_via_pollinations(prompt: str, seed: int) -> tuple[bytes, str]:
    """Fallback free AI image generation via Pollinations.ai."""
    encoded = quote(
        f"{prompt}, vertical 9:16 cinematic documentary art, moody lighting, no text"
    )
    url = (
        f"https://image.pollinations.ai/prompt/{encoded}"
        f"?width={TARGET_WIDTH}&height={TARGET_HEIGHT}&nologo=true&seed={seed}"
    )
    resp = requests.get(url, timeout=60)
    resp.raise_for_status()
    if not resp.headers.get("content-type", "").startswith("image/"):
        raise RuntimeError("Pollinations response was not an image.")
    return resp.content, "pollinations"


def _build_wikimedia_queries(keywords: str, beat_number: int) -> list[str]:
    """Build progressive search queries from specific to broader concrete nouns."""
    words = [w.strip(",.") for w in keywords.split() if w.strip(",.")]
    clean = [w for w in words if w.lower() not in _NOISE_WORDS]

    candidates: list[str] = []
    if words:
        candidates.append(" ".join(words))
    if clean and clean != words:
        candidates.append(" ".join(clean))
    if len(clean) >= 2:
        candidates.append(" ".join(clean[:2]))
    for word in clean:
        if len(word) >= 4:
            candidates.append(word)

    # Curated tech/business documentary fallback queries if all specific words miss
    defaults = [
        "silicon valley office",
        "stock exchange trading floor",
        "server room data center",
        "modern glass skyscraper",
    ]
    candidates.append(defaults[(beat_number - 1) % len(defaults)])

    seen: set[str] = set()
    unique: list[str] = []
    for q in candidates:
        low = q.lower()
        if low and low not in seen:
            seen.add(low)
            unique.append(q)
    return unique


def _fetch_via_wikimedia(
    keywords: str, beat_number: int, used_urls: set[str]
) -> tuple[bytes, str]:
    """Fetch high-resolution public-domain / CC photography from Wikimedia Commons."""
    search_url = "https://commons.wikimedia.org/w/api.php"
    headers = {"User-Agent": "TechShortsBot/1.0 (https://github.com)"}

    for query in _build_wikimedia_queries(keywords, beat_number):
        params = {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrsearch": f"{query} filetype:bitmap",
            "gsrnamespace": 6,
            "gsrlimit": 10,
            "prop": "imageinfo",
            "iiprop": "url|mime|size",
            "iiurlwidth": 1400,
        }
        resp = requests.get(search_url, params=params, headers=headers, timeout=30)
        resp.raise_for_status()
        pages = (resp.json().get("query") or {}).get("pages") or {}
        for page in pages.values():
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            mime = str(info.get("mime", ""))
            width = int(info.get("width") or 0)
            height = int(info.get("height") or 0)
            img_url = info.get("thumburl") or info.get("url")
            if (
                img_url
                and img_url not in used_urls
                and mime in {"image/jpeg", "image/png", "image/webp"}
                and max(width, height) >= 600
            ):
                img_resp = requests.get(img_url, headers=headers, timeout=30)
                img_resp.raise_for_status()
                used_urls.add(img_url)
                return img_resp.content, f"wikimedia({query})"

    raise RuntimeError(f"No Wikimedia image found for '{keywords}'.")


def _render_procedural_card(beat_number: int) -> tuple[bytes, str]:
    """Offline emergency fallback: dark moody cinematic gradient card."""
    palettes = [
        ((14, 22, 38), (4, 8, 16)),
        ((32, 16, 24), (8, 5, 10)),
        ((12, 30, 32), (4, 10, 14)),
        ((28, 22, 14), (8, 6, 4)),
    ]
    top_rgb, bot_rgb = palettes[(beat_number - 1) % len(palettes)]
    img = Image.new("RGB", (TARGET_WIDTH, TARGET_HEIGHT))
    draw = ImageDraw.Draw(img)
    for y in range(TARGET_HEIGHT):
        t = y / (TARGET_HEIGHT - 1)
        r = int(top_rgb[0] * (1 - t) + bot_rgb[0] * t)
        g = int(top_rgb[1] * (1 - t) + bot_rgb[1] * t)
        b = int(top_rgb[2] * (1 - t) + bot_rgb[2] * t)
        draw.line([(0, y), (TARGET_WIDTH, y)], fill=(r, g, b))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue(), "procedural-fallback"


def _frame_card_9x16(raw_bytes: bytes, dest_path: Path) -> None:
    """Center-crop to 1080x1920, apply cinematic contrast & lower-third vignette."""
    with Image.open(io.BytesIO(raw_bytes)) as src:
        img = src.convert("RGB")

    src_ratio = img.width / img.height
    target_ratio = TARGET_WIDTH / TARGET_HEIGHT

    if src_ratio > target_ratio:
        new_height = TARGET_HEIGHT
        new_width = int(round(new_height * src_ratio))
    else:
        new_width = TARGET_WIDTH
        new_height = int(round(new_width / src_ratio))

    resized = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
    left = max(0, (new_width - TARGET_WIDTH) // 2)
    top = max(0, (new_height - TARGET_HEIGHT) // 2)
    cropped = resized.crop((left, top, left + TARGET_WIDTH, top + TARGET_HEIGHT))

    # Subtle documentary color grade (slightly richer contrast, slightly deeper mood)
    cropped = ImageEnhance.Contrast(cropped).enhance(1.12)
    cropped = ImageEnhance.Brightness(cropped).enhance(0.90)

    overlay = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    top_band = int(TARGET_HEIGHT * 0.22)
    for y in range(top_band):
        alpha = int(115 * (1.0 - y / top_band))
        draw.line([(0, y), (TARGET_WIDTH, y)], fill=(0, 0, 0, alpha))

    vignette_start = int(TARGET_HEIGHT * 0.50)
    span = TARGET_HEIGHT - vignette_start
    for y in range(vignette_start, TARGET_HEIGHT):
        progress = (y - vignette_start) / max(1, span - 1)
        alpha = int(215 * (progress ** 1.35))
        draw.line([(0, y), (TARGET_WIDTH, y)], fill=(4, 6, 12, alpha))

    framed = Image.alpha_composite(cropped.convert("RGBA"), overlay).convert("RGB")
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    framed.save(dest_path, format="PNG", optimize=True)


def generate_beat_images(
    settings: Settings, beats: list[ScriptBeat], images_dir: Path
) -> list[BeatImage]:
    """Generate and frame 9:16 PNG cards for every beat."""
    images_dir.mkdir(parents=True, exist_ok=True)
    results: list[BeatImage] = []
    used_urls: set[str] = set()
    gemini_disabled = settings.image_provider == "wikimedia"
    pollinations_disabled = not settings.image_fallback_pollinations

    for beat in beats:
        raw_bytes: bytes | None = None
        source_used = ""

        if not gemini_disabled:
            try:
                raw_bytes, source_used = _generate_via_gemini(
                    settings, beat.image_prompt
                )
            except Exception as exc:  # noqa: BLE001
                msg = str(exc)
                print(
                    f"[images] Gemini image generation failed for beat {beat.beat_number}: "
                    f"{msg.splitlines()[0]}"
                )
                if "limit: 0" in msg or "RESOURCE_EXHAUSTED" in msg:
                    # Free-tier quota is 0 for Gemini image models; skip remaining beats.
                    gemini_disabled = True

        if raw_bytes is None and settings.image_provider != "wikimedia" and not pollinations_disabled:
            try:
                raw_bytes, source_used = _fetch_via_pollinations(
                    beat.image_prompt, seed=1000 + beat.beat_number
                )
            except Exception as exc:  # noqa: BLE001
                print(f"[images] Pollinations failed for beat {beat.beat_number}: {exc}")
                pollinations_disabled = True

        if raw_bytes is None:
            try:
                raw_bytes, source_used = _fetch_via_wikimedia(
                    beat.visual_keywords, beat.beat_number, used_urls
                )
            except Exception as exc:  # noqa: BLE001
                print(f"[images] Wikimedia fallback failed for beat {beat.beat_number}: {exc}")
                raw_bytes, source_used = _render_procedural_card(beat.beat_number)

        dest_path = images_dir / f"beat_{beat.beat_number}.png"
        _frame_card_9x16(raw_bytes, dest_path)
        results.append(
            BeatImage(
                beat_number=beat.beat_number,
                image_path=dest_path,
                source_used=source_used,
            )
        )
    return results
