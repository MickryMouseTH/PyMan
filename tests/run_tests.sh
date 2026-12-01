#!/usr/bin/env bash
#
# run_tests.sh — ระบบทดสอบ PyMan บน Docker
#   1. เปิด broker: Mosquitto (MQTT :1883) + RabbitMQ (:5672) ด้วย Docker
#   2. เปิด gRPC test server (Health + Reflection ที่ :50999)
#   3. รัน integration_test.py ทดสอบ ส่ง+รับ ทุกโปรโตคอลกับบริการจริง
#   4. เก็บกวาด container/process ให้เมื่อจบ
#
set -u
cd "$(dirname "$0")"

echo "=== เตรียม broker บน Docker ==="
docker rm -f pyman-test-mqtt pyman-test-rabbit >/dev/null 2>&1 || true
docker run -d --name pyman-test-mqtt -p 1883:1883 \
    -v "$PWD/mosquitto.conf":/mosquitto/config/mosquitto.conf \
    eclipse-mosquitto >/dev/null
docker run -d --name pyman-test-rabbit -p 5672:5672 \
    -e RABBITMQ_DEFAULT_USER=pyman -e RABBITMQ_DEFAULT_PASS=pyman123 \
    rabbitmq:3-alpine >/dev/null
echo "broker เริ่มแล้ว (RabbitMQ ใช้เวลา boot สักครู่ — เทสต์จะรอเอง)"

echo "=== เปิด gRPC test server ==="
PYTHON="${PYTHON:-python3}"
"$PYTHON" grpc_test_server.py &
GRPC_PID=$!
sleep 2

cleanup() {
    echo "=== เก็บกวาด ==="
    kill "$GRPC_PID" >/dev/null 2>&1 || true
    docker rm -f pyman-test-mqtt pyman-test-rabbit >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "=== รัน integration test ==="
"$PYTHON" integration_test.py
exit $?
