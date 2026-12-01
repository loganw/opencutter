# SPDX-License-Identifier: GPL-3.0-or-later
"""Deterministic pen routing; never changes drawn geometry or joins strokes."""
import math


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
