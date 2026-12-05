from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from lensrail.composition.inspection import inspect
from lensrail.project import Stroke, import_frames, load_project, save_project
from lensrail.render import COLORS, export_png, render_project, render_strokes
from lensrail.samples import DEMO_ORIGINS, make_sample


class LensRailPipeline(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.project = make_sample(self.root / "frames")

    def test_align_focus_and_actual_pixels(self):
        result = render_project(self.project)
        self.assertEqual([(frame.dx, frame.dy) for frame in result.placements],
                         list(DEMO_ORIGINS))
        self.assertEqual(result.area, (5, 4, 474, 317))
        self.assertEqual(result.composite.size, (469, 313))
        focus = result.focus_image()
        for index, point in enumerate(((62, 112), (202, 112), (342, 112))):
            automatic, owner, rgb = result.probe(*point)
            self.assertEqual((automatic, owner), (index, index))
            dx, dy = DEMO_ORIGINS[index]
            self.assertEqual(rgb, self.project.layers[index].image.getpixel(
                (point[0] - dx, point[1] - dy)))
            self.assertEqual(focus.getpixel((point[0] - 5, point[1] - 4)), COLORS[index])

    def test_retouch_crop_and_project_round_trip(self):
        point = 202, 112
        base = render_project(replace(self.project, crop=(190, 96, 260, 175)))
        self.assertEqual(base.probe(*point)[0], 1)
        layer = self.project.layers[2]
        stroke = Stroke((196, 103, 214, 127), layer.id)
        erase = Stroke((202, 110, 206, 117), None)
        next_project = replace(self.project, crop=base.area, strokes=(stroke, erase))
        result = render_strokes(next_project, base)
        self.assertEqual(result.probe(*point), base.probe(*point))
        self.assertEqual(result.probe(200, 112)[1:], (2, layer.image.getpixel((195, 115))))
        self.assertEqual(render_strokes(replace(next_project, strokes=(stroke,)), result)
                         .probe(*point)[1], 2)
        destination = self.root / "saved" / "stack.json"
        destination.parent.mkdir()
        save_project(next_project, destination)
        restored = load_project(destination)
        replay = render_project(restored)
        self.assertEqual(replay.owners.tobytes(), result.owners.tobytes())
        self.assertEqual(replay.composite.tobytes(), result.composite.tobytes())
        png = self.root / "proof.png"
        export_png(restored, replay, png)
        with Image.open(png) as proof:
            self.assertEqual(proof.size, (70, 79))
            self.assertEqual(proof.getpixel((10, 16)), result.probe(200, 112)[2])

    def test_bounds_and_invalid_edits(self):
        with self.assertRaisesRegex(ValueError, "misses"):
            render_project(replace(self.project, crop=(-16, -16, 0, 0)))
        with self.assertRaisesRegex(ValueError, "anchor"):
            render_project(replace(self.project, anchor=(0, 0, 4, 4)))
        result = render_project(replace(self.project, crop=(0, 0, 50, 42)))
        self.assertEqual(result.area, (5, 4, 50, 42))
        self.assertIsNone(result.probe(4, 4))
        with self.assertRaisesRegex(ValueError, "source frame"):
            export_png(self.project, result, self.project.layers[0].path)

    def test_inspection_reconciles_pixels_after_retouch(self):
        crop = 190, 96, 260, 175
        base = render_project(replace(self.project, crop=crop))
        override = Stroke((196, 103, 214, 127), self.project.layers[2].id)
        project = replace(self.project, crop=crop, strokes=(override,))
        edited = render_strokes(project, base)
        report = inspect(project, edited)
        self.assertGreater(report.changed, 0)
        self.assertEqual(report.changed, report.mask.histogram()[255])
        self.assertEqual(report.pixels, sum(row.final_pixels for row in report.layers))
        self.assertEqual(report.changed, sum(row.lost for row in report.layers))
        self.assertEqual(report.changed, report.layers[2].gained)
        self.assertEqual(report.layers[0].registration.mean_difference, 0)
        self.assertEqual(report.mask.getpixel((10, 16)), 255)
        self.assertEqual(inspect(project, base).changed, 0)

    def test_regular_import_uses_first_layer_for_flat_ties(self):
        files = []
        for index, color in enumerate(("#405060", "#958a7b")):
            path = self.root / f"regular-{index}.png"
            frame = Image.new("RGB", (64 - index, 52), color)
            frame.save(path)
            files.append(path)
        project = import_frames(files)
        result = render_project(project)
        self.assertEqual(result.area, (0, 0, 63, 52))
        self.assertEqual(result.owners.getextrema(), (0, 0))
        self.assertEqual(result.probe(34, 16)[2], (64, 80, 96))


if __name__ == "__main__":
    unittest.main()
