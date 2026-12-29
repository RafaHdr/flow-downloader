from __future__ import annotations

import io
import os
import queue
import subprocess
import sys
import threading
import urllib.request
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any, Callable

import customtkinter as ctk
from PIL import Image, ImageDraw

from config import (
    APP_NAME,
    APP_VERSION,
    AUDIO_FORMAT_OPTIONS,
    VIDEO_QUALITY_OPTIONS,
    AppConfig,
)
from dialogs import CookiesDialog, PlaylistSelectorDialog, WebShareDialog
from downloader import (
    DownloadManager,
    DownloadTask,
    MediaInfo,
    detect_ffmpeg,
    detect_js_runtimes,
    fetch_media_info,
    is_youtube_playlist_url,
    validate_url,
)
from server import EmbeddedWebServer

# Color Palette
BG_WINDOW = "#0E1117"
BG_CARD = "#161B22"
BG_ELEVATED = "#1C222B"
BG_INPUT = "#10141B"
BORDER_SUBTLE = "#2A323E"

ACCENT_PRIMARY = "#E11D48"
ACCENT_HOVER = "#BE123C"
BTN_SECONDARY = "#252D3A"
BTN_SECONDARY_HOVER = "#323D4E"

TEXT_PRIMARY = "#F3F4F6"
TEXT_MUTED = "#9CA3AF"
TEXT_DIM = "#6B7280"

STATUS_COLORS = {
    "Na fila": "#9CA3AF",
    "Iniciando...": "#38BDF8",
    "Baixando": "#38BDF8",
    "Convertendo": "#F59E0B",
    "Concluído": "#22C55E",
    "Cancelado": "#9CA3AF",
    "Erro": "#EF4444",
}

MODE_VIDEO_LABEL = "Vídeo (MP4)"
MODE_AUDIO_LABEL = "Música (Áudio)"


def _round_image(img: Image.Image, size: tuple[int, int], radius: int = 10) -> Image.Image:
    """Resize and apply rounded corners to a PIL image."""
    resized = img.convert("RGBA").resize(size, Image.Resampling.LANCZOS)
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, size[0], size[1]), radius=radius, fill=255)
    resized.putalpha(mask)
    return resized


def _make_placeholder_thumb(size: tuple[int, int] = (192, 108)) -> Image.Image:
    """Generate a subtle dark placeholder graphic for the thumbnail preview."""
    img = Image.new("RGBA", size, (28, 34, 43, 255))
    draw = ImageDraw.Draw(img)
    cx, cy = size[0] // 2, size[1] // 2
    draw.rounded_rectangle((4, 4, size[0] - 4, size[1] - 4), radius=10, outline=(48, 58, 72, 255), width=2)
    triangle = [(cx - 12, cy - 15), (cx - 12, cy + 15), (cx + 18, cy)]
    draw.polygon(triangle, fill=(225, 29, 72, 210))
    return _round_image(img, size, radius=10)


class TaskRow(ctk.CTkFrame):
    """Visual card representing a single download task inside the queue list."""

    def __init__(
        self,
        master: Any,
        task: DownloadTask,
        on_cancel: Callable[[str], None],
        on_open_file: Callable[[DownloadTask], None],
        on_open_folder: Callable[[DownloadTask], None],
        on_retry: Callable[[DownloadTask], None],
        on_remove: Callable[[str], None],
    ) -> None:
        super().__init__(
            master,
            fg_color=BG_ELEVATED,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        self.task = task
        self._on_cancel = on_cancel
        self._on_open_file = on_open_file
        self._on_open_folder = on_open_folder
        self._on_retry = on_retry
        self._on_remove = on_remove

        self.grid_columnconfigure(0, weight=1)

        # Header row: title + badges
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))
        header.grid_columnconfigure(0, weight=1)

        self.title_label = ctk.CTkLabel(
            header,
            text=task.title or task.url,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        )
        self.title_label.grid(row=0, column=0, sticky="ew", padx=(0, 10))

        mode_tag = "MP3/Áudio" if task.media_type == "audio" else "MP4/Vídeo"
        self.meta_badge = ctk.CTkLabel(
            header,
            text=f"{mode_tag} · {task.quality_label}",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
            fg_color=BG_CARD,
            corner_radius=6,
            padx=8,
            pady=2,
        )
        self.meta_badge.grid(row=0, column=1, padx=(0, 8))

        self.status_label = ctk.CTkLabel(
            header,
            text=task.status,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=STATUS_COLORS.get(task.status, TEXT_MUTED),
        )
        self.status_label.grid(row=0, column=2)

        # Progress bar
        self.progress_bar = ctk.CTkProgressBar(
            self,
            height=8,
            corner_radius=4,
            fg_color=BG_INPUT,
            progress_color=ACCENT_PRIMARY,
        )
        self.progress_bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(2, 6))
        self.progress_bar.set(task.progress)

        # Footer: telemetry + action buttons
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 10))
        footer.grid_columnconfigure(0, weight=1)

        self.info_label = ctk.CTkLabel(
            footer,
            text="Aguardando na fila...",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self.info_label.grid(row=0, column=0, sticky="ew")

        self.actions_frame = ctk.CTkFrame(footer, fg_color="transparent")
        self.actions_frame.grid(row=0, column=1, sticky="e")

        self.btn_primary_action = ctk.CTkButton(
            self.actions_frame,
            text="Cancelar",
            width=84,
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._handle_primary_action,
        )
        self.btn_primary_action.pack(side="left", padx=(6, 0))

        self.btn_secondary_action = ctk.CTkButton(
            self.actions_frame,
            text="Pasta",
            width=66,
            height=26,
            corner_radius=6,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._handle_secondary_action,
        )
        # Hidden until completed/finished
        self._mode = "active"
        self.update_view(task)

    def _handle_primary_action(self) -> None:
        if self._mode == "active":
            self._on_cancel(self.task.task_id)
        elif self._mode == "done":
            self._on_open_file(self.task)
        elif self._mode == "failed":
            self._on_retry(self.task)

    def _handle_secondary_action(self) -> None:
        if self._mode == "done":
            self._on_open_folder(self.task)
        elif self._mode == "failed":
            self._on_remove(self.task.task_id)

    def update_view(self, task: DownloadTask) -> None:
        self.task = task
        display_title = task.title or task.url
        if task.item_label:
            display_title = f"[{task.item_label}] {display_title}"
        self.title_label.configure(text=display_title)

        color = STATUS_COLORS.get(task.status, TEXT_MUTED)
        self.status_label.configure(text=task.status, text_color=color)
        self.progress_bar.set(max(0.0, min(1.0, task.progress)))

        if task.status == "Concluído":
            self.progress_bar.configure(progress_color="#22C55E")
            self.info_label.configure(text=f"Salvo em: {task.output_path or task.output_dir}", text_color=TEXT_MUTED)
            self._mode = "done"
            self.btn_primary_action.configure(text="Abrir", fg_color="#166534", hover_color="#15803D")
            self.btn_secondary_action.configure(text="Pasta")
            if not self.btn_secondary_action.winfo_ismapped():
                self.btn_secondary_action.pack(side="left", padx=(6, 0))
        elif task.status in ("Erro", "Cancelado"):
            self.progress_bar.configure(progress_color="#EF4444" if task.status == "Erro" else "#6B7280")
            err = task.error_message or ("Download cancelado." if task.status == "Cancelado" else "Erro desconhecido.")
            if len(err) > 110:
                err = err[:107] + "..."
            self.info_label.configure(
                text=err,
                text_color="#FCA5A5" if task.status == "Erro" else TEXT_MUTED,
            )
            self._mode = "failed"
            self.btn_primary_action.configure(text="Tentar novamente", fg_color=BTN_SECONDARY, hover_color=BTN_SECONDARY_HOVER)
            self.btn_secondary_action.configure(text="Remover")
            if not self.btn_secondary_action.winfo_ismapped():
                self.btn_secondary_action.pack(side="left", padx=(6, 0))
        else:
            self.progress_bar.configure(progress_color=ACCENT_PRIMARY)
            pct = int(round(task.progress * 100))
            if task.status == "Na fila":
                detail = "Aguardando na fila..."
            elif task.status == "Convertendo":
                detail = "Processando / convertendo mídia com FFmpeg..."
            else:
                detail = f"{pct}%  •  {task.size_text}  •  {task.speed_text}  •  ETA {task.eta_text}"
            self.info_label.configure(text=detail, text_color=TEXT_MUTED)
            self._mode = "active"
            self.btn_primary_action.configure(text="Cancelar", fg_color=BTN_SECONDARY, hover_color=BTN_SECONDARY_HOVER)
            if self.btn_secondary_action.winfo_ismapped():
                self.btn_secondary_action.pack_forget()


class TubeFlowApp(ctk.CTk):
    """Main desktop GUI window for downloading YouTube videos and audio."""

    def __init__(self) -> None:
        super().__init__(fg_color=BG_WINDOW)
        ctk.set_appearance_mode("dark")

        self.config_data = AppConfig.load()
        self._ui_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._manager = DownloadManager(on_event=self._enqueue_backend_event)
        self._task_rows: dict[str, TaskRow] = {}
        self._current_info: MediaInfo | None = None
        self._selected_playlist_indices: set[int] = set()
        self._web_server = EmbeddedWebServer(
            port=self.config_data.server_port,
            pin_provider=lambda: self.config_data.server_pin,
        )
        self._share_dialog: WebShareDialog | None = None
        self._is_analyzing = False
        self._logs_visible = False
        self._closing = False
        self._poll_job: str | None = None
        self._thumb_ctk_image: ctk.CTkImage | None = None

        self.title(f"{APP_NAME} v{APP_VERSION}")
        self.geometry("960x740")
        self.minsize(820, 640)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build_ui()
        self._sync_mode_ui()
        self._check_environment()
        self._poll_job = self.after(50, self._process_ui_queue)

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # ── 1. Header ────────────────────────────────────────────────────────
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 10))
        header.grid_columnconfigure(0, weight=1)

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            title_box,
            text=APP_NAME,
            font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(anchor="w")

        self.env_label = ctk.CTkLabel(
            title_box,
            text="Verificando FFmpeg e runtime...",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_MUTED,
        )
        self.env_label.pack(anchor="w", pady=(2, 0))

        header_actions = ctk.CTkFrame(header, fg_color="transparent")
        header_actions.grid(row=0, column=1, sticky="e")

        self.btn_cookies = ctk.CTkButton(
            header_actions,
            text="Cookies / Login",
            width=124,
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._open_cookies_dialog,
        )
        self.btn_cookies.pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            header_actions,
            text="Celular / Web",
            width=120,
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color="#1D4ED8",
            hover_color="#1E40AF",
            command=self._open_web_share_dialog,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            header_actions,
            text="Abrir Pasta",
            width=110,
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._open_output_directory,
        ).pack(side="left", padx=(0, 8))

        self.btn_toggle_logs = ctk.CTkButton(
            header_actions,
            text="Logs",
            width=78,
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._toggle_logs,
        )
        self.btn_toggle_logs.pack(side="left")

        # ── 2. URL Bar Card ──────────────────────────────────────────────────
        url_card = ctk.CTkFrame(
            self,
            fg_color=BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        url_card.grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 12))
        url_card.grid_columnconfigure(0, weight=1)

        self.url_var = ctk.StringVar()
        self.url_entry = ctk.CTkEntry(
            url_card,
            textvariable=self.url_var,
            height=40,
            corner_radius=8,
            fg_color=BG_INPUT,
            border_color=BORDER_SUBTLE,
            text_color=TEXT_PRIMARY,
            placeholder_text="Cole aqui o link do vídeo, música ou playlist do YouTube...",
            placeholder_text_color=TEXT_DIM,
            font=ctk.CTkFont(family="Segoe UI", size=13),
        )
        self.url_entry.grid(row=0, column=0, sticky="ew", padx=(14, 8), pady=14)
        self.url_entry.bind("<Return>", lambda _e: self._on_analyze_clicked())

        ctk.CTkButton(
            url_card,
            text="Colar",
            width=72,
            height=40,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._paste_clipboard,
        ).grid(row=0, column=1, padx=(0, 8), pady=14)

        self.btn_analyze = ctk.CTkButton(
            url_card,
            text="Analisar",
            width=96,
            height=40,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._on_analyze_clicked,
        )
        self.btn_analyze.grid(row=0, column=2, padx=(0, 8), pady=14)

        self.btn_download = ctk.CTkButton(
            url_card,
            text="Baixar Agora",
            width=132,
            height=40,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            fg_color=ACCENT_PRIMARY,
            hover_color=ACCENT_HOVER,
            command=self._on_download_clicked,
        )
        self.btn_download.grid(row=0, column=3, padx=(0, 14), pady=14)

        # ── 3. Preview + Format Options Row ──────────────────────────────────
        middle = ctk.CTkFrame(self, fg_color="transparent")
        middle.grid(row=2, column=0, sticky="ew", padx=20, pady=(0, 12))
        middle.grid_columnconfigure(0, weight=1)
        middle.grid_columnconfigure(1, weight=1)

        # Left: Preview Card
        preview_card = ctk.CTkFrame(
            middle,
            fg_color=BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        preview_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        preview_card.grid_columnconfigure(1, weight=1)

        placeholder = _make_placeholder_thumb((192, 108))
        self._thumb_ctk_image = ctk.CTkImage(light_image=placeholder, dark_image=placeholder, size=(192, 108))
        self.thumb_label = ctk.CTkLabel(
            preview_card,
            text="",
            image=self._thumb_ctk_image,
            width=192,
            height=108,
        )
        self.thumb_label.grid(row=0, column=0, rowspan=4, padx=14, pady=14, sticky="n")

        self.preview_title = ctk.CTkLabel(
            preview_card,
            text="Nenhum link analisado",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
            justify="left",
            wraplength=230,
        )
        self.preview_title.grid(row=0, column=1, sticky="nw", padx=(0, 14), pady=(14, 4))

        self.preview_meta = ctk.CTkLabel(
            preview_card,
            text="Cole um link e clique em Analisar para ver capa, duração e resoluções.",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_MUTED,
            anchor="w",
            justify="left",
            wraplength=230,
        )
        self.preview_meta.grid(row=1, column=1, sticky="nw", padx=(0, 14), pady=(0, 4))

        self.preview_qualities = ctk.CTkLabel(
            preview_card,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color="#38BDF8",
            anchor="w",
            justify="left",
            wraplength=230,
        )
        self.preview_qualities.grid(row=2, column=1, sticky="nw", padx=(0, 14), pady=(0, 6))

        self.btn_select_playlist = ctk.CTkButton(
            preview_card,
            text="Selecionar Itens da Playlist",
            height=28,
            corner_radius=6,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._open_playlist_selector,
        )
        preview_card.bind("<Configure>", self._on_preview_resize)

        # Right: Format & Destination Card
        options_card = ctk.CTkFrame(
            middle,
            fg_color=BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        options_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        options_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            options_card,
            text="Formato",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_MUTED,
        ).grid(row=0, column=0, sticky="w", padx=(14, 10), pady=(14, 8))

        initial_mode = MODE_AUDIO_LABEL if self.config_data.media_type == "audio" else MODE_VIDEO_LABEL
        self.mode_var = ctk.StringVar(value=initial_mode)
        self.mode_segment = ctk.CTkSegmentedButton(
            options_card,
            values=[MODE_VIDEO_LABEL, MODE_AUDIO_LABEL],
            variable=self.mode_var,
            selected_color=ACCENT_PRIMARY,
            selected_hover_color=ACCENT_HOVER,
            unselected_color=BG_INPUT,
            unselected_hover_color=BTN_SECONDARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._on_mode_changed,
        )
        self.mode_segment.grid(row=0, column=1, sticky="ew", padx=(0, 14), pady=(14, 8))

        ctk.CTkLabel(
            options_card,
            text="Qualidade",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_MUTED,
        ).grid(row=1, column=0, sticky="w", padx=(14, 10), pady=6)

        self.quality_var = ctk.StringVar(value=self.config_data.video_quality_label)
        self.quality_menu = ctk.CTkOptionMenu(
            options_card,
            values=list(VIDEO_QUALITY_OPTIONS.keys()),
            variable=self.quality_var,
            fg_color=BG_INPUT,
            button_color=BTN_SECONDARY,
            button_hover_color=BTN_SECONDARY_HOVER,
            dropdown_fg_color=BG_ELEVATED,
            dropdown_hover_color=BTN_SECONDARY,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._on_quality_changed,
        )
        self.quality_menu.grid(row=1, column=1, sticky="ew", padx=(0, 14), pady=6)

        # Switches row
        switches_frame = ctk.CTkFrame(options_card, fg_color="transparent")
        switches_frame.grid(row=2, column=0, columnspan=2, sticky="ew", padx=14, pady=(6, 4))

        self.embed_var = ctk.BooleanVar(value=self.config_data.embed_metadata)
        self.embed_switch = ctk.CTkSwitch(
            switches_frame,
            text="Capa e metadados",
            variable=self.embed_var,
            progress_color=ACCENT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._save_preferences,
        )
        self.embed_switch.pack(side="left", padx=(0, 16))

        self.playlist_var = ctk.BooleanVar(value=self.config_data.download_playlist)
        self.playlist_switch = ctk.CTkSwitch(
            switches_frame,
            text="Baixar playlist inteira",
            variable=self.playlist_var,
            progress_color=ACCENT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._save_preferences,
        )
        self.playlist_switch.pack(side="left")

        # Destination folder row
        folder_frame = ctk.CTkFrame(options_card, fg_color="transparent")
        folder_frame.grid(row=3, column=0, columnspan=2, sticky="ew", padx=14, pady=(6, 14))
        folder_frame.grid_columnconfigure(0, weight=1)

        self.folder_label = ctk.CTkLabel(
            folder_frame,
            text=self._format_folder_text(self.config_data.output_dir),
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self.folder_label.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        ctk.CTkButton(
            folder_frame,
            text="Alterar Pasta...",
            width=110,
            height=28,
            corner_radius=6,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._choose_output_dir,
        ).grid(row=0, column=1)

        # ── 4. Queue & Progress List ─────────────────────────────────────────
        queue_card = ctk.CTkFrame(
            self,
            fg_color=BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        queue_card.grid(row=3, column=0, sticky="nsew", padx=20, pady=(0, 14))
        queue_card.grid_columnconfigure(0, weight=1)
        queue_card.grid_rowconfigure(1, weight=1)

        queue_header = ctk.CTkFrame(queue_card, fg_color="transparent")
        queue_header.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 6))
        queue_header.grid_columnconfigure(0, weight=1)

        self.queue_title_label = ctk.CTkLabel(
            queue_header,
            text="Fila de Downloads (0)",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        )
        self.queue_title_label.grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            queue_header,
            text="Limpar Concluídos",
            width=130,
            height=28,
            corner_radius=6,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._clear_finished_tasks,
        ).grid(row=0, column=1, padx=(0, 8))

        ctk.CTkButton(
            queue_header,
            text="Cancelar Atual",
            width=110,
            height=28,
            corner_radius=6,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            fg_color=BTN_SECONDARY,
            hover_color="#7F1D1D",
            command=self._manager.cancel_active,
        ).grid(row=0, column=2)

        self.queue_scroll = ctk.CTkScrollableFrame(
            queue_card,
            fg_color=BG_INPUT,
            corner_radius=8,
        )
        self.queue_scroll.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        self.queue_scroll.grid_columnconfigure(0, weight=1)

        self.empty_queue_label = ctk.CTkLabel(
            self.queue_scroll,
            text="Sua fila está vazia. Cole uma URL acima e clique em Baixar Agora.",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_DIM,
        )
        self.empty_queue_label.grid(row=0, column=0, pady=48)

        # ── 5. Collapsible Log Drawer ────────────────────────────────────────
        self.log_frame = ctk.CTkFrame(
            self,
            fg_color=BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        self.log_frame.grid_columnconfigure(0, weight=1)
        self.log_text = ctk.CTkTextbox(
            self.log_frame,
            height=110,
            fg_color=BG_INPUT,
            text_color=TEXT_MUTED,
            font=ctk.CTkFont(family="Consolas", size=11),
            state="disabled",
        )
        self.log_text.grid(row=0, column=0, sticky="ew", padx=10, pady=10)

    def _check_environment(self) -> None:
        ffmpeg_ok = bool(detect_ffmpeg())
        js_runtimes = detect_js_runtimes()
        js_text = ", ".join(js_runtimes.keys()) if js_runtimes else "nenhum"
        cookie_txt = self.config_data.cookie_source_label
        if ffmpeg_ok:
            self.env_label.configure(
                text=f"FFmpeg pronto  •  JS: {js_text}  •  Acesso: {cookie_txt}",
                text_color=TEXT_MUTED,
            )
        else:
            self.env_label.configure(
                text="Aviso: FFmpeg não encontrado no sistema (conversão de áudio MP3 e junção 1080p+ indisponíveis)",
                text_color="#F59E0B",
            )
            self._append_log("[aviso] FFmpeg não detectado no PATH.")

    def _format_folder_text(self, folder: str) -> str:
        if len(folder) > 48:
            return f"Pasta: ...{folder[-45:]}"
        return f"Pasta: {folder}"

    def _sync_mode_ui(self) -> None:
        is_audio = self.mode_var.get() == MODE_AUDIO_LABEL
        if is_audio:
            options = list(AUDIO_FORMAT_OPTIONS.keys())
            current = self.config_data.audio_format_label
            if current not in options:
                current = options[0]
        else:
            options = list(VIDEO_QUALITY_OPTIONS.keys())
            current = self.config_data.video_quality_label
            if current not in options:
                current = options[0]
        self.quality_menu.configure(values=options)
        self.quality_var.set(current)

    def _on_mode_changed(self, _value: str) -> None:
        self.config_data.media_type = "audio" if self.mode_var.get() == MODE_AUDIO_LABEL else "video"
        self._sync_mode_ui()
        self._save_preferences()

    def _on_quality_changed(self, value: str) -> None:
        if self.mode_var.get() == MODE_AUDIO_LABEL:
            self.config_data.audio_format_label = value
        else:
            self.config_data.video_quality_label = value
        self._save_preferences()

    def _save_preferences(self) -> None:
        self.config_data.media_type = "audio" if self.mode_var.get() == MODE_AUDIO_LABEL else "video"
        self.config_data.embed_metadata = bool(self.embed_var.get())
        self.config_data.download_playlist = bool(self.playlist_var.get())
        self.config_data.save()

    def _choose_output_dir(self) -> None:
        chosen = filedialog.askdirectory(
            title="Escolha a pasta de destino",
            initialdir=self.config_data.output_dir,
        )
        if chosen:
            self.config_data.output_dir = chosen
            self.config_data.save()
            self.folder_label.configure(text=self._format_folder_text(chosen))

    def _open_output_directory(self) -> None:
        target = Path(self.config_data.output_dir)
        target.mkdir(parents=True, exist_ok=True)
        os.startfile(str(target))

    def _paste_clipboard(self) -> None:
        try:
            text = self.clipboard_get().strip()
        except Exception:
            text = ""
        if text:
            self.url_var.set(text)
            self.url_entry.focus_set()

    def _toggle_logs(self) -> None:
        self._logs_visible = not self._logs_visible
        if self._logs_visible:
            self.log_frame.grid(row=4, column=0, sticky="ew", padx=20, pady=(0, 16))
            self.btn_toggle_logs.configure(text="Ocultar Logs")
        else:
            self.log_frame.grid_forget()
            self.btn_toggle_logs.configure(text="Logs")

    def _append_log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"[{ts}] {msg}\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _open_cookies_dialog(self) -> None:
        CookiesDialog(self, self.config_data, on_saved=self._check_environment)

    def _open_web_share_dialog(self) -> None:
        if self._share_dialog is not None and self._share_dialog.winfo_exists():
            self._share_dialog.focus()
            return
        self._share_dialog = WebShareDialog(self, self._web_server, self.config_data)

    def _open_playlist_selector(self) -> None:
        if not self._current_info or not self._current_info.entries:
            return
        PlaylistSelectorDialog(
            self,
            playlist_title=self._current_info.playlist_title or self._current_info.title,
            entries=self._current_info.entries,
            selected_indices=self._selected_playlist_indices,
            on_apply=self._on_playlist_selection_applied,
        )

    def _on_playlist_selection_applied(self, chosen: set[int]) -> None:
        self._selected_playlist_indices = chosen
        total = len(self._current_info.entries) if self._current_info else len(chosen)
        self.btn_select_playlist.configure(text=f"Itens da Playlist ({len(chosen)}/{total})")
        if chosen and not self.playlist_var.get():
            self.playlist_var.set(True)
            self._save_preferences()

    def _on_analyze_clicked(self) -> None:
        if self._is_analyzing:
            return
        try:
            url = validate_url(self.url_var.get())
        except ValueError as exc:
            messagebox.showwarning("Link inválido", str(exc))
            return

        self._is_analyzing = True
        self._selected_playlist_indices = set()
        if self.btn_select_playlist.winfo_ismapped():
            self.btn_select_playlist.grid_forget()
        self.btn_analyze.configure(state="disabled", text="Analisando...")
        self.preview_title.configure(text="Obtendo informações...")
        self.preview_meta.configure(text="Consultando metadados do YouTube...")
        self.preview_qualities.configure(text="")

        cookie_src = self.config_data.cookie_source_label
        cookie_file = self.config_data.cookie_file_path

        def worker() -> None:
            try:
                info = fetch_media_info(
                    url,
                    on_log=lambda m: self._ui_queue.put(("log", {"message": m})),
                    cookie_source_label=cookie_src,
                    cookie_file_path=cookie_file,
                )
                self._ui_queue.put(("info_loaded", info))
                if info.thumbnail_url:
                    self._fetch_thumbnail(info.thumbnail_url)
            except Exception as exc:
                self._ui_queue.put(("info_error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _fetch_thumbnail(self, thumb_url: str) -> None:
        try:
            req = urllib.request.Request(
                thumb_url,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                raw = resp.read()
            pil_img = Image.open(io.BytesIO(raw))
            rounded = _round_image(pil_img, (192, 108), radius=10)
            self._ui_queue.put(("thumb_loaded", rounded))
        except Exception:
            pass

    def _on_download_clicked(self) -> None:
        try:
            url = validate_url(self.url_var.get())
        except ValueError as exc:
            messagebox.showwarning("Link inválido", str(exc))
            return

        media_type = "audio" if self.mode_var.get() == MODE_AUDIO_LABEL else "video"
        quality_label = self.quality_var.get()

        title = url
        selected_indices: list[int] | None = None
        playlist_total: int | None = None

        is_pure_playlist, _ = is_youtube_playlist_url(url)
        download_playlist = bool(self.playlist_var.get()) or is_pure_playlist

        if self._current_info and self._current_info.url == url:
            if download_playlist and self._current_info.entries:
                if not self._selected_playlist_indices:
                    messagebox.showwarning("Seleção vazia", "Marque pelo menos um item da playlist para baixar.")
                    return
                selected_indices = sorted(self._selected_playlist_indices)
                playlist_total = len(selected_indices)
                title = self._current_info.playlist_title or self._current_info.title
            else:
                title = self._current_info.title

        task = DownloadTask(
            url=url,
            media_type=media_type,
            quality_label=quality_label,
            output_dir=self.config_data.output_dir,
            embed_metadata=bool(self.embed_var.get()),
            download_playlist=download_playlist,
            create_playlist_subfolder=self.config_data.create_playlist_subfolder,
            selected_indices=selected_indices,
            playlist_total=playlist_total,
            title=title,
            cookie_source_label=self.config_data.cookie_source_label,
            cookie_file_path=self.config_data.cookie_file_path,
        )
        self._manager.enqueue(task)

    def _enqueue_backend_event(self, event_type: str, payload: dict[str, Any]) -> None:
        self._ui_queue.put((event_type, payload))

    def _on_preview_resize(self, event: Any) -> None:
        wrap = max(140, int(event.width) - 236)
        self.preview_title.configure(wraplength=wrap)
        self.preview_meta.configure(wraplength=wrap)
        self.preview_qualities.configure(wraplength=wrap)

    def _process_ui_queue(self) -> None:
        try:
            while True:
                event_type, payload = self._ui_queue.get_nowait()
                self._handle_ui_event(event_type, payload)
        except queue.Empty:
            pass
        if not self._closing:
            self._poll_job = self.after(50, self._process_ui_queue)

    def _handle_ui_event(self, event_type: str, payload: Any) -> None:
        if event_type == "info_loaded":
            info: MediaInfo = payload
            self._current_info = info
            self._is_analyzing = False
            self.btn_analyze.configure(state="normal", text="Analisar")
            self.preview_title.configure(text=info.title)
            self.preview_meta.configure(text=f"{info.uploader}  •  {info.duration_text}")
            if info.entries:
                self._selected_playlist_indices = {e.index for e in info.entries}
                total = len(info.entries)
                self.btn_select_playlist.configure(text=f"Itens da Playlist ({total}/{total})")
                self.btn_select_playlist.grid(row=3, column=1, sticky="sw", padx=(0, 14), pady=(0, 14))
            else:
                self._selected_playlist_indices = set()
                if self.btn_select_playlist.winfo_ismapped():
                    self.btn_select_playlist.grid_forget()

            if info.is_playlist:
                self.playlist_var.set(True)
                self._save_preferences()
                self.preview_qualities.configure(
                    text=f"Playlist completa ({info.playlist_count or len(info.entries)} itens)"
                )
            elif info.is_mixed_watch_playlist:
                count_txt = f" ({len(info.entries)} itens)" if info.entries else ""
                self.preview_qualities.configure(
                    text=f"Vídeo em playlist{count_txt} — ative 'Baixar playlist inteira' se quiser todos"
                )
            elif info.available_heights:
                top = ", ".join(f"{h}p" for h in info.available_heights[:5])
                self.preview_qualities.configure(text=f"Resoluções disponíveis: {top}")
            else:
                self.preview_qualities.configure(text="Pronto para download")
            self._append_log(f"Analisado: {info.title}")

        elif event_type == "info_error":
            self._is_analyzing = False
            self.btn_analyze.configure(state="normal", text="Analisar")
            self.preview_title.configure(text="Falha ao analisar URL")
            self.preview_meta.configure(text="Verifique o link ou sua conexão e tente novamente.")
            self.preview_qualities.configure(text="")
            self._append_log(f"[erro] Análise falhou: {payload}")
            messagebox.showerror("Erro ao analisar link", str(payload))

        elif event_type == "thumb_loaded":
            pil_img: Image.Image = payload
            self._thumb_ctk_image = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(192, 108))
            self.thumb_label.configure(image=self._thumb_ctk_image)

        elif event_type == "log":
            msg = payload.get("message", "")
            if msg:
                self._append_log(msg)

        elif event_type == "task_added":
            task: DownloadTask = payload["task"]
            self._add_task_row(task)

        elif event_type in ("task_updated", "task_finished", "task_cancelled", "task_error"):
            task: DownloadTask = payload["task"]
            row = self._task_rows.get(task.task_id)
            if row:
                row.update_view(task)
            log_msg = payload.get("log_msg")
            if log_msg:
                self._append_log(log_msg)

    def _add_task_row(self, task: DownloadTask) -> None:
        if self.empty_queue_label.winfo_ismapped():
            self.empty_queue_label.grid_forget()

        row = TaskRow(
            self.queue_scroll,
            task=task,
            on_cancel=self._manager.cancel_task,
            on_open_file=self._open_downloaded_file,
            on_open_folder=self._open_task_folder,
            on_retry=self._retry_task,
            on_remove=self._remove_task_row,
        )
        self._task_rows[task.task_id] = row
        self._relayout_task_rows()

    def _relayout_task_rows(self) -> None:
        rows = list(self._task_rows.values())
        for idx, row in enumerate(reversed(rows)):
            row.grid(row=idx, column=0, sticky="ew", padx=6, pady=5)
        self.queue_title_label.configure(text=f"Fila de Downloads ({len(rows)})")
        if not rows:
            self.empty_queue_label.grid(row=0, column=0, pady=48)

    def _remove_task_row(self, task_id: str) -> None:
        row = self._task_rows.pop(task_id, None)
        if row:
            row.destroy()
        self._relayout_task_rows()

    def _clear_finished_tasks(self) -> None:
        to_remove = [
            tid
            for tid, row in self._task_rows.items()
            if row.task.status in ("Concluído", "Cancelado", "Erro")
        ]
        for tid in to_remove:
            row = self._task_rows.pop(tid, None)
            if row:
                row.destroy()
        self._relayout_task_rows()

    def _retry_task(self, old_task: DownloadTask) -> None:
        self._remove_task_row(old_task.task_id)
        new_task = DownloadTask(
            url=old_task.url,
            media_type=old_task.media_type,
            quality_label=old_task.quality_label,
            output_dir=old_task.output_dir,
            embed_metadata=old_task.embed_metadata,
            download_playlist=old_task.download_playlist,
            create_playlist_subfolder=old_task.create_playlist_subfolder,
            selected_indices=old_task.selected_indices,
            playlist_total=old_task.playlist_total,
            title=old_task.title,
            cookie_source_label=self.config_data.cookie_source_label,
            cookie_file_path=self.config_data.cookie_file_path,
        )
        self._manager.enqueue(new_task)

    def _open_downloaded_file(self, task: DownloadTask) -> None:
        path = Path(task.output_path) if task.output_path else Path(task.output_dir)
        if path.exists():
            os.startfile(str(path))
        else:
            messagebox.showinfo("Arquivo não encontrado", f"O caminho não existe mais:\n{path}")

    def _open_task_folder(self, task: DownloadTask) -> None:
        if task.output_path and Path(task.output_path).is_file():
            subprocess.Popen(["explorer", "/select,", str(Path(task.output_path))])
            return
        folder = Path(task.output_dir)
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(str(folder))

    def _on_close(self) -> None:
        self._closing = True
        if self._poll_job is not None:
            try:
                self.after_cancel(self._poll_job)
            except Exception:
                pass
        self._save_preferences()
        self._web_server.stop()
        self._manager.shutdown()
        self.destroy()


def main() -> int:
    app = TubeFlowApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
