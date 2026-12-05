"""Render crop, aligned previews, ownership and actual composite pixels."""

from dataclasses import dataclass, replace
from pathlib import Path

from PIL import Image

from lensrail.focus import automatic_map, compose
from lensrail.project import Box, Project
from lensrail.registration import Placement, intersect, register
from lensrail.retouch import apply_strokes
from lensrail.retouching.history import effective_strokes

COLORS = (
    (242, 143, 100), (72, 197, 191), (172, 155, 242), (234, 205, 88),
    (134, 201, 123), (243, 128, 178), (100, 171, 255), (214, 171, 136),
    (197, 226, 124), (180, 139, 189), (78, 219, 143), (250, 206, 179),
    (209, 206, 252), (128, 179, 188), (212, 156, 65), (226, 142, 142),
)


@dataclass(frozen=True)
class Render:
    placements: tuple[Placement, ...]
    coverage: Box
    area: Box
    aligned: tuple[Image.Image, ...]
    automatic: Image.Image
    owners: Image.Image
    composite: Image.Image

    def focus_image(self) -> Image.Image:
        indexed = self.owners.copy()
        indexed.putpalette([channel for color in COLORS for channel in color])
        return indexed.convert("RGB")

    def probe(self, x: int, y: int) -> tuple[int, int, tuple[int, int, int]] | None:
        x0, y0, x1, y1 = self.area
        if not (x0 <= x < x1 and y0 <= y < y1):
            return None
        position = x - x0, y - y0
        return (self.automatic.getpixel(position), self.owners.getpixel(position),
                self.composite.getpixel(position))


def render_project(project: Project, placements: tuple[Placement, ...] | None = None) -> Render:
    if placements is None:
        placements = register(project.layers, project.anchor)
    coverage = intersect(*(placement.bounds for placement in placements))
    if coverage is None:
        raise ValueError("The aligned frames have no shared coverage.")
    area = coverage if project.crop is None else intersect(coverage, project.crop)
    if area is None:
        raise ValueError("The requested crop misses the shared coverage.")
    aligned = tuple(placement.sample(area) for placement in placements)
    automatic = automatic_map(aligned)
    owners, composite = _finish(project, area, aligned, automatic)
    return Render(placements, coverage, area, aligned, automatic, owners, composite)


def _finish(project, area, aligned, automatic):
    layer_ids = tuple(layer.id for layer in project.layers)
    owners = apply_strokes(automatic, area, layer_ids, effective_strokes(project))
    return owners, compose(aligned, owners)


def render_strokes(project: Project, previous: Render) -> Render:
    """Reuse base scores when only the ordered override list has changed."""
    owners, composite = _finish(project, previous.area, previous.aligned, previous.automatic)
    return replace(previous, owners=owners, composite=composite)


def export_png(project: Project, result: Render, path, *, focus_map=False) -> None:
    path = Path(path).resolve()
    if any(layer.path == path for layer in project.layers):
        raise ValueError("Export cannot overwrite a source frame.")
    image = result.focus_image() if focus_map else result.composite
    image.save(path, format="PNG")
