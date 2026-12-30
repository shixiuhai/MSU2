"""Media library (images / GIF / video) and frame sources for playback."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from typing import Iterator, Optional

from PIL import Image, ImageOps, ImageSequence

from msu2_web import protocol as p
from msu2_web.metrics import human_bytes

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".ico", ".tif", ".tiff"}
VIDEO_EXTS = {".mp4", ".webm", ".mkv", ".avi", ".mov", ".m4v", ".flv", ".ts", ".mpg", ".mpeg"}
MAX_UPLOAD = 512 * 1024 * 1024


class MediaError(Exception):
    pass


def ffmpeg_path() -> Optional[str]:
    return shutil.which("ffmpeg")


def ffprobe_path() -> Optional[str]:
    return shutil.which("ffprobe")


def probe_video(path: str) -> dict:
    """Return {duration, width, height, fps} using ffprobe when available."""
    out = {"duration": None, "width": None, "height": None, "fps": None}
    ff = ffprobe_path()
    if not ff:
        return out
    try:
        r = subprocess.run(
            [ff, "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height,r_frame_rate:format=duration",
             "-of", "json", path],
            capture_output=True, text=True, timeout=10)
        data = json.loads(r.stdout or "{}")
        st = (data.get("streams") or [{}])[0]
        out["width"] = st.get("width")
        out["height"] = st.get("height")
        rate = st.get("r_frame_rate") or ""
        if "/" in str(rate):
            a, b = str(rate).split("/", 1)
            try:
                if float(b) > 0:
                    out["fps"] = round(float(a) / float(b), 2)
            except Exception:
                pass
        dur = (data.get("format") or {}).get("duration")
        if dur is not None:
            try:
                out["duration"] = round(float(dur), 2)
            except Exception:
                pass
    except Exception:
        pass
    return out


def fit_image(img: Image.Image, w: int, h: int, fit: str = "contain",
              bg=(0, 0, 0)) -> Image.Image:
    img = img.convert("RGB")
    if fit == "stretch":
        return img.resize((w, h), Image.LANCZOS)
    if fit == "cover":
        scale = max(w / img.width, h / img.height)
        nw, nh = max(w, int(round(img.width * scale))), max(h, int(round(img.height * scale)))
        res = img.resize((nw, nh), Image.LANCZOS)
        left, top = (nw - w) // 2, (nh - h) // 2
        return res.crop((left, top, left + w, top + h))
    scale = min(w / img.width, h / img.height)
    nw, nh = max(1, int(round(img.width * scale))), max(1, int(round(img.height * scale)))
    res = img.resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("RGB", (w, h), bg)
    canvas.paste(res, ((w - nw) // 2, (h - nh) // 2))
    return canvas


class MediaLibrary:
    def __init__(self, store):
        self.store = store
        self.media_dir = store.media_dir

    # ------------------------------------------------------------------
    def detect_type(self, filename: str) -> Optional[str]:
        ext = os.path.splitext(filename)[1].lower()
        if ext == ".gif":
            return "gif"
        if ext in IMAGE_EXTS:
            return "image"
        if ext in VIDEO_EXTS:
            return "video"
        return None

    def save_upload(self, filename: str, data: bytes) -> dict:
        if len(data) > MAX_UPLOAD:
            raise MediaError("文件过大")
        mtype = self.detect_type(filename)
        if mtype is None:
            raise MediaError("不支持的文件类型")
        name = os.path.basename(filename or "upload")
        ext = os.path.splitext(name)[1].lower() or ".bin"
        mid = uuid.uuid4().hex[:10]
        fname = f"{mid}{ext}"
        path = os.path.join(self.media_dir, fname)
        os.makedirs(self.media_dir, exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        entry = {
            "id": mid, "name": name, "type": mtype, "file": fname,
            "size": len(data), "created": time.time(),
        }
        try:
            if mtype in ("image", "gif"):
                with Image.open(path) as im:
                    entry["width"], entry["height"] = im.size
                    if mtype == "gif":
                        entry["frames"] = getattr(im, "n_frames", 1)
                        dur = 0.0
                        for i in range(min(getattr(im, "n_frames", 1), 200)):
                            im.seek(i)
                            dur += float(im.info.get("duration", 80) or 80) / 1000.0
                        entry["duration"] = round(dur, 2)
            else:
                info = probe_video(path)
                entry.update({k: v for k, v in info.items() if v is not None})
        except Exception:
            pass
        try:
            return self.store.add_media(entry)
        except Exception:
            pass
        self.store.add_media(entry)
        return entry

    def path(self, entry: dict) -> str:
        return os.path.join(self.media_dir, entry.get("file", ""))

    def open_image(self, media_id: str) -> Optional[Image.Image]:
        entry = self.store.get_media(media_id)
        if not entry:
            return None
        try:
            im = Image.open(self.path(entry))
            im.seek(0)
            return im.convert("RGB")
        except Exception:
            return None

    def thumbnail(self, entry: dict, size=(160, 80)) -> bytes:
        path = self.path(entry)
        if not os.path.exists(path):
            raise MediaError("文件不存在")
        if entry.get("type") == "video":
            ff = ffmpeg_path()
            if not ff:
                raise MediaError("未安装 ffmpeg，无法生成视频缩略图")
            cmd = [ff, "-v", "error", "-ss", "0.5", "-i", path, "-frames:v", "1",
                   "-vf", f"scale={size[0]}:{size[1]}:force_original_aspect_ratio=decrease,"
                          f"pad={size[0]}:{size[1]}:(ow-iw)/2:(oh-ih)/2:black",
                   "-f", "image2pipe", "-vcodec", "png", "-"]
            r = subprocess.run(cmd, capture_output=True, timeout=15)
            if r.returncode == 0 and r.stdout:
                return r.stdout
            raise MediaError("视频缩略图生成失败")
        with Image.open(path) as im:
            im.seek(0)
            thumb = fit_image(im.convert("RGB"), size[0], size[1], "contain")
        buf = io.BytesIO()
        thumb.save(buf, format="PNG")
        return buf.getvalue()

    def delete(self, media_id: str) -> bool:
        return self.store.remove_media(media_id) is not None


# ---------------------------------------------------------------------------
# playback frame sources
# ---------------------------------------------------------------------------

class Playback:
    """Iterates display frames (PIL RGB at canvas size) with timing feedback.

    ``frames()`` yields ``(image, delay_seconds)``.  The caller sends the
    image and then sleeps up to ``delay`` (interruptibly).  For videos the
    delay is ``1 / fps`` and ffmpeg already paces the stream.
    """

    def __init__(self, library: MediaLibrary, request: dict, canvas_size=(p.WIDTH, p.HEIGHT)):
        self.library = library
        self.request = request
        self.W, self.H = int(canvas_size[0]), int(canvas_size[1])
        self.kind = request.get("kind", "image")
        self.fit = request.get("fit", "contain")
        self.loop = bool(request.get("loop", True))
        self.fps = max(1, min(30, int(request.get("fps", 12))))
        self.interval = max(0.3, min(3600.0, float(request.get("interval", 3.0))))
        self.media_ids = request.get("media_ids") or ([request["media_id"]] if request.get("media_id") else [])
        self.title = request.get("title") or self.kind
        self.index = 0
        self.frames_sent = 0
        self.started = time.time()
        self._proc: Optional[subprocess.Popen] = None
        self._closed = False
        self.lock = threading.Lock()
        self.error: Optional[str] = None

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        self._closed = True
        with self.lock:
            proc = self._proc
            self._proc = None
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass
            try:
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    @property
    def closed(self) -> bool:
        return self._closed

    # -- helpers -----------------------------------------------------------
    def _entries_for_slideshow(self) -> list[dict]:
        out = []
        for mid in self.media_ids:
            e = self.library.store.get_media(mid)
            if e:
                out.append(e)
        return out

    def _fitted_from_file(self, entry: dict) -> Optional[Image.Image]:
        try:
            with Image.open(self.library.path(entry)) as im:
                im.seek(0)
                return fit_image(im.convert("RGB"), self.W, self.H, self.fit)
        except Exception as exc:
            self.error = str(exc)
            return None

    def _image_frames(self, entry: dict) -> Iterator[tuple[Image.Image, float]]:
        img = self._fitted_from_file(entry)
        if img is None:
            return
        while not self._closed:
            yield img, max(self.interval, 1.0)
            if not self.loop:
                break

    def _gif_frames(self, entry: dict) -> Iterator[tuple[Image.Image, float]]:
        path = self.library.path(entry)
        while not self._closed:
            try:
                im = Image.open(path)
            except Exception as exc:
                self.error = str(exc)
                return
            try:
                while not self._closed:
                    try:
                        dur = float(im.info.get("duration", 80) or 80) / 1000.0
                    except Exception:
                        dur = 0.08
                    frame = fit_image(im.convert("RGB"), self.W, self.H, self.fit)
                    yield frame, max(0.02, min(dur, 2.0))
                    try:
                        im.seek(im.tell() + 1)
                    except EOFError:
                        break
            finally:
                try:
                    im.close()
                except Exception:
                    pass
            if not self.loop:
                break

    def _video_frames(self, entry: dict) -> Iterator[tuple[Image.Image, float]]:
        ff = ffmpeg_path()
        if not ff:
            self.error = "未安装 ffmpeg"
            return
        path = self.library.path(entry)
        if self.fit == "cover":
            vf = f"fps={self.fps},scale={self.W}:{self.H}:force_original_aspect_ratio=increase,crop={self.W}:{self.H}"
        elif self.fit == "stretch":
            vf = f"fps={self.fps},scale={self.W}:{self.H}"
        else:
            vf = (f"fps={self.fps},scale={self.W}:{self.H}:force_original_aspect_ratio=decrease,"
                  f"pad={self.W}:{self.H}:(ow-iw)/2:(oh-ih)/2:black")
        cmd = [ff, "-v", "error", "-i", path, "-vf", vf, "-f", "rawvideo",
               "-pix_fmt", "rgb24", "-"]
        frame_size = self.W * self.H * 3
        delay = 1.0 / self.fps
        loops = 0
        while not self._closed and (loops == 0 or self.loop):
            loops += 1
            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        bufsize=frame_size * 2)
            except Exception as exc:
                self.error = str(exc)
                return
            with self.lock:
                self._proc = proc
            try:
                while not self._closed:
                    data = proc.stdout.read(frame_size)
                    if not data or len(data) < frame_size:
                        break
                    img = Image.frombytes("RGB", (self.W, self.H), data)
                    yield img, delay
            finally:
                try:
                    if proc.stdout:
                        proc.stdout.close()
                except Exception:
                    pass
                try:
                    proc.terminate()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=1.0)
                except Exception:
                    pass
                with self.lock:
                    if self._proc is proc:
                        self._proc = None

    def _slideshow_frames(self) -> Iterator[tuple[Image.Image, float]]:
        entries = self._entries_for_slideshow()
        if not entries:
            return
        while not self._closed:
            for e in entries:
                if self._closed:
                    return
                if e.get("type") == "gif":
                    yield from self._gif_frames_once(e)
                else:
                    img = self._fitted_from_file(e)
                    if img is None:
                        continue
                    t_end = time.monotonic() + self.interval
                    while time.monotonic() < t_end and not self._closed:
                        yield img, 0.12
            if not self.loop:
                break

    def _gif_frames_once(self, entry: dict) -> Iterator[tuple[Image.Image, float]]:
        path = self.library.path(entry)
        try:
            im = Image.open(path)
        except Exception:
            return
        try:
            while not self._closed:
                try:
                    dur = float(im.info.get("duration", 80) or 80) / 1000.0
                except Exception:
                    dur = 0.08
                yield fit_image(im.convert("RGB"), self.W, self.H, self.fit), max(0.02, dur)
                try:
                    im.seek(im.tell() + 1)
                except EOFError:
                    break
        finally:
            try:
                im.close()
            except Exception:
                pass

    # -- public ------------------------------------------------------------
    def frames(self) -> Iterator[tuple[Image.Image, float]]:
        if self.kind == "slideshow":
            yield from self._slideshow_frames()
            return
        if not self.media_ids:
            self.error = "没有选择媒体"
            return
        entry = self.library.store.get_media(self.media_ids[0])
        if not entry:
            self.error = "媒体不存在"
            return
        self.title = entry.get("name") or self.kind
        if entry.get("type") == "gif":
            yield from self._gif_frames(entry)
        elif entry.get("type") == "video":
            yield from self._video_frames(entry)
        else:
            yield from self._image_frames(entry)
