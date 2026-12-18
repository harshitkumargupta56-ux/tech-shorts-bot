"""Animated 2D/3D-shaded cute cartoon world & nursery music generator for kids rhymes."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path
from PIL import Image, ImageDraw

from shorts_bot.script_gen import ScriptBeat
from shorts_bot.stickman import _compute_rms_levels
from shorts_bot.tts import BeatAudio


KIDS_FPS = 12
RENDER_W = 540
RENDER_H = 960
MUSIC_SAMPLE_RATE = 24000


def generate_nursery_music_wav(dest_path: Path, duration_seconds: float) -> Path:
    """Synthesize a cheerful xylophone/marimba nursery rhyme melody + soft beat WAV."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    n_samples = max(1, int(round(duration_seconds * MUSIC_SAMPLE_RATE)))

    # Upbeat C-major pentatonic nursery rhyme melody at 120 BPM (0.25s eighth-note steps)
    melody_hz = [
        523.25, 659.25, 783.99, 659.25,  # C5 E5 G5 E5
        880.00, 783.99, 659.25, 523.25,  # A5 G5 E5 C5
        587.33, 659.25, 783.99, 587.33,  # D5 E5 G5 D5
        659.25, 587.33, 523.25, 523.25,  # E5 D5 C5 C5
    ]
    bass_hz = [
        130.81, 130.81, 196.00, 196.00,
        174.61, 174.61, 130.81, 130.81,
        146.83, 146.83, 196.00, 196.00,
        130.81, 196.00, 130.81, 130.81,
    ]
    step_dur = 0.25
    step_samples = int(MUSIC_SAMPLE_RATE * step_dur)

    samples = bytearray()
    for i in range(n_samples):
        t = i / float(MUSIC_SAMPLE_RATE)
        step_idx = (i // step_samples) % len(melody_hz)
        local_t = (i % step_samples) / float(MUSIC_SAMPLE_RATE)

        # Xylophone tone (fundamental + gentle 2nd harmonic with fast pluck decay)
        f_mel = melody_hz[step_idx]
        env_mel = math.exp(-local_t * 9.5) * min(1.0, local_t * 90.0)
        tone = (
            0.68 * math.sin(2.0 * math.pi * f_mel * t)
            + 0.22 * math.sin(4.0 * math.pi * f_mel * t)
        ) * env_mel

        # Warm soft bass pulse
        f_bass = bass_hz[step_idx]
        env_bass = math.exp(-local_t * 4.5) * min(1.0, local_t * 40.0)
        bass = 0.35 * math.sin(2.0 * math.pi * f_bass * t) * env_bass

        # Gentle rhythmic marimba kick/tap every 2 steps
        if step_idx % 2 == 0 and local_t < 0.06:
            kick = 0.18 * math.sin(2.0 * math.pi * (95.0 - local_t * 700.0) * local_t) * math.exp(-local_t * 35.0)
        else:
            kick = 0.0

        val = max(-0.95, min(0.95, (tone + bass + kick) * 0.48))
        samples.extend(struct.pack("<h", int(val * 32767)))

    with wave.open(str(dest_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(MUSIC_SAMPLE_RATE)
        wf.writeframes(bytes(samples))
    return dest_path


def _pick_character_theme(topic: str, beat: ScriptBeat) -> str:
    text = f"{topic} {beat.narration} {beat.caption_text} {beat.visual_keywords}".lower()
    if any(k in text for k in ("tamatar", "tomato", "sabzi", "टमाटर")):
        return "tomato"
    if any(k in text for k in ("haathi", "elephant", "हाथी")):
        return "elephant"
    if any(k in text for k in ("machli", "fish", "मछली")):
        return "fish"
    if any(k in text for k in ("mendhak", "frog", "मेंढक")):
        return "frog"
    if any(k in text for k in ("rail", "train", "रेल")):
        return "train"
    if any(k in text for k in ("chanda", "moon", "taare", "star", "lori", "चंदा")):
        return "moon"
    return "tomato" if "laal" in text else "sun_buddy"


def _draw_cloud(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float = 1.0) -> None:
    r = int(28 * scale)
    col = (255, 255, 255, 235)
    shadow = (225, 240, 255, 200)
    draw.ellipse((cx - r * 2, cy - r + 6, cx + r * 2, cy + r + 6), fill=shadow)
    draw.ellipse((cx - r * 2, cy - r, cx + r * 2, cy + r), fill=col)
    draw.ellipse((cx - int(r * 1.3), cy - int(r * 1.6), cx + int(r * 0.4), cy + int(r * 0.4)), fill=col)
    draw.ellipse((cx - int(r * 0.2), cy - int(r * 1.8), cx + int(r * 1.5), cy + int(r * 0.3)), fill=col)


def _draw_scenic_background(
    canvas: Image.Image, theme: str, frame_idx: int, beat_idx: int
) -> None:
    draw = ImageDraw.Draw(canvas, "RGBA")
    is_night = theme == "moon"

    # Vibrant gradient sky
    if is_night:
        top_c, bot_c = (24, 28, 86), (68, 56, 148)
    else:
        sky_sets = [
            ((82, 198, 255), (186, 238, 255)),
            ((96, 212, 255), (214, 248, 230)),
            ((112, 188, 255), (255, 232, 196)),
            ((88, 204, 248), (194, 244, 255)),
        ]
        top_c, bot_c = sky_sets[beat_idx % len(sky_sets)]

    for y in range(RENDER_H):
        t = y / float(RENDER_H - 1)
        r = int(top_c[0] * (1 - t) + bot_c[0] * t)
        g = int(top_c[1] * (1 - t) + bot_c[1] * t)
        b = int(top_c[2] * (1 - t) + bot_c[2] * t)
        draw.line([(0, y), (RENDER_W, y)], fill=(r, g, b, 255))

    if is_night:
        # Twinkling stars
        for s_i in range(14):
            sx = (s_i * 83 + 35) % (RENDER_W - 40) + 20
            sy = (s_i * 97 + 50) % 480 + 40
            sr = 3 + int(3 * abs(math.sin(frame_idx * 0.25 + s_i)))
            draw.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=(255, 244, 158, 240))
    else:
        # Cheerful rotating sun in top-left
        sun_x, sun_y = 95, 130
        for ray_i in range(10):
            ang = ray_i * (2 * math.pi / 10) + frame_idx * 0.05
            rx1 = sun_x + int(48 * math.cos(ang))
            ry1 = sun_y + int(48 * math.sin(ang))
            rx2 = sun_x + int(72 * math.cos(ang))
            ry2 = sun_y + int(72 * math.sin(ang))
            draw.line((rx1, ry1, rx2, ry2), fill=(255, 224, 92, 235), width=6)
        draw.ellipse((sun_x - 42, sun_y - 42, sun_x + 42, sun_y + 42), fill=(255, 214, 52, 255))
        draw.ellipse((sun_x - 32, sun_y - 32, sun_x + 22, sun_y + 22), fill=(255, 240, 128, 200))

        # Drifting fluffy clouds
        c1_x = ((frame_idx * 3 + 80) % (RENDER_W + 180)) - 90
        c2_x = ((frame_idx * 2 + 340) % (RENDER_W + 180)) - 90
        _draw_cloud(draw, c1_x, 195, scale=1.0)
        _draw_cloud(draw, c2_x, 280, scale=0.85)

    # Rolling lush meadow hills
    hill_back = (76, 178, 86, 255) if not is_night else (38, 92, 74, 255)
    hill_front = (102, 208, 94, 255) if not is_night else (52, 118, 88, 255)
    draw.ellipse((-120, 560, RENDER_W + 80, 920), fill=hill_back)
    draw.ellipse((-60, 610, RENDER_W + 180, 1080), fill=hill_front)
    draw.rectangle((0, 740, RENDER_W, RENDER_H), fill=hill_front)

    # Soft bottom pastel tint for legible captions
    for y in range(690, RENDER_H):
        p = (y - 690) / float(RENDER_H - 690)
        alpha = int(165 * (p ** 1.3))
        draw.line([(0, y), (RENDER_W, y)], fill=(18, 28, 66, alpha))

    # Swaying colorful little meadow flowers
    flower_cols = [(255, 102, 148, 255), (255, 214, 62, 255), (255, 146, 68, 255), (188, 122, 255, 255)]
    for fl_i in range(6):
        fx = 48 + fl_i * 88
        sway = int(5 * math.sin(frame_idx * 0.25 + fl_i))
        fy = 655 + (fl_i % 2) * 18
        draw.line((fx, fy + 26, fx + sway, fy), fill=(44, 138, 56, 255), width=4)
        fcol = flower_cols[fl_i % len(flower_cols)]
        draw.ellipse((fx + sway - 10, fy - 10, fx + sway + 10, fy + 10), fill=fcol)
        draw.ellipse((fx + sway - 4, fy - 4, fx + sway + 4, fy + 4), fill=(255, 245, 160, 255))


def _draw_face(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    scale: float,
    frame_idx: int,
    speech_level: float,
) -> None:
    """Draw expressive 3D-cartoon eyes (blinking + occasional cute wink), rosy cheeks & mouth."""
    eye_dx = int(44 * scale)
    eye_y = cy - int(16 * scale)
    eye_r = int(18 * scale)

    is_wink = (frame_idx % 40) in (34, 35, 36)
    is_blink = (frame_idx % 26) in (24, 25)

    # Rosy cheeks
    cheek_r = int(16 * scale)
    for sign in (-1, 1):
        ch_x = cx + sign * int(64 * scale)
        ch_y = cy + int(18 * scale)
        draw.ellipse(
            (ch_x - cheek_r, ch_y - int(cheek_r * 0.65), ch_x + cheek_r, ch_y + int(cheek_r * 0.65)),
            fill=(255, 130, 150, 175),
        )

    for idx_e, sign in enumerate((-1, 1)):
        ex = cx + sign * eye_dx
        if is_blink or (is_wink and idx_e == 1):
            draw.arc(
                (ex - eye_r, eye_y - eye_r // 2, ex + eye_r, eye_y + eye_r),
                start=190,
                end=350,
                fill=(38, 28, 32, 255),
                width=max(3, int(6 * scale)),
            )
        else:
            # Big glossy eye + sparkling white catchlight
            draw.ellipse((ex - eye_r, eye_y - eye_r, ex + eye_r, eye_y + eye_r), fill=(255, 255, 255, 255))
            ir = int(eye_r * 0.72)
            draw.ellipse((ex - ir, eye_y - ir, ex + ir, eye_y + ir), fill=(36, 28, 44, 255))
            sp1 = max(2, int(6 * scale))
            sp2 = max(1, int(3 * scale))
            draw.ellipse((ex - ir + 3, eye_y - ir + 3, ex - ir + 3 + sp1 * 2, eye_y - ir + 3 + sp1 * 2), fill=(255, 255, 255, 255))
            draw.ellipse((ex + 2, eye_y + 2, ex + 2 + sp2 * 2, eye_y + 2 + sp2 * 2), fill=(255, 255, 255, 220))

    # Singing / speaking happy mouth
    mouth_y = cy + int(32 * scale)
    mw = int(26 * scale)
    if speech_level > 0.35:
        mh = int(22 * scale)
        draw.ellipse((cx - mw, mouth_y - mh // 2, cx + mw, mouth_y + mh), fill=(178, 26, 48, 255), outline=(58, 18, 24, 255), width=3)
        draw.ellipse((cx - mw // 2, mouth_y + mh // 4, cx + mw // 2, mouth_y + mh - 2), fill=(255, 130, 148, 255))
    elif speech_level > 0.12:
        mh = int(13 * scale)
        draw.ellipse((cx - int(mw * 0.8), mouth_y - mh // 2, cx + int(mw * 0.8), mouth_y + mh), fill=(178, 26, 48, 255), outline=(58, 18, 24, 255), width=3)
    else:
        draw.arc((cx - mw, mouth_y - 10, cx + mw, mouth_y + int(16 * scale)), start=10, end=170, fill=(58, 18, 24, 255), width=max(3, int(6 * scale)))


def _draw_character_2x(
    theme: str, frame_idx: int, speech_level: float
) -> Image.Image:
    """Render a 2x-supersampled bouncing glossy 3D-shaded cartoon mascot."""
    sw, sh = 460 * 2, 480 * 2
    img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img, "RGBA")

    # Bouncy 120 BPM dance motion
    bounce = abs(math.sin(frame_idx * (math.pi / 6.0)))
    wave = math.sin(frame_idx * 0.55)
    cx = sw // 2
    cy = int(420 - bounce * 52)

    # Ground shadow shrinking when jumping
    sh_w = int(180 - bounce * 38)
    draw.ellipse((cx - sh_w, 690, cx + sh_w, 745), fill=(30, 72, 34, 110))

    # Cute legs & shoes
    for sign in (-1, 1):
        lx = cx + sign * 64
        kick = int(bounce * 18 * sign)
        draw.line((lx, cy + 120, lx + kick, 685 - int(bounce * 28)), fill=(62, 46, 48, 255), width=22)
        draw.ellipse((lx + kick - 28, 665 - int(bounce * 28), lx + kick + 28, 705 - int(bounce * 28)), fill=(255, 198, 52, 255), outline=(62, 46, 48, 255), width=6)

    # Waving arms
    for sign in (-1, 1):
        ax1 = cx + sign * 135
        ay1 = cy + 20
        ax2 = cx + sign * 225
        ay2 = cy - 45 + int(wave * 36 * sign)
        draw.line((ax1, ay1, ax2, ay2), fill=(62, 46, 48, 255), width=20)
        draw.ellipse((ax2 - 22, ay2 - 22, ax2 + 22, ay2 + 22), fill=(255, 224, 168, 255), outline=(62, 46, 48, 255), width=6)

    if theme == "tomato":
        # Glossy 3D red tomato body + green leafy stem cap
        r_x, r_y = 175, 158
        draw.ellipse((cx - r_x, cy - r_y, cx + r_x, cy + r_y), fill=(228, 34, 44, 255), outline=(140, 16, 24, 255), width=8)
        draw.ellipse((cx - r_x + 26, cy - r_y + 18, cx + r_x - 36, cy + r_y - 44), fill=(248, 62, 68, 235))
        draw.ellipse((cx - 105, cy - 120, cx - 35, cy - 68), fill=(255, 168, 168, 185))
        # Leafy crown & stem
        draw.polygon([(cx, cy - 150), (cx - 72, cy - 186), (cx - 26, cy - 130)], fill=(54, 178, 66, 255))
        draw.polygon([(cx, cy - 150), (cx + 72, cy - 186), (cx + 26, cy - 130)], fill=(54, 178, 66, 255))
        draw.polygon([(cx, cy - 150), (cx - 32, cy - 212), (cx + 22, cy - 196)], fill=(72, 206, 84, 255))
        draw.rounded_rectangle((cx - 10, cy - 218, cx + 10, cy - 150), radius=6, fill=(42, 138, 52, 255))
        _draw_face(draw, cx, cy + 12, 1.85, frame_idx, speech_level)

    elif theme == "elephant":
        # Cute chubby baby elephant with floppy ears & curved trunk
        for sign in (-1, 1):
            draw.ellipse((cx + sign * 115 - 92, cy - 110, cx + sign * 115 + 92, cy + 95), fill=(116, 178, 245, 255), outline=(68, 118, 186, 255), width=8)
            draw.ellipse((cx + sign * 118 - 54, cy - 68, cx + sign * 118 + 54, cy + 56), fill=(255, 176, 198, 235))
        draw.ellipse((cx - 165, cy - 155, cx + 165, cy + 155), fill=(142, 198, 255, 255), outline=(68, 118, 186, 255), width=8)
        draw.ellipse((cx - 95, cy - 125, cx - 25, cy - 75), fill=(212, 238, 255, 170))
        _draw_face(draw, cx, cy - 12, 1.75, frame_idx, speech_level)
        # Cute curved trunk
        draw.arc((cx - 18, cy + 15, cx + 88, cy + 135), start=270, end=110, fill=(116, 178, 245, 255), width=36)

    elif theme == "frog":
        # Bright smiling green frog
        draw.ellipse((cx - 170, cy - 135, cx + 170, cy + 145), fill=(86, 212, 94, 255), outline=(38, 134, 52, 255), width=8)
        draw.ellipse((cx - 115, cy + 20, cx + 115, cy + 135), fill=(218, 252, 172, 245))
        for sign in (-1, 1):
            draw.ellipse((cx + sign * 78 - 46, cy - 168, cx + sign * 78 + 46, cy - 82), fill=(86, 212, 94, 255), outline=(38, 134, 52, 255), width=6)
        _draw_face(draw, cx, cy - 36, 1.75, frame_idx, speech_level)

    elif theme == "moon":
        # Smiling golden crescent moon buddy
        draw.ellipse((cx - 160, cy - 160, cx + 160, cy + 160), fill=(255, 224, 92, 255), outline=(218, 162, 24, 255), width=8)
        draw.ellipse((cx - 95, cy - 125, cx - 25, cy - 75), fill=(255, 248, 178, 180))
        _draw_face(draw, cx, cy, 1.8, frame_idx, speech_level)

    else:
        # Cheerful bright mango/sun buddy (works great for any rhyme!)
        draw.ellipse((cx - 165, cy - 165, cx + 165, cy + 165), fill=(255, 196, 54, 255), outline=(204, 126, 16, 255), width=8)
        draw.ellipse((cx - 100, cy - 128, cx - 28, cy - 78), fill=(255, 238, 152, 190))
        _draw_face(draw, cx, cy, 1.8, frame_idx, speech_level)

    # Floating musical notes around character
    for note_i in range(3):
        nx = cx + (-230 if note_i == 0 else (210 if note_i == 1 else -140))
        ny = cy - 180 - int(35 * abs(math.sin(frame_idx * 0.3 + note_i)))
        ncol = [(255, 92, 148, 240), (52, 178, 255, 240), (255, 208, 48, 240)][note_i]
        draw.ellipse((nx - 14, ny + 18, nx + 10, ny + 40), fill=ncol)
        draw.line((nx + 8, ny + 26, nx + 8, ny - 22), fill=ncol, width=7)
        draw.line((nx + 8, ny - 22, nx + 34, ny - 12), fill=ncol, width=8)

    return img.resize((460, 480), Image.Resampling.LANCZOS)


def render_kids_cartoon_sequence(
    topic: str,
    beats: list[ScriptBeat],
    beat_audios: list[BeatAudio],
    beat_durations: list[float],
    frames_dir: Path,
) -> Path:
    """Render 12fps bright animated 540x960 cartoon scenes synced to voiceover."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    total_duration = sum(beat_durations)
    total_frames = max(1, round(total_duration * KIDS_FPS))

    beat_start_times: list[float] = []
    beat_end_times: list[float] = []
    acc = 0.0
    for d in beat_durations:
        beat_start_times.append(acc)
        acc += d
        beat_end_times.append(acc)

    beat_rms_maps: list[list[float]] = []
    for audio, dur in zip(beat_audios, beat_durations):
        n_beat_frames = max(1, round(dur * KIDS_FPS))
        beat_rms_maps.append(_compute_rms_levels(audio.wav_path, n_beat_frames))

    for global_idx in range(total_frames):
        t = global_idx / float(KIDS_FPS)
        beat_idx = len(beats) - 1
        for idx, end_t in enumerate(beat_end_times):
            if t < end_t or idx == len(beats) - 1:
                beat_idx = idx
                break

        beat = beats[beat_idx]
        beat_start = beat_start_times[beat_idx]
        local_frame = max(0, int((t - beat_start) * KIDS_FPS))
        rms_list = beat_rms_maps[beat_idx]
        speech_level = rms_list[min(len(rms_list) - 1, local_frame)]

        theme = _pick_character_theme(topic, beat)
        canvas = Image.new("RGBA", (RENDER_W, RENDER_H), (0, 0, 0, 255))
        _draw_scenic_background(canvas, theme, global_idx, beat_idx)
        char_sprite = _draw_character_2x(theme, global_idx, speech_level)
        canvas.alpha_composite(char_sprite, dest=((RENDER_W - 460) // 2, 235))

        canvas.convert("RGB").save(frames_dir / f"frame_{global_idx:04d}.png", format="PNG")

    return frames_dir
