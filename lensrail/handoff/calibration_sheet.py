"""Compare a training reconstruction with the known locations of its sharp targets."""
import csv
from dataclasses import dataclass
from pathlib import Path

from PIL import ImageChops, ImageStat

from lensrail.alignment.registration import intersect
from lensrail.composition.comparison import to_image
from lensrail.stack.training import TrainingRun


@dataclass(frozen=True)
class TargetReading:
    number: int
    box: tuple
    expected_frame: int
    covered: int
    expected_winner: int
    mean_error: float

    @property
    def share(self):
        return self.expected_winner / self.covered


@dataclass(frozen=True)
class Results:
    targets: tuple[TargetReading, ...]
    shifts: tuple[tuple[int, int, int, int], ...]

    @property
    def correctly_registered(self):
        return all((dx, dy) == (actual_x, actual_y) for dx, dy, actual_x, actual_y in self.shifts)


def assess_training(run: TrainingRun, result):
    expected = tuple((dx, dy, item.dx, item.dy) for (dx, dy), item in
                     zip(run.origins, result.placements, strict=True))
    measurements = []
    for index, known in enumerate(run.zones):
        region = intersect(result.area, known)
        if region is None:
            continue
        crop = to_image(region, result.area)
        owning = result.owners.crop(crop)
        delta = ImageChops.difference(run.reference.crop(region), result.composite.crop(crop))
        error = sum(ImageStat.Stat(delta).mean) / 3
        measurements.append(TargetReading(index + 1, region, index + 1, owning.width * owning.height,
                                          owning.histogram()[index], error))
    return Results(tuple(measurements), expected)


def save_training_report(path: Path, result: Results):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("Frame", "Expected X", "Expected Y", "Actual X", "Actual Y"))
        for index, shift in enumerate(result.shifts, start=1):
            writer.writerow((index, *shift))
        writer.writerow(())
        writer.writerow(("Target", "Left", "Top", "Right", "Bottom", "Expected frame", "Pixels", "Correct source",
                         "Correct source fraction", "Mean RGB error"))
        for reading in result.targets:
            writer.writerow((reading.number, *reading.box, reading.expected_frame, reading.covered,
                             reading.expected_winner, f"{reading.share:.5f}", f"{reading.mean_error:.4f}"))
