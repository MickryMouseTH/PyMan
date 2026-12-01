#!/usr/bin/env python3
"""
PyMan - โปรแกรมทดสอบ API แบบ Postman (ทำงานในเครื่อง ไม่ต้อง login)
UI ใช้ customtkinter ให้สวยงาม รองรับธีมสว่าง/มืด

ฟีเจอร์หลัก (เทียบ Postman):
  - ทุก HTTP method, Params/Headers/Body (raw JSON/XML/Text, form-data, urlencoded)
  - Authorization (No Auth, Bearer, Basic, API Key)
  - Pre-request Script + Tests (Python, มี object pm แบบ Postman)
  - Environment variables {{var}}
  - Response: Pretty / แยกฟิลด์ (Fields) / Raw — จัดรูปแบบ JSON/XML + ระบายสี + เลขบรรทัด
    แกะ JSON/XML ที่ซ้อนในสตริง, ตัด namespace, ยุบ path ที่ซ้ำ
  - Copy/Import cURL, History, Collections, Import/Export
  - บันทึก log ทุกขั้นตอนด้วย loguru (~/.pyman/logs/PyMan.log)
  - คีย์ลัด copy/paste ใช้ได้ทุกภาษา (จับด้วย keycode)

ใช้งาน:  python3 pyman.py   (หรือ ./Run.sh)
"""

import json
import os
import re
import sys
import threading
import time
import base64
import shlex

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import xml.dom.minidom as minidom

import requests
import customtkinter as ctk
from loguru import logger

Program_Name = "PyMan"
Program_Version = "1.4.0"

# ข้อมูลทั้งหมดของโปรแกรม (config, log, collections, history, ...) อยู่ที่ ~/.pyman/
# — ไม่เขียนข้างไฟล์โปรแกรม เพราะ .app บน macOS / Program Files บน Windows เขียนไม่ได้
APP_DIR = os.path.join(os.path.expanduser("~"), ".pyman")
HISTORY_FILE = os.path.join(APP_DIR, "history.json")
COLLECTION_FILE = os.path.join(APP_DIR, "collections.json")
ENV_FILE = os.path.join(APP_DIR, "environments.json")
SETTINGS_FILE = os.path.join(APP_DIR, "settings.json")
CONFIG_FILE = os.path.join(APP_DIR, "config.json")
LOG_DIR = os.path.join(APP_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, f"{Program_Name}.log")

default_config = {
    "log_Level": "DEBUG",
    "Log_Console": 1,
    "log_Backup": 90,
    "Log_Size": "10 MB",
    "Default_Timeout": 60,
    "Verify_SSL": 1,
    "Follow_Redirects": 1,
    "Theme": "dark",
}


# ----------------------- ตั้งค่า config + logging (loguru) -----------------------

def _is_truthy(value):
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def _load_app_config():
    """อ่าน ~/.pyman/config.json แล้ว merge ทับค่าเริ่มต้น (สร้างไฟล์ให้ถ้ายังไม่มี)
    รันก่อนตั้ง logger จึงรายงานปัญหาผ่าน stderr เท่านั้น และไม่ทับไฟล์ที่เสีย"""
    cfg = dict(default_config)
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        if not os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(default_config, f, ensure_ascii=False, indent=4)
            return cfg
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update(data)
        else:
            raise ValueError("root ของ config ต้องเป็น JSON object")
    except Exception as e:
        if sys.stderr is not None:
            sys.stderr.write(f"[{Program_Name}] อ่าน {CONFIG_FILE} ไม่สำเร็จ ({e}) — ใช้ค่าเริ่มต้น\n")
    return cfg


def _setup_logging(cfg):
    """file sink ที่ ~/.pyman/logs/PyMan.log (rotate ตามขนาด, zip, เก็บ N วัน)
    + console เมื่อมี console จริง (ไม่ใช่แอป GUI ที่ไม่มี stderr)"""
    logger.remove()
    level = str(cfg.get("log_Level", "DEBUG")).upper()
    try:
        retention_days = int(cfg.get("log_Backup", 90))
    except (TypeError, ValueError):
        retention_days = 90
    rotation = str(cfg.get("Log_Size", "10 MB") or "10 MB")
    fmt = "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {thread.name} | {function} | {message}"

    stream = sys.stderr
    has_console = stream is not None and (not getattr(sys, "frozen", False) or stream.isatty())
    if _is_truthy(cfg.get("Log_Console", 1)) and has_console:
        try:
            logger.add(stream, level=level, format=fmt, backtrace=False, diagnose=False)
        except Exception:
            pass
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        logger.add(LOG_FILE, level=level, format=fmt, encoding="utf-8",
                   rotation=rotation, retention=f"{retention_days} days", compression="zip",
                   backtrace=False, diagnose=False)
    except Exception as e:
        if has_console:
            stream.write(f"[{Program_Name}] เปิดไฟล์ log {LOG_FILE} ไม่สำเร็จ: {e}\n")
    logger.info("-" * 70)
    logger.info("Start {} Version {} (Python {}, log={})", Program_Name, Program_Version,
                sys.version.split()[0], LOG_FILE)
    logger.info("-" * 70)


config = _load_app_config()
_setup_logging(config)


def _patch_ctk_for_tk9():
    """customtkinter คำนวณความกว้างเส้นติดลบได้ตอน widget ยังเล็กมาก (ระหว่างจัด layout ครั้งแรก)
    Tk 8.6 ยอมรับ แต่ Tk 9 โยน TclError "expected screen distance" — ปัดค่าติดลบเป็น 0"""
    try:
        from customtkinter.windows.widgets.core_rendering.ctk_canvas import CTkCanvas
    except Exception:
        return
    original = CTkCanvas.itemconfig

    def itemconfig(self, tag_or_id, *args, **kwargs):
        w = kwargs.get("width")
        if isinstance(w, (int, float)) and w < 0:
            kwargs["width"] = 0
        return original(self, tag_or_id, *args, **kwargs)

    CTkCanvas.itemconfig = itemconfig


_patch_ctk_for_tk9()

HTTP_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
# ฟอนต์จริงถูกเลือกตอนสร้างหน้าต่าง (_init_fonts) ตามฟอนต์ที่มีในเครื่อง
MONO = ("Menlo", 13)
UI_FONT_FAMILY = "TkDefaultFont"

# path ของโลโก้ — รองรับทั้งรันปกติ และ .exe ที่ frozen
# (PyInstaller onefile จะแตกไฟล์ที่แนบ (--add-data) ไว้ใน sys._MEIPASS)
def _find_logo():
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(getattr(sys, "_MEIPASS", ""), "AppLogo.png"))
        candidates.append(os.path.join(os.path.dirname(sys.executable), "AppLogo.png"))
    else:
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "AppLogo.png"))
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return candidates[-1] if candidates else "AppLogo.png"

LOGO_PATH = _find_logo()

# ---------- ชุดสีของทั้งแอป (ที่เดียวที่เก็บสีธีม) ----------
# ui keys ใช้กับ widget ของ CTk ผ่าน C("key") ซึ่งคืน (light, dark) ให้ CTk สลับสีเองตาม appearance mode
# ส่วน CodeText / Treeview / PanedWindow / Menu / Listbox (tk คลาสสิก) ถูกทาสีใน apply_theme()
THEMES = {
    "light": {
        # พื้นผิว
        "bg": "#eef0f4", "surface": "#ffffff", "surface_alt": "#f4f5f8", "border": "#dde1e8",
        "hover": "#e7eaf0", "fg": "#1d2129", "muted": "#6b7280",
        # สีหลัก
        "accent": "#4f5bd5", "accent_hover": "#3f4ac0", "accent_fg": "#ffffff",
        "ok": "#1a7f37", "warn": "#b35900", "err": "#cf222e", "info": "#0969da", "idle": "#8c95a3",
        # code / tree
        "text_bg": "#ffffff", "text_fg": "#1d2129",
        "gutter_bg": "#f6f7f9", "gutter_fg": "#a0a7b4",
        "select_bg": "#d5dcff", "insert": "#1d2129",
        "tree_bg": "#ffffff", "tree_fg": "#1d2129", "tree_sel": "#e4e8ff", "tree_sel_fg": "#1d2129",
        "panel": "#eef0f4",
        "methods": {"GET": "#1a7f37", "POST": "#b35900", "PUT": "#0969da", "PATCH": "#8250df",
                    "DELETE": "#cf222e", "HEAD": "#57606a", "OPTIONS": "#bf3989"},
        "syntax": {
            "json_key": "#9a3412", "json_str": "#15803d", "json_num": "#1d4ed8",
            "json_kw": "#a21caf", "json_punct": "#6b7280",
            "xml_tag": "#1d4ed8", "xml_attr": "#9a3412", "xml_str": "#15803d",
        },
    },
    "dark": {
        "bg": "#121419", "surface": "#1b1e25", "surface_alt": "#232731", "border": "#2e3340",
        "hover": "#2a2f3a", "fg": "#e6e8ee", "muted": "#8b93a3",
        "accent": "#6d7cff", "accent_hover": "#5867f0", "accent_fg": "#ffffff",
        "ok": "#3fb950", "warn": "#e3a33b", "err": "#f85149", "info": "#58a6ff", "idle": "#6e7681",
        "text_bg": "#1b1e25", "text_fg": "#d8dce4",
        "gutter_bg": "#181b21", "gutter_fg": "#4f5666",
        "select_bg": "#33416e", "insert": "#e6e8ee",
        "tree_bg": "#1b1e25", "tree_fg": "#d8dce4", "tree_sel": "#2d3553", "tree_sel_fg": "#ffffff",
        "panel": "#121419",
        "methods": {"GET": "#3fb950", "POST": "#e3a33b", "PUT": "#58a6ff", "PATCH": "#bc8cff",
                    "DELETE": "#f85149", "HEAD": "#8b949e", "OPTIONS": "#f778ba"},
        "syntax": {
            "json_key": "#9cdcfe", "json_str": "#ce9178", "json_num": "#b5cea8",
            "json_kw": "#c586c0", "json_punct": "#808a9a",
            "xml_tag": "#569cd6", "xml_attr": "#9cdcfe", "xml_str": "#ce9178",
        },
    },
}

RADIUS = 8          # มุมโค้งของปุ่ม/ช่องกรอก
CARD_RADIUS = 12    # มุมโค้งของการ์ด (panel)


def C(key):
    """สีคู่ (light, dark) จาก THEMES สำหรับ widget ของ CTk"""
    return (THEMES["light"][key], THEMES["dark"][key])


def method_color(method):
    m = (method or "").upper()
    return (THEMES["light"]["methods"].get(m, THEMES["light"]["muted"]),
            THEMES["dark"]["methods"].get(m, THEMES["dark"]["muted"]))


def _apply_ctk_theme():
    """เขียนสีจาก THEMES ลงธีมเริ่มต้นของ CTk — widget ทุกตัวที่ไม่ได้กำหนดสีเองจะใช้ชุดนี้"""
    t = ctk.ThemeManager.theme

    def put(widget, **kw):
        if widget in t:
            t[widget].update(kw)

    put("CTk", fg_color=list(C("bg")))
    put("CTkToplevel", fg_color=list(C("bg")))
    put("CTkFrame", fg_color=list(C("surface")), top_fg_color=list(C("surface_alt")),
        border_color=list(C("border")), corner_radius=CARD_RADIUS)
    put("CTkButton", fg_color=list(C("accent")), hover_color=list(C("accent_hover")),
        text_color=list(C("accent_fg")), border_color=list(C("border")), corner_radius=RADIUS)
    put("CTkLabel", text_color=list(C("fg")))
    put("CTkEntry", fg_color=list(C("surface_alt")), border_color=list(C("border")),
        text_color=list(C("fg")), placeholder_text_color=list(C("muted")), corner_radius=RADIUS,
        border_width=1)
    put("CTkCheckBox", fg_color=list(C("accent")), hover_color=list(C("accent_hover")),
        border_color=list(C("muted")), checkmark_color=list(C("accent_fg")), text_color=list(C("fg")),
        corner_radius=5, border_width=2)
    put("CTkRadioButton", fg_color=list(C("accent")), hover_color=list(C("accent_hover")),
        border_color=list(C("muted")), text_color=list(C("fg")))
    put("CTkSwitch", progress_color=list(C("accent")), text_color=list(C("fg")))
    put("CTkOptionMenu", fg_color=list(C("surface_alt")), button_color=list(C("surface_alt")),
        button_hover_color=list(C("hover")), text_color=list(C("fg")), corner_radius=RADIUS)
    put("CTkComboBox", fg_color=list(C("surface_alt")), border_color=list(C("border")),
        button_color=list(C("border")), button_hover_color=list(C("hover")),
        text_color=list(C("fg")), corner_radius=RADIUS, border_width=1)
    put("CTkScrollbar", button_color=list(C("border")), button_hover_color=list(C("muted")))
    put("CTkSegmentedButton", fg_color=list(C("surface_alt")), selected_color=list(C("accent")),
        selected_hover_color=list(C("accent_hover")), unselected_color=list(C("surface_alt")),
        unselected_hover_color=list(C("hover")), text_color=list(C("fg")), corner_radius=RADIUS)
    put("CTkTextbox", fg_color=list(C("text_bg")), border_color=list(C("border")),
        text_color=list(C("text_fg")), scrollbar_button_color=list(C("border")),
        scrollbar_button_hover_color=list(C("muted")), corner_radius=RADIUS)
    put("CTkScrollableFrame", label_fg_color=list(C("surface_alt")))
    put("DropdownMenu", fg_color=list(C("surface")), hover_color=list(C("hover")),
        text_color=list(C("fg")))


def _pick_font(root, candidates, fallback):
    try:
        import tkinter.font as tkfont
        available = set(tkfont.families(root))
    except Exception:
        return fallback
    for name in candidates:
        if name in available:
            return name
    return fallback


def _init_fonts(root):
    """เลือกฟอนต์ UI + monospace ตามระบบ (ต้องมีตัวอักษรไทย หรือ OS fallback ได้)
    - macOS: CoreText fallback ให้ตัวไทยอัตโนมัติ (Thonburi/Sukhumvit)
    - Windows: Leelawadee UI มีทั้งไทย+ละติน
    - Linux: เลือกฟอนต์ที่มีไทยก่อน (Noto Sans Thai / TLWG) แล้ว fontconfig ช่วย fallback"""
    global MONO, UI_FONT_FAMILY
    ws = root.tk.call("tk", "windowingsystem")
    if ws == "aqua":
        ui = _pick_font(root, ["SF Pro Text", ".AppleSystemUIFont", "Helvetica Neue"], "TkDefaultFont")
        mono = _pick_font(root, ["SF Mono", "Menlo", "Monaco"], "TkFixedFont")
        ui_size, mono_size = 13, 13
    elif ws == "win32":
        ui = _pick_font(root, ["Leelawadee UI", "Segoe UI", "Tahoma"], "TkDefaultFont")
        mono = _pick_font(root, ["Cascadia Mono", "Consolas", "Courier New"], "TkFixedFont")
        ui_size, mono_size = 13, 10
    else:
        ui = _pick_font(root, ["Noto Sans Thai UI", "Noto Sans Thai", "Ubuntu", "Noto Sans",
                               "Loma", "Garuda", "Sarabun", "DejaVu Sans"], "TkDefaultFont")
        # Tlwg Mono (fonts-thai-tlwg) เป็น monospace ที่มีอักษรไทย — ถ้าใช้ฟอนต์ที่ไม่มีไทย
        # Xft จะ fallback ทีละตัวอักษรและวรรณยุกต์/สระลอยจะแยกออกจากพยัญชนะ
        mono = _pick_font(root, ["Tlwg Mono", "Ubuntu Mono", "Noto Sans Mono", "DejaVu Sans Mono",
                                 "Liberation Mono"], "TkFixedFont")
        ui_size, mono_size = 13, 10
    UI_FONT_FAMILY = ui
    MONO = (mono, mono_size)
    try:
        font_theme = ctk.ThemeManager.theme["CTkFont"]
        targets = [font_theme[k] for k in ("macOS", "Windows", "Linux") if k in font_theme]
        for ft in targets or [font_theme]:
            ft["family"] = ui
            ft["size"] = ui_size
    except Exception:
        pass
    logger.info("ฟอนต์ UI='{}' mono='{}' (windowing={})", ui, mono, ws)


def ui_font(size=13, weight="normal"):
    return ctk.CTkFont(family=UI_FONT_FAMILY, size=size, weight=weight)


# ---------- helper สำหรับเก็บไฟล์ ----------

def ensure_dir():
    os.makedirs(APP_DIR, exist_ok=True)


def load_json(path, default, backup_corrupt=True):
    """อ่าน JSON — ถ้าไฟล์เสีย จะสำรองไฟล์เดิมเป็น .corrupt-<เวลา> ก่อนคืนค่าเริ่มต้น
    (กันข้อมูลหาย: ไม่งั้นการ save ครั้งถัดไปจะเขียนทับไฟล์เดิมด้วยค่าว่าง)"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        logger.debug("โหลดไฟล์สำเร็จ: {} ({} รายการ)", path,
                     len(data) if isinstance(data, (list, dict)) else "-")
        return data
    except FileNotFoundError:
        logger.debug("ยังไม่มีไฟล์ {} ใช้ค่าเริ่มต้น", path)
        return default
    except Exception as e:
        logger.exception("อ่านไฟล์ {} ไม่สำเร็จ: {}", path, e)
        if backup_corrupt and isinstance(e, ValueError):
            backup = f"{path}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}"
            try:
                os.replace(path, backup)
                logger.warning("สำรองไฟล์ที่เสียไว้ที่ {}", backup)
            except OSError as be:
                logger.error("สำรองไฟล์ที่เสียไม่สำเร็จ: {}", be)
        return default


def save_json(path, data, atomic=True):
    """เขียนแบบ atomic (ไฟล์ชั่วคราว + os.replace) — ถ้าเขียนไม่จบ ไฟล์เดิมยังอยู่ครบ
    atomic=False: เขียนลง path ตรงๆ ไม่สร้างไฟล์ชั่วคราวข้างๆ — ใช้กับ path ที่ผู้ใช้เลือกเอง
    (macOS sandbox/TCC ให้สิทธิ์เฉพาะไฟล์ที่เลือกใน save panel เช่นใน ~/Downloads
    การสร้างไฟล์ .tmp ข้างๆ จะโดน PermissionError: Operation not permitted)
    คืน True เมื่อสำเร็จ"""
    if not atomic:
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            logger.debug("บันทึกไฟล์สำเร็จ (ไม่ atomic): {}", path)
            return True
        except Exception as e:
            logger.exception("บันทึกไฟล์ {} ไม่สำเร็จ: {}", path, e)
            return False
    tmp = f"{path}.tmp-{os.getpid()}-{threading.get_ident()}"
    try:
        ensure_dir()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        logger.debug("บันทึกไฟล์สำเร็จ: {}", path)
        return True
    except Exception as e:
        logger.exception("บันทึกไฟล์ {} ไม่สำเร็จ: {}", path, e)
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return False


# ---------- ฟังก์ชันจัดรูปแบบ JSON / XML ----------

def format_json(text):
    return json.dumps(json.loads(text), ensure_ascii=False, indent=2)


def minify_json(text):
    return json.dumps(json.loads(text), ensure_ascii=False, separators=(",", ":"))


def format_xml(text):
    dom = minidom.parseString(text.strip())
    pretty = dom.toprettyxml(indent="  ")
    lines = [ln for ln in pretty.split("\n") if ln.strip()]
    return "\n".join(lines)


def minify_xml(text):
    dom = minidom.parseString(text.strip())
    return re.sub(r">\s+<", "><", dom.toxml()).strip()


def detect_format(text, content_type=""):
    """เดาว่าเป็น json / xml / text — ดูเนื้อหาจริงก่อน (เชื่อถือได้กว่า Content-Type)"""
    s = (text or "").lstrip()
    # หมายเหตุ: ห้ามใช้ s[:1] in "{[" เพราะสตริงว่าง "" in "{[" เป็น True (body ว่างจะถูกมองเป็น JSON)
    if s.startswith(("{", "[")):
        return "json"
    if s.startswith("<"):
        return "xml"
    ct = (content_type or "").lower()
    if "json" in ct:
        return "json"
    if "xml" in ct or "html" in ct:
        return "xml"
    return "text"


def beautify_text(text, kind, content_type=""):
    if not text.strip():
        return text, "text"
    if kind == "auto":
        kind = detect_format(text, content_type)
    try:
        if kind == "json":
            return format_json(text), "json"
        if kind == "xml":
            return format_xml(text), "xml"
    except Exception as e:
        logger.warning("จัดรูปแบบ {} ไม่สำเร็จ: {}", kind, e)
        raise
    return text, "text"


def _strip_ns(tag):
    """ตัด namespace ออกจากชื่อ tag/attribute: '{http://...}Name' -> 'Name'"""
    if isinstance(tag, str) and tag.startswith("{"):
        return tag.split("}", 1)[1]
    return tag


def xml_to_obj(el):
    """แปลง element ของ XML เป็น dict/str (ตัด namespace ออก)"""
    node = {}
    for ak, av in el.attrib.items():
        node["@" + _strip_ns(ak)] = av
    children = list(el)
    if children:
        for c in children:
            tag = _strip_ns(c.tag)
            child = xml_to_obj(c)
            if tag in node:
                if not isinstance(node[tag], list):
                    node[tag] = [node[tag]]
                node[tag].append(child)
            else:
                node[tag] = child
        text = (el.text or "").strip()
        if text:
            node["#text"] = text
        return node
    text = (el.text or "").strip()
    if node:
        if text:
            node["#text"] = text
        return node
    return text


def parse_xml_obj(text):
    import xml.etree.ElementTree as ET
    root = ET.fromstring(text.strip())
    return {_strip_ns(root.tag): xml_to_obj(root)}


def unwrap_embedded_json(obj):
    """แกะค่า string ที่จริงๆ เป็น JSON หรือ XML ซ้อนอยู่ ให้กลายเป็น object (ทุกชั้น)"""
    if isinstance(obj, dict):
        return {k: unwrap_embedded_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [unwrap_embedded_json(v) for v in obj]
    if isinstance(obj, str):
        s = obj.strip()
        if s.startswith(("{", "[")) and s.endswith(("}", "]")):
            try:
                return unwrap_embedded_json(json.loads(s))
            except (ValueError, TypeError):
                return obj
        if s[:1] == "<":
            try:
                return unwrap_embedded_json(parse_xml_obj(s))
            except Exception:
                return obj
    return obj


def format_json_deep(text):
    return json.dumps(unwrap_embedded_json(json.loads(text)), ensure_ascii=False, indent=2)


def response_to_object(text, kind):
    if kind == "json":
        return unwrap_embedded_json(json.loads(text))
    return unwrap_embedded_json(parse_xml_obj(text))


def flatten_json(obj, prefix=""):
    rows = []
    # dict/list ว่างที่อยู่ในโครงสร้าง ให้แสดงเป็น {} / [] แทนที่จะหายไปจากมุมมอง Fields
    if isinstance(obj, (dict, list)) and not obj and prefix:
        rows.append((prefix, "{}" if isinstance(obj, dict) else "[]"))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            rows.extend(flatten_json(v, key))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            rows.extend(flatten_json(v, f"{prefix}[{i}]"))
    else:
        rows.append((prefix, obj))
    return rows


def _collapse_repeats(segs):
    """ยุบบล็อก path ที่ซ้ำติดกัน เช่น [A,B,C,D,A,B,C,D,E] -> [A,B,C,D,E]"""
    result = list(segs)
    changed = True
    while changed:
        changed = False
        n = len(result)
        for size in range(n // 2, 0, -1):
            for i in range(0, n - 2 * size + 1):
                if result[i:i + size] == result[i + size:i + 2 * size]:
                    result = result[:i + size] + result[i + 2 * size:]
                    changed = True
                    break
            if changed:
                break
    return result


def _shorten_path(path):
    segs = [_strip_ns(s) for s in path.split(".")]
    return ".".join(_collapse_repeats(segs))


def format_fields(text, kind):
    """มุมมองแยกฟิลด์ 'key = value' จัดคอลัมน์ ตัด namespace + ยุบ path ซ้ำ"""
    if kind not in ("json", "xml"):
        return text
    rows = [(_shorten_path(k), v) for k, v in flatten_json(response_to_object(text, kind))]
    if not rows:
        return "(ไม่มีข้อมูล)"
    width = max(len(str(k)) for k, _ in rows)
    lines = []
    for k, v in rows:
        if v is None:
            v = "null"
        elif isinstance(v, bool):
            v = "true" if v else "false"
        lines.append(f"{str(k).ljust(width)} = {v}")
    return "\n".join(lines)


# ---------- SOAP helper ----------

SOAP_TEMPLATES = {
    "SOAP 1.1": (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"\n'
        '               xmlns:web="http://example.com/webservice">\n'
        '  <soap:Header/>\n'
        '  <soap:Body>\n'
        '    <web:MethodName>\n'
        '      <web:param1>{{value1}}</web:param1>\n'
        '    </web:MethodName>\n'
        '  </soap:Body>\n'
        '</soap:Envelope>'
    ),
    "SOAP 1.2": (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope"\n'
        '               xmlns:web="http://example.com/webservice">\n'
        '  <soap:Header/>\n'
        '  <soap:Body>\n'
        '    <web:MethodName>\n'
        '      <web:param1>{{value1}}</web:param1>\n'
        '    </web:MethodName>\n'
        '  </soap:Body>\n'
        '</soap:Envelope>'
    ),
}


def soap_headers(version, action):
    """คืน headers ที่ SOAP ต้องใช้ตามเวอร์ชัน
    - SOAP 1.1: Content-Type: text/xml + header SOAPAction แยก
    - SOAP 1.2: Content-Type: application/soap+xml (action อยู่ใน Content-Type)"""
    headers = {}
    if version == "SOAP 1.2":
        ct = "application/soap+xml; charset=utf-8"
        if action:
            ct += f'; action="{action}"'
        headers["Content-Type"] = ct
    else:  # SOAP 1.1
        headers["Content-Type"] = "text/xml; charset=utf-8"
        if action:
            headers["SOAPAction"] = f'"{action}"'
    return headers


# ---------- Import: ตรวจรูปแบบไฟล์ + แปลง Postman -> PyMan (pure, ไม่ใช้ Tk) ----------

def migrate_collections(data):
    """ทำให้ collections อยู่ในรูป [{"name": str, "requests": [dict, ...]}, ...] เสมอ
    - รูปแบบเก่า (list ของ request dict ตรงๆ) -> ห่อเป็น "My Collection"
    - ทิ้งของที่ไม่ใช่ dict (collection/request) พร้อม log warning — กันขยะถูก save ลง
      collections.json แล้วทำให้ sidebar พังทุกครั้งที่เปิดโปรแกรม"""
    if not isinstance(data, list):
        if data not in (None, [], {}):
            logger.warning("ข้อมูล collections ไม่ใช่ list (เป็น {}) — ข้ามทั้งหมด", type(data).__name__)
        return []
    cols, loose = [], []
    bad_cols = bad_reqs = 0
    for c in data:
        if not isinstance(c, dict):
            bad_cols += 1
        elif "requests" in c:
            cols.append(c)
        else:
            loose.append(c)   # request dict ของรูปแบบเก่า (flat)
    for c in cols:
        if not isinstance(c.get("name"), str):
            c["name"] = str(c["name"]) if c.get("name") is not None else "Collection"
        reqs = c.get("requests")
        if not isinstance(reqs, list):   # กัน requests ที่ไม่ใช่ list (ไฟล์แก้มือ) ทำให้ sidebar พัง
            c["requests"] = []
            continue
        good = [r for r in reqs if isinstance(r, dict)]
        bad_reqs += len(reqs) - len(good)
        c["requests"] = good
    if loose:
        logger.info("แปลงข้อมูล collection เก่า ({} request) เป็นรูปแบบใหม่", len(loose))
        cols.append({"name": "My Collection", "requests": loose})
    if bad_cols or bad_reqs:
        logger.warning("ทิ้งข้อมูล collection ที่ไม่ถูกต้อง: collection {} รายการ, request {} รายการ",
                       bad_cols, bad_reqs)
    return cols


def detect_import_format(data):
    """คืน "pyman" / "postman_collection" / "postman_environment" / "postman_dump" / "unknown" """
    if not isinstance(data, dict):
        return "unknown"
    if isinstance(data.get("item"), list) and isinstance(data.get("info"), dict):
        return "postman_collection"
    if isinstance(data.get("values"), list) and "name" in data and "item" not in data:
        return "postman_environment"
    if "collections" in data or "environments" in data:
        if isinstance(data.get("environments"), list):
            return "postman_dump"
        cols = data.get("collections")
        if isinstance(cols, list):
            for c in cols:
                if isinstance(c, dict) and (
                        (isinstance(c.get("info"), dict) and isinstance(c.get("item"), list))
                        or "order" in c):
                    return "postman_dump"
        return "pyman"
    return "unknown"


def _pm_str(v):
    return "" if v is None else str(v)


def _pm_kv_list(items):
    """แปลง list ของ {key, value, disabled} ของ Postman -> [{key, value, enabled}] แบบ PyMan"""
    out = []
    if not isinstance(items, list):
        return out
    for it in items:
        if not isinstance(it, dict):
            continue
        k = _pm_str(it.get("key")).strip()
        if not k:
            continue
        out.append({"key": k, "value": _pm_str(it.get("value")), "enabled": not it.get("disabled", False)})
    return out


def _pm_headers(header):
    if isinstance(header, str):   # รูปแบบ "K: V\nK2: V2"
        out = []
        for line in header.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                if k.strip():
                    out.append({"key": k.strip(), "value": v.strip(), "enabled": True})
        return out
    return _pm_kv_list(header)


def _pm_url(url):
    """คืน (url, params) — ถ้ามี query list จะตัด query ออกจาก url (กันส่ง query ซ้ำสองรอบ)"""
    if isinstance(url, str):
        return url, []
    if not isinstance(url, dict):
        return "", []
    raw = url.get("raw")
    if not isinstance(raw, str):
        host = url.get("host", "")
        host = ".".join(_pm_str(h) for h in host) if isinstance(host, list) else _pm_str(host)
        path = url.get("path", "")
        path = "/".join(_pm_str(p) if not isinstance(p, dict) else _pm_str(p.get("value"))
                        for p in path) if isinstance(path, list) else _pm_str(path)
        raw = ""
        if url.get("protocol"):
            raw += f"{url['protocol']}://"
        raw += host
        if url.get("port"):
            raw += f":{url['port']}"
        if path:
            raw += "/" + path.lstrip("/")
        q = url.get("query")
        if not isinstance(q, list):
            return raw, []
    q = url.get("query")
    if isinstance(q, list):
        return raw.split("?", 1)[0], _pm_kv_list(q)
    return raw, []


def _pm_auth_params(auth, typ):
    """v2.1 เก็บเป็น list ของ {key, value}, v2.0 เป็น dict ธรรมดา -> dict"""
    p = auth.get(typ)
    if isinstance(p, dict):
        return {str(k): v for k, v in p.items()}
    out = {}
    if isinstance(p, list):
        for it in p:
            if isinstance(it, dict) and it.get("key") is not None:
                out[str(it["key"])] = it.get("value")
    return out


def _pm_has_auth(auth):
    return isinstance(auth, dict) and isinstance(auth.get("type"), str) and auth["type"] != "inherit"


def _pm_auth(auth, stats):
    """คืน (auth_type, auth dict) ตามชนิดที่ PyMan รองรับ"""
    if not _pm_has_auth(auth):
        return "No Auth", {}
    t = auth["type"].lower()
    p = _pm_auth_params(auth, auth["type"])
    if t == "noauth":
        return "No Auth", {}
    if t == "bearer":
        return "Bearer Token", {"token": _pm_str(p.get("token"))}
    if t == "basic":
        return "Basic Auth", {"username": _pm_str(p.get("username")), "password": _pm_str(p.get("password"))}
    if t == "apikey":
        where = _pm_str(p.get("in")).lower()
        return "API Key", {"key": _pm_str(p.get("key")), "value": _pm_str(p.get("value")),
                           "add_to": "Query Params" if where == "query" else "Header"}
    stats["auth_unsupported"][t] = stats["auth_unsupported"].get(t, 0) + 1
    return "No Auth", {}


def _pm_body(body, stats):
    """คืน (body_type, body_raw, body_form, gql_vars)"""
    none = ("none", "", [], "")
    if not isinstance(body, dict) or body.get("disabled"):
        return none
    mode = body.get("mode")
    if mode in (None, "", "none"):
        return none
    if mode == "raw":
        raw = _pm_str(body.get("raw"))
        if not raw.strip():
            return none
        lang = None
        opts = body.get("options")
        if isinstance(opts, dict) and isinstance(opts.get("raw"), dict):
            lang = opts["raw"].get("language")
        kind = str(lang).lower() if lang else detect_format(raw)
        bt = {"json": "raw (JSON)", "xml": "raw (XML)"}.get(kind, "raw (Text)")
        return bt, raw, [], ""
    if mode == "urlencoded":
        return "x-www-form-urlencoded", "", _pm_kv_list(body.get("urlencoded")), ""
    if mode == "formdata":
        items = body.get("formdata") if isinstance(body.get("formdata"), list) else []
        kept = []
        for it in items:
            if isinstance(it, dict) and it.get("type") == "file":
                stats["form_files"] += 1
            else:
                kept.append(it)
        return "form-data", "", _pm_kv_list(kept), ""
    if mode == "graphql":
        g = body.get("graphql") if isinstance(body.get("graphql"), dict) else {}
        variables = g.get("variables")
        if isinstance(variables, (dict, list)):
            variables = json.dumps(variables, ensure_ascii=False, indent=2)
        return "GraphQL", _pm_str(g.get("query")), [], _pm_str(variables)
    stats["file_body"] += 1   # file/binary หรือ mode ที่ไม่รู้จัก
    return none


PM_SCRIPT_HEADER = ("# [นำเข้าจาก Postman] สคริปต์นี้เป็น JavaScript — PyMan รันสคริปต์เป็น Python "
                    "ต้องเขียนใหม่เป็น Python ก่อนใช้งาน (โค้ดเดิมถูก comment ไว้ด้านล่าง)")


def _pm_script_lines(event):
    script = event.get("script") if isinstance(event, dict) else None
    if not isinstance(script, dict):
        return []
    ex = script.get("exec")
    if isinstance(ex, str):
        ex = [ex]
    if not isinstance(ex, list):
        return []
    lines = []
    for part in ex:
        lines.extend(_pm_str(part).replace("\x00", "").splitlines() or [""])
    return lines if "".join(lines).strip() else []


def _pm_scripts(events, stats):
    """คืน (pre_script, test_script) — ทุกบรรทัดถูก comment ด้วย '# ' ห้ามรัน JavaScript เป็น Python"""
    out = {"prerequest": [], "test": []}
    if isinstance(events, list):
        for ev in events:
            if isinstance(ev, dict) and ev.get("listen") in out:
                out[ev["listen"]].extend(_pm_script_lines(ev))
    res = []
    for kind in ("prerequest", "test"):
        lines = out[kind]
        if lines:
            stats["scripts"] += 1
            res.append("\n".join([PM_SCRIPT_HEADER] + [("# " + ln).rstrip() for ln in lines]))
        else:
            res.append("")
    return res[0], res[1]


def _pm_has_scripts(events):
    return isinstance(events, list) and any(
        isinstance(ev, dict) and _pm_script_lines(ev) for ev in events)


def _pm_request(item, name, inherited_auth, stats):
    req = item.get("request")
    if isinstance(req, str):
        req = {"url": req, "method": "GET"}
    if not isinstance(req, dict):
        stats["bad_items"] += 1
        return None
    url, params = _pm_url(req.get("url"))
    auth = req.get("auth") if _pm_has_auth(req.get("auth")) else inherited_auth
    auth_type, auth_d = _pm_auth(auth, stats)
    bt, braw, bform, gvars = _pm_body(req.get("body"), stats)
    pre, test = _pm_scripts(item.get("event"), stats)
    return {
        "name": name,
        "method": (_pm_str(req.get("method")).strip() or "GET").upper(),
        "url": url,
        "params": params,
        "headers": _pm_headers(req.get("header")),
        "auth_type": auth_type,
        "auth": auth_d,
        "body_type": bt,
        "body_raw": braw,
        "body_form": bform,
        "gql_vars": gvars,
        "protocol": "HTTP",
        "pre_script": pre,
        "test_script": test,
    }


def _pm_walk(items, prefix, inherited_auth, out, stats):
    if not isinstance(items, list):
        return
    for it in items:
        if not isinstance(it, dict):
            stats["bad_items"] += 1
            continue
        name = _pm_str(it.get("name")).strip()
        if isinstance(it.get("item"), list):   # folder
            if _pm_has_scripts(it.get("event")):
                stats["level_scripts"] += 1
            folder_auth = it.get("auth") if _pm_has_auth(it.get("auth")) else inherited_auth
            _pm_walk(it["item"], prefix + [name or "Folder"], folder_auth, out, stats)
            continue
        if not name:
            r = it.get("request")
            u = r if isinstance(r, str) else (_pm_url(r.get("url"))[0] if isinstance(r, dict) else "")
            name = u or f"Request {len(out) + 1}"
        req = _pm_request(it, " / ".join(prefix + [name]), inherited_auth, stats)
        if req is not None:
            out.append(req)


def _new_import_stats():
    return {"auth_unsupported": {}, "form_files": 0, "file_body": 0, "scripts": 0,
            "level_scripts": 0, "bad_items": 0, "legacy": 0, "bad_entries": 0}


def _convert_postman_collection(col, stats):
    """Postman collection v2.0/v2.1 -> (collection dict, (env_name, env) หรือ None)"""
    info = col.get("info") if isinstance(col.get("info"), dict) else {}
    name = _pm_str(info.get("name")).strip() or "Postman Collection"
    if _pm_has_scripts(col.get("event")):
        stats["level_scripts"] += 1
    reqs = []
    col_auth = col.get("auth") if _pm_has_auth(col.get("auth")) else None
    _pm_walk(col.get("item"), [], col_auth, reqs, stats)
    env = None
    if isinstance(col.get("variable"), list):
        vals = {}
        for v in col["variable"]:
            if isinstance(v, dict) and not v.get("disabled") and _pm_str(v.get("key")).strip():
                vals[_pm_str(v["key"]).strip()] = _pm_str(v.get("value"))
        if vals:
            env = (name, vals)
    return {"name": name, "requests": reqs}, env


def _convert_postman_env(env, stats):
    """{"name", "values": [{key, value, enabled}]} -> (name, {key: value_str}) หรือ None"""
    if not isinstance(env, dict) or not isinstance(env.get("values"), list):
        stats["bad_entries"] += 1
        return None
    name = _pm_str(env.get("name")).strip() or "Postman Environment"
    vals = {}
    for v in env["values"]:
        if not isinstance(v, dict) or v.get("enabled") is False:
            continue
        k = _pm_str(v.get("key")).strip()
        if k:
            vals[k] = _pm_str(v.get("value"))
    return name, vals


def _import_notes(stats):
    notes = []
    if stats["scripts"]:
        notes.append(f"สคริปต์ Postman (JavaScript) {stats['scripts']} สคริปต์ถูกนำเข้าเป็น comment "
                     "— ต้องเขียนใหม่เป็น Python ก่อนใช้งาน")
    if stats["level_scripts"]:
        notes.append(f"สคริปต์ระดับ collection/folder {stats['level_scripts']} ชุดไม่ถูกนำเข้า "
                     "(PyMan ไม่มีการสืบทอดสคริปต์)")
    if stats["auth_unsupported"]:
        kinds = ", ".join(f"{k} ({n})" for k, n in sorted(stats["auth_unsupported"].items()))
        notes.append(f"Auth ที่ PyMan ยังไม่รองรับถูกตั้งเป็น No Auth: {kinds}")
    if stats["form_files"]:
        notes.append(f"ข้ามฟิลด์ไฟล์ใน form-data {stats['form_files']} ฟิลด์ (PyMan ยังไม่รองรับการแนบไฟล์)")
    if stats["file_body"]:
        notes.append(f"body แบบไฟล์/binary {stats['file_body']} request ถูกตั้งเป็น none")
    if stats["legacy"]:
        notes.append(f"ข้าม collection รูปแบบ Postman v1 (เก่า) {stats['legacy']} รายการ "
                     "— กรุณา export ใหม่เป็น Collection v2.1")
    if stats["bad_items"]:
        notes.append(f"ข้ามรายการที่ไม่ใช่ request ที่ถูกต้อง {stats['bad_items']} รายการ")
    if stats["bad_entries"]:
        notes.append(f"ข้ามข้อมูลที่รูปแบบไม่ถูกต้อง {stats['bad_entries']} รายการ")
    return notes


def convert_import(data):
    """แปลงข้อมูลที่อ่านจากไฟล์ import เป็นรูปแบบของ PyMan — ไม่ raise กับข้อมูลเสีย
    คืน {"format", "collections": [{"name", "requests"}], "environments": {name: {k: v}}, "notes": [str]}"""
    fmt = detect_import_format(data)
    result = {"format": fmt, "collections": [], "environments": {}, "notes": []}
    stats = _new_import_stats()
    try:
        if fmt == "postman_collection":
            col, env = _convert_postman_collection(data, stats)
            result["collections"].append(col)
            if env:
                result["environments"][env[0]] = env[1]
        elif fmt == "postman_environment":
            env = _convert_postman_env(data, stats)
            if env:
                result["environments"][env[0]] = env[1]
        elif fmt == "postman_dump":
            cols = data.get("collections")
            for c in cols if isinstance(cols, list) else []:
                if isinstance(c, dict) and isinstance(c.get("info"), dict) and isinstance(c.get("item"), list):
                    col, env = _convert_postman_collection(c, stats)
                    result["collections"].append(col)
                    if env:
                        result["environments"].setdefault(env[0], env[1])
                elif isinstance(c, dict) and ("order" in c or "requests" in c):
                    stats["legacy"] += 1
                else:
                    stats["bad_entries"] += 1
            envs = data.get("environments")
            for e in envs if isinstance(envs, list) else []:
                env = _convert_postman_env(e, stats)
                if env:
                    name, n = env[0], 2
                    while name in result["environments"]:   # ชื่อซ้ำภายในไฟล์เดียวกัน
                        name = f"{env[0]} ({n})"
                        n += 1
                    result["environments"][name] = env[1]
        elif fmt == "pyman":
            if "collections" in data:
                raw_cols = data["collections"]
                if isinstance(raw_cols, list):   # นับของเสียไว้แจ้งผู้ใช้ (migrate จะทิ้งให้)
                    for c in raw_cols:
                        if not isinstance(c, dict):
                            stats["bad_entries"] += 1
                        elif isinstance(c.get("requests"), list):
                            stats["bad_entries"] += sum(not isinstance(r, dict) for r in c["requests"])
                elif raw_cols not in (None, [], {}):
                    stats["bad_entries"] += 1
                result["collections"] = migrate_collections(raw_cols)
            envs = data.get("environments")
            if isinstance(envs, dict) and isinstance(envs.get("envs"), dict):
                for name, vals in envs["envs"].items():
                    if isinstance(vals, dict):   # ค่าต้องเป็น string เสมอ (None -> "")
                        result["environments"][str(name)] = {str(k): _pm_str(v) for k, v in vals.items()}
                    else:
                        stats["bad_entries"] += 1
    except Exception as e:
        logger.exception("แปลงข้อมูล import ({}) ไม่สำเร็จบางส่วน: {}", fmt, e)
        stats["bad_entries"] += 1
    # ตรวจรอบสุดท้าย: ต้องเป็น {"name": str, "requests": [dict]} เท่านั้น
    result["collections"] = migrate_collections(
        [c for c in result["collections"] if isinstance(c, dict) and "requests" in c])
    # ทุก request ที่นำเข้าต้องมี name/method/url เป็น string (ทำเฉพาะตอน import
    # ไม่ทำใน migrate_collections เพื่อไม่ให้ collections.json เดิมถูกเขียนใหม่ตอนเปิดโปรแกรม)
    for c in result["collections"]:
        for i, r in enumerate(c["requests"], 1):
            r["method"] = (_pm_str(r.get("method")).strip() or "GET").upper()
            r["url"] = _pm_str(r.get("url"))
            name = _pm_str(r.get("name")).strip()
            r["name"] = name or r["url"] or f"Request {i}"
    result["notes"] = _import_notes(stats)
    return result


# ---------- ตารางคีย์-ค่าที่แก้ไขได้ (customtkinter) ----------

class KeyValueTable(ctk.CTkScrollableFrame):
    """ตาราง key/value จัดด้วย grid เดียวกันทั้งหัวคอลัมน์และแถว
    (หัว 'Key'/'Value' ตรงแนวช่องกรอกเสมอ) พื้นหลังโปร่งใสกลืนกับแท็บ"""

    def __init__(self, master, columns=("Key", "Value"), **kw):
        # ใช้สีพื้นเดียวกับ CTkTabview (['gray86','gray17']) จึงกลืนกับแท็บ
        # และ label หัวคอลัมน์แสดงผลถูกต้อง (ถ้าใช้ transparent จะเกิดกล่องเข้มผิดธีม)
        kw.setdefault("fg_color", C("surface"))
        super().__init__(master, corner_radius=0, **kw)
        self.rows = []

        self.grid_columnconfigure(1, weight=1, uniform="kv")
        self.grid_columnconfigure(2, weight=2, uniform="kv")

        hdr_font = ui_font(12, "bold")
        ctk.CTkLabel(self, text="", width=26).grid(row=0, column=0)
        ctk.CTkLabel(self, text=columns[0].upper(), anchor="w", font=hdr_font,
                     text_color=C("muted")).grid(row=0, column=1, sticky="w", padx=8, pady=(2, 2))
        ctk.CTkLabel(self, text=columns[1].upper(), anchor="w", font=hdr_font,
                     text_color=C("muted")).grid(row=0, column=2, sticky="w", padx=8, pady=(2, 2))

        self.add_row()

    def add_row(self, key="", value="", enabled=True):
        var = tk.BooleanVar(value=enabled)
        chk = ctk.CTkCheckBox(self, text="", width=24, variable=var)
        key_entry = ctk.CTkEntry(self, placeholder_text="key")
        if key:
            key_entry.insert(0, key)
        value_entry = ctk.CTkEntry(self, placeholder_text="value")
        if value:
            value_entry.insert(0, value)

        row = {"enabled": var, "key": key_entry, "value": value_entry, "chk": chk}
        del_btn = ctk.CTkButton(self, text="✕", width=28, height=28, fg_color="transparent",
                                hover_color=C("hover"), text_color=C("muted"),
                                command=lambda: self.remove_row(row))
        row["del"] = del_btn

        def on_type(event=None):
            if row is self.rows[-1] and (key_entry.get() or value_entry.get()):
                self.add_row()

        key_entry.bind("<KeyRelease>", on_type)
        value_entry.bind("<KeyRelease>", on_type)

        self.rows.append(row)
        self._regrid()

    def _regrid(self):
        for i, row in enumerate(self.rows, start=1):
            row["chk"].grid(row=i, column=0, padx=(4, 2), pady=3)
            row["key"].grid(row=i, column=1, sticky="ew", padx=6, pady=3)
            row["value"].grid(row=i, column=2, sticky="ew", padx=6, pady=3)
            row["del"].grid(row=i, column=3, padx=(2, 6), pady=3)

    def remove_row(self, row):
        if len(self.rows) <= 1:
            row["key"].delete(0, "end")
            row["value"].delete(0, "end")
            return
        for key in ("chk", "key", "value", "del"):
            row[key].destroy()
        self.rows.remove(row)
        self._regrid()

    def get_pairs(self, only_enabled=True):
        result = []
        for r in self.rows:
            k = r["key"].get().strip()
            if not k:
                continue
            if only_enabled and not r["enabled"].get():
                continue
            result.append((k, r["value"].get()))
        return result

    def set_pairs(self, pairs):
        for r in list(self.rows):
            for key in ("chk", "key", "value", "del"):
                r[key].destroy()
        self.rows = []
        for item in pairs:
            if isinstance(item, dict):
                self.add_row(item.get("key", ""), item.get("value", ""), item.get("enabled", True))
            else:
                self.add_row(item[0], item[1])
        self.add_row()

    def to_list(self):
        out = []
        for r in self.rows:
            k = r["key"].get().strip()
            if not k:
                continue
            out.append({"key": k, "value": r["value"].get(), "enabled": r["enabled"].get()})
        return out


# ---------- ช่องแสดงโค้ด: เลขบรรทัด + ระบายสี JSON/XML ----------

class CodeText(ctk.CTkFrame):
    _TAGS = ("json_key", "json_str", "json_num", "json_kw", "json_punct",
             "xml_tag", "xml_attr", "xml_str")

    def __init__(self, master, wrap="none", height=None, palette=None):
        # กรอบโค้งมนเส้นบางรอบช่องโค้ด (สีขอบ/พื้นมาจาก THEMES)
        super().__init__(master, fg_color=C("text_bg"), border_width=1, border_color=C("border"),
                         corner_radius=RADIUS)
        self._palette = palette or THEMES["dark"]
        self._last_kind = ""

        self.linenumbers = tk.Text(self, width=4, padx=6, takefocus=0, border=0,
                                   font=MONO, wrap="none", state="disabled", cursor="arrow",
                                   highlightthickness=0, pady=6, spacing1=1, spacing3=1)
        self.linenumbers.tag_configure("right", justify="right")
        self.linenumbers.pack(side="left", fill="y", padx=(2, 0), pady=2)

        self._yscroll = ctk.CTkScrollbar(self, command=self._on_scrollbar, width=12)
        self._yscroll.pack(side="right", fill="y", padx=(0, 2), pady=4)

        opts = dict(wrap=wrap, font=MONO, undo=True, border=0, highlightthickness=0,
                    padx=8, pady=6, spacing1=1, spacing3=1)
        if height:
            opts["height"] = height
        self.text = tk.Text(self, **opts)
        self.text.pack(side="left", fill="both", expand=True, pady=2)
        self.text.config(yscrollcommand=self._on_textscroll)

        self.apply_theme(self._palette)
        self.text.bind("<KeyRelease>", lambda e: self._update_linenumbers())
        self._update_linenumbers()

    def _on_scrollbar(self, *args):
        self.text.yview(*args)
        self.linenumbers.yview(*args)

    def _on_textscroll(self, first, last):
        self._yscroll.set(first, last)
        self.linenumbers.yview_moveto(first)

    def _update_linenumbers(self):
        count = int(self.text.index("end-1c").split(".")[0])
        nums = "\n".join(str(i) for i in range(1, count + 1))
        self.linenumbers.config(state="normal")
        self.linenumbers.delete("1.0", "end")
        self.linenumbers.insert("1.0", nums, "right")
        self.linenumbers.config(state="disabled", width=max(3, len(str(count))))
        self.linenumbers.yview_moveto(self.text.yview()[0])

    def apply_theme(self, palette):
        self._palette = palette
        self.text.config(background=palette["text_bg"], foreground=palette["text_fg"],
                         insertbackground=palette["insert"], selectbackground=palette["select_bg"],
                         selectforeground=palette["text_fg"],
                         inactiveselectbackground=palette["select_bg"])
        self.linenumbers.config(background=palette["text_bg"], foreground=palette["gutter_fg"])
        for tag, color in palette["syntax"].items():
            self.text.tag_config(tag, foreground=color)
        if self._last_kind:
            self.highlight(self._last_kind)

    def clear_tags(self):
        for tag in self._TAGS:
            self.text.tag_remove(tag, "1.0", "end")

    def _tag(self, start, end, tag):
        self.text.tag_add(tag, f"1.0+{start}c", f"1.0+{end}c")

    def highlight(self, kind):
        self._last_kind = kind
        self.clear_tags()
        try:
            content = self.text.get("1.0", "end-1c")
            if kind == "json":
                self._highlight_json(content)
            elif kind == "xml":
                self._highlight_xml(content)
        except Exception as e:
            logger.debug("highlight ({}) ล้มเหลว: {}", kind, e)

    def _highlight_json(self, s):
        for m in re.finditer(r'"(?:\\.|[^"\\])*"', s):
            is_key = re.match(r'\s*:', s[m.end():])
            self._tag(m.start(), m.end(), "json_key" if is_key else "json_str")
        for m in re.finditer(r'-?\b\d+\.?\d*(?:[eE][+-]?\d+)?\b', s):
            self._tag(m.start(), m.end(), "json_num")
        for m in re.finditer(r'\b(?:true|false|null)\b', s):
            self._tag(m.start(), m.end(), "json_kw")
        self.text.tag_raise("json_str")
        self.text.tag_raise("json_key")

    def _highlight_xml(self, s):
        for m in re.finditer(r'</?([\w:.\-]+)', s):
            self._tag(m.start(1), m.end(1), "xml_tag")
        for m in re.finditer(r'([\w:.\-]+)=', s):
            self._tag(m.start(1), m.end(1), "xml_attr")
        for m in re.finditer(r'"[^"]*"', s):
            self._tag(m.start(), m.end(), "xml_str")

    def get(self, *a):
        return self.text.get(*a)

    def delete(self, *a):
        r = self.text.delete(*a)
        self._update_linenumbers()
        return r

    def insert(self, *a):
        r = self.text.insert(*a)
        self._update_linenumbers()
        return r


# ---------- object แบบ pm ของ Postman สำหรับใช้ใน script ----------

class PMResponse:
    def __init__(self, resp, elapsed_ms):
        self._resp = resp
        self.code = resp.status_code
        self.status = resp.reason
        self.time_ms = elapsed_ms
        self.headers = dict(resp.headers)
        self.text = resp.text

    def json(self):
        return self._resp.json()


class PMEnvironment:
    def __init__(self, app):
        self._app = app

    def get(self, key):
        active = self._app.environments.get("active", "No Environment")
        return self._app.environments.get("envs", {}).get(active, {}).get(key)

    def set(self, key, value):
        active = self._app.environments.get("active", "No Environment")
        if active == "No Environment":
            logger.warning("script พยายาม set ตัวแปร '{}' แต่ยังไม่ได้เลือก environment", key)
            return
        self._app.environments.setdefault("envs", {}).setdefault(active, {})[key] = str(value)
        save_json(ENV_FILE, self._app.environments)
        logger.debug("script ตั้งค่า env {}={} ใน '{}'", key, value, active)


class PM:
    def __init__(self, app, response=None):
        self.environment = PMEnvironment(app)
        self.response = response
        self.tests = []

    def test(self, name, condition):
        try:
            passed = bool(condition() if callable(condition) else condition)
            self.tests.append((name, passed, ""))
        except Exception as e:
            self.tests.append((name, False, str(e)))

    def expect(self, value):
        class _Expect:
            def to_equal(self, other):
                assert value == other, f"{value!r} != {other!r}"

            def to_be_true(self):
                assert bool(value), f"{value!r} ไม่เป็น True"

            def to_contain(self, item):
                assert item in value, f"{item!r} ไม่อยู่ใน response"
        return _Expect()


# ---------- แอปหลัก ----------

class PyManApp(ctk.CTk):
    def __init__(self):
        # ธีม CTk ต้องตั้งก่อนสร้างหน้าต่าง (CTk อ่านสีพื้นหลังตอน __init__)
        ctk.set_default_color_theme("blue")
        _apply_ctk_theme()
        super().__init__()
        _init_fonts(self)

        ensure_dir()
        self.history = load_json(HISTORY_FILE, [])
        if not isinstance(self.history, list):
            self.history = []
        self.collections = self._migrate_collections(load_json(COLLECTION_FILE, []))
        self.environments = load_json(ENV_FILE, {"active": "No Environment", "envs": {}})
        if not isinstance(self.environments, dict):
            self.environments = {"active": "No Environment", "envs": {}}
        if not isinstance(self.environments.get("envs"), dict):
            self.environments["envs"] = {}
        self.settings = load_json(SETTINGS_FILE, {})
        if not isinstance(self.settings, dict):
            self.settings = {}
        self.theme_name = self.settings.get("theme", str(config.get("Theme", "dark")))
        if self.theme_name not in THEMES:
            self.theme_name = "dark"

        ctk.set_appearance_mode(self.theme_name)

        self.title(f"{Program_Name} — API Client")
        self.geometry("1380x880")
        self.minsize(1100, 700)
        self._set_app_logo()

        logger.info("เริ่มต้น GUI (customtkinter, theme={})", self.theme_name)

        self.verify_ssl = tk.BooleanVar(value=_is_truthy(config.get("Verify_SSL", 1)))
        self.follow_redirects = tk.BooleanVar(value=_is_truthy(config.get("Follow_Redirects", 1)))
        self.timeout_var = tk.StringVar(value=str(config.get("Default_Timeout", 60)))
        self.method_var = tk.StringVar(value="GET")
        self._busy = False          # กันกด Send ซ้ำ (ปุ่ม/Enter) ระหว่างรอ response

        self._code_widgets = []

        self._build_ui()
        self._setup_clipboard_shortcuts()
        self._refresh_sidebar()
        self._refresh_env_combo()
        self.apply_theme(self.theme_name)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        logger.info("GUI พร้อมใช้งาน")

    def _set_app_logo(self):
        """ตั้ง icon ของหน้าต่างจาก AppLogo.png (best effort)"""
        self._logo_image = None
        if not os.path.exists(LOGO_PATH):
            logger.warning("ไม่พบไฟล์โลโก้: {}", LOGO_PATH)
            return
        try:
            img = tk.PhotoImage(file=LOGO_PATH)
            self._logo_iconphoto = img
            self.iconphoto(True, img)
            logger.info("ตั้ง app logo จาก {}", LOGO_PATH)
        except Exception as e:
            logger.warning("ตั้ง app logo ไม่สำเร็จ: {}", e)

    def _add_logo_widget(self, parent):
        """แสดงโลโก้เล็กๆ ที่แถบบนซ้าย (ถ้ามีไฟล์)"""
        if not os.path.exists(LOGO_PATH):
            return
        try:
            from PIL import Image
            img = Image.open(LOGO_PATH)
            self._logo_ctk = ctk.CTkImage(light_image=img, dark_image=img, size=(28, 28))
            ctk.CTkLabel(parent, image=self._logo_ctk, text="").pack(side="left", padx=(12, 6))
        except Exception as e:
            logger.debug("แสดงโลโก้บนแถบบนไม่สำเร็จ (ข้ามได้): {}", e)

    # ---------------- UI ----------------
    def _ghost_btn(self, parent, text, command, width=None, **kw):
        """ปุ่มรอง: พื้นโปร่ง ขอบบาง — ใช้กับ action ที่ไม่ใช่ปุ่มหลัก"""
        opts = dict(text=text, command=command, fg_color="transparent", hover_color=C("hover"),
                    text_color=C("fg"), border_width=1, border_color=C("border"), height=32)
        if width:
            opts["width"] = width
        opts.update(kw)
        return ctk.CTkButton(parent, **opts)

    def _build_ui(self):
        # ===== แถบบน: โลโก้ + ชื่อ | environment | import/export + ธีม =====
        topbar = ctk.CTkFrame(self, fg_color=C("surface"), corner_radius=0, height=56)
        topbar.pack(fill="x")
        topbar.pack_propagate(False)
        ctk.CTkFrame(self, fg_color=C("border"), corner_radius=0, height=1).pack(fill="x")
        self._add_logo_widget(topbar)
        ctk.CTkLabel(topbar, text=Program_Name, font=ui_font(17, "bold")).pack(side="left")
        ctk.CTkLabel(topbar, text=f"v{Program_Version}", font=ui_font(12),
                     text_color=C("muted")).pack(side="left", padx=(6, 24), pady=(4, 0))

        ctk.CTkLabel(topbar, text="Environment", font=ui_font(12), text_color=C("muted")).pack(side="left", padx=(0, 8))
        self.env_var = tk.StringVar(value="No Environment")
        self.env_menu = ctk.CTkOptionMenu(topbar, variable=self.env_var, width=200, height=32,
                                          values=["No Environment"], command=self._on_env_change,
                                          dynamic_resizing=False)
        self.env_menu.pack(side="left")
        self._ghost_btn(topbar, "จัดการ Env…", self._manage_env, width=100).pack(side="left", padx=8)

        self.theme_menu = ctk.CTkSegmentedButton(topbar, values=["สว่าง (Light)", "มืด (Dark)"],
                                                 command=self._on_theme_change, height=32)
        self.theme_menu.set("มืด (Dark)" if self.theme_name == "dark" else "สว่าง (Light)")
        self.theme_menu.pack(side="right", padx=(8, 14))
        self._ghost_btn(topbar, "Export", self._export_collections, width=76).pack(side="right", padx=4)
        self._ghost_btn(topbar, "Import", self._import_collections, width=76).pack(side="right", padx=4)

        main = ctk.CTkFrame(self, fg_color="transparent")
        main.pack(fill="both", expand=True, padx=12, pady=12)

        # ===== ซ้าย: sidebar (ล็อกความกว้างคงที่) =====
        left = ctk.CTkFrame(main, width=290, fg_color=C("surface"), border_width=1, border_color=C("border"))
        left.pack(side="left", fill="y", padx=(0, 12))
        left.pack_propagate(False)

        col_bar = ctk.CTkFrame(left, fg_color="transparent")
        col_bar.pack(fill="x", pady=(12, 6), padx=12)
        ctk.CTkLabel(col_bar, text="COLLECTIONS", font=ui_font(12, "bold"),
                     text_color=C("muted")).pack(side="left")
        self._ghost_btn(col_bar, "เปลี่ยนชื่อ", self._rename_selected, width=74, height=28).pack(side="right")
        ctk.CTkButton(col_bar, text="+ ใหม่", width=64, height=28,
                      command=self._new_collection).pack(side="right", padx=(0, 6))

        tree_wrap = ctk.CTkFrame(left, fg_color="transparent")
        tree_wrap.pack(fill="both", expand=True, padx=(8, 4), pady=2)
        self.tree = ttk.Treeview(tree_wrap, show="tree", selectmode="browse", style="PyMan.Treeview")
        self.tree.pack(fill="both", expand=True, side="left")
        tsb = ctk.CTkScrollbar(tree_wrap, command=self.tree.yview, width=12)
        tsb.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=tsb.set)
        self.tree.bind("<Double-1>", lambda e: self._load_selected())
        self.tree.bind("<Button-2>", self._tree_context_menu)
        self.tree.bind("<Button-3>", self._tree_context_menu)

        btns = ctk.CTkFrame(left, fg_color="transparent")
        btns.pack(fill="x", pady=12, padx=12)
        # width เล็กแล้วให้ expand แบ่งพื้นที่เท่ากัน (ค่าเริ่มต้น 140px ทำให้ปุ่มที่สามล้นหาย)
        self._ghost_btn(btns, "โหลด", self._load_selected, width=40).pack(side="left", expand=True, fill="x", padx=(0, 3))
        self._ghost_btn(btns, "ลบ", self._delete_selected, width=40, text_color=C("err")).pack(
            side="left", expand=True, fill="x", padx=3)
        self._ghost_btn(btns, "ล้าง History", self._clear_history, width=40).pack(
            side="left", expand=True, fill="x", padx=(3, 0))

        # ===== ขวา =====
        right = ctk.CTkFrame(main, fg_color="transparent")
        right.pack(side="left", fill="both", expand=True)

        # แถบ URL เป็นการ์ดเดียว: protocol | method | URL | Send | (aux) | บันทึก | cURL
        urlbar = ctk.CTkFrame(right, fg_color=C("surface"), border_width=1, border_color=C("border"))
        urlbar.pack(fill="x", pady=(0, 8))
        self._urlbar = urlbar
        self._right_frame = right
        self.protocol_var = tk.StringVar(value="HTTP")
        ctk.CTkOptionMenu(urlbar, variable=self.protocol_var, width=112, height=38,
                          values=["HTTP", "WebSocket", "gRPC", "RabbitMQ", "MQTT"],
                          command=self._on_protocol_change, font=ui_font(13, "bold"),
                          dynamic_resizing=False).pack(side="left", padx=(10, 6), pady=10)
        self.method_menu = ctk.CTkOptionMenu(urlbar, variable=self.method_var, values=HTTP_METHODS,
                                             width=104, height=38, font=ctk.CTkFont(family=MONO[0], size=13, weight="bold"),
                                             command=lambda v: self._update_method_color(),
                                             dynamic_resizing=False)
        self.method_menu.pack(side="left", pady=10)
        self.method_var.trace_add("write", lambda *a: self._update_method_color())
        self.url_entry = ctk.CTkEntry(urlbar, height=38, font=ctk.CTkFont(family=MONO[0], size=13),
                                      placeholder_text="https://api.example.com/v1/resource  หรือ  {{base_url}}/path")
        self.url_entry.insert(0, "https://httpbin.org/get")
        self.url_entry.pack(side="left", fill="x", expand=True, padx=8, pady=10)
        self.url_entry.bind("<Return>", lambda e: self.send_request())
        self.send_btn = ctk.CTkButton(urlbar, text="Send", width=96, height=38,
                                      font=ui_font(14, "bold"), command=self.send_request)
        self.send_btn.pack(side="left", pady=10)
        # ปุ่มฝั่ง "ตัวรับ" — เปลี่ยนหน้าที่ตามโปรโตคอล (WS: ส่งข้อความ / AMQP: Consume / MQTT: Subscribe)
        self.aux_btn = self._ghost_btn(urlbar, "", self._on_aux_action, width=120, height=38)
        self._ghost_btn(urlbar, "บันทึก", self._save_to_collection, width=70, height=38).pack(
            side="left", padx=(8, 0), pady=10)
        self.curl_menu = ctk.CTkOptionMenu(urlbar, values=["Copy as cURL", "Import cURL…"], width=92, height=38,
                                           command=self._on_curl_menu, dynamic_resizing=False,
                                           fg_color=C("surface"), button_color=C("surface"),
                                           button_hover_color=C("hover"))
        self.curl_menu.set("cURL")
        self.curl_menu.pack(side="left", padx=(8, 10), pady=10)

        self._build_protocol_bars(right)

        vpaned = tk.PanedWindow(right, orient="vertical", sashwidth=10, bd=0, sashrelief="flat",
                                showhandle=False, opaqueresize=True)
        vpaned.pack(fill="both", expand=True)
        self._v_paned = vpaned

        tab_opts = dict(fg_color=C("surface"), border_width=1, border_color=C("border"), anchor="w",
                        segmented_button_fg_color=C("surface_alt"),
                        segmented_button_selected_color=C("accent"),
                        segmented_button_selected_hover_color=C("accent_hover"),
                        segmented_button_unselected_color=C("surface_alt"),
                        segmented_button_unselected_hover_color=C("hover"),
                        text_color=C("fg"), segmented_button_font=ui_font(13, "bold"))

        # --- request tabs ---
        # ลูกของ tk.PanedWindow ต้องระบุ bg_color เอง (CTk อ่านสีพื้นของ widget tk คลาสสิกไม่ได้ -> มุมดำ)
        req_frame = ctk.CTkFrame(vpaned, fg_color=C("bg"), bg_color=C("bg"), corner_radius=0)
        vpaned.add(req_frame, stretch="always", height=300, minsize=180)
        self.req_tabs = ctk.CTkTabview(req_frame, **tab_opts)
        self.req_tabs.pack(fill="both", expand=True)
        for name in ["Params", "Authorization", "Headers", "Body", "Scripts", "Settings"]:
            self.req_tabs.add(name)

        self.params_table = KeyValueTable(self.req_tabs.tab("Params"))
        self.params_table.pack(fill="both", expand=True)

        self._build_auth_tab(self.req_tabs.tab("Authorization"))

        self.headers_table = KeyValueTable(self.req_tabs.tab("Headers"))
        self.headers_table.pack(fill="both", expand=True)

        self._build_body_tab(self.req_tabs.tab("Body"))
        self._build_scripts_tab(self.req_tabs.tab("Scripts"))
        self._build_settings_tab(self.req_tabs.tab("Settings"))

        # --- response ---
        resp_frame = ctk.CTkFrame(vpaned, fg_color=C("surface"), bg_color=C("bg"),
                                  border_width=1, border_color=C("border"))
        vpaned.add(resp_frame, stretch="always", minsize=200)

        status_bar = ctk.CTkFrame(resp_frame, fg_color="transparent")
        status_bar.pack(fill="x", pady=(10, 0), padx=12)
        ctk.CTkLabel(status_bar, text="RESPONSE", font=ui_font(12, "bold"),
                     text_color=C("muted")).pack(side="left", padx=(0, 10))
        # ป้ายสถานะแบบ pill — สีตามกลุ่ม status code (2xx เขียว / 3xx ฟ้า / 4xx ส้ม / 5xx แดง)
        self.status_label = ctk.CTkLabel(status_bar, text="", corner_radius=6, height=26,
                                         font=ui_font(13, "bold"))
        self.status_label.pack(side="left")
        self.time_label = ctk.CTkLabel(status_bar, text="", text_color=C("muted"))
        self.time_label.pack(side="left", padx=(14, 0))
        self.size_label = ctk.CTkLabel(status_bar, text="", text_color=C("muted"))
        self.size_label.pack(side="left", padx=(14, 0))
        self._ghost_btn(status_bar, "Save Body…", self._save_response_body, width=96, height=28).pack(side="right")
        self._set_status("พร้อมส่ง request", "idle")

        self.resp_tabs = ctk.CTkTabview(resp_frame, **dict(tab_opts, border_width=0))
        self.resp_tabs.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        for name in ["Body", "Headers", "Cookies", "Test Results"]:
            self.resp_tabs.add(name)

        body_tab = self.resp_tabs.tab("Body")
        body_toolbar = ctk.CTkFrame(body_tab, fg_color="transparent")
        body_toolbar.pack(fill="x")
        self.resp_view_mode = tk.StringVar(value="Pretty")
        self.resp_view_seg = ctk.CTkSegmentedButton(
            body_toolbar, values=["Pretty", "แยกฟิลด์ (Fields)", "Raw"], height=28,
            command=self._on_resp_view_seg)
        self.resp_view_seg.set("Pretty")
        self.resp_view_seg.pack(side="left")
        self.resp_fmt_label = ctk.CTkLabel(body_toolbar, text="", text_color=C("muted"),
                                           font=ui_font(12, "bold"))
        self.resp_fmt_label.pack(side="left", padx=10)

        self.resp_body = CodeText(body_tab, wrap="none", palette=THEMES[self.theme_name])
        self.resp_body.pack(fill="both", expand=True, pady=(6, 0))
        self._code_widgets.append(self.resp_body)
        self._last_resp_text = ""
        self._last_resp_ctype = ""

        self.resp_headers = ctk.CTkTextbox(self.resp_tabs.tab("Headers"), font=MONO, wrap="word",
                                           border_width=1)
        self.resp_headers.pack(fill="both", expand=True)
        self.resp_cookies = ctk.CTkTextbox(self.resp_tabs.tab("Cookies"), font=MONO, wrap="word",
                                           border_width=1)
        self.resp_cookies.pack(fill="both", expand=True)
        self.resp_tests = ctk.CTkTextbox(self.resp_tabs.tab("Test Results"), font=MONO, wrap="word",
                                         border_width=1)
        self.resp_tests.pack(fill="both", expand=True)
        self._update_method_color()

    def _build_settings_tab(self, parent):
        """ค่าตั้งของการส่ง request (เดิมอยู่บนแถบบน)"""
        box = ctk.CTkFrame(parent, fg_color="transparent")
        box.pack(fill="x", padx=10, pady=10)
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", pady=6)
        ctk.CTkLabel(row, text="Timeout (วินาที)", width=150, anchor="w").pack(side="left")
        ctk.CTkEntry(row, textvariable=self.timeout_var, width=90).pack(side="left")
        ctk.CTkSwitch(box, text="Verify SSL — ตรวจสอบใบรับรอง (ปิดได้สำหรับ self-signed)",
                      variable=self.verify_ssl).pack(anchor="w", pady=6)
        ctk.CTkSwitch(box, text="Follow Redirect — ตาม redirect อัตโนมัติ",
                      variable=self.follow_redirects).pack(anchor="w", pady=6)
        ctk.CTkLabel(box, text=f"ค่าเริ่มต้นแก้ได้ที่ {CONFIG_FILE}", text_color=C("muted"),
                     font=ui_font(12)).pack(anchor="w", pady=(10, 0))

    def _on_resp_view_seg(self, value):
        mode = {"แยกฟิลด์ (Fields)": "Fields"}.get(value, value)
        self.resp_view_mode.set(mode)
        self._render_resp_body()

    def _on_curl_menu(self, choice):
        self.curl_menu.set("cURL")
        if choice.startswith("Copy"):
            self._copy_as_curl()
        else:
            self._import_curl()

    def _update_method_color(self):
        """ระบายสีชื่อ method ตามมาตรฐานที่คุ้นตา (GET เขียว, POST ส้ม, DELETE แดง ...)"""
        menu = getattr(self, "method_menu", None)
        if menu is None:
            return
        try:
            menu.configure(text_color=method_color(self.method_var.get()))
        except tk.TclError:
            pass

    _STATUS_TONES = ("ok", "warn", "err", "info", "idle")

    def _set_status(self, text, tone="idle"):
        """ตั้งข้อความสถานะเป็น pill สี — tone: ok / warn / err / info / idle / busy"""
        tone = "warn" if tone == "busy" else tone
        if tone not in self._STATUS_TONES:
            tone = "idle"
        if tone == "idle":
            self.status_label.configure(text=text, fg_color="transparent", text_color=C("muted"))
        else:
            self.status_label.configure(text=f"  {text}  ", fg_color=C(tone), text_color=("#ffffff", "#0d1117"))

    @staticmethod
    def _status_tone(code):
        if code < 300:
            return "ok"
        if code < 400:
            return "info"
        if code < 500:
            return "warn"
        return "err"

    def _build_auth_tab(self, parent):
        top = ctk.CTkFrame(parent, fg_color="transparent")
        top.pack(fill="x", pady=(10, 4), padx=10)
        ctk.CTkLabel(top, text="Type", width=110, anchor="w", text_color=C("muted")).pack(side="left")
        self.auth_type = tk.StringVar(value="No Auth")
        ctk.CTkOptionMenu(top, variable=self.auth_type, width=200,
                          values=["No Auth", "Bearer Token", "Basic Auth", "API Key"],
                          command=lambda v: self._render_auth_fields()).pack(side="left")
        self.auth_fields = ctk.CTkFrame(parent, fg_color="transparent")
        self.auth_fields.pack(fill="x", padx=10, pady=6)
        self.auth_vars = {}
        self._render_auth_fields()

    def _render_auth_fields(self):
        for w in self.auth_fields.winfo_children():
            w.destroy()
        self.auth_vars = {}
        t = self.auth_type.get()

        def field(label, key, show=None):
            row = ctk.CTkFrame(self.auth_fields, fg_color="transparent")
            row.pack(fill="x", pady=4)
            ctk.CTkLabel(row, text=label, width=110, anchor="w", text_color=C("muted")).pack(side="left")
            var = tk.StringVar()
            ctk.CTkEntry(row, textvariable=var, show=show, height=32).pack(side="left", fill="x", expand=True)
            self.auth_vars[key] = var

        if t == "No Auth":
            ctk.CTkLabel(self.auth_fields, text="request นี้ไม่ใช้ Authorization",
                         text_color=C("muted")).pack(anchor="w", pady=4)
        elif t == "Bearer Token":
            field("Token", "token")
        elif t == "Basic Auth":
            field("Username", "username")
            field("Password", "password", show="•")
        elif t == "API Key":
            field("Key", "key")
            field("Value", "value")
            row = ctk.CTkFrame(self.auth_fields, fg_color="transparent")
            row.pack(fill="x", pady=4)
            ctk.CTkLabel(row, text="Add to", width=110, anchor="w", text_color=C("muted")).pack(side="left")
            self.auth_vars["add_to"] = tk.StringVar(value="Header")
            ctk.CTkOptionMenu(row, variable=self.auth_vars["add_to"], width=160,
                              values=["Header", "Query Params"]).pack(side="left")

    BODY_TYPES = ["none", "raw (JSON)", "raw (XML)", "raw (Text)", "SOAP", "GraphQL",
                  "form-data", "x-www-form-urlencoded"]

    def _build_body_tab(self, parent):
        top = ctk.CTkFrame(parent, fg_color="transparent")
        top.pack(fill="x", pady=(6, 2), padx=6)
        self.body_type = tk.StringVar(value="none")
        ctk.CTkLabel(top, text="Body type", text_color=C("muted")).pack(side="left", padx=(0, 8))
        ctk.CTkOptionMenu(top, variable=self.body_type, values=self.BODY_TYPES, width=210,
                          command=lambda v: self._render_body(), dynamic_resizing=False).pack(side="left")
        self._ghost_btn(top, "Beautify", self._beautify_body, width=84, height=30).pack(side="right", padx=(6, 0))
        self._ghost_btn(top, "Minify", self._minify_body, width=72, height=30).pack(side="right")

        # แถบตั้งค่า SOAP (แสดงเฉพาะเมื่อเลือก body แบบ SOAP)
        self.soap_bar = ctk.CTkFrame(parent, fg_color="transparent")
        ctk.CTkLabel(self.soap_bar, text="Version", text_color=C("muted")).pack(side="left", padx=(6, 6))
        self.soap_version = tk.StringVar(value="SOAP 1.1")
        ctk.CTkOptionMenu(self.soap_bar, variable=self.soap_version, width=110,
                          values=["SOAP 1.1", "SOAP 1.2"]).pack(side="left", padx=2)
        ctk.CTkLabel(self.soap_bar, text="SOAPAction", text_color=C("muted")).pack(side="left", padx=(14, 6))
        self.soap_action = tk.StringVar()
        ctk.CTkEntry(self.soap_bar, textvariable=self.soap_action,
                     placeholder_text="http://example.com/MethodName").pack(side="left", fill="x", expand=True, padx=2)
        self._ghost_btn(self.soap_bar, "ใส่ Template", self._insert_soap_template, width=100,
                        height=30).pack(side="left", padx=(8, 6))

        self.body_container = ctk.CTkFrame(parent, fg_color="transparent")
        self.body_container.pack(fill="both", expand=True, padx=6, pady=6)
        self.body_raw = CodeText(self.body_container, wrap="none", height=10, palette=THEMES[self.theme_name])
        self._code_widgets.append(self.body_raw)
        self.body_form = KeyValueTable(self.body_container)
        # ส่วนของ GraphQL: ป้าย Query/Variables + ช่อง variables (JSON)
        self.gql_query_label = ctk.CTkLabel(self.body_container, text="QUERY", anchor="w",
                                            font=ui_font(12, "bold"), text_color=C("muted"))
        self.gql_vars_label = ctk.CTkLabel(self.body_container, text="VARIABLES (JSON)", anchor="w",
                                           font=ui_font(12, "bold"), text_color=C("muted"))
        self.gql_vars = CodeText(self.body_container, wrap="none", height=5, palette=THEMES[self.theme_name])
        self._code_widgets.append(self.gql_vars)
        self.body_none_label = ctk.CTkLabel(self.body_container, text="request นี้ไม่มี body",
                                            text_color=C("muted"))
        self._render_body()

    def _render_body(self):
        for w in self.body_container.winfo_children():
            w.pack_forget()
        self.soap_bar.pack_forget()
        t = self.body_type.get()
        logger.debug("สลับ body type เป็น: {}", t)
        if t == "SOAP":
            self.soap_bar.pack(fill="x", padx=4, pady=(4, 0), before=self.body_container)
            self.body_raw.pack(fill="both", expand=True)
            # SOAP ต้องส่งแบบ POST เสมอ — สลับให้อัตโนมัติ
            if self.method_var.get() != "POST":
                self.method_var.set("POST")
                logger.info("เลือก SOAP: เปลี่ยน method เป็น POST อัตโนมัติ")
        elif t == "GraphQL":
            self.gql_query_label.pack(fill="x")
            self.body_raw.pack(fill="both", expand=True)
            self.gql_vars_label.pack(fill="x", pady=(4, 0))
            self.gql_vars.pack(fill="x")
            if self.method_var.get() != "POST":
                self.method_var.set("POST")
                logger.info("เลือก GraphQL: เปลี่ยน method เป็น POST อัตโนมัติ")
        elif t.startswith("raw"):
            self.body_raw.pack(fill="both", expand=True)
        elif t in ("form-data", "x-www-form-urlencoded"):
            self.body_form.pack(fill="both", expand=True)
        else:
            self.body_none_label.pack(anchor="w", padx=4, pady=8)

    def _insert_soap_template(self):
        """แทรกโครง SOAP envelope ตามเวอร์ชันที่เลือก"""
        current = self.body_raw.get("1.0", "end").strip()
        if current and not messagebox.askyesno("Template", "มีข้อมูลใน body อยู่แล้ว แทนที่ด้วย template?"):
            return
        version = self.soap_version.get()
        self.body_raw.delete("1.0", "end")
        self.body_raw.insert("1.0", SOAP_TEMPLATES[version])
        self.body_raw.highlight("xml")
        logger.info("แทรก SOAP template ({})", version)

    def _body_kind(self):
        t = self.body_type.get()
        if "JSON" in t:
            return "json"
        if "XML" in t or t == "SOAP":
            return "xml"
        return "auto"

    def _beautify_body(self):
        bt = self.body_type.get()
        if not (bt.startswith("raw") or bt == "SOAP"):
            messagebox.showinfo("Beautify", "ใช้ได้เฉพาะ body แบบ raw (JSON/XML) หรือ SOAP เท่านั้น")
            return
        text = self.body_raw.get("1.0", "end").rstrip("\n")
        try:
            formatted, kind = beautify_text(text, self._body_kind())
        except Exception as e:
            messagebox.showerror("Beautify", f"จัดรูปแบบไม่สำเร็จ: {e}")
            return
        self.body_raw.delete("1.0", "end")
        self.body_raw.insert("1.0", formatted)
        self.body_raw.highlight(kind)
        logger.info("จัดรูปแบบ request body ({}) สำเร็จ", kind)

    def _minify_body(self):
        bt = self.body_type.get()
        if not (bt.startswith("raw") or bt == "SOAP"):
            return
        text = self.body_raw.get("1.0", "end").rstrip("\n")
        if not text.strip():
            return
        kind = self._body_kind()
        if kind == "auto":
            kind = detect_format(text)
        try:
            result = minify_json(text) if kind == "json" else minify_xml(text) if kind == "xml" else text
        except Exception as e:
            logger.warning("ย่อ (minify) request body ไม่สำเร็จ ({}): {}", kind, e)
            messagebox.showerror("Minify", f"ย่อไม่สำเร็จ: {e}")
            return
        self.body_raw.delete("1.0", "end")
        self.body_raw.insert("1.0", result)
        self.body_raw.highlight(kind)
        logger.info("ย่อ (minify) request body ({}) สำเร็จ", kind)

    def _build_scripts_tab(self, parent):
        ctk.CTkLabel(parent, text="เขียน Python ได้ — object: pm (pm.environment.get/set, pm.response, pm.test)",
                     text_color=C("muted")).pack(anchor="w", padx=8, pady=(6, 2))
        ctk.CTkLabel(parent, text="PRE-REQUEST SCRIPT (รันก่อนส่ง)", anchor="w", font=ui_font(12, "bold"),
                     text_color=C("muted")).pack(fill="x", padx=8)
        self.pre_script = ctk.CTkTextbox(parent, font=MONO, height=110, wrap="none", border_width=1)
        self.pre_script.pack(fill="both", expand=True, padx=6, pady=(2, 8))
        ctk.CTkLabel(parent, text="TESTS (รันหลังได้ response)", anchor="w", font=ui_font(12, "bold"),
                     text_color=C("muted")).pack(fill="x", padx=8)
        self.test_script = ctk.CTkTextbox(parent, font=MONO, height=110, wrap="none", border_width=1)
        self.test_script.pack(fill="both", expand=True, padx=6, pady=(2, 6))
        self.test_script.insert("1.0",
                                '# ตัวอย่าง:\n'
                                'pm.test("status 200", pm.response.code == 200)\n'
                                '# pm.test("มี field id", "id" in pm.response.json())\n')

    # ---------------- โปรโตคอล (WebSocket / gRPC / RabbitMQ / MQTT) ----------------
    def _build_protocol_bars(self, parent):
        """แถบตั้งค่าเฉพาะโปรโตคอล — แสดงใต้แถบ URL เมื่อเลือกโปรโตคอลนั้น"""
        # --- gRPC ---
        self.grpc_bar = ctk.CTkFrame(parent, fg_color=C("surface"), border_width=1, border_color=C("border"))
        ctk.CTkLabel(self.grpc_bar, text="Service:").pack(side="left", padx=(4, 2))
        self.grpc_service = ctk.CTkComboBox(self.grpc_bar, width=280, values=[""],
                                            command=self._on_grpc_service_change)
        self.grpc_service.set("")
        self.grpc_service.pack(side="left", padx=2)
        ctk.CTkLabel(self.grpc_bar, text="Method:").pack(side="left", padx=(8, 2))
        self.grpc_method = ctk.CTkComboBox(self.grpc_bar, width=200, values=[""])
        self.grpc_method.set("")
        self.grpc_method.pack(side="left", padx=2)
        self.grpc_tls = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(self.grpc_bar, text="TLS", variable=self.grpc_tls, width=50).pack(side="left", padx=8)
        self._ghost_btn(self.grpc_bar, "โหลด Services", self._grpc_load_services,
                        width=120).pack(side="left", padx=4)
        self._grpc_services = {}

        # --- RabbitMQ ---
        self.amqp_bar = ctk.CTkFrame(parent, fg_color=C("surface"), border_width=1, border_color=C("border"))
        ctk.CTkLabel(self.amqp_bar, text="Exchange:").pack(side="left", padx=(4, 2))
        self.amqp_exchange = tk.StringVar()
        ctk.CTkEntry(self.amqp_bar, textvariable=self.amqp_exchange, width=160,
                     placeholder_text="(ว่าง = default)").pack(side="left", padx=2)
        ctk.CTkLabel(self.amqp_bar, text="Routing Key / Queue:").pack(side="left", padx=(8, 2))
        self.amqp_routing = tk.StringVar()
        ctk.CTkEntry(self.amqp_bar, textvariable=self.amqp_routing, width=200,
                     placeholder_text="ชื่อ queue หรือ routing key").pack(side="left", padx=2)
        ctk.CTkLabel(self.amqp_bar, text="(URL: amqp://user:pass@host:5672/vhost)",
                     text_color=C("muted")).pack(side="left", padx=8)

        # --- MQTT ---
        self.mqtt_bar = ctk.CTkFrame(parent, fg_color=C("surface"), border_width=1, border_color=C("border"))
        ctk.CTkLabel(self.mqtt_bar, text="Topic:").pack(side="left", padx=(4, 2))
        self.mqtt_topic = tk.StringVar()
        ctk.CTkEntry(self.mqtt_bar, textvariable=self.mqtt_topic, width=260,
                     placeholder_text="เช่น sensors/temp").pack(side="left", padx=2)
        ctk.CTkLabel(self.mqtt_bar, text="QoS:").pack(side="left", padx=(8, 2))
        self.mqtt_qos = tk.StringVar(value="0")
        ctk.CTkOptionMenu(self.mqtt_bar, variable=self.mqtt_qos, values=["0", "1", "2"],
                          width=60).pack(side="left", padx=2)
        ctk.CTkLabel(self.mqtt_bar, text="(URL: mqtt://user:pass@host:1883)",
                     text_color=C("muted")).pack(side="left", padx=8)

        for bar in (self.grpc_bar, self.amqp_bar, self.mqtt_bar):
            kids = bar.winfo_children()
            for w in kids:
                w.pack_configure(pady=10)
            if kids:
                kids[0].pack_configure(padx=(14, 6))

        # ตัวเชื่อมต่อที่ค้างอยู่ของแต่ละโปรโตคอล
        self._ws_app = None
        self._amqp_consumer = None      # (connection, channel) ระหว่าง consume
        self._mqtt_client = None        # client ระหว่าง subscribe

    def _on_protocol_change(self, choice=None):
        proto = self.protocol_var.get()
        logger.info("สลับโปรโตคอลเป็น: {}", proto)
        self._disconnect_all(silent=True)
        for bar in (self.grpc_bar, self.amqp_bar, self.mqtt_bar):
            bar.pack_forget()
        self.aux_btn.pack_forget()

        if proto == "HTTP":
            self.method_menu.configure(state="normal")
            self.send_btn.configure(text="Send")
        elif proto == "WebSocket":
            self.method_menu.configure(state="disabled")
            self.send_btn.configure(text="Connect")
            self.aux_btn.configure(text="ส่งข้อความ")
            self.aux_btn.pack(side="left", padx=(8, 0), pady=10, after=self.send_btn)
        elif proto == "gRPC":
            self.method_menu.configure(state="disabled")
            self.send_btn.configure(text="Invoke")
            self.grpc_bar.pack(fill="x", after=self._urlbar, pady=(0, 8))
        elif proto == "RabbitMQ":
            self.method_menu.configure(state="disabled")
            self.send_btn.configure(text="Publish")
            self.aux_btn.configure(text="เริ่มรับ (Consume)")
            self.aux_btn.pack(side="left", padx=(8, 0), pady=10, after=self.send_btn)
            self.amqp_bar.pack(fill="x", after=self._urlbar, pady=(0, 8))
        elif proto == "MQTT":
            self.method_menu.configure(state="disabled")
            self.send_btn.configure(text="Publish")
            self.aux_btn.configure(text="Subscribe")
            self.aux_btn.pack(side="left", padx=(8, 0), pady=10, after=self.send_btn)
            self.mqtt_bar.pack(fill="x", after=self._urlbar, pady=(0, 8))

    def _send_label(self):
        """ข้อความปุ่มหลักตามโปรโตคอลปัจจุบัน (ใช้คืนค่าปุ่มหลัง worker ทำงานเสร็จ)"""
        proto = self.protocol_var.get()
        if proto == "WebSocket":
            return "Disconnect" if self._ws_app is not None else "Connect"
        return {"gRPC": "Invoke", "RabbitMQ": "Publish", "MQTT": "Publish"}.get(proto, "Send")

    def _reset_send_btn(self):
        self._busy = False
        self.send_btn.configure(state="normal", text=self._send_label())

    def _on_aux_action(self):
        """ปุ่มฝั่ง 'ตัวรับ/ส่งเพิ่มเติม' ตามโปรโตคอล"""
        proto = self.protocol_var.get()
        if proto == "WebSocket":
            self._ws_send_message()
        elif proto == "RabbitMQ":
            self._amqp_toggle_consume()
        elif proto == "MQTT":
            self._mqtt_toggle_subscribe()

    def _disconnect_all(self, silent=False):
        """ตัดการเชื่อมต่อค้างของทุกโปรโตคอล (เรียกตอนสลับโปรโตคอล/ปิดโปรแกรม)"""
        if self._ws_app is not None:
            try:
                self._ws_app.close()
            except Exception:
                pass
            self._ws_app = None
            if not silent:
                logger.info("WebSocket: ตัดการเชื่อมต่อ")
        if self._amqp_consumer is not None:
            self._amqp_stop_consume(silent=True)
        if self._mqtt_client is not None:
            self._mqtt_stop_subscribe(silent=True)

    # ---- live log (ใช้ร่วมกัน WS / AMQP / MQTT / gRPC streaming) ----
    def _live_clear(self):
        self._last_resp_text = ""
        self.resp_body.delete("1.0", "end")
        self.resp_fmt_label.configure(text="[LIVE]")

    def _live_log(self, direction, text):
        """เพิ่มบรรทัดใน log สด — ↓ รับเข้า, ↑ ส่งออก, • ระบบ"""
        mark = {"in": "↓", "out": "↑", "system": "•"}.get(direction, "•")
        line = f"{mark} {time.strftime('%H:%M:%S')}  {text}\n"
        self.resp_body.insert("end", line)
        self.resp_body.text.see("end")
        self._last_resp_text += line

    # ---------------- ธีม ----------------
    def _on_theme_change(self, choice=None):
        self.theme_name = "dark" if "Dark" in self.theme_menu.get() else "light"
        self.settings["theme"] = self.theme_name
        save_json(SETTINGS_FILE, self.settings)
        self.apply_theme(self.theme_name)
        logger.info("เปลี่ยนธีมเป็น: {}", self.theme_name)

    def apply_theme(self, name):
        logger.debug("ปรับสี widget ทั้งหมดตามธีม: {}", name)
        palette = THEMES.get(name, THEMES["dark"])
        ctk.set_appearance_mode(name)

        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        # Treeview แบบเรียบ: ไม่มีกรอบ, แถวสูง, สีเลือกอ่อนตามธีม
        style.layout("PyMan.Treeview", [("PyMan.Treeview.treearea", {"sticky": "nswe"})])
        style.configure("PyMan.Treeview", background=palette["tree_bg"], foreground=palette["tree_fg"],
                        fieldbackground=palette["tree_bg"], borderwidth=0, relief="flat",
                        rowheight=30, font=(UI_FONT_FAMILY, 13 if self._ws() == "aqua" else 10),
                        indent=14)
        style.map("PyMan.Treeview",
                  background=[("selected", palette["tree_sel"])],
                  foreground=[("selected", palette["tree_sel_fg"])])
        style.configure("PyMan.Treeview.Item", indicatorsize=10, padding=(2, 0))
        tree = getattr(self, "tree", None)
        if tree is not None:
            for m, color in palette["methods"].items():
                tree.tag_configure(f"m_{m}", foreground=color)
            tree.tag_configure("group", font=(UI_FONT_FAMILY, 13 if self._ws() == "aqua" else 10, "bold"))

        vp = getattr(self, "_v_paned", None)
        if vp is not None:
            try:
                vp.config(bg=palette["panel"])
            except tk.TclError:
                pass

        for cw in self._code_widgets:
            cw.apply_theme(palette)

    def _ws(self):
        try:
            return self.tk.call("tk", "windowingsystem")
        except tk.TclError:
            return "x11"

    # ---------------- คีย์ลัด copy/paste (ไม่ขึ้นกับภาษา) ----------------
    def _setup_clipboard_shortcuts(self):
        try:
            ws = self.tk.call("tk", "windowingsystem")
        except tk.TclError:
            ws = "x11"
        keymaps = {
            "aqua":  {8: "copy", 9: "paste", 7: "cut", 0: "select_all"},
            "win32": {67: "copy", 86: "paste", 88: "cut", 65: "select_all"},
            "x11":   {54: "copy", 55: "paste", 53: "cut", 38: "select_all"},
        }
        self._clip_actions = keymaps.get(ws, keymaps["x11"])
        # ปุ่มที่ Tk ผูกกับ <<Copy>>/<<Paste>>/... ไว้แล้วในคลาส Text/Entry (เช่น Cmd+V บน macOS,
        # Ctrl+V บน Windows/Linux ตอนเป็นแป้นอังกฤษ) — ถ้าเราสั่งซ้ำ จะ paste สองครั้ง
        self._native_clip_seqs = set()
        for virt in ("<<Copy>>", "<<Paste>>", "<<Cut>>", "<<SelectAll>>"):
            try:
                self._native_clip_seqs.update(self.event_info(virt))
            except tk.TclError:
                pass
        for seq in ("<Control-KeyPress>", "<Command-KeyPress>"):
            self.bind_all(seq, self._on_clip_shortcut)
        logger.info("ตั้งคีย์ลัด clipboard สำหรับระบบ '{}' (จับด้วย keycode)", ws)

    def _resolve_clip_action(self, event):
        """หา action จากหลายสัญญาณ ให้ทำงานได้ทุก layout ภาษา:
        - keysym ตรงตัว c/v/x/a (แป้นอังกฤษ)
        - physical keycode: บน macOS ค่า keycode = (physical << 16) | char
          จึงต้องเทียบทั้ง keycode ตรงๆ (Windows/Linux) และ keycode>>16 (macOS)"""
        ks = (event.keysym or "").lower()
        latin = {"c": "copy", "v": "paste", "x": "cut", "a": "select_all"}
        if ks in latin:
            return latin[ks]
        kc = event.keycode
        for cand in (kc, kc >> 16):
            if cand in self._clip_actions:
                return self._clip_actions[cand]
        return None

    def _is_native_clip_key(self, event):
        """True ถ้า Tk จัดการปุ่มนี้เองอยู่แล้วผ่าน virtual event (ไม่ต้องทำซ้ำ)"""
        ks = event.keysym or ""
        mods = []
        if event.state & 0x0004:
            mods.append("Control")
        if self._ws() == "aqua" and event.state & 0x0008:   # Command = Mod1 บน macOS
            mods.append("Mod1")
        if not mods or len(ks) != 1:
            return False
        for mod in mods:
            if f"<{mod}-Key-{ks}>" in self._native_clip_seqs:
                return True
        return False

    def _on_clip_shortcut(self, event):
        action = self._resolve_clip_action(event)
        if not action:
            return
        if self._is_native_clip_key(event):
            return  # ปล่อยให้ binding ปกติของ Tk ทำงาน (กัน copy/paste ซ้ำสองรอบ)
        logger.debug("คีย์ลัด clipboard: {} (keysym={} keycode={})", action, event.keysym, event.keycode)
        w = event.widget
        try:
            if action == "copy":
                w.event_generate("<<Copy>>")
            elif action == "paste":
                w.event_generate("<<Paste>>")
            elif action == "cut":
                w.event_generate("<<Cut>>")
            elif action == "select_all":
                self._select_all_widget(w)
        except tk.TclError:
            return
        return "break"

    def _select_all_widget(self, w):
        try:
            if isinstance(w, tk.Text):
                w.tag_add("sel", "1.0", "end-1c")
                w.mark_set("insert", "1.0")
            else:
                w.select_range(0, "end")
                w.icursor("end")
        except (tk.TclError, AttributeError):
            pass

    # ---------------- environment ----------------
    def _refresh_env_combo(self):
        names = ["No Environment"] + list(self.environments.get("envs", {}).keys())
        self.env_menu.configure(values=names)
        active = self.environments.get("active", "No Environment")
        if active not in names:
            active = "No Environment"
        self.env_var.set(active)

    def _on_env_change(self, choice=None):
        self.environments["active"] = self.env_var.get()
        save_json(ENV_FILE, self.environments)
        logger.info("เปลี่ยน environment เป็น '{}'", self.env_var.get())

    _VAR_RE = re.compile(r"\{\{([^{}]+?)\}\}")

    def _resolve_vars(self, text):
        """แทน {{name}} ด้วยค่าจาก environment ที่เลือก
        - ใช้ regex รอบเดียวต่อชั้น ผลไม่ขึ้นกับลำดับตัวแปรใน dict
        - ค่าที่อ้างตัวแปรอื่นต่อ ({{a}} -> "{{b}}/x") ถูกแทนซ้ำได้สูงสุด 5 ชั้น (กันวนไม่รู้จบ)
        - ตัวแปรที่ไม่มีใน environment คงไว้ตามเดิม"""
        if not text or "{{" not in text:
            return text
        active = self.environments.get("active", "No Environment")
        env = dict(self.environments.get("envs", {}).get(active, {}) or {})
        if not env:
            return text

        def sub(m):
            name = m.group(1)
            key = name if name in env else name.strip()
            if key in env:
                logger.debug("แทนค่าตัวแปร '{}' จาก environment '{}'", key, active)
                return str(env[key])
            return m.group(0)

        for _ in range(5):
            new = self._VAR_RE.sub(sub, text)
            if new == text:
                break
            text = new
        return text

    def _manage_env(self):
        logger.debug("เปิดหน้าจัดการ environment")
        win = ctk.CTkToplevel(self)
        win.title("จัดการ Environments")
        win.geometry("600x480")
        win.transient(self)
        win.after(200, win.lift)

        left = ctk.CTkFrame(win)
        left.pack(side="left", fill="y", padx=8, pady=8)
        ctk.CTkLabel(left, text="Environments").pack()
        pal = THEMES[self.theme_name]
        env_list = tk.Listbox(left, width=22, highlightthickness=0, activestyle="none",
                              bg=pal["tree_bg"], fg=pal["tree_fg"], borderwidth=0,
                              selectbackground=pal["tree_sel"], selectforeground=pal["tree_sel_fg"],
                              font=(UI_FONT_FAMILY, 13 if self._ws() == "aqua" else 10),
                              exportselection=False)
        env_list.pack(fill="y", expand=True, padx=6, pady=6)

        right = ctk.CTkFrame(win)
        right.pack(side="left", fill="both", expand=True, padx=8, pady=8)
        ctk.CTkLabel(right, text="ตัวแปร (key = value ต่อบรรทัด)").pack(anchor="w")
        var_text = ctk.CTkTextbox(right, font=MONO)
        var_text.pack(fill="both", expand=True)

        state = {"current": None}

        def refresh_list():
            env_list.delete(0, "end")
            for name in self.environments.get("envs", {}):
                env_list.insert("end", name)

        def load_env(event=None):
            sel = env_list.curselection()
            if not sel:
                return
            name = env_list.get(sel[0])
            state["current"] = name
            env = self.environments["envs"].get(name, {})
            var_text.delete("1.0", "end")
            var_text.insert("1.0", "\n".join(f"{k} = {v}" for k, v in env.items()))

        def save_current():
            if not state["current"]:
                return
            env = {}
            for line in var_text.get("1.0", "end").strip().splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip()
            self.environments["envs"][state["current"]] = env
            save_json(ENV_FILE, self.environments)
            self._refresh_env_combo()
            logger.info("บันทึก environment '{}' ({} ตัวแปร)", state["current"], len(env))

        def new_env():
            name = self._ask_string("Environment ใหม่", "ชื่อ:", parent=win)
            if name == "No Environment":
                messagebox.showerror("Environment", "ชื่อนี้สงวนไว้ ใช้ชื่ออื่น", parent=win)
                return
            if name and name in self.environments.setdefault("envs", {}):
                messagebox.showerror("Environment", f"มี environment ชื่อ '{name}' อยู่แล้ว", parent=win)
                return
            if name:
                self.environments.setdefault("envs", {})[name] = {}
                save_json(ENV_FILE, self.environments)
                refresh_list()
                self._refresh_env_combo()
                logger.info("สร้าง environment ใหม่: '{}'", name)

        def del_env():
            if state["current"] and state["current"] in self.environments["envs"]:
                logger.info("ลบ environment '{}'", state["current"])
                del self.environments["envs"][state["current"]]
                if self.environments.get("active") == state["current"]:
                    self.environments["active"] = "No Environment"
                save_json(ENV_FILE, self.environments)
                state["current"] = None
                var_text.delete("1.0", "end")
                refresh_list()
                self._refresh_env_combo()

        env_list.bind("<<ListboxSelect>>", load_env)
        b = ctk.CTkFrame(right, fg_color="transparent")
        b.pack(fill="x", pady=6)
        ctk.CTkButton(b, text="บันทึก", command=save_current).pack(side="left", expand=True, fill="x", padx=2)
        ctk.CTkButton(b, text="ใหม่", command=new_env).pack(side="left", expand=True, fill="x", padx=2)
        ctk.CTkButton(b, text="ลบ", command=del_env).pack(side="left", expand=True, fill="x", padx=2)
        refresh_list()

    # ---------------- ส่ง request ----------------
    def send_request(self):
        """ปุ่มหลัก — dispatch ตามโปรโตคอลที่เลือก"""
        proto = self.protocol_var.get()
        if self._busy:
            logger.debug("กำลังส่งอยู่ ข้ามคำสั่งส่งซ้ำ ({})", proto)
            return
        logger.debug("ผู้ใช้สั่ง action หลักของโปรโตคอล {}", proto)
        if proto == "WebSocket":
            return self._ws_toggle()
        if proto == "gRPC":
            return self._grpc_invoke()
        if proto == "RabbitMQ":
            return self._amqp_publish()
        if proto == "MQTT":
            return self._mqtt_publish()
        self._send_http()

    def _send_http(self):
        """ส่ง HTTP request: อ่านค่าจาก widget ทั้งหมดใน main thread (snapshot)
        แล้วส่งให้ worker thread — Tkinter ไม่ thread-safe จึงห้ามอ่าน widget จาก thread อื่น"""
        try:
            snap = self._collect_request_snapshot()
        except Exception as e:
            logger.exception("รวบรวมข้อมูล request ไม่สำเร็จ: {}", e)
            self._show_error(f"{type(e).__name__}: {e}")
            return
        self._busy = True
        self.send_btn.configure(state="disabled", text="กำลังส่ง…")
        self._set_status("กำลังส่ง request…", "busy")
        threading.Thread(target=self._do_send, args=(snap,), daemon=True).start()

    def _get_timeout(self):
        """อ่านช่อง timeout — ถ้าไม่ใช่ตัวเลขบวก ใช้ค่าจาก config (หรือ 60)"""
        try:
            timeout = float(self.timeout_var.get())
            if timeout <= 0:
                raise ValueError(f"timeout ต้องมากกว่า 0 (ได้ {timeout})")
            return timeout
        except ValueError:
            try:
                timeout = float(config.get("Default_Timeout", 60) or 60)
            except (TypeError, ValueError):
                timeout = 60.0
            logger.warning("ค่า timeout ไม่ถูกต้อง ใช้ค่าเริ่มต้น {} วินาที", timeout)
            return timeout

    def _collect_request_snapshot(self):
        """อ่านค่า widget ทุกช่องใน main thread คืนเป็น dict ธรรมดาสำหรับ worker"""
        timeout = self._get_timeout()
        snap = {
            "method": self.method_var.get(),
            "url": self.url_entry.get().strip(),
            "params": self.params_table.get_pairs(),
            "headers": self.headers_table.get_pairs(),
            "auth_type": self.auth_type.get(),
            "auth": {k: v.get() for k, v in self.auth_vars.items()},
            "body_type": self.body_type.get(),
            "body_raw": self.body_raw.get("1.0", "end").rstrip("\n"),
            "body_form": self.body_form.get_pairs(),
            "soap_version": self.soap_version.get(),
            "soap_action": self.soap_action.get().strip(),
            "gql_vars": self.gql_vars.get("1.0", "end").strip(),
            "pre_code": self.pre_script.get("1.0", "end").strip(),
            "test_code": self.test_script.get("1.0", "end").strip(),
            "timeout": timeout,
            "verify": self.verify_ssl.get(),
            "redirects": self.follow_redirects.get(),
            "history_request": self._current_request(),
        }
        logger.debug("snapshot: {} {} (params={} headers={} body={} timeout={}s verify={} redirect={})",
                     snap["method"], snap["url"], len(snap["params"]), len(snap["headers"]),
                     snap["body_type"], snap["timeout"], snap["verify"], snap["redirects"])
        return snap

    def _run_pre_script(self, pm, code):
        if not code:
            logger.debug("ไม่มี pre-request script ข้าม")
            return
        logger.debug("รัน pre-request script ({} ตัวอักษร)", len(code))
        try:
            exec(code, {"pm": pm, "__builtins__": __builtins__})
            logger.info("pre-request script รันสำเร็จ")
        except Exception as e:
            logger.exception("pre-request script ผิดพลาด: {}", e)
            raise

    def _run_tests(self, pm, code):
        if not code:
            logger.debug("ไม่มี test script ข้าม")
            return []
        logger.debug("รัน test script ({} ตัวอักษร)", len(code))
        try:
            exec(code, {"pm": pm, "__builtins__": __builtins__})
        except Exception as e:
            logger.exception("test script ผิดพลาด: {}", e)
            pm.tests.append(("(script error)", False, str(e)))
        for name, ok, msg in pm.tests:
            logger.debug("pm.test '{}' -> {}{}", name, "PASS" if ok else "FAIL",
                         f" ({msg})" if msg else "")
        return pm.tests

    @staticmethod
    def _has_header(headers, name):
        """เช็คว่ามี header ชื่อนี้แล้วหรือยัง (ไม่สนตัวพิมพ์เล็ก/ใหญ่)"""
        return any(k.lower() == name.lower() for k in headers)

    def _do_send(self, snap):
        req_id = time.strftime("%H%M%S")
        try:
            pm = PM(self, response=None)
            self._run_pre_script(pm, snap["pre_code"])

            method = snap["method"]
            url = self._resolve_vars(snap["url"])
            logger.info("[{}] ส่ง {} {}", req_id, method, url)

            params = [(self._resolve_vars(k), self._resolve_vars(v))
                      for k, v in snap["params"]]
            headers = {self._resolve_vars(k): self._resolve_vars(v)
                       for k, v in snap["headers"]}
            self._apply_auth(headers, params, snap["auth_type"], snap["auth"])
            logger.debug("[{}] headers={} params={}", req_id, list(headers.keys()), len(params))

            data = jsonb = files = None
            bt = snap["body_type"]
            if bt == "raw (JSON)":
                raw = self._resolve_vars(snap["body_raw"].strip())
                if raw:
                    try:
                        jsonb = json.loads(raw)
                    except json.JSONDecodeError:
                        logger.warning("[{}] body ไม่ใช่ JSON ถูกต้อง ส่งเป็น text แทน", req_id)
                        data = raw.encode("utf-8")
                    if not self._has_header(headers, "Content-Type"):
                        headers["Content-Type"] = "application/json"
            elif bt == "raw (XML)":
                raw = self._resolve_vars(snap["body_raw"])
                if raw:
                    data = raw.encode("utf-8")
                    if not self._has_header(headers, "Content-Type"):
                        headers["Content-Type"] = "application/xml"
            elif bt == "SOAP":
                raw = self._resolve_vars(snap["body_raw"])
                if raw:
                    data = raw.encode("utf-8")
                action = self._resolve_vars(snap.get("soap_action", ""))
                for hk, hv in soap_headers(snap.get("soap_version", "SOAP 1.1"), action).items():
                    if not self._has_header(headers, hk):
                        headers[hk] = hv
                logger.debug("[{}] SOAP {} action='{}'", req_id,
                             snap.get("soap_version"), action or "-")
            elif bt == "GraphQL":
                query = self._resolve_vars(snap["body_raw"])
                payload = {"query": query}
                vars_text = self._resolve_vars(snap.get("gql_vars", ""))
                if vars_text:
                    try:
                        payload["variables"] = json.loads(vars_text)
                    except json.JSONDecodeError as ve:
                        raise ValueError(f"GraphQL variables ไม่ใช่ JSON ที่ถูกต้อง: {ve}")
                jsonb = payload
                if not self._has_header(headers, "Content-Type"):
                    headers["Content-Type"] = "application/json"
                logger.debug("[{}] GraphQL query {} ตัวอักษร, variables={}",
                             req_id, len(query), "มี" if vars_text else "ไม่มี")
            elif bt == "raw (Text)":
                data = self._resolve_vars(snap["body_raw"]).encode("utf-8")
            elif bt == "x-www-form-urlencoded":
                data = [(self._resolve_vars(k), self._resolve_vars(v)) for k, v in snap["body_form"]]
            elif bt == "form-data":
                # multipart/form-data จริง (เดิมส่ง dict เข้า data= ซึ่ง requests ส่งเป็น urlencoded)
                files = [(self._resolve_vars(k), (None, self._resolve_vars(v)))
                         for k, v in snap["body_form"]]
            logger.debug("[{}] body type={} ({} bytes)", req_id, bt,
                         len(data) if isinstance(data, bytes) else "-")

            start = time.time()
            resp = requests.request(
                method, url,
                params=params or None,
                headers=headers or None,
                json=jsonb,
                data=data,
                files=files or None,
                timeout=snap["timeout"],
                allow_redirects=snap["redirects"],
                verify=snap["verify"],
            )
            elapsed = (time.time() - start) * 1000
            logger.info("[{}] ได้ response {} {} ใน {:.0f} ms ({} bytes, {})",
                        req_id, resp.status_code, resp.reason, elapsed, len(resp.content),
                        resp.headers.get("Content-Type", "?"))
            if resp.history:
                logger.debug("[{}] ผ่าน redirect {} ครั้ง: {}", req_id, len(resp.history),
                             [r.status_code for r in resp.history])

            pm.response = PMResponse(resp, elapsed)
            tests = self._run_tests(pm, snap["test_code"])
            if tests:
                passed = sum(1 for _, ok, _ in tests if ok)
                logger.info("[{}] tests ผ่าน {}/{}", req_id, passed, len(tests))

            self.after(0, lambda: self._show_response(resp, elapsed, tests))
            self.after(0, lambda: self._add_history(snap["method"], snap["url"],
                                                    snap["history_request"]))

        except requests.exceptions.Timeout as e:
            logger.error("[{}] request timeout ({} วินาที): {}", req_id, snap["timeout"], e)
            self.after(0, lambda e=e: self._show_error(f"Timeout ({snap['timeout']}s): {e}"))
        except requests.exceptions.SSLError as e:
            logger.error("[{}] SSL ผิดพลาด (ลองปิด Verify SSL ถ้าเป็น self-signed): {}", req_id, e)
            self.after(0, lambda e=e: self._show_error(f"SSL Error: {e}"))
        except requests.exceptions.RequestException as e:
            logger.error("[{}] request ล้มเหลว: {}", req_id, e)
            self.after(0, lambda e=e: self._show_error(str(e)))
        except Exception as e:
            logger.exception("[{}] ข้อผิดพลาดไม่คาดคิด: {}", req_id, e)
            self.after(0, lambda e=e: self._show_error(f"{type(e).__name__}: {e}"))
        finally:
            self.after(0, self._reset_send_btn)

    def _apply_auth(self, headers, params, auth_type, auth):
        """ใส่ค่า auth ลง headers/params — รับค่าเป็น dict ธรรมดา (thread-safe)"""
        t = auth_type
        if t == "Bearer Token":
            token = self._resolve_vars(auth.get("token", ""))
            if token:
                headers["Authorization"] = f"Bearer {token}"
        elif t == "Basic Auth":
            u = self._resolve_vars(auth.get("username", ""))
            p = self._resolve_vars(auth.get("password", ""))
            token = base64.b64encode(f"{u}:{p}".encode()).decode()
            headers["Authorization"] = f"Basic {token}"
        elif t == "API Key":
            k = self._resolve_vars(auth.get("key", ""))
            v = self._resolve_vars(auth.get("value", ""))
            if k:
                if auth.get("add_to", "Header") == "Header":
                    headers[k] = v
                else:
                    params.append((k, v))
        if t != "No Auth":
            logger.debug("ใช้ auth ประเภท: {}", t)

    # ---------------- WebSocket (ส่ง + รับสด) ----------------
    def _ws_toggle(self):
        if self._ws_app is not None:
            self._ws_disconnect()
        else:
            self._ws_connect()

    def _ws_connect(self):
        try:
            import websocket
        except ImportError:
            logger.error("ไม่มีไลบรารี websocket-client")
            messagebox.showerror("WebSocket", "ต้องติดตั้งก่อน: pip install websocket-client")
            return
        url = self._resolve_vars(self.url_entry.get().strip())
        if not url.startswith(("ws://", "wss://")):
            messagebox.showerror("WebSocket", "URL ต้องขึ้นต้นด้วย ws:// หรือ wss://")
            logger.warning("WebSocket: URL ไม่ถูกต้อง {}", url)
            return
        headers = [f"{self._resolve_vars(k)}: {self._resolve_vars(v)}"
                   for k, v in self.headers_table.get_pairs()]
        logger.info("WebSocket: เชื่อมต่อ {} (headers {} ตัว)", url, len(headers))
        self._live_clear()
        self._live_log("system", f"กำลังเชื่อมต่อ {url} …")
        self._set_status("WS: กำลังเชื่อมต่อ…", "busy")

        # callback ทุกตัวส่ง ws มาด้วย เพื่อทิ้ง event ของการเชื่อมต่อเก่าที่ถูกตัดไปแล้ว
        # (เช่น สลับโปรโตคอล/กด Connect ใหม่) ไม่ให้ไปทับสถานะของการเชื่อมต่อปัจจุบัน
        app = websocket.WebSocketApp(
            url, header=headers or None,
            on_open=lambda ws: self.after(0, lambda: self._ws_on_open(ws)),
            on_message=lambda ws, m: self.after(0, lambda: self._ws_on_message(ws, m)),
            on_error=lambda ws, e: self.after(0, lambda: self._ws_on_error(ws, e)),
            on_close=lambda ws, c, m: self.after(0, lambda: self._ws_on_close(ws, c, m)),
        )
        self._ws_app = app
        kwargs = {}
        if url.startswith("wss://") and not self.verify_ssl.get():
            import ssl
            kwargs["sslopt"] = {"cert_reqs": ssl.CERT_NONE}
            logger.warning("WebSocket: ปิดการตรวจสอบใบรับรอง SSL")
        threading.Thread(target=lambda: app.run_forever(**kwargs), daemon=True).start()
        self.send_btn.configure(text=self._send_label())

    def _ws_on_open(self, ws):
        if ws is not self._ws_app:
            return
        logger.info("WebSocket: เชื่อมต่อสำเร็จ")
        self._live_log("system", "เชื่อมต่อสำเร็จ — ส่งข้อความจากแท็บ Body ด้วยปุ่ม 'ส่งข้อความ'")
        self._set_status("WS: CONNECTED", "ok")

    def _ws_on_message(self, ws, message):
        if ws is not self._ws_app:
            return
        logger.debug("WebSocket: ได้รับข้อความ ({} ตัวอักษร)", len(str(message)))
        self._live_log("in", str(message))

    def _ws_on_error(self, ws, error):
        if ws is not self._ws_app:
            logger.debug("WebSocket (การเชื่อมต่อเก่า) error: {}", error)
            return
        logger.error("WebSocket ผิดพลาด: {}", error)
        self._live_log("system", f"ผิดพลาด: {error}")
        self._set_status("WS: ERROR", "err")

    def _ws_on_close(self, ws, code, msg):
        logger.info("WebSocket: ปิดการเชื่อมต่อ (code={} msg={})", code, msg)
        if ws is not self._ws_app:
            return  # การเชื่อมต่อเก่าที่ถูกตัดตอนสลับโปรโตคอล — ไม่แตะ UI/สถานะปัจจุบัน
        self._live_log("system", f"ปิดการเชื่อมต่อ (code={code})")
        self._set_status("WS: DISCONNECTED", "idle")
        self._ws_app = None
        self.send_btn.configure(text=self._send_label())

    def _ws_disconnect(self):
        logger.info("WebSocket: ผู้ใช้สั่งตัดการเชื่อมต่อ")
        try:
            self._ws_app.close()
        except Exception as e:
            logger.debug("WebSocket close error (ข้ามได้): {}", e)

    def _ws_send_message(self):
        if self._ws_app is None:
            messagebox.showinfo("WebSocket", "ยังไม่ได้เชื่อมต่อ — กด Connect ก่อน")
            return
        text = self._resolve_vars(self.body_raw.get("1.0", "end").rstrip("\n"))
        if not text:
            messagebox.showinfo("WebSocket", "พิมพ์ข้อความที่จะส่งในแท็บ Body (raw) ก่อน")
            return
        try:
            self._ws_app.send(text)
            logger.info("WebSocket: ส่งข้อความ ({} ตัวอักษร)", len(text))
            self._live_log("out", text)
        except Exception as e:
            logger.exception("WebSocket: ส่งข้อความไม่สำเร็จ: {}", e)
            self._live_log("system", f"ส่งไม่สำเร็จ: {e}")

    # ---------------- gRPC (unary + server-streaming ผ่าน server reflection) ----------------
    def _grpc_import(self):
        try:
            import grpc
            from grpc_reflection.v1alpha import reflection_pb2, reflection_pb2_grpc
            from google.protobuf import descriptor_pool, message_factory, json_format, descriptor_pb2
            return {"grpc": grpc, "reflection_pb2": reflection_pb2,
                    "reflection_pb2_grpc": reflection_pb2_grpc,
                    "descriptor_pool": descriptor_pool, "message_factory": message_factory,
                    "json_format": json_format, "descriptor_pb2": descriptor_pb2}
        except ImportError as e:
            logger.error("ไม่มีไลบรารี gRPC: {}", e)
            messagebox.showerror("gRPC", "ต้องติดตั้งก่อน: pip install grpcio grpcio-reflection")
            return None

    def _grpc_target(self):
        url = self._resolve_vars(self.url_entry.get().strip())
        for prefix in ("grpc://", "http://", "https://"):
            if url.startswith(prefix):
                url = url[len(prefix):]
        return url.rstrip("/")

    def _grpc_channel(self, mods, target, use_tls):
        grpc = mods["grpc"]
        if use_tls:
            return grpc.secure_channel(target, grpc.ssl_channel_credentials())
        return grpc.insecure_channel(target)

    @staticmethod
    def _grpc_reflect(mods, stub, request):
        return list(stub.ServerReflectionInfo(iter([request]), timeout=10))[0]

    @staticmethod
    def _grpc_build_pool(mods, fdp_bytes_list):
        """สร้าง descriptor pool โดยเรียงลำดับ dependency ให้ถูกต้อง"""
        descriptor_pb2 = mods["descriptor_pb2"]
        fdps = {}
        for b in fdp_bytes_list:
            fdp = descriptor_pb2.FileDescriptorProto()
            fdp.ParseFromString(b)
            fdps[fdp.name] = fdp
        pool = mods["descriptor_pool"].DescriptorPool()
        added = set()

        def add(name):
            if name in added or name not in fdps:
                return
            for dep in fdps[name].dependency:
                add(dep)
            try:
                pool.Add(fdps[name])
            except Exception as e:
                logger.debug("gRPC: เพิ่ม descriptor '{}' ไม่ได้ (อาจซ้ำ): {}", name, e)
            added.add(name)

        for name in fdps:
            add(name)
        return pool

    @staticmethod
    def _grpc_message_class(mods, pool, desc):
        mf = mods["message_factory"]
        try:
            return mf.GetMessageClass(desc)
        except AttributeError:  # protobuf เวอร์ชันเก่า
            return mf.MessageFactory(pool).GetPrototype(desc)

    def _grpc_load_services(self):
        """ปุ่ม 'โหลด Services' — ดึงรายชื่อ service/method ผ่าน server reflection"""
        mods = self._grpc_import()
        if not mods:
            return
        target = self._grpc_target()
        use_tls = self.grpc_tls.get()
        if not target:
            messagebox.showinfo("gRPC", "ใส่ที่อยู่ server ก่อน เช่น localhost:50051")
            return
        logger.info("gRPC: โหลดรายชื่อ services จาก {} (TLS={})", target, use_tls)
        self._set_status("gRPC: กำลังโหลด services…", "busy")

        def worker():
            try:
                channel = self._grpc_channel(mods, target, use_tls)
                stub = mods["reflection_pb2_grpc"].ServerReflectionStub(channel)
                resp = self._grpc_reflect(mods, stub,
                                          mods["reflection_pb2"].ServerReflectionRequest(list_services="*"))
                names = [s.name for s in resp.list_services_response.service
                         if not s.name.startswith("grpc.reflection")]
                logger.debug("gRPC: เจอ {} services: {}", len(names), names)
                fdp_bytes = []
                for svc in names:
                    r = self._grpc_reflect(mods, stub,
                                           mods["reflection_pb2"].ServerReflectionRequest(file_containing_symbol=svc))
                    fdp_bytes.extend(r.file_descriptor_response.file_descriptor_proto)
                pool = self._grpc_build_pool(mods, fdp_bytes)
                services = {}
                for svc in names:
                    try:
                        sd = pool.FindServiceByName(svc)
                        services[svc] = [m.name for m in sd.methods]
                    except KeyError:
                        services[svc] = []
                channel.close()
                self.after(0, lambda: self._grpc_populate(services))
            except Exception as e:
                logger.exception("gRPC: โหลด services ไม่สำเร็จ: {}", e)
                self.after(0, lambda e=e: (self._set_status("gRPC: โหลดไม่สำเร็จ", "err"),
                                       messagebox.showerror("gRPC", f"โหลด services ไม่สำเร็จ:\n{e}")))

        threading.Thread(target=worker, daemon=True).start()

    def _grpc_populate(self, services):
        self._grpc_services = services
        names = list(services.keys())
        self.grpc_service.configure(values=names or [""])
        if names:
            self.grpc_service.set(names[0])
            self._on_grpc_service_change(names[0])
        self._set_status(f"gRPC: เจอ {len(names)} services", "ok")
        logger.info("gRPC: โหลด services สำเร็จ ({} รายการ)", len(names))

    def _on_grpc_service_change(self, choice=None):
        methods = self._grpc_services.get(self.grpc_service.get(), [])
        self.grpc_method.configure(values=methods or [""])
        self.grpc_method.set(methods[0] if methods else "")
        logger.debug("gRPC: เลือก service '{}' ({} methods)", self.grpc_service.get(), len(methods))

    def _grpc_invoke(self):
        mods = self._grpc_import()
        if not mods:
            return
        target = self._grpc_target()
        service = self.grpc_service.get().strip()
        method = self.grpc_method.get().strip()
        if not (target and service and method):
            messagebox.showinfo("gRPC", "ใส่ server, service และ method ให้ครบ (กด 'โหลด Services' เพื่อดึงรายชื่อ)")
            return
        snap = {
            "target": target, "service": service, "method": method,
            "tls": self.grpc_tls.get(),
            "body": self._resolve_vars(self.body_raw.get("1.0", "end").strip()) or "{}",
            "metadata": [(self._resolve_vars(k).lower(), self._resolve_vars(v))
                         for k, v in self.headers_table.get_pairs()],
            "timeout": self._get_timeout(),
        }
        logger.info("gRPC: เรียก {}/{} ที่ {} (TLS={})", service, method, target, snap["tls"])
        self._busy = True
        self.send_btn.configure(state="disabled", text="กำลังส่ง…")
        self._set_status("gRPC: กำลังส่ง…", "busy")
        threading.Thread(target=self._do_grpc_send, args=(mods, snap), daemon=True).start()

    def _do_grpc_send(self, mods, snap):
        grpc = mods["grpc"]
        try:
            channel = self._grpc_channel(mods, snap["target"], snap["tls"])
            stub = mods["reflection_pb2_grpc"].ServerReflectionStub(channel)
            r = self._grpc_reflect(mods, stub,
                                   mods["reflection_pb2"].ServerReflectionRequest(
                                       file_containing_symbol=snap["service"]))
            pool = self._grpc_build_pool(mods, r.file_descriptor_response.file_descriptor_proto)
            sd = pool.FindServiceByName(snap["service"])
            md = sd.methods_by_name.get(snap["method"])
            if md is None:
                raise ValueError(f"ไม่พบ method '{snap['method']}' ใน service '{snap['service']}'")
            if md.client_streaming:
                raise ValueError("ยังไม่รองรับ client-streaming (รองรับ unary และ server-streaming)")

            req_cls = self._grpc_message_class(mods, pool, md.input_type)
            resp_cls = self._grpc_message_class(mods, pool, md.output_type)
            request = mods["json_format"].Parse(snap["body"], req_cls())
            path = f"/{snap['service']}/{snap['method']}"
            logger.debug("gRPC: {} (server_streaming={})", path, md.server_streaming)

            start = time.time()
            if md.server_streaming:
                # ตัวรับแบบสตรีม: อ่านข้อความจาก server เรื่อยๆ จนจบ
                call = channel.unary_stream(path,
                                            request_serializer=req_cls.SerializeToString,
                                            response_deserializer=resp_cls.FromString)
                self.after(0, self._live_clear)
                self.after(0, lambda: self._live_log("system", f"เริ่มรับสตรีมจาก {path}"))
                count = 0
                for msg in call(request, timeout=snap["timeout"], metadata=snap["metadata"] or None):
                    count += 1
                    out = json.dumps(mods["json_format"].MessageToDict(
                        msg, preserving_proto_field_name=True), ensure_ascii=False)
                    logger.debug("gRPC stream #{}: {} ตัวอักษร", count, len(out))
                    self.after(0, lambda o=out: self._live_log("in", o))
                elapsed = (time.time() - start) * 1000
                logger.info("gRPC: สตรีมจบ ได้ {} ข้อความ ใน {:.0f} ms", count, elapsed)
                self.after(0, lambda: (
                    self._live_log("system", f"สตรีมจบ — {count} ข้อความ ({elapsed:.0f} ms)"),
                    self._set_status(f"gRPC: OK ({count} msgs)", "ok"),
                    self.time_label.configure(text=f"{elapsed:.0f} ms")))
            else:
                call = channel.unary_unary(path,
                                           request_serializer=req_cls.SerializeToString,
                                           response_deserializer=resp_cls.FromString)
                resp_msg, rpc = call.with_call(request, timeout=snap["timeout"],
                                               metadata=snap["metadata"] or None)
                elapsed = (time.time() - start) * 1000
                out = json.dumps(mods["json_format"].MessageToDict(
                    resp_msg, preserving_proto_field_name=True), ensure_ascii=False, indent=2)
                meta_txt = "\n".join(f"{k}: {v}" for k, v in
                                     list(rpc.initial_metadata()) + list(rpc.trailing_metadata()))
                logger.info("gRPC: สำเร็จใน {:.0f} ms ({} ตัวอักษร)", elapsed, len(out))
                self.after(0, lambda: self._show_grpc_response(out, meta_txt, elapsed))
            channel.close()
        except grpc.RpcError as e:
            logger.error("gRPC ล้มเหลว: {} — {}", e.code(), e.details())
            self.after(0, lambda e=e: self._show_error(f"gRPC {e.code()}\n{e.details()}"))
        except Exception as e:
            logger.exception("gRPC ผิดพลาด: {}", e)
            self.after(0, lambda e=e: self._show_error(f"{type(e).__name__}: {e}"))
        finally:
            self.after(0, self._reset_send_btn)

    def _show_grpc_response(self, json_text, meta_txt, elapsed):
        self._set_status("gRPC: OK", "ok")
        self.time_label.configure(text=f"{elapsed:.0f} ms")
        self.size_label.configure(text=self._fmt_size(len(json_text.encode())))
        self._last_resp_text = json_text
        self._last_resp_ctype = "application/json"
        self._render_resp_body()
        self.resp_headers.delete("1.0", "end")
        self.resp_headers.insert("1.0", meta_txt or "(ไม่มี metadata)")

    # ---------------- RabbitMQ (Publish + Consume) ----------------
    def _amqp_import(self):
        try:
            import pika
            return pika
        except ImportError:
            logger.error("ไม่มีไลบรารี pika")
            messagebox.showerror("RabbitMQ", "ต้องติดตั้งก่อน: pip install pika")
            return None

    def _amqp_url(self):
        url = self._resolve_vars(self.url_entry.get().strip())
        if not url.startswith(("amqp://", "amqps://")):
            messagebox.showerror("RabbitMQ", "URL ต้องขึ้นต้นด้วย amqp:// หรือ amqps://\n"
                                             "เช่น amqp://guest:guest@localhost:5672/%2F")
            logger.warning("RabbitMQ: URL ไม่ถูกต้อง {}", url)
            return None
        return url

    def _amqp_publish(self):
        pika = self._amqp_import()
        if not pika:
            return
        url = self._amqp_url()
        if not url:
            return
        exchange = self._resolve_vars(self.amqp_exchange.get().strip())
        routing = self._resolve_vars(self.amqp_routing.get().strip())
        body = self._resolve_vars(self.body_raw.get("1.0", "end").rstrip("\n"))
        if not routing:
            messagebox.showinfo("RabbitMQ", "ใส่ Routing Key / Queue ก่อน")
            return
        logger.info("RabbitMQ: publish ไป exchange='{}' routing='{}' ({} ตัวอักษร)",
                    exchange or "(default)", routing, len(body))
        self._busy = True
        self.send_btn.configure(state="disabled", text="กำลังส่ง…")
        self._set_status("RabbitMQ: กำลังส่ง…", "busy")

        def worker():
            try:
                conn = pika.BlockingConnection(pika.URLParameters(url))
                ch = conn.channel()
                ch.basic_publish(exchange=exchange, routing_key=routing,
                                 body=body.encode("utf-8"))
                conn.close()
                logger.info("RabbitMQ: publish สำเร็จ")
                self.after(0, lambda: (
                    self._set_status("RabbitMQ: Published ✓", "ok"),
                    self._live_log("out", f"[{exchange or 'default'}/{routing}] {body}")))
            except Exception as e:
                logger.exception("RabbitMQ: publish ไม่สำเร็จ: {}", e)
                self.after(0, lambda e=e: self._show_error(f"RabbitMQ: {e}"))
            finally:
                self.after(0, self._reset_send_btn)

        threading.Thread(target=worker, daemon=True).start()

    def _amqp_toggle_consume(self):
        if self._amqp_consumer is not None:
            self._amqp_stop_consume()
        else:
            self._amqp_start_consume()

    def _amqp_start_consume(self):
        pika = self._amqp_import()
        if not pika:
            return
        url = self._amqp_url()
        if not url:
            return
        queue = self._resolve_vars(self.amqp_routing.get().strip())
        if not queue:
            messagebox.showinfo("RabbitMQ", "ใส่ชื่อ Queue ในช่อง Routing Key / Queue ก่อน")
            return
        logger.info("RabbitMQ: เริ่ม consume จาก queue '{}'", queue)
        self._live_clear()
        self._live_log("system", f"กำลังเชื่อมต่อและรอรับข้อความจาก queue '{queue}' …")

        token = object()  # จองสถานะ "กำลังเริ่ม consume" กันกดซ้ำแล้วเกิด consumer สองตัว
        self._amqp_consumer = token
        self.aux_btn.configure(text="หยุดรับ")

        def worker():
            conn = consumer = None
            try:
                conn = pika.BlockingConnection(pika.URLParameters(url))
                ch = conn.channel()
                consumer = (conn, ch)
                if self._amqp_consumer is not token:
                    # ผู้ใช้กดหยุด/สลับโปรโตคอลระหว่างกำลังเชื่อมต่อ — ไม่ต้อง consume
                    logger.info("RabbitMQ: ยกเลิก consume ก่อนเชื่อมต่อเสร็จ")
                    return
                self._amqp_consumer = consumer

                def on_msg(chx, mth, props, body):
                    text = body.decode("utf-8", errors="replace")
                    logger.debug("RabbitMQ: ได้รับข้อความ ({} bytes)", len(body))
                    self.after(0, lambda: self._live_log("in", f"[{mth.routing_key}] {text}"))

                ch.basic_consume(queue=queue, on_message_callback=on_msg, auto_ack=True)
                self.after(0, lambda: (
                    self.aux_btn.configure(text="หยุดรับ"),
                    self._set_status(f"RabbitMQ: CONSUMING '{queue}'", "ok"),
                    self._live_log("system", "เชื่อมต่อสำเร็จ — กำลังรอรับข้อความ")))
                ch.start_consuming()
            except Exception as e:
                cur = self._amqp_consumer
                if cur is not None and (cur is token or cur is consumer):  # ไม่ใช่การหยุดโดยผู้ใช้
                    logger.exception("RabbitMQ: consume ผิดพลาด: {}", e)
                    self.after(0, lambda e=e: self._live_log("system", f"ผิดพลาด: {e}"))
            finally:
                # เคลียร์เฉพาะ consumer ของ worker นี้ — ไม่ไปลบ consumer ตัวใหม่ที่เริ่มทีหลัง
                cur = self._amqp_consumer
                if cur is not None and (cur is token or cur is consumer):
                    self._amqp_consumer = None
                if conn is not None:
                    try:
                        if conn.is_open:
                            conn.close()
                    except Exception as ce:
                        logger.debug("RabbitMQ: ปิด connection ไม่สำเร็จ (ข้ามได้): {}", ce)
                self.after(0, self._amqp_on_consume_end)
                logger.info("RabbitMQ: หยุด consume")

        threading.Thread(target=worker, daemon=True).start()

    def _amqp_on_consume_end(self):
        """เรียกใน main thread เมื่อ worker consume จบ — แก้ UI เฉพาะเมื่อยังอยู่ที่ RabbitMQ
        และไม่มี consumer ตัวใหม่ (ไม่งั้นปุ่ม aux ของโปรโตคอลอื่นจะถูกเปลี่ยนชื่อผิด)"""
        if self.protocol_var.get() != "RabbitMQ" or self._amqp_consumer is not None:
            return
        self.aux_btn.configure(text="เริ่มรับ (Consume)")
        self._set_status("RabbitMQ: หยุดรับแล้ว", "idle")

    def _amqp_stop_consume(self, silent=False):
        consumer = self._amqp_consumer
        if consumer is None:
            return
        self._amqp_consumer = None  # ตั้งก่อนเพื่อบอก worker ว่าเป็นการหยุดโดยตั้งใจ
        if isinstance(consumer, tuple):
            conn, ch = consumer
            try:
                conn.add_callback_threadsafe(ch.stop_consuming)
            except Exception as e:
                logger.debug("RabbitMQ stop error (ข้ามได้): {}", e)
        if not silent:
            logger.info("RabbitMQ: ผู้ใช้สั่งหยุดรับ")

    # ---------------- MQTT (Publish + Subscribe) ----------------
    def _mqtt_import(self):
        try:
            import paho.mqtt.client as mqtt
            return mqtt
        except ImportError:
            logger.error("ไม่มีไลบรารี paho-mqtt")
            messagebox.showerror("MQTT", "ต้องติดตั้งก่อน: pip install paho-mqtt")
            return None

    def _mqtt_params(self):
        """แยก host/port/user/pass จาก URL mqtt://user:pass@host:1883"""
        from urllib.parse import urlparse
        url = self._resolve_vars(self.url_entry.get().strip())
        if not url.startswith(("mqtt://", "mqtts://")):
            messagebox.showerror("MQTT", "URL ต้องขึ้นต้นด้วย mqtt:// หรือ mqtts://\n"
                                         "เช่น mqtt://localhost:1883")
            logger.warning("MQTT: URL ไม่ถูกต้อง {}", url)
            return None
        u = urlparse(url)
        return {"host": u.hostname, "port": u.port or (8883 if u.scheme == "mqtts" else 1883),
                "user": u.username, "password": u.password, "tls": u.scheme == "mqtts"}

    def _mqtt_client_new(self, mqtt, params):
        try:
            client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
        except (AttributeError, TypeError):  # paho 1.x
            client = mqtt.Client()
        if params["user"]:
            client.username_pw_set(params["user"], params["password"])
        if params["tls"]:
            client.tls_set()
        return client

    def _mqtt_publish(self):
        mqtt = self._mqtt_import()
        if not mqtt:
            return
        params = self._mqtt_params()
        if not params:
            return
        topic = self._resolve_vars(self.mqtt_topic.get().strip())
        qos = int(self.mqtt_qos.get())
        body = self._resolve_vars(self.body_raw.get("1.0", "end").rstrip("\n"))
        if not topic:
            messagebox.showinfo("MQTT", "ใส่ Topic ก่อน")
            return
        logger.info("MQTT: publish ไป topic='{}' qos={} ({} ตัวอักษร) ที่ {}:{}",
                    topic, qos, len(body), params["host"], params["port"])
        self._busy = True
        self.send_btn.configure(state="disabled", text="กำลังส่ง…")
        self._set_status("MQTT: กำลังส่ง…", "busy")

        def worker():
            try:
                client = self._mqtt_client_new(mqtt, params)
                client.connect(params["host"], params["port"], keepalive=30)
                client.loop_start()
                info = client.publish(topic, body.encode("utf-8"), qos=qos)
                info.wait_for_publish(timeout=10)
                client.loop_stop()
                client.disconnect()
                logger.info("MQTT: publish สำเร็จ (mid={})", info.mid)
                self.after(0, lambda: (
                    self._set_status("MQTT: Published ✓", "ok"),
                    self._live_log("out", f"[{topic}] {body}")))
            except Exception as e:
                logger.exception("MQTT: publish ไม่สำเร็จ: {}", e)
                self.after(0, lambda e=e: self._show_error(f"MQTT: {e}"))
            finally:
                self.after(0, self._reset_send_btn)

        threading.Thread(target=worker, daemon=True).start()

    def _mqtt_toggle_subscribe(self):
        if self._mqtt_client is not None:
            self._mqtt_stop_subscribe()
        else:
            self._mqtt_start_subscribe()

    def _mqtt_start_subscribe(self):
        mqtt = self._mqtt_import()
        if not mqtt:
            return
        params = self._mqtt_params()
        if not params:
            return
        topic = self._resolve_vars(self.mqtt_topic.get().strip())
        qos = int(self.mqtt_qos.get())
        if not topic:
            messagebox.showinfo("MQTT", "ใส่ Topic ก่อน (ใช้ wildcard + และ # ได้)")
            return
        logger.info("MQTT: subscribe topic='{}' qos={} ที่ {}:{}", topic, qos,
                    params["host"], params["port"])
        self._live_clear()
        self._live_log("system", f"กำลังเชื่อมต่อ {params['host']}:{params['port']} …")

        def on_connect(client, userdata, flags, reason_code, properties=None):
            failed = getattr(reason_code, "is_failure", None)
            if failed is None:  # paho 1.x ส่ง rc เป็น int (0 = สำเร็จ)
                failed = reason_code != 0
            if failed:
                logger.error("MQTT: broker ปฏิเสธการเชื่อมต่อ (rc={})", reason_code)
                self.after(0, lambda: (
                    self._set_status("MQTT: ERROR", "err"),
                    self._live_log("system", f"เชื่อมต่อไม่สำเร็จ: {reason_code}")))
                return
            logger.info("MQTT: เชื่อมต่อสำเร็จ (rc={}) — subscribe '{}'", reason_code, topic)
            client.subscribe(topic, qos=qos)
            self.after(0, lambda: (
                self.aux_btn.configure(text="Unsubscribe"),
                self._set_status(f"MQTT: SUBSCRIBED '{topic}'", "ok"),
                self._live_log("system", f"subscribe '{topic}' แล้ว — กำลังรอรับข้อความ")))

        def on_message(client, userdata, msg):
            text = msg.payload.decode("utf-8", errors="replace")
            logger.debug("MQTT: ได้รับข้อความ topic='{}' ({} bytes)", msg.topic, len(msg.payload))
            self.after(0, lambda: self._live_log("in", f"[{msg.topic}] {text}"))

        def on_disconnect(client, userdata, *args):
            logger.info("MQTT: ตัดการเชื่อมต่อ")

        try:
            client = self._mqtt_client_new(mqtt, params)
            client.on_connect = on_connect
            client.on_message = on_message
            client.on_disconnect = on_disconnect
            client.connect(params["host"], params["port"], keepalive=30)
            client.loop_start()
            self._mqtt_client = client
        except Exception as e:
            logger.exception("MQTT: subscribe ไม่สำเร็จ: {}", e)
            self._live_log("system", f"ผิดพลาด: {e}")
            self._set_status("MQTT: ERROR", "err")

    def _mqtt_stop_subscribe(self, silent=False):
        client = self._mqtt_client
        if client is None:
            return
        self._mqtt_client = None
        try:
            client.disconnect()   # ส่ง DISCONNECT ก่อน แล้วค่อยหยุด network loop
            client.loop_stop()
        except Exception as e:
            logger.debug("MQTT stop error (ข้ามได้): {}", e)
        self.aux_btn.configure(text="Subscribe")
        self._set_status("MQTT: หยุดรับแล้ว", "idle")
        if not silent:
            logger.info("MQTT: ผู้ใช้สั่งหยุด subscribe")

    def _render_resp_body(self):
        text = self._last_resp_text
        self.resp_body.delete("1.0", "end")
        kind = detect_format(text, self._last_resp_ctype)
        mode = self.resp_view_mode.get()
        logger.debug("แสดง response body: mode={} kind={} ({} ตัวอักษร)", mode, kind, len(text))

        if mode == "Fields" and kind in ("json", "xml"):
            try:
                self.resp_body.insert("1.0", format_fields(text, kind))
                self.resp_body.highlight("")
                self.resp_fmt_label.configure(text=f"[{kind.upper()} · แยกฟิลด์]")
                return
            except Exception as e:
                logger.warning("แยกฟิลด์ไม่สำเร็จ: {}", e)

        if mode in ("Pretty", "Fields") and kind in ("json", "xml"):
            try:
                if kind == "json":
                    formatted = format_json_deep(text)
                else:
                    formatted, _ = beautify_text(text, kind, self._last_resp_ctype)
                self.resp_body.insert("1.0", formatted)
                self.resp_body.highlight(kind)
                self.resp_fmt_label.configure(text=f"[{kind.upper()}]")
                return
            except Exception:
                pass

        self.resp_body.insert("1.0", text)
        self.resp_body.highlight(kind if kind in ("json", "xml") else "")
        self.resp_fmt_label.configure(text=f"[{kind.upper()}]" if kind != "text" else "")

    def _show_response(self, resp, elapsed, tests):
        self._set_status(f"{resp.status_code} {resp.reason}", self._status_tone(resp.status_code))
        self.time_label.configure(text=f"{elapsed:.0f} ms")
        self.size_label.configure(text=self._fmt_size(len(resp.content)))

        self._last_resp_text = resp.text
        self._last_resp_ctype = resp.headers.get("Content-Type", "")
        self._render_resp_body()

        self.resp_headers.delete("1.0", "end")
        self.resp_headers.insert("1.0", "\n".join(f"{k}: {v}" for k, v in resp.headers.items()))

        self.resp_cookies.delete("1.0", "end")
        if resp.cookies:
            self.resp_cookies.insert("1.0", "\n".join(f"{c.name} = {c.value}" for c in resp.cookies))
        else:
            self.resp_cookies.insert("1.0", "(ไม่มี cookies)")

        self.resp_tests.delete("1.0", "end")
        if tests:
            lines = []
            for name, ok, msg in tests:
                mark = "✅ PASS" if ok else "❌ FAIL"
                lines.append(f"{mark}  {name}" + (f"   → {msg}" if msg else ""))
            passed = sum(1 for _, ok, _ in tests if ok)
            self.resp_tests.insert("1.0", f"ผ่าน {passed}/{len(tests)}\n\n" + "\n".join(lines))
        else:
            self.resp_tests.insert("1.0", "(ไม่มี test)")

    def _show_error(self, msg):
        self._set_status("Error", "err")
        self.time_label.configure(text="")
        self.size_label.configure(text="")
        self.resp_fmt_label.configure(text="")
        # ล้างแท็บ Headers/Cookies/Tests ของ response ก่อนหน้า ไม่ให้ค้างปนกับ error ครั้งนี้
        for box in (self.resp_headers, self.resp_cookies, self.resp_tests):
            box.delete("1.0", "end")
        self._last_resp_text = f"⚠ ส่ง request ไม่สำเร็จ:\n\n{msg}"
        self._last_resp_ctype = ""
        self.resp_body.delete("1.0", "end")
        self.resp_body.insert("1.0", self._last_resp_text)
        self.resp_body.highlight("")

    @staticmethod
    def _fmt_size(n):
        for unit in ["B", "KB", "MB"]:
            if n < 1024:
                return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
            n /= 1024
        return f"{n:.1f} GB"

    # ---------------- cURL ----------------
    def _copy_as_curl(self):
        from urllib.parse import urlencode
        method = self.method_var.get()
        url = self.url_entry.get().strip()
        user_headers = self.headers_table.get_pairs()
        headers, params = {}, list(self.params_table.get_pairs())
        self._apply_auth(headers, params, self.auth_type.get(),
                         {k: v.get() for k, v in self.auth_vars.items()})
        # query params จากแท็บ Params (และ API Key แบบ Query) — เดิมไม่ถูกใส่ใน cURL เลย
        if params:
            url += ("&" if "?" in url else "?") + urlencode(params)
        parts = [f"curl -X {method} {shlex.quote(url)}"]
        for k, v in user_headers:
            parts.append(f"-H {shlex.quote(f'{k}: {v}')}")
        for k, v in headers.items():
            parts.append(f"-H {shlex.quote(f'{k}: {v}')}")
        has_ct = any(k.lower() == "content-type" for k, _ in user_headers)
        bt = self.body_type.get()
        if bt == "GraphQL":
            payload = {"query": self.body_raw.get("1.0", "end").rstrip("\n")}
            vars_text = self.gql_vars.get("1.0", "end").strip()
            if vars_text:
                try:
                    payload["variables"] = json.loads(vars_text)
                except json.JSONDecodeError:
                    pass
            parts.append(f"-H {shlex.quote('Content-Type: application/json')}")
            parts.append(f"-d {shlex.quote(json.dumps(payload, ensure_ascii=False))}")
        elif bt == "SOAP":
            for hk, hv in soap_headers(self.soap_version.get(), self.soap_action.get().strip()).items():
                parts.append(f"-H {shlex.quote(f'{hk}: {hv}')}")
            body = self.body_raw.get("1.0", "end").strip()
            if body:
                parts.append(f"-d {shlex.quote(body)}")
        elif bt.startswith("raw"):
            body = self.body_raw.get("1.0", "end").strip()
            if body:
                # ให้ตรงกับที่แอปส่งจริง (curl -d จะใส่ form-urlencoded ถ้าไม่ระบุ)
                ct = {"raw (JSON)": "application/json", "raw (XML)": "application/xml"}.get(bt)
                if ct and not has_ct:
                    parts.append(f"-H {shlex.quote('Content-Type: ' + ct)}")
                parts.append(f"-d {shlex.quote(body)}")
        elif bt == "form-data":
            for k, v in self.body_form.get_pairs():
                parts.append(f"-F {shlex.quote(f'{k}={v}')}")
        elif bt == "x-www-form-urlencoded":
            for k, v in self.body_form.get_pairs():
                parts.append(f"--data-urlencode {shlex.quote(f'{k}={v}')}")
        curl = " \\\n  ".join(parts)
        self.clipboard_clear()
        self.clipboard_append(curl)
        logger.info("คัดลอกคำสั่ง cURL ไปยัง clipboard")
        messagebox.showinfo("Copy as cURL", "คัดลอกไปยัง clipboard แล้ว:\n\n" + curl)

    def _import_curl(self):
        text = self._ask_string("Import cURL", "วางคำสั่ง curl:", width=70)
        if not text:
            return
        try:
            self._parse_curl(text)
            logger.info("import cURL สำเร็จ")
        except Exception as e:
            logger.exception("import cURL ไม่สำเร็จ: {}", e)
            messagebox.showerror("Import cURL", f"แปลงไม่สำเร็จ: {e}")

    # option ของ curl ที่มีค่าตามหลัง (ต้องข้ามค่าไปด้วย ไม่งั้นค่าจะถูกเข้าใจผิดว่าเป็น URL)
    _CURL_VALUE_OPTS = {"-o", "--output", "-A", "--user-agent", "-e", "--referer", "-b", "--cookie",
                        "-c", "--cookie-jar", "-m", "--max-time", "--connect-timeout", "-w",
                        "--write-out", "--cacert", "--cert", "--key", "-x", "--proxy", "--retry",
                        "--resolve", "-T", "--upload-file"}

    def _parse_curl(self, text):
        tokens = shlex.split(text.replace("\\\n", " "))
        if tokens and tokens[0] == "curl":
            tokens = tokens[1:]
        method, url, headers, body, user = None, "", [], None, None
        form = []
        i = 0
        while i < len(tokens):
            t = tokens[i]
            nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
            if t in ("-X", "--request"):
                method = nxt; i += 2; continue
            if t.startswith("-X") and len(t) > 2:          # -XPOST
                method = t[2:]; i += 1; continue
            if t in ("-H", "--header"):
                headers.append(nxt); i += 2; continue
            if t in ("-d", "--data", "--data-raw", "--data-urlencode", "--data-binary", "--data-ascii"):
                body = nxt if body is None else f"{body}&{nxt}"
                i += 2; continue
            if t in ("-F", "--form"):
                form.append(nxt); i += 2; continue
            if t in ("-u", "--user"):
                user = nxt; i += 2; continue
            if t == "--url":
                url = nxt; i += 2; continue
            if t in self._CURL_VALUE_OPTS:
                i += 2; continue
            if not t.startswith("-"):
                url = t
            i += 1
        if method is None:
            method = "POST" if (body is not None or form) else "GET"

        # cURL เป็น HTTP เสมอ — สลับโปรโตคอลกลับเป็น HTTP (เดิมถ้าอยู่ MQTT จะส่งผิดโปรโตคอล)
        if self.protocol_var.get() != "HTTP":
            self.protocol_var.set("HTTP")
            self._on_protocol_change()
        self.method_var.set(method.upper())
        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, url)
        hpairs = []
        for h in headers:
            if ":" in h:
                k, v = h.split(":", 1)
                hpairs.append({"key": k.strip(), "value": v.strip(), "enabled": True})
        self.headers_table.set_pairs(hpairs)
        self.params_table.set_pairs([])
        # -u user:pass -> Basic Auth (เดิมถูกทิ้งเงียบๆ)
        if user is not None:
            u, _, pw = user.partition(":")
            self.auth_type.set("Basic Auth")
            self._render_auth_fields()
            self.auth_vars["username"].set(u)
            self.auth_vars["password"].set(pw)
        else:
            self.auth_type.set("No Auth")
            self._render_auth_fields()
        self.body_raw.delete("1.0", "end")
        if form:
            pairs = []
            for f in form:
                k, _, v = f.partition("=")
                pairs.append({"key": k, "value": v, "enabled": True})
            self.body_type.set("form-data")
            self._render_body()
            self.body_form.set_pairs(pairs)
        elif body is not None:
            self.body_type.set("raw (JSON)" if body.strip().startswith(("{", "[")) else "raw (Text)")
            self._render_body()
            self.body_raw.insert("1.0", body)
        else:
            self.body_type.set("none")
            self._render_body()
        self.method_var.set(method.upper())   # _render_body อาจเปลี่ยน method — คืนค่าตาม cURL

    # ---------------- history & collections ----------------
    def _current_request(self):
        return {
            "method": self.method_var.get(),
            "url": self.url_entry.get(),
            "params": self.params_table.to_list(),
            "headers": self.headers_table.to_list(),
            "auth_type": self.auth_type.get(),
            "auth": {k: v.get() for k, v in self.auth_vars.items()},
            "body_type": self.body_type.get(),
            "body_raw": self.body_raw.get("1.0", "end").rstrip("\n"),
            "body_form": self.body_form.to_list(),
            "soap_version": self.soap_version.get(),
            "soap_action": self.soap_action.get(),
            "protocol": self.protocol_var.get(),
            "gql_vars": self.gql_vars.get("1.0", "end").rstrip("\n"),
            "grpc_service": self.grpc_service.get(),
            "grpc_method": self.grpc_method.get(),
            "grpc_tls": self.grpc_tls.get(),
            "amqp_exchange": self.amqp_exchange.get(),
            "amqp_routing": self.amqp_routing.get(),
            "mqtt_topic": self.mqtt_topic.get(),
            "mqtt_qos": self.mqtt_qos.get(),
            "pre_script": self.pre_script.get("1.0", "end").rstrip("\n"),
            "test_script": self.test_script.get("1.0", "end").rstrip("\n"),
        }

    def _add_history(self, method, url, request=None):
        """เพิ่มรายการ history — ต้องเรียกจาก main thread เท่านั้น
        (worker ส่ง request snapshot มาให้ทาง parameter แทนการอ่าน widget)"""
        entry = {"method": method, "url": url,
                 "request": request or self._current_request(),
                 "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.history.insert(0, entry)
        self.history = self.history[:50]
        save_json(HISTORY_FILE, self.history)
        self._refresh_sidebar()
        logger.debug("เพิ่ม history: {} {} (รวม {} รายการ)", method, url, len(self.history))

    def _migrate_collections(self, data):
        return migrate_collections(data)

    def _new_collection(self):
        name = self._ask_string("Collection ใหม่", "ตั้งชื่อ Collection:")
        if not name:
            return
        self.collections.append({"name": name, "requests": []})
        save_json(COLLECTION_FILE, self.collections)
        self._refresh_sidebar()
        logger.info("สร้าง Collection ใหม่: '{}'", name)

    def _save_to_collection(self):
        win = ctk.CTkToplevel(self)
        win.title("บันทึก Request")
        win.transient(self)
        win.geometry("420x250")
        win.after(200, win.lift)

        ctk.CTkLabel(win, text="ชื่อ Request", text_color=C("muted")).pack(anchor="w", padx=18, pady=(18, 4))
        name_entry = ctk.CTkEntry(win, width=380, height=34)
        name_entry.insert(0, self.url_entry.get())
        name_entry.pack(padx=18)
        name_entry.focus()

        ctk.CTkLabel(win, text="บันทึกลง Collection", text_color=C("muted")).pack(anchor="w", padx=18, pady=(12, 4))
        NEW_LABEL = "➕ สร้าง Collection ใหม่…"
        # ชื่อที่แสดงต้องไม่ซ้ำกัน (collection ชื่อซ้ำได้) — map ชื่อที่แสดง -> object ของ collection
        choices = {}
        for c in self.collections:
            label = str(c.get("name", "Collection"))
            n = 2
            while label in choices or label == NEW_LABEL:
                label = f"{c.get('name', 'Collection')} ({n})"
                n += 1
            choices[label] = c
        col_names = list(choices)
        col_var = tk.StringVar(value=col_names[0] if col_names else NEW_LABEL)
        ctk.CTkOptionMenu(win, variable=col_var, width=380, height=34,
                          values=col_names + [NEW_LABEL]).pack(padx=18)

        def ok():
            req_name = name_entry.get().strip()
            if not req_name:
                return
            target = col_var.get()
            if target == NEW_LABEL or not col_names:
                new_name = self._ask_string("Collection ใหม่", "ชื่อ Collection:", parent=win)
                if not new_name:
                    return
                col = {"name": new_name, "requests": []}
                self.collections.append(col)
            else:
                col = choices.get(target)
                # หน้าต่างนี้ไม่ modal — collection อาจถูกลบไประหว่างเปิดหน้าต่าง
                if col is None or not any(c is col for c in self.collections):
                    messagebox.showerror("บันทึก Request", "ไม่พบ Collection นี้แล้ว (อาจถูกลบไป)", parent=win)
                    return
            req = self._current_request()
            req["name"] = req_name
            col.setdefault("requests", []).append(req)
            save_json(COLLECTION_FILE, self.collections)
            self._refresh_sidebar()
            logger.info("บันทึก request '{}' ลง Collection '{}'", req_name, col["name"])
            win.destroy()

        ctk.CTkButton(win, text="บันทึก", command=ok, width=120, height=34).pack(pady=18)
        name_entry.bind("<Return>", lambda e: ok())

    def _save_current_into_selected(self):
        item = self._selected_item()
        if not item or item[0] != "collection":
            return
        ci = item[1]
        name = self._ask_string("บันทึก Request", "ชื่อ Request:")
        if not name:
            return
        req = self._current_request()
        req["name"] = name
        self.collections[ci].setdefault("requests", []).append(req)
        save_json(COLLECTION_FILE, self.collections)
        self._refresh_sidebar()
        logger.info("บันทึก request '{}' ลง Collection '{}'", name, self.collections[ci].get("name"))

    def _rename_selected(self):
        item = self._selected_item()
        if not item:
            return
        kind = item[0]
        if kind == "collection":
            ci = item[1]
            new = self._ask_string("เปลี่ยนชื่อ Collection", "ชื่อใหม่:")
            if new:
                old = self.collections[ci].get("name")
                self.collections[ci]["name"] = new
                save_json(COLLECTION_FILE, self.collections)
                self._refresh_sidebar()
                logger.info("เปลี่ยนชื่อ Collection '{}' → '{}'", old, new)
        elif kind == "req":
            ci, ri = item[1], item[2]
            new = self._ask_string("เปลี่ยนชื่อ Request", "ชื่อใหม่:")
            if new:
                self.collections[ci]["requests"][ri]["name"] = new
                save_json(COLLECTION_FILE, self.collections)
                self._refresh_sidebar()
                logger.info("เปลี่ยนชื่อ request เป็น '{}'", new)

    def _refresh_sidebar(self):
        # จำสถานะเปิด/ปิดของ collection และ History ไว้ (เดิม rebuild แล้วกางทั้งหมดทุกครั้ง)
        closed = set()
        for iid in self.tree.get_children():
            if not self.tree.item(iid, "open"):
                closed.add(tuple(str(v) for v in self.tree.item(iid, "values")) or ("history_root",))
        self.tree.delete(*self.tree.get_children())
        # Linux ส่วนใหญ่ไม่มีฟอนต์ emoji สี -> แสดงเป็นกล่อง จึงใช้ emoji เฉพาะ macOS/Windows
        emoji_ok = self._ws() in ("aqua", "win32")
        icon_col, icon_hist = ("📁  ", "🕘  ") if emoji_ok else ("", "")
        for ci, col in enumerate(self.collections):
            reqs = col.get("requests", [])
            key = ("collection", str(ci))
            col_node = self.tree.insert("", "end", text=f"{icon_col}{col.get('name','Collection')}  ·  {len(reqs)}",
                                        open=key not in closed, values=("collection", ci), tags=("group",))
            for ri, req in enumerate(reqs):
                m = str(req.get("method", "GET")).upper()
                label = f"{m:<7} {req.get('name') or req.get('url') or 'Request'}"
                self.tree.insert(col_node, "end", text=label, values=("req", ci, ri), tags=(f"m_{m}",))
        hist_root = self.tree.insert("", "end", text=f"{icon_hist}History  ·  {len(self.history)}",
                                     open=("history_root",) not in closed, tags=("group",))
        for i, h in enumerate(self.history):
            m = str(h.get("method", "GET")).upper()
            label = f"{m:<7} {str(h.get('url') or '')[:48]}"
            self.tree.insert(hist_root, "end", text=label, values=("hist", i), tags=(f"m_{m}",))

    def _selected_item(self):
        sel = self.tree.selection()
        if not sel:
            return None
        vals = self.tree.item(sel[0], "values")
        if not vals:
            return None
        return tuple([vals[0]] + [int(x) for x in vals[1:]])

    def _tree_context_menu(self, event):
        row = self.tree.identify_row(event.y)
        if row:
            self.tree.selection_set(row)
        item = self._selected_item()
        if not item:
            return
        pal = THEMES[self.theme_name]
        menu = tk.Menu(self, tearoff=0, bg=pal["tree_bg"], fg=pal["tree_fg"],
                       activebackground=pal["tree_sel"], activeforeground="#ffffff", bd=0)
        kind = item[0]
        if kind == "req":
            menu.add_command(label="โหลด", command=self._load_selected)
            menu.add_command(label="ลบ Request", command=self._delete_selected)
        elif kind == "collection":
            menu.add_command(label="เพิ่ม request ปัจจุบันลงที่นี่", command=self._save_current_into_selected)
            menu.add_command(label="เปลี่ยนชื่อ Collection", command=self._rename_selected)
            menu.add_command(label="ลบ Collection", command=self._delete_selected)
        elif kind == "hist":
            menu.add_command(label="โหลด", command=self._load_selected)
            menu.add_command(label="ลบ", command=self._delete_selected)
        menu.tk_popup(event.x_root, event.y_root)

    def _load_selected(self):
        item = self._selected_item()
        if not item:
            return
        kind = item[0]
        if kind == "req":
            ci, ri = item[1], item[2]
            req = self.collections[ci]["requests"][ri]
            self._apply_request(req)
            logger.info("โหลด request '{}' จาก Collection '{}'",
                        req.get("name", ""), self.collections[ci].get("name", ""))
        elif kind == "hist":
            h = self.history[item[1]]
            self._apply_request(h.get("request") or {"method": h.get("method", "GET"),
                                                     "url": h.get("url", "")})
            logger.info("โหลด request จาก history: {}", self.history[item[1]].get("url", ""))

    def _apply_request(self, req):
        self.method_var.set(str(req.get("method") or "GET").upper())
        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, str(req.get("url") or ""))
        self.params_table.set_pairs(req.get("params", []))
        self.headers_table.set_pairs(req.get("headers", []))
        self.auth_type.set(req.get("auth_type", "No Auth"))
        self._render_auth_fields()
        auth = req.get("auth")
        for k, v in (auth if isinstance(auth, dict) else {}).items():
            if k in self.auth_vars:
                self.auth_vars[k].set(v)
        self.soap_version.set(req.get("soap_version", "SOAP 1.1"))
        self.soap_action.set(req.get("soap_action", ""))
        self.protocol_var.set(req.get("protocol", "HTTP"))
        self._on_protocol_change()
        self.gql_vars.delete("1.0", "end")
        self.gql_vars.insert("1.0", req.get("gql_vars", ""))
        self.grpc_service.set(req.get("grpc_service", ""))
        self.grpc_method.set(req.get("grpc_method", ""))
        self.grpc_tls.set(req.get("grpc_tls", False))
        self.amqp_exchange.set(req.get("amqp_exchange", ""))
        self.amqp_routing.set(req.get("amqp_routing", ""))
        self.mqtt_topic.set(req.get("mqtt_topic", ""))
        self.mqtt_qos.set(req.get("mqtt_qos", "0"))
        self.body_type.set(req.get("body_type", "none"))
        self._render_body()
        self.body_raw.delete("1.0", "end")
        self.body_raw.insert("1.0", req.get("body_raw", ""))
        bk = self._body_kind()
        self.body_raw.highlight(bk if bk != "auto" else "")
        self.body_form.set_pairs(req.get("body_form", []))
        self.pre_script.delete("1.0", "end")
        self.pre_script.insert("1.0", req.get("pre_script", ""))
        self.test_script.delete("1.0", "end")
        self.test_script.insert("1.0", req.get("test_script", ""))

    def _delete_selected(self):
        item = self._selected_item()
        if not item:
            return
        kind = item[0]
        if kind == "collection":
            ci = item[1]
            name = self.collections[ci].get("name", "")
            if messagebox.askyesno("ยืนยัน", f"ลบ Collection '{name}' ทั้งหมด?"):
                logger.info("ลบ Collection '{}'", name)
                del self.collections[ci]
                save_json(COLLECTION_FILE, self.collections)
        elif kind == "req":
            ci, ri = item[1], item[2]
            logger.info("ลบ request '{}' จาก Collection '{}'",
                        self.collections[ci]["requests"][ri].get("name", ""),
                        self.collections[ci].get("name", ""))
            del self.collections[ci]["requests"][ri]
            save_json(COLLECTION_FILE, self.collections)
        elif kind == "hist":
            logger.info("ลบรายการ history: {}", self.history[item[1]].get("url", ""))
            del self.history[item[1]]
            save_json(HISTORY_FILE, self.history)
        self._refresh_sidebar()

    def _clear_history(self):
        if messagebox.askyesno("ยืนยัน", "ล้าง History ทั้งหมด?"):
            self.history = []
            save_json(HISTORY_FILE, self.history)
            self._refresh_sidebar()
            logger.info("ล้าง history ทั้งหมด")

    def _save_response_body(self):
        content = self.resp_body.get("1.0", "end").rstrip("\n")
        if not content:
            return
        path = filedialog.asksaveasfilename(defaultextension=".txt",
                                            filetypes=[("All", "*.*"), ("JSON", "*.json")])
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
                logger.info("บันทึก response body ไปที่ {} ({} ตัวอักษร)", path, len(content))
                messagebox.showinfo("บันทึก", f"บันทึกแล้ว:\n{path}")
            except OSError as e:
                logger.exception("บันทึก response body ไม่สำเร็จ: {}", e)
                messagebox.showerror("บันทึก", f"บันทึกไม่สำเร็จ: {e}")

    def _export_collections(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")],
                                            initialfile="pyman_collections.json")
        if path:
            # path ที่ผู้ใช้เลือก: ห้ามสร้างไฟล์ชั่วคราวข้างๆ (macOS ~/Downloads -> PermissionError)
            if save_json(path, {"collections": self.collections, "environments": self.environments},
                         atomic=False):
                logger.info("export collections/environments ไปที่ {}", path)
                messagebox.showinfo("สำเร็จ", f"บันทึกไปที่:\n{path}")
            else:
                # เดิมแจ้ง "สำเร็จ" แม้เขียนไฟล์ไม่ได้ (save_json กลืน error)
                messagebox.showerror("Export", f"บันทึกไฟล์ไม่สำเร็จ:\n{path}\n(ดูรายละเอียดใน log)")

    def _import_collections(self):
        path = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if not path:
            logger.debug("ยกเลิกการ import (ไม่ได้เลือกไฟล์)")
            return
        logger.info("เริ่ม import จากไฟล์ {}", path)
        data = load_json(path, None, backup_corrupt=False)   # ห้ามย้าย/เปลี่ยนชื่อไฟล์ของผู้ใช้
        if data is None:
            logger.warning("import ล้มเหลว: อ่านไฟล์ไม่ได้หรือไม่ใช่ JSON ที่ถูกต้อง: {}", path)
            messagebox.showerror("Import", "อ่านไฟล์ไม่สำเร็จ หรือไม่ใช่ JSON ที่ถูกต้อง (ดูรายละเอียดใน log)")
            return
        if isinstance(data, list):
            data = {"collections": data}   # ไฟล์ collections.json ตรงๆ (รูปแบบเก่า/ใหม่)
        result = convert_import(data)
        fmt = result["format"]
        logger.info("รูปแบบไฟล์ import: {} ({})", fmt, path)
        if fmt == "unknown":
            logger.warning("import ล้มเหลว: ไม่รู้จักรูปแบบไฟล์ (format={}): {}", fmt, path)
            messagebox.showerror("Import", "ไม่รู้จักรูปแบบไฟล์นี้\n\nรูปแบบที่รองรับ:\n"
                                 "• ไฟล์ Export ของ PyMan\n"
                                 "• Postman Collection v2.0 / v2.1\n"
                                 "• Postman Environment")
            return
        cols, envs, notes = result["collections"], result["environments"], result["notes"]
        n_reqs = sum(len(c["requests"]) for c in cols)
        if not cols and not envs:
            logger.warning("import: ไม่พบข้อมูลที่นำเข้าได้ (format={}): {} notes={}", fmt, path, notes)
            messagebox.showerror("Import", "ไม่พบ collection หรือ environment ที่นำเข้าได้ในไฟล์นี้"
                                 + ("\n\n" + "\n".join(f"• {n}" for n in notes) if notes else ""))
            return

        if cols:
            old_cols = list(self.collections)
            self.collections.extend(cols)
            if not save_json(COLLECTION_FILE, self.collections):
                self.collections[:] = old_cols   # คืนสถานะในหน่วยความจำให้ตรงกับไฟล์
                logger.error("import ล้มเหลว: บันทึก collections ไม่สำเร็จ (format={}): {}", fmt, path)
                messagebox.showerror("Import", "บันทึก collections ไม่สำเร็จ — ไม่ได้นำเข้าข้อมูลใดๆ\n"
                                     "(ดูรายละเอียดใน log)")
                return
            logger.info("import {} collection ({} request) จากไฟล์ (format={})", len(cols), n_reqs, fmt)
            self._refresh_sidebar()

        if envs:
            store = self.environments.setdefault("envs", {})
            old_envs = dict(store)
            renamed = 0
            for name, vals in envs.items():
                if fmt == "pyman":
                    store[name] = vals   # คงพฤติกรรมเดิม: ชื่อซ้ำเขียนทับ
                    continue
                new, n = name, 2
                while new in store:      # Postman: ห้ามเขียนทับ environment เดิมที่ชื่อซ้ำ
                    new = f"{name} ({n})"
                    n += 1
                renamed += new != name
                store[new] = vals
            if not save_json(ENV_FILE, self.environments):
                store.clear()
                store.update(old_envs)
                logger.error("import: บันทึก environments ไม่สำเร็จ (format={}): {}", fmt, path)
                messagebox.showerror("Import", ("นำเข้า collections แล้ว แต่" if cols else "")
                                     + "บันทึก environments ไม่สำเร็จ (ดูรายละเอียดใน log)")
                return
            if renamed:
                notes = notes + [f"environment ชื่อซ้ำ {renamed} รายการถูกตั้งชื่อใหม่ (เช่น \"ชื่อ (2)\")"]
            logger.info("import {} environment จากไฟล์ (format={})", len(envs), fmt)
            self._refresh_env_combo()

        self._refresh_sidebar()
        logger.info("import จากไฟล์ {} เสร็จสิ้น (format={}): {} collection, {} request, {} environment; notes={}",
                    path, fmt, len(cols), n_reqs, len(envs), notes)
        msg = f"นำเข้าแล้ว: {len(cols)} collection, {n_reqs} request, {len(envs)} environment"
        if notes:
            msg += "\n\nหมายเหตุ:\n" + "\n".join(f"• {n}" for n in notes)
        messagebox.showinfo("Import สำเร็จ", msg)

    def _ask_string(self, title, prompt, width=44, parent=None):
        win = ctk.CTkToplevel(parent or self)
        win.title(title)
        win.transient(parent or self)
        # หน้าต่างกว้างพอกับช่องกรอก (เดิม 420px ตายตัว ช่อง Import cURL กว้าง 560px จึงล้นขอบ)
        win.geometry(f"{max(420, width * 8 + 40)}x180")
        win.after(200, lambda: win.lift() if win.winfo_exists() else None)
        win.after(250, lambda: win.grab_set() if win.winfo_exists() else None)
        ctk.CTkLabel(win, text=prompt, text_color=C("muted")).pack(anchor="w", padx=20, pady=(18, 6))
        e = ctk.CTkEntry(win, width=width * 8, height=34)
        e.pack(padx=20)
        e.focus()
        result = {"value": None}

        def ok():
            result["value"] = e.get().strip()
            win.destroy()
        e.bind("<Return>", lambda ev: ok())
        e.bind("<Escape>", lambda ev: win.destroy())
        ctk.CTkButton(win, text="ตกลง", command=ok, width=110, height=34).pack(pady=16)
        self.wait_window(win)
        return result["value"]

    def report_callback_exception(self, exc, val, tb):
        """exception ใน Tk callback — เดิมไปลง stderr ซึ่งมองไม่เห็นใน .app/.exe แบบ windowed
        ส่งเข้า log พร้อม traceback แทน (ห้าม raise ซ้ำ ไม่งั้นจะวนกลับมาที่นี่)"""
        try:
            logger.opt(exception=(exc, val, tb)).error("เกิดข้อผิดพลาดใน Tk callback: {}", val)
        except Exception:
            try:
                sys.stderr.write(f"report_callback_exception: {exc.__name__}: {val}\n")
            except Exception:
                pass

    def _on_close(self):
        logger.info("ปิดโปรแกรม {} — ตัดการเชื่อมต่อค้างทั้งหมด", Program_Name)
        self._disconnect_all(silent=True)
        self.destroy()


if __name__ == "__main__":
    try:
        app = PyManApp()
        app.mainloop()
    except Exception as e:
        logger.exception("โปรแกรมหยุดทำงานผิดปกติ: {}", e)
        raise
