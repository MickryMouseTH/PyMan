@echo off
REM ============================================================
REM  build.bat - สร้างไฟล์ .exe ของ PyMan ด้วย PyInstaller (Windows)
REM  วิธีใช้: ดับเบิลคลิก หรือรันในคอมมานด์พรอมต์:  build.bat
REM  ผลลัพธ์: dist\windows\PyMan.exe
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
%PYTHON% -m pip install --upgrade requests loguru customtkinter pillow ^
    websocket-client grpcio grpcio-reflection pika paho-mqtt pyinstaller
if errorlevel 1 (
    echo [ERROR] ติดตั้ง dependencies ไม่สำเร็จ
    pause
    exit /b 1
)

echo.
echo === ลบไฟล์ build เก่า ===
if exist build\windows rmdir /s /q build\windows
if exist dist\windows rmdir /s /q dist\windows

echo.
echo === เริ่ม build ด้วย PyInstaller ===
REM --onefile      : รวมเป็นไฟล์ .exe เดียว
REM --windowed     : ไม่เปิดหน้าต่าง console (เป็นแอป GUI)
REM --name         : ชื่อไฟล์ผลลัพธ์
REM --icon         : ไอคอนของ .exe (AppLogo.ico หรือสร้างจาก AppLogo.png อัตโนมัติ)
REM --collect-all customtkinter : รวมไฟล์ธีม .json ของ customtkinter (ต้องมี ไม่งั้นรันไม่ขึ้น)
REM --add-data     : แนบ AppLogo.png ไปด้วย (บน Windows ใช้คั่นด้วย ; )
REM สร้าง .ico จาก AppLogo.png ด้วย Pillow (ถ้ามี AppLogo.ico ของตัวเองจะใช้อันนั้นแทน)
if not exist build\windows mkdir build\windows
set ICON_OPT=
if exist AppLogo.ico (
    set ICON_OPT=--icon "%CD%\AppLogo.ico"
) else (
    %PYTHON% -c "from PIL import Image; Image.open('AppLogo.png').convert('RGBA').save(r'build\windows\AppLogo.ico', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])" && set ICON_OPT=--icon "%CD%\build\windows\AppLogo.ico"
)
REM แยก build/dist ของ Windows ออกจาก macOS/Linux ไม่ให้ทับกัน
%PYTHON% -m PyInstaller ^
    --onefile ^
    --workpath build\windows ^
    --distpath dist\windows ^
    --specpath build\windows ^
    --windowed ^
    --name PyMan ^
    %ICON_OPT% ^
    --collect-all customtkinter ^
    --add-data "%CD%\AppLogo.png;." ^
    --hidden-import requests ^
    --hidden-import loguru ^
    --hidden-import PIL ^
    --hidden-import PIL._tkinter_finder ^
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
echo ไฟล์อยู่ที่: dist\windows\PyMan.exe
echo หมายเหตุ: config และ log อยู่ที่ %%USERPROFILE%%\.pyman\ (config.json, logs\PyMan.log)
echo.
pause
endlocal
