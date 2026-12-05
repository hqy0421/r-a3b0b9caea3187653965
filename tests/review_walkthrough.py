"""Exercise real Tk inspection windows and proof readback using the native editor."""
from dataclasses import replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import tkinter as tk
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lensrail.composition.render import render_project, render_strokes
from lensrail.handoff.proof_archive import open_packet
from lensrail.retouching.review import add_note, close_note, sign
from lensrail.stack.project import Stroke, save_project
from lensrail.stack.sample_frames import make_sample
from lensrail.stack.training import RunSettings
from lensrail.workshop.archive_desk import ArchiveDesk
from lensrail.workshop.compare_desk import CompareDesk
from lensrail.workshop.drawing_desk import Desk
from lensrail.workshop.intake_desk import IntakeDesk
from lensrail.workshop.quality_desk import QualityDesk
from lensrail.workshop.review_desk import ReviewDesk
from lensrail.workshop.training_desk import TrainingDesk


def main():
    root = tk.Tk()
    try:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            editor = Desk(root)
            project = make_sample(folder / "frames")
            assert editor.use_training(project)
            original = render_project(project)
            before = folder / "reference.json"
            save_project(project, before)
            changed = replace(project, strokes=(Stroke((190, 99, 227, 129), project.layers[2].id),))
            result = render_strokes(changed, original)
            comparator = CompareDesk(root, changed, result)
            comparator.load(before)
            comparator.view.set("Swipe")
            comparator.paint()
            image_report = QualityDesk(root, changed, result)
            image_report.select((182, 92, 235, 140))
            root.update()
            assert comparator.cells.get_children()
            assert image_report.report.reference == (182, 92, 235, 140)

            review = ReviewDesk(root, changed, result, "Slanted target")
            review.record = add_note(review.record, (192, 101, 210, 120), "halo", "Owen", "Test mark")
            review.record = close_note(review.record, review.record.notes[0].key, "Alex", "Expected on chart")
            review.record = sign(review.record, "Alex", review.source, review.rendition)
            review.redraw()
            output = folder / "proof.zip"
            with patch("lensrail.workshop.review_desk.filedialog.asksaveasfilename", return_value=str(output)):
                review.export()
            assert open_packet(output).signed
            receiver = ArchiveDesk(root)
            receiver.load(output)
            receiver.mode.set("Focus map")
            receiver.paint()
            assert len(receiver.findings.get_children()) == 1

            intake = IntakeDesk(root, lambda paths: len(paths) == 2)
            intake.read(project.layers[0].path.parent)
            intake.listing.selection_set("0")
            intake.add()
            intake.listing.selection_set("1")
            intake.add()
            intake.open()
            assert not intake.window.winfo_exists()
            trainer = TrainingDesk(root, editor.use_training, lambda: (editor.project, editor.result))
            trainer.start(folder, RunSettings("Mixed detail", "Printed chart", 4, 6, 0))
            assert trainer.metrics.correctly_registered
            root.update()
            print("Tk review: opened and compared a saved stack, checked a crop, exported and reopened signed proof, selected frames and generated a chart")
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
