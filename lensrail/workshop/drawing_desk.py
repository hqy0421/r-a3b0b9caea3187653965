"""Tk desktop entry point for inspection, editing and export."""

from dataclasses import replace
from math import floor
from pathlib import Path
from tempfile import mkdtemp
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from lensrail.project import import_frames, load_project, save_project, Stroke
from lensrail.registration import intersect
from lensrail.render import COLORS, export_png, render_project, render_strokes
from lensrail.retouching.history import (
    add_stroke, begin_round, can_redo, can_undo, effective_strokes,
    finish_round, redo_round, undo_round,
)
from lensrail.samples import make_sample
from .inspection_panel import InspectionPanel
from .compare_desk import CompareDesk
from .archive_desk import ArchiveDesk
from .review_desk import ReviewDesk
from .intake_desk import IntakeDesk
from .quality_desk import QualityDesk
from .training_desk import TrainingDesk

VIEWS = ("Composite", "Focus map", "Aligned frame", "Reference")
MODES = ("Inspect", "Align", "Crop", "Override", "Erase")
BG = "#192229"
PANEL = "#22303a"
INK = "#eef2eb"
MUTED = "#b4c5c8"
ACCENT = "#f2bc77"
CANVAS = "#10181d"


class Desk:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.project = None
        self.result = None
        self.project_path = None
        self.dirty = False
        self.drag = None
        self.drag_item = None
        self.viewport = None
        self.photo = None
        self.view = tk.StringVar(value=VIEWS[0])
        self.mode = tk.StringVar(value=MODES[0])
        self.status = tk.StringVar(value="Load a frame stack or create the geometric sample.")
        self.metadata = tk.StringVar(value="No stack loaded")
        self._styles()
        self._layout()
        self._menu()
        self._sync_history_controls()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def _styles(self):
        self.root.configure(bg=BG)
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=INK, font=("TkDefaultFont", 10))
        style.configure("TButton", background=PANEL, padding=(9, 6))
        style.map("TButton", background=[("active", "#394e57")])
        style.configure("TCombobox", fieldbackground=PANEL, arrowcolor=INK, padding=4)
        style.map("TCombobox", fieldbackground=[("readonly", PANEL)],
                  foreground=[("readonly", INK)])
        style.configure("Title.TLabel", foreground=INK, font=("TkDefaultFont", 21, "bold"))
        style.configure("Muted.TLabel", foreground=MUTED)

    def _layout(self):
        self.root.title("LensRail")
        self.root.geometry("1060x690")
        self.root.minsize(830, 490)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)
        top = ttk.Frame(self.root, padding=(16, 11))
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, text="LensRail", style="Title.TLabel").pack(side="left")
        for label, action in (
            ("Load frames", self.open_frames), ("Sample slide", self.open_sample),
            ("Export PNG", self.save_composite),
        ):
            ttk.Button(top, text=label, command=action).pack(side="right", padx=(6, 0))

        body = ttk.Frame(self.root, padding=(16, 0, 16, 0))
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)
        controls = ttk.Frame(body)
        controls.grid(row=0, column=0, sticky="ew", pady=(0, 7))
        ttk.Label(controls, text="View").pack(side="left", padx=(0, 5))
        view = ttk.Combobox(controls, values=VIEWS, textvariable=self.view,
                            state="readonly", width=16)
        view.pack(side="left", padx=(0, 12))
        view.bind("<<ComboboxSelected>>", lambda event: self._paint())
        ttk.Label(controls, text="Tool").pack(side="left", padx=(0, 5))
        mode = ttk.Combobox(controls, values=MODES, textvariable=self.mode,
                            state="readonly", width=10)
        mode.pack(side="left")
        mode.bind("<<ComboboxSelected>>", lambda event: self.set_mode(self.mode.get()))

        self.canvas = tk.Canvas(body, bg=CANVAS, highlightthickness=0, cursor="crosshair")
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.canvas.bind("<Configure>", lambda event: self._paint())
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._move)
        self.canvas.bind("<ButtonRelease-1>", self._release)

        sidebar = ttk.Frame(body, padding=(13, 1, 0, 0))
        sidebar.grid(row=0, column=1, rowspan=2, sticky="nsew")
        ttk.Label(sidebar, text="Focus layers").pack(anchor="w", pady=(4, 7))
        self.layers = tk.Listbox(sidebar, width=30, height=10, bg=PANEL, fg=INK,
                                 selectbackground="#3b525e", selectforeground=INK,
                                 borderwidth=0, highlightthickness=0, exportselection=False)
        self.layers.pack(fill="both", expand=True)
        self.layers.bind("<<ListboxSelect>>", lambda event: self._paint())
        ttk.Label(sidebar, textvariable=self.metadata, style="Muted.TLabel",
                  wraplength=235, justify="left").pack(anchor="w", pady=(11, 10))
        self.round_button = ttk.Button(sidebar, text="Begin edit round",
                                       command=self.toggle_round)
        self.round_button.pack(fill="x", pady=2)
        self.undo_button = ttk.Button(sidebar, text="Undo edit round",
                                      command=self.undo_override)
        self.undo_button.pack(fill="x", pady=2)
        self.redo_button = ttk.Button(sidebar, text="Redo edit round",
                                      command=self.redo_override)
        self.redo_button.pack(fill="x", pady=2)
        ttk.Button(sidebar, text="Use full shared coverage",
                   command=self.reset_crop).pack(fill="x", pady=2)
        ttk.Button(sidebar, text="Clear alignment",
                   command=self.clear_alignment).pack(fill="x", pady=2)
        ttk.Label(self.root, textvariable=self.status, style="Muted.TLabel",
                  padding=(16, 10)).grid(row=2, column=0, sticky="ew")

    def _menu(self):
        bar = tk.Menu(self.root)
        menu = tk.Menu(bar, tearoff=False)
        for label, action in (
            ("Load frames…", self.open_frames), ("Inspect source folder…", self.open_intake),
            ("Create sample slide…", self.open_sample), ("Practice with a chart…", self.open_training),
            ("Open project…", self.open_project), ("Save project", self.save),
            ("Save project as…", lambda: self.save(save_as=True)),
            ("Export composite PNG…", self.save_composite),
            ("Export focus map PNG…", lambda: self.save_composite(focus_map=True)),
            ("Exit", self.close),
        ):
            menu.add_command(label=label, command=action)
        bar.add_cascade(label="File", menu=menu)
        tools = tk.Menu(bar, tearoff=False)
        tools.add_command(label="Stack inspection…", command=self.open_inspection)
        tools.add_command(label="Compare saved render…", command=self.open_comparison)
        tools.add_command(label="Review current proof…", command=self.open_proof_review)
        tools.add_command(label="Open proof from ZIP…", command=lambda: ArchiveDesk(self.root))
        tools.add_command(label="Focus and exposure check…", command=self.open_quality)
        bar.add_cascade(label="Review", menu=tools)
        self.root.configure(menu=bar)

    def open_inspection(self):
        if self.project is None or self.result is None:
            messagebox.showinfo("Stack inspection", "Open or import a stack first.", parent=self.root)
            return
        InspectionPanel(self.root, self.project, self.result)

    def open_comparison(self):
        if self.project is None or self.result is None:
            messagebox.showinfo("Compare projects", "Open or import a stack first.", parent=self.root)
            return
        CompareDesk(self.root, self.project, self.result, self.project_path)

    def open_proof_review(self):
        if self.project is None or self.result is None:
            messagebox.showinfo("Review proof", "Open or import a stack first.", parent=self.root)
            return
        label = self.project_path.stem if self.project_path else "Untitled stack"
        ReviewDesk(self.root, self.project, self.result, label, self.project_path)

    def open_quality(self):
        if self.project is None or self.result is None:
            messagebox.showinfo("Focus and exposure", "Open or import a stack first.", parent=self.root)
            return
        QualityDesk(self.root, self.project, self.result)

    def open_intake(self):
        IntakeDesk(self.root, self.import_selected)

    def open_training(self):
        TrainingDesk(self.root, self.use_training, lambda: (self.project, self.result))

    def use_training(self, project):
        if not self._allow_replace():
            return False
        return self._load(lambda: project, dirty=True)

    def import_selected(self, paths):
        if not self._allow_replace():
            return False
        return self._load(lambda: import_frames(paths), dirty=True)

    def _allow_replace(self):
        if not self.dirty:
            return True
        answer = messagebox.askyesnocancel("Save changes", "Save the current stack before leaving?",
                                          parent=self.root)
        return answer is False or (answer is True and self.save())

    def close(self):
        if self._allow_replace():
            self.root.destroy()

    def _failure(self, error):
        messagebox.showerror("LensRail", str(error), parent=self.root)

    def open_frames(self):
        paths = filedialog.askopenfilenames(
            parent=self.root, title="Select stack frames in focal order",
            filetypes=(("Images", "*.png *.jpg *.jpeg *.tif *.tiff"), ("All files", "*")),
        )
        if paths and self._allow_replace():
            self._load(lambda: import_frames(paths), dirty=True)

    def open_sample(self):
        parent = filedialog.askdirectory(parent=self.root, title="Choose where to create the sample")
        if parent and self._allow_replace():
            self._load(lambda: make_sample(mkdtemp(dir=parent, prefix="lensrail-slide-")), dirty=True)

    def open_project(self):
        path = filedialog.askopenfilename(parent=self.root, title="Open LensRail project",
                                          filetypes=(("LensRail", "*.json"),))
        if path and self._allow_replace():
            self._load(lambda: load_project(path), path=Path(path))

    def _load(self, factory, *, path=None, dirty=False):
        try:
            project = factory()
            result = render_project(project)
        except (OSError, ValueError, KeyError, TypeError, AttributeError,
                Image.DecompressionBombError) as error:
            self._failure(error)
            return False
        self.view.set(VIEWS[0])
        self.mode.set(MODES[0])
        self.project_path = path
        self._show(project, result, dirty, layer=0)
        self.status.set("Choose Align to locate a calibration mark, or click to inspect a pixel.")
        return True

    def save(self, *, save_as=False):
        if self.project is None:
            return False
        path = self.project_path
        if path is None or save_as:
            name = filedialog.asksaveasfilename(parent=self.root, defaultextension=".json",
                                                filetypes=(("LensRail", "*.json"),))
            if not name:
                return False
            path = Path(name)
        try:
            project = finish_round(self.project)
            save_project(project, path)
        except (OSError, ValueError) as error:
            self._failure(error)
            return False
        self.project = project
        self.project_path = path
        self.dirty = False
        self._title()
        self._sync_history_controls()
        self.status.set(f"Saved project {path.name}")
        return True

    def save_composite(self, *, focus_map=False):
        if self.project is None:
            self.status.set("Load a stack before exporting.")
            return
        name = filedialog.asksaveasfilename(parent=self.root, defaultextension=".png",
                                            filetypes=(("PNG image", "*.png"),))
        if not name:
            return
        path = Path(name)
        try:
            if self.project_path and self.project_path.resolve() == path.resolve():
                raise ValueError("Choose a path other than the open project.")
            export_png(self.project, self.result, path, focus_map=focus_map)
        except (OSError, ValueError) as error:
            self._failure(error)
            return
        self.status.set(f"Exported {path.name} ({self.result.composite.width} × "
                        f"{self.result.composite.height} pixels)")

    def _selected(self):
        return next(iter(self.layers.curselection()), 0)

    def _title(self):
        name = self.project_path.name if self.project_path else "Untitled stack"
        self.root.title(f"LensRail   |   {name}{' *' if self.dirty else ''}")

    def _show(self, project, result, dirty, *, layer):
        self.project, self.result, self.dirty = project, result, dirty
        self.layers.delete(0, "end")
        for index, placement in enumerate(result.placements):
            source = placement.layer
            self.layers.insert("end", f" {source.label}  [{placement.dx:+}, {placement.dy:+}]")
            self.layers.itemconfigure(index, fg="#%02x%02x%02x" % COLORS[index])
        self.layers.selection_set(layer)
        self.layers.see(layer)
        width, height = result.composite.size
        self.metadata.set(f"Output {width} × {height} px\n"
                          f"Shared coverage {result.coverage}\n"
                          f"Edit marks {len(effective_strokes(project))}")
        self._title()
        self._paint()
        self._sync_history_controls()

    def _change(self, project, *, strokes_only=False, reuse_placement=False):
        try:
            if strokes_only:
                result = render_strokes(project, self.result)
            else:
                result = render_project(project, self.result.placements if reuse_placement else None)
        except ValueError as error:
            self.status.set(str(error))
            return False
        self._show(project, result, True, layer=self._selected())
        return True

    def set_mode(self, mode):
        self.mode.set(mode)
        if mode == "Align":
            self.view.set("Reference")
        elif mode != "Inspect":
            self.view.set("Composite")
        self._paint()
        self.status.set({
            "Align": "Drag around a recognizable mark in the reference frame.",
            "Crop": "Drag an output rectangle within the current view.",
            "Override": "Choose a focus layer, then drag over the area to copy its aligned pixels.",
            "Erase": "Drag to return a region to automatic selection.",
            "Inspect": "Click to inspect final and automatic sources at a pixel.",
        }[mode])

    def _is_legacy(self):
        project = self.project
        return not project.groups and project.open_group is None

    def _sync_history_controls(self):
        if self.project is None:
            for button in (self.round_button, self.undo_button, self.redo_button):
                button.state(("disabled",))
            return
        project = self.project
        if project.open_group is None:
            self.round_button.config(text="Begin edit round")
        else:
            self.round_button.config(text="Finish edit round")
        self.round_button.state(("!disabled",))
        if self._is_legacy():
            self.undo_button.config(text="Undo last override or erase")
            self.undo_button.state(("!disabled",) if project.strokes else ("disabled",))
            self.redo_button.state(("disabled",))
        else:
            self.undo_button.config(text="Undo edit round")
            self.undo_button.state(("!disabled",) if can_undo(project) else ("disabled",))
            self.redo_button.state(("!disabled",) if can_redo(project) else ("disabled",))

    def toggle_round(self):
        if self.project is None:
            return
        if self.project.open_group is None:
            self.project = begin_round(self.project)
            self._sync_history_controls()
            self.status.set("Edit round open. Overrides and erases now group together.")
        else:
            self.project = finish_round(self.project)
            self._sync_history_controls()
            self.status.set("Edit round closed. Undo reverts the whole round.")

    def undo_override(self):
        if self.project is None:
            return
        if self._is_legacy():
            if self.project.strokes:
                project = replace(self.project, strokes=self.project.strokes[:-1])
                if self._change(project, strokes_only=True):
                    self.status.set("Undid the last override or erase.")
            return
        if not can_undo(self.project):
            return
        project = undo_round(self.project)
        if self._change(project, strokes_only=True):
            self.status.set("Undid the latest edit round.")

    def redo_override(self):
        if self.project is None or self._is_legacy() or not can_redo(self.project):
            return
        project = redo_round(self.project)
        if self._change(project, strokes_only=True):
            self.status.set("Redid the edit round.")

    def reset_crop(self):
        if self.project and self.project.crop is not None:
            if self._change(replace(self.project, crop=None), reuse_placement=True):
                self.status.set("Restored the full shared coverage.")

    def clear_alignment(self):
        if self.project and self.project.anchor is not None:
            if self._change(replace(self.project, anchor=None)):
                self.status.set("Cleared alignment. Frames use their original origins.")

    def _preview(self):
        which = self.view.get()
        result = self.result
        if which == "Reference":
            source = self.project.layers[0].image
            return source, (0, 0, source.width, source.height)
        if which == "Aligned frame":
            return result.aligned[self._selected()], result.area
        if which == "Focus map":
            return result.focus_image(), result.area
        return result.composite, result.area

    def _paint(self):
        self.canvas.delete("all")
        self.drag = self.drag_item = self.viewport = None
        width = self.canvas.winfo_width()
        height = self.canvas.winfo_height()
        if self.result is None:
            self.canvas.create_text(width // 2, height // 2, fill=MUTED,
                                    text="Load frames to start a focus stack.")
            return
        image, area = self._preview()
        scale = min(max(1, width - 16) / image.width, max(1, height - 16) / image.height)
        draw_w = max(1, round(image.width * scale))
        draw_h = max(1, round(image.height * scale))
        x, y = (width - draw_w) // 2, (height - draw_h) // 2
        self.viewport = x, y, draw_w, draw_h, area
        sampler = (Image.Resampling.NEAREST if self.view.get() == "Focus map"
                   else Image.Resampling.BILINEAR)
        self.photo = ImageTk.PhotoImage(image.resize((draw_w, draw_h), sampler))
        self.canvas.create_image(x, y, image=self.photo, anchor="nw")
        if self.view.get() == "Reference":
            self._outline(self.result.area, "#78c0ca")
            if self.project.anchor is not None:
                self._outline(self.project.anchor, ACCENT)

    def _outline(self, box, color):
        x, y, w, h, area = self.viewport
        coords = []
        for a, b in ((box[0], box[1]), (box[2], box[3])):
            coords.extend((x + (a - area[0]) * w / (area[2] - area[0]),
                           y + (b - area[1]) * h / (area[3] - area[1])))
        self.canvas.create_rectangle(*coords, outline=color, width=2)

    def _world(self, x, y, *, clamp=False):
        offset_x, offset_y, w, h, area = self.viewport
        sx, sy = x - offset_x, y - offset_y
        if not clamp and not (0 <= sx < w and 0 <= sy < h):
            return None
        sx, sy = min(max(0, sx), w - 1), min(max(0, sy), h - 1)
        return (area[0] + floor(sx * (area[2] - area[0]) / w),
                area[1] + floor(sy * (area[3] - area[1]) / h))

    def _press(self, event):
        if self.viewport is None:
            return
        start = self._world(event.x, event.y)
        if start is None:
            return
        if self.mode.get() == "Inspect":
            self._inspect(*start)
            return
        if self.mode.get() == "Align" and self.view.get() != "Reference":
            self.status.set("Choose the Reference view before drawing an alignment anchor.")
            return
        self.drag = event.x, event.y, start
        self.drag_item = self.canvas.create_rectangle(event.x, event.y, event.x, event.y,
                                                      outline=ACCENT, width=2)

    def _move(self, event):
        if self.drag is not None:
            self.canvas.coords(self.drag_item, self.drag[0], self.drag[1], event.x, event.y)

    def _release(self, event):
        if self.drag is None:
            return
        x0, y0 = self.drag[2]
        x1, y1 = self._world(event.x, event.y, clamp=True)
        box = (min(x0, x1), min(y0, y1), max(x0, x1) + 1, max(y0, y1) + 1)
        self.canvas.delete(self.drag_item)
        self.drag = self.drag_item = None
        self.apply_box(box)

    def apply_box(self, box):
        mode = self.mode.get()
        if mode == "Align":
            if self._change(replace(self.project, anchor=box)):
                self.status.set("Calibrated. Inspect the offsets beside each frame.")
        elif mode == "Crop":
            if self._change(replace(self.project, crop=box), reuse_placement=True):
                self.status.set("Cropped to the portion within shared coverage.")
        elif mode in ("Override", "Erase"):
            if intersect(box, self.result.area) is None:
                self.status.set("Draw the edit within the output area.")
                return
            identity = self.project.layers[self._selected()].id if mode == "Override" else None
            stroke = Stroke(box, identity)
            if self._is_legacy():
                project = replace(self.project, strokes=(*self.project.strokes, stroke))
            else:
                project = add_stroke(begin_round(self.project), stroke)
            if self._change(project, strokes_only=True):
                self.status.set("Updated the output pixels.")

    def _inspect(self, x, y):
        hit = self.result.probe(x, y)
        if hit is None:
            self.status.set(f"({x}, {y}) is outside the current output.")
            return
        automatic, final, rgb = hit
        layers = self.project.layers
        self.status.set(f"({x}, {y})  RGB {rgb}   •   Final {layers[final].label}"
                        f"   •   Automatic {layers[automatic].label}")


def main():
    root = tk.Tk()
    Desk(root)
    root.mainloop()
