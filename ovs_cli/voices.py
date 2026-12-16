"""Manage saved custom voices: list, export and import."""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

import typer

from . import paths


def _index_path() -> Path:
    return paths.VOICES_DIR / "index.json"


def _read_index() -> list[dict]:
    p = _index_path()
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _write_index(items: list[dict]) -> None:
    paths.ensure_dirs()
    _index_path().write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def list_voices() -> None:
    items = _read_index()
    if not items:
        typer.echo("暂无自定义音色。在网页端「音色克隆」中保存后会出现在这里。")
        return
    typer.echo(f"共 {len(items)} 个自定义音色：\n")
    for i, v in enumerate(items, 1):
        name = v.get("name", "?")
        gender = v.get("gender", "-")
        dialect = v.get("dialect", "-")
        traits = "/".join(v.get("traits", []))
        typer.echo(f"  {i:>2}. {name}  [{gender} · {dialect}]  {traits}")


def export_voices(output: str | None = None) -> None:
    items = _read_index()
    if not items:
        typer.echo("暂无可导出的音色。")
        raise typer.Exit(code=1)
    paths.ensure_dirs()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(output).expanduser() if output else Path.cwd() / f"omnivoice-voices-{stamp}"
    if out.suffix != ".zip":
        out = out.with_suffix(".zip")
    out.parent.mkdir(parents=True, exist_ok=True)

    archive = out.with_suffix("")
    if archive.exists():
        shutil.rmtree(archive)
    archive.mkdir(parents=True)
    shutil.copy2(_index_path(), archive / "index.json")
    traits = paths.VOICES_DIR / "traits.json"
    if traits.exists():
        shutil.copy2(traits, archive / "traits.json")
    for v in items:
        for key in ("file", "icon"):
            fn = v.get(key)
            if fn:
                src = paths.VOICES_DIR / fn
                if src.exists():
                    shutil.copy2(src, archive / fn)
    shutil.make_archive(str(out.with_suffix("")), "zip", archive)
    shutil.rmtree(archive)
    typer.echo(f"✓ 已导出 {len(items)} 个音色到：{out}")


def import_voices(archive_path: str) -> None:
    src = Path(archive_path).expanduser().resolve()
    if not src.exists():
        typer.echo(f"文件不存在：{src}")
        raise typer.Exit(code=1)

    tmp = paths.HOME / "run" / "_import_tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    shutil.unpack_archive(str(src), str(tmp))

    incoming = tmp / "index.json"
    if not incoming.exists():
        typer.echo("压缩包中没有 index.json，格式不正确。")
        shutil.rmtree(tmp)
        raise typer.Exit(code=1)

    new_items = json.loads(incoming.read_text(encoding="utf-8"))
    existing = _read_index()
    known = {v.get("id") for v in existing}
    added = 0
    for v in new_items:
        if v.get("id") in known:
            continue
        for key in ("file", "icon"):
            fn = v.get(key)
            if fn and (tmp / fn).exists():
                shutil.copy2(tmp / fn, paths.VOICES_DIR / fn)
        existing.append(v)
        known.add(v.get("id"))
        added += 1

    traits = tmp / "traits.json"
    if traits.exists():
        dst = paths.VOICES_DIR / "traits.json"
        try:
            old = json.loads(dst.read_text(encoding="utf-8")) if dst.exists() else []
        except (json.JSONDecodeError, OSError):
            old = []
        merged = list(dict.fromkeys(old + json.loads(traits.read_text(encoding="utf-8"))))
        paths.ensure_dirs()
        dst.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")

    _write_index(existing)
    shutil.rmtree(tmp)
    typer.echo(f"✓ 已导入 {added} 个音色（跳过重复项）。")
