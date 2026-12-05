"""Record visual findings against the open stack and issue a standalone proof."""
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from lensrail.handoff.contact import thumbnails
from lensrail.handoff.proof_archive import release, save_packet
from lensrail.retouching.review import KINDS, add_note, close_note, issue, load_review, save_review, sign
from lensrail.stack.identity import proof_identity, source_identity
from .preview import Preview


class FindingForm:
    def __init__(self, master, box, operator, submit):
        self.window = tk.Toplevel(master)
        self.window.title("New proof finding")
        self.window.transient(master)
        self.window.grab_set()
        body = ttk.Frame(self.window, padding=11)
        body.pack(fill="both", expand=True)
        x, y, right, bottom = box
        ttk.Label(body, text=f"Reference {x}, {y} · {right - x} × {bottom - y} pixels").pack(anchor="w")
        ttk.Label(body, text="Category").pack(anchor="w", pady=(7, 0))
        self.category = ttk.Combobox(body, values=tuple(KINDS.values()), state="readonly", width=42)
        self.category.pack(fill="x")
        self.category.current(0)
        ttk.Label(body, text="Reviewer").pack(anchor="w", pady=(7, 0))
        self.author = ttk.Entry(body, width=44)
        self.author.insert(0, operator)
        self.author.pack(fill="x")
        ttk.Label(body, text="Finding").pack(anchor="w", pady=(7, 0))
        self.finding = ttk.Entry(body, width=44)
        self.finding.pack(fill="x")
        self.notice = tk.StringVar(master=self.window)
        ttk.Label(body, textvariable=self.notice, foreground="#9d3a2b", wraplength=320).pack(anchor="w")
        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=(9, 0))
        ttk.Button(actions, text="Cancel", command=self.window.destroy).pack(side="right")
        ttk.Button(actions, text="Add finding", command=lambda: self.save(box, submit)).pack(side="right", padx=(0, 5))
        self.window.bind("<Escape>", lambda _: self.window.destroy())
        self.finding.focus_set()

    def save(self, box, submit):
        category = tuple(KINDS)[self.category.current()]
        try:
            submit(box, category, self.author.get(), self.finding.get())
        except ValueError as error:
            self.notice.set(str(error))
        else:
            self.window.destroy()


class ReviewDesk:
    def __init__(self, master, project, result, basename, current_path=None):
        self.window = tk.Toplevel(master)
        self.window.title("Visual proof review")
        self.window.minsize(900, 590)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.project, self.result = project, result
        self.protected = {layer.path.resolve() for layer in project.layers}
        if current_path is not None:
            self.protected.add(current_path.resolve())
        self.source = source_identity(project)
        self.rendition = proof_identity(project, result, self.source)
        self.record = issue(basename, self.source, self.rendition, result.area)
        self.path = None
        self.operator = ""
        self.changed = False
        self.selected = None
        base = ttk.Frame(self.window, padding=8)
        base.pack(fill="both", expand=True)
        tools = ttk.Frame(base)
        tools.pack(fill="x", pady=(0, 6))
        ttk.Button(tools, text="Open review…", command=self.open_review).pack(side="left")
        ttk.Button(tools, text="Save review", command=self.save).pack(side="left", padx=5)
        ttk.Button(tools, text="Contact sheet…", command=self.contact).pack(side="left", padx=(0, 5))
        ttk.Button(tools, text="Export proof ZIP…", command=self.export).pack(side="right")
        self.approve = ttk.Button(tools, text="Sign review…", command=self.sign)
        self.approve.pack(side="right", padx=5)
        self.info = tk.StringVar(master=self.window)
        ttk.Label(base, textvariable=self.info).pack(fill="x", pady=4)
        panes = ttk.Panedwindow(base, orient="horizontal")
        panes.pack(fill="both", expand=True)

        picture = ttk.Frame(panes, padding=(0, 5, 8, 0))
        board = ttk.Frame(panes, padding=(0, 5, 0, 0))
        panes.add(picture, weight=5)
        panes.add(board, weight=3)
        self.preview = Preview(picture, select=self.finding, probe=self.probe)
        self.preview.frame.pack(fill="both", expand=True)
        self.preview.set_image(result.composite, result.area)

        ttk.Label(board, text="Findings").pack(anchor="w")
        columns = (("Category", 111), ("State", 59), ("Reference", 107))
        listbox = ttk.Frame(board)
        listbox.pack(fill="both", expand=True, pady=4)
        self.table = ttk.Treeview(listbox, columns=tuple(name for name, _ in columns),
                                  show="headings", height=10, selectmode="browse")
        scroll = ttk.Scrollbar(listbox, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        for name, width in columns:
            self.table.heading(name, text=name)
            self.table.column(name, width=width, minwidth=45)
        self.table.tag_configure("open", foreground="#9d3a2b")
        self.table.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.table.bind("<<TreeviewSelect>>", self.choose)
        self.read = tk.StringVar(master=self.window)
        ttk.Label(board, textvariable=self.read, wraplength=275, justify="left").pack(fill="x", pady=5)
        self.resolve_button = ttk.Button(board, text="Resolve selected…", command=self.resolve)
        self.resolve_button.pack(anchor="e")
        self.notice = tk.StringVar(master=self.window)
        ttk.Label(base, textvariable=self.notice, wraplength=880).pack(fill="x", pady=(6, 0))
        self.redraw()

    def may_leave(self):
        if not self.changed:
            return True
        choice = messagebox.askyesnocancel("Save the proof review?", "There are unsaved observations.",
                                            parent=self.window)
        return bool(self.save()) if choice else choice is not None

    def close(self):
        if self.may_leave():
            self.window.destroy()

    def redraw(self):
        self.table.delete(*self.table.get_children())
        for note in self.record.notes:
            label = "Open" if note.active else "Resolved"
            coords = f"{note.box[0]}, {note.box[1]}"
            self.table.insert("", "end", iid=note.key, tags=(label.lower(),),
                              values=(KINDS[note.category], label, coords))
        if self.selected and self.table.exists(self.selected):
            self.table.selection_set(self.selected)
        self.choose()
        pending = len(self.record.pending)
        status = f"Signed by {self.record.signed_by}" if self.record.signed_by else f"{pending} unresolved"
        self.info.set(f"{self.record.title} · {len(self.record.notes)} findings · {status}")
        self.approve.state(["disabled"] if pending or self.record.signed_by else ["!disabled"])

    def choose(self, _event=None):
        selection = self.table.selection()
        self.selected = selection[0] if selection else None
        note = next((note for note in self.record.notes if note.key == self.selected), None)
        if note is None:
            self.read.set("Drag out a rectangle on the proof to add a finding.")
        else:
            correction = f"\nResolved by {note.reviewer}: {note.resolution}" if not note.active else ""
            self.read.set(f"{note.author}: {note.comment}" + correction)
        self.resolve_button.state(["!disabled"] if note and note.active else ["disabled"])
        self.preview.mark(((item.key, item.box, item.active) for item in self.record.notes), self.selected)

    def probe(self, x, y):
        marker = self.result.probe(x, y)
        return f"Reference {x}, {y} · RGB {marker[2]}" if marker else ""

    def finding(self, box):
        if self.record.signed_by:
            self.notice.set("This proof is signed.")
            return

        def add(region, category, author, note):
            self.record = add_note(self.record, region, category, author, note)
            self.selected = self.record.notes[-1].key
            self.operator = author
            self.changed = True
            self.redraw()

        FindingForm(self.window, box, self.operator, add)

    def read_path(self, path):
        old = load_review(path)
        if (old.source, old.rendition, old.area) != (self.source, self.rendition, self.result.area):
            raise ValueError("This review belongs to a different render or image content.")
        self.record, self.path = old, path
        self.changed, self.selected = False, None
        self.redraw()
        self.notice.set(f"Opened {path.name}")

    def open_review(self):
        if not self.may_leave():
            return
        value = filedialog.askopenfilename(parent=self.window, filetypes=[("LensRail review", "*.json")])
        if value:
            try:
                self.read_path(Path(value))
            except (OSError, ValueError) as error:
                self.notice.set(str(error))

    def save(self):
        if self.path is None:
            value = filedialog.asksaveasfilename(parent=self.window, defaultextension=".json",
                                                  initialfile="lensrail-review.json")
            if not value:
                return False
            path = Path(value)
        else:
            path = self.path
        try:
            if path.resolve() in self.protected:
                raise ValueError("A review cannot replace a source frame or project.")
            save_review(self.record, path)
        except (OSError, ValueError) as error:
            self.notice.set(str(error))
            return False
        self.path = path
        self.changed = False
        self.notice.set(f"Saved {path.name}")
        return True

    def resolve(self):
        if not self.selected:
            return
        reviewer = simpledialog.askstring("Resolve finding", "Reviewer", initialvalue=self.operator, parent=self.window)
        if reviewer is None:
            return
        reason = simpledialog.askstring("Resolve finding", "Resolution", parent=self.window)
        if reason is None:
            return
        try:
            self.record = close_note(self.record, self.selected, reviewer, reason)
        except ValueError as error:
            self.notice.set(str(error))
        else:
            self.operator = reviewer
            self.changed = True
            self.redraw()

    def sign(self):
        author = simpledialog.askstring("Sign review", "Reviewer", initialvalue=self.operator, parent=self.window)
        if author is None:
            return
        try:
            self.record = sign(self.record, author, self.source, self.rendition)
        except ValueError as error:
            self.notice.set(str(error))
        else:
            self.changed = True
            self.redraw()

    def contact(self):
        try:
            contact = thumbnails(self.project, self.result)
        except ValueError as error:
            self.notice.set(str(error))
            return
        proof = tk.Toplevel(self.window)
        proof.title("Contact sheet")
        proof.minsize(560, 420)
        viewer = Preview(proof, min_height=420)
        viewer.frame.pack(fill="both", expand=True, padx=8, pady=8)
        viewer.set_image(contact, (0, 0, *contact.size))

    def export(self):
        path = filedialog.asksaveasfilename(parent=self.window, defaultextension=".zip", initialfile="lensrail-proof.zip")
        if not path:
            return
        try:
            target = Path(path).resolve()
            if target in self.protected:
                raise ValueError("A proof cannot replace a source frame or project.")
            save_packet(release(self.project, self.result, self.record), target)
        except (OSError, ValueError) as error:
            self.notice.set(str(error))
        else:
            self.notice.set(f"Exported {target.name}")
