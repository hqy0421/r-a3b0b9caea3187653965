"""Exercise real Tk widget events and exported image I/O under a display."""

from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import tkinter as tk

from PIL import Image

from lensrail.desk import Desk
from lensrail.samples import DEMO_ANCHOR, DEMO_ORIGINS


def drag(desk, box):
    x, y, width, height, area = desk.viewport
    left, top, right, bottom = area

    def canvas_point(px, py):
        return (x + ceil((px - left) * width / (right - left)),
                y + ceil((py - top) * height / (bottom - top)))

    start = canvas_point(box[0], box[1])
    end = canvas_point(box[2] - 1, box[3] - 1)
    for event, point in (
        ("<ButtonPress-1>", start), ("<B1-Motion>", end), ("<ButtonRelease-1>", end),
    ):
        desk.canvas.event_generate(event, x=point[0], y=point[1])
        desk.root.update()


def main():
    with TemporaryDirectory() as directory:
        root = tk.Tk()
        try:
            desk = Desk(root)
            root.update()
            with patch("lensrail.desk.filedialog.askdirectory", return_value=directory):
                desk.open_sample()
            root.update()
            desk.clear_alignment()
            desk.set_mode("Align")
            drag(desk, DEMO_ANCHOR)
            assert desk.project.anchor == DEMO_ANCHOR, desk.project.anchor
            assert tuple((p.dx, p.dy) for p in desk.result.placements) == DEMO_ORIGINS
            desk.set_mode("Crop")
            drag(desk, (180, 90, 266, 163))
            assert desk.result.area == (180, 90, 266, 163), desk.result.area

            desk.layers.selection_clear(0, "end")
            desk.layers.selection_set(2)
            desk.set_mode("Override")
            drag(desk, (198, 107, 211, 122))
            assert desk.result.probe(202, 112)[1] == 2
            desk.set_mode("Erase")
            drag(desk, (199, 109, 205, 116))
            assert desk.result.probe(202, 112)[:2] == (1, 1)
            desk.undo_override()
            point = (202 - 180, 112 - 90)
            expected = desk.project.layers[2].image.getpixel((202 - 5, 112 + 3))
            target = Path(directory) / "slide.png"
            with patch("lensrail.desk.filedialog.asksaveasfilename", return_value=str(target)):
                desk.save_composite()
            with Image.open(target) as image:
                assert image.size == (86, 73)
                assert image.getpixel(point) == expected
            print(f"Tk flow: registration {DEMO_ORIGINS}; crop {image.size}; override RGB {expected}")
        finally:
            root.destroy()


if __name__ == "__main__":
    main()
