# Version History — PyMan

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
