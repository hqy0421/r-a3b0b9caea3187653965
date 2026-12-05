"""Editable project and local frame I/O."""

from dataclasses import asdict, dataclass
from pathlib import Path
import json
import os
from tempfile import NamedTemporaryFile
from uuid import uuid4

from PIL import Image, ImageOps

Box = tuple[int, int, int, int]
FORMATS = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
MAX_FRAMES = 16
MAX_FRAME_PIXELS = 4_000_000
MAX_STACK_PIXELS = 18_000_000


@dataclass(frozen=True)
class Layer:
    id: str
    path: Path
    label: str
    image: Image.Image


@dataclass(frozen=True)
class Stroke:
    box: Box
    layer_id: str | None


@dataclass(frozen=True)
class Project:
    layers: tuple[Layer, ...]
    anchor: Box | None = None
    crop: Box | None = None
    strokes: tuple[Stroke, ...] = ()


def box_value(data) -> Box:
    if (not isinstance(data, (tuple, list)) or len(data) != 4
            or any(type(value) is not int for value in data)
            or data[2] <= data[0] or data[3] <= data[1]):
        raise ValueError("Expected a rectangle with positive width and height.")
    return tuple(data)


def _read_layer(path: Path, identity: str, label: str, budget: int) -> Layer:
    path = path.resolve()
    if path.suffix.lower() not in FORMATS:
        raise ValueError(f"Unsupported frame type: {path.name}")
    with Image.open(path) as source:
        if getattr(source, "n_frames", 1) != 1:
            raise ValueError(f"Load single-frame images: {path.name}")
        area = source.width * source.height
        if area > MAX_FRAME_PIXELS or area > budget:
            raise ValueError("Frame or stack exceeds the pixel limit.")
        image = ImageOps.exif_transpose(source).convert("RGB")
    if min(image.size) < 24:
        raise ValueError(f"Frames must measure at least 24 pixels per axis: {path.name}")
    return Layer(identity, path, label, image)


def _load_layers(entries) -> tuple[Layer, ...]:
    if not 2 <= len(entries) <= MAX_FRAMES:
        raise ValueError(f"Choose between 2 and {MAX_FRAMES} frames.")
    layers = []
    seen = set()
    budget = MAX_STACK_PIXELS
    for path, identity, label in entries:
        if not isinstance(identity, str) or not identity or identity in seen:
            raise ValueError("Layer identities must be nonempty and unique.")
        if not isinstance(label, str) or not label:
            raise ValueError("Each layer needs a label.")
        layer = _read_layer(path, identity, label, budget)
        layers.append(layer)
        seen.add(identity)
        budget -= layer.image.width * layer.image.height
    return tuple(layers)


def import_frames(paths) -> Project:
    entries = [(path, uuid4().hex, path.stem) for path in map(Path, paths)]
    return Project(_load_layers(entries))


def load_project(path) -> Project:
    path = Path(path).resolve()
    data = json.loads(path.read_text(encoding="utf-8"))
    if type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("Unsupported LensRail project version.")
    layers = _load_layers([
        (path.parent / row["path"], row["id"], row["label"]) for row in data["layers"]
    ])
    if any(layer.path == path for layer in layers):
        raise ValueError("A project cannot act as its own source frame.")
    anchor = None if data["anchor"] is None else box_value(data["anchor"])
    crop = None if data["crop"] is None else box_value(data["crop"])
    ids = {layer.id for layer in layers}
    strokes = []
    for row in data["strokes"]:
        identity = row["layer_id"]
        if identity is not None and identity not in ids:
            raise ValueError(f"Override uses a missing layer: {identity}")
        strokes.append(Stroke(box_value(row["box"]), identity))
    return Project(layers, anchor, crop, tuple(strokes))


def save_project(project: Project, path) -> None:
    path = Path(path).resolve()
    if any(layer.path == path for layer in project.layers):
        raise ValueError("A project cannot overwrite a source frame.")
    data = {
        "version": 1,
        "layers": [
            {"id": layer.id, "label": layer.label,
             "path": os.path.relpath(layer.path, path.parent).replace(os.sep, "/")}
            for layer in project.layers
        ],
        "anchor": project.anchor,
        "crop": project.crop,
        "strokes": [asdict(stroke) for stroke in project.strokes],
    }
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                               prefix=f".{path.name}.", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
