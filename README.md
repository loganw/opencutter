# OpenCutter Browser Preview

Experimental fork of [OpenCutter](https://github.com/MortyNiners/opencutter) for a local
SVG print dialog in Chrome on macOS, targeting the Cameo 4 Plus over Bluetooth.

Open a prepared SVG, set paper size, scale or center it, and preview machine paths and
printable boundaries. Optional Advanced controls cover stroke cleanup, layer/color passes,
vector effects and calibrated time estimates. Pen first; no design editor, tracing, cloud service or USB requirement.

**Status:** Offline preview is tested. Real Bluetooth, scale, pen lift and cancellation
remain unverified. Only a small, user-confirmed pen test is implemented; general pen jobs
and vinyl sending are disabled.

**Start here:** [Implementation and setup guide](https://github.com/loganw/opencutter/blob/feat/browser-print-preview/browser/README.md).
Use branch `feat/browser-print-preview`; `main` contains this overview and upstream source.

**License:** [GPL-3.0-or-later](LICENSE), with upstream copyright and license notices retained.
Fork changes (2026-11-30–2026-12-01): browser preview, optional plot processing, guarded
pen-test workflow and documentation.
Provided without warranty. See the [original upstream README](README.upstream.md).
This fork is independent of upstream and Silhouette America.
