"""Grouped edit history for override and erase strokes.

An edit round groups the cover and erase strokes used while repairing one
detail. Strokes inside a round keep their drawing order; undo and redo treat
the whole round as one unit. Older projects keep a flat, ungrouped stroke
list that stays editable stroke by stroke.
"""

from dataclasses import replace

from lensrail.project import Stroke, StrokeGroup


def begin_round(project):
    """Open a new edit round, discarding any rounds that were undone."""
    if project.open_group is not None:
        return project
    return replace(project, groups=project.groups[:project.applied],
                   applied=project.applied, open_group=StrokeGroup(()))


def add_stroke(project, stroke: Stroke):
    """Append a stroke to the open round."""
    if project.open_group is None:
        raise ValueError("Start an edit round before adding an override or erase.")
    opened = replace(project.open_group, strokes=(*project.open_group.strokes, stroke))
    return replace(project, open_group=opened)


def finish_round(project):
    """Close the open round so it becomes one undoable unit.

    An empty round is discarded instead of being stored as a no-op group.
    """
    if project.open_group is None:
        return project
    if not project.open_group.strokes:
        return replace(project, open_group=None)
    closed = StrokeGroup(project.open_group.strokes)
    groups = (*project.groups[:project.applied], closed)
    return replace(project, groups=groups, applied=len(groups), open_group=None)


def undo_round(project):
    """Revert the latest finished round, or close and revert an open round."""
    if project.open_group is not None:
        if not project.open_group.strokes:
            return replace(project, open_group=None)
        closed = StrokeGroup(project.open_group.strokes)
        groups = (*project.groups[:project.applied], closed)
        return replace(project, groups=groups, applied=project.applied, open_group=None)
    if project.applied == 0:
        return project
    return replace(project, applied=project.applied - 1)


def redo_round(project):
    """Restore the next round that was previously undone."""
    if project.open_group is not None or project.applied >= len(project.groups):
        return project
    return replace(project, applied=project.applied + 1)


def can_undo(project) -> bool:
    return project.open_group is not None or project.applied > 0


def can_redo(project) -> bool:
    return project.open_group is None and project.applied < len(project.groups)


def effective_strokes(project) -> tuple[Stroke, ...]:
    """All strokes that currently affect the render, in drawing order."""
    grouped = tuple(
        stroke
        for group in project.groups[:project.applied]
        for stroke in group.strokes
    )
    if project.open_group is not None:
        grouped = (*grouped, *project.open_group.strokes)
    return (*project.strokes, *grouped)
