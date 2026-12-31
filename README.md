# DisasterMap AI

[![DisasterMap AI checks](https://github.com/INZAMAM428/DisasterMap-AI/actions/workflows/checks.yml/badge.svg)](https://github.com/INZAMAM428/DisasterMap-AI/actions/workflows/checks.yml)

**Explore how a landscape changed between two satellite images.** Drag a divider across Sindh, Pakistan, inspect the regions a classifier flagged during the August 2022 floods, and visit the places where it made mistakes.

Built by [INZAMAM428](https://github.com/INZAMAM428) · Python 3.12 · OpenCV · scikit-learn · FastAPI

![Side-by-side Landsat comparison showing the experimental blue-shift mask in orange](docs/dashboard.jpg)

> **Research and education only.** A flagged pixel indicates a visual change. Clouds, crop cycles, shadows, color processing and registration errors can all trigger detections. Never use this output to identify safe locations, classify structural damage or direct emergency response.

## Start locally

**Windows** — Install Python 3.12 with `python` on PATH, extract the repository, then double-click [Start-Windows.cmd](Start-Windows.cmd).

**Linux or macOS** — From the project directory, run these commands.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Open [127.0.0.1:8007](http://127.0.0.1:8007). The images and model weights are included. After setup, the analysis runs locally without an API key or GPU. Press Ctrl+C in the terminal to stop.

## Explore the demo

1. **Compare** the 4 and 28 August images by dragging the white divider. Turn off **Highlight changes** to see the original colors. Drag elsewhere to pan, scroll to zoom or select **Fit** to see the full scene.
2. Open **Regions** to inspect connected components by pixel count. The dashed outline is a bounding box. **Mask** shows the actual selected pixels.
3. Open **Model & data** and choose a false positive or missed change. The viewer centers on the location. Move the divider across the white square to inspect the evidence.
4. Switch to **Mean absolute difference** and select **Update analysis**. This method reacts to any large change in color. The classifier focuses on new blue or cyan appearance in this specific false-color scene.
5. Select **Export results** to download a ZIP for the applied settings. The report includes the input hashes, alignment diagnostics, changed-pixel fraction and up to 100 largest regions.

## Measured results

The model was trained on **89 manually selected northern points** and evaluated on **79 separate southern points** from one image pair. A positive label means that a location visibly shifted toward blue or cyan. The table compares point predictions before mask cleanup.

| Method | Precision | Recall | F1 | Point IoU | False positives | Misses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Logistic classifier | 0.840 | 0.750 | 0.792 | 0.656 | 4 | 7 |
| Absolute difference | 0.585 | 0.857 | 0.696 | 0.533 | 17 | 4 |

The classifier reduced false positives while missing three additional positive points. At the default settings, it flagged **422,928 of 1,516,320 pixels (27.89%)** after cleanup. That percentage describes the displayed mask. It does not measure the area flooded or the number of buildings damaged.

[Model and data card](docs/model-card.md) · [Visual labels](examples/labels.json) · [Scores and error locations](examples/metrics.json) · [Weights](weights.json)

## Analyze your own pair

Choose **New comparison** and select two PNG, JPEG or WebP images. Use the same scene, orientation, extent and dimensions. Each image must have 32–4,096 pixels per side, at most 3 million pixels total and a file size of at most 8 MiB. Use opaque images. The browser uses the general difference method for custom pairs because the trained model is specific to the Sindh color rendering.

- **Registration** estimates global translation, rotation and scale from matched landmarks. Enable **Correct small offsets** for modest displacement. If landmarks are insufficient, correction stops. Review unverified pairs externally.
- **Threshold** controls how much change a pixel must show. **Minimum area** drops small connected components after cleanup. Both affect the result.
- **Footprint mask** optionally restricts the overlap statistic to pixels with brightness at least 128 in an aligned mask on the earlier grid. It does not change the scene-wide detection. The statistic counts pixels, not individual buildings.
- **WGS84 bounds** enable approximate area, GeoTIFF and GeoJSON exports. Provide west, south, east and north in decimal degrees at the outer edges of the earlier image. Use only a north-up grid evenly spaced in longitude and latitude with no antimeridian crossing. The app does not infer bounds or reproject images.

### What the ZIP contains

| File | Contents |
| --- | --- |
| `report.json` | Settings, registration, pixel statistics, input digests and region boxes |
| `mask.png` | Full-resolution binary result, with changed pixels in white |
| `valid.png` | White for pixels included in the denominator |
| `overlay.png` | Change highlights on the later image, with invalid margins in gray |
| `change.tif` | With bounds only, an EPSG:4326 raster with 0 unchanged, 255 changed and 127 no data |
| `regions.geojson` | With bounds only, bounding rectangles for the 100 largest retained regions |

The demo has no assumed coordinates. Exported boxes can contain many unchanged pixels. Use the mask for pixel-level measurement. Browser previews use JPEG compression for display, while the analysis uses the decoded input pixels.

## CLI and local API

From an activated virtual environment, choose a new output directory for each run. On Windows, use `.venv\Scripts\python.exe` in place of `python` if needed.

```bash
python app.py --demo --out outputs/demo
python app.py --demo --method difference --out outputs/baseline
python app.py --before earlier.png --after later.png --threshold 0.2 --minimum 80 --out outputs/custom
```

Optional arguments include `--align`, `--footprint mask.png` and `--bounds WEST SOUTH EAST NORTH`. The CLI refuses to overwrite an existing output directory. The `sindh` method is provided for reproducing the bundled study.

With the app running, this request exports the demo from the loopback API.

```bash
curl -f -H "X-DisasterMap: 1" -F sample=true -F method=sindh -F download=true http://127.0.0.1:8007/api/analyze -o comparison.zip
```

For a custom pair, send multipart fields `before` and `after` instead of `sample`, with `method=difference`. Optional fields are `footprint`, comma-separated `bounds`, `threshold`, `minimum`, `align` and `download`. Omit `download` to get JSON with the report and image previews. The server accepts one analysis at a time. It does not retain a report history. The upload framework may temporarily spool files to local disk. Keep this unauthenticated tool on loopback.

## Reproduce and test

```bash
python -m unittest -v
python -m pip install -r requirements-train.txt
python train.py
python -m pip install playwright
python -m playwright install chromium
python browser_test.py
```

Training regenerates the JSON weights and metrics from the included images and labels. The unit tests check label predictions, known shapes, shift recovery, geographic coordinates, mask semantics, input limits, API behavior and CLI output. Stop the dashboard before the browser test, which starts its own instance and refreshes the screenshot. GitHub Actions exercises Chromium on Linux and the Windows launcher on a Windows runner.

The imagery comes from [NASA Earth Observatory’s Sindh comparison](https://science.nasa.gov/earth/earth-observatory/devastating-floods-in-pakistan-150279/). See the [data card](docs/model-card.md) for source files, transformations and limitations.
