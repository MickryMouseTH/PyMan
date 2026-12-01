# Version History — PyMan

## v1.4.0 (2026-11-22)

### เลิกใช้ LogLibrary — ตั้ง logging ด้วย loguru ภายใน `pyman.py`

- config และ log ย้ายไปอยู่ที่ `~/.pyman/` (`config.json`, `logs/PyMan.log`) — ไม่เขียนข้างไฟล์โปรแกรมอีกต่อไป
  (จำเป็นสำหรับ `.app` บน macOS และ Program Files บน Windows) — `PyMan_config.json` เดิมไม่ถูกอ่านแล้ว
- log rotate ตามขนาด, zip, เก็บตามจำนวนวัน; แสดงบน console เมื่อมี console
- ไม่ต้องใช้ `cryptography` แล้ว

### UI ใหม่

- ชุดสีใหม่ทั้งธีมสว่าง/มืด (กำหนดใน `THEMES` ที่เดียว), การ์ดมุมโค้ง, ระยะห่างสม่ำเสมอ
- แถบ URL แบบการ์ด: protocol | method (สีตาม method) | URL | Send | บันทึก | เมนู cURL
- ป้ายสถานะ response แบบ pill สีตาม status code (2xx/3xx/4xx/5xx)
- Sidebar Treeview แบบเรียบ แถวสูง สี method ในแต่ละ request, จำสถานะเปิด/ปิดของ collection
- เลือก body type จาก dropdown, แท็บ Settings (Timeout / Verify SSL / Follow Redirect)
- ฟอนต์ตามระบบ (macOS / Windows: Leelawadee UI / Linux: Noto Sans Thai ฯลฯ) รองรับภาษาไทย

### แก้บั๊ก

- error ของ HTTP/gRPC/RabbitMQ/MQTT ไม่แสดงบนหน้าจอ (lambda อ้างตัวแปร exception หลัง except จบ → NameError)
- Cmd+V / Ctrl+V วางข้อความซ้ำสองครั้งเมื่อแป้นเป็นภาษาอังกฤษ
- body ว่างถูกมองว่าเป็น JSON; ฟิลด์ที่เป็น `{}`/`[]` หายจากมุมมอง Fields
- form-data ส่งเป็น urlencoded แทน multipart
- การแทนค่า `{{var}}` ที่อ้างตัวแปรอื่นให้ผลต่างกันตามลำดับตัวแปร
- สร้าง environment ชื่อซ้ำทำให้ตัวแปรเดิมหาย; ลบ environment ที่ใช้งานอยู่แล้ว active ยังชี้ชื่อเดิม
- WebSocket/RabbitMQ: event ของการเชื่อมต่อเก่าไปเปลี่ยนปุ่ม/สถานะของโปรโตคอลปัจจุบัน, consumer ซ้อน, connection ไม่ถูกปิด
- MQTT: broker ปฏิเสธการเชื่อมต่อแต่ขึ้นว่า SUBSCRIBED
- Copy as cURL ไม่ใส่ query params; Import cURL ไม่สลับกลับเป็น HTTP, ไม่ล้าง body เดิม, ทิ้ง `-u`, อ่านค่าของ `-o`/`-A` เป็น URL
- ไฟล์ข้อมูลเขียนแบบ atomic; ไฟล์ JSON ที่เสียถูกสำรองไว้ก่อน (ไม่ถูกเขียนทับด้วยค่าว่าง)
- Export แจ้งว่าสำเร็จแม้เขียนไฟล์ไม่ได้; Import ไฟล์เสียแจ้งว่าสำเร็จ
- กด Enter ที่ช่อง URL ระหว่างรอ response ส่งซ้ำได้; timeout ผิดรูปแบบทำให้ gRPC พัง
- `tests/run_tests.sh` ใช้ไม่ได้เมื่อ path มีช่องว่าง

### Build

- `build_mac.sh` → `dist/PyMan.app`, `build_linux.sh` → `dist/linux/` (Docker), `build.bat` → `dist\windows\PyMan.exe`

## v1.3.0 (2026-08-22)

### รองรับหลายโปรโตคอล — ทุกตัวเป็นได้ทั้ง "ตัวส่ง" และ "ตัวรับ"

เพิ่มตัวเลือกโปรโตคอลที่แถบ URL: **HTTP / WebSocket / gRPC / RabbitMQ / MQTT**

- **GraphQL** (body type ใหม่ใน HTTP) — ช่อง Query + Variables (JSON) แยกกัน ส่งเป็น POST JSON ตามมาตรฐาน, auto-POST, รวมใน Copy as cURL
- **WebSocket** — Connect/Disconnect, ปุ่ม "ส่งข้อความ" (จากแท็บ Body), แสดงข้อความเข้า-ออกสดใน live log พร้อม timestamp (↑ ส่ง / ↓ รับ), รองรับ custom headers ตอน handshake และ wss แบบไม่ตรวจใบรับรอง
- **gRPC** — ใช้ **Server Reflection**: ปุ่ม "โหลด Services" ดึงรายชื่อ service/method อัตโนมัติ, ส่ง request เป็น JSON (แปลงเป็น protobuf ให้), รองรับ **unary** และ **server-streaming** (รับสตรีมลง live log), TLS/plaintext, metadata จากแท็บ Headers, แสดง response เป็น JSON + metadata
- **RabbitMQ** — **Publish** (เลือก exchange + routing key) และ **Consume** (รับข้อความจาก queue สดๆ ลง live log), URL แบบ `amqp://user:pass@host:5672/vhost`
- **MQTT** — **Publish** และ **Subscribe** (รองรับ wildcard `+`/`#`), เลือก QoS 0/1/2, URL แบบ `mqtt://host:1883` หรือ `mqtts://`
- ค่าตั้งของทุกโปรโตคอลถูกบันทึกไปกับ request ใน Collection/History
- ตัดการเชื่อมต่อค้างอัตโนมัติเมื่อสลับโปรโตคอลหรือปิดโปรแกรม
- Dependencies ใหม่: `websocket-client`, `grpcio`, `grpcio-reflection`, `pika`, `paho-mqtt`

### ระบบทดสอบบน Docker (`tests/`)

- `tests/run_tests.sh` — เปิด Mosquitto + RabbitMQ ด้วย Docker, เปิด gRPC test server แล้วรัน integration test อัตโนมัติ พร้อมเก็บกวาดให้เมื่อจบ
- `tests/integration_test.py` — ทดสอบ "ส่ง+รับ" กับบริการจริงครบทุกโปรโตคอล ผ่าน mainloop จริงของแอป
- ผลทดสอบล่าสุด: **ผ่าน 7/7** (HTTP, GraphQL, gRPC reflection, gRPC unary, MQTT pub/sub, RabbitMQ pub/consume, WebSocket send/receive)

## v1.2.0 (2026-08-22)

### เพิ่มการรองรับ SOAP API

- Body type ใหม่ **"SOAP"** พร้อมแถบตั้งค่า: เลือกเวอร์ชัน **SOAP 1.1 / SOAP 1.2** และช่อง **SOAPAction**
- ตั้ง header ให้ถูกต้องตามมาตรฐานอัตโนมัติ (ไม่ทับ header ที่ผู้ใช้ตั้งเอง):
  - SOAP 1.1 → `Content-Type: text/xml; charset=utf-8` + header `SOAPAction: "..."`
  - SOAP 1.2 → `Content-Type: application/soap+xml; charset=utf-8; action="..."`
- ปุ่ม **ใส่ Template** — แทรกโครง SOAP envelope ตามเวอร์ชันที่เลือก (ใช้ `{{ตัวแปร}}` ใน envelope ได้)
- เลือก SOAP แล้วเปลี่ยน method เป็น POST ให้อัตโนมัติ
- Beautify/Minify และ syntax highlight (XML) ใช้ได้กับ body แบบ SOAP
- ค่า SOAP version/action ถูกบันทึกไปกับ request ใน Collection/History และรวมใน Copy as cURL
- ฝั่ง response รองรับอยู่แล้ว: มุมมองแยกฟิลด์ตัด namespace + ยุบ path ที่ซ้ำของ SOAP envelope

## v1.1.0 (2026-08-22)

### แก้ไข Bug (จากการตรวจสอบระบบทั้งหมด)

- **[ร้ายแรง] Thread-safety** — เดิม worker thread ที่ส่ง request อ่านค่าจาก Tk widget โดยตรง (Tkinter ไม่ thread-safe เสี่ยง crash แบบสุ่ม) แก้เป็นรวบรวมค่าทั้งหมดใน main thread ก่อน (`_collect_request_snapshot`) แล้วส่ง dict ธรรมดาให้ worker; การบันทึก history ก็ย้ายกลับมาทำใน main thread ผ่าน `after()`
- **Timeout ไม่ถูกต้อง** — ค่า timeout ที่ติดลบ/ศูนย์/ไม่ใช่ตัวเลข ตอนนี้ fallback ไปใช้ค่าจาก config พร้อม log เตือน (เดิมค่าติดลบหลุดไปถึง requests)
- **Content-Type ซ้ำ** — ถ้าผู้ใช้ตั้ง header `content-type` เอง (ตัวพิมพ์เล็ก) โปรแกรมจะไม่เติม `Content-Type` ซ้ำอีก (เช็คแบบ case-insensitive)
- **Import ไฟล์ผิดรูปแบบ** — import JSON ที่ root ไม่ใช่ object หรือ `environments` ไม่ใช่ dict เดิมทำให้โปรแกรม crash ตอนนี้แจ้งเตือนอย่างถูกต้อง
- **บันทึก response body ลงไฟล์** — เพิ่ม error handling (เดิมถ้าเขียนไฟล์ไม่ได้เช่นติด permission โปรแกรมค้าง)
- **หน้าต่าง dialog** — ปิดหน้าต่างเร็วกว่า 250ms ไม่เกิด TclError จาก callback ค้างแล้ว
- **สถานะ Error** — เคลียร์ป้ายชนิด format (`[JSON]`/`[XML]`) เมื่อ request ล้มเหลว
- แยกการจับ error ของ request: **Timeout / SSL / Connection** แจ้งสาเหตุแยกชัดเจน (SSL แนะนำให้ลองปิด Verify SSL ถ้าเป็น self-signed)

### ปรับปรุง Logging (ทุก level ครบทุกการทำงาน)

- DEBUG: snapshot ของ request (method/url/จำนวน params/headers/body type/timeout/verify/redirect), การแทนค่าตัวแปร `{{var}}` รายตัว, ผล `pm.test` รายข้อ, จำนวน redirect ที่ผ่าน, การสลับ body type / มุมมอง response, คีย์ลัด clipboard, การปรับธีม, การเพิ่ม/ลบ history
- INFO: import แยกจำนวน collection/environment, ขนาดไฟล์ response ที่บันทึก
- WARNING: timeout ผิดรูปแบบ, minify ไม่สำเร็จ
- ERROR: timeout/SSL/connection แยกประเภทพร้อมบริบท

## v1.0.0 (2026-08-21)

รุ่นแรก

- HTTP client ครบทุก method (GET/POST/PUT/PATCH/DELETE/HEAD/OPTIONS)
- Params / Headers / Body (raw JSON, raw XML, raw Text, form-data, x-www-form-urlencoded) + Beautify/Minify
- Authorization: No Auth, Bearer Token, Basic Auth, API Key
- Pre-request Script + Tests (Python, object `pm` แบบ Postman)
- Environment variables `{{var}}` + หน้าจัดการ environment
- Response 3 มุมมอง: Pretty (จัดรูปแบบ+ระบายสี+เลขบรรทัด, แกะ JSON/XML ซ้อนในสตริง), แยกฟิลด์ (ตัด namespace + ยุบ path ซ้ำ), Raw
- Collections หลายชุด + History 50 รายการ + Import/Export JSON
- Copy as cURL / Import from cURL
- UI ด้วย customtkinter ธีมสว่าง/มืด + โลโก้ AppLogo.png
- คีย์ลัด Ctrl/Cmd+C/V/X/A ใช้ได้ทุก keyboard layout (รวมภาษาไทย)
- บันทึก log ทุกขั้นตอนด้วย LogLibrary (loguru) — rotate รายวัน/ตามขนาด, zip, เก็บ 90 วัน
- Run.sh (macOS/Linux) และ build.bat (Windows .exe ด้วย PyInstaller)
