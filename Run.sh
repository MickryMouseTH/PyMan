#!/usr/bin/env bash
#
# Run.sh — สคริปต์รัน PyMan (API Client แบบ Postman)
# ใช้งาน:  ./Run.sh
#
set -euo pipefail

# ไปยังโฟลเดอร์ที่สคริปต์นี้อยู่ (ให้หา LogLibrary.py / pyman.py เจอเสมอ)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# เลือกตัว Python
PYTHON="${PYTHON:-python3}"
if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "ไม่พบ $PYTHON — กรุณาติดตั้ง Python 3 ก่อน" >&2
    exit 1
fi

echo "ตรวจสอบ dependencies..."
# ติดตั้งไลบรารีที่จำเป็นถ้ายังไม่มี (requests, loguru, customtkinter; cryptography เป็น optional)
$PYTHON - <<'PYCHECK' || NEED_INSTALL=1
import importlib.util, sys
missing = [m for m in ("requests", "loguru", "customtkinter", "PIL",
                       "websocket", "grpc", "pika", "paho") if importlib.util.find_spec(m) is None]
sys.exit(1 if missing else 0)
PYCHECK

if [ "${NEED_INSTALL:-0}" = "1" ]; then
    echo "กำลังติดตั้ง dependencies..."
    $PYTHON -m pip install --user requests loguru customtkinter pillow cryptography \
        websocket-client grpcio grpcio-reflection pika paho-mqtt
fi

echo "เริ่มโปรแกรม PyMan..."
exec "$PYTHON" pyman.py
