"""Real-hardware smoke test for MSU2Device (read-mostly; restores direction).

Run with a screen attached:  python3 tests/test_real_device.py
Skips automatically when no MSU2 serial port is present.
"""

import os
import sys
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from msu2_web import device as dv
from msu2_web import defaults as D
from msu2_web import protocol as p
from msu2_web import renderer as R


def _find_device_port():
    env = os.environ.get("MSU2_TEST_PORT")
    if env and os.path.exists(env):
        return env
    for cand in dv.candidate_ports():
        if os.path.exists(cand):
            return cand
    return None


PORT = _find_device_port()


@unittest.skipUnless(PORT, "no MSU2 device attached")
class RealDeviceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dev = dv.MSU2Device(PORT)
        try:
            cls.dev.open(timeout=3.0, read_info=True)
        except Exception as exc:  # port busy (e.g. msu2-web service is running)
            raise unittest.SkipTest(f"cannot open {PORT}: {exc}")
        cls.orig_direction = None

    @classmethod
    def tearDownClass(cls):
        try:
            cls.dev.set_direction(0)
        except Exception:
            pass
        cls.dev.close()

    def test_01_identity(self):
        info = self.dev.info
        self.assertEqual(info["lcd_width"], 160)
        self.assertEqual(info["lcd_height"], 80)
        # "01" after a fresh offline banner, "?" when attached while still connected
        self.assertTrue(len(info["msn_version"]) in (1, 2))
        self.assertTrue(info["msn_version"] == "?" or info["msn_version"].isdigit())
        self.assertTrue(info["uid"])
        self.assertIsNotNone(info["flash_id"])
        self.assertIn("P25D80", info["flash_name"])
        names = [r["name"] for r in self.dev.sfr]
        self.assertIn("Lcd_X", names)
        self.assertIn("Flash_Info", names)

    def test_02_registers_and_adc(self):
        self.assertEqual(self.dev.read_u16(0), 160)
        self.assertEqual(self.dev.read_u16(1), 80)
        v = self.dev.read_u16(2)
        self.assertEqual(v, self.dev.info["flash_id"])
        adc = self.dev.read_adc(9)
        self.assertIsNotNone(adc)
        self.assertGreater(adc, 0)
        self.dev.keepalive()

    def test_03_flash_directory_readable(self):
        raw = self.dev.read_flash_bytes(p.FLASH_DIR_ADDR, 64)
        self.assertEqual(len(raw), 64)
        # first entry: animation, 36 frames, start page 0, 160x80 (observed values)
        self.assertNotEqual(raw[0], 0xFF)
        frames = (raw[6] << 8) | raw[7]
        start = (raw[8] << 16) | (raw[9] << 8) | raw[10]
        w = (raw[20] << 8) | raw[21]
        h = (raw[22] << 8) | raw[23]
        self.assertEqual((frames, start, w, h), (36, 0, 160, 80))

    def test_04_direction_roundtrip(self):
        self.dev.set_direction(1)
        time.sleep(0.05)
        self.dev.set_direction(0)
        time.sleep(0.05)
        # still responsive after direction change
        self.assertEqual(self.dev.read_u16(0), 160)

    def test_05_send_rendered_frame(self):
        metrics = {
            "ts": time.time(), "time": "12:34", "date": "2026-12-31", "weekday": "周四",
            "lunar": "冬月廿三", "hostname": "real-device-test", "ip": "127.0.0.1",
            "cpu": 12.0, "cpu_cores": [10.0, 12.0, 13.0, 14.0], "mem": 50.0,
            "mem_used": 8 * 1024 ** 3, "mem_total": 16 * 1024 ** 3, "swap": 5.0,
            "swap_used": 1 * 1024 ** 3, "swap_total": 16 * 1024 ** 3, "disk": 40.0,
            "disk_used": 400 * 1024 ** 3, "disk_total": 1000 * 1024 ** 3,
            "temp": 40.0, "net_down": 1000.0, "net_up": 500.0, "load1": 0.5,
            "uptime": 3600, "processes": 10, "top_cpu": [], "top_mem": [], "disks": [],
            "history": {},
        }
        img = R.render_layout(D.L_OVERVIEW, metrics)
        rgb565 = R.to_rgb565(img)
        n = self.dev.send_frame(rgb565)
        self.assertGreater(n, 500)
        self.assertLess(n, 40000)
        time.sleep(0.3)
        # device must still answer after a frame
        self.assertEqual(self.dev.read_u16(0), 160)

    def test_06_frame_decoder_matches_encoder(self):
        img = R.render_layout(D.L_OVERVIEW, {
            "ts": 1798649000.0, "time": "00:30", "date": "2026-12-31", "weekday": "周四",
            "lunar": "冬月廿三", "hostname": "x", "cpu": 5.0, "cpu_cores": [5, 5, 5, 5],
            "mem": 20.0, "mem_used": 1, "mem_total": 2, "swap": 0, "swap_used": 0,
            "swap_total": 1, "disk": 10.0, "disk_used": 1, "disk_total": 10, "temp": 30.0,
            "net_down": 0, "net_up": 0, "history": {},
        })
        rgb565 = R.to_rgb565(img)
        stream = p.encode_frame(rgb565.reshape(-1))
        dec = p.FrameDecoder()
        dec.feed(p.cmd_load_addr(0, 0, 160, 80))
        dec.feed(stream)
        self.assertTrue(np.array_equal(dec.framebuffer, rgb565))


if __name__ == "__main__":
    unittest.main(verbosity=2)
