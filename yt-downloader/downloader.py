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
from urllib.parse import parse_qs, urlparse

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadCancelled, DownloadError

from config import (
    APP_DIR,
    AUDIO_FORMAT_OPTIONS,
    COOKIE_SOURCE_OPTIONS,
    RESOURCE_DIR,
    VIDEO_QUALITY_OPTIONS,
)

PLAYLIST_FETCH_LIMIT = 200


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
    """Locate ffmpeg executable in bundled tools/, PATH, or standard install paths."""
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


def detect_js_runtimes() -> dict[str, dict[str, str]]:
    """Locate installed JS runtimes supported by yt-dlp for YouTube extraction."""
    runtimes: dict[str, dict[str, str]] = {}
    for runtime in ("deno", "node", "bun", "quickjs"):
        exe_name = f"{runtime}.exe" if os.name == "nt" else runtime
        for tool_dir in _candidate_tool_dirs():
            local = tool_dir / exe_name
            if local.is_file():
                runtimes[runtime] = {"path": str(local)}
                break
        if runtime not in runtimes:
            exe = shutil.which(runtime)
            if exe:
                runtimes[runtime] = {"path": exe}

    if os.name == "nt" and "node" not in runtimes:
        local_app = os.environ.get("LOCALAPPDATA", "")
        node_candidates = [
            Path(local_app) / "Programs" / "nodejs" / "node.exe",
            Path("C:/Program Files/nodejs/node.exe"),
        ]
        for candidate in node_candidates:
            if candidate.is_file():
                runtimes["node"] = {"path": str(candidate)}
                break

    return runtimes


def validate_url(raw_url: str) -> str:
    """Normalize and validate an HTTP/HTTPS media URL."""
    url = raw_url.strip()
    if not url:
        raise ValueError("Cole uma URL do YouTube antes de continuar.")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL inválida. Use um link completo começando com https://")
    return url


def extract_list_id(url: str) -> str | None:
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    values = qs.get("list")
    if values and values[0]:
        return values[0]
    return None


def is_youtube_playlist_url(url: str) -> tuple[bool, bool]:
    """Return (is_pure_playlist, has_list_param)."""
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    has_list = "list" in qs and bool(qs["list"][0])
    has_video = "v" in qs and bool(qs["v"][0])
    is_pure_playlist = (parsed.path.rstrip("/").endswith("/playlist") and has_list) or (
        has_list and not has_video and "youtu.be" not in parsed.netloc.lower()
    )
    return is_pure_playlist, has_list


def compress_indices_to_playlist_items(indices: list[int]) -> str:
    """Convert [1, 2, 3, 5, 7, 8] into compact yt-dlp playlist_items string '1-3,5,7-8'."""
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
    return cleaned or "playlist"


def format_duration(seconds: float | int | None) -> str:
    if seconds is None:
        return "Ao vivo / Desconhecida"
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


def translate_youtube_error(raw_msg: str) -> str:
    """Turn technical yt-dlp YouTube failures into clear Portuguese instructions."""
    clean_msg = re.sub(r"\x1b\[[0-9;]*m", "", raw_msg).strip()
    lower = clean_msg.lower()
    if "dpapi" in lower or "could not copy" in lower or "failed to decrypt" in lower:
        return (
            "Não foi possível ler os cookies diretamente desse navegador (bloqueio do Windows). "
            "Use 'Conectar Sessão YT' na extensão ou 'Arquivo cookies.txt' em Cookies / Login."
        )
    if (
        "not a bot" in lower
        or "sign in to confirm" in lower
        or "use --cookies" in lower
        or "sign in" in lower
        or "age-restricted" in lower
        or "members-only" in lower
    ):
        return (
            "O YouTube pediu confirmação de conta neste IP/vídeo (anti-bot). "
            "Clique em 'Conectar Sessão YT' na extensão (com sua conta logada no youtube.com) "
            "ou configure cookies em Cookies / Login."
        )
    return clean_msg or "Erro desconhecido ao processar link do YouTube."


def _apply_cookie_options(opts: dict[str, Any], cookie_source_label: str, cookie_file_path: str) -> None:
    mode = COOKIE_SOURCE_OPTIONS.get(cookie_source_label, "none")
    if mode == "file":
        path = Path(cookie_file_path.strip()) if cookie_file_path else None
        if not path or not path.is_file():
            raise ValueError("Arquivo cookies.txt não encontrado. Selecione o arquivo em Cookies / Login.")
        opts["cookiefile"] = str(path)
    elif mode in ("firefox", "chrome", "edge", "brave"):
        opts["cookiesfrombrowser"] = (mode,)


@dataclass
class PlaylistEntry:
    index: int
    video_id: str
    title: str
    url: str
    duration_text: str
    uploader: str = ""


@dataclass
class MediaInfo:
    url: str
    title: str
    uploader: str
    duration_text: str
    thumbnail_url: str | None = None
    is_playlist: bool = False
    is_mixed_watch_playlist: bool = False
    playlist_count: int | None = None
    playlist_title: str | None = None
    available_heights: list[int] = field(default_factory=list)
    entries: list[PlaylistEntry] = field(default_factory=list)


@dataclass
class DownloadTask:
    url: str
    media_type: str  # "video" | "audio"
    quality_label: str
    output_dir: str
    embed_metadata: bool = True
    download_playlist: bool = False
    create_playlist_subfolder: bool = True
    selected_indices: list[int] | None = None
    playlist_total: int | None = None
    title: str = ""
    cookie_source_label: str = "Nenhum (Público)"
    cookie_file_path: str = ""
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
    """Forwards warnings/errors from yt-dlp to application callbacks."""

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


def _extract_flat_playlist(
    playlist_url: str,
    on_log: Callable[[str], None] | None = None,
    cookie_source_label: str = "Nenhum (Público)",
    cookie_file_path: str = "",
) -> tuple[str | None, str | None, str | None, list[PlaylistEntry]]:
    """Fetch playlist title, uploader, thumbnail, and indexed entries quickly."""
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
        "noplaylist": False,
        "ignoreerrors": True,
        "playlist_items": f"1-{PLAYLIST_FETCH_LIMIT}",
        "logger": _QuietLogger(on_log),
        "socket_timeout": 20,
    }
    js_runtimes = detect_js_runtimes()
    if js_runtimes:
        opts["js_runtimes"] = js_runtimes
    _apply_cookie_options(opts, cookie_source_label, cookie_file_path)

    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(playlist_url, download=False)

    if not info:
        return None, None, None, []

    raw_entries = info.get("entries") or []
    entries: list[PlaylistEntry] = []
    first_thumb: str | None = info.get("thumbnail")

    for idx, entry in enumerate(raw_entries, start=1):
        if not isinstance(entry, dict):
            continue
        vid_id = str(entry.get("id") or f"item_{idx}")
        title = str(entry.get("title") or "").strip()
        if not title or title in ("[Deleted video]", "[Private video]"):
            continue
        entry_url = entry.get("webpage_url") or entry.get("url") or f"https://www.youtube.com/watch?v={vid_id}"
        if not str(entry_url).startswith(("http://", "https://")):
            entry_url = f"https://www.youtube.com/watch?v={vid_id}"
        if not first_thumb:
            thumbs = entry.get("thumbnails") or []
            first_thumb = entry.get("thumbnail") or (thumbs[-1].get("url") if thumbs else None)
        entries.append(
            PlaylistEntry(
                index=idx,
                video_id=vid_id,
                title=title,
                url=str(entry_url),
                duration_text=format_duration(entry.get("duration")),
                uploader=str(entry.get("uploader") or entry.get("channel") or ""),
            )
        )

    p_title = info.get("title") or "Playlist do YouTube"
    p_uploader = info.get("uploader") or info.get("channel") or "YouTube"
    return p_title, p_uploader, first_thumb, entries


def fetch_media_info(
    url: str,
    on_log: Callable[[str], None] | None = None,
    cookie_source_label: str = "Nenhum (Público)",
    cookie_file_path: str = "",
) -> MediaInfo:
    """Fetch video or playlist metadata (including entries) without downloading media."""
    clean_url = validate_url(url)
    is_pure_playlist, has_list = is_youtube_playlist_url(clean_url)
    list_id = extract_list_id(clean_url)

    if is_pure_playlist:
        p_title, p_uploader, thumb, entries = _extract_flat_playlist(
            clean_url,
            on_log=on_log,
            cookie_source_label=cookie_source_label,
            cookie_file_path=cookie_file_path,
        )
        if not p_title and not entries:
            raise RuntimeError("Não foi possível carregar esta playlist. Verifique se ela é pública ou não listada.")
        return MediaInfo(
            url=clean_url,
            title=p_title or "Playlist do YouTube",
            uploader=p_uploader or "YouTube",
            duration_text=f"{len(entries)} itens",
            thumbnail_url=thumb,
            is_playlist=True,
            is_mixed_watch_playlist=False,
            playlist_count=len(entries),
            playlist_title=p_title or "Playlist do YouTube",
            available_heights=[],
            entries=entries,
        )

    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": False,
        "noplaylist": True,
        "logger": _QuietLogger(on_log),
        "socket_timeout": 20,
    }
    js_runtimes = detect_js_runtimes()
    if js_runtimes:
        opts["js_runtimes"] = js_runtimes
    _apply_cookie_options(opts, cookie_source_label, cookie_file_path)

    try:
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(clean_url, download=False)
    except Exception as exc:
        raise RuntimeError(translate_youtube_error(str(exc))) from exc

    if not info:
        raise RuntimeError("Não foi possível obter informações desta URL.")

    heights_set: set[int] = set()
    for fmt in info.get("formats") or []:
        h = fmt.get("height")
        vcodec = fmt.get("vcodec")
        if isinstance(h, int) and h > 0 and vcodec and vcodec != "none":
            heights_set.add(h)
    heights = sorted(heights_set, reverse=True)

    thumb = info.get("thumbnail")
    if not thumb:
        thumbs = info.get("thumbnails") or []
        if thumbs:
            thumb = thumbs[-1].get("url")

    p_title = None
    p_entries: list[PlaylistEntry] = []
    if has_list and list_id and not list_id.startswith("RD"):
        try:
            p_url = f"https://www.youtube.com/playlist?list={list_id}"
            p_title, _, _, p_entries = _extract_flat_playlist(
                p_url,
                on_log=on_log,
                cookie_source_label=cookie_source_label,
                cookie_file_path=cookie_file_path,
            )
        except Exception:
            p_entries = []

    return MediaInfo(
        url=clean_url,
        title=info.get("title") or "Vídeo sem título",
        uploader=info.get("uploader") or info.get("channel") or "Canal desconhecido",
        duration_text=format_duration(info.get("duration")),
        thumbnail_url=thumb,
        is_playlist=False,
        is_mixed_watch_playlist=has_list,
        playlist_count=len(p_entries) if p_entries else None,
        playlist_title=p_title,
        available_heights=heights,
        entries=p_entries,
    )


def build_ydl_options(
    task: DownloadTask,
    progress_hook: Callable[[dict[str, Any]], None],
    postprocessor_hook: Callable[[dict[str, Any]], None],
    on_log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Construct yt-dlp options dictionary for single media or playlist extraction."""
    out_dir = Path(task.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    is_pure_playlist, has_list = is_youtube_playlist_url(task.url)
    use_playlist = task.download_playlist or is_pure_playlist
    target_url = task.url

    # When downloading a mixed watch?v=...&list=... URL as a full playlist, ensure yt-dlp sees the playlist cleanly
    if use_playlist and has_list and not is_pure_playlist:
        list_id = extract_list_id(task.url)
        if list_id and not list_id.startswith("RD"):
            target_url = f"https://www.youtube.com/playlist?list={list_id}"

    if use_playlist and task.create_playlist_subfolder:
        outtmpl = str(out_dir / "%(playlist_title|Playlist)s" / "%(playlist_index|00)02d - %(title).160B.%(ext)s")
    else:
        outtmpl = str(out_dir / "%(title).160B.%(ext)s")

    opts: dict[str, Any] = {
        "outtmpl": outtmpl,
        "windowsfilenames": True,
        "noplaylist": not use_playlist,
        "ignoreerrors": "only_download" if use_playlist else False,
        "continuedl": True,
        "retries": 5,
        "fragment_retries": 5,
        "socket_timeout": 30,
        "quiet": True,
        "no_warnings": False,
        "noprogress": True,
        "progress_hooks": [progress_hook],
        "postprocessor_hooks": [postprocessor_hook],
        "logger": _QuietLogger(on_log),
        "_resolved_target_url": target_url,
    }

    if use_playlist and task.selected_indices:
        playlist_items = compress_indices_to_playlist_items(task.selected_indices)
        if playlist_items:
            opts["playlist_items"] = playlist_items

    ffmpeg_path = detect_ffmpeg()
    if ffmpeg_path:
        opts["ffmpeg_location"] = ffmpeg_path

    js_runtimes = detect_js_runtimes()
    if js_runtimes:
        opts["js_runtimes"] = js_runtimes

    _apply_cookie_options(opts, task.cookie_source_label, task.cookie_file_path)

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
            if codec in ("mp3", "m4a", "flac", "opus"):
                opts["writethumbnail"] = True
                postprocessors.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})
        opts["postprocessors"] = postprocessors
    else:
        height_cap = VIDEO_QUALITY_OPTIONS.get(task.quality_label, "1080")
        if height_cap == "best":
            fmt_str = (
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                "bestvideo+bestaudio[ext=m4a]/"
                "bestvideo+bestaudio/best"
            )
        else:
            fmt_str = (
                f"bestvideo[height<={height_cap}][ext=mp4]+bestaudio[ext=m4a]/"
                f"bestvideo[height<={height_cap}]+bestaudio[ext=m4a]/"
                f"bestvideo[height<={height_cap}]+bestaudio/"
                f"best[height<={height_cap}]/best"
            )
        opts["format"] = fmt_str
        opts["merge_output_format"] = "mp4"
        if task.embed_metadata:
            opts["postprocessors"] = [{"key": "FFmpegMetadata", "add_metadata": True}]

    return opts


def create_task_zip(task: DownloadTask, zip_dest_dir: Path) -> Path | None:
    """Bundle downloaded files from a playlist task into a single ZIP archive."""
    existing = [Path(p) for p in task.downloaded_files if Path(p).is_file()]
    if not existing:
        return None
    zip_dest_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(task.title or f"playlist_{task.task_id}")
    zip_file = zip_dest_dir / f"{safe_name}_{task.task_id}.zip"
    with zipfile.ZipFile(zip_file, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in existing:
            zf.write(file_path, arcname=file_path.name)
    task.zip_path = str(zip_file)
    return zip_file


class DownloadManager:
    """Sequential background download queue with safe cancellation and event emission."""

    def __init__(self, on_event: Callable[[str, dict[str, Any]], None]) -> None:
        self._on_event = on_event
        self._queue: queue.Queue[DownloadTask | None] = queue.Queue()
        self._tasks: dict[str, DownloadTask] = {}
        self._cancelled_ids: set[str] = set()
        self._active_task_id: str | None = None
        self._active_cancel_event = threading.Event()
        self._shutdown_event = threading.Event()
        self._lock = threading.Lock()
        self._worker = threading.Thread(target=self._worker_loop, name="DownloadWorker", daemon=True)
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

        is_pure_playlist, _ = is_youtube_playlist_url(task.url)
        is_playlist_job = task.download_playlist or is_pure_playlist
        total_items = len(task.selected_indices) if task.selected_indices else (task.playlist_total or 1)

        task.status = "Iniciando..."
        task.progress = 0.0
        task.error_message = None
        task.downloaded_files = []
        self._emit("task_updated", task, f"Iniciando download: {task.title or task.url}")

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
            nonlocal last_item_key, total_items
            check_cancelled()

            info = data.get("info_dict") or {}
            title = info.get("title")
            if title and (not task.title or task.title == task.url or is_playlist_job):
                task.title = title

            p_idx = info.get("playlist_index")
            p_count = info.get("n_entries") or info.get("playlist_count")
            if is_playlist_job and not task.selected_indices and isinstance(p_count, int) and p_count > 1:
                total_items = p_count

            item_key = str(info.get("id") or p_idx or "single")
            if last_item_key and item_key != last_item_key and last_item_key not in completed_item_keys:
                completed_item_keys.add(last_item_key)
            last_item_key = item_key

            if is_playlist_job:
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

                if is_playlist_job and total_items > 1:
                    done_count = len(completed_item_keys)
                    task.progress = min(0.99, (done_count + item_pct) / total_items)
                else:
                    task.progress = min(0.99, item_pct)

                task.speed_text = format_speed(data.get("speed"))
                task.eta_text = format_eta(data.get("eta"))
                task.status = "Baixando"
                self._emit("task_updated", task)
            elif status == "finished":
                if is_playlist_job and total_items > 1:
                    done_count = len(completed_item_keys)
                    task.progress = min(0.99, (done_count + 0.99) / total_items)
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
                if item_key and is_playlist_job:
                    completed_item_keys.add(item_key)
                if filepath:
                    _register_file(filepath)

        try:
            opts = build_ydl_options(
                task=task,
                progress_hook=progress_hook,
                postprocessor_hook=postprocessor_hook,
                on_log=self._emit_log,
            )
            target_url = opts.pop("_resolved_target_url", task.url)

            if task.media_type == "audio" and not opts.get("ffmpeg_location"):
                raise RuntimeError("FFmpeg não encontrado. Instale o FFmpeg para converter músicas.")

            with YoutubeDL(opts) as ydl:
                info = ydl.extract_info(target_url, download=True)
                if info and not task.title:
                    task.title = info.get("title") or task.url
                if info and is_playlist_job and info.get("title"):
                    task.title = str(info.get("title"))
                if info and not is_playlist_job and not last_final_path:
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
            # Filter candidate files down to actual output media files existing on disk
            media_exts = {".mp4", ".mkv", ".webm", ".mp3", ".m4a", ".flac", ".wav", ".opus"}
            existing_outputs: list[str] = []
            for p_str in candidate_files:
                p = Path(p_str)
                if p.is_file() and p.suffix.lower() in media_exts and str(p) not in existing_outputs:
                    existing_outputs.append(str(p))

            # Handle audio conversion where candidate_files recorded pre-conversion path with old suffix
            if task.media_type == "audio":
                target_ext = "." + AUDIO_FORMAT_OPTIONS.get(task.quality_label, {}).get("ext", "mp3")
                for p_str in list(candidate_files):
                    converted = Path(p_str).with_suffix(target_ext)
                    if converted.is_file() and str(converted) not in existing_outputs:
                        existing_outputs.append(str(converted))
            elif task.media_type == "video":
                for p_str in list(candidate_files):
                    merged = Path(p_str).with_suffix(".mp4")
                    if merged.is_file() and str(merged) not in existing_outputs:
                        existing_outputs.append(str(merged))

            # Deduplicate keeping final postprocessed extensions over intermediate webm/m4a fragments
            if task.media_type == "audio":
                target_ext = "." + AUDIO_FORMAT_OPTIONS.get(task.quality_label, {}).get("ext", "mp3")
                filtered = [p for p in existing_outputs if Path(p).suffix.lower() == target_ext]
                if filtered:
                    existing_outputs = filtered
            else:
                filtered = [p for p in existing_outputs if Path(p).suffix.lower() == ".mp4"]
                if filtered:
                    existing_outputs = filtered

            task.downloaded_files = existing_outputs
            task.progress = 1.0
            task.speed_text = "--"
            task.eta_text = "Concluído"
            task.status = "Concluído"

            if is_playlist_job and existing_outputs:
                task.output_path = str(Path(existing_outputs[0]).parent)
                task.item_label = f"{len(existing_outputs)}/{max(total_items, len(existing_outputs))}"
            elif existing_outputs:
                task.output_path = existing_outputs[-1]
            else:
                task.output_path = last_final_path or task.output_dir

            self._emit("task_finished", task, f"Concluído: {task.title}")
        except DownloadCancelled:
            self._cleanup_partial_files(touched_paths)
            task.status = "Cancelado"
            task.speed_text = "--"
            task.eta_text = "--"
            self._emit("task_cancelled", task, f"Cancelado: {task.title or task.url}")
        except DownloadError as exc:
            task.status = "Erro"
            task.error_message = translate_youtube_error(str(exc))
            task.speed_text = "--"
            task.eta_text = "--"
            self._emit("task_error", task, f"Erro em {task.title or task.url}: {task.error_message}")
        except Exception as exc:
            task.status = "Erro"
            task.error_message = translate_youtube_error(str(exc))
            task.speed_text = "--"
            task.eta_text = "--"
            self._emit("task_error", task, f"Falha inesperada: {task.error_message}")
