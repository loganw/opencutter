# OpenCutter Browser Preview

**An experimental fork for a lightweight, local browser print dialog: open a prepared SVG,
check its size and machine paths, then send a deliberately started test to a Silhouette
Cameo 4 Plus over Bluetooth.** The browser interface targets Chrome on macOS.

This is [Logan Willmott's fork](https://github.com/loganw/opencutter) of
[MortyNiners/OpenCutter](https://github.com/MortyNiners/opencutter). The original project is a
Linux GTK application. This fork reuses its SVG geometry, machine profiles, job builder and
validators to explore a browser interface. It is independent of the upstream maintainers and
Silhouette America; upstream releases and hardware results do not certify this browser fork.

> **Hardware validation is pending.** Offline preview and simulated Bluetooth tests pass.
> The real Cameo 4 Plus Bluetooth connection, physical scale, pen lift and cancellation have
> not been verified. General pen jobs and vinyl sending are disabled. Only the small,
> explicitly confirmed two-stroke pen test is implemented for the first hardware session.

## Find the implementation

| Location | Purpose |
| --- | --- |
| [`main`](https://github.com/loganw/opencutter/tree/main) | Fork landing page plus the retained upstream source; no browser implementation yet. |
| [`feat/browser-print-preview`](https://github.com/loganw/opencutter/tree/feat/browser-print-preview) | Current browser implementation and synthetic test fixtures. |
| [Browser guide](https://github.com/loganw/opencutter/blob/feat/browser-print-preview/browser/README.md) | Installation, supported SVG input, protocol choices, tests and hardware validation steps. |
| [Original upstream README](README.upstream.md) | Preserved Linux/GTK documentation and upstream attribution. It describes the original application. |

## Intended workflow

1. Open an already prepared SVG. Choose paper dimensions and a Cameo 4 Plus mat preset.
2. Preserve original physical scale, or size by width/height in mm with the aspect ratio locked.
   Fit or center the artwork and inspect the actual machine paths and printable boundary.
3. Once the machine is available, explicitly connect for a read-only Bluetooth status/model check.
4. The user loads and confirms the mat, pen and scrap, then personally starts the small pen test.

This is a print dialog, not a design editor. It does not trace images, edit SVGs, provide a cloud
service, or require USB. Artwork is processed on the local Mac. Vinyl is a separate selected
mode; cutting will require its own scrap validation before sending is enabled.

## Current status

| Capability | Status |
| --- | --- |
| SVG layout, manual paper size, mat presets, locked scaling, fit/center | Implemented and tested offline. |
| Quantized draw/cut paths, dashed tool-up travel, boundary rejection | Implemented and tested offline. |
| Unitless/px SVG dimensions | Require an explicitly selected physical page width in mm. |
| Clips, masks, unsupported SVG effects and filled full-page backgrounds | Rejected with clean-export instructions; never silently discarded. |
| Browser Bluetooth status and two-stroke pen-test flow | Implemented; tested with simulated GATT only. |
| Real Cameo 4 Plus / firmware 1.20 behavior | Unverified; read-only feasibility check comes first. |
| General pen jobs, longer-job streaming and vinyl sending | Disabled pending hardware validation and further implementation. |
| Native macOS BLE fallback | Optional read-only probe exists; no native send service yet. |

The first synthetic pen fixture has two **20 mm strokes**, an **80 × 40 mm ink bounding box**,
and a **100 × 70 mm SVG page**. The move between strokes is approximately **56.57 mm** and must
leave no ink. Opening or changing a preview never starts hardware motion. There is no automatic
job resume. Cancellation has mock coverage but has not been physically verified.

## Try the preview

Requires Python 3.12+ and Google Chrome on macOS. Clone the **implementation branch**:

```sh
git clone --branch feat/browser-print-preview https://github.com/loganw/opencutter.git opencutter-browser
cd opencutter-browser
python3 -m venv .venv
.venv/bin/pip install -r browser/requirements.txt
./browser/run.sh
```

Open **http://127.0.0.1:8765** in Chrome. The Python helper serves the local interface and
reuses upstream geometry code; Chrome owns the Web Bluetooth connection. No deployment or
account is needed. Keep the machine disconnected while exploring the preview.

For an existing checkout, switch to `feat/browser-print-preview` before following the browser
guide. Upstream Flatpak installers and release badges refer to the Linux application, not this
browser experiment.

## Development and attribution

Browser changes live in `browser/`; upstream Python modules remain in `src/opencutter/`.
Use the implementation branch for browser work and target this fork when proposing changes.
Do not send browser-specific support requests to upstream as if they were upstream bugs.
Keep test fixtures synthetic: never commit private artwork, device identifiers, credentials,
firmware, or captures. See the [browser guide](https://github.com/loganw/opencutter/blob/feat/browser-print-preview/browser/README.md)
for reproducible test commands and remaining acceptance gates.

The initial browser milestone passed 349 Python tests, 8 mocked Bluetooth tests, and a Chrome
entry-point test using fake GATT. These are software checks, not physical compatibility claims.

Based on OpenCutter 0.2.0, upstream commit
[`561782e`](https://github.com/MortyNiners/opencutter/commit/561782ec89906eacae2445cae20af4631aee0433).
The original authors' license and copyright notices are retained. Distributed under
[GPL-3.0-or-later](LICENSE). Silhouette and CAMEO are trademarks of their respective owners.
