"""Native composition-review window with mask display and source measurements."""
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

from lensrail.composition.inspection import inspect


class InspectionPanel:
    def __init__(self, master, project, result):
        data = inspect(project, result)
        self.window = tk.Toplevel(master)
        self.window.title("Stack inspection")
        self.window.minsize(700, 450)
        body = ttk.Frame(self.window, padding=12)
        body.pack(fill="both", expand=True)
        x0, y0, x1, y1 = data.area
        ttk.Label(body, text=f"Crop ({x0}, {y0})–({x1}, {y1}) · {data.changed:,} of {data.pixels:,} pixels overridden").pack(anchor="w")
        columns = ("Layer", "Δ X", "Δ Y", "Mean residual", "Auto", "Final", "Gained", "Lost")
        report = ttk.Treeview(body, columns=columns, show="headings", height=min(9, len(data.layers)))
        for i, column in enumerate(columns):
            report.heading(column, text=column)
            report.column(column, width=140 if i == 0 else 80, anchor="w" if i == 0 else "e")
        for row in data.layers:
            report.insert("", "end", values=(
                row.label, row.registration.dx, row.registration.dy,
                f"{row.registration.mean_difference:.2f}", row.automatic_pixels,
                row.final_pixels, row.gained, row.lost))
        report.pack(fill="x", pady=(9, 12))
        preview = Image.composite(
            Image.new("RGB", result.composite.size, "#e97146"),
            result.composite.convert("L").convert("RGB"), data.mask,
        )
        preview.thumbnail((580, 380))
        self.image = ImageTk.PhotoImage(preview, master=self.window)
        ttk.Label(body, image=self.image).pack(expand=True)
        ttk.Label(body, text="Orange marks pixels using a different focused layer after manual edits.").pack(anchor="w")
