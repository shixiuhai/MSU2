# 测试规划与结果（2026-12-31）

> 目标：每个功能都要有自动化证据；网页每个配置页面/按钮都要真跑；真机（MSU2_MINI）上把
> 画面、翻转/镜像/竖屏/亮度、媒体、Flash 备份/烧录/恢复、断线重连逐项跑通。

## 1. 测试分层

| 层 | 文件 | 需要硬件 | 覆盖 |
|---|---|---|---|
| L1 单元 | `tests/test_protocol.py` | 否 | 6 字节包构造、帧编码/解码往返（随机/稀疏/稠密/残块/子窗口）、SFR TLV 解析、RGB565 转换 |
| L1 单元 | `tests/test_renderer.py` | 否 | 布局校验/收敛、**39 个模板元数据/分类/12 种组件全覆盖/全部渲染**、模板变量、RGB565 量化、竖屏旋转/镜像/亮度、坏组件不崩 |
| L2 API 集成 | `tests/test_api.py` | 否（模拟屏） | Flask 全套接口：布局 CRUD/预览、**模板库/自定义模板 CRUD/预览/使用计数、回收站恢复/彻底删除**、模拟屏、切页/清屏、媒体上传/图片/GIF/视频/幻灯片、页面 CRUD/排序、设置、触摸（单击/长按）、离线槽位（模拟 Flash）、日志、SSE、token 鉴权 |
| L3 浏览器 E2E | `tests/e2e_web.js` | 真实服务（本机用模拟屏） | Playwright + Chrome：7 个页面逐页渲染、总览按钮、布局编辑器 v2.1（新建/拖拽/缩放/属性/撤销重做/适应缩放/横竖屏/对齐按钮/吸附参考线/图层/真机效果预览/保存/应用）、**模板库筛选搜索/模板新建含来源/另存自定义模板+删除、回收站删除→恢复→彻底删除、亮暗主题切换持久化**、媒体上传+播放控制、页面 CRUD/排序、设备信息（SFR/Flash/日志）、设置+虚拟屏幕联动、移动端编辑器、无 console 错误 |
| L4 真机单元 | `tests/test_real_device.py` | 是（直连串口） | 握手/身份、SFR/ADC、Flash 目录、方向往返、发送真实渲染帧、编码往返 |
| L5 真机综合 E2E | `tests/real_device_e2e.py` | 是（经运行中的服务） | 见 §4：33 项检查，含真机视频帧率实测、翻转/镜像/竖屏/亮度/防烧屏、Flash 备份→烧录→校验→恢复 |
| L6 多架构冒烟 | 129（aarch64）ssh | 否（模拟屏） | 安装依赖、`python -m msu2_web` 启动、模拟屏渲染、API/预览输出 |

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
node tests/e2e_web.js http://127.0.0.1:8095

# L5 真机综合 E2E（针对运行中的服务 + 已插入的屏）
.venv/bin/python tests/real_device_e2e.py http://127.0.0.1:8095

# 纯模拟屏服务（本地开发/测试用）
.venv/bin/python -m msu2_web --sim --port 8095 --data /tmp/msu2-sim-data
```

## 3. 结果汇总（2026-12-31 v2.1.0 最终一轮，17:15 ~ 17:28）

> 设备状态：调研/重测期间 MSU2_MINI 未插在 248 上（07:34 断开，`lsusb` 无 `1a86`），
> 因此 L4/L5 真机测试本轮未重跑；v2.1 只改了 Web 前端、模板目录、回收站与模板 API，
> 设备层/协议层/渲染核心未改（v2.0.0 真机 6/6 + 33/33 结果仍然有效，见 §4）。

| 套件 | 结果 | 备注 |
|---|---|---|
| `tests/test_protocol.py` | **16 / 16 PASS** | 帧编解码往返、TLV、RGB565（未改） |
| `tests/test_renderer.py` | **17 / 17 PASS** | 新增 4 项模板目录测试（数量/分类/元数据/12 组件覆盖/全部渲染/隔离副本） |
| `tests/test_api.py` | **18 / 18 PASS** | 新增 test_16 模板目录+自定义模板 CRUD/使用计数、test_17 回收站恢复/冲突/彻底删除 |
| `python3 -m unittest discover -s tests`（248，服务运行中） | **57 tests OK**（skipped=6） | 6 项为真机单元（无设备自动 skip） |
| `tests/e2e_web.js`（模拟屏服务 18095） | **37 / 37 PASS** | 0 个浏览器 console 错误；含 v2.1 新增 9 项交互测试 |
| `tests/test_real_device.py` | 未重跑 | 设备未插；v2.0.0 为 6 / 6 PASS |
| `tests/real_device_e2e.py` | 未重跑 | 设备未插；v2.0.0 为 33 / 33 PASS |
| ARM（129 aarch64）冒烟 | **57 tests OK（skipped=7）** + 模拟屏服务 smoke | `/api/health` 2.1.0、模板 39 个、布局预览 6515 B、模板预览 3244 B |
| 真机真机帧率/烧录等 | 见 §4（v2.0.0） | 协议/设备代码未变 |

**v2.1 浏览器 E2E 新增覆盖（9 项新增 + 3 项改版）**

- 编辑器：`align buttons + edge snap guides + undo`（对齐按钮、拖到左缘吸附并出现参考线、撤销）、
  `layers tab selects, reorders and hides widgets`（图层选/隐藏/下移）、`real-device preview toggle`（真机效果预览）。
- 模板：`open library, filter by category, search`（39 卡片、5 类、搜索“竖屏”得 2）、
  `create layout from template with provenance`（默认名「大时钟 副本」、`template_id/template_name` 落盘、usage+1、Inspector 显示「来自模板」）、
  `save current layout as custom template and delete it`（自定义模板出现在「自定义」分类、可删除）。
- 回收站：`delete layout to trash, restore, then purge`（删除→回收站→恢复→再次删除→彻底删除）。
- 主题：`toggle to light, persist across reload`（浅色表面纯白、刷新保持）、
  `settings segmented control (auto / dark)`（跟随系统/深色）。
- 响应式：`mobile viewport renders editor without horizontal overflow`；编辑器打开时虚拟屏幕 dock 隐藏。

## 4. 真机综合 E2E 明细（33 项，全过；2026-12-31 凌晨 v2.0.0 真机）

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

## 5. 性能数字（真机 248 / N100）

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

## 6. 多架构（ARM aarch64 / 129）冒烟

> 129：Orange Pi（aarch64，1 GB RAM，Ubuntu 22.04，Python 3.10.12），未接屏。
> 代码复制到 `/tmp/msu2-arm/MSU2`，venv 内用 aarch64 wheel 安装全部依赖（Flask 3.1.3 /
> waitress / Pillow 12.3.0 / psutil / pyserial / numpy 2.2.6 / qrcode / lunardate）。

| 检查（v2.1.0，2026-12-31 17:27） | 结果 |
|---|---|
| 同步 v2.1 源码后 `unittest discover`（protocol / renderer / api） | **57 tests，OK（skipped=7：真机单元 + 串口相关）** |
| `PYTHONPATH=src python -m msu2_web --sim --port 18096` 启动 | OK，`/api/health` 返回 `ok: true, sim: true, version: 2.1.0` |
| `/api/templates` | 39 个模板，分类 `['监控','时钟','信息','展示','极简']` |
| `/api/layouts/overview/preview.png` | 200，6515 字节 PNG |
| `/api/templates/tpl-clock/preview.png?scale=2` | 200，3244 字节 PNG |

说明：129 的 1 GB 内存下首次 pip 下载 numpy 曾卡住，换清华镜像并加 `--timeout 30`
后完成；安装脚本 `deploy/install.sh` 在内存紧张的 ARM 板上建议放到后台执行。
代码无平台专用逻辑（串口由 pyserial 处理，架构差异只在依赖 wheel）。**armv7（MI4 Termux）未做本机冒烟**：Termux 上需先 `pkg install python-numpy python-pillow` 或走 piwheels，其余纯 Python 依赖可直接装。

## 7. 已知限制与未自动化项

1. **物理触摸**：无法自动按真实按键。ADC 读取/校准（空闲 ≈3972，阈值 3772）在真机验证；
   单击/双击/长按状态机与动作（切页、翻转、播放控制、清屏）在模拟屏 API 测试中验证
   （`test_11_touch_click_changes_page`、`test_12_touch_long_flips`）。
2. **36 帧离线动画槽位（页 0–3599）**：未在真机执行写入（保护原厂 36 帧动画；备份需读 921 600 字节
   ≈ 2–2.5 分钟）。流程与离线静图完全一致，已在模拟设备验证（`test_13` 同机制，模拟页写入 100 页）。
   若真机要烧：先 `GET /api/devices/<id>/flash/region?page=0&pages=3600` 备份，再
   `POST /api/devices/<id>/flash/slot {slot:"anim", media_id}`。
3. **ARM + 真机**：aarch64（129）已做无屏模拟冒烟；**armv7（MI4 Termux）与 ARM 接真机未测**；x86_64 真机已全量验证。
4. **固件版本号 `?`**：服务快速重启时设备可能仍处于「已连接」态（不广播 MSN 横幅），
   通过握手直接接入后版本显示 `?`；等设备空闲 5 s 重新广播或重启服务后恢复 `01`。不影响功能。
5. **硬件背光**：MSU2_MINI 无 PWM；亮度为软件压暗。
6. 浏览器 E2E 与真机 E2E 需串行执行（都会操作同一台设备和同一份数据）。
7. **v2.1 重测时设备未插**：真机单元/综合 E2E 未在本轮执行（协议/设备代码未改，v2.0.0 结果仍有效）；
   下次插上设备后可补跑 `tests/test_real_device.py` 与 `tests/real_device_e2e.py`。
8. 布局编辑器未做框选多选与等间距分布；触摸/手机端只保证可用不溢出。
9. 固件结论见 `docs/research-firmware-2026-12-31.md`：保持原厂 MSN v1 固件，不升级、不重写。

## 8. 截图与产物

- UI（v2.1 深色 + 浅色）：`docs/screenshots/dashboard.png`、`dashboard-light.png`、`editor.png`、
  `editor-light.png`、`templates.png`、`media.png`、`pages.png`、`device.png`、`settings.png`、`api.png`
- 真机画面（设备预览接口导出，v2.0.0）：`docs/screenshots/page-overview.png`、`page-process-cpu.png`、
  `page-process-mem.png`、`page-disk-net.png`
- 模拟一致性：`docs/screenshots/static-normal.png`、`static-flip180.png`、`static-portrait.png`
- E2E 过程截图：`/tmp/msu2-e2e-new/`（01 dashboard、02 editor、09 templates、10 editor-template-layout、
  11-12 浅色、13 settings、14 mobile-editor 等）；真机测试产物：`/tmp/msu2-real/`（含 `offline-still-backup.bin`）
- 调研文档：`docs/research-ui-2026-12-31.md`、`docs/research-firmware-2026-12-31.md`
