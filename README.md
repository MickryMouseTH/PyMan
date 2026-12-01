# PyMan

<img src="AppLogo.png" width="80" alt="PyMan Logo">

**PyMan** — โปรแกรมทดสอบ API เขียนด้วย Python ทำงานในเครื่องทั้งหมด **ไม่ต้อง login / ไม่ต้องต่ออินเทอร์เน็ตเพื่อใช้งานตัวโปรแกรม**

UI สร้างด้วย [customtkinter](https://github.com/TomSchimansky/CustomTkinter) รองรับธีมสว่าง/มืด และบันทึก log การทำงานอย่างละเอียดทุกขั้นตอนด้วย loguru

## ฟีเจอร์

- **หลายโปรโตคอล — ทุกตัวเป็นได้ทั้งตัวส่งและตัวรับ**: HTTP / WebSocket / gRPC / RabbitMQ / MQTT (เลือกที่แถบ URL)
- **HTTP ทุก method** — GET, POST, PUT, PATCH, DELETE, HEAD, OPTIONS
- **Request** — Query Params, Headers, Body (raw JSON / raw XML / raw Text / SOAP / GraphQL, form-data, x-www-form-urlencoded) พร้อมปุ่ม Beautify / Minify
- **SOAP API** — เลือกเวอร์ชัน SOAP 1.1 / 1.2, ช่อง SOAPAction, ปุ่มแทรก Template envelope — ตั้ง `Content-Type` และ `SOAPAction` header ให้ถูกต้องตามมาตรฐานอัตโนมัติ
- **GraphQL** — ช่อง Query + Variables (JSON) แยกกัน ส่งเป็น POST JSON ตามมาตรฐาน
- **WebSocket** — Connect/Disconnect, ส่งข้อความ, ดูข้อความเข้า-ออกสดพร้อม timestamp
- **gRPC** — โหลดรายชื่อ service/method อัตโนมัติผ่าน Server Reflection, ส่ง request เป็น JSON, รองรับ unary + server-streaming, TLS/plaintext, metadata จากแท็บ Headers
- **RabbitMQ** — Publish (exchange + routing key) และ Consume จาก queue แบบสด (`amqp://user:pass@host:5672/vhost`)
- **MQTT** — Publish และ Subscribe (wildcard `+`/`#` ได้), QoS 0/1/2 (`mqtt://host:1883`)
- **Authorization** — No Auth, Bearer Token, Basic Auth, API Key (Header หรือ Query Params)
- **Scripts แบบ Postman** — Pre-request Script และ Tests เขียนเป็น Python ผ่าน object `pm`
  ```python
  pm.test("status 200", pm.response.code == 200)
  pm.environment.set("token", pm.response.json()["token"])
  ```
- **Environment Variables** — ใช้ `{{ตัวแปร}}` ได้ทุกช่อง (URL, params, headers, auth, body) สลับ environment ได้ จัดการผ่าน GUI
- **Response 3 มุมมอง**
  - **Pretty** — จัดรูปแบบ JSON/XML + ระบายสี syntax + เลขบรรทัด และ**แกะ JSON/XML ที่ซ้อนอยู่ในสตริง**ให้อัตโนมัติ (เช่น SOAP ที่ฝังใน JSON)
  - **แยกฟิลด์ (Fields)** — แผ่ทุกฟิลด์เป็น `path = value` บรรทัดละฟิลด์ ตัด XML namespace และยุบ path ที่ซ้ำให้อ่านง่าย
  - **Raw** — ข้อมูลดิบตามจริง
- **Collections** — บันทึก request เป็นชุด หลาย Collection, เปลี่ยนชื่อ/ลบ/คลิกขวา, Import/Export เป็น JSON
- **History** — เก็บ 50 request ล่าสุดอัตโนมัติ โหลดกลับมาใช้ได้
- **Copy as cURL / Import from cURL**
- **คีย์ลัด copy/paste ใช้ได้ทุกภาษา** — Ctrl/Cmd + C, V, X, A ทำงานแม้แป้นพิมพ์เป็นภาษาไทย (จับที่ physical keycode)
- **ธีมสว่าง/มืด** — จำค่าที่เลือกไว้
- ตั้งค่าการส่ง (แท็บ Settings): Timeout, Verify SSL, Follow Redirect

## การติดตั้งและใช้งาน

ต้องมี Python 3.10 ขึ้นไป

### macOS / Linux

```bash
./Run.sh
```

สคริปต์จะตรวจและติดตั้ง dependencies ให้อัตโนมัติ (`requests`, `loguru`, `customtkinter`, `pillow` + ไลบรารีโปรโตคอล) แล้วเปิดโปรแกรม

### รันตรงๆ

```bash
pip install requests loguru customtkinter pillow \
    websocket-client grpcio grpcio-reflection pika paho-mqtt
python3 pyman.py
```

### รันชุดทดสอบ (ต้องมี Docker)

```bash
./tests/run_tests.sh
```

สคริปต์จะเปิด Mosquitto (MQTT) + RabbitMQ ด้วย Docker, เปิด gRPC test server
แล้วทดสอบ "ส่ง+รับ" กับบริการจริงครบทุกโปรโตคอลอัตโนมัติ พร้อมเก็บกวาดให้เมื่อจบ

### Build เป็น .exe (Windows)

```bat
build.bat
```

ได้ไฟล์ `dist\windows\PyMan.exe` (รวม dependencies ทั้งหมดในไฟล์เดียว) — ไอคอนสร้างจาก `AppLogo.png` อัตโนมัติ (หรือใช้ `AppLogo.ico` ถ้ามี)

ถ้าไม่มีเครื่อง Windows: `./build_windows_docker.sh` จะ build `dist/windows/PyMan.exe` (x86-64) จาก macOS/Linux
ผ่าน Docker + Wine (`tobix/pywine`) — เป็นทางเลือกเสริม ไฟล์ที่ได้ยังไม่ผ่านการทดสอบบน Windows จริง แนะนำ `build.bat` เป็นหลัก

### Build เป็น .app (macOS)

```bash
./build_mac.sh
```

ได้ `dist/PyMan.app` (แบบ onedir — เปิดเร็ว) สคริปต์สร้าง virtualenv `.venv-build/` เอง และถ้าเครื่องไม่มี Python ที่มี Tk
จะใช้ `uv` ดาวน์โหลด Python 3.13 มาไว้ใน `.build-python/` (ไม่แตะ Python ของระบบ)

### Build สำหรับ Ubuntu desktop (Linux x86_64)

```bash
./build_linux.sh
```

build ภายใน Docker (`ubuntu:22.04`, linux/amd64) ได้ `dist/linux/PyMan` + `PyMan.desktop` + `pyman.png`
รันได้บน Ubuntu 22.04 ขึ้นไป — ควรมีฟอนต์ไทย (`fonts-thai-tlwg` หรือ `fonts-noto-core`)

## โครงสร้างไฟล์

| ไฟล์ | หน้าที่ |
|---|---|
| `pyman.py` | ตัวโปรแกรมหลัก |
| `Run.sh` | สคริปต์รันบน macOS/Linux |
| `build.bat` | สคริปต์ build .exe บน Windows (PyInstaller) |
| `build_mac.sh` | สคริปต์ build .app บน macOS (PyInstaller) |
| `build_linux.sh` | สคริปต์ build สำหรับ Ubuntu ผ่าน Docker (PyInstaller) |
| `build_windows_docker.sh` | สคริปต์ build .exe จาก macOS/Linux ผ่าน Docker + Wine (ทางเลือกเสริม) |
| `AppLogo.png` | โลโก้โปรแกรม |

ข้อมูลทั้งหมดของโปรแกรมเก็บที่ `~/.pyman/` (บน Windows คือ `%USERPROFILE%\.pyman\`):

| ไฟล์ | หน้าที่ |
|---|---|
| `config.json` | ไฟล์ตั้งค่า (สร้างอัตโนมัติเมื่อรันครั้งแรก) |
| `logs/PyMan.log` | ไฟล์ log |
| `collections.json`, `history.json`, `environments.json`, `settings.json` | ข้อมูลผู้ใช้ (collections, history, environments, ธีมที่เลือก) |

> ตั้งแต่ v1.4.0 ไม่อ่าน `PyMan_config.json` / `logs/` ข้างไฟล์โปรแกรมแล้ว — ถ้าเคยแก้ค่าไว้ ให้คัดลอกค่าไปใส่ `~/.pyman/config.json`

## การตั้งค่า (`~/.pyman/config.json`)

```json
{
    "log_Level": "DEBUG",        // ระดับ log: DEBUG / INFO / WARNING / ERROR
    "Log_Console": 1,            // 1 = แสดง log บน console ด้วย
    "log_Backup": 90,            // เก็บ log ย้อนหลังกี่วัน
    "Log_Size": "10 MB",         // ขนาดไฟล์ log ก่อน rotate
    "Default_Timeout": 60,       // timeout เริ่มต้น (วินาที)
    "Verify_SSL": 1,             // ตรวจสอบใบรับรอง SSL
    "Follow_Redirects": 1,       // ตาม redirect อัตโนมัติ
    "Theme": "dark"              // ธีมเริ่มต้น: light / dark
}
```

## Logging

โปรแกรมบันทึก log ทุกการทำงานลง `~/.pyman/logs/PyMan.log` ตามระดับ:

- **INFO** — เปิด/ปิดโปรแกรม, ส่ง request (method/URL), ผล response (status/เวลา/ขนาด), ผล tests, บันทึก/โหลด/ลบ collection, เปลี่ยน environment/ธีม, import/export
- **DEBUG** — รายละเอียดภายใน: headers/params ที่ส่ง, body type, การแทนค่าตัวแปร `{{var}}`, การสลับมุมมอง, คีย์ลัด, การอ่าน/เขียนไฟล์
- **WARNING** — ค่าที่ไม่ถูกต้องแต่โปรแกรมจัดการต่อได้ (เช่น timeout ผิดรูปแบบ, JSON ไม่ valid)
- **ERROR / EXCEPTION** — request ล้มเหลว (timeout, SSL, เชื่อมต่อไม่ได้), script ผิดพลาด พร้อม stack trace

ไฟล์ log rotate เมื่อเกินขนาดที่ตั้ง (`Log_Size`) ไฟล์เก่าถูก zip และลบเมื่อเกินจำนวนวันที่กำหนด (`log_Backup`) — แสดงบน console ด้วยเมื่อรันจาก terminal

## เวอร์ชัน

ดูประวัติการเปลี่ยนแปลงได้ที่ [version.md](version.md)

## License

ใช้งานภายในองค์กร
