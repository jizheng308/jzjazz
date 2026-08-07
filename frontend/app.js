const $ = (sel) => document.querySelector(sel);

const fileInput = $("#file-input");
const btnSample = $("#btn-sample");
const dropzone = $("#dropzone");
const viewer = $("#viewer");
const canvas = $("#canvas");
const ctx = canvas.getContext("2d");
const statusEl = $("#status");
const metaEmpty = $("#meta-empty");
const metaContent = $("#meta-content");
const fileNameEl = $("#file-name");
const bandControls = $("#band-controls");
const bandSelect = $("#band-select");
const zoomLabel = $("#zoom-label");
const cursorLabel = $("#cursor-label");

const state = {
  sessionId: null,
  metadata: null,
  image: null,
  scale: 1,
  offsetX: 0,
  offsetY: 0,
  dragging: false,
  lastX: 0,
  lastY: 0,
  minScale: 0.05,
  maxScale: 40,
};

function showStatus(message, isError = false) {
  statusEl.textContent = message;
  statusEl.classList.toggle("error", isError);
  statusEl.classList.add("show");
  clearTimeout(showStatus._t);
  showStatus._t = setTimeout(() => statusEl.classList.remove("show"), 2800);
}

function fmt(n, digits = 6) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  if (typeof n !== "number") return String(n);
  if (Math.abs(n) >= 1e6 || (Math.abs(n) > 0 && Math.abs(n) < 1e-3)) {
    return n.toExponential(4);
  }
  return Number(n.toFixed(digits)).toString();
}

function section(title, bodyHtml) {
  return `<section class="meta-section"><h3>${title}</h3>${bodyHtml}</section>`;
}

function kv(rows) {
  const items = rows
    .filter(([, v]) => v !== undefined && v !== null && v !== "")
    .map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`)
    .join("");
  return `<dl class="kv">${items}</dl>`;
}

function renderMetadata(meta) {
  fileNameEl.textContent = meta.filename || "已打开影像";
  metaEmpty.classList.add("hidden");
  metaContent.classList.remove("hidden");

  const crs = meta.crs || {};
  const t = meta.transform || {};
  const b = meta.bounds || {};
  const wgs = b.wgs84;

  const bandsHtml = (meta.bands || [])
    .map(
      (band) =>
        `<div class="tag-item">波段 ${band.index} · ${band.dtype} · ${band.colorinterp}` +
        (band.min != null
          ? ` · min ${fmt(band.min, 4)} / max ${fmt(band.max, 4)} / mean ${fmt(band.mean, 4)}`
          : "") +
        `</div>`
    )
    .join("");

  const tags = meta.tags || {};
  const tagHtml = Object.keys(tags).length
    ? Object.entries(tags)
        .map(([k, v]) => `<div class="tag-item"><strong>${k}</strong> = ${v}</div>`)
        .join("")
    : `<div class="tag-item">无额外 TIFF 标签</div>`;

  metaContent.innerHTML = [
    section(
      "基本信息",
      kv([
        ["驱动", meta.driver],
        ["尺寸", `${meta.width} × ${meta.height}`],
        ["波段数", meta.count],
        ["数据类型", (meta.dtypes || []).join(", ")],
        ["NoData", meta.nodata ?? "无"],
        ["分辨率", (meta.res || []).map((x) => fmt(x, 8)).join(" × ")],
        ["分块", meta.is_tiled ? "是" : "否"],
        ["块大小", (meta.block_shapes || []).map((s) => s.join("×")).join(", ")],
      ])
    ),
    section(
      "坐标系 CRS",
      crs.present
        ? kv([
            ["名称", crs.name || "—"],
            ["EPSG", crs.epsg ? `EPSG:${crs.epsg}` : "—"],
            ["PROJ", crs.proj4 || "—"],
          ]) + (crs.wkt ? `<pre class="wkt">${crs.wkt}</pre>` : "")
        : `<p style="margin:0;color:var(--muted);font-size:0.9rem">未检测到地理参考坐标系（普通 TIFF）</p>`
    ),
    section(
      "仿射变换 Transform",
      kv([
        ["原点 X", fmt(t.origin_x)],
        ["原点 Y", fmt(t.origin_y)],
        ["像元宽", fmt(t.pixel_width, 8)],
        ["像元高", fmt(t.pixel_height, 8)],
        ["A / B / C", `${fmt(t.a, 8)} / ${fmt(t.b, 8)} / ${fmt(t.c)}`],
        ["D / E / F", `${fmt(t.d, 8)} / ${fmt(t.e, 8)} / ${fmt(t.f)}`],
      ])
    ),
    section(
      "空间范围 Bounds",
      kv([
        ["Left", fmt(b.left)],
        ["Bottom", fmt(b.bottom)],
        ["Right", fmt(b.right)],
        ["Top", fmt(b.top)],
        ["宽度", fmt(b.width)],
        ["高度", fmt(b.height)],
        ...(wgs
          ? [
              ["WGS84 西", fmt(wgs.west)],
              ["WGS84 南", fmt(wgs.south)],
              ["WGS84 东", fmt(wgs.east)],
              ["WGS84 北", fmt(wgs.north)],
            ]
          : []),
      ])
    ),
    section("波段统计", `<div class="tag-list">${bandsHtml || "<div class='tag-item'>无</div>"}</div>`),
    section("TIFF 标签", `<div class="tag-list">${tagHtml}</div>`),
  ].join("");

  // Band selector
  bandSelect.innerHTML = "";
  if (meta.count >= 3) {
    const opt = document.createElement("option");
    opt.value = "1,2,3";
    opt.textContent = "RGB (1,2,3)";
    bandSelect.appendChild(opt);
  }
  for (let i = 1; i <= meta.count; i++) {
    const opt = document.createElement("option");
    opt.value = String(i);
    opt.textContent = `波段 ${i}`;
    bandSelect.appendChild(opt);
  }
  bandControls.classList.toggle("hidden", meta.count < 1);
}

function resizeCanvas() {
  const rect = viewer.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, Math.floor(rect.width * dpr));
  canvas.height = Math.max(1, Math.floor(rect.height * dpr));
  canvas.style.width = `${rect.width}px`;
  canvas.style.height = `${rect.height}px`;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  draw();
}

function draw() {
  const rect = viewer.getBoundingClientRect();
  ctx.clearRect(0, 0, rect.width, rect.height);

  // subtle checker for nodata feel
  ctx.fillStyle = "#0d1713";
  ctx.fillRect(0, 0, rect.width, rect.height);

  if (!state.image) return;

  ctx.save();
  ctx.translate(state.offsetX, state.offsetY);
  ctx.scale(state.scale, state.scale);
  ctx.imageSmoothingEnabled = state.scale < 4;
  ctx.drawImage(state.image, 0, 0);
  ctx.restore();

  zoomLabel.textContent = `${Math.round(state.scale * 100)}%`;
}

function fitToView() {
  if (!state.image) return;
  const rect = viewer.getBoundingClientRect();
  const pad = 24;
  const sx = (rect.width - pad * 2) / state.image.width;
  const sy = (rect.height - pad * 2) / state.image.height;
  state.scale = Math.min(sx, sy);
  state.offsetX = (rect.width - state.image.width * state.scale) / 2;
  state.offsetY = (rect.height - state.image.height * state.scale) / 2;
  draw();
}

function screenToImage(sx, sy) {
  const x = (sx - state.offsetX) / state.scale;
  const y = (sy - state.offsetY) / state.scale;
  return { x, y };
}

function imageToSourcePixel(ix, iy) {
  const meta = state.metadata;
  if (!meta || !state.image) return null;
  const col = (ix / state.image.width) * meta.width;
  const row = (iy / state.image.height) * meta.height;
  if (col < 0 || row < 0 || col >= meta.width || row >= meta.height) return null;
  return { col, row };
}

async function updateCursorGeo(sx, sy) {
  const imgPt = screenToImage(sx, sy);
  const src = imageToSourcePixel(imgPt.x, imgPt.y);
  if (!src || !state.sessionId) {
    cursorLabel.textContent = "画布外";
    return;
  }
  cursorLabel.textContent = `像素 ${src.col.toFixed(1)}, ${src.row.toFixed(1)}`;
  try {
    const res = await fetch(
      `/api/${state.sessionId}/geo?col=${encodeURIComponent(src.col)}&row=${encodeURIComponent(src.row)}`
    );
    if (!res.ok) return;
    const geo = await res.json();
    let text = `像素 ${src.col.toFixed(1)}, ${src.row.toFixed(1)} · X ${fmt(geo.x)} Y ${fmt(geo.y)}`;
    if (geo.lon != null && geo.lat != null) {
      text += ` · ${fmt(geo.lon, 5)}°, ${fmt(geo.lat, 5)}°`;
    }
    cursorLabel.textContent = text;
  } catch {
    /* ignore hover lookup errors */
  }
}

async function loadPreview(bands) {
  if (!state.sessionId) return;
  showStatus("正在生成影像预览…");
  const q = bands ? `?bands=${encodeURIComponent(bands)}` : "";
  const res = await fetch(`/api/${state.sessionId}/preview${q}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "预览失败");
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const img = new Image();
  await new Promise((resolve, reject) => {
    img.onload = resolve;
    img.onerror = reject;
    img.src = url;
  });
  if (state.image?.src?.startsWith("blob:")) {
    URL.revokeObjectURL(state.image.src);
  }
  state.image = img;
  dropzone.classList.add("hidden");
  viewer.classList.remove("hidden");
  resizeCanvas();
  fitToView();
  showStatus("影像已加载，可拖拽平移、滚轮缩放");
}

async function openFromResponse(data) {
  state.sessionId = data.session_id;
  state.metadata = data.metadata;
  renderMetadata(data.metadata);
  const defaultBands = data.metadata.count >= 3 ? "1,2,3" : "1";
  bandSelect.value = defaultBands;
  await loadPreview(defaultBands);
}

async function uploadFile(file) {
  if (!file) return;
  showStatus(`正在打开 ${file.name}…`);
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/open", { method: "POST", body: form });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    showStatus(data.detail || "打开失败", true);
    return;
  }
  try {
    await openFromResponse(data);
  } catch (err) {
    showStatus(err.message || "加载失败", true);
  }
}

async function loadSample() {
  showStatus("正在加载示例影像…");
  const res = await fetch("/api/sample");
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    showStatus(data.detail || "示例加载失败", true);
    return;
  }
  try {
    await openFromResponse(data);
  } catch (err) {
    showStatus(err.message || "加载失败", true);
  }
}

// Events
fileInput.addEventListener("change", () => {
  const file = fileInput.files?.[0];
  uploadFile(file);
  fileInput.value = "";
});

btnSample.addEventListener("click", loadSample);

["dragenter", "dragover"].forEach((evt) => {
  dropzone.addEventListener(evt, (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  viewer.addEventListener(evt, (e) => e.preventDefault());
});

["dragleave", "drop"].forEach((evt) => {
  dropzone.addEventListener(evt, (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
  });
});

dropzone.addEventListener("drop", (e) => {
  const file = e.dataTransfer?.files?.[0];
  if (file) uploadFile(file);
});

viewer.addEventListener("drop", (e) => {
  e.preventDefault();
  const file = e.dataTransfer?.files?.[0];
  if (file) uploadFile(file);
});

viewer.addEventListener("wheel", (e) => {
  if (!state.image) return;
  e.preventDefault();
  const rect = viewer.getBoundingClientRect();
  const mx = e.clientX - rect.left;
  const my = e.clientY - rect.top;
  const before = screenToImage(mx, my);
  const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
  const next = Math.min(state.maxScale, Math.max(state.minScale, state.scale * factor));
  state.scale = next;
  state.offsetX = mx - before.x * state.scale;
  state.offsetY = my - before.y * state.scale;
  draw();
}, { passive: false });

viewer.addEventListener("pointerdown", (e) => {
  if (!state.image || e.button !== 0) return;
  state.dragging = true;
  state.lastX = e.clientX;
  state.lastY = e.clientY;
  viewer.classList.add("panning");
  viewer.setPointerCapture(e.pointerId);
});

viewer.addEventListener("pointermove", (e) => {
  const rect = viewer.getBoundingClientRect();
  const sx = e.clientX - rect.left;
  const sy = e.clientY - rect.top;
  if (state.dragging) {
    state.offsetX += e.clientX - state.lastX;
    state.offsetY += e.clientY - state.lastY;
    state.lastX = e.clientX;
    state.lastY = e.clientY;
    draw();
  } else if (state.image) {
    updateCursorGeo(sx, sy);
  }
});

viewer.addEventListener("pointerup", (e) => {
  state.dragging = false;
  viewer.classList.remove("panning");
  try {
    viewer.releasePointerCapture(e.pointerId);
  } catch {
    /* ignore */
  }
});

viewer.addEventListener("pointerleave", () => {
  if (!state.dragging) cursorLabel.textContent = "—";
});

$("#btn-fit").addEventListener("click", fitToView);
$("#btn-zoom-in").addEventListener("click", () => {
  if (!state.image) return;
  const rect = viewer.getBoundingClientRect();
  const cx = rect.width / 2;
  const cy = rect.height / 2;
  const before = screenToImage(cx, cy);
  state.scale = Math.min(state.maxScale, state.scale * 1.25);
  state.offsetX = cx - before.x * state.scale;
  state.offsetY = cy - before.y * state.scale;
  draw();
});
$("#btn-zoom-out").addEventListener("click", () => {
  if (!state.image) return;
  const rect = viewer.getBoundingClientRect();
  const cx = rect.width / 2;
  const cy = rect.height / 2;
  const before = screenToImage(cx, cy);
  state.scale = Math.max(state.minScale, state.scale / 1.25);
  state.offsetX = cx - before.x * state.scale;
  state.offsetY = cy - before.y * state.scale;
  draw();
});
$("#btn-reset").addEventListener("click", () => {
  if (!state.image) return;
  state.scale = 1;
  const rect = viewer.getBoundingClientRect();
  state.offsetX = (rect.width - state.image.width) / 2;
  state.offsetY = (rect.height - state.image.height) / 2;
  draw();
});

bandSelect.addEventListener("change", async () => {
  try {
    await loadPreview(bandSelect.value);
  } catch (err) {
    showStatus(err.message || "切换波段失败", true);
  }
});

window.addEventListener("resize", () => {
  if (!viewer.classList.contains("hidden")) resizeCanvas();
});

// Boot animation hint
showStatus("jzjazz 已就绪 — 打开 GeoTIFF 或加载示例");
