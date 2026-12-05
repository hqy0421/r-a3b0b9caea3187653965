"""Pixel comparison of two project states on the same reference grid."""
import csv
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from lensrail.composition.comparison import color_overlay, compare, divide
from lensrail.composition.render import render_project
from lensrail.stack.identity import pixels_identity
from lensrail.stack.project import load_project
from .preview import Preview


VIEWS = ("Overlay", "Swipe", "Previous", "Current", "Difference")


class CompareDesk:
    def __init__(self, master, project, rendition, current_path=None):
        self.window = tk.Toplevel(master)
        self.window.title("Compare saved render")
        self.window.minsize(875, 560)
        self.current = rendition
        self.reference = pixels_identity(project.layers[0].image)
        self.reference_path = None
        self.current_paths = {layer.path.resolve() for layer in project.layers}
        if current_path is not None:
            self.current_paths.add(current_path.resolve())
        self.previous_paths = set()
        self.previous = None
        self.data = None
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(1, weight=1)
        controls = ttk.Frame(self.window, padding=8)
        controls.grid(row=0, column=0, sticky="ew")
        ttk.Button(controls, text="Open previous project…", command=self.open_project).pack(side="left")
        ttk.Label(controls, text="Tolerance").pack(side="left", padx=(10, 4))
        self.threshold = tk.StringVar(master=self.window, value="4")
        spin = ttk.Spinbox(controls, textvariable=self.threshold, from_=0, to=254, width=5)
        spin.pack(side="left")
        spin.bind("<Return>", lambda _: self.refresh())
        ttk.Button(controls, text="Compare", command=self.refresh).pack(side="left", padx=5)
        self.view = ttk.Combobox(controls, state="readonly", values=VIEWS, width=16)
        self.view.current(0)
        self.view.pack(side="left")
        self.view.bind("<<ComboboxSelected>>", lambda _: self.paint())
        self.export_button = ttk.Button(controls, text="Save difference table…", command=self.export, state="disabled")
        self.export_button.pack(side="right")

        panes = ttk.Panedwindow(self.window, orient="horizontal")
        panes.grid(row=1, column=0, sticky="nsew")
        display = ttk.Frame(panes, padding=(8, 0, 8, 6))
        details = ttk.Frame(panes, padding=(2, 0, 8, 6))
        panes.add(display, weight=5)
        panes.add(details, weight=2)
        self.preview = Preview(display, probe=self.probe)
        self.preview.frame.pack(fill="both", expand=True)
        blend = ttk.Frame(display)
        blend.pack(fill="x", pady=5)
        self.control = tk.StringVar(master=self.window, value="Overlay strength")
        ttk.Label(blend, textvariable=self.control).pack(side="left")
        self.adjust = ttk.Scale(blend, from_=0, to=100, orient="horizontal", command=lambda _: self.paint())
        self.adjust.set(60)
        self.adjust.pack(side="left", fill="x", expand=True, padx=(6, 0))

        ttk.Label(details, text="Changed areas").pack(anchor="w")
        columns = (("Region", 140), ("Pixels", 56), ("Max", 45))
        self.cells = ttk.Treeview(details, columns=[name for name, _ in columns], show="headings",
                                  height=14, selectmode="browse")
        for name, width in columns:
            self.cells.heading(name, text=name)
            self.cells.column(name, width=width, minwidth=38)
        scrollbar = ttk.Scrollbar(details, command=self.cells.yview)
        self.cells.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.cells.pack(fill="both", expand=True)
        self.cells.bind("<<TreeviewSelect>>", self.select_cell)
        self.summary = tk.StringVar(master=self.window, value="Open a saved project with the same reference frame.")
        ttk.Label(self.window, textvariable=self.summary, padding=(8, 5, 8, 8)).grid(row=2, column=0, sticky="ew")
        self.preview.set_image(rendition.composite, rendition.area)

    def open_project(self):
        chosen = filedialog.askopenfilename(parent=self.window, filetypes=[("LensRail project", "*.json")])
        if not chosen:
            return
        try:
            self.load(Path(chosen))
        except (ValueError, OSError, KeyError, TypeError) as error:
            messagebox.showerror("Compare projects", str(error), parent=self.window)

    def load(self, path):
        earlier = load_project(path)
        if pixels_identity(earlier.layers[0].image) != self.reference:
            raise ValueError("The old project uses a different reference frame.")
        result = render_project(earlier)
        data = compare(result, self.current, int(self.threshold.get()))
        self.previous_paths = {layer.path.resolve() for layer in earlier.layers}
        self.previous_paths.add(path.resolve())
        self.previous, self.data, self.reference_path = result, data, path
        self.update_table()

    def refresh(self):
        if self.previous is None:
            return
        try:
            self.data = compare(self.previous, self.current, int(self.threshold.get()))
        except ValueError as error:
            self.summary.set(str(error))
        else:
            self.update_table()

    def update_table(self):
        self.cells.delete(*self.cells.get_children())
        self.ordered = sorted(self.data.cells, key=lambda cell: (-cell.differing_pixels, cell.box))
        for index, cell in enumerate(self.ordered):
            area = f"{cell.box[0]}, {cell.box[1]}  ·  {cell.box[2]} × {cell.box[3]}"
            self.cells.insert("", "end", iid=str(index), values=(area, cell.differing_pixels, cell.peak))
        self.preview.mark(())
        self.summary.set(f"{self.reference_path.name} · {self.data.changed:,}/{self.data.pixels:,} changed pixels · "
                         f"crop-only {self.data.only_before:,} earlier, {self.data.only_after:,} current")
        self.export_button.state(["!disabled"])
        self.paint()

    def paint(self):
        if not self.data:
            return
        mode = self.view.get()
        progress = float(self.adjust.get()) / 100
        self.control.set("Split position" if mode == "Swipe" else "Overlay strength")
        self.adjust.state(["!disabled"] if mode in ("Overlay", "Swipe") else ["disabled"])
        if mode == "Overlay":
            image = color_overlay(self.data, progress)
        elif mode == "Swipe":
            x = self.data.area[0] + round(self.data.after.width * progress)
            image = divide(self.data, x)
        elif mode == "Previous":
            image = self.data.before
        elif mode == "Current":
            image = self.data.after
        else:
            image = self.data.difference
        self.preview.set_image(image, self.data.area)

    def probe(self, x, y):
        label = f"Reference {x}, {y}"
        if not self.data:
            return label
        point = x - self.data.area[0], y - self.data.area[1]
        before = self.data.before.getpixel(point)
        after = self.data.after.getpixel(point)
        return label + f" · RGB {before} → {after}"

    def select_cell(self, _event=None):
        selection = self.cells.selection()
        if selection:
            index = int(selection[0])
            self.preview.mark([(selection[0], self.ordered[index].box, True)], selection[0])
        else:
            self.preview.mark(())

    def export(self):
        if not self.data:
            return
        path = filedialog.asksaveasfilename(parent=self.window, defaultextension=".csv")
        if not path:
            return
        try:
            destination = Path(path).resolve()
            if destination in self.current_paths or destination in self.previous_paths:
                raise ValueError("A difference table cannot overwrite a project or source frame.")
            with destination.open("w", encoding="utf-8", newline="") as output:
                writer = csv.writer(output)
                writer.writerow(("Reference left", "Reference top", "Right exclusive", "Bottom exclusive",
                                 "Pixels over tolerance", "Peak difference", "Mean difference"))
                for cell in self.ordered:
                    writer.writerow((*cell.box, cell.differing_pixels, cell.peak, f"{cell.mean:.4f}"))
        except (OSError, ValueError) as error:
            self.summary.set(str(error))
        else:
            self.summary.set(f"Saved {Path(path).name} at tolerance {self.data.tolerance}")
