# MSU2 Web Console

面向 **MSU2 / MSU2_MINI USB 小屏**（160×80）的 Linux 网页管理平台：插上屏幕即自动发现，
浏览器里完成实时预览、拖拽布局、横竖屏、多页面轮播、图片 / GIF / 视频播放、
系统监控看板（CPU / 内存 / Swap / 磁盘 / 温度 / 网络 / 进程榜）与离线槽位烧录。

一套代码同时支持 **x86_64 / arm64 / armv7 Linux**，只跑一个 Python 服务（systemd），
无桌面环境、无外网 CDN 依赖。

![总览](docs/screenshots/dashboard.png)
![布局编辑](docs/screenshots/editor.png)
![布局编辑（浅色）](docs/screenshots/editor-light.png)
![模板库](docs/screenshots/templates.png)

```
┌──────────────────────── 浏览器 http://<主机>:8095 ────────────────────────┐
│  总览  ·  布局编辑  ·  媒体库  ·  页面轮播  ·  设备信息  ·  设置  ·  API   │
└───────────────────────────────┬──────────────────────────────────────────┘
                                │ HTTP / SSE
                     ┌──────────┴──────────┐
                     │  msu2-web  (Flask)  │
                     │  渲染 / 布局 / 媒体  │
                     └──────────┬──────────┘
                                │ USB CDC-ACM (115200 8N1, 6 字节协议包)
                     ┌──────────┴──────────┐
                     │  MSU2_MINI 160×80   │
                     │ CH32X033F8P6 + ST7735S │
                     └─────────────────────┘
```

---

## 1. 硬件速查

| 项目 | 参数 |
|---|---|
| 屏幕 | 0.96 寸 160×80 RGB565，SPI 24 MHz |
| 显示驱动 IC | **ST7735S** |
| 主控 MCU | **沁恒 CH32X033F8P6**（RISC-V 48 MHz，64 KB Flash / 20 KB SRAM，内置 USB CDC-ACM） |
| USB ID | `1a86:fe0c`（`/dev/ttyACM*`） |
| 外挂 Flash | **P25D80(H)** 1 MB SPI NOR（256 B/页 × 4096 页） |
| 触摸按键 | 单电极，ADC 通道 9 |
| 背光 | MSU2_MINI 无硬件背光 PWM（本服务用软件压暗；MSU2 PRO 预留命令） |

协议、Flash 分区与真机实测细节见 [docs/protocol.md](docs/protocol.md)。

---

## 2. 功能

### 设备管理
- **热插拔自动发现**：后台每秒扫描串口（VID `1a86` / PID `fe0c` 优先），插上 ≤2 s 出现，拔掉自动标记/重连。
- 握手读取 SFR：固件版本、分辨率（`Lcd_X/Lcd_Y`）、Flash 型号、UID、状态。
- 心跳保活（设备 5 s 无流量会回离线模式）；断线自动重连、手动重连、重新扫描。
- 多设备支持：每台独立当前页 / 方向 / 镜像 / 亮度 / 触摸动作。
- 模拟设备模式（`--sim`）：无硬件也能编辑、预览与跑测试。
- 0°/180° 硬件翻转、90°/270° 竖屏软件预旋、水平/垂直镜像、软件亮度、防烧屏随机偏移。
- 触摸按键：单击 / 双击 / 长按 → 可配动作（切页、翻转、暂停播放、清屏…）。
- 设备诊断：SFR 变量表、Flash 分区与离线目录、收发统计、运行日志。
- **虚拟屏幕预览**：每个页面（包括设置页）右下角都有「虚拟屏幕」小窗，实时模拟真实屏幕的最终显示
  （横竖屏、180° 翻转、镜像、亮度、当前布局/页面），改配置时立即变化。

### 界面与体验（v2.1）
- **深色 / 浅色 / 跟随系统**主题：顶栏一键切换，设置页三档可选；颜色全部走 CSS 令牌，
  浏览器本地保存（`localStorage.msu2_theme`），首帧前解析不闪屏；屏幕预览始终黑底。
- **布局编辑器 v2.1**（单屏三栏，1440 宽不滚动）：
  - 顶栏动作分组：布局选择 / 名称 / 未保存标记 → 新建 / 复制 / 模板库 / 回收站 / 删除 →
    横竖屏 → 撤销 / 重做 / 保存 / **保存并应用**。
  - 中央画布**自动适应窗口**（1440→4× 640px，1280→3×，不再横向裁切），也可手动 3/4/5/6×；
    底部工具条：实时数据 / 真机效果预览切换（真机效果按当前设备翻转/镜像/亮度渲染草稿）、
    网格吸附 关/2/4px、缩放。
  - 左栏「组件库 / 图层」标签页：12 个带图标组件，点击或**拖到画布落点**添加；图层列表显示上层在前，
    可点选、显示/隐藏、上移/下移。
  - 右栏 Inspector：选中组件时头部直接复制/显隐/删除，属性分「位置与尺寸（含 6 个对齐按钮）/
    内容 / 样式」，颜色带预设色板，文本组件提示可用变量；未选中时是布局属性（名称、背景色、
    尺寸、组件数、来源模板）与快捷键提示。
  - 画布交互：拖拽、右/下/右下三个缩放手柄、拖动时**吸附画布与其它组件并显示参考线**、
    方向键微调（Shift ×5）、`Ctrl+Z/Y`、`Ctrl+D` 复制、`Ctrl+S` 保存、`Del` 删除、`Esc` 取消；
    空布局有引导，离开页面前提醒未保存。
- **模板库（39 个内置模板 + 自定义模板）**：
  - 明确三者关系：**组件**是积木，**模板**是组件预排好的成品方案，**布局**是用模板/空白创建的可编辑实例；
    用模板新建会复制为独立布局并记录 `template_id`（只记来源，不联动），模板卡片显示「已用于 N 个布局」。
  - 分类「监控 18 / 时钟 5 / 信息 7 / 展示 6 / 极简 3」，横屏 25 + 竖屏 14，覆盖全部 12 种组件；
    模板库弹窗支持分类筛选、搜索、真实数据缩略图、描述、组件数、尺寸、使用数。
  - 支持「当前布局另存为模板」、自定义模板删除；内置模板只读。API 可导出模板 JSON。
- **回收站**：删除布局默认软删除到 `data/trash/`（可恢复）；顶栏「回收站」列出已删布局，
  可一键恢复（id 冲突自动加后缀）或彻底删除 / 清空；`DELETE /api/layouts/<id>?permanent=1` 硬删除。
- **布局与页面**：12 种组件（指标卡、文本模板、时钟、进程榜、趋势图、进度条、仪表、列表、跑马灯、
  二维码、图片、色块）；横屏 160×80 与竖屏 80×160；新建 / 复制 / 删除 / JSON API 导入导出；
  页面顺序、每页时长、启用/禁用、自动轮播、当前页高亮；实时数据预览随属性即时刷新。

### 默认看板（可改）
- **主机总览**：主机名 + 时钟；CPU%（总 + 每核迷你条）；内存（% + used/total + **Swap%**）；
  磁盘 `/%`；CPU 温度；网络 ↓/↑ 速率。
- **进程榜 · CPU / 内存**：Top 进程（名称、CPU%、内存%、RSS）。
- **磁盘与网络**：各挂载点使用率、磁盘读写速率、网络上下行速率。
- 默认 4 页轮播（5 秒一页，可关）。

### 媒体中心
- 图片上传 / 投放（`contain` / `cover` / `stretch`）。
- **GIF** 逐帧播放。
- **视频**：上传或本地文件 → ffmpeg 解码 → 160×80 推流（播放 / 暂停 / 停止 / 循环 / 帧率 / 静音），
  支持 MP4 / WebM / MKV / MOV / AVI 等 ffmpeg 支持的格式。
- 幻灯片：多选媒体 + 间隔 + 循环。
- 媒体库：缩略图（视频自动抽帧）、大小 / 分辨率 / 时长 / 帧数、删除。
- **离线槽位烧录**：单图写入 Flash 页 3826（Slot2 离线静图），或 36 帧动图写入页 0–3599
  （Slot1 离线圈动图）——拔掉电脑后设备仍显示（带确认与进度）。
- 投屏 / 外部数据：REST API 推媒体、切页、文本/布局；`GET /api/events` SSE 状态流。

### 系统监控指标
CPU 总/每核/频率、Load 1m、内存、Swap、磁盘使用率（所有挂载点）、磁盘读写速率、
网络 ↓/↑ 速率与累计、温度（coretemp / k10temp / cpu_thermal / hwmon，含 NVMe/主板传感器列表）、
电池、uptime、主机名、内网 IP、进程数、Top 进程（CPU / 内存）、Ping 延迟（可选）、
天气（Open-Meteo，可选）、农历/星期/日期。

---

## 3. 快速开始

### 3.1 一键部署（推荐）

```bash
git clone git@github.com:shixiuhai/MSU2.git
cd MSU2
sudo bash deploy/install.sh
```

脚本会：创建 `.venv` → `pip install -e .` → 生成 `~/MSU2/data`（可改） →
复制 `.env.example` 为 `.env` → 写入 `/etc/systemd/system/msu2-web.service`（绝对路径）→
`systemctl enable --now msu2-web`。

打开 `http://<主机IP>:8095/` 即可看到控制台（248 本机：<http://localhost:8095/>）。

其它用法：

```bash
bash deploy/install.sh --no-start   # 只安装、不启动
sudo bash deploy/install.sh --uninstall
systemctl restart msu2-web && journalctl -u msu2-web -f
```

### 3.2 手动运行（开发）

```bash
cd ~/MSU2
python3 -m venv .venv && .venv/bin/pip install -e .
MSU2_WEB_DATA=$PWD/data .venv/bin/python -m msu2_web --port 8095          # 真实设备
.venv/bin/python -m msu2_web --port 8095 --sim                           # 模拟屏（无硬件）
```

标准入口是 **`python -m msu2_web`**（`src/msu2_web/__main__.py`），也可以用 console script
`msu2-web`（安装后可用）。仅开发时可用 `PYTHONPATH=src python3 -m msu2_web` 免安装运行。

### 3.3 目录结构（src layout）

```
MSU2/
├── pyproject.toml             # 打包元数据：msu2-web、console script、依赖
├── src/msu2_web/
│   ├── __main__.py            # python -m msu2_web 入口
│   ├── protocol.py            # 6 字节 MSN v1 协议、帧编码、解码器（模拟屏）
│   ├── device.py              # 串口发现 / 握手 / 心跳 / 帧发送 / SFR / Flash / 模拟设备
│   ├── metrics.py             # psutil + hwmon 指标采集、进程榜、历史序列、天气/ping
│   ├── renderer.py            # 160×80 画布、12 种组件、字体、RGB565、旋转变换
│   ├── defaults.py            # 内置布局 / 页面 / 39 个分类模板
│   ├── layouts.py             # 布局/页面/设置/媒体索引持久化（JSON 原子写）
│   ├── media.py               # 媒体库、GIF/视频(ffmpeg) 解码、幻灯片
│   ├── service.py             # 设备管理器、渲染循环、播放线程、触摸、烧录、预览
│   ├── server.py              # Flask 路由 + SSE + waitress 启动 + .env 加载
│   └── static/                # index.html / app.js / style.css（原生无构建 SPA，深/浅主题令牌）
├── deploy/                    # msu2-web.service.in + install.sh
├── docs/                      # 架构、协议、测试、调研、需求
├── tests/                     # 单元 / API / 浏览器 E2E / 真机测试
├── data/                      # 运行时数据（gitignore）：layouts/ media/ state.json 日志
├── .env.example               # 环境变量模板
├── requirements.txt           # 兼容传统 pip install -r
├── MSU2_LINUX.py              # 最早的独立监控脚本（保留）
└── MSU2-LINUX-1.py            # 带 CPU 温度的版本（保留）
```

---

## 4. 配置

### 4.1 环境变量（`.env` / systemd `EnvironmentFile`）

| 变量 | 默认 | 说明 |
|---|---|---|
| `MSU2_WEB_HOST` | `0.0.0.0` | 监听地址 |
| `MSU2_WEB_PORT` | `8095` | 监听端口 |
| `MSU2_WEB_DATA` | `~/.local/share/msu2-web`（install.sh 设为 `<项目>/data`） | 数据目录（绝对路径） |
| `MSU2_PORT` | 自动 | 强制指定串口，如 `/dev/ttyACM0` |
| `MSU2_WEB_SIMULATE` | 空 | `1` = 使用模拟设备，不访问串口 |
| `MSU2_WEB_ENV` | `<cwd>/.env` | 指定 .env 文件路径 |

命令行参数：`--host`、`--port`、`--data`、`--sim`、`--no-serial`、`--port-device`、`--debug`。

### 4.2 运行时数据（`data/`）

```
data/
├── state.json            # 全局设置、页面、设备设置、媒体索引
├── layouts/<id>.json     # 每个布局一个 JSON（可单独备份/导入）
├── templates.json        # 用户「另存为模板」的自定义模板
├── trash/<id>-<ts>.json  # 回收站（软删除的布局，可恢复）
├── media/<id>.<ext>      # 上传的图片 / GIF / 视频
└── msu2-web.log          # 滚动日志（1 MB × 3）
```

首次启动自动写入默认布局（主机总览横/竖、进程榜横/竖、磁盘网络）与 4 个默认页面。
恢复出厂：停服务后删除 `data/` 再启动即可。

### 4.3 设置项（Web「设置」页 / `POST /api/settings`）

刷新间隔（0.2–30 s）、轮播开关 / 间隔、全局亮度、防烧屏、竖屏旋转方向、Ping 目标、
天气城市、访问令牌（设置后 API 需要 `X-API-Token` 或 `?token=`）。
每台设备：安装方向（横/竖）、180° 翻转、水平/垂直镜像、亮度、触摸按键映射。

---

## 5. 布局 JSON 示例

```json
{
  "id": "overview",
  "name": "主机总览",
  "width": 160, "height": 80,
  "background": "#000000",
  "widgets": [
    {"id": "cpu", "type": "metric", "x": 2, "y": 11, "w": 156, "h": 18,
     "metric": "cpu", "label": "CPU", "color": "#34d399", "font_size": 11,
     "show_bar": true, "show_cores": true},
    {"id": "proc", "type": "process", "x": 2, "y": 11, "w": 156, "h": 68,
     "sort": "cpu", "top_n": 4, "font_size": 9}
  ]
}
```

组件类型与字段详见 [docs/architecture.md](docs/architecture.md#5-组件库与布局-schema)。

---

## 6. API

完整列表在 Web「API 接口」页与 [docs/architecture.md](docs/architecture.md#6-http-api)；
常用示例：

```bash
# 状态 / 指标
curl http://localhost:8095/api/state
curl http://localhost:8095/api/metrics

# 切页
curl -X POST http://localhost:8095/api/devices/<id>/page \
  -H 'Content-Type: application/json' -d '{"page_id":"overview"}'

# 上传并播放视频
curl -F file=@demo.mp4 http://localhost:8095/api/media
curl -X POST http://localhost:8095/api/devices/<id>/play \
  -H 'Content-Type: application/json' -d '{"media_id":"<id>","fit":"contain","loop":true,"fps":12}'

# 模拟面板预览（覆盖设置即时看效果）
curl -o sim.png 'http://localhost:8095/api/devices/<id>/simulated.png?scale=3&flip=1'

# SSE 状态流
curl -N http://localhost:8095/api/events
```

---

## 7. 开发与测试

```bash
# 单元 + API 测试（不需要硬件）
python3 -m unittest discover -s tests -p 'test_*.py'

# 浏览器 E2E（需要 Chrome）
node tests/e2e_web.js http://127.0.0.1:8095

# 真机测试（需要插入 MSU2；默认只读，不改 Flash）
python3 tests/test_real_device.py
```

测试计划、覆盖矩阵与实测数据见 [docs/testing.md](docs/testing.md)。

---

## 8. 排障

| 现象 | 处理 |
|---|---|
| 网页显示「未检测到设备」 | `lsusb | grep 1a86` 确认屏已插；`ls /dev/ttyACM*`；查看日志 `journalctl -u msu2-web -f` |
| 串口被占用 | 只能有一个程序占 `/dev/ttyACM*`（旧脚本、另一个 msu2-web 实例都会冲突） |
| 画面长时间不刷新 | 看「总览」的刷新年龄；设备 5 s 无流量会回离线模式，服务会自动重连 |
| 亮度调了没反应 | MSU2_MINI 没有背光 PWM，服务用软件压暗（画面变暗），不是硬件调光 |
| 视频卡 / 帧率低 | 降低「视频帧率」（默认 12）；全屏高变化画面受 USB 带宽与设备刷新限制 |
| 网页打不开 | `systemctl status msu2-web`；确认 8095 端口未被占用（`ss -ltnp | grep 8095`） |
| Flash 烧录 | 会擦写对应分区；界面有确认提示。烧录中不要拔线，失败可重烧 |

---

## 9. 许可

MIT License（见 [LICENSE](LICENSE)）。

参考与调研：
- [docs/research-comparable-screens.md](docs/research-comparable-screens.md) — 同类小屏幕能力调研
- [docs/research-ui-2026-12-31.md](docs/research-ui-2026-12-31.md) — 布局编辑器交互与亮色主题调研
- [docs/research-firmware-2026-12-31.md](docs/research-firmware-2026-12-31.md) — 固件升级/重写调研与结论
