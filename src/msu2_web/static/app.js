/* MSU2 Web Console — vanilla JS SPA (no build step, no external CDN).
 *
 * Sections:
 *   1. helpers / API / toast / modal
 *   2. theme (dark / light / auto)
 *   3. global state & polling
 *   4. header, navigation, persistent virtual-screen dock
 *   5. dashboard view
 *   6. layout editor view (palette, layers, canvas, inspector, undo/redo, guides)
 *   7. template library & trash (自定义模板 / 回收站)
 *   8. media library view
 *   9. pages & rotation view
 *  10. device info view (SFR / flash / logs / offline slots)
 *  11. settings view
 *  12. API reference view
 *  13. bootstrap & global event delegation
 */
"use strict";

/* ======================================================================
 * 1. helpers
 * ==================================================================== */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const deep = (o) => JSON.parse(JSON.stringify(o));

function fmtBytes(n) {
  n = Number(n) || 0;
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
  return (i === 0 ? Math.round(n) : (n >= 100 ? n.toFixed(0) : n.toFixed(1))) + units[i];
}
function fmtRate(n) { return fmtBytes(n) + "/s"; }
function fmtDur(s) {
  s = Math.floor(Number(s) || 0);
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  if (d) return d + "d" + h + "h";
  if (h) return h + "h" + String(m).padStart(2, "0") + "m";
  return m + "m" + String(s % 60).padStart(2, "0") + "s";
}
function fmtAge(sec) {
  if (sec == null) return "—";
  return sec < 60 ? sec.toFixed(1) + "s" : Math.floor(sec / 60) + "m" + String(Math.floor(sec % 60)).padStart(2, "0") + "s";
}
function fmtTimeAgo(ts) {
  if (!ts) return "—";
  const dt = new Date(ts * 1000);
  return dt.toLocaleString();
}

let toastTimer = null;
function toast(msg, isErr = false) {
  const t = $("#toast");
  if (!t) return;
  t.textContent = msg;
  t.className = "toast show" + (isErr ? " err" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.className = "toast"; }, isErr ? 3800 : 2800);
}

async function api(path, opts = {}) {
  const o = Object.assign({}, opts);
  if (o.json !== undefined) {
    o.headers = Object.assign({ "Content-Type": "application/json" }, o.headers || {});
    o.body = JSON.stringify(o.json);
    delete o.json;
  }
  const token = localStorage.getItem("msu2_token");
  if (token) o.headers = Object.assign({ "X-API-Token": token }, o.headers || {});
  const r = await fetch(path, o);
  const ct = r.headers.get("content-type") || "";
  if (!r.ok) {
    let msg = r.status + " " + r.statusText;
    try { const j = await r.json(); if (j && j.error) msg = j.error; } catch (e) { /* ignore */ }
    throw new Error(msg);
  }
  if (ct.includes("application/json")) return r.json();
  return r;
}

function closeModal() {
  const m = $("#modal");
  if (!m) return;
  m.classList.add("hidden");
  m.innerHTML = "";
  m.onclick = null;
}

function modalConfirm(title, text, okLabel = "确定", danger = false) {
  return new Promise((resolve) => {
    const m = $("#modal");
    m.innerHTML = `<div class="modal-card"><h3>${esc(title)}</h3><p>${esc(text)}</p>`
      + `<div class="btn-row"><button class="btn" data-m="cancel">取消</button>`
      + `<button class="btn ${danger ? "danger" : "primary"}" data-m="ok">${esc(okLabel)}</button></div></div>`;
    m.classList.remove("hidden");
    m.onclick = (e) => {
      const b = e.target.closest("[data-m]");
      if (!b && e.target !== m) return;
      const v = b ? b.dataset.m : "cancel";
      m.classList.add("hidden"); m.onclick = null;
      resolve(v === "ok");
    };
  });
}

function modalPrompt(title, text, value = "") {
  return new Promise((resolve) => {
    const m = $("#modal");
    m.innerHTML = `<div class="modal-card"><h3>${esc(title)}</h3><p>${esc(text)}</p>`
      + `<input type="text" id="modalInput" value="${esc(value)}">`
      + `<div class="btn-row" style="margin-top:14px"><button class="btn" data-m="cancel">取消</button>`
      + `<button class="btn primary" data-m="ok">确定</button></div></div>`;
    m.classList.remove("hidden");
    const inp = $("#modalInput"); inp.focus(); inp.select();
    const done = (v) => { m.classList.add("hidden"); m.onclick = null; inp.onkeydown = null; resolve(v); };
    inp.onkeydown = (e) => { if (e.key === "Enter") done(inp.value); if (e.key === "Escape") done(null); };
    m.onclick = (e) => {
      const b = e.target.closest("[data-m]");
      if (!b && e.target !== m) return;
      done((b && b.dataset.m === "ok") ? inp.value : null);
    };
  });
}

/* ======================================================================
 * 2. theme (dark / light / auto)
 * ==================================================================== */
const THEME_KEY = "msu2_theme";

function themePref() {
  try { return localStorage.getItem(THEME_KEY) || "dark"; } catch (e) { return "dark"; }
}
function resolvedTheme(pref = themePref()) {
  if (pref === "auto") {
    return (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
  }
  return pref === "light" ? "light" : "dark";
}
function applyTheme() {
  const pref = themePref();
  const theme = resolvedTheme(pref);
  document.documentElement.dataset.theme = theme;
  document.documentElement.dataset.themePref = pref;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", theme === "dark" ? "#0a0c11" : "#eef2f7");
  const btn = $("#themeToggle");
  if (btn) btn.title = theme === "dark" ? "切换到浅色模式" : "切换到深色模式";
  $$("button[data-theme-pref]").forEach((b) => b.classList.toggle("active", b.dataset.themePref === pref));
}
function setThemePref(pref) {
  try { localStorage.setItem(THEME_KEY, pref); } catch (e) { /* ignore */ }
  applyTheme();
}
function initTheme() {
  applyTheme();
  if (window.matchMedia) {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const handler = () => { if (themePref() === "auto") applyTheme(); };
    if (mq.addEventListener) mq.addEventListener("change", handler);
    else if (mq.addListener) mq.addListener(handler);
  }
}

/* ======================================================================
 * 3. global state & polling
 * ==================================================================== */
const S = {
  state: null,
  metrics: null,
  templates: null,
  templateCategories: [],
  tplFilter: "全部",
  tplQuery: "",
  deviceId: localStorage.getItem("msu2_device") || null,
  view: "dashboard",
  // editor
  layout: null,
  layoutDirty: false,
  selectedWid: null,
  zoom: 4,
  zoomMode: "fit",
  snap: 1,
  editorTab: localStorage.getItem("msu2_editor_tab") || "palette",
  previewMode: "live",
  history: [],
  future: [],
  editorPreviewUrl: null,
  previewTimer: null,
  editSnap: null,
  trashCount: 0,
  // media / device / settings
  mediaSel: new Set(),
  sfr: null,
  flash: null,
  logs: null,
  dockObjUrl: null,
  dockCollapsed: localStorage.getItem("msu2_dock_collapsed") === "1",
  dockPos: (() => { try { return JSON.parse(localStorage.getItem("msu2_dock_pos") || "null"); } catch (e) { return null; } })(),
  dockSuppressClick: false,
  settingsPreview: null,
};

const VIEW_META = {
  dashboard: ["总览", "实时画面、设备状态与主机监控"],
  editor: ["布局编辑", "拖拽设计屏幕布局，实时预览真实数据"],
  media: ["媒体库", "图片、GIF、视频播放与投屏"],
  pages: ["页面轮播", "页面顺序、时长与自动轮播"],
  device: ["设备信息", "寄存器、Flash、触摸按键与运行日志"],
  settings: ["设置", "全局参数与每台设备的显示设置"],
  api: ["API 接口", "REST 与事件流接口"],
};

const METRIC_OPTIONS = [
  ["cpu", "CPU 使用率"], ["mem", "内存使用率"], ["swap", "Swap 使用率"], ["disk", "根磁盘使用率"],
  ["temp", "CPU 温度"], ["net_down", "网络下行速率"], ["net_up", "网络上行速率"],
  ["disk_read", "磁盘读取速率"], ["disk_write", "磁盘写入速率"], ["load1", "Load 1m"],
  ["cpu_freq", "CPU 频率"], ["battery", "电池电量"], ["ping", "Ping 延迟"],
  ["uptime", "运行时长"], ["processes", "进程数"],
];

const PALETTE = [
  ["metric", "指标卡"], ["text", "文本"], ["clock", "时钟"], ["process", "进程榜"],
  ["sparkline", "趋势图"], ["bar", "进度条"], ["gauge", "仪表"], ["list", "列表"],
  ["marquee", "跑马灯"], ["qr", "二维码"], ["image", "图片"], ["rect", "色块"],
];

const WIDGET_NAMES = {
  metric: "指标卡", text: "文本", clock: "时钟", process: "进程榜", sparkline: "趋势图",
  bar: "进度条", gauge: "仪表", list: "列表", marquee: "跑马灯", qr: "二维码",
  image: "图片", rect: "色块",
};

/* inline SVG icon set (kept local; no external assets) */
const ICON_PATHS = {
  metric: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 15v-4M12 16V8M17 13v-2"/>',
  text: '<path d="M5 6h14M12 6v13M9 19h6"/>',
  clock: '<circle cx="12" cy="12" r="8"/><path d="M12 7v5l3 2"/>',
  process: '<path d="M4 7h4M10 7h10M4 12h7M10 12h10M4 17h5M10 17h10"/>',
  sparkline: '<path d="M3 17l5-6 4 3 5-8 4 4"/>',
  bar: '<rect x="3" y="6" width="18" height="4" rx="1"/><rect x="3" y="14" width="12" height="4" rx="1"/>',
  gauge: '<path d="M4 16a8 8 0 1 1 16 0"/><path d="M12 16l4-5"/>',
  list: '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
  marquee: '<path d="M3 12h18M6 8l-3 4 3 4M18 8l3 4-3 4"/>',
  qr: '<rect x="4" y="4" width="6" height="6"/><rect x="14" y="4" width="6" height="6"/><rect x="4" y="14" width="6" height="6"/><path d="M14 14h3v3h-3zM19 19h1"/>',
  image: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="M21 15l-5-5-9 9"/>',
  rect: '<rect x="4" y="6" width="16" height="12" rx="2"/>',
};
function widIcon(type) {
  return `<svg viewBox="0 0 24 24" aria-hidden="true">${ICON_PATHS[type] || ICON_PATHS.text}</svg>`;
}
const ICON_LAYOUT = '<svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M3 20h18M8 16v4M16 16v4"/></svg>';
const ICON_COPY = '<svg viewBox="0 0 24 24"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/></svg>';
const ICON_TRASH = '<svg viewBox="0 0 24 24"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/></svg>';
const ICON_EYE = '<svg viewBox="0 0 24 24"><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12z"/><circle cx="12" cy="12" r="2.5"/></svg>';
const ICON_EYE_OFF = '<svg viewBox="0 0 24 24"><path d="M3 3l18 18M10.6 6.2A10 10 0 0 1 12 6c6.5 0 10 6 10 6a17 17 0 0 1-3.2 4.1M6.5 7.6A16 16 0 0 0 2 12s3.5 6 10 6a9.8 9.8 0 0 0 4.4-1"/></svg>';
const ICON_UNDO = '<svg viewBox="0 0 24 24"><path d="M9 7L4 12l5 5"/><path d="M4 12h10a6 6 0 0 1 0 12h-2"/></svg>';
const ICON_REDO = '<svg viewBox="0 0 24 24"><path d="M15 7l5 5-5 5"/><path d="M20 12H10a6 6 0 0 0 0 12h2"/></svg>';

function currentDevice() {
  const list = (S.state && S.state.devices) || [];
  return list.find((d) => d.id === S.deviceId) || list[0] || null;
}
function currentPageOf(dev) {
  if (!dev) return null;
  const pages = (S.state && S.state.pages) || [];
  return pages.find((p) => p.id === dev.settings.active_page) || pages.find((p) => p.enabled) || pages[0] || null;
}

async function loadState() {
  try {
    const st = await api("/api/state");
    S.state = st;
    if (!st.devices.some((d) => d.id === S.deviceId)) S.deviceId = st.devices[0] ? st.devices[0].id : null;
    if (S.deviceId) localStorage.setItem("msu2_device", S.deviceId);
    renderHeader();
    if (S.view === "dashboard") tickDashboard();
    else if (S.view === "media") tickMedia();
    else if (S.view === "pages") tickPages();
    else if (S.view === "device") tickDevice();
    if (S.view === "settings" && $("#devFlip")) {
      const ov = settingsOverridesFromForm();
      refreshDock(ov);
      updateDockBadge(ov);
    } else {
      refreshDock();
    }
  } catch (e) {
    const pill = $("#connPill");
    if (pill) { pill.className = "pill bad"; pill.innerHTML = '<span class="dot"></span><span>服务不可达</span>'; }
  }
}

async function loadMetrics() {
  try {
    S.metrics = await api("/api/metrics");
    if (S.view === "dashboard") tickMetrics();
  } catch (e) { /* ignore */ }
}

/* ======================================================================
 * 4. header / navigation / persistent virtual-screen dock
 * ==================================================================== */
function renderHeader() {
  const dev = currentDevice();
  const meta = VIEW_META[S.view] || ["", ""];
  $("#viewTitle").textContent = meta[0];
  $("#viewSub").textContent = meta[1];
  const picker = $("#devicePicker");
  const devs = (S.state && S.state.devices) || [];
  picker.innerHTML = devs.length > 1 ? devs.map((d) =>
    `<button class="dev-chip ${d.id === S.deviceId ? "active" : ""}" data-action="select-device" data-id="${esc(d.id)}">`
    + `<i class="dot ${d.connected ? "ok" : "bad"}"></i>${esc(d.name)}</button>`).join("") : "";
  const pill = $("#connPill");
  if (!dev) {
    pill.className = "pill bad";
    pill.innerHTML = '<span class="dot"></span><span>未检测到设备</span>';
  } else if (dev.connected) {
    const info = dev.info || {};
    pill.className = "pill ok";
    pill.innerHTML = `<span class="dot"></span><span>${esc(dev.port)} · MSN ${esc(info.msn_version || "?")} · ${info.lcd_width}×${info.lcd_height}</span>`;
  } else {
    pill.className = "pill bad";
    pill.innerHTML = '<span class="dot"></span><span>设备已断开</span>';
  }
  const foot = $("#sideFoot");
  if (foot) {
    const app = (S.state && S.state.app) || {};
    foot.innerHTML = `<div class="foot-line">v${esc(app.version || "")} · ${app.sim ? "SIM" : "USB"} · 8095</div>`
      + `<div class="foot-line">${esc(app.data_dir || "")}</div>`;
  }
  updateRotToggle();
}

// Topbar pill reflecting settings.rotation_enabled; clicking it toggles rotation
// without navigating away (works on every view).
function updateRotToggle() {
  const btn = $("#rotToggle");
  if (!btn) return;
  const settings = (S.state && S.state.settings) || {};
  const on = !!settings.rotation_enabled;
  const pinned = settings.pinned_page || "";
  btn.className = "pill rot-toggle" + (pinned ? " lock" : on ? " ok" : "");
  const txt = $("#rotToggleText");
  if (txt) txt.textContent = pinned ? "已固定" : (on ? "轮播 开" : "轮播 关");
  btn.title = pinned ? `已固定页面「${pageName(pinned)}」（点击恢复自动轮播）`
    : (on ? "自动轮播已开启（点击暂停）" : "自动轮播已暂停（点击开启）");
}

function clampDockPos(pos) {
  const dock = $("#screenDock");
  if (!dock || !pos) return null;
  const w = dock.offsetWidth || 250;
  const h = dock.offsetHeight || 200;
  const maxX = Math.max(4, window.innerWidth - w - 4);
  const maxY = Math.max(4, window.innerHeight - h - 4);
  return { left: clamp(Math.round(pos.left), 4, maxX), top: clamp(Math.round(pos.top), 4, maxY) };
}

// Virtual-screen dock is anchored bottom-left in CSS by default; once the user
// drags it we store {left, top} in localStorage (msu2_dock_pos) and apply it here.
function applyDockPos() {
  const dock = $("#screenDock");
  if (!dock) return;
  if (S.dockPos && typeof S.dockPos.left === "number" && typeof S.dockPos.top === "number") {
    const p = clampDockPos(S.dockPos);
    dock.style.left = p.left + "px";
    dock.style.top = p.top + "px";
    dock.style.right = "auto";
    dock.style.bottom = "auto";
  } else {
    dock.style.left = "";
    dock.style.top = "";
    dock.style.right = "";
    dock.style.bottom = "";
  }
}

// Pointer-based drag for the dock header: 4px threshold distinguishes a click
// (collapse/expand) from a drag, clamps inside the viewport, persists position;
// double-click clears the stored position back to bottom-left.
function bindDockDrag(head) {
  if (!head || head.dataset.dragBound === "1") return;
  head.dataset.dragBound = "1";
  let drag = null;
  head.addEventListener("pointerdown", (e) => {
    if (e.button !== undefined && e.button !== 0) return;
    const dock = $("#screenDock");
    if (!dock) return;
    const rc = dock.getBoundingClientRect();
    drag = { startX: e.clientX, startY: e.clientY, offX: e.clientX - rc.left, offY: e.clientY - rc.top, moved: false };
    try { head.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
  });
  head.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.startX, dy = e.clientY - drag.startY;
    if (!drag.moved && Math.hypot(dx, dy) < 4) return;
    drag.moved = true;
    const dock = $("#screenDock");
    if (!dock) return;
    dock.classList.add("dragging");
    S.dockPos = clampDockPos({ left: e.clientX - drag.offX, top: e.clientY - drag.offY });
    applyDockPos();
  });
  const end = (e) => {
    if (!drag) return;
    const moved = drag.moved;
    drag = null;
    const dock = $("#screenDock");
    if (dock) dock.classList.remove("dragging");
    try { head.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    if (moved) {
      S.dockSuppressClick = true;
      setTimeout(() => { S.dockSuppressClick = false; }, 60);
      try { localStorage.setItem("msu2_dock_pos", JSON.stringify(S.dockPos)); } catch (err2) { /* ignore */ }
    }
  };
  head.addEventListener("pointerup", end);
  head.addEventListener("pointercancel", end);
  head.addEventListener("dblclick", (e) => {
    e.preventDefault(); e.stopPropagation();
    S.dockPos = null;
    try { localStorage.removeItem("msu2_dock_pos"); } catch (err) { /* ignore */ }
    applyDockPos();
  });
}

function ensureDock() {
  if ($("#screenDock")) return;
  const el = document.createElement("div");
  el.id = "screenDock";
  el.className = "screen-dock hidden";
  el.innerHTML = `<div class="dock-head" data-action="dock-toggle" title="拖动移动 · 点击折叠 · 双击复位">`
    + `<span class="dock-title">虚拟屏幕</span><span class="badge" id="dockBadge"></span></div>`
    + `<div class="dock-body"><div class="dock-screen"><img id="dockImg" alt="虚拟屏幕"></div>`
    + `<div class="dock-foot" id="dockFoot"></div></div>`;
  document.body.appendChild(el);
  bindDockDrag(el.querySelector(".dock-head"));
  applyDockPos();
}

/** URL for the "what the real panel shows" simulation (live data + transforms). */
function simulatedUrl(overrides, extra) {
  const dev = currentDevice();
  if (!dev) return null;
  const q = new URLSearchParams({ scale: "2", t: String(Date.now()) });
  if (overrides) {
    for (const [k, v] of Object.entries(overrides)) {
      if (v === undefined || v === null) continue;
      q.set(k, typeof v === "boolean" ? (v ? "1" : "0") : v);
    }
  }
  if (extra) for (const [k, v] of Object.entries(extra)) q.set(k, v);
  return `/api/devices/${encodeURIComponent(dev.id)}/simulated.png?${q}`;
}

function refreshDock(overrides) {
  ensureDock();
  const dock = $("#screenDock");
  const dev = currentDevice();
  // In the layout editor the canvas itself is the live preview; a floating dock
  // would cover the inspector, so it stays hidden there.
  if (S.view === "dashboard" || S.view === "editor" || !dev) { dock.classList.add("hidden"); return; }
  dock.classList.remove("hidden");
  dock.classList.toggle("collapsed", S.dockCollapsed);
  applyDockPos();
  const badge = $("#dockBadge");
  const ds = dev.settings || {};
  const tags = [];
  if (ds.flip) tags.push("180° 翻转");
  tags.push(ds.orientation === "portrait" ? "竖屏" : "横屏");
  if (ds.mirror_h || ds.mirror_v) tags.push("镜像");
  badge.textContent = tags.join(" · ");
  const page = currentPageOf(dev);
  $("#dockFoot").textContent = `${dev.name} · ${page ? page.name : "无页面"}`;
  const img = $("#dockImg");
  if (img) img.src = simulatedUrl(overrides) || "";
}

function switchView(name) {
  if (!VIEW_META[name]) return;
  S.view = name;
  localStorage.setItem("msu2_view", name);
  $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.nav === name));
  renderHeader();
  const root = $("#viewRoot");
  root.scrollTop = 0;
  root.classList.toggle("editor-root", name === "editor");
  if (name === "dashboard") renderDashboard();
  else if (name === "editor") openEditor();
  else if (name === "media") renderMedia();
  else if (name === "pages") renderPages();
  else if (name === "device") renderDevice();
  else if (name === "settings") renderSettings();
  else if (name === "api") renderApi();
  refreshDock();
}

/* ======================================================================
 * 5. dashboard view
 * ==================================================================== */
// Shared playback progress bar used on dashboard + media library: title,
// playlist index (2 / 5), current item, elapsed/duration, prev/next (playlists)
// and pause/resume + stop (which returns to page rotation).
function playbackBarHtml(pb) {
  if (!pb || !pb.active) return "";
  let pct = 0;
  if (pb.duration && pb.position != null) pct = clamp(pb.position / Math.max(0.01, pb.duration) * 100, 0, 100);
  const kindLabel = pb.playlist_name ? "播放列表" : ({ slideshow: "幻灯片", image: "图片", gif: "GIF", video: "视频" }[pb.kind] || pb.kind);
  const title = pb.playlist_name ? `正在播放：${pb.playlist_name}` : `正在播放：${pb.title || pb.current_name || ""}`;
  const idx = (pb.total || 0) > 1 ? `<span class="badge">${(pb.index || 0) + 1} / ${pb.total}</span>` : "";
  const cur = (pb.total || 0) > 1 && pb.current_name ? `<span class="pb-cur" title="${esc(pb.current_name)}">${esc(pb.current_name)}</span>` : "";
  const timeTxt = pb.duration ? `<span class="mono small">${Number(pb.position || 0).toFixed(1)} / ${Number(pb.duration).toFixed(1)}s</span>` : "";
  const progress = pb.duration ? `<div class="progress"><i style="width:${pct}%"></i></div>` : "";
  const skip = pb.can_skip
    ? `<button class="btn sm" data-action="pb-prev" title="上一项">⏮ 上一项</button><button class="btn sm" data-action="pb-next" title="下一项">下一项 ⏭</button>`
    : "";
  const badges = [pb.kind, pb.paused ? "已暂停" : "", pb.loop ? "循环" : "播完停止"].filter(Boolean).join(" · ");
  return `<div class="playback-bar"><span class="pb-title">${esc(title)}</span>`
    + `<span class="badge accent">${esc(kindLabel)}</span>${idx}${cur}`
    + `<span class="badge">${esc(badges)}</span>${timeTxt}${progress}${skip}`
    + `<button class="btn sm" data-action="pb-toggle">${pb.paused ? "▶ 继续" : "⏸ 暂停"}</button>`
    + `<button class="btn sm danger" data-action="pb-stop">⏹ 停止并回轮播</button>`
    + (pb.error ? `<span class="badge danger">${esc(pb.error)}</span>` : "")
    + `</div>`;
}

function renderDashboard() {
  const root = $("#viewRoot");
  const dev = currentDevice();
  if (!dev) {
    root.innerHTML = `<div class="card" style="padding:48px;text-align:center">`
      + `<h2>未检测到 MSU2 设备</h2>`
      + `<p class="sub" style="margin-top:8px">把 USB 小屏插入主机后会自动发现（每秒扫描一次）。也可以点击下方按钮立即重新扫描。</p>`
      + `<div class="btn-row" style="justify-content:center;margin-top:16px">`
      + `<button class="btn primary" data-action="rescan">重新扫描</button></div></div>`;
    return;
  }
  root.innerHTML = `
  <div class="dash-grid">
    <section class="card preview-card">
      <div class="card-head"><h2>实时画面</h2><span class="badge accent" id="dashRes">${dev.info.lcd_width}×${dev.info.lcd_height}</span></div>
      <div class="screen-wrap"><img id="livePreview" class="screen-img" alt="屏幕预览"></div>
      <div class="preview-meta" id="dashMeta"></div>
      <div class="btn-row">
        <button class="btn" data-action="flip">翻转 180°</button>
        <button class="btn" data-action="clear">清屏</button>
        <button class="btn" data-action="page-prev">上一页</button>
        <button class="btn" data-action="page-next">下一页</button>
        <button class="btn" data-action="rescan">扫描设备</button>
        <button class="btn" data-action="reconnect">重连</button>
      </div>
      <div id="playbackBar"></div>
    </section>
    <section class="card">
      <div class="card-head"><h2>设备状态</h2><span class="badge" id="dashDevBadge"></span></div>
      <dl class="kv" id="dashKv"></dl>
      <div class="divider"></div>
      <div class="field-row" style="margin-bottom:4px">
        <label style="flex:0 0 auto">亮度 <span class="mono" id="brightVal"></span></label>
        <input type="range" id="dashBright" min="10" max="100" step="5" style="flex:1">
      </div>
      <div class="divider"></div>
      <div class="row" style="justify-content:space-between;margin-bottom:8px">
        <h3 style="margin:0">页面</h3>
        <label class="check-wrap"><input type="checkbox" id="rotEnable"> <span>自动轮播</span></label>
      </div>
      <div class="chips" id="pageChips"></div>
    </section>
  </div>
  <div class="metrics-grid" id="metricsGrid"></div>
  <div class="two-col">
    <section class="card"><div class="card-head"><h2>进程榜 · CPU</h2><span class="badge" id="procCount"></span></div><div id="topCpu"></div></section>
    <section class="card"><div class="card-head"><h2>进程榜 · 内存</h2></div><div id="topMem"></div></section>
  </div>`;
  const bright = $("#dashBright");
  bright.onchange = async () => {
    try {
      await api("/api/settings", { method: "POST", json: { brightness: Number(bright.value) } });
      toast("亮度已更新");
      loadState();
    } catch (e) { toast(e.message, true); }
  };
  const rot = $("#rotEnable");
  rot.onchange = async () => {
    try {
      await api("/api/settings", { method: "POST", json: { rotation_enabled: rot.checked } });
      toast(rot.checked ? "已开启自动轮播" : "已关闭自动轮播");
      loadState();
    } catch (e) { toast(e.message, true); }
  };
  tickDashboard();
  if (S.metrics) tickMetrics();
}

function tickDashboard() {
  if (S.view !== "dashboard") return;
  const dev = currentDevice();
  if (!dev) return;
  const img = $("#livePreview");
  if (!img) { renderDashboard(); return; }
  img.src = `/api/devices/${encodeURIComponent(dev.id)}/preview.png?scale=4&t=${Date.now()}`;
  const info = dev.info || {}, st = dev.stats || {}, ds = dev.settings || {};
  const settings = (S.state && S.state.settings) || {};
  const meta = $("#dashMeta");
  if (meta) {
    meta.innerHTML = `<span>帧 #${st.frames || 0}</span><span>${st.last_frame_ms ?? "—"} ms</span>`
      + `<span>${fmtBytes(st.last_frame_bytes || 0)}</span>`
      + `<span>刷新 ${fmtAge(st.last_frame_age)} 前</span>`
      + `<span>${ds.flip ? "180° 翻转" : "正向"}</span>`;
  }
  const kv = $("#dashKv");
  if (kv) {
    const pg = currentPageOf(dev);
    const rows = [
      ["端口", dev.port], ["固件", "MSN " + (info.msn_version || "?")],
      ["分辨率", `${info.lcd_width}×${info.lcd_height}`], ["Flash", info.flash_name || "—"],
      ["UID", (info.uid || "—").slice(0, 20)], ["当前页面", pg ? pg.name : "—"],
      ["方向", ds.flip ? "反向 180°" : "正向"], ["触摸", dev.touch && dev.touch.last_event ? `${dev.touch.last_event}` : "—"],
    ];
    kv.innerHTML = rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
  }
  const badge = $("#dashDevBadge");
  if (badge) { badge.textContent = dev.connected ? "在线" : "离线"; badge.className = "badge " + (dev.connected ? "accent" : "danger"); }
  const br = $("#dashBright");
  if (br && document.activeElement !== br) br.value = settings.brightness ?? 100;
  const bv = $("#brightVal");
  if (bv) bv.textContent = (settings.brightness ?? 100) + "%";
  const rot = $("#rotEnable");
  if (rot) rot.checked = !!settings.rotation_enabled;
  const chips = $("#pageChips");
  if (chips) {
    const pages = ((S.state && S.state.pages) || []).filter((p) => p.enabled);
    chips.innerHTML = pages.map((p) => `<button class="chip ${p.id === ds.active_page ? "active" : ""}" data-action="set-page" data-id="${esc(p.id)}">${esc(p.name)}</button>`).join("") || '<span class="muted small">暂无启用页面</span>';
  }
  const pbar = $("#playbackBar");
  if (pbar) {
    const pb = dev.playback;
    pbar.innerHTML = (pb && pb.active) ? playbackBarHtml(pb) : "";
  }
}

function metricCardHtml(label, value, sub, pct, color) {
  const bar = pct == null ? "" : `<div class="m-bar"><i style="width:${clamp(pct, 0, 100)}%;background:${color}"></i></div>`;
  return `<div class="metric-card"><div class="m-label"><span>${esc(label)}</span></div>`
    + `<div class="m-value" style="color:${color}">${esc(value)}</div>`
    + `<div class="m-sub">${esc(sub || "")}</div>${bar}</div>`;
}

function tickMetrics() {
  if (S.view !== "dashboard") return;
  const m = S.metrics;
  if (!m) return;
  const grid = $("#metricsGrid");
  if (grid) {
    const cores = (m.cpu_cores || []).map((c) => Math.round(c)).join(" ");
    const netVal = `↓ ${fmtRate(m.net_down)}`;
    grid.innerHTML = [
      metricCardHtml("CPU", `${Math.round(m.cpu)}%`, `${cores}`, m.cpu, "var(--green)"),
      metricCardHtml("内存", `${Math.round(m.mem)}%`, `${fmtBytes(m.mem_used)} / ${fmtBytes(m.mem_total)}`, m.mem, "var(--blue)"),
      metricCardHtml("Swap", `${Math.round(m.swap)}%`, `${fmtBytes(m.swap_used)} / ${fmtBytes(m.swap_total)}`, m.swap, "var(--violet)"),
      metricCardHtml("磁盘 /", `${Math.round(m.disk)}%`, `${fmtBytes(m.disk_used)} / ${fmtBytes(m.disk_total)}`, m.disk, "var(--amber)"),
      metricCardHtml("温度", m.temp == null ? "N/A" : `${Math.round(m.temp)}°C`, `Load ${m.load1} · 运行 ${fmtDur(m.uptime)}`, m.temp == null ? 0 : m.temp, "var(--orange)"),
      metricCardHtml("网络", netVal, `↑ ${fmtRate(m.net_up)} · 共 ${fmtBytes((m.net_total_recv || 0) + (m.net_total_sent || 0))}`, null, "var(--violet)"),
    ].join("");
  }
  const procCount = $("#procCount");
  if (procCount) procCount.textContent = `${m.processes || 0} 个进程`;
  const mk = (rows, sortKey) => {
    if (!rows || !rows.length) return '<div class="muted small">暂无数据</div>';
    return `<table class="proc-table"><thead><tr><th></th><th>进程</th><th>CPU</th><th>内存</th><th>RSS</th></tr></thead><tbody>`
      + rows.slice(0, 6).map((r, i) => `<tr><td class="rank">${i + 1}</td>`
        + `<td class="name">${esc(r.name)}</td>`
        + `<td style="color:${sortKey === "cpu" ? "var(--green)" : "inherit"}">${Number(r.cpu).toFixed(1)}%</td>`
        + `<td style="color:${sortKey === "mem" ? "var(--blue)" : "inherit"}">${Number(r.mem).toFixed(1)}%</td>`
        + `<td>${fmtBytes(r.rss)}</td></tr>`).join("") + `</tbody></table>`;
  };
  const c = $("#topCpu"), mm = $("#topMem");
  if (c) c.innerHTML = mk(m.top_cpu, "cpu");
  if (mm) mm.innerHTML = mk(m.top_mem, "mem");
}


/* ======================================================================
 * 6. layout editor view
 * ==================================================================== */
const COLOR_PRESETS = ["#ffffff", "#e8edf5", "#8b96a8", "#5eead4", "#34d399", "#38bdf8",
  "#fbbf24", "#fb923c", "#f472b6", "#a78bfa", "#000000"];

function newLayoutId(name) {
  const base = String(name || "layout").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 24) || "layout";
  return base + "-" + Math.random().toString(36).slice(2, 6);
}

function defaultWidget(type) {
  const id = "w" + Math.random().toString(36).slice(2, 7);
  const base = { id, type, x: 8, y: 8, w: 70, h: 18 };
  switch (type) {
    case "metric": return Object.assign(base, { metric: "cpu", label: "CPU", color: "#5eead4", font_size: 11, show_bar: true, show_label: true, show_value: true });
    case "text": return Object.assign(base, { w: 80, h: 12, text: "{hostname}", font_size: 9, color: "#e8edf5", align: "left" });
    case "clock": return Object.assign(base, { w: 80, h: 40, format: "%H:%M", font_size: 26, color: "#e8edf5", align: "center", family: "mono", bold: true });
    case "process": return Object.assign(base, { w: 150, h: 60, sort: "cpu", top_n: 4, font_size: 9, header: true, color: "#e8edf5", accent_color: "#5eead4" });
    case "sparkline": return Object.assign(base, { w: 70, h: 20, metric: "cpu", color: "#5eead4" });
    case "bar": return Object.assign(base, { w: 100, h: 14, metric: "cpu", label: "CPU", color: "#5eead4", show_value: true });
    case "gauge": return Object.assign(base, { w: 48, h: 48, metric: "cpu", color: "#5eead4", label: "CPU" });
    case "list": return Object.assign(base, { w: 150, h: 34, source: "disks", top_n: 2, font_size: 9, header: false, color: "#e8edf5", accent_color: "#fbbf24" });
    case "marquee": return Object.assign(base, { w: 150, h: 22, text: "Hello MSU2", font_size: 14, color: "#5eead4", speed: 40 });
    case "qr": return Object.assign(base, { w: 60, h: 60, text: "http://{ip}:8095", color: "#ffffff" });
    case "image": return Object.assign(base, { w: 60, h: 60, fit: "cover", media_id: ((S.state && S.state.media && S.state.media[0] && S.state.media[0].id) || "") });
    case "rect": return Object.assign(base, { w: 40, h: 10, color: "#1c212c" });
    default: return Object.assign(base, { text: "text" });
  }
}

function layerLabel(w) {
  switch (w.type) {
    case "metric": case "bar": case "gauge": case "sparkline":
      return (WIDGET_NAMES[w.type] || w.type) + " · " + (w.label || w.metric || "");
    case "text": return "文本 · " + String(w.text || "").slice(0, 16);
    case "process": return "进程榜 · " + (w.sort === "mem" ? "内存" : "CPU");
    case "list": return "列表 · " + (w.source === "sensors" ? "传感器" : "磁盘");
    case "marquee": return "跑马灯 · " + String(w.text || "").slice(0, 12);
    case "clock": return "时钟 · " + (w.format || "%H:%M");
    case "qr": return "二维码";
    case "image": return "图片";
    case "rect": return "色块";
    default: return widgetTag(w);
  }
}

function widgetTag(w) {
  const name = WIDGET_NAMES[w.type] || w.type;
  if (["metric", "bar", "gauge", "sparkline"].includes(w.type)) return name + " · " + (w.metric || "");
  if (w.type === "text") return name + " · " + String(w.text || "").slice(0, 14);
  if (w.type === "process") return name + " · " + (w.sort || "cpu");
  return name;
}

function layoutSelectOptionsHtml(lay, layouts) {
  const has = layouts.some((l) => l.id === lay.id);
  const opts = has ? layouts : [{ id: lay.id, name: lay.name, width: lay.width, height: lay.height }].concat(layouts);
  return opts.map((l) => `<option value="${esc(l.id)}" ${l.id === lay.id ? "selected" : ""}>${esc(l.name)} (${l.width}×${l.height})</option>`).join("");
}

async function openEditor(layoutId) {
  const root = $("#viewRoot");
  if (!S.layout || layoutId) {
    let lid = layoutId || localStorage.getItem("msu2_editor_layout") || "overview";
    const known = (S.state && S.state.layouts) || [];
    if (known.length && !known.some((l) => l.id === lid)) lid = known[0].id;
    try {
      const r = await api("/api/layouts/" + encodeURIComponent(lid));
      S.layout = r.layout;
    } catch (e) {
      try {
        const list = await api("/api/layouts");
        lid = list.layouts[0] && list.layouts[0].id;
        const r = await api("/api/layouts/" + encodeURIComponent(lid));
        S.layout = r.layout;
      } catch (e2) {
        root.innerHTML = '<div class="card">没有可用布局</div>';
        return;
      }
    }
    S.selectedWid = null; S.history = []; S.future = []; S.layoutDirty = false;
    S.zoomMode = "fit";
    localStorage.setItem("msu2_editor_layout", S.layout.id);
  }
  if (!S.templates) await ensureTemplates();
  renderEditor();
  refreshEditorPreview();
  refreshTrashBadge();
}

function renderEditor() {
  const root = $("#viewRoot");
  const lay = S.layout;
  if (!lay) return;
  const layouts = (S.state && S.state.layouts) || [];
  const isPortrait = lay.width === 80 && lay.height === 160;
  root.classList.add("editor-root");
  root.innerHTML = `
  <div class="editor-page">
    <div class="editor-bar">
      <div class="grp">
        <select id="edLayoutSel" title="切换布局">${layoutSelectOptionsHtml(lay, layouts)}</select>
        <input type="text" id="edName" class="layout-name" value="${esc(lay.name || "")}" placeholder="布局名称" title="布局名称">
        <span class="badge warn hidden" id="edDirty">未保存</span>
      </div>
      <span class="bar-sep"></span>
      <div class="grp">
        <button class="btn sm" data-ed="new" title="新建空白布局">＋ 新建</button>
        <button class="btn sm" data-ed="dup" title="复制当前布局">复制</button>
        <button class="btn sm" data-open-templates title="打开模板库">模板库</button>
        <button class="btn sm" data-open-trash title="回收站：恢复误删的布局">回收站<span class="badge hidden" id="trashCount" style="margin-left:2px"></span></button>
        <button class="icon-btn danger" data-ed="del" title="移到回收站" aria-label="移到回收站">${ICON_TRASH}</button>
      </div>
      <span class="bar-sep"></span>
      <div class="grp">
        <span class="seg" id="edOrient">
          <button data-orient="160x80" class="${!isPortrait ? "active" : ""}" title="横屏 160×80">横屏</button>
          <button data-orient="80x160" class="${isPortrait ? "active" : ""}" title="竖屏 80×160">竖屏</button>
        </span>
      </div>
      <span class="spacer"></span>
      <div class="grp">
        <button class="btn sm" data-ed="undo" id="edUndo" title="撤销 (Ctrl+Z)">${ICON_UNDO}</button>
        <button class="btn sm" data-ed="redo" id="edRedo" title="重做 (Ctrl+Y)">${ICON_REDO}</button>
        <button class="btn" data-ed="save" title="保存布局 (Ctrl+S)">保存</button>
        <button class="btn primary" data-ed="apply" title="保存并把设备切到这个布局的页面">保存并应用</button>
      </div>
    </div>
    <div class="editor-workspace">
      <aside class="card side-panel">
        <div class="panel-tabs">
          <button class="panel-tab ${S.editorTab === "palette" ? "active" : ""}" data-etab="palette">组件库</button>
          <button class="panel-tab ${S.editorTab === "layers" ? "active" : ""}" data-etab="layers">图层 <span class="count">${(lay.widgets || []).length}</span></button>
        </div>
        <div class="panel-body" id="editorSideBody"></div>
      </aside>
      <section class="editor-canvas-col">
        <div class="canvas-stage" id="canvasStage">
          <div class="canvas-wrap" id="canvasWrap">
            <img id="editorPreview" class="canvas-bg" alt="预览">
            <div id="widgetLayer"></div>
            <div id="guideLayer"></div>
            <div class="canvas-empty ${(lay.widgets || []).length ? "hidden" : ""}" id="canvasEmpty"><strong>空布局</strong><span>从左侧「组件库」点击或拖入组件<br>或点顶部「模板库」选一个成品开始</span></div>
          </div>
        </div>
        <div class="canvas-tools">
          <div class="tool-group"><span class="tool-label">预览</span>
            <span class="seg" id="edPreviewMode">
              <button data-preview-mode="live" class="${S.previewMode !== "sim" ? "active" : ""}" title="用实时主机数据渲染">实时数据</button>
              <button data-preview-mode="sim" class="${S.previewMode === "sim" ? "active" : ""}" title="按当前设备的翻转/镜像/亮度模拟">真机效果</button>
            </span>
          </div>
          <div class="tool-group"><span class="tool-label">网格吸附</span>
            <span class="seg" id="edSnap">${[1, 2, 4].map((n) => `<button data-snap="${n}" class="${S.snap === n ? "active" : ""}" title="${n === 1 ? "不吸附网格（仍会吸附画布/组件边缘）" : "吸附到 " + n + " px 网格"}">${n === 1 ? "关" : n + "px"}</button>`).join("")}</span>
          </div>
          <span class="spacer"></span>
          <div class="tool-group">
            <span class="tool-label">缩放</span>
            <button class="btn sm ${S.zoomMode === "fit" ? "active" : ""}" data-zoom-fit title="自动适应窗口">适应</button>
            <span class="seg" id="edZoom">${[3, 4, 5, 6].map((z) => `<button data-zoom="${z}" title="${z} 倍">${z}×</button>`).join("")}</span>
            <span class="badge" id="edZoomLabel"></span>
          </div>
        </div>
      </section>
      <aside class="card inspector" id="propsPanel">
        <div class="inspector-head" id="inspectorHead"></div>
        <div class="inspector-body" id="propsBody"></div>
      </aside>
    </div>
  </div>`;
  bindEditorEvents();
  updateCanvasSize();
  renderEditorChrome();
  renderEditorSide();
  renderWidgetBoxes();
  renderProps();
}

function bindEditorEvents() {
  const root = $("#viewRoot");
  const sel = $("#edLayoutSel");
  if (sel) sel.onchange = (e) => {
    const id = e.target.value;
    if (S.layoutDirty && !confirm("当前布局有未保存修改，切换会丢失，继续？")) { e.target.value = S.layout.id; return; }
    S.layout = null;
    openEditor(id);
  };
  const nameInp = $("#edName");
  if (nameInp) nameInp.oninput = () => { S.layout.name = nameInp.value; markDirty(); const p = $("#layPropName"); if (p && document.activeElement !== p) p.value = nameInp.value; };
  $$("[data-ed]", root).forEach((b) => { b.onclick = () => editorAction(b.dataset.ed); });
  $$("[data-open-templates]", root).forEach((b) => { b.onclick = () => openTemplateLibrary(); });
  $$("[data-open-trash]", root).forEach((b) => { b.onclick = () => openTrash(); });
  $$("[data-save-template]", root).forEach((b) => { b.onclick = () => openSaveTemplateModal(); });
  $$("[data-orient]", root).forEach((b) => { b.onclick = () => setOrientation(b.dataset.orient); });
  $$("[data-zoom]", root).forEach((b) => {
    b.onclick = () => setEditorZoom(Number(b.dataset.zoom));
  });
  const fitBtn = $("[data-zoom-fit]", root);
  if (fitBtn) fitBtn.onclick = () => { S.zoomMode = "fit"; updateCanvasSize(); renderWidgetBoxes(); refreshEditorPreview(); };
  $$("[data-snap]", root).forEach((b) => {
    b.onclick = () => {
      S.snap = Number(b.dataset.snap);
      $$("[data-snap]", root).forEach((x) => x.classList.toggle("active", Number(x.dataset.snap) === S.snap));
    };
  });
  $$("[data-preview-mode]", root).forEach((b) => {
    b.onclick = () => {
      S.previewMode = b.dataset.previewMode;
      $$("[data-preview-mode]", root).forEach((x) => x.classList.toggle("active", x.dataset.previewMode === S.previewMode));
      refreshEditorPreview();
    };
  });
  $$("[data-etab]", root).forEach((b) => {
    b.onclick = () => {
      S.editorTab = b.dataset.etab;
      localStorage.setItem("msu2_editor_tab", S.editorTab);
      $$("[data-etab]", root).forEach((x) => x.classList.toggle("active", x.dataset.etab === S.editorTab));
      renderEditorSide();
    };
  });
  const layer = $("#widgetLayer");
  if (layer) layer.addEventListener("pointerdown", onWidgetPointerDown);
  const stage = $("#canvasStage");
  if (stage) {
    stage.addEventListener("dragover", (e) => { e.preventDefault(); stage.classList.add("drag-over"); });
    stage.addEventListener("dragleave", (e) => { if (!stage.contains(e.relatedTarget)) stage.classList.remove("drag-over"); });
    stage.addEventListener("drop", (e) => {
      e.preventDefault(); stage.classList.remove("drag-over");
      const raw = e.dataTransfer ? e.dataTransfer.getData("text/plain") : "";
      if (!raw || !raw.startsWith("msu2:")) return;
      const type = raw.slice(5);
      const wrap = $("#canvasWrap");
      if (!wrap || !S.layout) return;
      const rc = wrap.getBoundingClientRect();
      const px = (e.clientX - rc.left) / S.zoom;
      const py = (e.clientY - rc.top) / S.zoom;
      addWidget(type, { x: px, y: py });
    });
  }
}

function setEditorZoom(z) {
  S.zoomMode = "fixed";
  S.zoom = z;
  updateCanvasSize();
  renderWidgetBoxes();
  refreshEditorPreview();
}

function computeFitZoom() {
  const stage = $("#canvasStage");
  const lay = S.layout;
  if (!stage || !lay) return 4;
  const cs = getComputedStyle(stage);
  const padX = (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0) + 2;
  const padY = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0) + 2;
  const availW = Math.max(60, stage.clientWidth - padX);
  const availH = Math.max(60, stage.clientHeight - padY);
  const z = Math.min(availW / lay.width, availH / lay.height);
  return clamp(Math.floor(z), 1, 6);
}

function updateCanvasSize() {
  const wrap = $("#canvasWrap");
  if (!wrap || !S.layout) return;
  if (S.zoomMode === "fit") S.zoom = computeFitZoom();
  wrap.style.width = S.layout.width * S.zoom + "px";
  wrap.style.height = S.layout.height * S.zoom + "px";
  const lbl = $("#edZoomLabel");
  if (lbl) lbl.textContent = (S.zoomMode === "fit" ? "适应 · " : "") + S.zoom + "×";
  $$("[data-zoom]").forEach((b) => b.classList.toggle("active", S.zoomMode !== "fit" && Number(b.dataset.zoom) === S.zoom));
  const fitBtn = $("[data-zoom-fit]");
  if (fitBtn) fitBtn.classList.toggle("active", S.zoomMode === "fit");
}

function renderEditorChrome() {
  const dirty = $("#edDirty");
  if (dirty) dirty.classList.toggle("hidden", !S.layoutDirty);
  const undo = $("#edUndo"), redo = $("#edRedo");
  if (undo) undo.disabled = !S.history.length;
  if (redo) redo.disabled = !S.future.length;
  const nameInp = $("#edName");
  if (nameInp && document.activeElement !== nameInp) nameInp.value = (S.layout && S.layout.name) || "";
  const root = $("#viewRoot");
  if (root && S.layout) {
    const isPortrait = S.layout.width === 80 && S.layout.height === 160;
    $$("[data-orient]", root).forEach((b) => b.classList.toggle("active", (b.dataset.orient === "80x160") === isPortrait));
    const cnt = $(".panel-tab[data-etab='layers'] .count", root);
    if (cnt) cnt.textContent = String((S.layout.widgets || []).length);
  }
}

function markDirty() {
  S.layoutDirty = true;
  renderEditorChrome();
  schedulePreview(140);
}

/* ---- left rail: component palette + layers ---- */
function renderEditorSide() {
  const body = $("#editorSideBody");
  if (!body || !S.layout) return;
  const root = $("#viewRoot");
  $$("[data-etab]", root).forEach((x) => x.classList.toggle("active", x.dataset.etab === S.editorTab));
  if (S.editorTab === "layers") {
    const list = (S.layout.widgets || []).slice().reverse();
    const sel = S.selectedWid;
    if (!list.length) {
      body.innerHTML = '<div class="layer-empty">还没有组件。<br>切到「组件库」添加，或从模板库开始。</div>';
      return;
    }
    body.innerHTML = `<p class="panel-note">上层在最前。点选图层；眼睛切换显示 / 隐藏。</p>
      <div class="layer-list" id="layerList">${list.map((w) => `
        <div class="layer-item ${w.id === sel ? "selected" : ""} ${w.hidden ? "is-hidden" : ""}" data-layer-id="${esc(w.id)}">
          ${widIcon(w.type)}
          <span class="ly-name" title="${esc(widgetTag(w))} · ${w.x},${w.y} · ${w.w}×${w.h}">${esc(layerLabel(w))}</span>
          <span class="ly-btns">
            <button data-layer-act="toggle" title="${w.hidden ? "显示" : "隐藏"}">${w.hidden ? ICON_EYE_OFF : ICON_EYE}</button>
            <button data-layer-act="up" title="上移一层">↑</button>
            <button data-layer-act="down" title="下移一层">↓</button>
          </span>
        </div>`).join("")}</div>`;
    const ll = $("#layerList", body);
    if (ll) ll.onclick = (e) => {
      const row = e.target.closest("[data-layer-id]");
      if (!row) return;
      const id = row.dataset.layerId;
      const btn = e.target.closest("[data-layer-act]");
      if (btn) { e.stopPropagation(); layerAction(id, btn.dataset.layerAct); return; }
      if (S.selectedWid !== id) selectWid(id);
    };
    return;
  }
  body.innerHTML = `<p class="panel-note">组件是积木：点击或拖到画布上添加。整套成品的模板在顶部「模板库」。</p>
    <div class="palette-grid">${PALETTE.map(([t, label]) => `<button class="palette-add" data-add="${t}" draggable="true" title="点击添加到画布，或拖拽到指定位置">${widIcon(t)}<span>${esc(label)}</span></button>`).join("")}</div>
    <div class="panel-actions">
      <button class="btn sm" data-open-templates>打开模板库…</button>
      <button class="btn sm" data-save-template>把当前布局另存为模板</button>
    </div>
    <div class="panel-help">模板 = 组件排好的成品布局，用它新建会复制成独立布局；模板与布局互不影响。<br>快捷键：<kbd>Ctrl+Z</kbd> 撤销 · <kbd>Ctrl+D</kbd> 复制 · <kbd>Del</kbd> 删除</div>`;
  $$("[data-add]", body).forEach((b) => {
    b.onclick = () => addWidget(b.dataset.add);
    b.ondragstart = (e) => {
      e.dataTransfer.setData("text/plain", "msu2:" + b.dataset.add);
      e.dataTransfer.effectAllowed = "copy";
    };
  });
  $$("[data-open-templates]", body).forEach((b) => { b.onclick = () => openTemplateLibrary(); });
  $$("[data-save-template]", body).forEach((b) => { b.onclick = () => openSaveTemplateModal(); });
}

function layerAction(id, act) {
  if (!S.layout) return;
  const list = S.layout.widgets || [];
  const i = list.findIndex((x) => x.id === id);
  if (i < 0) return;
  const w = list[i];
  if (act === "toggle") {
    pushHistory();
    w.hidden = !w.hidden;
  } else if (act === "up") {
    if (i >= list.length - 1) return;
    pushHistory();
    list.splice(i, 1); list.splice(i + 1, 0, w);
  } else if (act === "down") {
    if (i <= 0) return;
    pushHistory();
    list.splice(i, 1); list.splice(i - 1, 0, w);
  } else {
    return;
  }
  S.layoutDirty = true;
  renderWidgetBoxes(); renderEditorSide(); renderProps(); renderEditorChrome();
  schedulePreview(50);
}

function renderWidgetBoxes() {
  const layer = $("#widgetLayer");
  if (!layer || !S.layout) return;
  const z = S.zoom;
  layer.innerHTML = (S.layout.widgets || []).map((w) => {
    const sel = w.id === S.selectedWid;
    return `<div class="wbox ${sel ? "selected" : ""} ${w.hidden ? "is-hidden" : ""}" data-id="${esc(w.id)}" `
      + `style="left:${w.x * z}px;top:${w.y * z}px;width:${w.w * z}px;height:${w.h * z}px">`
      + `<span class="wtag">${esc(widgetTag(w))}${w.hidden ? "（已隐藏）" : ""}</span>`
      + `<span class="wresize-e"></span><span class="wresize-s"></span><span class="wresize"></span></div>`;
  }).join("");
  const empty = $("#canvasEmpty");
  if (empty) empty.classList.toggle("hidden", (S.layout.widgets || []).length > 0);
}

function selectedWidget() {
  return S.layout ? (S.layout.widgets || []).find((w) => w.id === S.selectedWid) : null;
}

function selectWid(id) {
  S.selectedWid = id;
  $$(".wbox").forEach((b) => b.classList.toggle("selected", b.dataset.id === id));
  $$(".layer-item").forEach((b) => b.classList.toggle("selected", b.dataset.layerId === id));
  renderProps();
}

function pushHistory() {
  if (!S.layout) return;
  S.history.push(JSON.stringify(S.layout));
  if (S.history.length > 80) S.history.shift();
  S.future = [];
  renderEditorChrome();
}

function undo() {
  if (!S.history.length) return;
  S.future.push(JSON.stringify(S.layout));
  S.layout = JSON.parse(S.history.pop());
  afterLayoutSwap();
}

function redo() {
  if (!S.future.length) return;
  S.history.push(JSON.stringify(S.layout));
  S.layout = JSON.parse(S.future.pop());
  afterLayoutSwap();
}

function afterLayoutSwap() {
  if (!S.layout.widgets.some((w) => w.id === S.selectedWid)) S.selectedWid = null;
  S.layoutDirty = true;
  updateCanvasSize(); renderWidgetBoxes(); renderProps(); renderEditorChrome(); renderEditorSide();
  schedulePreview(30);
}

function addWidget(type, dropPos) {
  if (!S.layout) return;
  const w = defaultWidget(type);
  if (dropPos) {
    w.x = clamp(Math.round(dropPos.x - w.w / 2), 0, Math.max(0, S.layout.width - w.w));
    w.y = clamp(Math.round(dropPos.y - w.h / 2), 0, Math.max(0, S.layout.height - w.h));
  } else {
    const n = S.layout.widgets.length;
    w.x = clamp(8 + (n % 5) * 7, 0, Math.max(0, S.layout.width - w.w));
    w.y = clamp(8 + (n % 4) * 5, 0, Math.max(0, S.layout.height - w.h));
  }
  pushHistory();
  S.layout.widgets.push(w);
  S.selectedWid = w.id;
  S.layoutDirty = true;
  renderWidgetBoxes(); renderProps(); renderEditorChrome(); renderEditorSide();
  schedulePreview(60);
}

function widgetAction(act) {
  const w = selectedWidget();
  if (!w) return;
  const list = S.layout.widgets;
  if (act === "del") {
    pushHistory();
    S.layout.widgets = list.filter((x) => x.id !== w.id);
    S.selectedWid = null;
  } else if (act === "dup") {
    pushHistory();
    const copy = deep(w);
    copy.id = "w" + Math.random().toString(36).slice(2, 7);
    copy.x = clamp(copy.x + 4, 0, S.layout.width - copy.w);
    copy.y = clamp(copy.y + 4, 0, S.layout.height - copy.h);
    list.splice(list.indexOf(w) + 1, 0, copy);
    S.selectedWid = copy.id;
  } else if (act === "front") {
    pushHistory();
    S.layout.widgets = list.filter((x) => x.id !== w.id).concat([w]);
    S.selectedWid = w.id;
  } else if (act === "back") {
    pushHistory();
    S.layout.widgets = [w].concat(list.filter((x) => x.id !== w.id));
    S.selectedWid = w.id;
  } else if (act === "toggle") {
    pushHistory();
    w.hidden = !w.hidden;
  } else {
    return;
  }
  S.layoutDirty = true;
  renderWidgetBoxes(); renderProps(); renderEditorChrome(); renderEditorSide();
  schedulePreview(50);
}

function alignSelected(mode) {
  const w = selectedWidget();
  if (!w) return;
  const W = S.layout.width, H = S.layout.height;
  const nx = mode === "left" ? 0 : mode === "hcenter" ? Math.round((W - w.w) / 2) : mode === "right" ? W - w.w : w.x;
  const ny = mode === "top" ? 0 : mode === "vcenter" ? Math.round((H - w.h) / 2) : mode === "bottom" ? H - w.h : w.y;
  if (nx === w.x && ny === w.y) return;
  pushHistory();
  w.x = nx; w.y = ny;
  S.layoutDirty = true;
  renderWidgetBoxes(); renderProps(); renderEditorChrome();
  schedulePreview(40);
}

function setOrientation(o) {
  const w = o === "80x160" ? 80 : 160;
  const h = o === "80x160" ? 160 : 80;
  if (!S.layout || (S.layout.width === w && S.layout.height === h)) return;
  pushHistory();
  S.layout.width = w; S.layout.height = h;
  S.layout.widgets.forEach((wd) => {
    wd.w = Math.min(wd.w, w); wd.h = Math.min(wd.h, h);
    wd.x = Math.min(wd.x, w - wd.w); wd.y = Math.min(wd.y, h - wd.h);
  });
  S.layoutDirty = true;
  renderEditor();
  schedulePreview(30);
}

async function editorAction(act) {
  if (act === "undo") return undo();
  if (act === "redo") return redo();
  if (act === "save") return saveLayout();
  if (act === "apply") return applyLayout();
  if (act === "new") {
    const name = await modalPrompt("新建布局", "布局名称", "新布局");
    if (!name) return;
    if (S.layoutDirty && !confirm("当前布局有未保存修改，新建会放弃这些修改，继续？")) return;
    const id = newLayoutId(name);
    try {
      const r = await api("/api/layouts/" + encodeURIComponent(id), { method: "PUT", json: { id, name, width: 160, height: 80, background: "#000000", widgets: [] } });
      S.layout = r.layout; S.layoutDirty = false; S.selectedWid = null; S.history = []; S.future = [];
      S.zoomMode = "fit";
      localStorage.setItem("msu2_editor_layout", S.layout.id);
      await loadState();
      renderEditor(); schedulePreview(30);
      toast("已创建布局：" + name);
    } catch (e) { toast(e.message, true); }
  } else if (act === "dup") {
    try {
      const name = await modalPrompt("复制布局", "新布局名称", (S.layout.name || "布局") + " 副本");
      if (!name) return;
      const r = await api("/api/layouts/" + encodeURIComponent(S.layout.id) + "/duplicate", { method: "POST", json: { name } });
      S.layout = r.layout; S.layoutDirty = false; S.selectedWid = null; S.history = []; S.future = [];
      S.zoomMode = "fit";
      localStorage.setItem("msu2_editor_layout", S.layout.id);
      await loadState();
      renderEditor(); schedulePreview(30);
      toast("已复制布局：" + name);
    } catch (e) { toast(e.message, true); }
  } else if (act === "del") {
    const ok = await modalConfirm("移到回收站", `把布局「${S.layout.name}」移到回收站？之后可以在顶部「回收站」里一键恢复。`, "移到回收站", true);
    if (!ok) return;
    try {
      await api("/api/layouts/" + encodeURIComponent(S.layout.id), { method: "DELETE" });
      if (localStorage.getItem("msu2_editor_layout") === S.layout.id) localStorage.removeItem("msu2_editor_layout");
      S.layout = null; S.selectedWid = null;
      await loadState();
      await openEditor();
      toast("已移到回收站，可在「回收站」恢复");
    } catch (e) { toast(e.message, true); }
  }
}

async function saveLayout(silent = false) {
  if (!S.layout) return null;
  const lay = deep(S.layout);
  try {
    const r = await api("/api/layouts/" + encodeURIComponent(lay.id), { method: "PUT", json: lay });
    S.layout = r.layout;
    S.layoutDirty = false;
    S.history = []; S.future = [];
    renderEditorChrome();
    if (S.view === "editor") { renderWidgetBoxes(); renderProps(); }
    schedulePreview(40);
    if (!silent) toast("布局已保存");
    loadState();
    return r.layout;
  } catch (e) { toast(e.message, true); throw e; }
}

async function applyLayout() {
  try {
    const lay = await saveLayout(true);
    if (!lay) return;
    const pages = (S.state && S.state.pages) || [];
    let page = pages.find((p) => p.layout === lay.id);
    if (!page) {
      const r = await api("/api/pages", { method: "POST", json: { name: lay.name, layout: lay.id, duration: 5, enabled: true } });
      page = r.page;
    }
    const dev = currentDevice();
    if (dev) await api(`/api/devices/${encodeURIComponent(dev.id)}/page`, { method: "POST", json: { page_id: page.id } });
    toast(dev ? `已应用到 ${dev.name} · 页面「${page.name}」` : "已保存（当前没有已连接设备）");
    await loadState();
    refreshDock();
  } catch (e) { toast(e.message, true); }
}

function schedulePreview(delay = 120) {
  clearTimeout(S.previewTimer);
  S.previewTimer = setTimeout(() => { refreshEditorPreview(); }, delay);
}

async function refreshEditorPreview() {
  if (S.view !== "editor" || !S.layout) return;
  try {
    let r;
    if (S.previewMode === "sim") {
      const dev = currentDevice();
      const body = { layout: S.layout, device_id: dev ? dev.id : "", orientation: "landscape" };
      r = await fetch(`/api/simulated?scale=${S.zoom}`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
    } else {
      r = await fetch(`/api/preview?scale=${S.zoom}`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ layout: S.layout }),
      });
    }
    if (!r.ok) return;
    const blob = await r.blob();
    const url = URL.createObjectURL(blob);
    const img = $("#editorPreview");
    if (img) {
      img.src = url;
      if (S.editorPreviewUrl) URL.revokeObjectURL(S.editorPreviewUrl);
      S.editorPreviewUrl = url;
    }
  } catch (e) { /* ignore */ }
}

/* ---- inspector / properties ---- */
function hex6(c) {
  c = String(c || "#ffffff").trim();
  if (/^#[0-9a-fA-F]{6}$/.test(c)) return c;
  if (/^#[0-9a-fA-F]{3}$/.test(c)) return "#" + c[1] + c[1] + c[2] + c[2] + c[3] + c[3];
  return "#ffffff";
}

function fieldDefs(w) {
  const pos = [
    { key: "x", label: "X", kind: "number", min: 0, max: S.layout.width },
    { key: "y", label: "Y", kind: "number", min: 0, max: S.layout.height },
    { key: "w", label: "宽", kind: "number", min: 4, max: S.layout.width },
    { key: "h", label: "高", kind: "number", min: 4, max: S.layout.height },
  ];
  const color = (key, label) => ({ key, label: label || key, kind: "color" });
  let rest = [];
  switch (w.type) {
    case "metric": rest = [
      { key: "metric", label: "指标", kind: "select", options: METRIC_OPTIONS },
      { key: "label", label: "标签", kind: "text" },
      color("color", "数值颜色"), color("label_color", "标签颜色"),
      { key: "font_size", label: "字号", kind: "number", min: 6, max: 40 },
      { key: "show_bar", label: "进度条", kind: "bool" },
      { key: "show_label", label: "显示标签", kind: "bool" },
      { key: "show_value", label: "显示数值", kind: "bool" },
      { key: "show_cores", label: "CPU 每核条", kind: "bool" },
      { key: "secondary", label: "副指标", kind: "select", options: [["", "无"]].concat(METRIC_OPTIONS) },
      { key: "secondary_label", label: "副标签", kind: "text" },
    ]; break;
    case "text": rest = [
      { key: "text", label: "文本模板", kind: "textarea" },
      { key: "font_size", label: "字号", kind: "number", min: 6, max: 60 },
      color("color", "颜色"),
      { key: "align", label: "对齐", kind: "select", options: [["left", "左"], ["center", "中"], ["right", "右"]] },
      { key: "valign", label: "垂直对齐", kind: "select", options: [["middle", "中"], ["top", "上"], ["bottom", "下"]] },
      { key: "family", label: "字体", kind: "select", options: [["sans", "无衬线 (CJK)"], ["mono", "等宽"]] },
      { key: "bold", label: "粗体", kind: "bool" },
    ]; break;
    case "clock": rest = [
      { key: "format", label: "格式 (strftime)", kind: "text" },
      { key: "font_size", label: "字号", kind: "number", min: 8, max: 80 },
      color("color", "颜色"),
      { key: "align", label: "对齐", kind: "select", options: [["left", "左"], ["center", "中"], ["right", "右"]] },
      { key: "family", label: "字体", kind: "select", options: [["mono", "等宽"], ["sans", "无衬线"]] },
      { key: "bold", label: "粗体", kind: "bool" },
    ]; break;
    case "process": rest = [
      { key: "sort", label: "排序", kind: "select", options: [["cpu", "按 CPU"], ["mem", "按内存"]] },
      { key: "top_n", label: "条数", kind: "number", min: 1, max: 8 },
      { key: "font_size", label: "字号", kind: "number", min: 6, max: 24 },
      { key: "header", label: "显示标题", kind: "bool" },
      { key: "header_text", label: "标题文字", kind: "text" },
      color("accent_color", "高亮颜色"), color("color", "文字颜色"),
    ]; break;
    case "sparkline": rest = [
      { key: "metric", label: "指标", kind: "select", options: METRIC_OPTIONS },
      color("color", "颜色"), { key: "fill", label: "填充", kind: "bool" },
    ]; break;
    case "bar": rest = [
      { key: "metric", label: "指标", kind: "select", options: METRIC_OPTIONS },
      { key: "label", label: "标签", kind: "text" }, color("color", "颜色"),
      { key: "show_value", label: "显示数值", kind: "bool" },
    ]; break;
    case "gauge": rest = [
      { key: "metric", label: "指标", kind: "select", options: METRIC_OPTIONS },
      { key: "label", label: "标签", kind: "text" }, color("color", "颜色"),
      { key: "font_size", label: "字号（0=自动）", kind: "number", min: 6, max: 40 },
    ]; break;
    case "list": rest = [
      { key: "source", label: "数据源", kind: "select", options: [["disks", "磁盘"], ["sensors", "传感器"]] },
      { key: "top_n", label: "条数", kind: "number", min: 1, max: 8 },
      { key: "font_size", label: "字号", kind: "number", min: 6, max: 24 },
      { key: "header", label: "显示标题", kind: "bool" },
      color("accent_color", "高亮颜色"),
    ]; break;
    case "marquee": rest = [
      { key: "text", label: "文字", kind: "text" },
      { key: "font_size", label: "字号", kind: "number", min: 8, max: 40 },
      color("color", "颜色"),
      { key: "speed", label: "速度 px/s", kind: "number", min: 5, max: 200 },
    ]; break;
    case "qr": rest = [
      { key: "text", label: "内容模板", kind: "text" }, color("color", "前景色"), color("bgcolor", "背景色"),
    ]; break;
    case "image": rest = [
      { key: "media_id", label: "媒体", kind: "select",
        options: [["", "（无）"]].concat(((S.state && S.state.media) || []).map((m) => [m.id, m.name])) },
      { key: "fit", label: "适配", kind: "select", options: [["cover", "裁剪铺满"], ["contain", "完整留边"], ["stretch", "拉伸"]] },
    ]; break;
    case "rect": rest = [color("color", "颜色"), { key: "radius", label: "圆角", kind: "number", min: 0, max: 30 }]; break;
    default: rest = [];
  }
  rest.push({ key: "hidden", label: "隐藏组件（不渲染，仍保留在布局中）", kind: "bool" });
  return { pos, rest };
}

function fieldHtml(w, f) {
  const val = w[f.key];
  if (f.kind === "number") {
    return `<div class="field"><span>${esc(f.label)}</span><input type="number" data-prop="${f.key}" value="${val ?? ""}" ${f.min != null ? `min="${f.min}"` : ""} ${f.max != null ? `max="${f.max}"` : ""}></div>`;
  }
  if (f.kind === "textarea") {
    return `<div class="field"><span>${esc(f.label)}</span><textarea data-prop="${f.key}" rows="2">${esc(val ?? "")}</textarea></div>`;
  }
  if (f.kind === "select") {
    return `<div class="field"><span>${esc(f.label)}</span><select data-prop="${f.key}">${f.options.map(([v, l]) => `<option value="${esc(v)}" ${String(val ?? "") === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></div>`;
  }
  if (f.kind === "color") {
    const c = hex6(val || "#ffffff");
    return `<div class="field"><span>${esc(f.label)}</span><div class="color-field"><input type="color" data-color="${f.key}" value="${c}"><input type="text" data-prop="${f.key}" value="${esc(val || c)}"></div>`
      + `<div class="swatches">${COLOR_PRESETS.map((cc) => `<button type="button" class="swatch" title="${cc}" data-swatch-for="${f.key}" data-color-val="${cc}" style="background:${cc}"></button>`).join("")}</div></div>`;
  }
  if (f.kind === "bool") {
    return `<label class="toggle-row"><span>${esc(f.label)}</span><input type="checkbox" data-prop="${f.key}" ${val ? "checked" : ""}></label>`;
  }
  return `<div class="field"><span>${esc(f.label)}</span><input type="text" data-prop="${f.key}" value="${esc(val ?? "")}"></div>`;
}

function groupFieldsHtml(w, fields) {
  const wide = fields.filter((f) => f.kind === "textarea");
  const narrow = fields.filter((f) => f.kind !== "textarea");
  return wide.map((f) => fieldHtml(w, f)).join("")
    + (narrow.length > 1 ? `<div class="field-grid">${narrow.map((f) => fieldHtml(w, f)).join("")}</div>`
      : narrow.map((f) => fieldHtml(w, f)).join(""));
}

const STYLE_KEYS = new Set(["color", "label_color", "bgcolor", "font_size", "align", "valign",
  "family", "bold", "fill", "radius", "muted_color", "accent_color", "track_color", "fill_color"]);

function renderProps() {
  const w = selectedWidget();
  const head = $("#inspectorHead");
  const el = $("#propsBody");
  if (!head || !el || !S.layout) return;
  if (!w) {
    head.innerHTML = `<span class="insp-ico">${ICON_LAYOUT}</span>
      <div style="min-width:0"><div class="insp-title">布局属性</div><div class="insp-sub">${S.layout.width}×${S.layout.height} · ${(S.layout.widgets || []).length} 个组件</div></div>`;
    const bg = hex6(S.layout.background || "#000000");
    const tplName = S.layout.template_name || S.layout.template_id;
    el.innerHTML = `
      <div class="field"><span>布局名称</span><input type="text" id="layPropName" value="${esc(S.layout.name || "")}"></div>
      <div class="field"><span>画布背景色</span>
        <div class="color-field"><input type="color" id="layBgColor" value="${bg}"><input type="text" id="layBgHex" value="${esc(S.layout.background || bg)}"></div>
        <div class="swatches">${["#000000", "#0b1220", "#111827", "#1e293b", "#0f172a", "#ffffff"].map((cc) => `<button type="button" class="swatch" data-bg-swatch="${cc}" style="background:${cc}"></button>`).join("")}</div>
      </div>
      <div class="layout-facts">
        <span class="badge accent">${S.layout.width}×${S.layout.height}</span>
        <span class="badge">${(S.layout.widgets || []).length} 个组件</span>
        ${tplName ? `<span class="badge" title="创建来源（仅记录，不随模板变化）">来自模板：${esc(tplName)}</span>` : ""}
      </div>
      <div class="prop-sec"><div class="prop-title">布局操作</div>
        <div class="btn-row">
          <button class="btn sm" data-open-templates>从模板新建</button>
          <button class="btn sm" data-save-template>另存为模板</button>
          <button class="btn sm" data-open-content-config>内容配置</button>
          <button class="btn sm" data-open-trash>回收站</button>
        </div>
        <p class="insp-note">在画布上点选一个组件可编辑它的属性；点空白处回到布局属性。</p>
      </div>
      <div class="prop-sec"><div class="prop-title">快捷操作</div>
        <ul class="kbd-list">
          <li><span>拖拽移动 / 拖边角缩放</span><kbd>鼠标</kbd></li>
          <li><span>贴齐画布与组件（显示参考线）</span><kbd>拖动</kbd></li>
          <li><span>方向键微调，Shift 每次 5 px</span><kbd>↑↓←→</kbd></li>
          <li><span>复制 / 删除组件</span><span><kbd>Ctrl+D</kbd> <kbd>Del</kbd></span></li>
          <li><span>撤销 / 重做</span><span><kbd>Ctrl+Z</kbd> <kbd>Ctrl+Y</kbd></span></li>
          <li><span>保存布局</span><kbd>Ctrl+S</kbd></li>
        </ul>
      </div>`;
    const nameInp = $("#layPropName", el);
    if (nameInp) nameInp.oninput = () => { S.layout.name = nameInp.value; const top = $("#edName"); if (top && document.activeElement !== top) top.value = nameInp.value; markDirty(); };
    const bgColor = $("#layBgColor", el), bgHex = $("#layBgHex", el);
    const setBg = (val) => { S.layout.background = val; if (bgColor) bgColor.value = hex6(val); if (bgHex && document.activeElement !== bgHex) bgHex.value = val; markDirty(); };
    if (bgColor) bgColor.oninput = () => setBg(bgColor.value);
    if (bgHex) bgHex.oninput = () => { if (/^#[0-9a-fA-F]{6}$/.test(bgHex.value) || /^#[0-9a-fA-F]{3}$/.test(bgHex.value)) setBg(bgHex.value); };
    el.querySelectorAll("[data-bg-swatch]").forEach((b) => { b.onclick = () => setBg(b.dataset.bgSwatch); });
    $$("[data-open-templates]", el).forEach((b) => { b.onclick = () => openTemplateLibrary(); });
    $$("[data-save-template]", el).forEach((b) => { b.onclick = () => openSaveTemplateModal(); });
    $$("[data-open-content-config]", el).forEach((b) => { b.onclick = () => openContentConfig(S.layout.id, null); });
    $$("[data-open-trash]", el).forEach((b) => { b.onclick = () => openTrash(); });
    return;
  }
  const defs = fieldDefs(w);
  head.innerHTML = `<span class="insp-ico">${widIcon(w.type)}</span>
    <div style="min-width:0"><div class="insp-title">${esc(WIDGET_NAMES[w.type] || w.type)}</div><div class="insp-sub">${esc(w.id)}</div></div>
    <span class="spacer"></span>
    <div class="head-actions">
      <button class="icon-btn sm" data-wact="dup" title="复制组件 (Ctrl+D)">${ICON_COPY}</button>
      <button class="icon-btn sm" data-wact="toggle" title="${w.hidden ? "显示组件" : "隐藏组件"}">${w.hidden ? ICON_EYE_OFF : ICON_EYE}</button>
      <button class="icon-btn sm danger" data-wact="del" title="删除组件 (Delete)">${ICON_TRASH}</button>
    </div>`;
  const contentFields = defs.rest.filter((f) => !STYLE_KEYS.has(f.key) && f.key !== "hidden");
  const styleFields = defs.rest.filter((f) => STYLE_KEYS.has(f.key));
  el.innerHTML = `
    <div class="pos-grid">${defs.pos.map((f) => fieldHtml(w, f)).join("")}</div>
    <div class="align-row">
      <button data-align="left" title="贴左边">⇤</button><button data-align="hcenter" title="水平居中">↔</button><button data-align="right" title="贴右边">⇥</button>
      <button data-align="top" title="贴顶部">⤒</button><button data-align="vcenter" title="垂直居中">↕</button><button data-align="bottom" title="贴底部">⤓</button>
    </div>
    ${contentFields.length ? `<div class="prop-sec"><div class="prop-title">内容</div>${groupFieldsHtml(w, contentFields)}${w.type === "text" ? '<p class="insp-note">可用变量：<code>{hostname}</code> <code>{ip}</code> <code>{time}</code> <code>{date}</code> <code>{weekday}</code> <code>{lunar}</code> <code>{cpu_s}</code> <code>{mem_s}</code> <code>{swap_s}</code> <code>{disk_s}</code> <code>{temp_c}</code> <code>{net_down_h}</code> <code>{net_up_h}</code> <code>{uptime_h}</code> <code>{weather_temp}</code>，也可写格式如 <code>{load1:.2f}</code></p>' : ""}</div>` : ""}
    ${styleFields.length ? `<div class="prop-sec"><div class="prop-title">样式</div>${groupFieldsHtml(w, styleFields)}</div>` : ""}
    ${(() => {
      const blob = JSON.stringify(w);
      const settings = (S.state && S.state.settings) || {};
      const isWeather = (w.type === "text" || w.type === "marquee") && blob.includes("weather_");
      const isPing = w.metric === "ping" || ((w.type === "text" || w.type === "marquee") && blob.includes("{ping"));
      let extra = "";
      if (isWeather) {
        extra += `<div class="prop-sec"><div class="prop-title">数据配置 · 天气</div>
          <div class="row" style="align-items:flex-end">
            <div class="field" style="flex:1;margin:0;min-width:120px"><span>天气城市（全局）</span><input type="text" id="wWeatherCity" value="${esc(settings.weather_city || "")}" placeholder="例如：上海"></div>
            <button class="btn sm primary" id="wWeatherSave">保存并刷新</button>
          </div>
          <div class="insp-note" id="wWeatherStatus">${esc(weatherStatusText(currentWeatherStatus()))}</div></div>`;
      }
      if (isPing) {
        extra += `<div class="prop-sec"><div class="prop-title">数据配置 · Ping</div>
          <div class="row" style="align-items:flex-end">
            <div class="field" style="flex:1;margin:0;min-width:120px"><span>Ping 目标主机（全局）</span><input type="text" id="wPingHost" value="${esc(settings.ping_host || "")}" placeholder="例如：223.5.5.5"></div>
            <button class="btn sm" id="wPingSave">保存并测试</button>
          </div>
          <div class="insp-note" id="wPingStatus">${esc(settings.ping_host ? `当前目标：${settings.ping_host}` : "未配置 Ping 目标")}</div></div>`;
      }
      return extra;
    })()}
    <div class="prop-sec">
      <label class="toggle-row"><span>隐藏组件（不渲染，仍保留在布局中）</span><input type="checkbox" data-prop="hidden" ${w.hidden ? "checked" : ""}></label>
      <div class="btn-row" style="margin-top:8px">
        <button class="btn sm" data-wact="front">置顶</button><button class="btn sm" data-wact="back">置底</button>
        <span class="spacer"></span>
        <span class="badge">${w.w}×${w.h}</span>
      </div>
    </div>`;
  el.querySelectorAll("[data-align]").forEach((b) => { b.onclick = () => alignSelected(b.dataset.align); });
  el.querySelectorAll("[data-prop]").forEach((inp) => {
    const key = inp.dataset.prop;
    inp.addEventListener("focusin", () => { S.editSnap = JSON.stringify(S.layout); });
    const ev = (inp.tagName === "SELECT" || inp.type === "checkbox") ? "change" : "input";
    inp.addEventListener(ev, () => {
      let v;
      if (inp.type === "checkbox") v = inp.checked;
      else if (inp.type === "number" || inp.type === "range") v = Number(inp.value);
      else v = inp.value;
      if (inp.type === "number" && Number.isNaN(v)) return;
      if (key === "color" || key === "label_color" || key === "accent_color" || key === "bgcolor") {
        const pick = el.querySelector(`[data-color="${key}"]`);
        if (pick && inp.type === "text" && /^#[0-9a-fA-F]{6}$/.test(v)) pick.value = v;
      }
      applyWidgetProp(w, key, v);
    });
  });
  el.querySelectorAll("[data-color]").forEach((inp) => {
    const key = inp.dataset.color;
    inp.addEventListener("focusin", () => { S.editSnap = JSON.stringify(S.layout); });
    inp.addEventListener("input", () => {
      const txt = el.querySelector(`[data-prop="${key}"]`);
      if (txt) txt.value = inp.value;
      applyWidgetProp(w, key, inp.value);
    });
  });
  el.querySelectorAll("[data-swatch-for]").forEach((btn) => {
    btn.onclick = () => {
      const key = btn.dataset.swatchFor, val = btn.dataset.colorVal;
      const txt = el.querySelector(`[data-prop="${key}"]`);
      const pick = el.querySelector(`[data-color="${key}"]`);
      if (txt) txt.value = val;
      if (pick) pick.value = hex6(val);
      applyWidgetProp(w, key, val);
    };
  });
  el.querySelectorAll("[data-wact]").forEach((b) => { b.onclick = () => widgetAction(b.dataset.wact); });
  const wWeatherSave = el.querySelector("#wWeatherSave");
  if (wWeatherSave) wWeatherSave.onclick = async () => {
    const inp = el.querySelector("#wWeatherCity");
    const stEl = el.querySelector("#wWeatherStatus");
    const city = inp ? inp.value.trim() : "";
    if (stEl) stEl.textContent = "正在获取天气…";
    try {
      const r = await performWeatherRefresh(city);
      if (stEl) stEl.textContent = weatherStatusText(r);
      toast(r.weather ? `天气已更新：${r.weather.city || city} ${r.weather.desc || ""}`.trim()
        : (r.city ? `天气获取失败：${r.error || "请检查城市名或网络"}` : "已清除天气城市"), !r.weather && !!r.city);
      await loadState();
      schedulePreview(30);
    } catch (e) { if (stEl) stEl.textContent = "获取失败：" + e.message; toast(e.message, true); }
  };
  const wPingSave = el.querySelector("#wPingSave");
  if (wPingSave) wPingSave.onclick = async () => {
    const inp = el.querySelector("#wPingHost");
    const stEl = el.querySelector("#wPingStatus");
    const host = inp ? inp.value.trim() : "";
    if (stEl) stEl.textContent = host ? "测试中…" : "已清除";
    try {
      const r = await performPingTest(host);
      if (stEl) stEl.textContent = host ? (r.ok ? `${r.host}：${r.ms} ms（已保存）` : `${r.host}：不可达（已保存）`) : "未配置 Ping 目标";
      if (host) toast(r.ok ? `Ping ${r.host}: ${r.ms} ms` : `Ping ${r.host} 不可达`, !r.ok);
      await loadState();
      schedulePreview(30);
    } catch (e) { if (stEl) stEl.textContent = "测试失败：" + e.message; toast(e.message, true); }
  };
}

function applyWidgetProp(w, key, val) {
  if (S.editSnap) {
    const cur = JSON.stringify(S.layout);
    if (S.editSnap !== cur) {
      S.history.push(S.editSnap);
      if (S.history.length > 80) S.history.shift();
      S.future = [];
    }
    S.editSnap = null;
  }
  w[key] = val;
  if (["x", "y", "w", "h"].includes(key)) {
    w.x = clamp(Math.round(w.x), 0, S.layout.width - 4);
    w.y = clamp(Math.round(w.y), 0, S.layout.height - 4);
    w.w = clamp(Math.round(w.w), 4, S.layout.width - w.x);
    w.h = clamp(Math.round(w.h), 4, S.layout.height - w.y);
    const inp = document.querySelector(`#propsBody [data-prop="${key}"]`);
    if (inp) inp.value = w[key];
  }
  S.layoutDirty = true;
  const z = S.zoom;
  const box = document.querySelector(`.wbox[data-id="${CSS.escape(w.id)}"]`);
  if (box) {
    box.style.left = w.x * z + "px"; box.style.top = w.y * z + "px";
    box.style.width = w.w * z + "px"; box.style.height = w.h * z + "px";
    const tag = box.querySelector(".wtag");
    if (tag) tag.textContent = widgetTag(w) + (w.hidden ? "（已隐藏）" : "");
    if (key === "hidden") { box.classList.toggle("is-hidden", !!w.hidden); renderEditorSide(); }
  }
  renderEditorChrome();
  const layerName = document.querySelector(`.layer-item[data-layer-id="${CSS.escape(w.id)}"] .ly-name`);
  if (layerName) layerName.textContent = widgetTag(w);
  const layerMeta = document.querySelector(`.layer-item[data-layer-id="${CSS.escape(w.id)}"] .ly-meta`);
  if (layerMeta && ["x", "y"].includes(key)) layerMeta.textContent = `${w.x},${w.y}`;
  schedulePreview(110);
}

function syncPosInputs(w) {
  ["x", "y", "w", "h"].forEach((k) => {
    const inp = document.querySelector(`#propsBody [data-prop="${k}"]`);
    if (inp && document.activeElement !== inp) inp.value = w[k];
  });
  const layerMeta = document.querySelector(`.layer-item[data-layer-id="${CSS.escape(w.id)}"] .ly-meta`);
  if (layerMeta) layerMeta.textContent = `${w.x},${w.y}`;
}

function onWidgetPointerDown(e) {
  if (!S.layout) return;
  const box = e.target.closest(".wbox");
  if (!box) {
    if (e.target && (e.target.id === "widgetLayer" || e.target.id === "editorPreview" || e.target.id === "canvasWrap")) selectWid(null);
    return;
  }
  if (e.button !== undefined && e.button !== 0) return;
  const id = box.dataset.id;
  const w = S.layout.widgets.find((x) => x.id === id);
  if (!w) return;
  if (S.selectedWid !== id) selectWid(id);
  const handle = e.target.closest(".wresize, .wresize-e, .wresize-s");
  const mode = handle
    ? (handle.classList.contains("wresize") ? "both" : handle.classList.contains("wresize-e") ? "e" : "s")
    : "move";
  const startX = e.clientX, startY = e.clientY;
  const o = { x: w.x, y: w.y, w: w.w, h: w.h };
  const before = JSON.stringify(S.layout);
  let moved = false;
  const guides = () => $("#guideLayer");
  const move = (ev) => {
    const dx = Math.round((ev.clientX - startX) / S.zoom);
    const dy = Math.round((ev.clientY - startY) / S.zoom);
    if (!dx && !dy && !moved) return;
    moved = true;
    let nx = o.x, ny = o.y, nw = o.w, nh = o.h;
    if (mode === "move") { nx = o.x + dx; ny = o.y + dy; }
    else if (mode === "both") { nw = o.w + dx; nh = o.h + dy; }
    else if (mode === "e") { nw = o.w + dx; }
    else { nh = o.h + dy; }
    if (mode === "move") {
      nx = clamp(nx, 0, S.layout.width - nw);
      ny = clamp(ny, 0, S.layout.height - nh);
    } else {
      nw = clamp(nw, 4, S.layout.width - nx);
      nh = clamp(nh, 4, S.layout.height - ny);
    }
    const TH = 1.5;
    const others = S.layout.widgets.filter((x) => x.id !== w.id && !x.hidden);
    const targetsX = [0, S.layout.width / 2, S.layout.width];
    const targetsY = [0, S.layout.height / 2, S.layout.height];
    others.forEach((o2) => {
      targetsX.push(o2.x, o2.x + o2.w / 2, o2.x + o2.w);
      targetsY.push(o2.y, o2.y + o2.h / 2, o2.y + o2.h);
    });
    const nearest = (positions, targets) => {
      let best = null;
      for (const pos of positions) {
        for (const t of targets) {
          const d = t - pos;
          if (Math.abs(d) <= TH && (!best || Math.abs(d) < Math.abs(best.d))) best = { d, t };
        }
      }
      return best;
    };
    let gx = null, gy = null;
    if (mode === "move") {
      const bx = nearest([nx, nx + nw / 2, nx + nw], targetsX);
      if (bx) { nx += bx.d; gx = bx.t; }
      else if (S.snap > 1) nx = Math.round(nx / S.snap) * S.snap;
      const by = nearest([ny, ny + nh / 2, ny + nh], targetsY);
      if (by) { ny += by.d; gy = by.t; }
      else if (S.snap > 1) ny = Math.round(ny / S.snap) * S.snap;
      nx = clamp(nx, 0, S.layout.width - nw);
      ny = clamp(ny, 0, S.layout.height - nh);
    } else {
      if (mode !== "s") {
        const bx = nearest([nx + nw], targetsX);
        if (bx) { nw += bx.d; gx = bx.t; }
        else if (S.snap > 1) nw = Math.round(nw / S.snap) * S.snap;
      }
      if (mode !== "e") {
        const by = nearest([ny + nh], targetsY);
        if (by) { nh += by.d; gy = by.t; }
        else if (S.snap > 1) nh = Math.round(nh / S.snap) * S.snap;
      }
      nw = clamp(nw, 4, S.layout.width - nx);
      nh = clamp(nh, 4, S.layout.height - ny);
    }
    w.x = nx; w.y = ny; w.w = nw; w.h = nh;
    box.style.left = w.x * S.zoom + "px"; box.style.top = w.y * S.zoom + "px";
    box.style.width = w.w * S.zoom + "px"; box.style.height = w.h * S.zoom + "px";
    const gl = guides();
    if (gl) {
      gl.innerHTML = (gx != null ? `<div class="guide v" style="left:${gx * S.zoom}px"></div>` : "")
        + (gy != null ? `<div class="guide h" style="top:${gy * S.zoom}px"></div>` : "");
    }
    S.layoutDirty = true;
    renderEditorChrome();
    syncPosInputs(w);
    schedulePreview(90);
  };
  const up = () => {
    try { box.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    box.removeEventListener("pointermove", move);
    box.removeEventListener("pointerup", up);
    box.removeEventListener("pointercancel", up);
    const gl = guides();
    if (gl) gl.innerHTML = "";
    if (moved) {
      S.history.push(before);
      if (S.history.length > 80) S.history.shift();
      S.future = [];
      renderProps(); renderEditorSide(); schedulePreview(10);
    }
    renderEditorChrome();
  };
  try { box.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
  box.addEventListener("pointermove", move);
  box.addEventListener("pointerup", up);
  box.addEventListener("pointercancel", up);
  e.preventDefault();
}

/* ======================================================================
 * 7. template library & trash
 * ==================================================================== */
async function ensureTemplates(force = false) {
  if (!S.templates || force) {
    try {
      const r = await api("/api/templates");
      S.templates = r.templates || [];
      S.templateCategories = r.categories || [];
    } catch (e) {
      if (!S.templates) { S.templates = []; S.templateCategories = []; }
    }
  }
  return S.templates;
}

function closeBigModal() {
  const m = $("#bigModal");
  if (!m) return;
  m.classList.add("hidden");
  m.innerHTML = "";
  m.onclick = null;
}

function templateFilterCats() {
  const cats = ["全部"].concat(S.templateCategories || []);
  if ((S.templates || []).some((t) => !t.builtin)) cats.push("自定义");
  return cats;
}

async function openTemplateLibrary() {
  await ensureTemplates(true);
  if (!templateFilterCats().includes(S.tplFilter)) S.tplFilter = "全部";
  renderTemplateLibrary();
  $("#bigModal").classList.remove("hidden");
}

function renderTemplateLibrary() {
  const m = $("#bigModal");
  const cats = templateFilterCats();
  m.innerHTML = `<div class="big-modal" role="dialog" aria-label="模板库">
    <div class="tpl-head">
      <div class="tpl-head-top">
        <div>
          <h2 class="tpl-title">模板库</h2>
          <p class="tpl-sub">模板是组件预排好的成品布局。用它新建会复制为独立布局并记录来源，之后改布局不会影响模板；也可以把当前布局另存为可复用的自定义模板。</p>
        </div>
        <button class="icon-btn" data-close-big title="关闭" aria-label="关闭">✕</button>
      </div>
      <div class="tpl-toolbar">
        <div class="tpl-cats" id="tplCats">${cats.map((c) => `<button class="chip ${S.tplFilter === c ? "active" : ""}" data-tplcat="${esc(c)}">${esc(c)}</button>`).join("")}</div>
        <input type="search" id="tplSearch" class="tpl-search" placeholder="搜索模板名称 / 描述…" value="${esc(S.tplQuery)}">
        <button class="btn sm" data-open-content-config title="配置天气城市 / Ping / 图片等模板数据">内容配置</button>
        <button class="btn primary sm" data-save-template>＋ 当前布局另存为模板</button>
      </div>
    </div>
    <div class="tpl-body"><div class="tpl-grid" id="tplGrid"></div></div>
  </div>`;
  m.onclick = (e) => { if (e.target === m) closeBigModal(); };
  const closeBtn = m.querySelector("[data-close-big]");
  if (closeBtn) closeBtn.onclick = closeBigModal;
  const catBox = m.querySelector("#tplCats");
  if (catBox) catBox.onclick = (e) => {
    const b = e.target.closest("[data-tplcat]");
    if (!b) return;
    S.tplFilter = b.dataset.tplcat;
    $$("#tplCats .chip", m).forEach((x) => x.classList.toggle("active", x.dataset.tplcat === S.tplFilter));
    renderTemplateGrid();
  };
  const search = m.querySelector("#tplSearch");
  if (search) search.oninput = () => { S.tplQuery = search.value; renderTemplateGrid(); };
  const saveBtn = m.querySelector("[data-save-template]");
  if (saveBtn) saveBtn.onclick = () => openSaveTemplateModal();
  const cfgBtn = m.querySelector("[data-open-content-config]");
  if (cfgBtn) cfgBtn.onclick = () => { closeBigModal(); openContentConfig(null, "templates"); };
  renderTemplateGrid();
}

function templateConfigNeeds(t) {
  const widgets = t.widgets || [];
  const blob = JSON.stringify(widgets);
  const needs = [];
  if (blob.includes("weather_")) needs.push("天气");
  if (widgets.some((w) => w.metric === "ping") || blob.includes("{ping")) needs.push("Ping");
  if (widgets.some((w) => w.type === "image")) needs.push("图片");
  return needs;
}

function renderTemplateGrid() {
  const grid = $("#tplGrid");
  if (!grid) return;
  const q = (S.tplQuery || "").trim().toLowerCase();
  const list = (S.templates || []).filter((t) => {
    if (S.tplFilter === "自定义") { if (t.builtin) return false; }
    else if (S.tplFilter && S.tplFilter !== "全部" && t.category !== S.tplFilter) return false;
    if (q && !(`${t.name || ""} ${t.description || ""} ${t.category || ""}`.toLowerCase().includes(q))) return false;
    return true;
  });
  if (!list.length) {
    grid.innerHTML = '<div class="tpl-empty">没有匹配的模板。<br>换个关键词，或把当前布局另存为模板。</div>';
    return;
  }
  grid.innerHTML = list.map((t) => {
    const nm = t.name || t.id;
    const count = t.widget_count ?? ((t.widgets || []).length);
    return `<div class="tpl-card" data-tpl-card="${esc(t.id)}">
      <div class="tpl-thumb-wrap">
        <img class="tpl-thumb" loading="lazy" alt="${esc(nm)}" src="/api/templates/${encodeURIComponent(t.id)}/preview.png?scale=2">
        <span class="tpl-dim-badge">${t.width}×${t.height}</span>
      </div>
      <div class="tpl-body-inner">
        <div class="tpl-name-row">
          <span class="tpl-name" title="${esc(nm)}">${esc(nm)}</span>
          <span class="badge ${t.builtin ? "" : "accent"}">${esc(t.builtin ? (t.category || "内置") : "自定义")}</span>
        </div>
        <div class="tpl-desc">${esc(t.description || "自定义模板")}</div>
        <div class="tpl-meta">
          <span>${count} 个组件</span>${t.category && !t.builtin ? `<span>· ${esc(t.category)}</span>` : ""}
          ${t.usage ? `<span>· 已用于 ${t.usage} 个布局</span>` : ""}
          ${(() => { const nd = templateConfigNeeds(t); return nd.length ? `<span class="tpl-need">· 需配置：${esc(nd.join(" / "))}</span>` : ""; })()}
        </div>
        <div class="tpl-card-actions">
          <button class="btn sm primary" data-tpl-use="${esc(t.id)}">用此模板新建</button>
          ${t.builtin ? "" : `<button class="btn sm danger" data-tpl-del="${esc(t.id)}" title="删除自定义模板">删除</button>`}
        </div>
      </div>
    </div>`;
  }).join("");
  grid.onclick = (e) => {
    const use = e.target.closest("[data-tpl-use]");
    if (use) { useTemplate(use.dataset.tplUse); return; }
    const del = e.target.closest("[data-tpl-del]");
    if (del) { deleteCustomTemplate(del.dataset.tplDel); }
  };
}

async function useTemplate(tid) {
  const tpl = (S.templates || []).find((t) => t.id === tid);
  if (!tpl) return;
  if (S.layoutDirty && !confirm("当前布局有未保存修改，用模板新建会放弃这些修改，继续？")) return;
  const name = await modalPrompt("用模板新建布局", `模板「${tpl.name}」会复制成一个新的独立布局，之后修改布局不会影响模板。`, (tpl.name || "模板") + " 副本");
  if (!name) return;
  const id = newLayoutId(name);
  const lay = deep({
    width: tpl.width, height: tpl.height,
    background: tpl.background || "#000000", widgets: tpl.widgets || [],
  });
  lay.id = id; lay.name = name;
  lay.template_id = tpl.id;
  lay.template_name = tpl.name;
  (lay.widgets || []).forEach((w) => { w.id = "w" + Math.random().toString(36).slice(2, 7); });
  try {
    const r = await api("/api/layouts/" + encodeURIComponent(id), { method: "PUT", json: lay });
    S.layout = r.layout; S.layoutDirty = false; S.selectedWid = null; S.history = []; S.future = [];
    S.zoomMode = "fit";
    localStorage.setItem("msu2_editor_layout", S.layout.id);
    await loadState();
    closeBigModal();
    if (S.view === "editor") { renderEditor(); schedulePreview(30); }
    toast("已从模板创建：" + name);
  } catch (e) { toast(e.message, true); }
}

async function deleteCustomTemplate(tid) {
  const tpl = (S.templates || []).find((t) => t.id === tid);
  const ok = await modalConfirm("删除自定义模板", `删除模板「${tpl ? tpl.name : tid}」？已用它创建的布局不受影响。`, "删除", true);
  if (!ok) return;
  try {
    await api("/api/templates/" + encodeURIComponent(tid), { method: "DELETE" });
    S.templates = (S.templates || []).filter((t) => t.id !== tid);
    renderTemplateLibrary();
    toast("模板已删除");
  } catch (e) { toast(e.message, true); }
}

function openSaveTemplateModal() {
  if (!S.layout) return;
  const m = $("#modal");
  const cats = (S.templateCategories || ["监控", "时钟", "信息", "展示", "极简"]).concat(["自定义"]);
  const curCat = cats.includes(S.layout.category) ? S.layout.category : "自定义";
  const n = (S.layout.widgets || []).length;
  m.innerHTML = `<div class="modal-card"><h3>把当前布局另存为模板</h3>
    <p>会把当前布局的 ${n} 个组件（${S.layout.width}×${S.layout.height}）保存为可复用的自定义模板，不影响现有布局。</p>
    <div class="modal-form">
      <div class="field"><span>模板名称</span><input type="text" id="tplSaveName" value="${esc((S.layout.name || "布局") + " 模板")}"></div>
      <div class="field-grid">
        <div class="field"><span>分类</span><select id="tplSaveCat">${cats.map((c) => `<option ${c === curCat ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></div>
        <div class="field"><span>说明</span><input type="text" id="tplSaveDesc" placeholder="一句话说明这个模板"></div>
      </div>
    </div>
    <div class="btn-row"><button class="btn" data-m="cancel">取消</button><button class="btn primary" data-m="ok">保存为模板</button></div></div>`;
  m.classList.remove("hidden");
  const nameInp = $("#tplSaveName");
  nameInp.focus(); nameInp.select();
  const close = () => { m.classList.add("hidden"); m.onclick = null; nameInp.onkeydown = null; };
  m.onclick = async (e) => {
    const b = e.target.closest("[data-m]");
    if (!b && e.target !== m) return;
    if (b && b.dataset.m === "ok") {
      const name = nameInp.value.trim();
      if (!name) { toast("请填写模板名称", true); return; }
      const body = {
        name, category: $("#tplSaveCat").value, description: $("#tplSaveDesc").value.trim(),
        layout: deep(S.layout), source_layout_id: S.layout.id,
      };
      close();
      try {
        const r = await api("/api/templates", { method: "POST", json: body });
        await ensureTemplates(true);
        toast("已保存为模板：" + r.template.name);
        if (!$("#bigModal").classList.contains("hidden") && $("#tplGrid")) renderTemplateLibrary();
      } catch (err) { toast(err.message, true); }
      return;
    }
    close();
  };
  nameInp.onkeydown = (e) => {
    if (e.key === "Enter") { e.preventDefault(); const ok = m.querySelector('[data-m="ok"]'); if (ok) ok.click(); }
    if (e.key === "Escape") close();
  };
}

async function refreshTrashBadge() {
  try {
    const r = await api("/api/trash");
    S.trashCount = (r.items || []).length;
  } catch (e) { return; }
  const el = $("#trashCount");
  if (el) {
    el.textContent = String(S.trashCount);
    el.classList.toggle("hidden", !S.trashCount);
  }
}

async function openTrash() {
  let items = [];
  try {
    const r = await api("/api/trash");
    items = r.items || [];
    S.trashCount = items.length;
  } catch (e) { toast(e.message, true); return; }
  const m = $("#bigModal");
  m.innerHTML = `<div class="big-modal narrow" role="dialog" aria-label="回收站">
    <div class="tpl-head">
      <div class="tpl-head-top">
        <div>
          <h2 class="tpl-title">回收站</h2>
          <p class="tpl-sub">删除的布局会先移到这里；「恢复」后回到布局列表，彻底删除后无法找回。被页面使用的布局需要先解除页面引用才能删除。</p>
        </div>
        <button class="icon-btn" data-close-big title="关闭" aria-label="关闭">✕</button>
      </div>
      <div class="trash-toolbar"><span class="badge">${items.length} 个已删除布局</span><span class="spacer"></span>${items.length ? '<button class="btn sm danger" data-trash-empty>清空回收站</button>' : ""}</div>
    </div>
    <div class="tpl-body">${items.length ? `<div class="trash-list">${items.map((it) => `
      <div class="trash-item" data-trash-id="${esc(it.trash_id)}">
        <div style="min-width:0">
          <div class="ti-name">${esc(it.name)}</div>
          <div class="ti-meta">${it.width}×${it.height} · ${it.widget_count} 个组件 · 删除于 ${esc(fmtTimeAgo(it.deleted_at))}</div>
        </div>
        <div class="ti-actions">
          <button class="btn sm primary" data-trash-restore="${esc(it.trash_id)}">恢复</button>
          <button class="btn sm danger" data-trash-purge="${esc(it.trash_id)}">彻底删除</button>
        </div>
      </div>`).join("")}</div>` : '<div class="trash-empty">回收站是空的。<br>删除布局后会出现在这里，可以一键恢复。</div>'}</div>
  </div>`;
  m.classList.remove("hidden");
  m.onclick = async (e) => {
    if (e.target === m) return closeBigModal();
    if (e.target.closest("[data-close-big]")) return closeBigModal();
    const rs = e.target.closest("[data-trash-restore]");
    if (rs) {
      if (S.layoutDirty && !confirm("当前布局有未保存修改，恢复会切换布局并放弃修改，继续？")) return;
      try {
        const r = await api(`/api/trash/${encodeURIComponent(rs.dataset.trashRestore)}/restore`, { method: "POST" });
        closeBigModal();
        S.layout = null; S.selectedWid = null; S.history = []; S.future = []; S.layoutDirty = false;
        await loadState();
        await openEditor(r.layout.id);
        toast("已恢复布局：" + r.layout.name);
      } catch (err) { toast(err.message, true); }
      return;
    }
    const pg = e.target.closest("[data-trash-purge]");
    if (pg) {
      const ok = await modalConfirm("彻底删除", "彻底删除后无法恢复，确定吗？", "彻底删除", true);
      if (!ok) return;
      try {
        await api(`/api/trash/${encodeURIComponent(pg.dataset.trashPurge)}`, { method: "DELETE" });
        toast("已彻底删除");
        await openTrash();
        const el = $("#trashCount");
        if (el) { el.textContent = String(S.trashCount); el.classList.toggle("hidden", !S.trashCount); }
      } catch (err) { toast(err.message, true); }
      return;
    }
    if (e.target.closest("[data-trash-empty]")) {
      const ok = await modalConfirm("清空回收站", "清空后所有已删除布局都无法恢复，确定吗？", "清空", true);
      if (!ok) return;
      try {
        await api("/api/trash/empty", { method: "POST" });
        toast("回收站已清空");
        await openTrash();
        const el = $("#trashCount");
        if (el) { el.textContent = "0"; el.classList.add("hidden"); }
      } catch (err) { toast(err.message, true); }
    }
  };
}


/* ======================================================================
 * 7b. 模板内容配置（天气 / Ping / 图片组件）
 * ==================================================================== */
// Human-readable one-line weather status from /api/weather or refresh result,
// distinguishing "未配置" / stale error / live reading with update time.
function weatherStatusText(st) {
  if (!st) return "天气状态未知";
  const w = st.weather;
  if (w) {
    const parts = [];
    if (w.city) parts.push(w.city);
    if (w.temp != null) parts.push(`${Math.round(w.temp)}°C`);
    if (w.desc) parts.push(w.desc);
    if (w.humidity != null) parts.push(`湿度 ${Math.round(w.humidity)}%`);
    const upd = w.updated ? `（更新于 ${new Date(w.updated * 1000).toLocaleTimeString()}）` : "";
    return "当前天气：" + parts.join(" · ") + upd;
  }
  if (st.city) {
    const err = st.error || (st.meta && st.meta.error) || "未知错误";
    return `已配置「${st.city}」，但天气获取失败：${err}`;
  }
  return "未配置天气城市（天气模板会显示「未配置天气」）";
}

function currentWeatherStatus() {
  const settings = (S.state && S.state.settings) || {};
  const m = S.metrics || {};
  return {
    city: settings.weather_city || "",
    weather: m.weather || null,
    meta: m.weather_meta || {},
    error: (m.weather_meta && m.weather_meta.error) || "",
  };
}

// Save city + fetch weather synchronously; updates cached settings/metrics so
// every open preview (editor, template cards, dock) re-renders with real data.
async function performWeatherRefresh(city) {
  const r = await api("/api/weather/refresh", { method: "POST", json: { city } });
  if (S.state) S.state.settings.weather_city = r.city || "";
  try { await loadMetrics(); } catch (e) { /* ignore */ }
  return r;
}

// Save ping target then run one ICMP ping; returns {host, ok, ms} for the modal.
async function performPingTest(host) {
  host = String(host || "").trim();
  await api("/api/settings", { method: "POST", json: { ping_host: host } });
  if (S.state) S.state.settings.ping_host = host;
  const r = host ? await api("/api/ping/test", { method: "POST", json: { host } }) : { host: "", ok: false, ms: null };
  try { await loadMetrics(); } catch (e) { /* ignore */ }
  return r;
}

// Detect which content a layout needs configured: image widgets (media picker),
// weather variables ({weather_*}) and ping metrics.
function layoutConfigInfo(layout) {
  const widgets = (layout && layout.widgets) || [];
  const images = widgets.filter((w) => w.type === "image");
  let weatherCount = 0, pingCount = 0;
  widgets.forEach((w) => {
    const blob = JSON.stringify(w);
    if (blob.includes("weather_")) weatherCount++;
    if (w.metric === "ping" || blob.includes("{ping")) pingCount++;
  });
  return { images, weatherCount, pingCount };
}

// Unified "模板内容配置" modal: weather city (search/save+refresh), ping target
// (save+test) and image-widget media pickers for one layout. Reachable from
// pages rows, editor layout props, template library, and settings; returnTo
// restores the template library when opened from there.
async function openContentConfig(layoutId, returnTo, page) {
  let layout = null;
  if (layoutId) {
    try { layout = (await api("/api/layouts/" + encodeURIComponent(layoutId))).layout; }
    catch (e) { toast("布局不存在", true); return; }
  }
  let wst;
  try { wst = await api("/api/weather"); } catch (e) { wst = currentWeatherStatus(); }
  const settings = (S.state && S.state.settings) || {};
  const media = (S.state && S.state.media) || [];
  const info = layoutConfigInfo(layout);
  const m = $("#bigModal");
  const imgRows = layout ? (info.images.length ? info.images.map((w) => `
      <div class="cfg-row">
        <span>图片组件 <code>${esc(w.id)}</code></span>
        <select data-cfg-media="${esc(w.id)}">
          <option value="">（未选择图片）</option>
          ${media.map((md) => `<option value="${esc(md.id)}" ${md.id === w.media_id ? "selected" : ""}>${esc(md.name)}</option>`).join("")}
        </select>
      </div>`).join("") : '<div class="muted small">此布局没有图片组件。</div>') : "";
  m.innerHTML = `<div class="big-modal cfg-modal" role="dialog" aria-label="模板内容配置">
    <div class="tpl-head">
      <div class="tpl-head-top">
        <div><h2 class="tpl-title">模板内容配置</h2>
        <p class="tpl-sub">天气、Ping、图片等模板需要的实时数据在这里统一配置；模板预览与页面都使用真实主机 / 天气数据，不会填入伪造的示例值。</p></div>
        <button class="icon-btn" data-close-big title="关闭" aria-label="关闭">✕</button>
      </div>
    </div>
    <div class="tpl-body cfg-body">
      <section class="cfg-section">
        <div class="prop-title">天气（天气模板 / {weather_*} 变量）</div>
        <div class="row" style="align-items:flex-end">
          <div class="field" style="flex:1;margin:0;min-width:190px"><span>城市（中文 / 英文，或直接填「纬度,经度」）</span>
            <input type="text" id="cfgWeatherCity" value="${esc(settings.weather_city || "")}" placeholder="例如：上海 / 北京 / 31.22,121.46"></div>
          <button class="btn" id="cfgWeatherSearchBtn">搜索城市</button>
          <button class="btn primary" id="cfgWeatherSaveBtn">保存并刷新天气</button>
        </div>
        <div id="cfgWeatherCandidates" class="cfg-candidates"></div>
        <div class="cfg-status" id="cfgWeatherStatus">${esc(weatherStatusText(wst))}</div>
      </section>
      <section class="cfg-section">
        <div class="prop-title">网络延迟（Ping 指标）</div>
        <div class="row" style="align-items:flex-end">
          <div class="field" style="flex:1;margin:0;min-width:190px"><span>Ping 目标主机（全局）</span>
            <input type="text" id="cfgPingHost" value="${esc(settings.ping_host || "")}" placeholder="例如：223.5.5.5"></div>
          <button class="btn" id="cfgPingTestBtn">保存并测试</button>
        </div>
        <div class="cfg-status" id="cfgPingStatus">${esc(settings.ping_host ? `当前目标：${settings.ping_host}` : "未配置 Ping 目标（Ping 指标会显示 N/A）")}</div>
      </section>
      ${layout ? `<section class="cfg-section">
        <div class="prop-title">当前布局：${esc(layout.name || layout.id)}（${layout.width}×${layout.height}${page ? " · 页面「" + esc(page.name) + "」" : ""}）</div>
        <div class="cfg-row"><span>天气字段</span><span class="muted">${info.weatherCount ? `${info.weatherCount} 个组件使用 {weather_*}（由上方城市驱动）` : "无"}</span></div>
        <div class="cfg-row"><span>Ping 字段</span><span class="muted">${info.pingCount ? `${info.pingCount} 个组件使用 Ping（由上方目标驱动）` : "无"}</span></div>
        <div class="prop-title" style="margin-top:10px">图片组件（图文海报 / 相框等）</div>
        ${imgRows}
      </section>` : ""}
      <section class="cfg-section">
        <div class="prop-title">无需配置的实时数据</div>
        <p class="insp-note">主机名、IP、CPU / 内存 / Swap / 磁盘 / 温度 / 负载 / 网络速率 / 进程榜 / 时间日期 / 农历 / 传感器 / 磁盘列表等变量始终来自当前主机实时采样；模板库缩略图与编辑器预览也由实时数据渲染。</p>
      </section>
    </div>
    <div class="tpl-foot">
      <span class="muted small">修改后页面、模板预览与模板库缩略图会自动反映最新数据</span><span class="spacer"></span>
      <button class="btn" id="cfgCloseBtn">关闭</button>
    </div>
  </div>`;
  m.classList.remove("hidden");
  const closeCfg = () => {
    closeBigModal();
    if (returnTo === "templates") openTemplateLibrary();
  };
  m.onclick = (e) => { if (e.target === m) closeCfg(); };
  const closeBtn = m.querySelector("[data-close-big]");
  if (closeBtn) closeBtn.onclick = closeCfg;
  const footClose = m.querySelector("#cfgCloseBtn");
  if (footClose) footClose.onclick = closeCfg;
  const cityInp = m.querySelector("#cfgWeatherCity");
  const statusEl = m.querySelector("#cfgWeatherStatus");
  const candBox = m.querySelector("#cfgWeatherCandidates");
  const applyWeather = async (city) => {
    if (statusEl) statusEl.textContent = "正在获取天气…";
    try {
      const r = await performWeatherRefresh(city);
      if (statusEl) statusEl.textContent = weatherStatusText(r);
      if (r.weather) toast(`天气已更新：${r.weather.city || city} ${r.weather.desc || ""}`.trim());
      else if (r.city) toast(`天气获取失败：${r.error || "请检查城市名或网络"}`, true);
      else toast("已清除天气城市");
      await loadState();
      if (S.view === "editor" && S.layout) refreshEditorPreview();
    } catch (e) {
      if (statusEl) statusEl.textContent = "获取失败：" + e.message;
      toast(e.message, true);
    }
  };
  const searchBtn = m.querySelector("#cfgWeatherSearchBtn");
  if (searchBtn) searchBtn.onclick = async () => {
    const q = (cityInp && cityInp.value || "").trim();
    if (!q) { toast("请输入城市名", true); return; }
    if (candBox) candBox.innerHTML = '<span class="muted small">搜索中…</span>';
    try {
      const r = await api("/api/weather/search?q=" + encodeURIComponent(q));
      const res = r.results || [];
      if (candBox) {
        candBox.innerHTML = res.length
          ? res.map((c) => `<button class="chip" data-weather-pick="${esc(c.name)}" title="${esc(c.label)}">${esc(c.label)}</button>`).join("")
          : '<span class="muted small">没有找到匹配的城市；可以换个写法，或直接输入「纬度,经度」（如 31.22,121.46）。</span>';
        candBox.querySelectorAll("[data-weather-pick]").forEach((b) => {
          b.onclick = () => { if (cityInp) cityInp.value = b.dataset.weatherPick; applyWeather(b.dataset.weatherPick); };
        });
      }
    } catch (e) { if (candBox) candBox.innerHTML = `<span class="muted small">搜索失败：${esc(e.message)}</span>`; }
  };
  const saveBtn = m.querySelector("#cfgWeatherSaveBtn");
  if (saveBtn) saveBtn.onclick = () => applyWeather(cityInp ? cityInp.value.trim() : "");
  const pingInp = m.querySelector("#cfgPingHost");
  const pingStatus = m.querySelector("#cfgPingStatus");
  const pingBtn = m.querySelector("#cfgPingTestBtn");
  if (pingBtn) pingBtn.onclick = async () => {
    const host = (pingInp && pingInp.value || "").trim();
    if (pingStatus) pingStatus.textContent = host ? "测试中…" : "已清除";
    try {
      const r = await performPingTest(host);
      if (!host) { if (pingStatus) pingStatus.textContent = "未配置 Ping 目标（Ping 指标会显示 N/A）"; toast("已清除 Ping 目标"); }
      else if (pingStatus) pingStatus.textContent = r.ok ? `${r.host}：${r.ms} ms（已保存）` : `${r.host}：不可达（已保存）`;
      if (host) toast(r.ok ? `Ping ${r.host}: ${r.ms} ms` : `Ping ${r.host} 不可达`, !r.ok);
      await loadState();
    } catch (e) { if (pingStatus) pingStatus.textContent = "测试失败：" + e.message; toast(e.message, true); }
  };
  m.querySelectorAll("[data-cfg-media]").forEach((sel) => {
    sel.onchange = async () => {
      if (!layout) return;
      const wid = sel.dataset.cfgMedia;
      const wd = (layout.widgets || []).find((x) => x.id === wid);
      if (!wd) return;
      wd.media_id = sel.value;
      try {
        const r = await api("/api/layouts/" + encodeURIComponent(layout.id), { method: "PUT", json: layout });
        layout = r.layout;
        if (S.layout && S.layout.id === layout.id) {
          S.layout = r.layout;
          if (S.view === "editor") { renderWidgetBoxes(); renderProps(); refreshEditorPreview(); }
        }
        toast("已保存图片组件配置");
        await loadState();
      } catch (e) { toast(e.message, true); }
    };
  });
}

/* ======================================================================
 * 8. media library view
 * ==================================================================== */
function mediaTypeLabel(t) { return ({ image: "图片", gif: "GIF", video: "视频" }[t]) || t; }

function playConfig() {
  return {
    fit: ($("#playFit") && $("#playFit").value) || "contain",
    loop: $("#playLoop") ? $("#playLoop").checked : true,
    fps: Number(($("#playFps") && $("#playFps").value) || 12),
    interval: Number(($("#playInterval") && $("#playInterval").value) || 3),
  };
}

function renderMedia() {
  const root = $("#viewRoot");
  root.classList.remove("editor-root");
  const media = (S.state && S.state.media) || [];
  const app = (S.state && S.state.app) || {};
  const maxMb = app.max_upload_mb || 4096;
  root.innerHTML = `
  <div class="card">
    <div class="card-head"><h2>上传媒体</h2><span class="badge">PNG / JPG / GIF / MP4 / WebM · 上限 ${esc(String(maxMb))} MB</span></div>
    <div class="dropzone" id="dropzone">点击或拖拽文件到这里上传
      <input type="file" id="fileInput" multiple hidden accept="image/*,video/*,.gif,.mp4,.webm,.mkv,.mov,.avi">
    </div>
    <div class="upload-status" id="uploadStatus">大文件流式上传（不占内存）；视频时长不限、逐帧流式解码，可循环播放。</div>
  </div>
  <div class="card" style="margin-top:14px">
    <div class="card-head"><h2>播放设置</h2><div id="mediaPbState"></div></div>
    <div class="row" style="align-items:flex-end">
      <div class="field" style="width:140px;margin:0"><span>适配方式</span>
        <select id="playFit"><option value="contain">完整留边</option><option value="cover">裁剪铺满</option><option value="stretch">拉伸</option></select></div>
      <label class="check-wrap" style="padding-bottom:8px"><input type="checkbox" id="playLoop" checked> 循环</label>
      <div class="field" style="width:96px;margin:0"><span>视频帧率</span><input type="number" id="playFps" min="1" max="30" value="12"></div>
      <div class="field" style="width:116px;margin:0"><span>幻灯片间隔 s</span><input type="number" id="playInterval" min="0.5" step="0.5" value="3"></div>
      <span class="spacer"></span>
      <button class="btn primary" id="playSlideshow" data-action="media-slideshow" disabled>播放选中幻灯片 (<span id="selCount">0</span>)</button>
    </div>
    <div id="playbackControl" style="margin-top:12px"></div>
    <div class="muted small" id="rotHint" style="margin-top:6px"></div>
  </div>
  <div class="card" style="margin-top:14px">
    <div class="card-head"><h2>播放列表</h2><span class="muted small">图片/GIF 按停留秒切换，视频播完一段再切下一个</span><span class="spacer"></span><button class="btn primary sm" data-action="playlist-new">＋ 新建播放列表</button></div>
    <div id="playlistList" class="playlist-list"></div>
  </div>
  <div class="card" style="margin-top:14px">
    <div class="card-head"><h2>媒体库</h2><span class="badge" id="mediaCount">${media.length} 项</span></div>
    <div class="media-batch-bar" id="mediaBatchBar">
      <label class="check-wrap"><input type="checkbox" id="mediaSelectAll"> <span>全选</span></label>
      <span class="muted small" id="mediaSelInfo">已选 0 项</span>
      <span class="spacer"></span>
      <select id="batchPlaylistSel" title="选择要加入的播放列表" style="width:170px"></select>
      <button class="btn sm" data-action="media-batch-to-playlist" id="batchAddToPlaylist" disabled>加入播放列表</button>
      <button class="btn sm" data-action="media-save-playlist">用所选新建播放列表</button>
      <button class="btn sm danger" data-action="media-batch-del" id="batchDelBtn" disabled>批量删除</button>
    </div>
    <div class="media-grid" id="mediaGrid"></div>
  </div>`;
  const dz = $("#dropzone"), fi = $("#fileInput");
  dz.onclick = () => fi.click();
  fi.onchange = () => { uploadFiles(fi.files); fi.value = ""; };
  dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("drag"); };
  dz.ondragleave = () => dz.classList.remove("drag");
  dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("drag"); uploadFiles(e.dataTransfer.files); };
  renderMediaGrid();
  renderPlaylistList();
  updateBatchPlaylistSelect();
  const selAll = $("#mediaSelectAll");
  if (selAll) selAll.onchange = () => setAllMediaSelected(selAll.checked);
  tickMedia();
}

function updateBatchPlaylistSelect() {
  const sel = $("#batchPlaylistSel");
  if (!sel) return;
  const lists = (S.state && S.state.playlists) || [];
  const cur = sel.value;
  sel.innerHTML = lists.length
    ? lists.map((pl) => `<option value="${esc(pl.id)}">${esc(pl.name)} (${(pl.media_ids || []).length})</option>`).join("")
    : '<option value="">（还没有播放列表）</option>';
  if (cur && lists.some((pl) => pl.id === cur)) sel.value = cur;
}

function setAllMediaSelected(on) {
  const media = (S.state && S.state.media) || [];
  S.mediaSel = on ? new Set(media.map((m) => m.id)) : new Set();
  $$("#mediaGrid [data-msel]").forEach((cb) => {
    cb.checked = on;
    const card = cb.closest(".media-card");
    if (card) card.classList.toggle("sel", on);
  });
  updateMediaSelCount();
}

function uploadOneFile(file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/media");
    const token = localStorage.getItem("msu2_token");
    if (token) xhr.setRequestHeader("X-API-Token", token);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress(e.loaded / Math.max(1, e.total));
    };
    xhr.onerror = () => reject(new Error("网络错误"));
    xhr.onload = () => {
      let data = null;
      try { data = JSON.parse(xhr.responseText || "{}"); } catch (e) { /* ignore */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data || {});
      else reject(new Error((data && data.error) || (xhr.status + " " + xhr.statusText)));
    };
    const fd = new FormData();
    fd.append("file", file, file.name);
    xhr.send(fd);
  });
}

async function uploadFiles(files) {
  const list = Array.from(files || []);
  if (!list.length) return;
  let ok = 0;
  const statusEl = $("#uploadStatus");
  for (let i = 0; i < list.length; i++) {
    const f = list[i];
    try {
      if (statusEl) statusEl.textContent = `上传中（${i + 1}/${list.length}）：${f.name} …`;
      await uploadOneFile(f, (frac) => {
        if (!statusEl) return;
        const pct = Math.round(frac * 100);
        statusEl.innerHTML = `上传中（${i + 1}/${list.length}）：${esc(f.name)} ${pct}%`
          + `<div class="progress" style="margin-top:6px"><i style="width:${pct}%"></i></div>`;
      });
      ok++;
    } catch (e) { toast(`${f.name}: ${e.message}`, true); }
  }
  if (statusEl) statusEl.textContent = ok ? `已上传 ${ok} 个文件` : "上传失败";
  if (ok) toast(`已上传 ${ok} 个文件`);
  await loadState();
  renderMediaGrid();
}

function renderMediaGrid() {
  const grid = $("#mediaGrid");
  if (!grid) return;
  const media = (S.state && S.state.media) || [];
  const count = $("#mediaCount");
  if (count) count.textContent = `${media.length} 项`;
  if (!media.length) {
    grid.innerHTML = '<div class="muted small" style="padding:14px">还没有媒体，先上传图片、GIF 或视频。</div>';
    return;
  }
  grid.innerHTML = media.map((m) => {
    const sel = S.mediaSel.has(m.id);
    const meta = [mediaTypeLabel(m.type), fmtBytes(m.size)];
    if (m.width && m.height) meta.push(`${m.width}×${m.height}`);
    if (m.duration) meta.push(`${Number(m.duration).toFixed(1)}s`);
    if (m.frames) meta.push(`${m.frames} 帧`);
    return `<div class="media-card ${sel ? "sel" : ""}" data-mid="${esc(m.id)}">
      <img class="media-thumb" loading="lazy" src="/api/media/${encodeURIComponent(m.id)}/thumb" alt="">
      <div class="media-body">
        <div class="media-name" title="${esc(m.name)}">${esc(m.name)}</div>
        <div class="media-meta">${meta.map((x) => `<span>${esc(x)}</span>`).join("")}</div>
        <div class="media-actions">
          <label class="check-wrap"><input type="checkbox" data-msel="${esc(m.id)}" ${sel ? "checked" : ""}> 选</label>
          <button class="btn" data-action="media-play" data-id="${esc(m.id)}">播放</button>
          <button class="btn danger" data-action="media-del" data-id="${esc(m.id)}">删除</button>
        </div>
      </div></div>`;
  }).join("");
  grid.querySelectorAll("[data-msel]").forEach((cb) => {
    cb.onchange = () => {
      const id = cb.dataset.msel;
      if (cb.checked) S.mediaSel.add(id); else S.mediaSel.delete(id);
      cb.closest(".media-card").classList.toggle("sel", cb.checked);
      updateMediaSelCount();
    };
  });
  updateMediaSelCount();
}

function updateMediaSelCount() {
  const media = (S.state && S.state.media) || [];
  const n = S.mediaSel.size;
  const el = $("#selCount");
  if (el) el.textContent = String(n);
  const info = $("#mediaSelInfo");
  if (info) info.textContent = `已选 ${n} 项`;
  const btn = $("#playSlideshow");
  if (btn) btn.disabled = n === 0 || !currentDevice();
  const delBtn = $("#batchDelBtn");
  if (delBtn) delBtn.disabled = n === 0;
  const addBtn = $("#batchAddToPlaylist");
  if (addBtn) addBtn.disabled = n === 0 || !((S.state && S.state.playlists) || []).length;
  const all = $("#mediaSelectAll");
  if (all) {
    all.checked = media.length > 0 && n === media.length;
    all.indeterminate = n > 0 && n < media.length;
  }
}

function renderPlaylistList() {
  const box = $("#playlistList");
  if (!box) return;
  const lists = (S.state && S.state.playlists) || [];
  if (!lists.length) {
    box.innerHTML = '<div class="muted small" style="padding:6px 0">还没有播放列表。点「新建播放列表」把图片、GIF、视频排成列表循环播放；也可以先在媒体库勾选媒体再点「用选中项建播放列表」。</div>';
    return;
  }
  const mediaById = {};
  ((S.state && S.state.media) || []).forEach((m) => { mediaById[m.id] = m; });
  box.innerHTML = lists.map((pl) => {
    const items = (pl.media_ids || []).map((id) => mediaById[id]).filter(Boolean);
    const desc = items.slice(0, 5).map((m) => m.name).join(" → ") + (items.length > 5 ? " …" : "");
    return `<div class="playlist-row" data-plid="${esc(pl.id)}">
      <div class="pl-main">
        <div class="pl-name">${esc(pl.name)} <span class="badge">${items.length} 项</span> <span class="badge">${esc(String(pl.interval))}s/图</span> ${pl.loop ? '<span class="badge accent">循环</span>' : '<span class="badge">播完停止</span>'}</div>
        <div class="pl-desc" title="${esc(desc)}">${esc(desc || "（空）")}</div>
      </div>
      <div class="pl-actions">
        <button class="btn sm primary" data-action="playlist-play" data-id="${esc(pl.id)}" ${items.length ? "" : "disabled"}>▶ 播放</button>
        <button class="btn sm" data-action="playlist-edit" data-id="${esc(pl.id)}">编辑</button>
        <button class="btn sm danger" data-action="playlist-del" data-id="${esc(pl.id)}">删除</button>
      </div>
    </div>`;
  }).join("");
  updateBatchPlaylistSelect();
  updateMediaSelCount();
}

function openPlaylistEditor(playlistId) {
  const media = (S.state && S.state.media) || [];
  const existing = playlistId ? (((S.state && S.state.playlists) || []).find((p) => p.id === playlistId) || null) : null;
  const filterIds = (arr) => (arr || []).filter((id) => media.some((m) => m.id === id));
  const ids = existing ? filterIds(existing.media_ids) : filterIds(Array.from(S.mediaSel));
  S.plEdit = {
    id: existing ? existing.id : null,
    media_ids: ids,
  };
  const intervalEl = $("#playInterval"), fitEl = $("#playFit"), fpsEl = $("#playFps");
  const defaults = {
    name: existing ? existing.name : (ids.length ? "我的播放列表" : "播放列表"),
    interval: existing ? existing.interval : Number((intervalEl && intervalEl.value) || 3),
    loop: existing ? !!existing.loop : true,
    fit: existing ? existing.fit : ((fitEl && fitEl.value) || "contain"),
    fps: existing ? existing.fps : Number((fpsEl && fpsEl.value) || 12),
  };
  const m = $("#bigModal");
  const opt = (v, l, cur) => `<option value="${v}" ${v === cur ? "selected" : ""}>${l}</option>`;
  m.innerHTML = `<div class="big-modal narrow" role="dialog" aria-label="播放列表编辑">
    <div class="tpl-head">
      <div class="tpl-head-top">
        <div><h2 class="tpl-title">${existing ? "编辑播放列表" : "新建播放列表"}</h2>
        <p class="tpl-sub">列表按顺序播放：图片 / GIF 停留指定秒数，视频完整播完这一段再切下一个；开启「循环」后列表结束从头再来。</p></div>
        <button class="icon-btn" data-close-big title="关闭" aria-label="关闭">✕</button>
      </div>
    </div>
    <div class="tpl-body pl-editor-body">
      <div class="field-grid">
        <div class="field"><span>名称</span><input type="text" id="plName" maxlength="60" value="${esc(defaults.name)}"></div>
        <div class="field"><span>图片 / GIF 停留（秒）</span><input type="number" id="plInterval" min="0.3" step="0.5" value="${defaults.interval}"></div>
        <div class="field"><span>视频帧率 (fps)</span><input type="number" id="plFps" min="1" max="30" value="${defaults.fps}"></div>
        <div class="field"><span>适配方式</span><select id="plFit">${opt("contain", "完整留边", defaults.fit)}${opt("cover", "裁剪铺满", defaults.fit)}${opt("stretch", "拉伸", defaults.fit)}</select></div>
      </div>
      <label class="toggle-row" style="max-width:280px"><span>循环播放整个列表</span><input type="checkbox" id="plLoop" ${defaults.loop ? "checked" : ""}></label>
      <div class="pl-picker">
        <div><div class="prop-title">已选（按顺序播放）<span class="badge" id="plCount"></span></div><div id="plSelList" class="pl-list"></div></div>
        <div><div class="prop-title">媒体库（点添加）</div><div id="plPoolList" class="pl-list"></div></div>
      </div>
    </div>
    <div class="tpl-foot">
      <span class="muted small" id="plFootHint"></span><span class="spacer"></span>
      <button class="btn" id="plCancel">取消</button>
      <button class="btn" id="plSave">保存</button>
      <button class="btn primary" id="plSavePlay">保存并播放</button>
    </div>
  </div>`;
  m.classList.remove("hidden");
  m.onclick = (e) => { if (e.target === m) closeBigModal(); };
  const closeBtn = m.querySelector("[data-close-big]");
  if (closeBtn) closeBtn.onclick = closeBigModal;
  const cancelBtn = m.querySelector("#plCancel");
  if (cancelBtn) cancelBtn.onclick = closeBigModal;
  const saveBtn = m.querySelector("#plSave");
  if (saveBtn) saveBtn.onclick = () => savePlaylistEditor(false);
  const savePlayBtn = m.querySelector("#plSavePlay");
  if (savePlayBtn) savePlayBtn.onclick = () => savePlaylistEditor(true);
  renderPlPickerLists();
}

function renderPlPickerLists() {
  const ed = S.plEdit;
  if (!ed) return;
  const media = (S.state && S.state.media) || [];
  const byId = {};
  media.forEach((m) => { byId[m.id] = m; });
  const sel = $("#plSelList"), pool = $("#plPoolList"), cnt = $("#plCount");
  if (cnt) cnt.textContent = ` ${ed.media_ids.length} 项`;
  if (sel) {
    sel.innerHTML = ed.media_ids.length
      ? ed.media_ids.map((id, i) => {
        const m = byId[id];
        if (!m) return "";
        return `<div class="pl-item">
          <span class="pl-idx">${i + 1}</span>
          <span class="pl-name" title="${esc(m.name)}">${esc(m.name)}</span>
          <span class="badge">${mediaTypeLabel(m.type)}</span>
          <span class="pl-ops">
            <button data-pl-move="-1" data-i="${i}" ${i === 0 ? "disabled" : ""} title="上移">↑</button>
            <button data-pl-move="1" data-i="${i}" ${i === ed.media_ids.length - 1 ? "disabled" : ""} title="下移">↓</button>
            <button data-pl-remove="${i}" title="移除">✕</button>
          </span></div>`;
      }).join("")
      : '<div class="muted small" style="padding:10px">还没有添加媒体，从右侧点「添加」。</div>';
    sel.onclick = (e) => {
      const mv = e.target.closest("[data-pl-move]");
      if (mv) {
        const i = Number(mv.dataset.i), j = i + Number(mv.dataset.plMove);
        if (j < 0 || j >= ed.media_ids.length) return;
        [ed.media_ids[i], ed.media_ids[j]] = [ed.media_ids[j], ed.media_ids[i]];
        renderPlPickerLists();
        return;
      }
      const rm = e.target.closest("[data-pl-remove]");
      if (rm) { ed.media_ids.splice(Number(rm.dataset.plRemove), 1); renderPlPickerLists(); }
    };
  }
  if (pool) {
    const rest = media.filter((m) => !ed.media_ids.includes(m.id));
    pool.innerHTML = rest.length
      ? rest.map((m) => `<div class="pl-item">
          <span class="pl-name" title="${esc(m.name)}">${esc(m.name)}</span>
          <span class="badge">${mediaTypeLabel(m.type)}</span>
          <button class="btn sm" data-pl-add="${esc(m.id)}">添加</button>
        </div>`).join("")
      : '<div class="muted small" style="padding:10px">媒体库里的媒体都已加入（或媒体库为空）。</div>';
    pool.onclick = (e) => {
      const add = e.target.closest("[data-pl-add]");
      if (!add) return;
      if (!ed.media_ids.includes(add.dataset.plAdd)) ed.media_ids.push(add.dataset.plAdd);
      renderPlPickerLists();
    };
  }
}

async function savePlaylistEditor(andPlay) {
  const ed = S.plEdit;
  if (!ed) return;
  const name = (($("#plName") && $("#plName").value.trim()) || "播放列表").slice(0, 60);
  if (!ed.media_ids.length) { toast("请至少添加一个媒体", true); return; }
  const body = {
    name,
    media_ids: ed.media_ids.slice(),
    interval: Number(($("#plInterval") && $("#plInterval").value) || 3),
    loop: $("#plLoop") ? $("#plLoop").checked : true,
    fit: ($("#plFit") && $("#plFit").value) || "contain",
    fps: Number(($("#plFps") && $("#plFps").value) || 12),
  };
  try {
    let pl;
    if (ed.id) pl = (await api("/api/playlists/" + encodeURIComponent(ed.id), { method: "PUT", json: body })).playlist;
    else pl = (await api("/api/playlists", { method: "POST", json: body })).playlist;
    closeBigModal();
    S.plEdit = null;
    await loadState();
    if (S.view === "media") { renderPlaylistList(); tickMedia(); }
    toast("播放列表已保存：" + pl.name);
    if (andPlay) await globalAction("playlist-play", { dataset: { id: pl.id } });
  } catch (e) { toast(e.message, true); }
}

function tickMedia() {
  if (S.view !== "media") return;
  const dev = currentDevice();
  const stateEl = $("#mediaPbState");
  const ctl = $("#playbackControl");
  if (!stateEl || !ctl) return;
  const pb = dev && dev.playback;
  const settingsNow = (S.state && S.state.settings) || {};
  const rot = !!settingsNow.rotation_enabled;
  const pinnedNow = settingsNow.pinned_page || "";
  const hint = $("#rotHint");
  if (hint) hint.textContent = pinnedNow
    ? `停止播放后回到已固定页面「${pageName(pinnedNow)}」（轮播已关闭，可在「页面轮播」页或顶栏恢复轮播）。`
    : `停止播放后自动回到页面轮播（当前自动轮播：${rot ? "开" : "关"}，可在顶栏「轮播」按钮快速切换）。`;
  if (pb && pb.active) {
    stateEl.innerHTML = `<span class="badge accent">${esc(dev.name)}</span>`;
    ctl.innerHTML = playbackBarHtml(pb);
  } else {
    stateEl.innerHTML = "";
    ctl.innerHTML = dev
      ? `<div class="muted small">当前没有正在播放的内容。媒体卡片「播放」可单曲/单视频播放（可暂停/循环）；勾选多个可临时幻灯片；播放列表可循环混合播放图片/GIF/视频。${pb && pb.error ? " 上次错误：" + esc(pb.error) : ""}</div>`
      : `<div class="muted small">未检测到设备，插入屏幕后即可投放媒体。</div>`;
  }
  updateMediaSelCount();
}

/* ======================================================================
 * 9. pages & rotation view
 * ==================================================================== */
function pageName(id) {
  const p = ((S.state && S.state.pages) || []).find((x) => x.id === id);
  return p ? p.name : "—";
}

function renderPages() {
  const root = $("#viewRoot");
  root.classList.remove("editor-root");
  const settings = (S.state && S.state.settings) || {};
  const layouts = (S.state && S.state.layouts) || [];
  const dev = currentDevice();
  root.innerHTML = `
  <div class="card">
    <div class="card-head"><h2>轮播设置</h2></div>
    <div class="row" style="align-items:flex-end">
      <label class="check-wrap" style="padding-bottom:8px"><input type="checkbox" id="pgRotEnable" ${settings.rotation_enabled ? "checked" : ""}> 自动轮播</label>
      <div class="field" style="width:160px;margin:0"><span>页面默认时长 (秒)</span><input type="number" id="pgRotInterval" min="0.5" step="0.5" value="${settings.rotation_interval ?? 5}"></div>
      <div class="field" style="width:150px;margin:0"><span>重绘间隔 (秒)</span><input type="number" id="pgRefresh" min="0.2" step="0.1" value="${settings.refresh_interval ?? 1}"></div>
      <button class="btn primary" data-action="save-rotation">保存轮播设置</button>
      <span class="spacer"></span>
      ${dev ? `<span class="muted small">当前设备：${esc(dev.name)} · 当前页 <strong id="pgCurrent">${esc(pageName(dev.settings.active_page))}</strong></span>` : ""}
    </div>
  </div>
  <div class="card" style="margin-top:14px">
    <div class="card-head"><h2>页面列表</h2><span class="sub">顺序即轮播顺序；每台设备独立记住当前页，可拖动左侧 ⋮⋮ 排序；「固定」会关闭轮播并停在该页</span><span class="spacer"></span>
      <span class="page-rot-state">
        ${settings.pinned_page
          ? `<span class="badge accent">已固定：${esc(pageName(settings.pinned_page))}</span><button class="btn sm primary" data-action="page-unpin" title="取消固定并恢复自动轮播">恢复轮播</button>`
          : (settings.rotation_enabled
            ? `<span class="badge accent">轮播中</span><button class="btn sm" data-action="rotation-off" title="暂停自动轮播（不固定页面）">关闭轮播</button>`
            : `<span class="badge">轮播已关闭</span><button class="btn sm" data-action="rotation-on" title="重新开启自动轮播">开启轮播</button>`)}
      </span>
      <button class="btn sm" data-action="open-content-config" title="配置天气城市 / Ping / 图片等模板内容">模板内容配置</button></div>
    <div id="pageList"></div>
    <div class="divider"></div>
    <div class="row" style="align-items:flex-end">
      <div class="field" style="width:190px;margin:0"><span>新页面名称</span><input type="text" id="newPageName" placeholder="例如：天气"></div>
      <div class="field" style="width:220px;margin:0"><span>使用布局</span><select id="newPageLayout">${layouts.map((l) => `<option value="${esc(l.id)}">${esc(l.name)} (${l.width}×${l.height})</option>`).join("")}</select></div>
      <button class="btn" data-action="page-add">添加页面</button>
    </div>
  </div>`;
  renderPageList();
}

function renderPageList() {
  const box = $("#pageList");
  if (!box) return;
  const pages = (S.state && S.state.pages) || [];
  const layouts = (S.state && S.state.layouts) || [];
  const dev = currentDevice();
  const activeId = dev && dev.settings.active_page;
  const pinnedId = ((S.state && S.state.settings) || {}).pinned_page || "";
  if (!pages.length) { box.innerHTML = '<div class="muted small">还没有页面。</div>'; return; }
  box.innerHTML = pages.map((p, i) => `
    <div class="page-row ${p.id === activeId ? "active-page" : ""}" data-pid="${esc(p.id)}">
      <span class="pg-handle" draggable="true" title="拖动排序">⋮⋮</span>
      <span class="pg-idx">${i + 1}</span>
      <input type="text" class="pg-name" data-pg="name" value="${esc(p.name)}">
      <select class="pg-layout" data-pg="layout">${layouts.map((l) => `<option value="${esc(l.id)}" ${l.id === p.layout ? "selected" : ""}>${esc(l.name)} (${l.width}×${l.height})</option>`).join("")}</select>
      <input type="number" class="pg-dur" data-pg="duration" min="0.5" step="0.5" value="${p.duration ?? 5}" title="时长(秒)">
      <label class="check-wrap"><input type="checkbox" data-pg="enabled" ${p.enabled ? "checked" : ""}> 启用</label>
      <span class="spacer"></span>
      ${p.id === activeId ? '<span class="badge accent">当前页</span>' : ""}
      <button class="btn sm ${pinnedId === p.id ? "primary" : ""}" data-action="page-pin" data-id="${esc(p.id)}" title="关闭轮播并固定显示此页">${pinnedId === p.id ? "已固定" : "固定"}</button>
      <button class="btn sm" data-action="page-config" data-id="${esc(p.id)}" title="配置此页模板的天气/Ping/图片">配置</button>
      <button class="btn sm" data-action="page-apply" data-id="${esc(p.id)}">显示</button>
      <button class="btn sm" data-action="page-move" data-id="${esc(p.id)}" data-dir="-1" ${i === 0 ? "disabled" : ""}>↑</button>
      <button class="btn sm" data-action="page-move" data-id="${esc(p.id)}" data-dir="1" ${i === pages.length - 1 ? "disabled" : ""}>↓</button>
      <button class="btn sm danger" data-action="page-del" data-id="${esc(p.id)}">删除</button>
    </div>`).join("");
  // drag to reorder pages (handle on the left of each row)
  let dragPid = null;
  box.querySelectorAll(".pg-handle").forEach((h) => {
    const row = h.closest(".page-row");
    h.addEventListener("dragstart", (e) => {
      dragPid = row.dataset.pid;
      row.classList.add("dragging");
      try { e.dataTransfer.setData("text/plain", dragPid); e.dataTransfer.effectAllowed = "move"; } catch (err) { /* ignore */ }
    });
    h.addEventListener("dragend", () => { dragPid = null; row.classList.remove("dragging"); box.querySelectorAll(".drag-over").forEach((r) => r.classList.remove("drag-over")); });
  });
  box.querySelectorAll(".page-row").forEach((row) => {
    row.addEventListener("dragover", (e) => {
      if (!dragPid || dragPid === row.dataset.pid) return;
      e.preventDefault();
      row.classList.add("drag-over");
    });
    row.addEventListener("dragleave", () => row.classList.remove("drag-over"));
    row.addEventListener("drop", async (e) => {
      e.preventDefault();
      row.classList.remove("drag-over");
      const targetId = row.dataset.pid;
      if (!dragPid || dragPid === targetId) return;
      const ids = ((S.state && S.state.pages) || []).map((p) => p.id);
      const from = ids.indexOf(dragPid), to = ids.indexOf(targetId);
      if (from < 0 || to < 0) return;
      ids.splice(from, 1);
      ids.splice(to, 0, dragPid);
      try {
        await api("/api/pages/reorder", { method: "POST", json: { ids } });
        toast("页面顺序已更新");
        await loadState();
        renderPages();
      } catch (err) { toast(err.message, true); }
    });
  });
  box.querySelectorAll("[data-pid]").forEach((row) => {
    const pid = row.dataset.pid;
    row.querySelectorAll("[data-pg]").forEach((inp) => {
      inp.addEventListener("change", async () => {
        const key = inp.dataset.pg;
        let val = inp.type === "checkbox" ? inp.checked : inp.value;
        if (key === "duration") val = Number(val);
        try {
          await api("/api/pages/" + encodeURIComponent(pid), { method: "PUT", json: { [key]: val } });
          toast("页面已更新");
          loadState();
        } catch (e) { toast(e.message, true); }
      });
    });
  });
}

function tickPages() {
  if (S.view !== "pages") return;
  const dev = currentDevice();
  const activeId = dev && dev.settings.active_page;
  $$("#pageList .page-row").forEach((row) => {
    row.classList.toggle("active-page", row.dataset.pid === activeId);
  });
  const cur = $("#pgCurrent");
  if (cur) cur.textContent = pageName(activeId);
}

/* ======================================================================
 * 10. device info view (SFR / flash / logs / touch / offline slots)
 * ==================================================================== */
function renderDevice() {
  const root = $("#viewRoot");
  root.classList.remove("editor-root");
  const dev = currentDevice();
  if (!dev) {
    root.innerHTML = '<div class="card" style="padding:36px;text-align:center">未检测到设备，插入 USB 屏幕后自动发现。</div>';
    return;
  }
  root.innerHTML = `
  <div class="grid-2">
    <section class="card"><div class="card-head"><h2>设备信息</h2><button class="btn sm" data-action="dev-refresh">刷新</button></div><dl class="kv" id="devKv"></dl></section>
    <section class="card"><div class="card-head"><h2>触摸按键动作</h2></div><div id="touchForm"></div>
      <div class="btn-row" style="margin-top:10px"><button class="btn primary" data-action="touch-save">保存触摸动作</button>
      <button class="btn" data-action="sim-touch" data-gesture="click">模拟单击</button>
      <button class="btn" data-action="sim-touch" data-gesture="long">模拟长按</button></div>
      <div class="muted small" id="touchLast" style="margin-top:8px"></div></section>
  </div>
  <div class="grid-2" style="margin-top:14px">
    <section class="card"><div class="card-head"><h2>SFR 变量表</h2><button class="btn sm" data-action="load-sfr">读取 SFR</button></div><div id="sfrBox" class="muted small">点击「读取 SFR」从设备读取寄存器描述表。</div></section>
    <section class="card"><div class="card-head"><h2>Flash 与离线槽位</h2><button class="btn sm" data-action="load-flash">读取 Flash 信息</button></div><div id="flashBox" class="muted small">点击「读取 Flash 信息」查看分区与离线目录。</div><div id="flashJobBox"></div></section>
  </div>
  <div class="card" style="margin-top:14px"><div class="card-head"><h2>运行日志</h2><button class="btn sm" data-action="load-logs">刷新日志</button></div><div id="logBox" class="log-box">点击「刷新日志」加载最后 200 行。</div></div>`;
  renderTouchForm(dev);
  renderDeviceInfo();
  if (S.sfr) renderSfrBox();
  if (S.flash) renderFlashBox();
  if (S.logs) renderLogsBox();
}

function renderDeviceInfo() {
  const dev = currentDevice();
  const kv = $("#devKv");
  if (!dev || !kv) return;
  const info = dev.info || {}, st = dev.stats || {};
  const rows = [
    ["设备 ID", dev.id], ["名称", dev.name], ["类型", dev.kind === "sim" ? "模拟设备" : "USB 串口"],
    ["端口", dev.port], ["固件", "MSN " + (info.msn_version || "?")],
    ["分辨率", `${info.lcd_width}×${info.lcd_height}`], ["Flash", info.flash_name || "—"],
    ["Flash ID", info.flash_id != null ? "0x" + Number(info.flash_id).toString(16).toUpperCase() : "—"],
    ["UID", info.uid || "—"], ["状态", info.status != null ? String(info.status) : "—"],
    ["已发帧数", String(st.frames || 0)], ["最近帧耗时", (st.last_frame_ms ?? "—") + " ms"],
    ["最近帧大小", fmtBytes(st.last_frame_bytes || 0)], ["串口发送", fmtBytes(st.tx_bytes || 0)],
    ["错误次数", String(st.errors || 0)], ["最近错误", st.last_error || "—"],
    ["ADC 空闲/阈值", `${dev.touch?.adc_idle ?? "—"} / ${dev.touch?.adc_threshold ?? "—"}`],
    ["连接时间", new Date((st.connected_since || 0) * 1000).toLocaleString()],
  ];
  kv.innerHTML = rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
  const tl = $("#touchLast");
  if (tl) tl.textContent = dev.touch && dev.touch.last_event ? `最近触摸：${dev.touch.last_event} @ ${new Date(dev.touch.last_time * 1000).toLocaleTimeString()}` : "最近还没有触摸事件";
}

function renderTouchForm(dev) {
  const box = $("#touchForm");
  if (!box) return;
  const touch = (dev.settings && dev.settings.touch) || {};
  const actions = (S.state && S.state.touch_actions) || ["next_page", "prev_page", "flip", "toggle_play", "stop_playback", "clear", "none"];
  const labels = { next_page: "下一页", prev_page: "上一页", flip: "翻转 180°", toggle_play: "暂停/继续播放", stop_playback: "停止播放", next_media: "下一项播放", toggle_rotation: "切换自动轮播", clear: "清屏", none: "无操作" };
  const sel = (g, label) => `<div class="field-row" style="margin-bottom:8px"><label>${label}</label>
    <select data-touch-gesture="${g}">${actions.map((a) => `<option value="${esc(a)}" ${touch[g] === a ? "selected" : ""}>${esc(labels[a] || a)}</option>`).join("")}</select></div>`;
  box.innerHTML = sel("click", "单击") + sel("double", "双击") + sel("long", "长按");
}

function renderSfrBox() {
  const box = $("#sfrBox");
  if (!box) return;
  const recs = S.sfr || [];
  if (!recs.length) { box.innerHTML = '<div class="muted small">设备未返回 SFR 变量表。</div>'; return; }
  box.innerHTML = `<table class="table"><thead><tr><th>名称</th><th>类型</th><th>地址</th><th>长度</th><th>当前值</th></tr></thead><tbody>`
    + recs.map((r) => {
      let v = r.value;
      if (Array.isArray(v)) v = v.join(" ");
      return `<tr><td>${esc(r.name)}</td><td class="mono">${esc(r.type_name || r.dtype)}</td>`
        + `<td class="mono">${r.address != null ? "0x" + Number(r.address).toString(16).padStart(4, "0") : "—"}</td>`
        + `<td class="mono">${r.count ?? "—"}</td><td class="mono">${esc(v ?? "—")}</td></tr>`;
    }).join("") + `</tbody></table>`;
}

function renderFlashBox() {
  const box = $("#flashBox");
  if (!box) return;
  const f = S.flash;
  if (!f) return;
  const parts = f.partitions || [];
  const dir = f.directory || [];
  const media = (S.state && S.state.media) || [];
  box.className = "";
  box.innerHTML = `<div class="small muted" style="margin-bottom:6px">Flash：${esc(f.flash_name || "—")} · ${(f.flash_size / 1024 / 1024).toFixed(0)} MB · ${f.page_size} B/页</div>`
    + `<table class="table"><thead><tr><th>分区</th><th>起始页</th><th>页数</th><th>用途</th></tr></thead><tbody>`
    + parts.map((p) => `<tr><td class="mono">${esc(p.name)}</td><td class="mono">${p.start_page}</td><td class="mono">${p.pages}</td><td class="small muted">${esc(p.desc)}</td></tr>`).join("")
    + `</tbody></table>`
    + (dir.length ? `<div class="small muted" style="margin:10px 0 4px">离线目录（0x0FFE00，32 字节/条）</div><table class="table"><thead><tr><th>#</th><th>标志</th><th>间隔ms</th><th>帧数</th><th>起始页</th><th>尺寸</th></tr></thead><tbody>`
      + dir.map((d) => `<tr><td>${d.index}</td><td class="mono">0x${Number(d.flags).toString(16)}</td><td class="mono">${d.interval_ms}</td><td class="mono">${d.frames}</td><td class="mono">${d.start_page}</td><td class="mono">${d.width}×${d.height}</td></tr>`).join("")
      + `</tbody></table>` : "")
    + `<div class="divider"></div><h3>离线槽位烧录</h3>`
    + `<div class="muted small" style="margin-bottom:8px">写入 Flash 后，拔掉电脑或断线时设备仍显示内置内容（原厂固件离线时显示 Slot2，按键切 Slot1）。烧录会擦写对应 Flash 分区，请谨慎操作。</div>`
    + `<div class="row" style="align-items:flex-end"><div class="field" style="width:200px;margin:0"><span>选择媒体</span><select id="burnMedia">${media.map((m) => `<option value="${esc(m.id)}">${esc(m.name)} (${esc(m.type)})</option>`).join("")}</select></div>`
    + `<div class="field" style="width:190px;margin:0"><span>槽位</span><select id="burnSlot"><option value="offline_still">离线静态图（页 3826）</option><option value="anim">离线圈动图 36 帧（页 0–3599）</option></select></div>`
    + `<button class="btn danger" data-action="flash-burn">烧录到 Flash</button></div>`
    + `<div class="row" style="margin-top:10px"><span class="small muted">离线静态图分区（100 页 = 25.6 KB）备份：</span>`
    + `<a class="btn sm" href="/api/devices/${encodeURIComponent(currentDevice().id)}/flash/region?page=3826&pages=100" download="msu2-offline-still.bin">下载备份 .bin</a>`
    + `<label class="btn sm">恢复 .bin…<input type="file" id="flashRestoreFile" accept=".bin,application/octet-stream" hidden></label></div>`;
  const rf = document.getElementById("flashRestoreFile");
  if (rf) rf.onchange = async () => {
    const f = rf.files[0]; rf.value = "";
    if (!f) return;
    const dev = currentDevice(); if (!dev) return;
    const buf = await f.arrayBuffer();
    if (buf.byteLength % 256 !== 0) { toast("文件大小必须是 256 的倍数", true); return; }
    const ok = await modalConfirm("恢复离线图", `将 ${buf.byteLength} 字节写入 Flash 页 3826 起（${buf.byteLength / 256} 页），会覆盖当前离线静态图。确认继续？`, "恢复", true);
    if (!ok) return;
    let bin = ""; const bytes = new Uint8Array(buf);
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    try {
      await api(`/api/devices/${encodeURIComponent(dev.id)}/flash/region`, { method: "POST", json: { page: 3826, data_b64: btoa(bin) } });
      toast("已恢复离线静态图");
      await loadState();
    } catch (e) { toast(e.message, true); }
  };
}

function renderLogsBox() {
  const box = $("#logBox");
  if (!box) return;
  box.textContent = (S.logs || []).join("\n") || "（暂无日志）";
  box.scrollTop = box.scrollHeight;
}

function tickDevice() {
  if (S.view !== "device") return;
  renderDeviceInfo();
  const dev = currentDevice();
  const job = dev && dev.flash_job;
  const jb = $("#flashJobBox");
  if (jb && job) {
    jb.innerHTML = `<div class="playback-bar" style="margin-top:10px"><span class="pb-title">${esc(job.media_name || "")} · ${job.slot === "anim" ? "36 帧动图" : "离线静态图"}</span>`
      + `<div class="progress"><i style="width:${clamp(job.progress || 0, 0, 100)}%"></i></div>`
      + `<span class="mono small">${job.progress ?? 0}%</span><span class="small">${esc(job.message || "")}</span>`
      + (job.error ? `<span class="badge danger">${esc(job.error)}</span>` : "") + `</div>`;
  } else if (jb) jb.innerHTML = "";
}

/* ======================================================================
 * 11. settings view
 * ==================================================================== */
function deviceSettingsFormHtml(dev) {
  const ds = (dev && dev.settings) || {};
  return `
  <div class="field-grid">
    <div class="field"><span>物理安装方向</span>
      <select id="devOrientation">
        <option value="landscape" ${ds.orientation !== "portrait" ? "selected" : ""}>横放 (160×80)</option>
        <option value="portrait" ${ds.orientation === "portrait" ? "selected" : ""}>竖挂 (80×160)</option>
      </select></div>
    <div class="field"><span>设备亮度 <span class="mono" id="devBrightVal">${ds.brightness ?? 100}%</span></span>
      <input type="range" id="devBright" min="10" max="100" step="5" value="${ds.brightness ?? 100}"></div>
  </div>
  <label class="toggle-row"><span>翻转 180°（硬件 LCD_State，预览同步旋转）</span><input type="checkbox" id="devFlip" ${ds.flip ? "checked" : ""}></label>
  <label class="toggle-row"><span>水平镜像（软件）</span><input type="checkbox" id="devMirrorH" ${ds.mirror_h ? "checked" : ""}></label>
  <label class="toggle-row"><span>垂直镜像（软件）</span><input type="checkbox" id="devMirrorV" ${ds.mirror_v ? "checked" : ""}></label>
  <div class="btn-row" style="margin-top:10px"><button class="btn primary" data-action="save-device-settings">保存设备设置</button></div>
  <div class="muted small" style="margin-top:8px">修改选项时右下角「虚拟屏幕」立即按新配置模拟真实屏幕的最终显示效果（未保存也可预览）。</div>`;
}

function settingsOverridesFromForm() {
  if (!$("#devFlip")) return null;
  return {
    flip: $("#devFlip").checked,
    orientation: $("#devOrientation").value,
    mirror_h: $("#devMirrorH").checked,
    mirror_v: $("#devMirrorV").checked,
    brightness: Number($("#devBright").value),
  };
}

function renderSettings() {
  const root = $("#viewRoot");
  root.classList.remove("editor-root");
  const settings = (S.state && S.state.settings) || {};
  const dev = currentDevice();
  const app = (S.state && S.state.app) || {};
  const pref = themePref();
  root.innerHTML = `
  <div class="grid-2">
    <section class="card">
      <div class="card-head"><h2>全局设置</h2></div>
      <div class="field-grid">
        <div class="field"><span>刷新间隔 (秒)</span><input type="number" id="setRefresh" min="0.2" step="0.1" value="${settings.refresh_interval ?? 1}"></div>
        <div class="field"><span>页面默认时长 (秒)</span><input type="number" id="setRotInterval" min="0.5" step="0.5" value="${settings.rotation_interval ?? 5}"></div>
        <div class="field"><span>全局亮度 <span class="mono" id="setBrightVal">${settings.brightness ?? 100}%</span></span><input type="range" id="setBright" min="10" max="100" step="5" value="${settings.brightness ?? 100}"></div>
        <div class="field"><span>竖屏旋转方向</span>
          <select id="setPortraitRot"><option value="cw" ${settings.portrait_rotate === "cw" ? "selected" : ""}>顺时针 90°</option><option value="ccw" ${settings.portrait_rotate === "ccw" ? "selected" : ""}>逆时针 90°</option></select></div>
      </div>
      <div class="field"><span>界面主题（保存在此浏览器）</span>
        <div class="seg" id="themeSeg">
          <button type="button" data-theme-pref="dark" class="${pref === "dark" ? "active" : ""}">深色</button>
          <button type="button" data-theme-pref="light" class="${pref === "light" ? "active" : ""}">浅色</button>
          <button type="button" data-theme-pref="auto" class="${pref === "auto" ? "active" : ""}">跟随系统</button>
        </div>
      </div>
      <label class="toggle-row"><span>自动轮播</span><input type="checkbox" id="setRotEnable" ${settings.rotation_enabled ? "checked" : ""}></label>
      <label class="toggle-row"><span>防烧屏（每帧随机偏移 1–2 px）</span><input type="checkbox" id="setAntiBurn" ${settings.anti_burn ? "checked" : ""}></label>
      <div class="field-grid" style="margin-top:8px">
        <div class="field"><span>Ping 目标主机（可选）</span><input type="text" id="setPing" value="${esc(settings.ping_host || "")}" placeholder="如 223.5.5.5"></div>
        <div class="field"><span>天气城市（可选，保存后自动加载天气）</span><input type="text" id="setWeather" value="${esc(settings.weather_city || "")}" placeholder="如 上海 / 北京 / 31.22,121.46"></div>
      </div>
      <div class="row" style="margin-bottom:8px">
        <span class="muted small" id="settingsWeatherStatus">${esc(weatherStatusText(currentWeatherStatus()))}</span>
        <span class="spacer"></span>
        <button class="btn sm" data-action="open-content-config" title="搜索城市、测试 Ping、配置图片组件">模板内容配置…</button>
      </div>
      <div class="field"><span>访问令牌（可选，留空不鉴权）</span><input type="password" id="setToken" value="${esc(settings.web_token || "")}" placeholder="设置后 API 需要 X-API-Token"></div>
      <div class="btn-row" style="margin-top:10px"><button class="btn primary" data-action="save-settings">保存全局设置</button></div>
    </section>
    <section class="card">
      <div class="card-head"><h2>当前设备显示设置</h2><span class="badge accent">${dev ? esc(dev.name) : "无设备"}</span></div>
      ${dev ? deviceSettingsFormHtml(dev) : '<div class="muted small">未检测到设备</div>'}
    </section>
  </div>
  <div class="card" style="margin-top:14px">
    <div class="card-head"><h2>关于</h2></div>
    <dl class="kv" id="aboutKv"></dl>
    <p class="muted small" style="margin:10px 0 0">修改显示选项时，右下角「虚拟屏幕」实时模拟真实屏幕的最终显示效果（180° 翻转、横竖屏、镜像、亮度），无需保存即可预览。</p>
  </div>`;
  const about = $("#aboutKv");
  if (about) {
    about.innerHTML = [
      ["应用", `${app.name || "MSU2 Web Console"} v${app.version || ""}`],
      ["运行模式", app.sim ? "模拟设备 (SIM)" : "USB 串口设备"],
      ["数据目录", app.data_dir || "—"],
      ["服务端口", "8095 (可用 --port 修改)"],
    ].map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
  }
  $$("[data-theme-pref]", root).forEach((b) => {
    b.onclick = () => {
      setThemePref(b.dataset.themePref);
      $$("[data-theme-pref]", root).forEach((x) => x.classList.toggle("active", x.dataset.themePref === b.dataset.themePref));
    };
  });
  if (dev) {
    const bind = (id, handler) => { const el = $(id); if (el) { el.addEventListener("input", handler); el.addEventListener("change", handler); } };
    const live = () => {
      const bv = $("#devBrightVal");
      if (bv) bv.textContent = $("#devBright").value + "%";
      refreshDock(settingsOverridesFromForm());
      updateDockBadge(settingsOverridesFromForm());
    };
    ["#devFlip", "#devOrientation", "#devMirrorH", "#devMirrorV", "#devBright"].forEach((id) => bind(id, live));
  }
  const sb = $("#setBright");
  if (sb) sb.addEventListener("input", () => { const v = $("#setBrightVal"); if (v) v.textContent = sb.value + "%"; });
}

/** Update only the dock badge from unsaved override values. */
function updateDockBadge(ov) {
  const badge = $("#dockBadge");
  if (!badge || !ov) return;
  const tags = [];
  if (ov.flip) tags.push("180° 翻转");
  tags.push(ov.orientation === "portrait" ? "竖屏" : "横屏");
  if (ov.mirror_h || ov.mirror_v) tags.push("镜像");
  badge.textContent = tags.join(" · ");
}

/* ======================================================================
 * 12. API reference view
 * ==================================================================== */
const API_DOCS = [
  ["GET", "/api/health", "健康检查"],
  ["GET", "/api/state", "完整状态：设备、页面、布局、设置、媒体、播放列表"],
  ["GET", "/api/metrics", "主机指标快照（含历史序列、weather / weather_meta）"],
  ["GET", "/api/weather", "当前天气状态：城市、实时天气、错误与更新时间"],
  ["GET", "/api/weather/search?q=上海", "城市搜索（Open-Meteo 地理编码，支持中文/英文/纬度,经度）"],
  ["POST", "/api/weather/refresh", "保存并刷新天气：{city}（同步返回实时天气或错误）"],
  ["POST", "/api/ping/test", "测试 Ping：{host}（同时保存 ping_host 到全局设置）"],
  ["GET", "/api/devices", "设备列表"],
  ["POST", "/api/devices/scan", "立即重新扫描串口"],
  ["GET", "/api/devices/<id>", "设备详情（含 SFR 变量表）"],
  ["POST", "/api/devices/<id>/reconnect", "重连设备"],
  ["POST", "/api/devices/<id>/settings", "更新设备设置（flip / orientation / mirror / brightness / touch）"],
  ["POST", "/api/devices/<id>/page", "切页：{page_id} 或 {step: 1|-1}"],
  ["POST", "/api/devices/<id>/clear", "清屏"],
  ["POST", "/api/devices/<id>/play", "播放媒体：{media_id | playlist_id | kind:'slideshow', media_ids, fit, loop, fps, interval}"],
  ["POST", "/api/devices/<id>/playback", "播放控制：{action:'pause'|'resume'|'stop'|'toggle'|'next'|'prev'}"],
  ["GET", "/api/devices/<id>/preview.png?scale=4", "设备当前实际画面（含翻转、亮度）"],
  ["GET", "/api/devices/<id>/simulated.png?scale=3&flip=0&orientation=landscape", "模拟面板显示（可覆盖设置即时预览）"],
  ["GET", "/api/devices/<id>/sfr", "SFR 寄存器描述与当前值"],
  ["GET", "/api/devices/<id>/flash", "Flash 分区与离线目录"],
  ["POST", "/api/devices/<id>/flash/slot", "烧录离线槽位：{slot:'offline_still'|'anim', media_id}"],
  ["GET", "/api/layouts", "布局列表"],
  ["GET", "/api/layouts/<id>", "读取布局"],
  ["PUT", "/api/layouts/<id>", "保存布局（JSON；可带 template_id 记录来源模板）"],
  ["POST", "/api/layouts/<id>/duplicate", "复制布局：{name}"],
  ["DELETE", "/api/layouts/<id>", "移到回收站（?permanent=1 彻底删除；被页面使用则拒绝）"],
  ["GET", "/api/layouts/<id>/preview.png", "布局实时预览 PNG"],
  ["POST", "/api/preview?scale=4", "用给定布局 + 实时数据渲染预览 PNG"],
  ["POST", "/api/simulated?scale=3", "用给定布局模拟设备最终显示 PNG"],
  ["GET", "/api/templates", "模板库：内置 + 自定义，含分类、使用数"],
  ["GET", "/api/templates/<id>", "模板详情"],
  ["GET", "/api/templates/<id>/preview.png?scale=2", "模板预览 PNG"],
  ["POST", "/api/templates", "保存自定义模板：{name, category, description, layout, source_layout_id}"],
  ["PUT", "/api/templates/<id>", "更新自定义模板（内置只读）"],
  ["DELETE", "/api/templates/<id>", "删除自定义模板"],
  ["GET", "/api/trash", "回收站：已删除的布局"],
  ["POST", "/api/trash/<trash_id>/restore", "恢复回收站中的布局"],
  ["DELETE", "/api/trash/<trash_id>", "彻底删除回收站条目"],
  ["POST", "/api/trash/empty", "清空回收站"],
  ["GET", "/api/pages", "页面列表"],
  ["POST", "/api/pages", "新增页面：{name, layout, duration, enabled}"],
  ["PUT", "/api/pages/<id>", "更新页面"],
  ["DELETE", "/api/pages/<id>", "删除页面"],
  ["POST", "/api/pages/reorder", "页面排序：{ids:[...]}"],
  ["GET", "/api/settings", "全局设置"],
  ["POST", "/api/settings", "更新全局设置"],
  ["GET", "/api/playlists", "播放列表列表（图片/GIF/视频循环列表）"],
  ["POST", "/api/playlists", "新建播放列表：{name, media_ids, interval, loop, fit, fps}"],
  ["PUT", "/api/playlists/<id>", "更新播放列表"],
  ["DELETE", "/api/playlists/<id>", "删除播放列表（不删媒体）"],
  ["GET", "/api/media", "媒体列表"],
  ["POST", "/api/media", "上传媒体（流式写盘；multipart file 或原始字节；上限 MSU2_MAX_UPLOAD_MB，默认 4096 MB）"],
  ["DELETE", "/api/media/<id>", "删除媒体"],
  ["GET", "/api/media/<id>/thumb", "缩略图 PNG"],
  ["GET", "/api/logs?lines=200", "服务日志"],
  ["GET", "/api/events", "SSE 实时状态流"],
];

function renderApi() {
  const root = $("#viewRoot");
  root.classList.remove("editor-root");
  root.innerHTML = `
  <div class="card">
    <div class="card-head"><h2>REST API</h2><span class="badge">JSON · 可选 X-API-Token</span></div>
    <div>${API_DOCS.map(([m, p, d]) => `<div class="api-item"><span class="api-method ${m.toLowerCase()}">${m}</span><span class="api-path">${esc(p)}</span><span class="api-desc">${esc(d)}</span></div>`).join("")}</div>
  </div>
  <div class="card" style="margin-top:14px">
    <div class="card-head"><h2>示例</h2></div>
    <div class="code-box"># 查看状态
curl http://localhost:8095/api/state

# 切换页面
curl -X POST http://localhost:8095/api/devices/&lt;id&gt;/page \\
  -H 'Content-Type: application/json' -d '{"page_id":"overview"}'

# 从模板新建布局（模板库：GET /api/templates）
curl -X POST http://localhost:8095/api/templates \\
  -H 'Content-Type: application/json' \\
  -d '{"name":"我的总览","category":"自定义","layout_id":"overview"}'

# 恢复回收站里的布局
curl -X POST http://localhost:8095/api/trash/&lt;trash_id&gt;/restore

# 播放视频
curl -X POST http://localhost:8095/api/devices/&lt;id&gt;/play \\
  -H 'Content-Type: application/json' -d '{"media_id":"&lt;mid&gt;","fit":"contain","loop":true,"fps":12}'

# 推图片（先上传）
curl -F file=@photo.jpg http://localhost:8095/api/media

# 订阅状态事件流
curl -N http://localhost:8095/api/events</div>
  </div>`;
}

/* ======================================================================
 * 13. bootstrap, global actions & keyboard
 * ==================================================================== */
async function globalAction(act, el) {
  const dev = currentDevice();
  const did = el.dataset.id || (dev && dev.id);
  try {
    switch (act) {
      case "theme-toggle": {
        const next = resolvedTheme() === "dark" ? "light" : "dark";
        setThemePref(next);
        toast(next === "light" ? "已切换到浅色模式" : "已切换到深色模式");
        break;
      }
      case "select-device": {
        S.deviceId = el.dataset.id;
        localStorage.setItem("msu2_device", S.deviceId);
        renderHeader();
        if (S.view === "dashboard") renderDashboard();
        else if (S.view === "settings") renderSettings();
        else if (S.view === "device") renderDevice();
        else if (S.view === "media") { renderMedia(); }
        refreshDock();
        break;
      }
      case "rescan":
        await api("/api/devices/scan", { method: "POST" });
        toast("已触发重新扫描");
        await loadState();
        break;
      case "reconnect":
        if (!dev) return;
        await api(`/api/devices/${encodeURIComponent(dev.id)}/reconnect`, { method: "POST" });
        toast("正在重连设备…");
        await loadState();
        break;
      case "flip": {
        if (!dev) return;
        const detail = await api(`/api/devices/${encodeURIComponent(dev.id)}`);
        const cur = detail.device && detail.device.settings ? detail.device.settings.flip : (dev.settings.flip ? 1 : 0);
        const res = await api(`/api/devices/${encodeURIComponent(dev.id)}/settings`, { method: "POST", json: { flip: cur ? 0 : 1 } });
        if (S.state) {
          const d = S.state.devices.find((x) => x.id === dev.id);
          if (d && res.settings) d.settings = res.settings;
        }
        toast(res.settings && res.settings.flip ? "已翻转 180°" : "已恢复正常方向");
        await loadState();
        break;
      }
      case "clear":
        if (!dev) return;
        await api(`/api/devices/${encodeURIComponent(dev.id)}/clear`, { method: "POST" });
        toast("已清屏");
        await loadState();
        break;
      case "page-prev":
      case "page-next":
        if (!dev) return;
        await api(`/api/devices/${encodeURIComponent(dev.id)}/page`, { method: "POST", json: { step: act === "page-next" ? 1 : -1 } });
        await loadState();
        break;
      case "set-page":
        if (!dev) return;
        await api(`/api/devices/${encodeURIComponent(dev.id)}/page`, { method: "POST", json: { page_id: el.dataset.id } });
        await loadState();
        break;
      case "pb-toggle": {
        if (!dev) return;
        const detail = await api(`/api/devices/${encodeURIComponent(dev.id)}`);
        const fresh = detail.device && detail.device.playback;
        const action = fresh && fresh.paused ? "resume" : "pause";
        await api(`/api/devices/${encodeURIComponent(dev.id)}/playback`, { method: "POST", json: { action } });
        await loadState();
        break;
      }
      case "pb-prev":
      case "pb-next": {
        if (!dev) return;
        await api(`/api/devices/${encodeURIComponent(dev.id)}/playback`, { method: "POST", json: { action: act === "pb-next" ? "next" : "prev" } });
        await loadState();
        break;
      }
      case "pb-stop": {
        if (!dev) return;
        await api(`/api/devices/${encodeURIComponent(dev.id)}/playback`, { method: "POST", json: { action: "stop" } });
        const rotOn = !!(((S.state && S.state.settings) || {}).rotation_enabled);
        toast(rotOn ? "已停止播放，恢复页面轮播" : "已停止播放");
        await loadState();
        break;
      }
      case "toggle-rotation": {
        const cur = !!(((S.state && S.state.settings) || {}).rotation_enabled);
        const wasPinned = !!(((S.state && S.state.settings) || {}).pinned_page);
        const r = await api("/api/settings", { method: "POST", json: { rotation_enabled: !cur } });
        if (S.state) S.state.settings = Object.assign({}, S.state.settings, r.settings || {});
        updateRotToggle();
        toast(r.settings && r.settings.rotation_enabled
          ? (wasPinned ? "已取消固定，恢复自动轮播" : "已开启自动轮播") : "已暂停自动轮播");
        await loadState();
        if (S.view === "pages") renderPages();
        break;
      }
      case "page-pin": {
        const pid = el.dataset.id;
        await api(`/api/pages/${encodeURIComponent(pid)}/pin`, { method: "POST", json: { device_id: S.deviceId || null } });
        toast(`已固定「${pageName(pid)}」并关闭轮播`);
        await loadState();
        if (S.view === "pages") renderPages();
        break;
      }
      case "page-unpin": {
        await api("/api/pages/unpin", { method: "POST", json: { device_id: S.deviceId || null } });
        toast("已取消固定，恢复自动轮播");
        await loadState();
        if (S.view === "pages") renderPages();
        break;
      }
      case "rotation-off": {
        await api("/api/settings", { method: "POST", json: { rotation_enabled: false } });
        toast("已关闭自动轮播");
        await loadState();
        if (S.view === "pages") renderPages();
        break;
      }
      case "rotation-on": {
        await api("/api/settings", { method: "POST", json: { rotation_enabled: true } });
        toast("已开启自动轮播");
        await loadState();
        if (S.view === "pages") renderPages();
        break;
      }
      case "open-content-config":
        openContentConfig(null, null);
        break;
      case "page-config": {
        const pg = ((S.state && S.state.pages) || []).find((p) => p.id === el.dataset.id);
        if (pg) openContentConfig(pg.layout, null, pg);
        break;
      }
      case "playlist-new":
      case "media-save-playlist":
        openPlaylistEditor(null);
        break;
      case "playlist-edit":
        openPlaylistEditor(el.dataset.id);
        break;
      case "playlist-del": {
        const id = el.dataset.id;
        const pl = ((S.state && S.state.playlists) || []).find((p) => p.id === id);
        const ok = await modalConfirm("删除播放列表", `删除播放列表「${pl ? pl.name : id}」？不会删除媒体文件。`, "删除", true);
        if (!ok) return;
        await api("/api/playlists/" + encodeURIComponent(id), { method: "DELETE" });
        toast("播放列表已删除");
        await loadState();
        if (S.view === "media") { renderPlaylistList(); tickMedia(); }
        break;
      }
      case "media-batch-to-playlist": {
        const pid = $("#batchPlaylistSel") && $("#batchPlaylistSel").value;
        const pl = ((S.state && S.state.playlists) || []).find((p) => p.id === pid);
        if (!pl) { toast("请先新建一个播放列表", true); return; }
        const curIds = pl.media_ids || [];
        const addIds = Array.from(S.mediaSel).filter((id) => !curIds.includes(id));
        if (!addIds.length) { toast("所选媒体已在播放列表中", true); return; }
        await api("/api/playlists/" + encodeURIComponent(pid), { method: "PUT", json: { media_ids: curIds.concat(addIds) } });
        toast(`已把 ${addIds.length} 项加入「${pl.name}」`);
        await loadState();
        if (S.view === "media") { renderPlaylistList(); tickMedia(); }
        break;
      }
      case "media-batch-del": {
        const ids = Array.from(S.mediaSel);
        if (!ids.length) return;
        const ok = await modalConfirm("批量删除媒体", `确定删除选中的 ${ids.length} 个媒体文件吗？播放列表里的对应引用会一并移除。`, "批量删除", true);
        if (!ok) return;
        let done = 0;
        for (const id of ids) {
          try { await api("/api/media/" + encodeURIComponent(id), { method: "DELETE" }); done++; } catch (e) { toast(e.message, true); }
        }
        S.mediaSel.clear();
        toast(`已删除 ${done} 个媒体`);
        await loadState();
        if (S.view === "media") { renderMediaGrid(); renderPlaylistList(); tickMedia(); }
        break;
      }
      case "playlist-play": {
        if (!dev) { toast("未检测到设备", true); return; }
        const id = el.dataset.id;
        await api(`/api/devices/${encodeURIComponent(dev.id)}/play`, { method: "POST", json: { playlist_id: id } });
        const pl = ((S.state && S.state.playlists) || []).find((p) => p.id === id);
        toast("开始播放列表：" + (pl ? pl.name : id));
        await loadState();
        if (S.view === "media") tickMedia();
        break;
      }
      case "media-play": {
        if (!dev) { toast("未检测到设备", true); return; }
        const cfg = playConfig();
        await api(`/api/devices/${encodeURIComponent(dev.id)}/play`, { method: "POST", json: { media_id: el.dataset.id, fit: cfg.fit, loop: cfg.loop, fps: cfg.fps } });
        toast("开始播放");
        await loadState();
        tickMedia();
        break;
      }
      case "media-slideshow": {
        if (!dev) { toast("未检测到设备", true); return; }
        const cfg = playConfig();
        await api(`/api/devices/${encodeURIComponent(dev.id)}/play`, { method: "POST", json: { kind: "slideshow", media_ids: Array.from(S.mediaSel), fit: cfg.fit, loop: cfg.loop, interval: cfg.interval } });
        toast("开始播放幻灯片");
        await loadState();
        tickMedia();
        break;
      }
      case "media-del": {
        const id = el.dataset.id;
        const ok = await modalConfirm("删除媒体", "确定从媒体库删除这个文件吗？", "删除", true);
        if (!ok) return;
        await api(`/api/media/${encodeURIComponent(id)}`, { method: "DELETE" });
        S.mediaSel.delete(id);
        toast("已删除");
        await loadState();
        renderMediaGrid();
        renderPlaylistList();
        break;
      }
      case "page-add": {
        const name = $("#newPageName").value.trim();
        const layout = $("#newPageLayout").value;
        if (!name) { toast("请输入页面名称", true); return; }
        await api("/api/pages", { method: "POST", json: { name, layout, duration: 5, enabled: true } });
        toast("页面已添加");
        await loadState();
        renderPages();
        break;
      }
      case "page-apply":
        if (!dev) { toast("未检测到设备", true); return; }
        await api(`/api/devices/${encodeURIComponent(dev.id)}/page`, { method: "POST", json: { page_id: el.dataset.id } });
        toast("已切换页面");
        await loadState();
        tickPages();
        break;
      case "page-move": {
        const pages = ((S.state && S.state.pages) || []).map((p) => p.id);
        const i = pages.indexOf(el.dataset.id);
        const j = i + Number(el.dataset.dir || 0);
        if (i < 0 || j < 0 || j >= pages.length) return;
        [pages[i], pages[j]] = [pages[j], pages[i]];
        await api("/api/pages/reorder", { method: "POST", json: { ids: pages } });
        await loadState();
        renderPages();
        break;
      }
      case "page-del": {
        const ok = await modalConfirm("删除页面", "确定删除这个页面吗？（不会删除布局）", "删除", true);
        if (!ok) return;
        try {
          await api(`/api/pages/${encodeURIComponent(el.dataset.id)}`, { method: "DELETE" });
          toast("页面已删除");
          await loadState();
          renderPages();
        } catch (e) { toast(e.message, true); }
        break;
      }
      case "save-rotation": {
        const body = {
          rotation_enabled: $("#pgRotEnable").checked,
          rotation_interval: Number($("#pgRotInterval").value),
          refresh_interval: Number($("#pgRefresh").value),
        };
        await api("/api/settings", { method: "POST", json: body });
        toast("轮播设置已保存");
        await loadState();
        if (S.view === "pages") renderPages();
        break;
      }
      case "dev-refresh":
        S.sfr = null; S.flash = null;
        renderDevice();
        toast("已刷新");
        break;
      case "load-sfr": {
        if (!dev) return;
        const d = await api(`/api/devices/${encodeURIComponent(dev.id)}`);
        S.sfr = d.device.sfr || [];
        renderSfrBox();
        toast(`读到 ${S.sfr.length} 个 SFR 变量`);
        break;
      }
      case "load-flash": {
        if (!dev) return;
        const r = await api(`/api/devices/${encodeURIComponent(dev.id)}/flash`);
        S.flash = r.flash;
        renderFlashBox();
        toast("Flash 信息已读取");
        break;
      }
      case "load-logs": {
        const r = await api("/api/logs?lines=200");
        S.logs = r.lines;
        renderLogsBox();
        break;
      }
      case "touch-save": {
        if (!dev) return;
        const touch = {};
        $$("[data-touch-gesture]").forEach((s) => { touch[s.dataset.touchGesture] = s.value; });
        await api(`/api/devices/${encodeURIComponent(dev.id)}/settings`, { method: "POST", json: { touch } });
        toast("触摸动作已保存");
        await loadState();
        break;
      }
      case "sim-touch":
        await api("/api/sim/touch", { method: "POST", json: { gesture: el.dataset.gesture || "click" } });
        toast("已模拟触摸：" + (el.dataset.gesture || "click"));
        break;
      case "flash-burn": {
        if (!dev) return;
        const mediaId = $("#burnMedia") && $("#burnMedia").value;
        const slot = $("#burnSlot") && $("#burnSlot").value;
        if (!mediaId) { toast("请先上传并选择媒体", true); return; }
        const slotName = slot === "anim" ? "36 帧离线圈动图（页 0–3599）" : "离线静态图（页 3826–3925）";
        const ok = await modalConfirm("烧录到 Flash", `将擦写设备 Flash 的「${slotName}」分区，写入所选媒体。耗时可能较长，期间请勿拔线。确认继续？`, "开始烧录", true);
        if (!ok) return;
        try {
          await api(`/api/devices/${encodeURIComponent(dev.id)}/flash/slot`, { method: "POST", json: { slot, media_id: mediaId } });
          toast("烧录任务已开始");
          await loadState();
        } catch (e) { toast(e.message, true); }
        break;
      }
      case "save-settings": {
        const body = {
          refresh_interval: Number($("#setRefresh").value),
          rotation_interval: Number($("#setRotInterval").value),
          brightness: Number($("#setBright").value),
          rotation_enabled: $("#setRotEnable").checked,
          anti_burn: $("#setAntiBurn").checked,
          ping_host: $("#setPing").value.trim(),
          weather_city: $("#setWeather").value.trim(),
          portrait_rotate: $("#setPortraitRot").value,
          web_token: $("#setToken").value.trim(),
        };
        const prevWeather = ((S.state && S.state.settings) || {}).weather_city || "";
        await api("/api/settings", { method: "POST", json: body });
        if (body.web_token) localStorage.setItem("msu2_token", body.web_token); else localStorage.removeItem("msu2_token");
        if (body.weather_city && body.weather_city !== prevWeather) {
          try {
            const r = await performWeatherRefresh(body.weather_city);
            toast(r.weather ? `设置已保存，天气：${r.weather.city || body.weather_city} ${r.weather.desc || ""}`.trim()
              : `设置已保存，但天气获取失败：${r.error || "请检查城市名或网络"}`, !r.weather);
          } catch (e) { toast("全局设置已保存（天气暂未刷新）"); }
        } else {
          toast("全局设置已保存");
        }
        await loadState();
        break;
      }
      case "save-device-settings": {
        if (!dev) return;
        const ov = settingsOverridesFromForm();
        await api(`/api/devices/${encodeURIComponent(dev.id)}/settings`, { method: "POST", json: ov });
        toast("设备设置已保存");
        await loadState();
        break;
      }
      case "dock-toggle":
        if (S.dockSuppressClick) break;
        S.dockCollapsed = !S.dockCollapsed;
        localStorage.setItem("msu2_dock_collapsed", S.dockCollapsed ? "1" : "0");
        refreshDock();
        break;
      default:
        break;
    }
  } catch (e) {
    toast(e.message || String(e), true);
  }
}

function bindGlobalEvents() {
  $("#nav").addEventListener("click", (e) => {
    const b = e.target.closest(".nav-item");
    if (b) switchView(b.dataset.nav);
  });
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-action]");
    if (b && !b.dataset.actHandled) {
      const act = b.dataset.action;
      if (["theme-toggle", "select-device", "rescan", "reconnect", "flip", "clear", "page-prev", "page-next", "set-page",
        "pb-toggle", "pb-stop", "pb-prev", "pb-next", "toggle-rotation",
        "playlist-new", "playlist-edit", "playlist-del", "playlist-play", "media-save-playlist",
        "media-batch-to-playlist", "media-batch-del", "open-content-config", "page-config",
        "media-play", "media-slideshow", "media-del", "page-add", "page-apply",
        "page-pin", "page-unpin", "rotation-off", "rotation-on",
        "page-move", "page-del", "save-rotation", "dev-refresh", "load-sfr", "load-flash", "load-logs",
        "touch-save", "sim-touch", "flash-burn", "save-settings", "save-device-settings", "dock-toggle"].includes(act)) {
        globalAction(act, b);
      }
    }
  });
  document.addEventListener("keydown", (e) => {
    if (S.view !== "editor" || !S.layout) return;
    const modalOpen = !$("#modal").classList.contains("hidden") || !$("#bigModal").classList.contains("hidden");
    if (modalOpen) return;
    const k = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && k === "s") { e.preventDefault(); saveLayout(); return; }
    const tag = (e.target.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select" || e.target.isContentEditable) return;
    if ((e.ctrlKey || e.metaKey) && k === "z") { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return; }
    if ((e.ctrlKey || e.metaKey) && k === "y") { e.preventDefault(); redo(); return; }
    if ((e.ctrlKey || e.metaKey) && k === "d") { e.preventDefault(); if (selectedWidget()) widgetAction("dup"); return; }
    if (e.key === "Escape") { selectWid(null); return; }
    const w = selectedWidget();
    if (!w) return;
    const step = e.shiftKey ? 5 : 1;
    const moves = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (moves[e.key]) {
      e.preventDefault();
      pushHistory();
      w.x = clamp(w.x + moves[e.key][0], 0, S.layout.width - w.w);
      w.y = clamp(w.y + moves[e.key][1], 0, S.layout.height - w.h);
      S.layoutDirty = true;
      renderWidgetBoxes(); renderProps(); renderEditorChrome(); renderEditorSide(); schedulePreview(80);
    } else if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      widgetAction("del");
    }
  });
  window.addEventListener("resize", () => {
    if (S.view !== "editor" && S.dockPos) applyDockPos();
    if (S.view !== "editor" || !S.layout) return;
    if (S.zoomMode === "fit") {
      updateCanvasSize(); renderWidgetBoxes(); refreshEditorPreview();
    }
  });
  window.addEventListener("beforeunload", (e) => {
    if (S.view === "editor" && S.layoutDirty) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
}

async function init() {
  initTheme();
  ensureDock();
  bindGlobalEvents();
  const savedView = localStorage.getItem("msu2_view") || "dashboard";
  S.view = VIEW_META[savedView] ? savedView : "dashboard";
  $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.nav === S.view));
  await loadState();
  await loadMetrics();
  switchView(S.view);
  setInterval(loadState, 1500);
  setInterval(loadMetrics, 1000);
  setInterval(() => {
    if (S.view === "editor" && S.layout) refreshEditorPreview();
  }, 1500);
}

document.addEventListener("DOMContentLoaded", init);
