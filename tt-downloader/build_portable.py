from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from downloader import detect_ffmpeg

ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / "dist"
APP_NAME = "TikFlow"


def main() -> int:
    pyinstaller_args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        APP_NAME,
        "--add-data",
        f"{ROOT / 'web'};web",
        "--collect-all",
        "customtkinter",
        "--collect-all",
        "yt_dlp",
        "--collect-all",
        "curl_cffi",
        "--collect-all",
        "qrcode",
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols",
        "--hidden-import",
        "uvicorn.protocols.http",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.lifespan",
        "--hidden-import",
        "uvicorn.lifespan.on",
        str(ROOT / "app.py"),
    ]

    print("Compilando pacote portátil TikFlow com PyInstaller...")
    result = subprocess.run(pyinstaller_args, cwd=str(ROOT))
    if result.returncode != 0:
        print("Falha ao compilar pacote portátil.")
        return result.returncode

    bundle_dir = DIST_DIR / APP_NAME
    tools_dir = bundle_dir / "tools"
    tools_dir.mkdir(parents=True, exist_ok=True)

    ffmpeg_path = detect_ffmpeg()
    if ffmpeg_path and Path(ffmpeg_path).is_file():
        print(f"Copiando FFmpeg para pacote portátil: {ffmpeg_path}")
        shutil.copy2(ffmpeg_path, tools_dir / "ffmpeg.exe")

    cfg_file = bundle_dir / "config.json"
    if cfg_file.exists():
        cfg_file.unlink()

    print(f"\nPacote portátil pronto em: {bundle_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
