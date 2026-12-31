"""Flask HTTP API + static web console, served by waitress."""

from __future__ import annotations

import argparse
import io
import json
import mimetypes
import os
import sys
import time
from functools import wraps

from flask import Flask, Response, jsonify, request, send_from_directory

from msu2_web import APP_NAME, __version__
from msu2_web import defaults as D
from msu2_web import media as md
from msu2_web.layouts import validate_layout
from msu2_web.service import Service

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


def _json_error(message: str, status: int = 400):
    return jsonify({"ok": False, "error": message}), status


def create_app(service: Service) -> Flask:
    app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = md.max_upload_bytes()
    app.config["JSON_AS_ASCII"] = False
    app.config["SERVICE"] = service
    app.json.ensure_ascii = False

    # ------------------------------------------------------------------
    # token auth (optional; off unless settings.web_token is set)
    # ------------------------------------------------------------------
    def _token_ok() -> bool:
        token = (service.store.get_settings().get("web_token") or "").strip()
        if not token:
            return True
        supplied = request.headers.get("X-API-Token") or request.args.get("token") or ""
        return supplied == token

    def api(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if not _token_ok():
                return _json_error("需要访问令牌 (X-API-Token)", 401)
            try:
                return fn(*a, **kw)
            except KeyError as exc:
                return _json_error(f"未找到: {exc}", 404)
            except ValueError as exc:
                return _json_error(str(exc), 400)
            except RuntimeError as exc:
                return _json_error(str(exc), 409)
            except md.MediaError as exc:
                return _json_error(str(exc), 400)
        return wrapper

    def no_cache(resp: Response) -> Response:
        resp.headers["Cache-Control"] = "no-store, max-age=0"
        return resp

    # ------------------------------------------------------------------
    # pages / static
    # ------------------------------------------------------------------
    @app.get("/")
    def index():
        return send_from_directory(STATIC_DIR, "index.html")

    @app.get("/favicon.ico")
    def favicon():
        path = os.path.join(STATIC_DIR, "favicon.svg")
        if os.path.exists(path):
            return send_from_directory(STATIC_DIR, "favicon.svg",
                                       mimetype="image/svg+xml")
        return ("", 204)

    # ------------------------------------------------------------------
    # meta
    # ------------------------------------------------------------------
    @app.get("/api/health")
    def health():
        return jsonify({"ok": True, "name": APP_NAME, "version": __version__,
                        "time": time.time(), "uptime": round(time.time() - service.started_at, 1),
                        "sim": service.sim_mode})

    @app.get("/api/state")
    @api
    def state():
        return no_cache(jsonify(service.state()))

    @app.get("/api/metrics")
    @api
    def metrics():
        return no_cache(jsonify(service.metrics.snapshot()))

    @app.get("/api/templates")
    @api
    def templates():
        return no_cache(jsonify({"ok": True, "categories": D.TEMPLATE_CATEGORIES,
                                 "templates": service.list_templates()}))

    @app.get("/api/templates/<tid>")
    @api
    def template_get(tid):
        tpl = service.get_template(tid)
        if tpl is None:
            return _json_error("模板不存在", 404)
        return jsonify({"ok": True, "template": tpl})

    @app.get("/api/templates/<tid>/preview.png")
    @api
    def template_preview(tid):
        try:
            scale = int(request.args.get("scale", 2))
        except Exception:
            scale = 2
        png = service.template_preview_png(tid, max(1, min(4, scale)))
        if png is None:
            return _json_error("模板不存在", 404)
        return no_cache(Response(png, mimetype="image/png"))

    @app.post("/api/templates")
    @api
    def template_add():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return _json_error("请求体必须是 JSON")
        tpl = service.save_template(body)
        return jsonify({"ok": True, "template": tpl})

    @app.put("/api/templates/<tid>")
    @api
    def template_update(tid):
        body = request.get_json(silent=True) or {}
        tpl = service.update_template(tid, body)
        return jsonify({"ok": True, "template": tpl})

    @app.delete("/api/templates/<tid>")
    @api
    def template_delete(tid):
        ok = service.delete_template(tid)
        return jsonify({"ok": ok})

    @app.get("/api/logs")
    @api
    def logs():
        try:
            lines = int(request.args.get("lines", 200))
        except Exception:
            lines = 200
        return no_cache(jsonify({"ok": True, "lines": service.logs(lines)}))

    # ------------------------------------------------------------------
    # devices
    # ------------------------------------------------------------------
    @app.post("/api/devices/scan")
    @api
    def scan_devices():
        service.rescan()
        return jsonify({"ok": True, "devices": [d for d in service.state()["devices"]]})

    @app.get("/api/devices")
    @api
    def list_devices():
        return no_cache(jsonify({"ok": True, "devices": service.state()["devices"]}))

    @app.get("/api/devices/<did>")
    @api
    def device_detail(did):
        return no_cache(jsonify({"ok": True, "device": service.device_detail(did)}))

    @app.post("/api/devices/<did>/reconnect")
    @api
    def reconnect(did):
        ok = service.reconnect_device(did)
        return jsonify({"ok": ok})

    @app.post("/api/devices/<did>/settings")
    @api
    def device_settings(did):
        patch = request.get_json(silent=True) or {}
        ds = service.update_device_settings(did, patch)
        return jsonify({"ok": True, "settings": ds})

    @app.post("/api/devices/<did>/page")
    @api
    def device_page(did):
        body = request.get_json(silent=True) or {}
        page = service.set_page(did, page_id=body.get("page_id"),
                                step=body.get("step"))
        return jsonify({"ok": True, "page": page})

    @app.post("/api/devices/<did>/clear")
    @api
    def device_clear(did):
        service.clear_screen(did)
        return jsonify({"ok": True})

    @app.post("/api/devices/<did>/play")
    @api
    def device_play(did):
        body = request.get_json(silent=True) or {}
        st = service.play(did, body)
        return jsonify({"ok": True, "playback": st})

    @app.post("/api/devices/<did>/playback")
    @api
    def device_playback(did):
        body = request.get_json(silent=True) or {}
        st = service.playback_action(did, str(body.get("action", "")))
        return jsonify({"ok": True, "playback": st})

    @app.get("/api/devices/<did>/preview.png")
    @api
    def device_preview(did):
        try:
            scale = int(request.args.get("scale", 4))
        except Exception:
            scale = 4
        png = service.device_preview_png(did, max(1, min(8, scale)))
        if png is None:
            return _json_error("设备不存在或尚无画面", 404)
        return no_cache(Response(png, mimetype="image/png"))

    @app.get("/api/devices/<did>/simulated.png")
    @api
    def device_simulated(did):
        try:
            scale = int(request.args.get("scale", 3))
        except Exception:
            scale = 3
        overrides = {}
        for k in ("flip", "mirror_h", "mirror_v"):
            if k in request.args:
                overrides[k] = request.args.get(k) in ("1", "true", "yes", "on")
        if "orientation" in request.args:
            overrides["orientation"] = request.args.get("orientation")
        if "brightness" in request.args:
            try:
                overrides["brightness"] = float(request.args.get("brightness"))
            except Exception:
                pass
        layout_id = request.args.get("layout")
        layout = service.store.get_layout(layout_id) if layout_id else None
        png = service.simulated_preview_png(did, max(1, min(6, scale)),
                                            overrides=overrides or None, layout=layout)
        return no_cache(Response(png, mimetype="image/png"))

    @app.post("/api/simulated")
    @api
    def simulated_post():
        body = request.get_json(silent=True) or {}
        try:
            scale = int(request.args.get("scale", 3))
        except Exception:
            scale = 3
        layout = body.get("layout")
        if isinstance(layout, dict):
            layout = validate_layout(layout, str(layout.get("id") or "preview"))
        else:
            layout = None
        overrides = {k: body[k] for k in ("flip", "orientation", "mirror_h", "mirror_v",
                                          "brightness") if k in body}
        png = service.simulated_preview_png(str(body.get("device_id") or ""),
                                            max(1, min(6, scale)),
                                            overrides=overrides or None, layout=layout)
        return no_cache(Response(png, mimetype="image/png"))

    @app.get("/api/devices/<did>/sfr")
    @api
    def device_sfr(did):
        detail = service.device_detail(did)
        return jsonify({"ok": True, "sfr": detail.get("sfr", []), "info": detail.get("info", {})})

    @app.get("/api/devices/<did>/flash")
    @api
    def device_flash(did):
        return jsonify({"ok": True, "flash": service.flash_info(did)})

    @app.get("/api/devices/<did>/flash/region")
    @api
    def device_flash_region_get(did):
        try:
            page = int(request.args.get("page", 3826))
            pages = int(request.args.get("pages", 100))
        except Exception:
            return _json_error("page/pages 必须是整数")
        data = service.read_flash_region(did, page, pages)
        resp = Response(data, mimetype="application/octet-stream")
        resp.headers["X-Page"] = str(page)
        resp.headers["X-Pages"] = str(pages)
        resp.headers["Content-Disposition"] = f'attachment; filename="msu2-flash-page{page}-{pages}p.bin"'
        return no_cache(resp)

    @app.post("/api/devices/<did>/flash/region")
    @api
    def device_flash_region_post(did):
        body = request.get_json(silent=True) or {}
        try:
            import base64
            page = int(body.get("page", 3826))
            data = base64.b64decode(body.get("data_b64", ""))
        except Exception as exc:
            return _json_error(f"参数无效: {exc}")
        res = service.write_flash_region(did, page, data)
        return jsonify({"ok": True, **res})

    @app.post("/api/devices/<did>/flash/slot")
    @api
    def device_flash_slot(did):
        body = request.get_json(silent=True) or {}
        job = service.start_flash_job(did, str(body.get("slot", "")), str(body.get("media_id", "")))
        return jsonify({"ok": True, "job": job})

    @app.post("/api/sim/touch")
    @api
    def sim_touch():
        body = request.get_json(silent=True) or {}
        service.sim_touch(str(body.get("gesture", "click")))
        return jsonify({"ok": True})

    # ------------------------------------------------------------------
    # layouts
    # ------------------------------------------------------------------
    @app.get("/api/layouts")
    @api
    def layouts_list():
        store = service.store
        return jsonify({"ok": True, "layouts": store.list_layouts()})

    @app.get("/api/layouts/<lid>")
    @api
    def layout_get(lid):
        lay = service.store.get_layout(lid)
        if lay is None:
            return _json_error("布局不存在", 404)
        return jsonify({"ok": True, "layout": lay})

    @app.put("/api/layouts/<lid>")
    @api
    def layout_put(lid):
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return _json_error("请求体必须是布局 JSON")
        body = dict(body)
        body["id"] = lid
        lay = service.store.save_layout(body, lid)
        service.rescan() if False else None
        # mark device dirty so an active page using this layout refreshes
        with service.devices_lock:
            for h in service.devices.values():
                h.dirty.set()
        return jsonify({"ok": True, "layout": lay})

    @app.post("/api/layouts/<lid>/duplicate")
    @api
    def layout_duplicate(lid):
        body = request.get_json(silent=True) or {}
        lay = service.store.duplicate_layout(lid, body.get("name"))
        return jsonify({"ok": True, "layout": lay})

    @app.delete("/api/layouts/<lid>")
    @api
    def layout_delete(lid):
        permanent = request.args.get("permanent") in ("1", "true", "yes", "on")
        ok = service.store.delete_layout(lid, permanent=permanent)
        return jsonify({"ok": ok, "trashed": bool(ok and not permanent)})

    @app.get("/api/trash")
    @api
    def trash_list():
        return no_cache(jsonify({"ok": True, "items": service.store.list_trash()}))

    @app.post("/api/trash/<tid>/restore")
    @api
    def trash_restore(tid):
        lay = service.store.restore_trash(tid)
        with service.devices_lock:
            for h in service.devices.values():
                h.dirty.set()
        return jsonify({"ok": True, "layout": lay})

    @app.delete("/api/trash/<tid>")
    @api
    def trash_purge(tid):
        return jsonify({"ok": service.store.purge_trash(tid)})

    @app.post("/api/trash/empty")
    @api
    def trash_empty():
        return jsonify({"ok": True, "removed": service.store.empty_trash()})

    @app.get("/api/layouts/<lid>/preview.png")
    @api
    def layout_preview(lid):
        try:
            scale = int(request.args.get("scale", 4))
        except Exception:
            scale = 4
        png = service.layout_preview_by_id(lid, max(1, min(8, scale)))
        if png is None:
            return _json_error("布局不存在", 404)
        return no_cache(Response(png, mimetype="image/png"))

    @app.post("/api/preview")
    @api
    def preview_post():
        body = request.get_json(silent=True) or {}
        try:
            scale = int(request.args.get("scale", 4))
        except Exception:
            scale = 4
        layout = body.get("layout")
        if not isinstance(layout, dict):
            return _json_error("缺少 layout")
        try:
            layout = validate_layout(layout, str(layout.get("id") or "preview"))
        except Exception as exc:
            return _json_error(f"布局无效: {exc}")
        png = service.layout_preview_png(layout, max(1, min(8, scale)))
        return no_cache(Response(png, mimetype="image/png"))

    # ------------------------------------------------------------------
    # pages & settings
    # ------------------------------------------------------------------
    @app.get("/api/pages")
    @api
    def pages_list():
        return jsonify({"ok": True, "pages": service.store.list_pages()})

    @app.post("/api/pages")
    @api
    def pages_add():
        body = request.get_json(silent=True) or {}
        page = service.store.add_page(body)
        return jsonify({"ok": True, "page": page})

    @app.put("/api/pages/<pid>")
    @api
    def pages_update(pid):
        body = request.get_json(silent=True) or {}
        page = service.store.update_page(pid, body)
        with service.devices_lock:
            for h in service.devices.values():
                h.dirty.set()
        return jsonify({"ok": True, "page": page})

    @app.delete("/api/pages/<pid>")
    @api
    def pages_delete(pid):
        ok = service.store.delete_page(pid)
        return jsonify({"ok": ok})

    @app.post("/api/pages/reorder")
    @api
    def pages_reorder():
        body = request.get_json(silent=True) or {}
        pages = service.store.reorder_pages([str(x) for x in (body.get("ids") or [])])
        return jsonify({"ok": True, "pages": pages})

    @app.post("/api/pages/<pid>/pin")
    @api
    def pages_pin(pid):
        body = request.get_json(silent=True) or {}
        return jsonify({"ok": True, **service.pin_page(pid, body.get("device_id"))})

    @app.post("/api/pages/unpin")
    @api
    def pages_unpin():
        body = request.get_json(silent=True) or {}
        return jsonify({"ok": True, **service.unpin_page(body.get("device_id"))})

    @app.get("/api/settings")
    @api
    def settings_get():
        return jsonify({"ok": True, "settings": service.store.get_settings()})

    @app.post("/api/settings")
    @api
    def settings_post():
        body = request.get_json(silent=True) or {}
        s = service.update_settings(body)
        return jsonify({"ok": True, "settings": s})

    # ------------------------------------------------------------------
    # weather / ping content configuration
    # ------------------------------------------------------------------
    @app.get("/api/weather")
    @api
    def weather_get():
        return no_cache(jsonify({"ok": True, **service.weather_status()}))

    @app.get("/api/weather/search")
    @api
    def weather_search():
        q = (request.args.get("q") or "").strip()
        if not q:
            return _json_error("缺少查询词 q")
        return jsonify({"ok": True, "results": service.search_weather(q)})

    @app.post("/api/weather/refresh")
    @api
    def weather_refresh():
        body = request.get_json(silent=True) or {}
        city = body.get("city")
        status = service.refresh_weather(city if city is not None else None)
        return jsonify({"ok": True, **status})

    @app.post("/api/ping/test")
    @api
    def ping_test():
        body = request.get_json(silent=True) or {}
        res = service.ping_test(body.get("host"))
        return jsonify({"ok": True, **res})

    # ------------------------------------------------------------------
    # playlists (saved media playlists for looped playback)
    # ------------------------------------------------------------------
    @app.get("/api/playlists")
    @api
    def playlists_list():
        return no_cache(jsonify({"ok": True, "playlists": service.store.list_playlists()}))

    @app.get("/api/playlists/<pid>")
    @api
    def playlist_get(pid):
        pl = service.store.get_playlist(pid)
        if pl is None:
            return _json_error("播放列表不存在", 404)
        return jsonify({"ok": True, "playlist": pl})

    @app.post("/api/playlists")
    @api
    def playlist_add():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return _json_error("请求体必须是 JSON")
        pl = service.store.add_playlist(body)
        return jsonify({"ok": True, "playlist": pl})

    @app.put("/api/playlists/<pid>")
    @api
    def playlist_update(pid):
        body = request.get_json(silent=True) or {}
        pl = service.store.update_playlist(pid, body)
        return jsonify({"ok": True, "playlist": pl})

    @app.delete("/api/playlists/<pid>")
    @api
    def playlist_delete(pid):
        return jsonify({"ok": service.store.delete_playlist(pid)})

    # ------------------------------------------------------------------
    # media
    # ------------------------------------------------------------------
    @app.get("/api/media")
    @api
    def media_list():
        return jsonify({"ok": True, "media": service.store.list_media()})

    @app.post("/api/media")
    @api
    def media_upload():
        if "file" in request.files:
            f = request.files["file"]
            filename = f.filename or "upload"
            stream = f.stream
        else:
            filename = request.headers.get("X-Filename") or request.args.get("filename") or "upload.bin"
            stream = request.stream
        entry = service.library.save_upload_stream(filename, stream)
        return jsonify({"ok": True, "media": entry})

    @app.delete("/api/media/<mid>")
    @api
    def media_delete(mid):
        ok = service.library.delete(mid)
        return jsonify({"ok": ok})

    @app.get("/api/media/<mid>/thumb")
    @api
    def media_thumb(mid):
        entry = service.store.get_media(mid)
        if entry is None:
            return _json_error("媒体不存在", 404)
        try:
            png = service.library.thumbnail(entry, (160, 80))
        except md.MediaError as exc:
            return _json_error(str(exc), 400)
        return no_cache(Response(png, mimetype="image/png"))

    @app.get("/api/media/<mid>/file")
    @api
    def media_file(mid):
        entry = service.store.get_media(mid)
        if entry is None:
            return _json_error("媒体不存在", 404)
        path = service.library.path(entry)
        if not os.path.exists(path):
            return _json_error("文件不存在", 404)
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        return send_from_directory(service.library.media_dir, entry["file"], mimetype=mime)

    # ------------------------------------------------------------------
    # SSE events (lightweight status stream)
    # ------------------------------------------------------------------
    @app.get("/api/events")
    def events():
        if not _token_ok():
            return _json_error("需要访问令牌", 401)

        def gen():
            while True:
                try:
                    st = service.state()
                    payload = {
                        "t": time.time(),
                        "devices": [{
                            "id": d["id"], "connected": d["connected"],
                            "stats": d["stats"], "playback": d["playback"],
                            "settings": {"active_page": d["settings"].get("active_page"),
                                         "flip": d["settings"].get("flip")},
                            "flash_job": d.get("flash_job"),
                        } for d in st["devices"]],
                        "pages": [{"id": p["id"], "name": p["name"]} for p in st["pages"]],
                    }
                    yield "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n"
                except GeneratorExit:
                    return
                except Exception:
                    yield ": error\n\n"
                time.sleep(1.0)

        return Response(gen(), mimetype="text/event-stream",
                        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ------------------------------------------------------------------
    # error handlers
    # ------------------------------------------------------------------
    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith("/api/"):
            return _json_error("接口不存在", 404)
        return send_from_directory(STATIC_DIR, "index.html")

    @app.errorhandler(413)
    def too_large(e):
        return _json_error("上传文件过大", 413)

    @app.errorhandler(500)
    def server_error(e):
        return _json_error("服务器内部错误", 500)

    return app


def load_env_file(path: str) -> None:
    """Load KEY=VALUE pairs from a .env file without overriding real env vars."""
    if not path or not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key:
                    os.environ.setdefault(key, value)
    except Exception:
        pass


def main(argv=None) -> int:
    env_path = os.environ.get("MSU2_WEB_ENV") or os.path.join(os.getcwd(), ".env")
    load_env_file(env_path)
    parser = argparse.ArgumentParser(description=f"{APP_NAME} v{__version__}")
    parser.add_argument("--host", default=os.environ.get("MSU2_WEB_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("MSU2_WEB_PORT", "8095")))
    parser.add_argument("--data", default=os.environ.get("MSU2_WEB_DATA"))
    parser.add_argument("--sim", action="store_true", help="use a simulated screen (no hardware)")
    parser.add_argument("--no-serial", action="store_true", help="disable serial scanning")
    parser.add_argument("--port-device", default=None, help="force a serial port (e.g. /dev/ttyACM0)")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)

    service = Service(data_dir=args.data, sim=args.sim or args.debug,
                      serial_enabled=not args.no_serial, port=args.port_device)
    service.start()
    app = create_app(service)
    print(f"[{APP_NAME}] http://{args.host}:{args.port}  (data={service.data_dir}"
          f"{', SIM' if service.sim_mode else ''})", flush=True)
    if args.debug:
        app.run(host=args.host, port=args.port, threaded=True, use_reloader=False)
    else:
        from waitress import serve
        serve(app, host=args.host, port=args.port, threads=16, channel_timeout=120,
              ident="msu2-web")
    return 0


if __name__ == "__main__":
    sys.exit(main())
