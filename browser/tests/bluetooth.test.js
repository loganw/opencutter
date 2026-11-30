// SPDX-License-Identifier: GPL-3.0-or-later
import test from 'node:test';
import assert from 'node:assert/strict';
import {CameoBluetooth} from '../bluetooth.js';
const view = text => new DataView(new TextEncoder().encode(text).buffer);
function connected() {
  const b = new CameoBluetooth(); b.connected = true; b.model = 'CAMEO 4 PLUS V1.20';
  b.writes=[]; b.data={writeValueWithResponse:async bytes => {b.writes.push([...bytes]);}};
  b.device={gatt:{disconnect:()=>{b.connected=false;}}}; return b;
}
const plan = {testEligible:true, mode:'pen', paths:[[[10,10],[30,10]],[[70,50],[90,50]]], expectedUnits:[7620,7420], steps:[{kind:'write', title:'draw', writes:[[77,50,48,48,44,50,48,48,3],[68,50,48,48,44,54,48,48,3]]}]};

test('query assembles fragmented replies, separate status stream', async()=>{
  const b=connected(); const promise=b.query([27,5]);
  await new Promise(r=>setTimeout(r,0)); b.receive(view('0\x03'),true);
  b.receive(view('CAMEO 4 '),false); b.receive(view('PLUS\x03'),false);
  assert.equal(await promise,'CAMEO 4 PLUS'); assert.equal(b.pending,null);
});
test('disconnect rejects pending query; no retry or reconnect', async()=>{
  const b=connected(); const promise=b.query([27,5]); await new Promise(r=>setTimeout(r,0)); b.lost();
  await assert.rejects(promise,/disconnected/); await assert.rejects(b.write([1]),/ended/); assert.equal(b.writes.length,1);
});
test('confirmation and exact test geometry are required', async()=>{
  const b=connected(); await assert.rejects(b.runTest(plan,false),/Confirm/);
  await assert.rejects(b.runTest({...plan,paths:[[[0,0],[20,0]]]},true),/Only/);
  assert.deepEqual(b.writes,[]);
});
test('cancel is latched; one pair of stops, no future motion', async()=>{
  const b=connected(); b.motion=true; await Promise.all([b.stop(),b.stop()]);
  assert.deepEqual(b.writes,[[27,9],[27,9]]); await assert.rejects(b.write([77,3]),/ended/);
});
test('cancel in a query prevents all test motion and clears run', async()=>{
  const b=connected(); b.ready=async()=>{await b.stop();}; b.penCheck=async()=>{};
  await assert.rejects(b.runTest(plan,true),/Cancelled/); assert.equal(b.running,false); assert.deepEqual(b.writes,[]);
});
test('paused notification latches fault and prevents silent resume', async()=>{
  const b=connected(); b.motion=true; b.receive(view('3\x03'),true); b.receive(view('0\x03'),true);
  await b.stopPromise; await assert.rejects(b.write([77,3]),/ended/);
  assert.equal(b.cancelled,true); assert.deepEqual(b.writes,[[27,9],[27,9]]);
});
test('wrong tool and mat stop before drawing', async()=>{
  const b=connected(); b.ready=async()=>{}; b.query=async()=> ' 2, 0';
  await assert.rejects(b.runTest(plan,true),/Sketch Pen/); assert.deepEqual(b.writes,[]);
  const c=connected(); c.ready=async()=>{}; c.penCheck=async()=>{}; c.query=async()=> '6100,6100';
  await assert.rejects(c.runTest({...plan, steps:[{kind:'units'}]},true),/unit window/); assert.deepEqual(c.writes,[]);
});
test('successful run is consumed and requires a fresh connection', async()=>{
  const b=connected(); b.ready=async()=>{}; b.penCheck=async()=>{};
  await b.runTest(plan,true); assert.equal(b.writes.length,2); assert.equal(b.connected,false); assert.equal(b.running,false);
  await assert.rejects(b.runTest(plan,true),/Confirm/);
});
