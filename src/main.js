// =====================================================================
//  Print Bridge – phone front-end for slicing on the Mac.
//
//  Open a model (or share it from another app), orient it, pick printer,
//  process and filament – the Mac slices with OrcaSlicer (see server/)
//  and sends the G-code to the printer.
//
//  Bundled with three.js into ../app.js by build.sh (works offline).
//  Coordinate system like slicers: Z is up, the bed is the X/Y plane.
// =====================================================================

import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';
import { ThreeMFLoader } from 'three/addons/loaders/3MFLoader.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';

THREE.Object3D.DEFAULT_UP.set(0, 0, 1);   // must come before cameras/controls

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => [...document.querySelectorAll(sel)];
const fmt = (x, d = 1) => x.toLocaleString('de-DE', { minimumFractionDigits: d, maximumFractionDigits: d });

function loadJSON(key) { try { return JSON.parse(localStorage.getItem(key) || '{}'); } catch { return {}; } }
function saveJSON(key, v) { try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* ignore */ } }

// =====================================================================
//  Scene, camera, renderer (draws only when something changed)
// =====================================================================
const container = $('#view');
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.setClearColor(0x14171c);
container.appendChild(renderer.domElement);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 10000);
const controls = new OrbitControls(camera, renderer.domElement);
controls.screenSpacePanning = true;
controls.zoomToCursor = true;
controls.addEventListener('change', requestRender);

scene.add(new THREE.HemisphereLight(0xffffff, 0x404858, 1.6));
const headLight = new THREE.DirectionalLight(0xffffff, 1.8);   // follows the camera
scene.add(headLight, headLight.target);

let renderPending = false;
function requestRender() {
  if (renderPending) return;
  renderPending = true;
  requestAnimationFrame(render);
}
function render() {
  renderPending = false;
  const d = camera.position.distanceTo(controls.target);
  headLight.position.copy(camera.position).add(new THREE.Vector3(0.3, 0.3, 0.6).applyQuaternion(camera.quaternion).multiplyScalar(0.2 * d));
  headLight.target.position.copy(controls.target);
  renderer.render(scene, camera);
}
function resize() {
  renderer.setSize(container.clientWidth, container.clientHeight);
  camera.aspect = container.clientWidth / container.clientHeight;
  camera.updateProjectionMatrix();
  requestRender();
}
window.addEventListener('resize', resize);

// =====================================================================
//  Build plate – size comes from the printer chosen in "Drucken"
// =====================================================================
let bedSize = { x: 250, y: 220, z: 270, name: 'Drucker' };   // until the Mac told us better
const bedGroup = new THREE.Group();
scene.add(bedGroup);
let volumeBox = null;

function buildBed() {
  bedGroup.children.forEach(o => { o.geometry?.dispose(); o.material?.dispose(); });
  bedGroup.clear();
  const { x: W, y: D, z: H } = bedSize;
  const plate = new THREE.Mesh(new THREE.PlaneGeometry(W, D), new THREE.MeshBasicMaterial({ color: 0x20252d }));
  plate.position.set(W / 2, D / 2, -0.05);
  bedGroup.add(plate);
  const fine = [], coarse = [];
  for (let x = 0; x <= W + 1e-6; x += 10) (x % 50 === 0 ? coarse : fine).push(x, 0, 0, x, D, 0);
  for (let y = 0; y <= D + 1e-6; y += 10) (y % 50 === 0 ? coarse : fine).push(0, y, 0, W, y, 0);
  for (const [arr, color] of [[fine, 0x2c333d], [coarse, 0x3b4452]]) {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(arr, 3));
    bedGroup.add(new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color })));
  }
  volumeBox = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(W, D, H)),
    new THREE.LineBasicMaterial({ color: 0x3b4452, transparent: true, opacity: 0.6 }));
  volumeBox.position.set(W / 2, D / 2, H / 2);
  bedGroup.add(volumeBox);
}

// =====================================================================
//  The model: one group with all meshes, flat shaded, transforms baked in
// =====================================================================
let content = null;
let meshes = [];
let currentFile = null;
const modelMat = new THREE.MeshStandardMaterial({ color: 0x3fa9f5, roughness: 0.55, metalness: 0.05,
  polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
const wireMat = new THREE.MeshBasicMaterial({ color: 0x000000, wireframe: true, transparent: true, opacity: 0.4, depthWrite: false });

function collectGeometries(object) {
  const out = [];
  object.updateMatrixWorld(true);
  object.traverse(o => {
    if (!o.isMesh || !o.geometry?.attributes?.position) return;
    const g = o.geometry.index ? o.geometry.toNonIndexed() : o.geometry.clone();
    for (const name of Object.keys(g.attributes)) if (name !== 'position') g.deleteAttribute(name);
    g.applyMatrix4(o.matrixWorld);
    g.computeVertexNormals();
    if (g.attributes.position.count) out.push(g);
  });
  return out;
}

function buildModel(geometries) {
  if (content) {
    content.traverse(o => o.geometry?.dispose());
    scene.remove(content);
  }
  content = new THREE.Group();
  meshes = geometries.map(g => {
    const m = new THREE.Mesh(g, modelMat);
    const wire = new THREE.Mesh(g, wireMat);
    wire.raycast = () => {};
    wire.visible = false;
    m.userData.wire = wire;
    content.add(m, wire);
    return m;
  });
  scene.add(content);
}

const modelBox = () => new THREE.Box3().setFromObject(content, true);

/** Center on the bed, lowest point on z = 0 (after loading and every rotation). */
function placeModel() {
  content.position.set(0, 0, 0);
  content.updateMatrixWorld(true);
  const box = modelBox(), ctr = box.getCenter(new THREE.Vector3());
  content.position.set(bedSize.x / 2 - ctr.x, bedSize.y / 2 - ctr.y, -box.min.z);
  content.updateMatrixWorld(true);
  invalidateSlice();
  updateDims();
  requestRender();
}

function updateDims() {
  const el = $('#dims');
  if (!content) { el.style.display = 'none'; return; }
  const s = modelBox().getSize(new THREE.Vector3());
  const fits = s.x <= bedSize.x && s.y <= bedSize.y && s.z <= bedSize.z;
  el.innerHTML = `X ${fmt(s.x)} · Y ${fmt(s.y)} · Z ${fmt(s.z)} mm<br>` +
    `<span class="${fits ? 'ok' : 'bad'}">${fits ? '✓ passt' : '✗ zu groß'} für ${bedSize.name}</span>`;
  el.style.display = 'block';
  volumeBox.material.color.set(fits ? 0x3b4452 : 0xff5a5a);
}

// =====================================================================
//  Camera views
// =====================================================================
const VIEWS = {
  iso: new THREE.Vector3(1, -1.2, 0.9), front: new THREE.Vector3(0, -1, 0),
  top: new THREE.Vector3(0, -1e-4, 1), bottom: new THREE.Vector3(0, -1e-4, -1),
};
function setView(name = 'iso') {
  const box = content ? modelBox() : new THREE.Box3(new THREE.Vector3(), new THREE.Vector3(bedSize.x, bedSize.y, 10));
  const sphere = box.getBoundingSphere(new THREE.Sphere());
  const vFov = THREE.MathUtils.degToRad(camera.fov);
  const hFov = 2 * Math.atan(Math.tan(vFov / 2) * camera.aspect);
  const dist = Math.max(sphere.radius, 1) / Math.sin(Math.min(vFov, hFov) / 2) * 1.05;
  controls.target.copy(sphere.center);
  camera.position.copy(sphere.center).add(VIEWS[name].clone().normalize().multiplyScalar(dist));
  camera.near = dist / 200; camera.far = dist * 50;
  camera.updateProjectionMatrix();
  controls.update();
  requestRender();
}

// =====================================================================
//  Loading files
// =====================================================================
function detectFormat(name, buf) {
  const ext = (name.split('.').pop() || '').toLowerCase();
  if (['stl', '3mf', 'obj'].includes(ext)) return ext;
  const head = new Uint8Array(buf, 0, Math.min(buf.byteLength, 80));
  if (head[0] === 0x50 && head[1] === 0x4b) return '3mf';
  if (/^\s*(#|v |o |g |mtllib)/.test(new TextDecoder().decode(head))) return 'obj';
  return 'stl';
}

async function loadFile(blob, name) {
  $('#busy').style.display = 'grid';
  await new Promise(r => setTimeout(r, 30));
  try {
    const buf = await blob.arrayBuffer();
    const f = detectFormat(name, buf);
    const obj = f === 'stl' ? new THREE.Mesh(new STLLoader().parse(buf))
      : f === '3mf' ? new ThreeMFLoader().parse(buf)
      : new OBJLoader().parse(new TextDecoder().decode(buf));
    const geoms = collectGeometries(obj);
    if (!geoms.length) throw new Error('Keine Geometrie in der Datei gefunden.');
    buildModel(geoms);
    currentFile = { name, size: blob.size };
    $('#fileName').innerHTML = `${escapeHtml(name)}<small>${f.toUpperCase()} · ${fmtBytes(blob.size)}</small>`;
    $('#empty').style.display = 'none';
    $$('#bar button').forEach(b => (b.disabled = false));
    placeModel();
    setView('iso');
    closeSheets();
  } catch (e) {
    toast('Fehler: ' + (e.message || e));
  } finally {
    $('#busy').style.display = 'none';
  }
}

// =====================================================================
//  Orientation: 90° steps and "lay this face on the bed"
// =====================================================================
let layFlatMode = false;
function setLayFlat(on) {
  layFlatMode = on;
  meshes.forEach(m => (m.userData.wire.visible = on));   // wireframe helps to pick the face
  $('#btnLayFlat').classList.toggle('on', on);
  requestRender();
}
function rotateModel(q) {
  if (!content) return;
  content.quaternion.premultiply(q);
  placeModel();
  setView('iso');
}
const AXES = { x: new THREE.Vector3(1, 0, 0), y: new THREE.Vector3(0, 1, 0), z: new THREE.Vector3(0, 0, 1) };
$$('[data-rot]').forEach(b => (b.onclick = () => rotateModel(new THREE.Quaternion().setFromAxisAngle(AXES[b.dataset.rot], Math.PI / 2))));
$('#btnResetRot').onclick = () => { if (content) { content.quaternion.identity(); placeModel(); setView('iso'); } };
$('#btnLayFlat').onclick = () => {
  if (layFlatMode) { setLayFlat(false); return; }
  closeSheets(); setLayFlat(true);
  toast('Fläche antippen, die unten liegen soll');
};

// Tap = short touch without moving (drags still rotate the view)
let down = null;
const raycaster = new THREE.Raycaster();
renderer.domElement.addEventListener('pointerdown', e => { down = e.isPrimary ? { x: e.clientX, y: e.clientY, t: performance.now() } : null; });
renderer.domElement.addEventListener('pointerup', e => {
  if (!down || !e.isPrimary) return;
  const tap = Math.hypot(e.clientX - down.x, e.clientY - down.y) < 8 && performance.now() - down.t < 450;
  down = null;
  if (!tap) return;
  if (!layFlatMode) { closeSheets(); return; }
  const r = renderer.domElement.getBoundingClientRect();
  raycaster.setFromCamera(new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), camera);
  const hit = raycaster.intersectObjects(meshes, false)[0];
  if (!hit) return;
  const n = hit.face.normal.clone().transformDirection(hit.object.matrixWorld);
  setLayFlat(false);
  rotateModel(new THREE.Quaternion().setFromUnitVectors(n, new THREE.Vector3(0, 0, -1)));
  toast('Fläche liegt auf dem Bett');
});

$$('[data-view]').forEach(b => (b.onclick = () => setView(b.dataset.view)));
$('#btnFit').onclick = () => setView('iso');

// =====================================================================
//  Printing: talk to the Print Bridge service on the Mac
// =====================================================================
const slicer = Object.assign({ url: '', token: '', last: {} }, loadJSON('printbridge.slicer'));
let slicerInfo = null;
let lastJob = null;
const printOpts = { supports: 'profile', brim: 'profile' };
const saveSlicer = () => saveJSON('printbridge.slicer', slicer);

/** fetch() with the secret token; throws readable errors */
async function slicerFetch(path, options = {}) {
  let res;
  try {
    res = await fetch(slicer.url.replace(/\/+$/, '') + path,
      { ...options, headers: { 'X-Token': slicer.token, ...(options.headers || {}) } });
  } catch {
    throw new Error('Mac nicht erreichbar – WLAN/VPN an? Zertifikat installiert?');
  }
  if (!res.ok) {
    let msg = `${res.status}`;
    try { msg = (await res.json()).detail || msg; } catch { /* not JSON */ }
    throw new Error(msg);
  }
  return res;
}

function showPrintSetup(on) {
  $('#printSetup').style.display = on ? 'block' : 'none';
  $('#printMain').style.display = on ? 'none' : 'block';
  if (on) { $('#slUrl').value = slicer.url; $('#slToken').value = slicer.token; }
}

async function connect(quiet = false) {
  try {
    slicerInfo = await (await slicerFetch('/api/info')).json();
    fillPrinters();
    showPrintSetup(false);
    return true;
  } catch (e) {
    if (!quiet) toast('Verbindung fehlgeschlagen: ' + e.message);
    return false;
  }
}

async function openPrintSheet() {
  if (!slicer.url || !slicer.token) { showPrintSetup(true); return; }
  showPrintSetup(false);
  if (!slicerInfo && !(await connect())) showPrintSetup(true);
}

$('#slConnect').onclick = async () => {
  slicer.url = $('#slUrl').value.trim();
  if (slicer.url && !/^https?:\/\//.test(slicer.url)) slicer.url = 'https://' + slicer.url;
  slicer.token = $('#slToken').value.trim();
  if (await connect()) { saveSlicer(); toast('Mit dem Mac verbunden'); }
};
$('#slCancel').onclick = () => { if (slicerInfo) showPrintSetup(false); else closeSheets(); };
$('#slSettings').onclick = () => showPrintSetup(true);

const opt = (v, sel) => `<option ${v === sel ? 'selected' : ''}>${escapeHtml(v)}</option>`;
function fillPrinters() {
  const ps = slicerInfo.printers.filter(p => !p.error);
  $('#slPrinter').innerHTML = ps.map(p => `<option value="${p.id}">${escapeHtml(p.name)}</option>`).join('');
  if (ps.some(p => p.id === slicer.last.printer)) $('#slPrinter').value = slicer.last.printer;
  fillPresets();
}
function fillPresets() {
  const p = slicerInfo.printers.find(x => x.id === $('#slPrinter').value);
  if (!p) return;
  const mem = slicer.last[p.id] || {};
  $('#slProcess').innerHTML = p.processes.map(x => opt(x, p.processes.includes(mem.process) ? mem.process : p.default_process)).join('');
  $('#slFilament').innerHTML = p.filaments.map(x => opt(x, p.filaments.includes(mem.filament) ? mem.filament : p.default_filament)).join('');
  $('#slSend').style.display = $('#slSendPrint').style.display = p.upload === 'none' ? 'none' : '';
  // show this printer's bed in the 3D view
  if (p.bed) {
    bedSize = { x: p.bed[0], y: p.bed[1], z: p.bed[2], name: p.name };
    buildBed();
    if (content) placeModel();
    setView('iso');   // new bed size -> re-frame the view
  }
  invalidateSlice();
}
$('#slPrinter').onchange = () => { slicer.last.printer = $('#slPrinter').value; saveSlicer(); fillPresets(); };
const rememberPresets = () => {
  slicer.last[$('#slPrinter').value] = { process: $('#slProcess').value, filament: $('#slFilament').value };
  saveSlicer(); invalidateSlice();
};
$('#slProcess').onchange = rememberPresets;
$('#slFilament').onchange = rememberPresets;

function markChips() {
  $$('[data-sup]').forEach(b => b.classList.toggle('on', b.dataset.sup === printOpts.supports));
  $$('[data-brim]').forEach(b => b.classList.toggle('on', b.dataset.brim === printOpts.brim));
}
$$('[data-sup]').forEach(b => (b.onclick = () => { printOpts.supports = b.dataset.sup; markChips(); invalidateSlice(); }));
$$('[data-brim]').forEach(b => (b.onclick = () => { printOpts.brim = b.dataset.brim; markChips(); invalidateSlice(); }));
$('#slInfill').onchange = $('#slWalls').onchange = invalidateSlice;
markChips();

/** A result no longer matches once the model or a setting changed. */
function invalidateSlice() {
  lastJob = null;
  $('#slResult').style.display = 'none';
}

/** The model as binary STL in its current orientation:
 *  80-byte header, triangle count, then per triangle normal + 3 vertices
 *  (12 little-endian floats) + 2 spare bytes. */
function exportSTL() {
  const tris = meshes.reduce((s, m) => s + m.geometry.attributes.position.count / 3, 0);
  const buf = new ArrayBuffer(84 + tris * 50), dv = new DataView(buf);
  new TextEncoder().encodeInto('Print Bridge export', new Uint8Array(buf, 0, 80));
  dv.setUint32(80, tris, true);
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3(), n = new THREE.Vector3(), t = new THREE.Vector3();
  let off = 84;
  content.updateMatrixWorld(true);
  for (const m of meshes) {
    const pos = m.geometry.attributes.position;
    for (let i = 0; i < pos.count; i += 3) {
      a.fromBufferAttribute(pos, i).applyMatrix4(m.matrixWorld);
      b.fromBufferAttribute(pos, i + 1).applyMatrix4(m.matrixWorld);
      c.fromBufferAttribute(pos, i + 2).applyMatrix4(m.matrixWorld);
      n.subVectors(c, b).cross(t.subVectors(a, b)).normalize();
      for (const v of [n, a, b, c]) {
        dv.setFloat32(off, v.x, true); dv.setFloat32(off + 4, v.y, true); dv.setFloat32(off + 8, v.z, true);
        off += 12;
      }
      off += 2;
    }
  }
  return new Blob([buf], { type: 'model/stl' });
}

const fmtTime = s => {
  if (s == null) return '–';
  const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60);
  return h ? `${h} h ${m} min` : `${m} min`;
};

$('#slSlice').onclick = async () => {
  if (!content) return;
  const fd = new FormData();
  fd.append('model', exportSTL(), 'model.stl');
  fd.append('name', currentFile?.name || 'modell');
  for (const [k, sel] of [['printer', '#slPrinter'], ['process', '#slProcess'], ['filament', '#slFilament'],
    ['infill', '#slInfill'], ['walls', '#slWalls']]) fd.append(k, $(sel).value);
  fd.append('supports', printOpts.supports);
  fd.append('brim', printOpts.brim);
  const busy = $('#busy'), t0 = Date.now();
  busy.style.display = 'grid';
  const tick = setInterval(() => { busy.textContent = `Slicen auf dem Mac … ${Math.round((Date.now() - t0) / 1000)} s`; }, 500);
  try {
    const r = lastJob = await (await slicerFetch('/api/slice', { method: 'POST', body: fd })).json();
    $('#slResTable').innerHTML = [
      ['Druckzeit', fmtTime(r.time_s)],
      ['Filament', r.weight_g != null ? `${fmt(r.weight_g, 1)} g · ${fmt(r.length_m ?? 0, 2)} m` : '–'],
      ['Schichten', r.layers ?? '–'],
      ['Datei', escapeHtml(r.file)],
    ].map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join('');
    $('#slResult').style.display = 'block';
    resetPrintButton();
  } catch (e) {
    toast('Slicen fehlgeschlagen: ' + e.message.split('\n')[0]);
  } finally {
    clearInterval(tick);
    busy.style.display = 'none'; busy.textContent = 'Lade Modell …';
  }
};

async function sendJob(print) {
  if (!lastJob) return;
  try {
    const r = await (await slicerFetch(`/api/jobs/${lastJob.job}/send`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ print }),
    })).json();
    toast(r.started ? `Druck auf ${r.printer} gestartet` : `Auf ${r.printer} geladen`);
  } catch (e) { toast('Senden fehlgeschlagen: ' + e.message); }
}
$('#slSend').onclick = () => sendJob(false);

// Starting a print needs a second tap within 4 s – no accidental prints.
let armTimer = null;
function resetPrintButton() {
  clearTimeout(armTimer); armTimer = null;
  $('#slSendPrint').textContent = 'Laden & drucken';
  $('#slSendPrint').classList.remove('warn');
}
$('#slSendPrint').onclick = () => {
  if (!armTimer) {
    $('#slSendPrint').textContent = 'Wirklich drucken?';
    $('#slSendPrint').classList.add('warn');
    armTimer = setTimeout(resetPrintButton, 4000);
    return;
  }
  resetPrintButton();
  sendJob(true);
};
$('#slDownload').onclick = async () => {
  if (!lastJob) return;
  try {
    const blob = await (await slicerFetch(`/api/jobs/${lastJob.job}/gcode`)).blob();
    const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: lastJob.file });
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  } catch (e) { toast('Download fehlgeschlagen: ' + e.message); }
};

// =====================================================================
//  Sheets, file opening, helpers
// =====================================================================
const sheets = { bOrient: '#sheetOrient', bPrint: '#sheetPrint' };
function closeSheets() {
  $$('.sheet').forEach(s => s.classList.remove('open'));
  Object.keys(sheets).forEach(id => $('#' + id).classList.remove('on'));
}
for (const [btn, sel] of Object.entries(sheets)) {
  $('#' + btn).onclick = () => {
    const wasOpen = $(sel).classList.contains('open');
    closeSheets();
    if (layFlatMode) setLayFlat(false);
    if (!wasOpen) {
      $(sel).classList.add('open'); $('#' + btn).classList.add('on');
      if (btn === 'bPrint') openPrintSheet();
    }
  };
}
const openPicker = () => $('#fileInput').click();
$('#bOpen').onclick = openPicker;
$('#btnOpenBig').onclick = openPicker;
$('#fileInput').onchange = e => {
  const f = e.target.files[0];
  if (f) loadFile(f, f.name);
  e.target.value = '';
};
window.addEventListener('dragover', e => e.preventDefault());
window.addEventListener('drop', e => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) loadFile(f, f.name); });

let toastTimer;
function toast(msg) {
  const t = $('#toast');
  t.textContent = msg; t.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('show'), 3000);
}
function fmtBytes(n) { return n > 1048576 ? `${fmt(n / 1048576, 1)} MB` : `${fmt(n / 1024, 0)} KB`; }
function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// =====================================================================
//  Start-up
// =====================================================================
buildBed();
resize();
setView('iso');
if (slicer.url && slicer.token) connect(true);   // quietly fetch printers in the background

// File shared from another Android app: the service worker stored it
(async () => {
  if (!new URLSearchParams(location.search).has('shared')) return;
  history.replaceState(null, '', location.pathname);
  try {
    const cache = await caches.open('printbridge-shared');
    const res = await cache.match('shared-file');
    if (res) {
      await loadFile(await res.blob(), decodeURIComponent(res.headers.get('X-File-Name') || 'geteilt.stl'));
      await cache.delete('shared-file');
    }
  } catch (e) { toast('Teilen fehlgeschlagen: ' + e.message); }
})();

if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
window.__printbridge = { loadFile, setView };
