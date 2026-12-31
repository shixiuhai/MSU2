"""Service layer: device hot-plug manager, render loop, playback, flash, preview."""

from __future__ import annotations

import collections
import copy
import hashlib
import io
import logging
import os
import subprocess
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image

from msu2_web import APP_NAME, __version__
from msu2_web import device as dv
from msu2_web import defaults as D
from msu2_web import media as md
from msu2_web import protocol as p
from msu2_web import renderer as R
from msu2_web.layouts import Store, atomic_write_json, validate_layout
from msu2_web.metrics import MetricsCollector

log = logging.getLogger("msu2_web")

TOUCH_ACTIONS = ["next_page", "prev_page", "flip", "toggle_play", "stop_playback",
                 "next_media", "toggle_rotation", "clear", "none"]
TOUCH_GESTURES = ["click", "double", "long"]


def _setup_logging(data_dir: str) -> None:
    logger = logging.getLogger("msu2_web")
    if logger.handlers:
        return
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    logger.addHandler(sh)
    try:
        os.makedirs(data_dir, exist_ok=True)
        fh = RotatingFileHandler(os.path.join(data_dir, "msu2-web.log"), maxBytes=1_000_000,
                                 backupCount=3, encoding="utf-8")
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    except Exception:
        pass


class DeviceHandle:
    def __init__(self, device_id: str, dev, name: str):
        self.id = device_id
        self.device = dev
        self.name = name
        self.thread: Optional[threading.Thread] = None
        self.connected_since = time.time()
        self.last_error: Optional[str] = None
        self.error_count = 0
        self.dirty = threading.Event()
        self.frames_sent = 0
        self.last_push = 0.0
        self.last_frame_time = 0.0
        self.last_frame_ms = 0.0
        self.last_frame_bytes = 0
        self.last_fp = ""
        self.last_image: Optional[Image.Image] = None
        self.page_since = time.monotonic()
        self.last_adc_poll = 0.0
        self.touch_down = False
        self.press_start = 0.0
        self.long_fired = False
        self.pending_click_at = 0.0
        self.last_touch_event = None
        self.last_touch_time = 0.0
        self.playback: Optional[md.Playback] = None
        self.playback_thread: Optional[threading.Thread] = None
        self.paused = False
        self.playback_error: Optional[str] = None
        self.playback_request: Optional[dict] = None
        self.flash_job: Optional[dict] = None
        self.alive = True


class Service:
    def __init__(self, data_dir: Optional[str] = None, sim: bool = False,
                 serial_enabled: bool = True, port: Optional[str] = None):
        if data_dir is None:
            data_dir = os.environ.get("MSU2_WEB_DATA") or str(
                Path.home() / ".local" / "share" / "msu2-web")
        self.data_dir = str(Path(data_dir).expanduser().resolve())
        os.makedirs(self.data_dir, exist_ok=True)
        _setup_logging(self.data_dir)
        self.store = Store(self.data_dir)
        self.metrics = MetricsCollector()
        self.library = md.MediaLibrary(self.store)
        self.sim_mode = sim or os.environ.get("MSU2_WEB_SIMULATE", "") in ("1", "true", "yes")
        self.serial_enabled = serial_enabled and not self.sim_mode
        self.fixed_port = port or os.environ.get("MSU2_PORT") or ""
        self.devices: dict[str, DeviceHandle] = {}
        self.devices_lock = threading.RLock()
        self._stop = threading.Event()
        self._manager_thread: Optional[threading.Thread] = None
        self._rescan = threading.Event()
        self.started_at = time.time()
        self._preview_cache: dict[str, tuple[float, bytes]] = {}
        self._preview_lock = threading.Lock()
        settings = self.store.get_settings()
        self.metrics.set_extras(ping_host=settings.get("ping_host"),
                                weather_city=settings.get("weather_city"))

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------
    def start(self) -> None:
        self.metrics.start()
        self._stop.clear()
        self._manager_thread = threading.Thread(target=self._manager_loop, name="device-manager",
                                                daemon=True)
        self._manager_thread.start()
        log.info("%s v%s started (data=%s, sim=%s)", APP_NAME, __version__, self.data_dir,
                 self.sim_mode)

    def stop(self) -> None:
        self._stop.set()
        self._rescan.set()
        with self.devices_lock:
            handles = list(self.devices.values())
            self.devices.clear()
        for h in handles:
            h.alive = False
            self._stop_playback(h)
            try:
                h.device.close()
            except Exception:
                pass
        self.metrics.stop()
        log.info("service stopped")

    # ------------------------------------------------------------------
    # device management
    # ------------------------------------------------------------------
    def _manager_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._manage_once()
            except Exception:
                log.exception("device manager error")
            self._rescan.wait(1.0)
            self._rescan.clear()

    def _manage_once(self) -> None:
        # 1) drop devices whose port disappeared or that disconnected
        with self.devices_lock:
            dead = []
            for did, h in list(self.devices.items()):
                if not h.alive or not h.device.connected:
                    dead.append(did)
                elif h.device.kind == "serial":
                    if not os.path.exists(h.device.port):
                        log.warning("device %s (%s) unplugged", did, h.device.port)
                        dead.append(did)
            for did in dead:
                h = self.devices.pop(did, None)
                if h is None:
                    continue
                h.alive = False
                self._stop_playback(h)
                try:
                    h.device.close()
                except Exception:
                    pass
                log.info("device %s removed", did)
        # 2) simulated device
        if self.sim_mode:
            with self.devices_lock:
                if not any(h.device.kind == "sim" for h in self.devices.values()):
                    dev = dv.SimulatedDevice("sim")
                    dev.open()
                    h = DeviceHandle("sim", dev, "模拟屏")
                    self.devices["sim"] = h
                    self._start_worker(h)
                    log.info("simulated device attached")
            return
        if not self.serial_enabled:
            return
        # 3) scan serial ports (only WCH / ttyACM candidates, plus a fixed port)
        try:
            cands = dv.candidate_ports(extra=[self.fixed_port] if self.fixed_port else None)
        except Exception:
            cands = [self.fixed_port] if self.fixed_port else []
        with self.devices_lock:
            busy_ports = {h.device.port for h in self.devices.values() if h.device.kind == "serial"}
        for port in cands:
            if port in busy_ports or self._stop.is_set():
                continue
            self._try_attach(port)
            if self._stop.is_set():
                break

    def _try_attach(self, port: str) -> None:
        dev = dv.MSU2Device(port)
        try:
            dev.open(timeout=1.5, read_info=True)
        except Exception as exc:
            dev.close()
            log.debug("port %s is not an MSU2 device: %s", port, exc)
            return
        uid = (dev.info.get("uid") or "")[:12]
        base = uid or port.replace("/dev/", "").replace("/", "_")
        with self.devices_lock:
            if base in self.devices:
                # same device already managed (maybe stale handle)
                old = self.devices.get(base)
                if old and old.device.connected and old.device.port == port:
                    dev.close()
                    return
                base = f"{base}-{port.rsplit('/', 1)[-1]}"
            did = base
            n = 2
            while did in self.devices:
                did = f"{base}-{n}"
                n += 1
            h = DeviceHandle(did, dev, f"屏幕 {did[:8]}")
            self.devices[did] = h
        log.info("device attached: %s (%s, MSN %s, %dx%d)", did, port, dev.msn_version,
                 dev.info.get("lcd_width"), dev.info.get("lcd_height"))
        self._apply_device_settings(h, initial=True)
        self._start_worker(h)

    def _start_worker(self, h: DeviceHandle) -> None:
        h.thread = threading.Thread(target=self._device_worker, args=(h,),
                                    name=f"dev-{h.id}", daemon=True)
        h.thread.start()

    def _apply_device_settings(self, h: DeviceHandle, initial: bool = False) -> None:
        ds = self.store.get_device_settings(h.id)
        try:
            h.device.set_direction(ds.get("flip", 0))
        except Exception as exc:
            log.warning("set_direction failed on %s: %s", h.id, exc)
        h.dirty.set()

    def _remove_device(self, device_id: str) -> bool:
        with self.devices_lock:
            h = self.devices.pop(device_id, None)
        if h is None:
            return False
        h.alive = False
        self._stop_playback(h)
        try:
            h.device.close()
        except Exception:
            pass
        return True

    def rescan(self) -> None:
        self._rescan.set()

    def reconnect_device(self, device_id: str) -> bool:
        with self.devices_lock:
            h = self.devices.get(device_id)
        if h is not None and h.device.kind == "serial":
            port = h.device.port
            self._remove_device(device_id)
            log.info("reconnecting %s on %s", device_id, port)
            orig = self.fixed_port
            self.fixed_port = port
            try:
                self._try_attach(port)
            finally:
                self.fixed_port = orig
            self._rescan.set()
            return True
        if h is not None:
            return True
        self._rescan.set()
        return False

    # ------------------------------------------------------------------
    # worker loop
    # ------------------------------------------------------------------
    def _device_worker(self, h: DeviceHandle) -> None:
        dev = h.device
        while h.alive and not self._stop.is_set():
            if not dev.connected:
                break
            now = time.monotonic()
            try:
                settings = self.store.get_settings()
                ds = self.store.get_device_settings(h.id)
                flashing = bool(h.flash_job and h.flash_job.get("active"))
                if h.playback is None and not flashing:
                    self._maybe_rotate(h, ds, settings, now)
                    ds = self.store.get_device_settings(h.id)
                    interval = max(0.2, float(settings.get("refresh_interval", 1.0)))
                    due = h.dirty.is_set() or (now - h.last_push) >= interval
                    if due:
                        self._render_and_push(h, ds, settings)
                # keepalive when no traffic (device goes offline after ~5 s);
                # skipped while flashing: writes keep the link busy and we must
                # not interleave other packets with the page-write sequence.
                if not flashing and time.monotonic() - dev.last_tx >= 2.0:
                    dev.keepalive()
                # touch button polling
                if not flashing and now - h.last_adc_poll >= 0.08:
                    h.last_adc_poll = now
                    self._poll_touch(h, ds)
                # pending single click timer
                if h.pending_click_at and not h.touch_down and time.monotonic() - h.pending_click_at >= 0.65:
                    h.pending_click_at = 0.0
                    h.last_touch_event = "click"
                    h.last_touch_time = time.time()
                    self._fire_touch(h, ds, "click")
            except dv.DeviceError as exc:
                h.last_error = str(exc)
                h.error_count += 1
                log.warning("device %s error: %s", h.id, exc)
                try:
                    dev.close()
                except Exception:
                    pass
                break
            except Exception as exc:  # worker must survive unexpected errors
                log.exception("worker error on %s: %s", h.id, exc)
                time.sleep(0.2)
                continue
            time.sleep(0.03)
        h.alive = False
        try:
            dev.close()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # pages & rotation
    # ------------------------------------------------------------------
    def _enabled_pages(self) -> list[dict]:
        pages = self.store.list_pages()
        enabled = [pg for pg in pages if pg.get("enabled", True)]
        return enabled or pages

    def _current_page(self, h: DeviceHandle, ds: dict) -> tuple[Optional[dict], list[dict]]:
        pages = self._enabled_pages()
        if not pages:
            return None, []
        cur = next((pg for pg in pages if pg["id"] == ds.get("active_page")), None)
        if cur is None:
            cur = pages[0]
            self.store.update_device_settings(h.id, {"active_page": cur["id"]})
        return cur, pages

    def _maybe_rotate(self, h: DeviceHandle, ds: dict, settings: dict, now: float) -> None:
        if not settings.get("rotation_enabled", True):
            return
        cur, pages = self._current_page(h, ds)
        if cur is None or len(pages) < 2:
            return
        dur = float(cur.get("duration") or settings.get("rotation_interval") or 5.0)
        if now - h.page_since >= max(0.5, dur):
            idx = pages.index(cur)
            nxt = pages[(idx + 1) % len(pages)]
            self.store.update_device_settings(h.id, {"active_page": nxt["id"]})
            h.page_since = now
            h.dirty.set()

    def set_page(self, device_id: str, page_id: Optional[str] = None, step: Optional[int] = None) -> dict:
        with self.devices_lock:
            h = self.devices.get(device_id)
        if h is None:
            raise KeyError(device_id)
        self._stop_playback(h)
        pages = self._enabled_pages()
        if not pages:
            raise ValueError("没有可用页面")
        cur_id = self.store.get_device_settings(h.id).get("active_page")
        if step:
            idx = next((i for i, pg in enumerate(pages) if pg["id"] == cur_id), 0)
            page = pages[(idx + step) % len(pages)]
        elif page_id:
            page = next((pg for pg in pages if pg["id"] == page_id), None)
            if page is None:
                # allow switching to a disabled page explicitly
                page = self.store.get_page(page_id)
            if page is None:
                raise KeyError(page_id)
        else:
            page = pages[0]
        self.store.update_device_settings(h.id, {"active_page": page["id"]})
        h.page_since = time.monotonic()
        h.dirty.set()
        return page

    # ------------------------------------------------------------------
    # dashboard rendering
    # ------------------------------------------------------------------
    def _media_lookup(self, media_id: str) -> Optional[Image.Image]:
        return self.library.open_image(media_id)

    def _effective_brightness(self, ds: dict, settings: dict) -> float:
        try:
            g = float(settings.get("brightness", 100))
            d = float(ds.get("brightness", 100))
            return max(5.0, min(100.0, g * d / 100.0))
        except Exception:
            return 100.0

    def _transform_for(self, img: Image.Image, ds: dict) -> Image.Image:
        canvas_w, canvas_h = img.size
        rotate = None
        if canvas_w == 80 and canvas_h == 160:
            rotate = 90 if (self.store.get_settings().get("portrait_rotate") or "cw") == "cw" else 270
        return R.transform_for_device(img, p.WIDTH, p.HEIGHT, rotate=rotate,
                                      mirror_h=bool(ds.get("mirror_h")),
                                      mirror_v=bool(ds.get("mirror_v")))

    def _finalize(self, h: DeviceHandle, img: Image.Image, ds: dict, settings: dict) -> np.ndarray:
        out = self._transform_for(img, ds)
        out = R.apply_brightness(out, self._effective_brightness(ds, settings))
        if settings.get("anti_burn"):
            out = R.apply_antiburnt(out, 2)
        rgb565 = R.to_rgb565(out)
        preview = Image.fromarray(p.rgb565_to_rgb888(rgb565))
        if ds.get("flip"):
            # hardware LCD_State(1) flips the panel 180 deg; mirror that in the preview
            preview = preview.transpose(Image.ROTATE_180)
        h.last_image = preview
        return rgb565

    def _render_and_push(self, h: DeviceHandle, ds: dict, settings: dict) -> None:
        t0 = time.monotonic()
        cur, _pages = self._current_page(h, ds)
        layout = None
        if cur is not None:
            layout = self.store.get_layout(cur.get("layout", ""))
        if layout is None:
            layout = self.store.get_layout("overview") or copy.deepcopy(D.L_OVERVIEW)
        snapshot = self.metrics.snapshot()
        img = R.RENDERER.render(layout, snapshot, media_lookup=self._media_lookup)
        rgb565 = self._finalize(h, img, ds, settings)
        fp = hashlib.sha1(rgb565.tobytes()).hexdigest()
        dirty = h.dirty.is_set()
        if fp == h.last_fp and not dirty:
            h.last_push = time.monotonic()
            return
        nbytes = h.device.send_frame(rgb565)
        now = time.monotonic()
        h.last_fp = fp
        h.frames_sent += 1
        h.last_push = now
        h.last_frame_time = time.time()
        h.last_frame_ms = round((now - t0) * 1000.0, 1)
        h.last_frame_bytes = int(nbytes)
        h.dirty.clear()

    # ------------------------------------------------------------------
    # playback
    # ------------------------------------------------------------------
    def play(self, device_id: str, request: dict) -> dict:
        """Start media playback.

        ``request`` is either a single ``media_id``, a slideshow ``media_ids`` list,
        or ``playlist_id`` (persisted playlist; its fit/loop/interval/fps act as
        defaults). Any previous playback is stopped first; while playing, page
        rotation is paused; stop/EOF resumes rotation via _stop_playback().
        """
        with self.devices_lock:
            h = self.devices.get(device_id)
        if h is None:
            raise KeyError(device_id)
        playlist_id = request.get("playlist_id")
        playlist_name = None
        if playlist_id:
            pl = self.store.get_playlist(str(playlist_id))
            if pl is None:
                raise ValueError("playlist_id 不存在")
            ids = [m for m in (pl.get("media_ids") or []) if self.store.get_media(m)]
            if not ids:
                raise ValueError("播放列表为空或媒体已删除")
            kind = "slideshow"
            playlist_id = pl["id"]
            playlist_name = pl.get("name") or "播放列表"
            request = dict(request)
            request.setdefault("fit", pl.get("fit", "contain"))
            request.setdefault("loop", pl.get("loop", True))
            request.setdefault("interval", pl.get("interval", 3.0))
            request.setdefault("fps", pl.get("fps", 12))
        else:
            kind = request.get("kind") or "image"
            if kind == "slideshow":
                ids = [str(x) for x in (request.get("media_ids") or []) if self.store.get_media(str(x))]
                if not ids:
                    raise ValueError("slideshow 需要 media_ids")
            else:
                mid = request.get("media_id")
                entry = self.store.get_media(mid) if mid else None
                if entry is None:
                    raise ValueError("media_id 不存在")
                ids = [mid]
                kind = entry.get("type", "image")
        fit = request.get("fit", "contain")
        if fit not in ("contain", "cover", "stretch"):
            fit = "contain"
        self._stop_playback(h)
        ds = self.store.get_device_settings(h.id)
        canvas = (80, 160) if ds.get("orientation") == "portrait" else (160, 80)
        req = {
            "kind": kind, "media_ids": ids, "fit": fit,
            "loop": bool(request.get("loop", True)),
            "fps": max(1, min(30, int(request.get("fps", 12) or 12))),
            "interval": max(0.3, min(3600.0, float(request.get("interval", 3.0) or 3.0))),
        }
        if playlist_id:
            req["playlist_id"] = playlist_id
            req["playlist_name"] = playlist_name
        pb = md.Playback(self.library, req, canvas_size=canvas)
        with self.devices_lock:
            h.playback = pb
            h.paused = False
            h.playback_error = None
            h.playback_request = req
        h.playback_thread = threading.Thread(target=self._playback_worker, args=(h, pb),
                                             name=f"play-{h.id}", daemon=True)
        h.playback_thread.start()
        log.info("playback started on %s: kind=%s playlist=%s ids=%s", h.id, kind, playlist_id, ids)
        return self.playback_state(h)

    def _stop_playback(self, h: DeviceHandle) -> None:
        """Stop playback (if any) and restart the current page's rotation timer."""
        pb = h.playback
        if pb is not None:
            try:
                pb.close()
            except Exception:
                pass
        with self.devices_lock:
            h.playback = None
            h.paused = False
            h.playback_request = None
        if pb is not None:
            # show the current dashboard page for a full duration before rotating on
            h.page_since = time.monotonic()
            h.dirty.set()
            log.info("playback stopped on %s (resume page rotation)", h.id)

    def playback_action(self, device_id: str, action: str) -> dict:
        """Handle pause / resume / toggle / next / prev / stop from UI or touch."""
        with self.devices_lock:
            h = self.devices.get(device_id)
        if h is None:
            raise KeyError(device_id)
        if action == "pause":
            if h.playback is not None:
                h.paused = True
        elif action == "resume":
            h.paused = False
        elif action == "stop":
            self._stop_playback(h)
        elif action == "toggle":
            if h.playback is not None:
                h.paused = not h.paused
        elif action in ("next", "prev"):
            pb = h.playback
            if pb is not None:
                pb.skip(1 if action == "next" else -1)
        else:
            raise ValueError(f"unknown action: {action}")
        return self.playback_state(h)

    def playback_state(self, h: DeviceHandle) -> dict:
        """Snapshot for the UI progress bar: index/name/type/position/duration."""
        with self.devices_lock:
            pb = h.playback
            req = copy.deepcopy(h.playback_request or {})
            paused = h.paused
            err = h.playback_error
        if pb is None:
            return {"active": False, "paused": False, "request": None, "error": err,
                    "can_skip": False}
        ids = pb.media_ids
        entries = [self.store.get_media(i) for i in ids]
        entries = [e for e in entries if e]
        index = pb.index if pb.kind == "slideshow" else 0
        if pb.kind == "slideshow" and entries:
            pending = getattr(pb, "_skip_to", None)
            if pending is not None:
                index = int(pending) % len(entries)
        if entries and index >= len(entries):
            index = 0
        current = entries[index] if entries else None
        duration = None
        position = None
        if current:
            ctype = current.get("type")
            if ctype == "video" and current.get("duration"):
                duration = current["duration"]
                position = round(min(duration, pb.item_frames / max(1, pb.fps)), 2)
            elif pb.kind == "slideshow":
                duration = pb.interval
                if not paused:
                    position = round(min(duration, max(0.0, time.monotonic() - pb.item_started)), 2)
            elif current.get("duration"):
                duration = current["duration"]
                if ctype == "gif":
                    position = round(min(duration, max(0.0, time.monotonic() - pb.item_started)), 2)
        return {
            "active": True, "paused": paused, "kind": pb.kind, "title": pb.title,
            "media_ids": ids, "names": [e.get("name") for e in entries],
            "index": index, "total": len(entries),
            "current_id": current.get("id") if current else None,
            "current_name": current.get("name") if current else None,
            "current_type": current.get("type") if current else None,
            "playlist_id": req.get("playlist_id"), "playlist_name": req.get("playlist_name"),
            "can_skip": pb.kind == "slideshow" and len(entries) > 1,
            "loop": pb.loop, "fit": pb.fit, "fps": pb.fps, "interval": pb.interval,
            "frames": pb.frames_sent, "position": position, "duration": duration,
            "error": err or pb.error, "request": req,
        }

    def _playback_worker(self, h: DeviceHandle, pb: md.Playback) -> None:
        dev = h.device
        last_fp = ""
        try:
            for img, delay in pb.frames():
                if pb.closed or h.playback is not pb or not h.alive:
                    break
                while h.paused and not pb.closed and h.alive:
                    time.sleep(0.05)
                if pb.closed or not h.alive:
                    break
                cycle_start = time.monotonic()
                settings = self.store.get_settings()
                ds = self.store.get_device_settings(h.id)
                rgb565 = self._finalize(h, img, ds, settings)
                fp = hashlib.sha1(rgb565.tobytes()).hexdigest()
                if fp != last_fp:
                    t0 = time.monotonic()
                    nbytes = dev.send_frame(rgb565)
                    last_fp = fp
                    pb.frames_sent += 1
                    h.frames_sent += 1
                    h.last_frame_time = time.time()
                    h.last_frame_ms = round((time.monotonic() - t0) * 1000.0, 1)
                    h.last_frame_bytes = int(nbytes)
                    h.last_push = time.monotonic()
                # pacing: keep the target frame period (encode + USB write time
                # counts towards the period, it is not added on top of it)
                if delay and delay > 0:
                    remain = delay - (time.monotonic() - cycle_start)
                    while remain > 0 and not pb.closed and h.alive:
                        if h.paused:
                            break
                        time.sleep(min(0.01, remain))
                        remain = delay - (time.monotonic() - cycle_start)
            if pb.error:
                h.playback_error = pb.error
                log.warning("playback error on %s: %s", h.id, pb.error)
        except dv.DeviceError as exc:
            h.last_error = str(exc)
            h.error_count += 1
            log.warning("playback device error on %s: %s", h.id, exc)
            try:
                dev.close()
            except Exception:
                pass
        except Exception as exc:
            h.playback_error = str(exc)
            log.exception("playback worker crashed on %s: %s", h.id, exc)
        finally:
            with self.devices_lock:
                if h.playback is pb:
                    h.playback = None
                    h.paused = False
                    h.playback_request = None
            # resume the dashboard and give the current page its full duration
            h.page_since = time.monotonic()
            h.dirty.set()
            log.info("playback finished on %s (resume page rotation)", h.id)

    # ------------------------------------------------------------------
    # touch button
    # ------------------------------------------------------------------
    def _poll_touch(self, h: DeviceHandle, ds: dict) -> None:
        dev = h.device
        try:
            val = dev.read_adc(9)
        except dv.DeviceError:
            raise
        except Exception:
            return
        if val is None:
            return
        idle = getattr(dev, "adc_idle", None) or 2000
        threshold = getattr(dev, "adc_threshold", None) or (idle - 200)
        # self-calibrate slowly when the value is far above the idle level
        if val > idle + 400:
            dev.adc_idle = int(idle * 0.9 + val * 0.1)
            dev.adc_threshold = dev.adc_idle - 200
            idle = dev.adc_idle
            threshold = dev.adc_threshold
        pressed = val < threshold
        now = time.monotonic()
        if pressed and not h.touch_down:
            h.touch_down = True
            h.press_start = now
            h.long_fired = False
            if h.pending_click_at and now - h.pending_click_at < 0.7:
                h.pending_click_at = 0.0
                h.last_touch_event = "double"
                h.last_touch_time = time.time()
                self._fire_touch(h, ds, "double")
            else:
                h.pending_click_at = now
        elif pressed and h.touch_down:
            if not h.long_fired and now - h.press_start > 0.5:
                h.long_fired = True
                h.pending_click_at = 0.0
                h.last_touch_event = "long"
                h.last_touch_time = time.time()
                self._fire_touch(h, ds, "long")
        elif not pressed and h.touch_down:
            h.touch_down = False
            if h.long_fired:
                h.pending_click_at = 0.0

    def _fire_touch(self, h: DeviceHandle, ds: dict, gesture: str) -> None:
        action = (ds.get("touch") or {}).get(gesture, "none")
        log.info("touch %s on %s -> %s", gesture, h.id, action)
        try:
            if action == "next_page":
                self.set_page(h.id, step=1)
            elif action == "prev_page":
                self.set_page(h.id, step=-1)
            elif action == "flip":
                new = 0 if self.store.get_device_settings(h.id).get("flip") else 1
                self.update_device_settings(h.id, {"flip": new})
            elif action == "toggle_play":
                self.playback_action(h.id, "toggle")
            elif action == "stop_playback":
                self.playback_action(h.id, "stop")
            elif action == "next_media":
                if h.playback is not None:
                    self.playback_action(h.id, "next")
            elif action == "toggle_rotation":
                cur = bool(self.store.get_settings().get("rotation_enabled", True))
                self.update_settings({"rotation_enabled": not cur})
            elif action == "clear":
                self.clear_screen(h.id)
        except Exception as exc:
            log.warning("touch action failed: %s", exc)

    # ------------------------------------------------------------------
    # commands
    # ------------------------------------------------------------------
    def clear_screen(self, device_id: str) -> None:
        with self.devices_lock:
            h = self.devices.get(device_id)
        if h is None:
            raise KeyError(device_id)
        self._stop_playback(h)
        h.device.fill(0)
        h.last_fp = ""
        h.dirty.set()

    def update_settings(self, patch: dict) -> dict:
        patch = dict(patch or {})
        if patch.get("rotation_enabled") is True:
            # resuming rotation (topbar switch / save settings / unpin) releases any pinned page
            patch["pinned_page"] = ""
        s = self.store.update_settings(patch)
        self.metrics.set_extras(ping_host=s.get("ping_host"), weather_city=s.get("weather_city"))
        with self.devices_lock:
            for h in self.devices.values():
                if "rotation_enabled" in patch and s.get("rotation_enabled"):
                    # re-enabling rotation: give the current page a full duration
                    h.page_since = time.monotonic()
                h.dirty.set()
        return s

    def pin_page(self, page_id: str, device_id: Optional[str] = None) -> dict:
        """Pin a page: switch rotation off and show this page on the target device(s).

        Pinning is global (like rotation_enabled); devices stay on ``page_id``
        until pin_page is cleared by unpin_page() or by re-enabling rotation.
        """
        page = self.store.get_page(page_id)
        if page is None:
            raise KeyError(page_id)
        with self.devices_lock:
            targets = list(self.devices.values())
            if device_id:
                h = self.devices.get(device_id)
                if h is None:
                    raise KeyError(device_id)
                targets = [h]
            self.store.update_settings({"rotation_enabled": False, "pinned_page": page["id"]})
            now = time.monotonic()
            for h in targets:
                self._stop_playback(h)
                self.store.update_device_settings(h.id, {"active_page": page["id"]})
                h.page_since = now
                h.dirty.set()
        log.info("page pinned: %s (%s) rotation disabled", page["id"], page.get("name"))
        return {"pinned_page": page["id"], "rotation_enabled": False, "active_page": page["id"]}

    def unpin_page(self, device_id: Optional[str] = None) -> dict:
        """Clear the pin and resume automatic rotation from the current page."""
        self.store.update_settings({"rotation_enabled": True, "pinned_page": ""})
        with self.devices_lock:
            targets = list(self.devices.values())
            if device_id:
                h = self.devices.get(device_id)
                if h is None:
                    raise KeyError(device_id)
                targets = [h]
            now = time.monotonic()
            for h in targets:
                h.page_since = now
                h.dirty.set()
        log.info("page unpinned: rotation resumed")
        return {"pinned_page": "", "rotation_enabled": True}

    def update_device_settings(self, device_id: str, patch: dict) -> dict:
        with self.devices_lock:
            h = self.devices.get(device_id)
        ds = self.store.update_device_settings(device_id, patch)
        if h is not None:
            if "flip" in patch:
                try:
                    h.device.set_direction(ds.get("flip", 0))
                except Exception as exc:
                    log.warning("set_direction failed: %s", exc)
            if "active_page" in patch:
                h.page_since = time.monotonic()
                self._stop_playback(h)
            if any(k in patch for k in ("orientation", "mirror_h", "mirror_v", "brightness",
                                        "flip", "active_page")):
                h.dirty.set()
        return ds

    # ------------------------------------------------------------------
    # previews
    # ------------------------------------------------------------------
    def layout_preview_png(self, layout: dict, scale: int = 4) -> bytes:
        img = R.preview_image(layout, self.metrics.snapshot(), scale=scale,
                              media_lookup=self._media_lookup)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    def layout_preview_by_id(self, layout_id: str, scale: int = 4) -> Optional[bytes]:
        layout = self.store.get_layout(layout_id)
        if layout is None:
            return None
        return self.layout_preview_png(layout, scale=scale)

    # ------------------------------------------------------------------
    # weather / ping content configuration (used by weather & ping templates)
    # ------------------------------------------------------------------
    def weather_status(self) -> dict:
        """Current weather + metadata/error for the content-config modal."""
        return self.metrics.weather_status()

    def search_weather(self, query: str) -> list[dict]:
        """Return Open-Meteo geocoding candidates for the city search box."""
        query = (query or "").strip()
        if not query:
            raise ValueError("缺少查询词")
        return self.metrics.search_weather_candidates(query)

    def refresh_weather(self, city: Optional[str] = None) -> dict:
        """Persist weather_city (optional) and fetch weather synchronously."""
        if city is not None:
            self.update_settings({"weather_city": str(city).strip()})
        status = self.metrics.refresh_weather()
        with self.devices_lock:
            for h in self.devices.values():
                h.dirty.set()
        return status

    def ping_test(self, host: Optional[str] = None) -> dict:
        """Run one ICMP ping; when ``host`` is given it is also saved to settings."""
        target = (host if host is not None
                  else self.store.get_settings().get("ping_host") or "").strip()
        if not target:
            raise ValueError("缺少 Ping 目标主机")
        if host is not None:
            self.update_settings({"ping_host": target})
        ms = self.metrics.ping_host_once(target)
        return {"host": target, "ok": ms is not None, "ms": ms}

    # ------------------------------------------------------------------
    # templates (built-in catalog + user-saved custom templates)
    # ------------------------------------------------------------------
    def _template_usage(self) -> dict:
        usage = {}
        for lay in self.store.list_layouts():
            tid = lay.get("template_id")
            if tid:
                usage[tid] = usage.get(tid, 0) + 1
        return usage

    def list_templates(self) -> list[dict]:
        usage = self._template_usage()
        out = []
        for t in D.get_templates():
            t["usage"] = usage.get(t["id"], 0)
            out.append(t)
        for t in self.store.list_custom_templates():
            t = copy.deepcopy(t)
            t["builtin"] = False
            t["widget_count"] = len(t.get("widgets") or [])
            t["usage"] = usage.get(t["id"], 0)
            out.append(t)
        return out

    def get_template(self, template_id: str,
                     templates: Optional[list] = None) -> Optional[dict]:
        for t in (templates if templates is not None else self.list_templates()):
            if t.get("id") == template_id:
                return t
        return None

    def template_preview_png(self, template_id: str, scale: int = 2) -> Optional[bytes]:
        tpl = self.get_template(template_id)
        if tpl is None:
            return None
        return self.layout_preview_png(tpl, scale=scale)

    def _is_builtin_template(self, template_id: str) -> bool:
        return any(t.get("id") == template_id for t in D.get_templates())

    def save_template(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            raise ValueError("模板数据必须是 JSON 对象")
        tid = str(payload.get("id") or "")
        if tid and self._is_builtin_template(tid):
            raise ValueError("内置模板只读，请另存为新模板")
        return self.store.save_custom_template(payload)

    def update_template(self, template_id: str, payload: dict) -> dict:
        if self._is_builtin_template(template_id):
            raise ValueError("内置模板只读")
        return self.store.update_custom_template(template_id, payload or {})

    def delete_template(self, template_id: str) -> bool:
        if self._is_builtin_template(template_id):
            raise ValueError("内置模板只读，不能删除")
        return self.store.delete_custom_template(template_id)

    def simulated_preview_png(self, device_id: str, scale: int = 3,
                              overrides: Optional[dict] = None,
                              layout: Optional[dict] = None) -> bytes:
        """Render what the panel would show, including orientation/mirror/flip/brightness."""
        if device_id:
            ds = dict(self.store.get_device_settings(device_id))
        else:
            ds = copy.deepcopy(D.DEFAULT_DEVICE_SETTINGS)
        if overrides:
            for k in ("flip", "orientation", "mirror_h", "mirror_v", "brightness"):
                if k in overrides and overrides[k] is not None:
                    ds[k] = overrides[k]
        try:
            ds["flip"] = 1 if int(bool(ds.get("flip"))) else 0
        except Exception:
            ds["flip"] = 0
        if ds.get("orientation") not in ("landscape", "portrait"):
            ds["orientation"] = "landscape"
        if layout is None:
            page = None
            if device_id:
                with self.devices_lock:
                    h = self.devices.get(device_id)
                if h is not None:
                    page, _ = self._current_page(h, ds)
                if page is None and ds.get("active_page"):
                    page = self.store.get_page(ds["active_page"])
            layout = self.store.get_layout(page["layout"]) if page else None
        if layout is None:
            layout = self.store.get_layout("overview") or copy.deepcopy(D.L_OVERVIEW)
        img = R.RENDERER.render(layout, self.metrics.snapshot(), media_lookup=self._media_lookup)
        out = self._transform_for(img, ds)
        out = R.apply_brightness(out, self._effective_brightness(ds, self.store.get_settings()))
        if ds.get("flip"):
            out = out.transpose(Image.ROTATE_180)
        out = R.quantize_rgb565(out)
        if scale != 1:
            out = out.resize((out.width * scale, out.height * scale), Image.NEAREST)
        buf = io.BytesIO()
        out.save(buf, format="PNG")
        return buf.getvalue()

    def device_preview_png(self, device_id: str, scale: int = 4) -> Optional[bytes]:
        with self.devices_lock:
            h = self.devices.get(device_id)
        if h is None:
            return None
        img = h.last_image
        if img is None:
            ds = self.store.get_device_settings(device_id)
            cur, _ = self._current_page(h, ds)
            layout = self.store.get_layout(cur["layout"]) if cur else None
            if layout is None:
                return None
            img = R.RENDERER.render(layout, self.metrics.snapshot(),
                                    media_lookup=self._media_lookup)
            img = R.quantize_rgb565(self._transform_for(img, ds))
        if scale != 1:
            img = img.resize((img.width * scale, img.height * scale), Image.NEAREST)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    # ------------------------------------------------------------------
    # flash slots (offline content)
    # ------------------------------------------------------------------
    def flash_directory(self, device_id: str) -> list[dict]:
        with self.devices_lock:
            h = self.devices.get(device_id)
        if h is None:
            raise KeyError(device_id)
        raw = h.device.read_flash_bytes(p.FLASH_DIR_ADDR, 128)
        out = []
        for i in range(0, len(raw), 32):
            chunk = raw[i:i + 32]
            if len(chunk) < 32 or all(b == 0xFF for b in chunk):
                continue
            out.append({
                "index": i // 32,
                "flags": (chunk[0] << 8) | chunk[1],
                "interval_ms": (chunk[4] << 8) | chunk[5],
                "frames": (chunk[6] << 8) | chunk[7],
                "start_page": (chunk[8] << 16) | (chunk[9] << 8) | chunk[10],
                "width": (chunk[20] << 8) | chunk[21],
                "height": (chunk[22] << 8) | chunk[23],
                "raw": chunk.hex(),
            })
        return out

    def flash_info(self, device_id: str) -> dict:
        with self.devices_lock:
            h = self.devices.get(device_id)
        if h is None:
            raise KeyError(device_id)
        info = {
            "partitions": p.FLASH_PARTITIONS,
            "page_size": p.FLASH_PAGE_SIZE,
            "flash_size": p.FLASH_SIZE,
            "flash_name": h.device.info.get("flash_name"),
        }
        try:
            info["directory"] = self.flash_directory(device_id)
        except Exception as exc:
            info["directory_error"] = str(exc)
        return info

    def _flash_guard(self, h: DeviceHandle, name: str) -> None:
        """Pause playback/rendering and mark the device busy for a flash operation."""
        if h.flash_job and h.flash_job.get("active"):
            raise RuntimeError("已有烧录任务进行中")
        self._stop_playback(h)
        h.flash_job = {"active": True, "slot": "region", "media_name": name,
                       "media_id": None, "progress": 0, "message": "准备中",
                       "error": None, "started": time.time()}

    def read_flash_region(self, device_id: str, page: int, pages: int) -> bytes:
        """Read raw flash bytes for ``pages`` pages starting at ``page``."""
        with self.devices_lock:
            h = self.devices.get(device_id)
        if h is None:
            raise KeyError(device_id)
        page = max(0, int(page))
        pages = max(1, min(3600, int(pages)))
        if page + pages > p.FLASH_PAGES:
            raise ValueError("超出 Flash 范围")
        self._flash_guard(h, f"备份页 {page}–{page + pages - 1}")
        try:
            h.flash_job["message"] = f"读取 {pages} 页"
            out = h.device.read_flash_bytes(page * p.FLASH_PAGE_SIZE, pages * p.FLASH_PAGE_SIZE)
            h.flash_job["progress"] = 100
            h.flash_job["message"] = "读取完成"
            return out
        finally:
            h.flash_job["active"] = False
            h.flash_job["message"] = h.flash_job.get("message") or "读取结束"
            h.dirty.set()

    def write_flash_region(self, device_id: str, page: int, data: bytes) -> dict:
        """Erase + write raw flash bytes (256-byte page aligned)."""
        with self.devices_lock:
            h = self.devices.get(device_id)
        if h is None:
            raise KeyError(device_id)
        page = max(0, int(page))
        if not data:
            raise ValueError("数据为空")
        if len(data) % p.FLASH_PAGE_SIZE:
            data = data + b"\xff" * (p.FLASH_PAGE_SIZE - len(data) % p.FLASH_PAGE_SIZE)
        pages = len(data) // p.FLASH_PAGE_SIZE
        if page + pages > p.FLASH_PAGES:
            raise ValueError("超出 Flash 范围")
        self._flash_guard(h, f"恢复页 {page}–{page + pages - 1}")
        try:
            job = h.flash_job
            job["message"] = f"擦除 {page}–{page + pages - 1}"
            h.device.erase_flash(page, pages)
            for i in range(pages):
                chunk = data[i * p.FLASH_PAGE_SIZE:(i + 1) * p.FLASH_PAGE_SIZE]
                h.device.write_flash_page(page + i, chunk)
                if i % 5 == 0 or i == pages - 1:
                    job["progress"] = round((i + 1) * 100.0 / pages, 1)
                    job["message"] = f"写入 {i + 1}/{pages} 页"
            job["progress"] = 100
            job["message"] = "写入完成"
            return {"pages": pages, "bytes": len(data)}
        finally:
            h.flash_job["active"] = False
            h.dirty.set()

    def start_flash_job(self, device_id: str, slot: str, media_id: str) -> dict:
        with self.devices_lock:
            h = self.devices.get(device_id)
        if h is None:
            raise KeyError(device_id)
        if slot not in ("offline_still", "anim"):
            raise ValueError("slot 只能是 offline_still / anim")
        entry = self.store.get_media(media_id)
        if entry is None:
            raise ValueError("media 不存在")
        if h.flash_job and h.flash_job.get("active"):
            raise RuntimeError("已有烧录任务进行中")
        self._stop_playback(h)
        h.flash_job = {"active": True, "slot": slot, "media_id": media_id, "media_name": entry.get("name"),
                       "progress": 0, "message": "准备中", "error": None, "started": time.time()}
        t = threading.Thread(target=self._flash_worker, args=(h, slot, entry),
                             name=f"flash-{h.id}", daemon=True)
        t.start()
        return h.flash_job

    def _flash_worker(self, h: DeviceHandle, slot: str, entry: dict) -> None:
        job = h.flash_job
        dev = h.device
        try:
            if slot == "offline_still":
                frames = [self._media_frame_rgb565(entry, (p.WIDTH, p.HEIGHT), fit="contain")]
                start_page, pages_per_frame = 3826, 100
                job["message"] = "擦除 3826–3925 页"
                dev.erase_flash(start_page, pages_per_frame)
                self._write_frames_to_flash(h, dev, frames, start_page, pages_per_frame, job)
            else:
                frames = self._extract_36_frames(entry)
                job["message"] = "擦除 0–3599 页（36 帧）"
                dev.erase_flash(0, 3600)
                self._write_frames_to_flash(h, dev, frames, 0, 100, job)
            job["progress"] = 100
            job["message"] = "烧录完成"
            log.info("flash job completed on %s: %s (%s)", h.id, slot, entry.get("name"))
        except Exception as exc:
            job["error"] = str(exc)
            job["message"] = "烧录失败"
            log.warning("flash job failed on %s: %s", h.id, exc)
        finally:
            job["active"] = False
            h.dirty.set()

    def _write_frames_to_flash(self, h: DeviceHandle, dev, frames: list[bytes],
                               start_page: int, pages_per_frame: int, job: dict) -> None:
        total_pages = len(frames) * pages_per_frame
        done = 0
        for fi, fbytes in enumerate(frames):
            assert len(fbytes) == pages_per_frame * 256, (len(fbytes), pages_per_frame)
            for pi in range(pages_per_frame):
                if not h.alive:
                    raise RuntimeError("设备已断开")
                page = start_page + fi * pages_per_frame + pi
                chunk = fbytes[pi * 256:(pi + 1) * 256]
                dev.write_flash_page(page, chunk)
                done += 1
                if done % 5 == 0 or done == total_pages:
                    job["progress"] = round(done * 100.0 / total_pages, 1)
                    job["message"] = f"写入第 {fi + 1}/{len(frames)} 帧  {done}/{total_pages} 页"

    def _media_frame_rgb565(self, entry: dict, size=(p.WIDTH, p.HEIGHT), fit="contain") -> bytes:
        img = self.library.open_image(entry["id"])
        if img is None:
            raise RuntimeError("无法读取图片")
        img = md.fit_image(img, size[0], size[1], fit)
        arr = p.rgb888_to_rgb565(np.asarray(img))
        return arr.astype(">u2").tobytes()

    def _extract_36_frames(self, entry: dict) -> list[bytes]:
        w, h = p.WIDTH, p.HEIGHT
        frames: list[bytes] = []
        if entry.get("type") == "video":
            ff = md.ffmpeg_path()
            if not ff:
                raise RuntimeError("未安装 ffmpeg")
            path = self.library.path(entry)
            cmd = [ff, "-v", "error", "-i", path,
                   "-vf", f"fps=10,scale={w}:{h}:force_original_aspect_ratio=decrease,"
                          f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black",
                   "-frames:v", "36", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
            r = subprocess.run(cmd, capture_output=True, timeout=120)
            if r.returncode != 0:
                raise RuntimeError("ffmpeg 抽帧失败")
            size = w * h * 3
            data = r.stdout
            for i in range(0, len(data) - size + 1, size):
                arr = np.frombuffer(data[i:i + size], dtype=np.uint8).reshape(h, w, 3)
                frames.append(p.rgb888_to_rgb565(arr).astype(">u2").tobytes())
        elif entry.get("type") == "gif":
            path = self.library.path(entry)
            with Image.open(path) as im:
                n = getattr(im, "n_frames", 1)
                picks = [int(round(i * (n - 1) / 35)) if n > 1 else 0 for i in range(36)]
                for pidx in picks:
                    im.seek(pidx)
                    img = md.fit_image(im.convert("RGB"), w, h, "contain")
                    arr = p.rgb888_to_rgb565(np.asarray(img))
                    frames.append(arr.astype(">u2").tobytes())
        else:
            fb = self._media_frame_rgb565(entry, (w, h), "contain")
            frames = [fb] * 36
        while len(frames) < 36:
            frames.append(frames[-1] if frames else bytes(w * h * 2))
        return frames[:36]

    # ------------------------------------------------------------------
    # snapshots for API
    # ------------------------------------------------------------------
    def device_summary(self, h: DeviceHandle) -> dict:
        dev = h.device
        ds = self.store.get_device_settings(h.id)
        info = dict(getattr(dev, "info", {}) or {})
        now = time.time()
        return {
            "id": h.id,
            "name": h.name,
            "port": dev.port,
            "kind": dev.kind,
            "connected": bool(dev.connected),
            "info": info,
            "settings": ds,
            "stats": {
                "frames": h.frames_sent,
                "last_frame_age": round(now - h.last_frame_time, 1) if h.last_frame_time else None,
                "last_frame_ms": h.last_frame_ms,
                "last_frame_bytes": h.last_frame_bytes,
                "tx_bytes": getattr(dev, "tx_bytes", 0),
                "errors": h.error_count,
                "last_error": h.last_error,
                "connected_since": h.connected_since,
                "page_since": h.page_since,
            },
            "playback": self.playback_state(h),
            "flash_job": copy.deepcopy(h.flash_job) if h.flash_job else None,
            "touch": {
                "last_event": h.last_touch_event,
                "last_time": h.last_touch_time,
                "adc_idle": getattr(dev, "adc_idle", None),
                "adc_threshold": getattr(dev, "adc_threshold", None),
            },
            "has_frame": h.last_image is not None,
        }

    def state(self) -> dict:
        with self.devices_lock:
            handles = list(self.devices.values())
        devices = [self.device_summary(h) for h in handles if h.alive]
        snap = self.store.snapshot()
        return {
            "app": {"name": APP_NAME, "version": __version__, "time": time.time(),
                    "started": self.started_at, "sim": self.sim_mode,
                    "data_dir": self.data_dir, "serial_enabled": self.serial_enabled,
                    "max_upload_mb": md.max_upload_bytes() // (1024 * 1024)},
            "devices": devices,
            "pages": snap["pages"],
            "layouts": snap["layouts"],
            "settings": snap["settings"],
            "media": snap["media"],
            "playlists": snap.get("playlists", self.store.list_playlists()),
            "touch_actions": TOUCH_ACTIONS,
        }

    def device_detail(self, device_id: str) -> dict:
        with self.devices_lock:
            h = self.devices.get(device_id)
        if h is None:
            raise KeyError(device_id)
        out = self.device_summary(h)
        out["sfr"] = copy.deepcopy(getattr(h.device, "sfr", []))
        return out

    def logs(self, lines: int = 200) -> list[str]:
        path = os.path.join(self.data_dir, "msu2-web.log")
        if not os.path.exists(path):
            return []
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                content = f.readlines()
            return [ln.rstrip("\n") for ln in content[-max(1, min(2000, lines)):]]
        except Exception:
            return []

    def add_sim_device(self) -> bool:
        with self.devices_lock:
            if any(h.device.kind == "sim" for h in self.devices.values()):
                return False
            dev = dv.SimulatedDevice("sim")
            dev.open()
            h = DeviceHandle("sim", dev, "模拟屏")
            self.devices["sim"] = h
            self._start_worker(h)
            return True

    def sim_touch(self, gesture: str = "click") -> None:
        """Simulate a touch button press on the simulated device."""
        with self.devices_lock:
            h = self.devices.get("sim")
        if h is None:
            return
        press = getattr(h.device, "press_touch", None)
        if gesture == "long":
            press(0.8) if press else None
        elif gesture == "double":
            press(0.1) if press else None
        else:
            press(0.15) if press else None
