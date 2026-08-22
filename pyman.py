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
  - บันทึก log ทุกขั้นตอนด้วย LogLibrary (loguru)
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

# ----------------------- ตั้งค่า Logging ด้วย LogLibrary -----------------------
from LogLibrary import Load_Config, Loguru_Logging

Program_Name = "PyMan"
Program_Version = "1.3.0"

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

config = Load_Config(default_config, Program_Name)
logger = Loguru_Logging(config, Program_Name, Program_Version)

APP_DIR = os.path.join(os.path.expanduser("~"), ".pyman")
HISTORY_FILE = os.path.join(APP_DIR, "history.json")
COLLECTION_FILE = os.path.join(APP_DIR, "collections.json")
ENV_FILE = os.path.join(APP_DIR, "environments.json")
SETTINGS_FILE = os.path.join(APP_DIR, "settings.json")

HTTP_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
MONO = ("Menlo", 13)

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

# ---------- ชุดสีสำหรับ CodeText / Treeview / syntax (ให้เข้ากับ CTk) ----------
THEMES = {
    "light": {
        "text_bg": "#ffffff", "text_fg": "#24292e",
        "gutter_bg": "#eef0f2", "gutter_fg": "#9aa0a6",
        "select_bg": "#cfe4ff", "insert": "#24292e",
        "tree_bg": "#f0f1f3", "tree_fg": "#24292e", "tree_sel": "#3b8ed0",
        "panel": "#dbdbdb",
        "syntax": {
            "json_key": "#a11", "json_str": "#087f23", "json_num": "#005cc5",
            "json_kw": "#aa0d91", "json_punct": "#6a737d",
            "xml_tag": "#22863a", "xml_attr": "#6f42c1", "xml_str": "#032f62",
        },
    },
    "dark": {
        "text_bg": "#1d1e20", "text_fg": "#d4d4d4",
        "gutter_bg": "#252629", "gutter_fg": "#6e7681",
        "select_bg": "#2f5b87", "insert": "#d4d4d4",
        "tree_bg": "#2b2b2b", "tree_fg": "#dcdcdc", "tree_sel": "#1f6aa5",
        "panel": "#2b2b2b",
        "syntax": {
            "json_key": "#9cdcfe", "json_str": "#ce9178", "json_num": "#b5cea8",
            "json_kw": "#569cd6", "json_punct": "#808080",
            "xml_tag": "#569cd6", "xml_attr": "#9cdcfe", "xml_str": "#ce9178",
        },
    },
}


# ---------- helper สำหรับเก็บไฟล์ ----------

def ensure_dir():
    os.makedirs(APP_DIR, exist_ok=True)


def load_json(path, default):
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
        return default


def save_json(path, data):
    ensure_dir()
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        logger.debug("บันทึกไฟล์สำเร็จ: {}", path)
    except Exception as e:
        logger.exception("บันทึกไฟล์ {} ไม่สำเร็จ: {}", path, e)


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
    if s[:1] in "{[":
        return "json"
    if s[:1] == "<":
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
        if s[:1] in "{[" and s[-1:] in "}]":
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
    if isinstance(obj, dict):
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


# ---------- ตารางคีย์-ค่าที่แก้ไขได้ (customtkinter) ----------

class KeyValueTable(ctk.CTkScrollableFrame):
    """ตาราง key/value จัดด้วย grid เดียวกันทั้งหัวคอลัมน์และแถว
    (หัว 'Key'/'Value' ตรงแนวช่องกรอกเสมอ) พื้นหลังโปร่งใสกลืนกับแท็บ"""

    def __init__(self, master, columns=("Key", "Value"), **kw):
        # ใช้สีพื้นเดียวกับ CTkTabview (['gray86','gray17']) จึงกลืนกับแท็บ
        # และ label หัวคอลัมน์แสดงผลถูกต้อง (ถ้าใช้ transparent จะเกิดกล่องเข้มผิดธีม)
        super().__init__(master, corner_radius=0, **kw)
        self.rows = []

        self.grid_columnconfigure(1, weight=1, uniform="kv")
        self.grid_columnconfigure(2, weight=2, uniform="kv")

        ctk.CTkLabel(self, text="", width=26).grid(row=0, column=0)
        ctk.CTkLabel(self, text=columns[0], anchor="w").grid(row=0, column=1, sticky="w", padx=6, pady=(2, 4))
        ctk.CTkLabel(self, text=columns[1], anchor="w").grid(row=0, column=2, sticky="w", padx=6, pady=(2, 4))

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
        del_btn = ctk.CTkButton(self, text="✕", width=28, fg_color="transparent",
                                hover_color=("#d0d0d0", "#3a3a3a"), text_color=("gray40", "gray70"),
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

    def __init__(self, master, wrap="none", height=None, palette=None, **kw):
        super().__init__(master, fg_color="transparent", **kw)
        self._palette = palette or THEMES["dark"]
        self._last_kind = ""

        self.linenumbers = tk.Text(self, width=4, padx=4, takefocus=0, border=0,
                                   font=MONO, wrap="none", state="disabled", cursor="arrow",
                                   highlightthickness=0)
        self.linenumbers.pack(side="left", fill="y")

        self._yscroll = ctk.CTkScrollbar(self, command=self._on_scrollbar)
        self._yscroll.pack(side="right", fill="y")

        opts = dict(wrap=wrap, font=MONO, undo=True, border=0, highlightthickness=0)
        if height:
            opts["height"] = height
        self.text = tk.Text(self, **opts, **kw)
        self.text.pack(side="left", fill="both", expand=True)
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
        self.linenumbers.insert("1.0", nums)
        self.linenumbers.config(state="disabled")
        self.linenumbers.yview_moveto(self.text.yview()[0])

    def apply_theme(self, palette):
        self._palette = palette
        self.text.config(background=palette["text_bg"], foreground=palette["text_fg"],
                         insertbackground=palette["insert"], selectbackground=palette["select_bg"])
        self.linenumbers.config(background=palette["gutter_bg"], foreground=palette["gutter_fg"])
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
        super().__init__()

        ensure_dir()
        self.history = load_json(HISTORY_FILE, [])
        self.collections = self._migrate_collections(load_json(COLLECTION_FILE, []))
        self.environments = load_json(ENV_FILE, {"active": "No Environment", "envs": {}})
        self.settings = load_json(SETTINGS_FILE, {})
        self.theme_name = self.settings.get("theme", str(config.get("Theme", "dark")))
        if self.theme_name not in THEMES:
            self.theme_name = "dark"

        ctk.set_appearance_mode(self.theme_name)
        ctk.set_default_color_theme("blue")

        self.title(f"{Program_Name} v{Program_Version} — API Client (ไม่ต้อง login)")
        self.geometry("1240x860")
        self.minsize(960, 660)
        self._set_app_logo()

        logger.info("เริ่มต้น GUI (customtkinter, theme={})", self.theme_name)

        self.verify_ssl = tk.BooleanVar(value=bool(config.get("Verify_SSL", 1)))
        self.follow_redirects = tk.BooleanVar(value=bool(config.get("Follow_Redirects", 1)))
        self.timeout_var = tk.StringVar(value=str(config.get("Default_Timeout", 60)))
        self.method_var = tk.StringVar(value="GET")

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
            self._logo_ctk = ctk.CTkImage(light_image=img, dark_image=img, size=(26, 26))
            ctk.CTkLabel(parent, image=self._logo_ctk, text="").pack(side="left", padx=(8, 4))
        except Exception as e:
            logger.debug("แสดงโลโก้บนแถบบนไม่สำเร็จ (ข้ามได้): {}", e)

    # ---------------- UI ----------------
    def _build_ui(self):
        topbar = ctk.CTkFrame(self)
        topbar.pack(fill="x", padx=10, pady=(10, 0))
        self._add_logo_widget(topbar)
        ctk.CTkLabel(topbar, text="Environment:").pack(side="left", padx=(8, 4))
        self.env_var = tk.StringVar(value="No Environment")
        self.env_menu = ctk.CTkOptionMenu(topbar, variable=self.env_var, width=190,
                                          values=["No Environment"], command=self._on_env_change)
        self.env_menu.pack(side="left", padx=4)
        ctk.CTkButton(topbar, text="จัดการ Env…", width=90, command=self._manage_env).pack(side="left", padx=4)

        ctk.CTkButton(topbar, text="Export", width=70, command=self._export_collections).pack(side="right", padx=(4, 8))
        ctk.CTkButton(topbar, text="Import", width=70, command=self._import_collections).pack(side="right", padx=4)
        self.theme_menu = ctk.CTkOptionMenu(topbar, width=120, values=["สว่าง (Light)", "มืด (Dark)"],
                                            command=self._on_theme_change)
        self.theme_menu.set("มืด (Dark)" if self.theme_name == "dark" else "สว่าง (Light)")
        self.theme_menu.pack(side="right", padx=4)
        ctk.CTkLabel(topbar, text="Theme:").pack(side="right", padx=(8, 2))
        ctk.CTkCheckBox(topbar, text="Verify SSL", variable=self.verify_ssl, width=90).pack(side="right", padx=6)
        ctk.CTkCheckBox(topbar, text="Follow Redirect", variable=self.follow_redirects, width=90).pack(side="right", padx=6)
        ctk.CTkEntry(topbar, textvariable=self.timeout_var, width=50).pack(side="right", padx=(2, 6))
        ctk.CTkLabel(topbar, text="Timeout(s):").pack(side="right")

        main = ctk.CTkFrame(self, fg_color="transparent")
        main.pack(fill="both", expand=True, padx=10, pady=10)

        # ===== ซ้าย: sidebar (ล็อกความกว้างคงที่) =====
        left = ctk.CTkFrame(main, width=300)
        left.pack(side="left", fill="y", padx=(0, 8))
        left.pack_propagate(False)

        col_bar = ctk.CTkFrame(left, fg_color="transparent")
        col_bar.pack(fill="x", pady=(6, 2), padx=6)
        ctk.CTkButton(col_bar, text="+ Collection", command=self._new_collection).pack(side="left", expand=True, fill="x", padx=2)
        ctk.CTkButton(col_bar, text="เปลี่ยนชื่อ", command=self._rename_selected).pack(side="left", expand=True, fill="x", padx=2)

        tree_wrap = ctk.CTkFrame(left)
        tree_wrap.pack(fill="both", expand=True, padx=6, pady=2)
        self.tree = ttk.Treeview(tree_wrap, show="tree", selectmode="browse")
        self.tree.pack(fill="both", expand=True, side="left")
        tsb = ctk.CTkScrollbar(tree_wrap, command=self.tree.yview)
        tsb.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=tsb.set)
        self.tree.bind("<Double-1>", lambda e: self._load_selected())
        self.tree.bind("<Button-2>", self._tree_context_menu)
        self.tree.bind("<Button-3>", self._tree_context_menu)

        btns = ctk.CTkFrame(left, fg_color="transparent")
        btns.pack(fill="x", pady=6, padx=6)
        ctk.CTkButton(btns, text="โหลด", command=self._load_selected).pack(side="left", expand=True, fill="x", padx=2)
        ctk.CTkButton(btns, text="ลบ", command=self._delete_selected).pack(side="left", expand=True, fill="x", padx=2)
        ctk.CTkButton(btns, text="ล้าง History", command=self._clear_history).pack(side="left", expand=True, fill="x", padx=2)

        # ===== ขวา =====
        right = ctk.CTkFrame(main)
        right.pack(side="left", fill="both", expand=True)

        urlbar = ctk.CTkFrame(right, fg_color="transparent")
        urlbar.pack(fill="x", pady=(8, 6), padx=6)
        self._urlbar = urlbar
        self._right_frame = right
        self.protocol_var = tk.StringVar(value="HTTP")
        ctk.CTkOptionMenu(urlbar, variable=self.protocol_var, width=110,
                          values=["HTTP", "WebSocket", "gRPC", "RabbitMQ", "MQTT"],
                          command=self._on_protocol_change).pack(side="left", padx=(0, 4))
        self.method_menu = ctk.CTkOptionMenu(urlbar, variable=self.method_var, values=HTTP_METHODS, width=100)
        self.method_menu.pack(side="left")
        self.url_entry = ctk.CTkEntry(urlbar, font=("TkDefaultFont", 13))
        self.url_entry.insert(0, "https://httpbin.org/get")
        self.url_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.url_entry.bind("<Return>", lambda e: self.send_request())
        self.send_btn = ctk.CTkButton(urlbar, text="Send", width=80, command=self.send_request)
        self.send_btn.pack(side="left")
        # ปุ่มฝั่ง "ตัวรับ" — เปลี่ยนหน้าที่ตามโปรโตคอล (WS: ส่งข้อความ / AMQP: Consume / MQTT: Subscribe)
        self.aux_btn = ctk.CTkButton(urlbar, text="", width=110, command=self._on_aux_action)
        ctk.CTkButton(urlbar, text="บันทึก", width=64, command=self._save_to_collection).pack(side="left", padx=(6, 0))
        ctk.CTkButton(urlbar, text="Copy cURL", width=84, command=self._copy_as_curl).pack(side="left", padx=(6, 0))
        ctk.CTkButton(urlbar, text="Import cURL", width=90, command=self._import_curl).pack(side="left", padx=(6, 0))

        self._build_protocol_bars(right)

        vpaned = tk.PanedWindow(right, orient="vertical", sashwidth=6, bd=0)
        vpaned.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self._v_paned = vpaned

        # --- request tabs ---
        req_frame = ctk.CTkFrame(vpaned)
        vpaned.add(req_frame, stretch="always", height=320)
        self.req_tabs = ctk.CTkTabview(req_frame)
        self.req_tabs.pack(fill="both", expand=True, padx=4, pady=4)
        for name in ["Params", "Authorization", "Headers", "Body", "Scripts"]:
            self.req_tabs.add(name)

        self.params_table = KeyValueTable(self.req_tabs.tab("Params"))
        self.params_table.pack(fill="both", expand=True)

        self._build_auth_tab(self.req_tabs.tab("Authorization"))

        self.headers_table = KeyValueTable(self.req_tabs.tab("Headers"))
        self.headers_table.pack(fill="both", expand=True)

        self._build_body_tab(self.req_tabs.tab("Body"))
        self._build_scripts_tab(self.req_tabs.tab("Scripts"))

        # --- response ---
        resp_frame = ctk.CTkFrame(vpaned)
        vpaned.add(resp_frame, stretch="always")

        status_bar = ctk.CTkFrame(resp_frame, fg_color="transparent")
        status_bar.pack(fill="x", pady=(6, 2), padx=6)
        self.status_label = ctk.CTkLabel(status_bar, text="พร้อมส่ง request", text_color="gray")
        self.status_label.pack(side="left")
        self.time_label = ctk.CTkLabel(status_bar, text="")
        self.time_label.pack(side="left", padx=12)
        self.size_label = ctk.CTkLabel(status_bar, text="")
        self.size_label.pack(side="left")
        ctk.CTkButton(status_bar, text="Save Body…", width=90, command=self._save_response_body).pack(side="right")

        self.resp_tabs = ctk.CTkTabview(resp_frame)
        self.resp_tabs.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        for name in ["Body", "Headers", "Cookies", "Test Results"]:
            self.resp_tabs.add(name)

        body_tab = self.resp_tabs.tab("Body")
        body_toolbar = ctk.CTkFrame(body_tab, fg_color="transparent")
        body_toolbar.pack(fill="x")
        self.resp_view_mode = tk.StringVar(value="Pretty")
        ctk.CTkRadioButton(body_toolbar, text="Pretty", value="Pretty", variable=self.resp_view_mode,
                           command=self._render_resp_body).pack(side="left", padx=4)
        ctk.CTkRadioButton(body_toolbar, text="แยกฟิลด์ (Fields)", value="Fields", variable=self.resp_view_mode,
                           command=self._render_resp_body).pack(side="left", padx=4)
        ctk.CTkRadioButton(body_toolbar, text="Raw", value="Raw", variable=self.resp_view_mode,
                           command=self._render_resp_body).pack(side="left", padx=4)
        self.resp_fmt_label = ctk.CTkLabel(body_toolbar, text="", text_color="gray")
        self.resp_fmt_label.pack(side="left", padx=8)

        self.resp_body = CodeText(body_tab, wrap="none", palette=THEMES[self.theme_name])
        self.resp_body.pack(fill="both", expand=True, pady=(4, 0))
        self._code_widgets.append(self.resp_body)
        self._last_resp_text = ""
        self._last_resp_ctype = ""

        self.resp_headers = ctk.CTkTextbox(self.resp_tabs.tab("Headers"), font=MONO, wrap="word")
        self.resp_headers.pack(fill="both", expand=True)
        self.resp_cookies = ctk.CTkTextbox(self.resp_tabs.tab("Cookies"), font=MONO, wrap="word")
        self.resp_cookies.pack(fill="both", expand=True)
        self.resp_tests = ctk.CTkTextbox(self.resp_tabs.tab("Test Results"), font=MONO, wrap="word")
        self.resp_tests.pack(fill="both", expand=True)

    def _build_auth_tab(self, parent):
        top = ctk.CTkFrame(parent, fg_color="transparent")
        top.pack(fill="x", pady=8, padx=6)
        ctk.CTkLabel(top, text="Type:").pack(side="left")
        self.auth_type = tk.StringVar(value="No Auth")
        ctk.CTkOptionMenu(top, variable=self.auth_type, width=170,
                          values=["No Auth", "Bearer Token", "Basic Auth", "API Key"],
                          command=lambda v: self._render_auth_fields()).pack(side="left", padx=6)
        self.auth_fields = ctk.CTkFrame(parent, fg_color="transparent")
        self.auth_fields.pack(fill="x", padx=6, pady=6)
        self.auth_vars = {}
        self._render_auth_fields()

    def _render_auth_fields(self):
        for w in self.auth_fields.winfo_children():
            w.destroy()
        self.auth_vars = {}
        t = self.auth_type.get()

        def field(label, key, show=None):
            row = ctk.CTkFrame(self.auth_fields, fg_color="transparent")
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text=label, width=110, anchor="w").pack(side="left")
            var = tk.StringVar()
            ctk.CTkEntry(row, textvariable=var, show=show).pack(side="left", fill="x", expand=True)
            self.auth_vars[key] = var

        if t == "Bearer Token":
            field("Token", "token")
        elif t == "Basic Auth":
            field("Username", "username")
            field("Password", "password", show="•")
        elif t == "API Key":
            field("Key", "key")
            field("Value", "value")
            row = ctk.CTkFrame(self.auth_fields, fg_color="transparent")
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text="Add to", width=110, anchor="w").pack(side="left")
            self.auth_vars["add_to"] = tk.StringVar(value="Header")
            ctk.CTkOptionMenu(row, variable=self.auth_vars["add_to"], width=140,
                              values=["Header", "Query Params"]).pack(side="left")

    def _build_body_tab(self, parent):
        top = ctk.CTkFrame(parent, fg_color="transparent")
        top.pack(fill="x", pady=4, padx=4)
        self.body_type = tk.StringVar(value="none")
        for label in ["none", "raw (JSON)", "raw (XML)", "raw (Text)", "SOAP", "GraphQL",
                      "form-data", "x-www-form-urlencoded"]:
            ctk.CTkRadioButton(top, text=label, value=label, variable=self.body_type,
                               command=self._render_body, width=54).pack(side="left", padx=3)
        ctk.CTkButton(top, text="Beautify", width=80, command=self._beautify_body).pack(side="right", padx=2)
        ctk.CTkButton(top, text="Minify", width=70, command=self._minify_body).pack(side="right", padx=2)

        # แถบตั้งค่า SOAP (แสดงเฉพาะเมื่อเลือก body แบบ SOAP)
        self.soap_bar = ctk.CTkFrame(parent, fg_color="transparent")
        ctk.CTkLabel(self.soap_bar, text="Version:").pack(side="left", padx=(4, 2))
        self.soap_version = tk.StringVar(value="SOAP 1.1")
        ctk.CTkOptionMenu(self.soap_bar, variable=self.soap_version, width=110,
                          values=["SOAP 1.1", "SOAP 1.2"]).pack(side="left", padx=2)
        ctk.CTkLabel(self.soap_bar, text="SOAPAction:").pack(side="left", padx=(10, 2))
        self.soap_action = tk.StringVar()
        ctk.CTkEntry(self.soap_bar, textvariable=self.soap_action,
                     placeholder_text="http://example.com/MethodName").pack(side="left", fill="x", expand=True, padx=2)
        ctk.CTkButton(self.soap_bar, text="ใส่ Template", width=100,
                      command=self._insert_soap_template).pack(side="left", padx=(6, 4))

        self.body_container = ctk.CTkFrame(parent, fg_color="transparent")
        self.body_container.pack(fill="both", expand=True, padx=4, pady=4)
        self.body_raw = CodeText(self.body_container, wrap="none", height=10, palette=THEMES[self.theme_name])
        self._code_widgets.append(self.body_raw)
        self.body_form = KeyValueTable(self.body_container)
        # ส่วนของ GraphQL: ป้าย Query/Variables + ช่อง variables (JSON)
        self.gql_query_label = ctk.CTkLabel(self.body_container, text="Query", anchor="w")
        self.gql_vars_label = ctk.CTkLabel(self.body_container, text="Variables (JSON)", anchor="w")
        self.gql_vars = CodeText(self.body_container, wrap="none", height=5, palette=THEMES[self.theme_name])
        self._code_widgets.append(self.gql_vars)
        self._render_body()

    def _render_body(self):
        for w in self.body_container.winfo_children():
            w.pack_forget()
        self.soap_bar.pack_forget()
        t = self.body_type.get()
        logger.debug("สลับ body type เป็น: {}", t)
        if t == "SOAP":
            self.soap_bar.pack(fill="x", padx=4, pady=(0, 2), before=self.body_container)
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
                     text_color="gray").pack(anchor="w", padx=6, pady=(4, 0))
        ctk.CTkLabel(parent, text="Pre-request Script (รันก่อนส่ง)", anchor="w").pack(fill="x", padx=6)
        self.pre_script = ctk.CTkTextbox(parent, font=MONO, height=110, wrap="none")
        self.pre_script.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        ctk.CTkLabel(parent, text="Tests (รันหลังได้ response)", anchor="w").pack(fill="x", padx=6)
        self.test_script = ctk.CTkTextbox(parent, font=MONO, height=110, wrap="none")
        self.test_script.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self.test_script.insert("1.0",
                                '# ตัวอย่าง:\n'
                                'pm.test("status 200", pm.response.code == 200)\n'
                                '# pm.test("มี field id", "id" in pm.response.json())\n')

    # ---------------- โปรโตคอล (WebSocket / gRPC / RabbitMQ / MQTT) ----------------
    def _build_protocol_bars(self, parent):
        """แถบตั้งค่าเฉพาะโปรโตคอล — แสดงใต้แถบ URL เมื่อเลือกโปรโตคอลนั้น"""
        # --- gRPC ---
        self.grpc_bar = ctk.CTkFrame(parent, fg_color="transparent")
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
        ctk.CTkButton(self.grpc_bar, text="โหลด Services", width=110,
                      command=self._grpc_load_services).pack(side="left", padx=4)
        self._grpc_services = {}

        # --- RabbitMQ ---
        self.amqp_bar = ctk.CTkFrame(parent, fg_color="transparent")
        ctk.CTkLabel(self.amqp_bar, text="Exchange:").pack(side="left", padx=(4, 2))
        self.amqp_exchange = tk.StringVar()
        ctk.CTkEntry(self.amqp_bar, textvariable=self.amqp_exchange, width=160,
                     placeholder_text="(ว่าง = default)").pack(side="left", padx=2)
        ctk.CTkLabel(self.amqp_bar, text="Routing Key / Queue:").pack(side="left", padx=(8, 2))
        self.amqp_routing = tk.StringVar()
        ctk.CTkEntry(self.amqp_bar, textvariable=self.amqp_routing, width=200,
                     placeholder_text="ชื่อ queue หรือ routing key").pack(side="left", padx=2)
        ctk.CTkLabel(self.amqp_bar, text="(URL: amqp://user:pass@host:5672/vhost)",
                     text_color="gray").pack(side="left", padx=8)

        # --- MQTT ---
        self.mqtt_bar = ctk.CTkFrame(parent, fg_color="transparent")
        ctk.CTkLabel(self.mqtt_bar, text="Topic:").pack(side="left", padx=(4, 2))
        self.mqtt_topic = tk.StringVar()
        ctk.CTkEntry(self.mqtt_bar, textvariable=self.mqtt_topic, width=260,
                     placeholder_text="เช่น sensors/temp").pack(side="left", padx=2)
        ctk.CTkLabel(self.mqtt_bar, text="QoS:").pack(side="left", padx=(8, 2))
        self.mqtt_qos = tk.StringVar(value="0")
        ctk.CTkOptionMenu(self.mqtt_bar, variable=self.mqtt_qos, values=["0", "1", "2"],
                          width=60).pack(side="left", padx=2)
        ctk.CTkLabel(self.mqtt_bar, text="(URL: mqtt://user:pass@host:1883)",
                     text_color="gray").pack(side="left", padx=8)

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
            self.aux_btn.pack(side="left", padx=(6, 0), after=self.send_btn)
        elif proto == "gRPC":
            self.method_menu.configure(state="disabled")
            self.send_btn.configure(text="Invoke")
            self.grpc_bar.pack(fill="x", padx=6, pady=(0, 4), after=self._urlbar)
        elif proto == "RabbitMQ":
            self.method_menu.configure(state="disabled")
            self.send_btn.configure(text="Publish")
            self.aux_btn.configure(text="เริ่มรับ (Consume)")
            self.aux_btn.pack(side="left", padx=(6, 0), after=self.send_btn)
            self.amqp_bar.pack(fill="x", padx=6, pady=(0, 4), after=self._urlbar)
        elif proto == "MQTT":
            self.method_menu.configure(state="disabled")
            self.send_btn.configure(text="Publish")
            self.aux_btn.configure(text="Subscribe")
            self.aux_btn.pack(side="left", padx=(6, 0), after=self.send_btn)
            self.mqtt_bar.pack(fill="x", padx=6, pady=(0, 4), after=self._urlbar)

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
        style.configure("Treeview", background=palette["tree_bg"], foreground=palette["tree_fg"],
                        fieldbackground=palette["tree_bg"], borderwidth=0, rowheight=24)
        style.map("Treeview", background=[("selected", palette["tree_sel"])],
                  foreground=[("selected", "#ffffff")])

        vp = getattr(self, "_v_paned", None)
        if vp is not None:
            try:
                vp.config(bg=palette["panel"])
            except tk.TclError:
                pass

        for cw in self._code_widgets:
            cw.apply_theme(palette)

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

    def _on_clip_shortcut(self, event):
        action = self._resolve_clip_action(event)
        if not action:
            return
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

    def _resolve_vars(self, text):
        if not text:
            return text
        active = self.environments.get("active", "No Environment")
        env = self.environments.get("envs", {}).get(active, {})
        for k, v in env.items():
            token = "{{" + k + "}}"
            if token in text:
                text = text.replace(token, str(v))
                logger.debug("แทนค่าตัวแปร '{}' จาก environment '{}'", k, active)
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
                              selectbackground=pal["tree_sel"], selectforeground="#ffffff")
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
        self.send_btn.configure(state="disabled", text="กำลังส่ง…")
        self.status_label.configure(text="กำลังส่ง request…", text_color="orange")
        threading.Thread(target=self._do_send, args=(snap,), daemon=True).start()

    def _collect_request_snapshot(self):
        """อ่านค่า widget ทุกช่องใน main thread คืนเป็น dict ธรรมดาสำหรับ worker"""
        try:
            timeout = float(self.timeout_var.get())
            if timeout <= 0:
                raise ValueError(f"timeout ต้องมากกว่า 0 (ได้ {timeout})")
        except ValueError:
            timeout = float(config.get("Default_Timeout", 60) or 60)
            logger.warning("ค่า timeout ไม่ถูกต้อง ใช้ค่าเริ่มต้น {} วินาที", timeout)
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

            data = jsonb = None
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
                data = {self._resolve_vars(k): self._resolve_vars(v) for k, v in snap["body_form"]}
            logger.debug("[{}] body type={} ({} bytes)", req_id, bt,
                         len(data) if isinstance(data, bytes) else "-")

            start = time.time()
            resp = requests.request(
                method, url,
                params=params or None,
                headers=headers or None,
                json=jsonb,
                data=data,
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
            self.after(0, lambda: self._show_error(f"Timeout ({snap['timeout']}s): {e}"))
        except requests.exceptions.SSLError as e:
            logger.error("[{}] SSL ผิดพลาด (ลองปิด Verify SSL ถ้าเป็น self-signed): {}", req_id, e)
            self.after(0, lambda: self._show_error(f"SSL Error: {e}"))
        except requests.exceptions.RequestException as e:
            logger.error("[{}] request ล้มเหลว: {}", req_id, e)
            self.after(0, lambda: self._show_error(str(e)))
        except Exception as e:
            logger.exception("[{}] ข้อผิดพลาดไม่คาดคิด: {}", req_id, e)
            self.after(0, lambda: self._show_error(f"{type(e).__name__}: {e}"))
        finally:
            self.after(0, lambda: self.send_btn.configure(state="normal", text="Send"))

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
        self.status_label.configure(text="WS: กำลังเชื่อมต่อ…", text_color="orange")

        app = websocket.WebSocketApp(
            url, header=headers or None,
            on_open=lambda ws: self.after(0, self._ws_on_open),
            on_message=lambda ws, m: self.after(0, lambda: self._ws_on_message(m)),
            on_error=lambda ws, e: self.after(0, lambda: self._ws_on_error(e)),
            on_close=lambda ws, c, m: self.after(0, lambda: self._ws_on_close(c, m)),
        )
        self._ws_app = app
        kwargs = {}
        if url.startswith("wss://") and not self.verify_ssl.get():
            import ssl
            kwargs["sslopt"] = {"cert_reqs": ssl.CERT_NONE}
            logger.warning("WebSocket: ปิดการตรวจสอบใบรับรอง SSL")
        threading.Thread(target=lambda: app.run_forever(**kwargs), daemon=True).start()
        self.send_btn.configure(text="Disconnect")

    def _ws_on_open(self):
        logger.info("WebSocket: เชื่อมต่อสำเร็จ")
        self._live_log("system", "เชื่อมต่อสำเร็จ — ส่งข้อความจากแท็บ Body ด้วยปุ่ม 'ส่งข้อความ'")
        self.status_label.configure(text="WS: CONNECTED", text_color="#3fb950")

    def _ws_on_message(self, message):
        logger.debug("WebSocket: ได้รับข้อความ ({} ตัวอักษร)", len(str(message)))
        self._live_log("in", str(message))

    def _ws_on_error(self, error):
        logger.error("WebSocket ผิดพลาด: {}", error)
        self._live_log("system", f"ผิดพลาด: {error}")
        self.status_label.configure(text="WS: ERROR", text_color="#f85149")

    def _ws_on_close(self, code, msg):
        logger.info("WebSocket: ปิดการเชื่อมต่อ (code={} msg={})", code, msg)
        self._live_log("system", f"ปิดการเชื่อมต่อ (code={code})")
        self.status_label.configure(text="WS: DISCONNECTED", text_color="gray")
        self._ws_app = None
        self.send_btn.configure(text="Connect")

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
        self.status_label.configure(text="gRPC: กำลังโหลด services…", text_color="orange")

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
                self.after(0, lambda: (self.status_label.configure(text="gRPC: โหลดไม่สำเร็จ", text_color="#f85149"),
                                       messagebox.showerror("gRPC", f"โหลด services ไม่สำเร็จ:\n{e}")))

        threading.Thread(target=worker, daemon=True).start()

    def _grpc_populate(self, services):
        self._grpc_services = services
        names = list(services.keys())
        self.grpc_service.configure(values=names or [""])
        if names:
            self.grpc_service.set(names[0])
            self._on_grpc_service_change(names[0])
        self.status_label.configure(text=f"gRPC: เจอ {len(names)} services", text_color="#3fb950")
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
            "timeout": float(self.timeout_var.get() or 60),
        }
        logger.info("gRPC: เรียก {}/{} ที่ {} (TLS={})", service, method, target, snap["tls"])
        self.send_btn.configure(state="disabled", text="กำลังส่ง…")
        self.status_label.configure(text="gRPC: กำลังส่ง…", text_color="orange")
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
                    self.status_label.configure(text=f"gRPC: OK ({count} msgs)", text_color="#3fb950"),
                    self.time_label.configure(text=f"⏱ {elapsed:.0f} ms")))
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
            self.after(0, lambda: self._show_error(f"gRPC {e.code()}\n{e.details()}"))
        except Exception as e:
            logger.exception("gRPC ผิดพลาด: {}", e)
            self.after(0, lambda: self._show_error(f"{type(e).__name__}: {e}"))
        finally:
            self.after(0, lambda: self.send_btn.configure(state="normal", text="Invoke"))

    def _show_grpc_response(self, json_text, meta_txt, elapsed):
        self.status_label.configure(text="gRPC: OK", text_color="#3fb950")
        self.time_label.configure(text=f"⏱ {elapsed:.0f} ms")
        self.size_label.configure(text=f"📦 {self._fmt_size(len(json_text.encode()))}")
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
        self.send_btn.configure(state="disabled", text="กำลังส่ง…")
        self.status_label.configure(text="RabbitMQ: กำลังส่ง…", text_color="orange")

        def worker():
            try:
                conn = pika.BlockingConnection(pika.URLParameters(url))
                ch = conn.channel()
                ch.basic_publish(exchange=exchange, routing_key=routing,
                                 body=body.encode("utf-8"))
                conn.close()
                logger.info("RabbitMQ: publish สำเร็จ")
                self.after(0, lambda: (
                    self.status_label.configure(text="RabbitMQ: Published ✓", text_color="#3fb950"),
                    self._live_log("out", f"[{exchange or 'default'}/{routing}] {body}")))
            except Exception as e:
                logger.exception("RabbitMQ: publish ไม่สำเร็จ: {}", e)
                self.after(0, lambda: self._show_error(f"RabbitMQ: {e}"))
            finally:
                self.after(0, lambda: self.send_btn.configure(state="normal", text="Publish"))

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

        def worker():
            try:
                conn = pika.BlockingConnection(pika.URLParameters(url))
                ch = conn.channel()
                self._amqp_consumer = (conn, ch)

                def on_msg(chx, mth, props, body):
                    text = body.decode("utf-8", errors="replace")
                    logger.debug("RabbitMQ: ได้รับข้อความ ({} bytes)", len(body))
                    self.after(0, lambda: self._live_log("in", f"[{mth.routing_key}] {text}"))

                ch.basic_consume(queue=queue, on_message_callback=on_msg, auto_ack=True)
                self.after(0, lambda: (
                    self.aux_btn.configure(text="หยุดรับ"),
                    self.status_label.configure(text=f"RabbitMQ: CONSUMING '{queue}'",
                                                text_color="#3fb950"),
                    self._live_log("system", "เชื่อมต่อสำเร็จ — กำลังรอรับข้อความ")))
                ch.start_consuming()
            except Exception as e:
                if self._amqp_consumer is not None:  # ไม่ใช่การหยุดโดยผู้ใช้
                    logger.exception("RabbitMQ: consume ผิดพลาด: {}", e)
                    self.after(0, lambda: self._live_log("system", f"ผิดพลาด: {e}"))
            finally:
                self._amqp_consumer = None
                self.after(0, lambda: (
                    self.aux_btn.configure(text="เริ่มรับ (Consume)"),
                    self.status_label.configure(text="RabbitMQ: หยุดรับแล้ว", text_color="gray")))
                logger.info("RabbitMQ: หยุด consume")

        threading.Thread(target=worker, daemon=True).start()

    def _amqp_stop_consume(self, silent=False):
        consumer = self._amqp_consumer
        if consumer is None:
            return
        conn, ch = consumer
        self._amqp_consumer = None  # ตั้งก่อนเพื่อบอก worker ว่าเป็นการหยุดโดยตั้งใจ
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
        self.send_btn.configure(state="disabled", text="กำลังส่ง…")
        self.status_label.configure(text="MQTT: กำลังส่ง…", text_color="orange")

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
                    self.status_label.configure(text="MQTT: Published ✓", text_color="#3fb950"),
                    self._live_log("out", f"[{topic}] {body}")))
            except Exception as e:
                logger.exception("MQTT: publish ไม่สำเร็จ: {}", e)
                self.after(0, lambda: self._show_error(f"MQTT: {e}"))
            finally:
                self.after(0, lambda: self.send_btn.configure(state="normal", text="Publish"))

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
            logger.info("MQTT: เชื่อมต่อสำเร็จ (rc={}) — subscribe '{}'", reason_code, topic)
            client.subscribe(topic, qos=qos)
            self.after(0, lambda: (
                self.aux_btn.configure(text="Unsubscribe"),
                self.status_label.configure(text=f"MQTT: SUBSCRIBED '{topic}'", text_color="#3fb950"),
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
            self.status_label.configure(text="MQTT: ERROR", text_color="#f85149")

    def _mqtt_stop_subscribe(self, silent=False):
        client = self._mqtt_client
        if client is None:
            return
        self._mqtt_client = None
        try:
            client.loop_stop()
            client.disconnect()
        except Exception as e:
            logger.debug("MQTT stop error (ข้ามได้): {}", e)
        self.aux_btn.configure(text="Subscribe")
        self.status_label.configure(text="MQTT: หยุดรับแล้ว", text_color="gray")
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
        color = "#3fb950" if resp.status_code < 400 else "#f85149"
        self.status_label.configure(text=f"{resp.status_code} {resp.reason}", text_color=color)
        self.time_label.configure(text=f"⏱ {elapsed:.0f} ms")
        self.size_label.configure(text=f"📦 {self._fmt_size(len(resp.content))}")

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
        self.status_label.configure(text="Error", text_color="#f85149")
        self.time_label.configure(text="")
        self.size_label.configure(text="")
        self.resp_fmt_label.configure(text="")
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
        method = self.method_var.get()
        url = self.url_entry.get().strip()
        parts = [f"curl -X {method} {shlex.quote(url)}"]
        for k, v in self.headers_table.get_pairs():
            parts.append(f"-H {shlex.quote(f'{k}: {v}')}")
        headers, params = {}, []
        self._apply_auth(headers, params, self.auth_type.get(),
                         {k: v.get() for k, v in self.auth_vars.items()})
        for k, v in headers.items():
            parts.append(f"-H {shlex.quote(f'{k}: {v}')}")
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
                parts.append(f"-d {shlex.quote(body)}")
        elif bt in ("form-data", "x-www-form-urlencoded"):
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

    def _parse_curl(self, text):
        tokens = shlex.split(text.replace("\\\n", " "))
        if tokens and tokens[0] == "curl":
            tokens = tokens[1:]
        method, url, headers, body = "GET", "", [], None
        i = 0
        while i < len(tokens):
            t = tokens[i]
            if t in ("-X", "--request"):
                method = tokens[i + 1]; i += 2; continue
            if t in ("-H", "--header"):
                headers.append(tokens[i + 1]); i += 2; continue
            if t in ("-d", "--data", "--data-raw", "--data-urlencode", "--data-binary"):
                body = tokens[i + 1]; i += 2
                if method == "GET":
                    method = "POST"
                continue
            if t in ("-u", "--user"):
                i += 2; continue
            if t in ("--compressed", "-L", "--location", "-k", "--insecure"):
                i += 1; continue
            if not t.startswith("-"):
                url = t
            i += 1

        self.method_var.set(method.upper())
        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, url)
        hpairs = []
        for h in headers:
            if ":" in h:
                k, v = h.split(":", 1)
                hpairs.append({"key": k.strip(), "value": v.strip(), "enabled": True})
        self.headers_table.set_pairs(hpairs)
        if body is not None:
            self.body_type.set("raw (JSON)" if body.strip()[:1] in "{[" else "raw (Text)")
            self._render_body()
            self.body_raw.delete("1.0", "end")
            self.body_raw.insert("1.0", body)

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
        if not isinstance(data, list):
            return []
        if data and all(isinstance(c, dict) and "requests" in c for c in data):
            return data
        if data:
            logger.info("แปลงข้อมูล collection เก่า ({} request) เป็นรูปแบบใหม่", len(data))
            return [{"name": "My Collection", "requests": data}]
        return []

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
        win.geometry("400x230")
        win.after(200, win.lift)

        ctk.CTkLabel(win, text="ชื่อ Request:").pack(anchor="w", padx=14, pady=(14, 2))
        name_entry = ctk.CTkEntry(win, width=360)
        name_entry.insert(0, self.url_entry.get())
        name_entry.pack(padx=14)
        name_entry.focus()

        ctk.CTkLabel(win, text="บันทึกลง Collection:").pack(anchor="w", padx=14, pady=(12, 2))
        NEW_LABEL = "➕ สร้าง Collection ใหม่…"
        col_names = [c["name"] for c in self.collections]
        col_var = tk.StringVar(value=col_names[0] if col_names else NEW_LABEL)
        ctk.CTkOptionMenu(win, variable=col_var, width=360, values=col_names + [NEW_LABEL]).pack(padx=14)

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
                col = next(c for c in self.collections if c["name"] == target)
            req = self._current_request()
            req["name"] = req_name
            col.setdefault("requests", []).append(req)
            save_json(COLLECTION_FILE, self.collections)
            self._refresh_sidebar()
            logger.info("บันทึก request '{}' ลง Collection '{}'", req_name, col["name"])
            win.destroy()

        ctk.CTkButton(win, text="บันทึก", command=ok).pack(pady=16)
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
        self.tree.delete(*self.tree.get_children())
        for ci, col in enumerate(self.collections):
            reqs = col.get("requests", [])
            col_node = self.tree.insert("", "end", text=f"📁 {col.get('name','Collection')} ({len(reqs)})",
                                        open=True, values=("collection", ci))
            for ri, req in enumerate(reqs):
                label = f"{req.get('method','GET')}  {req.get('name', req.get('url',''))}"
                self.tree.insert(col_node, "end", text=label, values=("req", ci, ri))
        hist_root = self.tree.insert("", "end", text="🕘 History", open=True)
        for i, h in enumerate(self.history):
            label = f"{h.get('method','GET')}  {h.get('url','')[:40]}"
            self.tree.insert(hist_root, "end", text=label, values=("hist", i))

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
            self._apply_request(self.history[item[1]]["request"])
            logger.info("โหลด request จาก history: {}", self.history[item[1]].get("url", ""))

    def _apply_request(self, req):
        self.method_var.set(req.get("method", "GET"))
        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, req.get("url", ""))
        self.params_table.set_pairs(req.get("params", []))
        self.headers_table.set_pairs(req.get("headers", []))
        self.auth_type.set(req.get("auth_type", "No Auth"))
        self._render_auth_fields()
        for k, v in req.get("auth", {}).items():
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
            save_json(path, {"collections": self.collections, "environments": self.environments})
            logger.info("export collections/environments ไปที่ {}", path)
            messagebox.showinfo("สำเร็จ", f"บันทึกไปที่:\n{path}")

    def _import_collections(self):
        path = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if not path:
            return
        data = load_json(path, {})
        if not isinstance(data, dict):
            logger.warning("ไฟล์ import ไม่ใช่รูปแบบที่ถูกต้อง (root ต้องเป็น object): {}", path)
            messagebox.showerror("Import", "ไฟล์ไม่ใช่รูปแบบ export ของ PyMan")
            return
        if "collections" in data:
            imported = self._migrate_collections(data["collections"])
            self.collections.extend(imported)
            save_json(COLLECTION_FILE, self.collections)
            logger.info("import {} collection จากไฟล์", len(imported))
        envs = data.get("environments")
        if isinstance(envs, dict) and isinstance(envs.get("envs"), dict):
            self.environments.setdefault("envs", {}).update(envs["envs"])
            save_json(ENV_FILE, self.environments)
            self._refresh_env_combo()
            logger.info("import {} environment จากไฟล์", len(envs["envs"]))
        self._refresh_sidebar()
        logger.info("import จากไฟล์ {} เสร็จสิ้น", path)
        messagebox.showinfo("สำเร็จ", "Import เรียบร้อย")

    def _ask_string(self, title, prompt, width=44, parent=None):
        win = ctk.CTkToplevel(parent or self)
        win.title(title)
        win.transient(parent or self)
        win.geometry("420x170")
        win.after(200, lambda: win.lift() if win.winfo_exists() else None)
        win.after(250, lambda: win.grab_set() if win.winfo_exists() else None)
        ctk.CTkLabel(win, text=prompt).pack(padx=14, pady=(16, 6))
        e = ctk.CTkEntry(win, width=width * 8)
        e.pack(padx=14)
        e.focus()
        result = {"value": None}

        def ok():
            result["value"] = e.get().strip()
            win.destroy()
        e.bind("<Return>", lambda ev: ok())
        ctk.CTkButton(win, text="ตกลง", command=ok).pack(pady=14)
        self.wait_window(win)
        return result["value"]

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
