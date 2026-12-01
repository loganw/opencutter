# SPDX-License-Identifier: GPL-3.0-or-later
import math
import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from preview import prepare, source_design
FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures'

def body(**kwargs):
    return {'svg': (FIXTURES/'travel.svg').read_text(), **kwargs}

def test_exact_two_stroke_machine_paths():
    p = prepare(body())
    assert p['paths'] == [[[10,10],[30,10]], [[70,50],[90,50]]]
    assert p['page'] == [100,70]
    assert p['bbox'] == pytest.approx((10,10,80,40), abs=.0001)
    assert p['open'] == 2 and p['closed'] == 0 and p['drawLength'] == 40
    assert math.dist(*p['travel'][1]) == pytest.approx(math.sqrt(3200))
    assert p['testEligible']
    commands = b''.join(bytes(w) for s in p['steps'] for w in s['writes']).split(b'\x03')
    draws = [c for c in commands if c.startswith(b'D')]
    assert draws == [b'D200,600', b'D1000,1800']
    assert b'M1000,1400' in commands
    assert all(len(w) <= 20 for s in p['steps'] for w in s['writes'])

def test_locked_scaling_fit_center_and_gate():
    p = prepare(body(scale=2, paperWidth=200, paperHeight=140))
    assert p['bbox'][2:] == pytest.approx((160,80), abs=.0001)
    assert not p['testEligible'] and p['steps'] == []
    p = prepare(body(action='fit'))
    assert p['error'] is None
    assert p['bbox'][2]/p['bbox'][3] == pytest.approx(2)
    p = prepare(body(action='center'))
    assert p['x'] == pytest.approx((p['boundary'][0]+p['boundary'][2]-80)/2, abs=.0001)

def test_strict_bounds_before_and_after_rounding():
    for x in [0, .4499, 21, -1]:
        p = prepare(body(x=x))
        assert p['error'] and not p['testEligible'] and not p['steps']
    assert prepare(body(x=.45))['error'] is None

def test_nonfinite_and_invalid_inputs():
    for kwargs in [dict(scale=float('nan')), dict(scale=0), dict(x=float('inf')), dict(paperWidth=382), dict(mode='laser')]:
        with pytest.raises(ValueError): prepare(body(**kwargs))

def test_unitless_page_has_automatic_size_and_optional_override():
    s = body()['svg'].replace('100mm', '100').replace('70mm','70')
    assert prepare({'svg':s})['page'] == [100,70]
    p = prepare({'svg':s, 'pageWidth':100})
    assert p['page'] == [100,70] and p['drawLength'] == 40
    p = prepare({'svg':s, 'pageWidth':200, 'paperWidth':200, 'paperHeight':140})
    assert p['page'] == [200,140] and p['drawLength'] == 80

def test_unsupported_effects_fail_closed():
    source = body()['svg']
    for attr in ['clip-path="url(#clip)"', 'mask="url(#mask)"', 'style="filter:blur(2px)"']:
        with pytest.raises(ValueError): prepare({'svg':source.replace('<path ', f'<path {attr} ', 1)})
    for tag in ['image', 'text', 'script', 'use', 'style', 'foreignObject']:
        with pytest.raises(ValueError): prepare({'svg':source.replace('</svg>', f'<{tag}/></svg>')})
    with pytest.raises(ValueError, match='background'):
        prepare({'svg':source.replace('</svg>', '<rect width="100" height="70" fill="black"/></svg>')})

def test_pen_centerlines_and_vinyl_closed_outlines():
    with pytest.raises(ValueError, match='closed'): prepare(body(mode='vinyl'))
    p = prepare({'svg':(FIXTURES/'vinyl.svg').read_text(), 'mode':'vinyl'})
    assert p['closed'] == 2 and p['open'] == 0 and not p['testEligible']
    assert p['drawLength'] > 112  # upstream blade overlap is part of preview
    assert p['steps'] == []

def wrapped(**kwargs):
    return {'svg': (FIXTURES/'page-wrappers.svg').read_text(), 'pageWidth':110,
            'paperWidth':110, 'paperHeight':70, **kwargs}

def test_page_clip_white_mask_background_and_mixed_paths():
    p = prepare(wrapped())
    assert (p['open'],p['closed']) == (2,2)
    assert p['page'] == [110,70]
    assert p['paths'][:2] == [[[10,10],[30,10]], [[70,50],[90,50]]]
    assert len(p['notices']) == 3
    assert not p['testEligible'] and p['steps'] == []
    assert p['sourceBbox'] == pytest.approx((10,10,80,40),abs=.0001)
    assert prepare(wrapped(pageWidth=''))['page'] == [110,70]

@pytest.mark.parametrize('old,new', [
    ('M10 10H30', 'M-1 10H30'),  # actual geometry is clipped
    ('stroke="white"','stroke="white" stroke-width="30"'),  # stroke envelope is clipped
    ('<rect width="110"', '<rect width="109"'),
    ('fill="white"/>\n    </mask>', 'fill="black"/>\n    </mask>'),
    ('style="mask-type:luminance"', 'style="mask-type:luminance;opacity:0.5"'),
    ('maskUnits="userSpaceOnUse"', 'maskUnits="objectBoundingBox"'),
    ('<g mask=', '<g transform="translate(1 0)" mask='),
    ('<g mask=', '<g stroke-dasharray="2 3" mask='),
    ('width="110" height="70">\n      <path', 'width="109" height="70">\n      <path'),
])
def test_effects_cannot_reveal_hidden_geometry(old,new):
    b=wrapped(); assert old in b['svg']; b['svg']=b['svg'].replace(old,new)
    with pytest.raises(ValueError): prepare(b)

def test_mask_inherits_opacity_and_no_hidden_paths_are_drawn():
    b=wrapped(); b['svg']=b['svg'].replace('fill="none">','fill="none" fill-opacity="0.5">',1)
    with pytest.raises(ValueError,match='opaque'): prepare(b)
    s=body()['svg'].replace('</svg>', '<g opacity="0"><path d="M1 1H99" stroke="black"/></g><path d="M2 2H98" fill="none" stroke="transparent"/></svg>')
    assert prepare({'svg':s})['paths']==prepare(body())['paths']

def test_inline_paint_and_inherited_strokes_keep_centerlines():
    s='<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="70mm" viewBox="0 0 100 70"><g style="fill:none;stroke:white;stroke-width:8;stroke-linejoin:round"><polyline points="10,10 30,10 30,30"/></g></svg>'
    p=prepare({'svg':s})
    assert p['paths']==[[[10,10],[30,10],[30,30]]]
    assert p['open']==1 and p['closed']==0


def test_filled_subpaths_follow_perimeter_including_implicit_close():
    s='<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="70mm" viewBox="0 0 100 70"><path d="M10 10H30V30H10" fill="white"/></svg>'
    p=prepare({'svg':s})
    assert p['paths']==[[[10,10],[30,10],[30,30],[10,30],[10,10]]]
    assert p['closed']==1 and p['drawLength']==80
    assert 'outlines' in p['notices'][0]


def test_background_detection_is_rectangular_and_leading_only():
    s=body()['svg'].replace('<path d="M10', '<path d="M0 0L100 70L0 70Z" fill="black"/><path d="M10',1)
    p=prepare({'svg':s})
    assert p['closed']==1 and p['open']==2 and p['notices']
    assert not any('background' in n for n in p['notices'])


def test_import_defaults_paper_and_places_without_user_steps():
    p = prepare(wrapped(pageWidth='', action='import', autoPaper=True))
    assert p['page'] == p['paper'] == [110,70]
    assert p['error'] is None and p['scale'] == 1
    # A manual sheet choice wins; large artwork fits proportionally and reports it.
    p = prepare(wrapped(pageWidth='', action='import', autoPaper=False, paperWidth=40, paperHeight=30))
    assert p['paper'] == [40,30] and p['error'] is None and p['scale'] < 1
    assert any('Fit to paper automatically' in n for n in p['notices'])
    assert not p['testEligible'] and not p['steps']


def test_px_and_viewbox_only_automatic_sizes():
    source = body()['svg']
    p = prepare({'svg':source.replace('100mm','100px').replace('70mm','70px')})
    assert p['page'] == pytest.approx([100*25.4/96,70*25.4/96])
    p = prepare({'svg':source.replace(' width="100mm" height="70mm"','')})
    assert p['page'] == [100,70]


def test_travel_optimizer_preserves_ink_and_builds_same_order(monkeypatch):
    import preview
    from collections import Counter
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="70mm" viewBox="0 0 100 70"><path d="M80 50H90 M20 10H10 M70 40H60 M25 20H35V30H25Z" fill="none" stroke="black"/></svg>'
    original = prepare({'svg':svg})
    built = []
    real_build = preview.build_plan
    def capture(spec):
        built.append([[[b/20,a/20] for a,b in contour] for contour in preview.cutter_contours(spec.groups[0],preview.PROFILE)])
        return real_build(spec)
    monkeypatch.setattr(preview,'build_plan',capture)
    optimized = prepare({'svg':svg,'optimize':True})
    canonical = lambda path:min(tuple(map(tuple,path)),tuple(map(tuple,reversed(path))))
    assert Counter(map(canonical,original['paths'])) == Counter(map(canonical,optimized['paths']))
    assert optimized['paths'] == built[-1]
    assert original['paths'][-1] in optimized['paths']  # closed seam and direction retained
    assert optimized['drawLength'] == pytest.approx(original['drawLength'])
    assert optimized['travelLength'] < original['travelLength']
    assert optimized['optimization']['saved'] == pytest.approx(original['travelLength']-optimized['travelLength'])
    assert optimized['optimization']['applied']
    assert not optimized['testEligible'] and not optimized['steps']
    assert prepare({'svg':svg})['paths'] == original['paths']  # reversible option


def test_optimization_never_worsens_route_or_changes_cut_order():
    import random
    from routing import travel_length
    rng=random.Random(3)
    for _ in range(12):
        d=' '.join(f'M{rng.randint(5,90)} {rng.randint(5,60)}h2' for _ in range(12))
        svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="70mm" viewBox="0 0 100 70"><path d="{d}" fill="none" stroke="black"/></svg>'
        a,b=prepare({'svg':svg}),prepare({'svg':svg,'optimize':True})
        assert travel_length(b['paths']) <= travel_length(a['paths'])
    assert not prepare(body(optimize=True))['testEligible']
    b={'svg':(FIXTURES/'vinyl.svg').read_text(),'mode':'vinyl'}
    assert prepare({**b,'optimize':True})['paths'] == prepare(b)['paths']
