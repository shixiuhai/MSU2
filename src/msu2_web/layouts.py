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
        self.trash_dir = os.path.join(self.data_dir, "trash")
        self.templates_path = os.path.join(self.data_dir, "templates.json")
        self.state_path = os.path.join(self.data_dir, "state.json")
        os.makedirs(self.layouts_dir, exist_ok=True)
        os.makedirs(self.media_dir, exist_ok=True)
        os.makedirs(self.trash_dir, exist_ok=True)
        self.lock = threading.RLock()
        self.state: dict = {}
        self._load_or_seed()

    # ------------------------------------------------------------------
    def _load_or_seed(self) -> None:
        with self.lock:
            existing = [f for f in os.listdir(self.layouts_dir) if f.endswith(".json")]
            has_state = os.path.exists(self.state_path)
            fresh = not existing and not has_state
            if not existing:
                for layout in D.SEED_LAYOUTS:
                    self._write_layout_file(layout["id"], validate_layout(copy.deepcopy(layout)))
            if has_state:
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
            if not fresh:
                try:
                    rev = int(st.get("defaults_rev") or 1)
                except Exception:
                    rev = 1
                if rev < D.DEFAULTS_REV:
                    if rev < 2:
                        self._apply_defaults_v2(st)
                    st["defaults_rev"] = D.DEFAULTS_REV
            else:
                st["defaults_rev"] = D.DEFAULTS_REV
            self.save_state()

    def _apply_defaults_v2(self, st: dict) -> None:
        """Add the v2.2 default rotation layouts/pages to an existing data dir.

        Only adds what is missing: never overwrites existing layouts or user pages,
        and skips a new page when an existing page already uses the same id, name
        or layout (e.g. a user copy of「主机信息」).
        """
        for layout in D.SEED_LAYOUTS_V2_ADDITIONS:
            path = self._layout_path(layout["id"])
            if not os.path.exists(path):
                try:
                    self._write_layout_file(layout["id"], validate_layout(copy.deepcopy(layout)))
                except Exception:
                    continue
        pages = st.setdefault("pages", [])
        ids = {str(p.get("id")) for p in pages}
        names = {str(p.get("name") or "").strip() for p in pages}
        layouts = {str(p.get("layout")) for p in pages}
        for pg in D.SEED_PAGES_V2_ADDITIONS:
            if pg["id"] in ids or pg["name"].strip() in names or pg["layout"] in layouts:
                continue
            new_pg = copy.deepcopy(pg)
            pages.append(new_pg)
            ids.add(new_pg["id"])
            names.add(new_pg["name"].strip())
            layouts.add(new_pg["layout"])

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
                entry = {
                    "id": fn[:-5],
                    "name": lay.get("name", fn[:-5]),
                    "width": lay.get("width", 160),
                    "height": lay.get("height", 80),
                    "widget_count": len(lay.get("widgets") or []),
                }
                if lay.get("template_id"):
                    entry["template_id"] = lay.get("template_id")
                out.append(entry)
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

    def delete_layout(self, layout_id: str, permanent: bool = False) -> bool:
        """Delete a layout. By default it is moved to the trash (recoverable)."""
        with self.lock:
            used = [pg for pg in self.state.get("pages", []) if pg.get("layout") == layout_id]
            if used:
                raise ValueError("布局正在被页面使用，请先删除或修改相关页面")
            path = self._layout_path(layout_id)
            if not os.path.exists(path):
                return False
            if permanent:
                os.unlink(path)
                return True
            try:
                with open(path, "r", encoding="utf-8") as f:
                    lay = json.load(f)
            except Exception:
                lay = {"id": layout_id, "name": layout_id, "width": 160, "height": 80,
                       "widgets": []}
            now = time.time()
            trash_id = f"{_slug(layout_id)}-{int(now * 1000)}"
            n = 2
            while os.path.exists(self._trash_path(trash_id)):
                trash_id = f"{_slug(layout_id)}-{int(now * 1000)}-{n}"
                n += 1
            atomic_write_json(self._trash_path(trash_id), {
                "trash_id": trash_id, "deleted_at": now, "layout": lay,
            })
            os.unlink(path)
            return True

    # ---- trash (回收站) -------------------------------------------------
    def _trash_path(self, trash_id: str) -> str:
        return os.path.join(self.trash_dir, f"{_slug(trash_id)}.json")

    def list_trash(self) -> list[dict]:
        out = []
        with self.lock:
            for fn in os.listdir(self.trash_dir):
                if not fn.endswith(".json"):
                    continue
                try:
                    with open(os.path.join(self.trash_dir, fn), "r", encoding="utf-8") as f:
                        item = json.load(f)
                except Exception:
                    continue
                lay = item.get("layout") or {}
                out.append({
                    "trash_id": fn[:-5],
                    "id": lay.get("id") or item.get("id") or fn[:-5],
                    "name": lay.get("name") or item.get("name") or fn[:-5],
                    "width": lay.get("width", 160),
                    "height": lay.get("height", 80),
                    "widget_count": len(lay.get("widgets") or []),
                    "deleted_at": item.get("deleted_at", 0),
                    "layout": lay,
                })
        out.sort(key=lambda x: x.get("deleted_at") or 0, reverse=True)
        return out

    def restore_trash(self, trash_id: str) -> dict:
        """Restore a soft-deleted layout; appends -2/-3 if its id is taken again."""
        with self.lock:
            path = self._trash_path(trash_id)
            if not os.path.exists(path):
                raise KeyError(trash_id)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    item = json.load(f)
            except Exception:
                raise ValueError("回收站条目已损坏")
            lay = item.get("layout")
            if not isinstance(lay, dict):
                raise ValueError("回收站条目没有布局内容")
            lid = _slug(lay.get("id") or item.get("id") or "", "layout")
            original = lid
            n = 2
            while os.path.exists(self._layout_path(lid)):
                lid = f"{original}-{n}"
                n += 1
            lay = copy.deepcopy(lay)
            lay["id"] = lid
            if lid != original:
                lay["name"] = (str(lay.get("name") or original) + "（恢复）")[:60]
            saved = self.save_layout(lay, lid)
            os.unlink(path)
            return saved

    def purge_trash(self, trash_id: str) -> bool:
        """Permanently remove one trash entry (does not touch live layouts)."""
        with self.lock:
            path = self._trash_path(trash_id)
            if os.path.exists(path):
                os.unlink(path)
                return True
        return False

    def empty_trash(self) -> int:
        removed = 0
        with self.lock:
            for fn in os.listdir(self.trash_dir):
                if fn.endswith(".json"):
                    try:
                        os.unlink(os.path.join(self.trash_dir, fn))
                        removed += 1
                    except OSError:
                        pass
        return removed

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
    # custom templates (data/templates.json) — built-ins live in defaults.py
    # ------------------------------------------------------------------
    def _load_custom_templates(self) -> list[dict]:
        if not os.path.exists(self.templates_path):
            return []
        try:
            with open(self.templates_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return []
        items = data.get("templates") if isinstance(data, dict) else data
        return items if isinstance(items, list) else []

    def _write_custom_templates(self, items: list[dict]) -> None:
        atomic_write_json(self.templates_path, {"templates": items, "updated": time.time()})

    def list_custom_templates(self) -> list[dict]:
        with self.lock:
            return copy.deepcopy(self._load_custom_templates())

    def get_custom_template(self, template_id: str) -> Optional[dict]:
        for t in self.list_custom_templates():
            if t.get("id") == template_id:
                return t
        return None

    def save_custom_template(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            raise ValueError("模板数据必须是 JSON 对象")
        name = str(payload.get("name") or "").strip()
        if not name:
            raise ValueError("模板名称不能为空")
        base_layout = payload.get("layout")
        if not isinstance(base_layout, dict):
            src_id = payload.get("layout_id")
            base_layout = self.get_layout(str(src_id)) if src_id else None
            if not isinstance(base_layout, dict):
                raise ValueError("缺少布局内容（layout 或 layout_id）")
        with self.lock:
            items = self._load_custom_templates()
            existing = {t.get("id") for t in items}
            tid = _slug(payload.get("id") or "", "")
            if not tid or not tid.startswith("tpl-c-"):
                base = _slug(name, "template")[:32]
                tid = "tpl-c-" + base
                n = 2
                while tid in existing:
                    tid = f"tpl-c-{base}-{n}"
                    n += 1
            cleaned = validate_layout(copy.deepcopy(base_layout), tid)
            cleaned["id"] = tid
            cleaned["name"] = name[:60]
            cleaned["category"] = (str(payload.get("category") or "自定义").strip()[:20]
                                   or "自定义")
            cleaned["description"] = str(payload.get("description") or "")[:200]
            cleaned["builtin"] = False
            cleaned["widget_count"] = len(cleaned.get("widgets") or [])
            if payload.get("source_layout_id"):
                cleaned["source_layout_id"] = str(payload["source_layout_id"])[:80]
            cleaned.pop("template_id", None)
            cleaned.pop("template_name", None)
            cleaned["created"] = time.time()
            cleaned["updated"] = cleaned["created"]
            items = [t for t in items if t.get("id") != tid] + [cleaned]
            self._write_custom_templates(items)
            return copy.deepcopy(cleaned)

    def update_custom_template(self, template_id: str, payload: dict) -> dict:
        with self.lock:
            items = self._load_custom_templates()
            cur = next((t for t in items if t.get("id") == template_id), None)
            if cur is None:
                raise KeyError(template_id)
            merged = copy.deepcopy(cur)
            if "name" in payload:
                name = str(payload.get("name") or "").strip()
                if not name:
                    raise ValueError("模板名称不能为空")
                merged["name"] = name[:60]
            if "description" in payload:
                merged["description"] = str(payload.get("description") or "")[:200]
            if "category" in payload:
                merged["category"] = (str(payload.get("category") or "自定义").strip()[:20]
                                      or "自定义")
            if isinstance(payload.get("layout"), dict):
                lay = copy.deepcopy(payload["layout"])
                lay["id"] = template_id
                cleaned = validate_layout(lay, template_id)
                for k in ("name", "category", "description", "builtin", "created",
                          "source_layout_id"):
                    cleaned[k] = merged.get(k)
                cleaned["builtin"] = False
                cleaned["widget_count"] = len(cleaned.get("widgets") or [])
                merged = cleaned
            merged["id"] = template_id
            merged["builtin"] = False
            merged["widget_count"] = len(merged.get("widgets") or [])
            merged["updated"] = time.time()
            items = [t for t in items if t.get("id") != template_id] + [merged]
            self._write_custom_templates(items)
            return copy.deepcopy(merged)

    def delete_custom_template(self, template_id: str) -> bool:
        with self.lock:
            items = self._load_custom_templates()
            new = [t for t in items if t.get("id") != template_id]
            if len(new) == len(items):
                return False
            self._write_custom_templates(new)
            return True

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
            # deleting the pinned page clears the pin (rotation stays off until the user resumes it)
            if self.state.get("settings", {}).get("pinned_page") == page_id:
                self.state["settings"]["pinned_page"] = ""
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
                elif k in ("ping_host", "weather_city", "web_token", "portrait_rotate", "pinned_page"):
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
            for pl in self.state.get("playlists", []):
                if media_id in (pl.get("media_ids") or []):
                    pl["media_ids"] = [m for m in pl["media_ids"] if m != media_id]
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
    # media playlists (saved, persistent; used by 循环列表播放)
    # ------------------------------------------------------------------
    def _clean_playlist(self, data: dict, playlist_id: Optional[str] = None) -> dict:
        """Normalize a playlist payload (dedupe media ids, clamp interval/fps/fit)."""
        pid = str(playlist_id or data.get("id") or "")
        pid = _slug(pid, f"pl-{uuid.uuid4().hex[:6]}")
        name = str(data.get("name") or "播放列表").strip()[:60] or "播放列表"
        ids: list[str] = []
        for x in (data.get("media_ids") or []):
            sid = str(x)
            if sid and sid not in ids:
                ids.append(sid)
        try:
            interval = float(data.get("interval", 3.0))
        except Exception:
            interval = 3.0
        interval = max(0.3, min(3600.0, interval))
        try:
            fps = int(float(data.get("fps", 12)))
        except Exception:
            fps = 12
        fps = max(1, min(30, fps))
        fit = data.get("fit") if data.get("fit") in ("contain", "cover", "stretch") else "contain"
        return {
            "id": pid, "name": name, "media_ids": ids, "interval": interval,
            "fps": fps, "loop": bool(data.get("loop", True)), "fit": fit,
            "updated": time.time(),
        }

    def list_playlists(self) -> list[dict]:
        with self.lock:
            return copy.deepcopy(self.state.get("playlists", []))

    def get_playlist(self, playlist_id: str) -> Optional[dict]:
        for pl in self.list_playlists():
            if pl.get("id") == playlist_id:
                return pl
        return None

    def add_playlist(self, data: dict) -> dict:
        """Create a playlist; generated ids never collide with existing ones."""
        with self.lock:
            items = self.state.setdefault("playlists", [])
            pl = self._clean_playlist(data or {})
            while any(x.get("id") == pl["id"] for x in items):
                pl["id"] = f"pl-{uuid.uuid4().hex[:6]}"
            pl["created"] = time.time()
            items.append(pl)
            self.save_state()
            return copy.deepcopy(pl)

    def update_playlist(self, playlist_id: str, patch: dict) -> dict:
        """Patch name / media_ids / loop / interval / fps / fit of a saved playlist."""
        with self.lock:
            items = self.state.setdefault("playlists", [])
            for i, cur in enumerate(items):
                if cur.get("id") == playlist_id:
                    merged = dict(cur)
                    merged.update(patch or {})
                    merged["id"] = playlist_id
                    pl = self._clean_playlist(merged, playlist_id)
                    pl["created"] = cur.get("created", pl["updated"])
                    items[i] = pl
                    self.save_state()
                    return copy.deepcopy(pl)
        raise KeyError(playlist_id)

    def delete_playlist(self, playlist_id: str) -> bool:
        """Delete a playlist only; the referenced media files stay in the library."""
        with self.lock:
            items = self.state.get("playlists", [])
            new = [p for p in items if p.get("id") != playlist_id]
            if len(new) == len(items):
                return False
            self.state["playlists"] = new
            self.save_state()
            return True

    # ------------------------------------------------------------------
    def snapshot(self) -> dict:
        with self.lock:
            return {
                "layouts": self.list_layouts(),
                "pages": self.list_pages(),
                "settings": self.get_settings(),
                "media": self.list_media(),
                "playlists": self.list_playlists(),
                "data_dir": self.data_dir,
            }
