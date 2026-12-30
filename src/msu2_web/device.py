"""Transport layer: real MSU2 serial device + simulated device.

Every method that talks to hardware raises :class:`DeviceError` on failure and
closes the port; the service layer is responsible for reconnecting.
"""

from __future__ import annotations

import threading
import time
from typing import Optional

import numpy as np

try:  # pyserial is optional at import time so tests can run without hardware
    import serial
    from serial.tools import list_ports
except Exception:  # pragma: no cover
    serial = None
    list_ports = None

from msu2_web import protocol as p


class DeviceError(Exception):
    """Raised when serial communication fails."""


# ---------------------------------------------------------------------------
# port discovery
# ---------------------------------------------------------------------------

def list_serial_ports() -> list[dict]:
    if list_ports is None:
        return []
    out = []
    for p_ in list_ports.comports():
        vid = getattr(p_, "vid", None)
        pid = getattr(p_, "pid", None)
        out.append({
            "device": p_.device,
            "description": getattr(p_, "description", "") or "",
            "manufacturer": getattr(p_, "manufacturer", "") or "",
            "product": getattr(p_, "product", "") or "",
            "vid": vid,
            "pid": pid,
            "serial_number": getattr(p_, "serial_number", "") or "",
            "is_msu2": bool(vid == p.VID_WCH and (pid in p.MSU2_PIDS)),
        })
    return out


def candidate_ports(extra: Optional[list[str]] = None) -> list[str]:
    """Return ports ordered by likelihood of being an MSU2 screen."""
    ports = list_serial_ports()
    scored = []
    for item in ports:
        dev = item["device"]
        score = 0
        if item["vid"] == p.VID_WCH and item["pid"] in p.MSU2_PIDS:
            score = 100
        elif item["vid"] == p.VID_WCH:
            score = 70
        elif dev.startswith("/dev/ttyACM"):
            score = 40
        elif dev.startswith("/dev/ttyUSB"):
            score = 20
        scored.append((score, dev))
    for e in extra or []:
        if e and e not in [d for _, d in scored]:
            scored.append((90, e))
    scored.sort(key=lambda x: -x[0])
    return [dev for score, dev in scored if score > 0]


def flash_id_name(value: Optional[int]) -> str:
    if value is None:
        return "unknown"
    return {0x8513: "P25D80 (1 MB)", 0x8560: "P25D80", 0xEF40: "W25Q80"}.get(value & 0xFFFF,
                                                                         f"0x{value:04X}")


# ---------------------------------------------------------------------------
# real device
# ---------------------------------------------------------------------------

class MSU2Device:
    kind = "serial"

    def __init__(self, port: str, baudrate: int = p.BAUDRATE):
        self.port = port
        self.baudrate = baudrate
        self.ser = None
        self.lock = threading.RLock()
        self.connected = False
        self.error: Optional[str] = None
        self.msn_version = ""
        self.info: dict = {}
        self.sfr: list[dict] = []
        self.adc_idle: Optional[int] = None
        self.adc_threshold: Optional[int] = None
        self.tx_bytes = 0
        self.rx_bytes = 0
        self.last_tx = 0.0
        self.last_rx = 0.0

    # -- low level ---------------------------------------------------------
    def _write(self, data: bytes) -> None:
        try:
            self.ser.write(data)
            self.ser.flush()
        except Exception as exc:  # serial.SerialException / OSError
            raise DeviceError(f"write failed: {exc}") from exc
        self.tx_bytes += len(data)
        self.last_tx = time.monotonic()

    def _read_n(self, n: int, timeout: float) -> bytes:
        buf = bytearray()
        deadline = time.monotonic() + timeout
        try:
            while len(buf) < n and time.monotonic() < deadline:
                chunk = self.ser.read(n - len(buf))
                if chunk:
                    buf += chunk
        except Exception as exc:
            raise DeviceError(f"read failed: {exc}") from exc
        if buf:
            self.rx_bytes += len(buf)
            self.last_rx = time.monotonic()
        return bytes(buf)

    def _transact(self, packet: bytes, timeout: float = 0.35) -> bytes:
        with self.lock:
            if not self.ser or not self.ser.is_open:
                raise DeviceError("port not open")
            try:
                self.ser.reset_input_buffer()
            except Exception:
                pass
            self._write(packet)
            return self._read_n(p.PACKET_SIZE, timeout)

    # -- connect -----------------------------------------------------------
    def open(self, timeout: float = 3.0, read_info: bool = True) -> None:
        if serial is None:
            raise DeviceError("pyserial is not installed")
        try:
            self.ser = serial.Serial(self.port, self.baudrate, timeout=0.2,
                                     write_timeout=2.0, inter_byte_timeout=0.05)
        except Exception as exc:
            raise DeviceError(f"cannot open {self.port}: {exc}") from exc
        try:
            # exclusive advisory lock so two processes (or two service instances)
            # never interleave commands on the same tty
            try:
                import fcntl
                fcntl.flock(self.ser.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except ImportError:
                pass
            except OSError as exc:
                raise DeviceError(f"port busy: {self.port} ({exc})") from exc
            # 1) wait for the MSN banner (broadcast every ~100 ms while offline).
            #    If the screen is still in its "connected" state (e.g. right after
            #    a service restart) it does not broadcast a banner, so we fall back
            #    to the CN handshake directly.
            deadline = time.monotonic() + min(timeout, 1.2)
            buf = b""
            version = None
            while time.monotonic() < deadline:
                buf += self.ser.read(max(1, self.ser.in_waiting))
                version = p.parse_banner(buf)
                if version:
                    break
            # 2) handshake: \x00MSNCN is echoed back
            try:
                self.ser.reset_input_buffer()
            except Exception:
                pass
            self._write(p.HANDSHAKE)
            echo = self._read_n(p.PACKET_SIZE, 0.9)
            if p.HANDSHAKE not in echo:
                if not version:
                    raise DeviceError(f"no MSN banner / handshake echo on {self.port}")
                raise DeviceError("handshake was not echoed")
            self.msn_version = version or "?"
            self.connected = True
            self.error = None
            self.tx_bytes = 0
            self.rx_bytes = 0
            self.info = {
                "port": self.port,
                "msn_version": self.msn_version,
                "lcd_width": p.WIDTH,
                "lcd_height": p.HEIGHT,
                "flash_id": None,
                "flash_name": "unknown",
                "uid": "",
                "status": None,
            }
            if read_info:
                self.refresh_info()
            self._calibrate_adc()
        except Exception:
            self.close()
            raise

    def refresh_info(self) -> dict:
        """Read the SFR table and the device identity registers."""
        raw = bytearray()
        for i in range(128):
            v = self.read_u8(0x0100 + i)
            if v is None:
                break
            raw.append(v)
        recs = p.parse_sfr_table(raw)
        self.sfr = recs
        info = self.info
        for rec in recs:
            name = rec["name"]
            addr = rec.get("address")
            if rec["dtype"] == 1 and addr is not None:
                val = self.read_u16(addr)
                rec["value"] = val
                if name == "Lcd_X" and val:
                    info["lcd_width"] = val
                elif name == "Lcd_Y" and val:
                    info["lcd_height"] = val
                elif name == "Flash_Info":
                    info["flash_id"] = val
                    info["flash_name"] = flash_id_name(val)
            elif rec["dtype"] in (0, 2) and addr is not None:
                count = rec.get("count") or 1
                vals = []
                for k in range(min(count, 64)):
                    v = self.read_u8(addr + k)
                    if v is None:
                        break
                    vals.append(v)
                rec["value"] = vals
                if name == "MSN_UID":
                    info["uid"] = bytes(vals).hex()
                elif name == "MSN_Status":
                    info["status"] = vals[0] if vals else None
        # fall back to the default geometry when the SFR table is unavailable
        info.setdefault("lcd_width", p.WIDTH)
        info.setdefault("lcd_height", p.HEIGHT)
        return info

    def _calibrate_adc(self) -> None:
        try:
            vals = [self.read_adc(9) for _ in range(3)]
            vals = [v for v in vals if v is not None]
            if vals:
                self.adc_idle = int(sum(vals) / len(vals))
                self.adc_threshold = self.adc_idle - 200
        except Exception:
            self.adc_idle = None
            self.adc_threshold = None

    # -- primitives --------------------------------------------------------
    def read_u8(self, addr: int) -> Optional[int]:
        resp = self._transact(p.cmd_sfr_read_u8(addr))
        if len(resp) >= 6 and resp[0] == 0 and resp[1] == 48:
            return resp[5]
        return None

    def read_u16(self, addr: int) -> Optional[int]:
        resp = self._transact(p.cmd_sfr_read_u16(addr))
        if len(resp) >= 6 and resp[0] == 0 and resp[1] == 48:
            return (resp[4] << 8) | resp[5]
        return None

    def read_adc(self, channel: int = 9) -> Optional[int]:
        resp = self._transact(p.cmd_adc_read(channel))
        if len(resp) >= 6 and resp[0] == 8 and resp[1] == channel:
            return (resp[4] << 8) | resp[5]
        return None

    def read_flash_byte(self, addr: int) -> Optional[int]:
        resp = self._transact(p.cmd_flash_read(addr), timeout=0.5)
        if len(resp) >= 6 and resp[0] == 3:
            return resp[5]
        return None

    def read_flash_bytes(self, addr: int, length: int) -> bytes:
        out = bytearray()
        for i in range(length):
            v = self.read_flash_byte(addr + i)
            if v is None:
                break
            out.append(v)
        return bytes(out)

    def erase_flash(self, page: int, count: int) -> None:
        self._transact(p.cmd_flash_erase(page, count), timeout=1.0)

    def write_flash_page(self, page: int, data256: bytes) -> None:
        if len(data256) != p.FLASH_PAGE_SIZE:
            raise ValueError("flash page must be 256 bytes")
        with self.lock:
            if not self.ser or not self.ser.is_open:
                raise DeviceError("port not open")
            try:
                self.ser.reset_input_buffer()
            except Exception:
                pass
            self._write(p.pack_block(data256))
            self._write(p.cmd_flash_write_page(page))
            self._read_n(p.PACKET_SIZE, 1.0)

    def set_direction(self, direction: int) -> None:
        resp = self._transact(p.cmd_direction(1 if int(direction) else 0))
        if len(resp) < 6:
            raise DeviceError("no ack for direction")

    def fill(self, color: int) -> None:
        """Fill the whole screen with one RGB565 colour."""
        with self.lock:
            if not self.ser or not self.ser.is_open:
                raise DeviceError("port not open")
            try:
                self.ser.reset_input_buffer()
            except Exception:
                pass
            self._write(p.cmd_fill(0, 0, p.WIDTH, p.HEIGHT, color))
            self._read_n(p.PACKET_SIZE, 0.5)

    def keepalive(self) -> None:
        """A cheap SFR read; also prevents the 5-second offline timeout."""
        v = self.read_u16(0)
        if v is None:
            raise DeviceError("keepalive failed")

    def send_frame(self, rgb565: np.ndarray, x: int = 0, y: int = 0,
                   w: int = p.WIDTH, h: int = p.HEIGHT) -> int:
        """Encode and send one full frame; returns the number of stream bytes."""
        stream = p.encode_frame(np.asarray(rgb565).reshape(-1))
        with self.lock:
            if not self.ser or not self.ser.is_open:
                raise DeviceError("port not open")
            try:
                self.ser.reset_input_buffer()
            except Exception:
                pass
            self._write(p.cmd_load_addr(x, y, w, h))
            ack = self._read_n(p.PACKET_SIZE, 0.8)
            if not ack:
                raise DeviceError("no ack for LCD_ADD")
            self._write(stream)
        return len(stream)

    def close(self) -> None:
        self.connected = False
        ser = self.ser
        self.ser = None
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# simulated device (no hardware: frame decoder + fake registers)
# ---------------------------------------------------------------------------

class SimulatedDevice:
    """In-process fake screen used for tests, previews and UI development."""

    kind = "sim"

    def __init__(self, port: str = "sim", width: int = p.WIDTH, height: int = p.HEIGHT):
        self.port = port
        self.width = width
        self.height = height
        self.connected = False
        self.error: Optional[str] = None
        self.msn_version = "01"
        self.info = {
            "port": port,
            "msn_version": "01 (sim)",
            "lcd_width": width,
            "lcd_height": height,
            "flash_id": 0x8513,
            "flash_name": "P25D80 (sim)",
            "uid": "53494d554c41544530303031",
            "status": 1,
        }
        self.sfr = [
            {"name": "Lcd_X", "unit": " ", "dtype": 1, "type_name": "u16", "count": 1,
             "address": 0, "data": "00", "value": width},
            {"name": "Lcd_Y", "unit": " ", "dtype": 1, "type_name": "u16", "count": 1,
             "address": 1, "data": "01", "value": height},
            {"name": "Flash_Info", "unit": " ", "dtype": 1, "type_name": "u16", "count": 1,
             "address": 2, "data": "02", "value": 0x8513},
            {"name": "MSN_UID", "unit": " ", "dtype": 0, "type_name": "u8", "count": 30,
             "address": 0, "data": "0000", "value": list(range(30))},
            {"name": "MSN_Status", "unit": " ", "dtype": 0, "type_name": "u8", "count": 1,
             "address": 31, "data": "001f", "value": [1]},
        ]
        self.adc_idle = 2000
        self.adc_threshold = 1800
        self.tx_bytes = 0
        self.rx_bytes = 0
        self.last_tx = 0.0
        self.last_rx = 0.0
        self.direction = 0
        self.flash_pages: dict[int, bytes] = {}  # lazily allocated NOR pages (default 0xFF)
        self.decoder = p.FrameDecoder(width, height)
        self.framebuffer = self.decoder.framebuffer
        self.last_direction = 0
        self.sim_adc = 2000
        self._touch_until = 0.0
        self._flash_dir = None
        self.lock = threading.RLock()

    def open(self, **kwargs) -> None:
        self.connected = True
        self.error = None

    def refresh_info(self) -> dict:
        return self.info

    def read_u8(self, addr: int) -> Optional[int]:
        return 0

    def read_u16(self, addr: int) -> Optional[int]:
        return {0: self.width, 1: self.height, 2: 0x8513}.get(addr, 0)

    def read_adc(self, channel: int = 9) -> Optional[int]:
        if channel == 9 and time.monotonic() < self._touch_until:
            return 400
        return self.sim_adc

    def press_touch(self, duration: float = 0.15) -> None:
        """Simulate a touch press (for API tests)."""
        self._touch_until = time.monotonic() + duration

    def set_direction(self, direction: int) -> None:
        self.direction = 1 if int(direction) else 0

    def fill(self, color: int) -> None:
        self.decoder.framebuffer[:] = color & 0xFFFF

    def keepalive(self) -> None:
        self.last_tx = time.monotonic()

    def send_frame(self, rgb565: np.ndarray, x: int = 0, y: int = 0,
                   w: int = p.WIDTH, h: int = p.HEIGHT) -> int:
        stream = p.encode_frame(np.asarray(rgb565).reshape(-1))
        self.decoder.feed(p.cmd_load_addr(x, y, w, h))
        self.decoder.feed(stream)
        self.framebuffer = self.decoder.framebuffer
        self.tx_bytes += len(stream) + 18
        self.last_tx = time.monotonic()
        return len(stream)

    # -- flash (in-memory) -------------------------------------------------
    def read_flash_byte(self, addr: int) -> Optional[int]:
        page, off = divmod(addr, p.FLASH_PAGE_SIZE)
        data = self.flash_pages.get(page)
        return data[off] if data else 0xFF

    def read_flash_bytes(self, addr: int, length: int) -> bytes:
        return bytes(self.read_flash_byte(addr + i) or 0 for i in range(length))

    def erase_flash(self, page: int, count: int) -> None:
        for pg in range(page, page + count):
            self.flash_pages.pop(pg, None)

    def write_flash_page(self, page: int, data256: bytes) -> None:
        if len(data256) != p.FLASH_PAGE_SIZE:
            raise ValueError("flash page must be 256 bytes")
        self.flash_pages[page] = bytes(data256)

    def close(self) -> None:
        self.connected = False
