"""FLACScope desktop interface and command-line entry point."""

from __future__ import annotations

import argparse
import json
import locale
import os
import platform
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import __version__
from .core import (
    VERDICTS,
    AnalysisResult,
    analyze_folder,
    export_csv,
    export_html,
    iter_flac_files,
)
from .i18n import LANGUAGES, translate

APP_NAME = "FLACScope"
APP_ID = "flacscope"

COLORS = {
    "background": "#0d1117",
    "surface": "#161b22",
    "surface_alt": "#1c2128",
    "border": "#30363d",
    "text": "#e6edf3",
    "muted": "#8b949e",
    "accent": "#2f81f7",
    "green": "#3fb950",
    "amber": "#d29922",
    "red": "#f85149",
}

VERDICT_COLORS = {
    "likely_authentic": COLORS["green"],
    "questionable": COLORS["amber"],
    "likely_fake": COLORS["red"],
    "limited_hires": COLORS["amber"],
    "inconclusive": COLORS["muted"],
    "error": COLORS["muted"],
}


def config_path() -> Path:
    system = platform.system()
    if system == "Windows":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif system == "Darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / APP_ID / "config.json"


def load_config() -> dict:
    try:
        return json.loads(config_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(values: dict) -> None:
    try:
        path = config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(values, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass


def detect_language() -> str:
    configured = load_config().get("language")
    if configured in LANGUAGES:
        return str(configured)
    language = (locale.getlocale()[0] or "").lower()
    for code in LANGUAGES:
        if language.startswith(code):
            return code
    return "en"


def default_music_folder() -> Path:
    configured = load_config().get("last_folder")
    if configured and Path(str(configured)).is_dir():
        return Path(str(configured))
    music = Path.home() / "Music"
    return music if music.is_dir() else Path.home()


class FlacScopeApp:
    def __init__(self, root: tk.Tk, language: str) -> None:
        self.root = root
        self.language = language
        self.results: list[AnalysisResult] = []
        self.result_by_iid: dict[str, AnalysisResult] = {}
        self.events: queue.Queue[tuple] = queue.Queue()
        self.cancelled = threading.Event()
        self.scanning = False
        self.filter_code = "all"

        self.folder_var = tk.StringVar(value=str(default_music_folder()))
        self.status_var = tk.StringVar()
        self.summary_var = tk.StringVar(value="")
        self.language_var = tk.StringVar(value=LANGUAGES[language])
        self.filter_var = tk.StringVar()

        self._configure_window()
        self._build_ui()
        self._apply_language()
        self.root.after(80, self._poll_events)

    def t(self, key: str, **values: object) -> str:
        return translate(self.language, key, **values)

    def _configure_window(self) -> None:
        self.root.title(APP_NAME)
        self.root.geometry("1180x760")
        self.root.minsize(900, 600)
        self.root.configure(background=COLORS["background"])

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=COLORS["background"])
        style.configure("Surface.TFrame", background=COLORS["surface"])
        style.configure(
            "TLabel",
            background=COLORS["background"],
            foreground=COLORS["text"],
            font=("TkDefaultFont", 10),
        )
        style.configure(
            "Title.TLabel",
            background=COLORS["background"],
            foreground=COLORS["text"],
            font=("TkDefaultFont", 24, "bold"),
        )
        style.configure(
            "Tagline.TLabel",
            background=COLORS["background"],
            foreground=COLORS["muted"],
            font=("TkDefaultFont", 11),
        )
        style.configure(
            "Muted.TLabel",
            background=COLORS["background"],
            foreground=COLORS["muted"],
            font=("TkDefaultFont", 9),
        )
        style.configure(
            "Summary.TLabel",
            background=COLORS["surface"],
            foreground=COLORS["text"],
            font=("TkDefaultFont", 10, "bold"),
            padding=(12, 9),
        )
        style.configure(
            "TButton",
            background=COLORS["surface_alt"],
            foreground=COLORS["text"],
            bordercolor=COLORS["border"],
            padding=(12, 7),
        )
        style.map(
            "TButton",
            background=[("active", "#262c36"), ("disabled", COLORS["surface"])],
            foreground=[("disabled", COLORS["muted"])],
        )
        style.configure(
            "Accent.TButton",
            background=COLORS["accent"],
            foreground="white",
            bordercolor=COLORS["accent"],
            padding=(16, 7),
            font=("TkDefaultFont", 10, "bold"),
        )
        style.map("Accent.TButton", background=[("active", "#1f6feb")])
        style.configure(
            "TEntry",
            fieldbackground=COLORS["surface"],
            foreground=COLORS["text"],
            insertcolor=COLORS["text"],
            bordercolor=COLORS["border"],
            padding=7,
        )
        style.configure(
            "TCombobox",
            fieldbackground=COLORS["surface"],
            background=COLORS["surface_alt"],
            foreground=COLORS["text"],
            arrowcolor=COLORS["text"],
            bordercolor=COLORS["border"],
            padding=6,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", COLORS["surface"])],
            background=[("readonly", COLORS["surface_alt"])],
            foreground=[("readonly", COLORS["text"])],
            selectbackground=[("readonly", COLORS["surface"])],
            selectforeground=[("readonly", COLORS["text"])],
        )
        style.configure(
            "Treeview",
            background=COLORS["surface"],
            fieldbackground=COLORS["surface"],
            foreground=COLORS["text"],
            bordercolor=COLORS["border"],
            rowheight=30,
            font=("TkDefaultFont", 10),
        )
        style.configure(
            "Treeview.Heading",
            background=COLORS["surface_alt"],
            foreground=COLORS["muted"],
            bordercolor=COLORS["border"],
            font=("TkDefaultFont", 10, "bold"),
            padding=(8, 7),
        )
        style.map(
            "Treeview",
            background=[("selected", "#1f6feb")],
            foreground=[("selected", "white")],
        )
        style.configure(
            "Horizontal.TProgressbar",
            background=COLORS["accent"],
            troughcolor=COLORS["surface_alt"],
            bordercolor=COLORS["border"],
        )

    def _build_ui(self) -> None:
        main = ttk.Frame(self.root, padding=(22, 18, 22, 14))
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(5, weight=1)

        header = ttk.Frame(main)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)

        title_box = ttk.Frame(header)
        title_box.grid(row=0, column=0, sticky="w")
        ttk.Label(title_box, text="FLACScope", style="Title.TLabel").pack(anchor="w")
        self.tagline_label = ttk.Label(title_box, style="Tagline.TLabel")
        self.tagline_label.pack(anchor="w", pady=(1, 0))

        language_box = ttk.Frame(header)
        language_box.grid(row=0, column=1, sticky="ne")
        self.language_label = ttk.Label(language_box, style="Muted.TLabel")
        self.language_label.pack(anchor="e")
        self.language_combo = ttk.Combobox(
            language_box,
            textvariable=self.language_var,
            values=list(LANGUAGES.values()),
            state="readonly",
            width=14,
        )
        self.language_combo.pack(anchor="e", pady=(3, 0))
        self.language_combo.bind("<<ComboboxSelected>>", self._change_language)

        folder_row = ttk.Frame(main)
        folder_row.grid(row=1, column=0, sticky="ew", pady=(18, 10))
        folder_row.columnconfigure(1, weight=1)
        self.folder_label = ttk.Label(folder_row)
        self.folder_label.grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.folder_entry = ttk.Entry(folder_row, textvariable=self.folder_var)
        self.folder_entry.grid(row=0, column=1, sticky="ew")
        self.browse_button = ttk.Button(folder_row, command=self._browse)
        self.browse_button.grid(row=0, column=2, padx=(10, 0))

        actions = ttk.Frame(main)
        actions.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        self.scan_button = ttk.Button(
            actions,
            style="Accent.TButton",
            command=self._start_scan,
        )
        self.scan_button.pack(side="left")
        self.stop_button = ttk.Button(actions, command=self._stop_scan, state="disabled")
        self.stop_button.pack(side="left", padx=(8, 0))
        self.csv_button = ttk.Button(actions, command=lambda: self._export("csv"))
        self.csv_button.pack(side="left", padx=(18, 0))
        self.html_button = ttk.Button(actions, command=lambda: self._export("html"))
        self.html_button.pack(side="left", padx=(8, 0))
        self.about_button = ttk.Button(actions, command=self._about)
        self.about_button.pack(side="right")

        self.summary_label = ttk.Label(main, textvariable=self.summary_var, style="Summary.TLabel")
        self.summary_label.grid(row=3, column=0, sticky="ew", pady=(0, 10))

        filter_row = ttk.Frame(main)
        filter_row.grid(row=4, column=0, sticky="ew", pady=(0, 8))
        self.filter_label = ttk.Label(filter_row, style="Muted.TLabel")
        self.filter_label.pack(side="left", padx=(0, 8))
        self.filter_combo = ttk.Combobox(
            filter_row,
            textvariable=self.filter_var,
            state="readonly",
            width=28,
        )
        self.filter_combo.pack(side="left")
        self.filter_combo.bind("<<ComboboxSelected>>", self._change_filter)
        self.hint_label = ttk.Label(filter_row, style="Muted.TLabel")
        self.hint_label.pack(side="right")

        table_frame = ttk.Frame(main)
        table_frame.grid(row=5, column=0, sticky="nsew")
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

        columns = ("file", "verdict", "score", "format", "cutoff", "highest")
        self.tree = ttk.Treeview(
            table_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
        )
        widths = {
            "file": 405,
            "verdict": 165,
            "score": 95,
            "format": 135,
            "cutoff": 115,
            "highest": 125,
        }
        for column in columns:
            self.tree.column(column, width=widths[column], minwidth=80, stretch=column == "file")
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<Double-1>", self._show_details)

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)

        for verdict, color in VERDICT_COLORS.items():
            self.tree.tag_configure(verdict, foreground=color)

        self.progress = ttk.Progressbar(main, mode="determinate", maximum=100)
        self.progress.grid(row=6, column=0, sticky="ew", pady=(12, 7))

        footer = ttk.Frame(main)
        footer.grid(row=7, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        ttk.Label(
            footer,
            textvariable=self.status_var,
            style="Muted.TLabel",
            wraplength=900,
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(
            footer,
            text=f"FLACScope v{__version__} · by aru",
            style="Muted.TLabel",
        ).grid(row=0, column=1, sticky="e", padx=(18, 0))

    def _apply_language(self) -> None:
        self.tagline_label.configure(text=self.t("tagline"))
        self.language_label.configure(text=self.t("language"))
        self.folder_label.configure(text=self.t("folder"))
        self.browse_button.configure(text=self.t("browse"))
        self.scan_button.configure(text=self.t("scan"))
        self.stop_button.configure(text=self.t("stop"))
        self.csv_button.configure(text=self.t("export_csv"))
        self.html_button.configure(text=self.t("export_html"))
        self.about_button.configure(text=self.t("about"))
        self.filter_label.configure(text=self.t("filter"))
        self.hint_label.configure(text=self.t("double_click"))

        headings = {
            "file": self.t("file"),
            "verdict": self.t("verdict"),
            "score": self.t("score"),
            "format": self.t("format"),
            "cutoff": self.t("cutoff"),
            "highest": self.t("highest"),
        }
        for column, text in headings.items():
            self.tree.heading(column, text=text)

        filter_values = [self.t("all")] + [self.t(code) for code in VERDICTS]
        self.filter_combo.configure(values=filter_values)
        if self.filter_code == "all":
            self.filter_var.set(self.t("all"))
        else:
            self.filter_var.set(self.t(self.filter_code))

        if not self.scanning and not self.results:
            self.status_var.set(self.t("ready"))
        self._refresh_summary()
        self._refresh_table()

    def _change_language(self, _event=None) -> None:
        selected = self.language_var.get()
        for code, name in LANGUAGES.items():
            if name == selected:
                self.language = code
                break
        config = load_config()
        config["language"] = self.language
        save_config(config)
        self._apply_language()

    def _change_filter(self, _event=None) -> None:
        selected = self.filter_var.get()
        if selected == self.t("all"):
            self.filter_code = "all"
        else:
            for code in VERDICTS:
                if selected == self.t(code):
                    self.filter_code = code
                    break
        self._refresh_table()

    def _browse(self) -> None:
        initial = self.folder_var.get().strip() or str(Path.home())
        selected = filedialog.askdirectory(
            parent=self.root,
            title=self.t("folder"),
            initialdir=initial if Path(initial).is_dir() else str(Path.home()),
        )
        if selected:
            self.folder_var.set(selected)

    def _start_scan(self) -> None:
        if self.scanning:
            return
        root = Path(self.folder_var.get().strip()).expanduser()
        if not root.is_dir():
            messagebox.showerror(APP_NAME, self.t("invalid_folder"), parent=self.root)
            return

        files = iter_flac_files(root)
        if not files:
            messagebox.showinfo(APP_NAME, self.t("no_files"), parent=self.root)
            return

        config = load_config()
        config["last_folder"] = str(root)
        config["language"] = self.language
        save_config(config)

        self.results = []
        self._refresh_summary()
        self._refresh_table()
        self.cancelled.clear()
        self.scanning = True
        self.scan_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.progress.configure(value=0)
        self.status_var.set(self.t("scanning", done=0, total=len(files), name=""))

        def progress(done: int, total: int, path: Path) -> None:
            self.events.put(("progress", done, total, path.name))

        def worker() -> None:
            try:
                results = analyze_folder(
                    root,
                    progress=progress,
                    cancelled=self.cancelled,
                    workers=4,
                )
                self.events.put(("done", results, self.cancelled.is_set()))
            except Exception as exc:
                self.events.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _stop_scan(self) -> None:
        self.cancelled.set()
        self.stop_button.configure(state="disabled")

    def _poll_events(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                if event[0] == "progress":
                    _kind, done, total, name = event
                    self.progress.configure(value=(done / total * 100) if total else 0)
                    self.status_var.set(
                        self.t("scanning", done=done, total=total, name=name)
                    )
                elif event[0] == "done":
                    _kind, results, stopped = event
                    self.results = results
                    self.scanning = False
                    self.scan_button.configure(state="normal")
                    self.stop_button.configure(state="disabled")
                    self.progress.configure(value=100 if not stopped else self.progress["value"])
                    if stopped:
                        self.status_var.set(self.t("stopped", total=len(results)))
                    else:
                        self.status_var.set(self.t("done", total=len(results)))
                    self._refresh_summary()
                    self._refresh_table()
                elif event[0] == "error":
                    self.scanning = False
                    self.scan_button.configure(state="normal")
                    self.stop_button.configure(state="disabled")
                    messagebox.showerror(APP_NAME, event[1], parent=self.root)
        except queue.Empty:
            pass
        self.root.after(80, self._poll_events)

    def _refresh_summary(self) -> None:
        if not self.results:
            self.summary_var.set(f"{self.t('summary_total')}: 0")
            return
        counts = {code: 0 for code in VERDICTS}
        for item in self.results:
            counts[item.verdict] = counts.get(item.verdict, 0) + 1
        parts = [f"{self.t('summary_total')}: {len(self.results)}"]
        for code in VERDICTS:
            if counts.get(code):
                parts.append(f"{self.t(code)}: {counts[code]}")
        self.summary_var.set("   ·   ".join(parts))

    def _refresh_table(self) -> None:
        if not hasattr(self, "tree"):
            return
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self.result_by_iid.clear()

        for item in self.results:
            if self.filter_code != "all" and item.verdict != self.filter_code:
                continue
            cutoff = f"{item.cutoff_hz / 1000:.1f} kHz" if item.cutoff_hz else "—"
            highest = f"{item.highest_hz / 1000:.1f} kHz" if item.highest_hz else "—"
            iid = self.tree.insert(
                "",
                "end",
                values=(
                    str(item.relative_path),
                    item.verdict_text(self.language),
                    f"{item.score}/100",
                    item.format_text,
                    cutoff,
                    highest,
                ),
                tags=(item.verdict,),
            )
            self.result_by_iid[iid] = item

    def _export(self, kind: str) -> None:
        if not self.results:
            messagebox.showinfo(APP_NAME, self.t("nothing_export"), parent=self.root)
            return
        if kind == "csv":
            destination = filedialog.asksaveasfilename(
                parent=self.root,
                title=self.t("export_csv"),
                defaultextension=".csv",
                filetypes=[("CSV", "*.csv")],
                initialfile="flacscope-report.csv",
            )
            if destination:
                export_csv(self.results, Path(destination), self.language)
        else:
            destination = filedialog.asksaveasfilename(
                parent=self.root,
                title=self.t("export_html"),
                defaultextension=".html",
                filetypes=[("HTML", "*.html")],
                initialfile="flacscope-report.html",
            )
            if destination:
                export_html(self.results, Path(destination), self.language)
        if destination:
            self.status_var.set(self.t("exported", path=destination))

    def _about(self) -> None:
        messagebox.showinfo(
            self.t("about_title"),
            f"FLACScope v{__version__}\n\n{self.t('about_body')}",
            parent=self.root,
        )

    def _show_details(self, _event=None) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        item = self.result_by_iid.get(selection[0])
        if item is None:
            return

        window = tk.Toplevel(self.root)
        window.title(str(item.relative_path))
        window.geometry("760x620")
        window.minsize(620, 480)
        window.configure(background=COLORS["background"])
        window.transient(self.root)

        frame = ttk.Frame(window, padding=20)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(3, weight=1)

        ttk.Label(
            frame,
            text=str(item.relative_path),
            style="Title.TLabel",
            wraplength=700,
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(
            frame,
            text=(
                f"{item.verdict_text(self.language)} · {item.score}/100 · "
                f"{item.format_text} · {item.channels or '—'} ch"
            ),
            style="Tagline.TLabel",
        ).grid(row=1, column=0, sticky="w", pady=(4, 12))
        ttk.Label(
            frame,
            text=item.reason_text(self.language),
            style="TLabel",
            wraplength=700,
            justify="left",
        ).grid(row=2, column=0, sticky="ew", pady=(0, 16))

        ttk.Label(frame, text=self.t("band_chart"), style="Muted.TLabel").grid(
            row=3,
            column=0,
            sticky="nw",
        )
        canvas = tk.Canvas(
            frame,
            height=240,
            background=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        canvas.grid(row=4, column=0, sticky="ew", pady=(6, 16))
        canvas.bind("<Configure>", lambda _event: self._draw_chart(canvas, item))

        ttk.Label(frame, text=self.t("metadata"), style="Muted.TLabel").grid(
            row=5,
            column=0,
            sticky="w",
        )
        metadata = "\n".join(f"{name} = {value}" for name, value in item.tags[:30])
        if not metadata:
            metadata = self.t("no_metadata")
        text = tk.Text(
            frame,
            height=7,
            background=COLORS["surface"],
            foreground=COLORS["text"],
            insertbackground=COLORS["text"],
            relief="flat",
            wrap="word",
            font=("TkDefaultFont", 9),
        )
        text.grid(row=6, column=0, sticky="ew", pady=(6, 14))
        text.insert("1.0", metadata)
        text.configure(state="disabled")

        ttk.Button(frame, text=self.t("close"), command=window.destroy).grid(
            row=7,
            column=0,
            sticky="e",
        )

    @staticmethod
    def _draw_chart(canvas: tk.Canvas, item: AnalysisResult) -> None:
        canvas.delete("all")
        width = max(canvas.winfo_width(), 100)
        height = max(canvas.winfo_height(), 100)
        left, right, top, bottom = 46, 16, 18, 34
        plot_width = width - left - right
        plot_height = height - top - bottom

        for db in (0, -20, -40, -60, -80):
            y = top + (0 - db) / 90 * plot_height
            canvas.create_line(left, y, width - right, y, fill=COLORS["border"])
            canvas.create_text(
                left - 6,
                y,
                text=str(db),
                anchor="e",
                fill=COLORS["muted"],
                font=("TkDefaultFont", 8),
            )

        if not item.band_levels:
            return
        bar_width = max(3, plot_width / len(item.band_levels) - 2)
        for index, (center, level) in enumerate(item.band_levels):
            clamped = max(-90.0, min(0.0, level))
            x = left + index * (plot_width / len(item.band_levels))
            y = top + (0 - clamped) / 90 * plot_height
            color = COLORS["accent"] if level > -80 else COLORS["border"]
            canvas.create_rectangle(
                x,
                y,
                x + bar_width,
                top + plot_height,
                fill=color,
                outline="",
            )
            if index % 4 == 0:
                canvas.create_text(
                    x + bar_width / 2,
                    height - 18,
                    text=f"{center / 1000:.0f}k",
                    anchor="n",
                    fill=COLORS["muted"],
                    font=("TkDefaultFont", 8),
                )


def run_gui(language: str | None = None) -> int:
    root = tk.Tk()
    FlacScopeApp(root, language or detect_language())
    root.mainloop()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="flacscope",
        description="Check whether FLAC files look genuinely lossless.",
    )
    parser.add_argument("--version", action="version", version=f"FLACScope {__version__}")
    parser.add_argument("--lang", choices=sorted(LANGUAGES), help="Interface/report language")
    parser.add_argument("--scan", type=Path, help="Scan a folder without opening the GUI")
    parser.add_argument("--csv", type=Path, help="Write a CSV report after --scan")
    parser.add_argument("--html", type=Path, help="Write an HTML report after --scan")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    language = args.lang or detect_language()

    if args.scan:
        root = args.scan.expanduser()
        if not root.is_dir():
            print(translate(language, "invalid_folder"), file=sys.stderr)
            return 2
        results = analyze_folder(root, workers=4)
        for item in results:
            print(
                f"{item.score:3d}/100  {item.verdict:<18}  {item.relative_path}  "
                f"— {item.reason_text(language)}"
            )
        if args.csv:
            export_csv(results, args.csv, language)
        if args.html:
            export_html(results, args.html, language)
        return 0

    return run_gui(language)


if __name__ == "__main__":
    raise SystemExit(main())
