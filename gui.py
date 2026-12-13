"""
Toplu Video Kesici - Grafik Kullanıcı Arayüzü (gui.py)
Tkinter tabanlı, çift dilli (TR/EN), responsive, taşınabilir toplu video kesim uygulaması.
"""
import os
import io
import sys
import ctypes
import threading
import subprocess
import webbrowser
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from typing import List, Optional, Tuple

from PIL import Image, ImageTk

from version import APP_VERSION, DEVELOPER_NAME, DEVELOPER_URL
from app_paths import get_resource_path
from i18n import t, normalize_lang
from video_engine import UnifiedVideoCutter
from video_preview import probe_video, extract_frame_bytes, VideoPreviewPlayer
from batch_processor import BatchProcessor, scan_videos
from time_utils import parse_time_to_seconds, format_seconds_to_hhmmss, compute_kept_segments
import settings_manager
import updater

OUTPUT_FORMATS = ("original", ".mp4", ".mkv", ".mov", ".avi", ".ts", ".webm")


def _enable_windows_dpi_and_app_id():
    """Enable DPI awareness and set Windows taskbar AppUserModelID."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            f"eroldizdar.TopluVideoKesici.{APP_VERSION}"
        )
    except Exception:
        pass


class VideoCutterApp(tk.Tk):
    def __init__(self, check_updates_on_start: bool = True):
        _enable_windows_dpi_and_app_id()
        super().__init__()

        self.settings = settings_manager.load_settings()
        self.lang = normalize_lang(self.settings.get("language", "TR"))

        # Clamp initial geometry to screen size so it never overflows smaller displays
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        init_w = min(1080, max(760, screen_w - 60))
        init_h = min(780, max(580, screen_h - 80))
        self.geometry(f"{init_w}x{init_h}")
        self.minsize(720, 540)

        self._load_icons()

        self.cutter = UnifiedVideoCutter(
            engine_mode=self.settings.get("engine", "auto"),
            avidemux_path=self.settings.get("avidemux_path") or None,
        )
        self.processor = BatchProcessor(self.cutter)

        self.video_list: List[str] = []
        self.processing_thread: Optional[threading.Thread] = None
        self._current_orientation = tk.HORIZONTAL

        # Single-cut preview state
        self.single_video_path: Optional[str] = None
        self.single_duration: float = 0.0
        self.single_fps: float = 25.0
        self.single_pos: float = 0.0
        self.single_marker_a: float = 0.0
        self.single_marker_b: float = 0.0
        self.single_excludes: List[Tuple[float, float]] = []
        self.single_ex_pending_start: Optional[float] = None
        self._seek_after_id: Optional[str] = None
        self._last_frame_pil: Optional[Image.Image] = None
        self._preview_photo: Optional[ImageTk.PhotoImage] = None
        self._suppress_scale_cb: bool = False
        self._is_closing: bool = False
        self.preview_player = VideoPreviewPlayer(self.cutter.get_ffmpeg_path() or "")

        self._configure_styles()
        self._create_ui()
        self._apply_language()
        self._check_engine_status()
        self._update_cut_preview()

        self.bind("<Configure>", self._on_window_resize)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._bind_single_shortcuts()

        if check_updates_on_start:
            self.after(1500, self._check_updates_background)

    def _load_icons(self):
        self.logo_small_img = None
        self.logo_large_img = None
        ico_path = get_resource_path(os.path.join("assets", "icon.ico"))
        if os.path.isfile(ico_path):
            try:
                self.iconbitmap(default=ico_path)
            except Exception:
                pass
        small_path = get_resource_path(os.path.join("assets", "logo_small.png"))
        if os.path.isfile(small_path):
            try:
                self.logo_small_img = tk.PhotoImage(file=small_path)
            except Exception:
                pass
        large_path = get_resource_path(os.path.join("assets", "logo.png"))
        if os.path.isfile(large_path):
            try:
                self.logo_large_img = tk.PhotoImage(file=large_path)
            except Exception:
                pass

    def _configure_styles(self):
        self.style = ttk.Style(self)
        available_themes = self.style.theme_names()
        if "vista" in available_themes:
            self.style.theme_use("vista")
        elif "clam" in available_themes:
            self.style.theme_use("clam")

        self.configure(bg="#f4f6f9")
        self.style.configure("TFrame", background="#f4f6f9")
        self.style.configure("TLabelframe", background="#f4f6f9")
        self.style.configure(
            "TLabelframe.Label",
            background="#f4f6f9",
            font=("Segoe UI", 10, "bold"),
            foreground="#2c3e50",
        )
        self.style.configure("TLabel", background="#f4f6f9", font=("Segoe UI", 9))
        self.style.configure(
            "Header.TLabel",
            background="#1a252f",
            foreground="#ffffff",
            font=("Segoe UI", 13, "bold"),
        )
        self.style.configure(
            "SubHeader.TLabel",
            background="#1a252f",
            foreground="#bdc3c7",
            font=("Segoe UI", 9),
        )

    def _create_ui(self):
        # 1. Compact 2-Row Dark Header (Top: Brand + TR/EN/Updates/About, Bottom: Engine strip)
        header_frame = tk.Frame(self, bg="#1a252f", padx=12, pady=6)
        header_frame.pack(fill=tk.X, side=tk.TOP)

        header_top = tk.Frame(header_frame, bg="#1a252f")
        header_top.pack(fill=tk.X)

        header_left = tk.Frame(header_top, bg="#1a252f")
        header_left.pack(side=tk.LEFT, fill=tk.X, expand=True)

        if self.logo_small_img is not None:
            logo_lbl = tk.Label(header_left, image=self.logo_small_img, bg="#1a252f")
            logo_lbl.pack(side=tk.LEFT, padx=(0, 8))

        title_box = tk.Frame(header_left, bg="#1a252f")
        title_box.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.lbl_header_title = ttk.Label(title_box, text="", style="Header.TLabel")
        self.lbl_header_title.pack(anchor="w")

        self.lbl_header_subtitle = ttk.Label(title_box, text="", style="SubHeader.TLabel")
        self.lbl_header_subtitle.pack(anchor="w")

        # Right Top Controls: TR / EN Switcher + Updates + About (always visible!)
        header_right = tk.Frame(header_top, bg="#1a252f")
        header_right.pack(side=tk.RIGHT, anchor="center")

        lang_box = tk.Frame(header_right, bg="#2c3e50", padx=2, pady=2)
        lang_box.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_lang_tr = tk.Button(
            lang_box,
            text="TR",
            font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT,
            padx=7,
            pady=2,
            cursor="hand2",
            command=lambda: self._switch_language("TR"),
        )
        self.btn_lang_tr.pack(side=tk.LEFT)

        self.btn_lang_en = tk.Button(
            lang_box,
            text="EN",
            font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT,
            padx=7,
            pady=2,
            cursor="hand2",
            command=lambda: self._switch_language("EN"),
        )
        self.btn_lang_en.pack(side=tk.LEFT)

        self.btn_updates = tk.Button(
            header_right,
            text="",
            bg="#334155",
            fg="#ffffff",
            activebackground="#475569",
            activeforeground="#ffffff",
            font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT,
            padx=8,
            pady=3,
            cursor="hand2",
            command=self._check_updates_manual,
        )
        self.btn_updates.pack(side=tk.LEFT, padx=(0, 4))

        self.btn_about = tk.Button(
            header_right,
            text="",
            bg="#334155",
            fg="#ffffff",
            activebackground="#475569",
            activeforeground="#ffffff",
            font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT,
            padx=8,
            pady=3,
            cursor="hand2",
            command=self._show_about_dialog,
        )
        self.btn_about.pack(side=tk.LEFT)

        # Slim Engine Sub-row inside Header
        header_engine = tk.Frame(header_frame, bg="#1a252f")
        header_engine.pack(fill=tk.X, pady=(4, 0))

        self.lbl_engine_title = tk.Label(header_engine, text="", bg="#1a252f", fg="#cbd5e1", font=("Segoe UI", 8, "bold"))
        self.lbl_engine_title.pack(side=tk.LEFT, padx=(0, 6))

        self.var_engine = tk.StringVar(value=self.settings.get("engine", "auto"))
        self.cmb_engine = ttk.Combobox(header_engine, state="readonly", width=26, values=[])
        self.cmb_engine.pack(side=tk.LEFT, padx=(0, 8))
        self.cmb_engine.bind("<<ComboboxSelected>>", self._on_engine_changed)

        self.adm_status_lbl = tk.Label(header_engine, text="", bg="#1a252f", fg="#34d399", font=("Segoe UI", 8, "bold"))
        self.adm_status_lbl.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_browse_adm = tk.Button(
            header_engine,
            text="",
            bg="#334155",
            fg="#e2e8f0",
            activebackground="#475569",
            activeforeground="#ffffff",
            font=("Segoe UI", 8),
            relief=tk.FLAT,
            padx=8,
            pady=2,
            cursor="hand2",
            command=self._browse_avidemux,
        )
        self.btn_browse_adm.pack(side=tk.RIGHT)

        # 2. Footer Bar (pack before main_content so it stays pinned at bottom)
        footer_frame = tk.Frame(self, bg="#e2e8f0", padx=12, pady=5)
        footer_frame.pack(fill=tk.X, side=tk.BOTTOM)

        self.lbl_footer_left = tk.Label(
            footer_frame,
            text="",
            bg="#e2e8f0",
            fg="#475569",
            font=("Segoe UI", 8),
        )
        self.lbl_footer_left.pack(side=tk.LEFT)

        footer_right = tk.Frame(footer_frame, bg="#e2e8f0")
        footer_right.pack(side=tk.RIGHT)

        self.lbl_footer_dev = tk.Label(
            footer_right,
            text="",
            bg="#e2e8f0",
            fg="#475569",
            font=("Segoe UI", 8),
        )
        self.lbl_footer_dev.pack(side=tk.LEFT)

        self.lbl_footer_link = tk.Label(
            footer_right,
            text=f"{DEVELOPER_NAME} ({DEVELOPER_URL})",
            bg="#e2e8f0",
            fg="#0369a1",
            font=("Segoe UI", 8, "underline"),
            cursor="hand2",
        )
        self.lbl_footer_link.pack(side=tk.LEFT, padx=(4, 0))
        self.lbl_footer_link.bind("<Button-1>", lambda e: webbrowser.open(DEVELOPER_URL))

        # 3. Main Content
        main_content = ttk.Frame(self, padding=(8, 6, 8, 6))
        main_content.pack(fill=tk.BOTH, expand=True)

        # Mode Switcher Bar: Prominent Colored Tab Buttons
        tab_bar = ttk.Frame(main_content)
        tab_bar.pack(fill=tk.X, pady=(0, 6))

        self.btn_tab_single = tk.Button(
            tab_bar,
            text="",
            font=("Segoe UI", 10, "bold"),
            padx=18,
            pady=6,
            cursor="hand2",
            command=lambda: self._select_tab("single"),
        )
        self.btn_tab_single.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_tab_batch = tk.Button(
            tab_bar,
            text="",
            font=("Segoe UI", 10, "bold"),
            padx=18,
            pady=6,
            cursor="hand2",
            command=lambda: self._select_tab("batch"),
        )
        self.btn_tab_batch.pack(side=tk.LEFT)

        self.tab_container = ttk.Frame(main_content)
        self.tab_container.pack(fill=tk.BOTH, expand=True)

        self._active_tab = "single"
        self.tab_single = ttk.Frame(self.tab_container, padding=2)
        self.tab_batch = ttk.Frame(self.tab_container, padding=2)

        self._create_single_tab()

        # Responsive Layout Container (Batch Tab)
        self.layout_frame = ttk.Frame(self.tab_batch)
        self.layout_frame.pack(fill=tk.BOTH, expand=True)

        # LEFT PANEL: File List
        self.left_panel = ttk.Frame(self.layout_frame, padding=4)

        btn_toolbar = ttk.Frame(self.left_panel)
        btn_toolbar.pack(fill=tk.X, pady=(0, 6))

        self.btn_add_folder = ttk.Button(btn_toolbar, text="", command=self._add_folder)
        self.btn_add_folder.pack(side=tk.LEFT, padx=(0, 4))

        self.btn_add_files = ttk.Button(btn_toolbar, text="", command=self._add_files)
        self.btn_add_files.pack(side=tk.LEFT, padx=4)

        self.btn_remove_sel = ttk.Button(btn_toolbar, text="", command=self._remove_selected)
        self.btn_remove_sel.pack(side=tk.LEFT, padx=4)

        self.btn_clear = ttk.Button(btn_toolbar, text="", command=self._clear_list)
        self.btn_clear.pack(side=tk.LEFT, padx=4)

        self.var_recursive = tk.BooleanVar(value=self.settings.get("recursive", False))
        self.chk_rec = ttk.Checkbutton(btn_toolbar, text="", variable=self.var_recursive)
        self.chk_rec.pack(side=tk.RIGHT, padx=4)

        tree_container = ttk.Frame(self.left_panel)
        tree_container.pack(fill=tk.BOTH, expand=True)

        columns = ("name", "size", "status", "path")
        self.tree = ttk.Treeview(tree_container, columns=columns, show="headings", selectmode="extended")
        self.tree.column("name", width=200, minwidth=120, anchor="w")
        self.tree.column("size", width=75, minwidth=60, anchor="e")
        self.tree.column("status", width=110, minwidth=80, anchor="center")
        self.tree.column("path", width=160, minwidth=100, anchor="w")

        tree_scroll_y = ttk.Scrollbar(tree_container, orient=tk.VERTICAL, command=self.tree.yview)
        tree_scroll_x = ttk.Scrollbar(tree_container, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=tree_scroll_y.set, xscrollcommand=tree_scroll_x.set)

        tree_scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        tree_scroll_x.pack(side=tk.BOTTOM, fill=tk.X)
        self.tree.pack(fill=tk.BOTH, expand=True)

        self.lbl_file_count = ttk.Label(self.left_panel, text="", font=("Segoe UI", 9, "bold"))
        self.lbl_file_count.pack(anchor="w", pady=(4, 0))

        # RIGHT PANEL: Scrollable Controls
        self.right_outer = ttk.Frame(self.layout_frame, padding=2)

        self._apply_responsive_layout(self._current_orientation)

        self.right_canvas = tk.Canvas(self.right_outer, bg="#f4f6f9", highlightthickness=0)
        right_scroll = ttk.Scrollbar(self.right_outer, orient=tk.VERTICAL, command=self.right_canvas.yview)
        self.right_panel = ttk.Frame(self.right_canvas, padding=4)

        self._right_window_id = self.right_canvas.create_window((0, 0), window=self.right_panel, anchor="nw")
        self.right_canvas.configure(yscrollcommand=right_scroll.set)

        right_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.right_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.right_panel.bind(
            "<Configure>",
            lambda e: self.right_canvas.configure(scrollregion=self.right_canvas.bbox("all")),
        )
        self.right_canvas.bind(
            "<Configure>",
            lambda e: self.right_canvas.itemconfigure(self._right_window_id, width=e.width),
        )

        # Cut Options Group
        self.group_cut = ttk.LabelFrame(self.right_panel, text="", padding=8)
        self.group_cut.pack(fill=tk.X, pady=(0, 8))

        self.var_cut_mode = tk.StringVar(value=self.settings.get("cut_mode", "first_n"))

        self.rb1 = ttk.Radiobutton(
            self.group_cut,
            text="",
            value="first_n",
            variable=self.var_cut_mode,
            command=self._on_cut_mode_changed,
        )
        self.rb1.pack(anchor="w", pady=(0, 2))

        f_first_n = ttk.Frame(self.group_cut)
        f_first_n.pack(fill=tk.X, padx=18, pady=(0, 6))
        self.lbl_first = ttk.Label(f_first_n, text="")
        self.lbl_first.pack(side=tk.LEFT)
        self.ent_first_n = ttk.Entry(f_first_n, width=8)
        self.ent_first_n.insert(0, str(self.settings.get("first_n_seconds", 4.0)))
        self.ent_first_n.pack(side=tk.LEFT, padx=6)
        self.ent_first_n.bind("<KeyRelease>", lambda e: self._update_cut_preview())
        self.lbl_first_unit = ttk.Label(f_first_n, text="")
        self.lbl_first_unit.pack(side=tk.LEFT)

        self.rb2 = ttk.Radiobutton(
            self.group_cut,
            text="",
            value="range",
            variable=self.var_cut_mode,
            command=self._on_cut_mode_changed,
        )
        self.rb2.pack(anchor="w", pady=(2, 2))

        f_range = ttk.Frame(self.group_cut)
        f_range.pack(fill=tk.X, padx=18, pady=(0, 6))

        self.lbl_start = ttk.Label(f_range, text="")
        self.lbl_start.pack(side=tk.LEFT)
        self.ent_range_start = ttk.Entry(f_range, width=9)
        self.ent_range_start.insert(0, self.settings.get("range_start", "00:00:00"))
        self.ent_range_start.pack(side=tk.LEFT, padx=4)
        self.ent_range_start.bind("<KeyRelease>", lambda e: self._update_cut_preview())

        self.lbl_end = ttk.Label(f_range, text="")
        self.lbl_end.pack(side=tk.LEFT, padx=(6, 0))
        self.ent_range_end = ttk.Entry(f_range, width=9)
        self.ent_range_end.insert(0, self.settings.get("range_end", "00:00:04"))
        self.ent_range_end.pack(side=tk.LEFT, padx=4)
        self.ent_range_end.bind("<KeyRelease>", lambda e: self._update_cut_preview())

        self.rb3 = ttk.Radiobutton(
            self.group_cut,
            text="",
            value="skip_first_n",
            variable=self.var_cut_mode,
            command=self._on_cut_mode_changed,
        )
        self.rb3.pack(anchor="w", pady=(2, 2))

        self.lbl_cut_preview = tk.Label(
            self.group_cut,
            text="",
            bg="#e8f4f8",
            fg="#0b5394",
            font=("Segoe UI", 9, "bold"),
            padx=8,
            pady=6,
            relief=tk.RIDGE,
            wraplength=320,
            justify=tk.LEFT,
        )
        self.lbl_cut_preview.pack(fill=tk.X, pady=(6, 0))

        # Output Folder Group
        self.group_output = ttk.LabelFrame(self.right_panel, text="", padding=8)
        self.group_output.pack(fill=tk.X, pady=(0, 8))

        self.var_output_subfolder = tk.BooleanVar(value=self.settings.get("use_subfolder", True))
        self.rb_out1 = ttk.Radiobutton(
            self.group_output,
            text="",
            variable=self.var_output_subfolder,
            value=True,
            command=self._on_output_mode_changed,
        )
        self.rb_out1.pack(anchor="w", pady=(0, 4))

        self.rb_out2 = ttk.Radiobutton(
            self.group_output,
            text="",
            variable=self.var_output_subfolder,
            value=False,
            command=self._on_output_mode_changed,
        )
        self.rb_out2.pack(anchor="w", pady=(2, 2))

        f_custom_out = ttk.Frame(self.group_output)
        f_custom_out.pack(fill=tk.X, padx=18, pady=(0, 6))

        self.ent_custom_out = ttk.Entry(f_custom_out)
        self.ent_custom_out.insert(0, self.settings.get("output_dir", ""))
        self.ent_custom_out.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

        self.btn_browse_out = ttk.Button(f_custom_out, text="", command=self._browse_custom_output)
        self.btn_browse_out.pack(side=tk.RIGHT)

        f_suffix = ttk.Frame(self.group_output)
        f_suffix.pack(fill=tk.X, pady=(4, 0))
        self.lbl_suffix = ttk.Label(f_suffix, text="")
        self.lbl_suffix.pack(side=tk.LEFT)
        self.ent_suffix = ttk.Entry(f_suffix, width=12)
        self.ent_suffix.insert(0, self.settings.get("suffix", "_kesilmis"))
        self.ent_suffix.pack(side=tk.LEFT, padx=6)
        self.lbl_suffix_example = ttk.Label(f_suffix, text="")
        self.lbl_suffix_example.pack(side=tk.LEFT)

        f_batch_fmt = ttk.Frame(self.group_output)
        f_batch_fmt.pack(fill=tk.X, pady=(6, 0))
        self.lbl_batch_fmt = ttk.Label(f_batch_fmt, text="")
        self.lbl_batch_fmt.pack(side=tk.LEFT)
        self.cmb_batch_fmt = ttk.Combobox(f_batch_fmt, state="readonly", width=22, values=[])
        self.cmb_batch_fmt.pack(side=tk.LEFT, padx=6)
        self._batch_fmt_code = self.settings.get("output_format", "original")
        if self._batch_fmt_code not in OUTPUT_FORMATS:
            self._batch_fmt_code = "original"
        self.cmb_batch_fmt.bind("<<ComboboxSelected>>", self._on_batch_fmt_changed)

        self._on_output_mode_changed()

        # Process & Progress Group
        self.group_action = ttk.LabelFrame(self.right_panel, text="", padding=8)
        self.group_action.pack(fill=tk.BOTH, expand=True)

        self.progress_bar = ttk.Progressbar(self.group_action, orient=tk.HORIZONTAL, mode="determinate")
        self.progress_bar.pack(fill=tk.X, pady=(0, 6))

        self.lbl_progress_status = ttk.Label(self.group_action, text="", font=("Segoe UI", 9))
        self.lbl_progress_status.pack(anchor="w", pady=(0, 8))

        f_action_btns = ttk.Frame(self.group_action)
        f_action_btns.pack(fill=tk.X, pady=(0, 8))

        self.btn_start = tk.Button(
            f_action_btns,
            text="",
            bg="#27ae60",
            fg="#ffffff",
            activebackground="#219150",
            activeforeground="#ffffff",
            font=("Segoe UI", 10, "bold"),
            relief=tk.RAISED,
            padx=12,
            pady=7,
            cursor="hand2",
            command=self._start_batch_cut,
        )
        self.btn_start.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

        self.btn_stop = tk.Button(
            f_action_btns,
            text="",
            bg="#c0392b",
            fg="#ffffff",
            activebackground="#962d22",
            activeforeground="#ffffff",
            font=("Segoe UI", 10, "bold"),
            relief=tk.RAISED,
            padx=10,
            pady=7,
            state=tk.DISABLED,
            command=self._stop_batch_cut,
        )
        self.btn_stop.pack(side=tk.RIGHT, padx=(4, 0))

        self.btn_open_folder = ttk.Button(self.group_action, text="", command=self._open_output_folder)
        self.btn_open_folder.pack(fill=tk.X, pady=(0, 6))

        self.lbl_log = ttk.Label(self.group_action, text="")
        self.lbl_log.pack(anchor="w")
        self.txt_log = tk.Text(self.group_action, height=6, font=("Consolas", 8), bg="#ffffff", relief=tk.SOLID, bd=1)
        self.txt_log.pack(fill=tk.BOTH, expand=True)

    def _create_single_tab(self):
        # 2-Column Studio Container: Left Cinema Stage + Right Inspector Sidebar
        self.single_layout = ttk.Frame(self.tab_single)
        self.single_layout.pack(fill=tk.BOTH, expand=True)

        # LEFT: Cinema Preview Stage
        self.single_stage = tk.Frame(self.single_layout, bg="#0b1120")

        # Pack bottom stage controls BEFORE preview_canvas so timeline & transport never clip
        self.lbl_single_shortcuts = ttk.Label(
            self.single_stage,
            text="",
            font=("Segoe UI", 8),
            foreground="#64748b",
        )
        self.lbl_single_shortcuts.pack(side=tk.BOTTOM, fill=tk.X, padx=2, pady=(2, 0))

        # Dark Transport Bar (pack timecode RIGHT first so it never clips!)
        transport = tk.Frame(self.single_stage, bg="#1e293b", padx=6, pady=5)
        transport.pack(side=tk.BOTTOM, fill=tk.X)

        self.lbl_single_time = tk.Label(
            transport,
            text="00:00 / 00:00",
            bg="#1e293b",
            fg="#f8fafc",
            font=("Consolas", 9, "bold"),
        )
        self.lbl_single_time.pack(side=tk.RIGHT, padx=(6, 0))

        self.btn_jump_a = tk.Button(
            transport, text="⏮ A", bg="#334155", fg="#f8fafc", activebackground="#475569",
            activeforeground="#ffffff", font=("Segoe UI", 8, "bold"), relief=tk.FLAT, padx=5, pady=3,
            cursor="hand2", command=self._single_jump_a,
        )
        self.btn_jump_a.pack(side=tk.LEFT, padx=(0, 2))

        for delta, label in ((-5.0, "-5s"), (-1.0, "-1s"), (-0.1, "-0.1s")):
            tk.Button(
                transport, text=label, bg="#334155", fg="#e2e8f0", activebackground="#475569",
                activeforeground="#ffffff", font=("Segoe UI", 8), relief=tk.FLAT, padx=4, pady=3,
                cursor="hand2", command=lambda d=delta: self._single_step(d),
            ).pack(side=tk.LEFT, padx=1)

        self.btn_single_play = tk.Button(
            transport,
            text="",
            bg="#0284c7",
            fg="#ffffff",
            activebackground="#0369a1",
            activeforeground="#ffffff",
            font=("Segoe UI", 8, "bold"),
            relief=tk.FLAT,
            padx=9,
            pady=3,
            cursor="hand2",
            command=self._single_toggle_play,
        )
        self.btn_single_play.pack(side=tk.LEFT, padx=4)

        for delta, label in ((0.1, "+0.1s"), (1.0, "+1s"), (5.0, "+5s")):
            tk.Button(
                transport, text=label, bg="#334155", fg="#e2e8f0", activebackground="#475569",
                activeforeground="#ffffff", font=("Segoe UI", 8), relief=tk.FLAT, padx=4, pady=3,
                cursor="hand2", command=lambda d=delta: self._single_step(d),
            ).pack(side=tk.LEFT, padx=1)

        self.btn_jump_b = tk.Button(
            transport, text="B ⏭", bg="#334155", fg="#f8fafc", activebackground="#475569",
            activeforeground="#ffffff", font=("Segoe UI", 8, "bold"), relief=tk.FLAT, padx=5, pady=3,
            cursor="hand2", command=self._single_jump_b,
        )
        self.btn_jump_b.pack(side=tk.LEFT, padx=(2, 0))

        # Unified Interactive Timeline (replaces both old bar and redundant ttk.Scale)
        self.ab_canvas = tk.Canvas(
            self.single_stage,
            bg="#0f172a",
            height=38,
            highlightthickness=0,
            cursor="hand2",
        )
        self.ab_canvas.pack(side=tk.BOTTOM, fill=tk.X)
        self.ab_canvas.bind("<Configure>", lambda e: self._draw_ab_bar())
        self.ab_canvas.bind("<Button-1>", self._on_ab_canvas_seek)
        self.ab_canvas.bind("<B1-Motion>", self._on_ab_canvas_seek)

        # Large Cinema Preview Canvas
        self.preview_canvas = tk.Canvas(self.single_stage, bg="#0b1120", height=220, highlightthickness=0)
        self.preview_canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.preview_canvas.bind("<Configure>", lambda e: self._render_preview_image())

        # RIGHT: Inspector Sidebar
        self.single_sidebar = ttk.Frame(self.single_layout, padding=(8, 0, 0, 0))

        # Card 1: Video File
        self.card_file = ttk.LabelFrame(self.single_sidebar, text="", padding=5)
        self.card_file.pack(fill=tk.X, pady=(0, 4))

        self.btn_single_open = ttk.Button(self.card_file, text="", command=self._single_select_video)
        self.btn_single_open.pack(fill=tk.X, pady=(0, 3))

        self.lbl_single_meta = ttk.Label(self.card_file, text="", font=("Segoe UI", 8, "bold"), wraplength=290)
        self.lbl_single_meta.pack(anchor="w")

        # Card 2: Trim Boundaries (A - B)
        self.card_bounds = ttk.LabelFrame(self.single_sidebar, text="", padding=5)
        self.card_bounds.pack(fill=tk.X, pady=(0, 4))

        row_a = ttk.Frame(self.card_bounds)
        row_a.pack(fill=tk.X, pady=(0, 4))
        self.btn_set_a = ttk.Button(row_a, text="", width=14, command=self._single_set_a)
        self.btn_set_a.pack(side=tk.LEFT, padx=(0, 6))
        self.ent_marker_a = ttk.Entry(row_a, width=13)
        self.ent_marker_a.insert(0, "00:00:00.000")
        self.ent_marker_a.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.ent_marker_a.bind("<Return>", lambda e: self._single_apply_marker_entries())
        self.ent_marker_a.bind("<FocusOut>", lambda e: self._single_apply_marker_entries())

        row_b = ttk.Frame(self.card_bounds)
        row_b.pack(fill=tk.X, pady=(0, 4))
        self.btn_set_b = ttk.Button(row_b, text="", width=14, command=self._single_set_b)
        self.btn_set_b.pack(side=tk.LEFT, padx=(0, 6))
        self.ent_marker_b = ttk.Entry(row_b, width=13)
        self.ent_marker_b.insert(0, "00:00:00.000")
        self.ent_marker_b.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.ent_marker_b.bind("<Return>", lambda e: self._single_apply_marker_entries())
        self.ent_marker_b.bind("<FocusOut>", lambda e: self._single_apply_marker_entries())

        row_legend = ttk.Frame(self.card_bounds)
        row_legend.pack(fill=tk.X, pady=(2, 0))
        tk.Frame(row_legend, bg="#10b981", width=10, height=10).pack(side=tk.LEFT, padx=(0, 4))
        self.lbl_legend_keep = ttk.Label(row_legend, text="", font=("Segoe UI", 8))
        self.lbl_legend_keep.pack(side=tk.LEFT, padx=(0, 8))
        tk.Frame(row_legend, bg="#ef4444", width=10, height=10).pack(side=tk.LEFT, padx=(0, 4))
        self.lbl_legend_cut = ttk.Label(row_legend, text="", font=("Segoe UI", 8))
        self.lbl_legend_cut.pack(side=tk.LEFT)
        self.btn_reset_ab = ttk.Button(row_legend, text="", width=8, command=self._single_reset_ab)
        self.btn_reset_ab.pack(side=tk.RIGHT)

        # Card 4: Export & Save (Pack BEFORE group_excludes so it stays pinned at bottom)
        self.card_export = ttk.LabelFrame(self.single_sidebar, text="", padding=5)
        self.card_export.pack(side=tk.BOTTOM, fill=tk.X)

        fmt_row = ttk.Frame(self.card_export)
        fmt_row.pack(fill=tk.X, pady=(0, 4))
        self.lbl_single_fmt = ttk.Label(fmt_row, text="")
        self.lbl_single_fmt.pack(side=tk.LEFT, padx=(0, 6))
        self.cmb_single_fmt = ttk.Combobox(fmt_row, state="readonly", width=18, values=[])
        self.cmb_single_fmt.pack(side=tk.RIGHT, fill=tk.X, expand=True)
        self._single_fmt_code = self.settings.get("output_format", "original")
        if self._single_fmt_code not in OUTPUT_FORMATS:
            self._single_fmt_code = "original"
        self.cmb_single_fmt.bind("<<ComboboxSelected>>", self._on_single_fmt_changed)

        self.var_single_auto_sub = tk.BooleanVar(value=True)
        self.chk_single_auto_sub = ttk.Checkbutton(self.card_export, text="", variable=self.var_single_auto_sub)
        self.chk_single_auto_sub.pack(anchor="w", pady=(0, 6))

        self.btn_single_cut = tk.Button(
            self.card_export,
            text="",
            bg="#10b981",
            fg="#ffffff",
            activebackground="#059669",
            activeforeground="#ffffff",
            font=("Segoe UI", 9, "bold"),
            relief=tk.RAISED,
            padx=10,
            pady=6,
            cursor="hand2",
            command=self._single_cut_and_save,
        )
        self.btn_single_cut.pack(fill=tk.X, pady=(0, 3))

        bottom_links = ttk.Frame(self.card_export)
        bottom_links.pack(fill=tk.X)
        self.btn_single_open_out = ttk.Button(bottom_links, text="", command=self._single_open_output_folder)
        self.btn_single_open_out.pack(fill=tk.X)

        self.lbl_single_status = ttk.Label(self.card_export, text="", font=("Segoe UI", 8), wraplength=280)
        self.lbl_single_status.pack(anchor="w", pady=(4, 0))

        # Card 3: Cut Out Middle Sections
        self.group_excludes = ttk.LabelFrame(self.single_sidebar, text="", padding=5)
        self.group_excludes.pack(fill=tk.BOTH, expand=True, pady=(0, 4))

        ex_btn_row = ttk.Frame(self.group_excludes)
        ex_btn_row.pack(fill=tk.X, pady=(0, 4))
        self.btn_ex_toggle = tk.Button(
            ex_btn_row,
            text="",
            bg="#fff1f2",
            fg="#be123c",
            activebackground="#ffe4e6",
            activeforeground="#9f1239",
            font=("Segoe UI", 9, "bold"),
            relief=tk.GROOVE,
            padx=8,
            pady=4,
            cursor="hand2",
            command=self._single_toggle_exclude,
        )
        self.btn_ex_toggle.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.btn_ex_cancel = ttk.Button(ex_btn_row, text="", width=7, command=self._single_cancel_exclude)

        self.lbl_single_sel_dur = tk.Label(
            self.group_excludes,
            text="",
            bg="#ecfdf5",
            fg="#065f46",
            font=("Segoe UI", 8, "bold"),
            padx=6,
            pady=4,
            justify=tk.LEFT,
            anchor="w",
            wraplength=290,
            relief=tk.SOLID,
            bd=1,
        )
        self.lbl_single_sel_dur.pack(side=tk.TOP, fill=tk.X, pady=(0, 4))

        ex_actions = ttk.Frame(self.group_excludes)
        ex_actions.pack(side=tk.BOTTOM, fill=tk.X)
        self.btn_ex_del = ttk.Button(ex_actions, text="", command=self._single_remove_exclude)
        self.btn_ex_del.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self.btn_ex_clear = ttk.Button(ex_actions, text="", command=self._single_clear_excludes)
        self.btn_ex_clear.pack(side=tk.LEFT, fill=tk.X, expand=True)

        ex_list_box = ttk.Frame(self.group_excludes)
        ex_list_box.pack(side=tk.BOTTOM, fill=tk.BOTH, expand=True, pady=(0, 4))
        self.lst_excludes = tk.Listbox(ex_list_box, height=2, font=("Consolas", 8), selectmode=tk.SINGLE)
        self.lst_excludes.bind("<Double-Button-1>", self._on_exclude_double_click)
        ex_scroll = ttk.Scrollbar(ex_list_box, orient=tk.VERTICAL, command=self.lst_excludes.yview)
        self.lst_excludes.configure(yscrollcommand=ex_scroll.set)
        ex_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.lst_excludes.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    def _apply_responsive_layout(self, orient: str):
        self.left_panel.grid_forget()
        self.right_outer.grid_forget()
        self.single_stage.grid_forget()
        self.single_sidebar.grid_forget()
        if orient == tk.VERTICAL:
            self.layout_frame.columnconfigure(0, weight=1)
            self.layout_frame.columnconfigure(1, weight=0)
            self.layout_frame.rowconfigure(0, weight=1)
            self.layout_frame.rowconfigure(1, weight=1)
            self.left_panel.grid(row=0, column=0, sticky="nsew")
            self.right_outer.grid(row=1, column=0, sticky="nsew")

            self.single_layout.columnconfigure(0, weight=1)
            self.single_layout.columnconfigure(1, weight=0, minsize=0)
            self.single_layout.rowconfigure(0, weight=3)
            self.single_layout.rowconfigure(1, weight=2)
            self.single_stage.grid(row=0, column=0, sticky="nsew")
            self.single_sidebar.configure(padding=(0, 6, 0, 0))
            self.single_sidebar.grid(row=1, column=0, sticky="nsew")
        else:
            self.layout_frame.columnconfigure(0, weight=3)
            self.layout_frame.columnconfigure(1, weight=2)
            self.layout_frame.rowconfigure(0, weight=1)
            self.layout_frame.rowconfigure(1, weight=0)
            self.left_panel.grid(row=0, column=0, sticky="nsew")
            self.right_outer.grid(row=0, column=1, sticky="nsew")

            self.single_layout.columnconfigure(0, weight=7)
            self.single_layout.columnconfigure(1, weight=0, minsize=315)
            self.single_layout.rowconfigure(0, weight=1)
            self.single_layout.rowconfigure(1, weight=0)
            self.single_stage.grid(row=0, column=0, sticky="nsew")
            self.single_sidebar.configure(padding=(8, 0, 0, 0))
            self.single_sidebar.grid(row=0, column=1, sticky="nsew")

    def _on_window_resize(self, event):
        if event.widget is not self:
            return
        new_orient = tk.VERTICAL if event.width < 820 else tk.HORIZONTAL
        if new_orient != self._current_orientation:
            self._current_orientation = new_orient
            self._apply_responsive_layout(new_orient)

    def _switch_language(self, lang: str):
        self.lang = normalize_lang(lang)
        self.settings["language"] = self.lang
        settings_manager.save_settings(self.settings)
        self._apply_language()

    def _tr(self, key: str, **kwargs) -> str:
        return t(self.lang, key, **kwargs)

    def _apply_language(self):
        self.title(self._tr("window_title", version=APP_VERSION))
        self.lbl_header_title.configure(text=self._tr("header_title"))
        self.lbl_header_subtitle.configure(text=self._tr("header_subtitle"))
        self.btn_updates.configure(text=self._tr("btn_updates"))
        self.btn_about.configure(text=self._tr("btn_about"))

        if self.lang == "TR":
            self.btn_lang_tr.configure(bg="#10b981", fg="#ffffff")
            self.btn_lang_en.configure(bg="#2c3e50", fg="#cbd5e1")
        else:
            self.btn_lang_en.configure(bg="#10b981", fg="#ffffff")
            self.btn_lang_tr.configure(bg="#2c3e50", fg="#cbd5e1")

        self.lbl_engine_title.configure(text=self._tr("engine_label"))
        engine_choices = [
            self._tr("engine_auto"),
            self._tr("engine_ffmpeg"),
            self._tr("engine_avidemux"),
        ]
        self.cmb_engine.configure(values=engine_choices)
        mode_map = {"auto": 0, "ffmpeg": 1, "avidemux": 2}
        self.cmb_engine.current(mode_map.get(self.cutter.engine_mode, 0))
        self.btn_browse_adm.configure(text=self._tr("btn_browse_avidemux"))

        self.btn_add_folder.configure(text=self._tr("btn_add_folder"))
        self.btn_add_files.configure(text=self._tr("btn_add_files"))
        self.btn_remove_sel.configure(text=self._tr("btn_remove_sel"))
        self.btn_clear.configure(text=self._tr("btn_clear"))
        self.chk_rec.configure(text=self._tr("chk_recursive"))

        self.tree.heading("name", text=self._tr("col_name"))
        self.tree.heading("size", text=self._tr("col_size"))
        self.tree.heading("status", text=self._tr("col_status"))
        self.tree.heading("path", text=self._tr("col_path"))
        self._update_count_label()

        self.group_cut.configure(text=self._tr("group_cut"))
        self.rb1.configure(text=self._tr("rb_first_n"))
        self.lbl_first.configure(text=self._tr("lbl_first"))
        self.lbl_first_unit.configure(text=self._tr("lbl_first_unit"))
        self.rb2.configure(text=self._tr("rb_range"))
        self.lbl_start.configure(text=self._tr("lbl_start"))
        self.lbl_end.configure(text=self._tr("lbl_end"))
        self.rb3.configure(text=self._tr("rb_skip_first_n"))

        self.group_output.configure(text=self._tr("group_output"))
        self.rb_out1.configure(text=self._tr("rb_out_subfolder"))
        self.rb_out2.configure(text=self._tr("rb_out_custom"))
        self.btn_browse_out.configure(text=self._tr("btn_browse"))
        self.lbl_suffix.configure(text=self._tr("lbl_suffix"))
        self.lbl_suffix_example.configure(text=self._tr("lbl_suffix_example"))
        self.lbl_batch_fmt.configure(text=self._tr("lbl_output_format"))
        fmt_choices = [self._tr("fmt_original"), "MP4 (.mp4)", "MKV (.mkv)", "MOV (.mov)", "AVI (.avi)", "TS (.ts)", "WebM (.webm)"]
        self.cmb_batch_fmt.configure(values=fmt_choices)
        self.cmb_batch_fmt.current(OUTPUT_FORMATS.index(self._batch_fmt_code))

        self.group_action.configure(text=self._tr("group_action"))
        if not self.processor.is_running:
            self.lbl_progress_status.configure(text=self._tr("progress_idle"))
        self.btn_start.configure(text=self._tr("btn_start"))
        self.btn_stop.configure(text=self._tr("btn_stop"))
        self.btn_open_folder.configure(text=self._tr("btn_open_folder"))
        self.lbl_log.configure(text=self._tr("lbl_log"))

        self.lbl_footer_left.configure(text=f"v{APP_VERSION}  •  {self._tr('footer_license')}")
        self.lbl_footer_dev.configure(text=self._tr("footer_dev_label"))

        # Mode Switcher Tab Buttons & Single Cut tab labels
        self.btn_tab_single.configure(text=self._tr("tab_single"))
        self.btn_tab_batch.configure(text=self._tr("tab_batch"))
        self._select_tab(self._active_tab)
        self.btn_single_open.configure(text=self._tr("single_btn_open"))
        self.btn_single_open_out.configure(text=self._tr("btn_open_folder"))
        if not self.single_video_path:
            self.lbl_single_meta.configure(text=self._tr("single_meta_none"))
            self._render_preview_image()
        self.btn_single_play.configure(
            text=self._tr("single_btn_pause") if self.preview_player.is_playing else self._tr("single_btn_play")
        )
        self.btn_set_a.configure(text=self._tr("single_btn_set_a"))
        self.btn_set_b.configure(text=self._tr("single_btn_set_b"))
        self.btn_reset_ab.configure(text=self._tr("single_btn_reset_ab"))
        self.card_file.configure(text=self._tr("single_card_file"))
        self.card_bounds.configure(text=self._tr("single_card_bounds"))
        self.card_export.configure(text=self._tr("single_card_export"))
        self.lbl_legend_keep.configure(text=self._tr("single_legend").split("   ")[0])
        self.lbl_legend_cut.configure(text=self._tr("single_legend").split("   ")[-1])
        self.chk_single_auto_sub.configure(text=self._tr("single_chk_auto_sub"))
        self.btn_single_cut.configure(text=self._tr("single_btn_cut"))
        self.lbl_single_fmt.configure(text=self._tr("lbl_output_format"))
        self.cmb_single_fmt.configure(values=fmt_choices)
        self.cmb_single_fmt.current(OUTPUT_FORMATS.index(self._single_fmt_code))
        self.group_excludes.configure(text=self._tr("single_excl_group"))
        self.lbl_single_shortcuts.configure(text=self._tr("single_shortcuts_hint"))
        self.btn_ex_cancel.configure(text=self._tr("single_btn_ex_cancel"))
        self.btn_ex_del.configure(text=self._tr("single_btn_ex_del"))
        self.btn_ex_clear.configure(text=self._tr("single_btn_ex_clear"))
        self._refresh_ex_toggle_button()
        self._update_single_selection_labels()

        self._check_engine_status()
        self._update_cut_preview()

    def _on_batch_fmt_changed(self, _event=None):
        idx = self.cmb_batch_fmt.current()
        self._batch_fmt_code = OUTPUT_FORMATS[idx] if 0 <= idx < len(OUTPUT_FORMATS) else "original"
        self.settings["output_format"] = self._batch_fmt_code
        settings_manager.save_settings(self.settings)

    def _on_single_fmt_changed(self, _event=None):
        idx = self.cmb_single_fmt.current()
        self._single_fmt_code = OUTPUT_FORMATS[idx] if 0 <= idx < len(OUTPUT_FORMATS) else "original"

    def _on_engine_changed(self, _event=None):
        idx = self.cmb_engine.current()
        mode = ("auto", "ffmpeg", "avidemux")[idx if 0 <= idx <= 2 else 0]
        self.cutter.set_engine_mode(mode)
        self.settings["engine"] = mode
        settings_manager.save_settings(self.settings)
        self._check_engine_status()

    def _check_engine_status(self):
        if self.cutter.is_available():
            name = self.cutter.get_active_engine_name()
            self.adm_status_lbl.configure(
                text=self._tr("engine_ready", name=name),
                fg="#34d399",
            )
        else:
            self.adm_status_lbl.configure(
                text=self._tr("engine_missing"),
                fg="#f87171",
            )

    def _browse_avidemux(self):
        filename = filedialog.askopenfilename(
            title=self._tr("dlg_select_avidemux"),
            filetypes=[("Avidemux Executable", "avidemux_cli.exe;avidemux.exe"), (self._tr("filter_all_files"), "*.*")],
        )
        if filename:
            self.cutter.set_avidemux_path(filename)
            self.settings["avidemux_path"] = filename
            settings_manager.save_settings(self.settings)
            self._check_engine_status()

    def _browse_custom_output(self):
        folder = filedialog.askdirectory(title=self._tr("dlg_select_out"))
        if folder:
            self.ent_custom_out.delete(0, tk.END)
            self.ent_custom_out.insert(0, folder)
            self.settings["output_dir"] = folder
            settings_manager.save_settings(self.settings)

    def _on_output_mode_changed(self):
        if self.var_output_subfolder.get():
            self.ent_custom_out.configure(state=tk.DISABLED)
            self.btn_browse_out.configure(state=tk.DISABLED)
        else:
            self.ent_custom_out.configure(state=tk.NORMAL)
            self.btn_browse_out.configure(state=tk.NORMAL)

    def _on_cut_mode_changed(self):
        self._update_cut_preview()

    def _update_cut_preview(self):
        mode = self.var_cut_mode.get()
        try:
            if mode == "first_n":
                secs = parse_time_to_seconds(self.ent_first_n.get())
                preview_text = self._tr("preview_first_n", end=format_seconds_to_hhmmss(secs), secs=secs)
            elif mode == "range":
                s1 = parse_time_to_seconds(self.ent_range_start.get())
                s2 = parse_time_to_seconds(self.ent_range_end.get())
                dur = max(0.0, s2 - s1)
                preview_text = self._tr(
                    "preview_range",
                    start=format_seconds_to_hhmmss(s1),
                    end=format_seconds_to_hhmmss(s2),
                    dur=dur,
                )
            elif mode == "skip_first_n":
                secs = parse_time_to_seconds(self.ent_first_n.get())
                preview_text = self._tr("preview_skip", secs=secs, start=format_seconds_to_hhmmss(secs))
            else:
                preview_text = ""
            self.lbl_cut_preview.configure(text=preview_text, fg="#0b5394")
        except Exception as e:
            self.lbl_cut_preview.configure(text=str(e), fg="#c0392b")

    def _add_folder(self):
        folder = filedialog.askdirectory(title=self._tr("dlg_select_in_folder"))
        if not folder:
            return
        videos = scan_videos(folder, recursive=self.var_recursive.get())
        if not videos:
            messagebox.showinfo(self._tr("msg_no_videos_title"), self._tr("msg_no_videos_body", folder=folder))
            return

        added_count = 0
        for v in videos:
            if v not in self.video_list:
                self.video_list.append(v)
                self._insert_tree_item(v)
                added_count += 1

        self._update_count_label()
        self._log(self._tr("log_added_folder", count=added_count, folder=folder))

    def _add_files(self):
        files = filedialog.askopenfilenames(
            title=self._tr("dlg_select_in_files"),
            filetypes=[
                (self._tr("filter_video_files"), "*.mp4;*.mkv;*.mov;*.avi;*.ts;*.m2ts;*.flv;*.webm;*.m4v;*.wmv"),
                (self._tr("filter_all_files"), "*.*"),
            ],
        )
        if not files:
            return

        added_count = 0
        for f in files:
            p = os.path.abspath(f)
            if p not in self.video_list:
                self.video_list.append(p)
                self._insert_tree_item(p)
                added_count += 1

        self._update_count_label()
        self._log(self._tr("log_added_files", count=added_count))

    def _insert_tree_item(self, full_path: str):
        fname = os.path.basename(full_path)
        try:
            size_mb = os.path.getsize(full_path) / (1024 * 1024)
            size_str = f"{size_mb:.1f} MB"
        except Exception:
            size_str = self._tr("size_unknown")
        self.tree.insert("", tk.END, iid=full_path, values=(fname, size_str, self._tr("status_waiting"), full_path))

    def _remove_selected(self):
        selected = self.tree.selection()
        if not selected:
            return
        for item_id in selected:
            if item_id in self.video_list:
                self.video_list.remove(item_id)
            if self.tree.exists(item_id):
                self.tree.delete(item_id)
        self._update_count_label()

    def _clear_list(self):
        self.video_list.clear()
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._update_count_label()
        self.progress_bar["value"] = 0
        self.lbl_progress_status.configure(text=self._tr("progress_cleared"))

    def _update_count_label(self):
        self.lbl_file_count.configure(text=self._tr("lbl_file_count", count=len(self.video_list)))

    def _log(self, text: str):
        self.txt_log.insert(tk.END, text + "\n")
        self.txt_log.see(tk.END)

    def _set_list_controls_state(self, state: str):
        for widget in (self.btn_add_folder, self.btn_add_files, self.btn_remove_sel, self.btn_clear):
            widget.configure(state=state)

    def _start_batch_cut(self):
        if not self.cutter.is_available():
            messagebox.showerror(self._tr("msg_error_title"), self._tr("msg_engine_missing_body"))
            return

        if not self.video_list:
            messagebox.showwarning(self._tr("msg_warn_title"), self._tr("msg_empty_list_body"))
            return

        mode = self.var_cut_mode.get()
        try:
            if mode == "first_n":
                start_sec = 0.0
                end_sec = parse_time_to_seconds(self.ent_first_n.get())
                if end_sec <= 0:
                    messagebox.showerror(self._tr("msg_error_title"), self._tr("msg_invalid_duration"))
                    return
            elif mode == "range":
                start_sec = parse_time_to_seconds(self.ent_range_start.get())
                end_sec = parse_time_to_seconds(self.ent_range_end.get())
                if end_sec <= start_sec:
                    messagebox.showerror(self._tr("msg_error_title"), self._tr("msg_invalid_range"))
                    return
            elif mode == "skip_first_n":
                start_sec = parse_time_to_seconds(self.ent_first_n.get())
                end_sec = None
                if start_sec <= 0:
                    messagebox.showerror(self._tr("msg_error_title"), self._tr("msg_invalid_duration"))
                    return
            else:
                start_sec = 0.0
                end_sec = 4.0
        except Exception as e:
            messagebox.showerror(self._tr("msg_time_format_title"), self._tr("msg_time_format_body", err=str(e)))
            return

        use_subfolder = self.var_output_subfolder.get()
        custom_out = self.ent_custom_out.get().strip()
        if not use_subfolder and not custom_out:
            messagebox.showerror(self._tr("msg_error_title"), self._tr("msg_no_output_dir"))
            return

        suffix = self.ent_suffix.get().strip()

        self.settings["cut_mode"] = mode
        if mode in ("first_n", "skip_first_n"):
            self.settings["first_n_seconds"] = end_sec if mode == "first_n" else start_sec
        elif mode == "range":
            self.settings["range_start"] = self.ent_range_start.get().strip()
            self.settings["range_end"] = self.ent_range_end.get().strip()
        self.settings["use_subfolder"] = use_subfolder
        self.settings["output_dir"] = custom_out
        self.settings["suffix"] = suffix
        self.settings["recursive"] = self.var_recursive.get()
        self.settings["output_format"] = self._batch_fmt_code
        settings_manager.save_settings(self.settings)

        for v in self.video_list:
            if self.tree.exists(v):
                self.tree.set(v, "status", self._tr("status_waiting"))

        self._set_list_controls_state(tk.DISABLED)
        self.btn_start.configure(state=tk.DISABLED, bg="#95a5a6")
        self.btn_stop.configure(state=tk.NORMAL)
        self.progress_bar["value"] = 0

        self.processing_thread = threading.Thread(
            target=self._process_worker,
            args=(list(self.video_list), custom_out, use_subfolder, suffix, start_sec, end_sec, self._batch_fmt_code),
            daemon=True,
        )
        self.processing_thread.start()

    def _process_worker(self, videos, output_dir, use_subfolder, suffix, start_sec, end_sec, output_format="original"):
        def on_start(total):
            self.after(0, lambda: self._ui_on_start(total))

        def on_file_start(idx, total, input_p, pct):
            fname = os.path.basename(input_p)
            self.after(0, lambda: self._ui_on_progress(idx, total, fname, input_p, pct))

        def on_file_done(idx, total, input_p, target_p, ok, msg, elapsed):
            self.after(0, lambda: self._ui_on_file_done(input_p, ok, msg, elapsed))

        def on_finish(total, sc, ec, ttime):
            self.after(0, lambda: self._ui_on_finish(total, sc, ec, ttime))

        self.processor.process(
            video_files=videos,
            output_dir=output_dir,
            use_source_subfolder=use_subfolder,
            suffix=suffix,
            start_seconds=start_sec,
            end_seconds=end_sec,
            output_format=output_format,
            on_start=on_start,
            on_file_start=on_file_start,
            on_file_done=on_file_done,
            on_finish=on_finish,
        )

    def _ui_on_start(self, total):
        engine_name = self.cutter.get_active_engine_name()
        self._log(self._tr("log_batch_start", engine=engine_name, total=total))
        self.lbl_progress_status.configure(text=self._tr("progress_starting", total=total))

    def _ui_on_progress(self, idx, total, fname, input_path, pct):
        self.progress_bar["value"] = pct
        self.lbl_progress_status.configure(text=self._tr("progress_cutting", idx=idx, total=total, fname=fname))
        if self.tree.exists(input_path):
            self.tree.set(input_path, "status", self._tr("status_cutting"))

    def _ui_on_file_done(self, input_path, ok, msg, elapsed):
        fname = os.path.basename(input_path)
        if self.tree.exists(input_path):
            if ok:
                self.tree.set(input_path, "status", f"✅ {self._tr('status_done', elapsed=elapsed)}")
                self._log(f"✅ {fname} -> {msg}")
            else:
                self.tree.set(input_path, "status", f"❌ {self._tr('status_error')}")
                self._log(f"❌ {fname} -> {msg}")

    def _ui_on_finish(self, total, success_count, error_count, total_time):
        self.progress_bar["value"] = 100
        self._set_list_controls_state(tk.NORMAL)
        self.btn_start.configure(state=tk.NORMAL, bg="#27ae60")
        self.btn_stop.configure(state=tk.DISABLED)

        summary_msg = self._tr("progress_done", ok=success_count, err=error_count, secs=total_time)
        self.lbl_progress_status.configure(text=summary_msg)
        self._log("=" * 45)
        self._log(summary_msg)
        self._log("=" * 45)

        messagebox.showinfo(
            self._tr("msg_done_title"),
            self._tr("msg_done_body", total=total, ok=success_count, err=error_count, secs=total_time),
        )

    def _stop_batch_cut(self):
        if self.processor.is_running:
            self.processor.cancel()
            self._log(self._tr("log_stop_requested"))
            self.lbl_progress_status.configure(text=self._tr("progress_stopping"))

    def _open_output_folder(self):
        use_subfolder = self.var_output_subfolder.get()
        target_dir = None
        if not use_subfolder:
            custom = self.ent_custom_out.get().strip()
            if custom and os.path.isdir(custom):
                target_dir = custom
        else:
            if self.video_list:
                target_dir = os.path.join(os.path.dirname(self.video_list[0]), "_kesilenler")

        if target_dir and os.path.isdir(target_dir):
            if sys.platform == "win32":
                os.startfile(target_dir)
            else:
                subprocess.run(["xdg-open", target_dir])
        else:
            messagebox.showinfo(self._tr("msg_info_title"), self._tr("msg_no_out_folder"))

    # --- About & Updates ---

    def _show_about_dialog(self):
        win = tk.Toplevel(self)
        win.title(self._tr("about_title"))
        win.geometry("420x360")
        win.resizable(False, False)
        win.transient(self)
        win.grab_set()
        win.configure(bg="#f8fafc")

        if self.logo_large_img is not None:
            # Show scaled down via subsample(2, 2) if 256px -> 128px
            img = self.logo_large_img.subsample(2, 2)
            lbl_img = tk.Label(win, image=img, bg="#f8fafc")
            lbl_img.image = img
            lbl_img.pack(pady=(14, 6))

        tk.Label(
            win,
            text=self._tr("header_title"),
            font=("Segoe UI", 12, "bold"),
            bg="#f8fafc",
            fg="#1e293b",
        ).pack()

        tk.Label(
            win,
            text=self._tr("about_version", version=APP_VERSION),
            font=("Segoe UI", 9, "bold"),
            bg="#f8fafc",
            fg="#10b981",
        ).pack(pady=(2, 6))

        tk.Label(
            win,
            text=self._tr("about_desc"),
            font=("Segoe UI", 9),
            bg="#f8fafc",
            fg="#475569",
            wraplength=360,
            justify=tk.CENTER,
        ).pack(padx=20, pady=(0, 8))

        tk.Label(
            win,
            text=self._tr("about_developer", dev=DEVELOPER_NAME),
            font=("Segoe UI", 9, "bold"),
            bg="#f8fafc",
            fg="#1e293b",
        ).pack()

        link = tk.Label(
            win,
            text=DEVELOPER_URL,
            font=("Segoe UI", 9, "underline"),
            bg="#f8fafc",
            fg="#0369a1",
            cursor="hand2",
        )
        link.pack(pady=(0, 6))
        link.bind("<Button-1>", lambda e: webbrowser.open(DEVELOPER_URL))

        tk.Label(
            win,
            text=self._tr("about_license", dev=DEVELOPER_NAME),
            font=("Segoe UI", 8),
            bg="#f8fafc",
            fg="#64748b",
        ).pack(pady=(0, 12))

        btns = tk.Frame(win, bg="#f8fafc")
        btns.pack(pady=(0, 10))
        ttk.Button(btns, text=self._tr("btn_updates"), command=lambda: [win.destroy(), self._check_updates_manual()]).pack(
            side=tk.LEFT, padx=6
        )
        ttk.Button(btns, text=self._tr("about_close"), command=win.destroy).pack(side=tk.LEFT, padx=6)

    def _check_updates_background(self):
        def worker():
            res = updater.check_for_updates(timeout=5)
            if res.get("status") == "update_available":
                self.after(0, lambda: self._show_update_dialog(res))

        threading.Thread(target=worker, daemon=True).start()

    def _check_updates_manual(self):
        self._log(self._tr("update_checking"))

        def worker():
            res = updater.check_for_updates(timeout=6)
            self.after(0, lambda: self._handle_manual_update_result(res))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_manual_update_result(self, res: dict):
        status = res.get("status")
        if status == "update_available":
            self._show_update_dialog(res)
        elif status == "up_to_date":
            messagebox.showinfo(
                self._tr("update_uptodate_title"),
                self._tr("update_uptodate_body", current=APP_VERSION),
            )
        else:
            messagebox.showinfo(
                self._tr("update_error_title"),
                self._tr("update_error_body", err=res.get("error") or ""),
            )

    def _show_update_dialog(self, res: dict):
        latest = res.get("latest_version") or ""
        notes = res.get("release_notes") or "-"
        release_url = res.get("download_url") or DEVELOPER_URL
        exe_url = res.get("asset_exe_url")

        win = tk.Toplevel(self)
        win.title(self._tr("update_avail_title"))
        win.geometry("460x320")
        win.resizable(False, False)
        win.transient(self)
        win.grab_set()

        tk.Label(
            win,
            text=self._tr("update_avail_body", latest=latest, current=APP_VERSION, notes=""),
            font=("Segoe UI", 9, "bold"),
            justify=tk.LEFT,
            anchor="w",
        ).pack(fill=tk.X, padx=14, pady=(12, 4))

        txt_notes = tk.Text(win, height=8, font=("Segoe UI", 9), wrap=tk.WORD)
        txt_notes.insert("1.0", notes)
        txt_notes.configure(state=tk.DISABLED)
        txt_notes.pack(fill=tk.BOTH, expand=True, padx=14, pady=6)

        btn_row = tk.Frame(win)
        btn_row.pack(fill=tk.X, padx=14, pady=(4, 12))

        if exe_url:
            def _download():
                save_path = filedialog.asksaveasfilename(
                    defaultextension=".exe",
                    initialfile=f"TopluVideoKesici-v{latest}.exe",
                    filetypes=[("Windows Executable", "*.exe")],
                )
                if not save_path:
                    return
                self._log(self._tr("update_downloading"))
                win.destroy()

                def dl_worker():
                    ok, info = updater.download_update_exe(exe_url, save_path)
                    if ok:
                        self.after(0, lambda: messagebox.showinfo(self._tr("update_avail_title"), self._tr("update_download_done", path=info)))
                    else:
                        self.after(0, lambda: messagebox.showerror(self._tr("msg_error_title"), self._tr("update_download_err", err=info)))

                threading.Thread(target=dl_worker, daemon=True).start()

            ttk.Button(btn_row, text=self._tr("update_btn_download"), command=_download).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            btn_row,
            text=self._tr("update_btn_open"),
            command=lambda: webbrowser.open(release_url),
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btn_row, text=self._tr("update_btn_later"), command=win.destroy).pack(side=tk.RIGHT)

    # --- Single Video Preview & Cut ---

    def _safe_after(self, fn):
        if self._is_closing:
            return
        try:
            self.after(0, fn)
        except (tk.TclError, RuntimeError):
            pass

    def _select_tab(self, tab_name: str):
        self._single_stop_playback()
        self._active_tab = tab_name
        self.tab_single.pack_forget()
        self.tab_batch.pack_forget()
        if tab_name == "batch":
            self.tab_batch.pack(fill=tk.BOTH, expand=True)
            self.btn_tab_single.configure(bg="#e2e8f0", fg="#1e293b", relief=tk.GROOVE)
            self.btn_tab_batch.configure(bg="#0284c7", fg="#ffffff", relief=tk.SUNKEN)
        else:
            self.tab_single.pack(fill=tk.BOTH, expand=True)
            self.btn_tab_single.configure(bg="#10b981", fg="#ffffff", relief=tk.SUNKEN)
            self.btn_tab_batch.configure(bg="#e2e8f0", fg="#1e293b", relief=tk.GROOVE)

    def _on_close(self):
        self._is_closing = True
        self._single_stop_playback()
        self.destroy()

    def _single_stop_playback(self):
        if self._seek_after_id is not None:
            try:
                self.after_cancel(self._seek_after_id)
            except Exception:
                pass
            self._seek_after_id = None
        if self.preview_player.is_playing:
            self.preview_player.stop()
        self.btn_single_play.configure(text=self._tr("single_btn_play"))

    def _single_select_video(self):
        file_path = filedialog.askopenfilename(
            title=self._tr("single_dlg_select"),
            filetypes=[
                (self._tr("filter_video_files"), "*.mp4;*.mkv;*.mov;*.avi;*.ts;*.m2ts;*.flv;*.webm;*.m4v;*.wmv"),
                (self._tr("filter_all_files"), "*.*"),
            ],
        )
        if file_path:
            self.load_single_video(file_path)

    def load_single_video(self, file_path: str):
        self._single_stop_playback()
        ffmpeg_exe = self.cutter.get_ffmpeg_path()
        if not ffmpeg_exe:
            messagebox.showwarning(self._tr("msg_warn_title"), self._tr("single_msg_preview_missing"))
            return

        abs_path = os.path.abspath(file_path)
        meta = probe_video(abs_path, ffmpeg_exe)
        self.single_video_path = abs_path
        self.single_duration = max(0.1, float(meta.get("duration") or 0.0))
        self.single_fps = float(meta.get("fps") or 25.0)
        self.single_pos = 0.0
        self.single_marker_a = 0.0
        self.single_marker_b = self.single_duration
        self.single_excludes.clear()
        self.single_ex_pending_start = None
        self._refresh_ex_toggle_button()
        self._refresh_exclude_listbox()

        w, h = int(meta.get("width") or 0), int(meta.get("height") or 0)
        fname = os.path.basename(abs_path)
        res_str = f"{w}x{h} • " if w and h else ""
        self.lbl_single_meta.configure(
            text=f"{fname} ({res_str}{self._format_short_ts(self.single_duration)} • {self.single_fps:.0f}fps)"
        )

        self._sync_marker_entries()
        self._update_single_selection_labels()
        self._fetch_and_show_frame(0.0)

    def _fetch_and_show_frame(self, timestamp: float):
        if not self.single_video_path:
            return
        ffmpeg_exe = self.cutter.get_ffmpeg_path()
        if not ffmpeg_exe:
            return
        video_path = self.single_video_path

        def _worker():
            jpeg = extract_frame_bytes(video_path, timestamp, ffmpeg_exe, max_width=960)
            if jpeg and self.single_video_path == video_path:
                self._safe_after(lambda: self._update_preview_from_bytes(jpeg, timestamp))

        threading.Thread(target=_worker, daemon=True).start()

    def _update_preview_from_bytes(self, jpeg_bytes: bytes, timestamp: float):
        try:
            pil_img = Image.open(io.BytesIO(jpeg_bytes))
            pil_img.load()
            self._last_frame_pil = pil_img
            self.single_pos = max(0.0, min(self.single_duration, timestamp))
            self._render_preview_image()
            self._update_single_selection_labels()
        except Exception:
            pass

    def _render_preview_image(self):
        cw = max(1, self.preview_canvas.winfo_width())
        ch = max(1, self.preview_canvas.winfo_height())
        self.preview_canvas.delete("all")
        if self._last_frame_pil is None:
            self.preview_canvas.create_text(
                cw // 2,
                ch // 2,
                text=self._tr("single_no_video"),
                fill="#94a3b8",
                font=("Segoe UI", 11),
            )
            return

        iw, ih = self._last_frame_pil.size
        scale = min(cw / max(1, iw), ch / max(1, ih))
        nw = max(1, int(iw * scale))
        nh = max(1, int(ih * scale))
        resized = self._last_frame_pil.resize((nw, nh), Image.Resampling.BILINEAR)
        self._preview_photo = ImageTk.PhotoImage(resized)
        self.preview_canvas.create_image(cw // 2, ch // 2, image=self._preview_photo, anchor=tk.CENTER)

    def _draw_ab_bar(self):
        cw = max(1, self.ab_canvas.winfo_width())
        ch = max(1, self.ab_canvas.winfo_height())
        self.ab_canvas.delete("all")
        track_top, track_bot = 6, 22
        self.ab_canvas.create_rectangle(0, track_top, cw, track_bot, fill="#334155", outline="")
        if self.single_duration <= 0:
            return

        ax = int((self.single_marker_a / self.single_duration) * cw)
        bx = int((self.single_marker_b / self.single_duration) * cw)
        if bx > ax:
            self.ab_canvas.create_rectangle(ax, track_top, bx, track_bot, fill="#10b981", outline="")

        for ex_s, ex_e in self.single_excludes:
            cs = max(self.single_marker_a, ex_s)
            ce = min(self.single_marker_b, ex_e)
            if ce > cs:
                x1 = int((cs / self.single_duration) * cw)
                x2 = int((ce / self.single_duration) * cw)
                self.ab_canvas.create_rectangle(x1, track_top, max(x1 + 2, x2), track_bot, fill="#ef4444", outline="")

        if self.single_ex_pending_start is not None:
            ps = min(self.single_ex_pending_start, self.single_pos)
            pe = max(self.single_ex_pending_start, self.single_pos)
            x1 = int((ps / self.single_duration) * cw)
            x2 = int((pe / self.single_duration) * cw)
            self.ab_canvas.create_rectangle(x1, track_top, max(x1 + 3, x2), track_bot, fill="#fb7185", outline="#be123c")

        # Marker ticks A & B
        self.ab_canvas.create_line(ax, 2, ax, track_bot + 2, fill="#34d399", width=2)
        self.ab_canvas.create_line(bx, 2, bx, track_bot + 2, fill="#34d399", width=2)

        # Time ticks along bottom of timeline
        for i in range(5):
            ratio = i / 4.0
            tx = int(ratio * (cw - 36)) + 18
            lbl = self._format_short_ts(ratio * self.single_duration)
            self.ab_canvas.create_text(tx, 31, text=lbl, fill="#94a3b8", font=("Consolas", 7))

        # Playhead knob + vertical bar
        px = int((self.single_pos / self.single_duration) * cw)
        self.ab_canvas.create_rectangle(max(0, px - 2), 2, min(cw, px + 2), track_bot + 3, fill="#f59e0b", outline="")
        self.ab_canvas.create_oval(max(0, px - 5), 1, min(cw, px + 5), 11, fill="#fbbf24", outline="#ffffff")

    def _on_ab_canvas_seek(self, event):
        if not self.single_video_path or self.single_duration <= 0:
            return
        cw = max(1, self.ab_canvas.winfo_width())
        ratio = max(0.0, min(1.0, event.x / cw))
        target = ratio * self.single_duration
        self.single_pos = target
        self._update_single_selection_labels()
        if self.preview_player.is_playing:
            self._single_stop_playback()
        if self._seek_after_id is not None:
            try:
                self.after_cancel(self._seek_after_id)
            except Exception:
                pass
        self._seek_after_id = self.after(50, lambda: self._fetch_and_show_frame(self.single_pos))

    def _single_step(self, delta: float):
        if not self.single_video_path:
            return
        self._single_stop_playback()
        target = max(0.0, min(self.single_duration, self.single_pos + delta))
        self.single_pos = target
        self._update_single_selection_labels()
        self._fetch_and_show_frame(target)

    def _single_toggle_play(self):
        if not self.single_video_path:
            messagebox.showwarning(self._tr("msg_warn_title"), self._tr("single_msg_no_video"))
            return
        if self.preview_player.is_playing:
            self._single_stop_playback()
            return

        ffmpeg_exe = self.cutter.get_ffmpeg_path()
        if not ffmpeg_exe:
            messagebox.showwarning(self._tr("msg_warn_title"), self._tr("single_msg_preview_missing"))
            return

        self.preview_player.ffmpeg_path = ffmpeg_exe
        start_at = self.single_pos if self.single_pos < self.single_duration - 0.1 else 0.0
        self.btn_single_play.configure(text=self._tr("single_btn_pause"))

        def on_frame(jpeg_bytes: bytes, cur_t: float):
            self._safe_after(lambda: self._update_preview_from_bytes(jpeg_bytes, cur_t))

        def on_end():
            self._safe_after(lambda: self.btn_single_play.configure(text=self._tr("single_btn_play")))

        self.preview_player.start(
            video_path=self.single_video_path,
            start_sec=start_at,
            on_frame=on_frame,
            on_end=on_end,
            fps=min(20.0, max(10.0, self.single_fps)),
            max_width=720,
        )

    def _sync_marker_entries(self):
        self.ent_marker_a.delete(0, tk.END)
        self.ent_marker_a.insert(0, format_seconds_to_hhmmss(self.single_marker_a))
        self.ent_marker_b.delete(0, tk.END)
        self.ent_marker_b.insert(0, format_seconds_to_hhmmss(self.single_marker_b))

    def _format_short_ts(self, sec: float) -> str:
        s = max(0, int(round(sec)))
        hrs = s // 3600
        mins = (s % 3600) // 60
        rem = s % 60
        if hrs > 0:
            return f"{hrs:02d}:{mins:02d}:{rem:02d}"
        return f"{mins:02d}:{rem:02d}"

    def _update_single_selection_labels(self):
        self.lbl_single_time.configure(
            text=f"{self._format_short_ts(self.single_pos)} / {self._format_short_ts(self.single_duration)}"
        )
        if self.single_ex_pending_start is not None:
            self.lbl_single_sel_dur.configure(
                text=self._tr("single_ex_pending_hint", start=format_seconds_to_hhmmss(self.single_ex_pending_start)),
                fg="#be123c",
                bg="#fff1f2",
            )
        else:
            kept = compute_kept_segments(self.single_marker_a, self.single_marker_b, self.single_excludes)
            net_dur = sum(e - s for s, e in kept)
            if kept:
                ranges_str = ", ".join(
                    f"{self._format_short_ts(s)}–{self._format_short_ts(e)}" for s, e in kept
                )
                self.lbl_single_sel_dur.configure(
                    text=self._tr("single_kept_summary", parts=len(kept), dur_str=self._format_short_ts(net_dur), ranges=ranges_str),
                    fg="#065f46",
                    bg="#ecfdf5",
                )
            else:
                self.lbl_single_sel_dur.configure(
                    text=self._tr("single_lbl_selected_dur", dur_str="00:00"),
                    fg="#991b1b",
                    bg="#fef2f2",
                )
        self._draw_ab_bar()

    def _single_set_a(self):
        if not self.single_video_path:
            return
        self.single_marker_a = self.single_pos
        if self.single_marker_b <= self.single_marker_a:
            self.single_marker_b = self.single_duration
        self._sync_marker_entries()
        self._update_single_selection_labels()

    def _single_set_b(self):
        if not self.single_video_path:
            return
        self.single_marker_b = self.single_pos
        if self.single_marker_b <= self.single_marker_a:
            self.single_marker_a = 0.0
        self._sync_marker_entries()
        self._update_single_selection_labels()

    def _single_jump_a(self):
        if not self.single_video_path:
            return
        self._single_stop_playback()
        self.single_pos = self.single_marker_a
        self._update_single_selection_labels()
        self._fetch_and_show_frame(self.single_pos)

    def _single_jump_b(self):
        if not self.single_video_path:
            return
        self._single_stop_playback()
        self.single_pos = self.single_marker_b
        self._update_single_selection_labels()
        self._fetch_and_show_frame(self.single_pos)

    def _single_reset_ab(self):
        if not self.single_video_path:
            return
        self.single_marker_a = 0.0
        self.single_marker_b = self.single_duration
        self.single_excludes.clear()
        self.single_ex_pending_start = None
        self._refresh_ex_toggle_button()
        self._refresh_exclude_listbox()
        self._sync_marker_entries()
        self._update_single_selection_labels()

    def _refresh_ex_toggle_button(self):
        if self.single_ex_pending_start is None:
            self.btn_ex_toggle.configure(
                text=self._tr("single_btn_ex_mark_start"),
                bg="#fff1f2",
                fg="#be123c",
                activebackground="#ffe4e6",
                activeforeground="#9f1239",
            )
            self.btn_ex_cancel.pack_forget()
        else:
            self.btn_ex_toggle.configure(
                text=self._tr("single_btn_ex_mark_end"),
                bg="#e11d48",
                fg="#ffffff",
                activebackground="#be123c",
                activeforeground="#ffffff",
            )
            self.btn_ex_cancel.pack(side=tk.LEFT, padx=(4, 0), after=self.btn_ex_toggle)

    def _single_toggle_exclude(self):
        if not self.single_video_path:
            messagebox.showwarning(self._tr("msg_warn_title"), self._tr("single_msg_no_video"))
            return
        if self.single_ex_pending_start is None:
            self.single_ex_pending_start = self.single_pos
            self._refresh_ex_toggle_button()
            self._update_single_selection_labels()
            return

        s = min(self.single_ex_pending_start, self.single_pos)
        e = max(self.single_ex_pending_start, self.single_pos)
        if e - s < 0.05:
            messagebox.showerror(self._tr("msg_error_title"), self._tr("single_msg_ex_invalid"))
            return
        self.single_excludes.append((s, e))
        self.single_excludes.sort(key=lambda r: (r[0], r[1]))
        self.single_ex_pending_start = None
        self._refresh_ex_toggle_button()
        self._refresh_exclude_listbox()
        self._update_single_selection_labels()

    def _single_cancel_exclude(self):
        self.single_ex_pending_start = None
        self._refresh_ex_toggle_button()
        self._update_single_selection_labels()

    def _refresh_exclude_listbox(self):
        self.lst_excludes.delete(0, tk.END)
        for idx, (s, e) in enumerate(self.single_excludes, start=1):
            self.lst_excludes.insert(
                tk.END,
                f"#{idx}  {format_seconds_to_hhmmss(s)}  —  {format_seconds_to_hhmmss(e)}   ({e - s:.2f} s)",
            )

    def _on_exclude_double_click(self, _event=None):
        sel = self.lst_excludes.curselection()
        if not sel or not self.single_video_path:
            return
        idx = sel[0]
        if 0 <= idx < len(self.single_excludes):
            target = self.single_excludes[idx][0]
            self._single_stop_playback()
            self.single_pos = target
            self._update_single_selection_labels()
            self._fetch_and_show_frame(target)

    def _single_remove_exclude(self):
        sel = self.lst_excludes.curselection()
        if not sel:
            return
        idx = sel[0]
        if 0 <= idx < len(self.single_excludes):
            self.single_excludes.pop(idx)
            self._refresh_exclude_listbox()
            self._update_single_selection_labels()

    def _single_clear_excludes(self):
        self.single_excludes.clear()
        self.single_ex_pending_start = None
        self._refresh_ex_toggle_button()
        self._refresh_exclude_listbox()
        self._update_single_selection_labels()

    def _bind_single_shortcuts(self):
        def _is_single_tab_ready() -> bool:
            if not self.single_video_path or self._active_tab != "single":
                return False
            focused = self.focus_get()
            if isinstance(focused, (tk.Entry, ttk.Entry, tk.Text)):
                return False
            return True

        self.bind("<space>", lambda e: self._single_toggle_play() if _is_single_tab_ready() else None)
        self.bind("<Left>", lambda e: self._single_step(-1.0) if _is_single_tab_ready() else None)
        self.bind("<Right>", lambda e: self._single_step(1.0) if _is_single_tab_ready() else None)
        self.bind("<Shift-Left>", lambda e: self._single_step(-5.0) if _is_single_tab_ready() else None)
        self.bind("<Shift-Right>", lambda e: self._single_step(5.0) if _is_single_tab_ready() else None)
        self.bind("a", lambda e: self._single_set_a() if _is_single_tab_ready() else None)
        self.bind("A", lambda e: self._single_set_a() if _is_single_tab_ready() else None)
        self.bind("b", lambda e: self._single_set_b() if _is_single_tab_ready() else None)
        self.bind("B", lambda e: self._single_set_b() if _is_single_tab_ready() else None)
        self.bind("x", lambda e: self._single_toggle_exclude() if _is_single_tab_ready() else None)
        self.bind("X", lambda e: self._single_toggle_exclude() if _is_single_tab_ready() else None)

    def _single_apply_marker_entries(self):
        if not self.single_video_path:
            return
        try:
            a_sec = max(0.0, min(self.single_duration, parse_time_to_seconds(self.ent_marker_a.get())))
            b_sec = max(0.0, min(self.single_duration, parse_time_to_seconds(self.ent_marker_b.get())))
            self.single_marker_a = a_sec
            self.single_marker_b = b_sec
            self._update_single_selection_labels()
        except Exception:
            pass

    def _single_cut_and_save(self):
        if not self.single_video_path:
            messagebox.showwarning(self._tr("msg_warn_title"), self._tr("single_msg_no_video"))
            return
        if not self.cutter.is_available():
            messagebox.showerror(self._tr("msg_error_title"), self._tr("msg_engine_missing_body"))
            return

        self._single_stop_playback()
        self._single_apply_marker_entries()
        start_sec = self.single_marker_a
        end_sec = self.single_marker_b
        if end_sec <= start_sec:
            messagebox.showerror(self._tr("msg_error_title"), self._tr("msg_invalid_range"))
            return

        kept_segments = compute_kept_segments(start_sec, end_sec, self.single_excludes)
        if not kept_segments:
            messagebox.showerror(self._tr("msg_error_title"), self._tr("single_msg_no_kept"))
            return

        src = self.single_video_path
        src_dir, fname = os.path.split(src)
        stem, src_ext = os.path.splitext(fname)
        ext = self._single_fmt_code if self._single_fmt_code != "original" else src_ext
        suffix = self.ent_suffix.get().strip() or "_kesilmis"

        if self.var_single_auto_sub.get():
            out_dir = os.path.join(src_dir, "_kesilenler")
            os.makedirs(out_dir, exist_ok=True)
            out_path = os.path.join(out_dir, f"{stem}{suffix}{ext}")
            counter = 2
            while os.path.exists(out_path):
                out_path = os.path.join(out_dir, f"{stem}{suffix}_{counter}{ext}")
                counter += 1
        else:
            out_path = filedialog.asksaveasfilename(
                title=self._tr("single_dlg_save"),
                initialdir=src_dir,
                initialfile=f"{stem}{suffix}{ext}",
                defaultextension=ext,
                filetypes=[(self._tr("filter_video_files"), f"*{ext}"), (self._tr("filter_all_files"), "*.*")],
            )
            if not out_path:
                return

        self.btn_single_cut.configure(state=tk.DISABLED)
        self.lbl_single_status.configure(text=self._tr("single_cutting"), foreground="#0369a1")

        def _worker():
            if len(kept_segments) == 1:
                ok, msg, elapsed = self.cutter.cut_video(
                    input_file=src,
                    output_file=out_path,
                    start_seconds=kept_segments[0][0],
                    end_seconds=kept_segments[0][1],
                )
            else:
                ok, msg, elapsed = self.cutter.cut_video_segments(
                    input_file=src,
                    output_file=out_path,
                    kept_segments=kept_segments,
                )
            self._safe_after(lambda: self._on_single_cut_done(ok, msg, elapsed, out_path))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_single_cut_done(self, ok: bool, msg: str, elapsed: float, out_path: str):
        self.btn_single_cut.configure(state=tk.NORMAL)
        if ok:
            self.lbl_single_status.configure(
                text=self._tr("single_cut_ok", elapsed=elapsed, out=os.path.basename(out_path)),
                foreground="#15803d",
            )
            messagebox.showinfo(self._tr("msg_done_title"), self._tr("single_cut_ok", elapsed=elapsed, out=out_path))
        else:
            self.lbl_single_status.configure(text=self._tr("single_cut_err", err=msg), foreground="#c0392b")
            messagebox.showerror(self._tr("msg_error_title"), self._tr("single_cut_err", err=msg))

    def _single_open_output_folder(self):
        if not self.single_video_path:
            messagebox.showinfo(self._tr("msg_info_title"), self._tr("msg_no_out_folder"))
            return
        target_dir = os.path.join(os.path.dirname(self.single_video_path), "_kesilenler")
        if os.path.isdir(target_dir):
            if sys.platform == "win32":
                os.startfile(target_dir)
            else:
                subprocess.run(["xdg-open", target_dir])
        else:
            messagebox.showinfo(self._tr("msg_info_title"), self._tr("msg_no_out_folder"))


def launch_gui():
    app = VideoCutterApp()
    app.mainloop()


if __name__ == "__main__":
    launch_gui()
