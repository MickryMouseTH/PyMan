# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

PyMan is a desktop API client (`pyman.py` + `LogLibrary.py`) that clones the core of Postman, running entirely locally with no login. The UI is built with **customtkinter** (`ctk`). All UI text and log messages are in Thai.

## Commands

- **Run:** `./Run.sh` (checks/installs deps into `--user`, then runs) or `python3 pyman.py`
- **Build Windows .exe:** `build.bat` (installs deps + PyInstaller, produces `dist\PyMan.exe` via `--onefile --windowed`). It uses `--collect-all customtkinter` (required — CTk ships theme JSON that must be bundled) and `--add-data "AppLogo.png;."`. Because LogLibrary uses `script_dir` = the executable's dir when frozen, config/log/`.key` land next to the .exe.
- **Dependencies:** `requests`, `loguru`, `customtkinter`, `pillow` (required — Pillow backs `CTkImage`); `cryptography` (optional, only for secret encryption in LogLibrary). No `requirements.txt` — deps are handled by `Run.sh`/`build.bat`.
- **Syntax check:** `python3 -c "import ast; ast.parse(open('pyman.py').read())"`
- **No test suite exists.** The GUI needs a display; on a machine with one, `import pyman` then `PyManApp()` works headlessly-ish for logic tests. Pure formatting helpers (`format_json`, `format_xml`, `detect_format`, `format_fields`, `flatten_json`, `unwrap_embedded_json`, etc.) are module-level and testable without any `Tk()`. Module import runs `Load_Config`/`Loguru_Logging` but not `Tk()`.

## Architecture

**Two files, one dependency direction:** `pyman.py` imports `LogLibrary.py`. `LogLibrary.py` is a provided, self-contained logging/config library — treat it as a stable dependency and avoid modifying it.

**Logging is wired at module import time**, before any class is defined:
```python
config = Load_Config(default_config, "PyMan")
logger = Loguru_Logging(config, Program_Name, Program_Version)
```
Every user action (send, save, load, delete, rename, env change, import/export, script runs, errors) is expected to log through this `logger`. Use loguru's `{}` brace formatting (`logger.info("x={}", val)`), not f-strings, and `logger.exception(...)` in except blocks.

**Two distinct storage locations — do not conflate them:**
- **LogLibrary-managed** (next to the source files, via `script_dir`): `PyMan_config.json`, `PyMan.key`, and `logs/PyMan.log` (multi-process-safe sink, daily + size rotation, zips old logs, 90-day retention). Any `default_config` key containing "pass" is auto-encrypted on disk.
- **App data** (`~/.pyman/`): `collections.json`, `history.json`, `environments.json`, `settings.json` (theme choice), read/written via the module-level `load_json`/`save_json` helpers.

**Threading model:** `send_request()` spawns a daemon thread running `_do_send()`; all UI updates from that thread must go through `self.after(0, ...)`. Never touch Tk widgets directly from the worker thread.

**Collections are a nested tree** (Postman-style): `[{"name", "requests": [<request dict>, ...]}, ...]`. `_migrate_collections()` upgrades the old flat format (a bare list of request dicts) into a single "My Collection" and runs on both load and import — preserve this when changing the collection schema. The sidebar `Treeview` encodes identity in each row's `values`: `("collection", ci)`, `("req", ci, ri)`, or `("hist", i)`; `_selected_item()` parses these back into typed tuples that every load/delete/rename handler dispatches on.

**Variable substitution:** `_resolve_vars()` replaces `{{name}}` tokens from the active environment and is applied to URL, params, headers, auth, and body just before sending.

**Scripts (`pm` object):** Pre-request and Test scripts are user Python run via `exec()` with a `PM` instance exposing `pm.environment.get/set`, `pm.response` (a `PMResponse`), and `pm.test(name, condition)`. This is deliberately unsandboxed — it's a local dev tool.

A saved request dict carries: `method, url, params, headers, auth_type, auth, body_type, body_raw, body_form, pre_script, test_script` (plus `name` inside collections). Add new request fields in `_current_request()` and `_apply_request()` together.

**Body/response formatting (module-level, pure functions):** `detect_format()` sniffs the actual content first (`{`/`[` → json, `<` → xml) and only falls back to `Content-Type` — servers frequently mislabel JSON as `text/html`, so content wins. `format_json`/`format_xml` (+ `minify_*`) pretty-print with `ensure_ascii=False` so Thai renders natively instead of `\uXXXX`. `unwrap_embedded_json()` recursively converts a string value that is itself JSON **or XML** into a real object (common SOAP/backend pattern: `{"response": "<soap…>"}` or `{"response": "{\"x\":1}"}`); XML becomes an object via `parse_xml_obj`/`xml_to_obj`, which strip namespaces (`{ns}Tag` → `Tag`). `format_json_deep()` applies unwrapping for the response Pretty view, so embedded SOAP shows as nested JSON.

**Response Body has three view modes** (`resp_view_mode`: Pretty / Fields / Raw), rendered by `_render_resp_body()` from the stored `_last_resp_text`/`_last_resp_ctype` (so switching modes never re-requests). "Fields" (`format_fields` → `response_to_object` → `flatten_json`) flattens everything into aligned `dotted.path = value` lines. Paths are cleaned by `_shorten_path`: namespaces stripped and **immediately-repeated path blocks collapsed** (`_collapse_repeats`) — critical for SOAP where a `…Result` element re-embeds another full Envelope, which would otherwise double the path. This is the primary human-readable view for Thai ALPR/customer payloads.

**`CodeText` widget** (a `ctk.CTkFrame`) replaces plain text for the request body and response body: a line-number gutter (`tk.Text`) + a `CTkScrollbar` + regex syntax highlighting (`highlight("json"|"xml")`) on an inner `tk.Text`. It remembers `_last_kind` so `apply_theme()` can re-highlight after a theme switch. It delegates `get`/`delete`/`insert` to the inner `tk.Text`, so call sites use it like a Text widget.

**UI toolkit & theming:** The app is `ctk.CTk`; most controls are CTk widgets. Two exceptions have no CTk equivalent and stay classic: the sidebar `ttk.Treeview` and the two split panes (`tk.PanedWindow`). `THEMES` (module-level) holds `light`/`dark` palettes for the `CodeText` colors, syntax tags, Treeview, and pane background. `apply_theme(name)` calls `ctk.set_appearance_mode(name)` (which recolors all CTk widgets and `CTkTextbox` areas automatically), then manually restyles the Treeview (via `clam` ttk style), the `PanedWindow` backgrounds, and every `CodeText` in `self._code_widgets`. A new `CodeText` must be appended to `self._code_widgets`; new `CTkTextbox`es need nothing (they auto-follow appearance mode). Theme choice persists in `settings.json`.

**App logo:** `LOGO_PATH` is resolved by `_find_logo()`, which checks `sys._MEIPASS` first (PyInstaller onefile extracts `--add-data` assets there) then the exe/source dir. `_set_app_logo()` sets the window icon via `iconphoto`; `_add_logo_widget()` shows it in the top bar via `CTkImage`. Both are best-effort and log-and-skip on failure.

**Layout-independent clipboard shortcuts:** `_setup_clipboard_shortcuts()` binds `<Control-KeyPress>`/`<Command-KeyPress>` and dispatches on **`event.keycode`** (physical key), not keysym — this is deliberate so Ctrl/Cmd+C/V/X/A work even under a Thai (non-Latin) keyboard layout, where keysym-based bindings silently break. Keycode maps are per windowing system (`aqua`/`win32`/`x11`).

## Note

A Codex config exists at `~/.codex/config.toml`. To import its user-level items (MCP servers, commands, etc.) into Claude Code, reply `/import` to see what's importable, then `/import --yes=<digest>` to apply.
