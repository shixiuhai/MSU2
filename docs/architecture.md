# 架构文档（MSU2 Web Console v2）

> 面向后续维护与二次开发：读完本文可以理解每个模块的职责、线程模型、数据流、
> 协议细节与扩展方式。代码注释较少的地方，本文是补充说明书。

## 1. 总览

```
              ┌──────────────────────────── 浏览器（static/ 原生 SPA）───────────────────────────┐
              │ 总览 | 布局编辑 | 媒体库 | 页面轮播 | 设备信息 | 设置 | API        右下角：虚拟屏幕小窗 │
              └───────────────┬───────────────────────────────┬──────────────────────────────────┘
                     REST /api/*（JSON/PNG）              SSE /api/events（1 s 状态流）
              ┌───────────────┴───────────────────────────────┴──────────────────────────────────┐
              │                           server.py  (Flask + waitress, 16 threads)                 │
              │   路由 → Service 方法；静态文件；token 鉴权；错误处理；.env 加载                        │
              └───────────────────────────────────┬──────────────────────────────────────────────┘
                                                  │
   ┌──────────────────────────────────────────────┼──────────────────────────────────────────────┐
   │                                   service.py  (Service 单例)                                  │
   │                                                                                              │
   │  管理线程 device-manager(1 s)     每设备 worker 线程 dev-<id>(30 ms)        每设备播放线程 play-<id> │
   │  ├─ 扫描串口/拔出检测               ├─ 轮播判定 → 渲染当前页 → 发送           ├─ Playback.frames() 生成帧 │
   │  ├─ 握手 → DeviceHandle             ├─ 心跳（≤2 s，防 5 s 离线）             ├─ 逐帧 send_frame         │
   │  └─ 模拟设备(sim)                   ├─ 触摸 ADC 轮询 + 单击/双击/长按状态机    └─ 结束→回看板页           │
   │                                     └─ 失败 → 关闭串口 → 管理线程重连                        │
   │                                                                                              │
   │  Store(JSON)   MetricsCollector(1 Hz)   MediaLibrary/Playback   gear: flash job 线程           │
   └───────────────┬─────────────────────────────┬──────────────────────────────────────┬────────┘
                   │                             │                                      │
             data/ 目录                     psutil + hwmon                           device.py
     layouts/ *.json · media/ · state.json   进程/磁盘/网络/温度/进程榜            MSU2Device / SimulatedDevice
                                                                                        │
                                                                          /dev/ttyACM* (USB CDC-ACM 6 字节包)
```

## 2. 模块职责

| 文件 | 职责 | 关键对象/函数 |
|---|---|---|
| `protocol.py` | MSN v1 协议纯逻辑（无 I/O）：6 字节包构造、RGB565 转换、帧压缩编码、**FrameDecoder**（把发出去的字节流还原成像素，用于模拟屏与单测）、SFR TLV 解析、Flash 常量/分区 | `cmd_*`、`encode_frame`、`FrameDecoder`、`parse_sfr_table`、`FLASH_PARTITIONS` |
| `device.py` | 串口设备封装：端口发现、打开+握手、SFR 信息读取、ADC、Flash 读写、帧发送；`SimulatedDevice` 无硬件仿真 | `list_serial_ports`、`candidate_ports`、`MSU2Device`、`SimulatedDevice` |
| `metrics.py` | 主机指标采集线程（1 Hz）：CPU 总/每核/频率/Load、内存/Swap、磁盘使用与 IO、网络速率、温度/传感器、电池、进程 Top CPU/内存、uptime、农历、可选 ping/天气/媒体播放信息；维护 `history` 环形队列 | `MetricsCollector.sample/snapshot/history_for` |
| `renderer.py` | 把 `layout + metrics` 画成 PIL 图像：字体查找（Noto CJK / 文泉驿 / DejaVu）、12 种组件渲染、模板变量、颜色/对齐、RGB565 量化、设备变换（旋转/镜像/亮度/防烧屏） | `Renderer.render`、`preview_image`、`transform_for_device`、`template_context` |
| `defaults.py` | 内置布局（15 个）、**默认 12 页轮播**与迁移版本 `DEFAULTS_REV`、设置、**50 个分类模板目录**（监控 24/时钟 6/信息 8/展示 8/极简 4，横屏 25 + 竖屏 25 一一对应，带 `category`/`description`/`builtin`） | `SEED_LAYOUTS`、`SEED_PAGES`、`TEMPLATES`、`get_templates()` |
| `layouts.py` | 持久化：`data/layouts/*.json`、`data/state.json`（含播放列表 `playlists`、`defaults_rev`）、`data/templates.json`（自定义模板）、`data/trash/`（软删除回收站）；校验与清理非法布局；原子写盘（临时文件 + `os.replace`） | `Store`、`validate_layout`、`validate_widget` |
| `media.py` | 媒体库：流式上传（1 MB 分块写盘，上限 `MSU2_MAX_UPLOAD_MB` 默认 4096）/探测/缩略图；`Playback` 帧生成器（单图/GIF/视频、幻灯片/播放列表混排、`skip(±1)` 上下项、按项进度） | `MediaLibrary.save_upload_stream`、`Playback.frames()/skip()` |
| `service.py` | 业务编排：设备管理器、worker、轮播、播放线程、触摸状态机、离线烧录任务、预览 PNG、状态快照 | `Service`、`DeviceHandle` |
| `server.py` | HTTP 层：所有 `/api/*` 路由、静态文件、可选 token、SSE、`waitress.serve`、`main()` 参数与 `.env` | `create_app`、`main`、`load_env_file` |
| `static/` | 前端：单页应用（无构建、无 CDN）；深/浅/跟随系统主题（CSS 变量令牌）；布局编辑器 v2.1（组件库/图层、自动适应画布、对齐参考线、三栏 Inspector）；模板库弹窗 + 模板内容配置弹窗（天气/Ping/图片）；回收站；媒体库播放列表 + 批量管理 + 上传进度；页面拖拽排序；顶栏轮播开关；虚拟屏幕小窗（默认左下角、可拖动、双击复位） | `index.html`、`app.js`、`style.css` |

## 3. 线程模型与并发

| 线程 | 数量 | 周期 | 做什么 |
|---|---|---|---|
| `metrics` | 1 | 1.0 s | `MetricsCollector.sample()`；Web `/api/metrics` 直接读快照 |
| `device-manager` | 1 | 1.0 s + 手动触发 | 扫描候选串口 → `MSU2Device.open()` 握手 → 创建 `DeviceHandle` + worker；检测拔出/断开并清理；sim 模式下创建模拟设备 |
| `dev-<id>` | 每设备 1 | 30 ms 循环 | 轮播判定、按 `refresh_interval` 渲染/发送当前页、2 s 心跳、80 ms ADC 触摸轮询、单击 0.65 s 定时器 |
| `play-<id>` | 每设备 0/1 | 帧率驱动 | 消费 `Playback.frames()`，变换/压暗/编码后 `send_frame`；暂停时 sleep；结束清空 playback 并 `dirty.set()` |
| `flash-<id>` | 每设备 0/1 | 任务 | 擦除 → 逐页写入 → 更新进度（`handle.flash_job`） |
| waitress | 16 | 请求驱动 | Web 请求（预览渲染、布局 CRUD 等） |

**并发要点**

- `MSU2Device.lock`（RLock）保护每一次串口事务（写命令 + 读 ACK），所以 worker 心跳、播放线程发帧、
  API 切页/翻转/读 SFR 不会交错。`send_frame` 整个「`LCD_ADD` → 读 ACK → 写帧数据」在锁内。
- `Service.devices_lock` 保护设备字典；`DeviceHandle.alive` 控制线程退出；`handle.dirty`（Event）
  表示「立刻重绘一次」。
- `_stop_playback` 会把 `handle.playback = None` 并 `pb.close()`（终止 ffmpeg 进程），播放线程
  下一帧检查 `h.playback is not pb` 自行退出，不阻塞调用方。
- 所有跨线程共享的状态都是普通 dict / PIL Image 引用替换（`h.last_image = ...`），不做原地修改。

## 4. 设备接入状态机

```
扫描(1 s) ──► 候选端口排序：VID 1a86+PID fe0c > VID 1a86 > /dev/ttyACM* > /dev/ttyUSB* > 固定端口
   │
   ├─ serial.Serial(port, 115200, timeout=0.2)
   ├─ 读 MSN 横幅 \x00MSNvv（3 s 内；设备离线时每 ~100 ms 广播）
   ├─ 发 \x00MSNCN，等 6 字节回显
   ├─ 读 SFR 表（0x0100 起 128 字节 TLV）：Lcd_X/Lcd_Y/Flash_Info/MSN_UID/MSN_Status
   ├─ 读每个变量的值 → info{msn_version,lcd_width,lcd_height,flash_id,flash_name,uid,status}
   ├─ 读 3 次 ADC(9) 校准触摸阈值 = 中位值 - 200
   └─ DeviceHandle(id=UID 前 12 位或端口名) → 应用设备设置(LCD_State 方向) → 启动 worker

worker 循环 ──► 异常/断开 → device.close() → alive=False → 管理线程 1 s 内清理 → 重新扫描（重插自动恢复）
```

**为什么需要心跳**：设备约 5 秒收不到任何主机数据就回到离线模式（重新广播 MSN 横幅，屏幕由固件
接管离线画面）。worker 在 `time.monotonic() - dev.last_tx >= 2.0` 时发一次 `SFR 读` 保活。

**帧发送**（`Service._render_and_push`）：

1. 取当前设备设置 + 当前页布局（`store.get_device_settings` / `get_layout`）
2. `RENDERER.render(layout, metrics.snapshot(), media_lookup)` → PIL 160×80（或 80×160）
3. `_finalize`：横竖屏旋转（竖屏 80×160 → 顺时针/逆时针 90°）→ 镜像 → 亮度 → 防烧屏偏移 →
   `rgb888_to_rgb565`；同时保存「屏幕实际显示」预览图（若 `flip=1` 再旋转 180° 模拟硬件翻转）
4. 指纹（SHA1）相同且非 dirty → 跳过发送（省带宽）
5. `device.send_frame(rgb565)`：`encode_frame` → 写 `LCD_ADD(0,0,160,80)` → 读 ACK → 写整段压缩帧

**帧压缩**（`protocol.encode_frame`）：每 128 像素（256 字节 = 64 个 32 位字，每个字 2 个 RGB565 像素）为一块：
选出现最多的「像素对」作为背景 → `02 04 bg4` 把 64 字缓冲填成背景 → 只对不同的字发 `04 ii word4`
→ `02 03 08 01 00 00` 提交。文字/UI 类画面 2–3 KB，最坏噪声画面约 39 KB。

## 5. 组件库与布局 Schema

布局：

```json
{ "id": "overview", "name": "主机总览", "width": 160, "height": 80,
  "background": "#000000", "widgets": [ /* 组件列表，后画的覆盖先画的 */ ] }
```

公共字段：`id`、`type`、`x`、`y`、`w`、`h`（越界会被 `validate_layout` 自动收敛并去重 id）。

| type | 专属字段（粗体为必填） | 说明 |
|---|---|---|
| `metric` | **metric**、label、color、label_color、font_size、show_label、show_value、show_bar、show_cores、secondary、secondary_label、secondary_color、format | 指标卡：左标签 + 右数值 + 底部进度条；`show_cores` 画 CPU 每核迷你条；`secondary` 可内联副指标（如 MEM 行里的 SWP） |
| `text` | **text**（模板）、color、font_size、align、valign、family、bold | 模板变量：`{hostname}` `{ip}` `{time}` `{time:%H:%M}` `{date}` `{weekday}` `{lunar}` `{cpu:.0f}%` `{net_down_h}` `{uptime_h}` `{weather_desc}` … |
| `clock` | format、color、font_size、align、family、bold | strftime 格式时钟 |
| `process` | sort(cpu/mem)、top_n、font_size、header、header_text、accent_color、color | 进程榜（窄于 110 px 自动省略 RSS） |
| `sparkline` | **metric**、color、fill、points | 历史趋势折线（数据来自 metrics.history） |
| `bar` | **metric**、label、color、show_value | 进度条 |
| `gauge` | **metric**、label、color、font_size | 270° 圆弧仪表 |
| `list` | source(disks/sensors)、top_n、font_size、header、accent_color | 挂载点/传感器列表 |
| `marquee` | **text**、color、font_size、speed | 跑马灯（按时间计算偏移） |
| `qr` | **text**（模板）、color、bgcolor | 二维码（qrcode 库，点阵缩放） |
| `image` | **media_id**、fit | 从媒体库取静态图 |
| `rect` | color、radius | 纯色块/圆角背景 |

指标 key（`METRIC_OPTIONS`）：`cpu, mem, swap, disk, temp, net_down, net_up, disk_read, disk_write,
load1, cpu_freq, battery, ping, uptime, processes`。格式化规则在 `renderer.format_metric`。

**默认轮播与升级迁移（v2.2）**：`SEED_LAYOUTS_V2_ADDITIONS`（性能仪表盘/网络/存储/极简 CPU/大时钟/天气/IP 二维码/主机信息）与 `SEED_PAGES_V2_ADDITIONS` 组成 12 页默认轮播；`Store._load_or_seed` 发现老 `data/` 的 `defaults_rev < D.DEFAULTS_REV` 时调用 `_apply_defaults_v2`：补齐缺失的默认布局文件，并只追加 id/名称/布局都不冲突的页面（已有「主机信息」页面时不会重复添加）。

**组件 / 模板 / 布局的关系（v2.1）**

- **组件（widget）**：布局里的最小单元，12 种，定义见上表；编辑器左侧「组件库」添加。
- **模板（template）**：由组件预排好的成品方案，字段 = 布局字段（`width/height/background/widgets`）
  + `category`、`description`、`builtin`、`widget_count`、`usage`（由 service 计算：有多少布局的
  `template_id` 指向它）。内置模板在 `defaults.py`（只读，id 前缀 `tpl-`）；自定义模板存
  `data/templates.json`（id 前缀 `tpl-c-`，可 PUT/DELETE）。
- **布局（layout）**：用户可编辑的实例。用模板新建时**复制**模板内容并通过 `template_id` /
  `template_name` 记录来源（仅溯源，不与模板联动：修改布局不改模板，删除模板不影响布局）。
- **固定页面（pin）**：`Service.pin_page(page_id, device_id?)` 把 `settings.rotation_enabled=False`、
  `settings.pinned_page=page_id`，停止播放并把目标设备（未指定则为全部设备）的 `active_page` 切到该页；
  `unpin_page()` 清空 `pinned_page` 并重新开启轮播；`update_settings({rotation_enabled:true})`（顶栏开关 / 保存轮播设置）
  也会自动清空固定；`Store.delete_page()` 删除被固定的页面时清空 `pinned_page`。固定状态下 `_maybe_rotate` 因轮播关闭不再切页。
- **回收站**：`Store.delete_layout()` 默认把布局 JSON 写入 `data/trash/<id>-<毫秒>.json`
  （`{trash_id, deleted_at, layout}`）并删除原文件；`restore_trash()` 恢复（id 冲突时自动加 `-2` 后缀并给名称加「（恢复）」）；
  `?permanent=1` 跳过回收站直接删除。被页面引用的布局仍然拒绝删除。

**添加新组件**：① `renderer.py` 的 `Renderer._draw_widget` 分发 → 新增 `_draw_xxx`；② `layouts.WIDGET_TYPES`
加入类型名；③ `defaults.py` 加模板（可选）；④ `static/app.js` 的 `PALETTE / WIDGET_NAMES / defaultWidget /
fieldDefs` 补上 UI。⑤ `tests/test_renderer.py` 补渲染测试。

**添加新指标**：① `metrics.py` 的 `sample()` 计算并写入 dict（若需要曲线，加入 `hist_keys`）；
② `renderer.format_metric / METRIC_LABELS / METRIC_OPTIONS`；③ 前端 `METRIC_OPTIONS`；④ 测试。

## 6. HTTP API

所有接口返回 JSON（除图片/SSE）。设置 `web_token` 后需带 `X-API-Token` 或 `?token=`（`/api/health` 与静态文件除外）。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | `{ok,name,version,time,uptime,sim}` |
| GET | `/api/state` | `{app, devices[], pages[], layouts[], settings, media[], playlists[], touch_actions}`（`app.max_upload_mb` 告知上传上限） |
| GET | `/api/metrics` | 指标快照 + `history{key:[...]}` + `weather` / `weather_meta` |
| GET | `/api/weather` | 天气状态 `{city, weather, meta, ok, error, updated}` |
| GET | `/api/weather/search?q=` | 城市搜索（Open-Meteo 地理编码，支持中文/英文/「纬度,经度」） |
| POST | `/api/weather/refresh` | `{city?}` 保存城市并同步刷新天气，返回状态（失败返回 `error`，不填假数据） |
| POST | `/api/ping/test` | `{host}` 保存并测试 Ping，返回 `{host, ok, ms}` |
| GET | `/api/devices` / `/api/devices/<id>` | 设备列表 / 详情（含 `sfr`） |
| POST | `/api/devices/scan` | 立即扫描串口 |
| POST | `/api/devices/<id>/reconnect` | 断开并重连该设备 |
| POST | `/api/devices/<id>/settings` | 更新 `flip/orientation/mirror_h/mirror_v/brightness/touch/active_page` |
| POST | `/api/devices/<id>/page` | `{page_id}` 或 `{step:±1}` 切页（停止播放） |
| POST | `/api/devices/<id>/clear` | 清屏（填黑） |
| POST | `/api/devices/<id>/play` | `{media_id, fit, loop, fps}` / `{playlist_id}`（沿用列表设置，可覆盖）/ `{kind:"slideshow", media_ids, interval, fit, loop}` |
| POST | `/api/devices/<id>/playback` | `{action: pause|resume|stop|toggle|next|prev}`（next/prev 用于播放列表/幻灯片切项） |
| GET | `/api/devices/<id>/preview.png?scale=4` | 当前实际发送帧（含翻转/亮度模拟） |
| GET | `/api/devices/<id>/simulated.png?scale=3&flip=&orientation=&mirror_h=&mirror_v=&brightness=&layout=` | 按当前/覆盖设置渲染「面板最终显示」 |
| GET | `/api/devices/<id>/sfr` | SFR 变量表 + 值 |
| GET | `/api/devices/<id>/flash` | Flash 分区 + 离线目录（读 0x0FFE00） |
| POST | `/api/devices/<id>/flash/slot` | `{slot:"offline_still"|"anim", media_id}` 启动烧录任务（异步，进度在 state.devices[].flash_job） |
| GET/PUT/DELETE | `/api/layouts[/<id>]` | 布局列表/读取/保存/删除（DELETE 默认移入回收站，`?permanent=1` 彻底删除） |
| POST | `/api/layouts/<id>/duplicate` | `{name}` 复制 |
| GET | `/api/layouts/<id>/preview.png?scale=4` | 已保存布局的实时预览 |
| POST | `/api/preview?scale=4` | `{layout}` → 实时数据渲染 PNG（编辑器用） |
| POST | `/api/simulated?scale=3` | `{layout, device_id, flip, orientation, mirror_h, mirror_v, brightness}` → 最终显示模拟 PNG（编辑器「真机效果」用） |
| GET | `/api/templates` | 模板列表（内置 + 自定义），含 `categories`、`category`、`description`、`widget_count`、`usage` |
| GET | `/api/templates/<id>` | 模板详情（含完整 widgets） |
| GET | `/api/templates/<id>/preview.png?scale=2` | 用实时数据渲染模板预览 PNG（模板库缩略图） |
| POST | `/api/templates` | 保存自定义模板 `{name, category, description, layout, source_layout_id}`；`layout` 可换成 `layout_id`；内置 id 只读（400） |
| PUT/DELETE | `/api/templates/<id>` | 更新/删除自定义模板（内置模板 400） |
| GET | `/api/trash` | 回收站条目（`trash_id/name/width/height/widget_count/deleted_at/layout`） |
| POST | `/api/trash/<trash_id>/restore` | 恢复布局（id 冲突自动改名） |
| DELETE | `/api/trash/<trash_id>` | 彻底删除回收站条目 |
| POST | `/api/trash/empty` | 清空回收站 |
| GET/POST/PUT/DELETE | `/api/pages[/<id>]`、`/api/pages/reorder` | 页面 CRUD 与排序 |
| POST | `/api/pages/<id>/pin` | `{device_id?}` 关闭自动轮播并固定显示该页（停止播放、设备切到该页、`settings.pinned_page=<id>`）；未知页面 404 |
| POST | `/api/pages/unpin` | `{device_id?}` 取消固定并恢复自动轮播（当前页保留完整时长） |
| GET/POST | `/api/settings` | 全局设置 |
| GET/POST/PUT/DELETE | `/api/playlists[/<id>]` | 播放列表 CRUD：`{name, media_ids, interval, fps, loop, fit}` |
| GET/POST/DELETE | `/api/media[/<id>][/thumb|/file]` | 媒体列表/流式上传（默认上限 `MSU2_MAX_UPLOAD_MB=4096` MB，视频时长不限）/缩略图/删除 |
| POST | `/api/sim/touch` | 模拟触摸 `{gesture: click|long|double}`（仅模拟屏） |
| GET | `/api/logs?lines=200` | 日志尾部 |
| GET | `/api/events` | SSE：每秒推 设备状态/播放/flash 进度 |

## 7. 媒体播放管线

```
GET /api/media/<id>/thumb ──► 图片：PIL fit 160×80；视频：ffmpeg -ss 0.5 抽 1 帧
POST /api/devices/<id>/play
   └─ Service.play() → 停止旧播放 → 依据设备 orientation 决定画布 (160×80 或 80×160)
      → media.Playback(library, req, canvas_size) → 启动 play-<id> 线程
         frames() 生成器：
           image     : 加载一次 → 每个 interval 重复 yield（发送端按指纹去重）
           gif       : PIL 逐帧 seek → fit，按帧 duration yield（循环）
           video     : ffmpeg -i <file> -vf "fps=N,scale=...[,crop/pad]" -f rawvideo -pix_fmt rgb24 -
                       每帧 W*H*3 字节 → Image.frombytes → yield (帧, 1/fps)；流式解码，时长不限
           slideshow/playlist : 按 media_ids 顺序；图片/GIF 停留 interval；视频 loop=False 播完一次再切下一项；
                       pb.skip(±1) 设置 `_skip_to` 立即中断当前项并跳转（下一项/上一项，循环回绕）
         worker：paused 检查 → _finalize（旋转/镜像/亮度/防烧屏/RGB565）→ 指纹去重 → send_frame
                 → interruptible sleep(delay)
         结束/出错：清除 playback → dirty.set() → 看板 worker 自动恢复当前页
```

- 视频解码在独立 ffmpeg 子进程，停止时 `terminate()`（必要时 `kill()`）。
- 帧率上限 1–30 fps（默认 12）；实际吞吐受 USB 与设备渲染限制，见 `docs/testing.md` 的实测数据。
- 播放列表：`state.json` 的 `playlists`（`{id,name,media_ids,interval,fps,loop,fit}`），API `/api/playlists`；
  `POST /api/devices/<id>/play {playlist_id}` 播放；`/playback {action: next|prev}` 切项；删除媒体会从所有播放列表移除引用。
- 停止/播完播放：`_stop_playback` 与播放线程 `finally` 都会重置 `page_since=now` 并 `dirty.set()`，
  立即恢复当前页看板，并让该页完整显示一个页面时长后再继续轮播；播放期间 worker 不执行 `_maybe_rotate`。
- 触摸动作：`next_page / prev_page / flip / toggle_play / stop_playback / next_media / toggle_rotation / clear / none`。
- 天气/内容配置：`MetricsCollector` 维护 `_weather_data/_weather_meta`；Open-Meteo 地理编码支持后缀归一化与「lat,lon」
  直填，城市变更清空旧数据、`refresh_weather()` 同步刷新并更新快照；`renderer.template_context` 在无天气时输出
  「未配置天气 / --」占位（不造数），图片组件无媒体时绘制「未选择图片」占位；`marquee` 双拷贝无缝循环。
- 离线槽位：`offline_still` = 图片 fit 160×80 → RGB565 big-endian 25 600 B → 擦页 3826 起 100 页 →
  逐页（64 × `04 ii word` + `03 03 page 01`）；`anim` = 抽取 36 帧 → 页 0 起每帧 100 页，共 3600 页。

## 8. 触摸按键状态机

worker 每 80 ms 读 `ADC ch9`（空闲 ~3965，阈值 = 空闲 − 200）：

```
按下:  touch_down=True; press_start=now; long_fired=False
       若存在 pending_click 且 now - pending_at < 0.7 s → 立刻触发 "double"（清 pending）
       否则记录 pending_click_at=now
按住:  now - press_start > 0.5 s 且未触发过长按 → 触发 "long"（清 pending）
松开:  touch_down=False（单击不立即触发，等待双击窗口）
循环:  pending_click 且已松开且 now - pending_at ≥ 0.65 s → 触发 "click"
动作:  ds.touch[gesture] ∈ next_page / prev_page / flip / toggle_play / stop_playback /
       next_media / toggle_rotation / clear / none
```

## 9. 持久化格式（`data/state.json`）

```json
{
  "settings": {"refresh_interval":1.0,"rotation_enabled":true,"rotation_interval":5.0,
               "brightness":100,"anti_burn":false,"ping_host":"","weather_city":"",
               "web_token":"","portrait_rotate":"cw","pinned_page":""},
  "pages": [{"id":"overview","name":"主机总览","layout":"overview","duration":5,"enabled":true}],
  "device_settings": {"<device-id>": {"flip":0,"orientation":"landscape","mirror_h":false,
                       "mirror_v":false,"brightness":100,"active_page":"overview",
                       "touch":{"click":"next_page","double":"prev_page","long":"flip"}}},
  "media": [{"id":"...","name":"a.png","type":"image","file":"....png","size":123,"created":0}],
  "playlists": [{"id":"pl-...","name":"循环轮播","media_ids":["..."],"interval":3.0,"fps":12,"loop":true,"fit":"contain"}]
}
```

写入使用 `tempfile.mkstemp` + `os.replace` 原子替换；启动时对缺失字段用默认值补齐（向前兼容）。
state.json 还包含 `defaults_rev`（当前 `2`），用于一次性补齐新版默认轮播布局/页面。
自定义模板在 `data/templates.json`（`{"templates":[...], "updated":...}`）；回收站在 `data/trash/`，每项一个 JSON。

## 10. 多架构与依赖

- 纯 Python：Flask、waitress、Pillow、psutil、pyserial、numpy、qrcode、lunardate（都有 x86_64/aarch64/armv7 wheel 或纯 Python）。
- ffmpeg 是外部可选二进制（视频播放/视频缩略图/视频离线槽位需要）。
- systemd 单元由 `deploy/install.sh` 生成，使用**绝对路径**（`WorkingDirectory` / `ExecStart` / `.env`）。
- 服务默认以 root 运行以直接访问 `/dev/ttyACM*`；非 root 需加入 `dialout`/`uucp` 组或写 udev 规则。

## 11. 测试策略

- `tests/test_protocol.py`：包格式、帧编解码往返（随机/稀疏/稠密/残块）、SFR 解析。
- `tests/test_renderer.py`：布局校验、50 个模板元数据/分类/横竖屏数量对等/组件覆盖/全部渲染、天气兜底、图片占位、模板变量、RGB565 量化、旋转/镜像/亮度。
- `tests/test_api.py`：模拟屏 + Flask test client 跑完整 API 流程（布局、模板 CRUD/预览/使用计数、回收站恢复/彻底删除、页面固定/恢复轮播、媒体、播放列表、播放控制与跳过、停止后轮播恢复、长视频/流式上传、天气/Ping 配置、触摸、烧录、鉴权、SSE）。
- `tests/e2e_web.js`：Playwright + Chrome 打开真实页面，逐页逐按钮验证 UI 与后端联动、无 console error、截图（含编辑器 v2.1 对齐/图层/真机预览、模板库/内容配置弹窗/自定义模板、回收站、播放列表/批量管理、固定页面/关闭轮播、虚拟屏幕拖动、亮暗主题、移动端编辑器）。
- `tests/test_real_device.py`：真机（`/dev/ttyACM0`）只读测试 + 小帧发送 + 方向翻转恢复；无设备自动跳过。
- 手工/脚本真机 E2E：通过运行中的服务（8095）切换页面、播放媒体、模拟预览、设置翻转等（见 `docs/testing.md`）。
