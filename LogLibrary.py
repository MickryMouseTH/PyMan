from loguru import logger
import json
import sys
import os
import re
import time
import socket
import zipfile
import datetime

# Cross-process file locking primitive. On POSIX we use fcntl.flock; on Windows
# msvcrt.locking. Detected once at import so the sink can pick the right call.
try:
    import fcntl
    _HAS_FCNTL = True
except ImportError:
    _HAS_FCNTL = False
try:
    import msvcrt
    _HAS_MSVCRT = True
except ImportError:
    _HAS_MSVCRT = False

try:
    from cryptography.fernet import Fernet, InvalidToken
    _HAS_CRYPTO = True
except ImportError:  # cryptography is optional; secrets stay plaintext without it.
    _HAS_CRYPTO = False

# --------------------------- Secret handling ---------------------------
# Any config key whose name contains "pass" (case-insensitive) is treated as a
# secret: stored encrypted on disk and decrypted in memory for the application.
_ENC_PREFIX = 'ENC:'          # marks an already-encrypted value in the JSON file.
_KEY_ENV = 'LOGLIB_KEY'       # environment variable holding the Fernet key.

'''
To use default config minimum, copy the following code snippet into your main program.
----------------------------------------------------------------------------------------------------------------------------------------

from LogLibrary import Load_Config, Loguru_Logging
# ----------------------- Configuration Values -----------------------
Program_Name = ""        # Program name for identification and logging.
Program_Version = ""            # Program version used for file naming and logging.
# ---------------------------------------------------------------------

default_config = {
            "log_Level": "DEBUG",
            "Log_Console": 1,  # 1/true to enable console logging, 0/false to disable.
            "log_Backup": 90,         # Log retention duration in days (older logs are removed).
            "Log_Size": "10 MB"       # Maximum log file size before rotation.
            # Any key containing "pass" (e.g. "DB_Password") is encrypted on disk
            # automatically after the first run. Put the plaintext value here the
            # first time only.
        }

config = Load_Config(default_config, Program_Name)
logger = Loguru_Logging(config, Program_Name, Program_Version)

# Secret/password handling:
# - Any config key whose name contains "pass" (case-insensitive) is treated as a
#   secret. On the FIRST run you set it as plaintext; the library then encrypts it
#   in the JSON file (value becomes "ENC:..."). At runtime `config[...]` always
#   holds the decrypted plaintext for your program to use.
# - Encryption uses the `cryptography` package (pip install cryptography). The
#   key is created automatically on the first run and saved to a key file named
#   after the program (`<Program_Name>.key`) next to the config; every later run
#   reuses it, so secrets stay readable with no manual setup. Keep that .key
#   file safe and backed up — losing it makes encrypted secrets unrecoverable.
# - To share one key across machines (or override the file), set the LOGLIB_KEY
#   environment variable; it takes precedence over the key file:
#       export LOGLIB_KEY=<key>
----------------------------------------------------------------------------------------------------------------------------------------
'''
global script_dir

_env_dir = os.environ.get('LOGLIB_DIR')
if _env_dir:
    # Explicit data directory (e.g. a mounted volume in Docker) for config, logs
    # and the .key file. Keeping them all under ONE directory lets atomic writes
    # (os.replace) work — unlike single-file bind mounts. Created if missing.
    script_dir = _env_dir
    try:
        os.makedirs(script_dir, exist_ok=True)
    except OSError:
        pass
elif getattr(sys, 'frozen', False):
    # When packaged into a single executable (e.g., PyInstaller), place files
    # next to the executable to keep configuration and logs with the binary.
    script_dir = os.path.dirname(sys.executable)
else:
    # When running as a normal script, co-locate config/logs with this module.
    script_dir = os.path.dirname(os.path.abspath(__file__))

def _is_truthy(value):
    """Interpret common truthy representations from JSON/config.

    Accepts native bools/ints as well as strings like "1", "true", "yes",
    and "on" (case-insensitive) so the console toggle is forgiving of how
    operators edit the JSON file by hand.
    """
    if isinstance(value, str):
        return value.strip().lower() in ('1', 'true', 'yes', 'on')
    return bool(value)


def _write_config(config_path, config):
    """Atomically write `config` to `config_path` as pretty-printed JSON.

    Writing to a temporary file and replacing the target avoids leaving a
    truncated/corrupt config behind if the process is interrupted mid-write.
    """
    tmp_path = f'{config_path}.tmp'
    with open(tmp_path, 'w', encoding='utf-8') as tmp_file:
        json.dump(config, tmp_file, indent=4)
        tmp_file.flush()
        os.fsync(tmp_file.fileno())
    os.replace(tmp_path, config_path)


def _write_config_error_log(message):
    """Append a timestamped CONFIG ERROR entry to `logs/Config_error.log`.

    `Load_Config` runs BEFORE `Loguru_Logging` sets up the real log sinks, so a
    corrupt/unreadable config would otherwise only reach stderr and vanish on an
    unattended host. This drops a persistent, greppable record into the logs
    folder (next to the normal rotating log) that operators or monitoring can
    find. Best effort only — it never raises, so a logging failure can't take
    down the host application on top of the config problem.
    """
    try:
        log_dir = os.path.join(script_dir, 'logs')
        os.makedirs(log_dir, exist_ok=True)
        error_log_path = os.path.join(log_dir, 'Config_error.log')
        timestamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with open(error_log_path, 'a', encoding='utf-8') as error_file:
            error_file.write(f'{timestamp} | CONFIG ERROR | {message}\n')
    except OSError as exc:
        sys.stderr.write(
            f'[LogLibrary] Could not write "Config_error.log" ({exc}).\n'
        )


def _write_key_file(key_path, key_bytes):
    """Atomically write the Fernet key to `key_path` with owner-only perms.

    Written via a temp file + os.replace so an interrupted write never leaves a
    truncated key behind. The 0600 mode keeps the key readable only by the
    owner (best effort; silently skipped on filesystems without POSIX perms).
    Returns True on success.
    """
    tmp_path = f'{key_path}.tmp'
    try:
        with open(tmp_path, 'wb') as key_file:
            key_file.write(key_bytes)
            key_file.flush()
            os.fsync(key_file.fileno())
        os.replace(tmp_path, key_path)
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass  # non-POSIX filesystem; restrictive perms are best effort.
        return True
    except OSError as exc:
        sys.stderr.write(f'[LogLibrary] Failed to write key file "{key_path}" ({exc}).\n')
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        return False


def _deep_merge(base, override):
    """Recursively merge `override` onto a copy of `base`.

    Nested dicts are merged key-by-key so newly introduced default keys are
    backfilled even INSIDE nested config objects (a plain ``dict.update`` only
    backfills top-level keys and would drop new nested defaults). Non-dict values
    and lists in `override` replace the base value wholesale — an operator's list
    (e.g. the configured processes) is taken as authoritative, not merged.
    """
    result = dict(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _is_secret_key(key_name):
    """Return True if `key_name` looks like a secret (contains "pass")."""
    return 'pass' in str(key_name).lower()


def _config_has_secret(obj):
    """Recursively check whether any key in `obj` is a secret with a value."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if _is_secret_key(key) and isinstance(value, str) and value != '':
                return True
            if _config_has_secret(value):
                return True
    elif isinstance(obj, list):
        return any(_config_has_secret(item) for item in obj)
    return False


def _resolve_fernet(key_path):
    """Return (Fernet, generated_flag, key_material).

    Key resolution order:
    1. The `LOGLIB_KEY` environment variable, if set — an explicit operator
       override that also lets one key be shared across machines.
    2. A persistent key file next to the program (`<Program_Name>.key`). It is
       created automatically on the FIRST run and reused on every run after,
       so encrypted secrets stay readable without any manual setup.

    `generated_flag` is True only when a brand-new key had to be created AND it
    could not be persisted to the key file (e.g. a read-only directory); the
    caller then warns that secrets won't survive a restart. When the key is
    loaded from — or successfully saved to — the key file, the flag is False.

    `key_material` is the raw urlsafe-base64 key bytes actually used, returned so
    the caller can print a copy-paste hint without reaching into Fernet internals.
    """
    # 1. Environment variable wins (explicit override / shared key).
    key = os.environ.get(_KEY_ENV)
    if key:
        try:
            return Fernet(key.encode()), False, key.encode()
        except (ValueError, TypeError) as exc:
            sys.stderr.write(
                f'[LogLibrary] Invalid {_KEY_ENV} value ({exc}); '
                f'falling back to the key file.\n'
            )

    # 2. Persistent key file beside the program — reused across runs.
    if key_path and os.path.exists(key_path):
        try:
            with open(key_path, 'rb') as key_file:
                stored = key_file.read().strip()
            if stored:
                return Fernet(stored), False, stored
            sys.stderr.write(
                f'[LogLibrary] Key file "{key_path}" is empty; generating a new key.\n'
            )
        except (OSError, ValueError, TypeError) as exc:
            sys.stderr.write(
                f'[LogLibrary] Could not use key file "{key_path}" ({exc}); '
                f'generating a new key.\n'
            )

    # 3. First run (or unusable key file): generate a key and persist it so the
    #    NEXT run finds the same key here and can decrypt today's secrets.
    new_key = Fernet.generate_key()
    if key_path and _write_key_file(key_path, new_key):
        sys.stderr.write(
            f'[LogLibrary] Generated a new encryption key and saved it to '
            f'"{key_path}". Keep this file safe and backed up; if it is lost, '
            f'encrypted secrets cannot be recovered.\n'
        )
        return Fernet(new_key), False, new_key

    # Could not persist the key — secrets will not survive a restart.
    return Fernet(new_key), True, new_key


def _process_secrets(obj, fernet):
    """Walk `obj`, returning (runtime_obj, disk_obj, changed).

    - Plaintext secrets: kept as-is for runtime, encrypted for disk.
    - Encrypted (ENC:) secrets: decrypted for runtime, left encrypted on disk.
    `changed` is True when at least one plaintext secret was encrypted.
    """
    if isinstance(obj, dict):
        runtime, disk, changed = {}, {}, False
        for key, value in obj.items():
            if _is_secret_key(key) and isinstance(value, str) and value != '':
                if value.startswith(_ENC_PREFIX):
                    token = value[len(_ENC_PREFIX):].encode()
                    try:
                        runtime[key] = fernet.decrypt(token).decode()
                    except InvalidToken:
                        sys.stderr.write(
                            f'[LogLibrary] Could not decrypt "{key}" — wrong or '
                            f'missing {_KEY_ENV}. Leaving value encrypted.\n'
                        )
                        runtime[key] = value
                    disk[key] = value
                else:
                    runtime[key] = value  # plaintext for the application to use
                    disk[key] = _ENC_PREFIX + fernet.encrypt(value.encode()).decode()
                    changed = True
            else:
                child_runtime, child_disk, child_changed = _process_secrets(value, fernet)
                runtime[key], disk[key] = child_runtime, child_disk
                changed = changed or child_changed
        return runtime, disk, changed

    if isinstance(obj, list):
        runtime, disk, changed = [], [], False
        for item in obj:
            child_runtime, child_disk, child_changed = _process_secrets(item, fernet)
            runtime.append(child_runtime)
            disk.append(child_disk)
            changed = changed or child_changed
        return runtime, disk, changed

    return obj, obj, False


def _apply_secret_encryption(config, config_path, force_write, key_path):
    """Encrypt plaintext secrets / decrypt stored secrets.

    Returns the runtime config (with plaintext secret values). Rewrites the
    config file with encrypted values when something changed or `force_write`
    is set and the file is missing.

    Args:
        config: The merged configuration dict.
        config_path: Path to the JSON config file.
        force_write: When True, (re)write the file even if no plaintext secret
            needed encrypting (used when creating a brand-new config file).
        key_path: Path to the persistent Fernet key file for this program.
    """
    if not _config_has_secret(config):
        return config

    if not _HAS_CRYPTO:
        sys.stderr.write(
            '[LogLibrary] Secret keys found but "cryptography" is not installed; '
            'storing values as plaintext. Run: pip install cryptography\n'
        )
        return config

    fernet, generated, key_material = _resolve_fernet(key_path)
    runtime_config, disk_config, changed = _process_secrets(config, fernet)

    if changed or force_write:
        try:
            _write_config(config_path, disk_config)
        except OSError as exc:
            sys.stderr.write(
                f'[LogLibrary] Failed to persist encrypted config ({exc}).\n'
            )

    if changed and generated:
        # Reached only when the key could NOT be persisted to the key file
        # (e.g. read-only directory). Print the key so the operator can save it
        # via LOGLIB_KEY; otherwise the next run generates a different key and
        # decryption will fail.
        sys.stderr.write(
            '[LogLibrary] Secrets encrypted with a NEW key that could not be '
            'saved to the key file. To keep them readable on the next run, set '
            'this in your environment:\n'
            f'{_generated_key_hint(key_material)}'
        )

    return runtime_config


def _generated_key_hint(key_material):
    """Build a copy-paste export line for a freshly generated Fernet key.

    `key_material` is the raw urlsafe-base64 key bytes from `_resolve_fernet`
    (no reliance on Fernet's private attributes, so it survives library upgrades).
    """
    key_str = key_material.decode() if isinstance(key_material, bytes) else str(key_material)
    return f'    export {_KEY_ENV}={key_str}\n'


def secret_looks_undecrypted(value):
    """True if a secret still carries the ENC: marker at runtime.

    At runtime `Load_Config` decrypts every secret, so a value that STILL begins
    with ``ENC:`` means decryption failed (wrong or missing key). This happens
    when the ``LOGLIB_KEY`` env var / ``<program>.key`` file the value was
    encrypted with is gone or changed — most commonly after a reboot with the key
    only in the login shell, or after moving the binary without its ``.key`` file.
    Callers use this right before authenticating so the cause is logged loudly
    instead of surfacing as an opaque auth failure.
    """
    return isinstance(value, str) and value.startswith(_ENC_PREFIX)


def warn_if_undecrypted(logger, label, value):
    """Log a clear error if `value` is a still-encrypted secret; return that bool.

    `logger` is the loguru-style logger used by the caller (``{}`` formatting).
    `label` names the secret in the message (e.g. "RabbitMQ Password").
    """
    if secret_looks_undecrypted(value):
        logger.error(
            "{} is still encrypted (value starts with '{}') — the encryption key "
            "did not decrypt it. The {} env var or the '<program>.key' file is "
            "missing or changed (typically after a reboot, or after moving the "
            "binary without its .key file). Authentication will fail until the "
            "key is restored.",
            label, _ENC_PREFIX, _KEY_ENV,
        )
        return True
    return False


def Load_Config(default_config, Program_Name):
    """Load or create a JSON config for the application.

    Behavior:
    - If `<Program_Name>_config.json` does not exist, create it (pretty-printed).
      Secrets are encrypted in memory and the file is written once, so plaintext
      secrets never touch disk.
    - Read the config and DEEP-merge it onto `default_config` so newly introduced
      default keys are always present even for older config files, including keys
      inside nested dicts.
    - If the file is corrupt, fall back to `default_config` (and log to
      `logs/Config_error.log`) instead of crashing the host application.

    Args:
        default_config: A dict with default settings to seed the file.
        Program_Name: The app name used to derive the config filename.

    Returns:
        dict: Parsed configuration content (defaults merged with file values).
    """
    # Use a stable name even when Program_Name is empty.
    safe_name = Program_Name if Program_Name else 'app'
    config_file_name = f'{safe_name}_config.json'
    config_path = os.path.join(script_dir, config_file_name)
    # Persistent Fernet key file, named after the program; created on first run
    # and reused on every run after so secrets stay decryptable automatically.
    key_path = os.path.join(script_dir, f'{safe_name}.key')

    # Create config file with default values if it does not exist.
    if not os.path.exists(config_path):
        # Encrypt any secrets IN MEMORY and write the file exactly once, so a
        # plaintext secret never touches disk (not even briefly). B1 fix: the
        # previous code wrote `default_config` verbatim first — leaking plaintext
        # secrets — then overwrote it with the encrypted version.
        runtime_config = _apply_secret_encryption(
            dict(default_config), config_path, force_write=True, key_path=key_path
        )
        # `_apply_secret_encryption` only writes when there is a secret to
        # encrypt (or crypto is unavailable). If it didn't create the file
        # (no secrets present), persist the plain defaults now so operators
        # still get an editable config file.
        if not os.path.exists(config_path):
            _write_config(config_path, default_config)
        return runtime_config

    # Load configuration, tolerating a missing/corrupt file.
    try:
        with open(config_path, 'r', encoding='utf-8') as config_file:
            file_config = json.load(config_file)
        if not isinstance(file_config, dict):
            raise ValueError('Config root must be a JSON object.')
    except (json.JSONDecodeError, ValueError, OSError) as exc:
        # Leave the bad file EXACTLY where it is — do not rename it to .bak or
        # overwrite it with a fresh default config. Silently regenerating the
        # file used to hide the real problem (and discard the operator's
        # settings). Instead make the error loud (stderr → journald, greppable
        # via the "CONFIG ERROR" marker) and run with in-memory defaults for this
        # run only. Nothing is written to disk, so the broken file stays put for
        # the operator to inspect and fix.
        error_message = (
            f'could not load "{config_path}" ({type(exc).__name__}: {exc}). '
            f'The file was left UNTOUCHED — fix it and restart. Running with '
            f'in-memory defaults for now; NO config file was created or '
            f'overwritten.'
        )
        sys.stderr.write(f'[LogLibrary] CONFIG ERROR: {error_message}\n')
        # Also drop a persistent record into logs/Config_error.log. Load_Config
        # runs before Loguru is configured, so this is the only on-disk trace of
        # the problem an operator/monitoring can find later.
        _write_config_error_log(error_message)
        # Return raw defaults: runtime needs plaintext values and we deliberately
        # avoid touching the .key file or the config on disk in this error path.
        return dict(default_config)

    # Merge file values over the defaults so missing keys are backfilled — deep
    # merge (B4 fix) so new default keys inside NESTED dicts are backfilled too,
    # not just top-level keys.
    config = _deep_merge(default_config, file_config)

    # Backfill on disk too: if the merge added any key the file was missing (e.g.
    # after a program upgrade introduced new default_config keys), WRITE the
    # completed config back so the operator's JSON gains the new keys to edit.
    # Only additive — an operator's own extra keys and set values are preserved,
    # nothing is removed. `config != file_config` is True exactly when the merge
    # produced something the file did not already contain (deep-equal comparison;
    # secret values are still ENC:/plaintext-as-on-file here, so unchanged secrets
    # do not trigger a rewrite).
    needs_backfill = (config != file_config)
    if needs_backfill:
        sys.stderr.write(
            f'[LogLibrary] Config "{config_path}" was missing default keys; '
            f'backfilling them from default_config.\n'
        )

    # Encrypt any plaintext secrets (first run) / decrypt stored secrets so the
    # application always receives usable plaintext values. When a backfill is
    # needed AND the config has secrets, force the (encrypted) rewrite here so the
    # new keys are persisted without ever writing a plaintext secret.
    runtime_config = _apply_secret_encryption(
        config, config_path, force_write=needs_backfill, key_path=key_path
    )

    # `_apply_secret_encryption` only writes when the config has secrets. If there
    # are NO secrets but keys were backfilled, persist the completed config here
    # (safe to write as-is — nothing sensitive to encrypt).
    if needs_backfill and not _config_has_secret(config):
        try:
            _write_config(config_path, config)
        except OSError as exc:
            sys.stderr.write(
                f'[LogLibrary] Failed to backfill config "{config_path}" ({exc}).\n'
            )

    return runtime_config

# ----------------------- Value coercion helpers -----------------------
def _coerce_int(value, default):
    """Best-effort int coercion for hand-edited config values.

    Accepts native ints/floats and strings like "90", "90.0", " 90 " or even
    "90 days" (first integer wins). Bools and anything unparseable fall back to
    `default` so an operator typo in the JSON can never crash startup.
    """
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return int(value)
    try:
        s = str(value).strip()
    except Exception:
        return default
    if not s:
        return default
    try:
        return int(float(s))
    except (ValueError, TypeError):
        match = re.search(r'-?\d+', s)
        return int(match.group()) if match else default


_SIZE_UNITS = {
    'B': 1, 'K': 1024, 'KB': 1024, 'M': 1024 ** 2, 'MB': 1024 ** 2,
    'G': 1024 ** 3, 'GB': 1024 ** 3, 'T': 1024 ** 4, 'TB': 1024 ** 4,
}


def _parse_size(value, default_bytes):
    """Parse a size like "10 MB", "10MB", "1048576" or an int into bytes.

    Returns `default_bytes` for empty/invalid input. A result of 0 (or a value
    that parses to <= 0) disables the size-based split.
    """
    if isinstance(value, bool):
        return default_bytes
    if isinstance(value, (int, float)):
        return int(value) if value > 0 else 0
    try:
        s = str(value).strip().upper().replace(' ', '')
    except Exception:
        return default_bytes
    if not s:
        return default_bytes
    match = re.match(r'^([0-9]*\.?[0-9]+)([A-Z]*)$', s)
    if not match:
        return default_bytes
    number = float(match.group(1))
    unit = match.group(2) or 'B'
    multiplier = _SIZE_UNITS.get(unit)
    if multiplier is None:
        return default_bytes
    size = int(number * multiplier)
    return size if size > 0 else 0


def _parse_time(value, default):
    """Parse "HH:MM:SS" / "HH:MM" into a datetime.time; `default` on failure."""
    try:
        parts = str(value).strip().split(':')
        hour = int(parts[0])
        minute = int(parts[1]) if len(parts) > 1 else 0
        second = int(parts[2]) if len(parts) > 2 else 0
        return datetime.time(hour % 24, minute % 60, second % 60)
    except (ValueError, IndexError, TypeError, AttributeError):
        return default


def _resolve_host_id(config):
    """Return an identifier for the machine/container writing the log.

    Resolution order (first non-empty wins):
    1. A `Host_Name` key in the config (explicit operator override).
    2. An env var — `LOGLIB_HOST`, then `HOSTNAME` (Docker sets this to the
       container's hostname/id automatically), then `COMPUTERNAME` (Windows).
    3. `socket.gethostname()` — the physical machine name.

    This lets many containers append to one shared log file while each line
    still shows which container (e.g. "Host1"/"Host2") or machine wrote it.
    """
    for key in ('Host_Name', 'host_name', 'Host', 'host'):
        candidate = config.get(key)
        if candidate:
            return str(candidate).strip()
    for env_name in ('LOGLIB_HOST', 'HOSTNAME', 'COMPUTERNAME'):
        candidate = os.environ.get(env_name)
        if candidate and candidate.strip():
            return candidate.strip()
    try:
        name = socket.gethostname()
        if name:
            return name
    except OSError:
        pass
    return 'unknown'


def _logical_day(now, rotation_time):
    """Return the YYYYMMDD 'logging day' for `now` given the daily cut time.

    A logging day starts at `rotation_time` (e.g. 00:00:01). Events that land in
    the sliver before the cut time belong to the previous calendar day's file.
    """
    if now.time() >= rotation_time:
        return now.strftime('%Y%m%d')
    return (now - datetime.timedelta(days=1)).strftime('%Y%m%d')


# ----------------------- Multi-process rotating file sink -----------------------
class _DailyRotatingSink:
    """A loguru sink that is safe for many processes/containers on ONE file.

    Every append, rotation decision and file creation happens while holding an
    OS-level exclusive lock on a sidecar ``.lock`` file (fcntl on POSIX, msvcrt
    on Windows). Writers therefore queue: only one process touches the file at a
    time, so lines never interleave and two processes never rotate at once.

    Rotation rules:
    - **Daily**: forced when the logging day (see `_logical_day`) changes — i.e.
      at ``rotation_time`` (default 00:00:01). The old file is archived and the
      per-day sequence resets to 1.
    - **Size**: within a day, when the file would exceed ``max_bytes`` it is
      archived and the sequence increments (``_1``, ``_2``, ``_3`` ...).

    Archived files are zip-compressed and named
    ``<stem>_<YYYYMMDD>_<seq>.log.zip`` (e.g. ``dmt-mts_20260710_1.log.zip``).
    Files older than ``retention_days`` are pruned. All file work is wrapped in
    try/except so a logging failure can never take down the host agent.
    """

    def __init__(self, log_path, max_bytes, retention_days, rotation_time):
        self._log_path = log_path                      # the live/active file
        self._dir = os.path.dirname(log_path)
        base = os.path.basename(log_path)
        self._stem = base[:-4] if base.lower().endswith('.log') else base
        self._max_bytes = max_bytes                    # 0 disables size split
        self._retention_days = retention_days
        self._rotation_time = rotation_time
        self._meta_path = log_path + '.meta'           # {"date","seq"} sidecar
        self._lock_path = log_path + '.lock'
        self._lock_fd = None

    # ---- cross-process lock (blocking → natural write queue) ----
    def _acquire(self):
        if self._lock_fd is None:
            self._lock_fd = open(self._lock_path, 'a+')
        if _HAS_FCNTL:
            fcntl.flock(self._lock_fd.fileno(), fcntl.LOCK_EX)
        elif _HAS_MSVCRT:
            while True:
                try:
                    self._lock_fd.seek(0)
                    msvcrt.locking(self._lock_fd.fileno(), msvcrt.LK_LOCK, 1)
                    break
                except OSError:
                    time.sleep(0.1)  # region busy; wait and retry (queue)
        # No lock primitive available: fall back to in-process enqueue only.

    def _release(self):
        if self._lock_fd is None:
            return
        try:
            if _HAS_FCNTL:
                fcntl.flock(self._lock_fd.fileno(), fcntl.LOCK_UN)
            elif _HAS_MSVCRT:
                try:
                    self._lock_fd.seek(0)
                    msvcrt.locking(self._lock_fd.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
        except OSError:
            pass

    # ---- meta (shared rotation state) ----
    def _read_meta(self):
        try:
            with open(self._meta_path, 'r', encoding='utf-8') as meta_file:
                meta = json.load(meta_file)
            if isinstance(meta, dict) and 'date' in meta and 'seq' in meta:
                meta['seq'] = int(meta['seq'])
                return meta
        except (OSError, ValueError, json.JSONDecodeError):
            pass
        return None

    def _write_meta(self, meta):
        try:
            tmp_path = self._meta_path + '.tmp'
            with open(tmp_path, 'w', encoding='utf-8') as meta_file:
                json.dump(meta, meta_file)
                meta_file.flush()
                os.fsync(meta_file.fileno())
            os.replace(tmp_path, self._meta_path)
        except OSError as exc:
            sys.stderr.write(f'[LogLibrary] could not write log meta ({exc}).\n')

    # ---- archive naming ----
    def _archive_log(self, date, seq):
        return os.path.join(self._dir, f'{self._stem}_{date}_{seq}.log')

    def _archive_zip(self, date, seq):
        return os.path.join(self._dir, f'{self._stem}_{date}_{seq}.log.zip')

    def _archive(self, date, seq):
        """Move the active file aside as <stem>_<date>_<seq>.log.zip.

        Skips ahead past any existing sequence numbers so a stale file is never
        clobbered. Returns the sequence number actually used.
        """
        while (os.path.exists(self._archive_zip(date, seq))
               or os.path.exists(self._archive_log(date, seq))):
            seq += 1
        staged = self._archive_log(date, seq)
        os.replace(self._log_path, staged)          # active → <...>.log
        zip_path = self._archive_zip(date, seq)
        try:
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as archive:
                archive.write(staged, arcname=os.path.basename(staged))
            os.remove(staged)
        except OSError as exc:
            # Compression failed — keep the uncompressed .log so no data is lost.
            sys.stderr.write(
                f'[LogLibrary] could not compress "{staged}" ({exc}).\n'
            )
        return seq

    def _cleanup(self, now):
        if self._retention_days <= 0:
            return
        cutoff = (now - datetime.timedelta(days=self._retention_days)).strftime('%Y%m%d')
        prefix = self._stem + '_'
        try:
            names = os.listdir(self._dir)
        except OSError:
            return
        for name in names:
            if not name.startswith(prefix):
                continue
            if not (name.endswith('.log.zip') or name.endswith('.log')):
                continue
            date_token = name[len(prefix):].split('_', 1)[0]
            if len(date_token) == 8 and date_token.isdigit() and date_token < cutoff:
                try:
                    os.remove(os.path.join(self._dir, name))
                except OSError:
                    pass

    def _rotate_if_needed(self, now, incoming_len):
        meta = self._read_meta()
        logical = _logical_day(now, self._rotation_time)
        exists = os.path.exists(self._log_path)
        size = os.path.getsize(self._log_path) if exists else 0

        if meta is None:
            meta = {'date': logical, 'seq': 1}
            self._write_meta(meta)

        need_daily = logical != meta['date']
        need_size = (self._max_bytes > 0 and exists and size > 0
                     and size + incoming_len > self._max_bytes)

        if need_daily:
            if exists and size > 0:
                self._archive(meta['date'], meta['seq'])
            self._write_meta({'date': logical, 'seq': 1})
            self._cleanup(now)
        elif need_size:
            used = self._archive(meta['date'], meta['seq'])
            self._write_meta({'date': meta['date'], 'seq': used + 1})
            self._cleanup(now)

    def __call__(self, message):
        """loguru sink entry point — receives the fully formatted message."""
        try:
            data = str(message).encode('utf-8', errors='replace')
            record_time = message.record['time']
            self._acquire()
            try:
                self._rotate_if_needed(record_time, len(data))
                with open(self._log_path, 'ab') as active:
                    active.write(data)
                    active.flush()
                    os.fsync(active.fileno())
            finally:
                self._release()
        except Exception as exc:  # never let logging crash the unattended agent
            sys.stderr.write(f'[LogLibrary] log write failed ({exc}).\n')


# ----------------------- Loguru Logging Setup -----------------------
def Loguru_Logging(config, Program_Name, Program_Version):
    """Initialize Loguru sinks per configuration.

    Sinks:
    - Console (optional): enabled when `Log_Console` is truthy.
    - File: `<script_dir>/logs/<Program_Name>.log` (version-less on purpose, so
      an upgraded program keeps appending to the same file) written via
      a multi-process-safe sink (`_DailyRotatingSink`) so many programs or
      containers can share ONE log file. It rotates daily at `Rotation_Time`
      (default 00:00:01) and splits within a day when the file exceeds
      `Log_Size` (archives named `<name>_<YYYYMMDD>_<seq>.log.zip`), keeping
      `log_Backup` days of history.

    Config keys used:
    - `log_Level`   : minimum level (default DEBUG).
    - `Log_Console` : truthy to also log to stdout.
    - `Log_Size`    : per-day size split threshold, e.g. "10 MB" (0 disables).
    - `log_Backup`  : retention in days (coerced defensively).
    - `Rotation_Time`: daily cut time "HH:MM:SS" (default "00:00:01").
    - `Host_Name`   : optional override for the host/container column; otherwise
      the HOSTNAME env (Docker) or the machine hostname is used.

    Args:
        config: The configuration dict returned by `Load_Config`.
        Program_Name: Application name (used in file naming and banner).
        Program_Version: Application version (used in file naming and banner).

    Returns:
        loguru.Logger: Configured logger instance ready for use.
    """
    logger.remove()

    # Coerce every hand-editable value defensively so a bad JSON entry (e.g.
    # log_Backup="ninety") can never crash logging setup.
    log_Backup = _coerce_int(config.get('log_Backup', 90), 90)
    max_bytes = _parse_size(config.get('Log_Size', '10 MB'), 10 * 1024 * 1024)
    rotation_time = _parse_time(config.get('Rotation_Time', '00:00:01'),
                                datetime.time(0, 0, 1))
    log_Level = str(config.get('log_Level', 'DEBUG')).upper()

    # Identify which machine/container is writing (shown as its own log column).
    # `webtag` defaults to '' for normal program records; the Web GUI binds
    # webtag='[WebGUI] ' so its lines are tagged IN THE SAME shared log file
    # (the GUI's live viewer filters tagged lines out to show only program logs).
    host_id = _resolve_host_id(config)
    logger.configure(extra={'host': host_id, 'webtag': ''})

    log_dir = os.path.join(script_dir, 'logs')
    os.makedirs(log_dir, exist_ok=True)

    safe_name = Program_Name if Program_Name else 'app'
    log_file_name = f'{safe_name}.log'
    log_file = os.path.join(log_dir, log_file_name)

    # Accept 1, "1", true, "true", "yes" etc. as enabling the console sink.
    if _is_truthy(config.get('Log_Console', 0)):
        logger.add(
            sys.stdout,
            level=log_Level,
            format="<green>{time}</green> | <blue>{level}</blue> | <yellow>{extra[host]}</yellow> | <cyan>{thread.id}</cyan> | <magenta>{function}</magenta> | {extra[webtag]}{message}",
            enqueue=True,
        )

    # Multi-process/container safe file sink: daily + size rotation, zip, host
    # column, cross-process write queue via an OS file lock. ONE shared file for
    # program + Web GUI records; GUI lines carry the '[WebGUI] ' tag (webtag)
    # so the GUI's live viewer can filter them out and show only program logs.
    logger.add(
        _DailyRotatingSink(log_file, max_bytes, log_Backup, rotation_time),
        format="{time} | {level} | {extra[host]} | {thread.id} | {function} | {extra[webtag]}{message}",
        level=log_Level,
        enqueue=True,       # in-process queue; the sink adds the cross-process lock
        backtrace=False,    # avoid leaking full stack frames into log files
        diagnose=False,     # avoid logging local variable values (perf + security)
    )

    logger.info('-' * 70)
    logger.info(f"Start {Program_Name} Version {Program_Version}")
    logger.info('-' * 70)

    return logger