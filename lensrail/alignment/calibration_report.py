"""Measure the accepted registration without changing the solve or its anchor."""
from dataclasses import dataclass
from math import sqrt

from PIL import ImageChops, ImageStat

from .registration import SEARCH_RADIUS, intersect


@dataclass(frozen=True)
class AnchorMeasure:
    label: str
    shift_x: int
    shift_y: int
    normalized_score: float | None
    patch_rmse: float | None
    edge_contrast: int | None
    limits: tuple[str, ...]

    @property
    def usable(self):
        return not self.limits


def measure_anchor(project, result) -> tuple[AnchorMeasure, ...]:
    if project.anchor is None:
        return tuple(AnchorMeasure(
            item.layer.label, item.dx, item.dy, item.error, None, None, ("No calibration mark",),
        ) for item in result.placements)
    anchor = project.anchor
    reference = result.placements[0].sample(anchor).convert("L")
    ref_low, ref_high = reference.getextrema()
    rows = []
    for item in result.placements:
        notes = []
        if max(abs(item.dx), abs(item.dy)) == SEARCH_RADIUS:
            notes.append("Accepted shift reaches the search limit")
        if intersect(anchor, item.bounds) != anchor:
            notes.append("Calibration region outside this layer")
            error = contrast = None
        else:
            aligned = item.sample(anchor).convert("L")
            delta = ImageChops.difference(reference, aligned)
            error = ImageStat.Stat(delta).rms[0]
            low, high = aligned.getextrema()
            contrast = high - low
            if contrast == 0:
                notes.append("The accepted patch has no measurable brightness range")
            elif contrast < (ref_high - ref_low) * 0.35:
                notes.append("Mark has much lower contrast than the reference")
            if error > 24:
                notes.append("Large brightness residual within the accepted mark")
        measured = None if item.error is None else sqrt(item.error)
        if measured is not None and error is not None and error - measured > 12:
            notes.append("Full-resolution error is higher than the alignment sample")
        rows.append(AnchorMeasure(item.layer.label, item.dx, item.dy, measured, error, contrast, tuple(notes)))
    return tuple(rows)


