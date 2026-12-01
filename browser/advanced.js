// SPDX-License-Identifier: GPL-3.0-or-later
const $=id=>document.getElementById(id);
const flags=['applyEffects','hiddenLines','detectDuplicates','removeDuplicates','join','simplify','groupPens','estimateTime'];
const defaults={joinTolerance:0,simplifyTolerance:.05,drawSpeed:20,travelSpeed:50,liftSeconds:.5,setupSeconds:0};
const penOnly=['hiddenLines','removeDuplicates','join','simplify','groupPens'];
let layers=null,colors=null,layerOrder=null,timeFactor=1,lastTiming=null,refresh=()=>{},catalog={layers:[],colors:[]};
export function readAdvanced(){
  return {...Object.fromEntries(flags.map(k=>[k,$(k).checked])),...Object.fromEntries(Object.keys(defaults).map(k=>[k,Number($(k).value)])),layers,colors,layerOrder,timeFactor};
}
export function resetSelection(){layers=null;colors=null;layerOrder=null;timeFactor=1;lastTiming=null;catalog={layers:[],colors:[]};$('layerChoices').replaceChildren();$('colorChoices').replaceChildren();$('measuredSeconds').value='';}
export function resetAdvanced(){
  for(const k of flags)$(k).checked=false;
  for(const [k,v] of Object.entries(defaults))$(k).value=v;
  $('showOriginal').checked=false;resetSelection();
}
export function advancedControls(running,mode,valid){
  $('advancedSettings').disabled=running;
  for(const k of penOnly)$(k).disabled=mode!=='pen';
  $('calibrateTime').disabled=running || !valid || !lastTiming || !$('estimateTime').checked;
}
export function advancedMode(mode){if(mode!=='pen')for(const k of penOnly)$(k).checked=false;}
function choices(){
  const order=layerOrder || catalog.layers.map(l=>l.id);
  const entries=[...catalog.layers].sort((a,b)=>order.indexOf(a.id)-order.indexOf(b.id));
  for(const [id,items,selected] of [['layerChoices',entries,layers],['colorChoices',catalog.colors,colors]]){
    const parent=$(id);parent.replaceChildren();
    for(const [index,item] of items.entries()){
      const row=document.createElement('div');row.className='advanced-choice';
      const label=document.createElement('label');label.className='check';
      const input=document.createElement('input');input.type='checkbox';input.checked=selected===null || selected.includes(item.id);
      input.dataset.value=item.id;input.onchange=()=>{
        const values=[...parent.querySelectorAll('input:checked')].map(el=>el.dataset.value);
        if(id==='layerChoices')layers=values;else colors=values;
        refresh();
      };
      label.append(input,document.createTextNode(`${item.name} (${item.count})`));row.append(label);
      if(id==='layerChoices')for(const [delta,text] of [[-1,'↑'],[1,'↓']]){
        const button=document.createElement('button');button.type='button';button.textContent=text;
        button.setAttribute('aria-label',`Move ${item.name} ${delta<0?'earlier':'later'}`);
        button.disabled=index+delta<0 || index+delta>=items.length;
        button.onclick=()=>{layerOrder=entries.map(l=>l.id);[layerOrder[index],layerOrder[index+delta]]=[layerOrder[index+delta],layerOrder[index]];choices();refresh();};row.append(button);
      }
      parent.append(row);
    }
    if(!items.length)parent.textContent='Load an SVG to select paths.';
  }
}
export function renderAdvanced(plan){
  const a=plan.advanced,c=a.cleanup;catalog=a.catalog;choices();lastTiming=a.timing;
  const notes=[`${c.beforePaths} → ${c.afterPaths} paths · ${c.beforePoints} → ${c.afterPoints} vertices · ${c.beforeLength.toFixed(2)} → ${c.afterLength.toFixed(2)} mm ink`,`${a.liftCycles} lift cycles`];
  if(c.duplicates)notes.push(`${c.duplicates.overlapMm.toFixed(2)} mm duplicate/overlapping linework ${c.duplicates.removed?'removed':'detected'} in ${c.duplicates.affectedPaths} paths`);
  if(c.joins!==undefined)notes.push(`${c.joins} joins · ${c.bridgeMm.toFixed(3)} mm added across gaps`);
  if(c.hiddenMm!==undefined)notes.push(`${c.hiddenMm.toFixed(2)} mm hidden linework removed`);
  $('cleanupStats').textContent=notes.join('. ')+'.';
  const passes=$('penPasses');passes.replaceChildren();
  for(const pass of a.passes){const li=document.createElement('li');li.textContent=`${pass.layer} · ${pass.color} · paths ${pass.start}–${pass.end}`;passes.append(li);}
  $('timeEstimate').textContent=a.timing ? `${(a.timing.seconds/60).toFixed(1)} min · ${timeFactor===1?'uncalibrated model':`measured calibration ×${timeFactor.toFixed(2)}`} · ${a.timing.liftCycles} lift cycles · ${a.timing.penChanges} pen changes across ${a.passes.length} passes. ${a.timing.note}` : 'Enable timing to estimate this job. No machine settings are changed.';
}
export function initAdvanced(onChange,onView,onDirty){
  refresh=onChange;
  for(const key of [...flags,...Object.keys(defaults)]){
    $(key).oninput=onDirty;
    $(key).onchange=()=>{if(Object.hasOwn(defaults,key))timeFactor=1;refresh();};
  }
  $('showOriginal').onchange=onView;
  $('resetAdvanced').onclick=()=>{resetAdvanced();refresh();};
  $('allLayers').onclick=()=>{layers=null;colors=null;layerOrder=null;choices();refresh();};
  $('calibrateTime').onclick=()=>{
    const measured=Number($('measuredSeconds').value),factor=measured/lastTiming?.rawSeconds;
    if(!lastTiming || !Number.isFinite(factor) || factor<.01 || factor>100){$('timeEstimate').textContent='Enter the measured duration in seconds (calibration factor must be 0.01–100).';return;}
    timeFactor=factor;refresh();
  };
}
