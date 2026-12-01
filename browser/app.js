// SPDX-License-Identifier: GPL-3.0-or-later
import {CameoBluetooth} from './bluetooth.js';
import {sequence, frame} from './simulation.js';
import {readAdvanced, resetSelection, resetAdvanced, advancedControls, advancedMode, renderAdvanced, initAdvanced} from './advanced.js';
const $ = id => document.getElementById(id);
let source = '', plan = null, scale = 1, version = 0, loading = false, dirty = false, autoPaper = true;
let pendingImport = false;
let timeline = null, fileReadVersion = 0, dragDepth = 0;
const device = new CameoBluetooth(text => { $('device').textContent = text; controls(); });
function controls() {
  advancedControls(device.running,$('mode').value,Boolean(plan && !dirty && !loading));
  $('connect').disabled = device.running || device.connecting || device.connected;
  $('disconnect').disabled = !device.connected || device.running;
  $('cancel').disabled = !device.running;
  for (const id of ['layout','pageSettings','jobSettings','openFile','file','sample','vinylSample']) $(id).disabled = device.running;
  $('headerStatus').textContent = device.running ? '· Running test' : device.connecting ? '· Connecting' : device.connected ? '· Connected' : '· Disconnected';
  document.querySelector('.status-pill').classList.toggle('connected',device.connected);
  $('toolName').textContent = $('mode').value === 'pen' ? 'Tool 1 · Sketch Pen' : 'Tool 1 · Manual blade';
  $('toolSettings').textContent = $('mode').value === 'pen' ? 'Force 1 · Speed 1 · 1 pass' : 'Force 5 · Speed 1 · preview only';
  $('optimize').disabled = device.running || $('mode').value !== 'pen';
  for (const id of ['timeline','previousMove','nextMove','showAll']) $(id).disabled = !plan || loading || dirty;
  $('previousMove').disabled ||= Number($('timeline').value)<=0;
  $('nextMove').disabled ||= !timeline || Number($('timeline').value)>=timeline.total;
  $('loaded').disabled = device.running;
  $('send').disabled = dirty || loading || !plan?.testEligible || !device.connected || device.running || !$('loaded').checked;
}
function invalidate() { plan = null; $('loaded').checked = false; controls(); }
function svgNode(name, attributes) {
  const el = document.createElementNS('http://www.w3.org/2000/svg', name);
  Object.entries(attributes).forEach(([k,v]) => el.setAttribute(k, v)); return el;
}
function drawPreview(p) {
  const svg = $('preview'); svg.replaceChildren();
  const rect = (box, cls) => svgNode('rect', {x:box[0], y:box[1], width:box[2], height:box[3], class:cls});
  const defs = svgNode('defs',{}), pattern=svgNode('pattern',{id:'mat-grid',width:10,height:10,patternUnits:'userSpaceOnUse'});
  pattern.append(svgNode('path',{d:'M10 0H0V10',fill:'none',stroke:'#cfd3d9','stroke-width':.15}));
  defs.append(pattern);svg.append(defs,rect([0,0,...p.mat],'mat'),rect([0,0,...p.mat],'mat-grid'),rect([0,0,...p.paper],'paper'));
  const extent = $('fullMat').checked ? p.mat : p.paper;
  const rulerText=(x,y,text,anchor='middle')=>{const el=svgNode('text',{x,y,'text-anchor':anchor});el.textContent=text;svg.append(el);};
  const tick=extent[0]>200 ? 25 : 10;
  for(let x=0;x<=extent[0];x+=tick) rulerText(x,-2,x);
  for(let y=tick;y<=extent[1];y+=tick) rulerText(-2,y,y,'end');
  rulerText(extent[0]/2,-7,'↑ Feeds into machine · mm');
  svg.append(rect(p.bbox,'design-bounds'));
  const [x0,y0,x1,y1] = p.boundary;
  svg.append(rect([x0,y0,x1-x0,y1-y0], 'boundary'));
  if ($('showOriginal').checked) for(const points of p.originalPaths) svg.append(svgNode('polyline',{points:points.map(p=>p.join(',')).join(' '),class:'original-path'}));
  const state = frame(timeline, Number($('timeline').value));
  const view = $('visibility').value;
  for (const move of state.visible) {
    if (view !== 'both' && view !== move.kind) continue;
    const cls = move.kind === 'up' ? 'travel' : (p.error ? 'ink invalid' : p.mode==='vinyl' ? 'ink cut' : 'ink');
    svg.append(svgNode('polyline',{points:move.points.map(p=>p.join(',')).join(' '),class:cls+(move.start===state.move?.start ? ' active-move' : '')}));
  }
  svg.append(svgNode('circle',{cx:state.point[0],cy:state.point[1],r:.8,class:'tool-position '+(state.move?.kind || 'up')}));
  const current = state.move;
  const label = state.complete ? 'Complete · returned to origin' :
    `Movement ${state.active+1} of ${timeline.moves.length} · ${current.kind==='up' ? 'Pen up' : 'Pen down'} · ${current.path ? `path ${current.path} of ${p.paths.length}` : 'return to origin'}`;
  $('sequenceStatus').textContent = `${label} · ${Number($('timeline').value).toFixed(1)} / ${timeline.total.toFixed(1)} mm`;
  $('timeline').setAttribute('aria-valuetext', $('sequenceStatus').textContent);
  $('previousMove').disabled = !plan || Number($('timeline').value)<=0;
  $('nextMove').disabled = !plan || state.complete;
  // Frame the paper plus origin for useful detail, while still showing nearby mat context.
  svg.setAttribute('viewBox', `-9 -12 ${Math.max(extent[0]+18, 40)} ${Math.max(extent[1]+20, 40)}`);
}
function render(p) {
  renderAdvanced(p);
  timeline = sequence(p); $('timeline').max = timeline.total; $('timeline').value = timeline.total;
  drawPreview(p);
  const opt = p.optimization;
  const refinement = opt.refinement === 'complete' ? (opt.method === 'vpype' ? `vpype 2-opt saved a further ${opt.refinementSaved.toFixed(1)} mm.` : 'vpype 2-opt checked; retained the shorter route.') : 'vpype refinement incomplete; see the note below.';
  $('optimization').textContent = opt.enabled ? `${opt.before.toFixed(1)} → ${opt.after.toFixed(1)} mm travel · saved ${opt.saved.toFixed(1)} mm (${opt.percent.toFixed(1)}%). ${opt.applied ? 'Reduced travel order.' : 'Kept source order.'} ${refinement}` : 'Source order';
  $('stats').textContent = `${p.open} open strokes · ${p.closed} closed contours · ${p.drawLength.toFixed(2)} mm ink/cut · ${p.travelLength.toFixed(2)} mm tool-up travel. SVG page ${p.page.map(n=>n.toFixed(2)).join(' × ')} mm; ink ${p.bbox.slice(2).map(n=>n.toFixed(2)).join(' × ')} mm. ${p.units}. Paths rounded to 0.05 mm; curve tolerance 0.05 mm at original size. Vinyl includes blade overlap. ${(p.notices || []).join(" ")}`;
}
async function preview(action = 'place', original = false) {
  if (!source || device.running) return;
  if (pendingImport) {action='import'; original=true;}
  const requestVersion = ++version; invalidate(); loading = true; controls();
  $('error').textContent = '';
  if ($('optimize').checked) $('optimization').textContent='Optimizing travel with vpype…';
  try {
    const body = {svg: source, scale, action, autoPaper, optimize:$('optimize').checked,advanced:readAdvanced()};
    for (const id of ['pageWidth','paperWidth','paperHeight','mode','mat','x','y']) body[id] = $(id).value;
    if (original) {body.scale = 1; delete body.x; delete body.y;}
    const response = await fetch('/preview', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
    const p = await response.json();
    if (requestVersion !== version) return;
    if (!response.ok) throw new Error(p.error);
    plan = p; scale = p.scale; dirty = false; pendingImport=false;
    if (action === 'import' && autoPaper) {
      $('paperWidth').value = p.paper[0].toFixed(3); $('paperHeight').value = p.paper[1].toFixed(3);
    }
    for (const id of ['x','y']) $(id).value = p[id].toFixed(3);
    $('width').value = p.bbox[2].toFixed(3); $('height').value = p.bbox[3].toFixed(3);
    $('width').disabled = !p.bbox[2]; $('height').disabled = !p.bbox[3];
    render(p); $('error').textContent = p.error || '';
  } catch(error) {
    if (requestVersion !== version) return;
    plan = null; timeline = null; $('sequenceStatus').textContent='No validated sequence.'; $('optimization').textContent=''; $('preview').replaceChildren(); $('stats').textContent = 'No validated machine paths.';
    $('error').textContent = error.message; $('cleanupStats').textContent='No validated cleanup result.'; $('timeEstimate').textContent='No validated timing estimate.'; $('penPasses').replaceChildren();
  } finally { if (requestVersion === version) {loading = false; controls();} }
}
async function load(text, name, imported = false) {fileReadVersion++; resetSelection(); pendingImport=imported; source = text; scale = 1; $('filename').textContent = name; if (imported) $('pageWidth').value=''; await preview(imported ? 'import' : 'place', true);}
async function importFiles(files) {
  if (device.running) { $('error').textContent='Wait until the current test finishes before opening another SVG.'; return; }
  const readVersion = ++fileReadVersion;
  ++version; invalidate(); loading = false; dirty = true; controls();
  if (files.length !== 1) { $('error').textContent='Drop one SVG at a time.'; return; }
  const file = files[0];
  if (!/\.svg$/i.test(file.name) && file.type !== 'image/svg+xml') { $('error').textContent='Choose an SVG file.'; return; }
  if (file.size > 2000000) { $('error').textContent='Choose an SVG smaller than 2 MB.'; return; }
  try {
    const text = await file.text();
    if (readVersion !== fileReadVersion || device.running) return;
    await load(text, file.name, true);
  } catch { if (readVersion === fileReadVersion) $('error').textContent='Could not read this SVG. Try opening it again.'; }
}
$('openFile').onclick = () => $('file').click();
$('file').onchange = () => {const files = [...$('file').files]; $('file').value=''; if(files.length) void importFiles(files);};
function resetDrop() {dragDepth=0; document.body.classList.remove('file-dragging');}
const isFileDrag = event => [...(event.dataTransfer?.types || [])].includes('Files');
window.addEventListener('dragenter', event => {
  if (!isFileDrag(event)) return;
  event.preventDefault(); dragDepth++;
  $('dropHint').textContent=device.running ? 'Wait until the current test finishes' : 'Drop an SVG to preview';
  document.body.classList.add('file-dragging');
});
window.addEventListener('dragover', event => {
  if (!isFileDrag(event)) return;
  event.preventDefault(); event.dataTransfer.dropEffect=device.running ? 'none' : 'copy';
});
window.addEventListener('dragleave', event => {
  if (!isFileDrag(event)) return;
  if (--dragDepth<=0) resetDrop();
});
window.addEventListener('drop', event => {
  if (!isFileDrag(event)) return;
  event.preventDefault(); resetDrop(); $('file').value='';
  void importFiles([...event.dataTransfer.files]);
});
window.addEventListener('dragend', resetDrop);
window.addEventListener('blur', resetDrop);
window.addEventListener('keydown', event => {if (event.key==='Escape') resetDrop();});
$('sample').onclick = async () => {resetAdvanced();$('file').value=''; $('pageWidth').value='';$('mode').value='pen'; $('optimize').checked=false; $('paperWidth').value=100; $('paperHeight').value=70; await load(await (await fetch('/fixtures/travel.svg')).text(),'Two-stroke pen travel test.svg');};
$('vinylSample').onclick = async () => {resetAdvanced();$('file').value=''; $('pageWidth').value='';$('mode').value='vinyl'; $('optimize').checked=false; await load(await (await fetch('/fixtures/vinyl.svg')).text(),'Synthetic closed stencil.svg');};
for (const id of ['pageWidth','paperWidth','paperHeight','mode','mat','x','y']) $(id).oninput = () => {if(id==='mode')advancedMode($('mode').value); if (id === 'mode' && $('mode').value !== 'pen') $('optimize').checked=false; if (id === 'paperWidth' || id === 'paperHeight') autoPaper = false; preview();};
for (const [id,index] of [['width',2],['height',3]]) $(id).onchange = () => {if (!plan?.bbox[index]) return; scale *= Number($(id).value)/plan.bbox[index]; preview();};
for (const id of ['width','height']) $(id).oninput = () => {dirty = true; $('loaded').checked=false; $('send').disabled=true;};
initAdvanced(()=>preview(),()=>{if(plan && timeline)drawPreview(plan);},()=>{dirty=true;$('loaded').checked=false;controls();});
$('optimize').onchange = () => preview();
$('fullMat').oninput = () => {if(plan && timeline) drawPreview(plan);};
function selectPanel(name) {
  for (const panel of ['page','send']) {const active=panel===name; $(panel+'Panel').hidden=!active; $(panel+'Tab').setAttribute('aria-selected',String(active)); $(panel+'Tab').tabIndex=active ? 0 : -1;}
}
for (const name of ['page','send']) {
  $(name+'Tab').onclick=()=>selectPanel(name);
  $(name+'Tab').onkeydown=event=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(event.key)){event.preventDefault();const next=event.key==='Home'?'page':event.key==='End'?'send':name==='page'?'send':'page';selectPanel(next);$(next+'Tab').focus();}};
}
$('visibility').oninput = () => {if(plan && timeline) drawPreview(plan);};
$('timeline').oninput = () => {if(plan && timeline) drawPreview(plan);};
$('showAll').onclick = () => {if(plan && timeline){$('timeline').value=timeline.total;drawPreview(plan);}};
function stepMovement(forward) {
  if (!plan || !timeline) return;
  const position = Number($('timeline').value);
  const stops = [0,...timeline.moves.map(move=>move.end)];
  $('timeline').value = forward ? (stops.find(stop=>stop>position+1e-7) ?? timeline.total) : (stops.reverse().find(stop=>stop<position-1e-7) ?? 0);
  drawPreview(plan);
}
$('previousMove').onclick = () => stepMovement(false);
$('nextMove').onclick = () => stepMovement(true);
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
