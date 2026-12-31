"""Host metrics collection for the MSU2 web dashboard.

Runs a background thread sampling every second.  All values are plain JSON
friendly types so the snapshot can be sent to the browser as-is.
"""

from __future__ import annotations

import collections
import copy
import datetime as _dt
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from typing import Optional

import psutil

try:
    from lunardate import LunarDate  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    LunarDate = None


WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
ZODIAC = ["鼠", "牛", "虎", "兔", "龙", "蛇", "马", "羊", "猴", "鸡", "狗", "猪"]
LUNAR_DAY = ["", "初一", "初二", "初三", "初四", "初五", "初六", "初七", "初八", "初九", "初十",
             "十一", "十二", "十三", "十四", "十五", "十六", "十七", "十八", "十九", "二十",
             "廿一", "廿二", "廿三", "廿四", "廿五", "廿六", "廿七", "廿八", "廿九", "三十"]
LUNAR_MONTH = ["", "正月", "二月", "三月", "四月", "五月", "六月", "七月", "八月",
               "九月", "十月", "冬月", "腊月"]

# Simplified WMO weather codes (Open-Meteo)
WEATHER_CODES = {
    0: "晴", 1: "晴间多云", 2: "多云", 3: "阴", 45: "雾", 48: "雾凇",
    51: "小毛毛雨", 53: "毛毛雨", 55: "大毛毛雨", 61: "小雨", 63: "中雨", 65: "大雨",
    66: "冻雨", 67: "冻雨", 71: "小雪", 73: "中雪", 75: "大雪", 77: "米雪",
    80: "阵雨", 81: "强阵雨", 82: "暴雨", 85: "阵雪", 86: "强阵雪",
    95: "雷阵雨", 96: "雷阵雨伴冰雹", 99: "强雷暴",
}

HISTORY_LEN = 240


def human_bytes(n: float) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(n)}B"
            return f"{n:.1f}{unit}" if n < 100 else f"{n:.0f}{unit}"
        n /= 1024.0
    return f"{n:.1f}TB"


def human_rate(bps: float) -> str:
    return human_bytes(bps) + "/s"


def human_duration(seconds: float) -> str:
    seconds = int(max(0, seconds))
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if d:
        return f"{d}d{h}h"
    if h:
        return f"{h}h{m:02d}m"
    if m:
        return f"{m}m{s:02d}s"
    return f"{s}s"


class MetricsCollector:
    def __init__(self, history_len: int = HISTORY_LEN):
        self.lock = threading.RLock()
        self.history_len = history_len
        self.values: dict = {}
        self.history: dict[str, collections.deque] = collections.defaultdict(
            lambda: collections.deque(maxlen=history_len))
        self._prev_net = None
        self._prev_diskio = None
        self._prev_ts = None
        self._proc_cache: Optional[list] = None
        self.net_iface = "total"
        self.ping_host = ""
        self.weather_city = ""
        self._last_ping = 0.0
        self._last_weather = 0.0
        self._weather_data: Optional[dict] = None
        # meta: {city, resolved, label, lat, lon, ok, error, updated}
        self._weather_meta: dict = {}
        self._weather_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._prime()

    # ------------------------------------------------------------------
    def _prime(self) -> None:
        psutil.cpu_percent(interval=None)
        psutil.cpu_percent(percpu=True, interval=None)
        try:
            for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent", "memory_info"]):
                pass
        except Exception:
            pass
        self.sample()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="metrics", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            t0 = time.monotonic()
            try:
                self.sample()
            except Exception:
                pass
            dt = time.monotonic() - t0
            self._stop.wait(max(0.2, 1.0 - dt))

    # ------------------------------------------------------------------
    def _cpu_temp(self, temps: dict) -> tuple[Optional[float], list[dict]]:
        sensors: list[dict] = []
        for chip, entries in (temps or {}).items():
            for e in entries:
                cur = getattr(e, "current", None)
                if cur is None:
                    continue
                sensors.append({"chip": chip, "label": e.label, "value": round(float(cur), 1)})
        cpu_val: Optional[float] = None
        for chip in ("coretemp", "k10temp", "cpu_thermal", "zenpower", "acpitz", "cpu-thermal"):
            entries = (temps or {}).get(chip)
            if not entries:
                continue
            pick = None
            for e in entries:
                if e.label and ("package" in e.label.lower() or "tctl" in e.label.lower()
                                or e.label == "cpu_thermal"):
                    pick = e
                    break
            if pick is None:
                pick = entries[0]
            cur = getattr(pick, "current", None)
            if cur is not None and cur > -50:
                cpu_val = round(float(cur), 1)
                break
        # fallback: first plausible reading above 10 C
        if cpu_val is None:
            for s in sensors:
                if 10 < s["value"] < 120:
                    cpu_val = s["value"]
                    break
        # keep the list compact: hwmon chips first, cap 24
        sensors.sort(key=lambda s: (s["chip"] not in ("coretemp", "k10temp", "cpu_thermal", "zenpower",
                                                        "nct6798", "nvme", "amdgpu", "nouveau"),
                                    s["chip"], s["label"]))
        return cpu_val, sensors[:24]

    def _disks(self) -> list[dict]:
        out = []
        seen = set()
        for part in psutil.disk_partitions(all=False):
            if part.mountpoint in seen:
                continue
            seen.add(part.mountpoint)
            try:
                u = psutil.disk_usage(part.mountpoint)
            except (PermissionError, OSError):
                continue
            out.append({"mount": part.mountpoint, "device": part.device, "fstype": part.fstype,
                        "percent": round(u.percent, 1), "used": u.used, "total": u.total,
                        "free": u.free})
        if not any(d["mount"] == "/" for d in out):
            try:
                u = psutil.disk_usage("/")
                out.insert(0, {"mount": "/", "device": "/", "fstype": "",
                               "percent": round(u.percent, 1), "used": u.used,
                               "total": u.total, "free": u.free})
            except Exception:
                pass
        out.sort(key=lambda d: (d["mount"] != "/", d["mount"]))
        return out

    def _top_processes(self) -> tuple[list[dict], list[dict]]:
        rows = []
        for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent", "memory_info"]):
            try:
                info = proc.info
                name = info.get("name") or "?"
                mem = info.get("memory_percent") or 0.0
                cpu = info.get("cpu_percent") or 0.0
                rss = 0
                mi = info.get("memory_info")
                if mi is not None:
                    rss = getattr(mi, "rss", 0)
                rows.append({"pid": info.get("pid", 0), "name": name,
                             "cpu": round(float(cpu), 1), "mem": round(float(mem), 1),
                             "rss": int(rss)})
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        top_cpu = sorted(rows, key=lambda r: (-r["cpu"], -r["mem"]))[:8]
        top_mem = sorted(rows, key=lambda r: (-r["mem"], -r["cpu"]))[:8]
        return top_cpu, top_mem

    def _local_ip(self) -> str:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.connect(("10.255.255.255", 1))
                return s.getsockname()[0]
            finally:
                s.close()
        except Exception:
            try:
                return socket.gethostbyname(socket.gethostname())
            except Exception:
                return ""

    def _ping(self, host: str) -> Optional[float]:
        if not host or not shutil.which("ping"):
            return None
        try:
            out = subprocess.run(["ping", "-c", "1", "-W", "1", host],
                                 capture_output=True, text=True, timeout=2.5).stdout
            m = re.search(r"time[=<]\s*([\d.]+)\s*ms", out)
            if m:
                return round(float(m.group(1)), 1)
        except Exception:
            pass
        return None

    # ---- weather (Open-Meteo geocoding + current/daily forecast) --------
    @staticmethod
    def _parse_latlon(query: str):
        """Parse a literal "lat,lon" query (also accepts Chinese comma/space)."""
        m = re.match(r"^\s*(-?\d+(?:\.\d+)?)\s*[,，\s]\s*(-?\d+(?:\.\d+)?)\s*$", query or "")
        if not m:
            return None
        lat, lon = float(m.group(1)), float(m.group(2))
        if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
            return lat, lon
        return None

    def _geocode(self, query: str, count: int = 6) -> list[dict]:
        """Resolve a city name (or "lat,lon") to Open-Meteo geocoding candidates.

        Tries the raw query first, then strips common Chinese admin suffixes
        (省/市/区/县…) so "上海市" still resolves to 上海.
        """
        q = (query or "").strip()
        if not q:
            return []
        ll = self._parse_latlon(q)
        if ll:
            lat, lon = ll
            label = f"{lat:.3f}, {lon:.3f}"
            return [{"name": label, "admin1": "", "country": "", "label": label,
                     "lat": lat, "lon": lon, "timezone": ""}]
        variants = [q]
        stripped = re.sub(r"(特别行政区|自治区|自治州|省|市|区|县)$", "", q).strip()
        if stripped and stripped != q:
            variants.append(stripped)
        tried = set()
        for name in variants:
            if not name or name in tried:
                continue
            tried.add(name)
            try:
                geo_url = ("https://geocoding-api.open-meteo.com/v1/search?"
                           + urllib.parse.urlencode({"name": name, "count": count,
                                                     "language": "zh", "format": "json"}))
                with urllib.request.urlopen(geo_url, timeout=6) as r:
                    geo = json.loads(r.read().decode("utf-8"))
            except Exception:
                continue
            out = []
            for g in (geo.get("results") or []):
                gname = g.get("name") or name
                parts = [gname]
                if g.get("admin1") and g.get("admin1") != gname:
                    parts.append(g["admin1"])
                if g.get("country"):
                    parts.append(g["country"])
                out.append({
                    "name": gname,
                    "admin1": g.get("admin1") or "",
                    "country": g.get("country") or "",
                    "label": " · ".join(parts),
                    "lat": g.get("latitude"), "lon": g.get("longitude"),
                    "timezone": g.get("timezone") or "",
                })
            if out:
                return out
        return []

    def search_weather_candidates(self, query: str) -> list[dict]:
        """City search results shown as pickable chips in the config modal."""
        return self._geocode(query, count=8)

    def fetch_weather(self, city: str, lat=None, lon=None) -> dict:
        """Fetch current weather for ``city``; raises ValueError/RuntimeError on failure."""
        city = (city or "").strip()
        if not city:
            raise ValueError("未配置天气城市")
        label = city
        if lat is None or lon is None:
            cands = self._geocode(city, count=1)
            if not cands:
                raise ValueError(f"未找到城市：{city}")
            g = cands[0]
            lat, lon, label = g["lat"], g["lon"], g["label"]
            city = g["name"]
        f_url = ("https://api.open-meteo.com/v1/forecast?"
                 + urllib.parse.urlencode({
                     "latitude": lat, "longitude": lon,
                     "current": "temperature_2m,apparent_temperature,weather_code,relative_humidity_2m",
                     "daily": "temperature_2m_max,temperature_2m_min",
                     "timezone": "auto", "forecast_days": 1,
                 }))
        try:
            with urllib.request.urlopen(f_url, timeout=6) as r:
                fx = json.loads(r.read().decode("utf-8"))
        except Exception as exc:
            raise RuntimeError(f"天气接口请求失败：{exc}") from exc
        cur = fx.get("current") or {}
        daily = fx.get("daily") or {}
        code = int(cur.get("weather_code", -1))
        return {
            "city": city,
            "label": label,
            "latitude": lat,
            "longitude": lon,
            "temp": cur.get("temperature_2m"),
            "feels": cur.get("apparent_temperature"),
            "humidity": cur.get("relative_humidity_2m"),
            "code": code,
            "desc": WEATHER_CODES.get(code, ""),
            "tmax": (daily.get("temperature_2m_max") or [None])[0],
            "tmin": (daily.get("temperature_2m_min") or [None])[0],
            "updated": time.time(),
            "source": "open-meteo",
        }

    def ping_host_once(self, host: str) -> Optional[float]:
        """Run a single ICMP ping (used by the content-config test button)."""
        return self._ping((host or "").strip())

    def _weather(self, city: str) -> Optional[dict]:
        """Best-effort fetch used by the periodic sample loop."""
        try:
            return self.fetch_weather(city)
        except Exception:
            return None

    def refresh_weather(self) -> dict:
        """Synchronously refresh weather for the configured city and update snapshot."""
        with self._weather_lock:
            target = (self.weather_city or "").strip()
            if not target:
                self._weather_data = None
                self._weather_meta = {"city": "", "ok": False, "error": "", "updated": time.time()}
            else:
                try:
                    w = self.fetch_weather(target)
                    self._weather_data = w
                    self._weather_meta = {
                        "city": target, "resolved": w.get("city"), "label": w.get("label"),
                        "lat": w.get("latitude"), "lon": w.get("longitude"),
                        "ok": True, "error": "", "updated": w.get("updated") or time.time(),
                    }
                except Exception as exc:
                    self._weather_meta = {
                        "city": target, "ok": False, "error": str(exc), "updated": time.time(),
                    }
            self._last_weather = time.time()
            with self.lock:
                if isinstance(self.values, dict):
                    self.values["weather"] = copy.deepcopy(self._weather_data)
                    self.values["weather_meta"] = copy.deepcopy(self._weather_meta)
            return self.weather_status()

    def weather_status(self) -> dict:
        """Weather data + last fetch metadata (ok/error/label/updated) for UI."""
        with self.lock:
            meta = copy.deepcopy(self._weather_meta)
            return {
                "city": self.weather_city,
                "weather": copy.deepcopy(self._weather_data),
                "meta": meta,
                "ok": bool(meta.get("ok")) and self._weather_data is not None,
                "error": meta.get("error", ""),
                "updated": meta.get("updated"),
            }

    def _now_playing(self) -> str:
        if not shutil.which("playerctl"):
            return ""
        try:
            out = subprocess.run(["playerctl", "metadata", "--format", "{{artist}} - {{title}}"],
                                 capture_output=True, text=True, timeout=1.0).stdout.strip()
            return out
        except Exception:
            return ""

    # ------------------------------------------------------------------
    def sample(self) -> dict:
        now = time.time()
        mono = time.monotonic()
        # --- CPU ---------------------------------------------------------
        cpu = round(psutil.cpu_percent(interval=None), 1)
        per_core = [round(v, 1) for v in psutil.cpu_percent(percpu=True, interval=None)]
        try:
            fq = psutil.cpu_freq()
            freq_mhz = round(fq.current) if fq and fq.current else None
        except Exception:
            freq_mhz = None
        try:
            load1, load5, load15 = os.getloadavg()
        except Exception:
            load1 = load5 = load15 = 0.0
        # --- memory ------------------------------------------------------
        vm = psutil.virtual_memory()
        sw = psutil.swap_memory()
        # --- disks -------------------------------------------------------
        disks = self._disks()
        root_disk = next((d for d in disks if d["mount"] == "/"), disks[0] if disks else None)
        dio = psutil.disk_io_counters()
        disk_read_bps = disk_write_bps = 0.0
        if self._prev_diskio is not None and self._prev_ts is not None and mono > self._prev_ts:
            dt = mono - self._prev_ts
            disk_read_bps = max(0.0, (dio.read_bytes - self._prev_diskio.read_bytes) / dt)
            disk_write_bps = max(0.0, (dio.write_bytes - self._prev_diskio.write_bytes) / dt)
        self._prev_diskio = dio
        # --- network -----------------------------------------------------
        nio = psutil.net_io_counters()
        down_bps = up_bps = 0.0
        if self._prev_net is not None and self._prev_ts is not None and mono > self._prev_ts:
            dt = mono - self._prev_ts
            down_bps = max(0.0, (nio.bytes_recv - self._prev_net.bytes_recv) / dt)
            up_bps = max(0.0, (nio.bytes_sent - self._prev_net.bytes_sent) / dt)
        self._prev_net = nio
        self._prev_ts = mono
        # --- temperature / battery --------------------------------------
        try:
            temps = psutil.sensors_temperatures() or {}
        except Exception:
            temps = {}
        temp, sensors = self._cpu_temp(temps)
        try:
            bat = psutil.sensors_battery()
            battery = round(bat.percent, 1) if bat else None
            battery_plugged = bool(bat.power_plugged) if bat else None
        except Exception:
            battery = None
            battery_plugged = None
        # --- processes ---------------------------------------------------
        top_cpu, top_mem = self._top_processes()
        # --- time / lunar ------------------------------------------------
        dt_now = _dt.datetime.now()
        lunar_str = ""
        lunar_full = ""
        if LunarDate is not None:
            try:
                ld = LunarDate.from_solar_date(dt_now.year, dt_now.month, dt_now.day)
                lm = LUNAR_MONTH[ld.month] + ("闰" if getattr(ld, "isLeapMonth", False) else "")
                lunar_str = lm + LUNAR_DAY[ld.day]
                zodiac = ZODIAC[(dt_now.year - 4) % 12]
                lunar_full = f"{zodiac}年 {lunar_str}"
            except Exception:
                pass
        # --- optional extras --------------------------------------------
        if self.ping_host and (now - self._last_ping) >= 5:
            self._last_ping = now
            val = self._ping(self.ping_host)
            with self.lock:
                if val is not None:
                    self.values["ping"] = val
                else:
                    self.values["ping"] = None
        ping = self.values.get("ping")
        if self.weather_city and (now - self._last_weather) >= 600:
            self._last_weather = now
            try:
                w_new = self.fetch_weather(self.weather_city)
                self._weather_data = w_new
                self._weather_meta = {
                    "city": self.weather_city, "resolved": w_new.get("city"),
                    "label": w_new.get("label"), "lat": w_new.get("latitude"),
                    "lon": w_new.get("longitude"), "ok": True, "error": "",
                    "updated": w_new.get("updated") or now,
                }
            except Exception as exc:
                self._weather_meta = {"city": self.weather_city, "ok": False,
                                      "error": str(exc), "updated": now}
        w = self._weather_data or {}
        data = {
            "ts": now,
            "time": dt_now.strftime("%H:%M"),
            "time_sec": dt_now.strftime("%H:%M:%S"),
            "date": dt_now.strftime("%Y-%m-%d"),
            "date_short": dt_now.strftime("%m-%d"),
            "weekday": WEEKDAYS[dt_now.weekday()],
            "datetime": dt_now.isoformat(timespec="seconds"),
            "lunar": lunar_str,
            "lunar_full": lunar_full,
            "hostname": socket.gethostname(),
            "ip": self._local_ip(),
            "cpu": cpu,
            "cpu_cores": per_core,
            "cpu_count": psutil.cpu_count() or len(per_core),
            "cpu_freq": freq_mhz,
            "load1": round(load1, 2), "load5": round(load5, 2), "load15": round(load15, 2),
            "mem": round(vm.percent, 1),
            "mem_used": vm.used, "mem_total": vm.total, "mem_available": vm.available,
            "swap": round(sw.percent, 1) if sw.total else 0.0,
            "swap_used": sw.used, "swap_total": sw.total,
            "disk": root_disk["percent"] if root_disk else 0.0,
            "disk_used": root_disk["used"] if root_disk else 0,
            "disk_total": root_disk["total"] if root_disk else 0,
            "disks": disks,
            "disk_read": disk_read_bps, "disk_write": disk_write_bps,
            "net_down": down_bps, "net_up": up_bps,
            "net_total_recv": nio.bytes_recv, "net_total_sent": nio.bytes_sent,
            "temp": temp,
            "sensors": sensors,
            "battery": battery,
            "battery_plugged": battery_plugged,
            "processes": len(psutil.pids()),
            "top_cpu": top_cpu,
            "top_mem": top_mem,
            "uptime": now - psutil.boot_time(),
            "ping": ping,
            "ping_host": self.ping_host,
            "weather": w or None,
            "weather_meta": dict(self._weather_meta),
            "now_playing": self._now_playing(),
            "cpu_count_logical": os.cpu_count() or 0,
        }
        hist_keys = ("cpu", "mem", "swap", "disk", "temp", "net_down", "net_up",
                     "disk_read", "disk_write", "load1")
        with self.lock:
            self.values = data
            for k in hist_keys:
                v = data.get(k)
                if isinstance(v, (int, float)):
                    self.history[k].append(float(v))
        return data

    def snapshot(self) -> dict:
        with self.lock:
            data = dict(self.values)
            data["history"] = {k: list(v) for k, v in self.history.items()}
            return data

    def history_for(self, key: str) -> list[float]:
        with self.lock:
            return list(self.history.get(key, ()))

    def set_extras(self, ping_host: Optional[str] = None, weather_city: Optional[str] = None) -> None:
        if ping_host is not None:
            self.ping_host = (ping_host or "").strip()
        if weather_city is not None:
            new_city = (weather_city or "").strip()
            if new_city != self.weather_city:
                self.weather_city = new_city
                self._last_weather = 0.0
                self._weather_data = None
                self._weather_meta = ({"city": new_city, "ok": False, "error": "", "updated": time.time()}
                                      if new_city else {})
