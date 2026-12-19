import os
import queue
import subprocess
import sys
import threading
import traceback
import webbrowser
from pathlib import Path

from geoleak import __version__
from geoleak.gui_tasks import (
    parse_options,
    run_audit_task,
    run_demo_task,
    run_split_task,
)


DEFAULTS = {
    "images": "",
    "metadata": "",
    "output": "",
    "input_crs": "",
    "metric_crs": "",
    "proximity_m": "100",
    "max_distance": "4",
    "block_size_m": "1000",
    "ratios": "0.7 0.15 0.15",
    "seed": "42",
}


class GeoLeakApp:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk

        self.root = root
        self.ttk = ttk
        self.filedialog = filedialog
        self.messagebox = messagebox

        self.fields = {
            name: tk.StringVar(value=value)
            for name, value in DEFAULTS.items()
        }

        self.status = tk.StringVar(
            value="Select a dataset or create the demo dataset."
        )
        self.output_text = tk.StringVar(value="")

        self.results = queue.Queue()
        self.busy = False
        self.last_result = None

        root.title(f"GeoLeak {__version__}")
        root.geometry("880x660")
        root.minsize(760, 620)
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.build_ui()

    def build_ui(self):
        ttk = self.ttk

        container = ttk.Frame(self.root, padding=20)
        container.pack(fill="both", expand=True)

        ttk.Label(
            container,
            text="GeoLeak",
            font=("Segoe UI", 24, "bold"),
        ).pack(anchor="w")

        ttk.Label(
            container,
            text="Geospatial dataset integrity and leakage auditing",
        ).pack(anchor="w", pady=(0, 16))

        dataset_frame = ttk.LabelFrame(
            container,
            text="Dataset",
            padding=12,
        )
        dataset_frame.pack(fill="x", pady=(0, 12))
        dataset_frame.columnconfigure(1, weight=1)

        self.path_field(
            dataset_frame, 0, "Image folder", "images"
        )

        self.path_field(
            dataset_frame, 1, "Metadata (optional)", "metadata",
            file_picker=True,
        )

        self.path_field(
            dataset_frame, 2, "Output directory", "output"
        )

        audit_frame = ttk.LabelFrame(
            container,
            text="Audit settings",
            padding=12,
        )
        audit_frame.pack(fill="x", pady=(0, 12))

        audit_frame.columnconfigure(1, weight=1)
        audit_frame.columnconfigure(3, weight=1)

        self.setting(
            audit_frame, 0, 0, "Input CRS", "input_crs"
        )
        self.setting(
            audit_frame, 0, 2, "Metric CRS", "metric_crs"
        )
        self.setting(
            audit_frame, 1, 0, "Proximity (m)", "proximity_m"
        )
        self.setting(
            audit_frame, 1, 2, "Hash distance", "max_distance"
        )

        ttk.Label(
            audit_frame,
            text=(
                "Specify the CRS for CSV coordinates. "
                "GeoJSON uses WGS84. Metric CRS can be automatic."
            ),
            wraplength=700,
        ).grid(
            row=2, column=0, columnspan=4,
            sticky="w", pady=(8, 0),
        )

        split_frame = ttk.LabelFrame(
            container,
            text="Spatial split settings",
            padding=12,
        )
        split_frame.pack(fill="x", pady=(0, 12))

        split_frame.columnconfigure(1, weight=1)
        split_frame.columnconfigure(3, weight=1)

        self.setting(
            split_frame, 0, 0, "Block size (m)", "block_size_m"
        )
        self.setting(
            split_frame, 0, 2, "Random seed", "seed"
        )
        self.setting(
            split_frame, 1, 0, "Train / Val / Test", "ratios"
        )

        actions = ttk.Frame(container)
        actions.pack(fill="x", pady=(0, 12))

        self.audit_button = ttk.Button(
            actions,
            text="Run audit",
            command=lambda: self.start_task("audit"),
        )
        self.audit_button.pack(side="left", padx=(0, 8))

        self.split_button = ttk.Button(
            actions,
            text="Suggest splits",
            command=lambda: self.start_task("split"),
        )
        self.split_button.pack(side="left", padx=(0, 8))

        self.demo_button = ttk.Button(
            actions,
            text="Create demo dataset",
            command=self.create_demo,
        )
        self.demo_button.pack(side="right")

        self.progress = ttk.Progressbar(
            container,
            mode="indeterminate",
        )
        self.progress.pack(fill="x", pady=(0, 10))

        result_frame = ttk.LabelFrame(
            container,
            text="Results",
            padding=12,
        )
        result_frame.pack(fill="both", expand=True)

        ttk.Label(
            result_frame,
            textvariable=self.status,
            wraplength=700,
            justify="left",
        ).pack(anchor="w")

        ttk.Label(
            result_frame,
            textvariable=self.output_text,
            wraplength=700,
            justify="left",
        ).pack(anchor="w", pady=(6, 10))

        self.report_button = ttk.Button(
            result_frame,
            text="Open HTML report",
            command=self.open_report,
            state="disabled",
        )
        self.report_button.pack(side="left", padx=(0, 8))

        self.folder_button = ttk.Button(
            result_frame,
            text="Open output folder",
            command=self.open_folder,
            state="disabled",
        )
        self.folder_button.pack(side="left")

        ttk.Label(
            container,
            text="Source images and metadata are never modified.",
        ).pack(anchor="w", pady=(10, 0))

    def path_field(
        self, parent, row, label, name, file_picker=False
    ):
        ttk = self.ttk

        ttk.Label(parent, text=label).grid(
            row=row, column=0, sticky="w",
            padx=(0, 10), pady=5,
        )

        ttk.Entry(
            parent, textvariable=self.fields[name]
        ).grid(
            row=row, column=1, sticky="ew", pady=5
        )

        ttk.Button(
            parent,
            text="Browse...",
            command=lambda: self.browse(name, file_picker),
        ).grid(
            row=row, column=2,
            padx=(8, 0), pady=5,
        )

    def setting(self, parent, row, column, label, name):
        ttk = self.ttk

        ttk.Label(parent, text=label).grid(
            row=row, column=column,
            sticky="w", padx=(0, 8), pady=4,
        )

        ttk.Entry(
            parent,
            textvariable=self.fields[name],
            width=20,
        ).grid(
            row=row, column=column + 1,
            sticky="ew", padx=(0, 12), pady=4,
        )

    def browse(self, name, file_picker=False):
        if file_picker:
            selected = self.filedialog.askopenfilename(
                parent=self.root,
                filetypes=[
                    ("Metadata", "*.csv *.geojson *.json"),
                    ("CSV files", "*.csv"),
                    ("GeoJSON files", "*.geojson"),
                    ("All files", "*.*"),
                ],
            )
        else:
            selected = self.filedialog.askdirectory(
                parent=self.root,
                mustexist=True,
            )

        if selected:
            self.fields[name].set(selected)

    def start_task(self, action):
        if self.busy:
            return

        values = {
            name: field.get()
            for name, field in self.fields.items()
        }

        try:
            options = parse_options(
                values, splitting=(action == "split")
            )
        except (ValueError, OSError) as exc:
            self.messagebox.showerror(
                "Invalid settings",
                str(exc),
                parent=self.root,
            )
            return

        if action == "audit":
            self.submit(
                lambda: run_audit_task(options),
                "Auditing dataset...",
            )
        else:
            self.submit(
                lambda: run_split_task(options),
                "Generating spatial splits...",
            )

    def create_demo(self):
        if self.busy:
            return

        parent = self.filedialog.askdirectory(
            parent=self.root,
            title="Select a parent directory for the demo dataset",
        )

        if not parent:
            return

        output = Path(parent) / "geoleak_demo"
        index = 1

        while output.exists():
            output = Path(parent) / f"geoleak_demo_{index}"
            index += 1

        self.submit(
            lambda: run_demo_task(output),
            "Creating demo dataset...",
        )

    def submit(self, task, message):
        if self.busy:
            return

        self.busy = True
        self.last_result = None
        self.status.set(message)
        self.output_text.set("")

        self.set_busy_state(True)
        self.progress.start(12)

        def worker():
            try:
                result = task()
            except Exception as exc:
                traceback.print_exc()
                self.results.put((False, str(exc)))
            else:
                self.results.put((True, result))

        threading.Thread(
            target=worker,
            daemon=True,
        ).start()

        self.root.after(100, self.poll_results)

    def poll_results(self):
        try:
            success, result = self.results.get_nowait()
        except queue.Empty:
            self.root.after(100, self.poll_results)
            return

        self.busy = False
        self.progress.stop()
        self.set_busy_state(False)

        if not success:
            self.status.set("Task failed.")
            self.messagebox.showerror(
                "GeoLeak error",
                result,
                parent=self.root,
            )
            return

        self.last_result = result
        self.status.set(result.message)
        self.output_text.set(str(result.output))

        if result.images is not None:
            self.fields["images"].set(str(result.images))
            self.fields["metadata"].set(str(result.metadata))
            self.fields["input_crs"].set("EPSG:32652")
            self.fields["metric_crs"].set("")
            self.fields["output"].set(
                str(result.output / "audit")
            )

        self.folder_button.configure(state="normal")

        if result.report is not None:
            self.report_button.configure(state="normal")

    def set_busy_state(self, busy):
        state = "disabled" if busy else "normal"

        for button in (
            self.audit_button,
            self.split_button,
            self.demo_button,
        ):
            button.configure(state=state)

        self.report_button.configure(state="disabled")
        self.folder_button.configure(state="disabled")

    def open_report(self):
        if not self.last_result:
            return

        report = self.last_result.report

        if report is not None and report.is_file():
            webbrowser.open(report.resolve().as_uri())

    def open_folder(self):
        if not self.last_result:
            return

        path = str(self.last_result.output.resolve())

        try:
            if sys.platform == "win32":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except OSError as exc:
            self.messagebox.showerror(
                "Cannot open directory",
                str(exc),
                parent=self.root,
            )

    def close(self):
        if self.busy:
            self.messagebox.showinfo(
                "Task in progress",
                "Please wait for the current task to finish.",
                parent=self.root,
            )
            return

        self.root.destroy()


def main():
    try:
        import tkinter as tk
    except ImportError:
        print(
            "Tkinter is required to launch the GeoLeak GUI.",
            file=sys.stderr,
        )
        return 1

    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(f"Cannot start the GUI: {exc}", file=sys.stderr)
        return 1

    GeoLeakApp(root)
    root.mainloop()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
