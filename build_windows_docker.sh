#!/usr/bin/env bash
#
# build_windows_docker.sh — สร้าง PyMan.exe (Windows x86-64) จาก macOS/Linux ผ่าน Docker + Wine
# ใช้งาน:  ./build_windows_docker.sh
# ผลลัพธ์: dist/windows/PyMan.exe
#
# ใช้ image tobix/pywine (Python สำหรับ Windows ที่รันใน Wine) — PyInstaller cross-compile ไม่ได้
# ถ้ามีเครื่อง Windows จริง แนะนำ build.bat (เป็นวิธีหลักที่รองรับ)
#
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMAGE="${IMAGE:-tobix/pywine:3.12}"
command -v docker >/dev/null 2>&1 || { echo "ต้องมี Docker" >&2; exit 1; }

docker run --rm --platform linux/amd64 \
    -v "$SCRIPT_DIR":/src \
    -e HOST_UID="$(id -u)" -e HOST_GID="$(id -g)" \
    "$IMAGE" bash -euo pipefail -c '
mkdir -p /tmp/w && cp /src/pyman.py /src/AppLogo.png /tmp/w/ && cd /tmp/w
export WINEDEBUG=-all
wine python -m pip install -q --upgrade pip
wine python -m pip install -q requests loguru customtkinter pillow websocket-client \
    grpcio grpcio-reflection pika paho-mqtt pyinstaller
wine python -c "from PIL import Image; Image.open(\"AppLogo.png\").convert(\"RGBA\").save(\"AppLogo.ico\", sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"
wine python -m PyInstaller --noconfirm --onefile --windowed --name PyMan \
    --icon "Z:\\tmp\\w\\AppLogo.ico" \
    --workpath build --distpath dist --specpath build \
    --collect-all customtkinter \
    --add-data "Z:\\tmp\\w\\AppLogo.png;." \
    --hidden-import PIL._tkinter_finder \
    --hidden-import websocket --hidden-import pika --hidden-import paho.mqtt.client \
    --collect-all grpc --collect-all grpc_reflection \
    pyman.py
mkdir -p /src/dist/windows
cp dist/PyMan.exe /src/dist/windows/PyMan.exe
chown -R "$HOST_UID:$HOST_GID" /src/dist/windows
'
echo "ไฟล์อยู่ที่: dist/windows/PyMan.exe ($(du -sh "$SCRIPT_DIR/dist/windows/PyMan.exe" | cut -f1))"
