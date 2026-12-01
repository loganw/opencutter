// SPDX-License-Identifier: GPL-3.0-or-later
import test from 'node:test';
import assert from 'node:assert/strict';
import {sequence,frame,portion} from '../simulation.js';
const plan = {paths:[[[10,10],[30,10]],[[70,50],[90,50]]],travel:[[[0,0],[10,10]],[[30,10],[70,50]],[[90,50],[0,0]]]};
test('sequence interleaves actual pen-up and pen-down moves including return',()=>{
  const t=sequence(plan);
  assert.deepEqual(t.moves.map(m=>[m.kind,m.path]),[['up',1],['down',1],['up',2],['down',2],['up',null]]);
  assert.equal(t.moves[2].length,Math.hypot(40,40));
  assert.equal(frame(t,0).visible.length,0);
  assert.deepEqual(frame(t,t.total).point,[0,0]);
  assert.equal(frame(t,t.total).visible.length,5);
  assert.equal(frame(t,t.total).complete,true);
});
test('scrubbing draws only completed distance and locates tool on the active segment',()=>{
  const t=sequence(plan), f=frame(t,t.moves[1].start+10);
  assert.deepEqual(f.point,[20,10]);
  assert.equal(f.move.kind,'down'); assert.equal(f.move.path,1);
  assert.deepEqual(f.visible.at(-1).points,[[10,10],[20,10]]);
  const travel=frame(t,t.moves[2].start+t.moves[2].length/2);
  assert.deepEqual(travel.point,[50,30]); assert.equal(travel.move.kind,'up');
  assert.deepEqual(frame(t,0).point,[0,0]); // scrub backwards without mutating job
  assert.deepEqual(plan.paths[0],[[10,10],[30,10]]);
});
test('zero-length travel and polyline corners do not create NaN or spurious moves',()=>{
  assert.deepEqual(portion([[0,0],[0,0],[10,0],[10,10]],15),[[0,0],[0,0],[10,0],[10,5]]);
  const t=sequence({paths:[[[0,0],[10,0],[0,0]]],travel:[[[0,0],[0,0]],[[0,0],[0,0]]]});
  assert.equal(t.moves.length,1); assert.equal(t.total,20);
  assert.deepEqual(frame(t,15).point,[5,0]);
});
