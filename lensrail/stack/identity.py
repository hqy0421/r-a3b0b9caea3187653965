"""Identity of the exact image content used to approve a proof."""
from dataclasses import asdict
from hashlib import sha256
import json

from .project import Project
from ..retouching.history import effective_strokes


def pixels_identity(image) -> str:
    description = repr((image.mode, image.size)).encode("ascii")
    digest = sha256(description)
    digest.update(image.tobytes())
    return digest.hexdigest()


def source_identity(project: Project) -> str:
    payload = [
        {"layer": layer.id, "pixels": pixels_identity(layer.image)}
        for layer in project.layers
    ]
    return sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def proof_identity(project: Project, result, source=None) -> str:
    rendition = {
        "image": pixels_identity(result.composite),
        "layers": source if source is not None else source_identity(project),
        "placements": [(item.layer.id, item.dx, item.dy) for item in result.placements],
        "automatic": pixels_identity(result.automatic),
        "owners": pixels_identity(result.owners),
        "area": result.area,
        "strokes": [asdict(stroke) for stroke in effective_strokes(project)],
    }
    return sha256(json.dumps(rendition, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
