from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from downloader import detect_ffmpeg, detect_js_runtimes

ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"
APP_NAME = "TubeFlow"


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
        "yt_dlp_ejs",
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

    print("Compilando executável portátil com PyInstaller...")
    result = subprocess.run(pyinstaller_args, cwd=str(ROOT))
    if result.returncode != 0:
        print("Falha ao gerar executável portátil.")
        return result.returncode

    bundle_dir = DIST_DIR / APP_NAME
    tools_dir = bundle_dir / "tools"
    tools_dir.mkdir(parents=True, exist_ok=True)

    ffmpeg_path = detect_ffmpeg()
    if ffmpeg_path and Path(ffmpeg_path).is_file():
        print(f"Copiando FFmpeg para pacote portátil: {ffmpeg_path}")
        shutil.copy2(ffmpeg_path, tools_dir / "ffmpeg.exe")
    else:
        print("AVISO: ffmpeg.exe não encontrado para incluir no pacote portátil.")

    js_runtimes = detect_js_runtimes()
    for name in ("deno", "node"):
        if name in js_runtimes:
            src = Path(js_runtimes[name]["path"])
            if src.is_file():
                print(f"Copiando runtime {name} para pacote portátil: {src}")
                shutil.copy2(src, tools_dir / src.name)
                break

    print(f"\nPacote portátil pronto em: {bundle_dir}")
    print("Você pode compactar esta pasta em .zip e enviar para qualquer PC Windows.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
