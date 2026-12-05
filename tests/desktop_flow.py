"""Exercise real Tk widget events and exported image I/O under a display."""

from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import tkinter as tk

from PIL import Image

from lensrail.desk import Desk
from lensrail.project import load_project
from lensrail.samples import DEMO_ANCHOR, DEMO_ORIGINS
from lensrail.workshop.drawing_desk import Desk as EditingDesk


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

            # Legacy path: strokes drawn before any edit round stay ungrouped
            # and keep the stroke-by-stroke undo behavior.
            desk.layers.selection_clear(0, "end")
            desk.layers.selection_set(2)
            desk.set_mode("Override")
            drag(desk, (198, 107, 211, 122))
            assert desk.result.probe(202, 112)[1] == 2
            assert desk._is_legacy()
            legacy_path = Path(directory) / "legacy.json"
            with patch("lensrail.desk.filedialog.asksaveasfilename",
                       return_value=str(legacy_path)):
                assert desk.save(save_as=True)
            reopened_legacy = load_project(legacy_path)
            assert reopened_legacy.groups == () and reopened_legacy.strokes

            # Grouped path: one round holds an erase plus an override in order,
            # stacked on top of the legacy strokes.
            desk.toggle_round()
            assert desk.project.open_group is not None
            desk.set_mode("Erase")
            drag(desk, (199, 109, 205, 116))
            assert desk.result.probe(202, 112)[:2] == (1, 1)
            desk.set_mode("Override")
            drag(desk, (206, 116, 211, 122))
            assert desk.result.probe(209, 119)[1] == 2
            desk.toggle_round()
            assert desk.project.open_group is None
            assert len(desk.project.groups) == 1

            # Undo reverts the whole round back to the pre-round state:
            # the erased region returns to the legacy layer 2 override.
            desk.undo_override()
            assert desk.result.probe(202, 112)[1] == 2
            assert desk.result.probe(209, 119)[1] == 2
            assert desk.project.applied == 0
            # Redo restores the completed round.
            desk.redo_override()
            assert desk.result.probe(202, 112)[:2] == (1, 1)
            assert desk.result.probe(209, 119)[1] == 2

            # Reopen the saved project: the latest round stays undoable.
            grouped_path = Path(directory) / "grouped.json"
            with patch("lensrail.desk.filedialog.asksaveasfilename",
                       return_value=str(grouped_path)):
                assert desk.save(save_as=True)
            editor = EditingDesk(tk.Toplevel(root))
            with patch("lensrail.workshop.drawing_desk.filedialog.askopenfilename",
                       return_value=str(grouped_path)):
                editor.open_project()
            assert len(editor.project.groups) == 1 and editor.project.applied == 1
            assert len(editor.project.strokes) == 1
            editor.undo_override()
            assert editor.result.probe(202, 112)[1] == 2
            editor.redo_override()
            assert editor.result.probe(202, 112)[:2] == (1, 1)

            point = (202 - 180, 112 - 90)
            expected = desk.project.layers[2].image.getpixel((202 - 5, 112 + 3))
            target = Path(directory) / "slide.png"
            with patch("lensrail.desk.filedialog.asksaveasfilename", return_value=str(target)):
                desk.save_composite()
            with Image.open(target) as image:
                assert image.size == (86, 73)
                # The current composite has the round applied, so this point
                # is automatic layer 1 rather than the layer 2 override.
                assert image.getpixel(point) != expected
            print("Tk flow: legacy stroke, grouped round undo/redo, reopen and export verified")
        finally:
            root.destroy()


if __name__ == "__main__":
    main()
