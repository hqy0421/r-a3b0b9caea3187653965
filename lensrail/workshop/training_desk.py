"""Create a controlled practice stack and compare its render against the target."""
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

from lensrail.composition.render import render_project
from lensrail.handoff.calibration_sheet import assess_training, save_training_report
from lensrail.stack.training import PALETTES, PATTERNS, RunSettings, generate
from .preview import Preview


class TrainingDesk:
    def __init__(self, master, accept, current):
        self.window = tk.Toplevel(master)
        self.window.title("Practice with a calibration chart")
        self.window.minsize(930, 600)
        self.run = None
        self.rendition = None
        self.metrics = None
        self.accept = accept
        self.current = current
        outer = ttk.Frame(self.window, padding=8)
        outer.pack(fill="both", expand=True)
        tools = ttk.Frame(outer)
        tools.pack(fill="x", pady=(0, 7))
        self.pattern = self.menu(tools, "Mark type", PATTERNS)
        self.palette = self.menu(tools, "Target stock", tuple(PALETTES))
        self.blur = self.number(tools, "Blur px", 3.2)
        self.drift = self.number(tools, "Shift px", 6)
        self.level = self.number(tools, "Exposure delta", 0)
        ttk.Button(tools, text="Generate practice stack…", command=self.make).pack(side="right", anchor="s")

        switches = ttk.Frame(outer)
        switches.pack(fill="x")
        self.view = self.menu(switches, "Inspect", ("Sharp target", "Composite", "Focus map"), width=16)
        self.view.bind("<<ComboboxSelected>>", lambda _: self.paint())
        self.take = ttk.Button(switches, text="Open in working editor", command=self.adopt, state="disabled")
        self.take.pack(side="right", anchor="s")
        self.update = ttk.Button(switches, text="Check current editor", command=self.recheck, state="disabled")
        self.update.pack(side="right", anchor="s", padx=(0, 5))
        self.exporter = ttk.Button(switches, text="Save observations…", command=self.export, state="disabled")
        self.exporter.pack(side="right", anchor="s", padx=(0, 5))

        step = ttk.Panedwindow(outer, orient="horizontal")
        step.pack(fill="both", expand=True, pady=(7, 0))
        view = ttk.Frame(step, padding=(0, 0, 8, 0))
        review = ttk.Frame(step)
        step.add(view, weight=6)
        step.add(review, weight=3)
        self.picture = Preview(view, min_height=330)
        self.picture.frame.pack(fill="both", expand=True)
        self.legend = tk.StringVar(master=self.window)
        ttk.Label(review, textvariable=self.legend, wraplength=282, justify="left").pack(fill="x")
        self.shifts = self.table(review, "Expected and actual offsets", ("Frame", "Expected", "Actual"), 4)
        self.zones = self.table(review, "Sharp target areas", ("Zone", "Winner", "Mean RGB error"), 4)
        self.zones.bind("<<TreeviewSelect>>", self.choose)
        self.caption = tk.StringVar(master=self.window)
        ttk.Label(outer, textvariable=self.caption, wraplength=870, padding=(0, 6, 0, 0)).pack(fill="x")

    @staticmethod
    def menu(master, label, options, width=15):
        holder = ttk.Frame(master)
        holder.pack(side="left", padx=(0, 7), anchor="s")
        ttk.Label(holder, text=label).pack(anchor="w")
        field = ttk.Combobox(holder, values=options, state="readonly", width=width)
        field.pack(fill="x")
        field.current(0)
        return field

    @staticmethod
    def number(master, label, value):
        holder = ttk.Frame(master)
        holder.pack(side="left", padx=(0, 7), anchor="s")
        ttk.Label(holder, text=label).pack(anchor="w")
        field = ttk.Entry(holder, width=9)
        field.insert(0, str(value))
        field.pack()
        return field

    @staticmethod
    def table(master, title, columns, height):
        ttk.Label(master, text=title).pack(anchor="w", pady=(8, 1))
        widget = ttk.Treeview(master, columns=columns, height=height, selectmode="browse", show="headings")
        for field in columns:
            widget.heading(field, text=field)
            widget.column(field, width=78, minwidth=43)
        widget.pack(fill="x")
        return widget

    def settings(self):
        try:
            return RunSettings(self.pattern.get(), self.palette.get(), float(self.blur.get()),
                               int(self.drift.get()), int(self.level.get()))
        except (ValueError, OverflowError) as error:
            raise ValueError("Check blur, shift and exposure values. " + str(error)) from error

    def make(self):
        try:
            config = self.settings()
        except ValueError as error:
            self.caption.set(str(error))
            return
        path = filedialog.askdirectory(parent=self.window, title="Choose a parent folder for the new practice frames")
        if not path:
            return
        try:
            self.start(Path(path), config)
        except (OSError, ValueError) as error:
            self.caption.set(str(error))

    def start(self, path, settings):
        run = generate(path, settings)
        result = render_project(run.project)
        self.run = run
        self.show(result)
        self.take.state(["!disabled"])
        self.update.state(["!disabled"])
        self.exporter.state(["!disabled"])
        self.caption.set(f"Created practice frames in {run.directory}")

    def show(self, rendering):
        self.rendition = rendering
        self.metrics = assess_training(self.run, rendering)
        self.shifts.delete(*self.shifts.get_children())
        self.zones.delete(*self.zones.get_children())
        for index, (want_x, want_y, have_x, have_y) in enumerate(self.metrics.shifts, start=1):
            self.shifts.insert("", "end", values=(index, f"{want_x:+}, {want_y:+}", f"{have_x:+}, {have_y:+}"))
        for reading in self.metrics.targets:
            zone = str(reading.number)
            self.zones.insert("", "end", iid=zone, values=(zone, f"{reading.share:.1%}", f"{reading.mean_error:.3f}"))
        self.picture.mark(())
        state = "Expected alignment matches" if self.metrics.correctly_registered else "Offsets differ from the chart"
        self.legend.set(state + ". Winner is the fraction of each target area taken from its sharp frame.")
        self.paint()

    def compare_area(self):
        return self.rendition.area

    def paint(self):
        if not self.run:
            return
        view, result = self.view.get(), self.rendition
        if view == "Focus map":
            image = result.focus_image()
        elif view == "Composite":
            image = result.composite
        else:
            image = self.run.reference.crop(self.compare_area())
        self.picture.set_image(image, self.compare_area())
        self.choose()

    def choose(self, _event=None):
        active = self.zones.selection()
        if not active or not self.metrics:
            self.picture.mark(())
            return
        chosen = next(entry for entry in self.metrics.targets if str(entry.number) == active[0])
        self.picture.mark(((chosen.number, chosen.box, True),), chosen.number)
        self.caption.set(f"Zone {chosen.number}: {chosen.expected_winner:,} of {chosen.covered:,} pixels use the sharp frame.")

    def adopt(self):
        if self.run is not None and self.accept(self.run.project):
            self.caption.set("Practice stack is open in the working editor.")

    def recheck(self):
        if not self.run:
            return
        project, result = self.current()
        if project is None or result is None or (
            tuple(layer.id for layer in project.layers) != tuple(layer.id for layer in self.run.project.layers)
        ):
            self.caption.set("Open this practice stack in the editor first.")
            return
        self.show(result)
        self.caption.set("Compared the editor's current crop and focus result.")

    def export(self):
        if not self.metrics:
            return
        path = filedialog.asksaveasfilename(parent=self.window, defaultextension=".csv", initialfile="chart-review.csv")
        if path:
            try:
                output = Path(path).resolve()
                if output in {layer.path for layer in self.run.project.layers}:
                    raise ValueError("The review cannot replace a practice frame.")
                save_training_report(output, self.metrics)
            except (OSError, ValueError) as error:
                self.caption.set(str(error))
            else:
                self.caption.set(f"Saved {output.name}")
