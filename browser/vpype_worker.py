# SPDX-License-Identifier: GPL-3.0-or-later
"""Isolated, offline vpype adapter. Reads paths on stdin, returns only a permutation.

No SVG reader, geometry filters, writer, or device command is invoked.
"""
import json
import sys
from collections import defaultdict, deque

import numpy as np
import vpype
from vpype_cli import execute


def sort_paths(paths):
    buckets = defaultdict(deque)
    for index, path in enumerate(paths):
        key = tuple(map(tuple, path))
        buckets[min(key, key[::-1])].append((index, key))
    document = vpype.Document()
    document.add(vpype.LineCollection([np.array([complex(x, y) for x, y in path]) for path in paths]), 1)
    result = execute('linesort --two-opt --passes 250', document)
    route = []
    for line in result[1]:
        key = tuple((float(point.real), float(point.imag)) for point in line)
        matches = buckets.get(min(key, key[::-1]))
        if not matches:
            raise ValueError('vpype changed geometry')
        index, original = matches.popleft()
        route.append([index, key != original])
    if any(buckets.values()):
        raise ValueError('vpype omitted geometry')
    return route


if __name__ == '__main__':
    print(json.dumps(sort_paths(json.load(sys.stdin))))
