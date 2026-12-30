"""Persistent store: layouts, pages, settings, device settings, media index."""

from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import threading
import time
import uuid
from typing import Optional

from msu2_web import defaults as D

WIDGET_TYPES = {"metric", "text", "clock", "process", "sparkline", "bar", "gauge",
                "list", "marquee", "qr", "image", "rect"}
TEXT_FIELDS = {"metric", "label", "label_color", "color", "bar_color", "secondary",
               "secondary_label", "secondary_color", "format", "text", "align", "valign",
               "family", "sort", "header_text", "muted_color", "accent_color", "source",
               "lines", "media_id", "fit", "bgcolor", "track_color", "fill_color"}
BOOL_FIELDS = {"show_label", "show_value", "show_bar", "show_cores", "bold", "hidden",
               "header", "show_rank", "fill"}
INT_FIELDS = {"x", "y", "w", "h", "font_size", "top_n", "progress", "points", "line_width",
              "bar_height", "speed", "radius"}
FLOAT_FIELDS = {"min", "max", "bar_height", "speed"}


def _slug(value: str, fallback: str = "layout") -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", (value or "").strip().lower()).strip("-")
    return (s or fallback)[:48]


def atomic_write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def validate_widget(widget: dict, canvas_w: int, canvas_h: int, index: int) -> dict:
    if not isinstance(widget, dict):
        widget = {}
    wtype = widget.get("type") if widget.get("type") in WIDGET_TYPES else "text"
    out = dict(widget)
    out["type"] = wtype
    out["id"] = str(widget.get("id") or f"w{index}")
    def _int(key, default, lo, hi):
        try:
            v = int(round(float(widget.get(key, default))))
        except Exception:
            v = default
        return max(lo, min(hi, v))
    x = _int("x", 0, 0, max(0, canvas_w - 4))
    y = _int("y", 0, 0, max(0, canvas_h - 4))
    w = _int("w", min(40, canvas_w), 1, max(1, canvas_w - x))
    h = _int("h", min(12, canvas_h), 1, max(1, canvas_h - y))
    out.update({"x": x, "y": y, "w": w, "h": h})
    for key in INT_FIELDS - {"x", "y", "w", "h"}:
        if key in out:
            try:
                out[key] = int(round(float(out[key])))
            except Exception:
                out.pop(key, None)
    for key in FLOAT_FIELDS:
        if key in out:
            try:
                out[key] = float(out[key])
            except Exception:
                out.pop(key, None)
    for key in BOOL_FIELDS:
        if key in out:
            out[key] = bool(out[key])
    for key in TEXT_FIELDS:
        if key in out and out[key] is not None:
            out[key] = str(out[key])[:400]
    # keep arbitrary small JSON fields but drop giant blobs
    for k, v in list(out.items()):
        if k in TEXT_FIELDS or k in BOOL_FIELDS or k in INT_FIELDS or k in FLOAT_FIELDS:
            continue
        if isinstance(v, str):
            out[k] = v[:400]
        elif isinstance(v, (int, float, bool)) or v is None:
            continue
        elif isinstance(v, (list, dict)):
            try:
                if len(json.dumps(v)) > 4000:
                    out.pop(k, None)
            except Exception:
                out.pop(k, None)
        else:
            out.pop(k, None)
    return out


def validate_layout(layout: dict, layout_id: Optional[str] = None) -> dict:
    if not isinstance(layout, dict):
        raise ValueError("layout must be an object")
    out = dict(layout)
    try:
        width = int(out.get("width", 160))
        height = int(out.get("height", 80))
    except Exception:
        width, height = 160, 80
    width = max(32, min(480, width))
    height = max(32, min(480, height))
    out["width"] = width
    out["height"] = height
    lid = layout_id or str(out.get("id") or "")
    lid = _slug(lid, "layout") if lid else "layout"
    out["id"] = lid
    out["name"] = str(out.get("name") or lid)[:60]
    bg = out.get("background", "#000000")
    out["background"] = bg if isinstance(bg, str) and bg.startswith("#") else "#000000"
    widgets = out.get("widgets")
    if not isinstance(widgets, list):
        widgets = []
    cleaned = []
    seen = set()
    for i, wd in enumerate(widgets[:200]):
        cw = validate_widget(wd, width, height, i)
        base = cw["id"]
        k = 1
        while cw["id"] in seen:
            cw["id"] = f"{base}-{k}"
            k += 1
        seen.add(cw["id"])
        cleaned.append(cw)
    out["widgets"] = cleaned
    return out


class Store:
    def __init__(self, data_dir: str):
        self.data_dir = os.path.abspath(data_dir)
        self.layouts_dir = os.path.join(self.data_dir, "layouts")
        self.media_dir = os.path.join(self.data_dir, "media")
        self.state_path = os.path.join(self.data_dir, "state.json")
        os.makedirs(self.layouts_dir, exist_ok=True)
        os.makedirs(self.media_dir, exist_ok=True)
        self.lock = threading.RLock()
        self.state: dict = {}
        self._load_or_seed()

    # ------------------------------------------------------------------
    def _load_or_seed(self) -> None:
        with self.lock:
            existing = [f for f in os.listdir(self.layouts_dir) if f.endswith(".json")]
            if not existing:
                for layout in D.SEED_LAYOUTS:
                    self._write_layout_file(layout["id"], validate_layout(copy.deepcopy(layout)))
            if os.path.exists(self.state_path):
                try:
                    with open(self.state_path, "r", encoding="utf-8") as f:
                        self.state = json.load(f)
                except Exception:
                    self.state = {}
            else:
                self.state = {}
            # merge defaults so older/newer state files stay compatible
            st = self.state
            st.setdefault("settings", {})
            for k, v in D.DEFAULT_SETTINGS.items():
                st["settings"].setdefault(k, v)
            st.setdefault("pages", copy.deepcopy(D.SEED_PAGES))
            st.setdefault("device_settings", {})
            st.setdefault("media", [])
            st.setdefault("created", time.time())
            # ensure at least one page + layout exist
            if not st["pages"]:
                st["pages"] = copy.deepcopy(D.SEED_PAGES)
            self.save_state()

    def save_state(self) -> None:
        with self.lock:
            self.state["updated"] = time.time()
            atomic_write_json(self.state_path, self.state)

    # ------------------------------------------------------------------
    # layouts
    # ------------------------------------------------------------------
    def _layout_path(self, layout_id: str) -> str:
        return os.path.join(self.layouts_dir, f"{_slug(layout_id)}.json")

    def _write_layout_file(self, layout_id: str, layout: dict) -> None:
        atomic_write_json(self._layout_path(layout_id), layout)

    def list_layouts(self) -> list[dict]:
        out = []
        with self.lock:
            for fn in sorted(os.listdir(self.layouts_dir)):
                if not fn.endswith(".json"):
                    continue
                try:
                    with open(os.path.join(self.layouts_dir, fn), "r", encoding="utf-8") as f:
                        lay = json.load(f)
                except Exception:
                    continue
                out.append({
                    "id": fn[:-5],
                    "name": lay.get("name", fn[:-5]),
                    "width": lay.get("width", 160),
                    "height": lay.get("height", 80),
                    "widget_count": len(lay.get("widgets") or []),
                })
        return out

    def get_layout(self, layout_id: str) -> Optional[dict]:
        path = self._layout_path(layout_id)
        if not os.path.exists(path):
            return None
        with self.lock:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    lay = json.load(f)
            except Exception:
                return None
        lay.setdefault("id", _slug(layout_id))
        return lay

    def save_layout(self, layout: dict, layout_id: Optional[str] = None) -> dict:
        with self.lock:
            lid = _slug(layout_id or layout.get("id") or "", "")
            if not lid:
                lid = _slug(layout.get("name") or f"layout-{uuid.uuid4().hex[:6]}")
            cleaned = validate_layout(layout, lid)
            cleaned["id"] = lid
            cleaned["updated"] = time.time()
            self._write_layout_file(lid, cleaned)
            return cleaned

    def delete_layout(self, layout_id: str) -> bool:
        with self.lock:
            used = [pg for pg in self.state.get("pages", []) if pg.get("layout") == layout_id]
            if used:
                raise ValueError("布局正在被页面使用，请先删除或修改相关页面")
            path = self._layout_path(layout_id)
            if os.path.exists(path):
                os.unlink(path)
                return True
        return False

    def duplicate_layout(self, layout_id: str, new_name: Optional[str] = None) -> dict:
        src = self.get_layout(layout_id)
        if src is None:
            raise KeyError(layout_id)
        with self.lock:
            base = _slug((new_name or (src.get("name", layout_id) + " 副本")))
            lid = base
            n = 2
            while os.path.exists(self._layout_path(lid)):
                lid = f"{base}-{n}"
                n += 1
            new = copy.deepcopy(src)
            new["id"] = lid
            new["name"] = (new_name or (src.get("name", layout_id) + " 副本"))[:60]
            return self.save_layout(new, lid)

    # ------------------------------------------------------------------
    # pages
    # ------------------------------------------------------------------
    def list_pages(self) -> list[dict]:
        with self.lock:
            return copy.deepcopy(self.state.get("pages", []))

    def get_page(self, page_id: str) -> Optional[dict]:
        for pg in self.list_pages():
            if pg.get("id") == page_id:
                return pg
        return None

    def _clean_page(self, page: dict, page_id: Optional[str] = None) -> dict:
        pid = page_id or str(page.get("id") or "")
        pid = pid or f"p-{uuid.uuid4().hex[:6]}"
        pid = _slug(pid, f"p-{uuid.uuid4().hex[:6]}")
        try:
            dur = float(page.get("duration", 5))
        except Exception:
            dur = 5.0
        dur = max(0.5, min(3600.0, dur))
        out = {
            "id": pid,
            "name": str(page.get("name") or pid)[:60],
            "layout": str(page.get("layout") or ""),
            "duration": dur,
            "enabled": bool(page.get("enabled", True)),
        }
        return out

    def add_page(self, page: dict) -> dict:
        with self.lock:
            pg = self._clean_page(page)
            if any(x["id"] == pg["id"] for x in self.state["pages"]):
                pg["id"] = f"p-{uuid.uuid4().hex[:6]}"
            self.state["pages"].append(pg)
            self.save_state()
            return copy.deepcopy(pg)

    def update_page(self, page_id: str, patch: dict) -> dict:
        with self.lock:
            for i, pg in enumerate(self.state["pages"]):
                if pg["id"] == page_id:
                    merged = dict(pg)
                    merged.update(patch or {})
                    merged["id"] = page_id
                    self.state["pages"][i] = self._clean_page(merged, page_id)
                    self.save_state()
                    return copy.deepcopy(self.state["pages"][i])
        raise KeyError(page_id)

    def delete_page(self, page_id: str) -> bool:
        with self.lock:
            pages = self.state.get("pages", [])
            new = [pg for pg in pages if pg["id"] != page_id]
            if len(new) == len(pages):
                return False
            self.state["pages"] = new
            for ds in self.state.get("device_settings", {}).values():
                if ds.get("active_page") == page_id:
                    ds["active_page"] = new[0]["id"] if new else None
            self.save_state()
            return True

    def reorder_pages(self, ids: list[str]) -> list[dict]:
        with self.lock:
            by = {pg["id"]: pg for pg in self.state["pages"]}
            ordered = [by[i] for i in ids if i in by]
            ordered += [pg for pg in self.state["pages"] if pg["id"] not in set(ids)]
            self.state["pages"] = ordered
            self.save_state()
            return copy.deepcopy(ordered)

    # ------------------------------------------------------------------
    # settings
    # ------------------------------------------------------------------
    def get_settings(self) -> dict:
        with self.lock:
            return copy.deepcopy(self.state["settings"])

    def update_settings(self, patch: dict) -> dict:
        cur = self.get_settings()
        allowed_num = {"refresh_interval": (0.2, 30.0), "rotation_interval": (0.5, 3600.0),
                       "brightness": (10, 100)}
        with self.lock:
            for k, v in (patch or {}).items():
                if k in allowed_num:
                    try:
                        cur[k] = max(allowed_num[k][0], min(allowed_num[k][1], float(v)))
                    except Exception:
                        pass
                elif k in ("rotation_enabled", "anti_burn"):
                    cur[k] = bool(v)
                elif k in ("ping_host", "weather_city", "web_token", "portrait_rotate"):
                    cur[k] = str(v or "")[:120]
            self.state["settings"] = cur
            self.save_state()
            return copy.deepcopy(cur)

    # ------------------------------------------------------------------
    # device settings
    # ------------------------------------------------------------------
    def get_device_settings(self, device_id: str) -> dict:
        with self.lock:
            ds = copy.deepcopy(self.state.get("device_settings", {}).get(device_id) or {})
        out = copy.deepcopy(D.DEFAULT_DEVICE_SETTINGS)
        out["touch"] = copy.deepcopy(D.DEFAULT_TOUCH)
        out.update({k: v for k, v in ds.items() if k != "touch"})
        if isinstance(ds.get("touch"), dict):
            out["touch"].update(ds["touch"])
        # if the stored page no longer exists fall back to the first enabled page
        if out.get("active_page") and not self.get_page(out["active_page"]):
            pages = [pg for pg in self.list_pages() if pg.get("enabled", True)]
            out["active_page"] = pages[0]["id"] if pages else None
        return out

    def update_device_settings(self, device_id: str, patch: dict) -> dict:
        with self.lock:
            cur = self.get_device_settings(device_id)
            for k, v in (patch or {}).items():
                if k == "flip":
                    cur["flip"] = 1 if int(bool(v)) else 0
                elif k == "orientation":
                    cur["orientation"] = "portrait" if v == "portrait" else "landscape"
                elif k in ("mirror_h", "mirror_v"):
                    cur[k] = bool(v)
                elif k == "brightness":
                    try:
                        cur[k] = int(max(10, min(100, float(v))))
                    except Exception:
                        pass
                elif k == "active_page":
                    if v is None or self.get_page(v):
                        cur[k] = v
                elif k == "touch" and isinstance(v, dict):
                    for tk in ("click", "double", "long"):
                        if tk in v:
                            cur["touch"][tk] = str(v[tk])[:40]
            self.state.setdefault("device_settings", {})[device_id] = cur
            self.save_state()
            return copy.deepcopy(cur)

    # ------------------------------------------------------------------
    # media index
    # ------------------------------------------------------------------
    def list_media(self) -> list[dict]:
        with self.lock:
            return copy.deepcopy(self.state.get("media", []))

    def get_media(self, media_id: str) -> Optional[dict]:
        for m in self.list_media():
            if m.get("id") == media_id:
                return m
        return None

    def add_media(self, entry: dict) -> dict:
        with self.lock:
            self.state.setdefault("media", []).append(entry)
            self.save_state()
            return copy.deepcopy(entry)

    def remove_media(self, media_id: str) -> Optional[dict]:
        with self.lock:
            media = self.state.get("media", [])
            found = None
            rest = []
            for m in media:
                if m["id"] == media_id:
                    found = m
                else:
                    rest.append(m)
            if found is None:
                return None
            self.state["media"] = rest
            self.save_state()
            path = os.path.join(self.media_dir, found.get("file", ""))
            if found.get("file") and os.path.exists(path):
                try:
                    os.unlink(path)
                except OSError:
                    pass
            return found

    def media_path(self, entry: dict) -> str:
        return os.path.join(self.media_dir, entry.get("file", ""))

    # ------------------------------------------------------------------
    def snapshot(self) -> dict:
        with self.lock:
            return {
                "layouts": self.list_layouts(),
                "pages": self.list_pages(),
                "settings": self.get_settings(),
                "media": self.list_media(),
                "data_dir": self.data_dir,
            }
