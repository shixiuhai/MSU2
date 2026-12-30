# 同类小屏幕能力调研（2026-12-31）

> 目的：为 MSU2 全面重构（Linux 单 Web 服务 + 布局管理 + 媒体播放）提供功能清单依据。
> 方法：通读同类开源项目 README/源码说明（GitHub），对照官方固件更新指南与本机真机探测；
> 性能数字来自本机 248 上 MSU2_MINI 真机实测（2026-12-31 凌晨）。

## 1. 我们的硬件（实测 + 官方指南 + 固件资料）

| 项目 | 结论 | 依据 |
|---|---|---|
| 屏幕 | 0.96 寸 160×80，RGB565，SPI 模式 3，24 MHz | 官方《固件更新指南》、Open_MSU2_MINI_FW |
| 显示驱动 IC | **ST7735S** | TomTheDragon/Open-MSU2_MINI、hsushjk/Open_MSU2_MINI_FW |
| 主控 MCU | **沁恒 WCH CH32X033F8P6**（RISC-V RV32IMAC，48 MHz，64 KB Flash，20 KB SRAM，内置 USB 全速 CDC-ACM） | 官方《固件更新指南》、Open_MSU2_MINI_FW；USB 描述符 Product 串为 `CH32x035`（同家族） |
| USB ID | `1a86:fe0c`（CDC-ACM → `/dev/ttyACM0`）；社区自制固件改 PID 为 `fe0d` | 本机 `lsusb` / `dmesg` |
| 外部 Flash | **P25D80(H)**，1 MB SPI NOR，256 B/页，共 4096 页 | 官方指南；SFR `Flash_Info` 读回 0x8513 |
| 触摸按键 | 单电极，ADC 通道 9（按下电压降低） | 官方老上位机 `Read_ADC_CH(9)`；Open_MSU2_MINI |
| 背光 | **MSU2_MINI 无背光 PWM 控制**（PRO 有 `02 03 12` 命令，MINI 固件忽略）；亮度只能软件压暗 | Open-MSU2_MINI 实测；老上位机无亮度命令 |
| 握手 | 设备空闲时每 100 ms 广播 `00 4D 53 4E vv`（如 `\x00MSN01`）；主机发 `\x00MSNCN`，设备原样回显 | 本机实测；Open-MSU2_MINI |
| 协议帧 | **所有包固定 6 字节**；坐标/尺寸/颜色命令 `02 ...`，像素数据 `04 ii d0..d3`，Flash `03 ...`，SFR `00 30 ...`，ADC `08 ch ...` | 老上位机源码 + Open-MSU2_MINI 协议表 |
| 掉线 | 约 5 秒无流量 → 设备回到离线模式，重新广播 MSN 横幅 | Open-MSU2_MINI |
| 波特率 | 设置 115200，实际被 USB CDC 忽略（CDC 全速 bulk 传输） | Open-MSU2_MINI；本机实测 39 KB 帧写 25–58 ms |

### 1.1 真机探测结果（`/dev/ttyACM0`）

- 横幅：`\x00MSN01`（MSN 版本 01）；握手 `\x00MSNCN` 回显。
- SFR 变量表（0x0100 起的 TLV）：`Lcd_X=160`、`Lcd_Y=80`、`Flash_Info=0x8513`（P25D80）、`MSN_UID=[0x68,0x0e]`、`MSN_Status=[1,0]`。
- 帧编码实测（128 像素 / 256 B 一块：`02 04` 设背景像素对，`04 ii` 写差异词，`02 03 08 01 00 00` 提交）：
  - 稀疏文字 UI 帧 ≈ 2.2–3.3 KB
  - 渐变色块 ≈ 8.9 KB
  - 纯噪声（最坏情况）≈ 39 KB；写入 20 帧耗时 1.17 s（≈58 ms/帧，约 17 fps 上限）
  - 原始整帧 160×80×2 = 25.6 KB
- 命令确认：`LCD_ADD` 的 ACK（`02 03 07 00 00 00`）约 0.2–4 ms 返回；ACK 不表示像素已消化完，视频播放要按实际帧率做节流。

### 1.2 Flash 分区（原厂固件）

| 页地址 | 用途 |
|---|---|
| 0–3599 | 36 帧开机/待机动图（每帧 100 页 = 25.6 KB） |
| 3651 | 32×64 ASCII 时钟字库（128 页） |
| 3820 | 开机 LOGO（160×68 单色） |
| 3826 | 离线静态图（掉电脑后显示） |
| 3926 | 相册图片 |
| 4026+ | 24×33 数码管字模（状态页） |
| 0x0FFE00 | 离线目录（32 B/条：flags、帧间隔、帧数、起始页、size） |

原厂固件离线时显示 Slot2（页 3826 / 页 0 动图），按触摸键切 Slot1；配合目录可做「不接电脑也显示的相册/动图」。
（来源：Open-MSU2_MINI README、`MSU2_MINI_MG.py` 注释、hsushjk 固件分析）

## 2. 同类项目逐一调研

### 2.1 墨砺官方原版上位机（MSU2_MINI_MG / Demo V1.6，Python + tkinter）

- 8 个页面：GIF 动图（36 帧）、数字时钟、单张相册、屏幕镜像、CPU/内存/磁盘/电池状态、网速、自定义两行图表、自定义多项数值（MiniMark DSL）。
- Libre Hardware Monitor 集成（Windows）。
- GIF/字库/背景图/相册烧录到 Flash；屏幕方向切换；触摸按键翻页；系统托盘；配置持久化。
- 只有 Windows 图形界面；截图/窗口枚举依赖 Win32；Linux 适配只有本仓库两个脚本（`MSU2_LINUX.py`、`MSU2-LINUX-1.py`）。

### 2.2 TomTheDragon/Open-MSU2_MINI（Rust，Linux/Windows/macOS 桌面 GUI）

- **屏幕镜像**（整屏/窗口/区域，最高约 60 fps，部分变化时）；**视频**（ffmpeg，最多 60 fps，可带声音）；**YouTube**（yt-dlp + ffmpeg）；GIF、图片、时钟。
- **系统监控 17 项**：CPU、每核负载、频率、GPU、VRAM、温度、内存、Swap、磁盘空间/速度、网络、电池、Load、进程数、uptime、时间；每项可配条形/历史图/数字位置，支持分页。
- **设备端两个槽位**（Slot1 图片 / Slot2 图片或 GIF，掉电脑也显示，触摸键切换）；旋转 0/90/180/270°；触摸键（短按暂停/播放，长按切换模式，双击切换 YouTube 地址）。
- 亮度 10–100%（软件压暗）；多屏同时管理；CLI（run/show/flash/bench/sysinfo）；udev 插入自动打开；托盘/自启动。
- 协议细节（6 字节命令、5 秒离线、无背光等）写得很完整，可直接借鉴。

### 2.3 duma520/MSU2_MINI_V3_Rust（Windows 桌面 GUI + 本地 HTTP/TCP/UDP/MQTT API）

- **56 页 = 横屏 28 页 + 竖屏 28 页**（竖屏独立排版，不是简单旋转）：
  动图、时钟（指针/数字 + 农历 + 节日）、相册、屏幕镜像、摄像头、CPU/内存/磁盘/电池、网络流量图、自定义两图表、自定义多项数值、关于、**跑马灯**、磁盘读写速度、**网络延迟 ping**、**进程监控（Top N）**、**番茄钟**、**纪念日**、**待办事项**、**世界时钟**、**农历**、**仪表盘**、**硬件详细信息（温度/风扇/电压/功耗）**、**天气**、**加密货币行情**、**热搜榜**、**电池状态**、**音乐播放信息**、**API 投屏页**、**DeepSeek 余额**。
- 设置：采集帧率、刷新间隔（50–5000 ms）、能效等级、**防烧屏**（随机偏移 1–2 px）、实时预览、每屏独立页面、分辨率自动检测、竖屏朝向翻转、**页面轮播**、**屏幕关闭超时**、开机自启。
- **触摸按键动作可配置**：单击 / 双击 / 长按 → 下翻页 / 上翻页 / 切换方向 / 切换页面 / 无操作。
- **配色系统**：261 套色系 / 2057 色、自定义方案、逐页配色、RGB 取色器、48 个预设色、速度单位变色。
- **监控**：进程条数 1–20；硬件源 system / LibreHardwareMonitor / AIDA64；传感器列表；仪表盘勾选项。
- **电视墙**：多设备网格缩略图、行列布局。
- **接入协议**：HTTP 36 条路由（`/api/page`、`/api/text`、`/api/marquee`、`/api/key`、`/api/orientation`、`/api/clear`、`/api/slideshow`、`/api/screen`、`/api/screen/raw`、`/api/screen/id`、`/api/config/set`、`/api/notify`、`/api/webhook/send`、`/api/screenshot`、SSE `/api/events` …）+ TCP/UDP/ZeroMQ/Unix socket/MQTT/stdin 管道/热文件夹/Webhook。
- **闪存烧录**：固件 .bin、背景图、相册图、动图 GIF（擦除→逐页写入→余页 0xFF，带进度条）。
- **设备信息**：SFR 变量表（TLV 解析）、SFR 原始块、Flash 分区表。
- 缺点：Windows 专用（截屏/托盘/Win32 窗口依赖）；HTTP API 只绑 127.0.0.1；无浏览器布局编辑器（都是固定页面 + 少量模板）。

### 2.4 5shekel/msu2_mini（MG 社区增强版）与 Carteahere Android 端

- MG 增强版：网速/传感器页、双显示器/区域截屏、虚拟屏驱动、多显示器、托盘、触摸翻页、配置保存、管道化截屏。
- Android OTG 版：GIF、手机状态（CPU/内存/电量/存储）、照片、时钟（时分/秒/毫秒）、**手机屏幕投屏**、网速；可烧录 GIF 36 帧、图片、固件；触摸切页。

### 2.5 kxn/msu2-ip-display（无头 Linux 设备显示 IP/二维码）

- 给跑 Linux 的盒子插上小屏显示：获取 IP 中 / DHCP 失败 / 两行数字 IP / **二维码** / 自定义 URL 模板（`qr:http://{ip}:8080/`）。
- 用官方保留页里的数字字模，未刷资源也能工作；systemd 安装脚本。
- 说明一个刚需场景：**服务器/盒子无显示器时的小屏信息终端**。

### 2.6 hsushjk/Open_MSU2_MINI_FW（自制固件）

- CH32X033F8P6 / ST7735S / P25D80H 硬件细节与引脚复用。
- 推流三形态：整帧直写、**16×16 分块差分**、**RLE**；设备维护每块「实际画上屏」签名，主机查 50 位掩码只补没画对的块。
- 资产：开机画面 + 16 张待机画面（RGB565 / RLE，CRC32）；待机模式：黑屏、四角方块、图片轮播（交叉淡入）、弹球。
- NOR 暂存 → 自更新（不拆机）；失效保护（看门狗、超时回收、复位面包屑）。
- 说明：分块差分/RLE/回读校验都能把视频帧率再抬一档（原厂固件没有这协议，但思路可参考：我们可以在主机侧做差分，只重发变化区域/块——需实测原厂固件是否支持任意窗口局部刷新）。

### 2.7 Turing Smart Screen 生态（同类的成熟形态，硬件不同 320×480）

- **turing-smart-screen-python**：多型号 abstraction、主题系统（`theme.yaml` + 主题编辑器 + 社区主题）、系统监控（CPU/GPU/温度/内存/磁盘）、自定义 Python 数据源、模拟屏（SIMU）、托盘、亮度、RGB 背灯。
- **Smart-Screen**：4 页（System / Network / Storage / Clock+天气）；8 套主题；横竖屏 + 180° 翻转 + 水平/垂直镜像；**页面切换动效**（Fade/Wipe/Curtain/Iris/Blinds/Checkerboard/Spiral/Dissolve/Random）；字号三档 + 自动缩字；亮度 + 夜间调暗；**局部变化发送** + 每 60 s 全量重绘；**清残影**（颜色循环）；VPN 感知的延迟测试；自动更新；托盘。
- **screen-hub**：14 个即用屏幕（时钟+天气、7 天预报、日历 iCal、行情、GitHub、PC 监控[总览 + 磁盘 + Top CPU/内存进程]、网络延迟/测速、Spotify、Now playing、Steam、Discord、幻灯片[图片/GIF/文本]、番茄钟、计时器）；固定或轮播（每屏独立时长/顺序，可跳过无内容页）；番茄钟接管屏幕；**局部更新**；自动重连；横竖屏 + 180°；夜间降低亮度；全局快捷键；本地 HTTP 控制；**插件屏（一个 Python 文件一个新屏）**；SIMU。

### 2.8 其他通用能力（AIDA64 SensorPanel / LCD4Linux / lcd4linux 等）

- 传感器面板：主题、仪表盘、进度条、折线图、自定义标签/颜色/字体。
- 媒体控制、天气、日历、待办等桌面小组件。

## 3. 能力汇总矩阵（同类有 → 我们可否做）

| 类别 | 能力 | 同类出处 | MSU2_MINI 可行性 |
|---|---|---|---|
| 连接 | 自动扫描/热插拔/自动重连 | Open-MSU2_MINI、screen-hub、duma | ✅ 轮询 `/dev/ttyACM*` + VID/PID `1a86:fe0c`；5 s 心跳 |
| 连接 | 多设备并行 | Open-MSU2_MINI、duma 电视墙 | ✅ 每设备独立线程/配置 |
| 连接 | 模拟屏（无硬件演示/测试） | turing、screen-hub | ✅ 内置解码器回放 |
| 连接 | 设备信息/SFR/Flash 分区 | duma | ✅ 已实测可读 SFR 表 |
| 方向 | 0°/180° 硬件翻转、90°/270° 软件预旋 | Open-MSU2_MINI、duma、Smart-Screen | ✅ 横/竖画布 + `LCD_State` |
| 方向 | 镜像（水平/垂直） | Smart-Screen | ✅ 软件实现 |
| 亮度 | 硬件 PWM | (MSU2 PRO 有) | ❌ MINI 无；✅ 软件压暗 |
| 亮度 | 夜间自动变暗/定时熄屏 | duma、screen-hub、Smart-Screen | ✅ 软件压暗 + 清屏 |
| 交互 | 触摸键单击/双击/长按动作 | duma、Open-MSU2_MINI | ✅ ADC ch9；动作可配 |
| 系统 | CPU 总/每核、频率、Load、uptime、进程数 | Open-MSU2_MINI、duma、screen-hub | ✅ psutil |
| 系统 | 内存 used/total、**Swap**、缓存 | Open-MSU2_MINI、screen-hub | ✅ psutil |
| 系统 | 每挂载点磁盘使用率、磁盘读写速率 | duma、Smart-Screen、screen-hub | ✅ psutil |
| 系统 | 网络每网卡/合计速率、累计流量 | 几乎全部 | ✅ psutil |
| 系统 | 温度（coretemp/nvme/主板）、风扇、电压、功耗 | duma、screen-hub | ✅ Linux hwmon（本机有 coretemp/nvme/nct6798） |
| 系统 | GPU / VRAM（NVIDIA/AMD） | Open-MSU2_MINI、screen-hub | ⚠️ 有卡才可（nvidia-smi/sysfs）；本机无 |
| 系统 | 电池 | duma、Open-MSU2_MINI | ⚠️ 有电池才有 |
| 系统 | **进程 TOP N（CPU / 内存）** | duma、screen-hub | ✅ psutil |
| 系统 | 网络延迟 ping / HTTP 延迟 | duma、Smart-Screen、screen-hub | ✅ |
| 系统 | 公共 IP / VPN 状态 | Smart-Screen | ✅（联网可选） |
| 时间 | 数字/指针时钟、世界时钟、农历、纪念日、番茄钟、计时器、秒表 | duma、screen-hub、Smart-Screen | ✅ |
| 信息 | 天气（当前+预报）、行情（股票/币）、热搜、GitHub 通知、DeepSeek 余额 | duma、screen-hub | ✅ 调公开 API（可配） |
| 信息 | 待办、日历（iCal）、音乐 Now Playing | duma、screen-hub | ✅ Linux `playerctl` 可选 |
| 信息 | 主机名/IP/二维码（无头盒子看 IP） | kxn/msu2-ip-display | ✅（很有用的预设页） |
| 媒体 | 图片（上传/URL、fit/crop/stretch） | 全部 | ✅ |
| 媒体 | 幻灯片（多图、间隔、顺序） | duma、screen-hub | ✅ |
| 媒体 | GIF 播放 | 全部 | ✅ 服务端解码逐帧 |
| 媒体 | **视频播放**（文件/URL、ffmpeg、暂停/进度/循环） | Open-MSU2_MINI | ✅ 需实测帧率（目标 ≥10–15 fps 全屏变化；帧压缩+差分优化） |
| 媒体 | 摄像头 | duma | ⚠️ P2 可选（Linux V4L2） |
| 媒体 | 屏幕镜像（本机桌面） | 全部（Windows） | ⚠️ Linux 取决于 X11/Wayland；P2 |
| 媒体 | 投屏 API（外部帧/文字/通知） | duma | ✅ REST + WebSocket/SSE |
| 文本 | 跑马灯、模板变量、实时文字投屏 | duma | ✅ |
| 布局 | **自定义布局编辑器（拖拽）** | ❌ 同类多为固定主题/theme yaml | ✅ 差异化重点 |
| 布局 | 多页面、页面轮播、每设备当前页 | duma、screen-hub | ✅ |
| 布局 | 横屏 160×80 与竖屏 80×160 独立布局 | duma | ✅ |
| 布局 | 主题/配色方案、导入导出、复制 | duma、turing | ✅ |
| 布局 | 防烧屏偏移、局部重绘 | duma、Smart-Screen、screen-hub | ✅（局部更新需实测原厂固件窗口语义） |
| 布局 | 页面切换动效 | Smart-Screen | ⚠️ 可做（用发送顺序/软件淡入），P2 |
| 设备端 | Flash 离线槽位（掉电脑也显示，GIF/单图） | Open-MSU2_MINI、官方 | ✅ 需精确操作 Flash 分区与 0x0FFE00 目录 |
| 设备端 | 烧录背景图/相册/36 帧动图/字库 | 官方、duma | ✅ |
| 设备端 | 固件升级（主控） | 官方文档 | ❌ 串口做不到，需 WCH ISP 短接 USB_D+ 上电（文档化即可） |
| 设备端 | 设备端待机动画（滑屏/弹球等） | 自制固件 | ❌ 原厂固件无此模式 |
| 集成 | HTTP REST / SSE / WebSocket / Webhook / MQTT | duma | ✅ REST + SSE 为 P0；其余 P1/P2 |
| 集成 | 插件/自定义数据源 | turing、screen-hub | ✅ 预留模板/命令数据源，P2 |
| 管理 | Web 控制台 + 实时预览 + 设备状态 | ❌ 同类无 Web（duma 有 API 无 Web UI） | ✅ 差异化重点 |
| 管理 | 电视墙/多设备总览 | duma（桌面） | ✅ Web 实现 |
| 部署 | 单服务、systemd、x86_64 + ARM Linux | ❌ 同类多为 Windows 桌面 | ✅ 差异化重点 |
| 部署 | 纯 Python 依赖、无桌面 | — | ✅ Flask + waitress + Pillow + psutil + pyserial + numpy（ffmpeg 可选） |

## 4. 结论与差异化定位

同类产品里，**MSU2 生态目前没有「Linux 单服务 + 浏览器控制台 + 拖拽布局编辑器 + 媒体播放 + 多设备」的方案**：

- 官方 / MG / Android：固定 8 页，Windows/手机端；
- Open-MSU2_MINI：Linux 桌面 GUI（Rust），无 Web；
- duma520 V3：功能最全（56 页 + 36 条 HTTP API），但 Windows 桌面程序、API 仅回环、页面固定；
- Turing 生态：硬件不同，但证明了主题/局部更新/插件屏/夜暗/动效这些功能有价值。

**我们的定位**：`msu2-web` —— 一套跑在任意 Linux（x86_64 / arm64 / armv7）上的单进程 Web 服务，
插上屏幕自动发现，浏览器里完成设备管理、布局编辑、媒体播放（图片/GIF/视频）、多页面/轮播、
离线槽位烧录与系统监控看板；同时保留 REST/SSE API 给脚本和第三方调用。

## 5. 参考来源

- 官方《固件更新指南-MSU2系列可编程USB屏幕》（5shekel/msu2_mini `原版/` 内 PDF）
- 官方增强上位机 `MSU2_MINI_MG.py`（本机 `<官方增强上位机目录>/`）
- https://github.com/TomTheDragon/Open-MSU2_MINI
- https://github.com/duma520/MSU2_MINI_V3_Rust
- https://github.com/5shekel/msu2_mini
- https://github.com/kxn/msu2-ip-display
- https://github.com/hsushjk/Open_MSU2_MINI_FW
- https://github.com/Carteahere/MSU2-USB-Screen-Android
- https://github.com/mathoudebine/turing-smart-screen-python
- https://github.com/MuriloTeshima/screen-hub
- https://github.com/Plus98ir/Smart-Screen
