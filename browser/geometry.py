# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared planar operations on already-flattened plot paths, in millimetres."""
from dataclasses import dataclass, replace
import math

from shapely.geometry import LineString, Point, GeometryCollection
from shapely.ops import unary_union, polygonize
from opencutter.svg.importer import DesignPath, Design


@dataclass
class PlotPath(DesignPath):
    object_id: str = ''
    layer_id: str = 'artwork'
    fill_rule: str = 'nonzero'
    opaque_fill: bool = False
    occlusion: object = None


def design_with(paths, original):
    if not paths:
        raise ValueError('No paths remain with these Advanced options. Select a layer/color or turn cleanup off.')
    xs, ys = zip(*(point for path in paths for point in path.points))
    return Design(paths,(min(xs),min(ys),max(xs)-min(xs),max(ys)-min(ys)),original.warnings,original.source_name)


def length(paths):
    return sum(math.dist(a,b) for p in paths for a,b in zip(p.points,p.points[1:]))


def fill_area(paths, rule='nonzero'):
    """Polygonize compound paths and honor SVG winding/even-odd holes."""
    rings=[list(p.points) for p in paths if len(set(map(tuple,p.points)))>=3]
    rings=[r if r[0]==r[-1] else r+[r[0]] for r in rings]
    if not rings:return GeometryCollection()
    if rule not in ('nonzero','evenodd'):raise ValueError('Unsupported SVG fill rule.')
    edges=unary_union([LineString(r) for r in rings])
    cells=list(polygonize(edges))
    if len(cells)>5000:raise ValueError('Filled geometry is too complex for Advanced processing.')
    def winding(point, ring):
        x,y=point.x,point.y; count=0
        for (ax,ay),(bx,by) in zip(ring,ring[1:]):
            cross=(bx-ax)*(y-ay)-(x-ax)*(by-ay)
            if ay<=y<by and cross>0:count+=1
            elif by<=y<ay and cross<0:count-=1
        return count
    kept=[]
    for cell in cells:
        p=cell.representative_point();w=sum(winding(p,r) for r in rings)
        if (w%2 if rule=='evenodd' else w!=0):kept.append(cell)
    return unary_union(kept)


def linear_parts(geometry):
    if geometry.geom_type=='LineString':return [geometry] if geometry.length>1e-9 else []
    if hasattr(geometry,'geoms'):return [line for g in geometry.geoms for line in linear_parts(g)]
    return []


def trim_path(path, area, keep_inside=True):
    """Clip segmentwise to preserve traversal, repeated segments and original direction."""
    pieces=[];current=[]
    for a,b in zip(path.points,path.points[1:]):
        if a==b:continue
        segment=LineString([a,b])
        cut=segment.intersection(area) if keep_inside else segment.difference(area)
        fragments=[]
        for line in linear_parts(cut):
            coords=list(line.coords)
            if segment.project(Point(coords[0])) > segment.project(Point(coords[-1])):coords.reverse()
            fragments.append((segment.project(Point(coords[0])),coords))
        fragments.sort(key=lambda item:item[0])
        for _,coords in fragments:
            if current and math.dist(current[-1],coords[0])<1e-8:current.extend(coords[1:])
            else:
                if len(current)>1:pieces.append(current)
                current=coords
        if not fragments or math.dist(fragments[-1][1][-1],b)>1e-8:
            if len(current)>1:pieces.append(current)
            current=[]
    if len(current)>1:pieces.append(current)
    return [replace(path,points=points,closed=len(points)>2 and points[0]==points[-1]) for points in pieces]


def scope(path):
    return (getattr(path,'layer_id','artwork'),path.stroke or path.fill or '#000000')


def catalog(paths):
    layers={};colors={}
    for p in paths:
        key,color=scope(p)
        entry=layers.setdefault(key,{'id':key,'name':p.layer or 'Artwork','count':0});entry['count']+=1
        colors[color]=colors.get(color,0)+1
    return {'layers':list(layers.values()),'colors':[{'id':k,'name':k,'count':v} for k,v in colors.items()]}


def select_paths(paths, options):
    layers=options.get('layers');colors=options.get('colors')
    for value in (layers,colors):
        if value is not None and (not isinstance(value,list) or any(not isinstance(x,str) for x in value)):
            raise ValueError('Invalid layer/color selection.')
    return [p for p in paths if (layers is None or scope(p)[0] in layers) and (colors is None or scope(p)[1] in colors)]


def hidden_lines(paths):
    objects=[]
    for path in paths:
        if objects and objects[-1][0].object_id==path.object_id:objects[-1].append(path)
        else:objects.append([path])
    cover=GeometryCollection();result=[]
    for group in reversed(objects):
        kept=[]
        for p in group:
            kept.extend(trim_path(p,cover,False) if not cover.is_empty else [p])
        result.append(kept)
        if group[0].opaque_fill:
            cover=unary_union([cover,group[0].occlusion if group[0].occlusion is not None else fill_area(group,group[0].fill_rule)])
    return [p for group in reversed(result) for p in group]


def duplicates(paths, remove=False):
    seen={};result=[];overlap=0.0;affected=0
    for p in paths:
        key=scope(p);old=seen.get(key,GeometryCollection());line=LineString(p.points)
        unique=unary_union(line)
        shared=max(0,line.length-unique.difference(old).length)
        if shared>1e-8:
            overlap+=shared;affected+=1
        if remove and shared>1e-8:
            if line.length-unique.length>1e-8:
                # Also remove retracing within one path, retaining the first traversal.
                parts=[];visited=old
                for a,b in zip(p.points,p.points[1:]):
                    if a==b:continue
                    for part in trim_path(replace(p,points=[a,b],closed=False),visited,False):
                        if parts and math.dist(parts[-1].points[-1],part.points[0])<1e-8:
                            points=parts[-1].points+part.points[1:]
                            parts[-1]=replace(p,points=points,closed=len(points)>2 and points[0]==points[-1])
                        else:parts.append(part)
                    visited=unary_union([visited,LineString([a,b])])
                result.extend(parts)
            else:result.extend(trim_path(p,old,False))
        else:result.append(p)
        seen[key]=unary_union([old,unique])
    return result,{'overlapMm':overlap,'affectedPaths':affected,'removed':remove}


def join_paths(paths,tolerance):
    """Join only open paths in the same pen scope; closed contours remain intact."""
    result=[];remaining=list(paths);joins=0;bridges=0.0
    while remaining:
        p=remaining.pop(0)
        if p.closed:result.append(p);continue
        points=list(p.points)
        while True:
            choices=[]
            for i,q in enumerate(remaining):
                if q.closed or scope(q)!=scope(p):continue
                for rev in (False,True):
                    endpoint=q.points[-1] if rev else q.points[0]
                    d=math.dist(points[-1],endpoint)
                    if d<=tolerance+1e-9:choices.append((d,i,rev,False))
                    endpoint=q.points[0] if rev else q.points[-1]
                    d=math.dist(points[0],endpoint)
                    if d<=tolerance+1e-9:choices.append((d,i,rev,True))
            if not choices:break
            d,i,rev,prepend=min(choices);q=remaining.pop(i);part=list(reversed(q.points)) if rev else q.points
            if prepend:points=part+(points[1:] if d<1e-9 else points)
            else:points.extend(part[1:] if d<1e-9 else part)
            joins+=1;bridges+=d
            if points[0]==points[-1]:break
        result.append(replace(p,points=points,closed=len(points)>2 and points[0]==points[-1]))
    return result,joins,bridges


def cleanup(paths, options):
    result=list(paths);stats={'beforePaths':len(paths),'beforePoints':sum(len(p.points) for p in paths),'beforeLength':length(paths)}
    active=any(options.get(k) for k in ('detectDuplicates','removeDuplicates','join','simplify','hiddenLines'))
    if active and (len(paths)>2000 or sum(len(p.points) for p in paths)>25000):
        raise ValueError('Advanced cleanup supports up to 2,000 paths / 25,000 points per job.')
    if options.get('hiddenLines'):
        before=length(result);result=hidden_lines(result);stats['hiddenMm']=max(0,before-length(result))
    if options.get('detectDuplicates') or options.get('removeDuplicates'):
        result,stats['duplicates']=duplicates(result,options.get('removeDuplicates') is True)
    if options.get('join'):
        result,stats['joins'],stats['bridgeMm']=join_paths(result,float(options.get('joinTolerance',0)))
    if options.get('simplify'):
        tol=float(options.get('simplifyTolerance',.05));simplified=[]
        for p in result:
            points=list(LineString(p.points).simplify(tol,preserve_topology=True).coords)
            simplified.append(replace(p,points=points,closed=len(points)>2 and points[0]==points[-1]))
        result=simplified
    stats.update({'afterPaths':len(result),'afterPoints':sum(len(p.points) for p in result),'afterLength':length(result)})
    return result,stats
