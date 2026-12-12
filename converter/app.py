"""Tkinter GUI. All ffmpeg work runs in a worker thread; the GUI reads a queue."""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import core

VIDEO_TYPES = [
    ("Video files", "*.mp4 *.mov *.m4v *.avi *.mkv *.wmv *.mpg *.mpeg *.webm *.flv *.3gp *.ts *.mts *.m2ts"),
    ("All files", "*.*"),
]
SAME_FOLDER = "Same folder as each video"


def open_folder(path) -> None:
    path = str(path)
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.files: list[str] = []
        self.out_dir: str | None = None
        self.msgs: queue.Queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.worker: threading.Thread | None = None
        self.running = False
        self.last_output_dir: Path | None = None
        self.ffmpeg = core.find_ffmpeg()

        root.title("Simple Video Converter")
        root.geometry("640x560")
        root.minsize(560, 520)
        self._style()
        self._build()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(100, self.poll)

        if not self.ffmpeg:
            self.convert_btn.state(["disabled"])
            self.status.set("ffmpeg is missing.")
            messagebox.showerror(
                "ffmpeg not found",
                "This app needs ffmpeg to convert videos, but it could not find it.\n\n"
                "If you use the Windows .exe, download it again from the Releases page.\n"
                "If you run from source, install ffmpeg and add it to PATH.")

    def _style(self):
        style = ttk.Style(self.root)
        if sys.platform.startswith("win") and "vista" in style.theme_names():
            style.theme_use("vista")
        font = "Segoe UI" if sys.platform.startswith("win") else "TkDefaultFont"
        size = 11
        import tkinter.font as tkfont
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont"):
            f = tkfont.nametofont(name)
            f.configure(size=size)
            if font != "TkDefaultFont":
                f.configure(family=font)
        style.configure("Big.TButton", font=(None, 13, "bold"), padding=10)
        style.configure("Step.TLabel", font=(None, 12, "bold"))

    def _build(self):
        pad = {"padx": 14}
        main = ttk.Frame(self.root)
        main.pack(fill="both", expand=True, pady=10)

        # Step 1
        ttk.Label(main, text="Step 1: Choose your videos", style="Step.TLabel").pack(anchor="w", pady=(0, 4), **pad)
        self.choose_btn = ttk.Button(main, text="Choose videos…", style="Big.TButton", command=self.choose_files)
        self.choose_btn.pack(fill="x", **pad)
        lf = ttk.Frame(main)
        lf.pack(fill="both", expand=True, pady=6, **pad)
        self.listbox = tk.Listbox(lf, height=6, selectmode="extended", activestyle="none")
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=sb.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        row = ttk.Frame(main)
        row.pack(fill="x", **pad)
        self.remove_btn = ttk.Button(row, text="Remove selected", command=self.remove_selected)
        self.remove_btn.pack(side="left")
        self.clear_btn = ttk.Button(row, text="Clear", command=self.clear_files)
        self.clear_btn.pack(side="left", padx=6)

        # Step 2
        ttk.Label(main, text="Step 2: Choose the format", style="Step.TLabel").pack(anchor="w", pady=(12, 4), **pad)
        grid = ttk.Frame(main)
        grid.pack(fill="x", **pad)
        grid.columnconfigure(1, weight=1)
        ttk.Label(grid, text="Convert to:").grid(row=0, column=0, sticky="w", pady=3)
        self.preset_var = tk.StringVar(value=core.PRESETS[0].label)
        self.preset_box = ttk.Combobox(grid, textvariable=self.preset_var, state="readonly",
                                       values=[p.label for p in core.PRESETS])
        self.preset_box.grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=3)
        self.preset_box.bind("<<ComboboxSelected>>", self.on_preset_change)
        ttk.Label(grid, text="Video size:").grid(row=1, column=0, sticky="w", pady=3)
        self.size_var = tk.StringVar(value=core.SIZES[0][0])
        self.size_box = ttk.Combobox(grid, textvariable=self.size_var, state="readonly",
                                     values=[s[0] for s in core.SIZES])
        self.size_box.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=3)

        # Step 3
        ttk.Label(main, text="Step 3: Choose where to save", style="Step.TLabel").pack(anchor="w", pady=(12, 4), **pad)
        sv = ttk.Frame(main)
        sv.pack(fill="x", **pad)
        ttk.Label(sv, text="Save to:").pack(side="left")
        self.save_var = tk.StringVar(value=SAME_FOLDER)
        ttk.Label(sv, textvariable=self.save_var).pack(side="left", padx=8)
        self.reset_btn = ttk.Button(sv, text="Reset", command=self.reset_dir)
        self.reset_btn.pack(side="right")
        self.change_btn = ttk.Button(sv, text="Change…", command=self.change_dir)
        self.change_btn.pack(side="right", padx=6)

        # Convert
        self.convert_btn = ttk.Button(main, text="Convert", style="Big.TButton", command=self.on_convert_click)
        self.convert_btn.pack(fill="x", pady=(14, 6), **pad)

        # Progress
        self.progress_label = tk.StringVar(value="")
        ttk.Label(main, textvariable=self.progress_label).pack(anchor="w", **pad)
        self.file_bar = ttk.Progressbar(main, maximum=100)
        self.file_bar.pack(fill="x", pady=2, **pad)
        self.total_bar = ttk.Progressbar(main, maximum=100)
        self.total_bar.pack(fill="x", pady=2, **pad)
        bottom = ttk.Frame(main)
        bottom.pack(fill="x", pady=(6, 0), **pad)
        self.status = tk.StringVar(value="Ready.")
        ttk.Label(bottom, textvariable=self.status).pack(side="left")
        self.open_btn = ttk.Button(bottom, text="Open output folder", command=self.open_output)
        self.open_btn.state(["disabled"])
        self.open_btn.pack(side="right")

        self.inputs = [self.choose_btn, self.remove_btn, self.clear_btn, self.preset_box,
                       self.size_box, self.change_btn, self.reset_btn]

    # --- input handling
    def current_preset(self) -> core.Preset:
        return core.PRESETS[self.preset_box.current()]

    def on_preset_change(self, _event=None):
        self.size_box.configure(state="disabled" if self.current_preset().audio_only else "readonly")

    def choose_files(self):
        paths = filedialog.askopenfilenames(title="Choose videos", filetypes=VIDEO_TYPES)
        for p in paths:
            if p not in self.files:
                self.files.append(p)
                self.listbox.insert("end", Path(p).name)
        self.status.set(f"{len(self.files)} video(s) chosen." if self.files else "Ready.")

    def remove_selected(self):
        for i in reversed(self.listbox.curselection()):
            self.listbox.delete(i)
            del self.files[i]

    def clear_files(self):
        self.listbox.delete(0, "end")
        self.files.clear()

    def change_dir(self):
        d = filedialog.askdirectory(title="Choose a folder to save to")
        if d:
            self.out_dir = d
            self.save_var.set(d)

    def reset_dir(self):
        self.out_dir = None
        self.save_var.set(SAME_FOLDER)

    def open_output(self):
        if self.last_output_dir:
            try:
                open_folder(self.last_output_dir)
            except OSError as e:
                messagebox.showerror("Could not open folder", str(e))

    def set_inputs_enabled(self, enabled: bool):
        for w in self.inputs:
            w.state(["!disabled" if enabled else "disabled"])
        self.listbox.configure(state="normal" if enabled else "disabled")
        if enabled:
            self.on_preset_change()

    # --- conversion control
    def on_convert_click(self):
        if self.running:
            self.cancel_event.set()
            self.status.set("Cancelling…")
            self.convert_btn.state(["disabled"])
            return
        if not self.files:
            messagebox.showinfo("No videos", "Choose at least one video first.")
            return
        preset = self.current_preset()
        height = core.SIZES[self.size_box.current()][1]
        self.cancel_event.clear()
        self.running = True
        self.open_btn.state(["disabled"])
        self.set_inputs_enabled(False)
        self.convert_btn.configure(text="Cancel")
        self.file_bar["value"] = 0
        self.total_bar["value"] = 0
        self.worker = threading.Thread(
            target=self.work, args=(list(self.files), preset, height, self.out_dir), daemon=True)
        self.worker.start()

    def work(self, files, preset, height, out_dir):
        """Runs in the worker thread. Talks to the GUI only through self.msgs."""
        ok, failed, cancelled = 0, [], False
        last_dir = None
        total = len(files)
        for i, path in enumerate(files):
            name = Path(path).name
            self.msgs.put(("file", i, total, name))
            if self.cancel_event.is_set():
                cancelled = True
                break
            try:
                out = core.unique_output_path(path, preset.extension, out_dir)
                if out_dir:
                    Path(out_dir).mkdir(parents=True, exist_ok=True)
                cmd = core.build_command(self.ffmpeg, path, out, preset, height)
                code, log = core.run_conversion(
                    cmd, None, lambda f, i=i: self.msgs.put(("progress", i, total, f)), self.cancel_event)
            except Exception as e:  # keep the batch going
                code, log = 1, [str(e)]
            if code == core.CANCELLED:
                cancelled = True
                break
            if code == 0:
                ok += 1
                last_dir = out.parent
            else:
                failed.append(name)
                self.msgs.put(("error", name, log[-10:]))
        self.msgs.put(("done", ok, failed, cancelled, last_dir))

    def poll(self):
        try:
            while True:
                self.handle(self.msgs.get_nowait())
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def handle(self, msg):
        kind = msg[0]
        if kind == "file":
            _, i, total, name = msg
            self.progress_label.set(f"Converting {i + 1} of {total}: {name}")
            self.file_bar["value"] = 0
            self.total_bar["value"] = i / total * 100
            self.status.set("Working…")
        elif kind == "progress":
            _, i, total, frac = msg
            self.file_bar["value"] = frac * 100
            self.total_bar["value"] = (i + frac) / total * 100
        elif kind == "error":
            _, name, lines = msg
            messagebox.showerror("Could not convert " + name,
                                 f"{name} failed.\n\nLast lines of the log:\n\n" + "\n".join(lines))
        elif kind == "done":
            _, ok, failed, cancelled, last_dir = msg
            self.running = False
            self.convert_btn.configure(text="Convert")
            self.convert_btn.state(["!disabled"])
            self.set_inputs_enabled(True)
            self.file_bar["value"] = 0
            if cancelled:
                self.status.set("Cancelled.")
                self.progress_label.set("")
                self.total_bar["value"] = 0
            else:
                self.total_bar["value"] = 100
                self.progress_label.set("")
                summary = f"{ok} converted, {len(failed)} failed"
                self.status.set(summary + ".")
                messagebox.showinfo("Done", summary)
            if last_dir:
                self.last_output_dir = last_dir
                self.open_btn.state(["!disabled"])

    def on_close(self):
        if self.running:
            if not messagebox.askyesno("Simple Video Converter", "Stop converting and quit?"):
                return
            self.cancel_event.set()
            if self.worker:
                self.worker.join(timeout=15)
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()
