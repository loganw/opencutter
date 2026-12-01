# OpenCutter Browser Preview — implementation guide

See the [fork overview](../README.md) for project scope, branch layout and upstream attribution.

A local print dialog for a prepared SVG and a Silhouette Cameo 4 Plus. No design editor,
tracing, account, cloud upload, USB, firmware update, or automatic hardware connection.
GPL-3.0-or-later; the upstream license and notices remain intact.
Fork additions dated 2026-11-30: browser preview and guarded pen-test workflow.
Importer compatibility additions dated 2026-12-01: validated page wrappers and outline paths.

**Current milestone:** offline layout is working; direct Web Bluetooth discovery/status and
one tightly bounded pen test are implemented but **not tested against the real Cameo**.
General pen jobs and vinyl sending are deliberately disabled until scale, origin, tool lift,
and physical cancel/disconnect behavior have been measured on this machine. This is not yet
a general-purpose working cutter driver. A browser connection was attempted, but no successful
real-device status exchange or physical motion has been verified.

## Run on macOS

From this repository (Python 3.12 or 3.13 and Chrome):

```sh
python3 -m venv .venv
.venv/bin/pip install -r browser/requirements.txt
./browser/run.sh
```

Open **http://127.0.0.1:8765** in Google Chrome. Use the numeric loopback address exactly.
Stop the server with Ctrl-C. It binds only to loopback, rejects foreign Host/Origin requests,
uses a restrictive CSP, and has no network services beyond the local page. SVGs are parsed in
an automatically deleted temporary directory; filenames, artwork and BLE identifiers are not
logged or persisted. The browser sends SVG data only to this local helper. No external fonts,
scripts or analytics are loaded. The server is an offline geometry helper, not a BLE daemon.

The browser follows the upstream OpenCutter layout: an Open button and document name in the
header, X/Y/W/H placement controls above the mat, and Page Setup / Send tabs on the right.
The cyan theme follows system light/dark mode. Page Setup contains media/mat dimensions; Send
contains Action, required Tool and Bluetooth. Browser-only visibility/sequence controls remain
with the canvas. Show full cutting mat switches between the page view and complete mat.

Opening, fitting, centering or changing a preview never requests or connects to Bluetooth.
The initial paper is 100 × 70 mm; change it to the actual sheet. The default mat is the Plus
15 × 15 in (381 × 381 mm); 12 × 12 in is also available. Paper begins at the mat grid origin.
The printable rectangle is the intersection of the paper and the upstream profile's cut area,
not the entire 381 mm mat: TG8's profile limits are x = 0.45…366 mm and y = 1.5…379.5 mm.
These Plus limits/origin have not been measured on this hardware.

## Input and scale

- Open a prepared SVG using the file picker or drop one SVG anywhere in the window.
  Both use the same importer; non-SVG, multiple-file, and over-2-MB drops are rejected.
  Imports are blocked while a test runs. Use explicit paths/basic shapes and attributes. Transform groups,
  curves and physical dimensions use OpenCutter's importer. Width/height controls scale **ink
  bounds**, with aspect ratio locked; paper dimensions and SVG physical page size are separate.
- `mm`, `cm`, `in`, `pt`, `pc` document dimensions preserve original scale. Unitless dimensions
  automatically default to mm (110 × 70 becomes 110 × 70 mm); explicit px uses 96 px/in.
  ViewBox-only files default to one mm per viewBox unit. The preview reports this assumption;
  the optional page-width override can change it. Imports initialize paper from the SVG page
  until paper is manually set. Artwork is centered or proportionally fitted only when needed,
  with automatic placement/scale changes reported. Import never starts a machine operation.
- Pen mode preserves authored open strokes, direction, order, and one pass. Filled shapes
  become perimeter outlines, including implicit closing edges; they are not shaded or traced.
  An outlined stroke remains an outline; the app cannot reconstruct its centerline.
- Vinyl is an explicitly selected **preview-only** mode. It requires closed contours and shows
  upstream blade overlap. Its provisional manual-blade settings are not validated materials
  presets. Cutting will need a separate, user-started scrap test before send can be enabled.
- Solid lines are actual quantized draw/cut polylines; dashed lines are inter-path and
  start/return tool-up travel. The preview is not a raw rendering of the uploaded SVG. Machine
  coordinates use 20 units/mm with swapped feed/carriage axes. Curves flatten to 0.05 mm at
  source scale (the approximation scales with the design). Header mat feeding and tool setup
  are machine operations described in the send steps, not ink paths.
- Original geometry and quantized/overlapped geometry must both fit. There is no 0.5 mm media
  tolerance. Invalid previews cannot produce send steps. Preview changes clear confirmation;
  in-flight stale preview responses cannot re-enable Send.

### Preview sequence and travel

- **Show paths:** choose pen down, pen up, or both. This changes only visibility.
- **Job sequence:** scrub continuously through the ordered draw/travel paths. The marker shows
  tool position; the label shows movement number and path number. Previous/Next step through
  movement boundaries; Show all restores the full preview. Progress measures distance, not
  estimated time, and excludes machine setup/mat feeding. This never sends commands.
- **Reduce pen-up travel:** the nearest-endpoint route is refined with **vpype 1.15.0 2-opt**.
  Original order, greedy order and vpype order are compared by complete quantized travel,
  including origin and return. Only a shorter route is accepted. Open strokes can reverse;
  closed contours retain their authored seam and direction. Every path and point is preserved.
  The preview and job builder share the selected order. Before/after savings and the extra
  vpype saving are shown. Uncheck to restore source order. This is a heuristic, not an optimality
  guarantee; repeatedly toggling it produces the same deterministic result.
- vpype receives existing polylines, not the SVG. The vpype worker performs no merging, simplification, clipping or network processing;
  optional Advanced cleanup happens separately before routing. An isolated local worker runs at most 250 passes / 5 seconds,
  with one worker active at a time, for up to 2,000 paths. On timeout, overload or failure the
  best previous route remains, with a visible notice. Only eight successful route permutations
  are cached in process memory. Obsolete preview responses cannot replace newer selections.
- Optimization is disabled for vinyl, preserving cutting order. The fixed hardware test requires
  source order with optimization off. Any route change clears the loaded-tool confirmation;
  general sending remains gated on physical validation. Display controls never alter send data.

See [the optimizer comparison](OPTIMIZATION.md) for vpype/AxiDraw/svgsort/Plottter research
and the isolated vpype 2-opt benchmark. vpype is a pinned dependency; its MIT license and
bundled notices are preserved in [third-party notices](THIRD_PARTY_NOTICES.md).

### Advanced options

The right sidebar has a collapsed **Advanced options** section. All processing switches start
**off**; each preview starts from the original SVG, so changes are reversible. Prepared-job
saving/reopening is not included.

- **Duplicate/overlap detection and removal:** exact overlapping segments, reversed duplicates
  and retracing within one path. Crossing lines are not duplicates. Removal retains the first
  traversal, within the same layer/color. There is no fuzzy matching of nearly coincident paths.
- **Join connected strokes:** open strokes only, within one layer/color. The default 0 mm gap
  joins exact endpoints. An explicit tolerance up to 1 mm can add connecting ink across gaps;
  the total added distance is reported. Closed contours remain separate.
- **Simplify:** Shapely's topology-preserving simplification with a user-selected deviation in
  placed millimetres (default 0.05 mm), before machine rounding. Compare path/vertex counts,
  ink distance and a dashed purple **original paths** overlay. Simplification and joining can
  change the drawing; they are opt-in and pen-only.
- **Layers & pens:** choose layers/colors, move layers earlier/later, or group paths by layer
  and pen color. The pass list gives the resulting path ranges. Optimization stays inside each
  consecutive layer/color pass. Grouping and changing layer order can alter stacking. General
  sending remains locked, so this organizes a preview without claiming automatic pen changes.
- **Time estimate:** drawing distance / drawing speed + travel distance / travel speed + one
  lift cycle per stroke + optional setup time. Speeds are model inputs, not machine commands.
  Defaults are uncalibrated. Enter a measured duration for the current job and click Calibrate
  estimate to apply a multiplier to subsequent previews in this session. A new SVG or changed
  timing model resets calibration. Acceleration, feeding and manual pen-change time are not
  modeled; actual Cameo timings still require measurement.
- **Vector clips and opaque masks:** opt-in trimming of flattened tool centerlines, including
  transformed vector clips, user-space/object-bounding-box coordinates and compound holes.
  Opaque white/black luminance masks and opaque alpha masks are supported. Clip/mask definitions
  never become paths. Soft/gray masks, stroked masks, nested effects inside definitions and
  filters produce explicit errors; they are never silently dropped. This does not simulate
  the physical width of a pen at a clipped edge.
- **Hidden-line removal:** respects source stacking, opaque fills and compound fill-rule holes,
  including clipped occluders. It runs before layer reordering; outlines and transparent fills
  do not occlude earlier paths. It does not generate shading or infer centerlines.

Order: import and effects → layer/color selection → placement → hidden-line removal → duplicate
removal → joining → simplification → pen-pass order → travel optimization → machine rounding
and strict bounds validation. Cleanup tolerances apply at the placed size. The original source
bounds remain the placement/scale reference so toggling cleanup does not shift the drawing.
Advanced effects/cleanup are bounded to 2,000 paths and 25,000 points per preview. Geometry uses
Shapely 2.2.0 (BSD-3-Clause); vpype remains the route optimizer. See [notices](THIRD_PARTY_NOTICES.md).

## Export compatibility

With Advanced effects off, full-viewBox rectangular clips and opaque white rectangular masks
are accepted **only after
checking that all visible curves and their stroke envelopes stay inside**. Definitions never
become toolpaths. A leading opaque, filled page rectangle with no stroke is excluded as a
background. The preview reports both actions. Paint attributes and supported inline
presentation styles are inherited through groups; invisible shapes are omitted.

Enable **Advanced → Apply vector clips and opaque masks** for nonrectangular/transformed
vector effects that trim artwork. Soft masks, filters, dashed strokes, paint servers, nested
viewports, use/symbol references, text and images still require a plain-path export. Unsupported
effects produce an error rather than revealing hidden geometry. Compare the preview's
open/closed counts and dimensions before use. Public regression fixtures are synthetic; user
artwork stays local.

## First hardware session — user operated

Do not do this while Studio is using the cutter. Wait until the user has finished and released
Studio's connection. Do not change firmware or system security settings.

1. Click **Connect / read status** and select the intended Cameo in Chrome's chooser. This
   subscribes to the vendor reply/status characteristics and sends only `ESC 05` (status), then
   `FG` (model/version), without an initialization handshake. A busy/paused device is released.
   The exact Plus identity/firmware 1.xx or 5.xx and the standard four-space FG tail are required.
   This verifies protocol identity, **not** physical compatibility.
2. Load **Two-stroke pen test** at **Original size**. Its page is 100 × 70 mm and ink bounds are
   80 × 40 mm. The two drawn strokes are each 20 mm. The inter-stroke move is approximately
   56.5685 mm and must be tool-up. The generated core is `M200,200 D200,600 M1000,1400 D1000,1800`
   in feed/carriage units. Nothing sends merely because it is visible.
3. The user loads the 15 × 15 in mat, scrap paper, and pen in holder 1, confirms the checkbox,
   and personally clicks **Start two-stroke pen test**. Detected holder 1 must be Sketch Pen
   code 7; there is no override for an unrecognized adapter. Force/speed/acceleration are 1,
   no blade depth, no overlap, one pass. The header may feed the mat before drawing.
4. Measure both 20 mm strokes and check for ink on the diagonal/tool-up travel. Record origin
   alignment and pen lift. A faint travel line may be mechanical pen height or lift; the test
   distinguishes commanded draw paths from commanded tool-up travel, not all mechanical causes.
5. A separate short, actively supervised test must exercise Cancel before longer jobs are
   enabled. Cancel sends the upstream `ESC 09` pair, 300 ms apart, once, and latches the session
   closed. Acknowledgement does not prove physical stopping. Check the machine and unload before
   reconnecting. A Bluetooth loss or closed/crashed tab may leave buffered motion running; use
   the machine controls if necessary. The page cannot guarantee a stop on browser termination.

The implementation never resumes a job automatically. Paused/unloaded/cancelling/unknown status
aborts the test. It serializes acknowledged writes, uses whole commands in ≤20-byte writes,
checks the tool again before drawing, waits for Ready between steps, checks TG8's expected U
reply `(7620,7420)`, and consumes the connection after each run. Motion writes are never retried.
A status/model/units timeout ends the session; no delayed reply is reused for another job.
Web Bluetooth does not expose negotiated ATT MTU. This short-job transport uses 20-byte writes
and ETX-framed replies; physical testing must prove the complete FG/U responses before any
claim that firmware 1.20 works. General job streaming is not implemented in this browser path.

### Native BLE fallback feasibility probe

If Chrome cannot discover or query the device, an optional macOS/Bleak **read-only** probe is
available, but has not been run. It does not yet provide a native send service:

```sh
.venv/bin/pip install -r browser/requirements-ble.txt
PYTHONPATH=src .venv/bin/python browser/probe.py
```

Run only after the cutter is free. It scans the vendor service and requires exactly one Plus,
then subscribes and issues only status/model queries. It prints no address, serial or raw
advertisement. It never sends ESC 04 initialization, motion, settings, firmware commands, or
stop. Do not add a handshake to work around a failed query without understanding the firmware.

## Why this upstream

Selected [MortyNiners/opencutter](https://github.com/MortyNiners/opencutter), pinned at
`561782ec89906eacae2445cae20af4631aee0433` (0.2.0). Its portable SVG importer, job model,
Cameo 4 Plus profile, SU conversion, blade overlap and byte-level job validators are reused
directly; GTK and Linux BlueZ are not imported by the preview server. Existing source marks
Plus and V1.xx as **untested**, based on firmware analysis, not physical observations.

Compared [fablabnbg/inkscape-silhouette](https://github.com/fablabnbg/inkscape-silhouette) at
`d3c97e42c965e06e56f3e8844c4c6d8d7c179208`: a more mature driver with a macOS-capable BLE
transport, but coupled to an Inkscape workflow. Its BLE transport sends ESC 04 to all three
characteristics on connection, whereas OpenCutter documents no handshake. That is not suitable
for the initial strict read-only feasibility check without further evidence. No code from that
GPLv2 reference was copied. Plottie's reported USB test does not establish this BLE workflow.

[Chrome's official Web Bluetooth guidance](https://developer.chrome.com/docs/capabilities/bluetooth)
documents macOS GATT access, user-gesture discovery and notifications. That makes browser-first
plausible; the actual Plus/1.20 compatibility still requires the deferred read-only check.

## Tests

```sh
.venv/bin/pip install -r browser/requirements-test.txt
PYTHONPATH=src .venv/bin/python -m pytest browser/tests/test_preview.py browser/tests/test_routing.py browser/tests/test_advanced.py \
  tests/test_svg_importer.py tests/test_svg_flatten.py tests/test_svg_transform.py \
  tests/test_job_builder.py tests/test_job_plan.py tests/test_job_validate.py \
  tests/test_machines_cameo4_plus_pro.py -q
node --test browser/tests/*.test.js
# With ./browser/run.sh in another terminal; uses installed macOS Chrome, fake GATT only:
.venv/bin/python browser/tests/test_browser.py
.venv/bin/python browser/tests/test_advanced_browser.py
```

Development verification: 404 Python tests, 8 mocked transport tests and 3 sequence tests passed. Both Chrome
entry-point checks passed, including Advanced processing, timing calibration, layer/color selection
and prepared SVG upload, verified page wrappers, background
exclusion, filled outlines, dimensions, boundaries, unitless-size and effect rejection, mocked
read-only connect and complete two-stroke send, mobile width, and Origin rejection. Three private
SVG exports were also checked through Chrome upload with no dimension or placement input:
43 open/14 closed, 57 closed, and 25 open paths. They are not included in this repository. No real device discovery/status, physical motion, 20 mm measurement, origin alignment,
pen lift, Bluetooth MTU behavior or physical cancellation/disconnect has been verified.
