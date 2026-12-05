"""Assemble a review proof with inspectable output, without copying source frames."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from PIL import Image

from lensrail.retouching.review import Review, document, from_document
from lensrail.stack.identity import proof_identity, source_identity
from .contact import thumbnails


MAX_PACKET = 30 * 1024 * 1024
FILES = frozenset(("image.png", "focus.png", "contact.png", "review.json", "manifest.json"))


@dataclass(frozen=True)
class Packet:
    review: Review
    image: Image.Image
    focus: Image.Image
    sheet: Image.Image
    signed: bool


def checksum(data):
    return sha256(data).hexdigest()


def png(image):
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def release(project, result, review):
    source = source_identity(project)
    rendition = proof_identity(project, result, source)
    if (review.source, review.rendition, review.area) != (source, rendition, result.area):
        raise ValueError("The current stack, render and review must describe the same proof.")
    parts = {
        "image.png": png(result.composite),
        "focus.png": png(result.focus_image()),
        "contact.png": png(thumbnails(project, result)),
        "review.json": encode(document(review)),
    }
    summary = {
        "version": 1,
        "rendition": rendition,
        "source": source,
        "signed": bool(review.signed_by),
        "paper": {name: checksum(data) for name, data in parts.items()},
    }
    parts["manifest.json"] = encode(summary)
    if sum(map(len, parts.values())) > MAX_PACKET:
        raise ValueError("Proof exceeds 30 MiB. Use a smaller output crop.")
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def decode_image(data: bytes, expected_size=None):
    with Image.open(BytesIO(data)) as image:
        if image.format != "PNG" or image.mode not in ("RGB", "RGBA"):
            raise ValueError("A proof image is not an RGB PNG.")
        if image.width * image.height > 5_000_000:
            raise ValueError("A proof image exceeds the pixel limit.")
        if expected_size is not None and image.size != expected_size:
            raise ValueError("A proof image has incorrect crop dimensions.")
        return image.convert("RGB")


def inspect_packet(payload):
    try:
        with ZipFile(BytesIO(payload)) as archive:
            if len(archive.namelist()) != len(FILES) or set(archive.namelist()) != FILES:
                raise ValueError("The proof archive has unexpected members.")
            if sum(item.file_size for item in archive.infolist()) > MAX_PACKET:
                raise ValueError("The proof exceeds 30 MiB.")
            manifest = json.loads(archive.read("manifest.json"))
            if type(manifest.get("version")) is not int or manifest["version"] != 1:
                raise ValueError("The proof archive version is unsupported.")
            checks = manifest["paper"]
            if not isinstance(checks, dict) or checks.keys() != FILES - {"manifest.json"}:
                raise ValueError("The archive does not list all required proof files.")
            parts = {name: archive.read(name) for name in checks}
            for name, data in parts.items():
                if checks[name] != checksum(data):
                    raise ValueError(f"{name} does not match the released proof.")
        review = from_document(json.loads(parts["review.json"]))
        if (review.rendition, review.source) != (manifest["rendition"], manifest["source"]):
            raise ValueError("Review and proof identities differ.")
        if type(manifest["signed"]) is not bool or bool(review.signed_by) != manifest["signed"]:
            raise ValueError("Proof status differs from its review.")
        x0, y0, x1, y1 = review.area
        size = x1 - x0, y1 - y0
        image = decode_image(parts["image.png"], size)
        focus = decode_image(parts["focus.png"], size)
        contact = decode_image(parts["contact.png"])
        return Packet(review, image, focus, contact, manifest["signed"])
    except (BadZipFile, OSError, TypeError, AttributeError, KeyError, RuntimeError) as error:
        raise ValueError("The proof archive could not be read.") from error


def open_packet(path: Path):
    with path.open("rb") as stream:
        content = stream.read(MAX_PACKET + 65537)
    if len(content) > MAX_PACKET + 65536:
        raise ValueError("The proof archive exceeds the file limit.")
    return inspect_packet(content)


def save_packet(content: bytes, path: Path):
    inspect_packet(content)
    temporary = None
    try:
        with NamedTemporaryFile("wb", dir=path.parent, prefix=".lensrail-proof-", delete=False) as output:
            temporary = Path(output.name)
            output.write(content)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
