"""Build a compact proof sheet from actual aligned layer pixels."""
from dataclasses import dataclass
from math import ceil

from PIL import Image, ImageDraw, ImageFont

from lensrail.composition.inspection import inspect


@dataclass(frozen=True)
class Card:
    name: str
    subtitle: str
    frame: Image.Image


def shorten(draw, text, font, width):
    if draw.textlength(text, font=font) <= width:
        return text
    shortened = text[:]
    while shortened and draw.textlength(shortened + "…", font=font) > width:
        shortened = shortened[:-1]
    return shortened + "…"


def font(size):
    # Pillow ships a scalable default face on supported versions.
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def cards(project, result):
    details = inspect(project, result)
    yield Card("Finished composite", f"{details.pixels:,} output pixels", result.composite)
    yield Card("Final focus ownership", f"{details.changed:,} pixels changed by strokes", result.focus_image())
    for layer, image in zip(details.layers, result.aligned, strict=True):
        position = layer.registration
        shift = f"x {position.dx:+d}, y {position.dy:+d}"
        yield Card(layer.label, f"{shift} · {layer.final_pixels:,} pixels used", image)


def thumbnails(project, result, *, columns=3, width=240):
    if type(columns) is not int or not 2 <= columns <= 4:
        raise ValueError("Choose between two and four proof columns.")
    if type(width) is not int or not 150 <= width <= 420:
        raise ValueError("Proof tiles must measure 150–420 pixels wide.")
    options = tuple(cards(project, result))
    pad = 14
    height = round(width * .71)
    header_y = 64
    cell_w = width + pad
    cell_h = height + pad + 52
    rows = ceil(len(options) / columns)
    paper_w, paper_h = columns * cell_w + pad, rows * cell_h + pad + header_y
    proof = Image.new("RGB", (paper_w, paper_h), "#eef3ef")
    draw = ImageDraw.Draw(proof)
    title, text, small = font(23), font(14), font(11)
    draw.text((pad, 12), "LensRail contact proof", fill="#172d2b", font=title)
    x0, y0, x1, y1 = result.area
    draw.text((pad, 39), f"Reference crop {x0}, {y0} to {x1}, {y1} · view for visual comparison", fill="#38534c", font=small)
    for index, item in enumerate(options):
        x = pad + (index % columns) * cell_w
        y = header_y + (index // columns) * cell_h
        draw.rounded_rectangle((x, y, x + width, y + height + 45), radius=7, fill="#fff")
        image = item.frame.copy()
        image.thumbnail((width - 16, height - 8), Image.Resampling.LANCZOS)
        proof.paste(image.convert("RGB"), (x + (width - image.width) // 2, y + (height - image.height) // 2))
        name = shorten(draw, item.name, text, width - 16)
        note = shorten(draw, item.subtitle, small, width - 16)
        draw.text((x + 8, y + height + 4), name, fill="#243d36", font=text)
        draw.text((x + 8, y + height + 24), note, fill="#41605a", font=small)
    return proof
