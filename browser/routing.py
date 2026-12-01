# SPDX-License-Identifier: GPL-3.0-or-later
"""Deterministic pen routing; never changes drawn geometry or joins strokes."""
import math
import json
import subprocess
import sys
import threading
from functools import lru_cache
from pathlib import Path


def travel_length(paths):
    previous = (0, 0)
    total = 0
    for path in paths:
        total += math.dist(previous, path[0])
        previous = path[-1]
    return total + math.dist(previous, (0, 0))


def nearest_route(paths):
    """Nearest available endpoint, with open strokes reversible. Closed seams stay put.

    Returns (source index, reversed) entries; caller compares actual quantized travel
    against the original, including the return home, before accepting this heuristic.
    """
    remaining = set(range(len(paths)))
    route = []
    previous = (0, 0)
    while remaining:
        choices = ((math.dist(previous, paths[i][-1] if reverse else paths[i][0]), i, reverse)
                   for i in sorted(remaining)
                   for reverse in ([False, True] if paths[i][0] != paths[i][-1] else [False]))
        _, index, reverse = min(choices)
        route.append((index, reverse))
        previous = paths[index][0] if reverse else paths[index][-1]
        remaining.remove(index)
    return route


# vpype's public execute API registers temporary CLI commands. Run it in a separate
# process so concurrent preview requests cannot interfere, and long jobs can be killed.
# Cache only successful results. Files/artwork never leave stdin or process memory.

VPYPE_TIMEOUT = 5
_worker_slot = threading.BoundedSemaphore(1)


def apply_route(paths, route):
    """Accept only a full permutation; restore closed seams and direction."""
    if not isinstance(route, (list, tuple)) or len(route) != len(paths):
        raise ValueError('Invalid optimizer permutation')
    if any(not isinstance(item, (list, tuple)) or len(item) != 2 or type(item[0]) is not int
           or type(item[1]) is not bool for item in route):
        raise ValueError('Invalid optimizer permutation')
    if sorted(index for index, reverse in route) != list(range(len(paths))):
        raise ValueError('Invalid optimizer permutation')
    return [list(reversed(paths[index])) if reverse and paths[index][0] != paths[index][-1]
            else paths[index] for index, reverse in route]


@lru_cache(maxsize=8)
def _vpype_route(encoded):
    if not _worker_slot.acquire(blocking=False):
        raise RuntimeError('busy')
    try:
        result = subprocess.run([sys.executable, str(Path(__file__).with_name('vpype_worker.py'))],
                                input=encoded, text=True, capture_output=True,
                                timeout=VPYPE_TIMEOUT, check=True)
        return json.loads(result.stdout)
    finally:
        _worker_slot.release()


def refine_with_vpype(points, machine_paths):
    """Return original-precision geometry in vpype order, or a safe fallback notice.

    Quantized paths determine the route; coordinates supplied by the child process
    are never used for preview or motion. The caller still compares full-job travel.
    """
    if len(points) < 2:
        return points, 'complete', None
    if len(machine_paths) != len(points):
        return points, 'skipped', 'Some paths collapse at machine resolution; kept the existing route.'
    try:
        route = _vpype_route(json.dumps(machine_paths, separators=(',', ':'), allow_nan=False))
        return apply_route(points, route), 'complete', None
    except subprocess.TimeoutExpired:
        return points, 'timeout', 'vpype reached its 5-second limit; kept the best route found before refinement.'
    except RuntimeError:
        return points, 'busy', 'Another vpype preview is finishing; kept the existing route.'
    except (subprocess.CalledProcessError, OSError, ValueError, TypeError):
        return points, 'unavailable', 'vpype refinement was unavailable or invalid; kept the existing route.'
