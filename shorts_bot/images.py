"""9:16 channel-styled visual generator with Gemini/Imagen and Wikimedia Commons fallback."""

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
    "cute",
    "bright",
    "sunny",
    "cheerful",
    "colorful",
}

STYLE_PRESETS: dict[str, dict] = {
    "tech_noir": {
        "contrast": 1.12,
        "brightness": 0.90,
        "color": 1.05,
        "top_alpha": 115,
        "vignette_start": 0.50,
        "vignette_alpha": 215,
        "vignette_rgb": (4, 6, 12),
        "palettes": [
            ((14, 22, 38), (4, 8, 16)),
            ((32, 16, 24), (8, 5, 10)),
            ((12, 30, 32), (4, 10, 14)),
            ((28, 22, 14), (8, 6, 4)),
        ],
    },
    "bright_kids": {
        "contrast": 1.05,
        "brightness": 1.04,
        "color": 1.18,
        "top_alpha": 0,
        "vignette_start": 0.62,
        "vignette_alpha": 155,
        "vignette_rgb": (12, 18, 42),
        "palettes": [
            ((72, 188, 255), (36, 114, 214)),
            ((255, 168, 88), (235, 95, 120)),
            ((106, 224, 168), (42, 158, 134)),
            ((186, 134, 255), (98, 72, 198)),
        ],
    },
    "epic_mythology": {
        "contrast": 1.14,
        "brightness": 0.95,
        "color": 1.16,
        "top_alpha": 95,
        "vignette_start": 0.52,
        "vignette_alpha": 205,
        "vignette_rgb": (18, 10, 4),
        "palettes": [
            ((74, 38, 14), (16, 8, 4)),
            ((58, 28, 48), (14, 6, 16)),
            ((42, 34, 18), (10, 8, 4)),
            ((64, 22, 18), (14, 4, 6)),
        ],
    },
    "anime_cinematic": {
        "contrast": 1.18,
        "brightness": 0.92,
        "color": 1.22,
        "top_alpha": 105,
        "vignette_start": 0.52,
        "vignette_alpha": 210,
        "vignette_rgb": (8, 4, 18),
        "palettes": [
            ((34, 14, 58), (8, 4, 18)),
            ((56, 12, 28), (12, 4, 12)),
            ((14, 36, 62), (4, 10, 22)),
            ((48, 20, 44), (10, 4, 14)),
        ],
    },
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
    styled_prompt = f"{prompt}. {settings.channel.image_style_suffix}"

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


def _fetch_via_pollinations(settings: Settings, prompt: str, seed: int) -> tuple[bytes, str]:
    """Fallback free AI image generation via Pollinations.ai."""
    encoded = quote(f"{prompt}, {settings.channel.image_style_suffix}")
    url = (
        f"https://image.pollinations.ai/prompt/{encoded}"
        f"?width={TARGET_WIDTH}&height={TARGET_HEIGHT}&nologo=true&seed={seed}"
    )
    resp = requests.get(url, timeout=60)
    resp.raise_for_status()
    if not resp.headers.get("content-type", "").startswith("image/"):
        raise RuntimeError("Pollinations response was not an image.")
    return resp.content, "pollinations"


def _build_wikimedia_queries(
    keywords: str, beat_number: int, defaults: list[str]
) -> list[str]:
    """Build progressive search queries from specific to channel-themed defaults."""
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

    if defaults:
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
    keywords: str, beat_number: int, defaults: list[str], used_urls: set[str]
) -> tuple[bytes, str]:
    """Fetch high-resolution public-domain / CC imagery from Wikimedia Commons."""
    search_url = "https://commons.wikimedia.org/w/api.php"
    headers = {"User-Agent": "MultiChannelShortsBot/1.0 (https://github.com)"}

    for query in _build_wikimedia_queries(keywords, beat_number, defaults):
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


def _render_procedural_card(beat_number: int, visual_style: str = "tech_noir") -> tuple[bytes, str]:
    """Offline emergency fallback gradient card styled per channel preset."""
    preset = STYLE_PRESETS.get(visual_style, STYLE_PRESETS["tech_noir"])
    palettes = preset["palettes"]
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


def _frame_card_9x16(
    raw_bytes: bytes, dest_path: Path, visual_style: str = "tech_noir"
) -> None:
    """Center-crop to 1080x1920 and apply channel-specific color grading & vignette."""
    preset = STYLE_PRESETS.get(visual_style, STYLE_PRESETS["tech_noir"])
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

    cropped = ImageEnhance.Color(cropped).enhance(preset["color"])
    cropped = ImageEnhance.Contrast(cropped).enhance(preset["contrast"])
    cropped = ImageEnhance.Brightness(cropped).enhance(preset["brightness"])

    overlay = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    top_alpha = int(preset["top_alpha"])
    if top_alpha > 0:
        top_band = int(TARGET_HEIGHT * 0.22)
        for y in range(top_band):
            alpha = int(top_alpha * (1.0 - y / top_band))
            draw.line([(0, y), (TARGET_WIDTH, y)], fill=(0, 0, 0, alpha))

    vignette_start = int(TARGET_HEIGHT * preset["vignette_start"])
    span = TARGET_HEIGHT - vignette_start
    vr, vg, vb = preset["vignette_rgb"]
    max_va = int(preset["vignette_alpha"])
    for y in range(vignette_start, TARGET_HEIGHT):
        progress = (y - vignette_start) / max(1, span - 1)
        alpha = int(max_va * (progress ** 1.35))
        draw.line([(0, y), (TARGET_WIDTH, y)], fill=(vr, vg, vb, alpha))

    if visual_style == "anime_cinematic":
        # Meme-edit VHS framing: centered anime window with top/bottom black bars & subtle scanlines
        draw.rectangle((0, 0, TARGET_WIDTH, 310), fill=(6, 6, 10, 245))
        draw.rectangle((0, 1570, TARGET_WIDTH, TARGET_HEIGHT), fill=(6, 6, 10, 245))
        for y in range(310, 1570, 5):
            draw.line([(0, y), (TARGET_WIDTH, y)], fill=(255, 255, 255, 14))
        draw.line((0, 310, TARGET_WIDTH, 310), fill=(255, 72, 136, 140), width=3)
        draw.line((0, 1570, TARGET_WIDTH, 1570), fill=(86, 210, 255, 140), width=3)

    if visual_style == "epic_mythology":
        # Warm golden sunbeam / divine glow radiating from upper-right corner
        glow_band = int(TARGET_HEIGHT * 0.48)
        for y in range(glow_band):
            alpha = int(68 * (1.0 - y / glow_band) ** 1.5)
            draw.line([(0, y), (TARGET_WIDTH, y)], fill=(255, 204, 96, alpha))
        for ray_i in range(4):
            x_top = 560 + ray_i * 145
            draw.polygon(
                [(x_top, 0), (x_top + 90, 0), (x_top - 420, int(TARGET_HEIGHT * 0.68)), (x_top - 520, int(TARGET_HEIGHT * 0.68))],
                fill=(255, 224, 140, 22),
            )

    framed = Image.alpha_composite(cropped.convert("RGBA"), overlay).convert("RGB")
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    framed.save(dest_path, format="PNG", optimize=True)


def _derive_anime_crop(
    base_bytes: bytes, beat_number: int
) -> tuple[bytes, str]:
    """Create dramatic close-up / angle crop variations from a base AI anime frame."""
    with Image.open(io.BytesIO(base_bytes)) as src:
        img = src.convert("RGB")

    w, h = img.size
    # Distinct focal crops across beats so each beat feels like a fresh camera cut
    crops = [
        (0.0, 0.0, 1.0, 1.0),
        (0.14, 0.06, 0.94, 0.78),   # Upper-right close-up
        (0.04, 0.14, 0.84, 0.88),   # Lower-left reaction cut
        (0.18, 0.12, 0.82, 0.74),   # Tight dramatic close-up
    ]
    x0f, y0f, x1f, y1f = crops[(beat_number - 1) % len(crops)]
    cropped = img.crop((int(w * x0f), int(h * y0f), int(w * x1f), int(h * y1f)))
    if beat_number == 3:
        cropped = ImageEnhance.Color(cropped).enhance(1.25)
    elif beat_number == 4:
        cropped = ImageEnhance.Contrast(cropped).enhance(1.15)
    buf = io.BytesIO()
    cropped.save(buf, format="PNG")
    return buf.getvalue(), f"anime-cut-b{beat_number}"


def generate_beat_images(
    settings: Settings, beats: list[ScriptBeat], images_dir: Path
) -> list[BeatImage]:
    """Generate and frame 9:16 PNG cards for every beat."""
    images_dir.mkdir(parents=True, exist_ok=True)
    results: list[BeatImage] = []
    used_urls: set[str] = set()
    gemini_disabled = settings.image_provider == "wikimedia"
    pollinations_disabled = not settings.image_fallback_pollinations
    defaults = settings.channel.default_wikimedia_queries
    base_anime_bytes: bytes | None = None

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
                    gemini_disabled = True

        if raw_bytes is None and settings.image_provider != "wikimedia" and not pollinations_disabled:
            try:
                raw_bytes, source_used = _fetch_via_pollinations(
                    settings, beat.image_prompt, seed=1000 + beat.beat_number
                )
            except Exception as exc:  # noqa: BLE001
                print(f"[images] Pollinations failed for beat {beat.beat_number}: {exc}")
                pollinations_disabled = True

        if raw_bytes is not None and settings.visual_style == "anime_cinematic" and base_anime_bytes is None:
            base_anime_bytes = raw_bytes

        if raw_bytes is None and settings.visual_style == "anime_cinematic" and base_anime_bytes is not None:
            raw_bytes, source_used = _derive_anime_crop(base_anime_bytes, beat.beat_number)

        if raw_bytes is None:
            try:
                raw_bytes, source_used = _fetch_via_wikimedia(
                    beat.visual_keywords, beat.beat_number, defaults, used_urls
                )
            except Exception as exc:  # noqa: BLE001
                print(f"[images] Wikimedia fallback failed for beat {beat.beat_number}: {exc}")
                raw_bytes, source_used = _render_procedural_card(
                    beat.beat_number, settings.visual_style
                )

        dest_path = images_dir / f"beat_{beat.beat_number}.png"
        _frame_card_9x16(raw_bytes, dest_path, settings.visual_style)
        results.append(
            BeatImage(
                beat_number=beat.beat_number,
                image_path=dest_path,
                source_used=source_used,
            )
        )
    return results
