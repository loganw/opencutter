# SPDX-License-Identifier: GPL-3.0-or-later
import sys
from pathlib import Path
import math
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from preview import prepare


def svg(content,defs=''):
    return f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" width="100mm" height="70mm" viewBox="0 0 100 70">{defs}{content}</svg>'


def line(d,color='black',extra=''):
    return f'<path d="{d}" fill="none" stroke="{color}" {extra}/>'


def run(source,**opts):return prepare({'svg':source,'advanced':opts})


def test_duplicates_partial_reverse_and_crossings():
    s=svg(line('M10 10H30')+line('M40 10H20')+line('M25 5V15'))
    plain=run(s);detected=run(s,detectDuplicates=True);clean=run(s,removeDuplicates=True)
    assert detected['paths']==plain['paths']
    assert detected['advanced']['cleanup']['duplicates']['overlapMm']==pytest.approx(10)
    assert clean['drawLength']==pytest.approx(40)
    assert clean['paths'][1]==[[40,10],[30,10]]
    assert run(s)['paths']==plain['paths']
    assert not clean['testEligible'] and not clean['steps']


def test_duplicates_never_combine_pen_colors_or_layers():
    s=svg('<g id="first">'+line('M10 10H30')+line('M10 10H30','red')+'</g><g id="second">'+line('M10 10H30')+'</g>')
    p=run(s,removeDuplicates=True)
    assert p['drawLength']==60
    assert p['advanced']['cleanup']['duplicates']['overlapMm']==0
    assert len(p['advanced']['catalog']['layers'])==2


def test_join_exact_gaps_closed_and_scope():
    s=svg(line('M10 10H20')+line('M30 10H20')+line('M30.1 10H40')+line('M40 10H50','red'))
    p=run(s,join=True)
    assert p['open']==3 and p['advanced']['cleanup']['joins']==1
    q=run(s,join=True,joinTolerance=.11)
    assert q['open']==2 and q['advanced']['cleanup']['joins']==2
    assert q['advanced']['cleanup']['bridgeMm']==pytest.approx(.1)
    assert q['drawLength']==pytest.approx(p['drawLength']+.1)
    closed=run(svg(line('M10 10H20V20H10Z')+line('M10 10H5')),join=True)
    assert closed['open']==1 and closed['closed']==1


def test_join_prepend_and_closed_loop():
    p=run(svg(line('M20 10H30')+line('M10 10H20')),join=True)
    assert p['paths']==[[[10,10],[20,10],[30,10]]]
    p=run(svg(line('M10 10H20')+line('M20 10V20H10V10')),join=True)
    assert p['closed']==1 and p['open']==0


def test_simplification_actual_mm_and_comparison():
    s=svg(line('M10 10L20 10.02L30 10'))
    p=run(s,simplify=True,simplifyTolerance=.05)
    assert p['advanced']['cleanup']['beforePoints']==3 and p['advanced']['cleanup']['afterPoints']==2
    assert len(p['originalPaths'][0])==3
    scaled=prepare({'svg':s,'scale':10,'paperWidth':381,'paperHeight':381,'advanced':{'simplify':True,'simplifyTolerance':.05}})
    assert scaled['advanced']['cleanup']['afterPoints']==3


def test_layer_color_selection_order_and_grouping():
    s=svg('<g id="first">'+line('M80 10H90','red')+line('M70 20H80','blue')+line('M60 30H70','red')+'</g><g id="second">'+line('M10 40H20','black')+'</g>')
    p=run(s);c=p['advanced']['catalog'];first,second=[l['id'] for l in c['layers']]
    assert [l['name'] for l in c['layers']]==['first','second']
    assert len(run(s,layers=[first])['paths'])==3
    assert len(run(s,colors=['#ff0000'])['paths'])==2
    q=run(s,layerOrder=[second,first],groupPens=True)
    assert q['paths'][0]==[[10,40],[20,40]]
    assert [p['color'] for p in q['advanced']['passes']]==['#000000','#ff0000','#0000ff']
    with pytest.raises(ValueError,match='No paths remain'):run(s,layers=[])
    # Routing cannot cross source pen passes even if globally much shorter.
    opt=prepare({'svg':s,'optimize':True})
    assert [p['color'] for p in opt['advanced']['passes']]==['#ff0000','#0000ff','#ff0000','#000000']
    assert opt['paths']==p['paths']


def test_time_model_calibration_and_geometry_are_independent():
    s=svg(line('M10 10H30')+line('M70 50H90'))
    p=run(s,estimateTime=True,drawSpeed=20,travelSpeed=50,liftSeconds=.5,setupSeconds=3)
    t=p['advanced']['timing'];expected=40/20+p['travelLength']/50+2*.5+3
    assert t['seconds']==pytest.approx(expected) and t['liftCycles']==2
    q=run(s,estimateTime=True,drawSpeed=20,travelSpeed=50,liftSeconds=.5,setupSeconds=3,timeFactor=2)
    assert q['advanced']['timing']['seconds']==pytest.approx(2*expected)
    assert q['paths']==p['paths']==run(s)['paths']
    assert run(s)['advanced']['timing'] is None


def test_circle_clip_preserves_direction_and_order():
    s=svg(line('M10 30H90',extra='clip-path="url(#c)"'),'<defs><clipPath id="c"><circle cx="50" cy="30" r="20"/></clipPath></defs>')
    with pytest.raises(ValueError):run(s)
    p=run(s,applyEffects=True)
    assert p['paths']==[[[30,30],[70,30]]]
    assert p['drawLength']==40
    assert p['originalPaths'][0][0]==pytest.approx((10,30),abs=.0001)
    assert p['originalPaths'][0][1]==pytest.approx((90,30),abs=.0001)


def test_transformed_group_clip_and_object_bbox():
    defs='<defs><clipPath id="c"><rect x="10" y="5" width="20" height="20"/></clipPath></defs>'
    p=run(svg('<g transform="translate(10 10) scale(2)" clip-path="url(#c)">'+line('M0 10H40')+'</g>',defs),applyEffects=True)
    assert p['paths']==[[[30,30],[70,30]]]
    defs='<defs><clipPath id="c" clipPathUnits="objectBoundingBox"><rect x=".25" y="0" width=".5" height="1"/></clipPath></defs>'
    p=run(svg(line('M10 10L90 50',extra='clip-path="url(#c)"'),defs),applyEffects=True)
    assert p['paths']==[[[30,20],[70,40]]]


def test_white_black_mask_and_alpha_mask():
    defs='<defs><mask id="m" maskUnits="userSpaceOnUse" x="0" y="0" width="100" height="70"><rect width="100" height="70" fill="white"/><rect x="40" y="0" width="20" height="70" fill="black"/></mask></defs>'
    s=svg(line('M10 30H90',extra='mask="url(#m)"'),defs)
    p=run(s,applyEffects=True)
    assert p['paths']==[[[10,30],[40,30]],[[60,30],[90,30]]]
    alpha=run(s.replace('<mask ','<mask mask-type="alpha" '),applyEffects=True)
    assert alpha['drawLength']==80
    for changed in [s.replace('fill="white"','fill="#888"'),s.replace('fill="white"','fill="white" fill-opacity=".5"')]:
        with pytest.raises(ValueError,match='masks|mask'):run(changed,applyEffects=True)


def test_mask_object_bounding_box_and_evenodd_clip():
    defs='<defs><mask id="m" maskContentUnits="objectBoundingBox"><rect width=".5" height="1" fill="white"/></mask></defs>'
    p=run(svg(line('M10 10L90 50',extra='mask="url(#m)"'),defs),applyEffects=True)
    assert p['paths']==[[[10,10],[50,30]]]
    defs='<defs><clipPath id="c"><path clip-rule="evenodd" d="M10 10H90V60H10Z M40 20H60V50H40Z"/></clipPath></defs>'
    p=run(svg(line('M10 30H90',extra='clip-path="url(#c)"'),defs),applyEffects=True)
    assert p['paths']==[[[10,30],[40,30]],[[60,30],[90,30]]]


def test_hidden_lines_respect_stacking_holes_and_opacity():
    behind=line('M10 30H90');occluder='<path fill="white" fill-rule="evenodd" d="M20 20H80V40H20Z M40 25H60V35H40Z"/>'
    p=run(svg(behind+occluder),hiddenLines=True)
    assert p['paths'][:3]==[[[10,30],[20,30]],[[40,30],[60,30]],[[80,30],[90,30]]]
    assert p['advanced']['cleanup']['hiddenMm']==pytest.approx(40,abs=.0001)
    p=run(svg(occluder+behind),hiddenLines=True)
    assert p['paths'][-1]==[[10,30],[90,30]]
    for attr in ['opacity=".5"','fill-opacity=".5"','fill="none" stroke="black"']:
        src=svg(behind+occluder.replace('fill="white"',attr))
        assert run(src,hiddenLines=True)['paths'][0]==[[10,30],[90,30]]


def test_hidden_lines_with_clipped_occluder_and_scaled_placement():
    defs='<defs><clipPath id="c"><rect x="20" y="10" width="20" height="40"/></clipPath></defs>'
    s=svg(line('M10 30H90')+'<rect x="20" y="20" width="60" height="20" fill="white" clip-path="url(#c)"/>',defs)
    p=run(s,applyEffects=True,hiddenLines=True)
    assert p['paths'][:2]==[[[10,30],[20,30]],[[40,30],[90,30]]]
    q=prepare({'svg':s,'x':30,'y':40,'scale':.5,'advanced':{'applyEffects':True,'hiddenLines':True}})
    assert q['paths'][:2]==[[[30,45],[35,45]],[[45,45],[70,45]]]


@pytest.mark.parametrize('opts',[{'joinTolerance':-1},{'simplifyTolerance':float('nan')},{'drawSpeed':0},{'join':'yes'},{'layers':'all'},{'layerOrder':['a','a']},{'timeFactor':float('inf')}])
def test_invalid_options_rejected(opts):
    with pytest.raises((TypeError,ValueError)):run(svg(line('M10 10H30')),**opts)


def test_vinyl_cleanup_gate():
    s=svg(line('M10 10H30V30H10Z'))
    for key in ['hiddenLines','removeDuplicates','join','simplify','groupPens']:
        with pytest.raises(ValueError,match='Pen mode'):prepare({'svg':s,'mode':'vinyl','advanced':{key:True}})


def test_duplicate_retracing_within_one_path():
    p=run(svg(line('M10 10H30H10H40')),removeDuplicates=True)
    assert p['drawLength']==30
    assert p['advanced']['cleanup']['duplicates']['overlapMm']==pytest.approx(40,abs=.0001)


def test_clipping_toggle_keeps_page_position():
    s=svg(line('M10 30H90',extra='clip-path="url(#c)"'),'<defs><clipPath id="c"><rect x="30" y="10" width="40" height="40"/></clipPath></defs>')
    p=prepare({'svg':s,'x':10,'y':30,'advanced':{'applyEffects':True}})
    assert p['paths']==[[[30,30],[70,30]]]


def test_effects_without_viewbox_and_mask_inheritance():
    s=svg(line('M10 30H90',extra='mask="url(#m)"'),'<defs fill="white"><mask id="m" maskUnits="userSpaceOnUse" x="0" y="0" width="100" height="70"><rect x="20" y="10" width="40" height="40"/></mask></defs>')
    assert run(s,applyEffects=True)['paths']==[[[20,30],[60,30]]]
    # Physical page, CSS pixel geometry without a viewBox.
    s=s.replace(' viewBox="0 0 100 70"','')
    assert run(s,applyEffects=True)['drawLength']==pytest.approx(40*25.4/96,abs=.05)


def test_fit_uses_selected_geometry_without_changing_default_placement():
    s=svg('<g id="first">'+line('M10 10H30')+'</g><g id="second">'+line('M60 50H90')+'</g>')
    selected=prepare({'svg':s,'advanced':{'layers':['layer-2']}})
    assert selected['paths']==[[[60,50],[90,50]]]
    fitted=prepare({'svg':s,'action':'fit','advanced':{'layers':['layer-2']}})
    assert fitted['error'] is None
    assert fitted['bbox'][2]==pytest.approx(fitted['boundary'][2]-fitted['boundary'][0]-2,abs=.001)


def test_mask_strokes_cannot_be_silently_dropped():
    defs='<defs><mask id="m" maskUnits="userSpaceOnUse" x="0" y="0" width="100" height="70"><rect width="100" height="70" fill="white"/><path d="M40 0V70" fill="none" stroke="black" stroke-width="20"/></mask></defs>'
    with pytest.raises(ValueError,match='mask strokes'):
        run(svg(line('M10 30H90',extra='mask="url(#m)"'),defs),applyEffects=True)
