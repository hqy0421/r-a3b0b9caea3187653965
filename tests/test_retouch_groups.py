from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from lensrail.project import Stroke, load_project, save_project
from lensrail.render import render_project, render_strokes
from lensrail.retouching.history import (
    add_stroke, begin_round, can_redo, can_undo, effective_strokes,
    finish_round, redo_round, undo_round,
)
from lensrail.samples import make_sample


class GroupedRetouchHistory(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.project = make_sample(self.root / "frames")
        self.auto = render_project(self.project)
        # Automatic focus owns this point; layer 2 is an explicit override there.
        self.point = 200, 112
        self.assertEqual(self.auto.probe(*self.point)[0], 1)
        self.layer = self.project.layers[2].id

    def _override(self, box):
        return Stroke(box, self.layer)

    def test_round_keeps_stroke_order_and_undoes_as_one_unit(self):
        project = begin_round(self.project)
        project = add_stroke(project, self._override((196, 103, 214, 127)))
        project = add_stroke(project, Stroke((202, 110, 206, 117), None))
        self.assertEqual(len(project.open_group.strokes), 2)
        drawn = render_strokes(project, self.auto)
        self.assertEqual(drawn.probe(*self.point)[1], 2)
        closed = finish_round(project)
        self.assertIsNone(closed.open_group)
        self.assertEqual(closed.applied, 1)
        undone = undo_round(closed)
        self.assertEqual((undone.applied, len(undone.groups)), (0, 1))
        back = render_strokes(undone, self.auto)
        self.assertEqual(back.probe(*self.point)[:2], (1, 1))
        redone = redo_round(undone)
        self.assertEqual(redone.applied, 1)
        again = render_strokes(redone, self.auto)
        self.assertEqual(again.owners.tobytes(), drawn.owners.tobytes())

    def test_open_round_can_be_undone_without_finishing_it(self):
        project = begin_round(self.project)
        project = add_stroke(project, self._override((196, 103, 214, 127)))
        self.assertTrue(can_undo(project))
        undone = undo_round(project)
        self.assertIsNone(undone.open_group)
        self.assertEqual((undone.applied, len(undone.groups)), (0, 1))
        self.assertEqual(render_strokes(undone, self.auto).probe(*self.point)[1], 1)
        redone = redo_round(undone)
        self.assertEqual(render_strokes(redone, self.auto).probe(*self.point)[1], 2)

    def test_undo_of_empty_open_round_just_closes_it(self):
        project = undo_round(begin_round(self.project))
        self.assertEqual(project, self.project)
        self.assertFalse(can_undo(project))

    def test_finishing_or_saving_an_empty_round_leaves_no_group(self):
        opened = begin_round(self.project)
        self.assertEqual(finish_round(opened), self.project)
        path = self.root / "empty.json"
        save_project(opened, path)
        reopened = load_project(path)
        self.assertEqual(reopened.groups, ())
        self.assertIsNone(reopened.open_group)
        self.assertEqual(reopened.applied, 0)

    def test_multiple_rounds_undo_in_reverse_and_redo_in_order(self):
        first = finish_round(add_stroke(begin_round(self.project),
                                        self._override((196, 103, 214, 127))))
        second = finish_round(add_stroke(begin_round(first),
                                         Stroke((202, 110, 206, 117), None)))
        self.assertEqual((len(second.groups), second.applied), (2, 2))
        once = undo_round(second)
        self.assertEqual(once.applied, 1)
        twice = undo_round(once)
        self.assertEqual(twice.applied, 0)
        self.assertFalse(can_undo(twice))
        self.assertEqual(redo_round(twice).applied, 1)
        self.assertEqual(redo_round(redo_round(twice)).applied, 2)

    def test_starting_a_new_round_drops_redo_history(self):
        closed = finish_round(add_stroke(begin_round(self.project),
                                         self._override((196, 103, 214, 127))))
        undone = undo_round(closed)
        self.assertTrue(can_redo(undone))
        fresh = add_stroke(begin_round(undone), self._override((198, 105, 210, 120)))
        self.assertEqual(len(fresh.groups), 0)
        self.assertFalse(can_redo(fresh))
        redone = finish_round(fresh)
        self.assertEqual(redone.applied, 1)
        self.assertEqual(len(redone.groups[0].strokes), 1)

    def test_redo_is_blocked_while_a_round_is_open(self):
        closed = finish_round(add_stroke(begin_round(self.project),
                                         self._override((196, 103, 214, 127))))
        undone = undo_round(closed)
        reopened = begin_round(undone)
        self.assertFalse(can_redo(reopened))
        self.assertIs(redo_round(reopened), reopened)

    def test_legacy_flat_strokes_render_before_grouped_rounds(self):
        legacy_stroke = self._override((196, 103, 214, 127))
        legacy = replace(self.project, strokes=(legacy_stroke,))
        base = render_project(legacy)
        grouped = finish_round(add_stroke(begin_round(legacy),
                                          Stroke((196, 103, 200, 110), None)))
        result = render_strokes(grouped, base)
        self.assertEqual(len(effective_strokes(grouped)), 2)
        # The erase inside the round lands after the legacy override.
        self.assertEqual(result.probe(198, 106)[:2], (1, 1))
        self.assertEqual(result.probe(210, 120)[1], 2)

    def test_saved_round_survives_reopen_with_undo_and_redo(self):
        project = finish_round(add_stroke(
            add_stroke(begin_round(self.project), self._override((196, 103, 214, 127))),
            Stroke((202, 110, 206, 117), None)))
        path = self.root / "grouped.json"
        save_project(project, path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["version"], 2)
        self.assertEqual(len(payload["groups"]), 1)
        self.assertEqual(payload["applied"], 1)
        reopened = load_project(path)
        self.assertEqual(reopened.groups, project.groups)
        self.assertEqual(reopened.applied, 1)
        undone = undo_round(reopened)
        self.assertEqual(render_project(undone).probe(*self.point)[1], 1)
        redone = redo_round(undone)
        self.assertEqual(render_project(redone).probe(*self.point)[1], 2)

    def test_undone_round_remains_redoable_after_reopen(self):
        project = finish_round(add_stroke(begin_round(self.project),
                                          self._override((196, 103, 214, 127))))
        path = self.root / "undone.json"
        save_project(undo_round(project), path)
        reopened = load_project(path)
        self.assertEqual((reopened.applied, len(reopened.groups)), (0, 1))
        self.assertTrue(can_redo(reopened))
        self.assertEqual(render_project(reopened).probe(*self.point)[1], 1)
        restored = redo_round(reopened)
        self.assertEqual(render_project(restored).probe(*self.point)[1], 2)

    def test_open_round_is_persisted_and_still_editable_after_reopen(self):
        project = add_stroke(begin_round(self.project),
                             self._override((196, 103, 214, 127)))
        path = self.root / "open.json"
        save_project(project, path)
        reopened = load_project(path)
        self.assertIsNotNone(reopened.open_group)
        self.assertEqual(len(reopened.open_group.strokes), 1)
        continued = add_stroke(reopened, Stroke((202, 110, 206, 117), None))
        closed = finish_round(continued)
        self.assertEqual(len(closed.groups[0].strokes), 2)

    def test_version_one_project_loads_as_legacy_editable_list(self):
        project = replace(self.project, strokes=(self._override((196, 103, 214, 127)),))
        path = self.root / "v1.json"
        save_project(project, path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["version"] = 1
        path.write_text(json.dumps(payload), encoding="utf-8")
        reopened = load_project(path)
        self.assertEqual(reopened.strokes, project.strokes)
        self.assertEqual(reopened.groups, ())
        self.assertEqual(reopened.applied, 0)
        self.assertIsNone(reopened.open_group)
        trimmed = replace(reopened, strokes=reopened.strokes[:-1])
        self.assertEqual(render_project(trimmed).probe(*self.point)[1], 1)

    def test_reject_history_position_outside_rounds(self):
        project = finish_round(add_stroke(begin_round(self.project),
                                          self._override((196, 103, 214, 127))))
        path = self.root / "bad.json"
        save_project(project, path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["applied"] = 5
        path.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "history position"):
            load_project(path)


if __name__ == "__main__":
    unittest.main()
