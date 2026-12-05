"""Persist review notes with their intended reference rectangle and proof identity."""
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from uuid import uuid4

from lensrail.alignment.registration import intersect
from lensrail.stack.project import Box, box_value


KINDS = {"soft": "Soft detail", "halo": "Halo", "alignment": "Misalignment", "artifact": "Other artifact"}
MAX_NOTES = 240
MAX_BYTES = 1_048_576
DIGEST = re.compile(r"[0-9a-f]{64}")


def text(value, title, limit=160):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise ValueError(f"{title} needs 1 to {limit} characters.")
    cleaned = value.strip()
    if any(ord(character) < 32 or ord(character) == 127 for character in cleaned):
        raise ValueError(f"{title} needs a single line.")
    return cleaned


def utc_now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def timestamp(value, label):
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Invalid {label} time.") from error
    if parsed.utcoffset() is None:
        raise ValueError(f"{label} must include the timezone.")
    return value


def identity(value, title):
    if not isinstance(value, str) or DIGEST.fullmatch(value) is None:
        raise ValueError(f"Invalid {title} identity.")
    return value


@dataclass(frozen=True)
class Note:
    key: str
    box: Box
    category: str
    author: str
    comment: str
    opened: str
    reviewer: str | None = None
    resolution: str | None = None
    closed: str | None = None

    @property
    def active(self):
        return self.closed is None


@dataclass(frozen=True)
class Review:
    title: str
    source: str
    rendition: str
    area: Box
    started: str
    notes: tuple[Note, ...] = ()
    signed_by: str | None = None
    signed_at: str | None = None

    @property
    def pending(self):
        return tuple(note for note in self.notes if note.active)


def issue(title, source, rendition, area):
    return Review(text(title, "Review title"), identity(source, "source"),
                  identity(rendition, "rendition"), box_value(area), utc_now())


def require_open(review):
    if review.signed_by:
        raise ValueError("This review has already been signed.")


def add_note(review, box, category, author, comment):
    require_open(review)
    region = box_value(box)
    if intersect(region, review.area) != region:
        raise ValueError("The note must stay within the reviewed crop.")
    if category not in KINDS:
        raise ValueError("Select a review category.")
    if len(review.notes) >= MAX_NOTES:
        raise ValueError("This proof has too many notes.")
    item = Note(uuid4().hex, region, category, text(author, "Author", 48),
                text(comment, "Finding", 240), utc_now())
    return replace(review, notes=(*review.notes, item))


def close_note(review, key, author, reason):
    require_open(review)
    before = next((note for note in review.notes if note.key == key), None)
    if before is None or not before.active:
        raise ValueError("Choose an open finding.")
    resolved = replace(before, reviewer=text(author, "Reviewer", 48),
                       resolution=text(reason, "Resolution", 240), closed=utc_now())
    return replace(review, notes=tuple(resolved if note.key == key else note for note in review.notes))


def sign(review, name, source, rendition):
    require_open(review)
    if (review.source, review.rendition) != (source, rendition):
        raise ValueError("This review belongs to a different proof.")
    if review.pending:
        raise ValueError("Resolve all findings before signing this proof.")
    return replace(review, signed_by=text(name, "Reviewer", 48), signed_at=utc_now())


def validate_note(data, area):
    item = Note(**data)
    if not isinstance(item.key, str) or re.fullmatch(r"[0-9a-f]{32}", item.key) is None:
        raise ValueError("Invalid finding identity.")
    if item.category not in KINDS:
        raise ValueError("Invalid finding category.")
    box = box_value(item.box)
    if intersect(box, area) != box:
        raise ValueError("A finding lies outside the reviewed crop.")
    text(item.author, "Author", 48)
    text(item.comment, "Finding", 240)
    timestamp(item.opened, "Finding")
    if item.active:
        if item.reviewer is not None or item.resolution is not None:
            raise ValueError("An open finding has a resolution.")
    else:
        timestamp(item.closed, "Resolution")
        text(item.reviewer, "Reviewer", 48)
        text(item.resolution, "Resolution", 240)
    return replace(item, box=box)


def from_document(payload):
    try:
        fields = dict(payload)
        version = fields.pop("version")
        if type(version) is not int or version != 1:
            raise ValueError("Unsupported review file.")
        source = identity(fields["source"], "source")
        rendition = identity(fields["rendition"], "rendition")
        area = box_value(fields["area"])
        notes = tuple(validate_note(note, area) for note in fields.pop("notes"))
        result = Review(**{**fields, "source": source, "rendition": rendition, "area": area, "notes": notes})
        text(result.title, "Review title")
        timestamp(result.started, "Review")
        if len(notes) > MAX_NOTES or len({item.key for item in notes}) != len(notes):
            raise ValueError("Review exceeds allowed notes or repeats a finding.")
        if result.signed_by is not None:
            text(result.signed_by, "Reviewer", 48)
            timestamp(result.signed_at, "Signature")
            if result.pending:
                raise ValueError("A signed file contains unresolved findings.")
        elif result.signed_at:
            raise ValueError("Signature has no reviewer.")
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError("Invalid review format.") from error
    return result


def document(review) -> dict:
    return {"version": 1, **asdict(review)}


def load_review(path: Path):
    with path.open("rb") as reader:
        payload = reader.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("Review file exceeds 1 MiB.")
    return from_document(json.loads(payload))


def save_review(review, path: Path):
    payload = document(review)
    from_document(payload)
    target = Path(path).resolve()
    staging = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, prefix=".lensrail-review-", delete=False) as stream:
            staging = Path(stream.name)
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        staging.replace(target)
    finally:
        if staging is not None:
            staging.unlink(missing_ok=True)
