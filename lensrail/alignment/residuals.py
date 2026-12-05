"""Inspection measurements for overlapping aligned image layers."""
from dataclasses import dataclass

from PIL import ImageChops, ImageStat

from .registration import Placement


@dataclass(frozen=True)
class LayerResidual:
    dx: int
    dy: int
    mean_difference: float
    brightest_difference: int
    preview_fraction: float


def residual(placement: Placement, reference, aligned) -> LayerResidual:
    if reference.mode != "RGB" or aligned.mode != "RGB" or reference.size != aligned.size:
        raise ValueError("Aligned layer previews must be equal-size RGB images")
    delta = ImageChops.difference(reference, aligned)
    stats = ImageStat.Stat(delta)
    strongest = max(high for _, high in stats.extrema)
    used = aligned.width * aligned.height
    total = placement.layer.image.width * placement.layer.image.height
    return LayerResidual(placement.dx, placement.dy, sum(stats.mean) / 3, strongest, used / total)
