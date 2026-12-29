from __future__ import annotations

from pathlib import Path
from tkinter import filedialog
from typing import Callable

import customtkinter as ctk

from config import COOKIE_SOURCE_OPTIONS, AppConfig
from downloader import PlaylistEntry
from server import EmbeddedWebServer, get_lan_ips, make_qr_pil_image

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


class PlaylistSelectorDialog(ctk.CTkToplevel):
    """Modal dialog allowing the user to filter and select items from a playlist."""

    def __init__(
        self,
        master: ctk.CTk,
        playlist_title: str,
        entries: list[PlaylistEntry],
        selected_indices: set[int],
        on_apply: Callable[[set[int]], None],
    ) -> None:
        super().__init__(master, fg_color=BG_WINDOW)
        self.title("Selecionar Itens da Playlist")
        self.geometry("620x540")
        self.minsize(500, 420)
        self.transient(master)
        self.grab_set()

        self._entries = entries
        self._selected = set(selected_indices)
        self._on_apply = on_apply
        self._checkbox_vars: dict[int, ctk.BooleanVar] = {}

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text=playlist_title,
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="ew")

        self.count_label = ctk.CTkLabel(
            header,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_MUTED,
        )
        self.count_label.grid(row=0, column=1, padx=(10, 0))

        toolbar = ctk.CTkFrame(self, fg_color="transparent")
        toolbar.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 8))
        toolbar.grid_columnconfigure(0, weight=1)

        self.filter_var = ctk.StringVar()
        self.filter_var.trace_add("write", lambda *_a: self._rebuild_rows())
        ctk.CTkEntry(
            toolbar,
            textvariable=self.filter_var,
            placeholder_text="Filtrar vídeos/músicas...",
            fg_color=BG_INPUT,
            border_color=BORDER_SUBTLE,
            height=34,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 8))

        ctk.CTkButton(
            toolbar,
            text="Marcar Todos",
            width=105,
            height=34,
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._select_all,
        ).grid(row=0, column=1, padx=(0, 6))

        ctk.CTkButton(
            toolbar,
            text="Limpar",
            width=76,
            height=34,
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._deselect_all,
        ).grid(row=0, column=2)

        self.scroll = ctk.CTkScrollableFrame(self, fg_color=BG_CARD, corner_radius=10)
        self.scroll.grid(row=2, column=0, sticky="nsew", padx=16, pady=(0, 12))
        self.scroll.grid_columnconfigure(0, weight=1)

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 14))
        footer.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(
            footer,
            text="Cancelar",
            width=100,
            height=36,
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self.destroy,
        ).grid(row=0, column=1, padx=(0, 8))

        ctk.CTkButton(
            footer,
            text="Confirmar Seleção",
            width=150,
            height=36,
            fg_color=ACCENT_PRIMARY,
            hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._confirm,
        ).grid(row=0, column=2)

        for entry in entries:
            self._checkbox_vars[entry.index] = ctk.BooleanVar(value=entry.index in self._selected)

        self._rebuild_rows()
        self._update_count()

    def _update_count(self) -> None:
        selected = sum(1 for v in self._checkbox_vars.values() if v.get())
        self.count_label.configure(text=f"{selected}/{len(self._entries)} selecionados")

    def _rebuild_rows(self) -> None:
        for child in self.scroll.winfo_children():
            child.destroy()

        query = self.filter_var.get().strip().lower()
        row_idx = 0
        for entry in self._entries:
            if query and query not in entry.title.lower():
                continue
            var = self._checkbox_vars[entry.index]
            cb = ctk.CTkCheckBox(
                self.scroll,
                text=f"{entry.index:02d}. {entry.title}  ({entry.duration_text})",
                variable=var,
                fg_color=ACCENT_PRIMARY,
                hover_color=ACCENT_HOVER,
                border_color=BORDER_SUBTLE,
                text_color=TEXT_PRIMARY,
                font=ctk.CTkFont(family="Segoe UI", size=12),
                command=self._update_count,
            )
            cb.grid(row=row_idx, column=0, sticky="ew", padx=8, pady=4)
            row_idx += 1

    def _select_all(self) -> None:
        query = self.filter_var.get().strip().lower()
        for entry in self._entries:
            if not query or query in entry.title.lower():
                self._checkbox_vars[entry.index].set(True)
        self._update_count()

    def _deselect_all(self) -> None:
        query = self.filter_var.get().strip().lower()
        for entry in self._entries:
            if not query or query in entry.title.lower():
                self._checkbox_vars[entry.index].set(False)
        self._update_count()

    def _confirm(self) -> None:
        chosen = {idx for idx, var in self._checkbox_vars.items() if var.get()}
        self._on_apply(chosen)
        self.destroy()


class CookiesDialog(ctk.CTkToplevel):
    """Configure optional browser cookies or cookies.txt for YouTube anti-bot checks or private lists."""

    def __init__(
        self,
        master: ctk.CTk,
        config_data: AppConfig,
        on_saved: Callable[[], None],
    ) -> None:
        super().__init__(master, fg_color=BG_WINDOW)
        self.title("Cookies / Sessão do YouTube")
        self.geometry("540x380")
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()

        self._config_data = config_data
        self._on_saved = on_saved
        self.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self,
            text="Autenticação Opcional do YouTube",
            font=ctk.CTkFont(family="Segoe UI", size=17, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, padx=20, pady=(16, 4), sticky="w")

        ctk.CTkLabel(
            self,
            text=(
                "Vídeos públicos normalmente funcionam sem login.\n"
                "Se o YouTube pedir verificação anti-bot ('Sign in to confirm you're not a bot'),\n"
                "conecte pela extensão ('Conectar Sessão YT') ou selecione um cookies.txt."
            ),
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_MUTED,
            justify="left",
        ).grid(row=1, column=0, padx=20, pady=(0, 14), sticky="w")

        card = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER_SUBTLE)
        card.grid(row=2, column=0, padx=20, pady=(0, 14), sticky="ew")
        card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            card,
            text="Fonte:",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_MUTED,
        ).grid(row=0, column=0, padx=(14, 10), pady=(14, 10), sticky="w")

        self.source_var = ctk.StringVar(value=config_data.cookie_source_label)
        ctk.CTkOptionMenu(
            card,
            values=list(COOKIE_SOURCE_OPTIONS.keys()),
            variable=self.source_var,
            fg_color=BG_INPUT,
            button_color=BTN_SECONDARY,
            button_hover_color=BTN_SECONDARY_HOVER,
            command=lambda _v: self._sync_file_row(),
        ).grid(row=0, column=1, columnspan=2, padx=(0, 14), pady=(14, 10), sticky="ew")

        ctk.CTkLabel(
            card,
            text="Arquivo:",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_MUTED,
        ).grid(row=1, column=0, padx=(14, 10), pady=(0, 14), sticky="w")

        self.file_var = ctk.StringVar(value=config_data.cookie_file_path)
        self.file_entry = ctk.CTkEntry(
            card,
            textvariable=self.file_var,
            placeholder_text="Caminho para cookies.txt (formato Netscape)...",
            fg_color=BG_INPUT,
            border_color=BORDER_SUBTLE,
        )
        self.file_entry.grid(row=1, column=1, padx=(0, 8), pady=(0, 14), sticky="ew")

        self.browse_btn = ctk.CTkButton(
            card,
            text="Selecionar...",
            width=105,
            height=30,
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._choose_cookie_file,
        )
        self.browse_btn.grid(row=1, column=2, padx=(0, 14), pady=(0, 14))

        ctk.CTkLabel(
            self,
            text="Dica: pela extensão FlowDownloader no Chrome, clique em 'Conectar Sessão YT' sem precisar exportar arquivos.",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
            wraplength=500,
            justify="left",
        ).grid(row=3, column=0, padx=20, pady=(0, 14), sticky="w")

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=4, column=0, padx=20, pady=(0, 16), sticky="e")

        ctk.CTkButton(
            footer,
            text="Cancelar",
            width=100,
            height=34,
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self.destroy,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            footer,
            text="Salvar",
            width=110,
            height=34,
            fg_color=ACCENT_PRIMARY,
            hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._save,
        ).pack(side="left")

        self._sync_file_row()

    def _sync_file_row(self) -> None:
        is_file = COOKIE_SOURCE_OPTIONS.get(self.source_var.get()) == "file"
        state = "normal" if is_file else "disabled"
        self.file_entry.configure(state=state)
        self.browse_btn.configure(state=state)

    def _choose_cookie_file(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Selecionar arquivo cookies.txt",
            filetypes=[("Cookies Netscape", "*.txt"), ("Todos os arquivos", "*.*")],
        )
        if chosen:
            self.file_var.set(chosen)
            self.source_var.set("Arquivo cookies.txt")
            self._sync_file_row()

    def _save(self) -> None:
        self._config_data.cookie_source_label = self.source_var.get()
        self._config_data.cookie_file_path = str(Path(self.file_var.get().strip())) if self.file_var.get().strip() else ""
        self._config_data.save()
        self._on_saved()
        self.destroy()


class WebShareDialog(ctk.CTkToplevel):
    """Modal window to start/stop the LAN Web/PWA server and display QR code for Android/other PCs."""

    def __init__(
        self,
        master: ctk.CTk,
        web_server: EmbeddedWebServer,
        config_data: AppConfig,
    ) -> None:
        super().__init__(master, fg_color=BG_WINDOW)
        self.title("Acessar no Android e Outros Computadores")
        self.geometry("500x600")
        self.resizable(False, False)
        self.transient(master)

        self._web_server = web_server
        self._config_data = config_data
        self._qr_ctk_image: ctk.CTkImage | None = None
        self._active_url = ""

        self.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self,
            text="Modo Celular (Android) & Navegador",
            font=ctk.CTkFont(family="Segoe UI", size=17, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, pady=(16, 4), padx=20)

        ctk.CTkLabel(
            self,
            text=(
                "Escaneie o QR Code no Android ou abra o endereço abaixo no navegador\n"
                "de outro computador na mesma rede Wi-Fi (sem instalar nada)."
            ),
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_MUTED,
            justify="center",
        ).grid(row=1, column=0, pady=(0, 12), padx=20)

        qr_card = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER_SUBTLE)
        qr_card.grid(row=2, column=0, padx=24, pady=(0, 12), sticky="ew")
        qr_card.grid_columnconfigure(0, weight=1)

        self.qr_label = ctk.CTkLabel(qr_card, text="Iniciando servidor...", width=220, height=220)
        self.qr_label.grid(row=0, column=0, pady=(16, 10))

        self.url_entry = ctk.CTkEntry(
            qr_card,
            fg_color=BG_INPUT,
            border_color=BORDER_SUBTLE,
            text_color=TEXT_PRIMARY,
            justify="center",
            font=ctk.CTkFont(family="Consolas", size=13, weight="bold"),
        )
        self.url_entry.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 10))

        btn_row = ctk.CTkFrame(qr_card, fg_color="transparent")
        btn_row.grid(row=2, column=0, pady=(0, 14))

        ctk.CTkButton(
            btn_row,
            text="Copiar Link",
            width=120,
            height=34,
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._copy_url,
        ).pack(side="left", padx=6)

        self.toggle_btn = ctk.CTkButton(
            btn_row,
            text="Parar Servidor",
            width=130,
            height=34,
            fg_color=ACCENT_PRIMARY,
            hover_color=ACCENT_HOVER,
            command=self._toggle_server,
        )
        self.toggle_btn.pack(side="left", padx=6)

        # PIN settings card
        pin_card = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER_SUBTLE)
        pin_card.grid(row=3, column=0, padx=24, pady=(0, 12), sticky="ew")
        pin_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            pin_card,
            text="PIN opcional:",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_MUTED,
        ).grid(row=0, column=0, padx=(14, 8), pady=12)

        self.pin_var = ctk.StringVar(value=self._config_data.server_pin)
        ctk.CTkEntry(
            pin_card,
            textvariable=self.pin_var,
            placeholder_text="Vazio = acesso livre na rede",
            fg_color=BG_INPUT,
            border_color=BORDER_SUBTLE,
            height=34,
        ).grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=12)

        ctk.CTkButton(
            pin_card,
            text="Salvar PIN",
            width=96,
            height=34,
            fg_color=BTN_SECONDARY,
            hover_color=BTN_SECONDARY_HOVER,
            command=self._save_pin,
        ).grid(row=0, column=2, padx=(0, 14), pady=12)

        self.status_label = ctk.CTkLabel(
            self,
            text="Dica no Android: abra no Chrome e toque em 'Instalar aplicativo' para usar como app.",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
            wraplength=440,
            justify="center",
        )
        self.status_label.grid(row=4, column=0, padx=20, pady=(0, 14))

        if not self._web_server.is_running:
            self._web_server.start(self._config_data.server_port)
        self._refresh_state()

    def _refresh_state(self) -> None:
        running = self._web_server.is_running
        if running:
            ips = get_lan_ips()
            host = ips[0] if ips else "127.0.0.1"
            self._active_url = f"http://{host}:{self._web_server.port}"
            qr_img = make_qr_pil_image(self._active_url, size_px=210)
            self._qr_ctk_image = ctk.CTkImage(light_image=qr_img, dark_image=qr_img, size=(210, 210))
            self.qr_label.configure(image=self._qr_ctk_image, text="")
            self.url_entry.configure(state="normal")
            self.url_entry.delete(0, "end")
            self.url_entry.insert(0, self._active_url)
            self.url_entry.configure(state="readonly")
            self.toggle_btn.configure(text="Parar Servidor", fg_color=ACCENT_PRIMARY, hover_color=ACCENT_HOVER)
        else:
            self._active_url = ""
            self.qr_label.configure(image=None, text=self._web_server.last_error or "Servidor desligado")
            self.url_entry.configure(state="normal")
            self.url_entry.delete(0, "end")
            self.url_entry.insert(0, "Servidor parado")
            self.url_entry.configure(state="readonly")
            self.toggle_btn.configure(text="Iniciar Servidor", fg_color="#166534", hover_color="#15803D")

    def _toggle_server(self) -> None:
        if self._web_server.is_running:
            self._web_server.stop()
        else:
            self._web_server.start(self._config_data.server_port)
        self._refresh_state()

    def _copy_url(self) -> None:
        if not self._active_url:
            return
        self.clipboard_clear()
        self.clipboard_append(self._active_url)
        self.status_label.configure(text=f"Link copiado: {self._active_url}", text_color="#22C55E")

    def _save_pin(self) -> None:
        self._config_data.server_pin = self.pin_var.get().strip()
        self._config_data.save()
        msg = "PIN salvo e aplicado imediatamente." if self._config_data.server_pin else "PIN removido (acesso livre na rede)."
        self.status_label.configure(text=msg, text_color="#38BDF8")
