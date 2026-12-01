#!/usr/bin/env bash
#
# build_mac.sh — สร้าง PyMan.app สำหรับ macOS ด้วย PyInstaller
# ใช้งาน:  ./build_mac.sh
# ผลลัพธ์: dist/PyMan.app   (แบบ onedir — เปิดเร็วกว่า onefile บน macOS)
#
# ขั้นตอน:
#   1. หา Python ที่มี Tk ใช้งานได้ (ตั้ง PYTHON=/path/to/python เองได้)
#      ถ้าไม่มี จะใช้ uv ดาวน์โหลด Python 3.13 มาไว้ใน .build-python/ (อยู่ในโปรเจกต์ ไม่แตะระบบ)
#   2. สร้าง virtualenv .venv-build/ แล้วติดตั้ง dependencies + PyInstaller ลงในนั้น
#   3. สร้าง AppLogo.icns จาก AppLogo.png ด้วย sips + iconutil
#   4. รัน PyInstaller (--windowed --onedir) แยก build/dist ของ macOS ไว้ที่ build/macos
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VENV="$SCRIPT_DIR/.venv-build"
WORK="$SCRIPT_DIR/build/macos"
DIST="$SCRIPT_DIR/dist"

has_tk() {
    "$1" -c "import tkinter; tkinter.Tk().destroy()" >/dev/null 2>&1
}

# ---------- 1) เลือก Python ----------
if [ ! -x "$VENV/bin/python" ] || ! has_tk "$VENV/bin/python"; then
    BASE_PY="${PYTHON:-}"
    if [ -z "$BASE_PY" ]; then
        for cand in python3.13 python3.12 python3; do
            p="$(command -v "$cand" 2>/dev/null || true)"
            if [ -n "$p" ] && has_tk "$p"; then BASE_PY="$p"; break; fi
        done
    fi
    rm -rf "$VENV"
    if [ -n "$BASE_PY" ]; then
        echo "ใช้ Python: $BASE_PY"
        "$BASE_PY" -m venv "$VENV"
    elif command -v uv >/dev/null 2>&1; then
        echo "ไม่พบ Python ที่มี Tk — ใช้ uv ดาวน์โหลด Python 3.13 ไว้ใน .build-python/"
        export UV_PYTHON_INSTALL_DIR="$SCRIPT_DIR/.build-python"
        uv python install 3.13
        uv venv --python 3.13 --managed-python --seed "$VENV"
    else
        echo "ไม่พบ Python ที่มี tkinter และไม่มี uv — ติดตั้ง python-tk หรือ uv ก่อน" >&2
        exit 1
    fi
fi
PY="$VENV/bin/python"
has_tk "$PY" || { echo "Python ใน $VENV ใช้ Tk ไม่ได้" >&2; exit 1; }
echo "Python สำหรับ build: $("$PY" -c 'import sys, tkinter; print(sys.version.split()[0], "Tk", tkinter.TkVersion)')"

# ---------- 2) dependencies ----------
DEPS="requests loguru customtkinter pillow websocket-client grpcio grpcio-reflection pika paho-mqtt pyinstaller"
if command -v uv >/dev/null 2>&1; then
    uv pip install --python "$PY" $DEPS
else
    "$PY" -m pip install --upgrade pip
    "$PY" -m pip install $DEPS
fi

# ---------- 3) ไอคอน .icns ----------
mkdir -p "$WORK"
ICONSET="$WORK/AppLogo.iconset"
rm -rf "$ICONSET"; mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
    sips -z $s $s AppLogo.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
    d=$((s * 2))
    sips -z $d $d AppLogo.png --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$WORK/AppLogo.icns"

# ---------- 4) PyInstaller ----------
rm -rf "$DIST/PyMan.app" "$DIST/PyMan" "$WORK/PyMan"
"$PY" -m PyInstaller \
    --noconfirm \
    --windowed \
    --onedir \
    --name PyMan \
    --icon "$WORK/AppLogo.icns" \
    --osx-bundle-identifier com.pyman.apiclient \
    --workpath "$WORK" \
    --distpath "$DIST" \
    --specpath "$WORK" \
    --collect-all customtkinter \
    --add-data "$SCRIPT_DIR/AppLogo.png:." \
    --hidden-import PIL._tkinter_finder \
    --hidden-import websocket \
    --hidden-import pika \
    --hidden-import paho.mqtt.client \
    --collect-all grpc \
    --collect-all grpc_reflection \
    pyman.py

# PyInstaller วาง onedir ที่ dist/PyMan ด้วย — ใช้แค่ .app จึงลบทิ้ง
rm -rf "$DIST/PyMan"

echo
echo "=== เสร็จสิ้น ==="
echo "แอปอยู่ที่: $DIST/PyMan.app  ($(du -sh "$DIST/PyMan.app" | cut -f1))"
echo "config/log อยู่ที่ ~/.pyman/ (config.json, logs/PyMan.log)"
