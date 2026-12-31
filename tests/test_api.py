"""API + service integration tests with the simulated device (no hardware)."""

import io
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from msu2_web.server import create_app
from msu2_web.service import Service


def make_png(w=160, h=80, color=(255, 0, 0)):
    img = Image.new("RGB", (w, h), color)
    for x in range(0, w, 10):
        for y in range(h):
            img.putpixel((x, y), (255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_gif(n=4, size=(80, 40)):
    frames = []
    for i in range(n):
        img = Image.new("RGB", size, [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)][i % 4])
        frames.append(img)
    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=80, loop=0)
    return buf.getvalue()


def make_video(path, seconds=1.0, fps=10, size="160x80"):
    ff = shutil.which("ffmpeg")
    if not ff:
        return False
    subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc=size={size}:rate={fps}:duration={seconds}",
                    "-pix_fmt", "yuv420p", path], check=True)
    return True


def wait_until(cond, timeout=8.0, interval=0.05):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(interval)
    return bool(cond())


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="msu2-api-")
        cls.svc = Service(data_dir=cls.tmp, sim=True)
        cls.svc.start()
        cls.app = create_app(cls.svc)
        cls.c = cls.app.test_client()
        assert wait_until(lambda: cls.c.get("/api/state").get_json()["devices"], 5)
        assert wait_until(lambda: cls._dev()["stats"]["frames"] >= 1, 5)

    @classmethod
    def tearDownClass(cls):
        cls.svc.stop()
        time.sleep(0.2)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def _dev(cls):
        st = cls.c.get("/api/state").get_json()
        return st["devices"][0] if st["devices"] else {}

    # ------------------------------------------------------------------
    def test_01_health_state_templates(self):
        h = self.c.get("/api/health").get_json()
        self.assertTrue(h["ok"])
        self.assertEqual(h["version"], "2.1.0")
        st = self.c.get("/api/state").get_json()
        self.assertTrue(st["app"]["sim"])
        dev = st["devices"][0]
        self.assertEqual(dev["id"], "sim")
        self.assertEqual(dev["info"]["lcd_width"], 160)
        self.assertEqual(dev["info"]["lcd_height"], 80)
        self.assertEqual([p["id"] for p in st["pages"]],
                         ["overview", "process-cpu", "process-mem", "disk-net"])
        self.assertGreaterEqual(len(st["layouts"]), 7)
        tr = self.c.get("/api/templates").get_json()
        self.assertGreaterEqual(len(tr["templates"]), 35)
        self.assertIn("监控", tr["categories"])
        self.assertEqual({t["category"] for t in tr["templates"]}, set(tr["categories"]))
        m = self.c.get("/api/metrics").get_json()
        self.assertIn("cpu", m)
        self.assertIn("top_cpu", m)
        self.assertIn("swap", m)
        self.assertIn("disks", m)

    def test_02_index_and_static(self):
        self.assertEqual(self.c.get("/").status_code, 200)
        self.assertEqual(self.c.get("/static/app.js").status_code, 200)
        self.assertEqual(self.c.get("/static/style.css").status_code, 200)
        self.assertEqual(self.c.get("/static/favicon.svg").status_code, 200)

    def test_03_layout_crud_and_preview(self):
        # read the seeded overview layout
        lay = self.c.get("/api/layouts/overview").get_json()["layout"]
        self.assertEqual(lay["width"], 160)
        self.assertEqual(len(lay["widgets"]), 8)
        # create a new layout
        new = {"id": "t-layout", "name": "测试布局", "width": 160, "height": 80,
               "background": "#000000", "widgets": [
                   {"id": "t1", "type": "text", "x": 4, "y": 4, "w": 100, "h": 14,
                    "text": "hello {hostname}", "font_size": 10},
                   {"id": "t2", "type": "metric", "x": 4, "y": 24, "w": 150, "h": 18,
                    "metric": "cpu", "label": "CPU", "color": "#34d399"},
               ]}
        r = self.c.put("/api/layouts/t-layout", json=new)
        self.assertEqual(r.status_code, 200)
        saved = r.get_json()["layout"]
        self.assertEqual(saved["name"], "测试布局")
        self.assertEqual(len(saved["widgets"]), 2)
        # preview with the given layout body
        r = self.c.post("/api/preview?scale=4", json={"layout": saved})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "image/png")
        im = Image.open(io.BytesIO(r.data))
        self.assertEqual(im.size, (640, 320))
        # preview by layout id
        r = self.c.get("/api/layouts/t-layout/preview.png?scale=2")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Image.open(io.BytesIO(r.data)).size, (320, 160))
        # duplicate
        r = self.c.post("/api/layouts/t-layout/duplicate", json={"name": "测试布局副本"})
        dup = r.get_json()["layout"]
        self.assertNotEqual(dup["id"], "t-layout")
        self.assertEqual(dup["name"], "测试布局副本")
        # delete the duplicate and the original
        self.assertTrue(self.c.delete(f"/api/layouts/{dup['id']}").get_json()["ok"])
        self.assertTrue(self.c.delete("/api/layouts/t-layout").get_json()["ok"])
        self.assertEqual(self.c.delete("/api/layouts/overview").status_code, 400)  # in use
        # portrait canvas preview
        lay2 = dict(saved, width=80, height=160, widgets=[dict(saved["widgets"][0], w=72, h=16)])
        r = self.c.post("/api/preview?scale=2", json={"layout": lay2})
        self.assertEqual(Image.open(io.BytesIO(r.data)).size, (160, 320))

    def test_04_simulated_preview_reflects_flip_orientation_mirror(self):
        normal = self.c.get("/api/devices/sim/simulated.png?scale=2&flip=0").data
        flipped = self.c.get("/api/devices/sim/simulated.png?scale=2&flip=1").data
        self.assertNotEqual(normal, flipped)
        # explicit layout + simulated POST
        lay = self.c.get("/api/layouts/overview").get_json()["layout"]
        r = self.c.post("/api/simulated?scale=2", json={"layout": lay, "device_id": "sim", "flip": 1, "mirror_h": True})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Image.open(io.BytesIO(r.data)).size, (320, 160))
        r2 = self.c.post("/api/simulated?scale=2", json={"layout": lay, "device_id": "sim", "flip": 0})
        self.assertNotEqual(r.data, r2.data)

    def test_05_device_settings_pages_clear(self):
        r = self.c.post("/api/devices/sim/settings", json={"flip": 1, "orientation": "portrait",
                                                          "mirror_h": True, "brightness": 80})
        ds = r.get_json()["settings"]
        self.assertEqual(ds["flip"], 1)
        self.assertEqual(ds["orientation"], "portrait")
        self.assertTrue(ds["mirror_h"])
        self.assertEqual(ds["brightness"], 80)
        self.assertEqual(self.svc.devices["sim"].device.direction, 1)
        # flip back and landscape
        self.c.post("/api/devices/sim/settings", json={"flip": 0, "orientation": "landscape",
                                                      "mirror_h": False, "brightness": 100})
        # page switching
        r = self.c.post("/api/devices/sim/page", json={"page_id": "process-cpu"})
        self.assertEqual(r.get_json()["page"]["id"], "process-cpu")
        r = self.c.post("/api/devices/sim/page", json={"step": 1})
        self.assertEqual(r.get_json()["page"]["id"], "process-mem")
        r = self.c.post("/api/devices/sim/page", json={"step": -1})
        self.assertEqual(r.get_json()["page"]["id"], "process-cpu")
        self.c.post("/api/devices/sim/page", json={"page_id": "overview"})
        frames = self._dev()["stats"]["frames"]
        self.assertTrue(wait_until(lambda: self._dev()["stats"]["frames"] > frames, 5))
        # clear screen
        r = self.c.post("/api/devices/sim/clear")
        self.assertTrue(r.get_json()["ok"])
        # device detail & sfr
        d = self.c.get("/api/devices/sim").get_json()["device"]
        self.assertIn("sfr", d)
        self.assertEqual(d["sfr"][0]["name"], "Lcd_X")

    def test_06_media_upload_image_play_stop(self):
        png = make_png()
        r = self.c.post("/api/media", data={"file": (io.BytesIO(png), "red.png")},
                        content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200)
        entry = r.get_json()["media"]
        mid = entry["id"]
        self.assertEqual(entry["type"], "image")
        self.assertEqual((entry["width"], entry["height"]), (160, 80))
        # list + thumbnail
        media = self.c.get("/api/media").get_json()["media"]
        self.assertTrue(any(m["id"] == mid for m in media))
        th = self.c.get(f"/api/media/{mid}/thumb")
        self.assertEqual(th.status_code, 200)
        self.assertEqual(th.mimetype, "image/png")
        # play image
        r = self.c.post("/api/devices/sim/play", json={"media_id": mid, "fit": "stretch", "loop": True})
        self.assertEqual(r.status_code, 200)
        pb = r.get_json()["playback"]
        self.assertTrue(pb["active"])
        self.assertEqual(pb["kind"], "image")
        time.sleep(0.4)
        self.assertTrue(self._dev()["playback"]["active"])
        # stop
        r = self.c.post("/api/devices/sim/playback", json={"action": "stop"})
        self.assertFalse(r.get_json()["playback"]["active"])
        # invalid media
        self.assertEqual(self.c.post("/api/devices/sim/play", json={"media_id": "nope"}).status_code, 400)
        # delete
        self.assertTrue(self.c.delete(f"/api/media/{mid}").get_json()["ok"])
        self.assertEqual(self.c.get(f"/api/media/{mid}/thumb").status_code, 404)

    def test_07_media_gif_playback(self):
        gif = make_gif()
        r = self.c.post("/api/media", data={"file": (io.BytesIO(gif), "anim.gif")},
                        content_type="multipart/form-data")
        entry = r.get_json()["media"]
        self.assertEqual(entry["type"], "gif")
        self.assertEqual(entry["frames"], 4)
        mid = entry["id"]
        r = self.c.post("/api/devices/sim/play", json={"media_id": mid, "fit": "contain", "loop": True})
        self.assertTrue(r.get_json()["playback"]["active"])
        self.assertTrue(wait_until(lambda: (self._dev().get("playback") or {}).get("frames", 0) >= 2, 5))
        self.c.post("/api/devices/sim/playback", json={"action": "stop"})
        self.assertTrue(wait_until(lambda: not self._dev().get("playback", {}).get("active"), 3))
        self.c.delete(f"/api/media/{mid}")

    def test_08_media_video_playback(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg not installed")
        path = os.path.join(self.tmp, "test.mp4")
        make_video(path, seconds=1.0, fps=10)
        with open(path, "rb") as f:
            data = f.read()
        r = self.c.post("/api/media", data={"file": (io.BytesIO(data), "test.mp4")},
                        content_type="multipart/form-data")
        entry = r.get_json()["media"]
        self.assertEqual(entry["type"], "video")
        self.assertAlmostEqual(entry["duration"], 1.0, delta=0.2)
        mid = entry["id"]
        r = self.c.post("/api/devices/sim/play", json={"media_id": mid, "fit": "stretch",
                                                       "loop": True, "fps": 10})
        self.assertTrue(r.get_json()["playback"]["active"])
        self.assertTrue(wait_until(lambda: (self._dev().get("playback") or {}).get("frames", 0) >= 3, 6))
        # pause / resume / stop
        ps = self.c.post("/api/devices/sim/playback", json={"action": "pause"}).get_json()["playback"]
        self.assertTrue(ps["paused"])
        time.sleep(0.25)
        ps = self.c.post("/api/devices/sim/playback", json={"action": "resume"}).get_json()["playback"]
        self.assertFalse(ps["paused"])
        ps = self.c.post("/api/devices/sim/playback", json={"action": "stop"}).get_json()["playback"]
        self.assertFalse(ps["active"])
        self.c.delete(f"/api/media/{mid}")

    def test_09_slideshow(self):
        ids = []
        for color, name in [((255, 0, 0), "a.png"), ((0, 255, 0), "b.png")]:
            png = make_png(color=color)
            r = self.c.post("/api/media", data={"file": (io.BytesIO(png), name)},
                            content_type="multipart/form-data")
            ids.append(r.get_json()["media"]["id"])
        r = self.c.post("/api/devices/sim/play", json={"kind": "slideshow", "media_ids": ids,
                                                       "interval": 0.5, "fit": "contain", "loop": True})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["playback"]["kind"], "slideshow")
        time.sleep(0.8)
        self.assertTrue(self._dev()["playback"]["active"])
        self.c.post("/api/devices/sim/playback", json={"action": "stop"})
        for mid in ids:
            self.c.delete(f"/api/media/{mid}")

    def test_10_pages_crud_and_settings(self):
        r = self.c.post("/api/pages", json={"name": "测试页", "layout": "clock", "duration": 3})
        page = r.get_json()["page"]
        pid = page["id"]
        pages = self.c.get("/api/pages").get_json()["pages"]
        self.assertTrue(any(p["id"] == pid for p in pages))
        r = self.c.put(f"/api/pages/{pid}", json={"name": "改名", "duration": 7, "enabled": False})
        self.assertEqual(r.get_json()["page"]["name"], "改名")
        self.assertFalse(r.get_json()["page"]["enabled"])
        ids = [p["id"] for p in self.c.get("/api/pages").get_json()["pages"]]
        ids = [pid] + [i for i in ids if i != pid]
        r = self.c.post("/api/pages/reorder", json={"ids": ids})
        self.assertEqual(r.get_json()["pages"][0]["id"], pid)
        self.assertTrue(self.c.delete(f"/api/pages/{pid}").get_json()["ok"])
        # settings
        r = self.c.post("/api/settings", json={"refresh_interval": 2.0, "rotation_enabled": False,
                                               "brightness": 90, "rotation_interval": 4.0})
        s = r.get_json()["settings"]
        self.assertEqual(s["refresh_interval"], 2.0)
        self.assertFalse(s["rotation_enabled"])
        self.assertEqual(s["brightness"], 90)
        # restore
        self.c.post("/api/settings", json={"refresh_interval": 1.0, "rotation_enabled": True,
                                           "brightness": 100, "rotation_interval": 5.0})

    def test_11_touch_click_changes_page(self):
        self.c.post("/api/devices/sim/page", json={"page_id": "overview"})
        time.sleep(0.1)
        self.c.post("/api/sim/touch", json={"gesture": "click"})
        ok = wait_until(lambda: self.c.get("/api/state").get_json()["devices"][0]["settings"]["active_page"] == "process-cpu", 5)
        self.assertTrue(ok, "click should move to next page")
        self.assertEqual(self._dev()["touch"]["last_event"], "click")

    def test_12_touch_long_flips(self):
        before = self._dev()["settings"]["flip"]
        self.c.post("/api/sim/touch", json={"gesture": "long"})
        ok = wait_until(lambda: self._dev()["settings"]["flip"] != before, 5)
        self.assertTrue(ok, "long press should flip the screen")
        self.assertEqual(self._dev()["touch"]["last_event"], "long")
        # restore
        self.c.post("/api/devices/sim/settings", json={"flip": 0})
        self.c.post("/api/devices/sim/page", json={"page_id": "overview"})

    def test_13_flash_info_and_offline_slot_sim(self):
        # sim flash directory is empty by default; partitions must be present
        info = self.c.get("/api/devices/sim/flash").get_json()["flash"]
        self.assertGreaterEqual(len(info["partitions"]), 6)
        png = make_png()
        r = self.c.post("/api/media", data={"file": (io.BytesIO(png), "slot.png")},
                        content_type="multipart/form-data")
        mid = r.get_json()["media"]["id"]
        r = self.c.post("/api/devices/sim/flash/slot", json={"slot": "offline_still", "media_id": mid})
        self.assertEqual(r.status_code, 200)
        ok = wait_until(lambda: (self._dev().get("flash_job") or {}).get("active") is False, 15)
        self.assertTrue(ok)
        job = self._dev()["flash_job"]
        self.assertIsNone(job["error"])
        self.assertEqual(job["progress"], 100)
        # the simulated NOR now holds pages 3826..3925
        sv = self.svc.devices["sim"].device
        self.assertIn(3826, sv.flash_pages)
        self.assertIn(3925, sv.flash_pages)
        self.assertEqual(len(sv.flash_pages), 100)
        self.c.delete(f"/api/media/{mid}")

    def test_13b_flash_region_backup_restore_sim(self):
        # simulated NOR starts blank (0xFF); write a 2-page region and read it back
        data = bytes((i % 251) for i in range(512))
        import base64
        r = self.c.post("/api/devices/sim/flash/region", json={"page": 3826, "data_b64": base64.b64encode(data).decode()})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["pages"], 2)
        r = self.c.get("/api/devices/sim/flash/region?page=3826&pages=2")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data[:512], data)
        # invalid page range
        self.assertEqual(self.c.get("/api/devices/sim/flash/region?page=4095&pages=10").status_code, 400)

    def test_14_logs_and_events(self):
        r = self.c.get("/api/logs?lines=50")
        self.assertEqual(r.status_code, 200)
        self.assertIsInstance(r.get_json()["lines"], list)
        # SSE stream: read the first chunk only
        r = self.c.get("/api/events", buffered=False)
        self.assertEqual(r.status_code, 200)
        chunk = next(r.response)
        self.assertIn(b"data:", chunk)
        r.close()

    def test_15_token_auth(self):
        self.c.post("/api/settings", json={"web_token": "secret123"})
        try:
            self.assertEqual(self.c.get("/api/state").status_code, 401)
            self.assertEqual(self.c.get("/api/state", headers={"X-API-Token": "secret123"}).status_code, 200)
            self.assertEqual(self.c.get("/api/state?token=secret123").status_code, 200)
            self.assertEqual(self.c.get("/api/health").status_code, 200)
        finally:
            self.c.post("/api/settings", json={"web_token": ""}, headers={"X-API-Token": "secret123"})
        self.assertEqual(self.c.get("/api/state").status_code, 200)


    def test_16_templates_catalog_and_custom_crud(self):
        r = self.c.get("/api/templates").get_json()
        self.assertGreaterEqual(len(r["templates"]), 35)
        self.assertIn("监控", r["categories"])
        by_id = {t["id"]: t for t in r["templates"]}
        clock = by_id["tpl-clock"]
        self.assertTrue(clock["builtin"])
        self.assertEqual(clock["category"], "时钟")
        self.assertGreaterEqual(clock["widget_count"], 3)
        # detail + preview
        d = self.c.get("/api/templates/tpl-clock").get_json()["template"]
        self.assertEqual(d["name"], "大时钟")
        pv = self.c.get("/api/templates/tpl-clock/preview.png?scale=2")
        self.assertEqual(pv.status_code, 200)
        self.assertEqual(pv.mimetype, "image/png")
        self.assertEqual(Image.open(io.BytesIO(pv.data)).size, (320, 160))
        self.assertEqual(self.c.get("/api/templates/tpl-nope").status_code, 404)
        # built-ins are read-only
        self.assertEqual(self.c.delete("/api/templates/tpl-clock").status_code, 400)
        self.assertEqual(self.c.put("/api/templates/tpl-clock", json={"name": "x"}).status_code, 400)
        self.assertEqual(self.c.post("/api/templates", json={"id": "tpl-clock", "name": "x",
                                                             "layout_id": "overview"}).status_code, 400)
        # save a custom template from the overview layout
        r = self.c.post("/api/templates", json={"name": "测试自定义模板", "category": "自定义",
                                                "description": "单测模板", "layout_id": "overview"})
        self.assertEqual(r.status_code, 200)
        tpl = r.get_json()["template"]
        tid = tpl["id"]
        self.assertFalse(tpl["builtin"])
        self.assertEqual(tpl["widget_count"], 8)
        list2 = self.c.get("/api/templates").get_json()["templates"]
        self.assertTrue(any(t["id"] == tid and not t["builtin"] for t in list2))
        # create a layout from it and check usage + provenance
        lay = dict(tpl)
        lay["id"] = "t-from-tpl"
        lay["name"] = "来自模板的布局"
        lay["template_id"] = tid
        lay["template_name"] = tpl["name"]
        for k in ("builtin", "category", "description", "widget_count", "usage"):
            lay.pop(k, None)
        r = self.c.put("/api/layouts/t-from-tpl", json=lay)
        self.assertEqual(r.status_code, 200)
        saved = r.get_json()["layout"]
        self.assertEqual(saved["template_id"], tid)
        listed = {t["id"]: t for t in self.c.get("/api/templates").get_json()["templates"]}
        self.assertEqual(listed[tid]["usage"], 1)
        lrows = self.c.get("/api/layouts").get_json()["layouts"]
        self.assertEqual([l for l in lrows if l["id"] == "t-from-tpl"][0]["template_id"], tid)
        # update custom template
        r = self.c.put(f"/api/templates/{tid}", json={"name": "改名模板", "description": "改过"})
        self.assertEqual(r.get_json()["template"]["name"], "改名模板")
        # delete custom template; layout survives
        self.assertTrue(self.c.delete(f"/api/templates/{tid}").get_json()["ok"])
        self.assertEqual(self.c.get(f"/api/templates/{tid}").status_code, 404)
        self.assertEqual(self.c.get("/api/layouts/t-from-tpl").status_code, 200)
        # cleanup layout (soft delete -> trash)
        self.assertTrue(self.c.delete("/api/layouts/t-from-tpl").get_json()["ok"])
        self.c.post("/api/trash/empty")
        # validation
        self.assertEqual(self.c.post("/api/templates", json={"name": ""}).status_code, 400)
        self.assertEqual(self.c.post("/api/templates", json={"name": "无布局"}).status_code, 400)

    def test_17_layout_trash_restore_and_purge(self):
        self.c.post("/api/trash/empty")
        base = {"id": "t-trash", "name": "回收站测试", "width": 160, "height": 80,
                "background": "#000000", "widgets": [
                    {"id": "a", "type": "text", "x": 2, "y": 2, "w": 60, "h": 12, "text": "hi"}]}
        self.assertEqual(self.c.put("/api/layouts/t-trash", json=base).status_code, 200)
        r = self.c.delete("/api/layouts/t-trash").get_json()
        self.assertTrue(r["ok"])
        self.assertTrue(r["trashed"])
        self.assertEqual(self.c.get("/api/layouts/t-trash").status_code, 404)
        items = self.c.get("/api/trash").get_json()["items"]
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual(it["name"], "回收站测试")
        self.assertEqual(it["widget_count"], 1)
        self.assertEqual(it["layout"]["widgets"][0]["text"], "hi")
        # restore
        r = self.c.post(f"/api/trash/{it['trash_id']}/restore")
        self.assertEqual(r.status_code, 200)
        restored = r.get_json()["layout"]
        self.assertEqual(restored["id"], "t-trash")
        self.assertEqual(self.c.get("/api/layouts/t-trash").status_code, 200)
        self.assertEqual(self.c.get("/api/trash").get_json()["items"], [])
        # restore id conflict: recreate t-trash, delete it, recreate again, restore -> suffixed id
        self.c.delete("/api/layouts/t-trash")
        trash_id = self.c.get("/api/trash").get_json()["items"][0]["trash_id"]
        self.c.put("/api/layouts/t-trash", json=base)
        r = self.c.post(f"/api/trash/{trash_id}/restore")
        restored2 = r.get_json()["layout"]
        self.assertNotEqual(restored2["id"], "t-trash")
        self.assertTrue(restored2["name"].endswith("（恢复）"))
        # purge a trash item
        self.c.delete("/api/layouts/t-trash")
        items = self.c.get("/api/trash").get_json()["items"]
        self.assertEqual(len(items), 1)
        self.assertTrue(self.c.delete(f"/api/trash/{items[0]['trash_id']}").get_json()["ok"])
        self.assertEqual(self.c.get("/api/trash").get_json()["items"], [])
        # permanent delete skips trash
        self.c.put("/api/layouts/t-trash", json=base)
        r = self.c.delete("/api/layouts/t-trash?permanent=1").get_json()
        self.assertTrue(r["ok"])
        self.assertFalse(r["trashed"])
        self.assertEqual(self.c.get("/api/trash").get_json()["items"], [])
        # cleanup conflict-restored layout
        self.c.delete("/api/layouts/" + restored2["id"])
        self.c.post("/api/trash/empty")


if __name__ == "__main__":
    unittest.main()
