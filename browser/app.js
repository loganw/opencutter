// SPDX-License-Identifier: GPL-3.0-or-later
import {CameoBluetooth} from './bluetooth.js';
const $ = id => document.getElementById(id);
let source = '', plan = null, scale = 1, version = 0, loading = false, dirty = false, autoPaper = true;
const device = new CameoBluetooth(text => { $('device').textContent = text; controls(); });
function controls() {
  $('connect').disabled = device.running || device.connecting || device.connected;
  $('disconnect').disabled = !device.connected || device.running;
  $('cancel').disabled = !device.running;
  $('layout').disabled = device.running;
  $('loaded').disabled = device.running;
  $('send').disabled = dirty || loading || !plan?.testEligible || !device.connected || device.running || !$('loaded').checked;
}
function invalidate() { plan = null; $('loaded').checked = false; controls(); }
function svgNode(name, attributes) {
  const el = document.createElementNS('http://www.w3.org/2000/svg', name);
  Object.entries(attributes).forEach(([k,v]) => el.setAttribute(k, v)); return el;
}
function render(p) {
  const svg = $('preview'); svg.replaceChildren();
  const rect = (box, cls) => svgNode('rect', {x:box[0], y:box[1], width:box[2], height:box[3], class:cls});
  svg.append(rect([0,0,...p.mat], 'mat'), rect([0,0,...p.paper], 'paper'));
  const [x0,y0,x1,y1] = p.boundary;
  svg.append(rect([x0,y0,x1-x0,y1-y0], 'boundary'));
  for (const [paths, cls] of [[p.travel,'travel'], [p.paths,p.error ? 'ink invalid' : 'ink']])
    for (const points of paths) svg.append(svgNode('polyline',{points:points.map(p => p.join(',')).join(' '),class:cls}));
  // Frame the paper plus origin for useful detail, while still showing nearby mat context.
  svg.setAttribute('viewBox', `-8 -8 ${Math.max(p.paper[0]+16, 40)} ${Math.max(p.paper[1]+16, 40)}`);
  $('stats').textContent = `${p.open} open strokes · ${p.closed} closed contours · ${p.drawLength.toFixed(2)} mm ink/cut · ${p.travelLength.toFixed(2)} mm tool-up travel. SVG page ${p.page.map(n=>n.toFixed(2)).join(' × ')} mm; ink ${p.bbox.slice(2).map(n=>n.toFixed(2)).join(' × ')} mm. ${p.units}. Paths rounded to 0.05 mm; curve tolerance 0.05 mm at original size. Vinyl includes blade overlap. ${(p.notices || []).join(" ")}`;
}
async function preview(action = 'place', original = false) {
  if (!source || device.running) return;
  const requestVersion = ++version; invalidate(); loading = true; controls();
  $('error').textContent = '';
  try {
    const body = {svg: source, scale, action, autoPaper};
    for (const id of ['pageWidth','paperWidth','paperHeight','mode','mat','x','y']) body[id] = $(id).value;
    if (original) {body.scale = 1; delete body.x; delete body.y;}
    const response = await fetch('/preview', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
    const p = await response.json();
    if (requestVersion !== version) return;
    if (!response.ok) throw new Error(p.error);
    plan = p; scale = p.scale; dirty = false;
    if (action === 'import' && autoPaper) {
      $('paperWidth').value = p.paper[0].toFixed(3); $('paperHeight').value = p.paper[1].toFixed(3);
    }
    for (const id of ['x','y']) $(id).value = p[id].toFixed(3);
    $('width').value = p.bbox[2].toFixed(3); $('height').value = p.bbox[3].toFixed(3);
    $('width').disabled = !p.sourceBbox[2]; $('height').disabled = !p.sourceBbox[3];
    render(p); $('error').textContent = p.error || '';
  } catch(error) {
    if (requestVersion !== version) return;
    plan = null; $('preview').replaceChildren(); $('stats').textContent = 'No validated machine paths.';
    $('error').textContent = error.message;
  } finally { if (requestVersion === version) {loading = false; controls();} }
}
async function load(text, name, imported = false) {source = text; scale = 1; $('filename').textContent = name; if (imported) $('pageWidth').value=''; await preview(imported ? 'import' : 'place', true);}
$('file').onchange = async () => {const file = $('file').files[0]; if (!file) return; if (file.size > 2000000) {invalidate(); $('error').textContent='Choose an SVG smaller than 2 MB.'; return;} await load(await file.text(), file.name, true);};
$('sample').onclick = async () => {$('file').value=''; $('pageWidth').value='';$('mode').value='pen'; $('paperWidth').value=100; $('paperHeight').value=70; await load(await (await fetch('/fixtures/travel.svg')).text(),'Two-stroke pen travel test.svg');};
$('vinylSample').onclick = async () => {$('file').value=''; $('pageWidth').value='';$('mode').value='vinyl'; await load(await (await fetch('/fixtures/vinyl.svg')).text(),'Synthetic closed stencil.svg');};
for (const id of ['pageWidth','paperWidth','paperHeight','mode','mat','x','y']) $(id).oninput = () => {if (id === 'paperWidth' || id === 'paperHeight') autoPaper = false; preview();};
for (const [id,index] of [['width',2],['height',3]]) $(id).onchange = () => {if (!plan?.sourceBbox[index]) return; scale = Number($(id).value)/plan.sourceBbox[index]; preview();};
for (const id of ['width','height']) $(id).oninput = () => {dirty = true; $('loaded').checked=false; $('send').disabled=true;};
$('fit').onclick = () => preview('fit'); $('center').onclick = () => preview('center'); $('original').onclick = () => preview('place', true);
$('connect').onclick = async () => { $('loaded').checked=false; try {const promise=device.connect(); controls(); await promise;} catch(e) {$('device').textContent=e.message;} finally {controls();} };
$('disconnect').onclick = async () => {await device.disconnect(); $('loaded').checked=false; controls();};
$('loaded').onchange = controls;
$('send').onclick = async () => {const selected=plan; const confirmed=$('loaded').checked; $('loaded').checked=false; try {const task=device.runTest(selected, confirmed); controls(); await task;} catch(e) {$('error').textContent=e.message;} finally {controls();} };
$('cancel').onclick = () => device.stop().catch(e => {$('error').textContent=e.message;});
window.addEventListener('keydown', e => {if (e.key==='Escape' && device.running) void device.stop().catch(()=>{});});
window.addEventListener('beforeunload', e => {if(device.running){e.preventDefault(); e.returnValue='';}});
window.addEventListener('pagehide', () => {if (device.running) void device.stop().catch(()=>{}); device.device?.gatt.disconnect();});
controls();
