# SPDX-License-Identifier: GPL-3.0-or-later
"""Conservative normalization of prepared SVG exports, without tracing artwork.

Only provably redundant page clips/white masks are removed. Bounds are checked
on curves (not their flattened approximations), with a conservative stroke envelope.
"""
import copy
import io
import math
import re
import xml.etree.ElementTree as ET

from svgelements import SVG, Shape, Path, Move, Line, Close, Color

SHAPES = {'path', 'line', 'polyline', 'polygon', 'rect', 'circle', 'ellipse'}
DEFINITIONS = {'defs', 'clipPath', 'mask'}
STYLES = {'fill', 'stroke', 'fill-rule', 'clip-rule', 'fill-opacity', 'stroke-opacity',
          'stroke-width', 'stroke-linecap', 'stroke-linejoin', 'stroke-miterlimit',
          'opacity', 'display', 'visibility', 'clip-path', 'mask', 'mask-type', 'color'}


def tag(el):
    return el.tag.split('}')[-1]


def validate(root):
    """Accept presentation styles, never executable content or external references."""
    allowed = SHAPES | DEFINITIONS | {'svg', 'g', 'title', 'desc', 'metadata'}
    for el in root.iter():
        if tag(el) not in allowed:
            raise ValueError(f'{tag(el)} is unsupported. Export text/images/instances as plain paths.')
        if el is not root and tag(el) == 'svg':
            raise ValueError('Nested SVG viewports are unsupported; export plain paths.')
        style = el.attrib.pop('style', '')
        for declaration in style.split(';'):
            if not declaration.strip():
                continue
            key, separator, value = declaration.partition(':')
            key, value = key.strip(), value.strip()
            if not separator or key not in STYLES or not value or '!important' in value:
                raise ValueError('Unsupported SVG style. Export plain presentation attributes.')
            el.set(key, value)
        for key, value in el.attrib.items():
            name = key.split('}')[-1]
            if name in {'filter', 'href', 'vector-effect', 'stroke-dasharray', 'stroke-dashoffset'} or name.startswith('on'):
                raise ValueError(f'{name} is unsupported. Apply effects before exporting plain paths.')
            if ('url(' in value.lower() and name not in {'clip-path', 'mask'}) or name in {'fill', 'stroke'} and value == 'context-fill':
                raise ValueError('Paint servers and external references are unsupported.')


def rectangle(el, box):
    """Exact axis-aligned page rectangle, not just a shape with matching bounds."""
    if el.get('transform'):
        return False
    x, y, w, h = box
    try:
        if tag(el) == 'rect':
            return (all(float(el.get(k, '0')) == v for k, v in zip(('x','y','width','height'), box))
                    and float(el.get('rx', '0')) == 0 and float(el.get('ry', '0')) == 0)
        if tag(el) != 'path':
            return False
        segments = list(Path(el.get('d', '')))
        if sum(isinstance(s, Move) for s in segments) != 1 or not isinstance(segments[-1], Close):
            return False
        edges = [(tuple(s.start), tuple(s.end)) for s in segments if isinstance(s, (Line, Close)) and s.start != s.end]
        if any(not isinstance(s, (Move, Line, Close)) for s in segments) or len(edges) != 4:
            return False
        corners = {(x,y), (x+w,y), (x+w,y+h), (x,y+h)}
        return (set(a for a,b in edges) == corners and set(b for a,b in edges) == corners
                and all(a[0] == b[0] or a[1] == b[1] for a,b in edges))
    except (ValueError, TypeError, IndexError):
        return False


def solid(value):
    try:
        c = Color(value)
        return c if c.value is not None and c.alpha == 255 else None
    except (ValueError, TypeError):
        return None


def normalize(root):
    """Mutate an already validated tree; return visible import notices."""
    notices = []
    try:
        box = [float(v) for v in re.split(r'[ ,]+', root.get('viewBox', '').strip()) if v]
    except ValueError:
        box = []
    valid_box = len(box) == 4 and all(math.isfinite(v) for v in box) and min(box[2:]) > 0
    parents = {child: parent for parent in root.iter() for child in parent}
    definitions = {}
    for el in root.iter():
        ident = el.get('id')
        if ident:
            if ident in definitions:
                raise ValueError('Duplicate SVG IDs are unsupported.')
            definitions[ident] = el
    effects = [(el, key, el.get(key)) for el in root.iter() for key in ('clip-path', 'mask') if el.get(key, 'none') != 'none']
    if effects and (not valid_box or any(el.get('transform') for el in root.iter())):
        raise ValueError('Transformed clips/masks require a plain-path export.')
    for el, key, reference in effects:
        match = re.fullmatch(r'url\(\s*#([\w.:-]+)\s*\)', reference)
        definition = definitions.get(match[1]) if match else None
        expected = 'clipPath' if key == 'clip-path' else 'mask'
        if definition is None or tag(definition) != expected:
            raise ValueError(f'{key} has an unresolved or unsupported reference.')
        children = list(definition)
        if len(children) != 1 or not rectangle(children[0], box):
            raise ValueError(f'{key} must be a full-page rectangle that hides no artwork. Apply this effect before exporting.')
        child = children[0]
        if any(node.get(k) is not None for node in (definition, child) for k in ('clip-path','mask','display','visibility','transform')):
            raise ValueError(f'{key} contains unsupported nested effects or visibility.')
        if key == 'clip-path':
            if definition.get('clipPathUnits', 'userSpaceOnUse') != 'userSpaceOnUse':
                raise ValueError('clip-path must use page coordinates.')
        else:
            chain = [child]
            while chain[-1] in parents:
                chain.append(parents[chain[-1]])
            inherited = {}
            opacity = 1
            for ancestor in reversed(chain):
                inherited.update(ancestor.attrib)
                opacity *= float(ancestor.get('opacity', '1'))
            white = solid(inherited.get('fill', 'black'))
            if white is None or (white.red,white.green,white.blue) != (255,255,255):
                raise ValueError('Only an opaque white full-page mask is supported.')
            if opacity != 1 or float(inherited.get('fill-opacity','1')) != 1:
                raise ValueError('Only an opaque white full-page mask is supported.')
            if definition.get('maskUnits', 'objectBoundingBox') != 'userSpaceOnUse' or definition.get('maskContentUnits', 'userSpaceOnUse') != 'userSpaceOnUse':
                raise ValueError('mask must use page coordinates for its region and contents.')
            if not all(float(definition.get(k, 'nan')) == v for k,v in zip(('x','y','width','height'),box)):
                raise ValueError('mask region must match the full page.')
            if inherited.get('stroke', 'none') != 'none':
                raise ValueError('A mask with a stroke requires a plain-path export.')
        el.attrib.pop(key)

    # Definitions, including masks outside <defs>, never become machine geometry.
    for parent in list(root.iter()):
        for child in list(parent):
            if tag(child) in DEFINITIONS | {'metadata','title','desc'}:
                parent.remove(child)

    # Resolve paint/invisibility in document order. Remove only a leading opaque
    # page rectangle, with no stroke. Other full-page contours remain explicit errors.
    first = True
    def walk(el, inherited, transformed=False, hidden=False, opacity=1):
        nonlocal first
        paint = dict(inherited)
        paint.update({k:v for k,v in el.attrib.items() if k in STYLES})
        transformed |= bool(el.get('transform'))
        opacity *= float(el.get('opacity','1'))
        hidden |= el.get('display') == 'none' or opacity == 0
        if tag(el) in SHAPES:
            visible = not hidden and paint.get('visibility') not in {'hidden','collapse'}
            fill = solid(paint.get('fill','black')) if float(paint.get('fill-opacity','1')) > 0 else None
            # Partly transparent paint still describes a visible path.
            has_fill = Color(paint.get('fill','black')).alpha not in {None, 0} and float(paint.get('fill-opacity','1')) > 0
            has_stroke = Color(paint.get('stroke','none')).alpha not in {None, 0} and float(paint.get('stroke-opacity','1')) > 0
            if not visible or not (has_fill or has_stroke):
                el.set('display','none')
                return
            if valid_box and not transformed and rectangle(el,box) and has_fill:
                if first and fill is not None and not has_stroke and opacity == 1 and float(paint.get('fill-opacity','1')) == 1:
                    el.set('display','none')
                    notices.append('Excluded the leading filled page background.')
                else:
                    raise ValueError('A filled page-sized contour is not a removable leading background. Remove it in the source editor.')
            first = False
        for child in el:
            walk(child,paint,transformed,hidden,opacity)
    walk(root,{})

    if effects:
        # Prove all visible geometry stays inside page clips/masks, including stroke
        # joins/caps. Work in viewBox units; disallow absolute/relative shape lengths
        # here because changing the viewport could change their meaning.
        for el in root.iter():
            for key in ('x','y','x1','x2','y1','y2','cx','cy','r','rx','ry','width','height','stroke-width'):
                if (el is not root or key == 'stroke-width') and key in el.attrib:
                    try:
                        if not math.isfinite(float(el.get(key))): raise ValueError()
                    except ValueError:
                        raise ValueError('Clipped geometry must use numeric page coordinates; apply effects before exporting.') from None
        probe = copy.deepcopy(root)
        probe.set('width', str(box[2])); probe.set('height', str(box[3]))
        doc = SVG.parse(io.BytesIO(ET.tostring(probe)), reify=False, ppi=96)
        for shape in doc.elements() if doc is not None else []:
            if not isinstance(shape, Shape) or shape.values.get('visibility') in {'hidden','collapse'}:
                continue
            bounds = shape.bbox()
            if bounds is None:
                continue
            delta = 0
            if shape.stroke is not None and shape.stroke.value is not None and shape.stroke.alpha:
                delta = float(shape.stroke_width)/2
                join = shape.values.get('stroke-linejoin','miter')
                if join not in {'round','bevel'}:
                    delta *= max(1, float(shape.values.get('stroke-miterlimit',4)))
                if shape.values.get('stroke-linecap') == 'square':
                    delta *= math.sqrt(2)
            bounds = [bounds[0]-delta,bounds[1]-delta,bounds[2]+delta,bounds[3]+delta]
            if not all(math.isfinite(v) for v in bounds) or bounds[0] < 0 or bounds[1] < 0 or bounds[2] > box[2] or bounds[3] > box[3]:
                raise ValueError('clip-path or mask may hide geometry or stroke edges. Apply the effect before exporting; hidden paths cannot be sent.')
        notices.append('Verified page clips/masks hide no artwork; their definitions are excluded.')
    return notices
