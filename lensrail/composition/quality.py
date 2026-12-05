"""Readout of sharpness and clipping in the actual rendered crop and selected detail."""
from dataclasses import dataclass
from math import isfinite

from PIL import Image, ImageChops, ImageStat

from lensrail.alignment.registration import intersect
from lensrail.stack.project import Box
from .comparison import cell_ranges, to_image
from .scoring import detail_score


@dataclass(frozen=True)
class Region:
    box: Box
    pixels: int
    mean_detail: float
    dark: int
    bright: int
    changed: int
    coverage: tuple[int, ...]

    @property
    def clipped_share(self):
        return (self.dark + self.bright) / self.pixels


@dataclass(frozen=True)
class Limits:
    detail: float
    clipping: float
    tile_width: int

    def __post_init__(self):
        if type(self.tile_width) is not int or not 24 <= self.tile_width <= 512:
            raise ValueError("Use a tile side of 24 to 512 px.")
        if not (isfinite(self.detail) and 0 <= self.detail <= 255):
            raise ValueError("Detail threshold must be between 0 and 255.")
        if not (isfinite(self.clipping) and 0 <= self.clipping <= 1):
            raise ValueError("Clipping threshold must be 0–100 percent.")


@dataclass(frozen=True)
class QualityReport:
    reference: Box
    overview: Region
    regions: tuple[Region, ...]
    overlay: Image.Image
    limits: Limits

    def flags(self, region):
        result = []
        if region.mean_detail < self.limits.detail:
            result.append("Low detail")
        if region.clipped_share > self.limits.clipping:
            result.append("Clipping")
        return tuple(result)


def gather(box, crop, detail, light, edits, owners, layers):
    bounds = to_image(box, crop)
    histogram = light.crop(bounds).histogram()
    change_count = edits.crop(bounds).histogram()[255]
    owner_count = owners.crop(bounds).histogram()
    local = detail.crop(bounds)
    return Region(box, local.width * local.height, ImageStat.Stat(local).mean[0],
                  sum(histogram[:5]), sum(histogram[251:]), change_count, tuple(owner_count[:layers]))


def review_crop(render, limits, selection=None):
    area = render.area if selection is None else intersect(render.area, selection)
    if area is None:
        raise ValueError("Select a region inside the rendered crop.")
    # Score the complete rendered image so boundaries of the review grid never create false detail.
    scores = detail_score(render.composite)
    brightness = render.composite.convert("L")
    difference = ImageChops.difference(render.automatic, render.owners).point([0] + [255] * 255)
    images = (scores, brightness, difference, render.owners, len(render.placements))
    base = gather(area, render.area, *images)
    regions = tuple(gather(box, render.area, *images) for box in cell_ranges(area, limits.tile_width))
    overlay = render.composite.crop(to_image(area, render.area))
    for item in regions:
        low = item.mean_detail < limits.detail
        clip = item.clipped_share > limits.clipping
        if not low and not clip:
            continue
        box = to_image(item.box, area)
        original = overlay.crop(box)
        color = "#c04f3e" if low and clip else "#d6a34d" if low else "#9388d9"
        pigment = Image.new("RGB", original.size, color)
        overlay.paste(Image.blend(original, pigment, .36), box[:2])
    return QualityReport(area, base, regions, overlay, limits)
