# 测试规划与结果（2026-12-31）

> 目标：每个功能都要有自动化证据；网页每个配置页面/按钮都要真跑；真机（MSU2_MINI）上把
> 画面、翻转/镜像/竖屏/亮度、媒体、Flash 备份/烧录/恢复、断线重连逐项跑通。

## 1. 测试分层

| 层 | 文件 | 需要硬件 | 覆盖 |
|---|---|---|---|
| L1 单元 | `tests/test_protocol.py` | 否 | 6 字节包构造、帧编码/解码往返（随机/稀疏/稠密/残块/子窗口）、SFR TLV 解析、RGB565 转换 |
| L1 单元 | `tests/test_renderer.py` | 否 | 布局校验/收敛、**50 个模板元数据/分类/横竖屏对等（各 25）/12 种组件全覆盖/全部渲染**、天气兜底与图片占位、模板变量、RGB565 量化、竖屏旋转/镜像/亮度、坏组件不崩 |
| L2 API 集成 | `tests/test_api.py` | 否（模拟屏） | Flask 全套接口：布局 CRUD/预览、**模板库/自定义模板 CRUD/预览/使用计数、回收站恢复/彻底删除**、模拟屏、切页/清屏、媒体上传/图片/GIF/视频/幻灯片、**播放列表/上下项/暂停/停止后轮播恢复、流式上传与长视频、天气搜索/刷新/Ping 测试、页面固定(pin)/取消固定/恢复轮播/删除固定页清理**、页面 CRUD/排序、设置、触摸、离线槽位（模拟 Flash）、日志、SSE、token 鉴权 |
| L3 浏览器 E2E | `tests/e2e_web.js` | 真实服务（本机用模拟屏） | Playwright + Chrome：7 个页面逐页渲染、总览按钮、布局编辑器 v2.1（新建/拖拽/缩放/属性/撤销重做/适应缩放/横竖屏/对齐按钮/吸附参考线/图层/真机效果预览/保存/应用）、**模板库筛选搜索/模板新建含来源/另存自定义模板+删除、模板内容配置弹窗（天气/Ping/图片）、回收站删除→恢复→彻底删除、亮暗主题切换持久化**、媒体上传+播放列表/混排/上下项/暂停/停止、批量管理、页面 CRUD/排序/**固定页面+恢复轮播+关闭/开启轮播+顶栏已固定**、设备信息（SFR/Flash/日志）、设置+虚拟屏幕左下角/拖动/复位、移动端编辑器、无 console 错误 |
| L4 真机单元 | `tests/test_real_device.py` | 是（直连串口） | 握手/身份、SFR/ADC、Flash 目录、方向往返、发送真实渲染帧、编码往返 |
| L5 真机综合 E2E | `tests/real_device_e2e.py` | 是（经运行中的服务） | 见 §4：33 项检查，含真机视频帧率实测、翻转/镜像/竖屏/亮度/防烧屏、Flash 备份→烧录→校验→恢复 |
| L6 多架构冒烟 | aarch64 测试机（SSH） | 否（模拟屏） | 安装依赖、`python -m msu2_web` 启动、模拟屏渲染、API/预览输出 |

**测试设计要点**

- **确定性与可回滚**：E2E 开始前关闭页面轮播（结束后恢复），所有测试创建的布局/页面/媒体都带
  `e2e-`/`real-` 前缀并在结束时清理；设备设置（flip/orientation/mirror/brightness）结束后恢复。
- **破坏性操作先备份**：真机离线槽位测试先通过 `GET /api/devices/<id>/flash/region?page=3826&pages=100`
  备份 25 600 字节，再烧录纯洋红测试图，读回校验首像素 `0xF81F` 后按字节恢复并校验 SHA1 一致。
- **模拟视角一致性**：对静态布局比较「设备实际发送帧」（`/preview.png`）与「模拟面板」
  （`/simulated.png`）像素级相等（差值 0.0），确保「虚拟屏幕」小窗与真实屏幕一致。
- **网页联动验证**：UI 操作后用后端 API 反查状态（不只看界面文字），确保动作真实生效。

## 2. 运行方式

```bash
# L1 + L2 (+ L4 在服务停止时自动运行；服务占用串口时 L4 自动跳过)
python3 -m unittest discover -s tests -p 'test_*.py'

# L4 真机单元（先停服务，避免串口被占用）
systemctl stop msu2-web && python3 tests/test_real_device.py && systemctl start msu2-web

# L3 浏览器 E2E（针对运行中的服务；会临时清理/恢复状态）
# 需安装 playwright；或 PLAYWRIGHT_PATH=/path/to/playwright-core node tests/e2e_web.js ...
PLAYWRIGHT_PATH=/path/to/playwright-core node tests/e2e_web.js http://127.0.0.1:8095

# L5 真机综合 E2E（针对运行中的服务 + 已插入的屏）
.venv/bin/python tests/real_device_e2e.py http://127.0.0.1:8095

# 纯模拟屏服务（本地开发/测试用）
.venv/bin/python -m msu2_web --sim --port 8095 --data /tmp/msu2-sim-data
```

## 3. 结果汇总（2026-12-31 v2.3.0 最终一轮，21:1x ~ 21:2x）

> v2.3 变更：**50 个模板（横屏 25 + 竖屏 25 一一对应）**、**模板内容配置**（天气城市搜索/刷新、Ping 测试、
> 图片组件选图；所有模板/预览渲染真实数据，天气/图片未配置时明确占位）、媒体库**播放列表**（图片/GIF/视频混排循环）、
> 统一播放控制（上一项/下一项/暂停/继续/停止并回轮播）、顶栏「轮播 开/关」快捷按钮、停止/播完自动恢复页面轮播并重置页面计时、
> 触摸动作「切换自动轮播/下一项播放」、**长视频/大文件**（流式上传、时长不限、默认上限 4096 MB 可配、上传进度）、
> 虚拟屏幕**默认左下角 + 可拖动 + 位置记忆 + 双击复位**、页面轮播**拖动排序**、**固定页面**（每行「固定」关闭轮播并停在该页，
> 顶部显示「已固定：页名」+「恢复轮播」，另有「关闭轮播 / 开启轮播」；顶栏显示「已固定」，点击恢复轮播）。真机全量重跑。

| 套件 | 结果 | 备注 |
|---|---|---|
| `tests/test_protocol.py` | **16 / 16 PASS** | 未改协议层 |
| `tests/test_renderer.py` | **18 / 18 PASS** | 50 模板目录/横竖对等/渲染 + 天气兜底/图片占位 |
| `tests/test_api.py` | **24 / 24 PASS** | `test_18` 播放列表/上下项/暂停/停止后旋转恢复/触摸；`test_19` 流式上传上限 + 32s 长视频；`test_20` 天气搜索/刷新/Ping 测试（mock 网络）；`test_21` 固定页面/恢复轮播/重开轮播清固定/删除固定页清固定；另含 12 页默认轮播与老数据迁移 |
| `python3 -m unittest discover -s tests`（服务运行中） | **58 tests OK**（skipped=1，真机模块因串口被占整体跳过） | protocol 16 + renderer 18 + api 24 |
| `tests/test_real_device.py`（停服务直连） | **6 / 6 PASS** | 真机 `/dev/ttyACM0` |
| `tests/real_device_e2e.py`（真机综合） | **33 / 33 PASS** | 测试开头显式重置 flip/mirror/orientation/anti-burn 基线（不受此前 UI 状态影响），静态对比重试等待；Flash 按字节恢复 SHA1 一致；视频 11.5 fps |
| `tests/e2e_web.js`（模拟屏 18099） | **45 / 45 PASS** | 0 console 错误；含模板内容配置弹窗、50 模板、播放列表/批量、固定页面/恢复轮播/关闭开启轮播/顶栏已固定、虚拟屏幕拖动复位、页面拖动排序 |
| `tests/e2e_web.js`（真机运行中的 8095） | **45 / 45 PASS** | 真机在线完整跑一遍浏览器 E2E，0 console 错误 |
| ARM（aarch64）冒烟 | **64 tests OK（skipped=8）** + 模拟屏 smoke | `/api/health` 2.3.0；state：pages 12 / layouts 15 / templates 50（横 25 / 竖 25）；pin/unpin API 实测 `pinned=weather / rotation_enabled=false` 并可恢复 |

**v2.3 新增用例要点**

- 模板内容配置：`GET /api/weather`、`GET /api/weather/search?q=金华`（返回候选）、`POST /api/weather/refresh`
  同步刷新并写 `weather_city`；`POST /api/ping/test` 保存 `ping_host` 并返回真实 `ms`；页面「配置」弹窗可为图片组件选择媒体并保存到布局；
  天气未配置/获取失败、图片未选时渲染明确占位，不填假数据。
- 50 模板：`GET /api/templates` 监控 24 / 时钟 6 / 信息 8 / 展示 8 / 极简 4，横 25 + 竖 25（每个横屏模板有竖屏版），
  全部模板用实时数据成功渲染。
- 播放列表：`POST/PUT/GET/DELETE /api/playlists`；`POST /api/devices/<id>/play {playlist_id}` 混排播放；
  `next/prev` 立即切换（`playback_state.index` 同步反映待生效跳转）；暂停/继续；停止后 `active=false`、
  看板帧恢复增长；轮播开启时播放期间不切页，停止后当前页保留完整时长再继续轮播；触摸 `next_media` 切项、
  `toggle_rotation` 开关轮播。
- 长视频/大文件：> 上限流式上传抛 `MediaError` 且不留残余文件；32 秒视频上传后 `duration ≥ 30s`，
  逐帧流式播放并返回 `position`；`MSU2_MAX_UPLOAD_MB` 默认 4096。
- 固定页面：`POST /api/pages/<id>/pin {device_id}` → `settings.rotation_enabled=false`、`settings.pinned_page=<id>`、
  目标设备 `active_page=<id>` 且停止播放；等 1.2s 后仍停在固定页；`POST /api/pages/unpin` → 轮播恢复并在超时内切到下一页；
  固定后再 `POST /api/settings {rotation_enabled:true}`（顶栏开关）会清空 `pinned_page`；删除被固定的页面也会清空；
  未知页面 pin 返回 404；UI 每行「固定/已固定」、顶部「已固定：页名」+「恢复轮播」、轮播中「关闭轮播」/关闭时「开启轮播」、
  顶栏 `#rotToggleText` 显示「已固定」并在点击后恢复轮播。
- 虚拟屏幕：默认左下角（left≈18 / bottom≈18）；拖动标题移动 180×-120 生效并持久化到
  `localStorage.msu2_dock_pos`；拖动不触发折叠；双击复位清空持久化位置。
- 轮播快捷按钮：顶栏 `#rotToggle` 切换后端 `settings.rotation_enabled` 与文字「轮播 开/关」。
- 页面拖动排序：拖 `.pg-handle` 到目标行后调用 `/api/pages/reorder`，顺序更新。

## 4. 真机综合 E2E 明细（33 项，全过；v2.0.0 首次，v2.2/v2.3 2026-12-31 晚重跑）

| 分组 | 检查项 | 实测证据 |
|---|---|---|
| 握手 | 设备身份 / 成帧 | UID `680ee3386c19…`，160×80，P25D80；`last_frame_ms=37.2`，`9138 B` |
| 页面 | 4 个默认页面各推一帧 640×320 | 4 张预览哈希互不相同（`docs/screenshots/page-*.png`） |
| 显示变换 | `preview` 与 `simulated` 一致 | flip=0 / flip=1 / mirror_h / 竖屏布局，像素平均差全部 **0.0** |
| 显示变换 | flip=1 = flip=0 旋转 180° | 像素比较一致 |
| 显示变换 | 亮度 50% | 画面平均亮度 16.0 → 8.0 |
| 显示变换 | 竖屏 80×160 布局 | 旋转后仍 160×80 输出，与模拟一致 |
| 防烧屏 | 静态页两次刷新不同 | PASS |
| 媒体 | 图片播放 | 左暗右亮（红通道 0 → 248） |
| 媒体 | GIF 逐帧 | 3 帧推进 |
| 媒体 | **视频真机帧率**（testsrc 160×80，全屏变化 33.7 KB/帧） | 目标 12 → **11.5 fps**；目标 15 → 11.5；目标 24 → 10.0（USB/设备上限） |
| 媒体 | 暂停/继续/停止 + 恢复看板 | 暂停期间帧号不变（33→33），继续递增，停止后看板自动恢复 |
| 媒体 | 幻灯片（图片+GIF） | PASS |
| 诊断 | SFR 表（5 个变量）/ 日志 / 重连 | 重连后设备自动恢复出帧 |
| Flash | 目录解析 | 4 条（36 帧动图 / 离线静图 / 开机 LOGO / 0x8000 条目） |
| Flash | 备份离线静图 | 25 600 字节（100 页），SHA1 `12d468af95f0…` |
| Flash | 烧录洋红图 | 进度 100%、无错误；读回首字节 `f8 1f`（RGB565 洋红） |
| Flash | 恢复并按字节校验 | SHA1 与备份一致（`12d468af95f0…`） |

## 5. 性能数字（真机，x86_64 N100）

| 项目 | 数值 |
|---|---|
| 打开端口→握手→读 SFR 表 | ≈ 0.12 s |
| 主机总览帧（文字/UI） | ≈ 9.1 KB / 帧，`send_frame`（渲染+编码+串口）37–68 ms |
| 稀疏 UI 帧 | 2–3 KB |
| 全屏高变化视频帧（testsrc） | 33.7 KB / 帧 |
| USB CDC 实测吞吐 | ≈ 700 KB/s |
| 视频（全屏变化） | 目标 12 → 11.5 fps；24 → 10.0 fps |
| 1 fps 看板 CPU / 内存 | 服务常驻 ≈ 36 MB RSS（systemd 报表），CPU 占用 < 5% |
| 设备离线超时 | 约 5 s 无流量 → 回离线横幅；心跳 2 s 一次即可稳定在线 |

## 6. 多架构（ARM aarch64）冒烟

> 测试机：aarch64（1 GB RAM，Ubuntu 22.04，Python 3.10.12），未接屏。
> 源码复制到测试机临时目录，venv 内用 aarch64 wheel 安装全部依赖（Flask 3.1.3 /
> waitress / Pillow 12.3.0 / psutil / pyserial / numpy 2.2.6 / qrcode / lunardate）。

| 检查（v2.3.0，2026-12-31 21:1x） | 结果 |
|---|---|
| 同步 v2.3 源码后 `unittest discover`（protocol / renderer / api） | **64 tests，OK（skipped=8：真机单元 + 串口相关）** |
| `PYTHONPATH=src python -m msu2_web --sim --port 18099` 启动 | OK，`/api/health` 返回 `ok: true, sim: true, version: 2.3.0` |
| `/api/templates` | 50 个模板，分类 `['监控','时钟','信息','展示','极简']`，横 25 / 竖 25 |
| `POST /api/pages/weather/pin` + `/api/pages/unpin` | pin 后 `pinned_page=weather, rotation_enabled=false, active_page=weather`，unpin 成功 |
| `/api/layouts/overview/preview.png` | 200，6854 字节 PNG |

说明：1 GB 内存下首次 pip 下载 numpy 曾卡住，换清华镜像并加 `--timeout 30`
后完成；安装脚本 `deploy/install.sh` 在内存紧张的 ARM 板上建议放到后台执行。
代码无平台专用逻辑（串口由 pyserial 处理，架构差异只在依赖 wheel）。**armv7（Android Termux）未做冒烟**：Termux 上需先 `pkg install python-numpy python-pillow` 或走 piwheels，其余纯 Python 依赖可直接装。

## 7. 已知限制与未自动化项

1. **物理触摸**：无法自动按真实按键。ADC 读取/校准（空闲 ≈3972，阈值 3772）在真机验证；
   单击/双击/长按状态机与动作（切页、翻转、播放控制、清屏）在模拟屏 API 测试中验证
   （`test_11_touch_click_changes_page`、`test_12_touch_long_flips`）。
2. **36 帧离线动画槽位（页 0–3599）**：未在真机执行写入（保护原厂 36 帧动画；备份需读 921 600 字节
   ≈ 2–2.5 分钟）。流程与离线静图完全一致，已在模拟设备验证（`test_13` 同机制，模拟页写入 100 页）。
   若真机要烧：先 `GET /api/devices/<id>/flash/region?page=0&pages=3600` 备份，再
   `POST /api/devices/<id>/flash/slot {slot:"anim", media_id}`。
3. **ARM + 真机**：aarch64 已做无屏模拟冒烟；**armv7（Android Termux）与 ARM 接真机未测**；x86_64 真机已全量验证。
4. **固件版本号 `?`**：服务快速重启时设备可能仍处于「已连接」态（不广播 MSN 横幅），
   通过握手直接接入后版本显示 `?`；等设备空闲 5 s 重新广播或重启服务后恢复 `01`。不影响功能。
5. **硬件背光**：MSU2_MINI 无 PWM；亮度为软件压暗。
6. 浏览器 E2E 与真机 E2E 需串行执行（都会操作同一台设备和同一份数据）。
7. **真机重跑**：v2.2/v2.3 重测时设备已插回，`tests/test_real_device.py` 6/6 与 `tests/real_device_e2e.py` 33/33
   全部重跑通过；真机测试后离线静图 Flash 已按字节恢复（SHA1 一致）。真机 E2E 开头会主动重置
   flip/mirror/orientation/anti-burn 基线（结束后还原），避免此前手动/UI 留下的状态造成静态对比误报。
8. **长视频**：上传上限受 `MSU2_MAX_UPLOAD_MB`（默认 4096 MB）与磁盘空间约束；播放不限时长但仍受设备
   USB 吞吐（实测全屏变化 12fps 目标 ≈11.5fps）与 ffmpeg 解码能力限制；暂停大视频时 ffmpeg 管道会自然阻塞。
9. 布局编辑器未做框选多选与等间距分布；触摸/手机端只保证可用不溢出。
10. 固件结论见 `docs/research-firmware-2026-12-31.md`：保持原厂 MSN v1 固件，不升级、不重写。
11. 天气搜索/刷新依赖公网 Open-Meteo（地理编码 + 预报，urllib 单次超时 6s）；断网时会显示明确错误并保留
    「未配置/获取失败」状态，不填假数据；浏览器 E2E 对该步骤放宽到 30s 以覆盖真实网络延迟。

## 8. 截图与产物

- UI（v2.3 深色 + 浅色，已脱敏为 demo-host / 192.168.1.10）：`docs/screenshots/dashboard.png`、
  `dashboard-light.png`、`editor.png`、`editor-light.png`、`templates.png`（50 模板）、`media.png`（含播放列表）、
  `pages.png`（12 页 + 固定/关闭轮播/模板内容配置 + 拖动手柄）、`content-config.png`（天气/Ping/图片配置弹窗，实时天气）、
  `device.png`、`settings.png`（虚拟屏幕左下角）、`api.png`
- 画面示例（模拟渲染导出，已脱敏）：`docs/screenshots/page-overview.png`、`page-process-cpu.png`、
  `page-process-mem.png`、`page-disk-net.png`
- 模拟一致性：`docs/screenshots/static-normal.png`、`static-flip180.png`、`static-portrait.png`（由模拟屏接口用脱敏数据生成）
- E2E 过程截图：`/tmp/msu2-e2e-new/`（01 dashboard、02 editor、09 templates、10 editor-template-layout、
  11-12 浅色、13 settings、14 mobile-editor 等）；真机测试产物：`/tmp/msu2-real/`（含 `offline-still-backup.bin`）
- 调研文档：`docs/research-ui-2026-12-31.md`、`docs/research-firmware-2026-12-31.md`
