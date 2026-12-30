"""MSU2 / MSU2_MINI (MSN v1) serial protocol.

Wire facts (probed on real hardware + cross-checked with the vendor Python app
and the Open-MSU2_MINI protocol notes):

* Every host <-> device packet is exactly 6 bytes.
* While offline the device broadcasts ``00 'M' 'S' 'N' vv`` every ~100 ms.
  Host answers ``00 'M' 'S' 'N' 'C' 'N'`` and the device echoes it.
* After ~5 s without traffic the device drops back to offline mode.
* Pixels are RGB565, big-endian.  A frame is transmitted in 128-pixel blocks
  (256 bytes = 64 big-endian 32-bit words, each holding two pixels):

     02 04 bg_hi bg_lo bg_lo2 bg_lo2   fill the 64-word block buffer with a pair
     04 ii d0 d1 d2 d3                 overwrite word ii (0..63)
     02 03 08 01 00 00                 commit a full 128-pixel block

  ``02 03 08 00 nn 00`` commits ``nn`` bytes of a partial last block.
* ``02 03 0A rr 00 00`` sets display orientation (0 = normal, 1 = rotated 180).
* ``02 03 0B ch cl 00`` fills the current window with a RGB565 colour.
* ``02 03 00 ph pl 00`` shows a picture stored in flash at page ``p``.
* Flash: 1 MB P25D80, 256-byte pages; ``03 00`` reads a byte, ``03 02`` erases
  pages, ``03 03`` writes the block buffer to a page.
* SFR registers: ``00 30 type addr...``; ADC (touch button = ch 9): ``08 ch ...``.
"""

from __future__ import annotations

from typing import Iterable, Optional

import numpy as np

PROTOCOL_NAME = "MSN v1"
WIDTH = 160
HEIGHT = 80
BLOCK_PIXELS = 128  # one transmission block = 128 pixels = 256 bytes
BLOCK_WORDS = 64

VID_WCH = 0x1A86
PID_MSU2_MINI = 0xFE0C
PID_MSU2_PRO = 0xFE0D
MSU2_PIDS = (PID_MSU2_MINI, PID_MSU2_PRO)
BAUDRATE = 115200
PACKET_SIZE = 6
BANNER_PREFIX = b"\x00MSN"
HANDSHAKE = b"\x00MSNCN"

# instruction codes after 02 03
INSTR_PHOTO = 0x00      # show colour picture from flash page
INSTR_MONO = 0x01       # show 1-bit picture from flash
INSTR_ASCII = 0x02      # 32x64 ASCII glyph from flash font
INSTR_GB2312 = 0x03     # 16x16 GB2312 glyph
INSTR_LOAD_ADDR = 0x07  # open window / reset block cursor
INSTR_COMMIT = 0x08     # commit block buffer (full or partial)
INSTR_FLUSH = 0x09
INSTR_DIRECTION = 0x0A  # 0 / 1 (180 deg)
INSTR_FILL = 0x0B       # fill window with colour
INSTR_BACKLIGHT = 0x12  # MSU2 PRO only (0..1000)

# Flash layout of the stock firmware (P25D80: 4096 pages x 256 B)
FLASH_PAGE_SIZE = 256
FLASH_PAGES = 4096
FLASH_SIZE = FLASH_PAGE_SIZE * FLASH_PAGES
FLASH_PARTITIONS = [
    {"name": "anim", "start_page": 0, "pages": 3600, "desc": "离线 36 帧动图 (每帧 100 页)"},
    {"name": "font_ascii", "start_page": 3651, "pages": 128, "desc": "32×64 ASCII 时钟字库"},
    {"name": "boot_logo", "start_page": 3820, "pages": 6, "desc": "开机 LOGO (160×68 单色)"},
    {"name": "offline_still", "start_page": 3826, "pages": 100, "desc": "离线静态图 Slot2"},
    {"name": "album", "start_page": 3926, "pages": 100, "desc": "相册图片"},
    {"name": "digits", "start_page": 4026, "pages": 12, "desc": "24×33 数码管字模"},
    {"name": "directory", "start_page": 0x0FFE00 // FLASH_PAGE_SIZE, "pages": 1,
     "desc": "离线目录 (地址 0x0FFE00, 32 B/条)"},
]
FLASH_DIR_ADDR = 0x0FFE00


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def _be16(v: int) -> bytes:
    v = int(v) & 0xFFFF
    return bytes(((v >> 8) & 0xFF, v & 0xFF))


def _be32(v: int) -> bytes:
    v = int(v) & 0xFFFFFFFF
    return bytes(((v >> 24) & 0xFF, (v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF))


def be16(data: bytes) -> int:
    return (data[0] << 8) | data[1]


def be32(data: bytes) -> int:
    return (data[0] << 24) | (data[1] << 16) | (data[2] << 8) | data[3]


# ---------------------------------------------------------------------------
# command builders — every builder returns exactly 6 bytes
# ---------------------------------------------------------------------------

def cmd_set_xy(x: int, y: int) -> bytes:
    return bytes((2, 0)) + _be16(x) + _be16(y)


def cmd_set_size(w: int, h: int) -> bytes:
    return bytes((2, 1)) + _be16(w) + _be16(h)


def cmd_set_color(fg: int, bg: int) -> bytes:
    return bytes((2, 2)) + _be16(fg) + _be16(bg)


def cmd_load_addr(x: int, y: int, w: int, h: int) -> bytes:
    """Open a window and prepare the device for streaming pixel blocks."""
    return (cmd_set_xy(x, y) + cmd_set_size(w, h)
            + bytes((2, 3, INSTR_LOAD_ADDR, 0, 0, 0)))


def cmd_direction(direction: int) -> bytes:
    return bytes((2, 3, INSTR_DIRECTION, int(direction) & 0x01, 0, 0))


def cmd_fill(x: int, y: int, w: int, h: int, color: int) -> bytes:
    return (cmd_set_xy(x, y) + cmd_set_size(w, h)
            + bytes((2, 3, INSTR_FILL)) + _be16(color) + b"\x00")


def cmd_photo(page: int) -> bytes:
    return bytes((2, 3, INSTR_PHOTO)) + _be16(page) + b"\x00"


def cmd_backlight(value: int) -> bytes:
    """Hardware backlight (0..1000); ignored by MSU2_MINI firmware."""
    return bytes((2, 3, INSTR_BACKLIGHT)) + _be16(max(0, min(1000, int(value)))) + b"\x00"


def cmd_flush() -> bytes:
    return bytes((2, 3, INSTR_FLUSH, 0, 0, 0))


def cmd_sfr_read_u8(addr: int) -> bytes:
    return bytes((0, 48, 0)) + _be16(addr) + b"\x00"


def cmd_sfr_read_u16(addr: int) -> bytes:
    return bytes((0, 48, 32, int(addr) & 0xFF, 0, 0))


def cmd_sfr_write_u16(addr: int, value: int) -> bytes:
    return bytes((0, 48, 32, int(addr) & 0xFF)) + _be16(value)


def cmd_sfr_write_u8(addr: int, value: int) -> bytes:
    return bytes((0, 48, 128)) + _be16(addr) + bytes((int(value) & 0xFF,))


def cmd_adc_read(channel: int) -> bytes:
    return bytes((8, int(channel) & 0xFF, 0, 0, 0, 0))


def cmd_flash_read(addr: int) -> bytes:
    return bytes((3, 0, (addr >> 16) & 0xFF, (addr >> 8) & 0xFF, addr & 0xFF, 0))


def cmd_flash_erase(page: int, count: int) -> bytes:
    return bytes((3, 2, (page >> 8) & 0xFF, page & 0xFF, (count >> 8) & 0xFF, count & 0xFF))


def cmd_flash_write_page(page: int, count: int = 1) -> bytes:
    """Write the current 256-byte block buffer into flash page(s)."""
    return bytes((3, 3, (page >> 16) & 0xFF, (page >> 8) & 0xFF, page & 0xFF, count & 0xFF))


def pack_block(data256: bytes) -> bytes:
    """Encode 256 bytes into 64 ``04`` block-buffer packets (384 bytes)."""
    if len(data256) != FLASH_PAGE_SIZE:
        raise ValueError("block must be exactly 256 bytes")
    out = bytearray()
    for i in range(BLOCK_WORDS):
        off = i * 4
        out += bytes((4, i)) + data256[off:off + 4]
    return bytes(out)


# ---------------------------------------------------------------------------
# RGB565 helpers
# ---------------------------------------------------------------------------

def rgb888_to_rgb565(arr: np.ndarray) -> np.ndarray:
    """Convert an (H, W, 3) uint8-ish array to (H, W) uint16 RGB565."""
    a = np.asarray(arr).astype(np.uint32)
    return ((((a[:, :, 0] & 0xF8) << 8)
             | ((a[:, :, 1] & 0xFC) << 3)
             | ((a[:, :, 2] & 0xF8) >> 3)) & 0xFFFF).astype(np.uint16)


def rgb565_to_rgb888(arr: np.ndarray) -> np.ndarray:
    a = np.asarray(arr).astype(np.uint32)
    r = ((a >> 11) & 0x1F) << 3
    g = ((a >> 5) & 0x3F) << 2
    b = (a & 0x1F) << 3
    return np.stack([r, g, b], axis=-1).astype(np.uint8)


def html_to_rgb565(color: str) -> int:
    c = color.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    try:
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except Exception:
        r = g = b = 0
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | ((b & 0xF8) >> 3)


def rgb565_to_html(v: int) -> str:
    r = ((v >> 11) & 0x1F) << 3
    g = ((v >> 5) & 0x3F) << 2
    b = (v & 0x1F) << 3
    return f"#{r:02x}{g:02x}{b:02x}"


# ---------------------------------------------------------------------------
# frame encoding (matches the proven vendor algorithm)
# ---------------------------------------------------------------------------

def encode_frame(rgb565_flat: Iterable[int]) -> bytes:
    """Encode flat RGB565 pixels into the compressed block stream."""
    arr = np.asarray(list(rgb565_flat) if not isinstance(rgb565_flat, np.ndarray)
                     else rgb565_flat, dtype=np.uint32).reshape(-1)
    n = int(arr.size)
    out = bytearray()
    full = n // BLOCK_PIXELS
    for p in range(full):
        chunk = arr[p * BLOCK_PIXELS:(p + 1) * BLOCK_PIXELS]
        words = (chunk[0::2] << 16) | chunk[1::2]
        vals, counts = np.unique(words, return_counts=True)
        bg = int(vals[int(counts.argmax())])
        out += bytes((2, 4)) + _be32(bg)
        for i in range(BLOCK_WORDS):
            w = int(words[i])
            if w != bg:
                out += bytes((4, i)) + _be32(w)
        out += bytes((2, 3, INSTR_COMMIT, 1, 0, 0))
    rem = n - full * BLOCK_PIXELS
    if rem:
        chunk = arr[full * BLOCK_PIXELS:]
        padded = np.concatenate([chunk, np.full(BLOCK_PIXELS - rem, 0xFFFF, dtype=np.uint32)])
        words = (padded[0::2] << 16) | padded[1::2]
        for i in range(BLOCK_WORDS):
            out += bytes((4, i)) + _be32(int(words[i]))
        out += bytes((2, 3, INSTR_COMMIT, 0, (rem * 2) & 0xFF, 0))
    return bytes(out)


def encode_frame_dense(rgb565_flat: Iterable[int]) -> bytes:
    """Uncompressed variant: every word is written explicitly (for tests/fallback)."""
    arr = np.asarray(list(rgb565_flat) if not isinstance(rgb565_flat, np.ndarray)
                     else rgb565_flat, dtype=np.uint32).reshape(-1)
    n = int(arr.size)
    out = bytearray()
    full = n // BLOCK_PIXELS
    for p in range(full):
        chunk = arr[p * BLOCK_PIXELS:(p + 1) * BLOCK_PIXELS]
        words = (chunk[0::2] << 16) | chunk[1::2]
        for i in range(BLOCK_WORDS):
            out += bytes((4, i)) + _be32(int(words[i]))
        out += bytes((2, 3, INSTR_COMMIT, 1, 0, 0))
    rem = n - full * BLOCK_PIXELS
    if rem:
        chunk = arr[full * BLOCK_PIXELS:]
        padded = np.concatenate([chunk, np.full(BLOCK_PIXELS - rem, 0xFFFF, dtype=np.uint32)])
        words = (padded[0::2] << 16) | padded[1::2]
        for i in range(BLOCK_WORDS):
            out += bytes((4, i)) + _be32(int(words[i]))
        out += bytes((2, 3, INSTR_COMMIT, 0, (rem * 2) & 0xFF, 0))
    return bytes(out)


# ---------------------------------------------------------------------------
# simulator: decode the host command stream back into a framebuffer
# ---------------------------------------------------------------------------

class FrameDecoder:
    """Decode a stream of 6-byte host packets into a RGB565 framebuffer.

    Used for the simulated device, unit tests and regression checks.  Only the
    pixel-stream subset of the protocol is implemented (enough to reconstruct
    every frame the renderer sends).
    """

    def __init__(self, width: int = WIDTH, height: int = HEIGHT):
        self.width = width
        self.height = height
        self.framebuffer = np.zeros((height, width), dtype=np.uint16)
        self.win_x = 0
        self.win_y = 0
        self.win_w = width
        self.win_h = height
        self.cursor = 0  # linear pixel offset inside the current window
        self.page_words = [0] * BLOCK_WORDS
        self.fg = 0xFFFF
        self.bg = 0x0000
        self.direction = 0
        self.last_photo: Optional[int] = None
        self.packets = 0
        self.ignored = 0
        self._buf = bytearray()

    # -- stream feeding ----------------------------------------------------
    def feed(self, data: bytes) -> None:
        self._buf += data
        while len(self._buf) >= PACKET_SIZE:
            pkt = bytes(self._buf[:PACKET_SIZE])
            del self._buf[:PACKET_SIZE]
            self._handle(pkt)
            self.packets += 1

    def _put_pixel(self, idx: int, color: int) -> None:
        if idx >= self.win_w * self.win_h:
            return
        row = idx // self.win_w
        col = idx % self.win_w
        x = self.win_x + col
        y = self.win_y + row
        if 0 <= x < self.width and 0 <= y < self.height:
            self.framebuffer[y, x] = color & 0xFFFF

    def _commit(self, n_pixels: int) -> None:
        written = 0
        for w in self.page_words:
            if written >= n_pixels:
                break
            self._put_pixel(self.cursor + written, (w >> 16) & 0xFFFF)
            written += 1
            if written >= n_pixels:
                break
            self._put_pixel(self.cursor + written, w & 0xFFFF)
            written += 1
        self.cursor += written

    def _handle(self, pkt: bytes) -> None:
        cmd = pkt[0]
        if cmd == 0x02:
            sub = pkt[1]
            if sub == 0:  # set xy
                self.win_x = be16(pkt[2:4])
                self.win_y = be16(pkt[4:6])
                self.cursor = 0
            elif sub == 1:  # set size
                self.win_w = max(1, be16(pkt[2:4]))
                self.win_h = max(1, be16(pkt[4:6]))
            elif sub == 2:  # fg/bg colour
                self.fg = be16(pkt[2:4])
                self.bg = be16(pkt[4:6])
            elif sub == 3:
                instr = pkt[2]
                if instr == INSTR_LOAD_ADDR:
                    self.cursor = 0
                elif instr == INSTR_COMMIT:
                    if pkt[3] == 1:
                        self._commit(BLOCK_PIXELS)
                    else:
                        self._commit(pkt[4] // 2)
                elif instr == INSTR_DIRECTION:
                    self.direction = pkt[3]
                elif instr == INSTR_FILL:
                    color = be16(pkt[3:5])
                    for i in range(self.win_w * self.win_h):
                        self._put_pixel(self.cursor + i, color)
                    self.cursor += self.win_w * self.win_h
                elif instr == INSTR_PHOTO:
                    self.last_photo = be16(pkt[3:5])
                else:
                    self.ignored += 1
            elif sub == 4:
                word = be32(pkt[2:6])
                self.page_words = [word] * BLOCK_WORDS
            else:
                self.ignored += 1
        elif cmd == 0x04:
            idx = pkt[1]
            if idx < BLOCK_WORDS:
                self.page_words[idx] = be32(pkt[2:6])
        elif cmd in (0x00, 0x03, 0x08):
            pass  # SFR / flash / ADC: no pixel effect
        else:
            self.ignored += 1


# ---------------------------------------------------------------------------
# SFR descriptor table (TLV at SFR 0x0100, 256 bytes)
# ---------------------------------------------------------------------------

def parse_sfr_table(raw: Iterable[int]) -> list[dict]:
    """Parse the device's SFR description block (see vendor Read_M_SFR_Data)."""
    data = bytes(int(v) & 0xFF for v in raw)
    recs: list[dict] = []
    i = 0
    n = len(data)
    while i < n:
        if data[i] == 0:
            break
        fields = []
        for _ in range(3):
            j = data.find(0, i)
            if j < 0:
                j = n
            fields.append(data[i:j])
            i = j + 1
        if len(fields) < 3 or i > n:
            break
        name_b, unit_b, family_b = fields
        ft = family_b[0] if family_b else 0
        dtype = ft // 32
        count = ft % 32
        if dtype == 0:      # u8 SFR address (2 bytes), read `count` bytes
            ln = 2
        elif dtype == 1:    # u16 SFR address (1 byte)
            ln = 1
        elif dtype == 2:    # u32 SFR address (2 bytes), read `count` bytes
            ln = 2
        elif dtype == 3:    # fixed text
            ln = count
        else:               # array / unknown
            ln = count
        payload = data[i:i + ln]
        i += ln
        address = int.from_bytes(payload, "big") if dtype in (0, 1, 2) and payload else None
        recs.append({
            "name": name_b.decode("gbk", "replace"),
            "unit": unit_b.decode("gbk", "replace"),
            "dtype": dtype,
            "type_name": {0: "u8", 1: "u16", 2: "u32", 3: "text", 4: "array"}.get(dtype, "?"),
            "count": max(count, 1) if dtype in (0, 2) else 1,
            "address": address,
            "data": payload.hex(),
        })
    return recs


def parse_banner(buf: bytes) -> Optional[str]:
    """Return the 2-digit MSN firmware version found in ``buf``, if any."""
    idx = buf.find(BANNER_PREFIX)
    while idx >= 0:
        if idx + 6 <= len(buf):
            v = buf[idx + 4: idx + 6]
            if len(v) == 2 and 48 <= v[0] <= 57 and 48 <= v[1] <= 57:
                return v.decode("ascii")
        idx = buf.find(BANNER_PREFIX, idx + 1)
    return None
