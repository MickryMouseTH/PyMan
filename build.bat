@echo off
REM ============================================================
REM  build.bat - สร้างไฟล์ .exe ของ PyMan ด้วย PyInstaller (Windows)
REM  วิธีใช้: ดับเบิลคลิก หรือรันในคอมมานด์พรอมต์:  build.bat
REM  ผลลัพธ์: dist\PyMan.exe
REM ============================================================
setlocal

REM ไปยังโฟลเดอร์ที่ไฟล์นี้อยู่
cd /d "%~dp0"

REM เลือกตัว Python (แก้ได้ถ้าใช้ path เฉพาะ)
set PYTHON=python
where %PYTHON% >nul 2>nul
if errorlevel 1 (
    echo [ERROR] ไม่พบ Python ในระบบ - กรุณาติดตั้ง Python 3 และเพิ่มลงใน PATH
    pause
    exit /b 1
)

echo.
echo === ติดตั้ง/อัปเดต dependencies ===
%PYTHON% -m pip install --upgrade pip
%PYTHON% -m pip install --upgrade requests loguru customtkinter pillow cryptography ^
    websocket-client grpcio grpcio-reflection pika paho-mqtt pyinstaller
if errorlevel 1 (
    echo [ERROR] ติดตั้ง dependencies ไม่สำเร็จ
    pause
    exit /b 1
)

echo.
echo === ลบไฟล์ build เก่า ===
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist PyMan.spec del /q PyMan.spec

echo.
echo === เริ่ม build ด้วย PyInstaller ===
REM --onefile      : รวมเป็นไฟล์ .exe เดียว
REM --windowed     : ไม่เปิดหน้าต่าง console (เป็นแอป GUI)
REM --name         : ชื่อไฟล์ผลลัพธ์
REM --icon         : ไอคอนของ .exe (ถ้ามี AppLogo.ico)
REM --collect-all customtkinter : รวมไฟล์ธีม .json ของ customtkinter (ต้องมี ไม่งั้นรันไม่ขึ้น)
REM --add-data     : แนบ AppLogo.png ไปด้วย (บน Windows ใช้คั่นด้วย ; )
REM LogLibrary.py ถูกรวมอัตโนมัติเพราะ import ตรงๆ จาก pyman.py
set ICON_OPT=
if exist AppLogo.ico set ICON_OPT=--icon AppLogo.ico
%PYTHON% -m PyInstaller ^
    --onefile ^
    --windowed ^
    --name PyMan ^
    %ICON_OPT% ^
    --collect-all customtkinter ^
    --add-data "AppLogo.png;." ^
    --hidden-import requests ^
    --hidden-import loguru ^
    --hidden-import PIL ^
    --hidden-import cryptography ^
    --hidden-import websocket ^
    --hidden-import pika ^
    --hidden-import paho.mqtt.client ^
    --collect-all grpc ^
    --collect-all grpc_reflection ^
    pyman.py

if errorlevel 1 (
    echo.
    echo [ERROR] build ไม่สำเร็จ
    pause
    exit /b 1
)

echo.
echo === เสร็จสิ้น ===
echo ไฟล์อยู่ที่: dist\PyMan.exe
echo หมายเหตุ: config/log/.key จะถูกสร้างข้างไฟล์ .exe เมื่อรันครั้งแรก
echo.
pause
endlocal
