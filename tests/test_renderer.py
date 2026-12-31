"""Renderer / layout validation tests (no hardware, no server)."""

import os
import sys
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from msu2_web import defaults as D
from msu2_web import protocol as p
from msu2_web import renderer as R
from msu2_web.layouts import WIDGET_TYPES, validate_layout, validate_widget
from msu2_web.metrics import human_bytes, human_duration, human_rate


def sample_metrics():
    return {
        "ts": 1798649000.0, "time": "00:30", "time_sec": "00:30:05", "date": "2026-12-31",
        "date_short": "12-31", "weekday": "周四", "lunar": "冬月廿三", "lunar_full": "马年 冬月廿三",
        "hostname": "test-host", "ip": "192.168.1.10",
        "cpu": 42.0, "cpu_cores": [40.0, 41.0, 43.0, 44.0], "cpu_count": 4, "cpu_freq": 1800,
        "load1": 0.75, "load5": 0.5, "load15": 0.4,
        "mem": 66.6, "mem_used": 10 * 1024 ** 3, "mem_total": 16 * 1024 ** 3,
        "swap": 16.0, "swap_used": 3 * 1024 ** 3, "swap_total": 16 * 1024 ** 3,
        "disk": 47.5, "disk_used": 400 * 1024 ** 3, "disk_total": 900 * 1024 ** 3,
        "disks": [
            {"mount": "/", "percent": 47.5, "used": 400 * 1024 ** 3, "total": 900 * 1024 ** 3},
            {"mount": "/data", "percent": 62.0, "used": 1200 * 1024 ** 3, "total": 1900 * 1024 ** 3},
        ],
        "disk_read": 12.4 * 1024 ** 2, "disk_write": 3.1 * 1024 ** 2,
        "net_down": 1.2 * 1024 ** 2, "net_up": 0.3 * 1024 ** 2,
        "net_total_recv": 236955880048, "net_total_sent": 340624237447,
        "temp": 42.0, "sensors": [{"chip": "coretemp", "label": "Package id 0", "value": 42.0}],
        "battery": None, "battery_plugged": None,
        "processes": 123,
        "top_cpu": [{"pid": 1, "name": "java", "cpu": 12.5, "mem": 3.0, "rss": 210 * 1024 ** 2},
                    {"pid": 2, "name": "node", "cpu": 3.2, "mem": 1.0, "rss": 80 * 1024 ** 2}],
        "top_mem": [{"pid": 1, "name": "java", "cpu": 0.5, "mem": 8.0, "rss": 900 * 1024 ** 2}],
        "uptime": 140000, "ping": 12.0, "ping_host": "223.5.5.5",
        "weather": {"city": "上海", "temp": 12.0, "desc": "多云", "tmax": 15.0, "tmin": 8.0},
        "now_playing": "",
        "history": {"cpu": [10, 20, 30, 40], "net_down": [100, 200, 300]},
    }


class ValidationTests(unittest.TestCase):
    def test_validate_layout_clamps_and_dedups(self):
        lay = {
            "width": 160, "height": 80, "name": " t ", "background": "bad",
            "widgets": [
                {"id": "a", "type": "metric", "x": 150, "y": 70, "w": 100, "h": 100},
                {"id": "a", "type": "text", "x": -5, "y": -3, "w": 0, "h": 0, "text": "x"},
                {"type": "nope", "x": 1, "y": 1, "w": 10, "h": 10},
                "garbage",
            ],
        }
        out = validate_layout(lay, "demo")
        self.assertEqual(out["id"], "demo")
        self.assertEqual(out["background"], "#000000")
        self.assertEqual(out["width"], 160)
        a = out["widgets"][0]
        self.assertLessEqual(a["x"] + a["w"], 160)
        self.assertLessEqual(a["y"] + a["h"], 80)
        ids = [w["id"] for w in out["widgets"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(out["widgets"][2]["type"], "text")  # unknown type falls back
        self.assertEqual(out["widgets"][2]["x"], 1)
        self.assertEqual(out["widgets"][2]["y"], 1)

    def test_validate_widget_keeps_arbitrary_small_fields(self):
        w = validate_widget({"type": "metric", "x": 1, "y": 2, "w": 3, "h": 4, "foo": "bar"}, 160, 80, 0)
        self.assertEqual(w["foo"], "bar")
        self.assertIn("id", w)


class FormatTests(unittest.TestCase):
    def test_human_helpers(self):
        self.assertEqual(human_bytes(512), "512B")
        self.assertEqual(human_bytes(1536), "1.5KB")
        self.assertEqual(human_bytes(1024 ** 3), "1.0GB")
        self.assertEqual(human_rate(1024), "1.0KB/s")
        self.assertEqual(human_duration(65), "1m05s")
        self.assertEqual(human_duration(90000), "1d1h")

    def test_metric_and_template_formatting(self):
        m = sample_metrics()
        self.assertEqual(R.format_metric("cpu", m), "42%")
        self.assertEqual(R.format_metric("temp", m), "42°C")
        self.assertEqual(R.format_metric("net_down", m), "1.2MB/s")
        self.assertEqual(R.render_template("{hostname} {cpu:.0f}% {lunar}", m), "test-host 42% 冬月廿三")
        import datetime as _dt
        self.assertEqual(R.render_template("{time:%H-%M}", m), _dt.datetime.fromtimestamp(m["ts"]).strftime("%H-%M"))
        self.assertIn("1.2MB/s", R.render_template("{net_down_h}", m))
        self.assertEqual(R.render_template("{unknown_key}", m), "")

    def test_metric_percent(self):
        self.assertEqual(R.metric_percent("cpu", 150), 100.0)
        self.assertEqual(R.metric_percent("temp", 42), 42.0)
        self.assertIsNone(R.metric_percent("net_down", 999))


class RenderTests(unittest.TestCase):
    def test_render_all_default_layouts(self):
        m = sample_metrics()
        for lay in D.TEMPLATES:
            img = R.render_layout(lay, m)
            self.assertEqual(img.size, (lay["width"], lay["height"]), lay["id"])
            arr = np.asarray(img)
            self.assertGreater(int(arr[:, :, :].sum()), 0, lay["id"])  # not entirely black
            # every widget should fit inside the canvas
            for w in lay["widgets"]:
                self.assertLessEqual(w["x"] + w["w"], lay["width"], (lay["id"], w["id"]))
                self.assertLessEqual(w["y"] + w["h"], lay["height"], (lay["id"], w["id"]))

    def test_render_never_raises_on_bad_widget(self):
        lay = {"width": 160, "height": 80, "widgets": [
            {"id": "x", "type": "metric", "metric": "cpu", "x": 0, "y": 0, "w": 50, "h": 20,
             "font_size": "abc", "color": 123},
            {"id": "y", "type": "image", "x": 0, "y": 0, "w": 50, "h": 20, "media_id": "missing"},
        ]}
        img = R.render_layout(lay, sample_metrics(), media_lookup=lambda mid: None)
        self.assertEqual(img.size, (160, 80))

    def test_preview_quantised_and_scaled(self):
        m = sample_metrics()
        img = R.preview_image(D.L_OVERVIEW, m, scale=4)
        self.assertEqual(img.size, (640, 320))
        arr = np.asarray(img)
        # RGB565 quantisation: low 3 bits of R/B and low 2 bits of G are zero
        self.assertTrue(np.all((arr[:, :, 0] & 0x07) == 0))
        self.assertTrue(np.all((arr[:, :, 1] & 0x03) == 0))

    def test_sparkline_and_gauges_and_qr(self):
        m = sample_metrics()
        lay = D.L_GAUGE
        img = R.render_layout(lay, m)
        self.assertGreater(int(np.asarray(img).sum()), 0)
        img2 = R.render_layout(D.L_IP_QR, m)
        self.assertGreater(int(np.asarray(img2).sum()), 0)

    def test_image_widget_uses_media_lookup(self):
        m = sample_metrics()
        red = Image.new("RGB", (160, 80), (255, 0, 0))
        lay = {"width": 160, "height": 80, "widgets": [
            {"id": "i", "type": "image", "x": 10, "y": 5, "w": 40, "h": 30,
             "media_id": "m1", "fit": "stretch"}]}
        img = R.render_layout(lay, m, media_lookup=lambda mid: red if mid == "m1" else None)
        self.assertEqual(img.getpixel((20, 10)), (255, 0, 0))
        self.assertEqual(img.getpixel((0, 0)), (0, 0, 0))


class TransformTests(unittest.TestCase):
    def test_portrait_rotation_cw(self):
        # 80x160 portrait image: mark top-left and bottom-right
        img = Image.new("RGB", (80, 160), (0, 0, 0))
        img.putpixel((0, 0), (255, 0, 0))
        img.putpixel((79, 159), (0, 255, 0))
        out = R.transform_for_device(img, 160, 80, rotate=90)
        self.assertEqual(out.size, (160, 80))
        # 90 deg clockwise: top-left -> top-right, bottom-right -> bottom-left
        self.assertEqual(out.getpixel((159, 0)), (255, 0, 0))
        self.assertEqual(out.getpixel((0, 79)), (0, 255, 0))

    def test_mirror_and_brightness(self):
        img = Image.new("RGB", (160, 80), (0, 0, 0))
        img.putpixel((0, 0), (255, 255, 255))
        m = R.transform_for_device(img, 160, 80, rotate=0, mirror_h=True)
        self.assertEqual(m.getpixel((159, 0)), (255, 255, 255))
        v = R.transform_for_device(img, 160, 80, rotate=0, mirror_v=True)
        self.assertEqual(v.getpixel((0, 79)), (255, 255, 255))
        dark = R.apply_brightness(Image.new("RGB", (4, 4), (100, 100, 100)), 50)
        self.assertEqual(dark.getpixel((0, 0)), (50, 50, 50))

    def test_default_landscape_transform_is_identity(self):
        img = Image.new("RGB", (160, 80), (10, 20, 30))
        out = R.transform_for_device(img, 160, 80)
        self.assertEqual(out.size, (160, 80))
        self.assertEqual(out.getpixel((5, 5)), (10, 20, 30))


    def test_weather_fallback_and_image_placeholder(self):
        m = sample_metrics()
        m["weather"] = None
        ctx = R.template_context(m)
        self.assertEqual(ctx["weather_temp"], "--")
        self.assertEqual(ctx["weather_city"], "未配置天气")
        img = R.render_layout(D.L_WEATHER, m)
        self.assertEqual(img.size, (160, 80))
        self.assertGreater(int(np.asarray(img).sum()), 0)
        lay = {"width": 160, "height": 80, "background": "#000000", "widgets": [
            {"id": "i", "type": "image", "x": 10, "y": 10, "w": 80, "h": 40, "media_id": ""}]}
        img2 = R.render_layout(lay, m, media_lookup=lambda mid: None)
        self.assertGreater(int(np.asarray(img2).sum()), 0)


class TemplateCatalogTests(unittest.TestCase):
    """v2.1: categorized built-in template library (39 templates)."""

    def test_catalog_size_and_metadata(self):
        tpls = D.get_templates()
        self.assertGreaterEqual(len(tpls), 45)
        self.assertEqual(len({t["id"] for t in tpls}), len(tpls), "unique template ids")
        self.assertEqual(set(t["category"] for t in tpls), set(D.TEMPLATE_CATEGORIES))
        for cat in D.TEMPLATE_CATEGORIES:
            n = sum(1 for t in tpls if t["category"] == cat)
            self.assertGreaterEqual(n, 3, f"category {cat} should have >=3 templates")
        for t in tpls:
            self.assertTrue(t["id"].startswith("tpl-"), t["id"])
            self.assertTrue(t["builtin"])
            self.assertIsInstance(t["description"], str)
            self.assertGreaterEqual(len(t["description"]), 4, t["id"])
            self.assertEqual(t["widget_count"], len(t["widgets"]), t["id"])
            self.assertIn((t["width"], t["height"]), ((160, 80), (80, 160)), t["id"])
        # both orientations well represented
        land = [t for t in tpls if (t["width"], t["height"]) == (160, 80)]
        port = [t for t in tpls if (t["width"], t["height"]) == (80, 160)]
        self.assertGreaterEqual(len(land), 25)
        self.assertEqual(len(port), len(land), "every landscape template has a portrait twin")
        # portrait parity per category
        for cat in D.TEMPLATE_CATEGORIES:
            lc = sum(1 for t in land if t["category"] == cat)
            pc = sum(1 for t in port if t["category"] == cat)
            self.assertEqual(lc, pc, f"category {cat}: landscape/portrait parity ({lc} vs {pc})")

    def test_catalog_covers_every_widget_type(self):
        types_used = set()
        for t in D.get_templates():
            types_used.update(w.get("type") for w in t["widgets"])
        self.assertEqual(types_used, set(WIDGET_TYPES))

    def test_every_template_renders_within_canvas(self):
        m = sample_metrics()
        for t in D.get_templates():
            for w in t["widgets"]:
                self.assertGreaterEqual(w["x"], 0, (t["id"], w["id"]))
                self.assertGreaterEqual(w["y"], 0, (t["id"], w["id"]))
                self.assertLessEqual(w["x"] + w["w"], t["width"], (t["id"], w["id"]))
                self.assertLessEqual(w["y"] + w["h"], t["height"], (t["id"], w["id"]))
                self.assertGreaterEqual(w["w"], 1, (t["id"], w["id"]))
                self.assertGreaterEqual(w["h"], 1, (t["id"], w["id"]))
            img = R.render_layout(t, m)
            self.assertEqual(img.size, (t["width"], t["height"]), t["id"])
            self.assertGreater(int(np.asarray(img).sum()), 0, t["id"])
            # preview_image must produce a clean 2:1 / 1:2 scaled image
            prev = R.preview_image(t, m, scale=2)
            self.assertEqual(prev.size, (t["width"] * 2, t["height"] * 2), t["id"])

    def test_get_templates_returns_isolated_copies(self):
        a = D.get_templates()
        a[0]["widgets"][0]["x"] = 999
        a[0]["name"] = "mutated"
        b = D.get_templates()
        self.assertNotEqual(b[0]["name"], "mutated")
        self.assertNotEqual(b[0]["widgets"][0]["x"], 999)


if __name__ == "__main__":
    unittest.main()
