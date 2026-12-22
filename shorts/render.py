"""Draws the frames with Pillow and sends them to FFmpeg, which makes the MP4."""

import math
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .captions import Caption, build_captions

WIDTH, HEIGHT, FPS = 1080, 1920, 30
TEXT_WIDTH = 900
DRIFT = 120  # how far the background moves, in pixels
POP_FRAMES = 5  # length of the "pop" when a caption appears
ENDING = 0.7  # seconds to hold the last caption

# The first font found is used: Windows, then Linux, then macOS.
FONTS = ("seguibl.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf")

# The format is set explicitly, so FFmpeg does not guess it from the file content.
AUDIO_FORMATS = {".mp3": "mp3", ".wav": "wav", ".m4a": "mov", ".ogg": "ogg"}


class RenderError(Exception):
    pass


@dataclass(frozen=True)
class Theme:
    name: str
    top: str
    bottom: str
    glow: str
    accent: str


THEMES = {
    "sunset": Theme("Захід сонця", "#ff7a3d", "#7a1fa2", "#ffd54a", "#ffe14d"),
    "ocean": Theme("Океан", "#0bb5c9", "#0b2a6f", "#5ff2d0", "#7dffcf"),
    "forest": Theme("Ліс", "#3fae5a", "#0c3b2e", "#d3f26a", "#e6ff70"),
    "night": Theme("Ніч", "#2b2f55", "#07080f", "#6a5cff", "#ff8ad8"),
}


@lru_cache
def load_font(size: int) -> ImageFont.FreeTypeFont:
    for name in FONTS:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    raise RenderError("No suitable font found. On Linux install fonts-dejavu-core.")


def draw_background(theme: Theme) -> Image.Image:
    """A gradient with two soft glows, larger than the frame so that it can drift."""
    size = (WIDTH + 2 * DRIFT, HEIGHT + 2 * DRIFT)
    small = (size[0] // 8, size[1] // 8)  # blurring a small picture is much faster
    mask = Image.linear_gradient("L").resize(small)
    image = Image.composite(
        Image.new("RGB", small, theme.bottom), Image.new("RGB", small, theme.top), mask
    )
    glow = Image.new("L", small, 0)
    draw = ImageDraw.Draw(glow)
    w, h = small
    draw.ellipse((-w * 0.3, h * 0.05, w * 0.5, h * 0.4), fill=130)
    draw.ellipse((w * 0.55, h * 0.6, w * 1.3, h * 0.95), fill=90)
    image.paste(theme.glow, mask=glow.filter(ImageFilter.GaussianBlur(w / 6)))
    return image.resize(size, Image.Resampling.BICUBIC)


def wrap(words: list[str], font: ImageFont.FreeTypeFont) -> list[list[int]]:
    """Returns lines as lists of word numbers."""
    lines: list[list[int]] = [[]]
    for i in range(len(words)):
        line = " ".join(words[j] for j in [*lines[-1], i])
        if lines[-1] and font.getlength(line) > TEXT_WIDTH:
            lines.append([])
        lines[-1].append(i)
    return lines


def draw_caption(caption: Caption, active: int, theme: Theme) -> Image.Image:
    """Draws a caption with one highlighted word on a transparent picture."""
    words = [w.text.upper() for w in caption.words]
    size = 118
    while size > 30 and max(load_font(size).getlength(w) for w in words) > TEXT_WIDTH:
        size -= 4
    font = load_font(size)
    lines = wrap(words, font)
    line_height = round(size * 1.35)
    image = Image.new("RGBA", (WIDTH, line_height * len(lines) + 80))
    draw = ImageDraw.Draw(image)
    space = font.getlength(" ")
    for row, line in enumerate(lines):
        x = (WIDTH - font.getlength(" ".join(words[i] for i in line))) / 2
        y = 40 + row * line_height + line_height / 2
        for i in line:
            width = font.getlength(words[i])
            if i == active:
                box = (x - 18, y - size * 0.6, x + width + 18, y + size * 0.6)
                draw.rounded_rectangle(box, 24, fill=theme.accent)
                draw.text((x, y), words[i], font=font, fill="#14141c", anchor="lm")
            else:
                draw.text(
                    (x, y), words[i], font=font, fill="white", anchor="lm",
                    stroke_width=5, stroke_fill="#14141c",
                )  # fmt: skip
            x += width + space
    return image


class FramePainter:
    def __init__(self, captions: list[Caption], theme: Theme):
        self.captions = captions
        self.theme = theme
        self.duration = captions[-1].end + ENDING
        self.background = draw_background(theme)
        self.layer_key: tuple | None = None
        self.layer: Image.Image | None = None

    def caption_layer(self, time: float) -> Image.Image:
        number = max(i for i, c in enumerate(self.captions) if c.start <= time)
        caption = self.captions[number]
        active = max(i for i, w in enumerate(caption.words) if w.start <= time)
        step = min(int((time - caption.start) * FPS), POP_FRAMES)
        key = (number, active, step)
        if key != self.layer_key:  # most frames repeat the previous caption picture
            layer = draw_caption(caption, active, self.theme)
            if step < POP_FRAMES:
                scale = 0.75 + 0.25 * step / POP_FRAMES
                layer = layer.resize((round(layer.width * scale), round(layer.height * scale)))
            self.layer_key, self.layer = key, layer
        return self.layer

    def paint(self, time: float) -> Image.Image:
        left = round(DRIFT * (1 + math.sin(time * 0.7)))
        top = round(DRIFT * (1 + math.cos(time * 0.5)))
        frame = self.background.crop((left, top, left + WIDTH, top + HEIGHT))
        layer = self.caption_layer(time)
        frame.paste(layer, ((WIDTH - layer.width) // 2, (HEIGHT - layer.height) // 2), layer)
        ImageDraw.Draw(frame).rectangle(
            (0, HEIGHT - 14, WIDTH * time / self.duration, HEIGHT), fill=self.theme.accent
        )
        return frame


def render_video(
    text: str,
    theme: Theme,
    output: Path,
    audio: Path | None = None,
    on_progress: Callable[[float], None] = lambda share: None,
) -> None:
    captions = build_captions(text)
    if not captions:
        raise RenderError("У тексті немає жодного слова")
    painter = FramePainter(captions, theme)

    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error"]
    command += ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{WIDTH}x{HEIGHT}"]
    command += ["-r", str(FPS), "-i", "-"]
    if audio:
        command += ["-f", AUDIO_FORMATS[audio.suffix], "-i", str(audio)]
        # Short music is followed by silence, long music is cut with the video.
        command += ["-map", "0:v", "-map", "1:a:0", "-af", "apad", "-c:a", "aac"]
    command += ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
    command += ["-t", f"{painter.duration:.3f}", "-movflags", "+faststart", str(output)]

    total = round(painter.duration * FPS)
    log = output.with_suffix(".log")
    with log.open("wb") as errors:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=errors)
        try:
            for number in range(total):
                process.stdin.write(painter.paint(number / FPS).tobytes())
                on_progress((number + 1) / total)
            process.stdin.close()
        except OSError:
            pass  # FFmpeg has stopped early, its exit code is checked below
        except BaseException:
            process.kill()
            raise
        finally:
            code = process.wait()
    if code != 0:
        if audio:
            raise RenderError("Не вдалося зібрати відео. Перевірте звуковий файл")
        raise RenderError(f"FFmpeg error: {log.read_text(errors='replace')[-300:]}")
