"""Canvas renderer: layout dict + metrics -> PIL image -> RGB565."""

from __future__ import annotations

import datetime as _dt
import io
import math
import os
import random
import re
import subprocess
import time
from typing import Callable, Optional

from PIL import Image, ImageColor, ImageDraw, ImageEnhance, ImageFont, ImageOps

from msu2_web import protocol as p
from msu2_web.metrics import human_bytes, human_duration, human_rate

# ---------------------------------------------------------------------------
# fonts
# ---------------------------------------------------------------------------

_FONT_CANDIDATES = {
    ("sans", False): [
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
        ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
        ("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0),
    ],
    ("sans", True): [
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2),
        ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
    ],
    ("mono", False): [
        ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0),
    ],
    ("mono", True): [
        ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
    ],
}


class FontBook:
    def __init__(self):
        self._cache: dict[tuple, ImageFont.FreeTypeFont] = {}
        self._paths: dict[tuple, tuple[str, int]] = {}
        for key, cands in _FONT_CANDIDATES.items():
            for path, index in cands:
                if os.path.exists(path):
                    self._paths[key] = (path, index)
                    break
        # resolve Noto CJK SC index dynamically if the file exists
        if "sans" in str(self._paths) and "NotoSansCJK" in self._paths.get(("sans", False), ("", 0))[0]:
            pass

    def get(self, size: float, family: str = "sans", bold: bool = False):
        size = max(4, int(round(size)))
        key = (family if (family, bold) in self._paths else "sans",
               bool(bold) if (family, bold) in self._paths else False, size)
        if key in self._cache:
            return self._cache[key]
        path, index = self._paths.get(key[:2], self._paths.get(("sans", False), (None, 0)))
        if path is None:
            font = ImageFont.load_default()
        else:
            try:
                font = ImageFont.truetype(path, size, index=index)
            except Exception:
                font = ImageFont.load_default()
        self._cache[key] = font
        return font


FONTS = FontBook()

# ---------------------------------------------------------------------------
# colour helpers
# ---------------------------------------------------------------------------

def parse_color(value, default=(255, 255, 255)) -> tuple[int, int, int]:
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        return tuple(int(v) for v in value[:3])  # type: ignore
    if not isinstance(value, str) or not value.strip():
        return default
    try:
        return ImageColor.getrgb(value.strip())[:3]
    except Exception:
        return default


def mix(c1, c2, t: float):
    t = max(0.0, min(1.0, t))
    return tuple(int(round(c1[i] + (c2[i] - c1[i]) * t)) for i in range(3))


# ---------------------------------------------------------------------------
# metric formatting
# ---------------------------------------------------------------------------

PERCENT_METRICS = {"cpu", "mem", "swap", "disk", "battery"}
RATE_METRICS = {"net_down", "net_up", "disk_read", "disk_write"}

METRIC_LABELS = {
    "cpu": "CPU", "mem": "MEM", "swap": "SWP", "disk": "DSK", "temp": "TMP",
    "net_down": "↓", "net_up": "↑", "disk_read": "R", "disk_write": "W",
    "load1": "LOAD", "battery": "BAT", "ping": "PING", "cpu_freq": "FREQ",
    "uptime": "UP", "processes": "PROC", "mem_used": "USED", "mem_available": "AVAIL",
}

METRIC_OPTIONS = [
    ("cpu", "CPU 使用率"), ("mem", "内存使用率"), ("swap", "Swap 使用率"), ("disk", "根磁盘使用率"),
    ("temp", "CPU 温度"), ("net_down", "网络下行速率"), ("net_up", "网络上行速率"),
    ("disk_read", "磁盘读取速率"), ("disk_write", "磁盘写入速率"), ("load1", "Load 1m"),
    ("cpu_freq", "CPU 频率"), ("battery", "电池电量"), ("ping", "Ping 延迟"),
    ("uptime", "运行时长"), ("processes", "进程数"),
]


def metric_percent(metric: str, raw) -> Optional[float]:
    if raw is None:
        return None
    try:
        v = float(raw)
    except Exception:
        return None
    if metric in PERCENT_METRICS:
        return max(0.0, min(100.0, v))
    if metric == "temp":
        return max(0.0, min(100.0, v))
    if metric.startswith("load"):
        return max(0.0, min(100.0, v * 25.0))
    return None


def format_metric(metric: str, metrics: dict, fmt: Optional[str] = None) -> str:
    raw = metrics.get(metric)
    if raw is None:
        return "N/A"
    if fmt:
        try:
            return fmt.format(raw)
        except Exception:
            pass
    try:
        if metric in PERCENT_METRICS:
            return f"{float(raw):.0f}%"
        if metric == "temp":
            return f"{float(raw):.0f}°C"
        if metric in RATE_METRICS:
            return human_rate(float(raw))
        if metric.startswith("load"):
            return f"{float(raw):.2f}"
        if metric == "cpu_freq":
            return f"{float(raw) / 1000:.2f}GHz" if raw and raw >= 1000 else f"{float(raw):.0f}MHz"
        if metric == "ping":
            return f"{float(raw):.0f}ms"
        if metric == "uptime":
            return human_duration(float(raw))
        if metric in ("mem_used", "mem_total", "mem_available", "swap_used", "swap_total",
                      "disk_used", "disk_total"):
            return human_bytes(float(raw))
        if metric == "processes":
            return str(int(raw))
        if isinstance(raw, float):
            return f"{raw:.1f}"
        return str(raw)
    except Exception:
        return str(raw)


_TPL_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)(?::([^}]*))?\}")


def template_context(metrics: dict) -> dict:
    ctx = dict(metrics)
    ctx.update({
        "net_down_h": human_rate(metrics.get("net_down") or 0),
        "net_up_h": human_rate(metrics.get("net_up") or 0),
        "disk_read_h": human_rate(metrics.get("disk_read") or 0),
        "disk_write_h": human_rate(metrics.get("disk_write") or 0),
        "uptime_h": human_duration(metrics.get("uptime") or 0),
        "mem_used_h": human_bytes(metrics.get("mem_used") or 0),
        "mem_total_h": human_bytes(metrics.get("mem_total") or 0),
        "swap_used_h": human_bytes(metrics.get("swap_used") or 0),
        "swap_total_h": human_bytes(metrics.get("swap_total") or 0),
        "disk_used_h": human_bytes(metrics.get("disk_used") or 0),
        "disk_total_h": human_bytes(metrics.get("disk_total") or 0),
        "temp_c": (f"{metrics['temp']:.0f}°C" if metrics.get("temp") is not None else "N/A"),
        "cpu_s": f"{metrics.get('cpu', 0):.0f}%",
        "mem_s": f"{metrics.get('mem', 0):.0f}%",
        "swap_s": f"{metrics.get('swap', 0):.0f}%",
        "disk_s": f"{metrics.get('disk', 0):.0f}%",
    })
    w = metrics.get("weather") or {}
    if w:
        ctx.update({
            "weather_desc": w.get("desc", ""),
            "weather_temp": (f"{w['temp']:.0f}°C" if w.get("temp") is not None else ""),
            "weather_city": w.get("city", ""),
            "weather_tmax": (f"{w['tmax']:.0f}°" if w.get("tmax") is not None else ""),
            "weather_tmin": (f"{w['tmin']:.0f}°" if w.get("tmin") is not None else ""),
            "weather_feels": (f"{w['feels']:.0f}°C" if w.get("feels") is not None else ""),
            "weather_humidity": (f"{w['humidity']:.0f}%" if w.get("humidity") is not None else ""),
        })
    else:
        # Never invent weather data: show an explicit hint until a city is configured
        # (Settings → 天气城市, or the template content-config dialog).
        ctx.update({"weather_desc": "未配置", "weather_temp": "--", "weather_city": "未配置天气",
                    "weather_tmax": "", "weather_tmin": "", "weather_feels": "",
                    "weather_humidity": ""})
    return ctx


def render_template(template: str, metrics: dict) -> str:
    if not template:
        return ""
    ctx = template_context(metrics)
    ts = metrics.get("ts") or time.time()

    def repl(m):
        name, spec = m.group(1), m.group(2)
        if name not in ctx:
            return ""
        val = ctx[name]
        if spec is not None:
            if name in ("time", "date", "time_sec", "date_short", "datetime"):
                try:
                    return _dt.datetime.fromtimestamp(ts).strftime(spec)
                except Exception:
                    return str(val)
            if isinstance(val, (int, float)):
                try:
                    return format(val, spec)
                except Exception:
                    return str(val)
        if isinstance(val, float):
            return f"{val:.1f}"
        if val is None:
            return "N/A"
        return str(val)

    return _TPL_RE.sub(repl, template)


# ---------------------------------------------------------------------------
# drawing helpers
# ---------------------------------------------------------------------------

def _text_bbox(draw: ImageDraw.ImageDraw, text: str, font):
    if not text:
        return (0, 0, 0, 0)
    return draw.textbbox((0, 0), text, font=font)


def draw_text(draw: ImageDraw.ImageDraw, box, text: str, font, fill,
              align: str = "left", valign: str = "middle", pad: int = 0):
    x, y, w, h = box
    if not text:
        return
    l, t, r, b = _text_bbox(draw, text, font)
    tw, th = r - l, b - t
    if align == "center":
        tx = x + (w - tw) // 2
    elif align == "right":
        tx = x + w - pad - tw
    else:
        tx = x + pad
    if valign == "top":
        ty = y + pad
    elif valign == "bottom":
        ty = y + h - pad - th
    else:
        ty = y + (h - th) // 2
    draw.text((tx - l, ty - t), text, font=font, fill=fill)


def _truncate(draw, text: str, font, max_w: int) -> str:
    if max_w <= 0:
        return ""
    l, t, r, b = _text_bbox(draw, text, font)
    if r - l <= max_w:
        return text
    ell = "…"
    out = text
    while out and _text_bbox(draw, out + ell, font)[2] > max_w:
        out = out[:-1]
    return (out + ell) if out else ell


def _fit_image(img: Image.Image, w: int, h: int, fit: str = "contain",
               background=(0, 0, 0)) -> Image.Image:
    img = img.convert("RGB")
    if fit == "stretch":
        return img.resize((w, h), Image.LANCZOS)
    if fit == "cover":
        scale = max(w / img.width, h / img.height)
        nw, nh = max(w, int(round(img.width * scale))), max(h, int(round(img.height * scale)))
        res = img.resize((nw, nh), Image.LANCZOS)
        left = (nw - w) // 2
        top = (nh - h) // 2
        return res.crop((left, top, left + w, top + h))
    # contain
    scale = min(w / img.width, h / img.height)
    nw, nh = max(1, int(round(img.width * scale))), max(1, int(round(img.height * scale)))
    res = img.resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("RGB", (w, h), background)
    canvas.paste(res, ((w - nw) // 2, (h - nh) // 2))
    return canvas


# ---------------------------------------------------------------------------
# renderer
# ---------------------------------------------------------------------------

class Renderer:
    def __init__(self):
        self.fonts = FONTS

    # -- public ------------------------------------------------------------
    def render(self, layout: dict, metrics: dict, media_lookup: Optional[Callable] = None,
               now: Optional[float] = None) -> Image.Image:
        w = int(layout.get("width") or p.WIDTH)
        h = int(layout.get("height") or p.HEIGHT)
        w = max(16, min(480, w))
        h = max(16, min(480, h))
        bg = parse_color(layout.get("background", "#000000"), (0, 0, 0))
        img = Image.new("RGB", (w, h), bg)
        draw = ImageDraw.Draw(img)
        now = time.time() if now is None else now
        for widget in layout.get("widgets") or []:
            if not isinstance(widget, dict) or widget.get("hidden"):
                continue
            try:
                self._draw_widget(img, draw, widget, metrics, now, media_lookup)
            except Exception:
                # never let one bad widget kill the whole frame
                continue
        return img

    def render_rgb565(self, layout: dict, metrics: dict,
                      media_lookup: Optional[Callable] = None) -> "np.ndarray":
        import numpy as np
        img = self.render(layout, metrics, media_lookup=media_lookup)
        return p.rgb888_to_rgb565(np.asarray(img))

    # -- widget dispatch ---------------------------------------------------
    def _draw_widget(self, img: Image.Image, draw: ImageDraw.ImageDraw, widget: dict,
                     metrics: dict, now: float, media_lookup):
        x = int(widget.get("x", 0))
        y = int(widget.get("y", 0))
        w = int(widget.get("w", 40))
        h = int(widget.get("h", 16))
        box = (x, y, w, h)
        wtype = widget.get("type", "text")
        if wtype == "metric":
            self._draw_metric(draw, box, widget, metrics)
        elif wtype == "text":
            self._draw_text(draw, box, widget, metrics)
        elif wtype == "clock":
            self._draw_clock(draw, box, widget, metrics, now)
        elif wtype == "process":
            self._draw_process(draw, box, widget, metrics)
        elif wtype == "sparkline":
            self._draw_sparkline(draw, box, widget, metrics)
        elif wtype == "bar":
            self._draw_bar(draw, box, widget, metrics)
        elif wtype == "gauge":
            self._draw_gauge(draw, box, widget, metrics)
        elif wtype == "list":
            self._draw_list(draw, box, widget, metrics)
        elif wtype == "marquee":
            self._draw_marquee(img, box, widget, metrics, now)
        elif wtype == "qr":
            self._draw_qr(img, box, widget, metrics)
        elif wtype == "image":
            self._draw_image(img, box, widget, media_lookup)
        elif wtype == "rect":
            self._draw_rect(draw, box, widget)

    # -- individual widgets ------------------------------------------------
    def _draw_metric(self, draw, box, widget, metrics):
        x, y, w, h = box
        metric = widget.get("metric", "cpu")
        color = parse_color(widget.get("color", "#e8ecf2"))
        label_color = parse_color(widget.get("label_color", "#8a94a6"))
        fs = float(widget.get("font_size", 11))
        f_val = self.fonts.get(fs, "mono", True)
        f_lbl = self.fonts.get(max(7, fs - 1), "sans", False)
        f_small = self.fonts.get(max(7, fs - 3), "sans", False)
        raw = metrics.get(metric)
        val_txt = format_metric(metric, metrics, widget.get("format") or None)
        show_label = widget.get("show_label", True)
        show_value = widget.get("show_value", True)
        show_bar = widget.get("show_bar", True)
        bar_h = 3
        bar_area = show_bar and h >= 11 and metric_percent(metric, raw) is not None
        line_h = min(h, int(fs + 3))
        val_w = int(draw.textlength(val_txt, font=f_val)) if show_value else 0
        # label (left) — never allowed to run into the value
        label = widget.get("label") or METRIC_LABELS.get(metric, metric.upper())
        label_w = 0
        if show_label and w - val_w - 4 > 4:
            label_txt = _truncate(draw, label, f_lbl, w - val_w - 4)
            draw_text(draw, (x + 1, y, w - val_w - 3, line_h), label_txt, f_lbl, label_color,
                      "left", "middle")
            label_w = int(draw.textlength(label_txt, font=f_lbl))
        # value (right)
        if show_value:
            draw_text(draw, (x, y, w - 1, line_h), val_txt, f_val, color, "right", "middle")
        # per-core mini bars (CPU)
        if widget.get("show_cores") and metric == "cpu":
            cores = metrics.get("cpu_cores") or []
            if cores:
                n = len(cores)
                bw, gap = 3, 1
                total_w = n * (bw + gap) - gap
                sx = x + label_w + 5
                max_w = w - label_w - 8 - val_w - 4
                if total_w <= max_w and total_w > 0:
                    base_y = y + line_h - 2
                    for i, c in enumerate(cores):
                        bh = max(1, int(round((line_h - 2) * max(0.0, min(100.0, float(c))) / 100.0)))
                        bx = sx + i * (bw + gap)
                        draw.rectangle([bx, base_y - bh, bx + bw - 1, base_y - 1],
                                       fill=mix((30, 36, 48), color, 0.35))
        # inline secondary metric (e.g. swap next to MEM) — only if space allows
        secondary = widget.get("secondary")
        if secondary:
            sec_txt = (widget.get("secondary_label") or METRIC_LABELS.get(secondary, secondary)) + " "
            sec_txt += format_metric(secondary, metrics, widget.get("secondary_format") or None)
            sx = x + (label_w + 5 if show_label else 1)
            avail = w - val_w - 4 - (sx - x)
            if avail >= 18:
                sec_color = parse_color(widget.get("secondary_color", "#6b7688"))
                draw_text(draw, (sx, y, avail, line_h), _truncate(draw, sec_txt, f_small, avail),
                          f_small, sec_color, "left", "middle")
        # progress bar
        if bar_area:
            pct = metric_percent(metric, raw) or 0.0
            ty = y + h - bar_h - 0
            draw.rectangle([x + 1, ty, x + w - 2, ty + bar_h - 1], fill=(28, 33, 44))
            fill_w = int(round((w - 3) * pct / 100.0))
            if fill_w > 0:
                bar_color = parse_color(widget.get("bar_color") or widget.get("color", "#e8ecf2"))
                draw.rectangle([x + 1, ty, x + 1 + fill_w - 1, ty + bar_h - 1], fill=bar_color)

    def _draw_text(self, draw, box, widget, metrics):
        x, y, w, h = box
        color = parse_color(widget.get("color", "#e8ecf2"))
        fs = float(widget.get("font_size", 10))
        font = self.fonts.get(fs, widget.get("family", "sans"), bool(widget.get("bold")))
        txt = render_template(widget.get("text", ""), metrics)
        draw_text(draw, box, txt, font, color,
                  widget.get("align", "left"), widget.get("valign", "middle"),
                  int(widget.get("padding", 0)))

    def _draw_clock(self, draw, box, widget, metrics, now):
        fmt = widget.get("format", "%H:%M")
        try:
            txt = _dt.datetime.fromtimestamp(now).strftime(fmt)
        except Exception:
            txt = "--:--"
        color = parse_color(widget.get("color", "#e8ecf2"))
        fs = float(widget.get("font_size", 20))
        font = self.fonts.get(fs, widget.get("family", "mono"), widget.get("bold", True))
        draw_text(draw, box, txt, font, color,
                  widget.get("align", "center"), widget.get("valign", "middle"))

    def _draw_process(self, draw, box, widget, metrics):
        x, y, w, h = box
        sort = widget.get("sort", "cpu")
        rows = metrics.get("top_cpu" if sort == "cpu" else "top_mem") or []
        top_n = max(1, min(8, int(widget.get("top_n", 4))))
        color = parse_color(widget.get("color", "#e8ecf2"))
        muted = parse_color(widget.get("muted_color", "#8a94a6"))
        accent = parse_color(widget.get("accent_color", "#5eead4"))
        fs = float(widget.get("font_size", 9))
        f = self.fonts.get(fs, "sans", False)
        f_num = self.fonts.get(fs, "mono", True)
        f_hdr = self.fonts.get(max(7, fs - 1), "sans", False)
        cur_y = y
        if widget.get("header", True):
            hdr = widget.get("header_text") or ("TOP CPU" if sort == "cpu" else "TOP MEM")
            draw_text(draw, (x + 1, cur_y, w // 2, int(fs + 4)), hdr, f_hdr, muted, "left", "middle")
            if metrics.get("time"):
                draw_text(draw, (x, cur_y, w - 1, int(fs + 4)), metrics["time"], f_hdr, muted,
                          "right", "middle")
            cur_y += int(fs + 4)
        avail = h - (cur_y - y)
        if avail <= 2:
            return
        row_h = max(8, min(18, avail // top_n))
        n_num = 0
        for i in range(top_n):
            ry = cur_y + i * row_h
            if ry + row_h > y + h + 1:
                break
            if i >= len(rows):
                break
            r = rows[i]
            name = str(r.get("name") or "?")
            compact = w < 110
            if sort == "cpu":
                right = (f"{float(r.get('cpu', 0)):.1f}%" if compact
                         else f"{float(r.get('cpu', 0)):.1f}% {human_bytes(r.get('rss', 0))}")
            else:
                right = (f"{float(r.get('mem', 0)):.1f}%" if compact
                         else f"{float(r.get('mem', 0)):.1f}% {human_bytes(r.get('rss', 0))}")
            draw_text(draw, (x + 1, ry, 8 if widget.get("show_rank", True) else 0, row_h),
                      str(i + 1) if widget.get("show_rank", True) else "", f_num, accent, "left", "middle")
            rank_w = int(draw.textlength("1", font=f_num) + 4) if widget.get("show_rank", True) else 0
            num_w = int(draw.textlength(right, font=f_num))
            name_x = x + 1 + rank_w
            name_max = w - rank_w - num_w - 8
            name_txt = _truncate(draw, name, f, name_max)
            draw_text(draw, (name_x, ry, name_max, row_h), name_txt, f, color, "left", "middle")
            draw_text(draw, (x, ry, w - 1, row_h), right, f_num, color if i == 0 else muted,
                      "right", "middle")
            n_num += 1
        if n_num == 0:
            draw_text(draw, (x + 1, cur_y, w, row_h), "无进程数据", f, muted, "left", "middle")

    def _draw_sparkline(self, draw, box, widget, metrics):
        x, y, w, h = box
        metric = widget.get("metric", "cpu")
        color = parse_color(widget.get("color", "#5eead4"))
        hist = (metrics.get("history") or {}).get(metric)
        if not hist:
            hist = metrics.get("_history", {}).get(metric) or []
        if not hist:
            return
        max_points = max(2, int(widget.get("points", w)))
        vals = list(hist)[-max_points:]
        if len(vals) < 2:
            return
        vmin = widget.get("min")
        vmax = widget.get("max")
        lo = float(vmin) if vmin is not None else min(vals)
        hi = float(vmax) if vmax is not None else max(vals)
        if hi - lo < 1e-9:
            hi = lo + 1.0
        pad = 2
        pts = []
        for i, v in enumerate(vals):
            px = x + pad + int(round((w - 2 * pad - 1) * i / (len(vals) - 1)))
            py = y + h - pad - int(round((h - 2 * pad) * (float(v) - lo) / (hi - lo)))
            pts.append((px, max(y + 1, min(y + h - 1, py))))
        if widget.get("fill", True):
            fill_col = mix(parse_color(widget.get("fill_color", widget.get("color", "#5eead4"))),
                           (10, 12, 16), 0.72)
            poly = pts + [(pts[-1][0], y + h - 1), (pts[0][0], y + h - 1)]
            draw.polygon(poly, fill=fill_col)
        draw.line(pts, fill=color, width=int(widget.get("line_width", 1)))

    def _draw_bar(self, draw, box, widget, metrics):
        x, y, w, h = box
        metric = widget.get("metric", "cpu")
        raw = metrics.get(metric)
        pct = metric_percent(metric, raw) or 0.0
        color = parse_color(widget.get("color", "#5eead4"))
        track = parse_color(widget.get("track_color", "#1c212c"))
        fs = float(widget.get("font_size", 9))
        f = self.fonts.get(fs, "mono", True)
        f_l = self.fonts.get(fs, "sans", False)
        label = widget.get("label") or METRIC_LABELS.get(metric, metric.upper())
        val = format_metric(metric, metrics, widget.get("format") or None)
        bar_h = max(3, min(h - 2, int(widget.get("bar_height", 5))))
        bar_y = y + h - bar_h
        lw = int(draw.textlength(label, font=f_l)) + 4 if label else 0
        vw = int(draw.textlength(val, font=f)) + 4 if widget.get("show_value", True) else 0
        bx = x + lw
        bw = max(4, w - lw - vw - 2)
        if label:
            draw_text(draw, (x + 1, y, lw, h), label, f_l, parse_color(widget.get("label_color", "#8a94a6")),
                      "left", "top")
        draw.rectangle([bx, bar_y, bx + bw - 1, bar_y + bar_h - 1], fill=track)
        fw = int(round(bw * max(0.0, min(100.0, pct)) / 100.0))
        if fw > 0:
            draw.rectangle([bx, bar_y, bx + fw - 1, bar_y + bar_h - 1], fill=color)
        if widget.get("show_value", True):
            draw_text(draw, (x, y, w - 1, h), val, f, color, "right", "top")

    def _draw_gauge(self, draw, box, widget, metrics):
        x, y, w, h = box
        metric = widget.get("metric", "cpu")
        raw = metrics.get(metric)
        pct = metric_percent(metric, raw)
        pct = 0.0 if pct is None else pct
        color = parse_color(widget.get("color", "#5eead4"))
        track = parse_color(widget.get("track_color", "#1c212c"))
        d = min(w, h) - 2
        if d < 10:
            return
        ox = x + (w - d) // 2
        oy = y + (h - d) // 2
        bbox = [ox, oy, ox + d, oy + d]
        width = max(2, d // 10)
        start, span = 135, 270
        draw.arc(bbox, start=start, end=start + span, fill=track, width=width)
        draw.arc(bbox, start=start, end=start + max(1, int(span * pct / 100.0)), fill=color, width=width)
        text = widget.get("text") or format_metric(metric, metrics, widget.get("format") or None)
        fs = float(widget.get("font_size", max(8, d // 4)))
        f = self.fonts.get(fs, "mono", True)
        draw_text(draw, box, text, f, color, "center", "middle")
        if widget.get("label"):
            f_l = self.fonts.get(max(7, fs - 3), "sans", False)
            draw_text(draw, (x, y + int(h * 0.68), w, int(fs + 2)), widget["label"], f_l,
                      parse_color(widget.get("label_color", "#8a94a6")), "center", "middle")

    def _draw_list(self, draw, box, widget, metrics):
        x, y, w, h = box
        source = widget.get("source", "disks")
        color = parse_color(widget.get("color", "#e8ecf2"))
        muted = parse_color(widget.get("muted_color", "#8a94a6"))
        accent = parse_color(widget.get("accent_color", "#5eead4"))
        fs = float(widget.get("font_size", 9))
        f = self.fonts.get(fs, "sans", False)
        f_num = self.fonts.get(fs, "mono", True)
        f_hdr = self.fonts.get(max(7, fs - 1), "sans", False)
        cur_y = y
        if widget.get("header", True):
            hdr = widget.get("header_text") or ("磁盘" if source == "disks" else "传感器")
            draw_text(draw, (x + 1, cur_y, w, int(fs + 4)), hdr, f_hdr, muted, "left", "middle")
            cur_y += int(fs + 4)
        top_n = max(1, min(8, int(widget.get("top_n", 2))))
        avail = h - (cur_y - y)
        if avail <= 2:
            return
        row_h = max(8, min(18, avail // top_n))
        if source == "disks":
            items = metrics.get("disks") or []
            for i, d in enumerate(items[:top_n]):
                ry = cur_y + i * row_h
                mount = str(d.get("mount", "?"))
                right = f"{float(d.get('percent', 0)):.0f}%  {human_bytes(d.get('used', 0))}/{human_bytes(d.get('total', 0))}"
                rw = int(draw.textlength(right, font=f_num))
                draw_text(draw, (x + 1, ry, w - rw - 6, row_h),
                          _truncate(draw, mount, f, w - rw - 8), f, color, "left", "middle")
                draw_text(draw, (x, ry, w - 1, row_h), right, f_num,
                          accent if i == 0 else muted, "right", "middle")
        elif source == "sensors":
            items = metrics.get("sensors") or []
            for i, s in enumerate(items[:top_n]):
                ry = cur_y + i * row_h
                label = f"{s.get('chip', '')}/{s.get('label', '')}"
                right = f"{s.get('value', 0):.0f}°C"
                rw = int(draw.textlength(right, font=f_num))
                draw_text(draw, (x + 1, ry, w - rw - 6, row_h),
                          _truncate(draw, label, f, w - rw - 8), f, color, "left", "middle")
                draw_text(draw, (x, ry, w - 1, row_h), right, f_num, muted, "right", "middle")
        else:  # generic text lines from template
            lines = str(widget.get("lines", "")).split("\n")
            for i, line in enumerate(lines[:top_n]):
                ry = cur_y + i * row_h
                draw_text(draw, (x + 1, ry, w - 2, row_h),
                          _truncate(draw, render_template(line, metrics), f, w - 2),
                          f, color, "left", "middle")

    def _draw_marquee(self, img, box, widget, metrics, now):
        x, y, w, h = box
        if w <= 0 or h <= 0:
            return
        text = render_template(widget.get("text", ""), metrics)
        if not text:
            return
        color = parse_color(widget.get("color", "#e8ecf2"))
        fs = float(widget.get("font_size", 14))
        font = self.fonts.get(fs, widget.get("family", "sans"), widget.get("bold", True))
        speed = float(widget.get("speed", 30))
        layer = Image.new("RGBA", (max(1, w), max(1, h)), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        l, t, r, b = ld.textbbox((0, 0), text, font=font)
        tw = r - l
        th = b - t
        ty = (h - th) // 2 - t
        # Seamless loop: repeat the text with a small gap and draw two copies so
        # the band never shows an empty "gap frame" while the text wraps around.
        gap = max(16, int(fs * 2))
        cycle = max(1, tw + gap)
        offset = int((now * speed) % cycle)
        x0 = w - offset
        ld.text((x0 - l, ty), text, font=font, fill=color + (255,))
        ld.text((x0 + cycle - l, ty), text, font=font, fill=color + (255,))
        img.paste(layer, (x, y), layer)

    def _draw_qr(self, img, box, widget, metrics):
        x, y, w, h = box
        text = render_template(widget.get("text", "{ip}"), metrics) or "http://{ip}:8095"
        try:
            import qrcode
        except Exception:
            draw = ImageDraw.Draw(img)
            f = self.fonts.get(10, "mono", True)
            draw_text(draw, box, text, f, parse_color(widget.get("color", "#ffffff")),
                      "center", "middle")
            return
        fg = parse_color(widget.get("color", "#ffffff"))
        bg = parse_color(widget.get("bgcolor", "#000000"))
        qr = qrcode.QRCode(border=1, box_size=1, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(text)
        qr.make(fit=True)
        matrix = qr.get_matrix()
        n = len(matrix)
        if n == 0:
            return
        side = max(1, min(w, h))
        cell = max(1, side // n)
        size = cell * n
        qr_img = Image.new("RGB", (size, size), bg)
        qd = ImageDraw.Draw(qr_img)
        for r_i, row in enumerate(matrix):
            for c_i, on in enumerate(row):
                if on:
                    qd.rectangle([c_i * cell, r_i * cell, (c_i + 1) * cell - 1, (r_i + 1) * cell - 1], fill=fg)
        ox = x + (w - size) // 2
        oy = y + (h - size) // 2
        img.paste(qr_img, (ox, oy))

    def _draw_image(self, img, box, widget, media_lookup):
        x, y, w, h = box
        mid = widget.get("media_id")
        src = media_lookup(mid) if (media_lookup is not None and mid) else None
        if src is None:
            # Placeholder hint instead of a silent blank area (configured in
            # the editor or the template content-config dialog).
            draw = ImageDraw.Draw(img)
            f = self.fonts.get(8, "sans", False)
            hint = "未选择图片" if not mid else "图片缺失"
            draw_text(draw, box, hint, f, parse_color(widget.get("placeholder_color", "#8a94a6")),
                      "center", "middle")
            return
        fit = widget.get("fit", "cover")
        out = _fit_image(src, max(1, w), max(1, h), fit)
        img.paste(out, (x, y))

    def _draw_rect(self, draw, box, widget):
        x, y, w, h = box
        color = parse_color(widget.get("color", "#1c212c"))
        radius = int(widget.get("radius", 0))
        if radius > 0:
            draw.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=min(radius, w // 2, h // 2),
                                   fill=color)
        else:
            draw.rectangle([x, y, x + w - 1, y + h - 1], fill=color)


RENDERER = Renderer()


# ---------------------------------------------------------------------------
# post-processing / device transform helpers
# ---------------------------------------------------------------------------

def render_layout(layout: dict, metrics: dict, media_lookup: Optional[Callable] = None) -> Image.Image:
    return RENDERER.render(layout, metrics, media_lookup=media_lookup)


def quantize_rgb565(img: Image.Image) -> Image.Image:
    """Return the image exactly as the panel will show it (RGB565 quantised)."""
    import numpy as np
    arr = np.asarray(img.convert("RGB"))
    q = p.rgb888_to_rgb565(arr)
    return Image.fromarray(p.rgb565_to_rgb888(q), "RGB")


def to_rgb565(img: Image.Image):
    import numpy as np
    return p.rgb888_to_rgb565(np.asarray(img.convert("RGB")))


def png_bytes(img: Image.Image, scale: int = 1) -> bytes:
    if scale and scale != 1:
        img = img.resize((img.width * scale, img.height * scale), Image.NEAREST)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def preview_image(layout: dict, metrics: dict, scale: int = 4,
                  media_lookup: Optional[Callable] = None) -> Image.Image:
    img = render_layout(layout, metrics, media_lookup=media_lookup)
    img = quantize_rgb565(img)
    if scale != 1:
        img = img.resize((img.width * scale, img.height * scale), Image.NEAREST)
    return img


def transform_for_device(img: Image.Image, target_w: int = p.WIDTH, target_h: int = p.HEIGHT,
                         rotate: Optional[int] = None, mirror_h: bool = False,
                         mirror_v: bool = False) -> Image.Image:
    """Bring a rendered canvas to the panel's native geometry (160x80)."""
    img = img.convert("RGB")
    if rotate is None:
        # portrait canvases are pre-rotated 90 deg clockwise by default
        if img.width == target_h and img.height == target_w and img.size != (target_w, target_h):
            rotate = 90
        else:
            rotate = 0
    rotate = int(rotate) % 360
    if rotate == 90:
        img = img.transpose(Image.ROTATE_270)   # 90 deg clockwise
    elif rotate == 180:
        img = img.transpose(Image.ROTATE_180)
    elif rotate == 270:
        img = img.transpose(Image.ROTATE_90)    # 90 deg counter-clockwise
    if mirror_h:
        img = ImageOps.mirror(img)
    if mirror_v:
        img = ImageOps.flip(img)
    if (img.width, img.height) != (target_w, target_h):
        img = _fit_image(img, target_w, target_h, "contain")
    return img


def apply_brightness(img: Image.Image, percent: float) -> Image.Image:
    try:
        pct = max(5.0, min(100.0, float(percent)))
    except Exception:
        pct = 100.0
    if pct >= 99.5:
        return img
    return ImageEnhance.Brightness(img).enhance(pct / 100.0)


def apply_antiburnt(img: Image.Image, offset_range: int = 2) -> Image.Image:
    """Shift the picture by a couple of pixels to avoid LCD image retention."""
    dx = random.randint(-offset_range, offset_range)
    dy = random.randint(-offset_range, offset_range)
    if dx == 0 and dy == 0:
        return img
    out = Image.new("RGB", img.size, (0, 0, 0))
    out.paste(img, (dx, dy))
    return out
