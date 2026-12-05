"""Review spatial focus quality on one image or a selected detail."""
import csv
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

from lensrail.alignment.calibration_report import measure_anchor
from lensrail.composition.quality import Limits, review_crop
from .preview import Preview


def format_score(value):
    return "—" if value is None else f"{value:.2f}"


def table(master, labels, height):
    frame = ttk.Frame(master)
    tree = ttk.Treeview(frame, columns=labels, selectmode="browse", show="headings", height=height)
    for name in labels:
        tree.heading(name, text=name)
        tree.column(name, width=78, minwidth=42)
    scrollbar = ttk.Scrollbar(frame, command=tree.yview)
    tree.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    tree.pack(fill="both", expand=True)
    return frame, tree


class QualityDesk:
    def __init__(self, master, project, data):
        self.window = tk.Toplevel(master)
        self.window.title("Focus and exposure check")
        self.window.minsize(900, 610)
        self.project = project
        self.data = data
        self.report = None
        self.region = None
        self.tint = tk.BooleanVar(master=self.window, value=True)
        contents = ttk.Frame(self.window, padding=8)
        contents.pack(fill="both", expand=True)
        top = ttk.Frame(contents)
        top.pack(fill="x")
        self.inputs = []
        for label, initial in (("Detail floor", "1.5"), ("Clipping limit %", "10"), ("Tile side px", "64")):
            ttk.Label(top, text=label).pack(side="left", padx=(0, 4))
            variable = tk.StringVar(master=self.window, value=initial)
            field = ttk.Entry(top, textvariable=variable, width=6)
            field.pack(side="left", padx=(0, 8))
            field.bind("<Return>", lambda _: self.inspect())
            self.inputs.append(variable)
        ttk.Button(top, text="Check", command=self.inspect).pack(side="left")
        ttk.Button(top, text="Full crop", command=self.reset).pack(side="left", padx=4)
        ttk.Checkbutton(top, text="Overlay", variable=self.tint, command=self.paint).pack(side="left")
        ttk.Button(top, text="Save CSV…", command=self.export).pack(side="right")
        shell = ttk.Panedwindow(contents, orient="horizontal")
        shell.pack(fill="both", expand=True, pady=7)
        canvas = ttk.Frame(shell, padding=(0, 0, 8, 0))
        controls = ttk.Frame(shell)
        shell.add(canvas, weight=5)
        shell.add(controls, weight=4)
        self.preview = Preview(canvas, select=self.select)
        self.preview.frame.pack(fill="both", expand=True)
        tabs = ttk.Notebook(controls)
        tabs.pack(fill="both", expand=True)
        tiles, self.rows = table(tabs, ("Region", "Detail", "Clipping", "Retouch", "Finding"), 12)
        self.rows.column("Region", width=105)
        self.rows.column("Finding", width=108)
        self.rows.bind("<<TreeviewSelect>>", self.mark)
        self.rows.tag_configure("hold", foreground="#93382c")
        tabs.add(tiles, text="Output tiles")
        anchor, self.anchors = table(tabs, ("Layer", "dx", "dy", "Mark RMSE", "Contrast"), 8)
        self.anchors.column("Layer", width=120)
        tabs.add(anchor, text="Accepted mark")
        self.anchor_text = tk.StringVar(master=self.window, value="Select a layer to check the accepted mark.")
        ttk.Label(controls, textvariable=self.anchor_text, wraplength=340).pack(fill="x", pady=4)
        measured = measure_anchor(project, data)
        self.measurements = measured
        for index, item in enumerate(measured):
            self.anchors.insert("", "end", iid=str(index), values=(
                item.label, item.shift_x, item.shift_y, format_score(item.patch_rmse),
                item.edge_contrast if item.edge_contrast is not None else "—",
            ))
        self.anchors.bind("<<TreeviewSelect>>", self.select_anchor)
        self.notice = tk.StringVar(master=self.window)
        ttk.Label(contents, textvariable=self.notice, wraplength=870).pack(fill="x")
        self.inspect()

    def select_anchor(self, _event=None):
        active = self.anchors.selection()
        if active:
            datum = self.measurements[int(active[0])]
            finding = " · ".join(datum.limits) if datum.limits else "No mark finding"
            score = format_score(datum.normalized_score)
            self.anchor_text.set(f"{datum.label} · search error {score} · {finding}")

    def limits(self):
        detail, clipping, tile = [item.get() for item in self.inputs]
        try:
            return Limits(float(detail), float(clipping) / 100, int(tile))
        except (ValueError, OverflowError) as error:
            raise ValueError("Enter the detail, clipping and tile limits. " + str(error)) from error

    def inspect(self):
        try:
            report = review_crop(self.data, self.limits(), self.region)
        except ValueError as error:
            self.notice.set(str(error))
            return
        self.report = report
        self.rows.delete(*self.rows.get_children())
        for index, region in enumerate(report.regions):
            flags = report.flags(region)
            self.rows.insert("", "end", iid=str(index), tags=("hold",) if flags else (), values=(
                f"{region.box[0]}, {region.box[1]}", f"{region.mean_detail:.2f}", f"{region.clipped_share:.1%}",
                region.changed, ", ".join(flags),
            ))
        self.preview.mark(())
        overview = report.overview
        self.notice.set(f"{overview.pixels:,} pixels · detail {overview.mean_detail:.2f} · "
                        f"dark {overview.dark:,} · bright {overview.bright:,} · "
                        f"{overview.changed:,} retouched. Drag a rectangle to check a smaller region.")
        self.paint()

    def paint(self):
        if not self.report:
            return
        from lensrail.composition.comparison import to_image

        area = self.report.reference
        art = self.report.overlay if self.tint.get() else self.data.composite.crop(to_image(area, self.data.area))
        self.preview.set_image(art, area)

    def select(self, box):
        self.region = box
        self.inspect()

    def reset(self):
        self.region = None
        self.inspect()

    def mark(self, _event=None):
        active = self.rows.selection()
        if not active:
            self.preview.mark(())
            return
        region = self.report.regions[int(active[0])]
        self.preview.mark(((active[0], region.box, True),), active[0])
        layer = max(range(len(region.coverage)), key=region.coverage.__getitem__)
        name = self.project.layers[layer].label
        self.notice.set(f"Reference {region.box} · dominant output source {name} · {region.coverage[layer]:,} pixels")

    def export(self):
        if not self.report:
            return
        target = filedialog.asksaveasfilename(parent=self.window, defaultextension=".csv")
        if not target:
            return
        try:
            path = Path(target).resolve()
            if path in {layer.path for layer in self.project.layers}:
                raise ValueError("The report cannot replace a source frame.")
            with path.open("w", encoding="utf-8", newline="") as stream:
                output = csv.writer(stream)
                output.writerow(("Left", "Top", "Right", "Bottom", "Detail", "Dark", "Bright", "Retouched",
                                 "Clipped fraction", "Finding"))
                for region in self.report.regions:
                    output.writerow((*region.box, f"{region.mean_detail:.4f}", region.dark, region.bright,
                                     region.changed, f"{region.clipped_share:.4f}", ", ".join(self.report.flags(region))))
        except (OSError, ValueError) as error:
            self.notice.set(str(error))
        else:
            self.notice.set(f"Saved {Path(target).name}")
