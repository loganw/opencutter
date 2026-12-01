// SPDX-License-Identifier: GPL-3.0-or-later
// A distance-based sequence of the same quantized paths used by the job builder.
const distance = (a,b) => Math.hypot(b[0]-a[0], b[1]-a[1]);
export function sequence(plan) {
  let total = 0;
  const moves = [];
  function add(points, kind, path) {
    const length = points.slice(1).reduce((sum,p,i)=>sum+distance(points[i],p),0);
    if (!length) return;
    moves.push({points,kind,path,start:total,end:total+length,length}); total += length;
  }
  plan.paths.forEach((points,i)=>{add(plan.travel[i],'up',i+1);add(points,'down',i+1);});
  add(plan.travel.at(-1),'up',null);
  return {moves,total};
}
export function portion(points, length) {
  const result = [points[0]];
  for (let i=1;i<points.length;i++) {
    const a=points[i-1], b=points[i], segment=distance(a,b);
    if (length >= segment) {result.push(b);length-=segment;}
    else {const t=segment ? Math.max(0,length)/segment : 0;result.push([a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t]);break;}
  }
  return result;
}
export function frame(timeline, position) {
  position = Math.max(0,Math.min(timeline.total,position));
  const complete = position >= timeline.total;
  const active = timeline.moves.findIndex(move=>position < move.end);
  const visible = timeline.moves.filter(move=>position>move.start).map(move=>({...move,
    points: position>=move.end ? move.points : portion(move.points,position-move.start)}));
  const point = visible.length ? visible.at(-1).points.at(-1) : [0,0];
  return {visible,point,complete,active,move:timeline.moves[active]};
}
