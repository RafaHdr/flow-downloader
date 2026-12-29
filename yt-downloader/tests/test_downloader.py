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

from config import CONFIG_PATH, AppConfig
from downloader import (
    DownloadManager,
    DownloadTask,
    MediaInfo,
    PlaylistEntry,
    build_ydl_options,
    compress_indices_to_playlist_items,
    create_task_zip,
    detect_ffmpeg,
    detect_js_runtimes,
    format_bytes,
    format_duration,
    format_eta,
    format_speed,
    is_youtube_playlist_url,
    translate_youtube_error,
    validate_url,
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
                video_quality_label="4K (2160p)",
                audio_format_label="FLAC (Lossless)",
                embed_metadata=False,
                download_playlist=True,
                server_port=8888,
                server_pin="1234",
            )
            cfg.save(cfg_path)
            loaded = AppConfig.load(cfg_path)
            self.assertEqual(loaded.output_dir, tmp)
            self.assertEqual(loaded.media_type, "audio")
            self.assertEqual(loaded.audio_format_label, "FLAC (Lossless)")
            self.assertFalse(loaded.embed_metadata)
            self.assertTrue(loaded.download_playlist)
            self.assertEqual(loaded.server_port, 8888)
            self.assertEqual(loaded.server_pin, "1234")


class DownloaderUnitTests(unittest.TestCase):
    def test_validate_url(self) -> None:
        self.assertEqual(
            validate_url("  https://www.youtube.com/watch?v=dQw4w9WgXcQ  "),
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )
        with self.assertRaises(ValueError):
            validate_url("")
        with self.assertRaises(ValueError):
            validate_url("not-a-url")

    def test_playlist_detection_and_index_compression(self) -> None:
        pure, has_list = is_youtube_playlist_url("https://www.youtube.com/playlist?list=PL123")
        self.assertTrue(pure)
        self.assertTrue(has_list)

        pure2, has_list2 = is_youtube_playlist_url("https://www.youtube.com/watch?v=abc&list=PL123")
        self.assertFalse(pure2)
        self.assertTrue(has_list2)

        pure3, has_list3 = is_youtube_playlist_url("https://youtu.be/abc123")
        self.assertFalse(pure3)
        self.assertFalse(has_list3)

        self.assertEqual(compress_indices_to_playlist_items([1, 2, 3, 5, 7, 8, 9]), "1-3,5,7-9")
        self.assertEqual(compress_indices_to_playlist_items([4]), "4")

    def test_formatters(self) -> None:
        self.assertEqual(format_duration(125), "02:05")
        self.assertEqual(format_duration(3661), "01:01:01")
        self.assertEqual(format_duration(None), "Ao vivo / Desconhecida")
        self.assertEqual(format_bytes(1024 * 1024), "1.0 MB")
        self.assertEqual(format_speed(2048), "2.0 KB/s")
        self.assertEqual(format_eta(65), "1m 05s")

    def test_environment_detection(self) -> None:
        self.assertIsNotNone(detect_ffmpeg())
        self.assertTrue(len(detect_js_runtimes()) >= 1)

    def test_error_translation_and_cookies(self) -> None:
        bot_err = translate_youtube_error(
            "ERROR: [youtube] F1rnREldxLY: Sign in to confirm you're not a bot. Use --cookies-from-browser or --cookies"
        )
        self.assertIn("Conectar Sessão YT", bot_err)
        self.assertIn("cookies.txt", translate_youtube_error("Could not copy Chrome cookie database"))

        with tempfile.TemporaryDirectory() as tmp:
            cf = Path(tmp) / "yt_cookies.txt"
            cf.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
            task = DownloadTask(
                url="https://www.youtube.com/watch?v=abc",
                media_type="video",
                quality_label="Full HD (1080p)",
                output_dir=tmp,
                cookie_source_label="Arquivo cookies.txt",
                cookie_file_path=str(cf),
            )
            opts = build_ydl_options(task, lambda _d: None, lambda _d: None)
            self.assertEqual(opts["cookiefile"], str(cf))

    def test_build_playlist_and_audio_options(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            playlist_task = DownloadTask(
                url="https://www.youtube.com/watch?v=abc&list=PLXYZ999",
                media_type="video",
                quality_label="Full HD (1080p)",
                output_dir=tmp,
                embed_metadata=True,
                download_playlist=True,
                selected_indices=[1, 2, 4, 5],
            )
            p_opts = build_ydl_options(playlist_task, lambda _d: None, lambda _d: None)
            self.assertEqual(p_opts["_resolved_target_url"], "https://www.youtube.com/playlist?list=PLXYZ999")
            self.assertEqual(p_opts["playlist_items"], "1-2,4-5")
            self.assertFalse(p_opts["noplaylist"])
            self.assertEqual(p_opts["ignoreerrors"], "only_download")

            wav_task = DownloadTask(
                url="https://www.youtube.com/watch?v=abc",
                media_type="audio",
                quality_label="WAV (Sem perda)",
                output_dir=tmp,
                embed_metadata=True,
            )
            w_opts = build_ydl_options(wav_task, lambda _d: None, lambda _d: None)
            w_keys = [pp["key"] for pp in w_opts["postprocessors"]]
            self.assertIn("FFmpegExtractAudio", w_keys)
            self.assertNotIn("EmbedThumbnail", w_keys)

    def test_create_task_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            f1 = tmp_path / "01 - Track One.mp3"
            f2 = tmp_path / "02 - Track Two.mp3"
            f1.write_bytes(b"track1")
            f2.write_bytes(b"track2")

            task = DownloadTask(
                url="https://www.youtube.com/playlist?list=PL123",
                media_type="audio",
                quality_label="MP3 (320 kbps)",
                output_dir=tmp,
                title="Minha Playlist: Teste",
                downloaded_files=[str(f1), str(f2)],
            )
            zpath = create_task_zip(task, tmp_path / "_zips")
            self.assertIsNotNone(zpath)
            self.assertTrue(zpath.is_file())
            with zipfile.ZipFile(zpath, "r") as zf:
                self.assertEqual(sorted(zf.namelist()), ["01 - Track One.mp3", "02 - Track Two.mp3"])

    def test_manager_shutdown_and_cancel(self) -> None:
        events: list[tuple[str, dict]] = []
        mgr = DownloadManager(on_event=lambda et, payload: events.append((et, payload)))
        try:
            task = DownloadTask(
                url="https://www.youtube.com/watch?v=abc",
                media_type="audio",
                quality_label="MP3 (320 kbps)",
                output_dir=tempfile.gettempdir(),
            )
            mgr.cancel_task(task.task_id)
            mgr.enqueue(task)
        finally:
            mgr.shutdown()
        self.assertTrue(any(et == "task_added" for et, _ in events))


class WebServerTests(unittest.TestCase):
    def setUp(self) -> None:
        from config import DATA_DIR

        self._config_path = CONFIG_PATH
        self._had_config = CONFIG_PATH.exists()
        self._backup = CONFIG_PATH.read_text(encoding="utf-8") if self._had_config else None
        self._yt_cookies = DATA_DIR / "youtube_cookies.txt"
        self._had_cookies = self._yt_cookies.exists()
        self._cookies_backup = (
            self._yt_cookies.read_text(encoding="utf-8") if self._had_cookies else None
        )

    def tearDown(self) -> None:
        if self._had_config and self._backup is not None:
            self._config_path.write_text(self._backup, encoding="utf-8")
        elif not self._had_config and self._config_path.exists():
            self._config_path.unlink()
        if self._had_cookies and self._cookies_backup is not None:
            self._yt_cookies.write_text(self._cookies_backup, encoding="utf-8")
        elif not self._had_cookies and self._yt_cookies.exists():
            self._yt_cookies.unlink()

    def test_embedded_web_server_routes_and_pin(self) -> None:
        port = _free_port()
        pin = "4479"
        old_env = os.environ.get("TUBEFLOW_PIN")
        os.environ.pop("TUBEFLOW_PIN", None)
        srv = EmbeddedWebServer(port=port, pin_provider=lambda: pin)
        try:
            started = srv.start(port)
            self.assertTrue(started)
            base = f"http://127.0.0.1:{port}"

            # Health & PWA assets
            with urllib.request.urlopen(f"{base}/api/health", timeout=5) as resp:
                health = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(health["auth_required"])
                self.assertTrue(health["ffmpeg_ready"])

            with urllib.request.urlopen(f"{base}/manifest.json", timeout=5) as resp:
                manifest = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(manifest["short_name"], "TubeFlow")

            # PIN blocked without header
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"{base}/api/options", timeout=5)
            self.assertEqual(ctx.exception.code, 401)

            # PIN accepted with header
            req = urllib.request.Request(f"{base}/api/options", headers={"X-TubeFlow-Pin": pin})
            with urllib.request.urlopen(req, timeout=5) as resp:
                opts = json.loads(resp.read().decode("utf-8"))
                self.assertIn("MP3 (320 kbps)", opts["audio_formats"])
                self.assertIn("Full HD (1080p)", opts["video_qualities"])

            cookie_body = json.dumps(
                {"cookies_txt": "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t9999999999\tLOGIN_INFO\tabc123\n"}
            ).encode("utf-8")
            sync_req = urllib.request.Request(
                f"{base}/api/cookies/sync",
                data=cookie_body,
                headers={"X-TubeFlow-Pin": pin, "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(sync_req, timeout=5) as resp:
                sync_res = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(sync_res["ok"])
                self.assertTrue(sync_res["has_session"])

            status_req = urllib.request.Request(f"{base}/api/cookies/status", headers={"X-TubeFlow-Pin": pin})
            with urllib.request.urlopen(status_req, timeout=5) as resp:
                self.assertTrue(json.loads(resp.read().decode("utf-8"))["configured"])

            del_req = urllib.request.Request(
                f"{base}/api/cookies/sync",
                headers={"X-TubeFlow-Pin": pin},
                method="DELETE",
            )
            with urllib.request.urlopen(del_req, timeout=5) as resp:
                self.assertFalse(json.loads(resp.read().decode("utf-8"))["configured"])

            qr_img = make_qr_pil_image(f"http://127.0.0.1:{port}", size_px=128)
            self.assertEqual(qr_img.size, (128, 128))
            self.assertIsInstance(get_lan_ips(), list)
        finally:
            srv.stop()
            if old_env is not None:
                os.environ["TUBEFLOW_PIN"] = old_env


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

    def test_gui_startup_playlist_selection_and_teardown(self) -> None:
        from app import MODE_AUDIO_LABEL, TubeFlowApp
        from dialogs import PlaylistSelectorDialog

        app = TubeFlowApp()
        try:
            app.withdraw()
            app.update()
            app.mode_var.set(MODE_AUDIO_LABEL)
            app._on_mode_changed(MODE_AUDIO_LABEL)
            self.assertIn("MP3 (320 kbps)", app.quality_menu.cget("values"))

            entries = [
                PlaylistEntry(index=1, video_id="a", title="Faixa 1", url="https://youtu.be/a", duration_text="03:10"),
                PlaylistEntry(index=2, video_id="b", title="Faixa 2", url="https://youtu.be/b", duration_text="04:05"),
            ]
            info = MediaInfo(
                url="https://www.youtube.com/playlist?list=PLTEST",
                title="Playlist Teste",
                uploader="Canal Teste",
                duration_text="2 itens",
                is_playlist=True,
                playlist_count=2,
                playlist_title="Playlist Teste",
                entries=entries,
            )
            app._handle_ui_event("info_loaded", info)
            self.assertTrue(app.playlist_var.get())
            self.assertEqual(app._selected_playlist_indices, {1, 2})

            dlg = PlaylistSelectorDialog(
                app,
                playlist_title="Playlist Teste",
                entries=entries,
                selected_indices={1, 2},
                on_apply=app._on_playlist_selection_applied,
            )
            dlg.update()
            dlg._checkbox_vars[2].set(False)
            dlg._confirm()
            self.assertEqual(app._selected_playlist_indices, {1})
        finally:
            app._on_close()


if __name__ == "__main__":
    unittest.main()
