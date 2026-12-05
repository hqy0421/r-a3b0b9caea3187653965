"""Inspect received proofs on a workstation that does not have the source stack."""
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

from lensrail.handoff.proof_archive import open_packet
from lensrail.handoff.review_sheet import html_sheet
from lensrail.retouching.review import KINDS
from .preview import Preview


class ArchiveDesk:
    def __init__(self, master):
        self.window = tk.Toplevel(master)
        self.window.title("Open a proof archive")
        self.window.minsize(820, 535)
        self.packet = None
        self.origin = None
        main = ttk.Frame(self.window, padding=8)
        main.pack(fill="both", expand=True)
        tools = ttk.Frame(main)
        tools.pack(fill="x")
        ttk.Button(tools, text="Open proof ZIP…", command=self.choose).pack(side="left")
        self.mode = ttk.Combobox(tools, width=15, state="readonly",
                                  values=("Composite", "Focus map", "Contact sheet"))
        self.mode.current(0)
        self.mode.pack(side="left", padx=5)
        self.mode.bind("<<ComboboxSelected>>", lambda _: self.paint())
        self.exporter = ttk.Button(tools, text="Save displayed PNG…", command=self.export, state="disabled")
        self.exporter.pack(side="right")
        self.reporter = ttk.Button(tools, text="Save findings sheet…", command=self.export_review, state="disabled")
        self.reporter.pack(side="right", padx=(0, 5))
        self.heading = tk.StringVar(master=self.window, value="Open a LensRail proof from a collaborator.")
        ttk.Label(main, textvariable=self.heading).pack(fill="x", pady=(7, 4))
        layout = ttk.Panedwindow(main, orient="horizontal")
        layout.pack(fill="both", expand=True)
        image_side = ttk.Frame(layout, padding=(0, 0, 6, 0))
        results = ttk.Frame(layout)
        layout.add(image_side, weight=4)
        layout.add(results, weight=2)
        self.preview = Preview(image_side, min_height=300)
        self.preview.frame.pack(fill="both", expand=True)
        self.findings = ttk.Treeview(results, columns=("Kind", "State"), selectmode="browse",
                                     show="headings", height=9)
        for field in ("Kind", "State"):
            self.findings.heading(field, text=field)
            self.findings.column(field, width=92)
        self.findings.pack(fill="both", expand=True)
        self.findings.bind("<<TreeviewSelect>>", self.inspect)
        self.description = tk.StringVar(master=self.window)
        ttk.Label(results, textvariable=self.description, justify="left", wraplength=270).pack(fill="x", pady=5)
        self.notice = tk.StringVar(master=self.window)
        ttk.Label(main, textvariable=self.notice, padding=(0, 6, 0, 0)).pack(fill="x")

    def choose(self):
        path = filedialog.askopenfilename(parent=self.window, filetypes=[("LensRail proof", "*.zip")])
        if path:
            try:
                self.load(Path(path))
            except (OSError, ValueError) as error:
                self.notice.set(str(error))

    def load(self, path):
        packet = open_packet(path)
        review = packet.review
        self.packet, self.origin = packet, path
        self.findings.delete(*self.findings.get_children())
        for note in review.notes:
            self.findings.insert("", "end", iid=note.key,
                                  values=(KINDS[note.category], "Open" if note.active else "Resolved"))
        state = f"Signed by {review.signed_by} at {review.signed_at}" if packet.signed else "In review"
        self.heading.set(f"{review.title} · {state} · {len(review.notes)} findings")
        self.notice.set(f"Verified {path.name}")
        self.exporter.state(["!disabled"])
        self.reporter.state(["!disabled"])
        self.mode.current(0)
        self.paint()

    def image(self):
        current = self.mode.get()
        packet = self.packet
        if current == "Contact sheet":
            return packet.sheet, (0, 0, *packet.sheet.size)
        return (packet.focus if current == "Focus map" else packet.image), packet.review.area

    def paint(self):
        if self.packet:
            image, area = self.image()
            self.preview.set_image(image, area)
            self.inspect()

    def inspect(self, _event=None):
        if not self.packet:
            return
        keys = self.findings.selection()
        review = self.packet.review
        active = keys[0] if keys else None
        if self.mode.get() != "Contact sheet":
            self.preview.mark(((note.key, note.box, note.active) for note in review.notes), active)
        else:
            self.preview.mark(())
        item = next((note for note in review.notes if note.key == active), None)
        if item is None:
            self.description.set("")
            return
        closed = f"\n{item.reviewer}: {item.resolution}" if not item.active else ""
        self.description.set(f"{item.author}: {item.comment}" + closed)

    def export(self):
        if not self.packet:
            return
        path = filedialog.asksaveasfilename(parent=self.window, defaultextension=".png")
        if not path:
            return
        try:
            target = Path(path).resolve()
            if target == self.origin.resolve():
                raise ValueError("The preview cannot replace its proof archive.")
            self.image()[0].save(target, format="PNG")
        except (ValueError, OSError) as error:
            self.notice.set(str(error))
        else:
            self.notice.set(f"Saved {target.name}")

    def export_review(self):
        if not self.packet:
            return
        path = filedialog.asksaveasfilename(parent=self.window, defaultextension=".html")
        if path:
            try:
                output = Path(path).resolve()
                if output == self.origin.resolve():
                    raise ValueError("The findings cannot replace their proof archive.")
                output.write_text(html_sheet(self.packet.image, self.packet.review), encoding="utf-8")
            except (OSError, ValueError) as error:
                self.notice.set(str(error))
            else:
                self.notice.set(f"Saved {output.name}")
