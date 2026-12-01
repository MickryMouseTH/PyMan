# AGENTS.md

This file provides guidance to Codex (claude.ai/code) when working with code in this repository.

## Overview

PyMan is a desktop API client (a single `pyman.py`) that clones the core of Postman (HTTP plus WebSocket / gRPC / RabbitMQ / MQTT), running entirely locally with no login. The UI is built with **customtkinter** (`ctk`). All UI text and log messages are in Thai.

## Commands

- **Run:** `./Run.sh` (checks/installs deps into `--user`, then runs) or `python3 pyman.py`
- **Build Windows .exe:** `build.bat` (native on Windows; produces `dist\windows\PyMan.exe` via `--onefile --windowed`, work dir `build\windows`, `.ico` generated from AppLogo.png with Pillow). It uses `--collect-all customtkinter` (required — CTk ships theme JSON that must be bundled) and `--add-data "AppLogo.png;."`.
- **Build macOS .app:** `./build_mac.sh` → `dist/PyMan.app` (`--windowed --onedir`, `.icns` via `sips`+`iconutil`, work dir `build/macos`). Uses the `.venv-build/` virtualenv; if no Python with working Tk is found it downloads one with `uv` into `.build-python/` (Homebrew's python3.15 has no `_tkinter`).
- **Build Ubuntu (x86_64):** `./build_linux.sh` → `dist/linux/PyMan` + `PyMan.desktop` + `pyman.png`, built inside `docker --platform linux/amd64 ubuntu:22.04` (needs `--hidden-import PIL._tkinter_finder`).
- **Build Windows from macOS/Linux:** `./build_windows_docker.sh` → `dist/windows/PyMan.exe` via `tobix/pywine:3.12` (Windows Python under Wine, `linux/amd64`). Secondary path; `build.bat` on real Windows is the supported one. Paths passed to PyInstaller there must be absolute (`Z:\\tmp\\w\\...`) because they resolve against `--specpath`.
- Builds write separate `build/<platform>` / `dist/<platform>` dirs so they don't clobber each other. Frozen apps never write next to the executable — everything goes to `~/.pyman/`.
- **Dependencies:** `requests`, `loguru`, `customtkinter`, `pillow` (required — Pillow backs `CTkImage`); protocol libs `websocket-client`, `grpcio`, `grpcio-reflection`, `pika`, `paho-mqtt` (imported lazily). No `requirements.txt` — deps are handled by `Run.sh`/`build*.sh`/`build.bat`.
- **Tests:** `tests/run_tests.sh` (needs Docker; `PYTHON=.venv-build/bin/python ./tests/run_tests.sh`; also needs `grpcio-health-checking` for the gRPC test server) runs `tests/integration_test.py` through the real mainloop against Mosquitto/RabbitMQ containers, a local gRPC server, httpbin.org and a public WS echo server.
- **Syntax check:** `python3 -c "import ast; ast.parse(open('pyman.py').read())"`
- **No test suite exists.** The GUI needs a display; on a machine with one, `import pyman` then `PyManApp()` works headlessly-ish for logic tests. Pure formatting helpers (`format_json`, `format_xml`, `detect_format`, `format_fields`, `flatten_json`, `unwrap_embedded_json`, etc.) are module-level and testable without any `Tk()`. Module import runs `Load_Config`/`Loguru_Logging` but not `Tk()`.

## Architecture

**Single file.** (`LogLibrary.py` was removed in v1.4.0.)

**Config + logging are wired at module import time**, before any class is defined:
```python
config = _load_app_config()   # ~/.pyman/config.json merged over default_config (created if missing)
_setup_logging(config)        # loguru: ~/.pyman/logs/PyMan.log (size rotation, zip, retention) + stderr when a console exists
```
`logger` is loguru's global `logger`. Config keys actually read: `log_Level`, `Log_Console`, `log_Backup`, `Log_Size`, `Default_Timeout`, `Verify_SSL`, `Follow_Redirects`, `Theme`.
Every user action (send, save, load, delete, rename, env change, import/export, script runs, errors) is expected to log through this `logger`. Use loguru's `{}` brace formatting (`logger.info("x={}", val)`), not f-strings, and `logger.exception(...)` in except blocks.

**All storage lives in `~/.pyman/`:** `config.json`, `logs/PyMan.log`, `collections.json`, `history.json`, `environments.json`, `settings.json` (theme choice). Data files go through `load_json`/`save_json`: `save_json` writes atomically (temp file + `os.replace`) and returns True/False; `load_json` renames a corrupt file to `<name>.corrupt-<ts>` before returning the default so the next save can't silently wipe it (pass `backup_corrupt=False` for user-chosen files like imports).

**Threading model:** `send_request()` spawns a daemon thread running `_do_send()`; all UI updates from that thread must go through `self.after(0, ...)`. Never touch Tk widgets directly from the worker thread. In `except Exception as e:` blocks, a lambda passed to `after()` must bind the exception as a default (`lambda e=e: ...`) — Python deletes `e` when the except block ends, so a late-running closure raises NameError. `self._busy` guards against double sends; worker `finally` blocks call `self._reset_send_btn()` (label comes from `_send_label()` for the *current* protocol). WebSocket callbacks carry the `ws` object and are ignored if it is no longer `self._ws_app`; the AMQP consumer uses a token/identity check for the same reason.

**Collections are a nested tree** (Postman-style): `[{"name", "requests": [<request dict>, ...]}, ...]`. `_migrate_collections()` upgrades the old flat format (a bare list of request dicts) into a single "My Collection" and runs on both load and import — preserve this when changing the collection schema. The sidebar `Treeview` encodes identity in each row's `values`: `("collection", ci)`, `("req", ci, ri)`, or `("hist", i)`; `_selected_item()` parses these back into typed tuples that every load/delete/rename handler dispatches on.

**Variable substitution:** `_resolve_vars()` replaces `{{name}}` tokens (regex, single pass per level, up to 5 levels for values that reference other variables; unknown names are left as-is) from the active environment and is applied to URL, params, headers, auth, and body just before sending.

**Scripts (`pm` object):** Pre-request and Test scripts are user Python run via `exec()` with a `PM` instance exposing `pm.environment.get/set`, `pm.response` (a `PMResponse`), and `pm.test(name, condition)`. This is deliberately unsandboxed — it's a local dev tool.

A saved request dict carries: `method, url, params, headers, auth_type, auth, body_type, body_raw, body_form, pre_script, test_script` (plus `name` inside collections). Add new request fields in `_current_request()` and `_apply_request()` together.

**Body/response formatting (module-level, pure functions):** `detect_format()` sniffs the actual content first (`{`/`[` → json, `<` → xml) and only falls back to `Content-Type` — servers frequently mislabel JSON as `text/html`, so content wins. `format_json`/`format_xml` (+ `minify_*`) pretty-print with `ensure_ascii=False` so Thai renders natively instead of `\uXXXX`. `unwrap_embedded_json()` recursively converts a string value that is itself JSON **or XML** into a real object (common SOAP/backend pattern: `{"response": "<soap…>"}` or `{"response": "{\"x\":1}"}`); XML becomes an object via `parse_xml_obj`/`xml_to_obj`, which strip namespaces (`{ns}Tag` → `Tag`). `format_json_deep()` applies unwrapping for the response Pretty view, so embedded SOAP shows as nested JSON.

**Response Body has three view modes** (`resp_view_mode`: Pretty / Fields / Raw), rendered by `_render_resp_body()` from the stored `_last_resp_text`/`_last_resp_ctype` (so switching modes never re-requests). "Fields" (`format_fields` → `response_to_object` → `flatten_json`) flattens everything into aligned `dotted.path = value` lines. Paths are cleaned by `_shorten_path`: namespaces stripped and **immediately-repeated path blocks collapsed** (`_collapse_repeats`) — critical for SOAP where a `…Result` element re-embeds another full Envelope, which would otherwise double the path. This is the primary human-readable view for Thai ALPR/customer payloads.

**`CodeText` widget** (a `ctk.CTkFrame`) replaces plain text for the request body and response body: a line-number gutter (`tk.Text`) + a `CTkScrollbar` + regex syntax highlighting (`highlight("json"|"xml")`) on an inner `tk.Text`. It remembers `_last_kind` so `apply_theme()` can re-highlight after a theme switch. It delegates `get`/`delete`/`insert` to the inner `tk.Text`, so call sites use it like a Text widget.

**UI toolkit & theming:** The app is `ctk.CTk`; most controls are CTk widgets. Exceptions with no CTk equivalent stay classic: the sidebar `ttk.Treeview` (style `PyMan.Treeview`, borderless layout, per-method row tags `m_GET` etc.), the vertical split pane (`tk.PanedWindow`), context `tk.Menu` and the env `tk.Listbox`. `THEMES` (module-level) is the single source of every color: UI surfaces (`bg`, `surface`, `surface_alt`, `border`, `hover`, `fg`, `muted`, `accent`…), status tones (`ok`/`warn`/`err`/`info`/`idle`), `methods` colors, CodeText/Treeview colors and `syntax`. CTk widgets get colors as `(light, dark)` tuples via `C("key")` / `method_color(m)`; `_apply_ctk_theme()` writes the palette into CTk's default theme before the window is created so un-styled widgets match. `apply_theme(name)` calls `ctk.set_appearance_mode(name)` then restyles the Treeview, `PanedWindow`, and every `CodeText` in `self._code_widgets`. A new `CodeText` must be appended to `self._code_widgets`. CTk children of the `tk.PanedWindow` need an explicit `bg_color` (CTk can't read a classic widget's bg → black corners). Status text goes through `_set_status(text, tone)` (pill label). Fonts are chosen at runtime by `_init_fonts()` (macOS system font + CoreText Thai fallback, Windows `Leelawadee UI`, Linux Thai-capable families first) and `MONO`/`UI_FONT_FAMILY` are module globals set there. `_patch_ctk_for_tk9()` clamps negative canvas widths that CTk produces during first layout (Tk 9 rejects them). Theme choice persists in `settings.json`.

**App logo:** `LOGO_PATH` is resolved by `_find_logo()`, which checks `sys._MEIPASS` first (PyInstaller onefile extracts `--add-data` assets there; in a macOS .app it is `Contents/Frameworks`) then the exe/source dir. `_set_app_logo()` sets the window icon via `iconphoto`; `_add_logo_widget()` shows it in the top bar via `CTkImage`. Both are best-effort and log-and-skip on failure.

**Layout-independent clipboard shortcuts:** `_setup_clipboard_shortcuts()` binds `<Control-KeyPress>`/`<Command-KeyPress>` and dispatches on **`event.keycode`** (physical key), not keysym — this is deliberate so Ctrl/Cmd+C/V/X/A work even under a Thai (non-Latin) keyboard layout, where keysym-based bindings silently break. Keycode maps are per windowing system (`aqua`/`win32`/`x11`). When the key already matches one of Tk's own `<<Copy>>/<<Paste>>/<<Cut>>/<<SelectAll>>` sequences (`_is_native_clip_key`, e.g. Cmd+V on macOS with a Latin layout) the handler does nothing, otherwise the class binding and ours would both fire and paste twice.

## Note

A Codex config exists at `~/.codex/config.toml`. To import its user-level items (MCP servers, commands, etc.) into Codex, reply `/import` to see what's importable, then `/import --yes=<digest>` to apply.
