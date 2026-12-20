import os
import queue
import subprocess
import sys
import threading
import traceback
import webbrowser
from pathlib import Path

from geoleak import __version__
from geoleak.demo import DEMO_CRS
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
    "rgb_bands": "",
    "value_range": "",
    "block_size_m": "1000",
    "ratios": "0.7 0.15 0.15",
    "seed": "42",
}


class GeoLeakApp:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk

        self.root = root
        self.tk = tk
        self.ttk = ttk
        self.filedialog = filedialog
        self.messagebox = messagebox

        self.fields = {
            name: tk.StringVar(value=value)
            for name, value in DEFAULTS.items()
        }

        self.status = tk.StringVar(
            value="Select a dataset or create a demo."
        )

        self.output_text = tk.StringVar(value="")

        self.inputs = []
        self.groups = []
        self.wrap_labels = []

        self.results = queue.Queue()
        self.busy = False
        self.last_result = None

        root.title(f"GeoLeak {__version__}")

        width = max(
            360,
            min(940, root.winfo_screenwidth() - 80)
        )

        height = max(
            300,
            min(740, root.winfo_screenheight() - 120)
        )

        root.geometry(f"{width}x{height}")
        root.minsize(360, 300)
        root.resizable(True, True)

        root.protocol(
            "WM_DELETE_WINDOW",
            self.close,
        )

        self.configure_styles()
        self.build_ui()

    def configure_styles(self):
        style = self.ttk.Style(self.root)

        if "clam" in style.theme_names():
            style.theme_use("clam")

        style.configure(
            "Page.TFrame",
            background="#eef3f5",
        )

        style.configure(
            "Card.TFrame",
            background="#ffffff",
        )

        style.configure(
            "Header.TFrame",
            background="#143b43",
        )

        style.configure(
            "HeaderTitle.TLabel",
            background="#143b43",
            foreground="#ffffff",
            font=("Segoe UI", 24, "bold"),
        )

        style.configure(
            "HeaderText.TLabel",
            background="#143b43",
            foreground="#c1dde0",
            font=("Segoe UI", 10),
        )

        style.configure(
            "Card.TLabel",
            background="#ffffff",
            foreground="#172b36",
            font=("Segoe UI", 10),
        )

        style.configure(
            "Section.TLabel",
            background="#ffffff",
            foreground="#143b43",
            font=("Segoe UI", 14, "bold"),
        )

        style.configure(
            "Help.TLabel",
            background="#ffffff",
            foreground="#64748b",
            font=("Segoe UI", 9),
        )

        style.configure(
            "TEntry",
            padding=6,
            foreground="#172b36",
            fieldbackground="#ffffff",
        )

        style.configure(
            "TButton",
            padding=(10, 8),
            font=("Segoe UI", 10),
        )

        style.configure(
            "Primary.TButton",
            background="#087f70",
            foreground="#ffffff",
            font=("Segoe UI", 10, "bold"),
            padding=(12, 9),
        )

        style.map(
            "Primary.TButton",
            background=[
                ("disabled", "#aab8b9"),
                ("active", "#06675c"),
            ],
            foreground=[
                ("disabled", "#e8eded"),
                ("active", "#ffffff"),
            ],
        )

    def build_ui(self):
        tk = self.tk
        ttk = self.ttk

        outer = ttk.Frame(
            self.root,
            style="Page.TFrame",
        )

        outer.pack(
            fill="both",
            expand=True,
        )

        outer.rowconfigure(0, weight=1)
        outer.columnconfigure(0, weight=1)

        self.canvas = tk.Canvas(
            outer,
            background="#eef3f5",
            highlightthickness=0,
            yscrollincrement=18,
        )

        self.canvas.grid(
            row=0,
            column=0,
            sticky="nsew",
        )

        scrollbar = ttk.Scrollbar(
            outer,
            orient="vertical",
            command=self.canvas.yview,
        )

        scrollbar.grid(
            row=0,
            column=1,
            sticky="ns",
        )

        self.canvas.configure(
            yscrollcommand=scrollbar.set
        )

        self.content = ttk.Frame(
            self.canvas,
            style="Page.TFrame",
            padding=12,
        )

        self.window_id = self.canvas.create_window(
            0, 0,
            anchor="nw",
            window=self.content,
        )

        self.content.bind(
            "<Configure>",
            self.update_scrollregion,
        )

        self.canvas.bind(
            "<Configure>",
            self.resize_content,
        )

        self.root.bind(
            "<MouseWheel>",
            self.mouse_wheel,
            add="+",
        )

        self.root.bind(
            "<Button-4>",
            self.mouse_wheel,
            add="+",
        )

        self.root.bind(
            "<Button-5>",
            self.mouse_wheel,
            add="+",
        )

        self.root.bind(
            "<FocusIn>",
            self.focus_changed,
            add="+",
        )

        self.build_header()
        self.build_dataset()
        self.build_settings()
        self.build_split_settings()
        self.build_actions()
        self.build_results()

    def build_header(self):
        ttk = self.ttk

        header = ttk.Frame(
            self.content,
            style="Header.TFrame",
            padding=(16, 14),
        )

        header.pack(
            fill="x",
            pady=(0, 12),
        )

        ttk.Label(
            header,
            text="GeoLeak",
            style="HeaderTitle.TLabel",
        ).pack(anchor="w")

        label = ttk.Label(
            header,
            text=(
                "Dataset integrity and spatial splitting"
                f"  |  v{__version__}"
            ),
            style="HeaderText.TLabel",
        )

        label.pack(anchor="w")

        self.wrap_labels.append(label)

    def section(self, title, description=None):
        ttk = self.ttk

        card = ttk.Frame(
            self.content,
            padding=14,
            style="Card.TFrame",
        )

        card.pack(
            fill="x",
            pady=(0, 12),
        )

        ttk.Label(
            card,
            text=title,
            style="Section.TLabel",
        ).pack(anchor="w", pady=(0, 6))

        if description:
            self.help_text(
                card, description
            )

        return card

    def help_text(self, parent, text):
        label = self.ttk.Label(
            parent,
            text=text,
            style="Help.TLabel",
            justify="left",
            wraplength=500,
        )

        label.pack(
            anchor="w",
            fill="x",
            pady=(2, 8),
        )

        self.wrap_labels.append(label)

    def build_dataset(self):
        card = self.section(
            "Dataset",
            "Select the source images and where reports should be saved."
        )

        self.path_field(
            card,
            "Image directory",
            "images",
        )

        self.path_field(
            card,
            "Metadata file (optional)",
            "metadata",
            file_picker=True,
        )

        self.path_field(
            card,
            "Output directory",
            "output",
        )

        self.help_text(
            card,
            "Use CSV or GeoJSON metadata. "
            "The output directory must be outside the image directory."
        )

    def path_field(
        self, parent, label, name,
        file_picker=False
    ):
        ttk = self.ttk

        field = ttk.Frame(
            parent,
            style="Card.TFrame",
        )

        field.pack(
            fill="x",
            pady=5,
        )

        ttk.Label(
            field,
            text=label,
            style="Card.TLabel",
        ).pack(anchor="w", pady=(0, 4))

        row = ttk.Frame(
            field,
            style="Card.TFrame",
        )

        row.pack(fill="x")
        row.columnconfigure(0, weight=1)

        entry = ttk.Entry(
            row,
            textvariable=self.fields[name],
            width=1,
        )

        entry.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=(0, 8),
        )

        button = ttk.Button(
            row,
            text="Browse...",
            command=lambda: self.browse(
                name, file_picker
            ),
        )

        button.grid(
            row=0,
            column=1,
        )

        self.inputs.extend([
            entry,
            button,
        ])

    def field(self, parent, label, name):
        ttk = self.ttk

        frame = ttk.Frame(
            parent,
            style="Card.TFrame",
        )

        ttk.Label(
            frame,
            text=label,
            style="Card.TLabel",
            wraplength=235,
            justify="left",
        ).pack(
            anchor="w",
            pady=(0, 4),
        )

        entry = ttk.Entry(
            frame,
            textvariable=self.fields[name],
            width=1,
        )

        entry.pack(fill="x")
        self.inputs.append(entry)

        return frame

    def responsive_group(
        self, parent, fields,
        columns=2, threshold=700,
    ):
        frame = self.ttk.Frame(
            parent,
            style="Card.TFrame",
        )

        frame.pack(fill="x")

        widgets = [
            self.field(frame, label, name)
            for label, name in fields
        ]

        self.groups.append(
            (frame, widgets, columns, threshold)
        )

        self.arrange_group(
            frame,
            widgets,
            1,
            columns,
        )

    def build_settings(self):
        card = self.section(
            "Audit settings",
            "The default thresholds are suitable for the demo dataset."
        )

        self.responsive_group(
            card,
            [
                ("Input CRS (CSV coordinates)", "input_crs"),
                ("Metric CRS (optional)", "metric_crs"),
                ("Proximity distance (m)", "proximity_m"),
                ("Perceptual hash distance", "max_distance"),
                ("TIFF RGB bands (optional)", "rgb_bands"),
                ("TIFF value range (optional)", "value_range"),
            ],
        )

        self.help_text(
            card,
            "Use the coordinate reference system of your CSV footprints, "
            "for example EPSG:4326. GeoJSON uses WGS84. "
            "Leave metric CRS blank for automatic selection. "
            "Leave proximity distance blank to disable that check. "
            "For multispectral TIFFs, enter the RGB band indices "
            "(one-based), such as 4, 3, 2. For higher bit-depth "
            "TIFFs, enter the pixel value range, such as 0, 3000. "
            "These are dataset-specific settings applied to TIFFs only. "
            "Leave both blank for standard automatic handling."
        )

    def build_split_settings(self):
        card = self.section(
            "Spatial split settings",
            "Used only when generating suggested splits."
        )

        self.responsive_group(
            card,
            [
                ("Block size (m)", "block_size_m"),
                ("Train / validation / test ratios", "ratios"),
                ("Random seed", "seed"),
            ],
        )

        self.help_text(
            card,
            "Ratios must sum to 1. Overlapping and identical samples "
            "are grouped together before assignment."
        )

    def build_actions(self):
        ttk = self.ttk

        card = self.section("Operations")

        frame = ttk.Frame(
            card,
            style="Card.TFrame",
        )

        frame.pack(fill="x")

        self.audit_button = ttk.Button(
            frame,
            text="Run audit",
            style="Primary.TButton",
            command=lambda: self.start_task("audit"),
        )

        self.split_button = ttk.Button(
            frame,
            text="Suggest splits",
            command=lambda: self.start_task("split"),
        )

        self.demo_button = ttk.Button(
            frame,
            text="Create demo dataset",
            command=self.create_demo,
        )

        buttons = [
            self.audit_button,
            self.split_button,
            self.demo_button,
        ]

        self.groups.append(
            (frame, buttons, 3, 720)
        )

        self.arrange_group(
            frame,
            buttons,
            1,
            3,
        )

    def build_results(self):
        ttk = self.ttk

        card = self.section("Results")

        status = ttk.Label(
            card,
            textvariable=self.status,
            style="Card.TLabel",
            justify="left",
            wraplength=500,
        )

        status.pack(
            anchor="w",
            fill="x",
        )

        self.wrap_labels.append(status)

        self.progress = ttk.Progressbar(
            card,
            mode="indeterminate",
        )

        self.progress.pack(
            fill="x",
            pady=10,
        )

        output = ttk.Label(
            card,
            textvariable=self.output_text,
            style="Help.TLabel",
            justify="left",
            wraplength=500,
        )

        output.pack(
            anchor="w",
            fill="x",
            pady=(0, 8),
        )

        self.wrap_labels.append(output)

        buttons = ttk.Frame(
            card,
            style="Card.TFrame",
        )

        buttons.pack(fill="x")

        self.report_button = ttk.Button(
            buttons,
            text="Open HTML report",
            command=self.open_report,
            state="disabled",
        )

        self.folder_button = ttk.Button(
            buttons,
            text="Open output folder",
            command=self.open_folder,
            state="disabled",
        )

        controls = [
            self.report_button,
            self.folder_button,
        ]

        self.groups.append(
            (buttons, controls, 2, 560)
        )

        self.arrange_group(
            buttons,
            controls,
            1,
            2,
        )

        self.help_text(
            card,
            "Source images and metadata are not modified."
        )

    def arrange_group(
        self, frame, widgets,
        columns, maximum_columns,
    ):
        for col in range(maximum_columns):
            frame.columnconfigure(
                col,
                weight=1 if col < columns else 0,
            )

        for index, widget in enumerate(widgets):
            widget.grid(
                row=index // columns,
                column=index % columns,
                sticky="ew",
                padx=4,
                pady=4,
            )

    def resize_content(self, event):
        width = max(1, event.width)

        self.canvas.itemconfigure(
            self.window_id,
            width=width,
        )

        for frame, widgets, maximum, threshold in self.groups:
            columns = (
                maximum
                if width >= threshold
                else 1
            )

            self.arrange_group(
                frame,
                widgets,
                columns,
                maximum,
            )

        for label in self.wrap_labels:
            label.configure(
                wraplength=max(120, width - 70)
            )

        self.update_scrollregion()

    def update_scrollregion(self, event=None):
        self.canvas.configure(
            scrollregion=self.canvas.bbox("all")
        )

    def inside_content(self, widget):
        while widget is not None:
            if widget is self.content or widget is self.canvas:
                return True

            widget = getattr(widget, "master", None)

        return False

    def mouse_wheel(self, event):
        if not self.inside_content(event.widget):
            return

        number = getattr(event, "num", None)

        if number == 4:
            steps = -3
        elif number == 5:
            steps = 3
        else:
            delta = getattr(event, "delta", 0)

            if not delta:
                return

            direction = -1 if delta > 0 else 1

            steps = direction * max(
                1, abs(delta) // 120
            ) * 3

        self.canvas.yview_scroll(
            int(steps),
            "units",
        )

        return "break"

    def focus_changed(self, event):
        widget = event.widget

        if self.inside_content(widget):
            self.root.after_idle(
                lambda: self.ensure_visible(widget)
            )

    def ensure_visible(self, widget):
        if not widget.winfo_exists():
            return

        if widget is self.canvas:
            return

        total = max(
            1, self.content.winfo_height()
        )

        visible = self.canvas.winfo_height()

        top = self.canvas.canvasy(0)

        position = (
            widget.winfo_rooty()
            - self.content.winfo_rooty()
        )

        bottom = position + widget.winfo_height()

        if position < top:
            self.canvas.yview_moveto(
                max(0, position - 12) / total
            )

        elif bottom > top + visible:
            self.canvas.yview_moveto(
                max(
                    0,
                    bottom - visible + 12
                ) / total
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
                values,
                splitting=(action == "split"),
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

    def scroll_to_results(self):
        self.root.after_idle(
            lambda: self.canvas.yview_moveto(1.0)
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
        self.scroll_to_results()

        def worker():
            try:
                result = task()

            except Exception as exc:
                traceback.print_exc()
                self.results.put(
                    (False, str(exc))
                )

            else:
                self.results.put(
                    (True, result)
                )

        threading.Thread(
            target=worker,
            daemon=True,
        ).start()

        self.root.after(
            100,
            self.poll_results,
        )

    def poll_results(self):
        try:
            success, result = self.results.get_nowait()

        except queue.Empty:
            self.root.after(
                100, self.poll_results
            )
            return

        self.busy = False
        self.progress.stop()

        self.set_busy_state(False)

        if not success:
            self.status.set(
                "Task failed. Review the settings."
            )

            self.messagebox.showerror(
                "GeoLeak error",
                result,
                parent=self.root,
            )

            return

        self.last_result = result

        self.status.set(result.message)
        self.output_text.set(
            str(result.output)
        )

        if result.images is not None:
            self.fields["images"].set(
                str(result.images)
            )

            self.fields["metadata"].set(
                str(result.metadata)
            )

            self.fields["input_crs"].set(
                DEMO_CRS
            )

            self.fields["metric_crs"].set("")
            self.fields["rgb_bands"].set("")
            self.fields["value_range"].set("")

            self.fields["output"].set(
                str(result.output / "audit")
            )

        self.folder_button.configure(
            state="normal"
        )

        if result.report is not None:
            self.report_button.configure(
                state="normal"
            )

        self.scroll_to_results()

    def set_busy_state(self, busy):
        state = (
            "disabled" if busy else "normal"
        )

        for widget in self.inputs:
            widget.configure(state=state)

        for button in (
            self.audit_button,
            self.split_button,
            self.demo_button,
        ):
            button.configure(state=state)

        self.report_button.configure(
            state="disabled"
        )

        self.folder_button.configure(
            state="disabled"
        )

    def open_report(self):
        if not self.last_result:
            return

        report = self.last_result.report

        if report is not None and report.is_file():
            webbrowser.open(
                report.resolve().as_uri()
            )

    def open_folder(self):
        if not self.last_result:
            return

        path = str(
            self.last_result.output.resolve()
        )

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
        print(
            f"Cannot open GUI: {exc}",
            file=sys.stderr,
        )

        return 1

    GeoLeakApp(root)
    root.mainloop()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
