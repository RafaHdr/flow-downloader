from __future__ import annotations

import asyncio
import hmac
import mimetypes
import os
import re
import shutil
import socket
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import qrcode
import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel

from config import (
    APP_NAME,
    APP_VERSION,
    AUDIO_FORMAT_OPTIONS,
    DATA_DIR,
    PHOTO_QUALITY_OPTIONS,
    RESOURCE_DIR,
    VIDEO_QUALITY_OPTIONS,
    AppConfig,
)
from downloader import (
    DownloadManager,
    DownloadTask,
    classify_instagram_url,
    create_task_zip,
    detect_ffmpeg,
    fetch_instagram_info,
    normalize_instagram_url,
)

WEB_DIR = RESOURCE_DIR / "web"
WEB_DOWNLOADS_DIR = Path(os.environ.get("INSTAFLOW_WEB_DOWNLOAD_DIR", str(DATA_DIR / "web_downloads")))


class AnalyzeRequest(BaseModel):
    url: str


class CreateDownloadRequest(BaseModel):
    url: str
    media_type: str = "video"
    quality_label: str = "Melhor qualidade (Original MP4)"
    embed_metadata: bool = True
    selected_indices: list[int] | None = None
    title: str = ""
    fallback_image_urls: list[str] | None = None


class CookieSyncRequest(BaseModel):
    cookies_txt: str


def get_lan_ips() -> list[str]:
    """Discover local network IPv4 addresses reachable from Android/other PCs on Wi-Fi."""
    ips: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            primary = sock.getsockname()[0]
            if primary and not primary.startswith("127."):
                ips.append(primary)
    except OSError:
        pass

    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass

    return ips


def make_qr_pil_image(url: str, size_px: int = 240) -> Image.Image:
    """Create a crisp QR code PIL image for scanning from Android."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#111827", back_color="#FFFFFF").convert("RGB")
    return img.resize((size_px, size_px), Image.Resampling.NEAREST)


def _serialize_task(task: DownloadTask) -> dict[str, Any]:
    files_meta = []
    for idx, fpath in enumerate(task.downloaded_files):
        p = Path(fpath)
        if p.is_file():
            files_meta.append(
                {
                    "index": idx,
                    "name": p.name,
                    "size_bytes": p.stat().st_size,
                }
            )
    return {
        "task_id": task.task_id,
        "url": task.url,
        "kind": task.kind,
        "title": task.title or task.url,
        "media_type": task.media_type,
        "quality_label": task.quality_label,
        "status": task.status,
        "progress": round(float(task.progress), 4),
        "speed_text": task.speed_text,
        "eta_text": task.eta_text,
        "size_text": task.size_text,
        "item_label": task.item_label,
        "error_message": task.error_message,
        "files": files_meta,
        "is_multi_file": len(files_meta) > 1,
    }


def create_web_app(
    download_dir: Path | None = None,
    pin_provider: Any = None,
) -> FastAPI:
    """Create FastAPI app serving the InstaFlow mobile/desktop PWA and API."""
    target_dir = download_dir or WEB_DOWNLOADS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    zips_dir = target_dir / "_zips"

    def _get_pin() -> str:
        env_pin = os.environ.get("INSTAFLOW_PIN")
        if env_pin is not None:
            return env_pin.strip()
        if callable(pin_provider):
            return str(pin_provider() or "").strip()
        return AppConfig.load().server_pin.strip()

    async def verify_pin(
        x_instaflow_pin: str | None = Header(default=None),
        pin: str | None = Query(default=None),
    ) -> None:
        expected = _get_pin()
        if not expected:
            return
        supplied = (x_instaflow_pin or pin or "").strip()
        if not hmac.compare_digest(supplied, expected):
            raise HTTPException(status_code=401, detail="PIN incorreto ou ausente.")

    manager = DownloadManager(on_event=lambda _et, _payload: None)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            manager.shutdown()

    app = FastAPI(title=APP_NAME, version=APP_VERSION, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^(chrome-extension|moz-extension|extension)://.*$",
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.download_manager = manager
    app.state.download_dir = target_dir

    if WEB_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    @app.get("/", response_class=HTMLResponse)
    def serve_index() -> FileResponse:
        index_path = WEB_DIR / "index.html"
        if not index_path.is_file():
            raise HTTPException(status_code=404, detail="Interface web não encontrada.")
        return FileResponse(index_path)

    @app.get("/manifest.json")
    def serve_manifest() -> FileResponse:
        return FileResponse(WEB_DIR / "manifest.json", media_type="application/manifest+json")

    @app.get("/sw.js")
    def serve_sw() -> FileResponse:
        return FileResponse(WEB_DIR / "sw.js", media_type="application/javascript")

    @app.get("/icon.svg")
    def serve_icon() -> FileResponse:
        return FileResponse(WEB_DIR / "icon.svg", media_type="image/svg+xml")

    def _cookies_configured(cfg: AppConfig) -> bool:
        if cfg.cookie_source_label == "Arquivo cookies.txt":
            return bool(cfg.cookie_file_path and Path(cfg.cookie_file_path).is_file())
        return cfg.cookie_source_label != "Nenhum (Público)"

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        cfg = AppConfig.load()
        return {
            "app_name": APP_NAME,
            "version": APP_VERSION,
            "ffmpeg_ready": bool(detect_ffmpeg()),
            "auth_required": bool(_get_pin()),
            "cookies_configured": _cookies_configured(cfg),
            "cookie_source": cfg.cookie_source_label,
            "lan_ips": get_lan_ips(),
        }

    @app.get("/api/cookies/status", dependencies=[Depends(verify_pin)])
    def cookies_status() -> dict[str, Any]:
        cfg = AppConfig.load()
        return {
            "configured": _cookies_configured(cfg),
            "source": cfg.cookie_source_label,
        }

    @app.post("/api/cookies/sync", dependencies=[Depends(verify_pin)])
    def sync_cookies(req: CookieSyncRequest) -> dict[str, Any]:
        text = (req.cookies_txt or "").strip()
        if not text or len(text) > 250_000:
            raise HTTPException(status_code=400, detail="Conteúdo de cookies inválido.")
        if "instagram.com" not in text.lower():
            raise HTTPException(status_code=400, detail="Nenhum cookie do Instagram encontrado.")

        cookie_path = DATA_DIR / "browser_cookies.txt"
        cookie_path.parent.mkdir(parents=True, exist_ok=True)
        cookie_path.write_text(text + "\n", encoding="utf-8")
        if os.name != "nt":
            os.chmod(cookie_path, 0o600)

        cfg = AppConfig.load()
        cfg.cookie_source_label = "Arquivo cookies.txt"
        cfg.cookie_file_path = str(cookie_path)
        cfg.save()

        count = sum(1 for line in text.splitlines() if line and not line.startswith("#"))
        has_session = "sessionid" in text.lower()
        return {"ok": True, "cookie_count": count, "has_sessionid": has_session}

    @app.delete("/api/cookies/sync", dependencies=[Depends(verify_pin)])
    def clear_synced_cookies() -> dict[str, Any]:
        cookie_path = DATA_DIR / "browser_cookies.txt"
        if cookie_path.is_file():
            try:
                cookie_path.unlink()
            except OSError:
                pass
        cfg = AppConfig.load()
        cfg.cookie_source_label = "Nenhum (Público)"
        cfg.cookie_file_path = ""
        cfg.save()
        return {"ok": True, "configured": False}

    @app.get("/api/options", dependencies=[Depends(verify_pin)])
    def options() -> dict[str, Any]:
        return {
            "video_qualities": list(VIDEO_QUALITY_OPTIONS.keys()),
            "photo_formats": list(PHOTO_QUALITY_OPTIONS.keys()),
            "audio_formats": list(AUDIO_FORMAT_OPTIONS.keys()),
        }

    @app.post("/api/analyze", dependencies=[Depends(verify_pin)])
    async def analyze(req: AnalyzeRequest) -> dict[str, Any]:
        cfg = AppConfig.load()
        try:
            info = await asyncio.to_thread(
                fetch_instagram_info,
                req.url,
                cfg.cookie_source_label,
                cfg.cookie_file_path,
                cfg.profile_limit,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return {
            "url": info.url,
            "kind": info.kind,
            "title": info.title,
            "uploader": info.uploader,
            "duration_text": info.duration_text,
            "thumbnail_url": info.thumbnail_url,
            "is_collection": info.is_collection,
            "item_count": info.item_count,
            "has_photos": info.has_photos,
            "has_videos": info.has_videos,
            "photo_urls": info.photo_urls,
            "available_heights": info.available_heights,
            "entries": [
                {
                    "index": e.index,
                    "media_id": e.media_id,
                    "title": e.title,
                    "url": e.url,
                    "duration_text": e.duration_text,
                    "uploader": e.uploader,
                    "media_kind": e.media_kind,
                    "image_url": e.image_url,
                }
                for e in info.entries
            ],
        }

    @app.post("/api/downloads", dependencies=[Depends(verify_pin)])
    async def create_download(req: CreateDownloadRequest) -> dict[str, Any]:
        try:
            clean_url = await asyncio.to_thread(normalize_instagram_url, req.url, True)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        cfg = AppConfig.load()
        media_type = req.media_type if req.media_type in ("video", "photo", "audio") else "video"
        if media_type == "audio":
            quality_label = (
                req.quality_label if req.quality_label in AUDIO_FORMAT_OPTIONS else "MP3 (320 kbps)"
            )
        elif media_type == "photo":
            quality_label = (
                req.quality_label if req.quality_label in PHOTO_QUALITY_OPTIONS else "Melhor qualidade (JPG Original)"
            )
        else:
            quality_label = (
                req.quality_label if req.quality_label in VIDEO_QUALITY_OPTIONS else "Melhor qualidade (Original MP4)"
            )

        selected_indices = None
        if req.selected_indices is not None:
            selected_indices = sorted({int(i) for i in req.selected_indices if int(i) > 0})
            if not selected_indices:
                raise HTTPException(status_code=400, detail="Selecione pelo menos um item para baixar.")

        kind = classify_instagram_url(clean_url)
        task = DownloadTask(
            url=clean_url,
            media_type=media_type,
            quality_label=quality_label,
            output_dir=str(target_dir),
            cookie_source_label=cfg.cookie_source_label,
            cookie_file_path=cfg.cookie_file_path,
            embed_metadata=req.embed_metadata,
            create_collection_subfolder=True,
            selected_indices=selected_indices,
            collection_total=len(selected_indices) if selected_indices else None,
            profile_limit=cfg.profile_limit,
            title=req.title or clean_url,
            kind=kind,
            fallback_image_urls=[
                u.strip() for u in (req.fallback_image_urls or []) if isinstance(u, str) and u.strip()
            ],
        )
        task.output_dir = str(target_dir / task.task_id)
        manager.enqueue(task)
        return _serialize_task(task)

    @app.get("/api/tasks", dependencies=[Depends(verify_pin)])
    def list_tasks() -> dict[str, Any]:
        tasks = list(reversed(manager.list_tasks()))
        return {"tasks": [_serialize_task(t) for t in tasks]}

    @app.get("/api/tasks/{task_id}", dependencies=[Depends(verify_pin)])
    def get_task(task_id: str) -> dict[str, Any]:
        task = manager.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Tarefa não encontrada.")
        return _serialize_task(task)

    @app.post("/api/tasks/{task_id}/cancel", dependencies=[Depends(verify_pin)])
    def cancel_task(task_id: str) -> dict[str, Any]:
        task = manager.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Tarefa não encontrada.")
        manager.cancel_task(task_id)
        return _serialize_task(task)

    def _disk_fallback_files(task_id: str) -> list[Path]:
        if not re.fullmatch(r"[a-f0-9]{6,32}", task_id):
            return []
        job_dir = target_dir / task_id
        if not job_dir.is_dir():
            return []
        media_exts = {".mp4", ".mkv", ".webm", ".mp3", ".m4a", ".wav", ".jpg", ".jpeg", ".png", ".webp"}
        return sorted(p for p in job_dir.rglob("*") if p.is_file() and p.suffix.lower() in media_exts)

    @app.get("/api/tasks/{task_id}/download", dependencies=[Depends(verify_pin)])
    async def download_task_result(task_id: str) -> FileResponse:
        task = manager.get_task(task_id)
        if task:
            if task.status != "Concluído":
                raise HTTPException(status_code=409, detail="Download ainda não concluído.")
            existing = [Path(p) for p in task.downloaded_files if Path(p).is_file()]
        else:
            existing = _disk_fallback_files(task_id)
            if not existing:
                raise HTTPException(status_code=404, detail="Tarefa não encontrada.")

        if not existing:
            raise HTTPException(status_code=404, detail="Nenhum arquivo disponível.")

        if len(existing) == 1:
            file_path = existing[0]
            mime = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
            return FileResponse(
                path=file_path,
                filename=file_path.name,
                media_type=mime,
            )

        if task and task.zip_path and Path(task.zip_path).is_file():
            zip_file = Path(task.zip_path)
        else:
            zip_task = task or DownloadTask(
                url="",
                media_type="video",
                quality_label="",
                output_dir=str(target_dir),
                task_id=task_id,
                title=f"instagram_{task_id}",
                downloaded_files=[str(p) for p in existing],
            )
            zip_file = await asyncio.to_thread(create_task_zip, zip_task, zips_dir)
            if not zip_file or not zip_file.is_file():
                raise HTTPException(status_code=500, detail="Falha ao compactar coleção em ZIP.")

        return FileResponse(
            path=zip_file,
            filename=zip_file.name,
            media_type="application/zip",
        )

    @app.get("/api/tasks/{task_id}/files/{file_index}", dependencies=[Depends(verify_pin)])
    def download_single_collection_item(task_id: str, file_index: int) -> FileResponse:
        task = manager.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Tarefa não encontrada.")
        existing = [Path(p) for p in task.downloaded_files if Path(p).is_file()]
        if file_index < 0 or file_index >= len(existing):
            raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
        file_path = existing[file_index]
        return FileResponse(
            path=file_path,
            filename=file_path.name,
            media_type="application/octet-stream",
        )

    @app.delete("/api/tasks/{task_id}", dependencies=[Depends(verify_pin)])
    def delete_task_files(task_id: str) -> JSONResponse:
        task = manager.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Tarefa não encontrada.")
        manager.cancel_task(task_id)
        job_dir = target_dir / task.task_id
        if job_dir.is_dir():
            shutil.rmtree(job_dir, ignore_errors=True)
        if task.zip_path and Path(task.zip_path).is_file():
            try:
                Path(task.zip_path).unlink()
            except OSError:
                pass
        return JSONResponse({"deleted": True, "task_id": task_id})

    @app.exception_handler(Exception)
    async def _unhandled_exception(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    return app


class EmbeddedWebServer:
    """Runs the FastAPI/Uvicorn server on a daemon thread inside the desktop app."""

    def __init__(self, port: int = 8766, pin_provider: Any = None) -> None:
        self.port = port
        self._pin_provider = pin_provider
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self._running = False
        self.last_error: str | None = None

    @property
    def is_running(self) -> bool:
        return self._running and self._thread is not None and self._thread.is_alive()

    def start(self, port: int | None = None) -> bool:
        if self.is_running:
            return True
        if port is not None:
            self.port = port
        self.last_error = None
        startup_failed: list[str] = []

        fastapi_app = create_web_app(pin_provider=self._pin_provider)
        config = uvicorn.Config(
            fastapi_app,
            host="0.0.0.0",
            port=self.port,
            log_level="warning",
            access_log=False,
        )
        self._server = uvicorn.Server(config)

        def _runner() -> None:
            try:
                self._running = True
                self._server.run()
            except Exception as exc:
                startup_failed.append(str(exc))
                self.last_error = str(exc)
            finally:
                self._running = False

        self._thread = threading.Thread(target=_runner, name="InstaFlowWebServer", daemon=True)
        self._thread.start()

        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if self._server.started:
                return True
            if startup_failed or not self._thread.is_alive():
                return False
            time.sleep(0.05)
        return self._server.started

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.5)
        self._running = False
        self._server = None
        self._thread = None


def main() -> None:
    port = int(os.environ.get("PORT", os.environ.get("INSTAFLOW_PORT", "8766")))
    uvicorn.run(create_web_app(), host="0.0.0.0", port=port, log_level="info")


if __name__ == "__main__":
    main()
