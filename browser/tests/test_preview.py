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

def test_unitless_page_requires_explicit_size():
    s = body()['svg'].replace('100mm', '100').replace('70mm','70')
    with pytest.raises(ValueError, match='unitless'): prepare({'svg':s})
    p = prepare({'svg':s, 'pageWidth':100})
    assert p['page'] == [100,70] and p['drawLength'] == 40
    p = prepare({'svg':s, 'pageWidth':200, 'paperWidth':200, 'paperHeight':140})
    assert p['page'] == [200,140] and p['drawLength'] == 80

def test_clips_masks_styles_backgrounds_rejected():
    source = body()['svg']
    for attr in ['clip-path="url(#clip)"', 'mask="url(#mask)"', 'style="stroke:black"']:
        with pytest.raises(ValueError): prepare({'svg':source.replace('<path ', f'<path {attr} ', 1)})
    for tag in ['clipPath', 'mask', 'image', 'text', 'script', 'use', 'style', 'foreignObject']:
        with pytest.raises(ValueError): prepare({'svg':source.replace('</svg>', f'<{tag}/></svg>')})
    with pytest.raises(ValueError, match='background'):
        prepare({'svg':source.replace('</svg>', '<rect width="100" height="70" fill="black"/></svg>')})

def test_pen_centerlines_and_vinyl_closed_outlines():
    with pytest.raises(ValueError, match='closed'): prepare(body(mode='vinyl'))
    p = prepare({'svg':(FIXTURES/'vinyl.svg').read_text(), 'mode':'vinyl'})
    assert p['closed'] == 2 and p['open'] == 0 and not p['testEligible']
    assert p['drawLength'] > 112  # upstream blade overlap is part of preview
    assert p['steps'] == []
