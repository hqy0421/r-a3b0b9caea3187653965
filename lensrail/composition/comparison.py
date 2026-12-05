"""Compare visible results in shared reference coordinates."""
from dataclasses import dataclass
from math import isfinite

from PIL import Image, ImageChops, ImageStat

from lensrail.alignment.registration import intersect
from lensrail.stack.project import Box
from .render import Render


@dataclass(frozen=True)
class Cell:
    box: Box
    differing_pixels: int
    peak: int
    mean: float


@dataclass(frozen=True)
class Comparison:
    area: Box
    before_bounds: Box
    after_bounds: Box
    before: Image.Image
    after: Image.Image
    difference: Image.Image
    mask: Image.Image
    tolerance: int
    cells: tuple[Cell, ...]

    @property
    def changed(self):
        return sum(cell.differing_pixels for cell in self.cells)

    @property
    def pixels(self):
        return self.mask.width * self.mask.height

    @property
    def only_before(self):
        left, top, right, bottom = self.before_bounds
        return (right - left) * (bottom - top) - self.pixels

    @property
    def only_after(self):
        left, top, right, bottom = self.after_bounds
        return (right - left) * (bottom - top) - self.pixels


def to_image(box: Box, area: Box) -> Box:
    left, top, right, bottom = box
    x, y, _, _ = area
    return left - x, top - y, right - x, bottom - y


def checked_tolerance(value: int):
    if type(value) is not int or not 0 <= value <= 254:
        raise ValueError("Difference tolerance must be an integer from 0 to 254.")
    return value


def max_channel(rgb: Image.Image):
    red, green, blue = rgb.split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def cell_ranges(area: Box, tile: int):
    left, top, right, bottom = area
    for y in range(top, bottom, tile):
        for x in range(left, right, tile):
            yield x, y, min(x + tile, right), min(y + tile, bottom)


def measure(shared: Box, delta: Image.Image, mask: Image.Image, tile=64):
    if type(tile) is not int or not 16 <= tile <= 512:
        raise ValueError("Tile side must be from 16 to 512 pixels.")
    for region in cell_ranges(shared, tile):
        window = to_image(region, shared)
        count = mask.crop(window).histogram()[255]
        channel = delta.crop(window)
        if count:
            yield Cell(region, count, channel.getextrema()[1], ImageStat.Stat(channel).mean[0])


def compare(before: Render, after: Render, tolerance: int, tile=64) -> Comparison:
    checked_tolerance(tolerance)
    area = intersect(before.area, after.area)
    if area is None:
        raise ValueError("There is no shared crop between these renders.")
    earlier = before.composite.crop(to_image(area, before.area))
    later = after.composite.crop(to_image(area, after.area))
    delta = max_channel(ImageChops.difference(earlier, later))
    mask = delta.point([0 if level <= tolerance else 255 for level in range(256)])
    cells = tuple(measure(area, delta, mask, tile))
    return Comparison(area, before.area, after.area, earlier, later, delta, mask, tolerance, cells)


def color_overlay(data: Comparison, intensity: float) -> Image.Image:
    if not isinstance(intensity, (int, float)) or not isfinite(intensity) or not 0 <= intensity <= 1:
        raise ValueError("Overlay opacity must be between zero and one.")
    mask = data.mask.point([0] + [round(255 * intensity)] * 255)
    shade = Image.new("RGB", data.after.size, "#cf5835")
    return Image.composite(shade, data.after, mask)


def divide(data: Comparison, reference_x: int) -> Image.Image:
    x = max(0, min(data.after.width, reference_x - data.area[0]))
    image = data.after.copy()
    if x:
        image.paste(data.before.crop((0, 0, x, data.before.height)), (0, 0))
    return image
