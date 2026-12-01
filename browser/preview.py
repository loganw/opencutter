# SPDX-License-Identifier: GPL-3.0-or-later
"""Local, non-actuating layout adapter around OpenCutter's importer and job builder."""
import math
import re
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from dataclasses import replace
from shapely.affinity import affine_transform
import advanced
from geometry import design_with, catalog, select_paths, cleanup, scope
from svg_effects import annotate, attach_metadata, Effects, strip_effects

from opencutter.svg.importer import load_svg, transform
from svg_import import validate, normalize
from routing import nearest_route, travel_length, refine_with_vpype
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

def source_design(source, page_width=None, options=None):
    options = options or advanced.options(None)
    if not isinstance(source, str) or len(source.encode()) > MAX_SOURCE:
        raise ValueError('Choose an SVG smaller than 2 MB.')
    if re.search(r'<!DOCTYPE|<!ENTITY', source, re.I):
        raise ValueError('DTD and entity declarations are unsupported.')
    root = ET.fromstring(source)
    if root.tag != '{http://www.w3.org/2000/svg}svg':
        raise ValueError('Expected a standalone SVG document.')
    validate(root)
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
        if len(vb) != 4 or vb[2] <= 0 or vb[3] <= 0 or not all(math.isfinite(v) for v in vb):
            raise ValueError('Invalid SVG viewBox.')
        if page_width not in (None, ''):
            width = number(page_width, 'SVG page width', .1, 2000)
            units = 'Page width override (aspect locked)'
        else:
            # A print-dialog default, not a claim that unitless SVG has physical units.
            # Explicit px dimensions retain CSS's 96 px/in conversion.
            raw_width = float(w.removesuffix('px')) if re.fullmatch(r'[0-9]+(?:\.[0-9]+)?(?:px)?', w) else vb[2]
            width = raw_width * (25.4/96 if w.endswith('px') else 1)
            units = 'Automatic size: 96 px per inch' if w.endswith('px') else 'Automatic size: unitless dimensions interpreted as mm'
        page = [width, width*vb[3]/vb[2]]
        root.set('width', f'{page[0]}mm')
        root.set('height', f'{page[1]}mm')
    if not all(math.isfinite(v) and 0 < v <= 2000 for v in page):
        raise ValueError('SVG page dimensions must be positive and at most 2000 mm.')
    metadata = annotate(root)
    effects = Effects(root, metadata) if options["applyEffects"] or options["hiddenLines"] else None
    if options["applyEffects"]:
        strip_effects(root)
    notices = normalize(root)
    with tempfile.TemporaryDirectory(prefix='opencutter-svg-') as folder:
        path = Path(folder) / 'input.svg'
        path.write_bytes(ET.tostring(root))
        design = load_svg(path)
    # SVG fills implicitly close each subpath. A pen follows that perimeter;
    # stroked open paths retain their authored endpoints and direction.
    for contour in design.paths:
        if contour.fill and not contour.stroke and not contour.closed:
            if len(contour.points) < 3:
                raise ValueError('A filled path has no drawable area. Add a stroke to draw an open line.')
            contour.points.append(contour.points[0])
            contour.closed = True
    if design.warnings:
        raise ValueError(' '.join(design.warnings))
    design = attach_metadata(design, metadata)
    original_paths = list(design.paths)
    if effects:
        design = effects.apply(design, options["applyEffects"], options["hiddenLines"])
    design.import_info = {"catalog": catalog(original_paths), "original": original_paths}
    if options["applyEffects"]:
        notices.append("Applied vector clips and opaque masks to tool centerlines.")
    return design, page, units, notices

def prepare(body):
    opts = advanced.options(body.get('advanced'))
    design, page, units, notices = source_design(body.get('svg'), body.get('pageWidth'), opts)
    import_info = design.import_info
    design = design_with(select_paths(design.paths, opts), design)
    visible_bounds = design.bbox
    # Keep source placement stable while clipping/filtering/cleanup changes ink bounds.
    design.bbox = design_with(import_info['original'], design).bbox
    mode = body.get('mode', 'pen')
    if mode not in {'pen', 'vinyl'}:
        raise ValueError('Choose Pen or Vinyl.')
    if mode == 'vinyl' and any(opts[k] for k in ('hiddenLines','removeDuplicates','join','simplify','groupPens')):
        raise ValueError('Stroke cleanup and pen grouping are available in Pen mode only.')
    if mode == 'pen' and any(p.fill and not p.stroke for p in design.paths):
        notices.append('Filled shapes are drawn as outlines, without shading or centerline tracing.')
    if mode == 'vinyl' and any(not p.closed for p in design.paths):
        raise ValueError('Vinyl mode requires closed contours. Choose Pen for open centerlines.')
    mat_key = body.get('mat', '15x15')
    mat = next((m for m in PROFILE.mats if m.key == mat_key), None)
    if not mat:
        raise ValueError('Unsupported mat.')
    auto_paper = body.get('action') == 'import' and body.get('autoPaper') is True
    default_paper = [v*min(1, mat.size_mm[0]/page[0], mat.size_mm[1]/page[1]) for v in page]
    pw = number(default_paper[0] if auto_paper else body.get('paperWidth', 100), 'Paper width', 1, mat.size_mm[0])
    ph = number(default_paper[1] if auto_paper else body.get('paperHeight', 70), 'Paper height', 1, mat.size_mm[1])
    a0, b0, a1, b1 = mat.area_su
    boundary = [b0/20, a0/20, min(pw, b1/20), min(ph, a1/20)]
    x0, y0, w, h = design.bbox
    vx, vy, vw, vh = visible_bounds
    scale = number(body.get('scale', 1), 'Scale', .0001, 1000)
    action = body.get('action', 'place')
    # Import preserves original placement when it fits. Otherwise center at original
    # scale, shrinking only when necessary. Manual placement retains strict errors.
    if action == 'import':
        scale = 1
        if not (boundary[0] <= vx and boundary[1] <= vy and vx+vw <= boundary[2] and vy+vh <= boundary[3]):
            action = 'center' if vw <= boundary[2]-boundary[0] and vh <= boundary[3]-boundary[1] else 'fit'
    if action == 'fit':
        ratios = [(boundary[2]-boundary[0]-2)/vw] if vw else []
        if vh:
            ratios.append((boundary[3]-boundary[1]-2)/vh)
        scale = min(ratios)
        if scale <= 0:
            raise ValueError('Paper is too small for the printable boundary.')
    x = number(x0 if body.get('action') == 'import' else body.get('x', x0), 'X', -2000, 2000)
    y = number(y0 if body.get('action') == 'import' else body.get('y', y0), 'Y', -2000, 2000)
    if action in {'fit', 'center'}:
        x = (boundary[0]+boundary[2]-vw*scale)/2-(vx-x0)*scale
        y = (boundary[1]+boundary[3]-vh*scale)/2-(vy-y0)*scale
    if body.get('action') == 'import' and action in {'center', 'fit'}:
        notices.append('Centered automatically.' if action == 'center' else f'Fit to paper automatically ({scale*100:.1f}% scale).')
    placed = transform(design, dx=x-x0, dy=y-y0, scale=scale)
    comparison = [[(scale*(px-x0)+x, scale*(py-y0)+y) for px,py in p.points]
                  for p in select_paths(import_info['original'], opts)]
    placed.paths = [replace(p, occlusion=affine_transform(p.occlusion,[scale,0,0,scale,x-scale*x0,y-scale*y0]))
                    if p.occlusion is not None else p for p in placed.paths]
    clean_paths, clean_stats = cleanup(placed.paths, opts)
    placed = design_with(advanced.arrange(clean_paths,opts), placed)
    settings = ToolSettings(1, 7 if mode == 'pen' else 1, 1, 1 if mode == 'pen' else 5,
                            1, 0 if mode == 'pen' else 18, False, (0, 0), None, 1)
    original_points = [p.points for p in placed.paths]
    def machine_paths(points):
        group = CutGroup(settings, points)
        return [[[b/20, a/20] for a,b in path] for path in cutter_contours(group, PROFILE)]
    paths = machine_paths(original_points)
    before = travel_length(paths)
    routed_points = original_points
    optimize = body.get('optimize') is True
    applied = False
    method, refinement = 'source', 'off'
    greedy_length = before
    if optimize and mode == 'pen':
        if len(original_points) > 2000:
            refinement = 'skipped'
            notices.append('Travel optimization supports up to 2,000 paths; kept source order.')
        else:
            path_batches = advanced.batches(placed.paths)
            def greedy(points):
                return [list(reversed(points[i])) if reverse else points[i] for i,reverse in nearest_route(points)]
            candidate = [points for batch in path_batches for points in greedy([p.points for p in batch])]
            candidate_paths = machine_paths(candidate)
            if travel_length(candidate_paths) < before - 1e-9:
                routed_points, paths, applied, method = candidate, candidate_paths, True, 'nearest'
            greedy_length = travel_length(paths)
            candidate = []; offset = 0; refinement = 'complete'
            # Bound subprocess work across many small pen passes, not five seconds per pass.
            import time
            deadline = time.monotonic()+5
            for batch in path_batches:
                points = routed_points[offset:offset+len(batch)]; offset += len(batch)
                if time.monotonic() > deadline:
                    refined, status, warning = points, 'timeout', 'vpype reached its job time limit; kept the existing route for remaining pen passes.'
                else:
                    refined, status, warning = refine_with_vpype(points, machine_paths(points))
                candidate.extend(refined)
                if status != 'complete':refinement = status
                if warning and warning not in notices:notices.append(warning)
            candidate_paths = machine_paths(candidate)
            if travel_length(candidate_paths) < greedy_length - 1e-9:
                routed_points, paths, applied, method = candidate, candidate_paths, True, 'vpype'
    elif optimize:
        notices.append('Travel optimization is currently available for pen jobs only; kept cut order.')
    after = travel_length(paths)
    optimization = {'enabled': optimize and mode == 'pen', 'applied': applied,
                    'before': before, 'after': after, 'saved': before-after,
                    'method': method, 'refinement': refinement,
                    'greedy': greedy_length, 'refinementSaved': greedy_length-after,
                    'percent': (before-after)*100/before if before else 0}
    group = CutGroup(settings, routed_points)
    spec = JobSpec(mat_key, (0, 0, pw, ph), [group], preview_outline=False, machine=PROFILE.id)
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
    eligible = not advanced.changed(opts) and not optimize and mode == 'pen' and paths == TEST_PATHS and mat_key == '15x15' and not error
    passes = []; offset = 0
    for batch in advanced.batches(placed.paths):
        count = len(machine_paths([p.points for p in batch]))
        if count:
            passes.append({'layer':batch[0].layer, 'color':scope(batch[0])[1], 'start':offset+1, 'end':offset+count})
            offset += count
    estimate = advanced.timing(opts, length(paths), length(travel),len(paths),passes)
    return {'advanced': {'catalog':import_info['catalog'], 'cleanup':clean_stats, 'passes':passes, 'timing':estimate, 'liftCycles':len(paths)},
            'originalPaths':comparison, 'paths': paths, 'travel': travel, 'bbox': placed.bbox, 'sourceBbox': design.bbox,
            'page': page, 'units': units, 'notices': notices, 'scale': scale, 'x': x, 'y': y,
            'paper': [pw, ph], 'mat': list(mat.size_mm), 'boundary': boundary,
            'closed': sum(p.closed for p in placed.paths), 'open': sum(not p.closed for p in placed.paths),
            'optimization': optimization, 'drawLength': length(paths), 'travelLength': length(travel), 'error': error,
            'testEligible': eligible, 'steps': steps if eligible else [],
            'expectedUnits': list(mat.expected_u), 'mode': mode}
