"""Automatic focus scores and pixel selection."""

from PIL import Image, ImageChops, ImageFilter

# Score difference from a smoothed luminance field in a local neighborhood.
def detail_score(image: Image.Image) -> Image.Image:
    gray = image.convert("L")
    return ImageChops.difference(gray, gray.filter(ImageFilter.GaussianBlur(1.1))).filter(
        ImageFilter.BoxBlur(2)
    )


_NONZERO = [0] + [255] * 255


def automatic_map(aligned: tuple[Image.Image, ...]) -> Image.Image:
    """Store the index of the highest-scoring source at each output pixel."""
    best = detail_score(aligned[0])
    owners = Image.new("L", best.size)
    for index, image in enumerate(aligned[1:], start=1):
        score = detail_score(image)
        stronger = ImageChops.subtract(score, best).point(_NONZERO)
        owners.paste(index, mask=stronger)
        best = ImageChops.lighter(best, score)
    return owners


def compose(aligned: tuple[Image.Image, ...], owners: Image.Image) -> Image.Image:
    result = aligned[0].copy()
    for index, image in enumerate(aligned[1:], start=1):
        mask = owners.point([255 if slot == index else 0 for slot in range(256)])
        result.paste(image, mask=mask)
    return result
