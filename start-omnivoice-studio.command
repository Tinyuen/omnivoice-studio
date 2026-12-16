#!/bin/zsh
# OmniVoice Studio 一键启动（macOS / Linux）
# 本脚本是薄封装：真正逻辑在 ovs CLI 中，避免维护两套启动代码。
# 首次使用请先安装 CLI：pipx install .
# 双击本文件，或在终端执行：./start-omnivoice-studio.command

set -e

# 定位 ovs：优先 PATH，其次常见 pipx 安装位置
if command -v ovs >/dev/null 2>&1; then
  OVS="$(command -v ovs)"
elif [ -x "$HOME/.local/bin/ovs" ]; then
  OVS="$HOME/.local/bin/ovs"
else
  echo "✗ 未找到 ovs 命令。请先安装 CLI：" >&2
  echo "    pipx install .        （在本项目根目录执行）" >&2
  echo "  或手动安装：python3 -m pip install ." >&2
  exit 1
fi

echo "────────────────────────────────────────────"
echo " OmniVoice Studio  ·  通过 ovs CLI 启动"
echo "────────────────────────────────────────────"

exec "$OVS" start
