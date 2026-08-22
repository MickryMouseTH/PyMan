#!/usr/bin/env python3
"""
Integration test ของ PyMan — ทดสอบ "ส่ง + รับ" กับบริการจริงทุกโปรโตคอล:
  - HTTP / GraphQL  -> httpbin.org
  - gRPC            -> local server (grpc_test_server.py, reflection + Health)
  - MQTT            -> Docker mosquitto (localhost:1883) publish + subscribe หากันเอง
  - RabbitMQ        -> Docker rabbitmq (localhost:5672) publish + consume หากันเอง
  - WebSocket       -> echo server สาธารณะ (network-dependent, ไม่นับเป็น hard fail)

รันผ่าน ./run_tests.sh (ตั้ง broker ให้อัตโนมัติ) หรือรันเองเมื่อ broker พร้อมแล้ว
ทดสอบผ่าน mainloop จริงของแอป เพื่อให้ callback ข้าม thread ทำงานเหมือนใช้งานจริง
"""
import os
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
import pyman as p  # noqa: E402

MQTT_URL = os.environ.get("PYMAN_TEST_MQTT", "mqtt://127.0.0.1:1883")
AMQP_URL = os.environ.get("PYMAN_TEST_AMQP", "amqp://pyman:pyman123@127.0.0.1:5672/%2F")
GRPC_TARGET = os.environ.get("PYMAN_TEST_GRPC", "127.0.0.1:50999")
WS_URL = os.environ.get("PYMAN_TEST_WS", "wss://ws.postman-echo.com/raw")

app = p.PyManApp()
results = []
exit_code = {"value": 0}


def report(name, ok, detail=""):
    results.append((name, ok))
    print(("PASS" if ok else "FAIL"), "-", name, detail, flush=True)


def wait_until(cond, timeout, ok_cb, fail_cb):
    """poll เงื่อนไขทุก 200ms ผ่าน event loop ของแอป"""
    deadline = time.time() + timeout

    def poll():
        try:
            if cond():
                ok_cb()
                return
        except Exception:
            pass
        if time.time() >= deadline:
            fail_cb()
            return
        app.after(200, poll)

    poll()


def live_text():
    return app._last_resp_text


# ---------------- ลำดับขั้นทดสอบ ----------------

def step_http():
    print("== HTTP ==", flush=True)
    app.protocol_var.set("HTTP"); app._on_protocol_change()
    app.url_entry.delete(0, "end"); app.url_entry.insert(0, "https://httpbin.org/get")
    app.method_var.set("GET")
    app.body_type.set("none"); app._render_body()
    app.send_request()
    wait_until(lambda: "200" in app.status_label.cget("text"), 30,
               lambda: (report("HTTP GET (ส่ง+รับ)", True), app.after(100, step_graphql)),
               lambda: (report("HTTP GET (ส่ง+รับ)", False, app.status_label.cget("text")),
                        app.after(100, step_graphql)))


def step_graphql():
    print("== GraphQL ==", flush=True)
    app.url_entry.delete(0, "end"); app.url_entry.insert(0, "https://httpbin.org/post")
    app.body_type.set("GraphQL"); app._render_body()
    app.body_raw.delete("1.0", "end"); app.body_raw.insert("1.0", "query { hello }")
    app.gql_vars.delete("1.0", "end"); app.gql_vars.insert("1.0", '{"a": 1}')
    app.send_request()
    wait_until(lambda: "200" in app.status_label.cget("text") and "query { hello }" in live_text(), 30,
               lambda: (report("GraphQL query+variables", True), app.after(100, step_grpc)),
               lambda: (report("GraphQL query+variables", False), app.after(100, step_grpc)))


def step_grpc():
    print("== gRPC ==", flush=True)
    app.protocol_var.set("gRPC"); app._on_protocol_change()
    app.url_entry.delete(0, "end"); app.url_entry.insert(0, GRPC_TARGET)
    app.timeout_var.set("10")
    app._grpc_load_services()

    def invoke():
        app.grpc_service.set("grpc.health.v1.Health"); app._on_grpc_service_change()
        app.grpc_method.set("Check")
        app.body_type.set("raw (JSON)"); app._render_body()
        app.body_raw.delete("1.0", "end"); app.body_raw.insert("1.0", "{}")
        app._grpc_invoke()
        wait_until(lambda: "SERVING" in live_text(), 15,
                   lambda: (report("gRPC unary ผ่าน reflection", True), app.after(100, step_mqtt)),
                   lambda: (report("gRPC unary ผ่าน reflection", False), app.after(100, step_mqtt)))

    wait_until(lambda: bool(app._grpc_services), 15,
               lambda: (report("gRPC reflection (list services)", True), app.after(100, invoke)),
               lambda: (report("gRPC reflection (list services)", False), app.after(100, step_mqtt)))


def step_mqtt():
    print("== MQTT ==", flush=True)
    app.protocol_var.set("MQTT"); app._on_protocol_change()
    app.url_entry.delete(0, "end"); app.url_entry.insert(0, MQTT_URL)
    topic = f"pyman/it-{int(time.time())}"
    app.mqtt_topic.set(topic); app.mqtt_qos.set("1")
    app._mqtt_start_subscribe()

    def publish():
        app.body_type.set("raw (Text)"); app._render_body()
        app.body_raw.delete("1.0", "end"); app.body_raw.insert("1.0", "hello-mqtt-ไทย")
        app._mqtt_publish()
        wait_until(lambda: "↓" in live_text() and "hello-mqtt-ไทย" in live_text(), 15,
                   lambda: (report("MQTT publish+subscribe (ส่ง+รับ)", True),
                            app._mqtt_stop_subscribe(silent=True), app.after(300, step_amqp)),
                   lambda: (report("MQTT publish+subscribe (ส่ง+รับ)", False),
                            app._mqtt_stop_subscribe(silent=True), app.after(300, step_amqp)))

    wait_until(lambda: "SUBSCRIBED" in app.status_label.cget("text"), 15,
               lambda: app.after(300, publish),
               lambda: (report("MQTT publish+subscribe (ส่ง+รับ)", False, "subscribe ไม่สำเร็จ"),
                        app.after(100, step_amqp)))


def step_amqp():
    print("== RabbitMQ ==", flush=True)
    queue = "pyman-it"

    def declare(attempt=0):
        """รอ RabbitMQ พร้อม (boot ครั้งแรกใช้เวลา) แล้วประกาศ queue สำหรับทดสอบ"""
        try:
            import pika
            conn = pika.BlockingConnection(pika.URLParameters(AMQP_URL))
            ch = conn.channel()
            ch.queue_declare(queue=queue, auto_delete=True)
            conn.close()
            app.after(100, consume)
        except Exception as e:
            if attempt < 30:
                app.after(2000, lambda: declare(attempt + 1))
            else:
                report("RabbitMQ publish+consume (ส่ง+รับ)", False, f"broker ไม่พร้อม: {e}")
                app.after(100, step_ws)

    def consume():
        app.protocol_var.set("RabbitMQ"); app._on_protocol_change()
        app.url_entry.delete(0, "end"); app.url_entry.insert(0, AMQP_URL)
        app.amqp_exchange.set(""); app.amqp_routing.set(queue)
        app._amqp_start_consume()

        def publish():
            app.body_type.set("raw (Text)"); app._render_body()
            app.body_raw.delete("1.0", "end"); app.body_raw.insert("1.0", "hello-amqp-ไทย")
            app._amqp_publish()
            wait_until(lambda: "↓" in live_text() and "hello-amqp-ไทย" in live_text(), 15,
                       lambda: (report("RabbitMQ publish+consume (ส่ง+รับ)", True),
                                app._amqp_stop_consume(silent=True), app.after(300, step_ws)),
                       lambda: (report("RabbitMQ publish+consume (ส่ง+รับ)", False),
                                app._amqp_stop_consume(silent=True), app.after(300, step_ws)))

        wait_until(lambda: "CONSUMING" in app.status_label.cget("text"), 20,
                   lambda: app.after(300, publish),
                   lambda: (report("RabbitMQ publish+consume (ส่ง+รับ)", False, "consume ไม่สำเร็จ"),
                            app.after(100, step_ws)))

    declare()


def step_ws():
    print("== WebSocket ==", flush=True)
    app.protocol_var.set("WebSocket"); app._on_protocol_change()
    app.url_entry.delete(0, "end"); app.url_entry.insert(0, WS_URL)
    app._ws_connect()

    def send():
        app.body_type.set("raw (Text)"); app._render_body()
        app.body_raw.delete("1.0", "end"); app.body_raw.insert("1.0", "hello-ws")
        app._ws_send_message()
        wait_until(lambda: "↓" in live_text() and "hello-ws" in live_text(), 15,
                   lambda: (report("WebSocket send+receive (ส่ง+รับ)", True), finish()),
                   lambda: (report("WebSocket send+receive (ส่ง+รับ)", False,
                                   "(network-dependent)"), finish()))

    wait_until(lambda: "CONNECTED" in app.status_label.cget("text"), 20,
               lambda: app.after(300, send),
               lambda: (report("WebSocket send+receive (ส่ง+รับ)", False,
                               "เชื่อมต่อ echo server ไม่ได้ (network-dependent)"), finish()))


def finish():
    app._disconnect_all(silent=True)
    print("\n===== สรุปผล =====", flush=True)
    for name, ok in results:
        print(("PASS" if ok else "FAIL"), name, flush=True)
    passed = sum(1 for _, ok in results if ok)
    print(f"{passed}/{len(results)} ผ่าน", flush=True)
    # WebSocket ขึ้นกับ network ภายนอก — ไม่นับเป็น hard fail
    hard_failed = [n for n, ok in results if not ok and "WebSocket" not in n]
    exit_code["value"] = 1 if hard_failed else 0
    app.after(300, app.destroy)


app.after(500, step_http)
app.mainloop()
sys.exit(exit_code["value"])
