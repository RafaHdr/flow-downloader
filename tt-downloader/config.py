from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

APP_NAME = "TikFlow Downloader"
APP_VERSION = "1.0.0"

if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
else:
    APP_DIR = Path(__file__).resolve().parent
    RESOURCE_DIR = APP_DIR

BASE_DIR = APP_DIR
DATA_DIR = Path(os.environ.get("TIKFLOW_DATA_DIR", str(APP_DIR)))
CONFIG_PATH = DATA_DIR / "config.json"


def default_output_dir() -> Path:
    env_dir = os.environ.get("TIKFLOW_DOWNLOAD_DIR")
    if env_dir:
        return Path(env_dir)
    return Path.home() / "Downloads" / "TikFlow"


VIDEO_QUALITY_OPTIONS: dict[str, str] = {
    "Sem marca d'água (Melhor qualidade)": "no_wm_best",
    "Sem marca d'água (Compatível H.264 / WhatsApp)": "no_wm_h264",
    "HD 720p (Sem marca d'água)": "no_wm_720",
    "Com marca d'água (Download oficial)": "watermarked",
}

AUDIO_FORMAT_OPTIONS: dict[str, dict[str, str]] = {
    "MP3 (320 kbps)": {"codec": "mp3", "quality": "320", "ext": "mp3"},
    "MP3 (192 kbps)": {"codec": "mp3", "quality": "192", "ext": "mp3"},
    "M4A (AAC)": {"codec": "m4a", "quality": "0", "ext": "m4a"},
    "WAV (Sem perda)": {"codec": "wav", "quality": "0", "ext": "wav"},
}

COOKIE_SOURCE_OPTIONS: dict[str, str] = {
    "Nenhum (Público)": "none",
    "Arquivo cookies.txt": "file",
    "Navegador Firefox": "firefox",
    "Navegador Chrome": "chrome",
    "Navegador Edge": "edge",
    "Navegador Brave": "brave",
}


@dataclass
class AppConfig:
    output_dir: str = ""
    media_type: str = "video"
    video_quality_label: str = "Sem marca d'água (Melhor qualidade)"
    audio_format_label: str = "MP3 (320 kbps)"
    cookie_source_label: str = "Nenhum (Público)"
    cookie_file_path: str = ""
    embed_metadata: bool = True
    create_collection_subfolder: bool = True
    profile_limit: int = 20
    server_port: int = 8767
    server_pin: str = ""

    def __post_init__(self) -> None:
        if not self.output_dir:
            self.output_dir = str(default_output_dir())
        if self.media_type not in ("video", "audio"):
            self.media_type = "video"
        if self.video_quality_label not in VIDEO_QUALITY_OPTIONS:
            self.video_quality_label = "Sem marca d'água (Melhor qualidade)"
        if self.audio_format_label not in AUDIO_FORMAT_OPTIONS:
            self.audio_format_label = "MP3 (320 kbps)"
        if self.cookie_source_label not in COOKIE_SOURCE_OPTIONS:
            self.cookie_source_label = "Nenhum (Público)"
        if not isinstance(self.profile_limit, int) or self.profile_limit < 1:
            self.profile_limit = 20
        if not isinstance(self.server_port, int) or not (1024 <= self.server_port <= 65535):
            self.server_port = 8767
        if not isinstance(self.server_pin, str):
            self.server_pin = ""

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> AppConfig:
        if not path.exists():
            cfg = cls()
            cfg.save(path)
            return cfg
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return cls()
            valid_fields = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
            return cls(**valid_fields)
        except Exception:
            return cls()

    def save(self, path: Path = CONFIG_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
