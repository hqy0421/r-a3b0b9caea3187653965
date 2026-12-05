"""Read an acquisition folder and expose usable frames before changing the working stack."""
from dataclasses import dataclass
from pathlib import Path
import re

from PIL import Image, ImageOps, UnidentifiedImageError

from .project import FORMATS, MAX_FRAMES, MAX_FRAME_PIXELS, MAX_STACK_PIXELS


MAX_FILES = 300


@dataclass(frozen=True)
class Candidate:
    path: Path
    kind: str
    dimensions: tuple[int, int] | None
    mode: str
    bytes: int
    sequence: int | None
    problem: str | None

    @property
    def usable(self):
        return self.problem is None and self.dimensions is not None

    @property
    def pixels(self):
        return self.dimensions[0] * self.dimensions[1] if self.dimensions else 0


@dataclass(frozen=True)
class Scan:
    path: Path
    choices: tuple[Candidate, ...]
    other: int

    def find(self, path):
        return next((item for item in self.choices if item.path == path), None)


def label_key(path):
    return tuple((0, int(piece)) if piece.isascii() and piece.isdigit() else (1, piece.casefold())
                 for piece in re.split(r"([0-9]+)", path.name))


def serial(path):
    groups = re.findall(r"[0-9]+", path.stem)
    return int(groups[-1]) if groups else None


def information(path: Path) -> Candidate:
    kind = path.suffix[1:].upper()
    length = 0
    mode = ""
    dimensions = None
    try:
        length = path.stat().st_size
        with Image.open(path) as image:
            mode = image.mode
            width, height = image.size
            orientation = image.getexif().get(274, 1)
            if orientation in (5, 6, 7, 8):
                width, height = height, width
            dimensions = width, height
            if getattr(image, "n_frames", 1) != 1:
                raise ValueError("Multiple frames in one file")
            if min(dimensions) < 24:
                raise ValueError("At least 24 pixels per side needed")
            if width * height > MAX_FRAME_PIXELS:
                raise ValueError("Exceeds the single-frame pixel limit")
    except UnidentifiedImageError:
        reason = "Cannot open as an image"
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        reason = str(error)
    else:
        reason = None
    return Candidate(path.resolve(), kind, dimensions, mode, length, serial(path), reason)


def scan_folder(path: Path):
    folder = path.resolve(strict=True)
    files = []
    other = 0
    for candidate in folder.iterdir():
        if candidate.is_file() and candidate.suffix.casefold() in FORMATS:
            files.append(candidate)
            if len(files) > MAX_FILES:
                raise ValueError(f"The folder contains more than {MAX_FILES} candidate frames.")
        elif candidate.is_file():
            other += 1
    files.sort(key=lambda option: (label_key(option), option.name))
    return Scan(folder, tuple(information(file) for file in files), other)


def selected_frames(paths, scan):
    seen = set()
    values = []
    for chosen in paths:
        if chosen in seen:
            raise ValueError("Choose each source only once.")
        seen.add(chosen)
        entry = scan.find(chosen)
        if entry is None or not entry.usable:
            raise ValueError("Choose only frames marked ready.")
        values.append(entry)
    if not 2 <= len(values) <= MAX_FRAMES:
        raise ValueError(f"Choose between 2 and {MAX_FRAMES} source frames.")
    if sum(entry.pixels for entry in values) > MAX_STACK_PIXELS:
        raise ValueError("The selected frames exceed the total pixel limit.")
    return [entry.path for entry in values]


def thumb(entry, limit=(360, 260)):
    if not entry.usable:
        raise ValueError(entry.problem)
    with Image.open(entry.path) as source:
        image = ImageOps.exif_transpose(source)
        image.thumbnail(limit, Image.Resampling.LANCZOS)
        return image.convert("RGB")
