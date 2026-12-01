#!/usr/bin/env bash
#
# build_linux.sh — สร้าง PyMan สำหรับ Ubuntu desktop (x86_64) ด้วย PyInstaller ภายใน Docker
# ใช้งาน:  ./build_linux.sh            (ค่าเริ่มต้น amd64)
#          ARCH=arm64 ./build_linux.sh  (ถ้าต้องการ build สำหรับ ARM)
# ผลลัพธ์: dist/linux/PyMan (ไฟล์เดียว), dist/linux/PyMan.desktop, dist/linux/pyman.png
#
# ใช้ ubuntu:22.04 เป็นฐาน เพื่อให้ glibc ต่ำพอ — ไฟล์ที่ได้รันได้บน Ubuntu 22.04 ขึ้นไป
# PyInstaller cross-compile ไม่ได้ จึงต้อง build ใน container ของ Linux
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ARCH="${ARCH:-amd64}"
IMAGE="${IMAGE:-ubuntu:22.04}"

command -v docker >/dev/null 2>&1 || { echo "ต้องมี Docker" >&2; exit 1; }

echo "=== build PyMan สำหรับ linux/$ARCH ด้วย $IMAGE ==="
docker run --rm --platform "linux/$ARCH" \
    -v "$SCRIPT_DIR":/src \
    -e HOST_UID="$(id -u)" -e HOST_GID="$(id -g)" \
    -w /tmp \
    "$IMAGE" bash -euo pipefail -c '
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends python3 python3-tk python3-venv python3-dev binutils ca-certificates >/dev/null
python3 -m venv /opt/venv
/opt/venv/bin/pip install -q --upgrade pip
/opt/venv/bin/pip install -q requests loguru customtkinter pillow websocket-client \
    grpcio grpcio-reflection pika paho-mqtt pyinstaller
cp -r /src/pyman.py /src/AppLogo.png /tmp/
cd /tmp
/opt/venv/bin/python -m PyInstaller --noconfirm --onefile --windowed --name PyMan \
    --workpath /tmp/build --distpath /tmp/dist --specpath /tmp/build \
    --collect-all customtkinter \
    --add-data "/tmp/AppLogo.png:." \
    --hidden-import PIL._tkinter_finder \
    --hidden-import websocket --hidden-import pika --hidden-import paho.mqtt.client \
    --collect-all grpc --collect-all grpc_reflection \
    pyman.py
mkdir -p /src/dist/linux
cp /tmp/dist/PyMan /src/dist/linux/PyMan
cp /tmp/AppLogo.png /src/dist/linux/pyman.png
cat > /src/dist/linux/PyMan.desktop <<EOF
[Desktop Entry]
Type=Application
Name=PyMan
Comment=API Client (Postman-like) ทำงานในเครื่อง ไม่ต้อง login
Exec=PyMan
Icon=pyman
Terminal=false
Categories=Development;Network;
StartupWMClass=PyMan
EOF
chown -R "$HOST_UID:$HOST_GID" /src/dist/linux
echo "glibc ที่ใช้ build: $(ldd --version | head -1)"
'

cat <<EOF

=== เสร็จสิ้น ===
ไฟล์อยู่ที่: dist/linux/  ($(du -sh "$SCRIPT_DIR/dist/linux/PyMan" | cut -f1))
ติดตั้งบน Ubuntu (ต่อผู้ใช้):
  install -Dm755 PyMan        ~/.local/bin/PyMan
  install -Dm644 pyman.png    ~/.local/share/icons/hicolor/256x256/apps/pyman.png
  install -Dm644 PyMan.desktop ~/.local/share/applications/PyMan.desktop
(Exec=PyMan ต้องอยู่ใน PATH — ~/.local/bin อยู่ใน PATH ของ Ubuntu ตามค่าเริ่มต้น)
แนะนำให้มีฟอนต์ไทย: sudo apt install fonts-thai-tlwg (หรือ fonts-noto-core)
config/log อยู่ที่ ~/.pyman/
EOF
