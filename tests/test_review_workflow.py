from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from PIL import Image

from lensrail.alignment.calibration_report import measure_anchor
from lensrail.composition.comparison import compare, divide
from lensrail.composition.quality import Limits, review_crop
from lensrail.composition.render import render_project, render_strokes
from lensrail.handoff.calibration_sheet import assess_training
from lensrail.handoff.proof_archive import inspect_packet, release
from lensrail.handoff.review_sheet import html_sheet
from lensrail.retouching.review import add_note, close_note, issue, load_review, save_review, sign
from lensrail.stack.catalogue import scan_folder, selected_frames, thumb
from lensrail.stack.identity import proof_identity, source_identity
from lensrail.stack.project import Stroke
from lensrail.stack.sample_frames import make_sample
from lensrail.stack.training import RunSettings, generate


class ReviewWorkflow(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = make_sample(self.root / "frames")
        self.base = render_project(self.project)

    def test_compare_crops_and_quality_use_shared_reference_space(self):
        project = replace(self.project, crop=(180, 90, 250, 155),
                          strokes=(Stroke((190, 100, 220, 141), self.project.layers[2].id),))
        modified = render_project(project)
        data = compare(self.base, modified, 0, tile=32)
        self.assertEqual(data.area, project.crop)
        self.assertEqual(data.changed, data.mask.histogram()[255])
        self.assertGreater(data.changed, 0)
        self.assertGreater(data.only_before, 0)
        self.assertEqual(data.only_after, 0)
        self.assertEqual(divide(data, 200).getpixel((0, 5)), data.before.getpixel((0, 5)))
        self.assertEqual(divide(data, 200).getpixel((40, 5)), data.after.getpixel((40, 5)))
        report = review_crop(modified, Limits(1.5, .2, 32), selection=(196, 101, 225, 130))
        self.assertEqual(report.reference, (196, 101, 225, 130))
        self.assertEqual(sum(report.overview.coverage), 29 * 29)
        self.assertEqual(sum(tile.changed for tile in report.regions), report.overview.changed)
        marks = measure_anchor(self.project, self.base)
        self.assertEqual(marks[0].patch_rmse, 0)
        self.assertEqual((marks[1].shift_x, marks[1].shift_y), (-6, 4))

    def test_review_uses_current_pixels_and_proof_readback(self):
        identity = source_identity(self.project)
        rendition = proof_identity(self.project, self.base, identity)
        review = issue("Wide <slide>", identity, rendition, self.base.area)
        review = add_note(review, (200, 100, 210, 115), "halo", "Owen", "Observed <halo>")
        with self.assertRaisesRegex(ValueError, "Resolve all"):
            sign(review, "Ada", identity, rendition)
        note = review.notes[0]
        done = close_note(review, note.key, "Ada", "Confirmed expected reflection")
        final = sign(done, "Ada", identity, rendition)
        path = self.root / "review.json"
        save_review(final, path)
        self.assertEqual(load_review(path), final)
        data = release(self.project, self.base, final)
        proof = inspect_packet(data)
        self.assertTrue(proof.signed)
        self.assertEqual(proof.image.tobytes(), self.base.composite.tobytes())
        self.assertIn("Observed &lt;halo&gt;", html_sheet(proof.image, proof.review))
        changed_project = replace(self.project, strokes=(Stroke((192, 96, 226, 132), self.project.layers[2].id),))
        with self.assertRaisesRegex(ValueError, "current stack"):
            release(changed_project, render_strokes(changed_project, self.base), final)
        tampered = BytesIO()
        with ZipFile(BytesIO(data)) as old, ZipFile(tampered, "w") as new:
            for name in old.namelist():
                payload = old.read(name) + (b"altered" if name == "focus.png" else b"")
                new.writestr(name, payload)
        with self.assertRaisesRegex(ValueError, "does not match"):
            inspect_packet(tampered.getvalue())

    def test_source_intake_rejects_bad_frames_and_preserves_requested_order(self):
        path = self.project.layers[0].path.parent
        broken = path / "10-damaged.png"
        broken.write_bytes(b"not PNG")
        Image.new("RGB", (15, 25)).save(path / "11-small.png")
        (path / "field-notes.txt").write_text("operator", encoding="utf-8")
        report = scan_folder(path)
        self.assertEqual(report.other, 1)
        self.assertEqual(len(report.choices), 5)
        self.assertFalse(report.find(broken).usable)
        self.assertEqual(sum(item.usable for item in report.choices), 3)
        order = [self.project.layers[1].path, self.project.layers[0].path]
        self.assertEqual(selected_frames(order, report), order)
        self.assertEqual(thumb(report.find(order[0]), (160, 100)).height, 100)
        with self.assertRaisesRegex(ValueError, "marked ready"):
            selected_frames([order[0], broken], report)

    def test_training_target_replays_real_registration_and_three_regions(self):
        run = generate(self.root, RunSettings("Fine ruling", "Etched glass", 4, 7, 0))
        rendered = render_project(run.project)
        review = assess_training(run, rendered)
        self.assertTrue(review.correctly_registered)
        self.assertEqual(len(review.targets), 3)
        self.assertTrue(all(.4 < item.share <= 1 for item in review.targets))
        self.assertTrue((run.directory / "capture-plan.json").is_file())
