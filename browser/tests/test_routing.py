# SPDX-License-Identifier: GPL-3.0-or-later
import sys
from pathlib import Path
from collections import Counter
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import routing
from preview import prepare
from vpype_worker import sort_paths


def test_real_vpype_improves_greedy_and_repeat_is_stable():
    d='M63 29h2 M14 56h2 M17 31h2 M7 11h2 M79 51h2 M59 53h2 M55 33h2 M89 24h2'
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="70mm" viewBox="0 0 100 70"><path d="{d}" fill="none" stroke="black"/></svg>'
    p=prepare({'svg':svg,'optimize':True})
    opt=p['optimization']
    assert opt['refinement']=='complete' and opt['method']=='vpype'
    assert opt['after'] < opt['greedy'] < opt['before']
    assert opt['refinementSaved'] == pytest.approx(opt['greedy']-opt['after'])
    assert prepare({'svg':svg,'optimize':True})['paths']==p['paths']
    assert not p['testEligible'] and not p['steps']


def test_duplicate_paths_and_closed_direction_are_preserved():
    closed=[(10,10),(20,10),(20,20),(10,10)]
    paths=[closed,closed[::-1],[(30,30),(40,30)],[(30,30),(40,30)]]
    route=sort_paths(paths)
    result=routing.apply_route(paths,route)
    assert sorted(i for i,reverse in route)==[0,1,2,3]
    assert Counter(tuple(p) for p in result if p[0]==p[-1]) == Counter([tuple(closed),tuple(closed[::-1])])
    assert len(result)==4
    assert routing.apply_route([closed],[[0,True]])==[closed]


@pytest.mark.parametrize('route',[[],[[0,False],[0,True]],[[0,False],[2,False]],[[0,0],[1,False]],[[False,False],[1,True]]])
def test_invalid_worker_permutation_cannot_change_paths(route):
    with pytest.raises(ValueError):routing.apply_route([[(1,1),(2,2)],[(3,3),(4,4)]],route)


def test_real_worker_deadline_falls_back_and_releases_slot(monkeypatch):
    paths=[[(1,1),(2,2)],[(3,3),(4,4)]]
    routing._vpype_route.cache_clear()
    monkeypatch.setattr(routing,'VPYPE_TIMEOUT',.001)
    result,status,notice=routing.refine_with_vpype(paths,paths)
    assert result==paths and status=='timeout' and 'limit' in notice
    assert routing._worker_slot.acquire(blocking=False)
    routing._worker_slot.release()


def test_busy_or_invalid_worker_retains_previous_route(monkeypatch):
    paths=[[(1,1),(2,2)],[(3,3),(4,4)]]
    routing._vpype_route.cache_clear()
    routing._worker_slot.acquire()
    try:
        result,status,notice=routing.refine_with_vpype(paths,paths)
        assert result==paths and status=='busy'
    finally:routing._worker_slot.release()
    monkeypatch.setattr(routing,'_vpype_route',lambda _: [[0,False],[0,True]])
    result,status,notice=routing.refine_with_vpype(paths,paths)
    assert result==paths and status=='unavailable'


def test_worker_rejects_any_geometry_change(monkeypatch):
    import vpype_worker
    def changed(pipeline,document):
        document[1][0][0] += 1
        return document
    monkeypatch.setattr(vpype_worker,'execute',changed)
    with pytest.raises(ValueError,match='geometry'):sort_paths([[(1,1),(2,2)],[(3,3),(4,4)]])


def test_longer_vpype_candidate_is_not_selected(monkeypatch):
    import preview
    monkeypatch.setattr(preview,'refine_with_vpype',lambda points,paths:(list(reversed(points)),'complete',None))
    svg='<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="70mm" viewBox="0 0 100 70"><path d="M10 10H20 M30 20H40 M70 50H90" fill="none" stroke="black"/></svg>'
    p=prepare({'svg':svg,'optimize':True})
    assert p['optimization']['after'] <= p['optimization']['greedy']
    assert p['optimization']['refinementSaved']==0
