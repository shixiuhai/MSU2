/* MSU2 Web Console — vanilla JS SPA (no build step, no external CDN).
 *
 * Sections:
 *   1. helpers / API / toast / modal
 *   2. global state & polling
 *   3. header, navigation, persistent virtual-screen dock
 *   4. dashboard view
 *   5. layout editor view (drag & resize, properties, live preview, undo/redo)
 *   6. media library view
 *   7. pages & rotation view
 *   8. device info view (SFR / flash / logs / offline slots)
 *   9. settings view
 *  10. API reference view
 *  11. bootstrap & global event delegation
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

let toastTimer = null;
function toast(msg, isErr = false) {
  const t = $("#toast");
  if (!t) return;
  t.textContent = msg;
  t.className = "toast show" + (isErr ? " err" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.className = "toast"; }, 2800);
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
 * 2. global state & polling
 * ==================================================================== */
const S = {
  state: null,
  metrics: null,
  templates: null,
  deviceId: localStorage.getItem("msu2_device") || null,
  view: "dashboard",
  // editor
  layout: null,
  layoutDirty: false,
  selectedWid: null,
  zoom: 4,
  snap: 1,
  history: [],
  future: [],
  editorPreviewUrl: null,
  previewTimer: null,
  editSnap: null,
  editorLiveTimer: null,
  // media / device / settings
  mediaSel: new Set(),
  sfr: null,
  flash: null,
  logs: null,
  dockObjUrl: null,
  dockCollapsed: false,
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
    refreshDock();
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
 * 3. header / navigation / persistent virtual-screen dock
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
}

function ensureDock() {
  if ($("#screenDock")) return;
  const el = document.createElement("div");
  el.id = "screenDock";
  el.className = "screen-dock hidden";
  el.innerHTML = `<div class="dock-head" data-action="dock-toggle"><span class="dock-title">虚拟屏幕</span>`
    + `<span class="badge" id="dockBadge"></span></div>`
    + `<div class="dock-body"><div class="dock-screen"><img id="dockImg" alt="虚拟屏幕"></div>`
    + `<div class="dock-foot" id="dockFoot"></div></div>`;
  document.body.appendChild(el);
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
  if (S.view === "dashboard" || !dev) { dock.classList.add("hidden"); return; }
  dock.classList.remove("hidden");
  dock.classList.toggle("collapsed", S.dockCollapsed);
  const badge = $("#dockBadge");
  const ds = dev.settings || {};
  const tags = [];
  if (ds.flip) tags.push("180° 翻转");
  tags.push(ds.orientation === "portrait" ? "竖屏" : "横屏");
  if (ds.mirror_h || ds.mirror_v) tags.push("镜像");
  badge.textContent = tags.join(" · ");
  const page = currentPageOf(dev);
  $("#dockFoot").textContent = `${dev.name} · ${page ? page.name : "无页面"}`;
  if (S.view === "editor") { refreshDockFromLayout(); return; }
  const img = $("#dockImg");
  if (img) img.src = simulatedUrl(overrides) || "";
}

/** Editor dock: simulate the draft layout as the real device would show it. */
async function refreshDockFromLayout() {
  if (S.view !== "editor" || !S.layout) return;
  const dev = currentDevice();
  const body = { layout: S.layout, device_id: dev ? dev.id : "" };
  try {
    const r = await fetch("/api/simulated?scale=2", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (!r.ok) return;
    const blob = await r.blob();
    const url = URL.createObjectURL(blob);
    const img = $("#dockImg");
    if (img) {
      img.src = url;
      if (S.dockObjUrl) URL.revokeObjectURL(S.dockObjUrl);
      S.dockObjUrl = url;
    }
  } catch (e) { /* ignore */ }
}

function switchView(name) {
  if (!VIEW_META[name]) return;
  S.view = name;
  localStorage.setItem("msu2_view", name);
  $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.nav === name));
  renderHeader();
  const root = $("#viewRoot");
  root.scrollTop = 0;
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
 * 4. dashboard view
 * ==================================================================== */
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
    if (pb && pb.active) {
      let pct = 0;
      if (pb.duration && pb.position != null) pct = clamp(pb.position / pb.duration * 100, 0, 100);
      pbar.innerHTML = `<div class="playback-bar"><span class="pb-title">正在播放：${esc(pb.title || "")}</span>`
        + `<span class="badge">${esc(pb.kind)}${pb.paused ? " · 暂停" : ""}</span>`
        + (pb.kind === "video" ? `<div class="progress"><i style="width:${pct}%"></i></div>` : "")
        + `<button class="btn sm" data-action="pb-toggle">${pb.paused ? "继续" : "暂停"}</button>`
        + `<button class="btn sm" data-action="pb-stop">停止</button></div>`;
    } else { pbar.innerHTML = ""; }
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
 * 5. layout editor view
 * ==================================================================== */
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

function widgetTag(w) {
  const name = WIDGET_NAMES[w.type] || w.type;
  if (["metric", "bar", "gauge", "sparkline"].includes(w.type)) return name + " · " + (w.metric || "");
  if (w.type === "text") return name + " · " + String(w.text || "").slice(0, 14);
  if (w.type === "process") return name + " · " + (w.sort || "cpu");
  return name;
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
    localStorage.setItem("msu2_editor_layout", S.layout.id);
  }
  if (!S.templates) {
    try { S.templates = (await api("/api/templates")).templates; } catch (e) { S.templates = []; }
  }
  renderEditor();
  refreshEditorPreview();
}

function renderEditor() {
  const root = $("#viewRoot");
  const lay = S.layout;
  if (!lay) return;
  const layouts = (S.state && S.state.layouts) || [];
  const isPortrait = lay.width === 80 && lay.height === 160;
  const selOptions = layouts.some((l) => l.id === lay.id)
    ? layouts.map((l) => `<option value="${esc(l.id)}" ${l.id === lay.id ? "selected" : ""}>${esc(l.name)} (${l.width}×${l.height})</option>`).join("")
    : `<option value="${esc(lay.id)}" selected>${esc(lay.name)} (${lay.width}×${lay.height})</option>`;
  root.innerHTML = `
  <div class="card editor-top">
    <select id="edLayoutSel" title="切换布局">${selOptions}</select>
    <input type="text" id="edName" class="layout-name" value="${esc(lay.name || "")}" placeholder="布局名称">
    <button class="btn sm" data-ed="new">新建</button>
    <button class="btn sm" data-ed="dup">复制</button>
    <button class="btn sm danger" data-ed="del">删除</button>
    <span class="seg" id="edOrient">
      <button data-orient="160x80" class="${!isPortrait ? "active" : ""}">横屏 160×80</button>
      <button data-orient="80x160" class="${isPortrait ? "active" : ""}">竖屏 80×160</button>
    </span>
    <span class="seg" id="edZoom">${[4, 5, 6].map((z) => `<button data-zoom="${z}" class="${S.zoom === z ? "active" : ""}">${z}×</button>`).join("")}</span>
    <span class="seg" id="edSnap">${[1, 2, 4].map((n) => `<button data-snap="${n}" class="${S.snap === n ? "active" : ""}">吸附${n}</button>`).join("")}</span>
    <button class="btn sm" data-ed="undo" id="edUndo" title="撤销 (Ctrl+Z)">↶</button>
    <button class="btn sm" data-ed="redo" id="edRedo" title="重做 (Ctrl+Y)">↷</button>
    <span class="spacer"></span>
    <span class="badge warn hidden" id="edDirty">未保存</span>
    <button class="btn" data-ed="save">保存</button>
    <button class="btn primary" data-ed="apply">保存并应用</button>
  </div>
  <div class="editor-grid">
    <aside class="card palette">
      <h3>组件库</h3>
      <div class="palette-grid">${PALETTE.map(([t, label]) => `<button class="palette-add" data-add="${t}">${esc(label)}</button>`).join("")}</div>
      <h3>模板</h3>
      <div class="tpl-list" id="tplList">${(S.templates || []).map((t, i) => `<button class="tpl-item" data-tpl="${i}">${esc(t.name)}</button>`).join("")}</div>
    </aside>
    <section class="card canvas-card">
      <div class="canvas-stage"><div class="canvas-wrap" id="canvasWrap">
        <img id="editorPreview" class="canvas-bg" alt="预览">
        <div id="widgetLayer"></div>
      </div></div>
      <div class="canvas-help">拖拽移动 · 右下角缩放 · 方向键微调（Shift ×5）· Delete 删除 · Ctrl+Z 撤销 · 背景是真实数据实时预览</div>
    </section>
    <aside class="card props" id="propsPanel">
      <h3>属性</h3>
      <div id="propsBody"></div>
    </aside>
  </div>`;
  bindEditorEvents();
  updateCanvasSize();
  renderEditorChrome();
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
  if (nameInp) nameInp.oninput = () => { S.layout.name = nameInp.value; markDirty(); };
  $$("[data-ed]", root).forEach((b) => { b.onclick = () => editorAction(b.dataset.ed); });
  $$("[data-orient]", root).forEach((b) => { b.onclick = () => setOrientation(b.dataset.orient); });
  $$("[data-zoom]", root).forEach((b) => {
    b.onclick = () => {
      S.zoom = Number(b.dataset.zoom);
      $$("[data-zoom]", root).forEach((x) => x.classList.toggle("active", Number(x.dataset.zoom) === S.zoom));
      updateCanvasSize(); renderWidgetBoxes(); refreshEditorPreview();
    };
  });
  $$("[data-snap]", root).forEach((b) => {
    b.onclick = () => {
      S.snap = Number(b.dataset.snap);
      $$("[data-snap]", root).forEach((x) => x.classList.toggle("active", Number(x.dataset.snap) === S.snap));
    };
  });
  $$("[data-add]", root).forEach((b) => { b.onclick = () => addWidget(b.dataset.add); });
  $$("[data-tpl]", root).forEach((b) => { b.onclick = () => applyTemplate(Number(b.dataset.tpl)); });
  const layer = $("#widgetLayer");
  if (layer) layer.addEventListener("pointerdown", onWidgetPointerDown);
}

function updateCanvasSize() {
  const wrap = $("#canvasWrap");
  if (!wrap || !S.layout) return;
  wrap.style.width = S.layout.width * S.zoom + "px";
  wrap.style.height = S.layout.height * S.zoom + "px";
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
  }
}

function markDirty() {
  S.layoutDirty = true;
  renderEditorChrome();
  schedulePreview(140);
}

function renderWidgetBoxes() {
  const layer = $("#widgetLayer");
  if (!layer || !S.layout) return;
  const z = S.zoom;
  layer.innerHTML = (S.layout.widgets || []).map((w) => {
    const sel = w.id === S.selectedWid;
    return `<div class="wbox ${sel ? "selected" : ""}" data-id="${esc(w.id)}" `
      + `style="left:${w.x * z}px;top:${w.y * z}px;width:${w.w * z}px;height:${w.h * z}px">`
      + `<span class="wtag">${esc(widgetTag(w))}</span><span class="wresize"></span></div>`;
  }).join("");
}

function selectedWidget() {
  return S.layout ? (S.layout.widgets || []).find((w) => w.id === S.selectedWid) : null;
}

function selectWid(id) {
  S.selectedWid = id;
  $$(".wbox").forEach((b) => b.classList.toggle("selected", b.dataset.id === id));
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
  updateCanvasSize(); renderWidgetBoxes(); renderProps(); renderEditorChrome();
  schedulePreview(30);
}

function addWidget(type) {
  if (!S.layout) return;
  const w = defaultWidget(type);
  const n = S.layout.widgets.length;
  w.x = clamp(8 + (n % 5) * 7, 0, S.layout.width - w.w);
  w.y = clamp(8 + (n % 4) * 5, 0, S.layout.height - w.h);
  pushHistory();
  S.layout.widgets.push(w);
  S.selectedWid = w.id;
  S.layoutDirty = true;
  renderWidgetBoxes(); renderProps(); renderEditorChrome();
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
  } else if (act === "back") {
    pushHistory();
    S.layout.widgets = [w].concat(list.filter((x) => x.id !== w.id));
  }
  S.layoutDirty = true;
  renderWidgetBoxes(); renderProps(); renderEditorChrome();
  schedulePreview(50);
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
    const id = newLayoutId(name);
    try {
      const r = await api("/api/layouts/" + encodeURIComponent(id), { method: "PUT", json: { id, name, width: 160, height: 80, background: "#000000", widgets: [] } });
      S.layout = r.layout; S.layoutDirty = false; S.selectedWid = null; S.history = []; S.future = [];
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
      localStorage.setItem("msu2_editor_layout", S.layout.id);
      await loadState();
      renderEditor(); schedulePreview(30);
      toast("已复制布局");
    } catch (e) { toast(e.message, true); }
  } else if (act === "del") {
    const ok = await modalConfirm("删除布局", `确定删除布局「${S.layout.name}」吗？正在被页面使用的布局不能删除。`, "删除", true);
    if (!ok) return;
    try {
      await api("/api/layouts/" + encodeURIComponent(S.layout.id), { method: "DELETE" });
      if (localStorage.getItem("msu2_editor_layout") === S.layout.id) localStorage.removeItem("msu2_editor_layout");
      S.layout = null; S.selectedWid = null;
      await loadState();
      await openEditor();
      toast("布局已删除");
    } catch (e) { toast(e.message, true); }
  }
}

async function applyTemplate(idx) {
  const tpl = (S.templates || [])[idx];
  if (!tpl) return;
  const name = await modalPrompt("从模板新建布局", "新布局名称", tpl.name.replace(/^模板 · /, "") + " 副本");
  if (!name) return;
  const id = newLayoutId(name);
  const lay = deep(tpl);
  lay.id = id; lay.name = name;
  (lay.widgets || []).forEach((w) => { w.id = "w" + Math.random().toString(36).slice(2, 7); });
  try {
    const r = await api("/api/layouts/" + encodeURIComponent(id), { method: "PUT", json: lay });
    S.layout = r.layout; S.layoutDirty = false; S.selectedWid = null; S.history = []; S.future = [];
    localStorage.setItem("msu2_editor_layout", S.layout.id);
    await loadState();
    renderEditor(); schedulePreview(30);
    toast("已从模板创建：" + name);
  } catch (e) { toast(e.message, true); }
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
    if (S.view === "editor") { renderWidgetBoxes(); }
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
    const r = await fetch(`/api/preview?scale=${S.zoom}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ layout: S.layout }),
    });
    if (!r.ok) return;
    const blob = await r.blob();
    const url = URL.createObjectURL(blob);
    const img = $("#editorPreview");
    if (img) {
      if (img.dataset.loaded !== "1") { img.dataset.loaded = "1"; img.style.opacity = "1"; }
      img.src = url;
      if (S.editorPreviewUrl) URL.revokeObjectURL(S.editorPreviewUrl);
      S.editorPreviewUrl = url;
    }
  } catch (e) { /* ignore */ }
}

/* ---- property panel ---- */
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
      { key: "family", label: "字体", kind: "select", options: [["sans", "无衬线 (CJK)"], ["mono", "等宽"]] },
      { key: "bold", label: "粗体", kind: "bool" },
    ]; break;
    case "clock": rest = [
      { key: "format", label: "格式 (strftime)", kind: "text" },
      { key: "font_size", label: "字号", kind: "number", min: 8, max: 80 },
      color("color", "颜色"),
      { key: "align", label: "对齐", kind: "select", options: [["left", "左"], ["center", "中"], ["right", "右"]] },
    ]; break;
    case "process": rest = [
      { key: "sort", label: "排序", kind: "select", options: [["cpu", "按 CPU"], ["mem", "按内存"]] },
      { key: "top_n", label: "条数", kind: "number", min: 1, max: 8 },
      { key: "font_size", label: "字号", kind: "number", min: 6, max: 24 },
      { key: "header", label: "显示标题", kind: "bool" },
      { key: "header_text", label: "标题文字", kind: "text" },
      color("accent_color", "高亮颜色"),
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
      { key: "text", label: "内容模板", kind: "text" }, color("color", "前景色"),
    ]; break;
    case "image": rest = [
      { key: "media_id", label: "媒体", kind: "select",
        options: [["", "（无）"]].concat(((S.state && S.state.media) || []).map((m) => [m.id, m.name])) },
      { key: "fit", label: "适配", kind: "select", options: [["cover", "裁剪铺满"], ["contain", "完整留边"], ["stretch", "拉伸"]] },
    ]; break;
    case "rect": rest = [color("color", "颜色"), { key: "radius", label: "圆角", kind: "number", min: 0, max: 30 }]; break;
    default: rest = [];
  }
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
    return `<div class="field"><span>${esc(f.label)}</span><div class="color-field"><input type="color" data-color="${f.key}" value="${c}"><input type="text" data-prop="${f.key}" value="${esc(val || c)}"></div></div>`;
  }
  if (f.kind === "bool") {
    return `<label class="toggle-row"><span>${esc(f.label)}</span><input type="checkbox" data-prop="${f.key}" ${val ? "checked" : ""}></label>`;
  }
  return `<div class="field"><span>${esc(f.label)}</span><input type="text" data-prop="${f.key}" value="${esc(val ?? "")}"></div>`;
}

function renderProps() {
  const el = $("#propsBody");
  if (!el) return;
  const w = selectedWidget();
  if (!w) {
    el.innerHTML = '<div class="empty">在画布上选择一个组件，或从左侧组件库添加。<br><br>提示：拖拽移动，右下角小方块缩放；方向键微调；Delete 删除。</div>';
    return;
  }
  const defs = fieldDefs(w);
  el.innerHTML = `<div class="p-type"><strong>${esc(WIDGET_NAMES[w.type] || w.type)}</strong><span class="badge">${esc(w.id)}</span></div>`
    + `<div class="field-grid">${defs.pos.map((f) => fieldHtml(w, f)).join("")}</div>`
    + `<div class="prop-sec">${defs.rest.map((f) => fieldHtml(w, f)).join("")}</div>`
    + `<div class="prop-sec"><div class="btn-row">`
    + `<button class="btn sm" data-wact="dup">复制</button><button class="btn sm" data-wact="front">置顶</button>`
    + `<button class="btn sm" data-wact="back">置底</button><button class="btn sm danger" data-wact="del">删除</button></div></div>`;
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
      applyWidgetProp(w, key, v, inp);
    });
  });
  el.querySelectorAll("[data-color]").forEach((inp) => {
    const key = inp.dataset.color;
    inp.addEventListener("focusin", () => { S.editSnap = JSON.stringify(S.layout); });
    inp.addEventListener("input", () => {
      const txt = el.querySelector(`[data-prop="${key}"]`);
      if (txt) txt.value = inp.value;
      applyWidgetProp(w, key, inp.value, inp);
    });
  });
  el.querySelectorAll("[data-wact]").forEach((b) => { b.onclick = () => widgetAction(b.dataset.wact); });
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
    if (tag) tag.textContent = widgetTag(w);
  }
  renderEditorChrome();
  schedulePreview(110);
}

function onWidgetPointerDown(e) {
  const box = e.target.closest(".wbox");
  if (!box) { selectWid(null); return; }
  if (e.button !== undefined && e.button !== 0) return;
  const id = box.dataset.id;
  const w = S.layout.widgets.find((x) => x.id === id);
  if (!w) return;
  if (S.selectedWid !== id) selectWid(id);
  const resize = !!e.target.closest(".wresize");
  const startX = e.clientX, startY = e.clientY;
  const o = { x: w.x, y: w.y, w: w.w, h: w.h };
  S.history.push(JSON.stringify(S.layout));
  if (S.history.length > 80) S.history.shift();
  S.future = [];
  S.editSnap = null;
  let moved = false;
  const fit = () => {
    w.x = clamp(w.x, 0, S.layout.width - w.w);
    w.y = clamp(w.y, 0, S.layout.height - w.h);
    w.w = clamp(w.w, 4, S.layout.width - w.x);
    w.h = clamp(w.h, 4, S.layout.height - w.y);
  };
  const move = (ev) => {
    const dx = Math.round((ev.clientX - startX) / S.zoom);
    const dy = Math.round((ev.clientY - startY) / S.zoom);
    if (!dx && !dy && !moved) return;
    moved = true;
    if (resize) { w.w = o.w + dx; w.h = o.h + dy; }
    else { w.x = o.x + dx; w.y = o.y + dy; }
    if (S.snap > 1) {
      if (resize) { w.w = Math.round(w.w / S.snap) * S.snap; w.h = Math.round(w.h / S.snap) * S.snap; }
      else { w.x = Math.round(w.x / S.snap) * S.snap; w.y = Math.round(w.y / S.snap) * S.snap; }
    }
    fit();
    box.style.left = w.x * S.zoom + "px"; box.style.top = w.y * S.zoom + "px";
    box.style.width = w.w * S.zoom + "px"; box.style.height = w.h * S.zoom + "px";
    S.layoutDirty = true;
    renderEditorChrome();
    schedulePreview(80);
  };
  const up = () => {
    try { box.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    box.removeEventListener("pointermove", move);
    box.removeEventListener("pointerup", up);
    box.removeEventListener("pointercancel", up);
    if (moved) { renderProps(); schedulePreview(10); }
    else S.history.pop();
    renderEditorChrome();
  };
  try { box.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
  box.addEventListener("pointermove", move);
  box.addEventListener("pointerup", up);
  box.addEventListener("pointercancel", up);
  e.preventDefault();
}

/* ======================================================================
 * 6. media library view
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
  const media = (S.state && S.state.media) || [];
  root.innerHTML = `
  <div class="card">
    <div class="card-head"><h2>上传媒体</h2><span class="badge">PNG / JPG / GIF / MP4 / WebM</span></div>
    <div class="dropzone" id="dropzone">点击或拖拽文件到这里上传
      <input type="file" id="fileInput" multiple hidden accept="image/*,video/*,.gif,.mp4,.webm,.mkv,.mov,.avi">
    </div>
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
  </div>
  <div class="card" style="margin-top:14px">
    <div class="card-head"><h2>媒体库</h2><span class="badge" id="mediaCount">${media.length} 项</span></div>
    <div class="media-grid" id="mediaGrid"></div>
  </div>`;
  const dz = $("#dropzone"), fi = $("#fileInput");
  dz.onclick = () => fi.click();
  fi.onchange = () => { uploadFiles(fi.files); fi.value = ""; };
  dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("drag"); };
  dz.ondragleave = () => dz.classList.remove("drag");
  dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("drag"); uploadFiles(e.dataTransfer.files); };
  renderMediaGrid();
  tickMedia();
}

async function uploadFiles(files) {
  const list = Array.from(files || []);
  if (!list.length) return;
  let ok = 0;
  for (const f of list) {
    try {
      const fd = new FormData();
      fd.append("file", f, f.name);
      await api("/api/media", { method: "POST", body: fd });
      ok++;
    } catch (e) { toast(`${f.name}: ${e.message}`, true); }
  }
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
  const el = $("#selCount");
  if (el) el.textContent = String(S.mediaSel.size);
  const btn = $("#playSlideshow");
  if (btn) btn.disabled = S.mediaSel.size === 0 || !currentDevice();
}

function tickMedia() {
  if (S.view !== "media") return;
  const dev = currentDevice();
  const stateEl = $("#mediaPbState");
  const ctl = $("#playbackControl");
  if (!stateEl || !ctl) return;
  const pb = dev && dev.playback;
  if (pb && pb.active) {
    let pct = 0;
    if (pb.duration && pb.position != null) pct = clamp(pb.position / pb.duration * 100, 0, 100);
    stateEl.innerHTML = `<span class="badge accent">${esc(dev.name)}</span>`;
    ctl.innerHTML = `<div class="playback-bar"><span class="pb-title">正在播放：${esc(pb.title || "")}</span>`
      + `<span class="badge">${esc(pb.kind)}${pb.paused ? " · 已暂停" : ""}</span>`
      + (pb.kind === "video" && pb.duration ? `<span class="mono small">${Number(pb.position || 0).toFixed(1)} / ${Number(pb.duration).toFixed(1)}s</span><div class="progress"><i style="width:${pct}%"></i></div>` : "")
      + `<button class="btn sm" data-action="pb-toggle">${pb.paused ? "继续" : "暂停"}</button>`
      + `<button class="btn sm" data-action="pb-stop">停止</button>`
      + (pb.error ? `<span class="badge danger">${esc(pb.error)}</span>` : "") + `</div>`;
  } else {
    stateEl.innerHTML = "";
    ctl.innerHTML = dev
      ? `<div class="muted small">当前没有正在播放的内容。点击媒体卡片上的「播放」，或勾选多个后播放幻灯片。${pb && pb.error ? " 上次错误：" + esc(pb.error) : ""}</div>`
      : `<div class="muted small">未检测到设备，插入屏幕后即可投放媒体。</div>`;
  }
  updateMediaSelCount();
}

/* ======================================================================
 * 7. pages & rotation view
 * ==================================================================== */
function pageName(id) {
  const p = ((S.state && S.state.pages) || []).find((x) => x.id === id);
  return p ? p.name : "—";
}

function renderPages() {
  const root = $("#viewRoot");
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
    <div class="card-head"><h2>页面列表</h2><span class="sub">顺序即轮播顺序；每台设备独立记住当前页</span></div>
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
  if (!pages.length) { box.innerHTML = '<div class="muted small">还没有页面。</div>'; return; }
  box.innerHTML = pages.map((p, i) => `
    <div class="page-row ${p.id === activeId ? "active-page" : ""}" data-pid="${esc(p.id)}">
      <span class="pg-idx">${i + 1}</span>
      <input type="text" class="pg-name" data-pg="name" value="${esc(p.name)}">
      <select class="pg-layout" data-pg="layout">${layouts.map((l) => `<option value="${esc(l.id)}" ${l.id === p.layout ? "selected" : ""}>${esc(l.name)} (${l.width}×${l.height})</option>`).join("")}</select>
      <input type="number" class="pg-dur" data-pg="duration" min="0.5" step="0.5" value="${p.duration ?? 5}" title="时长(秒)">
      <label class="check-wrap"><input type="checkbox" data-pg="enabled" ${p.enabled ? "checked" : ""}> 启用</label>
      <span class="spacer"></span>
      ${p.id === activeId ? '<span class="badge accent">当前页</span>' : ""}
      <button class="btn sm" data-action="page-apply" data-id="${esc(p.id)}">显示</button>
      <button class="btn sm" data-action="page-move" data-id="${esc(p.id)}" data-dir="-1" ${i === 0 ? "disabled" : ""}>↑</button>
      <button class="btn sm" data-action="page-move" data-id="${esc(p.id)}" data-dir="1" ${i === pages.length - 1 ? "disabled" : ""}>↓</button>
      <button class="btn sm danger" data-action="page-del" data-id="${esc(p.id)}">删除</button>
    </div>`).join("");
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
 * 8. device info view (SFR / flash / logs / touch / offline slots)
 * ==================================================================== */
function renderDevice() {
  const root = $("#viewRoot");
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
  const labels = { next_page: "下一页", prev_page: "上一页", flip: "翻转 180°", toggle_play: "暂停/继续播放", stop_playback: "停止播放", clear: "清屏", none: "无操作" };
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
 * 9. settings view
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
  <div class="muted small" style="margin-top:8px">修改选项时右侧「虚拟屏幕」立即按新配置模拟真实屏幕的最终显示效果（未保存也可预览）。</div>`;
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
  const settings = (S.state && S.state.settings) || {};
  const dev = currentDevice();
  const app = (S.state && S.state.app) || {};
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
      <label class="toggle-row"><span>自动轮播</span><input type="checkbox" id="setRotEnable" ${settings.rotation_enabled ? "checked" : ""}></label>
      <label class="toggle-row"><span>防烧屏（每帧随机偏移 1–2 px）</span><input type="checkbox" id="setAntiBurn" ${settings.anti_burn ? "checked" : ""}></label>
      <div class="field-grid" style="margin-top:8px">
        <div class="field"><span>Ping 目标主机（可选）</span><input type="text" id="setPing" value="${esc(settings.ping_host || "")}" placeholder="如 223.5.5.5"></div>
        <div class="field"><span>天气城市（可选）</span><input type="text" id="setWeather" value="${esc(settings.weather_city || "")}" placeholder="如 上海"></div>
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
    <p class="muted small" style="margin:10px 0 0">修改选项时，右下角「虚拟屏幕」实时模拟真实屏幕的最终显示效果（180° 翻转、横竖屏、镜像、亮度），无需保存即可预览。</p>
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
 * 10. API reference view
 * ==================================================================== */
const API_DOCS = [
  ["GET", "/api/health", "健康检查"],
  ["GET", "/api/state", "完整状态：设备、页面、布局、设置、媒体"],
  ["GET", "/api/metrics", "主机指标快照（含历史序列）"],
  ["GET", "/api/devices", "设备列表"],
  ["POST", "/api/devices/scan", "立即重新扫描串口"],
  ["GET", "/api/devices/<id>", "设备详情（含 SFR 变量表）"],
  ["POST", "/api/devices/<id>/reconnect", "重连设备"],
  ["POST", "/api/devices/<id>/settings", "更新设备设置（flip / orientation / mirror / brightness / touch）"],
  ["POST", "/api/devices/<id>/page", "切页：{page_id} 或 {step: 1|-1}"],
  ["POST", "/api/devices/<id>/clear", "清屏"],
  ["POST", "/api/devices/<id>/play", "播放媒体：{media_id | kind:'slideshow', media_ids, fit, loop, fps, interval}"],
  ["POST", "/api/devices/<id>/playback", "播放控制：{action:'pause'|'resume'|'stop'|'toggle'}"],
  ["GET", "/api/devices/<id>/preview.png?scale=4", "设备当前实际画面（含翻转、亮度）"],
  ["GET", "/api/devices/<id>/simulated.png?scale=3&flip=0&orientation=landscape", "模拟面板显示（可覆盖设置即时预览）"],
  ["GET", "/api/devices/<id>/sfr", "SFR 寄存器描述与当前值"],
  ["GET", "/api/devices/<id>/flash", "Flash 分区与离线目录"],
  ["POST", "/api/devices/<id>/flash/slot", "烧录离线槽位：{slot:'offline_still'|'anim', media_id}"],
  ["GET", "/api/layouts", "布局列表"],
  ["GET", "/api/layouts/<id>", "读取布局"],
  ["PUT", "/api/layouts/<id>", "保存布局（JSON）"],
  ["POST", "/api/layouts/<id>/duplicate", "复制布局：{name}"],
  ["DELETE", "/api/layouts/<id>", "删除布局"],
  ["POST", "/api/preview?scale=4", "用给定布局 + 实时数据渲染预览 PNG"],
  ["POST", "/api/simulated?scale=3", "用给定布局模拟设备最终显示 PNG"],
  ["GET", "/api/templates", "内置布局模板"],
  ["GET", "/api/pages", "页面列表"],
  ["POST", "/api/pages", "新增页面：{name, layout, duration, enabled}"],
  ["PUT", "/api/pages/<id>", "更新页面"],
  ["DELETE", "/api/pages/<id>", "删除页面"],
  ["POST", "/api/pages/reorder", "页面排序：{ids:[...]}"],
  ["GET", "/api/settings", "全局设置"],
  ["POST", "/api/settings", "更新全局设置"],
  ["GET", "/api/media", "媒体列表"],
  ["POST", "/api/media", "上传媒体（multipart file 字段或原始字节）"],
  ["DELETE", "/api/media/<id>", "删除媒体"],
  ["GET", "/api/media/<id>/thumb", "缩略图 PNG"],
  ["GET", "/api/logs?lines=200", "服务日志"],
  ["GET", "/api/events", "SSE 实时状态流"],
];

function renderApi() {
  const root = $("#viewRoot");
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
 * 11. bootstrap, global actions & keyboard
 * ==================================================================== */
async function globalAction(act, el) {
  const dev = currentDevice();
  const did = el.dataset.id || (dev && dev.id);
  try {
    switch (act) {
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
        // read the freshest flip state so rapid double clicks toggle correctly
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
      case "pb-toggle":
      case "pb-stop": {
        if (!dev) return;
        let action = "stop";
        if (act === "pb-toggle") {
          const detail = await api(`/api/devices/${encodeURIComponent(dev.id)}`);
          const fresh = detail.device && detail.device.playback;
          action = fresh && fresh.paused ? "resume" : "pause";
        }
        await api(`/api/devices/${encodeURIComponent(dev.id)}/playback`, { method: "POST", json: { action } });
        await loadState();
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
        await api("/api/settings", { method: "POST", json: body });
        if (body.web_token) localStorage.setItem("msu2_token", body.web_token); else localStorage.removeItem("msu2_token");
        toast("全局设置已保存");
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
        S.dockCollapsed = !S.dockCollapsed;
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
      if (["select-device", "rescan", "reconnect", "flip", "clear", "page-prev", "page-next", "set-page",
        "pb-toggle", "pb-stop", "media-play", "media-slideshow", "media-del", "page-add", "page-apply",
        "page-move", "page-del", "save-rotation", "dev-refresh", "load-sfr", "load-flash", "load-logs",
        "touch-save", "sim-touch", "flash-burn", "save-settings", "save-device-settings", "dock-toggle"].includes(act)) {
        globalAction(act, b);
      }
    }
  });
  document.addEventListener("keydown", (e) => {
    if (S.view !== "editor" || !S.layout) return;
    const tag = (e.target.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select" || e.target.isContentEditable) return;
    const k = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && k === "z") { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return; }
    if ((e.ctrlKey || e.metaKey) && k === "y") { e.preventDefault(); redo(); return; }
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
      renderWidgetBoxes(); renderProps(); renderEditorChrome(); schedulePreview(80);
    } else if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      widgetAction("del");
    }
  });
}

async function init() {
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
    if (S.view === "editor" && S.layout) {
      refreshEditorPreview();
      refreshDockFromLayout();
    }
  }, 1500);
}

document.addEventListener("DOMContentLoaded", init);
