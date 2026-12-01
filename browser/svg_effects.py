# SPDX-License-Identifier: GPL-3.0-or-later
"""SVG layer metadata and optional vector clip / opaque-mask resolution.

Effects operate on tool centerlines; soft masks/filters are rejected, never ignored.
"""
import copy
import io
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import replace

from svgelements import SVG, Shape, Color, Length
from shapely.geometry import GeometryCollection
from shapely.ops import unary_union
from opencutter.svg.importer import _Collector
from svg_import import SHAPES, DEFINITIONS, STYLES, tag
from geometry import PlotPath, fill_area, trim_path, design_with

NS='{http://www.w3.org/2000/svg}'
INK='{http://www.inkscape.org/namespaces/inkscape}'


def strip_effects(root):
    for node in root.iter():
        node.attrib.pop('clip-path',None);node.attrib.pop('mask',None)


def artwork_copy(node):
    out=copy.deepcopy(node);strip_effects(out)
    for parent in list(out.iter()):
        for child in list(parent):
            if tag(child) in DEFINITIONS | {'title','desc','metadata'}:parent.remove(child)
    return out


def annotate(root):
    """Label each source object for upstream flattening, preserving its real layer."""
    metadata={};layer_counter=0
    def walk(parent,chain,paint,opacity,layer_id,layer_name,effects):
        nonlocal layer_counter
        paint={**paint,**{k:v for k,v in parent.attrib.items() if k in STYLES}}
        opacity*=float(parent.get('opacity','1'))
        if not math.isfinite(opacity) or not 0<=opacity<=1:raise ValueError('Invalid SVG opacity.')
        if tag(parent)=='g' and (parent.get(INK+'groupmode')=='layer' or parent.get('id')):
            layer_counter+=1;layer_id=f'layer-{layer_counter}'
            layer_name=parent.get(INK+'label') or parent.get('id') or f'Layer {layer_counter}'
        effects=effects+[(kind,parent.get(kind),chain+[parent]) for kind in ('clip-path','mask') if parent.get(kind,'none')!='none']
        for child in list(parent):
            if tag(child) in DEFINITIONS:continue
            if tag(child) in SHAPES:
                key=f'object-{len(metadata)}';style={**paint,**{k:v for k,v in child.attrib.items() if k in STYLES}}
                alpha=opacity*float(child.get('opacity','1'))*float(style.get('fill-opacity','1'))
                color=Color(style.get('fill','black'))
                metadata[key]={'layer_id':layer_id,'layer_name':layer_name,'fill_rule':style.get('fill-rule','nonzero'),
                               'opaque_fill':alpha==1 and color.alpha==255 and color.value is not None,
                               'effects':effects+[(kind,child.get(kind),chain+[parent,child]) for kind in ('clip-path','mask') if child.get(kind,'none')!='none']}
                wrapper=ET.Element(NS+'g',{INK+'groupmode':'layer',INK+'label':key})
                index=list(parent).index(child);parent.remove(child);wrapper.append(child);parent.insert(index,wrapper)
            else:walk(child,chain+[parent],paint,opacity,layer_id,layer_name,effects)
    walk(root,[],{},1,'artwork','Artwork',[])
    return metadata


def attach_metadata(design,metadata):
    paths=[]
    for p in design.paths:
        m=metadata.get(p.layer,{})
        paths.append(PlotPath(p.points,p.closed,p.stroke,p.fill,m.get('layer_name','Artwork'),
                              p.layer or '',m.get('layer_id','artwork'),m.get('fill_rule','nonzero'),m.get('opaque_fill',False)))
    design.paths=paths
    return design


class Effects:
    def __init__(self,root,metadata):
        self.root=copy.deepcopy(root)
        self.metadata=metadata
        self.ids={};self.cache={}
        parents={child:parent for parent in root.iter() for child in parent}
        for el in root.iter():
            key=el.get('id')
            if key:
                if key in self.ids:raise ValueError('Duplicate SVG IDs are unsupported.')
                definition=copy.deepcopy(el)
                ancestors=[];ancestor=parents.get(el)
                while ancestor is not None:
                    ancestors.append(ancestor);ancestor=parents.get(ancestor)
                inherited={};opacity=1
                for ancestor in reversed(ancestors):
                    inherited.update({k:v for k,v in ancestor.attrib.items() if k in STYLES and k not in ('clip-path','mask','display','opacity')})
                    opacity*=float(ancestor.get('opacity','1'))
                for k,v in inherited.items():
                    if k not in definition.attrib:definition.set(k,v)
                definition.set('opacity',str(opacity*float(definition.get('opacity','1'))))
                self.ids[key]=definition
        self.vb=[float(x) for x in re.split(r'[ ,]+',root.get('viewBox','').strip()) if x]
        if len(self.vb)!=4:self.vb=[0,0,float(Length(root.get('width','0')).value(ppi=96)),float(Length(root.get('height','0')).value(ppi=96))]

    def document(self,chain):
        attrs={k:v for k,v in self.root.attrib.items() if k in ('width','height','viewBox','preserveAspectRatio')}
        doc=ET.Element(NS+'svg',attrs);current=doc
        for el in chain:
            if el.get('transform'):current=ET.SubElement(current,NS+'g',{'transform':el.get('transform')})
        return doc,current

    def shapes(self,document,mask=False,rule='nonzero'):
        parsed=SVG.parse(io.BytesIO(ET.tostring(document)),reify=False,ppi=96)
        out=[]
        for shape in parsed.elements() if parsed is not None else []:
            if not isinstance(shape,Shape) or shape.values.get('visibility') in ('hidden','collapse'):continue
            found=_Collector();found._add_shape(shape,None)
            if sum(len(p.points) for p in found.paths)>25000:raise ValueError('Effect geometry is too complex.')
            color=shape.fill
            if mask:
                if shape.stroke is not None and shape.stroke.value is not None and shape.stroke.alpha and float(shape.values.get('stroke-opacity',1))>0 and float(shape.stroke_width)>0:
                    raise ValueError('Convert mask strokes to filled outlines before import.')
                fill_opacity=float(shape.values.get('fill-opacity',1))
                if color is None or color.value is None or color.alpha==0 or fill_opacity==0:continue
                if color.alpha!=255 or fill_opacity!=1:raise ValueError('Soft masks are unsupported; use opaque white/black shapes.')
            area=fill_area(found.paths,shape.values.get('fill-rule' if mask else 'clip-rule',rule))
            out.append((area,color))
        return out

    def local_bounds(self,target):
        node=artwork_copy(target);node.attrib.pop('transform',None)
        doc=ET.Element(NS+'svg',{'width':'1000','height':'1000'});doc.append(node)
        parsed=SVG.parse(io.BytesIO(ET.tostring(doc)),reify=False,ppi=96)
        bounds=[el.bbox() for el in parsed.elements() if isinstance(el,Shape)] if parsed is not None else []
        bounds=[b for b in bounds if b is not None]
        if not bounds:raise ValueError('Cannot resolve objectBoundingBox for an empty effect target.')
        x=min(b[0] for b in bounds);y=min(b[1] for b in bounds)
        return x,y,max(b[2] for b in bounds)-x,max(b[3] for b in bounds)-y

    def mapped_parent(self,parent,units,chain):
        if units=='userSpaceOnUse':return parent
        if units!='objectBoundingBox':raise ValueError('Unsupported SVG effect coordinates.')
        x,y,w,h=self.local_bounds(chain[-1])
        if w<=0 or h<=0:raise ValueError('An objectBoundingBox effect needs a nonzero width and height.')
        return ET.SubElement(parent,NS+'g',{'transform':f'translate({x} {y}) scale({w} {h})'})

    def region(self,kind,reference,chain):
        # Element identities in the original chain are stable within this import.
        key=(kind,reference,tuple(id(el) for el in chain))
        if key in self.cache:return self.cache[key]
        match=re.fullmatch(r'url\(\s*#([\w.:-]+)\s*\)',reference)
        definition=self.ids.get(match[1]) if match else None
        expected='clipPath' if kind=='clip-path' else 'mask'
        if definition is None or tag(definition)!=expected:raise ValueError(f'{kind} has an unresolved reference.')
        for el in definition.iter():
            if any(el.get(k,'none')!='none' for k in ('clip-path','mask')):raise ValueError('Nested effects inside a clip/mask definition require a plain-path export.')
            if tag(el) not in SHAPES | {'g','mask','clipPath'}:raise ValueError('Only vector shapes are supported in clips/masks.')
            for k in ('opacity','fill-opacity'):
                if k in el.attrib and float(el.get(k)) not in (0,1):raise ValueError('Soft masks/effects are unsupported; use opaque shapes.')
            if float(el.get('opacity','1'))==0:el.set('display','none')
        doc,parent=self.document(chain)
        units=definition.get('clipPathUnits','userSpaceOnUse') if kind=='clip-path' else definition.get('maskContentUnits','userSpaceOnUse')
        parent=self.mapped_parent(parent,units,chain)
        group=copy.deepcopy(definition);group.tag=NS+'g';group.attrib.pop('id',None)
        if kind=='mask':
            for k in ('x','y','width','height'):group.attrib.pop(k,None)
        parent.append(group)
        areas=self.shapes(doc,mask=kind=='mask')
        if kind=='clip-path':region=unary_union([a for a,c in areas])
        else:
            region=GeometryCollection();mask_type=definition.get('mask-type','luminance')
            if mask_type not in ('alpha','luminance'):raise ValueError('Unsupported mask type.')
            for area,color in areas:
                rgb=(color.red,color.green,color.blue)
                if mask_type=='alpha' or rgb==(255,255,255):region=unary_union([region,area])
                elif rgb==(0,0,0):region=region.difference(area)
                else:raise ValueError('Luminance masks must use opaque white and black; soft/gray masks are unsupported.')
            # The mask region clips its contents independently of maskContentUnits.
            region_doc,parent=self.document(chain);region_units=definition.get('maskUnits','objectBoundingBox')
            parent=self.mapped_parent(parent,region_units,chain)
            attrs={}
            for i,(name,default) in enumerate((('x','-10%'),('y','-10%'),('width','120%'),('height','120%'))):
                value=definition.get(name,default)
                if value.endswith('%'):
                    extent=1 if region_units=='objectBoundingBox' else self.vb[2+i%2]
                    value=str(float(value[:-1])*extent/100)
                attrs[name]=value
            attrs['fill']='black';ET.SubElement(parent,NS+'rect',attrs)
            region=region.intersection(unary_union([a for a,c in self.shapes(region_doc)]))
        self.cache[key]=region
        return region

    def apply(self,design,apply_effects=False,occlusion=False):
        if len(design.paths)>2000 or sum(len(p.points) for p in design.paths)>25000:
            raise ValueError("Advanced effects support up to 2,000 paths / 25,000 points per job.")
        result=[];groups={}
        for p in design.paths:groups.setdefault(p.object_id,[]).append(p)
        for key,paths in groups.items():
            area=fill_area(paths,paths[0].fill_rule) if occlusion and paths[0].opaque_fill else None
            refs=self.metadata[key]['effects'] if apply_effects else []
            for kind,reference,chain in refs:
                region=self.region(kind,reference,chain)
                paths=[part for p in paths for part in trim_path(p,region)]
                if area is not None:area=area.intersection(region)
            result.extend(replace(p,occlusion=area) for p in paths)
        return design_with(result,design)
