"""Photographic calibration targets for offline practice with controlled defocus."""
from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path
from tempfile import mkdtemp

from PIL import Image, ImageDraw, ImageFilter

from .project import Project, import_frames


PALETTES = {
    "Etched glass": ("#18232b", "#3f545a", ("#f6c98c", "#92e0cf", "#bcc4f9")),
    "Printed chart": ("#e6e5d5", "#d0d3b8", ("#5e382b", "#274e55", "#514476")),
    "High contrast": ("#27282f", "#373844", ("#fbefd7", "#daffe8", "#eadcf0")),
}
PATTERNS = ("Fine ruling", "Concentric rings", "Mixed detail")
FRAME_SIZE = (540, 380)
PAD = 24
ANCHOR = (17, 14, 76, 68)
PATCH = (13, 11, 81, 72)


@dataclass(frozen=True)
class RunSettings:
    pattern: str
    palette: str
    blur: float
    drift: int
    exposure: int

    def __post_init__(self):
        if self.pattern not in PATTERNS or self.palette not in PALETTES:
            raise ValueError("Choose a supported chart pattern and palette.")
        if type(self.blur) not in (int, float) or not .5 <= self.blur <= 7:
            raise ValueError("Blur strength must be between .5 and 7 pixels.")
        if type(self.drift) is not int or not 0 <= self.drift <= 12:
            raise ValueError("Choose an integer drift from 0 to 12 pixels.")
        if type(self.exposure) is not int or not 0 <= self.exposure <= 24:
            raise ValueError("Choose an exposure shift from 0 to 24 levels.")


@dataclass(frozen=True)
class TrainingRun:
    directory: Path
    project: Project
    reference: Image.Image
    settings: RunSettings
    origins: tuple[tuple[int, int], ...]
    zones: tuple[tuple[int, int, int, int], ...]


def registration_mark(draw, x, y):
    draw.rounded_rectangle((x + 15, y + 12, x + 78, y + 69), radius=3, fill="#14212c")
    draw.polygon([(x + 20, y + 17), (x + 53, y + 19), (x + 66, y + 40),
                  (x + 48, y + 59), (x + 28, y + 58)], fill="#f3e9bd")
    draw.ellipse((x + 30, y + 31, x + 43, y + 44), fill="#263640")
    draw.rectangle((x + 68, y + 50, x + 73, y + 63), fill="#b0ebd2")


def ruling(draw, box, color, zone):
    x, y, right, bottom = box
    center = y + (bottom - y) // 2
    for band, pitch in enumerate((3, 5, 8, 12)):
        start = x + 8 + band * 30
        for offset in range(0, 23, pitch):
            draw.line((start + offset, y + 10, start + offset, center - 9), fill=color, width=1 + (band > 1))
    positions = range(y + 14, center - 5, 17)
    for at in positions:
        draw.line((right - 23, at, right - 4, at), fill=color, width=1)
    for line in range(6):
        start = center + 18 + line * 11
        draw.line((x + 8, start, right - 8, start - (zone + 1) * 3), fill=color, width=2)


def rings(draw, box, color, zone):
    x, y, right, bottom = box
    for center_y in (y + 52, bottom - 55):
        center_x = (x + right) // 2
        for diameter in range(11 + zone * 2, 90, 9):
            half = diameter // 2
            draw.ellipse((center_x - half, center_y - half, center_x + half, center_y + half),
                         outline=color, width=1 + (diameter > 64))
        draw.line((center_x - 46, center_y, center_x + 46, center_y), fill=color, width=1)
        draw.line((center_x, center_y - 45, center_x, center_y + 45), fill=color, width=1)


def mixed(draw, box, color, zone):
    x, y, right, bottom = box
    for row in range(7):
        for col in range(8):
            size = 3 + (row + col + zone) % 7
            if (row + col) % 2 == 0:
                u, v = x + 13 + col * 16, y + 13 + row * 15
                draw.rectangle((u, v, u + size, v + size), fill=color)
    base = bottom - 40
    for offset in range(8, right - x - 8, 7):
        height = 9 + (offset + zone * 13) % 23
        draw.line((x + offset, base, x + offset, base - height), fill=color, width=2)
    draw.line((x + 6, base + 10, right - 6, base + 10), fill=color, width=2)


def chart(settings: RunSettings):
    background, field, palette = PALETTES[settings.palette]
    width, height = FRAME_SIZE
    source = Image.new("RGB", (width + 2 * PAD, height + 2 * PAD), background)
    draw = ImageDraw.Draw(source)
    draw.rounded_rectangle((PAD + 5, PAD + 5, PAD + width - 6, PAD + height - 6),
                           radius=18, fill=field, outline=palette[0], width=2)
    registration_mark(draw, PAD, PAD)
    zones = []
    painter = {"Fine ruling": ruling, "Concentric rings": rings, "Mixed detail": mixed}[settings.pattern]
    for zone, color in enumerate(palette):
        first = 25 + zone * 168
        bounds = first, 89, first + 153, 306
        zones.append(bounds)
        target = tuple(value + PAD for value in bounds)
        draw.rounded_rectangle(target, radius=9, outline=color, width=1, fill=background)
        painter(draw, target, color, zone)
    for index, x in enumerate(range(PAD + 22, PAD + width - 20, 5)):
        tick = 12 if index % 10 == 0 else 7 if index % 5 == 0 else 4
        draw.line((x, PAD + 341, x, PAD + 341 + tick), fill=palette[1], width=1)
    draw.line((PAD + 22, PAD + 354, PAD + width - 22, PAD + 354), fill=palette[1], width=1)
    return source, tuple(zones)


def shift_light(image, steps):
    if not steps:
        return image.copy()
    curve = [min(255, max(0, level + steps)) for level in range(256)]
    return image.point(curve * 3)


def generate(parent: Path, settings: RunSettings) -> TrainingRun:
    directory = Path(mkdtemp(dir=parent, prefix="lensrail-chart-"))
    source, zones = chart(settings)
    blurred = source.filter(ImageFilter.GaussianBlur(settings.blur))
    paths = []
    width, height = FRAME_SIZE
    offsets = ((0, 0), (-settings.drift, settings.drift // 2), (settings.drift // 2, -settings.drift))
    marker = tuple(value + PAD for value in PATCH)
    for index, ((dx, dy), patch) in enumerate(zip(offsets, zones, strict=True)):
        shifted = shift_light(blurred, (index - 1) * settings.exposure)
        sharp = shift_light(source, (index - 1) * settings.exposure)
        stable = tuple(value + PAD for value in patch)
        shifted.paste(sharp.crop(stable), stable[:2])
        shifted.paste(source.crop(marker), marker[:2])
        left, top = PAD + dx, PAD + dy
        image = shifted.crop((left, top, left + width, top + height))
        path = directory / f"{index + 1:02d}-focus.png"
        image.save(path)
        paths.append(path)
    project = replace(import_frames(paths), anchor=ANCHOR)
    chart_image = source.crop((PAD, PAD, PAD + width, PAD + height))
    manifest = {"settings": asdict(settings), "reference": FRAME_SIZE, "anchor": ANCHOR,
                "placements": offsets, "sharp_zones": zones, "frames": [file.name for file in paths]}
    (directory / "capture-plan.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return TrainingRun(directory, project, chart_image, settings, offsets, zones)
