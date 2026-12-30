"""Unit tests for the MSN v1 protocol module (no hardware needed)."""

import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from msu2_web import protocol as p


class PacketTests(unittest.TestCase):
    def test_all_builders_are_six_bytes(self):
        packets = [
            p.cmd_set_xy(10, 20), p.cmd_set_size(160, 80), p.cmd_set_color(1, 2),
            p.cmd_direction(0), p.cmd_direction(1),
            p.cmd_photo(3826), p.cmd_backlight(500), p.cmd_flush(),
            p.cmd_sfr_read_u8(0x0100), p.cmd_sfr_read_u16(2),
            p.cmd_sfr_write_u16(2, 123), p.cmd_sfr_write_u8(0x0100, 7),
            p.cmd_adc_read(9), p.cmd_flash_read(0x0FFE00),
            p.cmd_flash_erase(3826, 2), p.cmd_flash_write_page(3826),
        ]
        for pkt in packets:
            self.assertEqual(len(pkt), 6, pkt.hex())

    def test_composite_commands_are_multiples_of_six(self):
        self.assertEqual(len(p.cmd_load_addr(0, 0, 160, 80)), 18)
        self.assertEqual(len(p.cmd_fill(0, 0, 10, 10, 0xF800)), 18)

    def test_load_addr_layout(self):
        pkt = p.cmd_load_addr(0, 0, 160, 80)
        self.assertEqual(pkt, bytes.fromhex("020000000000" "020100a00050" "020307000000"))

    def test_direction_and_fill(self):
        self.assertEqual(p.cmd_direction(1), bytes.fromhex("02030a010000"))
        self.assertEqual(p.cmd_fill(0, 0, 160, 80, 0x001F),
                         bytes.fromhex("020000000000020100a0005002030b001f00"))

    def test_sfr_encodings(self):
        self.assertEqual(p.cmd_sfr_read_u8(0x0100), bytes.fromhex("003000010000"))
        self.assertEqual(p.cmd_sfr_read_u16(2), bytes.fromhex("003020020000"))
        self.assertEqual(p.cmd_sfr_write_u16(2, 0x1234), bytes.fromhex("003020021234"))
        self.assertEqual(p.cmd_sfr_write_u8(0x0100, 0x55), bytes.fromhex("003080010055"))

    def test_flash_encodings(self):
        self.assertEqual(p.cmd_flash_read(0x0FFE00), bytes.fromhex("03000ffe0000"))
        self.assertEqual(p.cmd_flash_erase(3826, 2), bytes.fromhex("03020ef20002"))
        self.assertEqual(p.cmd_flash_write_page(3826), bytes.fromhex("0303000ef201"))

    def test_pack_block(self):
        data = bytes(range(256))
        out = p.pack_block(data)
        self.assertEqual(len(out), 64 * 6)
        self.assertEqual(out[:6], bytes((4, 0)) + data[:4])
        self.assertEqual(out[-6:], bytes((4, 63)) + data[-4:])

    def test_banner_parse(self):
        self.assertEqual(p.parse_banner(b"\x00MSN01"), "01")
        self.assertEqual(p.parse_banner(b"junk\x00MSN12junk"), "12")
        self.assertIsNone(p.parse_banner(b"\x00MSNxx"))
        self.assertIsNone(p.parse_banner(b"nothing"))


class ColorTests(unittest.TestCase):
    def test_rgb565_roundtrip(self):
        rgb = np.array([[[255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 255, 255]]], dtype=np.uint8)
        v = p.rgb888_to_rgb565(rgb)
        self.assertEqual(int(v[0, 0]), 0xF800)
        self.assertEqual(int(v[0, 1]), 0x07E0)
        self.assertEqual(int(v[0, 2]), 0x001F)
        self.assertEqual(int(v[0, 3]), 0xFFFF)
        back = p.rgb565_to_rgb888(v)
        self.assertEqual(tuple(back[0, 0]), (248, 0, 0))

    def test_html_conversion(self):
        self.assertEqual(p.html_to_rgb565("#ff0000"), 0xF800)
        self.assertEqual(p.html_to_rgb565("#00ff00"), 0x07E0)
        self.assertEqual(p.html_to_rgb565("#0f0"), 0x07E0)
        self.assertEqual(p.rgb565_to_html(0xF800), "#f80000")


class FrameCodecTests(unittest.TestCase):
    def _roundtrip(self, frame, dense=False):
        flat = frame.reshape(-1).astype(np.uint16)
        stream = (p.encode_frame_dense if dense else p.encode_frame)(flat)
        dec = p.FrameDecoder(frame.shape[1], frame.shape[0])
        dec.feed(p.cmd_load_addr(0, 0, frame.shape[1], frame.shape[0]))
        dec.feed(stream)
        return dec, stream

    def test_roundtrip_random(self):
        rng = np.random.default_rng(42)
        frame = rng.integers(0, 65536, size=(p.HEIGHT, p.WIDTH), dtype=np.uint16)
        dec, stream = self._roundtrip(frame)
        self.assertTrue(np.array_equal(dec.framebuffer, frame))
        self.assertEqual(dec.ignored, 0)
        self.assertEqual(len(stream) % 6, 0)

    def test_roundtrip_sparse_is_small(self):
        frame = np.zeros((p.HEIGHT, p.WIDTH), dtype=np.uint16)
        frame[10:20, 10:60] = 0xFFFF          # a text-like bar
        frame[40, ::3] = 0x07E0
        dec, stream = self._roundtrip(frame)
        self.assertTrue(np.array_equal(dec.framebuffer, frame))
        self.assertLess(len(stream), 4000)     # 100 blocks of mostly background
        self.assertLess(len(stream), len(p.encode_frame_dense(frame.reshape(-1))))

    def test_roundtrip_dense(self):
        rng = np.random.default_rng(7)
        frame = rng.integers(0, 65536, size=(p.HEIGHT, p.WIDTH), dtype=np.uint16)
        dec, _ = self._roundtrip(frame, dense=True)
        self.assertTrue(np.array_equal(dec.framebuffer, frame))

    def test_partial_remainder(self):
        # 160x60 = 9600 pixels = 75 blocks exactly; 150x80 = 12000 = 93.75 blocks
        w, h = 150, 80
        rng = np.random.default_rng(3)
        frame = rng.integers(0, 65536, size=(h, w), dtype=np.uint16)
        flat = frame.reshape(-1)
        stream = p.encode_frame(flat)
        dec = p.FrameDecoder(w, h)
        dec.feed(p.cmd_load_addr(0, 0, w, h))
        dec.feed(stream)
        self.assertTrue(np.array_equal(dec.framebuffer, frame))

    def test_subwindow_fill_and_photo(self):
        dec = p.FrameDecoder()
        dec.feed(p.cmd_fill(10, 5, 20, 10, 0xF800))
        self.assertEqual(int(dec.framebuffer[5, 10]), 0xF800)
        self.assertEqual(int(dec.framebuffer[14, 29]), 0xF800)
        self.assertEqual(int(dec.framebuffer[0, 0]), 0)
        dec.feed(p.cmd_photo(3826))
        self.assertEqual(dec.last_photo, 3826)
        dec.feed(p.cmd_direction(1))
        self.assertEqual(dec.direction, 1)


class SfrParserTests(unittest.TestCase):
    def test_parse_probed_device_table(self):
        # Exact bytes read back from the device in 2026-12-31 probing.
        raw = bytes.fromhex(
            "4c63645f580020002100004c63645f59002000210001466c6173685f496e666f"
            "0020002100024d534e5f5549440020001e0000004d534e5f5374617475730020"
            "000100001f000000"
        ) + bytes(256 - 72)
        recs = p.parse_sfr_table(raw)
        self.assertEqual([r["name"] for r in recs],
                         ["Lcd_X", "Lcd_Y", "Flash_Info", "MSN_UID", "MSN_Status"])
        by = {r["name"]: r for r in recs}
        self.assertEqual(by["Lcd_X"]["dtype"], 1)
        self.assertEqual(by["Lcd_X"]["address"], 0)
        self.assertEqual(by["Lcd_Y"]["address"], 1)
        self.assertEqual(by["Flash_Info"]["address"], 2)
        self.assertEqual(by["MSN_UID"]["dtype"], 0)
        self.assertEqual(by["MSN_UID"]["address"], 0)
        self.assertEqual(by["MSN_UID"]["count"], 30)
        self.assertEqual(by["MSN_Status"]["address"], 0x1F)
        self.assertEqual(by["MSN_Status"]["count"], 1)


if __name__ == "__main__":
    unittest.main()
