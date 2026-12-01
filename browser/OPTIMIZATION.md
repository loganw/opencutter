# Plotter routing options

**Implemented:** vpype 1.15.0 `linesort --two-opt` is an additional candidate route after
the greedy pass. Existing validated polylines are used; the importer, physical scale, machine
quantization, bounds checks and send gates remain in place. The candidate is accepted only
when full-job travel improves; closed direction is restored. The benchmark below records
the experiment that informed this integration.

| Project | Relevant capability | Fit for this fork |
| --- | --- | --- |
| [vpype](https://github.com/abey79/vpype) | Greedy sorting, optional 2-opt refinement, Python API, layer support | Best fit. [MIT license](https://github.com/abey79/vpype/blob/master/LICENSE); includes NumPy/SciPy/Shapely dependencies even without its optional viewer. |
| [AxiDraw](https://axidraw.com/doc/cli_api/#reordering) | Layer-aware greedy sorting and reversal, path joining | Useful reference; its documented sorter is not a stronger refinement pass. Hardware-specific defaults include joining/rotation; source has GPLv2 licensing that requires file-level review before reuse. |
| [svgsort](https://github.com/inconvergent/svgsort) | Greedy sorting with path reversal | Archived; no clear upgrade over current routing. Code is MIT; bundled test artwork has separate restrictions. |
| [Plottter](https://github.com/pywkt/plottter/blob/main/src/plottter/processing/optimize.py) | Nearest-neighbor, 2-opt, 3-opt and Or-opt; origin-inclusive metric | Promising reference. Larger desktop dependency set. README says MIT, but the inspected root tree lacked a standalone license notice; verify before copying code. |

## Local experiment

For the initial experiment, vpype 1.15.0 was installed in an isolated temporary environment.
It is now also a pinned application dependency.
The current optimized, quantized paths from three private exports were passed to
`vpype_cli.execute('linesort --two-opt --passes 250', document)`. No SVG re-import, merging,
simplification, device driver, or external artwork upload was involved.

| Input geometry | Current travel | vpype candidate | Change in remaining travel |
| --- | ---: | ---: | ---: |
| 43 open + 14 closed | 669.34 mm | 565.21 mm | 15.56% less |
| 57 closed | 671.87 mm | 575.55 mm | 14.34% less |
| 25 open | 277.80 mm | 285.91 mm | 2.92% more |

Geometry multisets matched exactly, allowing path reversal. Warm processing took 2–7 ms
for these small inputs; this is not a large-job benchmark. Private artwork is not in this repo.

## Integration constraints

- Compare candidates using **our complete travel metric**, including origin and return. vpype's
  `LineCollection.pen_up_length()` measures only inter-path travel; a better internal metric can
  therefore make our complete route worse, as in the third example. Always retain the best route.
- Restore the authored direction of closed contours after sorting (their endpoints coincide,
  so this does not change travel). The benchmark reversed 4 and 49 closed paths respectively.
  Do not assume `--no-flip` constrains the inspected two-opt implementation.
- Preserve every path and point; do not run `linemerge`, `linesimplify`, clipping, or seam
  randomization as part of route optimization. Keep vinyl excluded pending cutting-order work.
- Apply bounded passes and cancellation for large jobs; test deterministic results and no
  worsening against the existing route. Preview and job generation must share the chosen order.
- Preserve MIT copyright/license notices if vendoring code. No third-party routing code has
  been copied; vpype is installed as a pinned dependency, with its notices retained in
  `THIRD_PARTY_NOTICES.md`. The fork remains GPL-3.0-or-later.

Sources: [linesort documentation](https://vpype.readthedocs.io/en/stable/reference.html#linesort),
[implementation](https://github.com/abey79/vpype/blob/master/vpype_cli/operations.py),
[distance metric](https://github.com/abey79/vpype/blob/master/vpype/model.py),
[dependencies](https://github.com/abey79/vpype/blob/master/pyproject.toml).
