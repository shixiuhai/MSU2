"""Built-in layouts, pages and templates (seeded into the data dir on first run)."""

from __future__ import annotations

import copy

MUTED = "#8a94a6"
TEXT = "#e8ecf2"

GREEN = "#34d399"
BLUE = "#38bdf8"
AMBER = "#fbbf24"
ORANGE = "#fb923c"
VIOLET = "#a78bfa"
PINK = "#f472b6"
TEAL = "#5eead4"


def _w(wid, wtype, x, y, w, h, **kw):
    d = {"id": wid, "type": wtype, "x": x, "y": y, "w": w, "h": h}
    d.update(kw)
    return d


def _header(prefix=""):
    return [
        _w(prefix + "host", "text", 3, 1, 95, 10, text="{hostname}", color=MUTED,
           font_size=8, align="left"),
        _w(prefix + "clock", "text", 100, 0, 57, 11, text="{time}", color=TEXT,
           font_size=9, family="mono", bold=True, align="right"),
    ]


L_OVERVIEW = {
    "id": "overview", "name": "主机总览", "width": 160, "height": 80, "background": "#000000",
    "widgets": _header() + [
        _w("cpu", "metric", 2, 11, 156, 18, metric="cpu", label="CPU", color=GREEN,
           font_size=11, show_bar=True, show_cores=True),
        _w("mem", "metric", 2, 29, 156, 18, metric="mem", label="MEM", color=BLUE,
           font_size=11, show_bar=True, secondary="swap", secondary_label="SWP"),
        _w("disk", "metric", 2, 47, 156, 18, metric="disk", label="DSK", color=AMBER,
           font_size=11, show_bar=True),
        _w("temp", "metric", 2, 65, 44, 14, metric="temp", label="TMP", color=ORANGE,
           font_size=9, show_bar=False),
        _w("netd", "metric", 48, 65, 55, 14, metric="net_down", label="↓", color=VIOLET,
           font_size=8, show_bar=False),
        _w("netu", "metric", 106, 65, 52, 14, metric="net_up", label="↑", color=PINK,
           font_size=8, show_bar=False),
    ],
}

L_OVERVIEW_PORTRAIT = {
    "id": "overview-portrait", "name": "主机总览（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("host", "text", 2, 0, 76, 11, text="{hostname}", color=MUTED, font_size=8,
           align="center"),
        _w("clock", "text", 2, 11, 76, 18, text="{time}", color=TEXT, font_size=15,
           family="mono", bold=True, align="center"),
        _w("cpu", "metric", 2, 30, 76, 22, metric="cpu", label="CPU", color=GREEN,
           font_size=12, show_bar=True, show_cores=True),
        _w("mem", "metric", 2, 53, 76, 20, metric="mem", label="MEM", color=BLUE,
           font_size=11, show_bar=True),
        _w("swap", "metric", 2, 74, 76, 15, metric="swap", label="SWP", color="#818cf8",
           font_size=10, show_bar=True),
        _w("disk", "metric", 2, 90, 76, 18, metric="disk", label="DSK", color=AMBER,
           font_size=11, show_bar=True),
        _w("temp", "metric", 2, 109, 76, 16, metric="temp", label="TMP", color=ORANGE,
           font_size=10, show_bar=True),
        _w("netd", "metric", 2, 126, 76, 16, metric="net_down", label="↓", color=VIOLET,
           font_size=10, show_bar=False),
        _w("netu", "metric", 2, 143, 76, 16, metric="net_up", label="↑", color=PINK,
           font_size=10, show_bar=False),
    ],
}

L_PROCESS_CPU = {
    "id": "process-cpu", "name": "进程榜 · CPU", "width": 160, "height": 80,
    "background": "#000000",
    "widgets": _header() + [
        _w("proc", "process", 2, 11, 156, 68, sort="cpu", top_n=4, font_size=9, header=False,
           color=TEXT, accent_color=GREEN),
    ],
}

L_PROCESS_MEM = {
    "id": "process-mem", "name": "进程榜 · 内存", "width": 160, "height": 80,
    "background": "#000000",
    "widgets": _header() + [
        _w("proc", "process", 2, 11, 156, 68, sort="mem", top_n=4, font_size=9, header=False,
           color=TEXT, accent_color=BLUE),
    ],
}

L_DISK_NET = {
    "id": "disk-net", "name": "磁盘与网络", "width": 160, "height": 80, "background": "#000000",
    "widgets": _header() + [
        _w("disks", "list", 2, 11, 156, 34, source="disks", top_n=2, font_size=9, header=False,
           color=TEXT, accent_color=AMBER),
        _w("dr", "metric", 2, 46, 76, 16, metric="disk_read", label="R", color=AMBER,
           font_size=9, show_bar=False),
        _w("dw", "metric", 82, 46, 76, 16, metric="disk_write", label="W", color=ORANGE,
           font_size=9, show_bar=False),
        _w("nd", "metric", 2, 62, 76, 17, metric="net_down", label="↓", color=VIOLET,
           font_size=9, show_bar=False),
        _w("nu", "metric", 82, 62, 76, 17, metric="net_up", label="↑", color=PINK,
           font_size=9, show_bar=False),
    ],
}

L_PROCESS_CPU_PORTRAIT = {
    "id": "process-cpu-portrait", "name": "进程榜 · CPU（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("hdr", "text", 2, 1, 76, 12, text="TOP CPU  {time}", color=MUTED, font_size=8,
           align="center"),
        _w("proc", "process", 2, 14, 76, 144, sort="cpu", top_n=5, font_size=9, header=False,
           color=TEXT, accent_color=GREEN),
    ],
}

L_PROCESS_MEM_PORTRAIT = {
    "id": "process-mem-portrait", "name": "进程榜 · 内存（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("hdr", "text", 2, 1, 76, 12, text="TOP MEM  {time}", color=MUTED, font_size=8,
           align="center"),
        _w("proc", "process", 2, 14, 76, 144, sort="mem", top_n=5, font_size=9, header=False,
           color=TEXT, accent_color=BLUE),
    ],
}

L_CLOCK = {
    "id": "clock", "name": "大时钟", "width": 160, "height": 80, "background": "#000000",
    "widgets": [
        _w("clock", "clock", 0, 2, 160, 52, format="%H:%M", color=TEXT, font_size=42,
           align="center", family="mono", bold=True),
        _w("date", "text", 0, 54, 160, 12, text="{date} {weekday}  {lunar}", color=MUTED,
           font_size=9, align="center"),
        _w("host", "text", 0, 66, 160, 11, text="{hostname} · {ip}", color="#5b6576",
           font_size=8, align="center"),
    ],
}

L_IP_QR = {
    "id": "ip-qr", "name": "IP 与二维码", "width": 160, "height": 80, "background": "#000000",
    "widgets": [
        _w("qr", "qr", 4, 8, 64, 64, text="http://{ip}:8095", color="#ffffff", bgcolor="#000000"),
        _w("host", "text", 72, 10, 86, 14, text="{hostname}", color=TEXT, font_size=9,
           bold=True, align="left"),
        _w("ip", "text", 72, 26, 86, 14, text="{ip}", color=TEAL, font_size=10, family="mono",
           bold=True, align="left"),
        _w("url", "text", 72, 42, 86, 12, text="msu2-web :8095", color=MUTED, font_size=8,
           align="left"),
        _w("date", "text", 72, 54, 86, 12, text="{date} {weekday}", color="#5b6576",
           font_size=8, align="left"),
    ],
}

L_HOST_INFO = {
    "id": "host-info", "name": "主机信息", "width": 160, "height": 80, "background": "#000000",
    "widgets": [
        _w("host", "text", 3, 2, 154, 14, text="{hostname}", color=TEXT, font_size=11,
           bold=True),
        _w("l1", "text", 3, 18, 154, 11, text="IP  {ip}", color=TEAL, font_size=9,
           family="mono"),
        _w("l2", "text", 3, 30, 154, 11, text="运行 {uptime_h}   CPU {cpu_count} 核", color=MUTED,
           font_size=9),
        _w("l3", "text", 3, 42, 154, 11, text="内存 {mem_used_h} / {mem_total_h}   Swap {swap_s}",
           color=MUTED, font_size=9),
        _w("l4", "text", 3, 54, 154, 11, text="磁盘 {disk_s}  {disk_used_h}/{disk_total_h}",
           color=MUTED, font_size=9),
        _w("l5", "text", 3, 66, 154, 11, text="{date} {weekday}  {lunar}", color="#5b6576",
           font_size=8),
    ],
}

L_MARQUEE = {
    "id": "marquee", "name": "跑马灯", "width": 160, "height": 80, "background": "#000000",
    "widgets": [
        _w("m", "marquee", 0, 28, 160, 24, text="MSU2 Web Console  ·  欢迎使用  ·  {time}",
           color=TEAL, font_size=14, speed=40),
    ],
}

L_WEATHER = {
    "id": "weather", "name": "天气", "width": 160, "height": 80, "background": "#000000",
    "widgets": [
        _w("city", "text", 3, 2, 154, 12, text="{weather_city}", color=MUTED, font_size=9),
        _w("temp", "text", 3, 14, 90, 30, text="{weather_temp}", color=TEXT, font_size=26,
           family="mono", bold=True),
        _w("desc", "text", 96, 16, 62, 14, text="{weather_desc}", color=TEAL, font_size=10,
           align="right"),
        _w("range", "text", 96, 30, 62, 12, text="↑{weather_tmax} ↓{weather_tmin}", color=MUTED,
           font_size=9, align="right"),
        _w("date", "text", 3, 50, 154, 12, text="{date} {weekday}  {lunar}", color=MUTED,
           font_size=9),
        _w("clock", "text", 3, 62, 154, 14, text="{time}  {hostname}", color="#5b6576",
           font_size=8),
    ],
}

L_GAUGE = {
    "id": "gauge-demo", "name": "仪表盘", "width": 160, "height": 80, "background": "#000000",
    "widgets": [
        _w("g1", "gauge", 2, 2, 50, 50, metric="cpu", color=GREEN, label="CPU"),
        _w("g2", "gauge", 55, 2, 50, 50, metric="mem", color=BLUE, label="MEM"),
        _w("g3", "gauge", 108, 2, 50, 50, metric="disk", color=AMBER, label="DSK"),
        _w("s1", "sparkline", 2, 56, 76, 22, metric="cpu", color=GREEN),
        _w("s2", "sparkline", 82, 56, 76, 22, metric="net_down", color=VIOLET),
    ],
}

# seed layouts (written to data/layouts on first start)
SEED_LAYOUTS = [L_OVERVIEW, L_OVERVIEW_PORTRAIT, L_PROCESS_CPU, L_PROCESS_MEM,
                L_DISK_NET, L_PROCESS_CPU_PORTRAIT, L_PROCESS_MEM_PORTRAIT]

# extra presets offered in the editor's template picker
PRESET_LAYOUTS = [L_CLOCK, L_IP_QR, L_HOST_INFO, L_MARQUEE, L_WEATHER, L_GAUGE]

SEED_PAGES = [
    {"id": "overview", "name": "主机总览", "layout": "overview", "duration": 5, "enabled": True},
    {"id": "process-cpu", "name": "进程榜 · CPU", "layout": "process-cpu", "duration": 5,
     "enabled": True},
    {"id": "process-mem", "name": "进程榜 · 内存", "layout": "process-mem", "duration": 5,
     "enabled": True},
    {"id": "disk-net", "name": "磁盘与网络", "layout": "disk-net", "duration": 5,
     "enabled": True},
]

DEFAULT_SETTINGS = {
    "refresh_interval": 1.0,
    "rotation_enabled": True,
    "rotation_interval": 5.0,
    "brightness": 100,
    "anti_burn": False,
    "ping_host": "",
    "weather_city": "",
    "web_token": "",
    "portrait_rotate": "cw",
}

DEFAULT_TOUCH = {"click": "next_page", "double": "prev_page", "long": "flip"}

DEFAULT_DEVICE_SETTINGS = {
    "flip": 0,
    "orientation": "landscape",
    "mirror_h": False,
    "mirror_v": False,
    "brightness": 100,
    "active_page": "overview",
    "touch": DEFAULT_TOUCH,
}

TEMPLATES = [copy.deepcopy(x) for x in
             [L_OVERVIEW, L_OVERVIEW_PORTRAIT, L_PROCESS_CPU, L_PROCESS_MEM, L_DISK_NET,
              L_PROCESS_CPU_PORTRAIT, L_PROCESS_MEM_PORTRAIT, L_CLOCK, L_IP_QR, L_HOST_INFO,
              L_MARQUEE, L_WEATHER, L_GAUGE]]


def get_templates() -> list[dict]:
    out = []
    for t in TEMPLATES:
        d = copy.deepcopy(t)
        d["id"] = "tpl-" + d["id"]
        d["name"] = "模板 · " + d["name"]
        for i, wdg in enumerate(d.get("widgets") or []):
            wdg["id"] = f"t{i}-{wdg.get('id', i)}"
        out.append(d)
    return out
