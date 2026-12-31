"""Local pair analysis with conservative optional alignment and bounded outputs."""

import hashlib
import io
import json
import math
import zipfile

import cv2 as cv
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from model import EXAMPLES, baseline, features, predict

MAX_FILE = 8 * 1024 * 1024
MAX_PIXELS = 3000000
WARNING = "Experimental visual change only. Clouds, shadows, crops and alignment can produce false signals. Never use for emergency decisions."
cv.setNumThreads(2)


def decode(data, mono=False):
    if len(data) > MAX_FILE:
        raise ValueError("Maximum file size is 8 MiB.")
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "WEBP", "PNG"]) as im:
            if (
                im.width * im.height > MAX_PIXELS
                or min(im.size) < 32
                or max(im.size) > 4096
            ):
                raise ValueError(
                    "Use 32–4096 pixels per side and at most 3 million pixels."
                )
            if getattr(im, "is_animated", False):
                raise ValueError("Use a still image.")
            im = ImageOps.exif_transpose(im)
            if ("A" in im.getbands() or "transparency" in im.info) and im.convert(
                "RGBA"
            ).getchannel("A").getextrema()[0] < 255:
                raise ValueError("Flatten transparent pixels before upload.")
            return np.asarray(im.convert("L" if mono else "RGB"))
    except (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
        SyntaxError,
    ) as exc:
        raise ValueError("Invalid image. Choose a PNG, JPEG or WebP.") from exc


def register(a, b, align):
    h, w = a.shape[:2]
    valid = np.ones((h, w), np.uint8)
    info = {"status": "Unverified", "matches": 0, "inliers": 0, "applied": False}
    if np.array_equal(a, b):
        info.update(status="Identical", offset_px=0)
        return b, valid, info
    sift = cv.SIFT_create(nfeatures=3500, contrastThreshold=0.02)

    def extract(x):
        return sift.detectAndCompute(cv.cvtColor(x, cv.COLOR_RGB2GRAY), None)

    ka, da = extract(a)
    kb, db = extract(b)
    if da is not None and db is not None and len(da) >= 2 and len(db) >= 2:
        matches = cv.BFMatcher(cv.NORM_L2).knnMatch(db, da, k=2)
        good = [x for x, y in matches if x.distance < 0.78 * y.distance]
        info["matches"] = len(good)
        if len(good) >= 10:
            src = np.float32([kb[m.queryIdx].pt for m in good])
            dst = np.float32([ka[m.trainIdx].pt for m in good])
            mat, keep = cv.estimateAffinePartial2D(
                src, dst, method=cv.RANSAC, ransacReprojThreshold=2.5
            )
            if mat is not None:
                count = int(keep.sum())
                info["inliers"] = count
                cover = cv.contourArea(cv.convexHull(dst[keep.ravel() > 0])) / (w * h)
                corners = np.float64([[0, 0], [0, h], [w, h], [w, 0]])
                offset = float(
                    np.max(
                        np.linalg.norm(
                            corners @ mat[:, :2].T + mat[:, 2] - corners, axis=1
                        )
                    )
                )
                info["coverage"] = round(cover, 4)
                if count >= 10 and count >= 0.3 * len(good) and cover >= 0.06:
                    info.update(
                        offset_px=round(offset, 2),
                        status="Close match" if offset <= 2 else "Offset detected",
                    )
                    if align and offset > 2:
                        if offset > min(h, w) * 0.12:
                            raise ValueError(
                                "Offset too large. Register the pair externally."
                            )
                        b = cv.warpAffine(b, mat, (w, h), flags=cv.INTER_LINEAR)
                        valid = (
                            cv.warpAffine(
                                valid * 255, mat, (w, h), flags=cv.INTER_LINEAR
                            )
                            == 255
                        )
                        valid = cv.erode(
                            valid.astype(np.uint8), np.ones((9, 9), np.uint8)
                        )
                        info.update(applied=True, status="Aligned", matrix=mat.tolist())
    if info["status"] == "Unverified" and align:
        raise ValueError(
            "Insufficient matching landmarks. Verify registration externally or turn off alignment."
        )
    return b, valid, info


def validate_bounds(bounds):
    if bounds is None:
        return
    if len(bounds) != 4:
        raise ValueError("Enter west, south, east and north.")
    w, s, e, n = bounds
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90 and e - w <= 180):
        raise ValueError(
            "Provide valid WGS84 bounds without crossing the antimeridian."
        )


def components(score, valid, threshold, minimum, bounds, footprint):
    h, w = score.shape
    kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE, (3, 3))
    raw = (score >= threshold).astype(np.uint8) & valid
    mask = (
        cv.morphologyEx(
            cv.morphologyEx(raw, cv.MORPH_OPEN, kernel), cv.MORPH_CLOSE, kernel
        )
        & valid
    )
    n, labels, stats, _ = cv.connectedComponentsWithStats(mask, connectivity=8)
    ids = np.flatnonzero(stats[1:, cv.CC_STAT_AREA] >= minimum) + 1
    ids = ids[np.argsort(-stats[ids, 4], kind="stable")]
    keep = np.zeros(n, dtype=np.uint8)
    keep[ids] = 1
    mask = keep[labels]
    weights = np.bincount(labels.ravel(), weights=score.ravel(), minlength=n)
    total = int(mask.sum())
    report = {
        "valid_pixels": int(valid.sum()),
        "changed_pixels": total,
        "changed_fraction": total / int(valid.sum()),
        "region_count": len(ids),
        "regions": [],
        "bounds": bounds,
    }
    geo = None
    if bounds:
        west, south, east, north = bounds
        dx = (east - west) / w
        dy = (north - south) / h
        row_area = (
            6371.0088**2
            * math.radians(dx)
            * (-np.diff(np.sin(np.deg2rad(np.linspace(north, south, h + 1)))))
        )
        report["area_km2"] = float(mask.sum(axis=1) @ row_area)
        geo = {"type": "FeatureCollection", "features": []}
    if footprint is not None:
        eligible = (footprint >= 128) & (valid > 0)
        overlap = int((eligible & (mask > 0)).sum())
        report["footprint"] = {
            "valid_pixels": int(eligible.sum()),
            "changed_pixels": overlap,
            "changed_fraction": overlap / int(eligible.sum())
            if eligible.any()
            else None,
        }
    for rank, i in enumerate(ids[:100], 1):
        x, y, bw, bh, pix = map(int, stats[i])
        row = {
            "rank": rank,
            "pixels": pix,
            "mean_score": round(float(weights[i] / pix), 4),
            "box": [x, y, bw, bh],
        }
        report["regions"].append(row)
        if bounds:
            x0, x1 = west + x * dx, west + (x + bw) * dx
            y0, y1 = north - (y + bh) * dy, north - y * dy
            ring = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
            geo["features"].append(
                {
                    "type": "Feature",
                    "geometry": {"type": "Polygon", "coordinates": [ring]},
                    "properties": {
                        "rank": rank,
                        "pixels": pix,
                        "geometry_role": "bounding box",
                        "warning": WARNING,
                    },
                }
            )
    return mask, report, geo


def analyze(
    before,
    after,
    method="difference",
    threshold=None,
    minimum=64,
    align=False,
    bounds=None,
    footprint=None,
):
    validate_bounds(bounds)
    if method not in ("difference", "sindh"):
        raise ValueError("Unknown analysis method.")
    if threshold is None:
        threshold = 0.5 if method == "sindh" else 0.16
    if not 0 < threshold <= 1 or not 1 <= minimum <= 100000:
        raise ValueError("Check threshold and minimum region size.")
    a = decode(before)
    b = decode(after)
    if a.shape != b.shape:
        raise ValueError(
            "The images need identical dimensions after orientation correction."
        )
    fp = decode(footprint, True) if footprint is not None else None
    if fp is not None and fp.shape != a.shape[:2]:
        raise ValueError("The footprint mask must match the earlier image.")
    b, valid, reg = register(a, b, align)
    if method == "sindh":
        score = predict(features(a, b))
        # Avoid counting identical neighborhoods as new signals.
        score[baseline(a, b) < 0.025] = 0
    else:
        score = baseline(a, b)
    mask, report, geo = components(score, valid, threshold, minimum, bounds, fp)
    report.update(
        width=a.shape[1],
        height=a.shape[0],
        method=method,
        threshold=threshold,
        minimum=minimum,
        registration=reg,
        warning=WARNING,
        inputs=[
            hashlib.sha256(i).hexdigest()
            for i in (before, after, footprint)
            if i is not None
        ],
    )
    overlay = b.copy()
    overlay[mask > 0] = (0.33 * b[mask > 0] + 0.67 * np.array([255, 145, 38])).astype(
        np.uint8
    )
    overlay[valid == 0] = [38, 46, 52]
    return {
        "before": a,
        "after": b,
        "overlay": overlay,
        "mask": mask * 255,
        "valid": valid * 255,
        "report": report,
        "geo": geo,
    }


def demo():
    return tuple(
        (EXAMPLES / (key + ".webp")).read_bytes() for key in ("before", "after")
    )


def png(array):
    out = io.BytesIO()
    Image.fromarray(array).save(out, format="PNG", compress_level=2)
    return out.getvalue()


def geotiff(result):
    import tifffile

    m = result["mask"].copy()
    m[result["valid"] == 0] = 127
    h, w = m.shape
    west, south, east, north = result["report"]["bounds"]
    out = io.BytesIO()
    keys = (1, 1, 0, 3, 1024, 0, 1, 2, 1025, 0, 1, 1, 2048, 0, 1, 4326)
    tifffile.imwrite(
        out,
        m,
        metadata=None,
        extratags=[
            (33550, "d", 3, ((east - west) / w, (north - south) / h, 0.0), False),
            (33922, "d", 6, (0.0, 0.0, 0.0, west, north, 0.0), False),
            (34735, "H", len(keys), keys, False),
            (42113, "s", 0, "127", False),
        ],
    )
    return out.getvalue()


def files(result):
    for k in ("mask", "valid", "overlay"):
        yield k + ".png", png(result[k])
    yield (
        "report.json",
        json.dumps(result["report"], indent=2, allow_nan=False).encode(),
    )
    if result["geo"] is not None:
        yield "regions.geojson", json.dumps(result["geo"], indent=2).encode()
        yield "change.tif", geotiff(result)


def archive(result):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name, data in files(result):
            bundle.writestr(name, data)
    return buf.getvalue()
