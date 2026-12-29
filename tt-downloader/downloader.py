from __future__ import annotations

import os
import queue
import re
import shutil
import threading
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadCancelled, DownloadError

from config import (
    APP_DIR,
    AUDIO_FORMAT_OPTIONS,
    COOKIE_SOURCE_OPTIONS,
    RESOURCE_DIR,
    VIDEO_QUALITY_OPTIONS,
)

TIKTOK_SHORT_HOSTS = {"vm.tiktok.com", "vt.tiktok.com"}
TIKTOK_MAIN_HOSTS = {"tiktok.com", "www.tiktok.com", "m.tiktok.com", "tiktokv.com", "www.tiktokv.com"}

TRACKING_QUERY_KEYS = {
    "_r",
    "_t",
    "is_from_webapp",
    "sender_device",
    "sender_web_id",
    "web_id",
    "refer",
    "lang",
    "enter_from",
    "u_code",
    "checksum",
}

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
}


def _candidate_tool_dirs() -> list[Path]:
    dirs: list[Path] = []
    for base in (APP_DIR, RESOURCE_DIR):
        tools_dir = base / "tools"
        if tools_dir not in dirs:
            dirs.append(tools_dir)
        if base not in dirs:
            dirs.append(base)
    return dirs


def detect_ffmpeg() -> str | None:
    """Locate ffmpeg executable in bundled tools/, PATH, or standard Windows install paths."""
    exe_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    for tool_dir in _candidate_tool_dirs():
        local = tool_dir / exe_name
        if local.is_file():
            return str(local)

    found = shutil.which("ffmpeg")
    if found:
        return found

    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "")
        candidates = [
            Path(local_app) / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe",
            Path("C:/ffmpeg/bin/ffmpeg.exe"),
            Path("C:/Program Files/ffmpeg/bin/ffmpeg.exe"),
        ]
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
    return None


def is_tiktok_host(netloc: str) -> bool:
    host = netloc.split(":")[0].lower()
    return host in TIKTOK_SHORT_HOSTS or host in TIKTOK_MAIN_HOSTS or host.endswith(".tiktok.com")


def normalize_tiktok_url(raw_url: str) -> str:
    """Validate and canonicalize a TikTok video, shortlink, profile, sound, or collection URL."""
    url = raw_url.strip()
    if not url:
        raise ValueError("Cole um link do TikTok antes de continuar.")
    if url.startswith(("tiktok.com/", "www.tiktok.com/", "m.tiktok.com/", "vm.tiktok.com/", "vt.tiktok.com/")):
        url = f"https://{url}"

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL inválida. Use um link completo do TikTok começando com https://")

    host = parsed.netloc.split(":")[0].lower()
    if not is_tiktok_host(parsed.netloc):
        raise ValueError("Este aplicativo aceita links do TikTok (vídeos, links curtos vm/vt, perfis ou sons).")

    target_host = host if host in TIKTOK_SHORT_HOSTS else "www.tiktok.com"
    qs = parse_qs(parsed.query, keep_blank_values=False)
    filtered_qs = {k: v for k, v in qs.items() if k.lower() not in TRACKING_QUERY_KEYS}
    new_query = urlencode(filtered_qs, doseq=True)
    clean_path = parsed.path or "/"
    return urlunparse(("https", target_host, clean_path, "", new_query, ""))


def classify_tiktok_url(url: str) -> str:
    """Classify TikTok URL as video, shortlink, profile, collection, sound, tag, photo, or live."""
    parsed = urlparse(url)
    host = parsed.netloc.split(":")[0].lower()
    path = parsed.path.lower().strip("/")
    parts = [p for p in path.split("/") if p]

    if host in TIKTOK_SHORT_HOSTS or (parts and parts[0] == "t"):
        return "shortlink"
    if "video" in parts:
        return "video"
    if "photo" in parts:
        return "photo"
    if "live" in parts:
        return "live"
    if "collection" in parts:
        return "collection"
    if parts and parts[0] == "music":
        return "sound"
    if parts and parts[0] == "tag":
        return "tag"
    if parts and parts[0].startswith("@"):
        return "profile"
    return "video"


def compress_indices_to_playlist_items(indices: list[int]) -> str:
    unique = sorted({int(i) for i in indices if int(i) > 0})
    if not unique:
        return ""
    ranges: list[str] = []
    start = prev = unique[0]
    for idx in unique[1:]:
        if idx == prev + 1:
            prev = idx
        else:
            ranges.append(f"{start}-{prev}" if start != prev else str(start))
            start = prev = idx
    ranges.append(f"{start}-{prev}" if start != prev else str(start))
    return ",".join(ranges)


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(". ")
    return cleaned or "tiktok_media"


def format_duration(seconds: float | int | None) -> str:
    if seconds is None:
        return "--:--"
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_bytes(num_bytes: float | int | None) -> str:
    if not num_bytes or num_bytes <= 0:
        return "--"
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024.0 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return "--"


def format_speed(speed_bps: float | int | None) -> str:
    if not speed_bps or speed_bps <= 0:
        return "--"
    return f"{format_bytes(speed_bps)}/s"


def format_eta(seconds: float | int | None) -> str:
    if seconds is None or seconds < 0:
        return "--"
    total = int(seconds)
    mins, secs = divmod(total, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}h {mins:02d}m"
    if mins > 0:
        return f"{mins}m {secs:02d}s"
    return f"{secs}s"


def translate_tiktok_error(raw_msg: str) -> str:
    clean_msg = re.sub(r"\x1b\[[0-9;]*m", "", raw_msg).strip()
    lower = clean_msg.lower()
    if "/photo/" in lower and "unsupported url" in lower:
        return "Esta publicação é um carrossel de fotos do TikTok (apenas vídeos são suportados)."
    if "unsupported url" in lower:
        return "Link do TikTok não suportado. Use links de vídeo, perfil (@usuario), som ou link curto vm.tiktok."
    if "private" in lower or "login" in lower or "registered users" in lower:
        return "Este vídeo do TikTok é privado ou exige conta logada. Configure cookies em Cookies / Login se tiver acesso."
    if "captcha" in lower or "blocked" in lower or "sigi_state" in lower:
        return "O TikTok bloqueou temporariamente a requisição. Tente novamente em instantes ou configure cookies."
    if "dpapi" in lower or "could not copy" in lower or "failed to decrypt" in lower:
        return "O navegador bloqueou a leitura direta dos cookies. Use 'Arquivo cookies.txt' ou o Firefox."
    return clean_msg or "Erro desconhecido ao processar link do TikTok."


@dataclass
class CollectionEntry:
    index: int
    media_id: str
    title: str
    url: str
    duration_text: str
    uploader: str = ""


@dataclass
class MediaInfo:
    url: str
    kind: str  # "video" | "shortlink" | "profile" | "collection" | "sound" | "tag" | "live" | "photo"
    title: str
    uploader: str
    duration_text: str
    thumbnail_url: str | None = None
    is_collection: bool = False
    item_count: int | None = None
    available_heights: list[int] = field(default_factory=list)
    entries: list[CollectionEntry] = field(default_factory=list)


@dataclass
class DownloadTask:
    url: str
    media_type: str  # "video" | "audio"
    quality_label: str
    output_dir: str
    cookie_source_label: str = "Nenhum (Público)"
    cookie_file_path: str = ""
    embed_metadata: bool = True
    create_collection_subfolder: bool = True
    selected_indices: list[int] | None = None
    collection_total: int | None = None
    profile_limit: int = 20
    title: str = ""
    kind: str = "video"
    task_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    status: str = "Na fila"
    progress: float = 0.0
    speed_text: str = "--"
    eta_text: str = "--"
    size_text: str = "--"
    item_label: str = ""
    output_path: str | None = None
    downloaded_files: list[str] = field(default_factory=list)
    zip_path: str | None = None
    error_message: str | None = None


class _QuietLogger:
    def __init__(self, on_log: Callable[[str], None] | None = None) -> None:
        self._on_log = on_log

    def debug(self, msg: str) -> None:
        pass

    def info(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        if self._on_log and msg:
            clean = re.sub(r"\x1b\[[0-9;]*m", "", msg).strip()
            self._on_log(f"[aviso] {clean}")

    def error(self, msg: str) -> None:
        if self._on_log and msg:
            clean = re.sub(r"\x1b\[[0-9;]*m", "", msg).strip()
            self._on_log(f"[erro] {clean}")


def _apply_cookie_options(opts: dict[str, Any], cookie_source_label: str, cookie_file_path: str) -> None:
    mode = COOKIE_SOURCE_OPTIONS.get(cookie_source_label, "none")
    if mode == "file":
        path = Path(cookie_file_path.strip()) if cookie_file_path else None
        if not path or not path.is_file():
            raise ValueError("Arquivo cookies.txt não encontrado. Selecione o arquivo em Cookies / Login.")
        opts["cookiefile"] = str(path)
    elif mode in ("firefox", "chrome", "edge", "brave"):
        opts["cookiesfrombrowser"] = (mode,)


def fetch_tiktok_info(
    url: str,
    cookie_source_label: str = "Nenhum (Público)",
    cookie_file_path: str = "",
    profile_limit: int = 20,
    on_log: Callable[[str], None] | None = None,
) -> MediaInfo:
    """Fetch metadata for a TikTok video, shortlink, profile, sound, tag, or collection."""
    clean_url = normalize_tiktok_url(url)
    kind = classify_tiktok_url(clean_url)
    is_list_kind = kind in ("profile", "collection", "sound", "tag")

    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "ignoreerrors": is_list_kind,
        "extract_flat": "in_playlist" if is_list_kind else False,
        "logger": _QuietLogger(on_log),
        "socket_timeout": 20,
        "http_headers": BROWSER_HEADERS,
    }
    if is_list_kind:
        opts["playlist_items"] = f"1-{max(1, profile_limit)}"

    _apply_cookie_options(opts, cookie_source_label, cookie_file_path)

    try:
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(clean_url, download=False)
    except Exception as exc:
        raise RuntimeError(translate_tiktok_error(str(exc))) from exc

    if not info:
        raise RuntimeError("Não foi possível obter informações deste link do TikTok.")

    if info.get("_type") == "playlist" or "entries" in info:
        raw_entries = [e for e in (info.get("entries") or []) if isinstance(e, dict)]
        entries: list[CollectionEntry] = []
        first_thumb = info.get("thumbnail")

        for idx, entry in enumerate(raw_entries, start=1):
            vid_id = str(entry.get("id") or f"item_{idx}")
            title = str(entry.get("title") or entry.get("description") or f"Vídeo {idx}").strip()
            if len(title) > 100:
                title = title[:97] + "..."
            entry_url = str(entry.get("webpage_url") or entry.get("url") or clean_url)
            if not first_thumb:
                thumbs = entry.get("thumbnails") or []
                first_thumb = entry.get("thumbnail") or (thumbs[-1].get("url") if thumbs else None)
            entries.append(
                CollectionEntry(
                    index=idx,
                    media_id=vid_id,
                    title=title,
                    url=entry_url,
                    duration_text=format_duration(entry.get("duration")),
                    uploader=str(entry.get("uploader") or entry.get("channel") or ""),
                )
            )

        uploader = str(info.get("uploader") or info.get("channel") or info.get("id") or "TikTok")
        title = str(info.get("title") or f"@{uploader} ({len(entries)} vídeos)").strip()
        if len(title) > 120:
            title = title[:117] + "..."
        return MediaInfo(
            url=clean_url,
            kind=kind,
            title=title,
            uploader=uploader,
            duration_text=f"{len(entries)} vídeos",
            thumbnail_url=first_thumb,
            is_collection=True,
            item_count=len(entries),
            available_heights=[],
            entries=entries,
        )

    heights_set: set[int] = set()
    for fmt in info.get("formats") or []:
        h = fmt.get("height")
        vcodec = fmt.get("vcodec")
        if isinstance(h, int) and h > 0 and vcodec not in (None, "none", "bytevc2"):
            heights_set.add(h)

    thumb = info.get("thumbnail")
    if not thumb:
        thumbs = info.get("thumbnails") or []
        if thumbs:
            thumb = thumbs[-1].get("url")

    uploader = str(info.get("uploader") or info.get("creator") or info.get("channel") or "TikTok")
    raw_title = str(info.get("title") or info.get("description") or f"TikTok de @{uploader}").strip()
    if len(raw_title) > 120:
        raw_title = raw_title[:117] + "..."

    return MediaInfo(
        url=str(info.get("webpage_url") or clean_url),
        kind=kind,
        title=raw_title,
        uploader=uploader,
        duration_text=format_duration(info.get("duration")),
        thumbnail_url=thumb,
        is_collection=False,
        item_count=1,
        available_heights=sorted(heights_set, reverse=True),
        entries=[],
    )


def build_ydl_options(
    task: DownloadTask,
    progress_hook: Callable[[dict[str, Any]], None],
    postprocessor_hook: Callable[[dict[str, Any]], None],
    on_log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Construct yt-dlp options for TikTok no-watermark video or audio extraction."""
    out_dir = Path(task.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    is_multi = (
        bool(task.selected_indices)
        or (task.collection_total or 0) > 1
        or task.kind in ("profile", "collection", "sound", "tag")
    )
    if is_multi and task.create_collection_subfolder:
        outtmpl = str(
            out_dir
            / "%(uploader|tiktok)s - %(playlist_title|tiktok).60B [%(playlist_id|tt)s]"
            / "%(playlist_index|01)02d - %(id)s.%(ext)s"
        )
    else:
        outtmpl = str(out_dir / "%(uploader|tiktok)s - %(title).90B [%(id)s].%(ext)s")

    opts: dict[str, Any] = {
        "outtmpl": outtmpl,
        "windowsfilenames": True,
        "ignoreerrors": "only_download" if is_multi else False,
        "continuedl": True,
        "retries": 5,
        "fragment_retries": 5,
        "socket_timeout": 30,
        "quiet": True,
        "no_warnings": False,
        "noprogress": True,
        "http_headers": BROWSER_HEADERS,
        "progress_hooks": [progress_hook],
        "postprocessor_hooks": [postprocessor_hook],
        "logger": _QuietLogger(on_log),
    }

    _apply_cookie_options(opts, task.cookie_source_label, task.cookie_file_path)

    if task.selected_indices:
        items_str = compress_indices_to_playlist_items(task.selected_indices)
        if items_str:
            opts["playlist_items"] = items_str
    elif task.kind in ("profile", "collection", "sound", "tag"):
        opts["playlist_items"] = f"1-{max(1, task.profile_limit)}"

    ffmpeg_path = detect_ffmpeg()
    if ffmpeg_path:
        opts["ffmpeg_location"] = ffmpeg_path

    if task.media_type == "audio":
        audio_spec = AUDIO_FORMAT_OPTIONS.get(task.quality_label, AUDIO_FORMAT_OPTIONS["MP3 (320 kbps)"])
        codec = audio_spec["codec"]
        quality = audio_spec["quality"]

        opts["format"] = "bestaudio/best"
        postprocessors: list[dict[str, Any]] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": codec,
                "preferredquality": quality,
            }
        ]
        if task.embed_metadata:
            postprocessors.append({"key": "FFmpegMetadata", "add_metadata": True})
            if codec in ("mp3", "m4a"):
                opts["writethumbnail"] = True
                postprocessors.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})
        opts["postprocessors"] = postprocessors
    else:
        quality_mode = VIDEO_QUALITY_OPTIONS.get(task.quality_label, "no_wm_best")
        if quality_mode == "no_wm_h264":
            fmt_str = (
                "best[format_note!*=watermarked][vcodec^=h264]/"
                "best[format_note!*=watermarked][vcodec^=avc1]/"
                "best[format_note!*=watermarked][vcodec!=bytevc2]/"
                "best"
            )
        elif quality_mode == "no_wm_720":
            fmt_str = (
                "best[format_note!*=watermarked][height<=720][vcodec!=bytevc2]/"
                "best[format_note!*=watermarked][vcodec!=bytevc2]/"
                "best"
            )
        elif quality_mode == "watermarked":
            fmt_str = "download/download_addr/best[format_note*=watermarked]/best"
        else:
            fmt_str = (
                "best[format_note!*=watermarked][vcodec!=bytevc2]/"
                "bestvideo[format_note!*=watermarked][vcodec!=bytevc2]+bestaudio/"
                "best[vcodec!=bytevc2]/best"
            )
        opts["format"] = fmt_str
        opts["merge_output_format"] = "mp4"
        if task.embed_metadata:
            opts["postprocessors"] = [{"key": "FFmpegMetadata", "add_metadata": True}]

    return opts


def create_task_zip(task: DownloadTask, zip_dest_dir: Path) -> Path | None:
    existing = [Path(p) for p in task.downloaded_files if Path(p).is_file()]
    if not existing:
        return None
    zip_dest_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(task.title or f"tiktok_{task.task_id}")
    if len(safe_name) > 60:
        safe_name = safe_name[:60].strip(" _-")
    zip_file = zip_dest_dir / f"{safe_name}_{task.task_id}.zip"
    with zipfile.ZipFile(zip_file, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in existing:
            zf.write(file_path, arcname=file_path.name)
    task.zip_path = str(zip_file)
    return zip_file


class DownloadManager:
    """Sequential background download queue with cancellation and partial-file cleanup."""

    def __init__(self, on_event: Callable[[str, dict[str, Any]], None]) -> None:
        self._on_event = on_event
        self._queue: queue.Queue[DownloadTask | None] = queue.Queue()
        self._tasks: dict[str, DownloadTask] = {}
        self._cancelled_ids: set[str] = set()
        self._active_task_id: str | None = None
        self._active_cancel_event = threading.Event()
        self._shutdown_event = threading.Event()
        self._lock = threading.Lock()
        self._worker = threading.Thread(target=self._worker_loop, name="TikFlowWorker", daemon=True)
        self._worker.start()

    def get_task(self, task_id: str) -> DownloadTask | None:
        with self._lock:
            return self._tasks.get(task_id)

    def list_tasks(self) -> list[DownloadTask]:
        with self._lock:
            return list(self._tasks.values())

    def enqueue(self, task: DownloadTask) -> DownloadTask:
        with self._lock:
            self._tasks[task.task_id] = task
        self._queue.put(task)
        self._emit("task_added", task)
        return task

    def cancel_task(self, task_id: str) -> None:
        with self._lock:
            self._cancelled_ids.add(task_id)
            if self._active_task_id == task_id:
                self._active_cancel_event.set()
            task = self._tasks.get(task_id)
            if task and task.status == "Na fila":
                task.status = "Cancelado"
                self._emit("task_updated", task)

    def cancel_active(self) -> None:
        with self._lock:
            if self._active_task_id:
                self._cancelled_ids.add(self._active_task_id)
                self._active_cancel_event.set()

    def shutdown(self) -> None:
        self._shutdown_event.set()
        self.cancel_active()
        self._queue.put(None)

    def _emit(self, event_type: str, task: DownloadTask, log_msg: str | None = None) -> None:
        self._on_event(
            event_type,
            {
                "task_id": task.task_id,
                "status": task.status,
                "progress": task.progress,
                "speed_text": task.speed_text,
                "eta_text": task.eta_text,
                "size_text": task.size_text,
                "item_label": task.item_label,
                "title": task.title,
                "output_path": task.output_path,
                "downloaded_files": list(task.downloaded_files),
                "error_message": task.error_message,
                "task": task,
                "log_msg": log_msg,
            },
        )

    def _emit_log(self, msg: str) -> None:
        self._on_event("log", {"message": msg})

    def _cleanup_partial_files(self, paths: set[Path]) -> None:
        for base in paths:
            for suffix in (".part", ".ytdl", ".temp"):
                candidate = Path(f"{base}{suffix}")
                if candidate.is_file():
                    try:
                        candidate.unlink()
                    except OSError:
                        pass
            if base.is_file() and base.name.endswith((".part", ".ytdl", ".temp")):
                try:
                    base.unlink()
                except OSError:
                    pass

    def _worker_loop(self) -> None:
        while not self._shutdown_event.is_set():
            task = self._queue.get()
            if task is None:
                self._queue.task_done()
                break

            with self._lock:
                if task.task_id in self._cancelled_ids:
                    task.status = "Cancelado"
                    self._emit("task_updated", task)
                    self._queue.task_done()
                    continue
                self._active_task_id = task.task_id
                self._active_cancel_event.clear()

            self._run_task(task)

            with self._lock:
                self._active_task_id = None
                self._active_cancel_event.clear()
            self._queue.task_done()

    def _run_task(self, task: DownloadTask) -> None:
        touched_paths: set[Path] = set()
        candidate_files: list[str] = []
        completed_item_keys: set[str] = set()
        last_item_key: str | None = None
        last_final_path: str | None = None

        total_items = len(task.selected_indices) if task.selected_indices else (task.collection_total or 1)
        is_multi = total_items > 1 or task.kind in ("profile", "collection", "sound", "tag")

        task.status = "Iniciando..."
        task.progress = 0.0
        task.error_message = None
        task.downloaded_files = []
        self._emit("task_updated", task, f"Iniciando download do TikTok: {task.title or task.url}")

        def check_cancelled() -> None:
            if self._shutdown_event.is_set() or self._active_cancel_event.is_set():
                raise DownloadCancelled("Download cancelado pelo usuário.")

        def _register_file(filepath: str | None) -> None:
            nonlocal last_final_path
            if not filepath:
                return
            last_final_path = filepath
            if filepath not in candidate_files:
                candidate_files.append(filepath)

        def progress_hook(data: dict[str, Any]) -> None:
            nonlocal last_item_key, total_items, is_multi
            check_cancelled()

            info = data.get("info_dict") or {}
            title = info.get("title")
            if title and (not task.title or task.title == task.url):
                task.title = str(title)[:120]

            p_idx = info.get("playlist_index")
            p_count = info.get("n_entries") or info.get("playlist_count")
            if not task.selected_indices and isinstance(p_count, int) and p_count > 1:
                total_items = p_count
                is_multi = True

            item_key = str(info.get("id") or p_idx or "single")
            if last_item_key and item_key != last_item_key and last_item_key not in completed_item_keys:
                completed_item_keys.add(last_item_key)
            last_item_key = item_key

            if is_multi:
                pos = len(completed_item_keys) + (0 if item_key in completed_item_keys else 1)
                if total_items > 1:
                    task.item_label = f"{min(pos, total_items)}/{total_items}"
                elif p_idx:
                    task.item_label = f"#{p_idx}"

            filename = data.get("filename")
            if filename:
                touched_paths.add(Path(filename))
            tmpfilename = data.get("tmpfilename")
            if tmpfilename:
                touched_paths.add(Path(tmpfilename))

            status = data.get("status")
            if status == "downloading":
                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                downloaded = data.get("downloaded_bytes") or 0
                if total > 0:
                    item_pct = min(0.98, max(0.0, downloaded / total))
                    task.size_text = f"{format_bytes(downloaded)} / {format_bytes(total)}"
                else:
                    item_pct = 0.0
                    task.size_text = format_bytes(downloaded)

                if is_multi and total_items > 1:
                    task.progress = min(0.99, (len(completed_item_keys) + item_pct) / total_items)
                else:
                    task.progress = min(0.99, item_pct)

                task.speed_text = format_speed(data.get("speed"))
                task.eta_text = format_eta(data.get("eta"))
                task.status = "Baixando"
                self._emit("task_updated", task)
            elif status == "finished":
                if is_multi and total_items > 1:
                    task.progress = min(0.99, (len(completed_item_keys) + 0.99) / total_items)
                else:
                    task.progress = 0.99
                task.speed_text = "--"
                task.eta_text = "0s"
                task.status = "Convertendo"
                _register_file(filename)
                self._emit("task_updated", task)

        def postprocessor_hook(data: dict[str, Any]) -> None:
            check_cancelled()
            status = data.get("status")
            info = data.get("info_dict") or {}
            filepath = info.get("filepath") or info.get("_filename")
            if filepath:
                _register_file(filepath)
            if status in ("started", "processing"):
                task.status = "Convertendo"
                self._emit("task_updated", task)
            elif status == "finished":
                item_key = str(info.get("id") or info.get("playlist_index") or "")
                if item_key and is_multi:
                    completed_item_keys.add(item_key)
                if filepath:
                    _register_file(filepath)

        try:
            clean_url = normalize_tiktok_url(task.url)
            task.url = clean_url
            task.kind = classify_tiktok_url(clean_url)

            opts = build_ydl_options(
                task=task,
                progress_hook=progress_hook,
                postprocessor_hook=postprocessor_hook,
                on_log=self._emit_log,
            )

            if task.media_type == "audio" and not opts.get("ffmpeg_location"):
                raise RuntimeError("FFmpeg não encontrado. Instale o FFmpeg para extrair áudio MP3/M4A.")

            with YoutubeDL(opts) as ydl:
                info = ydl.extract_info(clean_url, download=True)
                if info and not task.title:
                    task.title = str(info.get("title") or clean_url)[:120]
                if info and "entries" not in info and not last_final_path:
                    try:
                        prepared = ydl.prepare_filename(info)
                        if task.media_type == "audio":
                            ext = AUDIO_FORMAT_OPTIONS.get(task.quality_label, {}).get("ext", "mp3")
                            _register_file(str(Path(prepared).with_suffix(f".{ext}")))
                        else:
                            mp4_candidate = Path(prepared).with_suffix(".mp4")
                            _register_file(str(mp4_candidate if mp4_candidate.exists() else prepared))
                    except Exception:
                        pass

            check_cancelled()

            media_exts = {".mp4", ".mkv", ".webm", ".mp3", ".m4a", ".wav"}
            existing_outputs: list[str] = []
            for p_str in candidate_files:
                p = Path(p_str)
                if p.is_file() and p.suffix.lower() in media_exts and str(p) not in existing_outputs:
                    existing_outputs.append(str(p))

            if task.media_type == "audio":
                target_ext = "." + AUDIO_FORMAT_OPTIONS.get(task.quality_label, {}).get("ext", "mp3")
                for p_str in list(candidate_files):
                    converted = Path(p_str).with_suffix(target_ext)
                    if converted.is_file() and str(converted) not in existing_outputs:
                        existing_outputs.append(str(converted))
                filtered = [p for p in existing_outputs if Path(p).suffix.lower() == target_ext]
                if filtered:
                    existing_outputs = filtered
            else:
                for p_str in list(candidate_files):
                    merged = Path(p_str).with_suffix(".mp4")
                    if merged.is_file() and str(merged) not in existing_outputs:
                        existing_outputs.append(str(merged))
                filtered = [p for p in existing_outputs if Path(p).suffix.lower() == ".mp4"]
                if filtered:
                    existing_outputs = filtered

            if not existing_outputs:
                raise RuntimeError("Nenhum vídeo disponível encontrado neste link do TikTok.")

            task.downloaded_files = existing_outputs
            task.progress = 1.0
            task.speed_text = "--"
            task.eta_text = "Concluído"
            task.status = "Concluído"

            if len(existing_outputs) > 1:
                task.output_path = str(Path(existing_outputs[0]).parent)
                task.item_label = f"{len(existing_outputs)}/{max(total_items, len(existing_outputs))}"
            else:
                task.output_path = existing_outputs[0]

            self._emit("task_finished", task, f"Concluído: {task.title}")
        except DownloadCancelled:
            self._cleanup_partial_files(touched_paths)
            task.status = "Cancelado"
            task.speed_text = "--"
            task.eta_text = "--"
            self._emit("task_cancelled", task, f"Cancelado: {task.title or task.url}")
        except DownloadError as exc:
            task.status = "Erro"
            task.error_message = translate_tiktok_error(str(exc))
            task.speed_text = "--"
            task.eta_text = "--"
            self._emit("task_error", task, f"Erro em {task.title or task.url}: {task.error_message}")
        except Exception as exc:
            task.status = "Erro"
            task.error_message = translate_tiktok_error(str(exc))
            task.speed_text = "--"
            task.eta_text = "--"
            self._emit("task_error", task, f"Falha: {task.error_message}")
