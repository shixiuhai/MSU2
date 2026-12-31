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

# ---------------------------------------------------------------------------
# extra built-in templates (v2.1: a much larger, categorised template library)
# ---------------------------------------------------------------------------

L_CPU_FOCUS = {
    "id": "cpu-focus", "name": "极简 CPU", "width": 160, "height": 80, "background": "#000000",
    "widgets": _header() + [
        _w("cpu", "metric", 2, 11, 156, 32, metric="cpu", label="CPU", color=GREEN,
           font_size=22, show_bar=True, show_cores=True),
        _w("spark", "sparkline", 2, 45, 156, 19, metric="cpu", color=GREEN, fill=True),
        _w("mem", "metric", 2, 66, 50, 13, metric="mem", label="MEM", color=BLUE,
           font_size=8, show_bar=False),
        _w("temp", "metric", 55, 66, 50, 13, metric="temp", label="TMP", color=ORANGE,
           font_size=8, show_bar=False),
        _w("load", "metric", 108, 66, 50, 13, metric="load1", label="LOAD", color=VIOLET,
           font_size=8, show_bar=False),
    ],
}

L_PERF_GAUGES = {
    "id": "perf-gauges", "name": "性能仪表盘", "width": 160, "height": 80, "background": "#000000",
    "widgets": _header() + [
        _w("g1", "gauge", 2, 12, 50, 52, metric="cpu", color=GREEN, label="CPU"),
        _w("g2", "gauge", 54, 12, 50, 52, metric="mem", color=BLUE, label="MEM"),
        _w("temp", "metric", 106, 12, 52, 16, metric="temp", label="TMP", color=ORANGE,
           font_size=9, show_bar=False),
        _w("load", "metric", 106, 29, 52, 16, metric="load1", label="LOAD", color=VIOLET,
           font_size=9, show_bar=False),
        _w("procs", "metric", 106, 46, 52, 16, metric="processes", label="PROC", color=TEAL,
           font_size=9, show_bar=False),
        _w("netd", "metric", 106, 63, 52, 15, metric="net_down", label="↓", color=VIOLET,
           font_size=8, show_bar=False),
    ],
}

L_NETWORK = {
    "id": "network", "name": "网络监控", "width": 160, "height": 80, "background": "#000000",
    "widgets": _header() + [
        _w("down", "metric", 2, 12, 76, 26, metric="net_down", label="↓", color=VIOLET,
           font_size=14, show_bar=False),
        _w("up", "metric", 82, 12, 76, 26, metric="net_up", label="↑", color=PINK,
           font_size=14, show_bar=False),
        _w("sdown", "sparkline", 2, 40, 76, 18, metric="net_down", color=VIOLET, fill=True),
        _w("sup", "sparkline", 82, 40, 76, 18, metric="net_up", color=PINK, fill=True),
        _w("ip", "text", 2, 60, 76, 16, text="{ip}", color=TEAL, font_size=9, family="mono",
           align="left"),
        _w("ping", "metric", 82, 60, 76, 16, metric="ping", label="PING", color=BLUE,
           font_size=9, show_bar=False),
    ],
}

L_STORAGE = {
    "id": "storage", "name": "存储监控", "width": 160, "height": 80, "background": "#000000",
    "widgets": _header() + [
        _w("disks", "list", 2, 11, 156, 38, source="disks", top_n=3, font_size=9, header=False,
           color=TEXT, accent_color=AMBER),
        _w("dr", "metric", 2, 50, 50, 15, metric="disk_read", label="R", color=AMBER,
           font_size=8, show_bar=False),
        _w("dw", "metric", 55, 50, 50, 15, metric="disk_write", label="W", color=ORANGE,
           font_size=8, show_bar=False),
        _w("dsk", "metric", 108, 50, 50, 15, metric="disk", label="DSK", color=AMBER,
           font_size=8, show_bar=True),
        _w("sdr", "sparkline", 2, 67, 76, 11, metric="disk_read", color=AMBER, fill=True),
        _w("snd", "sparkline", 82, 67, 76, 11, metric="net_down", color=VIOLET, fill=True),
    ],
}

L_PROCESS_COMPACT = {
    "id": "process-compact", "name": "进程 + 概览", "width": 160, "height": 80,
    "background": "#000000",
    "widgets": _header() + [
        _w("proc", "process", 2, 11, 112, 68, sort="cpu", top_n=5, font_size=8, header=False,
           color=TEXT, accent_color=GREEN),
        _w("cpu", "metric", 116, 11, 42, 16, metric="cpu", label="CPU", color=GREEN,
           font_size=8, show_bar=False),
        _w("mem", "metric", 116, 28, 42, 16, metric="mem", label="MEM", color=BLUE,
           font_size=8, show_bar=False),
        _w("temp", "metric", 116, 45, 42, 16, metric="temp", label="TMP", color=ORANGE,
           font_size=8, show_bar=False),
        _w("disk", "metric", 116, 62, 42, 16, metric="disk", label="DSK", color=AMBER,
           font_size=8, show_bar=False),
    ],
}

L_SERVER_TILES = {
    "id": "server-tiles", "name": "服务器状态格", "width": 160, "height": 80,
    "background": "#000000",
    "widgets": _header() + [
        _w("bg1", "rect", 2, 12, 50, 30, color="#131b28", radius=4),
        _w("bg2", "rect", 55, 12, 50, 30, color="#131b28", radius=4),
        _w("bg3", "rect", 108, 12, 50, 30, color="#131b28", radius=4),
        _w("bg4", "rect", 2, 44, 50, 30, color="#131b28", radius=4),
        _w("bg5", "rect", 55, 44, 50, 30, color="#131b28", radius=4),
        _w("bg6", "rect", 108, 44, 50, 30, color="#131b28", radius=4),
        _w("cpu", "metric", 5, 15, 44, 24, metric="cpu", label="CPU", color=GREEN,
           font_size=9, show_bar=True),
        _w("mem", "metric", 58, 15, 44, 24, metric="mem", label="MEM", color=BLUE,
           font_size=9, show_bar=True),
        _w("swap", "metric", 111, 15, 44, 24, metric="swap", label="SWP", color=VIOLET,
           font_size=9, show_bar=True),
        _w("disk", "metric", 5, 47, 44, 24, metric="disk", label="DSK", color=AMBER,
           font_size=9, show_bar=True),
        _w("temp", "metric", 58, 47, 44, 24, metric="temp", label="TMP", color=ORANGE,
           font_size=9, show_bar=True),
        _w("load", "metric", 111, 47, 44, 24, metric="load1", label="L1", color=PINK,
           font_size=9, show_bar=False),
    ],
}

L_LOAD_TEMP = {
    "id": "load-temp", "name": "负载与温度", "width": 160, "height": 80, "background": "#000000",
    "widgets": _header() + [
        _w("cap", "text", 2, 13, 60, 9, text="CPU TEMP", color=MUTED, font_size=7, align="left"),
        _w("temp", "metric", 2, 13, 78, 34, metric="temp", label="TMP", color=ORANGE,
           font_size=24, show_label=False, show_bar=True),
        _w("spark", "sparkline", 2, 50, 78, 27, metric="temp", color=ORANGE, fill=True),
        _w("l1", "metric", 82, 13, 76, 15, metric="load1", label="LOAD1", color=BLUE,
           font_size=9, show_bar=False),
        _w("l5", "metric", 82, 30, 76, 15, metric="load5", label="LOAD5", color=VIOLET,
           font_size=9, show_bar=False),
        _w("l15", "metric", 82, 47, 76, 15, metric="load15", label="LOAD15", color=PINK,
           font_size=9, show_bar=False),
        _w("procs", "metric", 82, 64, 76, 14, metric="processes", label="PROC", color=TEAL,
           font_size=8, show_bar=False),
    ],
}

L_SENSORS = {
    "id": "sensors", "name": "传感器清单", "width": 160, "height": 80, "background": "#000000",
    "widgets": _header() + [
        _w("sensors", "list", 2, 11, 108, 62, source="sensors", top_n=5, font_size=8,
           header=False, color=TEXT, accent_color=ORANGE),
        _w("temp", "metric", 114, 11, 44, 26, metric="temp", label="TMP", color=ORANGE,
           font_size=9, show_bar=True),
        _w("load", "metric", 114, 39, 44, 16, metric="load1", label="L1", color=VIOLET,
           font_size=9, show_bar=False),
        _w("uptime", "metric", 114, 57, 44, 16, metric="uptime", label="UP", color=TEAL,
           font_size=8, show_bar=False),
    ],
}

L_DESK_CLOCK = {
    "id": "desk-clock", "name": "桌面时钟", "width": 160, "height": 80, "background": "#000000",
    "widgets": [
        _w("clock", "clock", 0, 2, 160, 46, format="%H:%M", color=TEXT, font_size=34,
           align="center", family="mono", bold=True),
        _w("date", "text", 0, 49, 160, 13, text="{date} {weekday} {lunar}", color=MUTED,
           font_size=9, align="center"),
        _w("weather", "text", 3, 63, 94, 12, text="{weather_city} {weather_desc} {weather_temp}",
           color=TEAL, font_size=8, align="left"),
        _w("uptime", "text", 97, 63, 60, 12, text="UP {uptime_h}", color=MUTED, font_size=8,
           family="mono", align="right"),
    ],
}

L_CALENDAR = {
    "id": "calendar", "name": "日历 · 农历", "width": 160, "height": 80, "background": "#000000",
    "widgets": [
        _w("year", "text", 2, 2, 82, 11, text="{date:%Y}", color=MUTED, font_size=8,
           family="mono", align="center"),
        _w("md", "text", 2, 12, 82, 32, text="{date_short}", color=TEXT, font_size=26,
           family="mono", bold=True, align="center"),
        _w("weekday", "text", 2, 44, 82, 18, text="{weekday}", color=TEAL, font_size=15,
           bold=True, align="center"),
        _w("lunar", "text", 2, 63, 82, 13, text="{lunar_full}", color=MUTED, font_size=8,
           align="center"),
        _w("div", "rect", 84, 8, 1, 62, color="#1c2430"),
        _w("clock", "clock", 88, 4, 70, 30, format="%H:%M", color=TEXT, font_size=20,
           align="center", family="mono", bold=True),
        _w("date", "text", 88, 34, 70, 10, text="{date}", color=MUTED, font_size=7,
           family="mono", align="center"),
        _w("host", "text", 88, 45, 70, 10, text="{hostname}", color=MUTED, font_size=7,
           align="center"),
        _w("ip", "text", 88, 56, 70, 10, text="{ip}", color=BLUE, font_size=7, family="mono",
           align="center"),
        _w("top", "text", 88, 67, 70, 10, text="CPU {cpu_s} MEM {mem_s}", color=MUTED,
           font_size=7, align="center"),
    ],
}

L_TERMINAL = {
    "id": "terminal", "name": "终端风格", "width": 160, "height": 80, "background": "#000000",
    "widgets": [
        _w("tline", "rect", 0, 0, 160, 1, color="#1f6f52"),
        _w("bline", "rect", 0, 79, 160, 1, color="#1f6f52"),
        _w("l1", "text", 4, 4, 152, 10, text="{hostname}:~$ status", color=GREEN,
           font_size=8, family="mono", bold=True, align="left"),
        _w("l2", "text", 4, 15, 152, 10, text="CPU {cpu_s}   MEM {mem_s}   SWP {swap_s}",
           color="#a7f3d0", font_size=8, family="mono", align="left"),
        _w("l3", "text", 4, 26, 152, 10, text="DSK {disk_s}   TMP {temp_c}   LOAD {load1:.2f}",
           color="#a7f3d0", font_size=8, family="mono", align="left"),
        _w("l4", "text", 4, 37, 152, 10, text="NET ↓{net_down_h}  ↑{net_up_h}",
           color="#a7f3d0", font_size=8, family="mono", align="left"),
        _w("l5", "text", 4, 48, 152, 10, text="IP {ip}   PROC {processes}",
           color="#a7f3d0", font_size=8, family="mono", align="left"),
        _w("l6", "text", 4, 59, 152, 10, text="UP {uptime_h}   {date} {time}",
           color="#6ee7b7", font_size=8, family="mono", align="left"),
        _w("l7", "text", 4, 70, 152, 8, text="[online] MSU2 monitor", color=GREEN,
           font_size=8, family="mono", align="left"),
    ],
}

L_BULLETIN = {
    "id": "bulletin", "name": "公告牌", "width": 160, "height": 80, "background": "#000000",
    "widgets": [
        _w("clock", "clock", 3, 2, 70, 22, format="%H:%M", color=TEXT, font_size=18,
           family="mono", bold=True, align="left"),
        _w("date", "text", 78, 4, 79, 16, text="{date} {weekday}", color=MUTED, font_size=9,
           align="right"),
        _w("div", "rect", 3, 26, 154, 1, color="#1c2430"),
        _w("marquee", "marquee", 0, 29, 160, 20,
           text="公告  ·  {hostname}  CPU {cpu_s}  MEM {mem_s}  DISK {disk_s}  ·  {date} {weekday}",
           color=TEAL, font_size=12, speed=45),
        _w("weather", "text", 3, 51, 154, 11, text="{weather_desc} {weather_temp}  ·  {weather_city}",
           color=BLUE, font_size=8, align="left"),
        _w("cpu", "metric", 2, 64, 50, 14, metric="cpu", label="CPU", color=GREEN,
           font_size=8, show_bar=False),
        _w("mem", "metric", 55, 64, 50, 14, metric="mem", label="MEM", color=BLUE,
           font_size=8, show_bar=False),
        _w("temp", "metric", 108, 64, 50, 14, metric="temp", label="TMP", color=ORANGE,
           font_size=8, show_bar=False),
    ],
}

L_POSTER = {
    "id": "poster", "name": "图文海报", "width": 160, "height": 80, "background": "#0b1220",
    "widgets": [
        _w("ph", "rect", 2, 2, 74, 76, color="#1e293b", radius=4),
        _w("img", "image", 2, 2, 74, 76, fit="cover", media_id=""),
        _w("accent", "rect", 82, 8, 2, 62, color=TEAL),
        _w("title", "text", 88, 8, 68, 16, text="{hostname}", color=TEXT, font_size=10,
           bold=True, align="left"),
        _w("sub", "text", 88, 25, 68, 11, text="MSU2 海报", color=MUTED, font_size=8,
           align="left"),
        _w("hint", "text", 88, 39, 68, 15, text="上传图片替换画面", color=TEAL, font_size=8,
           align="left"),
        _w("date", "text", 88, 60, 68, 10, text="{date} {weekday}", color=MUTED, font_size=7,
           align="left"),
        _w("ip", "text", 88, 70, 68, 8, text="{ip}", color=BLUE, font_size=7, family="mono",
           align="left"),
    ],
}

L_WELCOME = {
    "id": "welcome", "name": "欢迎屏", "width": 160, "height": 80, "background": "#000000",
    "widgets": [
        _w("title", "text", 6, 5, 86, 34, text="MSU2", color=TEAL, font_size=30, family="mono",
           bold=True, align="left"),
        _w("sub", "text", 7, 39, 86, 10, text="Web Console", color=MUTED, font_size=8,
           align="left"),
        _w("host", "text", 7, 51, 88, 12, text="{hostname}", color=TEXT, font_size=10,
           bold=True, align="left"),
        _w("addr", "text", 7, 64, 88, 11, text="{ip}:8095", color=BLUE, font_size=8,
           family="mono", align="left"),
        _w("qr", "qr", 100, 10, 56, 56, text="http://{ip}:8095", color="#ffffff"),
        _w("date", "text", 98, 68, 58, 10, text="{date}", color=MUTED, font_size=7,
           family="mono", align="right"),
    ],
}

L_MINIMAL_BAR = {
    "id": "minimal-bar", "name": "极简进度条", "width": 160, "height": 80, "background": "#000000",
    "widgets": _header() + [
        _w("cpu", "bar", 4, 13, 152, 18, metric="cpu", label="CPU", color=GREEN, show_value=True),
        _w("mem", "bar", 4, 33, 152, 18, metric="mem", label="MEM", color=BLUE, show_value=True),
        _w("disk", "bar", 4, 53, 152, 18, metric="disk", label="DISK", color=AMBER, show_value=True),
        _w("foot", "text", 4, 71, 152, 8, text="TMP {temp_c} · LOAD {load1:.2f} · UP {uptime_h}",
           color=MUTED, font_size=7, align="center"),
    ],
}

# ---- portrait variants -----------------------------------------------------

L_CPU_FOCUS_PORTRAIT = {
    "id": "cpu-focus-portrait", "name": "极简 CPU（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("host", "text", 2, 2, 76, 10, text="{hostname}", color=MUTED, font_size=8,
           align="center"),
        _w("cap", "text", 2, 14, 30, 10, text="CPU", color=GREEN, font_size=8, align="left"),
        _w("cpu", "metric", 2, 22, 76, 30, metric="cpu", label="CPU", color=GREEN,
           font_size=24, show_label=False, show_bar=True, show_cores=True),
        _w("spark", "sparkline", 2, 55, 76, 38, metric="cpu", color=GREEN, fill=True),
        _w("mem", "metric", 2, 95, 76, 20, metric="mem", label="MEM", color=BLUE,
           font_size=11, show_bar=True),
        _w("disk", "metric", 2, 117, 76, 20, metric="disk", label="DSK", color=AMBER,
           font_size=11, show_bar=True),
        _w("temp", "metric", 2, 139, 76, 18, metric="temp", label="TMP", color=ORANGE,
           font_size=10, show_bar=True),
    ],
}

L_PERF_PORTRAIT = {
    "id": "perf-portrait", "name": "性能总览（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("hdr", "text", 2, 2, 76, 11, text="PERF  {time}", color=MUTED, font_size=8,
           align="center"),
        _w("cpu", "metric", 2, 14, 76, 20, metric="cpu", label="CPU", color=GREEN,
           font_size=11, show_bar=True),
        _w("mem", "metric", 2, 36, 76, 20, metric="mem", label="MEM", color=BLUE,
           font_size=11, show_bar=True),
        _w("swap", "metric", 2, 58, 76, 18, metric="swap", label="SWP", color=VIOLET,
           font_size=10, show_bar=True),
        _w("disk", "metric", 2, 78, 76, 20, metric="disk", label="DSK", color=AMBER,
           font_size=11, show_bar=True),
        _w("temp", "metric", 2, 100, 76, 18, metric="temp", label="TMP", color=ORANGE,
           font_size=10, show_bar=True),
        _w("netd", "metric", 2, 120, 76, 18, metric="net_down", label="↓", color=VIOLET,
           font_size=9, show_bar=False),
        _w("netu", "metric", 2, 140, 76, 18, metric="net_up", label="↑", color=PINK,
           font_size=9, show_bar=False),
    ],
}

L_NETWORK_PORTRAIT = {
    "id": "network-portrait", "name": "网络监控（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("hdr", "text", 2, 2, 76, 11, text="NET  {time}", color=MUTED, font_size=8,
           align="center"),
        _w("down", "metric", 2, 14, 76, 28, metric="net_down", label="↓", color=VIOLET,
           font_size=14, show_bar=False),
        _w("sdown", "sparkline", 2, 44, 76, 24, metric="net_down", color=VIOLET, fill=True),
        _w("up", "metric", 2, 70, 76, 28, metric="net_up", label="↑", color=PINK,
           font_size=14, show_bar=False),
        _w("sup", "sparkline", 2, 100, 76, 24, metric="net_up", color=PINK, fill=True),
        _w("ip", "text", 2, 127, 76, 13, text="{ip}", color=TEAL, font_size=9, family="mono",
           align="center"),
        _w("ping", "metric", 2, 141, 76, 15, metric="ping", label="PING", color=BLUE,
           font_size=9, show_bar=False),
    ],
}

L_GAUGE_PORTRAIT = {
    "id": "gauge-portrait", "name": "仪表盘（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("time", "text", 2, 2, 76, 11, text="{time}", color=MUTED, font_size=9,
           family="mono", align="center"),
        _w("g1", "gauge", 5, 16, 70, 62, metric="cpu", color=GREEN, label="CPU"),
        _w("g2", "gauge", 5, 80, 70, 62, metric="mem", color=BLUE, label="MEM"),
        _w("disk", "metric", 2, 145, 76, 13, metric="disk", label="DSK", color=AMBER,
           font_size=8, show_bar=False),
    ],
}

L_CLOCK_PORTRAIT = {
    "id": "clock-portrait", "name": "大字时钟（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("clock", "clock", 0, 8, 80, 34, format="%H:%M", color=TEXT, font_size=24,
           align="center", family="mono", bold=True),
        _w("date", "text", 2, 46, 76, 16, text="{date}", color=TEAL, font_size=12,
           family="mono", bold=True, align="center"),
        _w("weekday", "text", 2, 64, 76, 13, text="{weekday} {lunar}", color=MUTED,
           font_size=9, align="center"),
        _w("div", "rect", 8, 84, 64, 1, color="#1c2430"),
        _w("weather", "text", 2, 91, 76, 13, text="{weather_city} {weather_desc}", color=BLUE,
           font_size=9, align="center"),
        _w("temp", "text", 2, 106, 76, 26, text="{weather_temp}", color=TEXT, font_size=20,
           family="mono", bold=True, align="center"),
        _w("host", "text", 2, 135, 76, 11, text="{hostname}", color=MUTED, font_size=8,
           align="center"),
        _w("ip", "text", 2, 147, 76, 10, text="{ip}", color=MUTED, font_size=7, family="mono",
           align="center"),
    ],
}

L_CALENDAR_PORTRAIT = {
    "id": "calendar-portrait", "name": "日历（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("year", "text", 2, 5, 76, 12, text="{date:%Y}", color=MUTED, font_size=9,
           family="mono", align="center"),
        _w("md", "text", 2, 18, 76, 32, text="{date_short}", color=TEXT, font_size=24,
           family="mono", bold=True, align="center"),
        _w("weekday", "text", 2, 52, 76, 24, text="{weekday}", color=TEAL, font_size=18,
           bold=True, align="center"),
        _w("lunar", "text", 2, 78, 76, 12, text="{lunar_full}", color=MUTED, font_size=8,
           align="center"),
        _w("div", "rect", 8, 94, 64, 1, color="#1c2430"),
        _w("clock", "clock", 0, 100, 80, 26, format="%H:%M", color=TEXT, font_size=18,
           align="center", family="mono", bold=True),
        _w("date", "text", 2, 128, 76, 10, text="{date}", color=MUTED, font_size=7,
           align="center"),
        _w("host", "text", 2, 140, 76, 10, text="{hostname}", color=MUTED, font_size=7,
           align="center"),
        _w("uptime", "text", 2, 150, 76, 8, text="UP {uptime_h}", color=MUTED, font_size=7,
           family="mono", align="center"),
    ],
}

L_WEATHER_PORTRAIT = {
    "id": "weather-portrait", "name": "天气（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("city", "text", 2, 6, 76, 15, text="{weather_city}", color=MUTED, font_size=11,
           align="center"),
        _w("temp", "text", 2, 22, 76, 42, text="{weather_temp}", color=TEXT, font_size=30,
           family="mono", bold=True, align="center"),
        _w("desc", "text", 2, 67, 76, 15, text="{weather_desc}", color=TEAL, font_size=11,
           align="center"),
        _w("range", "text", 2, 85, 76, 11, text="↑{weather_tmax} ↓{weather_tmin}", color=MUTED,
           font_size=9, align="center"),
        _w("div", "rect", 8, 100, 64, 1, color="#1c2430"),
        _w("clock", "clock", 0, 106, 80, 26, format="%H:%M", color=TEXT, font_size=18,
           align="center", family="mono", bold=True),
        _w("date", "text", 2, 134, 76, 11, text="{date_short} {weekday}", color=MUTED,
           font_size=9, align="center"),
        _w("lunar", "text", 2, 146, 76, 10, text="{lunar}", color=MUTED, font_size=8,
           align="center"),
    ],
}

L_IP_QR_PORTRAIT = {
    "id": "ip-qr-portrait", "name": "IP 二维码（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("qr", "qr", 8, 7, 64, 64, text="http://{ip}:8095", color="#ffffff"),
        _w("host", "text", 2, 75, 76, 14, text="{hostname}", color=TEXT, font_size=10,
           bold=True, align="center"),
        _w("ip", "text", 2, 91, 76, 12, text="{ip}", color=TEAL, font_size=9, family="mono",
           align="center"),
        _w("addr", "text", 2, 105, 76, 10, text="msu2-web :8095", color=MUTED, font_size=8,
           family="mono", align="center"),
        _w("stat", "text", 2, 117, 76, 11, text="CPU {cpu_s}  MEM {mem_s}", color=MUTED,
           font_size=8, align="center"),
        _w("date", "text", 2, 130, 76, 10, text="{date} {weekday}", color=MUTED, font_size=7,
           align="center"),
        _w("clock", "clock", 0, 141, 80, 18, format="%H:%M", color=TEXT, font_size=13,
           align="center", family="mono", bold=True),
    ],
}

L_TERMINAL_PORTRAIT = {
    "id": "terminal-portrait", "name": "终端风格（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("tline", "rect", 0, 0, 80, 1, color="#1f6f52"),
        _w("bline", "rect", 0, 159, 80, 1, color="#1f6f52"),
        _w("l1", "text", 3, 5, 74, 10, text="MSU2 terminal", color=GREEN, font_size=7,
           family="mono", bold=True, align="left"),
        _w("l2", "text", 3, 17, 74, 10, text="{hostname}", color="#a7f3d0", font_size=7,
           family="mono", align="left"),
        _w("l3", "text", 3, 29, 74, 10, text="ip {ip}", color="#a7f3d0", font_size=7,
           family="mono", align="left"),
        _w("l4", "text", 3, 41, 74, 10, text="cpu {cpu_s} mem {mem_s}", color="#a7f3d0",
           font_size=7, family="mono", align="left"),
        _w("l5", "text", 3, 53, 74, 10, text="swp {swap_s} dsk {disk_s}", color="#a7f3d0",
           font_size=7, family="mono", align="left"),
        _w("l6", "text", 3, 65, 74, 10, text="tmp {temp_c} l{load1:.2f}", color="#a7f3d0",
           font_size=7, family="mono", align="left"),
        _w("l7", "text", 3, 77, 74, 10, text="dn  {net_down_h}", color="#a7f3d0", font_size=7,
           family="mono", align="left"),
        _w("l8", "text", 3, 89, 74, 10, text="up  {net_up_h}", color="#a7f3d0", font_size=7,
           family="mono", align="left"),
        _w("l9", "text", 3, 101, 74, 10, text="proc {processes}", color="#a7f3d0", font_size=7,
           family="mono", align="left"),
        _w("l10", "text", 3, 113, 74, 10, text="run {uptime_h}", color="#a7f3d0", font_size=7,
           family="mono", align="left"),
        _w("l11", "text", 3, 125, 74, 10, text="{date} {time}", color="#6ee7b7", font_size=7,
           family="mono", align="left"),
        _w("l12", "text", 3, 140, 74, 10, text="[online] ok", color=GREEN, font_size=7,
           family="mono", align="left"),
    ],
}

L_ANNOUNCEMENT_PORTRAIT = {
    "id": "announcement-portrait", "name": "公告栏（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("clock", "clock", 0, 4, 80, 32, format="%H:%M", color=TEXT, font_size=24,
           align="center", family="mono", bold=True),
        _w("date", "text", 2, 38, 76, 13, text="{date} {weekday}", color=MUTED, font_size=8,
           align="center"),
        _w("div", "rect", 8, 54, 64, 1, color="#1c2430"),
        _w("marquee", "marquee", 0, 58, 80, 18,
           text="公告 · {hostname} · CPU {cpu_s} · MEM {mem_s}", color=TEAL, font_size=10,
           speed=35),
        _w("cpu", "metric", 2, 82, 76, 18, metric="cpu", label="CPU", color=GREEN,
           font_size=10, show_bar=True),
        _w("mem", "metric", 2, 102, 76, 18, metric="mem", label="MEM", color=BLUE,
           font_size=10, show_bar=True),
        _w("disk", "metric", 2, 122, 76, 18, metric="disk", label="DSK", color=AMBER,
           font_size=10, show_bar=True),
        _w("uptime", "text", 2, 144, 76, 11, text="UP {uptime_h}", color=MUTED, font_size=8,
           family="mono", align="center"),
    ],
}

L_PHOTO_PORTRAIT = {
    "id": "photo-portrait", "name": "相框（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("ph", "rect", 2, 2, 76, 82, color="#111827", radius=4),
        _w("img", "image", 2, 2, 76, 82, fit="cover", media_id=""),
        _w("host", "text", 2, 88, 76, 14, text="{hostname}", color=TEXT, font_size=10,
           bold=True, align="center"),
        _w("cap", "text", 2, 102, 76, 10, text="MSU2 相框", color=MUTED, font_size=8,
           align="center"),
        _w("clock", "clock", 0, 114, 80, 26, format="%H:%M", color=TEXT, font_size=18,
           align="center", family="mono", bold=True),
        _w("date", "text", 2, 141, 76, 10, text="{date} {weekday}", color=MUTED, font_size=7,
           align="center"),
        _w("ip", "text", 2, 151, 76, 8, text="{ip}", color=BLUE, font_size=7, family="mono",
           align="center"),
    ],
}

# ---- v2.3: portrait counterparts for every landscape template ------------

L_DISK_NET_PORTRAIT = {
    "id": "disk-net-portrait", "name": "磁盘与网络（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("hdr", "text", 2, 2, 76, 11, text="DISK · NET  {time}", color=MUTED, font_size=8,
           align="center"),
        _w("disks", "list", 2, 14, 76, 56, source="disks", top_n=3, font_size=8, header=False,
           color=TEXT, accent_color=AMBER),
        _w("dr", "metric", 2, 72, 76, 17, metric="disk_read", label="R", color=AMBER,
           font_size=9, show_bar=False),
        _w("dw", "metric", 2, 90, 76, 17, metric="disk_write", label="W", color=ORANGE,
           font_size=9, show_bar=False),
        _w("nd", "metric", 2, 108, 76, 22, metric="net_down", label="↓", color=VIOLET,
           font_size=11, show_bar=False),
        _w("nu", "metric", 2, 132, 76, 22, metric="net_up", label="↑", color=PINK,
           font_size=11, show_bar=False),
    ],
}

L_STORAGE_PORTRAIT = {
    "id": "storage-portrait", "name": "存储监控（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("hdr", "text", 2, 2, 76, 11, text="STORAGE  {time}", color=MUTED, font_size=8,
           align="center"),
        _w("disks", "list", 2, 14, 76, 66, source="disks", top_n=4, font_size=8, header=False,
           color=TEXT, accent_color=AMBER),
        _w("disk", "metric", 2, 84, 76, 20, metric="disk", label="DISK", color=AMBER,
           font_size=10, show_bar=True),
        _w("dr", "metric", 2, 108, 76, 16, metric="disk_read", label="R", color=AMBER,
           font_size=9, show_bar=False),
        _w("dw", "metric", 2, 126, 76, 16, metric="disk_write", label="W", color=ORANGE,
           font_size=9, show_bar=False),
        _w("spark", "sparkline", 2, 144, 76, 14, metric="disk_read", color=AMBER, fill=True),
    ],
}

L_PROCESS_COMPACT_PORTRAIT = {
    "id": "process-compact-portrait", "name": "进程 + 概览（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("hdr", "text", 2, 2, 76, 11, text="{time}", color=MUTED, font_size=8,
           align="center"),
        _w("proc", "process", 2, 14, 76, 102, sort="cpu", top_n=6, font_size=8, header=False,
           color=TEXT, accent_color=GREEN),
        _w("cpu", "metric", 2, 118, 38, 18, metric="cpu", label="CPU", color=GREEN,
           font_size=8, show_bar=False),
        _w("mem", "metric", 40, 118, 38, 18, metric="mem", label="MEM", color=BLUE,
           font_size=8, show_bar=False),
        _w("temp", "metric", 2, 138, 38, 18, metric="temp", label="TMP", color=ORANGE,
           font_size=8, show_bar=False),
        _w("disk", "metric", 40, 138, 38, 18, metric="disk", label="DSK", color=AMBER,
           font_size=8, show_bar=False),
    ],
}

L_SERVER_TILES_PORTRAIT = {
    "id": "server-tiles-portrait", "name": "服务器状态格（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("hdr", "text", 2, 2, 76, 11, text="{time}", color=MUTED, font_size=8,
           align="center"),
    ] + [
        w for i, (wid, metric, label, color) in enumerate([
            ("cpu", "cpu", "CPU", GREEN), ("mem", "mem", "MEM", BLUE),
            ("swap", "swap", "SWP", VIOLET), ("disk", "disk", "DSK", AMBER),
            ("temp", "temp", "TMP", ORANGE), ("load", "load1", "LOAD", PINK),
        ]) for w in (
            _w(f"bg{i}", "rect", 2, 14 + i * 22, 76, 20, color="#131b28", radius=4),
            _w(wid, "metric", 4, 15 + i * 22, 72, 18, metric=metric, label=label, color=color,
               font_size=10, show_bar=(metric != "load1")),
        )
    ] + [
        _w("host", "text", 2, 148, 76, 9, text="{hostname}", color=MUTED, font_size=7,
           align="center"),
    ],
}

L_LOAD_TEMP_PORTRAIT = {
    "id": "load-temp-portrait", "name": "负载与温度（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("hdr", "text", 2, 2, 76, 11, text="{time}", color=MUTED, font_size=8,
           align="center"),
        _w("cap", "text", 2, 14, 46, 9, text="CPU TEMP", color=MUTED, font_size=7,
           align="left"),
        _w("temp", "metric", 2, 24, 76, 38, metric="temp", label="TMP", color=ORANGE,
           font_size=24, show_label=False, show_bar=True),
        _w("spark", "sparkline", 2, 66, 76, 28, metric="temp", color=ORANGE, fill=True),
        _w("l1", "metric", 2, 98, 76, 15, metric="load1", label="LOAD1", color=BLUE,
           font_size=9, show_bar=False),
        _w("l5", "metric", 2, 114, 76, 15, metric="load5", label="LOAD5", color=VIOLET,
           font_size=9, show_bar=False),
        _w("l15", "metric", 2, 130, 76, 15, metric="load15", label="LOAD15", color=PINK,
           font_size=9, show_bar=False),
        _w("procs", "metric", 2, 146, 76, 12, metric="processes", label="PROC", color=TEAL,
           font_size=8, show_bar=False),
    ],
}

L_SENSORS_PORTRAIT = {
    "id": "sensors-portrait", "name": "传感器清单（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("hdr", "text", 2, 2, 76, 11, text="{time}", color=MUTED, font_size=8,
           align="center"),
        _w("sensors", "list", 2, 14, 76, 84, source="sensors", top_n=6, font_size=8,
           header=False, color=TEXT, accent_color=ORANGE),
        _w("temp", "metric", 2, 100, 76, 20, metric="temp", label="TMP", color=ORANGE,
           font_size=10, show_bar=True),
        _w("load", "metric", 2, 122, 76, 16, metric="load1", label="LOAD", color=VIOLET,
           font_size=9, show_bar=False),
        _w("uptime", "metric", 2, 139, 76, 16, metric="uptime", label="UP", color=TEAL,
           font_size=8, show_bar=False),
    ],
}

L_DESK_CLOCK_PORTRAIT = {
    "id": "desk-clock-portrait", "name": "桌面时钟（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("clock", "clock", 0, 8, 80, 36, format="%H:%M", color=TEXT, font_size=24,
           align="center", family="mono", bold=True),
        _w("date", "text", 2, 46, 76, 14, text="{date} {weekday}", color=MUTED, font_size=9,
           align="center"),
        _w("lunar", "text", 2, 60, 76, 12, text="{lunar_full}", color=MUTED, font_size=8,
           align="center"),
        _w("div", "rect", 10, 78, 60, 1, color="#1c2430"),
        _w("weather", "text", 2, 86, 76, 14, text="{weather_city} {weather_desc}", color=BLUE,
           font_size=9, align="center"),
        _w("temp", "text", 2, 102, 76, 28, text="{weather_temp}", color=TEXT, font_size=22,
           family="mono", bold=True, align="center"),
        _w("range", "text", 2, 130, 76, 11, text="↑{weather_tmax} ↓{weather_tmin}", color=MUTED,
           font_size=8, align="center"),
        _w("uptime", "text", 2, 144, 76, 12, text="UP {uptime_h}", color=MUTED, font_size=8,
           family="mono", align="center"),
    ],
}

L_HOST_INFO_PORTRAIT = {
    "id": "host-info-portrait", "name": "主机信息（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("host", "text", 2, 4, 76, 14, text="{hostname}", color=TEXT, font_size=9,
           bold=True, align="center"),
        _w("ip", "text", 2, 19, 76, 13, text="{ip}", color=TEAL, font_size=9, family="mono",
           align="center"),
        _w("div", "rect", 10, 34, 60, 1, color="#1c2430"),
        _w("cpu", "metric", 2, 40, 76, 20, metric="cpu", label="CPU", color=GREEN,
           font_size=10, show_bar=True),
        _w("mem", "metric", 2, 62, 76, 20, metric="mem", label="MEM", color=BLUE,
           font_size=10, show_bar=True),
        _w("disk", "metric", 2, 84, 76, 20, metric="disk", label="DSK", color=AMBER,
           font_size=10, show_bar=True),
        _w("swap", "metric", 2, 106, 76, 20, metric="swap", label="SWP", color=VIOLET,
           font_size=10, show_bar=True),
        _w("temp", "metric", 2, 128, 76, 18, metric="temp", label="TMP", color=ORANGE,
           font_size=9, show_bar=True),
        _w("date", "text", 2, 149, 76, 9, text="{date} {weekday}", color=MUTED, font_size=7,
           align="center"),
    ],
}

L_MARQUEE_PORTRAIT = {
    "id": "marquee-portrait", "name": "跑马灯（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("cap", "text", 2, 8, 76, 12, text="滚动公告", color=MUTED, font_size=8,
           align="center"),
        _w("clock", "clock", 0, 22, 80, 32, format="%H:%M", color=TEXT, font_size=20,
           align="center", family="mono", bold=True),
        _w("tl", "rect", 0, 62, 80, 1, color="#1c2430"),
        _w("marquee", "marquee", 0, 66, 80, 28, text="MSU2 Web Console  ·  {hostname}  ·  {time}",
           color=TEAL, font_size=13, speed=32),
        _w("bl", "rect", 0, 98, 80, 1, color="#1c2430"),
        _w("date", "text", 2, 110, 76, 12, text="{date} {weekday}", color=MUTED, font_size=9,
           align="center"),
        _w("host", "text", 2, 126, 76, 12, text="{hostname}", color=MUTED, font_size=8,
           align="center"),
        _w("stat", "text", 2, 140, 76, 12, text="CPU {cpu_s}  MEM {mem_s}", color=MUTED,
           font_size=8, align="center"),
    ],
}

L_WELCOME_PORTRAIT = {
    "id": "welcome-portrait", "name": "欢迎屏（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("title", "text", 0, 6, 80, 30, text="MSU2", color=TEAL, font_size=24, family="mono",
           bold=True, align="center"),
        _w("sub", "text", 0, 36, 80, 10, text="Web Console", color=MUTED, font_size=8,
           align="center"),
        _w("host", "text", 2, 48, 76, 13, text="{hostname}", color=TEXT, font_size=9,
           bold=True, align="center"),
        _w("ip", "text", 2, 62, 76, 11, text="{ip}", color=BLUE, font_size=8, family="mono",
           align="center"),
        _w("qr", "qr", 12, 76, 56, 56, text="http://{ip}:8095", color="#ffffff"),
        _w("date", "text", 2, 136, 76, 10, text="{date} {weekday}", color=MUTED, font_size=8,
           align="center"),
        _w("addr", "text", 2, 148, 76, 9, text="msu2-web :8095", color=MUTED, font_size=7,
           family="mono", align="center"),
    ],
}

L_MINIMAL_BAR_PORTRAIT = {
    "id": "minimal-bar-portrait", "name": "极简进度条（竖屏）", "width": 80, "height": 160,
    "background": "#000000",
    "widgets": [
        _w("hdr", "text", 2, 2, 76, 11, text="{time}", color=MUTED, font_size=8,
           align="center"),
        _w("cpu", "bar", 4, 16, 72, 28, metric="cpu", label="CPU", color=GREEN, show_value=True,
           font_size=11),
        _w("mem", "bar", 4, 48, 72, 28, metric="mem", label="MEM", color=BLUE, show_value=True,
           font_size=11),
        _w("disk", "bar", 4, 80, 72, 28, metric="disk", label="DISK", color=AMBER,
           show_value=True, font_size=11),
        _w("temp", "bar", 4, 112, 72, 24, metric="temp", label="TMP", color=ORANGE,
           show_value=True, font_size=10),
        _w("uptime", "text", 2, 140, 76, 11, text="UP {uptime_h}", color=MUTED, font_size=8,
           family="mono", align="center"),
        _w("load", "text", 2, 151, 76, 8, text="Load {load1:.2f}", color=MUTED, font_size=7,
           family="mono", align="center"),
    ],
}

# ---------------------------------------------------------------------------
# seed layouts / default page rotation
#
# DEFAULTS_REV 记录默认内容的版本；老 data 目录启动时会按版本补齐新增的默认布局
# 与页面（只新增，不覆盖用户已有内容，也不重复添加同名/同布局页面）。
# ---------------------------------------------------------------------------
DEFAULTS_REV = 2

# layouts written to data/layouts on first start
SEED_LAYOUTS_BASE = [L_OVERVIEW, L_OVERVIEW_PORTRAIT, L_PROCESS_CPU, L_PROCESS_MEM,
                     L_DISK_NET, L_PROCESS_CPU_PORTRAIT, L_PROCESS_MEM_PORTRAIT]

# v2.2: extra layouts used by the richer default rotation
SEED_LAYOUTS_V2_ADDITIONS = [L_PERF_GAUGES, L_NETWORK, L_STORAGE, L_CPU_FOCUS,
                             L_CLOCK, L_WEATHER, L_IP_QR, L_HOST_INFO]

SEED_LAYOUTS = SEED_LAYOUTS_BASE + SEED_LAYOUTS_V2_ADDITIONS

# extra presets offered in the editor's template picker (kept for compatibility)
PRESET_LAYOUTS = [L_CLOCK, L_IP_QR, L_HOST_INFO, L_MARQUEE, L_WEATHER, L_GAUGE]

SEED_PAGES_BASE = [
    {"id": "overview", "name": "主机总览", "layout": "overview", "duration": 5, "enabled": True},
    {"id": "process-cpu", "name": "进程榜 · CPU", "layout": "process-cpu", "duration": 5,
     "enabled": True},
    {"id": "process-mem", "name": "进程榜 · 内存", "layout": "process-mem", "duration": 5,
     "enabled": True},
    {"id": "disk-net", "name": "磁盘与网络", "layout": "disk-net", "duration": 5,
     "enabled": True},
]

# v2.2: 8 more pages for the out-of-the-box rotation (12 pages x 5 s = 60 s cycle)
SEED_PAGES_V2_ADDITIONS = [
    {"id": "perf-gauges", "name": "性能仪表盘", "layout": "perf-gauges", "duration": 5,
     "enabled": True},
    {"id": "network", "name": "网络监控", "layout": "network", "duration": 5, "enabled": True},
    {"id": "storage", "name": "存储监控", "layout": "storage", "duration": 5, "enabled": True},
    {"id": "cpu-focus", "name": "极简 CPU", "layout": "cpu-focus", "duration": 5,
     "enabled": True},
    {"id": "clock", "name": "大时钟", "layout": "clock", "duration": 5, "enabled": True},
    {"id": "weather", "name": "天气", "layout": "weather", "duration": 5, "enabled": True},
    {"id": "ip-qr", "name": "IP 二维码", "layout": "ip-qr", "duration": 5, "enabled": True},
    {"id": "host-info", "name": "主机信息", "layout": "host-info", "duration": 5,
     "enabled": True},
]

SEED_PAGES = SEED_PAGES_BASE + SEED_PAGES_V2_ADDITIONS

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
    # page id pinned by「固定」: while set, auto rotation is off and the device stays here
    "pinned_page": "",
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

# ---------------------------------------------------------------------------
# Template library
#
# 组件（widget）是积木，布局（layout）是用户可编辑的实例，模板（template）是组件
# 预排好的成品方案：用模板新建布局时复制一份并记录 template_id 来源，之后布局与
# 模板互不影响。内置模板只读；用户可以把当前布局「另存为模板」存到 data/templates.json。
# ---------------------------------------------------------------------------

TEMPLATE_CATEGORIES = ["监控", "时钟", "信息", "展示", "极简"]


def _tpl(layout: dict, category: str, description: str) -> dict:
    d = copy.deepcopy(layout)
    d["category"] = category
    d["description"] = description
    d["builtin"] = True
    return d


TEMPLATES = [
    # ---- 监控：主机 / 进程 / 磁盘 / 网络 / 传感器 ----
    _tpl(L_OVERVIEW, "监控", "主机名/时钟 + CPU/内存/磁盘/温度/网络"),
    _tpl(L_PROCESS_CPU, "监控", "Top 4 CPU 进程：名称、占用、RSS"),
    _tpl(L_PROCESS_MEM, "监控", "Top 4 内存进程"),
    _tpl(L_DISK_NET, "监控", "挂载点 + 磁盘读写 + 网络上下行"),
    _tpl(L_GAUGE, "监控", "CPU/内存/磁盘三联仪表 + 双趋势图"),
    _tpl(L_PERF_GAUGES, "监控", "CPU/内存仪表 + 温度/负载/进程/网速"),
    _tpl(L_NETWORK, "监控", "上下行大字 + 双趋势 + IP/Ping"),
    _tpl(L_STORAGE, "监控", "磁盘清单 + 读写速率 + IO 趋势"),
    _tpl(L_PROCESS_COMPACT, "监控", "进程榜 + 右侧 CPU/内存/温度/磁盘"),
    _tpl(L_SERVER_TILES, "监控", "2×3 指标格：CPU/内存/Swap/磁盘/温度/负载"),
    _tpl(L_LOAD_TEMP, "监控", "温度大字 + 趋势 + Load 1/5/15"),
    _tpl(L_SENSORS, "监控", "传感器列表 + 温度/负载/运行时长"),
    _tpl(L_OVERVIEW_PORTRAIT, "监控", "竖屏主机总览：9 项核心指标"),
    _tpl(L_PROCESS_CPU_PORTRAIT, "监控", "竖屏 Top 5 CPU 进程"),
    _tpl(L_PROCESS_MEM_PORTRAIT, "监控", "竖屏 Top 5 内存进程"),
    _tpl(L_PERF_PORTRAIT, "监控", "竖屏 7 项指标进度条"),
    _tpl(L_NETWORK_PORTRAIT, "监控", "竖屏上下行 + 双趋势 + IP/Ping"),
    _tpl(L_GAUGE_PORTRAIT, "监控", "竖屏 CPU/内存双仪表 + 磁盘"),
    _tpl(L_DISK_NET_PORTRAIT, "监控", "竖屏挂载点 + 磁盘读写 + 网络上下行"),
    _tpl(L_STORAGE_PORTRAIT, "监控", "竖屏磁盘清单 + 使用率 + 读写速率 + IO 趋势"),
    _tpl(L_PROCESS_COMPACT_PORTRAIT, "监控", "竖屏 Top 6 进程 + CPU/内存/温度/磁盘"),
    _tpl(L_SERVER_TILES_PORTRAIT, "监控", "竖屏 6 行状态格：CPU/内存/Swap/磁盘/温度/负载"),
    _tpl(L_LOAD_TEMP_PORTRAIT, "监控", "竖屏温度大字 + 趋势 + Load 1/5/15"),
    _tpl(L_SENSORS_PORTRAIT, "监控", "竖屏传感器列表 + 温度/负载/运行时长"),
    # ---- 时钟 ----
    _tpl(L_CLOCK, "时钟", "42 号大字时间 + 日期/农历/主机名"),
    _tpl(L_DESK_CLOCK, "时钟", "时间 + 日期农历 + 天气 + 运行时长"),
    _tpl(L_CALENDAR, "时钟", "日期大字 + 星期/农历 + 时间/主机信息"),
    _tpl(L_CLOCK_PORTRAIT, "时钟", "竖屏大字时间 + 日期 + 天气"),
    _tpl(L_CALENDAR_PORTRAIT, "时钟", "竖屏日期/星期/农历 + 时间"),
    _tpl(L_DESK_CLOCK_PORTRAIT, "时钟", "竖屏时间 + 日期农历 + 天气 + 运行时长"),
    # ---- 信息 ----
    _tpl(L_IP_QR, "信息", "二维码 + 主机名/IP/访问地址"),
    _tpl(L_HOST_INFO, "信息", "主机名/IP/运行时长/内存/磁盘/日期"),
    _tpl(L_WEATHER, "信息", "城市/温度/天气/高低温/日期/时间"),
    _tpl(L_TERMINAL, "信息", "终端风格多行系统状态"),
    _tpl(L_WEATHER_PORTRAIT, "信息", "竖屏天气 + 时间日期"),
    _tpl(L_IP_QR_PORTRAIT, "信息", "竖屏二维码 + 主机名/IP + 时间"),
    _tpl(L_TERMINAL_PORTRAIT, "信息", "竖屏终端风格状态"),
    _tpl(L_HOST_INFO_PORTRAIT, "信息", "竖屏主机名/IP + 五项指标 + 日期"),
    # ---- 展示 ----
    _tpl(L_MARQUEE, "展示", "整屏滚动文字"),
    _tpl(L_BULLETIN, "展示", "时间日期 + 滚动公告 + 天气/指标"),
    _tpl(L_POSTER, "展示", "左图右文海报（媒体库图片）"),
    _tpl(L_WELCOME, "展示", "MSU2 欢迎屏 + 主机名/IP/二维码"),
    _tpl(L_ANNOUNCEMENT_PORTRAIT, "展示", "竖屏时间 + 滚动公告 + 指标"),
    _tpl(L_PHOTO_PORTRAIT, "展示", "竖屏相框（媒体库图片）+ 时间"),
    _tpl(L_MARQUEE_PORTRAIT, "展示", "竖屏时钟 + 滚动文字 + 日期/主机/指标"),
    _tpl(L_WELCOME_PORTRAIT, "展示", "竖屏 MSU2 欢迎屏 + 主机名/IP/二维码"),
    # ---- 极简 ----
    _tpl(L_CPU_FOCUS, "极简", "CPU 大字 + 每核条 + 曲线 + 内存/温度/负载"),
    _tpl(L_MINIMAL_BAR, "极简", "CPU/内存/磁盘三条大进度条"),
    _tpl(L_CPU_FOCUS_PORTRAIT, "极简", "竖屏 CPU 大字 + 曲线 + 内存/磁盘/温度"),
    _tpl(L_MINIMAL_BAR_PORTRAIT, "极简", "竖屏 CPU/内存/磁盘/温度四条进度条"),
]


def get_templates() -> list[dict]:
    """Return deep copies of the built-in templates with stable ids (tpl-*)."""
    out = []
    for t in TEMPLATES:
        d = copy.deepcopy(t)
        base = d["id"]
        d["id"] = "tpl-" + base
        d["base_id"] = base
        d["builtin"] = True
        d["widget_count"] = len(d.get("widgets") or [])
        for i, wdg in enumerate(d.get("widgets") or []):
            wdg["id"] = f"t{i}-{wdg.get('id', i)}"
        out.append(d)
    return out
