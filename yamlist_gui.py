import os
import re
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk


def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def bundle_dir():
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", app_dir())
    return os.path.dirname(os.path.abspath(__file__))


def resource_dirs():
    if getattr(sys, "frozen", False):
        return (bundle_dir(), app_dir())
    return (app_dir(),)


def resolve_yamlist_exe():
    for directory in resource_dirs():
        candidate = os.path.join(directory, "yamlist.exe")
        if os.path.isfile(candidate):
            return candidate
    return os.path.join(app_dir(), "yamlist.exe")


def bundled_labels_path():
    return os.path.join(bundle_dir(), "Labels.txt")


def writable_labels_path():
    return os.path.join(app_dir(), "Labels.txt")


def read_text_file(path):
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        return handle.read()


HASH_PLACEHOLDER = re.compile(r"^0x[0-9a-fA-F]+$")
EMPTY_SCRIPT_STUBS = {"game_", "effect_", "sound_", "expression_"}


def parse_yaml_scalar(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def is_usable_label(value):
    if not value or not value.strip():
        return False
    value = value.strip()
    if HASH_PLACEHOLDER.match(value) or value in EMPTY_SCRIPT_STUBS:
        return False
    return True


def parse_yaml_scalar(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def is_usable_label(value):
    if not value or not value.strip():
        return False
    return HASH_PLACEHOLDER.match(value.strip()) is None


def extract_yml_labels(yml_text):
    """Collect Hash40 names from a motion_list.yml document."""
    found = []
    seen = set()
    list_indent = None
    motion_indent = None
    field_indent = None
    in_scripts = False
    in_animations = False

    def add(value):
        value = parse_yaml_scalar(value)
        if is_usable_label(value) and value not in seen:
            seen.add(value)
            found.append(value)

    for raw in yml_text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        stripped = raw.strip()

        if indent == 0:
            key, sep, value = stripped.partition(":")
            if sep and key in ("motion_path", "id_hash"):
                add(value)
            if key == "list":
                list_indent = 0
                motion_indent = None
                field_indent = None
            in_scripts = False
            in_animations = False
            continue

        if list_indent is None:
            continue

        if motion_indent is None and stripped.endswith(":") and not stripped.startswith("-"):
            motion_indent = indent
            add(stripped[:-1])
            in_scripts = False
            in_animations = False
            field_indent = None
            continue

        if motion_indent is not None and indent == motion_indent and stripped.endswith(":") and not stripped.startswith("-"):
            add(stripped[:-1])
            in_scripts = False
            in_animations = False
            field_indent = None
            continue

        if motion_indent is None or indent <= motion_indent:
            continue

        if field_indent is None and ":" in stripped and not stripped.startswith("-"):
            field_indent = indent

        if field_indent is not None and indent == field_indent:
            key, sep, value = stripped.partition(":")
            key = key.strip()
            in_scripts = key == "scripts"
            in_animations = key == "animations"
            if key == "game_script":
                add(value)
        elif field_indent is not None and indent > field_indent:
            if in_animations and stripped.startswith("- name:"):
                add(stripped.split(":", 1)[1])
            elif in_scripts and stripped.startswith("- "):
                add(stripped[2:])

    return found


def merge_new_labels(labels_text, candidates):
    existing = {line.strip() for line in labels_text.splitlines() if line.strip()}
    added = [label for label in candidates if label not in existing]
    if not added:
        return labels_text, []
    content = labels_text.rstrip("\n")
    if content:
        content += "\n"
    content += "\n".join(added) + "\n"
    return content, added


SCRIPT_DIR = app_dir()
BUNDLE_DIR = bundle_dir()
YAMLIST_EXE = resolve_yamlist_exe()


def enable_dpi_awareness():
    try:
        from ctypes import windll

        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


class Theme:
    bg = "#12141a"
    surface = "#1c1f28"
    surface_alt = "#242833"
    field = "#101218"
    border = "#323848"
    text = "#f0f2f5"
    muted = "#8b92a5"
    accent = "#5b8def"
    accent_hover = "#7aa3f5"
    accent_pressed = "#3d6fd4"
    success = "#4ade80"
    error = "#f87171"
    warning = "#fbbf24"


class HoverButton(tk.Label):
    def __init__(self, parent, text, command, bg, fg, hover_bg, active_bg, **kwargs):
        super().__init__(
            parent,
            text=text,
            bg=bg,
            fg=fg,
            cursor="hand2",
            **kwargs,
        )
        self._command = command
        self._bg = bg
        self._hover_bg = hover_bg
        self._active_bg = active_bg
        self._enabled = True
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    def _on_enter(self, _event=None):
        if self._enabled:
            self.configure(bg=self._hover_bg)

    def _on_leave(self, _event=None):
        if self._enabled:
            self.configure(bg=self._bg)

    def _on_press(self, _event=None):
        if self._enabled:
            self.configure(bg=self._active_bg)

    def _on_release(self, _event=None):
        if not self._enabled:
            return
        self.configure(bg=self._hover_bg)
        self._command()

    def set_enabled(self, enabled):
        self._enabled = enabled
        self.configure(
            bg=self._bg if enabled else Theme.surface_alt,
            fg=Theme.text if enabled else Theme.muted,
            cursor="hand2" if enabled else "arrow",
        )


class SegmentedControl(tk.Frame):
    def __init__(self, parent, options, variable, command):
        super().__init__(parent, bg=Theme.surface_alt, highlightthickness=1, highlightbackground=Theme.border)
        self.variable = variable
        self.command = command
        self.buttons = {}

        for index, (value, label) in enumerate(options):
            button = tk.Label(
                self,
                text=label,
                font=("Segoe UI", 10),
                cursor="hand2",
                padx=16,
                pady=9,
            )
            button.grid(row=0, column=index, sticky="nsew")
            self.grid_columnconfigure(index, weight=1)
            button.bind("<Button-1>", lambda _e, v=value: self._select(v))
            self.buttons[value] = button

        self.refresh()

    def _select(self, value):
        self.variable.set(value)
        self.refresh()
        self.command()

    def refresh(self):
        selected = self.variable.get()
        for value, button in self.buttons.items():
            if value == selected:
                button.configure(bg=Theme.accent, fg="#ffffff", font=("Segoe UI", 10, "bold"))
            else:
                button.configure(bg=Theme.surface_alt, fg=Theme.muted, font=("Segoe UI", 10))


class YamlistGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Yamlist")
        self.root.geometry("680x720")
        self.root.minsize(560, 620)
        self.root.configure(bg=Theme.bg)

        self.mode_var = tk.StringVar(value="disasm")
        self.disasm_input_var = tk.StringVar()
        self.disasm_output_var = tk.StringVar()
        self.asm_input_var = tk.StringVar()
        self.asm_output_var = tk.StringVar()
        self.output_auto = {"disasm": True, "asm": True}
        self.last_dir = SCRIPT_DIR
        self.busy = False
        self.labels_editor = None
        self.labels_editor_text = None
        self.bundled_labels = self._load_bundled_labels()
        self.labels_content = self._load_user_labels()
        self.labels_dirty = False

        self.disasm_input_var.trace_add("write", lambda *_: self._on_input_changed("disasm"))
        self.disasm_output_var.trace_add("write", lambda *_: self._on_output_changed("disasm"))
        self.asm_input_var.trace_add("write", lambda *_: self._on_input_changed("asm"))
        self.asm_output_var.trace_add("write", lambda *_: self._on_output_changed("asm"))

        self._setup_styles()
        self._build_ui()
        self.update_ui()
        self._center_window()
        self._append_status("Ready. Select a conversion mode and a file to begin.", "muted")

        self.root.bind("<Return>", self._on_return)
        self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)

    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Dark.Horizontal.TProgressbar",
            troughcolor=Theme.field,
            background=Theme.accent,
            bordercolor=Theme.border,
            lightcolor=Theme.accent,
            darkcolor=Theme.accent,
        )
        style.configure(
            "Dark.TEntry",
            fieldbackground=Theme.field,
            foreground=Theme.text,
            insertcolor=Theme.text,
            bordercolor=Theme.border,
            lightcolor=Theme.border,
            darkcolor=Theme.border,
            padding=8,
        )
        style.map(
            "Dark.TEntry",
            fieldbackground=[("readonly", Theme.field), ("focus", Theme.field)],
            bordercolor=[("focus", Theme.accent)],
            lightcolor=[("focus", Theme.accent)],
            darkcolor=[("focus", Theme.accent)],
        )

    def _build_ui(self):
        container = tk.Frame(self.root, bg=Theme.bg)
        container.pack(fill=tk.BOTH, expand=True, padx=28, pady=24)
        container.grid_columnconfigure(0, weight=1)
        container.grid_rowconfigure(3, weight=1)

        header = tk.Frame(container, bg=Theme.bg)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 20))

        tk.Label(
            header,
            text="Yamlist",
            bg=Theme.bg,
            fg=Theme.text,
            font=("Segoe UI", 22, "bold"),
        ).pack(anchor="w")
        tk.Label(
            header,
            text="Convert Smash motion list files between BIN and YML.",
            bg=Theme.bg,
            fg=Theme.muted,
            font=("Segoe UI", 10),
        ).pack(anchor="w", pady=(4, 0))

        mode_card = self._card(container)
        mode_card.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        tk.Label(
            mode_card,
            text="CONVERSION MODE",
            bg=Theme.surface,
            fg=Theme.muted,
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", pady=(0, 10))
        self.mode_control = SegmentedControl(
            mode_card,
            options=(
                ("disasm", "BIN  →  YML"),
                ("asm", "YML  →  BIN"),
            ),
            variable=self.mode_var,
            command=self.update_ui,
        )
        self.mode_control.pack(fill=tk.X)

        files_card = self._card(container)
        files_card.grid(row=2, column=0, sticky="ew", pady=(0, 14))
        files_card.grid_columnconfigure(0, weight=1)

        self.disasm_fields = tk.Frame(files_card, bg=Theme.surface)
        self.disasm_fields.grid(row=0, column=0, sticky="ew")
        self.disasm_fields.grid_columnconfigure(0, weight=1)
        self._field_label(self.disasm_fields, "Input BIN file", 0)
        self._path_entry(self.disasm_fields, self.disasm_input_var, 0)
        self._ghost_button(self.disasm_fields, "Browse", lambda: self.browse_input_file("disasm"), 0)

        self.labels_label = self._field_label(self.disasm_fields, "Labels", 1)
        self.labels_info = tk.Label(
            self.disasm_fields,
            bg=Theme.surface,
            fg=Theme.muted,
            font=("Segoe UI", 9),
            anchor="w",
        )
        self.labels_info.grid(row=3, column=0, sticky="ew", padx=(0, 8))
        self.labels_button = self._ghost_button(self.disasm_fields, "Edit", self.open_labels_editor, 1)

        self._field_label(self.disasm_fields, "Output YML file", 2)
        self._path_entry(self.disasm_fields, self.disasm_output_var, 2)
        self._ghost_button(self.disasm_fields, "Browse", lambda: self.browse_output_file("disasm"), 2)

        self.asm_fields = tk.Frame(files_card, bg=Theme.surface)
        self.asm_fields.grid(row=0, column=0, sticky="ew")
        self.asm_fields.grid_columnconfigure(0, weight=1)
        self._field_label(self.asm_fields, "Input YML file", 0)
        self._path_entry(self.asm_fields, self.asm_input_var, 0)
        self._ghost_button(self.asm_fields, "Browse", lambda: self.browse_input_file("asm"), 0)

        self._field_label(self.asm_fields, "Output BIN file", 1)
        self._path_entry(self.asm_fields, self.asm_output_var, 1)
        self._ghost_button(self.asm_fields, "Browse", lambda: self.browse_output_file("asm"), 1)

        self._refresh_labels_info()

        actions = tk.Frame(container, bg=Theme.bg)
        actions.grid(row=3, column=0, sticky="nsew")
        actions.grid_columnconfigure(0, weight=1)
        actions.grid_rowconfigure(3, weight=1)

        self.convert_button = HoverButton(
            actions,
            text="Convert",
            command=self.run_conversion,
            bg=Theme.accent,
            fg="#ffffff",
            hover_bg=Theme.accent_hover,
            active_bg=Theme.accent_pressed,
            font=("Segoe UI", 11, "bold"),
            pady=12,
        )
        self.convert_button.grid(row=0, column=0, sticky="ew")

        self.progress = ttk.Progressbar(
            actions,
            style="Dark.Horizontal.TProgressbar",
            mode="indeterminate",
        )

        status_header = tk.Frame(actions, bg=Theme.bg)
        status_header.grid(row=2, column=0, sticky="ew", pady=(18, 8))
        tk.Label(
            status_header,
            text="STATUS",
            bg=Theme.bg,
            fg=Theme.muted,
            font=("Segoe UI", 8, "bold"),
        ).pack(side=tk.LEFT)
        self.open_output_link = tk.Label(
            status_header,
            text="Open output folder",
            bg=Theme.bg,
            fg=Theme.accent,
            font=("Segoe UI", 9),
            cursor="hand2",
        )
        self.open_output_link.bind("<Button-1>", lambda _e: self._open_output_folder())
        self.clear_link = tk.Label(
            status_header,
            text="Clear",
            bg=Theme.bg,
            fg=Theme.muted,
            font=("Segoe UI", 9),
            cursor="hand2",
        )
        self.clear_link.bind("<Button-1>", lambda _e: self._clear_status())
        self.clear_link.pack(side=tk.RIGHT)

        log_wrap = tk.Frame(
            actions,
            bg=Theme.surface,
            highlightthickness=1,
            highlightbackground=Theme.border,
        )
        log_wrap.grid(row=3, column=0, sticky="nsew")
        log_wrap.grid_columnconfigure(0, weight=1)
        log_wrap.grid_rowconfigure(0, weight=1)

        self.status_text = tk.Text(
            log_wrap,
            height=8,
            wrap=tk.WORD,
            bg=Theme.field,
            fg=Theme.text,
            insertbackground=Theme.text,
            relief=tk.FLAT,
            borderwidth=0,
            padx=12,
            pady=10,
            font=("Consolas", 9),
            state=tk.DISABLED,
        )
        self.status_text.grid(row=0, column=0, sticky="nsew")
        self.status_text.tag_configure("info", foreground=Theme.text)
        self.status_text.tag_configure("success", foreground=Theme.success)
        self.status_text.tag_configure("error", foreground=Theme.error)
        self.status_text.tag_configure("warning", foreground=Theme.warning)
        self.status_text.tag_configure("muted", foreground=Theme.muted)

        scrollbar = tk.Scrollbar(
            log_wrap,
            troughcolor=Theme.surface,
            bg=Theme.surface_alt,
            activebackground=Theme.border,
            bd=0,
            relief=tk.FLAT,
            command=self.status_text.yview,
        )
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.status_text.configure(yscrollcommand=scrollbar.set)

    def _card(self, parent):
        card = tk.Frame(
            parent,
            bg=Theme.surface,
            highlightthickness=1,
            highlightbackground=Theme.border,
            padx=16,
            pady=16,
        )
        return card

    def _field_label(self, parent, text, row):
        label = tk.Label(
            parent,
            text=text.upper(),
            bg=Theme.surface,
            fg=Theme.muted,
            font=("Segoe UI", 8, "bold"),
        )
        label.grid(row=row * 2, column=0, columnspan=2, sticky="w", pady=(0 if row == 0 else 12, 6))
        return label

    def _path_entry(self, parent, variable, row):
        entry = ttk.Entry(parent, textvariable=variable, style="Dark.TEntry")
        entry.grid(row=row * 2 + 1, column=0, sticky="ew", padx=(0, 8))
        parent.grid_columnconfigure(0, weight=1)
        return entry

    def _ghost_button(self, parent, text, command, row):
        button = HoverButton(
            parent,
            text=text,
            command=command,
            bg=Theme.surface_alt,
            fg=Theme.text,
            hover_bg=Theme.border,
            active_bg=Theme.field,
            font=("Segoe UI", 9),
            padx=14,
            pady=7,
            highlightthickness=1,
            highlightbackground=Theme.border,
        )
        button.grid(row=row * 2 + 1, column=1, sticky="e")
        return button

    def _center_window(self):
        self.root.update_idletasks()
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        x = (self.root.winfo_screenwidth() - width) // 2
        y = (self.root.winfo_screenheight() - height) // 2
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def _input_var(self, mode=None):
        mode = mode or self.mode_var.get()
        return self.disasm_input_var if mode == "disasm" else self.asm_input_var

    def _output_var(self, mode=None):
        mode = mode or self.mode_var.get()
        return self.disasm_output_var if mode == "disasm" else self.asm_output_var

    def _on_input_changed(self, mode):
        if self.output_auto[mode]:
            self._suggest_output(mode)

    def _on_output_changed(self, mode):
        suggested = self._suggested_output(mode, self._input_var(mode).get())
        current = self._output_var(mode).get()
        self.output_auto[mode] = not current or current == suggested

    def _suggested_output(self, mode, input_path):
        if not input_path:
            return ""
        ext = ".yml" if mode == "disasm" else ".bin"
        return os.path.splitext(input_path)[0] + ext

    def _suggest_output(self, mode=None):
        mode = mode or self.mode_var.get()
        suggested = self._suggested_output(mode, self._input_var(mode).get())
        if suggested:
            self.output_auto[mode] = True
            self._output_var(mode).set(suggested)

    def update_ui(self):
        if self.mode_var.get() == "disasm":
            self.asm_fields.grid_remove()
            self.disasm_fields.grid()
        else:
            self.disasm_fields.grid_remove()
            self.asm_fields.grid()
        self.mode_control.refresh()

    def browse_input_file(self, mode=None):
        mode = mode or self.mode_var.get()
        filetypes = [("YML files", "*.yml")] if mode == "asm" else [("BIN files", "*.bin")]
        filename = filedialog.askopenfilename(
            title="Select input YML file" if mode == "asm" else "Select input BIN file",
            initialdir=self.last_dir,
            filetypes=filetypes + [("All files", "*.*")],
        )
        if filename:
            self.last_dir = os.path.dirname(filename)
            self.output_auto[mode] = True
            self._input_var(mode).set(filename)
            self._suggest_output(mode)

    def browse_output_file(self, mode=None):
        mode = mode or self.mode_var.get()
        filetypes = [("BIN files", "*.bin")] if mode == "asm" else [("YML files", "*.yml")]
        filename = filedialog.asksaveasfilename(
            title="Select output BIN file" if mode == "asm" else "Select output YML file",
            initialdir=self.last_dir,
            filetypes=filetypes + [("All files", "*.*")],
            defaultextension=".bin" if mode == "asm" else ".yml",
        )
        if filename:
            ext = ".bin" if mode == "asm" else ".yml"
            if not filename.lower().endswith(ext):
                filename += ext
            self.last_dir = os.path.dirname(filename)
            self.output_auto[mode] = False
            self._output_var(mode).set(filename)

    def _current_labels_text(self):
        if self.labels_editor_text is not None and self.labels_editor is not None and self.labels_editor.winfo_exists():
            return self.labels_editor_text.get("1.0", "end-1c")
        return self.labels_content

    def _sync_labels_editor(self, text):
        if self.labels_editor_text is None:
            return
        if self.labels_editor is None or not self.labels_editor.winfo_exists():
            return
        self.labels_editor_text.delete("1.0", tk.END)
        self.labels_editor_text.insert("1.0", text)

    def _harvest_new_labels_from_yml(self, yml_path):
        try:
            yml_text = read_text_file(yml_path)
        except OSError as exc:
            self.update_status(f"Could not read YML for new labels: {exc}", "warning")
            return []

        try:
            candidates = extract_yml_labels(yml_text)
            merged, added = merge_new_labels(self._current_labels_text(), candidates)
        except Exception as exc:
            self.update_status(f"Could not scan YML for new labels: {exc}", "warning")
            return []

        if not added:
            return []

        path = self._write_labels(merged)
        if not path:
            return []

        self.labels_content = merged
        self.labels_dirty = False
        self._sync_labels_editor(merged)
        self._refresh_labels_info()
        return added

    def _load_bundled_labels(self):
        path = bundled_labels_path()
        if os.path.isfile(path):
            return read_text_file(path)
        return ""

    def _load_user_labels(self):
        path = writable_labels_path()
        if os.path.isfile(path):
            return read_text_file(path)
        return self.bundled_labels

    def _labels_line_count(self, text=None):
        content = self.labels_content if text is None else text
        if not content:
            return 0
        return len(content.splitlines())

    def _refresh_labels_info(self):
        count = self._labels_line_count()
        suffix = "unsaved changes" if self.labels_dirty else "included with the app"
        self.labels_info.config(text=f"{count:,} labels  ·  {suffix}")

    def _on_return(self, event):
        if isinstance(event.widget, tk.Text):
            return
        self.run_conversion()

    def open_labels_editor(self):
        if self.labels_editor is not None and self.labels_editor.winfo_exists():
            self.labels_editor.lift()
            self.labels_editor.focus_force()
            return

        window = tk.Toplevel(self.root)
        window.title("Edit labels")
        window.configure(bg=Theme.bg)
        window.geometry("720x640")
        window.minsize(480, 400)
        window.transient(self.root)
        self.labels_editor = window
        self.labels_editor_text = None

        header = tk.Frame(window, bg=Theme.bg)
        header.pack(fill=tk.X, padx=20, pady=(18, 10))
        tk.Label(
            header,
            text="Labels",
            bg=Theme.bg,
            fg=Theme.text,
            font=("Segoe UI", 16, "bold"),
        ).pack(anchor="w")
        hint = tk.Label(
            header,
            text="One label per line. These names are used when converting BIN to YML.",
            bg=Theme.bg,
            fg=Theme.muted,
            font=("Segoe UI", 9),
        )
        hint.pack(anchor="w", pady=(4, 0))

        editor_wrap = tk.Frame(
            window,
            bg=Theme.surface,
            highlightthickness=1,
            highlightbackground=Theme.border,
        )
        editor_wrap.pack(fill=tk.BOTH, expand=True, padx=20)
        editor_wrap.grid_columnconfigure(0, weight=1)
        editor_wrap.grid_rowconfigure(0, weight=1)

        editor = tk.Text(
            editor_wrap,
            wrap=tk.NONE,
            bg=Theme.field,
            fg=Theme.text,
            insertbackground=Theme.text,
            relief=tk.FLAT,
            borderwidth=0,
            padx=12,
            pady=10,
            font=("Consolas", 10),
            undo=True,
        )
        editor.grid(row=0, column=0, sticky="nsew")
        editor.insert("1.0", self.labels_content)
        editor.edit_reset()
        editor.mark_set(tk.INSERT, "1.0")
        editor.focus_set()
        self.labels_editor_text = editor

        yscroll = tk.Scrollbar(
            editor_wrap,
            troughcolor=Theme.surface,
            bg=Theme.surface_alt,
            activebackground=Theme.border,
            bd=0,
            relief=tk.FLAT,
            command=editor.yview,
        )
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll = tk.Scrollbar(
            editor_wrap,
            orient=tk.HORIZONTAL,
            troughcolor=Theme.surface,
            bg=Theme.surface_alt,
            activebackground=Theme.border,
            bd=0,
            relief=tk.FLAT,
            command=editor.xview,
        )
        xscroll.grid(row=1, column=0, sticky="ew")
        editor.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)

        footer = tk.Frame(window, bg=Theme.bg)
        footer.pack(fill=tk.X, padx=20, pady=16)
        count_label = tk.Label(
            footer,
            bg=Theme.bg,
            fg=Theme.muted,
            font=("Segoe UI", 9),
        )
        count_label.pack(side=tk.LEFT)

        def current_text():
            return editor.get("1.0", "end-1c")

        def refresh_count(_event=None):
            count_label.config(text=f"{self._labels_line_count(current_text()):,} lines")

        def apply_text(text, dirty):
            self.labels_content = text
            self.labels_dirty = dirty
            self._refresh_labels_info()
            refresh_count()

        def save_labels():
            text = current_text()
            path = self._write_labels(text)
            if path:
                apply_text(text, False)
                self._append_status(f"Saved labels to {path}", "success")

        def reset_labels():
            if not messagebox.askyesno(
                "Reset labels",
                "Replace the current labels with the included default list?",
                parent=window,
            ):
                return
            editor.delete("1.0", tk.END)
            editor.insert("1.0", self.bundled_labels)
            editor.edit_reset()
            apply_text(self.bundled_labels, True)
            refresh_count()

        def close_editor():
            apply_text(current_text(), current_text() != self._saved_labels_snapshot())
            window.destroy()
            self.labels_editor = None
            self.labels_editor_text = None

        reset_button = HoverButton(
            footer,
            text="Reset to default",
            command=reset_labels,
            bg=Theme.surface_alt,
            fg=Theme.text,
            hover_bg=Theme.border,
            active_bg=Theme.field,
            font=("Segoe UI", 9),
            padx=12,
            pady=7,
            highlightthickness=1,
            highlightbackground=Theme.border,
        )
        reset_button.pack(side=tk.RIGHT)
        save_button = HoverButton(
            footer,
            text="Save",
            command=save_labels,
            bg=Theme.accent,
            fg="#ffffff",
            hover_bg=Theme.accent_hover,
            active_bg=Theme.accent_pressed,
            font=("Segoe UI", 9, "bold"),
            padx=16,
            pady=7,
        )
        save_button.pack(side=tk.RIGHT, padx=(0, 8))

        editor.bind("<KeyRelease>", refresh_count)
        window.protocol("WM_DELETE_WINDOW", close_editor)
        refresh_count()

    def _saved_labels_snapshot(self):
        path = writable_labels_path()
        if os.path.isfile(path):
            return read_text_file(path)
        return self.bundled_labels

    def _write_labels(self, text):
        targets = [writable_labels_path()]
        last_error = None
        for path in targets:
            try:
                with open(path, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(text)
                return path
            except OSError as exc:
                last_error = exc
        try:
            handle, path = tempfile.mkstemp(prefix="yamlist_labels_", suffix=".txt")
            with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as file_obj:
                file_obj.write(text)
            return path
        except OSError as exc:
            messagebox.showerror("Yamlist", f"Could not save labels.\n{last_error or exc}")
            return None

    def update_status(self, message, kind="info"):
        self.root.after(0, lambda: self._append_status(message, kind))

    def _append_status(self, message, kind="info"):
        stamp = datetime.now().strftime("%H:%M:%S")
        self.status_text.config(state=tk.NORMAL)
        self.status_text.insert(tk.END, f"[{stamp}]  ", "muted")
        self.status_text.insert(tk.END, message + "\n", kind)
        self.status_text.see(tk.END)
        self.status_text.config(state=tk.DISABLED)

    def _clear_status(self):
        self.status_text.config(state=tk.NORMAL)
        self.status_text.delete("1.0", tk.END)
        self.status_text.config(state=tk.DISABLED)
        self.open_output_link.pack_forget()

    def _open_output_folder(self):
        output_file = self._output_var().get()
        folder = os.path.dirname(output_file) if output_file else ""
        if folder and os.path.isdir(folder):
            os.startfile(folder)

    def _set_busy(self, busy):
        self.busy = busy
        self.convert_button.set_enabled(not busy)
        self.convert_button.configure(text="Converting…" if busy else "Convert")
        if busy:
            self.progress.grid(row=1, column=0, sticky="ew", pady=(10, 0))
            self.progress.start(12)
        else:
            self.progress.stop()
            self.progress.grid_forget()

    def run_conversion(self):
        if self.busy:
            return

        mode = self.mode_var.get()
        input_file = self._input_var(mode).get().strip()
        output_file = self._output_var(mode).get().strip()

        if not os.path.isfile(YAMLIST_EXE):
            messagebox.showerror("Yamlist", "yamlist.exe was not found.")
            return
        if not input_file:
            messagebox.showerror("Yamlist", "Please select an input file.")
            return
        if not os.path.exists(input_file):
            messagebox.showerror("Yamlist", "The input file does not exist.")
            return
        if not output_file:
            messagebox.showerror("Yamlist", "Please specify an output file.")
            return

        if mode == "disasm":
            if self.labels_editor_text is not None:
                self.labels_content = self.labels_editor_text.get("1.0", "end-1c")
                self.labels_dirty = True
                self._refresh_labels_info()
            if not self.labels_content.strip():
                messagebox.showerror("Yamlist", "The labels list is empty.")
                return
            labels_file = self._write_labels(self.labels_content)
            if not labels_file:
                return
            self.labels_dirty = False
            self._refresh_labels_info()
            cmd = [YAMLIST_EXE, "disasm", input_file, "-l", labels_file, "-o", output_file]
        else:
            added = self._harvest_new_labels_from_yml(input_file)
            if added:
                preview = ", ".join(added[:8])
                extra = "" if len(added) <= 8 else f", plus {len(added) - 8} more"
                self.update_status(f"Added {len(added)} new label(s) to Labels.txt: {preview}{extra}", "success")
            cmd = [YAMLIST_EXE, "asm", input_file, "-o", output_file]

        self.open_output_link.pack_forget()
        self._set_busy(True)
        self.update_status(f"Running  {' '.join(os.path.basename(part) if i == 0 else part for i, part in enumerate(cmd))}")

        thread = threading.Thread(target=self._run_process, args=(cmd,), daemon=True)
        thread.start()

    def _run_process(self, cmd):
        try:
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=SCRIPT_DIR,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            stdout, stderr = process.communicate()

            if process.returncode == 0:
                self.update_status("Conversion completed successfully.", "success")
                output_file = self._output_var().get()
                if os.path.exists(output_file):
                    self.update_status(f"Wrote {output_file}", "muted")
                    self.root.after(0, lambda: self.open_output_link.pack(side=tk.RIGHT, padx=(0, 12)))
            else:
                self.update_status(f"Conversion failed with code {process.returncode}.", "error")
                if stderr.strip():
                    self.update_status(stderr.strip(), "error")
                if stdout.strip():
                    self.update_status(stdout.strip(), "warning")
        except Exception as exc:
            self.update_status(f"Exception: {exc}", "error")
        finally:
            self.root.after(0, lambda: self._set_busy(False))


if __name__ == "__main__":
    enable_dpi_awareness()
    root = tk.Tk()
    YamlistGUI(root)
    root.mainloop()
