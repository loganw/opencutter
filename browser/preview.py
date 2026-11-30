# SPDX-License-Identifier: GPL-3.0-or-later
"""Local, non-actuating layout adapter around OpenCutter's importer and job builder."""
import math
import re
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from opencutter.svg.importer import load_svg, transform
from opencutter.job.spec import CutGroup, JobSpec, ToolSettings
from opencutter.job.plan import build_plan
from opencutter.job.builder import cutter_contours, chunk
from opencutter.machines.cameo4_plus_pro import CAMEO4_PLUS

PROFILE = CAMEO4_PLUS
MAX_SOURCE = 2_000_000
TEST_PATHS = [[[10, 10], [30, 10]], [[70, 50], [90, 50]]]

def number(value, label, low=0, high=1000):
    if isinstance(value, bool):
        raise ValueError(f'{label} must be a number')
    value = float(value)
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'{label} must be between {low} and {high}')
    return value

def source_design(source, page_width=None):
    if not isinstance(source, str) or len(source.encode()) > MAX_SOURCE:
        raise ValueError('Choose an SVG smaller than 2 MB.')
    if re.search(r'<!DOCTYPE|<!ENTITY', source, re.I):
        raise ValueError('DTD and entity declarations are unsupported.')
    root = ET.fromstring(source)
    if root.tag != '{http://www.w3.org/2000/svg}svg':
        raise ValueError('Expected a standalone SVG document.')
    allowed = {'svg', 'g', 'path', 'line', 'polyline', 'polygon', 'rect', 'circle', 'ellipse',
               'title', 'desc', 'metadata'}
    # Fail closed, including effects hidden in unused definitions. Clean export is intentional.
    for element in root.iter():
        tag = element.tag.split('}')[-1]
        if tag not in allowed and not any(element is item for meta in root if meta.tag.endswith('metadata') for item in meta.iter()):
            raise ValueError(f'{tag} is unsupported. Export plain paths without clips, masks, text, images or CSS.')
        for key, value in element.attrib.items():
            name = key.split('}')[-1]
            if name in {'clip-path', 'mask', 'filter', 'style', 'href'} or name.startswith('on'):
                raise ValueError(f'{name} is unsupported. Apply effects and remove backgrounds in your source editor, then export plain paths.')
        if element is not root and tag == 'svg':
            raise ValueError('Nested SVG viewports are unsupported; export plain paths.')
    w, h = root.get('width', ''), root.get('height', '')
    match_w = re.fullmatch(r'([0-9]+(?:\.[0-9]+)?)(mm|cm|in|pt|pc)', w)
    match_h = re.fullmatch(r'([0-9]+(?:\.[0-9]+)?)(mm|cm|in|pt|pc)', h)
    factor = {'mm': 1, 'cm': 10, 'in': 25.4, 'pt': 25.4/72, 'pc': 25.4/6}
    vb = [float(x) for x in re.split(r'[ ,]+', root.get('viewBox', '').strip()) if x]
    if match_w and match_h:
        page = [float(match_w[1])*factor[match_w[2]], float(match_h[1])*factor[match_h[2]]]
        units = 'Physical SVG units'
    else:
        if len(vb) != 4:
            try:
                vb = [0, 0, float(w.removesuffix('px')), float(h.removesuffix('px'))]
            except ValueError:
                raise ValueError('Specify a viewBox and physical page width for this SVG.') from None
            root.set('viewBox', ' '.join(map(str, vb)))
        if not page_width:
            raise ValueError('SVG has unitless/px dimensions. Enter its intended page width in mm explicitly.')
        width = number(page_width, 'SVG page width', .1, 2000)
        if len(vb) != 4 or vb[2] <= 0 or vb[3] <= 0 or not all(math.isfinite(v) for v in vb):
            raise ValueError('Invalid SVG viewBox.')
        page = [width, width*vb[3]/vb[2]]
        root.set('width', f'{page[0]}mm')
        root.set('height', f'{page[1]}mm')
        units = 'Explicit physical page width (aspect locked)'
    if not all(math.isfinite(v) and 0 < v <= 2000 for v in page):
        raise ValueError('SVG page dimensions must be positive and at most 2000 mm.')
    with tempfile.TemporaryDirectory(prefix='opencutter-svg-') as folder:
        path = Path(folder) / 'input.svg'
        path.write_bytes(ET.tostring(root))
        design = load_svg(path)
    if design.warnings:
        raise ValueError(' '.join(design.warnings))
    # A filled page-sized contour is ambiguous (background vs wanted outline). Refuse rather
    # than silently removing it or sending it. User must remove it in the source editor.
    for p in design.paths:
        xs, ys = zip(*p.points)
        if p.fill and min(xs) <= .01 and min(ys) <= .01 and max(xs) >= page[0]-.01 and max(ys) >= page[1]-.01:
            raise ValueError('Filled full-page background detected. Remove it in the source editor before exporting.')
    return design, page, units

def prepare(body):
    design, page, units = source_design(body.get('svg'), body.get('pageWidth'))
    mode = body.get('mode', 'pen')
    if mode not in {'pen', 'vinyl'}:
        raise ValueError('Choose Pen or Vinyl.')
    if mode == 'pen' and any(p.stroke is None for p in design.paths):
        raise ValueError('Pen input must contain explicit strokes. Export centerlines with fill="none" and a stroke.')
    if mode == 'vinyl' and any(not p.closed for p in design.paths):
        raise ValueError('Vinyl mode requires closed contours. Choose Pen for open centerlines.')
    mat_key = body.get('mat', '15x15')
    mat = next((m for m in PROFILE.mats if m.key == mat_key), None)
    if not mat:
        raise ValueError('Unsupported mat.')
    pw = number(body.get('paperWidth', 100), 'Paper width', 1, mat.size_mm[0])
    ph = number(body.get('paperHeight', 70), 'Paper height', 1, mat.size_mm[1])
    a0, b0, a1, b1 = mat.area_su
    boundary = [b0/20, a0/20, min(pw, b1/20), min(ph, a1/20)]
    x0, y0, w, h = design.bbox
    scale = number(body.get('scale', 1), 'Scale', .0001, 1000)
    action = body.get('action', 'place')
    if action == 'fit':
        ratios = [(boundary[2]-boundary[0]-2)/w] if w else []
        if h:
            ratios.append((boundary[3]-boundary[1]-2)/h)
        scale = min(ratios)
        if scale <= 0:
            raise ValueError('Paper is too small for the printable boundary.')
    x = number(body.get('x', x0), 'X', -2000, 2000)
    y = number(body.get('y', y0), 'Y', -2000, 2000)
    if action in {'fit', 'center'}:
        x = (boundary[0]+boundary[2]-w*scale)/2
        y = (boundary[1]+boundary[3]-h*scale)/2
    placed = transform(design, dx=x-x0, dy=y-y0, scale=scale)
    settings = ToolSettings(1, 7 if mode == 'pen' else 1, 1, 1 if mode == 'pen' else 5,
                            1, 0 if mode == 'pen' else 18, False, (0, 0), None, 1)
    group = CutGroup(settings, [p.points for p in placed.paths])
    spec = JobSpec(mat_key, (0, 0, pw, ph), [group], preview_outline=False, machine=PROFILE.id)
    contours = cutter_contours(group, PROFILE)
    paths = [[[b/20, a/20] for a, b in path] for path in contours]
    if not paths:
        raise ValueError('The geometry collapses below the machine resolution (0.05 mm).')
    # Check both original transformed geometry and actual quantized/overlapped paths, with no
    # upstream media tolerance. A tiny out-of-bounds design must not round back into legality.
    all_points = [p for path in paths for p in path] + [p for path in group.paths for p in path]
    in_bounds = all(boundary[0]-1e-9 <= x <= boundary[2]+1e-9 and boundary[1]-1e-9 <= y <= boundary[3]+1e-9 for x, y in all_points)
    error, steps = None, []
    if not in_bounds:
        error = 'Paths exceed the paper or printable boundary. Fit, center, or reduce the size.'
    else:
        plan = build_plan(spec)
        for step in plan.steps:
            commands = [c+b'\x03' for write in step.writes for c in write.split(b'\x03') if c]
            steps.append({'kind': step.kind, 'title': step.title,
                          'writes': [list(c) for c in chunk(commands, limit=20)]})
    travel = []
    previous = [0, 0]
    for path in paths:
        travel.append([previous, path[0]])
        previous = path[-1]
    travel.append([previous, [0, 0]])
    length = lambda lines: sum(math.dist(a, b) for line in lines for a, b in zip(line, line[1:]))
    eligible = mode == 'pen' and paths == TEST_PATHS and mat_key == '15x15' and not error
    return {'paths': paths, 'travel': travel, 'bbox': placed.bbox, 'sourceBbox': design.bbox,
            'page': page, 'units': units, 'scale': scale, 'x': x, 'y': y,
            'paper': [pw, ph], 'mat': list(mat.size_mm), 'boundary': boundary,
            'closed': sum(p.closed for p in placed.paths), 'open': sum(not p.closed for p in placed.paths),
            'drawLength': length(paths), 'travelLength': length(travel), 'error': error,
            'testEligible': eligible, 'steps': steps if eligible else [],
            'expectedUnits': list(mat.expected_u), 'mode': mode}
