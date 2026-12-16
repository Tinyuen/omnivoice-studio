"""Cross-platform path and configuration management.

All runtime state lives under a single home directory (default
``~/.omnivoice``), which can be overridden with ``OMNIVOICE_HOME`` for
testing or portable setups. The CLI itself is lightweight and installed
by pipx; the heavy inference runtime lives in its own venv here.
"""

from __future__ import annotations

import json
import os
import platform
import sys
from pathlib import Path
from typing import Any, Dict

APP_NAME = "OmniVoice Studio"
DEFAULT_PORT = 7870
DEFAULT_HOST = "127.0.0.1"


def _home() -> Path:
    custom = os.environ.get("OMNIVOICE_HOME")
    if custom:
        return Path(custom).expanduser().resolve()
    return Path.home() / ".omnivoice"


HOME = _home()
VENV_DIR = HOME / "venv"
MODELS_DIR = HOME / "models" / "OmniVoice"
DATA_DIR = HOME / "data"
VOICES_DIR = DATA_DIR / "voices"
OUTPUTS_DIR = DATA_DIR / "outputs"
RUN_DIR = HOME / "run"
CONFIG_PATH = HOME / "config.json"
PID_PATH = RUN_DIR / "daemon.pid"
LOG_PATH = RUN_DIR / "server.log"

IS_WINDOWS = platform.system() == "Windows"
IS_MACOS = platform.system() == "Darwin"
IS_LINUX = platform.system() == "Linux"


def venv_python() -> Path:
    """Return the path to the runtime venv's Python interpreter."""
    return VENV_DIR / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def venv_pip() -> Path:
    return VENV_DIR / ("Scripts/pip.exe" if IS_WINDOWS else "bin/pip")


def package_server() -> Path:
    """Locate the bundled server.py inside the installed package."""
    app_pkg = Path(__file__).resolve().parent.parent / "app"
    server = app_pkg / "server.py"
    if not server.exists():
        raise FileNotFoundError(f"未找到服务源码：{server}")
    return server


def default_config() -> Dict[str, Any]:
    return {
        "port": DEFAULT_PORT,
        "host": DEFAULT_HOST,
        "device": "auto",  # auto | mps | cuda | cpu
        "browser": True,  # start 后自动打开浏览器
        "model": str(MODELS_DIR),
    }


def ensure_dirs() -> None:
    for d in (HOME, DATA_DIR, VOICES_DIR, OUTPUTS_DIR, RUN_DIR, MODELS_DIR.parent):
        d.mkdir(parents=True, exist_ok=True)


def load_config() -> Dict[str, Any]:
    cfg = default_config()
    if CONFIG_PATH.exists():
        try:
            user = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(user, dict):
                cfg.update(user)
        except (json.JSONDecodeError, OSError):
            pass
    return cfg


def save_config(cfg: Dict[str, Any]) -> None:
    ensure_dirs()
    CONFIG_PATH.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def system_info() -> Dict[str, str]:
    return {
        "os": platform.system(),
        "os_version": platform.version(),
        "arch": platform.machine(),
        "python": sys.version.split()[0],
        "is_windows": str(IS_WINDOWS),
    }
