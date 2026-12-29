#!/data/data/com.termux/files/usr/bin/bash
set -e

echo "== TubeFlow Android (Termux) =="
pkg update -y
pkg install -y python ffmpeg nodejs libjpeg-turbo

python -m pip install --upgrade pip
pip install -r requirements-server.txt

export TUBEFLOW_DOWNLOAD_DIR="$HOME/storage/downloads/TubeFlow"
mkdir -p "$TUBEFLOW_DOWNLOAD_DIR"

echo ""
echo "Abra no Chrome do Android: http://127.0.0.1:8765"
echo "Dica: toque no menu do Chrome -> 'Instalar aplicativo' para criar o icone na tela inicial."
echo ""
python server.py
