"""Pro studio stick-character explainer & animated tech telemetry card overlay."""

from __future__ import annotations

import math
import struct
import textwrap
import wave
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

from shorts_bot.config import Settings
from shorts_bot.script_gen import ScriptBeat
from shorts_bot.tts import BeatAudio


STICKMAN_FPS = 12
OVERLAY_WIDTH = 960
OVERLAY_HEIGHT = 380


def _load_font(
    candidates: list[Path], size: int
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in candidates:
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _compute_rms_levels(wav_path: Path, frame_count: int) -> list[float]:
    """Compute normalized [0..1] RMS speech energy per frame using stdlib only."""
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())

    total_samples = len(raw) // 2
    if total_samples == 0 or frame_count <= 0:
        return [0.0] * max(1, frame_count)

    samples_per_frame = max(1, total_samples // frame_count)
    levels: list[float] = []
    for idx in range(frame_count):
        start = idx * samples_per_frame * 2
        end = min(len(raw), start + samples_per_frame * 2)
        chunk = raw[start:end]
        if len(chunk) < 2:
            levels.append(0.0)
            continue
        vals = [
            s[0]
            for s in struct.iter_unpack(
                "<h", chunk[: len(chunk) - (len(chunk) % 2)]
            )
        ][::4]
        if not vals:
            levels.append(0.0)
            continue
        rms = math.sqrt(sum(v * v for v in vals) / len(vals))
        levels.append(min(1.0, rms / 5200.0))
    return levels


def _ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def _draw_mini_chart(
    draw: ImageDraw.ImageDraw,
    beat_idx: int,
    local_frame: int,
    x0: int,
    y0: int,
) -> None:
    """Draw a sleek animated data widget inside the bottom-right of the Telemetry Card."""
    cyan = (56, 216, 255, 240)
    gold = (255, 208, 64, 240)
    dim = (40, 62, 98, 180)
    pulse = 0.5 + 0.5 * math.sin(local_frame * 0.35)

    mode = beat_idx % 4
    if mode == 0:
        # Animated circular speed/threat gauge
        box = (x0 + 18, y0 - 8, x0 + 102, y0 + 76)
        draw.arc(box, start=140, end=400, fill=dim, width=9)
        sweep = 140 + int(220 * (0.55 + 0.40 * _ease_out_cubic(local_frame / 10.0)))
        draw.arc(box, start=140, end=sweep, fill=cyan, width=9)
        draw.ellipse((x0 + 53, y0 + 27, x0 + 67, y0 + 41), fill=gold)
    elif mode == 1:
        # Rising comparison bar chart
        heights = [22, 36, 52, 72]
        for i, target_h in enumerate(heights):
            h = int(target_h * _ease_out_cubic((local_frame + 2) / 10.0))
            if i == 3:
                h = int(h * (0.90 + 0.10 * pulse))
            bx = x0 + 10 + i * 24
            by = y0 + 74 - h
            col = gold if i == 3 else cyan
            draw.rounded_rectangle((bx, by, bx + 16, y0 + 74), radius=4, fill=col)
    elif mode == 2:
        # Live digital signal waveform
        pts: list[tuple[int, int]] = []
        for step in range(18):
            px = x0 + 6 + step * 6
            amp = 18 * math.sin(step * 0.7 + local_frame * 0.55)
            py = y0 + 36 + int(amp)
            pts.append((px, py))
        draw.line(pts, fill=cyan, width=4, joint="curve")
    else:
        # Shield / status meter bars
        for row in range(3):
            y_bar = y0 + 8 + row * 24
            draw.rounded_rectangle((x0 + 8, y_bar, x0 + 108, y_bar + 12), radius=5, fill=dim)
            fill_w = int((65 + row * 16) * _ease_out_cubic((local_frame + 1) / 9.0))
            col = gold if row == 2 else cyan
            draw.rounded_rectangle((x0 + 8, y_bar, x0 + 8 + fill_w, y_bar + 12), radius=5, fill=col)


def _draw_telemetry_card(
    canvas: Image.Image,
    beat: ScriptBeat,
    beat_idx: int,
    local_frame: int,
    overall_progress: float,
    headline_font: ImageFont.ImageFont,
    detail_font: ImageFont.ImageFont,
    label_font: ImageFont.ImageFont,
) -> None:
    """Draw a polished Vox-style dark-glass Tech Telemetry Card with slide-in animation."""
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Smooth horizontal slide-in over the first 5 frames of each beat
    slide_t = _ease_out_cubic(local_frame / 5.0)
    offset_x = int(round((1.0 - slide_t) * -48))
    alpha_scale = 0.35 + 0.65 * slide_t

    x1, y1, x2, y2 = 10 + offset_x, 42, 608 + offset_x, 332

    # Soft outer drop shadow
    draw.rounded_rectangle(
        (x1 + 6, y1 + 8, x2 + 6, y2 + 8),
        radius=22,
        fill=(0, 0, 0, int(125 * alpha_scale)),
    )
    # Glass card body + thin metallic border
    draw.rounded_rectangle(
        (x1, y1, x2, y2),
        radius=22,
        fill=(11, 17, 34, int(230 * alpha_scale)),
        outline=(68, 214, 255, int(205 * alpha_scale)),
        width=2,
    )
    # Crisp vertical accent bar
    draw.rounded_rectangle(
        (x1, y1, x1 + 12, y2),
        radius=8,
        fill=(56, 216, 255, int(250 * alpha_scale)),
    )

    # Pill badge at top left
    pill_box = (x1 + 28, y1 + 18, x1 + 218, y1 + 48)
    draw.rounded_rectangle(pill_box, radius=12, fill=(24, 54, 92, 235), outline=(56, 216, 255, 160), width=1)
    draw.text(
        (x1 + 40, y1 + 22),
        f"TECH FACT  0{beat.beat_number} / 04",
        font=label_font,
        fill=(130, 236, 255, 255),
    )

    # Top progress bar showing total video completion
    p_x1, p_y1, p_x2, p_y2 = x1 + 240, y1 + 29, x2 - 24, y1 + 37
    draw.rounded_rectangle((p_x1, p_y1, p_x2, p_y2), radius=4, fill=(32, 46, 74, 220))
    fill_px = p_x1 + max(8, int((p_x2 - p_x1) * min(1.0, overall_progress)))
    draw.rounded_rectangle((p_x1, p_y1, fill_px, p_y2), radius=4, fill=(255, 208, 64, 245))

    # Bold headline metric
    headline = (getattr(beat, "data_callout", "") or "TECH INSIGHT").upper()[:25]
    draw.text((x1 + 28, y1 + 66), headline, font=headline_font, fill=(255, 255, 255, 255))

    # Subtle divider
    draw.line((x1 + 28, y1 + 132, x2 - 24, y1 + 132), fill=(56, 216, 255, 85), width=2)

    # Left detail text + right mini animated chart
    detail = getattr(beat, "data_detail", "") or beat.visual_keywords
    wrapped = textwrap.wrap(detail, width=25)[:3]
    y_cursor = y1 + 148
    for line in wrapped:
        draw.text((x1 + 28, y_cursor), line, font=detail_font, fill=(216, 232, 255, 248))
        y_cursor += 34

    _draw_mini_chart(draw, beat_idx, local_frame, x2 - 142, y1 + 150)


def _draw_presenter_supersampled(
    beat_number: int,
    global_frame: int,
    local_frame: int,
    speech_level: float,
) -> Image.Image:
    """Draw a 2x-supersampled minimalist studio stick presenter with smooth gestures."""
    sw, sh = 340 * 2, 380 * 2
    img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img, "RGBA")

    enter = _ease_out_cubic(local_frame / 5.0)
    bob_y = int(round(math.sin(global_frame * 0.48) * 6 + (1.0 - enter) * 18))
    cx = int(sw * 0.56)
    head_y = 148 + bob_y
    head_r = 62

    shadow_col = (6, 10, 22, 175)
    body_col = (248, 251, 255, 255)
    suit_col = (24, 40, 76, 255)
    accent_cyan = (56, 216, 255, 255)
    accent_gold = (255, 208, 64, 255)

    # Subtle glowing floor disc under presenter
    draw.ellipse((cx - 118, 640, cx + 118, 692), fill=(12, 24, 48, 170), outline=(56, 216, 255, 130), width=4)

    neck_y = head_y + head_r
    hip_y = neck_y + 182
    shoulder_y = neck_y + 26

    pose = (beat_number - 1) % 4
    wave = math.sin(global_frame * 0.45)

    if pose == 0:
        # Crisp presenter pointing left toward the card with slight lean
        l_elbow = (cx - 92, shoulder_y + 18)
        l_hand = (cx - 190, shoulder_y - 24 - int(10 * wave))
        r_elbow = (cx + 82, shoulder_y + 38)
        r_hand = (cx + 112, shoulder_y - 20 + int(10 * wave))
        brow_tilt = 10  # Curious / high-energy hook
    elif pose == 1:
        # Pointer-stick explanation pose
        l_elbow = (cx - 84, shoulder_y + 38)
        l_hand = (cx - 178, shoulder_y - 2 + int(8 * wave))
        r_elbow = (cx + 76, shoulder_y + 62)
        r_hand = (cx + 56, hip_y - 12)
        brow_tilt = 4
    elif pose == 2:
        # Mind-blown / dramatic emphasis pose
        l_elbow = (cx - 102, shoulder_y - 10)
        l_hand = (cx - 74, head_y - 18 + int(6 * wave))
        r_elbow = (cx + 102, shoulder_y - 10)
        r_hand = (cx + 74, head_y - 18 - int(6 * wave))
        brow_tilt = 12
    else:
        # Confident closing pose pointing at takeaway card
        l_elbow = (cx - 92, shoulder_y + 28)
        l_hand = (cx - 188, shoulder_y - 14 + int(8 * wave))
        r_elbow = (cx + 84, shoulder_y + 36)
        r_hand = (cx + 118, shoulder_y - 24 - int(8 * wave))
        brow_tilt = -4  # Confident determination

    l_knee = (cx - 46, hip_y + 92)
    l_foot = (cx - 68, 666)
    r_knee = (cx + 46, hip_y + 92)
    r_foot = (cx + 68, 666)

    def stroke_limb(p1: tuple[int, int], p2: tuple[int, int], width: int = 16) -> None:
        draw.line((p1, p2), fill=shadow_col, width=width + 12, joint="curve")
        draw.line((p1, p2), fill=body_col, width=width, joint="curve")
        r = width // 2
        for px, py in (p1, p2):
            draw.ellipse((px - r, py - r, px + r, py + r), fill=body_col)

    # Legs
    stroke_limb((cx - 16, hip_y), l_knee, width=16)
    stroke_limb(l_knee, l_foot, width=16)
    stroke_limb((cx + 16, hip_y), r_knee, width=16)
    stroke_limb(r_knee, r_foot, width=16)

    # Minimalist stylized blazer/torso silhouette over stick skeleton (looks super pro!)
    torso_poly = [
        (cx - 44, shoulder_y - 12),
        (cx + 44, shoulder_y - 12),
        (cx + 34, hip_y + 8),
        (cx - 34, hip_y + 8),
    ]
    draw.polygon(torso_poly, fill=suit_col, outline=body_col, width=8)
    # Crisp cyan tie & collar V
    draw.polygon(
        [(cx - 18, shoulder_y - 12), (cx + 18, shoulder_y - 12), (cx, shoulder_y + 38)],
        fill=body_col,
    )
    draw.polygon(
        [(cx, shoulder_y + 10), (cx - 12, shoulder_y + 86), (cx, shoulder_y + 114), (cx + 12, shoulder_y + 86)],
        fill=accent_cyan,
    )

    # Arms
    stroke_limb((cx - 40, shoulder_y), l_elbow, width=14)
    stroke_limb(l_elbow, l_hand, width=14)
    stroke_limb((cx + 40, shoulder_y), r_elbow, width=14)
    stroke_limb(r_elbow, r_hand, width=14)

    # Sleek laser pointer wand pointing at card
    if pose in (0, 1, 3):
        tip = (l_hand[0] - 102, l_hand[1] - 24)
        draw.line((l_hand, tip), fill=shadow_col, width=12)
        draw.line((l_hand, tip), fill=accent_gold, width=7)
        draw.ellipse((tip[0] - 11, tip[1] - 11, tip[0] + 11, tip[1] + 11), fill=accent_cyan)

    # Head with subtle outline shadow
    draw.ellipse(
        (cx - head_r - 6, head_y - head_r - 6, cx + head_r + 6, head_y + head_r + 6),
        fill=shadow_col,
    )
    draw.ellipse(
        (cx - head_r, head_y - head_r, cx + head_r, head_y + head_r),
        fill=(16, 26, 48, 255),
        outline=body_col,
        width=12,
    )

    # Expressive eyebrows + blinking eyes + smart glasses
    is_blinking = (global_frame % 32) in (30, 31)
    eye_y = head_y - 10
    for idx_e, eye_x in enumerate((cx - 24, cx + 18)):
        tilt = brow_tilt if idx_e == 0 else -brow_tilt
        draw.line(
            (eye_x - 14, eye_y - 24 - tilt // 2, eye_x + 14, eye_y - 24 + tilt // 2),
            fill=body_col,
            width=5,
        )
        if is_blinking:
            draw.line((eye_x - 9, eye_y, eye_x + 9, eye_y), fill=body_col, width=5)
        else:
            draw.ellipse((eye_x - 7, eye_y - 9, eye_x + 7, eye_y + 9), fill=body_col)
            draw.ellipse((eye_x - 3, eye_y - 4, eye_x + 2, eye_y + 3), fill=accent_cyan)

    draw.rounded_rectangle((cx - 40, eye_y - 16, cx - 6, eye_y + 16), radius=7, outline=accent_cyan, width=4)
    draw.rounded_rectangle((cx + 2, eye_y - 16, cx + 36, eye_y + 16), radius=7, outline=accent_cyan, width=4)
    draw.line((cx - 6, eye_y, cx + 2, eye_y), fill=accent_cyan, width=4)

    # Audio-reactive mouth
    mouth_y = head_y + 26
    if speech_level > 0.42:
        draw.ellipse((cx - 17, mouth_y - 13, cx + 13, mouth_y + 14), fill=(255, 105, 118, 255), outline=body_col, width=5)
    elif speech_level > 0.14:
        draw.ellipse((cx - 13, mouth_y - 7, cx + 11, mouth_y + 8), fill=(255, 105, 118, 255), outline=body_col, width=4)
    else:
        draw.arc((cx - 16, mouth_y - 8, cx + 14, mouth_y + 10), start=12, end=168, fill=body_col, width=5)

    return img.resize((340, 380), Image.Resampling.LANCZOS)


def render_stickman_sequence(
    settings: Settings,
    beats: list[ScriptBeat],
    beat_audios: list[BeatAudio],
    beat_durations: list[float],
    stickman_dir: Path,
) -> Path:
    """Render 12fps RGBA overlay frames combining the Telemetry Card + Studio Stick Presenter."""
    stickman_dir.mkdir(parents=True, exist_ok=True)

    bold_candidates = [
        settings.fonts_dir / "impact.ttf",
        Path("C:/Windows/Fonts/impact.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    sans_candidates = [
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("C:/Windows/Fonts/NirmalaB.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        settings.fonts_dir / "impact.ttf",
    ]
    headline_font = _load_font(bold_candidates, size=48)
    detail_font = _load_font(sans_candidates, size=26)
    label_font = _load_font(sans_candidates, size=18)

    total_duration = sum(beat_durations)
    total_overlay_frames = max(1, round(total_duration * STICKMAN_FPS))

    beat_start_times: list[float] = []
    beat_end_times: list[float] = []
    acc = 0.0
    for d in beat_durations:
        beat_start_times.append(acc)
        acc += d
        beat_end_times.append(acc)

    beat_rms_maps: list[list[float]] = []
    for audio, dur in zip(beat_audios, beat_durations):
        n_beat_frames = max(1, round(dur * STICKMAN_FPS))
        beat_rms_maps.append(_compute_rms_levels(audio.wav_path, n_beat_frames))

    for global_idx in range(total_overlay_frames):
        t = global_idx / float(STICKMAN_FPS)
        beat_idx = len(beats) - 1
        for idx, end_t in enumerate(beat_end_times):
            if t < end_t or idx == len(beats) - 1:
                beat_idx = idx
                break

        beat = beats[beat_idx]
        beat_start = beat_start_times[beat_idx]
        local_frame = max(0, int((t - beat_start) * STICKMAN_FPS))
        rms_list = beat_rms_maps[beat_idx]
        speech_level = rms_list[min(len(rms_list) - 1, local_frame)]
        overall_progress = t / max(0.01, total_duration)

        canvas = Image.new("RGBA", (OVERLAY_WIDTH, OVERLAY_HEIGHT), (0, 0, 0, 0))
        _draw_telemetry_card(
            canvas,
            beat,
            beat_idx,
            local_frame,
            overall_progress,
            headline_font,
            detail_font,
            label_font,
        )
        presenter_sprite = _draw_presenter_supersampled(
            beat.beat_number, global_idx, local_frame, speech_level
        )
        canvas.alpha_composite(presenter_sprite, dest=(615, 0))

        frame_path = stickman_dir / f"frame_{global_idx:04d}.png"
        canvas.save(frame_path, format="PNG")

    return stickman_dir
