"""Generate an offline, non-biological focus stack of an etched test slide."""

from dataclasses import replace
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from lensrail.project import Project, import_frames

DEMO_ANCHOR = (17, 18, 61, 64)
DEMO_ORIGINS = ((0, 0), (-6, 4), (5, -3))
DEMO_SIZE = 480, 320
PAD = 20


def _slide() -> Image.Image:
    width, height = DEMO_SIZE
    image = Image.new("RGB", (width + PAD * 2, height + PAD * 2), "#26333c")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((PAD + 8, PAD + 8, PAD + 472, PAD + 312),
                           radius=20, fill="#465762", outline="#a9bac0", width=2)
    draw.rectangle((PAD + 17, PAD + 18, PAD + 60, PAD + 63), fill="#142129")
    draw.polygon([(PAD + 21, PAD + 23), (PAD + 48, PAD + 25),
                  (PAD + 51, PAD + 54), (PAD + 30, PAD + 58)],
                 fill="#e7f0dd")
    draw.ellipse((PAD + 30, PAD + 30, PAD + 38, PAD + 38), fill="#142129")
    draw.rectangle((PAD + 52, PAD + 43, PAD + 57, PAD + 49), fill="#8ddab5")
    for left, ink, ground in (
        (34, "#f4c36e", "#423838"),
        (174, "#72ddbf", "#263f49"),
        (314, "#d7b5ff", "#3b3657"),
    ):
        x, y = PAD + left, PAD + 88
        draw.rounded_rectangle((x, y, x + 132, y + 190), radius=12,
                               fill=ground, outline=ink, width=2)
        for row in range(7):
            for col in range(8):
                if (row + col) % 2 == 0:
                    u, v = x + 17 + col * 12, y + 19 + row * 12
                    draw.rectangle((u, v, u + 10, v + 10), fill=ink)
        for inset in range(0, 28, 5):
            draw.ellipse((x + 34 + inset, y + 112 + inset,
                          x + 98 - inset, y + 176 - inset), outline=ink, width=2)
    return image


def make_sample(directory) -> Project:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    scene = _slide()
    soft = scene.filter(ImageFilter.GaussianBlur(4.0))
    paths = []
    names = ("01 near", "02 middle", "03 far")
    for index, (dx, dy) in enumerate(DEMO_ORIGINS):
        layer = soft.copy()
        x = 34 + index * 140 + PAD
        target = (x - 5, PAD + 82, x + 138, PAD + 284)
        layer.paste(scene.crop(target), target[:2])
        mark = (PAD + 12, PAD + 13, PAD + 66, PAD + 69)
        layer.paste(scene.crop(mark), mark[:2])
        left, top = PAD + dx, PAD + dy
        frame = layer.crop((left, top, left + DEMO_SIZE[0], top + DEMO_SIZE[1]))
        path = directory / f"{names[index]}.png"
        frame.save(path)
        paths.append(path)
    return replace(import_frames(paths), anchor=DEMO_ANCHOR)
