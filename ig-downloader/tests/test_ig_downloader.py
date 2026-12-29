from __future__ import annotations

import json
import os
import socket
import tempfile
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from config import CONFIG_PATH, AppConfig
from downloader import (
    CollectionEntry,
    DownloadManager,
    DownloadTask,
    MediaInfo,
    _save_image_bytes,
    build_ydl_options,
    classify_instagram_url,
    compress_indices_to_playlist_items,
    create_task_zip,
    detect_ffmpeg,
    fetch_instagram_info,
    normalize_instagram_url,
    translate_instagram_error,
)
from server import EmbeddedWebServer, get_lan_ips, make_qr_pil_image


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class ConfigTests(unittest.TestCase):
    def test_save_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg = AppConfig(
                output_dir=tmp,
                media_type="audio",
                video_quality_label="Compatível H.264 (WhatsApp / Celular)",
                audio_format_label="M4A (AAC)",
                cookie_source_label="Navegador Firefox",
                profile_limit=15,
                server_port=8766,
                server_pin="9988",
            )
            cfg.save(cfg_path)
            loaded = AppConfig.load(cfg_path)
            self.assertEqual(loaded.media_type, "audio")
            self.assertEqual(loaded.audio_format_label, "M4A (AAC)")
            self.assertEqual(loaded.cookie_source_label, "Navegador Firefox")
            self.assertEqual(loaded.profile_limit, 15)
            self.assertEqual(loaded.server_pin, "9988")

    def test_photo_config_and_conversion(self) -> None:
        from PIL import Image
        import io

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_path = tmp_path / "cfg_photo.json"
            cfg = AppConfig(media_type="photo", photo_quality_label="PNG (Sem perda)")
            cfg.save(cfg_path)
            loaded = AppConfig.load(cfg_path)
            self.assertEqual(loaded.media_type, "photo")
            self.assertEqual(loaded.photo_quality_label, "PNG (Sem perda)")

            buf = io.BytesIO()
            Image.new("RGB", (64, 64), (225, 48, 108)).save(buf, format="WEBP")
            webp_bytes = buf.getvalue()

            out_jpg = _save_image_bytes(webp_bytes, tmp_path / "pic1", "Melhor qualidade (JPG Original)")
            self.assertEqual(out_jpg.suffix, ".jpg")
            self.assertTrue(out_jpg.is_file())

            out_orig = _save_image_bytes(webp_bytes, tmp_path / "pic2", "Original (Manter JPG/WEBP/PNG)")
            self.assertEqual(out_orig.suffix, ".webp")
            self.assertEqual(out_orig.read_bytes(), webp_bytes)

            out_png = _save_image_bytes(webp_bytes, tmp_path / "pic3", "PNG (Sem perda)")
            self.assertEqual(out_png.suffix, ".png")
            self.assertTrue(out_png.is_file())


class InstagramDownloaderUnitTests(unittest.TestCase):
    def test_normalize_and_classify_urls(self) -> None:
        clean = normalize_instagram_url(
            "https://www.instagram.com/reel/C12345abc/?igsh=MXZ0abc==&utm_source=ig_web",
            resolve_redirects=False,
        )
        self.assertEqual(clean, "https://www.instagram.com/reel/C12345abc/")
        self.assertEqual(classify_instagram_url(clean), "reel")

        bare = normalize_instagram_url("instagram.com/p/XYZ99/?img_index=2", resolve_redirects=False)
        self.assertEqual(bare, "https://www.instagram.com/p/XYZ99/")
        self.assertEqual(classify_instagram_url(bare), "post")

        story = normalize_instagram_url("https://www.instagram.com/stories/nasa/123456/", resolve_redirects=False)
        self.assertEqual(classify_instagram_url(story), "story")

        profile = normalize_instagram_url("https://www.instagram.com/nasa/", resolve_redirects=False)
        self.assertEqual(classify_instagram_url(profile), "profile")

        with self.assertRaises(ValueError):
            normalize_instagram_url("https://www.youtube.com/watch?v=123", resolve_redirects=False)
        with self.assertRaises(ValueError):
            normalize_instagram_url("", resolve_redirects=False)

    def test_share_redirect_resolution(self) -> None:
        mock_resp = MagicMock()
        mock_resp.url = "https://www.instagram.com/reel/ResolvedID/?igsh=abc"
        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = mock_resp
        mock_cm.__exit__.return_value = False

        with patch("downloader.requests.get", return_value=mock_cm) as mocked_get:
            resolved = normalize_instagram_url("https://www.instagram.com/share/reel/AbCdEf", resolve_redirects=True)
            mocked_get.assert_called_once()
            self.assertEqual(resolved, "https://www.instagram.com/reel/ResolvedID/")

    def test_error_translation(self) -> None:
        self.assertIn("apenas imagens", translate_instagram_error("ERROR: There is no video in this post"))
        self.assertIn("cookies.txt", translate_instagram_error("Could not copy Chrome cookie database"))
        self.assertIn("Cookies / Login", translate_instagram_error("Requested content is unreachable; login required"))
        empty_err = translate_instagram_error("\x1b[0;31mERROR:\x1b[0m [Instagram] DQNVZg_EVQz: Instagram sent an empty media response.")
        self.assertNotIn("\x1b", empty_err)
        self.assertIn("Conectar Sessão IG", empty_err)

    def test_build_options_video_audio_and_cookies(self) -> None:
        self.assertIsNotNone(detect_ffmpeg())
        self.assertEqual(compress_indices_to_playlist_items([1, 2, 3, 6]), "1-3,6")

        with tempfile.TemporaryDirectory() as tmp:
            cookie_file = Path(tmp) / "cookies.txt"
            cookie_file.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")

            h264_task = DownloadTask(
                url="https://www.instagram.com/p/Car123/",
                media_type="video",
                quality_label="Compatível H.264 (WhatsApp / Celular)",
                output_dir=tmp,
                cookie_source_label="Arquivo cookies.txt",
                cookie_file_path=str(cookie_file),
                selected_indices=[1, 3],
                collection_total=2,
                kind="post",
            )
            v_opts = build_ydl_options(h264_task, lambda _d: None, lambda _d: None)
            self.assertIn("avc1", v_opts["format"])
            self.assertEqual(v_opts["cookiefile"], str(cookie_file))
            self.assertEqual(v_opts["playlist_items"], "1,3")
            self.assertEqual(v_opts["merge_output_format"], "mp4")

            mp3_task = DownloadTask(
                url="https://www.instagram.com/reel/Reel1/",
                media_type="audio",
                quality_label="MP3 (320 kbps)",
                output_dir=tmp,
                cookie_source_label="Navegador Firefox",
                embed_metadata=True,
                kind="reel",
            )
            a_opts = build_ydl_options(mp3_task, lambda _d: None, lambda _d: None)
            self.assertEqual(a_opts["cookiesfrombrowser"], ("firefox",))
            keys = [pp["key"] for pp in a_opts["postprocessors"]]
            self.assertIn("FFmpegExtractAudio", keys)
            self.assertIn("EmbedThumbnail", keys)

            missing_cookie_task = DownloadTask(
                url="https://www.instagram.com/reel/Reel1/",
                media_type="video",
                quality_label="Melhor qualidade (Original MP4)",
                output_dir=tmp,
                cookie_source_label="Arquivo cookies.txt",
                cookie_file_path=str(Path(tmp) / "missing.txt"),
            )
            with self.assertRaises(ValueError):
                build_ydl_options(missing_cookie_task, lambda _d: None, lambda _d: None)

    def test_create_task_zip_and_manager_cancel(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            v1 = tmp_path / "01 - slide1.mp4"
            v2 = tmp_path / "02 - slide2.mp4"
            v1.write_bytes(b"video1")
            v2.write_bytes(b"video2")
            task = DownloadTask(
                url="https://www.instagram.com/p/ABC/",
                media_type="video",
                quality_label="Melhor qualidade (Original MP4)",
                output_dir=tmp,
                title="Carrossel Teste",
                downloaded_files=[str(v1), str(v2)],
            )
            z = create_task_zip(task, tmp_path / "_zips")
            self.assertIsNotNone(z)
            with zipfile.ZipFile(z, "r") as zf:
                self.assertEqual(sorted(zf.namelist()), ["01 - slide1.mp4", "02 - slide2.mp4"])

        events: list[str] = []
        mgr = DownloadManager(on_event=lambda et, _p: events.append(et))
        try:
            t = DownloadTask(
                url="https://www.instagram.com/reel/ABC/",
                media_type="video",
                quality_label="Melhor qualidade (Original MP4)",
                output_dir=tempfile.gettempdir(),
            )
            mgr.cancel_task(t.task_id)
            mgr.enqueue(t)
        finally:
            mgr.shutdown()
        self.assertIn("task_added", events)

    def test_fetch_info_photo_post_and_carousel(self) -> None:
        fake_single = {
            "id": "Photo123",
            "title": "Foto Teste",
            "uploader": "Autora",
            "formats": [],
            "thumbnails": [
                {"url": "https://cdn.example.com/small.jpg", "width": 320, "height": 320},
                {"url": "https://cdn.example.com/full.jpg", "width": 1080, "height": 1350},
            ],
        }
        fake_ydl_cm = MagicMock()
        fake_ydl_cm.__enter__.return_value.extract_info.return_value = fake_single
        with patch("downloader.YoutubeDL", return_value=fake_ydl_cm) as ydl_cls:
            info = fetch_instagram_info("https://www.instagram.com/p/Photo123/")
            called_opts = ydl_cls.call_args[0][0]
            self.assertTrue(called_opts.get("ignore_no_formats_error"))
            self.assertTrue(info.has_photos)
            self.assertFalse(info.has_videos)
            self.assertEqual(info.duration_text, "Foto")
            self.assertEqual(info.thumbnail_url, "https://cdn.example.com/full.jpg")

    def test_fallback_image_urls_download_without_cookies(self) -> None:
        from PIL import Image
        import io
        import time

        buf = io.BytesIO()
        Image.new("RGB", (120, 120), (30, 144, 255)).save(buf, format="JPEG")
        jpg_bytes = buf.getvalue()

        fake_ydl_cm = MagicMock()
        fake_ydl_cm.__enter__.return_value.extract_info.side_effect = RuntimeError("login required")

        with tempfile.TemporaryDirectory() as tmp:
            mgr = DownloadManager(on_event=lambda _et, _p: None)
            try:
                task = DownloadTask(
                    url="https://www.instagram.com/p/PhotoDom/",
                    media_type="photo",
                    quality_label="Melhor qualidade (JPG Original)",
                    output_dir=tmp,
                    fallback_image_urls=[
                        "https://scontent-gru2-1.cdninstagram.com/v/photo1.jpg",
                        "https://evil.example.org/not_allowed.jpg",
                    ],
                )
                with (
                    patch("downloader.YoutubeDL", return_value=fake_ydl_cm),
                    patch("downloader._fetch_image_bytes", return_value=jpg_bytes),
                ):
                    mgr.enqueue(task)
                    deadline = time.monotonic() + 5.0
                    while task.status not in ("Concluído", "Erro", "Cancelado") and time.monotonic() < deadline:
                        time.sleep(0.05)

                self.assertEqual(task.status, "Concluído")
                self.assertEqual(len(task.downloaded_files), 1)
                self.assertTrue(Path(task.downloaded_files[0]).is_file())
            finally:
                mgr.shutdown()


class WebServerTests(unittest.TestCase):
    def setUp(self) -> None:
        from config import DATA_DIR

        self._config_path = CONFIG_PATH
        self._had_config = CONFIG_PATH.exists()
        self._backup = CONFIG_PATH.read_text(encoding="utf-8") if self._had_config else None
        self._browser_cookies = DATA_DIR / "browser_cookies.txt"
        self._had_cookies = self._browser_cookies.exists()
        self._cookies_backup = (
            self._browser_cookies.read_text(encoding="utf-8") if self._had_cookies else None
        )

    def tearDown(self) -> None:
        if self._had_config and self._backup is not None:
            self._config_path.write_text(self._backup, encoding="utf-8")
        elif not self._had_config and self._config_path.exists():
            self._config_path.unlink()
        if self._had_cookies and self._cookies_backup is not None:
            self._browser_cookies.write_text(self._cookies_backup, encoding="utf-8")
        elif not self._had_cookies and self._browser_cookies.exists():
            self._browser_cookies.unlink()

    def test_embedded_web_server_and_pin(self) -> None:
        port = _free_port()
        pin = "7744"
        old_env = os.environ.get("INSTAFLOW_PIN")
        os.environ.pop("INSTAFLOW_PIN", None)
        srv = EmbeddedWebServer(port=port, pin_provider=lambda: pin)
        try:
            self.assertTrue(srv.start(port))
            base = f"http://127.0.0.1:{port}"

            with urllib.request.urlopen(f"{base}/api/health", timeout=5) as resp:
                health = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(health["auth_required"])
                self.assertTrue(health["ffmpeg_ready"])

            with urllib.request.urlopen(f"{base}/manifest.json", timeout=5) as resp:
                manifest = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(manifest["short_name"], "InstaFlow")

            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"{base}/api/options", timeout=5)
            self.assertEqual(ctx.exception.code, 401)

            req = urllib.request.Request(f"{base}/api/options", headers={"X-Instaflow-Pin": pin})
            with urllib.request.urlopen(req, timeout=5) as resp:
                opts = json.loads(resp.read().decode("utf-8"))
                self.assertIn("Compatível H.264 (WhatsApp / Celular)", opts["video_qualities"])
                self.assertIn("Melhor qualidade (JPG Original)", opts["photo_formats"])

            # Cookie sync and clear
            cookie_body = json.dumps(
                {"cookies_txt": "# Netscape HTTP Cookie File\n.instagram.com\tTRUE\t/\tTRUE\t9999999999\tsessionid\tabc123\n"}
            ).encode("utf-8")
            sync_req = urllib.request.Request(
                f"{base}/api/cookies/sync",
                data=cookie_body,
                headers={"X-Instaflow-Pin": pin, "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(sync_req, timeout=5) as resp:
                sync_res = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(sync_res["ok"])
                self.assertTrue(sync_res["has_sessionid"])

            status_req = urllib.request.Request(f"{base}/api/cookies/status", headers={"X-Instaflow-Pin": pin})
            with urllib.request.urlopen(status_req, timeout=5) as resp:
                self.assertTrue(json.loads(resp.read().decode("utf-8"))["configured"])

            del_req = urllib.request.Request(
                f"{base}/api/cookies/sync",
                headers={"X-Instaflow-Pin": pin},
                method="DELETE",
            )
            with urllib.request.urlopen(del_req, timeout=5) as resp:
                self.assertFalse(json.loads(resp.read().decode("utf-8"))["configured"])

            self.assertEqual(make_qr_pil_image(base, size_px=120).size, (120, 120))
            self.assertIsInstance(get_lan_ips(), list)
        finally:
            srv.stop()
            if old_env is not None:
                os.environ["INSTAFLOW_PIN"] = old_env


class GuiSmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._config_path = CONFIG_PATH
        self._had_config = CONFIG_PATH.exists()
        self._backup = CONFIG_PATH.read_text(encoding="utf-8") if self._had_config else None

    def tearDown(self) -> None:
        if self._had_config and self._backup is not None:
            self._config_path.write_text(self._backup, encoding="utf-8")
        elif not self._had_config and self._config_path.exists():
            self._config_path.unlink()

    def test_gui_startup_carousel_picker_and_teardown(self) -> None:
        from app import MODE_AUDIO_LABEL, InstaFlowApp
        from dialogs import CollectionSelectorDialog

        app = InstaFlowApp()
        try:
            app.withdraw()
            app.update()
            app.mode_var.set(MODE_AUDIO_LABEL)
            app._on_mode_changed(MODE_AUDIO_LABEL)
            self.assertIn("MP3 (320 kbps)", app.quality_menu.cget("values"))

            entries = [
                CollectionEntry(index=1, media_id="m1", title="Slide 1", url="https://www.instagram.com/p/A/", duration_text="00:15"),
                CollectionEntry(index=2, media_id="m2", title="Slide 2", url="https://www.instagram.com/p/A/", duration_text="00:22"),
            ]
            info = MediaInfo(
                url="https://www.instagram.com/p/A/",
                kind="post",
                title="Carrossel Teste",
                uploader="criador",
                duration_text="2 vídeos",
                is_collection=True,
                item_count=2,
                entries=entries,
            )
            app._handle_ui_event("info_loaded", info)
            self.assertEqual(app._selected_indices, {1, 2})

            dlg = CollectionSelectorDialog(
                app,
                collection_title=info.title,
                entries=entries,
                selected_indices={1, 2},
                on_apply=app._on_collection_applied,
            )
            dlg.update()
            dlg._checkbox_vars[2].set(False)
            dlg._confirm()
            self.assertEqual(app._selected_indices, {1})
        finally:
            app._on_close()


if __name__ == "__main__":
    unittest.main()
