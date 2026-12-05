"""Printable visual findings sheet for handing off a reviewed image."""
from base64 import b64encode
from html import escape
from io import BytesIO

from PIL import Image, ImageDraw

from lensrail.retouching.review import KINDS


STYLE = """
body { margin: 1.4rem auto; max-width: 56rem; color: #23332f; font: 15px system-ui, sans-serif; }
h1 { margin-bottom: 0.4rem; }
figure { margin: 0; }
img { max-width: 100%; object-fit: contain; border: 1px solid #96aaa0; }
figcaption { color: #466259; margin: 0.45rem 0 1rem; }
table { width: 100%; border-collapse: collapse; }
td, th { border: 1px solid #a9bbb2; padding: 0.45rem; vertical-align: top; text-align: left; }
th { background: #e9f2ed; }
.open { color: #973829; }
.resolved { color: #2e5a48; }
@media print { body { margin: 0; } tr { break-inside: avoid; } thead { display: table-header-group; } }
"""


def annotated(image, review, max_size=(1200, 760)):
    preview = image.copy()
    preview.thumbnail(max_size, Image.Resampling.LANCZOS)
    sx, sy = preview.width / image.width, preview.height / image.height
    x0, y0, _, _ = review.area
    draw = ImageDraw.Draw(preview)
    for number, item in enumerate(review.notes, start=1):
        x, y, right, bottom = item.box
        left = round((x - x0) * sx)
        top = round((y - y0) * sy)
        end_x = max(left, round((right - x0) * sx) - 1)
        end_y = max(top, round((bottom - y0) * sy) - 1)
        color = "#e79548" if item.active else "#8ae0ad"
        draw.rectangle((left, top, end_x, end_y), outline=color, width=2)
        label = str(number)
        box = draw.textbbox((left + 3, top + 2), label)
        draw.rectangle(box, fill="#293934")
        draw.text((left + 3, top + 2), label, fill="white")
    return preview


def image_code(image):
    output = BytesIO()
    image.save(output, format="PNG")
    return b64encode(output.getvalue()).decode("ascii")


def report_rows(review):
    for number, item in enumerate(review.notes, start=1):
        status = "Open" if item.active else "Resolved"
        bounds = f"{item.box[0]}, {item.box[1]} to {item.box[2]}, {item.box[3]}"
        resolution = f"{item.reviewer}: {item.resolution}" if not item.active else "—"
        fields = (number, KINDS[item.category], bounds, item.author, item.comment, status, resolution)
        flag = status.lower()
        cells = "".join(f"<td>{escape(str(value))}</td>" for value in fields)
        yield f"<tr class='{flag}'>{cells}</tr>"


def html_sheet(image, review):
    title = escape(review.title)
    sheet = image_code(annotated(image, review))
    status = (f"Signed by {escape(review.signed_by)} at {escape(review.signed_at)}"
              if review.signed_by else "Review in progress")
    anchor = ", ".join(map(str, review.area))
    header = "".join(f"<th scope='col'>{field}</th>" for field in
        ("No.", "Finding", "Reference region", "Reviewer", "Observation", "State", "Resolution"))
    if review.notes:
        body = "<table><thead><tr>" + header + "</tr></thead><tbody>" + "".join(report_rows(review)) + "</tbody></table>"
    else:
        body = "<p>No findings were recorded.</p>"
    return (f"<!doctype html><html lang='en'><meta charset='utf-8'><title>{title}</title>"
            f"<style>{STYLE}</style><h1>{title} · proof review</h1><p>{status}</p>"
            f"<figure><img src='data:image/png;base64,{sheet}' alt='Rendered crop marked with numbered findings'>"
            f"<figcaption>Reference region {anchor} · {len(review.notes)} findings</figcaption></figure>{body}</html>")
