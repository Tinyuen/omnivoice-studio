"""Cross-platform process lifecycle management for the Studio service."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from typing import Any, Dict

from . import paths


class DaemonError(RuntimeError):
    pass


def _port_open(port: int, host: str = paths.DEFAULT_HOST) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex((host, int(port))) == 0


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if paths.IS_WINDOWS:
        result = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}"],
            capture_output=True,
            text=True,
        )
        return str(pid) in result.stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _read_pid() -> int | None:
    if not paths.PID_PATH.exists():
        return None
    try:
        pid = int(paths.PID_PATH.read_text(encoding="utf-8").strip())
        return pid if pid > 0 else None
    except (ValueError, OSError):
        paths.PID_PATH.unlink(missing_ok=True)
        return None


def status() -> Dict[str, Any]:
    cfg = paths.load_config()
    port = int(cfg["port"])
    host = cfg["host"]
    pid = _read_pid()
    alive = _pid_alive(pid) if pid else False
    port_open = _port_open(port, host)

    info: Dict[str, Any] = {
        "port": port,
        "host": host,
        "pid": pid,
        "process_alive": alive,
        "port_open": port_open,
        "running": bool(alive and port_open),
        "device": cfg.get("device", "auto"),
        "model_ready": (paths.MODELS_DIR / "config.json").exists(),
        "runtime_ready": paths.venv_python().exists(),
        "home": str(paths.HOME),
        "log": str(paths.LOG_PATH),
    }

    if info["running"]:
        try:
            with urllib.request.urlopen(f"http://{host}:{port}/api/status", timeout=5) as r:
                data = json.loads(r.read().decode())
                info["engine_running"] = bool(data.get("running"))
                info["engine_device"] = data.get("device")
                info["uptime"] = data.get("uptime")
        except Exception:
            info["engine_running"] = None
    return info


def start(port: int | None = None, foreground: bool = False) -> Dict[str, Any]:
    cfg = paths.load_config()
    port = int(port if port is not None else cfg["port"])
    host = cfg["host"]

    # 已运行则直接返回
    pid = _read_pid()
    if pid and _pid_alive(pid) and _port_open(port, host):
        return {"pid": pid, "url": f"http://{host}:{port}", "already_running": True}
    if _port_open(port, host):
        raise DaemonError(
            f"端口 {port} 已被其它程序占用，不是本应用启动的服务。请更换端口：ovs config set port <端口>"
        )
    if not paths.venv_python().exists():
        raise DaemonError("运行时环境尚未安装，请先执行：ovs install")
    server = paths.package_server()

    env = os.environ.copy()
    env["OMNIVOICE_DATA_DIR"] = str(paths.DATA_DIR)
    model = cfg.get("model")
    if model:
        env["OMNIVOICE_MODEL"] = str(model)
    if cfg.get("device") and cfg["device"] != "auto":
        env["OMNIVOICE_DEVICE"] = str(cfg["device"])

    paths.ensure_dirs()
    log = paths.LOG_PATH.open("a", encoding="utf-8")
    cmd = [str(paths.venv_python()), str(server), "--port", str(port)]

    if paths.IS_WINDOWS:
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | getattr(
            subprocess, "DETACHED_PROCESS", 0x00000008
        )
        proc = subprocess.Popen(
            cmd, cwd=str(server.parent), env=env,
            stdout=log, stderr=subprocess.STDOUT, creationflags=flags,
        )
    else:
        proc = subprocess.Popen(
            cmd, cwd=str(server.parent), env=env,
            stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
        )

    paths.PID_PATH.write_text(str(proc.pid), encoding="utf-8")

    if foreground:
        log.close()
        try:
            proc.wait()
        except KeyboardInterrupt:
            stop(silent=True)
        return {"pid": proc.pid, "foreground": True}

    deadline = time.time() + 120
    ready = False
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        if _port_open(port, host):
            ready = True
            break
        time.sleep(0.5)
    log.close()

    if not ready:
        tail = tail_log(20)
        stop(silent=True)
        raise DaemonError("服务启动超时或提前退出。最近日志：\n" + tail)

    return {"pid": proc.pid, "url": f"http://{host}:{port}", "already_running": False}


def stop(silent: bool = False) -> bool:
    pid = _read_pid()
    if pid is None:
        if not silent:
            raise DaemonError("没有找到运行中的服务（无 PID 文件）。")
        return False

    stopped = False
    if paths.IS_WINDOWS:
        result = subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
        )
        stopped = result.returncode == 0
    else:
        try:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
            stopped = True
        except (ProcessLookupError, PermissionError):
            try:
                os.kill(pid, signal.SIGTERM)
                stopped = True
            except (ProcessLookupError, PermissionError):
                stopped = False

    for _ in range(25):
        if not _pid_alive(pid):
            break
        time.sleep(0.2)
    paths.PID_PATH.unlink(missing_ok=True)

    if not silent and not stopped:
        raise DaemonError(f"未能终止进程 {pid}，请手动处理。")
    return stopped


def tail_log(n: int = 50) -> str:
    if not paths.LOG_PATH.exists():
        return "（暂无日志）"
    try:
        lines = paths.LOG_PATH.read_text(
            encoding="utf-8", errors="replace"
        ).splitlines()
        return "\n".join(lines[-n:]) if lines else "（日志为空）"
    except OSError:
        return "（日志读取失败）"


def logs(n: int = 50, follow: bool = False) -> None:
    print(tail_log(n))
    if not follow:
        return
    try:
        with paths.LOG_PATH.open("r", encoding="utf-8", errors="replace") as fh:
            fh.seek(0, os.SEEK_END)
            while True:
                line = fh.readline()
                if line:
                    print(line, end="")
                    sys.stdout.flush()
                else:
                    time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    except FileNotFoundError:
        raise DaemonError("日志文件不存在。")
