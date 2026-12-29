#!/data/data/com.termux/files/usr/bin/bash
set -e

echo "== TikFlow Android (Termux) =="
pkg update -y
pkg install -y python ffmpeg libjpeg-turbo

python -m pip install --upgrade pip
pip install -r requirements-server.txt

export TIKFLOW_DOWNLOAD_DIR="$HOME/storage/downloads/TikFlow"
mkdir -p "$TIKFLOW_DOWNLOAD_DIR"

echo ""
echo "Abra no Chrome do Android: http://127.0.0.1:8767"
echo ""
python server.py
