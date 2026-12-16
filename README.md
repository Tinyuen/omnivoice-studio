# OmniVoice Studio

一个带图形界面的本地语音合成（TTS）工作台。基于小米 / k2-fsa 开源的 [OmniVoice](https://github.com/k2-fsa/OmniVoice) 零样本语音模型，把命令行能力包装成一个可安装到桌面、可离线使用的 PWA Web 应用，并用一条 `ovs` 命令完成从安装到启停的全部操作。

- 三种生成模式：**预设生成 / 语音设计 / 音色克隆**（克隆支持上传文件或在线录音）
- 内置 **144 个预设音色**（含 12 种方言），支持筛选、分页、试听
- 可上传参考音频克隆音色，并**永久保存为"我的音色"**反复使用
- **资源管理**：分页浏览本机已生成的全部音频，波形预览、播放 / 倍速 / 下载 / 删除，点击查看合成文本
- 全部计算在**本机完成**，文本与音频不上传任何云端
- **一条命令管理一切**：`ovs install` / `ovs start` / `ovs stop`，Windows 与 macOS 通用（服务的启停交给 CLI，页面不再提供启动 / 停止按钮）
- 支持 Apple Silicon (MPS)、NVIDIA (CUDA) 与 CPU

---

## 目录

- [功能一览](#功能一览)
- [界面速览](#界面速览)
- [快速开始（pipx + ovs）](#快速开始pipx--ovs)
- [CLI 命令参考](#cli-命令参考)
- [手动安装（不使用 CLI）](#手动安装不使用-cli)
- [作为 PWA 应用安装](#作为-pwa-应用安装)
- [详细功能说明](#详细功能说明)
- [API 一览](#api-一览)
- [目录结构](#目录结构)
- [常见问题](#常见问题)

---

## 功能一览

| 模块 | 能力 |
| --- | --- |
| 预设生成 | 144 个内置音色，按来源 / 性别 / 年龄 / 特质 / 语言 / 方言筛选，分页浏览、一键试听与生成 |
| 语音设计 | 用自然语言描述（音高、语速、情绪、口音等）"设计"一个音色，内置官方标签与多说话人示例 |
| 音色克隆 | 上传参考音频（wav / mp3 / m4a 等）或**在线录音** + 参考文字，零样本复刻音色；支持保存为"我的音色" |
| 我的音色 | 参考音频落盘永久保存，可设名称 / 性别 / 年龄 / 特质 / 方言 / 图标 / 试听文案，随时复用或删除 |
| 资源管理 | 列出本机全部生成产物（每页 10 条分页），每行波形预览、播放 / 暂停、倍速、下载、删除；点击弹窗查看当时的合成文本 |
| 自定义特质 | 在保存音色时新增特质（≤6 汉字或 ≤12 字母、无空格），自动同步到筛选器 |
| 播放器 | 波形可视化、播放 / 暂停、音量、倍速（1x→1.25x→2x→0.5x）、下载音频 |
| 高级设置 | 官方生成参数：speed、duration、num_step、guidance_scale、denoise、preprocess_prompt、postprocess_output |
| 引擎管理 | 服务的启动 / 停止统一交给 `ovs` CLI；模型在首次生成时按需加载以节省内存，状态栏显示设备与运行状态 |
| PWA | 可安装到桌面，独立窗口运行，静态资源缓存，离线可用；背景带缓慢流动的晕染动效 |

---

## 界面速览

顶部是引擎状态与安装按钮（启停由 CLI 负责）；四个标签页分别是预设生成、语音设计、音色克隆与资源管理；背景是缓慢流动的晕染光斑。

```
┌─────────────────────────────────────────────────────────┐
│  把想说的话，交给 OmniVoice              引擎待命 [安装]    │
├─────────────────────────────────────────────────────────┤
│  [预设生成]  [语音设计]  [音色克隆]  [资源管理]             │
├──────────┬──────────────────────────────┬────────────────┤
│ 筛选音色  │  音色卡片网格（分页）          │  波形播放器     │
│ 来源      │                              │  播放/音量/倍速  │
│ 性别/年龄 │  ┌────┐ ┌────┐ ┌────┐        │  ────────────   │
│ 特质      │  │试听│ │    │ │    │        │  高级设置(折叠)  │
│ 语言/方言 │  └────┘ └────┘ └────┘        │                │
└──────────┴──────────────────────────────┴────────────────┘
```

---

## 快速开始（pipx + ovs）

推荐用 [pipx](https://pipx.pypa.io/) 安装 CLI：它会在隔离环境里安装命令，不污染系统 Python，装完后在任何目录都能用 `ovs`。需要 **Python 3.10–3.12**（推荐 3.12）。CLI 是轻量的，真正跑模型的运行时（含 PyTorch 等重依赖）由 `ovs install` 单独安装到 `~/.omnivoice/venv`，两者互不干扰。

### 1. 安装 pipx

```bash
# macOS
brew install pipx && pipx ensurepath

# Windows（PowerShell）
python -m pip install --user pipx
python -m pipx ensurepath

# 或用系统包管理器：sudo apt install pipx（Linux）
```

安装后**重开终端**，让 PATH 生效。

### 2. 安装 CLI

```bash
# 从 GitHub 安装（推荐）
pipx install git+https://github.com/Tinyuen/omnivoice-studio.git

# 或：先克隆再本地安装（便于开发/改代码）
git clone https://github.com/Tinyuen/omnivoice-studio.git
cd omnivoice-studio
pipx install .
```

完成后会注册两个等价命令：`omnivoice-studio` 和简写 `ovs`。

### 3. 一键安装运行环境

```bash
ovs install
```

该命令会交互式确认几个选项（**直接回车即用默认值**）：

- **设备**：默认 `auto`，自动按 MPS（Apple）→ CUDA → CPU 检测；也可指定 `mps` / `cuda` / `cpu`；
- **端口**：默认 `7870`。

然后自动完成：创建 `~/.omnivoice/venv` → 按设备安装合适的 PyTorch → 安装应用依赖 → 从 ModelScope 下载约 3 GB 模型。已有模型时可用 `ovs install --no-model` 跳过下载。

### 4. 启动 / 访问

```bash
ovs start
```

服务在后台启动，端口就绪后自动打开浏览器 <http://127.0.0.1:7870>。若不想自动打开：`ovs start --no-browser`。

停止服务：`ovs stop`。查看状态：`ovs status`。

### 数据放在哪里

CLI 把所有运行数据统一放在 `~/.omnivoice/`（Windows 为 `%USERPROFILE%\.omnivoice\`）：

```
~/.omnivoice/
├── config.json              # 配置（端口/设备/浏览器）
├── venv/                    # 推理运行时（torch / omnivoice 等）
├── models/OmniVoice/        # 模型权重
├── data/
│   ├── voices/              # 我的音色、自定义特质
│   └── outputs/             # 生成的音频 + index.json（资源管理元数据）
└── run/
    ├── daemon.pid           # 后台进程 PID
    └── server.log           # 服务日志
```

设置环境变量 `OMNIVOICE_HOME` 可整体改到别的位置（例如外接硬盘）。

---

## CLI 命令参考

| 命令 | 说明 |
| --- | --- |
| `ovs install` | 安装运行时、依赖与模型（`--no-model` 跳过模型、`--device`、`--port`） |
| `ovs start` | 后台启动（`--port` 临时改端口、`-f` 前台运行、`--no-browser`） |
| `ovs stop` | 停止服务 |
| `ovs restart` | 重启服务 |
| `ovs status` | 查看状态、PID、设备、运行时/模型是否就绪 |
| `ovs logs` | 查看日志（`-n 100` 指定行数、`-f` 实时跟踪） |
| `ovs doctor` | 环境自检（系统/Python/依赖/模型/端口） |
| `ovs config show` | 显示配置 |
| `ovs config set <键> <值>` | 改配置，如 `ovs config set port 7880`、`set device cpu`、`set browser false` |
| `ovs voices list` | 列出已保存的自定义音色 |
| `ovs voices export [-o 文件.zip]` | 导出音色备份 |
| `ovs voices import <文件.zip>` | 导入音色备份 |
| `ovs uninstall` | 卸载运行时（`--keep-data` 保留音色/音频） |
| `ovs --version` | 版本信息 |

> 所有命令均可用全称 `omnivoice-studio` 代替 `ovs`，例如 `omnivoice-studio start`。

###  macOS / Linux 双击启动

项目根目录的 `start-omnivoice-studio.command` 是一个薄封装，内部转调 `ovs start`（不维护第二套逻辑）。双击或执行即可：

```bash
chmod +x start-omnivoice-studio.command   # 首次需要
./start-omnivoice-studio.command
```

Windows 用户安装 pipx 后直接用 `ovs start`（或在 PowerShell 里执行），无需 `.command` 脚本。

---

## 手动安装（不使用 CLI）

如果你不想用 CLI，也可以按传统方式手动搭建。需要 **Python 3.10–3.12**（推荐 3.12）。

### 1. 克隆并创建虚拟环境

```bash
git clone https://github.com/Tinyuen/omnivoice-studio.git
cd omnivoice-studio
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
python -m pip install --upgrade pip
```

### 2. 安装 PyTorch

按硬件从 [PyTorch 官网](https://pytorch.org/get-started/locally/) 选择命令（**先装 torch 再装其余依赖**）：

```bash
pip install torch torchaudio                                              # Apple Silicon
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu124  # NVIDIA CUDA
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu    # 仅 CPU
```

### 3. 安装依赖并下载模型

```bash
pip install -r requirements.txt
pip install modelscope
python - <<'PY'
from modelscope import snapshot_download
snapshot_download('k2-fsa/OmniVoice', local_dir='models/OmniVoice')
PY
```

模型目录应包含 `config.json`、`model.safetensors`（~2.2 GB）、`tokenizer.json`、`chat_template.jinja` 与 `audio_tokenizer/`。

### 4. 启动

```bash
cd app
python server.py --port 7870
```

浏览器打开 <http://127.0.0.1:7870>。Ctrl+C 停止。

可用环境变量：

| 变量 | 作用 | 示例 |
| --- | --- | --- |
| `OMNIVOICE_MODEL` | 指定模型目录 | `/path/to/OmniVoice` |
| `OMNIVOICE_DEVICE` | 强制推理设备 | `mps` / `cuda` / `cpu` |
| `OMNIVOICE_DATA_DIR` | 指定音色/音频数据目录 | `/path/to/data` |

不设置设备时自动检测：**MPS（Apple）→ CUDA → CPU**。

---

## 作为 PWA 应用安装

在 Chrome / Edge 中打开应用后，地址栏右侧会出现"安装"图标，点击即可安装为桌面应用；也可使用页面右上角的 **安装** 按钮。安装后：

- 独立窗口运行，无浏览器地址栏，像原生 App；
- 静态资源被缓存，可离线打开界面（生成仍需本机服务运行）。

> 若修改了前端代码界面没变化，按 `Cmd/Ctrl + Shift + R` 强制刷新即可。

---

## 详细功能说明

### 1. 预设生成

开箱即用的 144 个音色：基础音色 + 12 种方言（每种方言 9 个性别 / 年龄组合）。左侧筛选器支持按**来源、性别、年龄、特质、语言、方言**任意组合筛选，标题旁实时显示结果数量；无结果时显示居中的空状态提示。

- 点卡片：选中该音色，右侧输入文本即可生成；
- 点卡片左上角播放键：用该音色的试听文案快速试听；
- "我的音色"卡片右上角提供试听与删除（删除有二次确认弹窗）。

### 2. 语音设计

用自然语言描述你想要的音色。例如：

```
A warm, gentle female voice with a slightly breathy tone, speaking slowly and clearly.
```

可插入官方多说话人示例，并使用官方非语言标签（如 `[laughter]`、`[sigh]`、`[surprise-ah]` 等）控制笑声、叹气、惊讶等表现力。支持中文、英语、日语、韩语、粤语等多种语言。

### 3. 音色克隆

提供一段参考音频（几秒到几十秒），填写这段音频对应的文字，模型即可零样本复刻音色来朗读任意新文本。参考音频有两种录入方式，通过卡片顶部的 **上传文件 / 在线录音** 切换：

- **上传文件**：支持 wav / mp3 / **m4a** 等常见格式（后端用内置 ffmpeg 自动转码为 24 kHz 单声道 wav，无需系统安装 ffmpeg）；
- **在线录音**：点击"开始录音"，用麦克风录一段清晰人声，再次点击结束，可试听后使用（需要浏览器授予麦克风权限，PWA/局域网地址下需 HTTPS 或 localhost）；
- 参考音频与文字输入完成后，会出现 **保存为我的音色** 按钮。

### 4. 保存为"我的音色"

点击 **保存为我的音色** 弹出表单，可设置：

- **名称**：仅中文 / 英文 / 数字，最多 8 汉字或 16 英文数字字符；
- **图标**（选填）：jpg / jpeg / png，不传则用默认首字母图标；
- **性别 / 年龄 / 特质 / 方言**：用于筛选与备注（音色本身由参考音频决定）；
- **特质**：可多选，也可点"＋ 新增特质"自定义（≤6 汉字或 ≤12 字母、无空格），新增后自动同步到筛选器；
- **试听文案**：在"预设生成"中试听该音色时使用，留空则用参考音频文字。

保存后，音色数据落盘（使用 CLI 时为 `~/.omnivoice/data/voices/`，手动运行时为项目 `app/voices/`）：

```
voices/
├── index.json                   # 音色元数据
├── traits.json                  # 自定义特质
├── <id>.wav                     # 参考音频（转码后）
└── <id>_icon.png                # 自定义图标（如有）
```

**永久保存**：关闭软件、重启服务、甚至升级 CLI 都不会丢失，只有主动删除才会移除。可用 `ovs voices export` 备份、`ovs voices import` 恢复。

### 5. 播放器与高级设置

- 波形可视化 + 播放 / 暂停 + 音量滑块 + 倍速切换 + 下载；
- 高级设置折叠面板包含官方 7 个生成参数：`speed`、`duration`、`num_step`、`guidance_scale`、`denoise`、`preprocess_prompt`、`postprocess_output`。

### 6. 资源管理

"资源管理"标签页列出本机已生成的**全部音频产物**，按生成时间倒序排列，每页最多 10 条，支持翻页。每一行是一条音频，包含：

- **波形图**：自动绘制波形，点击波形可跳转播放进度；
- **播放 / 暂停**、**倍速**（1x→1.25x→2x→0.5x）、**下载**、**删除**（带二次确认）；
- **查看文本**：点击行末操作区的查看按钮（眼睛图标），弹窗展示这条音频当时的合成文本、模式、时长与时间；文案不直接占据列表空间；新生成的产物会自动记录文本，CLI 切换前遗留的历史产物仍会列出（文本显示为"未记录"），不会丢失。

产物数据位于 `~/.omnivoice/data/outputs/`（手动运行时为项目 `app/outputs/`），元数据在 `index.json`。删除产物只移除对应文件，不影响音色库。

---

## API 一览

服务基于 FastAPI，除页面外提供以下接口（供二次开发）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/status` | 引擎状态（是否加载、设备、运行时长） |
| POST | `/api/start` | 加载模型 |
| POST | `/api/stop` | 卸载模型释放内存 |
| GET | `/api/presets` | 内置预设列表 |
| GET | `/api/options` | 语言 / 方言 / 标签 / 特质等选项 |
| POST | `/api/traits` | 新增自定义特质 |
| GET | `/api/voices` | 我的音色列表 |
| POST | `/api/voices/save` | 保存我的音色 |
| DELETE | `/api/voices/{id}` | 删除我的音色 |
| GET | `/api/outputs` | 生成产物列表（含文本 / 模式 / 时长） |
| DELETE | `/api/outputs/{name}` | 删除一条生成产物 |
| POST | `/api/generate` | 生成音频（design / clone 模式） |

接口文档：服务运行后访问 <http://127.0.0.1:7870/docs>。

---

## 目录结构

```
omnivoice-studio/
├── README.md                       # 本文档
├── pyproject.toml                  # pipx / pip 打包配置，定义 ovs 命令
├── requirements.txt                # 推理运行时依赖
├── start-omnivoice-studio.command  # macOS 双击启动（薄封装，转调 ovs）
├── .gitignore
├── ovs_cli/                        # CLI 源码（轻量，pipx 安装这部分）
│   ├── cli.py                      # 命令入口（所有 ovs 命令）
│   ├── installer.py                # install / uninstall / doctor
│   ├── daemon.py                   # start / stop / status / logs（跨平台进程管理）
│   ├── paths.py                    # 跨平台路径与配置
│   ├── voices.py                   # 音色导入导出
│   └── __main__.py                 # 支持 python -m ovs_cli
├── app/                            # 服务源码（随 CLI 一起打包）
│   ├── server.py                   # FastAPI 后端：引擎管理、音色持久化、生成接口
│   ├── static/                     # 前端（原生 HTML/CSS/JS）
│   │   ├── index.html
│   │   ├── app.js
│   │   ├── styles.css
│   │   ├── manifest.webmanifest    # PWA 配置
│   │   ├── sw.js                   # Service Worker 缓存
│   │   └── icons/                  # PWA 图标
│   ├── voices/                     # 手动运行时的数据（CLI 用 ~/.omnivoice/data）
│   └── outputs/
```

> CLI 安装后，运行时数据统一放在 `~/.omnivoice/`（见「快速开始 → 数据放在哪里」），与源码目录分离，升级 CLI 不会丢音色。

> 产品官网为独立仓库，已拆分至 `../omnivoice-studio-website/`（纯静态站点，可直接部署到 Cloudflare Pages），详见该目录的 README。

---

## 常见问题

**Q：`ovs` 命令找不到？**
确认已 `pipx install .` 且执行过 `pipx ensurepath`，然后**重开终端**。或检查 `~/.local/bin`（macOS/Linux）是否在 PATH 中。

**Q：启动时报缺少 `omnivoice` 或 `torch`？**
先执行 `ovs install` 安装运行时；若用手动方式，按"手动安装"第 2、3 步先装 PyTorch 再装 `requirements.txt`。`torch` 版本需 ≥2.4。用 `ovs doctor` 可快速定位缺什么。

**Q：端口被占用 / 想换端口？**
`ovs config set port 7880` 后重启，或临时 `ovs start --port 7880`。用 `ovs status` 看当前端口。

**Q：Windows 上怎么启动？**
安装 pipx 后直接用 `ovs start` / `ovs stop`，无需 `.command` 脚本。服务管理内部用 `taskkill`，与 macOS 体验一致。

**Q：m4a 参考音频克隆没反应？**
已内置 ffmpeg（imageio-ffmpeg）自动转码。若仍失败，看页面红色错误提示或终端 `server.py` 日志。

**Q：界面没更新 / 按钮是灰的？**
前端 JS/CSS 已设置为网络优先加载，通常刷新即可。若异常按 `Cmd/Ctrl + Shift + R` 强制刷新，让 Service Worker 更新到最新版本。

**Q：生成很慢或内存占用高？**
首次生成需加载约 3GB 模型，稍慢属正常。不用时点"停止"卸载模型释放内存，下次生成会自动重新加载。

**Q：能在没有独立显卡的 Mac / PC 上跑吗？**
可以。代码会自动检测设备并回退到 CPU，只是生成速度较慢。Apple Silicon 走 MPS 加速，速度最佳。

**Q：我的音色会上传云端吗？**
不会。所有文本、参考音频与生成结果都只在本机处理与保存。

---

## 技术栈

OmniVoice 0.2.1 · PyTorch · FastAPI · Typer/Rich（CLI）· pipx · 原生 HTML/CSS/JS · PWA · Service Worker · Web Audio API

## 致谢

- [OmniVoice](https://github.com/k2-fsa/OmniVoice) — 开源零样本语音合成模型
- 模型权重来自 [ModelScope k2-fsa/OmniVoice](https://www.modelscope.cn/models/k2-fsa/OmniVoice)

## 许可证

本项目为 OmniVoice 的图形界面封装，遵循上游 OmniVoice 项目的开源许可。请在合规前提下使用，勿用于伪造他人声音等不当用途。
