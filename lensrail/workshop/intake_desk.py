"""Review the actual files in a camera handoff before opening an editable stack."""
import csv
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

from PIL import ImageTk

from lensrail.stack.catalogue import scan_folder, selected_frames, thumb
from lensrail.stack.project import MAX_FRAMES, MAX_STACK_PIXELS


def sheet(master, headers, *, width=105):
    panel = ttk.Frame(master)
    table = ttk.Treeview(panel, columns=headers, show="headings", height=12, selectmode="browse")
    for label in headers:
        table.heading(label, text=label)
        table.column(label, width=width, minwidth=45)
    scroll = ttk.Scrollbar(panel, command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    table.pack(side="left", fill="both", expand=True)
    return panel, table


class IntakeDesk:
    def __init__(self, master, open_stack):
        self.window = tk.Toplevel(master)
        self.window.title("Source frame intake")
        self.window.minsize(990, 620)
        self.open_stack = open_stack
        self.report = None
        self.visible = []
        self.ordered = []
        self.preview = None
        title = ttk.Frame(self.window, padding=8)
        title.pack(fill="x")
        ttk.Button(title, text="Pick image folder…", command=self.choose).pack(side="left")
        ttk.Button(title, text="Export intake CSV…", command=self.export).pack(side="right")
        self.caption = tk.StringVar(master=self.window, value="Choose the folder delivered by the camera.")
        ttk.Label(title, textvariable=self.caption).pack(side="left", padx=7)

        panes = ttk.Panedwindow(self.window, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=8)
        library = ttk.Frame(panes, padding=(0, 0, 6, 0))
        chosen = ttk.Frame(panes, padding=(6, 0, 0, 0))
        panes.add(library, weight=6)
        panes.add(chosen, weight=4)

        filters = ttk.Frame(library)
        filters.pack(fill="x", pady=(0, 6))
        ttk.Label(filters, text="Find").pack(side="left")
        self.query = tk.StringVar(master=self.window)
        self.ready_only = tk.BooleanVar(master=self.window)
        ttk.Entry(filters, textvariable=self.query, width=19).pack(side="left", padx=6)
        ttk.Checkbutton(filters, text="Ready frames only", variable=self.ready_only,
                        command=self.filter).pack(side="left")
        panel, self.listing = sheet(library, ("File", "Pixels", "Type", "Check"))
        self.listing.column("File", width=165)
        self.listing.column("Check", width=160)
        self.listing.tag_configure("hold", foreground="#9d372e")
        panel.pack(fill="both", expand=True)
        self.listing.bind("<<TreeviewSelect>>", self.show_image)
        self.listing.bind("<Double-1>", self.add)
        self.query.trace_add("write", self.filter)
        self.properties = tk.StringVar(master=self.window)
        preview_box = ttk.Labelframe(library, text="Source preview", padding=6)
        preview_box.pack(fill="both", expand=True, pady=(6, 0))
        self.photo = ttk.Label(preview_box, anchor="center")
        self.photo.pack(fill="both", expand=True)
        ttk.Label(preview_box, textvariable=self.properties, wraplength=400, justify="left").pack(fill="x", pady=(5, 0))

        ttk.Label(chosen, text="Stack order").pack(anchor="w")
        ttk.Label(chosen, text="The first selected image is the reference.").pack(anchor="w", pady=(0, 4))
        panel, self.queue = sheet(chosen, ("Order", "File", "Pixels"), width=108)
        self.queue.column("Order", width=60)
        self.queue.column("File", width=165)
        panel.pack(fill="both", expand=True)
        controls = ttk.Frame(chosen)
        controls.pack(fill="x", pady=5)
        ttk.Button(controls, text="Add visible selection", command=self.add).pack(side="left")
        ttk.Button(controls, text="Remove", command=self.remove).pack(side="left", padx=4)
        ttk.Button(controls, text="↑", width=3, command=lambda: self.move(-1)).pack(side="left")
        ttk.Button(controls, text="↓", width=3, command=lambda: self.move(1)).pack(side="left", padx=(3, 0))
        ttk.Button(chosen, text="Open ordered stack", command=self.open).pack(anchor="e", pady=(4, 0))
        self.notice = tk.StringVar(master=self.window)
        ttk.Label(self.window, textvariable=self.notice, padding=8).pack(fill="x")

    def choose(self):
        selected = filedialog.askdirectory(parent=self.window)
        if selected:
            try:
                self.read(Path(selected))
            except (ValueError, OSError) as error:
                self.notice.set(str(error))

    def read(self, path: Path):
        listing = scan_folder(path)
        self.report = listing
        self.ordered = []
        self.paint_queue()
        ready = sum(item.usable for item in listing.choices)
        self.caption.set(f"{listing.path.name} · {ready} ready · {len(listing.choices) - ready} held")
        self.notice.set(f"{listing.other} other file(s) outside the supported formats.")
        self.filter()

    @staticmethod
    def size(item):
        return f"{item.dimensions[0]} × {item.dimensions[1]}" if item.dimensions else "—"

    def filter(self, *_args):
        if not self.report:
            return
        search = self.query.get().casefold().strip()
        self.visible = [
            option for option in self.report.choices
            if search in option.path.name.casefold() and (option.usable or not self.ready_only.get())
        ]
        self.listing.delete(*self.listing.get_children())
        for index, item in enumerate(self.visible):
            self.listing.insert("", "end", iid=str(index), tags=() if item.usable else ("hold",),
                                values=(item.path.name, self.size(item), item.kind, item.problem or "Ready"))
        if self.visible:
            self.listing.selection_set("0")
        self.show_image()

    def picked(self):
        selection = self.listing.selection()
        return self.visible[int(selection[0])] if selection and self.visible else None

    def show_image(self, _event=None):
        item = self.picked()
        self.photo.configure(image="")
        self.preview = None
        if not item:
            self.properties.set("No matching source frames")
            return
        if not item.usable:
            self.properties.set(item.problem)
            return
        try:
            art = thumb(item)
        except (ValueError, OSError) as error:
            self.properties.set(str(error))
        else:
            self.preview = ImageTk.PhotoImage(art, master=self.window)
            self.photo.configure(image=self.preview)
            sequence = f" · capture number {item.sequence}" if item.sequence is not None else ""
            self.properties.set(f"{item.path.name} · {self.size(item)} · {item.mode} · {item.bytes:,} bytes" + sequence)

    def add(self, _event=None):
        item = self.picked()
        if item is None or not item.usable:
            self.notice.set("Choose a ready frame.")
            return
        if item in self.ordered:
            self.notice.set("This frame is already in the stack.")
            return
        if len(self.ordered) >= MAX_FRAMES:
            self.notice.set(f"The stack accepts up to {MAX_FRAMES} frames.")
            return
        self.ordered.append(item)
        self.paint_queue(len(self.ordered) - 1)

    def index(self):
        selection = self.queue.selection()
        return int(selection[0]) if selection else None

    def move(self, delta):
        source = self.index()
        if source is None:
            return
        target = source + delta
        if 0 <= target < len(self.ordered):
            item = self.ordered.pop(source)
            self.ordered.insert(target, item)
            self.paint_queue(target)

    def remove(self):
        index = self.index()
        if index is not None:
            self.ordered.pop(index)
            self.paint_queue(min(index, len(self.ordered) - 1))

    def paint_queue(self, active=None):
        self.queue.delete(*self.queue.get_children())
        for index, item in enumerate(self.ordered):
            label = "1 · ref." if index == 0 else str(index + 1)
            self.queue.insert("", "end", iid=str(index), values=(label, item.path.name, self.size(item)))
        if active is not None and active >= 0:
            self.queue.selection_set(str(active))
        total = sum(item.pixels for item in self.ordered)
        self.notice.set(f"{len(self.ordered)} selected · {total:,} pixels of {MAX_STACK_PIXELS:,}")

    def open(self):
        if not self.report:
            return
        try:
            paths = selected_frames((item.path for item in self.ordered), self.report)
        except ValueError as error:
            self.notice.set(str(error))
            return
        if self.open_stack(paths):
            self.window.destroy()

    def export(self):
        if not self.report:
            return
        path = filedialog.asksaveasfilename(parent=self.window, defaultextension=".csv")
        if not path:
            return
        try:
            slots = {item.path: index for index, item in enumerate(self.ordered, start=1)}
            destination = Path(path).resolve()
            if self.report.find(destination) is not None:
                raise ValueError("An intake report cannot replace a scanned frame.")
            with destination.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(("File", "Width", "Height", "Mode", "Bytes", "Check", "Stack order"))
                for item in self.report.choices:
                    label = item.path.name
                    if label.startswith(("=", "+", "-", "@")):
                        label = "'" + label
                    writer.writerow((label, *(item.dimensions or ("", "")), item.mode, item.bytes,
                                     item.problem or "Ready", slots.get(item.path, "")))
        except (OSError, ValueError) as error:
            self.notice.set(str(error))
        else:
            self.notice.set(f"Saved {Path(path).name}")
