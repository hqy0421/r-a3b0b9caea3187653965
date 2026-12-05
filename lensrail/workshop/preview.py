"""A reference-space image viewer shared by the proof and comparison windows."""
from math import ceil, floor
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk


class Preview:
    def __init__(self, master, *, select=None, probe=None, min_height=360):
        self.frame = ttk.Frame(master)
        self.canvas = tk.Canvas(self.frame, height=min_height, background="#15242a",
                                highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.status = tk.StringVar(master=master)
        controls = ttk.Frame(self.frame)
        controls.pack(fill="x", pady=(4, 0))
        self.zoom_label = tk.StringVar(master=master)
        ttk.Label(controls, textvariable=self.status).pack(side="left")
        ttk.Button(controls, text="Fit", command=self.fit).pack(side="right")
        ttk.Button(controls, text="+", command=lambda: self.center_zoom(1.25), width=3).pack(side="right", padx=(0, 4))
        ttk.Button(controls, text="−", command=lambda: self.center_zoom(.8), width=3).pack(side="right", padx=(0, 4))
        ttk.Label(controls, textvariable=self.zoom_label).pack(side="right", padx=6)
        self.report = select
        self.probe = probe
        self.data = None
        self.area = None
        self.image = None
        self.markers = ()
        self.active = None
        self.scale = 1.0
        self.offset = (0.0, 0.0)
        self.mode = None
        self.fit_mode = True
        self.drag = None
        self.paint_id = None
        self.canvas.bind("<Configure>", self.configure)
        self.canvas.bind("<Motion>", self.motion)
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<ButtonPress-2>", self.pan)
        self.canvas.bind("<B2-Motion>", self.shift)
        self.canvas.bind("<ButtonRelease-2>", self.stop_pan)
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.canvas.bind("<Button-4>", lambda event: self.zoom(event.x, event.y, 1.25))
        self.canvas.bind("<Button-5>", lambda event: self.zoom(event.x, event.y, .8))

    def dims(self):
        return max(self.canvas.winfo_width(), 1), max(self.canvas.winfo_height(), 1)

    def configure(self, _event):
        if self.fit_mode:
            self.fit()
        else:
            self.schedule()

    def set_image(self, image, area):
        left, top, right, bottom = area
        if image.size != (right - left, bottom - top):
            raise ValueError("Preview image does not match its crop.")
        reset = self.area != area or self.data is None
        self.data, self.area = image, area
        if reset:
            self.fit()
        else:
            self.schedule()

    def mark(self, markers, active=None):
        self.markers = tuple(markers)
        self.active = active
        self.schedule()

    def fit(self):
        if self.data is None:
            return
        width, height = self.dims()
        self.fit_mode = True
        self.scale = min(max(width - 24, 1) / self.data.width, max(height - 24, 1) / self.data.height, 3)
        self.offset = ((width - self.data.width * self.scale) / 2,
                       (height - self.data.height * self.scale) / 2)
        self.schedule()

    def center_zoom(self, factor):
        width, height = self.dims()
        self.zoom(width / 2, height / 2, factor)

    def zoom(self, x, y, factor):
        if self.data is None:
            return
        scale = min(24, max(.05, self.scale * factor))
        fx, fy = self.local(x, y)
        self.scale = scale
        self.offset = x - fx * scale, y - fy * scale
        self.fit_mode = False
        self.schedule()

    def wheel(self, event):
        self.zoom(event.x, event.y, 1.25 if event.delta > 0 else .8)

    def local(self, x, y):
        ox, oy = self.offset
        return (x - ox) / self.scale, (y - oy) / self.scale

    def world(self, x, y):
        fx, fy = self.local(x, y)
        return fx + self.area[0], fy + self.area[1]

    def screen(self, x, y):
        ox, oy = self.offset
        return ox + (x - self.area[0]) * self.scale, oy + (y - self.area[1]) * self.scale

    def clamped(self, x, y):
        u, v = self.world(x, y)
        x0, y0, x1, y1 = self.area
        return max(x0, min(x1, u)), max(y0, min(y1, v))

    def press(self, event):
        if self.data is None or not self.report:
            return
        self.drag = self.clamped(event.x, event.y)
        self.mode = "select"

    def pan(self, event):
        if self.data is not None:
            self.drag = event.x, event.y, *self.offset
            self.mode = "pan"

    def shift(self, event):
        if self.mode != "pan":
            return
        x, y, ox, oy = self.drag
        self.offset = ox + event.x - x, oy + event.y - y
        self.fit_mode = False
        self.schedule()

    def stop_pan(self, _event):
        if self.mode == "pan":
            self.mode = self.drag = None

    def motion(self, event):
        if self.data is None:
            return
        self.canvas.delete("selection")
        x, y = self.world(event.x, event.y)
        ix, iy = floor(x), floor(y)
        if self.area[0] <= ix < self.area[2] and self.area[1] <= iy < self.area[3]:
            message = f"Reference {ix}, {iy}"
            if self.probe:
                message = self.probe(ix, iy)
            self.status.set(message)
        else:
            self.status.set("")
        if self.mode == "select":
            self.canvas.create_rectangle(
                *self.screen(*self.drag), *self.screen(*self.clamped(event.x, event.y)),
                outline="#ffbd60", dash=(4, 3), width=2, tags="selection",
            )

    def release(self, event):
        if self.mode != "select":
            return
        first = self.drag
        second = self.clamped(event.x, event.y)
        self.mode = self.drag = None
        self.canvas.delete("selection")
        a, b = first
        x, y = second
        if abs(x - a) < 2 or abs(y - b) < 2:
            return
        self.report((floor(min(a, x)), floor(min(b, y)), ceil(max(a, x)), ceil(max(b, y))))

    def schedule(self):
        if self.paint_id is None:
            self.paint_id = self.canvas.after_idle(self.paint)

    def paint_image(self):
        width, height = self.dims()
        ox, oy = self.offset
        left, top = self.local(0, 0)
        right, bottom = self.local(width, height)
        box = max(0, floor(left)), max(0, floor(top)), min(self.data.width, ceil(right)), min(self.data.height, ceil(bottom))
        x0, y0, x1, y1 = box
        if x1 <= x0 or y1 <= y0:
            self.image = None
            return
        fill = self.data.crop(box)
        resampling = Image.Resampling.NEAREST if self.scale >= 1 else Image.Resampling.LANCZOS
        fill = fill.resize((max(1, round(fill.width * self.scale)), max(1, round(fill.height * self.scale))), resampling)
        self.image = ImageTk.PhotoImage(fill, master=self.canvas)
        self.canvas.create_image(ox + x0 * self.scale, oy + y0 * self.scale,
                                 image=self.image, anchor="nw", tags="content")

    def paint(self):
        self.paint_id = None
        self.canvas.delete("content")
        if self.data is None:
            return
        self.paint_image()
        for key, box, active in self.markers:
            x0, y0, x1, y1 = box
            border = "#ffc277" if active else "#7db7aa"
            width = 3 if key == self.active else 1
            self.canvas.create_rectangle(*self.screen(x0, y0), *self.screen(x1, y1),
                                         outline=border, width=width, tags="content")
        self.zoom_label.set(f"{self.scale * 100:.0f}%")
