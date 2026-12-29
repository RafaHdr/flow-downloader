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
    CollectionEntry,
    DownloadManager,
    DownloadTask,
    MediaInfo,
    build_ydl_options,
    classify_tiktok_url,
    compress_indices_to_playlist_items,
    create_task_zip,
    detect_ffmpeg,
    normalize_tiktok_url,
    translate_tiktok_error,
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
                video_quality_label="Sem marca d'água (Compatível H.264 / WhatsApp)",
                audio_format_label="M4A (AAC)",
                profile_limit=15,
                server_port=8767,
                server_pin="1234",
            )
            cfg.save(cfg_path)
            loaded = AppConfig.load(cfg_path)
            self.assertEqual(loaded.media_type, "audio")
            self.assertEqual(loaded.audio_format_label, "M4A (AAC)")
            self.assertEqual(loaded.profile_limit, 15)
            self.assertEqual(loaded.server_pin, "1234")


class TikTokDownloaderUnitTests(unittest.TestCase):
    def test_normalize_and_classify_urls(self) -> None:
        clean = normalize_tiktok_url(
            "https://tiktok.com/@tiktok/video/7720388795207634207?is_from_webapp=1&sender_device=pc"
        )
        self.assertEqual(clean, "https://www.tiktok.com/@tiktok/video/7720388795207634207")
        self.assertEqual(classify_tiktok_url(clean), "video")

        short = normalize_tiktok_url("vm.tiktok.com/ZM123456/")
        self.assertEqual(short, "https://vm.tiktok.com/ZM123456/")
        self.assertEqual(classify_tiktok_url(short), "shortlink")

        prof = normalize_tiktok_url("https://m.tiktok.com/@tiktok")
        self.assertEqual(prof, "https://www.tiktok.com/@tiktok")
        self.assertEqual(classify_tiktok_url(prof), "profile")

        snd = normalize_tiktok_url("https://www.tiktok.com/music/original-sound-12345")
        self.assertEqual(classify_tiktok_url(snd), "sound")

        with self.assertRaises(ValueError):
            normalize_tiktok_url("https://www.youtube.com/watch?v=123")
        with self.assertRaises(ValueError):
            normalize_tiktok_url("")

    def test_error_translation(self) -> None:
        self.assertIn("carrossel de fotos", translate_tiktok_error("ERROR: Unsupported URL: https://www.tiktok.com/@a/photo/1"))
        self.assertIn("privado", translate_tiktok_error("\x1b[0;31mERROR:\x1b[0m This video is private"))
        self.assertIn("bloqueou", translate_tiktok_error("HTTP Error 403 / captcha required"))

    def test_build_options_nowm_h264_and_audio(self) -> None:
        self.assertIsNotNone(detect_ffmpeg())
        self.assertEqual(compress_indices_to_playlist_items([1, 2, 3, 5]), "1-3,5")

        with tempfile.TemporaryDirectory() as tmp:
            h264_task = DownloadTask(
                url="https://www.tiktok.com/@tiktok/video/7720388795207634207",
                media_type="video",
                quality_label="Sem marca d'água (Compatível H.264 / WhatsApp)",
                output_dir=tmp,
            )
            v_opts = build_ydl_options(h264_task, lambda _d: None, lambda _d: None)
            self.assertIn("watermarked", v_opts["format"])
            self.assertIn("h264", v_opts["format"])
            self.assertEqual(v_opts["merge_output_format"], "mp4")

            prof_task = DownloadTask(
                url="https://www.tiktok.com/@tiktok",
                media_type="video",
                quality_label="Sem marca d'água (Melhor qualidade)",
                output_dir=tmp,
                selected_indices=[1, 2],
                collection_total=2,
                kind="profile",
            )
            p_opts = build_ydl_options(prof_task, lambda _d: None, lambda _d: None)
            self.assertEqual(p_opts["playlist_items"], "1-2")

            mp3_task = DownloadTask(
                url="https://www.tiktok.com/@tiktok/video/7720388795207634207",
                media_type="audio",
                quality_label="MP3 (320 kbps)",
                output_dir=tmp,
                embed_metadata=True,
            )
            a_opts = build_ydl_options(mp3_task, lambda _d: None, lambda _d: None)
            keys = [pp["key"] for pp in a_opts["postprocessors"]]
            self.assertIn("FFmpegExtractAudio", keys)
            self.assertIn("EmbedThumbnail", keys)

    def test_create_task_zip_and_manager_cancel(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            v1 = tmp_path / "01 - v1.mp4"
            v2 = tmp_path / "02 - v2.mp4"
            v1.write_bytes(b"v1")
            v2.write_bytes(b"v2")
            task = DownloadTask(
                url="https://www.tiktok.com/@tiktok",
                media_type="video",
                quality_label="Sem marca d'água (Melhor qualidade)",
                output_dir=tmp,
                title="Perfil Teste",
                downloaded_files=[str(v1), str(v2)],
            )
            z = create_task_zip(task, tmp_path / "_zips")
            self.assertIsNotNone(z)
            with zipfile.ZipFile(z, "r") as zf:
                self.assertEqual(sorted(zf.namelist()), ["01 - v1.mp4", "02 - v2.mp4"])

        events: list[str] = []
        mgr = DownloadManager(on_event=lambda et, _p: events.append(et))
        try:
            t = DownloadTask(
                url="https://www.tiktok.com/@tiktok/video/7720388795207634207",
                media_type="video",
                quality_label="Sem marca d'água (Melhor qualidade)",
                output_dir=tempfile.gettempdir(),
            )
            mgr.cancel_task(t.task_id)
            mgr.enqueue(t)
        finally:
            mgr.shutdown()
        self.assertIn("task_added", events)


class WebServerTests(unittest.TestCase):
    def test_embedded_web_server_and_pin(self) -> None:
        port = _free_port()
        pin = "5522"
        old_env = os.environ.get("TIKFLOW_PIN")
        os.environ.pop("TIKFLOW_PIN", None)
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
                self.assertEqual(manifest["short_name"], "TikFlow")

            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"{base}/api/options", timeout=5)
            self.assertEqual(ctx.exception.code, 401)

            req = urllib.request.Request(f"{base}/api/options", headers={"X-Tikflow-Pin": pin})
            with urllib.request.urlopen(req, timeout=5) as resp:
                opts = json.loads(resp.read().decode("utf-8"))
                self.assertIn("Sem marca d'água (Melhor qualidade)", opts["video_qualities"])

            self.assertEqual(make_qr_pil_image(base, size_px=120).size, (120, 120))
            self.assertIsInstance(get_lan_ips(), list)
        finally:
            srv.stop()
            if old_env is not None:
                os.environ["TIKFLOW_PIN"] = old_env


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

    def test_gui_startup_profile_picker_and_teardown(self) -> None:
        from app import MODE_AUDIO_LABEL, TikFlowApp
        from dialogs import CollectionSelectorDialog

        app = TikFlowApp()
        try:
            app.withdraw()
            app.update()
            app.mode_var.set(MODE_AUDIO_LABEL)
            app._on_mode_changed(MODE_AUDIO_LABEL)
            self.assertIn("MP3 (320 kbps)", app.quality_menu.cget("values"))

            entries = [
                CollectionEntry(index=1, media_id="t1", title="Video 1", url="https://www.tiktok.com/@tiktok/video/1", duration_text="00:18"),
                CollectionEntry(index=2, media_id="t2", title="Video 2", url="https://www.tiktok.com/@tiktok/video/2", duration_text="00:25"),
            ]
            info = MediaInfo(
                url="https://www.tiktok.com/@tiktok",
                kind="profile",
                title="@tiktok (2 vídeos)",
                uploader="tiktok",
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
