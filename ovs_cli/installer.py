"""Installation, upgrade, environment doctor and uninstall logic for ovs."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import typer

from . import paths


def _run(cmd: list[str], **kwargs: Any) -> None:
    """Run a command, streaming output; raise a clear error on failure."""
    typer.echo(f"  $ {' '.join(cmd)}")
    result = subprocess.run(cmd, **kwargs)
    if result.returncode != 0:
        raise RuntimeError(f"命令执行失败（退出码 {result.returncode}）：{' '.join(cmd)}")


def _python_cmd() -> str:
    """The Python that is running the CLI — used to create the venv."""
    return sys.executable


def _pip_install(py: Path, args: list[str]) -> None:
    _run([str(py), "-m", "pip", "install", *args])


def is_installed() -> bool:
    return paths.venv_python().exists()


def _ensure_venv() -> Path:
    paths.ensure_dirs()
    py = paths.venv_python()
    if not py.exists():
        typer.echo("创建运行时虚拟环境……")
        _run([_python_cmd(), "-m", "venv", str(paths.VENV_DIR)])
    return paths.venv_python()


def _install_torch(py: Path, device: str) -> None:
    """Install PyTorch with a platform-appropriate wheel source."""
    typer.echo("\n[1/3] 安装 PyTorch……")
    base = ["torch>=2.4", "torchaudio>=2.4"]
    if device == "cuda":
        typer.echo("  使用 CUDA 版本（cu124）。若你的显卡驱动较旧，可手动安装后重跑。")
        _pip_install(py, base + ["--index-url", "https://download.pytorch.org/whl/cu124"])
    elif paths.IS_MACOS:
        # Apple Silicon / Intel Mac：官方 wheel 已内置 MPS 支持
        _pip_install(py, base)
    elif device == "cpu":
        _pip_install(py, base + ["--index-url", "https://download.pytorch.org/whl/cpu"])
    else:
        # auto：Linux 上 PyPI 默认 wheel 自带 CUDA 依赖；Windows 默认 CPU wheel
        _pip_install(py, base)


def _install_requirements(py: Path) -> None:
    typer.echo("\n[2/3] 安装应用依赖（fastapi / omnivoice 等）……")
    req = Path(__file__).resolve().parent.parent / "requirements.txt"
    if req.exists():
        _pip_install(py, ["-r", str(req)])
    else:
        # 打包环境里可能没有 requirements.txt，使用等价的内联依赖
        _pip_install(py, [
            "transformers>=5.3.0", "accelerate", "librosa", "numpy",
            "soundfile", "pydub", "fastapi>=0.110", "uvicorn>=0.27",
            "pydantic>=2.0", "imageio-ffmpeg", "omnivoice>=0.2.1",
        ])


def _download_model(py: Path) -> None:
    typer.echo("\n[3/3] 下载模型（约 3 GB，来自 ModelScope）……")
    paths.ensure_dirs()
    script = (
        "from modelscope import snapshot_download; "
        f"snapshot_download('k2-fsa/OmniVoice', local_dir=r'{paths.MODELS_DIR}')"
    )
    _run([str(py), "-c", script])


def install(no_model: bool = False, device: str = "auto", port: int | None = None) -> None:
    """Interactive-first installer with sensible defaults."""
    paths.ensure_dirs()
    typer.echo(f"OmniVoice Studio 安装器  ·  数据目录：{paths.HOME}\n")

    cfg = paths.load_config()
    # 带默认值的交互式确认（回车即用默认，符合自动检测优先的策略）
    detected = "自动检测（MPS / CUDA / CPU）"
    typer.echo(f"推理设备：{detected}")
    if device == "auto":
        choice = typer.prompt(
            "  选择设备 [auto/mps/cuda/cpu]",
            default=cfg.get("device", "auto"),
            show_default=True,
        ).strip().lower()
        device = choice if choice in {"auto", "mps", "cuda", "cpu"} else "auto"
    if port is None:
        port = typer.prompt("服务端口", default=int(cfg["port"]), show_default=True, type=int)

    py = _ensure_venv()
    _install_torch(py, device)
    _install_requirements(py)

    if not no_model:
        if (paths.MODELS_DIR / "config.json").exists():
            typer.echo("\n模型已存在，跳过下载。")
        else:
            _download_model(py)

    cfg["device"] = device
    cfg["port"] = int(port)
    paths.save_config(cfg)

    typer.echo("\n✓ 安装完成！运行 `ovs start` 启动服务。")


def doctor() -> None:
    """Show a readable environment report."""
    info = paths.system_info()
    cfg = paths.load_config()
    typer.echo("OmniVoice Studio 环境检查\n")
    typer.echo(f"  操作系统      : {info['os']} {info['arch']}")
    typer.echo(f"  CLI Python    : {info['python']}")
    typer.echo(f"  数据目录      : {paths.HOME}")
    typer.echo(f"  配置文件      : {paths.CONFIG_PATH} {'✓' if paths.CONFIG_PATH.exists() else '✗ 缺失'}")
    typer.echo(f"  运行时 venv   : {'✓' if paths.venv_python().exists() else '✗ 未安装'} ({paths.VENV_DIR})")
    typer.echo(f"  模型          : {'✓' if (paths.MODELS_DIR / 'config.json').exists() else '✗ 未下载'} ({paths.MODELS_DIR})")
    typer.echo(f"  服务源码      : {'✓' if paths.package_server().exists() else '✗ 缺失'}")
    typer.echo(f"  配置端口      : {cfg['port']}")
    typer.echo(f"  配置设备      : {cfg.get('device', 'auto')}")

    if paths.venv_python().exists():
        typer.echo("\n运行时依赖：")
        check = (
            "import importlib.metadata as m; "
            "mods=['torch','omnivoice','fastapi','uvicorn','soundfile','imageio-ffmpeg']; "
            "[print('  ', n, m.version(n)) for n in mods]"
        )
        result = subprocess.run(
            [str(paths.venv_python()), "-c", check],
            capture_output=True, text=True,
        )
        typer.echo(result.stdout or result.stderr or "  （无法读取）")

    from . import daemon

    st = daemon.status()
    typer.echo(f"\n服务状态      : {'运行中' if st['running'] else '已停止'} (PID {st['pid'] or '-'})")
    typer.echo(f"端口占用      : {'是' if st['port_open'] else '否'}")


def uninstall(keep_data: bool = False) -> None:
    """Stop the service and remove CLI-managed runtime files."""
    from . import daemon

    if daemon.status()["running"]:
        typer.echo("正在停止服务……")
        daemon.stop(silent=True)

    typer.echo(f"将删除运行时目录：{paths.VENV_DIR}、{paths.MODELS_DIR}")
    if not typer.confirm("确认卸载？（不会移除 pipx 安装的命令本身）", default=False):
        typer.echo("已取消。")
        return

    for target in (paths.VENV_DIR, paths.MODELS_DIR, paths.RUN_DIR):
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
    if not keep_data:
        if typer.confirm("同时删除音色与生成的音频？", default=False):
            shutil.rmtree(paths.DATA_DIR, ignore_errors=True)
    typer.echo(
        "✓ 运行时已清理。若不再需要 CLI 命令，请执行：\n"
        "    pipx uninstall omnivoice-studio"
    )
