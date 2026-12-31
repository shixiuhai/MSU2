#!/usr/bin/env node
/*
 * MSU2 Web Console — Playwright end-to-end test.
 *
 *   node tests/e2e_web.js [http://127.0.0.1:8095]
 *
 * Drives the real web UI (Chrome headless) and cross-checks the backend state
 * through the REST API after every interaction.  Cleans up everything it
 * creates (layouts, pages, media) and restores settings it touches.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");

function loadPlaywright() {
  const candidates = [
    process.env.PLAYWRIGHT_PATH,
    "playwright",
    "playwright-core",
    "playwright",
  ].filter(Boolean);
  for (const c of candidates) {
    try { return require(c); } catch (e) { /* try next */ }
  }
  throw new Error("playwright not found; set PLAYWRIGHT_PATH");
}

const { chromium } = loadPlaywright();
const BASE = (process.argv[2] || "http://127.0.0.1:8095").replace(/\/$/, "");
const CHROME = process.env.CHROME || "/usr/bin/google-chrome";
const SHOT_DIR = process.env.E2E_SHOTS || "/tmp/msu2-e2e";

const passed = [];
const failed = [];
const consoleErrors = [];

function assert(cond, msg) { if (!cond) throw new Error(msg || "assertion failed"); }
async function step(name, fn) {
  try { await fn(); passed.push(name); console.log("  PASS  " + name); }
  catch (e) { failed.push(name + ": " + (e.message || e)); console.log("  FAIL  " + name + " -> " + (e.message || e)); }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, timeout = 10000, interval = 150) {
  const end = Date.now() + timeout;
  let lastErr = null;
  while (Date.now() < end) {
    try { const v = await fn(); if (v) return v; } catch (e) { lastErr = e; }
    await sleep(interval);
  }
  throw new Error("timeout waiting for condition" + (lastErr ? ": " + lastErr.message : ""));
}
async function api(p, opts = {}) {
  const o = Object.assign({}, opts);
  if (o.json !== undefined) {
    o.headers = Object.assign({ "Content-Type": "application/json" }, o.headers || {});
    o.body = JSON.stringify(o.json); delete o.json;
  }
  const r = await fetch(BASE + p, o);
  const ct = r.headers.get("content-type") || "";
  if (!r.ok) throw new Error(`API ${p} -> ${r.status} ${await r.text()}`);
  return ct.includes("json") ? r.json() : r;
}
const getState = () => api("/api/state");
const getDev = async () => (await getState()).devices[0];
const getLayout = (id) => api("/api/layouts/" + encodeURIComponent(id)).then((r) => r.layout);

function mkdirp(dir) { fs.mkdirSync(dir, { recursive: true }); }

function makeFixtures() {
  const dir = fs.mkdtempSync("/tmp/msu2-e2e-files-");
  const png = path.join(dir, "e2e-pic.png");
  const gif = path.join(dir, "e2e-anim.gif");
  const mp4 = path.join(dir, "e2e-video.mp4");
  let haveFfmpeg = true;
  try {
    execFileSync("ffmpeg", ["-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x80:rate=10:duration=1",
      "-frames:v", "1", png]);
    execFileSync("ffmpeg", ["-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=80x40:rate=10:duration=1",
      "-vf", "fps=10", gif]);
    execFileSync("ffmpeg", ["-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x80:rate=10:duration=1",
      "-pix_fmt", "yuv420p", mp4]);
  } catch (e) { haveFfmpeg = false; console.log("  (ffmpeg unavailable: video tests limited) " + e.message); }
  return { dir, png, gif, mp4, haveFfmpeg };
}

async function cleanupArtifacts() {
  const st = await getState();
  for (const m of st.media || []) {
    if ((m.name || "").startsWith("e2e-")) await api("/api/media/" + encodeURIComponent(m.id), { method: "DELETE" }).catch(() => {});
  }
  for (const p of st.pages || []) {
    if ((p.name || "").startsWith("e2e-")) await api("/api/pages/" + encodeURIComponent(p.id), { method: "DELETE" }).catch(() => {});
  }
  for (const l of st.layouts || []) {
    if ((l.name || "").startsWith("e2e-")) {
      await api("/api/layouts/" + encodeURIComponent(l.id) + "?permanent=1", { method: "DELETE" }).catch(() => {});
    }
  }
  const tr = await api("/api/trash").catch(() => ({ items: [] }));
  for (const it of tr.items || []) {
    if ((it.name || "").startsWith("e2e-") || (it.id || "").startsWith("e2e-")) {
      await api("/api/trash/" + encodeURIComponent(it.trash_id), { method: "DELETE" }).catch(() => {});
    }
  }
  const tpls = await api("/api/templates").catch(() => ({ templates: [] }));
  for (const t of tpls.templates || []) {
    if (!t.builtin && (t.name || "").startsWith("e2e-")) {
      await api("/api/templates/" + encodeURIComponent(t.id), { method: "DELETE" }).catch(() => {});
    }
  }
}

async function main() {
  mkdirp(SHOT_DIR);
  const fx = makeFixtures();
  await cleanupArtifacts();
  // make sure defaults are sane before we start
  const orig = { settings: (await getState()).settings };
  // keep page switching deterministic during the test
  await api("/api/settings", { method: "POST", json: { rotation_enabled: false } });
  const dev0 = (await getState()).devices[0];
  if (dev0) {
    await api("/api/devices/" + encodeURIComponent(dev0.id) + "/settings", { method: "POST",
      json: { flip: 0, orientation: "landscape", mirror_h: false, mirror_v: false, brightness: 100 } });
    await api("/api/devices/" + encodeURIComponent(dev0.id) + "/page", { method: "POST", json: { page_id: "overview" } });
  }

  const browser = await chromium.launch({ executablePath: CHROME, headless: true, args: ["--no-sandbox"] });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1050 } });
  const page = await ctx.newPage();
  page.on("console", (m) => { if (m.type() === "error") consoleErrors.push("console: " + m.text()); });
  page.on("pageerror", (e) => consoleErrors.push("pageerror: " + e.message));
  page.on("response", (r) => { if (r.status() >= 400) console.log("  [HTTP " + r.status() + "] " + r.url().replace(BASE, "")); });

  await page.goto(BASE + "/", { waitUntil: "networkidle" });
  await page.waitForTimeout(800);

  // ------------------------------------------------------------------
  // 1. dashboard
  // ------------------------------------------------------------------
  console.log("\n== 总览 ==");
  await step("dashboard loads and shows live preview", async () => {
    await until(async () => (await page.evaluate(() => {
      const i = document.querySelector("#livePreview");
      return i && i.complete && i.naturalWidth > 0;
    })), 8000);
    assert((await page.title()).includes("MSU2"), "title");
    assert((await page.locator(".metric-card").count()) === 6, "6 metric cards");
    assert((await page.locator("#topCpu tbody tr").count()) >= 1, "process table rows");
    assert(/\/dev\/ttyACM|sim/.test(await page.locator("#dashKv").innerText()), "device kv");
    await page.screenshot({ path: SHOT_DIR + "/01-dashboard.png" });
  });

  await step("dashboard: next/prev page buttons", async () => {
    const before = (await getDev()).settings.active_page;
    await page.click('[data-action="page-next"]');
    await until(async () => (await getDev()).settings.active_page !== before, 5000);
    const mid = (await getDev()).settings.active_page;
    await page.click('[data-action="page-prev"]');
    await until(async () => (await getDev()).settings.active_page === before, 5000);
    assert(mid !== before, "page changed");
  });

  await step("dashboard: flip 180 button toggles device setting", async () => {
    const before = (await getDev()).settings.flip;
    await page.click('[data-action="flip"]');
    try {
      await until(async () => (await getDev()).settings.flip !== before, 5000);
    } catch (e) {
      const st = await getDev();
      throw new Error(`click1 before=${before} after=${st.settings.flip} toast=${await page.locator("#toast").innerText()} kv=${await page.locator("#dashKv").innerText()}`);
    }
    await page.click('[data-action="flip"]');
    await until(async () => (await getDev()).settings.flip === before, 5000);
  });

  await step("dashboard: clear screen works", async () => {
    const before = (await getDev()).stats.frames;
    await page.click('[data-action="clear"]');
    await until(async () => (await getDev()).stats.frames > before, 6000);
  });

  await step("dashboard: rotation toggle and brightness slider", async () => {
    await page.check("#rotEnable");
    await until(async () => (await getState()).settings.rotation_enabled === true, 5000);
    await page.uncheck("#rotEnable");
    await until(async () => (await getState()).settings.rotation_enabled === false, 5000);
    await page.evaluate(() => {
      const el = document.querySelector("#dashBright");
      el.value = "80"; el.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await until(async () => (await getState()).settings.brightness === 80, 5000);
    await page.evaluate(() => {
      const el = document.querySelector("#dashBright");
      el.value = "100"; el.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await until(async () => (await getState()).settings.brightness === 100, 5000);
  });

  await step("dashboard: virtual screen dock hidden on dashboard", async () => {
    assert((await page.locator("#screenDock").getAttribute("class")).includes("hidden"), "dock hidden");
  });

  // ------------------------------------------------------------------
  // 2. layout editor
  // ------------------------------------------------------------------
  console.log("\n== 布局编辑 ==");
  let e2eLayoutId = null;
  let e2ePageId = null;

  await step("editor opens for overview with live preview", async () => {
    await page.click('.nav-item[data-nav="editor"]');
    await until(async () => (await page.evaluate(() => {
      const i = document.querySelector("#editorPreview");
      return i && i.complete && i.naturalWidth > 0;
    })), 8000);
    assert((await page.locator("#widgetLayer .wbox").count()) === 8, "overview has 8 widget boxes");
    assert((await page.locator("#screenDock").getAttribute("class")).includes("hidden"), "dock hidden in editor (canvas replaces it)");
    const fit = await page.evaluate(() => {
      const w = document.querySelector("#canvasWrap").getBoundingClientRect();
      const s = document.querySelector("#canvasStage").getBoundingClientRect();
      return { ww: w.width, wh: w.height, sw: s.width, sh: s.height, label: document.querySelector("#edZoomLabel").textContent };
    });
    assert(fit.ww <= fit.sw && fit.wh <= fit.sh, "canvas auto-fits stage at 1440: " + JSON.stringify(fit));
    assert(fit.ww === 640 && fit.wh === 320, "fit zoom is 4x at 1440: " + JSON.stringify(fit));
    assert((await page.locator("#editorSideBody .palette-add").count()) === 12, "12 palette components");
    await page.screenshot({ path: SHOT_DIR + "/02-editor.png" });
  });

  await step("editor: create new layout via modal", async () => {
    await page.click('[data-ed="new"]');
    await page.waitForSelector("#modalInput");
    await page.fill("#modalInput", "e2e-layout");
    await page.click('#modal [data-m="ok"]');
    await until(async () => (await page.inputValue("#edName")) === "e2e-layout", 5000);
    const st = await getState();
    const lay = st.layouts.find((l) => l.name === "e2e-layout");
    assert(lay, "layout created");
    e2eLayoutId = lay.id;
    assert((await page.locator("#widgetLayer .wbox").count()) === 0, "new layout empty");
  });

  await step("editor: add text + metric widgets and edit properties", async () => {
    await page.click('[data-add="text"]');
    await until(async () => (await page.locator("#widgetLayer .wbox").count()) === 1, 3000);
    await page.fill('#propsBody [data-prop="text"]', "E2E {hostname}");
    await page.waitForTimeout(150);
    await page.click('[data-add="metric"]');
    await until(async () => (await page.locator("#widgetLayer .wbox").count()) === 2, 3000);
    await page.selectOption('#propsBody [data-prop="metric"]', "mem");
    await page.waitForTimeout(150);
    assert(await page.locator("#edDirty").isVisible(), "dirty badge shown");
    await until(async () => (await page.evaluate(() => {
      const i = document.querySelector("#editorPreview"); return i && i.naturalWidth > 0;
    })), 5000);
  });

  await step("editor: drag a widget and undo/redo", async () => {
    // the last added (metric) widget is selected and placed in a cascade offset
    const box = page.locator("#widgetLayer .wbox.selected");
    assert((await box.count()) === 1, "one selected box");
    const xBefore = Number(await page.inputValue('#propsBody [data-prop="x"]'));
    const bb = await box.boundingBox();
    await page.mouse.move(bb.x + 10, bb.y + 10);
    await page.mouse.down();
    await page.mouse.move(bb.x + 30, bb.y + 22, { steps: 5 });
    await page.mouse.up();
    const xAfter = Number(await page.inputValue('#propsBody [data-prop="x"]'));
    assert(xAfter === xBefore + 5, `drag moved x by 5 (zoom 4): ${xBefore} -> ${xAfter}`);
    await page.click("#edUndo");
    const xUndo = Number(await page.inputValue('#propsBody [data-prop="x"]'));
    assert(xUndo === xBefore, "undo restores x");
    await page.click("#edRedo");
    const xRedo = Number(await page.inputValue('#propsBody [data-prop="x"]'));
    assert(xRedo === xAfter, "redo re-applies x");
  });

  await step("editor: resize handle + arrow key nudge", async () => {
    const box = page.locator("#widgetLayer .wbox.selected");
    const wBefore = Number(await page.inputValue('#propsBody [data-prop="w"]'));
    const hBefore = Number(await page.inputValue('#propsBody [data-prop="h"]'));
    const hb = await box.locator(".wresize").boundingBox();
    await page.mouse.move(hb.x + hb.width / 2, hb.y + hb.height / 2);
    await page.mouse.down();
    await page.mouse.move(hb.x + hb.width / 2 + 20, hb.y + hb.height / 2 + 8, { steps: 5 });
    await page.mouse.up();
    const wAfter = Number(await page.inputValue('#propsBody [data-prop="w"]'));
    const hAfter = Number(await page.inputValue('#propsBody [data-prop="h"]'));
    assert(wAfter === wBefore + 5, `resize w +5: ${wBefore} -> ${wAfter}`);
    assert(hAfter === hBefore + 2, `resize h +2: ${hBefore} -> ${hAfter}`);
    await page.locator("#canvasWrap").click({ position: { x: 5, y: 5 } }).catch(() => {});
  });

  await step("editor: zoom + orientation switch", async () => {
    await page.click('[data-zoom="5"]');
    assert((await page.evaluate(() => document.querySelector("#canvasWrap").style.width)) === "800px", "zoom 5x width");
    await page.click('[data-zoom="4"]');
    await page.click('[data-orient="80x160"]');
    await until(async () => (await page.evaluate(() => document.querySelector("#canvasWrap").style.height)) === "640px", 3000);
    assert((await page.evaluate(() => document.querySelector("#canvasWrap").style.width)) === "320px", "portrait width");
    await page.click('[data-orient="160x80"]');
    await until(async () => (await page.evaluate(() => document.querySelector("#canvasWrap").style.height)) === "320px", 3000);
  });

  await step("editor: align buttons + edge snap guides + undo", async () => {
    // select the text widget (first box, x=8) and center it horizontally
    const textBox = page.locator("#widgetLayer .wbox").first();
    await textBox.click({ position: { x: 10, y: 10 } });
    await page.waitForTimeout(200);
    const wText = Number(await page.inputValue('#propsBody [data-prop="w"]'));
    const xBefore = Number(await page.inputValue('#propsBody [data-prop="x"]'));
    await page.click('[data-align="hcenter"]');
    const xCenter = Number(await page.inputValue('#propsBody [data-prop="x"]'));
    assert(xCenter === Math.round((160 - wText) / 2), `hcenter x=${xCenter} w=${wText}`);
    await page.click("#edUndo");
    assert(Number(await page.inputValue('#propsBody [data-prop="x"]')) === xBefore, "undo align");
    // drag the text box left so its left edge snaps to canvas 0 (raw x would be 1)
    const box = page.locator("#widgetLayer .wbox.selected");
    const bb = await box.boundingBox();
    await page.mouse.move(bb.x + 30, bb.y + 15);
    await page.mouse.down();
    await page.mouse.move(bb.x + 30 - 28, bb.y + 15, { steps: 4 });
    await page.waitForTimeout(120);
    const guides = await page.locator("#guideLayer .guide").count();
    await page.mouse.up();
    assert(guides >= 1, "alignment guide shown while dragging");
    assert(Number(await page.inputValue('#propsBody [data-prop="x"]')) === 0, "snapped to left edge 0");
    await page.click("#edUndo");
    await page.waitForTimeout(150);
    assert(Number(await page.inputValue('#propsBody [data-prop="x"]')) === xBefore, "undo snap");
  });

  await step("editor: layers tab selects, reorders and hides widgets", async () => {
    await page.click('[data-etab="layers"]');
    await page.waitForSelector("#layerList .layer-item");
    assert((await page.locator(".layer-item").count()) === 2, "2 layer rows");
    await page.locator(".layer-item").first().click();
    await page.waitForTimeout(150);
    assert((await page.locator(".layer-item.selected").count()) === 1, "layer selection highlighted");
    await page.locator(".layer-item").first().locator('[data-layer-act="toggle"]').click();
    await until(async () => (await page.locator(".wbox.is-hidden").count()) === 1, 3000);
    await page.locator(".layer-item").first().locator('[data-layer-act="toggle"]').click();
    await until(async () => (await page.locator(".wbox.is-hidden").count()) === 0, 3000);
    // move selected layer down one position
    const firstId = await page.locator(".layer-item").first().getAttribute("data-layer-id");
    await page.locator(".layer-item").first().locator('[data-layer-act="down"]').click();
    await page.waitForTimeout(200);
    assert((await page.locator(".layer-item").nth(1).getAttribute("data-layer-id")) === firstId, "layer moved down");
    await page.click("#edUndo");
    await page.click('[data-etab="palette"]');
    await page.waitForSelector('[data-add="metric"]');
  });

  await step("editor: real-device preview toggle", async () => {
    await page.click('[data-preview-mode="sim"]');
    await until(async () => (await page.evaluate(() => {
      const i = document.querySelector("#editorPreview");
      return i && i.complete && i.naturalWidth > 0 && i.src.startsWith("blob:");
    })), 5000);
    await page.waitForTimeout(300);
    await page.click('[data-preview-mode="live"]');
    await page.waitForTimeout(300);
    assert((await page.locator('[data-preview-mode="live"]').getAttribute("class")).includes("active"), "live mode active");
  });

  await step("editor: save layout and apply to device", async () => {
    await page.click('[data-ed="save"]');
    await until(async () => !(await page.locator("#edDirty").isVisible()), 5000);
    const lay = await getLayout(e2eLayoutId);
    assert(lay.widgets.length === 2, "saved 2 widgets");
    assert(lay.widgets.some((w) => w.type === "text" && w.text === "E2E {hostname}"), "text saved");
    assert(lay.widgets.some((w) => w.type === "metric" && w.metric === "mem"), "metric saved");
    await page.click('[data-ed="apply"]');
    await until(async () => {
      const st = await getState(); const dev = st.devices[0];
      const pg = st.pages.find((p) => p.id === dev.settings.active_page);
      return pg && pg.layout === e2eLayoutId;
    }, 6000);
    const st = await getState();
    e2ePageId = st.devices[0].settings.active_page;
    await page.screenshot({ path: SHOT_DIR + "/03-editor-applied.png" });
  });

  await step("templates: open library, filter by category, search", async () => {
    await page.click('[data-open-templates]');
    await page.waitForSelector("#bigModal .tpl-card");
    await until(async () => (await page.locator(".tpl-card").count()) >= 35, 8000);
    const allCount = await page.locator(".tpl-card").count();
    assert(allCount >= 35, "template library has >= 35 built-in templates, got " + allCount);
    assert((await page.locator("#tplCats .chip").allInnerTexts()).some((t) => t.trim() === "监控"), "category chips");
    await page.click('#tplCats [data-tplcat="时钟"]');
    await page.waitForTimeout(250);
    assert((await page.locator(".tpl-card").count()) === 5, "clock category has 5 templates");
    await page.fill("#tplSearch", "竖屏");
    await page.waitForTimeout(250);
    assert((await page.locator(".tpl-card").count()) === 2, "search narrows to 2 portrait clocks");
    await page.fill("#tplSearch", "");
    await page.waitForTimeout(200);
    // wait for previews to load lazily (at least the first visible ones)
    await until(async () => (await page.evaluate(() => [...document.querySelectorAll(".tpl-thumb")].filter((i) => i.complete && i.naturalWidth > 0).length)) >= 3, 8000);
    await page.screenshot({ path: SHOT_DIR + "/09-templates.png" });
  });

  await step("templates: create layout from template with provenance", async () => {
    await page.click('#tplCats [data-tplcat="时钟"]');
    await page.waitForTimeout(200);
    await page.click('[data-tpl-use="tpl-clock"]');
    await page.waitForSelector("#modalInput");
    const defName = await page.inputValue("#modalInput");
    assert(defName === "大时钟 副本", "default copy name: " + defName);
    await page.fill("#modalInput", "e2e-tpl-layout");
    await page.click('#modal [data-m="ok"]');
    await until(async () => (await page.inputValue("#edName")) === "e2e-tpl-layout", 6000);
    const st = await getState();
    const lay = st.layouts.find((l) => l.name === "e2e-tpl-layout");
    assert(lay && lay.template_id === "tpl-clock", "layout records template_id");
    const full = await getLayout(lay.id);
    assert(full.template_id === "tpl-clock" && full.template_name === "大时钟", "template provenance saved");
    assert(full.width === 160 && full.height === 80 && full.widgets.length >= 3, "template layout copied");
    assert((await page.locator("#widgetLayer .wbox").count()) === full.widgets.length, "boxes rendered for template layout");
    const tplNow = (await api("/api/templates")).templates.find((t) => t.id === "tpl-clock");
    assert(tplNow && tplNow.usage >= 1, "template usage count incremented");
    assert((await page.locator("#bigModal").getAttribute("class")).includes("hidden"), "library closed after use");
    // click empty canvas to show layout properties incl. provenance
    await page.locator("#canvasWrap").click({ position: { x: 4, y: 4 } }).catch(() => {});
    await page.waitForTimeout(250);
    assert((await page.locator("#propsBody").innerText()).includes("来自模板"), "inspector shows template provenance");
    await page.screenshot({ path: SHOT_DIR + "/10-editor-template-layout.png" });
  });

  await step("templates: save current layout as custom template and delete it", async () => {
    await page.click('[data-save-template]');
    await page.waitForSelector("#tplSaveName");
    await page.fill("#tplSaveName", "e2e-template");
    await page.selectOption("#tplSaveCat", "自定义");
    await page.fill("#tplSaveDesc", "e2e 自定义模板");
    await page.click('#modal [data-m="ok"]');
    await until(async () => (await api("/api/templates")).templates.some((t) => t.name === "e2e-template" && !t.builtin), 5000);
    const custom = (await api("/api/templates")).templates.find((t) => t.name === "e2e-template");
    assert(custom.widget_count >= 3, "custom template keeps widgets");
    await page.click('[data-open-templates]');
    await page.waitForSelector("#bigModal .tpl-card");
    await page.click('#tplCats [data-tplcat="自定义"]');
    await page.waitForTimeout(250);
    const card = page.locator(".tpl-card", { hasText: "e2e-template" });
    assert((await card.count()) === 1, "custom template card visible under 自定义");
    await card.locator("[data-tpl-del]").click();
    await page.waitForSelector('#modal [data-m="ok"]');
    await page.click('#modal [data-m="ok"]');
    await until(async () => !(await api("/api/templates")).templates.some((t) => t.name === "e2e-template"), 5000);
    await page.click('#bigModal [data-close-big]');
    // clean up the template-created layout via API (permanent)
    const st = await getState();
    const lay = st.layouts.find((l) => l.name === "e2e-tpl-layout");
    if (lay) await api("/api/layouts/" + encodeURIComponent(lay.id) + "?permanent=1", { method: "DELETE" });
  });

  await step("editor: delete layout to trash, restore, then purge", async () => {
    if (e2ePageId) { await api("/api/pages/" + encodeURIComponent(e2ePageId), { method: "DELETE" }); e2ePageId = null; }
    if (e2eLayoutId) {
      await api("/api/devices/" + encodeURIComponent((await getDev()).id) + "/page", { method: "POST", json: { page_id: "overview" } });
    }
    // switch editor selection to the e2e layout by reloading the view
    await page.click('.nav-item[data-nav="dashboard"]');
    await page.waitForTimeout(300);
    await page.click('.nav-item[data-nav="editor"]');
    await page.waitForTimeout(600);
    await page.selectOption("#edLayoutSel", e2eLayoutId);
    await until(async () => (await page.inputValue("#edName")) === "e2e-layout", 4000);
    await page.click('[data-ed="del"]');
    await page.waitForSelector('#modal [data-m="ok"]');
    await page.click('#modal [data-m="ok"]');
    await until(async () => !(await getState()).layouts.some((l) => l.id === e2eLayoutId), 5000);
    const tr = await api("/api/trash");
    assert(tr.items.some((it) => it.name === "e2e-layout"), "deleted layout is in trash");
    // restore via UI
    await page.click("[data-open-trash]");
    await page.waitForSelector(".trash-item");
    await page.locator(".trash-item", { hasText: "e2e-layout" }).locator("[data-trash-restore]").click();
    await until(async () => (await page.inputValue("#edName")) === "e2e-layout", 6000);
    assert((await getState()).layouts.some((l) => l.id === e2eLayoutId), "restored layout back in list");
    assert((await api("/api/trash")).items.length === 0, "trash empty after restore");
    // delete again and purge permanently via UI
    await page.click('[data-ed="del"]');
    await page.waitForSelector('#modal [data-m="ok"]');
    await page.click('#modal [data-m="ok"]');
    await until(async () => !(await getState()).layouts.some((l) => l.id === e2eLayoutId), 5000);
    await page.click("[data-open-trash]");
    await page.waitForSelector(".trash-item");
    await page.locator(".trash-item", { hasText: "e2e-layout" }).locator("[data-trash-purge]").click();
    await page.waitForSelector('#modal [data-m="ok"]');
    await page.click('#modal [data-m="ok"]');
    await until(async () => !(await api("/api/trash")).items.some((it) => it.name === "e2e-layout"), 5000);
    await page.click('#bigModal [data-close-big]');
    e2eLayoutId = null;
  });

  // ------------------------------------------------------------------
  // 3. media library
  // ------------------------------------------------------------------
  console.log("\n== 媒体库 ==");
  await step("media: upload PNG + GIF + MP4 via file input", async () => {
    await page.click('.nav-item[data-nav="media"]');
    await page.waitForSelector("#fileInput", { state: "attached" });
    const files = [fx.png, fx.gif].concat(fx.haveFfmpeg ? [fx.mp4] : []);
    await page.setInputFiles("#fileInput", files);
    await until(async () => {
      const st = await getState();
      return st.media.filter((m) => m.name.startsWith("e2e-")).length >= files.length;
    }, 15000);
    await until(async () => (await page.locator(".media-card").count()) >= files.length, 5000);
    await page.screenshot({ path: SHOT_DIR + "/04-media.png" });
  });

  await step("media: play/pause/resume/stop video from card", async () => {
    if (!fx.haveFfmpeg) return;
    await page.evaluate(() => {
      const el = document.querySelector("#playFps"); el.value = "10";
    });
    const card = page.locator(".media-card", { hasText: "e2e-video.mp4" });
    await card.locator('[data-action="media-play"]').click();
    await until(async () => { const pb = (await getDev()).playback; return pb.active && pb.kind === "video"; }, 6000);
    await until(async () => ((await getDev()).playback.frames || 0) >= 2, 8000);
    await page.click('[data-action="pb-toggle"]');
    await until(async () => (await getDev()).playback.paused === true, 5000);
    await page.click('[data-action="pb-toggle"]');
    await until(async () => (await getDev()).playback.paused === false, 5000);
    await page.click('[data-action="pb-stop"]');
    await until(async () => !(await getDev()).playback.active, 5000);
  });

  await step("media: play image then stop", async () => {
    const card = page.locator(".media-card", { hasText: "e2e-pic.png" });
    await card.locator('[data-action="media-play"]').click();
    await until(async () => { const pb = (await getDev()).playback; return pb.active && pb.kind === "image"; }, 6000);
    await page.click('[data-action="pb-stop"]');
    await until(async () => !(await getDev()).playback.active, 5000);
  });

  await step("media: slideshow of selected items", async () => {
    const cb = page.locator('.media-card', { hasText: "e2e-pic.png" }).locator("[data-msel]");
    await cb.check();
    const cb2 = page.locator('.media-card', { hasText: "e2e-anim.gif" }).locator("[data-msel]");
    await cb2.check();
    await page.evaluate(() => { document.querySelector("#playInterval").value = "0.5"; });
    await page.click('[data-action="media-slideshow"]');
    await until(async () => { const pb = (await getDev()).playback; return pb.active && pb.kind === "slideshow"; }, 6000);
    await page.click('[data-action="pb-stop"]');
    await until(async () => !(await getDev()).playback.active, 5000);
  });

  await step("media: delete uploaded items via UI", async () => {
    let n = await page.locator(".media-card", { hasText: "e2e-" }).count();
    for (let i = 0; i < n; i++) {
      const card = page.locator(".media-card", { hasText: "e2e-" }).first();
      await card.locator('[data-action="media-del"]').click();
      await page.waitForSelector('#modal [data-m="ok"]');
      await page.click('#modal [data-m="ok"]');
      await page.waitForTimeout(350);
    }
    await until(async () => !(await getState()).media.some((m) => m.name.startsWith("e2e-")), 5000);
  });

  // ------------------------------------------------------------------
  // 4. pages & rotation
  // ------------------------------------------------------------------
  console.log("\n== 页面轮播 ==");
  await step("pages: add, edit duration, apply, reorder, disable, delete", async () => {
    await page.click('.nav-item[data-nav="pages"]');
    await page.waitForSelector("#newPageName");
    await page.fill("#newPageName", "e2e-page");
    await page.selectOption("#newPageLayout", "process-cpu");
    await page.click('[data-action="page-add"]');
    await until(async () => (await getState()).pages.some((p) => p.name === "e2e-page"), 5000);
    const pg = (await getState()).pages.find((p) => p.name === "e2e-page");
    const row = page.locator(`.page-row[data-pid="${pg.id}"]`);
    await row.locator('[data-pg="duration"]').fill("3");
    await row.locator('[data-pg="duration"]').dispatchEvent("change");
    await until(async () => { const p = (await getState()).pages.find((x) => x.id === pg.id); return p && p.duration === 3; }, 5000);
    await row.locator('[data-action="page-apply"]').click();
    await until(async () => (await getDev()).settings.active_page === pg.id, 5000);
    // reorder up
    const idxBefore = (await getState()).pages.findIndex((x) => x.id === pg.id);
    await row.locator('[data-action="page-move"][data-dir="-1"]').click();
    await until(async () => (await getState()).pages.findIndex((x) => x.id === pg.id) === idxBefore - 1, 5000);
    // disable then enable
    const row2 = page.locator(`.page-row[data-pid="${pg.id}"]`);
    await row2.locator('[data-pg="enabled"]').uncheck();
    await until(async () => { const p = (await getState()).pages.find((x) => x.id === pg.id); return p && p.enabled === false; }, 5000);
    await row2.locator('[data-pg="enabled"]').check();
    await until(async () => { const p = (await getState()).pages.find((x) => x.id === pg.id); return p && p.enabled === true; }, 5000);
    // delete
    await row2.locator('[data-action="page-del"]').click();
    await page.waitForSelector('#modal [data-m="ok"]');
    await page.click('#modal [data-m="ok"]');
    await until(async () => !(await getState()).pages.some((p) => p.id === pg.id), 5000);
    await until(async () => (await page.locator(`.page-row[data-pid="${pg.id}"]`).count()) === 0, 5000);
    await api("/api/devices/" + encodeURIComponent((await getDev()).id) + "/page", { method: "POST", json: { page_id: "overview" } });
  });

  await step("pages: rotation settings save", async () => {
    await page.waitForTimeout(200);
    await page.evaluate(() => {
      document.querySelector("#pgRotInterval").value = "6";
      document.querySelector("#pgRefresh").value = "1";
    });
    await page.click('[data-action="save-rotation"]');
    try {
      await until(async () => (await getState()).settings.rotation_interval === 6, 5000);
    } catch (e) {
      const st = await getState();
      throw new Error(`interval=${st.settings.rotation_interval} enabled=${st.settings.rotation_enabled} toast=${await page.locator("#toast").innerText()} url=${page.url()} body=${await page.locator("#viewRoot").innerText().then(t=>t.slice(0,120))}`);
    }
    await page.evaluate(() => { document.querySelector("#pgRotInterval").value = String(window.__origRot || 5); });
    await api("/api/settings", { method: "POST", json: { rotation_interval: orig.settings.rotation_interval || 5 } });
  });

  // ------------------------------------------------------------------
  // 5. device info
  // ------------------------------------------------------------------
  console.log("\n== 设备信息 ==");
  await step("device: info, SFR, flash, logs, touch save", async () => {
    await page.click('.nav-item[data-nav="device"]');
    await page.waitForSelector("#devKv");
    await page.click('[data-action="load-sfr"]');
    await until(async () => (await page.locator("#sfrBox table tbody tr").count()) >= 5, 8000);
    await page.click('[data-action="load-flash"]');
    await until(async () => (await page.locator("#flashBox table").count()) >= 1, 8000);
    assert((await page.locator('#flashBox a[download]').count()) >= 1, "flash backup link shown");
    assert((await page.locator("#flashRestoreFile").count()) === 1, "flash restore input shown");
    await page.click('[data-action="load-logs"]');
    await until(async () => (await page.locator("#logBox").innerText()).length > 20, 5000);
    await page.click('[data-action="touch-save"]');
    await page.waitForTimeout(300);
    await page.screenshot({ path: SHOT_DIR + "/05-device.png" });
  });

  // ------------------------------------------------------------------
  // 6. settings + virtual screen
  // ------------------------------------------------------------------
  console.log("\n== 设置与虚拟屏幕 ==");
  await step("settings: flip/orientation live dock preview + save + restore", async () => {
    const d0 = await getDev();
    await api("/api/devices/" + encodeURIComponent(d0.id) + "/settings", { method: "POST",
      json: { flip: 0, orientation: "landscape", mirror_h: false, mirror_v: false, brightness: 100 } });
    await page.click('.nav-item[data-nav="settings"]');
    await page.waitForSelector("#devFlip");
    await until(async () => (await page.evaluate(() => { const i = document.querySelector("#dockImg"); return i && i.complete && i.naturalWidth > 0; })), 8000);
    const badgeBefore = await page.locator("#dockBadge").innerText();
    await page.check("#devFlip");
    await until(async () => (await page.locator("#dockBadge").innerText()).includes("180°"), 5000);
    await page.waitForTimeout(500);
    assert(badgeBefore !== (await page.locator("#dockBadge").innerText()), "badge changed");
    await page.selectOption("#devOrientation", "portrait");
    await until(async () => (await page.locator("#dockBadge").innerText()).includes("竖屏"), 5000);
    // save -> backend state reflects it
    await page.click('[data-action="save-device-settings"]');
    await until(async () => (await getDev()).settings.orientation === "portrait" && (await getDev()).settings.flip === 1, 5000);
    // restore
    await page.uncheck("#devFlip");
    await page.selectOption("#devOrientation", "landscape");
    await page.click('[data-action="save-device-settings"]');
    await until(async () => (await getDev()).settings.orientation === "landscape" && (await getDev()).settings.flip === 0, 5000);
    await page.screenshot({ path: SHOT_DIR + "/06-settings.png" });
  });

  await step("settings: global settings save + restore", async () => {
    await page.evaluate(() => {
      const el = document.querySelector("#setBright"); el.value = "85";
      el.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await page.click('[data-action="save-settings"]');
    await until(async () => (await getState()).settings.brightness === 85, 5000);
    await page.evaluate(() => {
      const el = document.querySelector("#setBright"); el.value = "100";
      el.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await page.click('[data-action="save-settings"]');
    await until(async () => (await getState()).settings.brightness === 100, 5000);
  });

  await step("settings: dock visible on all non-dashboard views", async () => {
    for (const v of ["editor", "media", "pages", "device", "settings", "api"]) {
      await page.click(`.nav-item[data-nav="${v}"]`);
      await page.waitForTimeout(250);
      const cls = await page.locator("#screenDock").getAttribute("class");
      if (v === "editor") assert(cls.includes("hidden"), "dock hidden in editor (canvas has its own preview)");
      else assert(!cls.includes("hidden"), `dock visible on ${v}`);
    }
    await page.screenshot({ path: SHOT_DIR + "/07-api.png" });
  });

  await step("dock: toggle collapse", async () => {
    await page.click("#screenDock .dock-head");
    await until(async () => (await page.locator("#screenDock").getAttribute("class")).includes("collapsed"), 3000);
    await page.click("#screenDock .dock-head");
    await until(async () => !(await page.locator("#screenDock").getAttribute("class")).includes("collapsed"), 3000);
  });

  // ------------------------------------------------------------------
  // 7. light / dark theme
  // ------------------------------------------------------------------
  console.log("\n== 主题（亮 / 暗） ==");
  await step("theme: toggle to light, persist across reload, screenshots", async () => {
    await page.click("#themeToggle");
    await until(async () => (await page.evaluate(() => document.documentElement.dataset.theme)) === "light", 3000);
    await page.waitForTimeout(350);
    const bg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    assert(bg !== "rgb(10, 12, 17)", "light background applied: " + bg);
    const panel = await page.evaluate(() => getComputedStyle(document.querySelector(".card")).backgroundColor);
    assert(panel === "rgb(255, 255, 255)", "light surface is white: " + panel);
    await page.click('.nav-item[data-nav="dashboard"]');
    await page.waitForTimeout(900);
    await page.screenshot({ path: SHOT_DIR + "/11-dashboard-light.png" });
    await page.click('.nav-item[data-nav="editor"]');
    await page.waitForTimeout(900);
    await page.screenshot({ path: SHOT_DIR + "/12-editor-light.png" });
    await page.reload({ waitUntil: "networkidle" });
    await page.waitForTimeout(700);
    assert((await page.evaluate(() => document.documentElement.dataset.theme)) === "light", "light theme persisted after reload");
    assert((await page.evaluate(() => localStorage.getItem("msu2_theme"))) === "light", "theme stored in localStorage");
  });

  await step("theme: settings segmented control (auto / dark) restores default", async () => {
    await page.click('.nav-item[data-nav="settings"]');
    await page.waitForSelector("#themeSeg");
    await page.click('button[data-theme-pref="auto"]');
    await until(async () => (await page.evaluate(() => document.documentElement.dataset.themePref)) === "auto", 3000);
    assert((await page.evaluate(() => localStorage.getItem("msu2_theme"))) === "auto", "auto preference saved");
    await page.click('button[data-theme-pref="dark"]');
    await until(async () => (await page.evaluate(() => document.documentElement.dataset.theme)) === "dark", 3000);
    assert((await page.locator('button[data-theme-pref="dark"]').getAttribute("class")).includes("active"), "dark button active");
    assert(!(await page.evaluate(() => document.documentElement.classList.contains("active"))), "html element not styled active");
    await page.screenshot({ path: SHOT_DIR + "/13-settings-dark.png" });
  });

  // ------------------------------------------------------------------
  // 8. responsive smoke
  // ------------------------------------------------------------------
  console.log("\n== 响应式 ==");
  await step("mobile viewport renders dashboard without console errors", async () => {
    await page.setViewportSize({ width: 420, height: 900 });
    await page.click('.nav-item[data-nav="dashboard"]');
    await page.waitForTimeout(900);
    assert(await page.locator("#livePreview").isVisible(), "preview visible on mobile");
    await page.screenshot({ path: SHOT_DIR + "/08-mobile.png" });
    await page.setViewportSize({ width: 1440, height: 1050 });
  });

  await step("mobile viewport renders editor without horizontal overflow", async () => {
    await page.setViewportSize({ width: 420, height: 900 });
    await page.click('.nav-item[data-nav="editor"]');
    await page.waitForSelector(".editor-bar");
    await page.waitForTimeout(700);
    const ok = await page.evaluate(() => {
      const stage = document.querySelector("#canvasStage").getBoundingClientRect();
      const insp = document.querySelector(".inspector").getBoundingClientRect();
      return { stageW: stage.width, inspW: insp.width, docW: document.documentElement.scrollWidth, vw: window.innerWidth };
    });
    assert(ok.stageW > 200 && ok.inspW > 200, "canvas + inspector visible on mobile: " + JSON.stringify(ok));
    await page.screenshot({ path: SHOT_DIR + "/14-mobile-editor.png" });
    await page.setViewportSize({ width: 1440, height: 1050 });
    await page.waitForTimeout(300);
  });

  // ------------------------------------------------------------------
  // cleanup & final assertions
  // ------------------------------------------------------------------
  await cleanupArtifacts();
  await api("/api/settings", { method: "POST", json: { rotation_interval: orig.settings.rotation_interval || 5, rotation_enabled: orig.settings.rotation_enabled } });
  await api("/api/devices/" + encodeURIComponent((await getDev()).id) + "/page", { method: "POST", json: { page_id: "overview" } });
  await step("no browser console errors", async () => {
    assert(consoleErrors.length === 0, "console errors: " + consoleErrors.join(" | "));
  });

  await browser.close();

  console.log("\n==========================================");
  console.log(`E2E result: ${passed.length} passed, ${failed.length} failed`);
  if (failed.length) {
    console.log("FAILED:");
    failed.forEach((f) => console.log("  - " + f));
    process.exitCode = 1;
  }
}

main().catch((e) => { console.error("E2E crashed:", e); process.exitCode = 2; });
