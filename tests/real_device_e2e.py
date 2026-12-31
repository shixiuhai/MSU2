#!/usr/bin/env python3
"""Comprehensive live-service test against a real MSU2 device.

Drives the running msu2-web HTTP API (default http://127.0.0.1:8095) and checks
the real screen's frames, settings, media playback, flash backup/burn/restore
and recovery.  Everything created here is cleaned up and device settings are
restored; the offline-still flash region is backed up before the burn test and
restored byte-for-byte afterwards.

    python3 tests/real_device_e2e.py [base_url]
"""

import base64
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

from PIL import Image

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8095").rstrip("/")
OUT_DIR = "/tmp/msu2-real"
os.makedirs(OUT_DIR, exist_ok=True)

passed, failed = [], []


def log(msg):
    print(msg, flush=True)


def check(name, cond, detail=""):
    if cond:
        passed.append(name)
        log(f"  PASS  {name}" + (f"  [{detail}]" if detail else ""))
    else:
        failed.append(f"{name}: {detail}")
        log(f"  FAIL  {name}  -> {detail}")


def http(path, method="GET", json_body=None, raw=None, headers=None):
    h = dict(headers or {})
    data = None
    if json_body is not None:
        data = json.dumps(json_body).encode()
        h["Content-Type"] = "application/json"
    elif raw is not None:
        data = raw
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            body = r.read()
            ct = r.headers.get("content-type", "")
            if "application/json" in ct:
                return r.status, json.loads(body), r.headers
            return r.status, body, r.headers
    except urllib.error.HTTPError as e:
        body = e.read()
        try:
            return e.code, json.loads(body), e.headers
        except Exception:
            return e.code, body, e.headers


def get_state():
    return http("/api/state")[1]


def get_dev():
    st = get_state()
    return st["devices"][0] if st.get("devices") else None


def until(fn, timeout=8.0, interval=0.15):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            v = fn()
            if v:
                return v
        except Exception as exc:  # noqa: BLE001
            last = exc
        time.sleep(interval)
    return None


def preview_png(dev_id, scale=4):
    _, data, _ = http(f"/api/devices/{dev_id}/preview.png?scale={scale}&t={time.time()}")
    return Image.open(io.BytesIO(data)).convert("RGB")


def simulated_png(dev_id, **params):
    q = "&".join(f"{k}={v}" for k, v in params.items())
    _, data, _ = http(f"/api/devices/{dev_id}/simulated.png?scale=4&t={time.time()}&{q}")
    return Image.open(io.BytesIO(data)).convert("RGB")


def upload_file(filename, data):
    boundary = "----msu2testboundary"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    status, res, _ = http("/api/media", method="POST", raw=body,
                          headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    if status != 200:
        raise RuntimeError(f"upload failed {status}: {res}")
    return res["media"]


def make_fixtures():
    d = "/tmp/msu2-real-src"
    os.makedirs(d, exist_ok=True)
    # solid magenta PNG (easy to verify in RGB565 flash: 0xF81F)
    png_path = os.path.join(d, "real-magenta.png")
    Image.new("RGB", (160, 80), (255, 0, 255)).save(png_path)
    # gradient PNG for image playback
    grad = Image.new("RGB", (160, 80))
    for x in range(160):
        for y in range(80):
            grad.putpixel((x, y), (x * 255 // 159, y * 255 // 79, 128))
    grad_path = os.path.join(d, "real-grad.png")
    grad.save(grad_path)
    gif_path = os.path.join(d, "real-anim.gif")
    mp4_path = os.path.join(d, "real-video.mp4")
    have_ff = bool(shutil.which("ffmpeg"))
    if have_ff:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                        "testsrc=size=160x80:rate=12:duration=2", "-pix_fmt", "yuv420p", mp4_path], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                        "testsrc=size=80x40:rate=10:duration=1", "-vf", "fps=10", gif_path], check=True)
    return {"png": png_path, "grad": grad_path, "gif": gif_path, "mp4": mp4_path, "ffmpeg": have_ff}


def main():
    if not shutil.which("ffmpeg"):
        log("WARN: ffmpeg missing, video tests will be skipped")

    st = get_state()
    dev = get_dev()
    if not dev or not dev.get("connected"):
        log("No connected device; aborting")
        sys.exit(2)
    dev_id = dev["id"]
    log(f"device: {dev_id} port={dev['port']} firmware={dev['info'].get('msn_version')} "
        f"{dev['info'].get('lcd_width')}x{dev['info'].get('lcd_height')} flash={dev['info'].get('flash_name')}")

    orig_settings = dict(st["settings"])
    orig_dev = dict(dev["settings"])
    created_layouts, created_pages, created_media = [], [], []
    backup_still = None
    ok_restore = True

    def cleanup():
        for mid in created_media:
            http(f"/api/media/{mid}", "DELETE")
        for pid in created_pages:
            http(f"/api/pages/{pid}", "DELETE")
        for lid in created_layouts:
            http(f"/api/layouts/{lid}?permanent=1", "DELETE")
        http(f"/api/devices/{dev_id}/settings", "POST", json_body={
            "flip": orig_dev.get("flip", 0), "orientation": orig_dev.get("orientation", "landscape"),
            "mirror_h": orig_dev.get("mirror_h", False), "mirror_v": orig_dev.get("mirror_v", False),
            "brightness": orig_dev.get("brightness", 100), "touch": orig_dev.get("touch", {}),
        })
        http(f"/api/devices/{dev_id}/page", "POST", json_body={"page_id": "overview"})
        http("/api/settings", "POST", json_body={
            "refresh_interval": orig_settings.get("refresh_interval", 1.0),
            "rotation_enabled": orig_settings.get("rotation_enabled", True),
            "rotation_interval": orig_settings.get("rotation_interval", 5.0),
            "brightness": orig_settings.get("brightness", 100),
            "anti_burn": orig_settings.get("anti_burn", False),
        })

    try:
        # ----------------------------------------------------------------
        log("\n== 1. 状态与握手 ==")
        check("device connected & identity", dev["connected"] and dev["info"]["lcd_width"] == 160
              and dev["info"]["lcd_height"] == 80 and "P25D80" in dev["info"].get("flash_name", ""),
              f"{dev['info']}")
        check("framing works on real device", (dev["stats"]["frames"] or 0) >= 1,
              f"frames={dev['stats']['frames']} last={dev['stats']['last_frame_ms']}ms "
              f"{dev['stats']['last_frame_bytes']}B")

        # stop page rotation and reset display transforms/anti-burn for deterministic assertions
        # (earlier manual/UI use may have left flip or anti-burn on; cleanup restores these)
        http("/api/settings", "POST", json_body={"rotation_enabled": False, "anti_burn": False})
        http(f"/api/devices/{dev_id}/settings", "POST", json_body={
            "flip": 0, "mirror_h": False, "mirror_v": False, "orientation": "landscape",
            "brightness": 100})

        # ----------------------------------------------------------------
        log("\n== 2. 四个默认页面切换 + 真机画面 ==")
        hashes = {}
        for pid in ["overview", "process-cpu", "process-mem", "disk-net"]:
            before = (get_dev()["stats"]["frames"] or 0)
            status, res, _ = http(f"/api/devices/{dev_id}/page", "POST", json_body={"page_id": pid})
            ok = until(lambda: (get_dev()["stats"]["frames"] or 0) > before, 5)
            time.sleep(0.3)
            img = preview_png(dev_id)
            hashes[pid] = hashlib.sha1(img.tobytes()).hexdigest()
            img.save(os.path.join(OUT_DIR, f"page-{pid}.png"))
            check(f"page {pid} pushes a new 640x320 frame", ok and img.size == (640, 320),
                  f"size={img.size} frames={get_dev()['stats']['frames']}")
        check("four pages render distinct frames", len(set(hashes.values())) == 4)

        # ----------------------------------------------------------------
        log("\n== 3. 静态布局 + 模拟/真机画面一致性（翻转/镜像/竖屏/亮度） ==")
        static_layout = {
            "id": "real-static", "name": "real-static", "width": 160, "height": 80,
            "background": "#000000",
            "widgets": [
                {"id": "r1", "type": "rect", "x": 0, "y": 0, "w": 160, "h": 12, "color": "#204060"},
                {"id": "t1", "type": "text", "x": 6, "y": 18, "w": 148, "h": 20,
                 "text": "MSU2 STATIC OK", "font_size": 14, "color": "#ffffff", "align": "center"},
                {"id": "m1", "type": "metric", "x": 0, "y": 44, "w": 0, "h": 0, "metric": "cpu"},
            ],
        }
        static_layout["widgets"] = static_layout["widgets"][:2]
        status, res, _ = http("/api/layouts/real-static", "PUT", json_body=static_layout)
        created_layouts.append("real-static")
        check("create static layout", status == 200)
        status, res, _ = http("/api/pages", "POST", json_body={
            "name": "real-static-page", "layout": "real-static", "duration": 5, "enabled": True})
        created_pages.append(res["page"]["id"])
        http(f"/api/devices/{dev_id}/page", "POST", json_body={"page_id": res["page"]["id"]})

        def wait_preview_matches(timeout=6.0, **sim_params):
            """Wait until the device preview equals the simulated panel (USB frames are async)."""
            end = time.time() + timeout
            last_p = last_s = None
            while time.time() < end:
                last_p = preview_png(dev_id)
                last_s = simulated_png(dev_id, **sim_params)
                if _same(last_p, last_s):
                    break
                time.sleep(0.25)
            return last_p, last_s

        p0, s0 = wait_preview_matches(flip=0)
        check("device preview == simulated panel (flip=0)", _same(p0, s0),
              f"diff={_diff(p0, s0)}")
        p0.save(os.path.join(OUT_DIR, "static-normal.png"))

        http(f"/api/devices/{dev_id}/settings", "POST", json_body={"flip": 1})
        p1, s1 = wait_preview_matches(flip=1)
        check("flip=1: device preview == simulated (180°)", _same(p1, s1), f"diff={_diff(p1, s1)}")
        check("flip=1 preview is 180° rotation of flip=0", _same(_rot180(p0), p1), "")
        p1.save(os.path.join(OUT_DIR, "static-flip180.png"))
        http(f"/api/devices/{dev_id}/settings", "POST", json_body={"flip": 0})

        http(f"/api/devices/{dev_id}/settings", "POST", json_body={"mirror_h": True})
        pm, sm = wait_preview_matches(mirror_h=1)
        check("mirror_h: device preview == simulated mirrored", _same(pm, sm) and not _same(pm, p0),
              f"diff={_diff(pm, sm)}")
        http(f"/api/devices/{dev_id}/settings", "POST", json_body={"mirror_h": False})

        http(f"/api/devices/{dev_id}/settings", "POST", json_body={"brightness": 50})
        pd = None
        deadline = time.time() + 6
        while time.time() < deadline:
            pd = preview_png(dev_id)
            if _mean(pd) < _mean(p0) * 0.7:
                break
            time.sleep(0.25)
        check("brightness 50% darkens the device preview", _mean(pd) < _mean(p0) * 0.7,
              f"mean {_mean(p0):.1f} -> {_mean(pd):.1f}")
        http(f"/api/devices/{dev_id}/settings", "POST", json_body={"brightness": 100})
        # wait for brightness restore before the next step
        deadline = time.time() + 4
        while time.time() < deadline:
            time.sleep(0.25)
            if _mean(preview_png(dev_id)) >= _mean(p0) * 0.85:
                break

        # portrait layout (80x160) rendered + rotated to the native 160x80 panel
        portrait_layout = {
            "id": "real-static-portrait", "name": "real-static-portrait", "width": 80, "height": 160,
            "background": "#101010",
            "widgets": [
                {"id": "p1", "type": "rect", "x": 0, "y": 0, "w": 80, "h": 30, "color": "#00ff00"},
                {"id": "p2", "type": "text", "x": 2, "y": 60, "w": 76, "h": 24,
                 "text": "PORTRAIT", "font_size": 12, "color": "#ffffff", "align": "center"},
            ],
        }
        http("/api/layouts/real-static-portrait", "PUT", json_body=portrait_layout)
        created_layouts.append("real-static-portrait")
        status, res, _ = http("/api/pages", "POST", json_body={
            "name": "real-static-portrait-page", "layout": "real-static-portrait", "duration": 5, "enabled": True})
        created_pages.append(res["page"]["id"])
        http(f"/api/devices/{dev_id}/page", "POST", json_body={"page_id": res["page"]["id"]})
        # wait until the portrait frame replaces the previous static frame (USB ACK can occasionally be slow)
        prev_hash = hashlib.sha1(p0.tobytes()).hexdigest()
        pp, sp = None, None
        portrait_ok = False
        deadline = time.time() + 6
        while time.time() < deadline:
            pp = preview_png(dev_id)
            sp = simulated_png(dev_id)
            if (pp.size == (640, 320) and _same(pp, sp)
                    and hashlib.sha1(pp.tobytes()).hexdigest() != prev_hash):
                portrait_ok = True
                break
            time.sleep(0.25)
        check("portrait layout rotates to 160x80 and matches simulated", portrait_ok,
              f"size={pp.size} diff={_diff(pp, sp)}")
        pp.save(os.path.join(OUT_DIR, "static-portrait.png"))

        # anti-burn: static page keeps shifting between frames
        http(f"/api/devices/{dev_id}/page", "POST", json_body={"page_id": created_pages[0]})
        time.sleep(0.8)
        http("/api/settings", "POST", json_body={"anti_burn": True})
        time.sleep(0.3)
        a1 = preview_png(dev_id)
        time.sleep(1.3)
        a2 = preview_png(dev_id)
        check("anti-burn shifts static frame between refreshes", not _same(a1, a2), "")
        http("/api/settings", "POST", json_body={"anti_burn": False})
        http(f"/api/devices/{dev_id}/page", "POST", json_body={"page_id": "overview"})
        time.sleep(0.6)

        # ----------------------------------------------------------------
        log("\n== 4. 媒体播放（真机） ==")
        fx = make_fixtures()
        grad_bytes = open(fx["grad"], "rb").read()
        e_img = upload_file("real-grad.png", grad_bytes)
        created_media.append(e_img["id"])
        check("upload image", e_img["type"] == "image" and e_img["width"] == 160)

        # image play
        status, res, _ = http(f"/api/devices/{dev_id}/play", "POST", json_body={
            "media_id": e_img["id"], "fit": "stretch", "loop": True})
        ok = until(lambda: get_dev()["playback"].get("active") and get_dev()["playback"].get("kind") == "image", 5)
        time.sleep(0.6)
        pimg = preview_png(dev_id)
        # left edge should be dark (x=0 -> R=0), right edge bright red (x=159 -> R~255)
        lr = pimg.crop((0, 0, 4, pimg.height)).resize((1, 1)).getpixel((0, 0))[0]
        rr = pimg.crop((pimg.width - 4, 0, pimg.width, pimg.height)).resize((1, 1)).getpixel((0, 0))[0]
        check("image playback reaches the device frame", ok and rr > lr + 80, f"red {lr} -> {rr}")
        http(f"/api/devices/{dev_id}/playback", "POST", json_body={"action": "stop"})
        until(lambda: not get_dev()["playback"].get("active"), 4)

        # gif play
        gif_bytes = open(fx["gif"], "rb").read()
        e_gif = upload_file("real-anim.gif", gif_bytes)
        created_media.append(e_gif["id"])
        http(f"/api/devices/{dev_id}/play", "POST", json_body={"media_id": e_gif["id"], "fit": "contain", "loop": True})
        ok = until(lambda: (get_dev()["playback"].get("frames") or 0) >= 3, 8)
        check("gif playback advances frames", bool(ok), f"frames={get_dev()['playback'].get('frames')}")
        http(f"/api/devices/{dev_id}/playback", "POST", json_body={"action": "stop"})
        until(lambda: not get_dev()["playback"].get("active"), 4)

        # video play + fps measurement on real hardware
        gif_speed = None
        if fx["ffmpeg"]:
            mp4_bytes = open(fx["mp4"], "rb").read()
            e_vid = upload_file("real-video.mp4", mp4_bytes)
            created_media.append(e_vid["id"])
            check("upload video + probe", e_vid["type"] == "video" and abs((e_vid.get("duration") or 0) - 2.0) < 0.4,
                  f"duration={e_vid.get('duration')} {e_vid.get('width')}x{e_vid.get('height')}")
            speed = None
            http(f"/api/devices/{dev_id}/play", "POST", json_body={
                "media_id": e_vid["id"], "fit": "stretch", "loop": True, "fps": 12})
            ok = until(lambda: get_dev()["playback"].get("active") is True, 5)
            time.sleep(0.6)
            f0 = get_dev()["playback"].get("frames") or 0
            t0 = time.time()
            time.sleep(4.0)
            f1 = get_dev()["playback"].get("frames") or 0
            dt = time.time() - t0
            speed = (f1 - f0) / dt if dt > 0 else 0
            gif_speed = speed
            pb = get_dev()["playback"]
            check("video playback on real device", bool(ok) and f1 > f0 + 5,
                  f"{f1 - f0} frames in {dt:.1f}s = {speed:.1f} fps (target 12); position={pb.get('position')}")
            http(f"/api/devices/{dev_id}/playback", "POST", json_body={"action": "pause"})
            time.sleep(0.5)
            fp0 = get_dev()["playback"].get("frames") or 0
            time.sleep(0.8)
            fp1 = get_dev()["playback"].get("frames") or 0
            check("pause stops frame sending", get_dev()["playback"].get("paused") is True and fp1 == fp0,
                  f"{fp0}->{fp1}")
            http(f"/api/devices/{dev_id}/playback", "POST", json_body={"action": "resume"})
            time.sleep(0.8)
            check("resume continues frames", (get_dev()["playback"].get("frames") or 0) > fp1)
            http(f"/api/devices/{dev_id}/playback", "POST", json_body={"action": "stop"})
            until(lambda: not get_dev()["playback"].get("active"), 4)
        else:
            log("  (ffmpeg missing: skipping video)")

        # slideshow (image + gif)
        http(f"/api/devices/{dev_id}/play", "POST", json_body={
            "kind": "slideshow", "media_ids": [e_img["id"], e_gif["id"]], "interval": 1.0,
            "fit": "contain", "loop": True})
        ok = until(lambda: get_dev()["playback"].get("active") and get_dev()["playback"].get("kind") == "slideshow", 5)
        time.sleep(1.2)
        check("slideshow runs on real device", bool(ok) and get_dev()["playback"].get("active"),
              f"frames={get_dev()['playback'].get('frames')}")
        http(f"/api/devices/{dev_id}/playback", "POST", json_body={"action": "stop"})
        until(lambda: not get_dev()["playback"].get("active"), 4)

        # dashboard resumes automatically after playback
        before = get_dev()["stats"]["frames"] or 0
        ok = until(lambda: (get_dev()["stats"]["frames"] or 0) > before, 6)
        check("dashboard rendering resumes after playback", bool(ok))

        # ----------------------------------------------------------------
        log("\n== 5. SFR / 日志 / 重连 ==")
        status, res, _ = http(f"/api/devices/{dev_id}")
        sfr_names = [x["name"] for x in res["device"].get("sfr", [])]
        check("SFR table readable", "Lcd_X" in sfr_names and "MSN_UID" in sfr_names, str(sfr_names))
        status, res, _ = http("/api/logs?lines=50")
        check("logs available", len(res.get("lines", [])) > 0)
        before_frames = get_dev()["stats"]["frames"] or 0
        status, res, _ = http(f"/api/devices/{dev_id}/reconnect", "POST")
        ok = until(lambda: get_dev() and get_dev().get("connected") and (get_dev()["stats"]["frames"] or 0) > 0, 10)
        check("reconnect restores the device", status == 200 and bool(ok),
              f"id={get_dev().get('id') if get_dev() else None} frames={get_dev()['stats']['frames'] if get_dev() else 0}")
        dev_id = get_dev()["id"] if get_dev() else dev_id

        # ----------------------------------------------------------------
        log("\n== 6. Flash 离线槽位（备份 → 烧录 → 读回校验 → 恢复） ==")
        status, res, _ = http(f"/api/devices/{dev_id}/flash")
        directory = res["flash"].get("directory", [])
        check("flash directory parsed", len(directory) >= 3 and any(d["frames"] == 36 for d in directory),
              f"{len(directory)} entries")
        status, backup, _ = http(f"/api/devices/{dev_id}/flash/region?page=3826&pages=100")
        backup_still = backup if isinstance(backup, (bytes, bytearray)) else None
        check("backup offline still (100 pages = 25600 B)", status == 200 and backup_still is not None and len(backup_still) == 25600,
              f"len={len(backup_still) if backup_still else None}")
        if backup_still:
            with open(os.path.join(OUT_DIR, "offline-still-backup.bin"), "wb") as f:
                f.write(backup_still)
        # solid magenta image for the burn check
        mag = upload_file("real-magenta.png", open(fx["png"], "rb").read())
        created_media.append(mag["id"])
        status, res, _ = http(f"/api/devices/{dev_id}/flash/slot", "POST", json_body={
            "slot": "offline_still", "media_id": mag["id"]})
        ok = until(lambda: (get_dev().get("flash_job") or {}).get("active") is False and
                   (get_dev().get("flash_job") or {}).get("progress") == 100, 90, 0.3)
        job = get_dev().get("flash_job") or {}
        check("offline still burn completed", bool(ok) and not job.get("error"),
              f"progress={job.get('progress')} error={job.get('error')}")
        status, burned, _ = http(f"/api/devices/{dev_id}/flash/region?page=3826&pages=100")
        check("burned flash starts with magenta RGB565 0xF81F", isinstance(burned, (bytes, bytearray)) and burned[:2] == b"\xf8\x1f",
              f"head={bytes(burned[:8]).hex() if isinstance(burned, (bytes, bytearray)) else burned}")
        check("burned flash differs from backup", bytes(burned) != bytes(backup_still or b""))
        # restore the original offline picture byte-for-byte
        if backup_still:
            status, res, _ = http(f"/api/devices/{dev_id}/flash/region", "POST", json_body={
                "page": 3826, "data_b64": base64.b64encode(backup_still).decode()})
            status2, restored, _ = http(f"/api/devices/{dev_id}/flash/region?page=3826&pages=100")
            check("offline still restored byte-for-byte", status == 200 and bytes(restored) == bytes(backup_still),
                  f"sha {hashlib.sha1(bytes(restored)).hexdigest()[:12]} vs {hashlib.sha1(bytes(backup_still)).hexdigest()[:12]}")
            ok_restore = bytes(restored) == bytes(backup_still)

    finally:
        log("\n== cleanup ==")
        try:
            cleanup()
            log("  cleaned up created layouts/pages/media and restored settings")
        except Exception as exc:  # noqa: BLE001
            log(f"  cleanup error: {exc}")
        if not ok_restore:
            log("  WARNING: offline still flash region was NOT restored!")

    log("\n==========================================")
    log(f"REAL-DEVICE E2E: {len(passed)} passed, {len(failed)} failed")
    if failed:
        log("FAILED:")
        for f in failed:
            log("  - " + f)
        sys.exit(1)


def _arr(img):
    import numpy as np
    return np.asarray(img).astype("int16")


def _same(a, b):
    if a.size != b.size:
        return False
    diff = abs(_arr(a) - _arr(b))
    return int(diff.max()) <= 2 and float(diff.mean()) < 0.2


def _diff(a, b):
    if a.size != b.size:
        return "size-mismatch"
    return round(float(abs(_arr(a) - _arr(b)).mean()), 3)


def _mean(img):
    return float(_arr(img).mean())


def _rot180(img):
    return img.rotate(180)


if __name__ == "__main__":
    main()
