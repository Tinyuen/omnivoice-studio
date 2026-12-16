"""OmniVoice Studio command line entry point (``ovs`` / ``omnivoice-studio``)."""

from __future__ import annotations

import sys
import webbrowser

import typer

from . import __version__, daemon, installer, paths, voices

app = typer.Typer(
    name="ovs",
    help="OmniVoice Studio 命令行工具：安装、启动、停止与音色管理。",
    add_completion=True,
    no_args_is_help=True,
)

config_app = typer.Typer(help="查看与修改配置。")
voice_app = typer.Typer(help="管理已保存的自定义音色。")
app.add_typer(config_app, name="config")
app.add_typer(voice_app, name="voices")


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"OmniVoice Studio CLI v{__version__}")
        raise typer.Exit()


@app.callback()
def main_callback(
    version: bool = typer.Option(
        False, "--version", "-V", callback=_version_callback,
        is_eager=True, help="显示版本信息。",
    ),
) -> None:
    """OmniVoice Studio —— 本地语音合成工作台。"""


@app.command()
def install(
    no_model: bool = typer.Option(False, "--no-model", help="跳过模型下载（已有模型时使用）。"),
    device: str = typer.Option("auto", "--device", help="推理设备：auto/mps/cuda/cpu。"),
    port: int = typer.Option(None, "--port", help="服务端口（默认 7870）。"),
) -> None:
    """安装运行环境：虚拟环境、依赖与模型。"""
    try:
        installer.install(no_model=no_model, device=device, port=port)
    except Exception as exc:
        typer.secho(f"✗ 安装失败：{exc}", fg=typer.colors.RED)
        raise typer.Exit(code=1)


@app.command()
def start(
    port: int = typer.Option(None, "--port", "-p", help="临时覆盖服务端口。"),
    foreground: bool = typer.Option(False, "--foreground", "-f", help="前台运行（Ctrl+C 停止）。"),
    no_browser: bool = typer.Option(False, "--no-browser", help="不自动打开浏览器。"),
) -> None:
    """后台启动服务。"""
    try:
        result = daemon.start(port=port, foreground=foreground)
    except daemon.DaemonError as exc:
        typer.secho(f"✗ {exc}", fg=typer.colors.RED)
        raise typer.Exit(code=1)
    cfg = paths.load_config()
    if result.get("already_running"):
        typer.echo(f"服务已在运行：{result['url']}")
    elif not foreground:
        typer.secho(f"✓ 服务已启动：{result['url']}  (PID {result['pid']})", fg=typer.colors.GREEN)
    if not foreground and cfg.get("browser", True) and not no_browser:
        webbrowser.open(result["url"])


@app.command()
def stop() -> None:
    """停止服务。"""
    try:
        daemon.stop()
        typer.secho("✓ 服务已停止。", fg=typer.colors.GREEN)
    except daemon.DaemonError as exc:
        typer.secho(f"✗ {exc}", fg=typer.colors.RED)
        raise typer.Exit(code=1)


@app.command()
def restart(
    no_browser: bool = typer.Option(False, "--no-browser", help="不自动打开浏览器。"),
) -> None:
    """重启服务。"""
    try:
        if daemon.status()["pid"]:
            daemon.stop(silent=True)
        result = daemon.start()
        typer.secho(f"✓ 服务已重启：{result['url']}", fg=typer.colors.GREEN)
        if paths.load_config().get("browser", True) and not no_browser:
            webbrowser.open(result["url"])
    except daemon.DaemonError as exc:
        typer.secho(f"✗ {exc}", fg=typer.colors.RED)
        raise typer.Exit(code=1)


@app.command()
def status() -> None:
    """查看服务运行状态。"""
    st = daemon.status()
    running = st["running"]
    if running:
        typer.echo("服务状态：运行中", color=True)
    else:
        typer.echo("服务状态：已停止")
    typer.echo(f"  地址      : http://{st['host']}:{st['port']}")
    typer.echo(f"  进程 PID  : {st['pid'] or '-'}")
    typer.echo(f"  设备      : {st['device']}")
    typer.echo(f"  运行时    : {'✓ 已安装' if st['runtime_ready'] else '✗ 未安装'}")
    typer.echo(f"  模型      : {'✓ 已下载' if st['model_ready'] else '✗ 未下载'}")
    typer.echo(f"  数据目录  : {st['home']}")
    if st.get("engine_running") is not None:
        typer.echo(f"  推理引擎  : {'已加载' if st['engine_running'] else '待命（首次生成时加载）'}")


@app.command()
def logs(
    lines: int = typer.Option(50, "-n", "--lines", help="显示最近 N 行。"),
    follow: bool = typer.Option(False, "-f", "--follow", help="持续跟踪日志。"),
) -> None:
    """查看服务日志。"""
    try:
        daemon.logs(lines, follow)
    except daemon.DaemonError as exc:
        typer.secho(f"✗ {exc}", fg=typer.colors.RED)
        raise typer.Exit(code=1)


@app.command()
def doctor() -> None:
    """检查运行环境是否完整。"""
    installer.doctor()


@app.command()
def uninstall(
    keep_data: bool = typer.Option(False, "--keep-data", help="保留音色与生成的音频。"),
) -> None:
    """卸载运行时环境（保留 CLI 命令）。"""
    installer.uninstall(keep_data=keep_data)


@config_app.command("show")
def config_show() -> None:
    """显示当前配置。"""
    cfg = paths.load_config()
    typer.echo(f"配置文件：{paths.CONFIG_PATH}\n")
    for key, value in cfg.items():
        typer.echo(f"  {key:<18} = {value}")


@config_app.command("set")
def config_set(key: str, value: str) -> None:
    """修改配置项，如 ovs config set port 7880。"""
    cfg = paths.load_config()
    if key not in cfg:
        typer.secho(
            f"✗ 未知配置项：{key}。可用项：{', '.join(cfg.keys())}",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1)
    old = cfg[key]
    if isinstance(old, bool):
        parsed: object = value.strip().lower() in {"1", "true", "yes", "on"}
    elif isinstance(old, int):
        try:
            parsed = int(value)
        except ValueError:
            typer.secho("✗ 需要整数值。", fg=typer.colors.RED)
            raise typer.Exit(code=1)
    else:
        parsed = value
    cfg[key] = parsed
    paths.save_config(cfg)
    typer.secho(f"✓ {key}: {old} → {parsed}", fg=typer.colors.GREEN)
    if key == "port":
        typer.echo("  端口修改在下次 `ovs start` 时生效。")


@voice_app.command("list")
def voices_list() -> None:
    """列出已保存的自定义音色。"""
    voices.list_voices()


@voice_app.command("export")
def voices_export(
    output: str = typer.Option(None, "-o", "--output", help="输出 zip 路径。"),
) -> None:
    """导出所有自定义音色为 zip 备份。"""
    try:
        voices.export_voices(output)
    except Exception as exc:
        typer.secho(f"✗ 导出失败：{exc}", fg=typer.colors.RED)
        raise typer.Exit(code=1)


@voice_app.command("import")
def voices_import(archive: str) -> None:
    """从 zip 备份导入音色。"""
    try:
        voices.import_voices(archive)
    except Exception as exc:
        typer.secho(f"✗ 导入失败：{exc}", fg=typer.colors.RED)
        raise typer.Exit(code=1)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
