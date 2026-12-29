#!/data/data/com.termux/files/usr/bin/bash
set -e

echo "== InstaFlow Android (Termux) =="
pkg update -y
pkg install -y python ffmpeg libjpeg-turbo

python -m pip install --upgrade pip
pip install -r requirements-server.txt

export INSTAFLOW_DOWNLOAD_DIR="$HOME/storage/downloads/InstaFlow"
mkdir -p "$INSTAFLOW_DOWNLOAD_DIR"

echo ""
echo "Abra no Chrome do Android: http://127.0.0.1:8766"
echo ""
python server.py
