"""Explain where the actual composite differs from its automatic focus result."""
from dataclasses import dataclass

from PIL import Image, ImageChops

from lensrail.alignment.residuals import LayerResidual, residual
from lensrail.project import Box, Project
from .render import Render


@dataclass(frozen=True)
class LayerInspection:
    layer_id: str
    label: str
    automatic_pixels: int
    final_pixels: int
    gained: int
    lost: int
    registration: LayerResidual


@dataclass(frozen=True)
class StackInspection:
    area: Box
    pixels: int
    changed: int
    layers: tuple[LayerInspection, ...]
    mask: Image.Image


def inspect(project: Project, result: Render) -> StackInspection:
    if tuple(frame.layer.id for frame in result.placements) != tuple(layer.id for layer in project.layers):
        raise ValueError("Refresh the inspection after changing source layers")
    registered = result.aligned
    index = len(project.layers)
    if not index or len(registered) != index:
        raise ValueError("Incomplete project render")
    auto_count = result.automatic.histogram()
    final_count = result.owners.histogram()
    changed = ImageChops.difference(result.automatic, result.owners)
    mask = changed.point([0] + [255] * 255)
    lost_count = [0] * index
    gain_count = [0] * index
    for before, after in zip(result.automatic.tobytes(), result.owners.tobytes(), strict=True):
        if before != after:
            lost_count[before] += 1
            gain_count[after] += 1
    layers = tuple(LayerInspection(
        layer.id, layer.label, auto_count[i], final_count[i], gain_count[i], lost_count[i],
        residual(result.placements[i], registered[0], registered[i]),
    ) for i, layer in enumerate(project.layers))
    return StackInspection(result.area, mask.width * mask.height, sum(gain_count), layers, mask)
