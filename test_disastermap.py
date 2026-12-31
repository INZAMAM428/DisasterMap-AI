import hashlib
import io
import json
import math
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import cv2 as cv
import numpy as np
import tifffile
from fastapi.testclient import TestClient

from analysis import analyze, decode, demo, geotiff, png, register, validate_bounds
from app import app
from model import EXAMPLES, baseline, features, predict


def fixture():
    x = np.zeros((120, 160, 3), np.uint8)
    y = x.copy()
    y[40:80, 40:90] = 255
    return png(x), png(y)


class Tests(unittest.TestCase):
    def test_identity(self):
        a, _ = fixture()
        for method in ["difference", "sindh"]:
            r = analyze(a, a, method)
            self.assertEqual(r["report"]["changed_pixels"], 0)
            self.assertEqual(r["report"]["registration"]["status"], "Identical")
            self.assertIsNone(r["geo"])

    def test_square(self):
        a, b = fixture()
        r = analyze(a, b, threshold=0.5, footprint=b)
        truth = decode(b, True) > 0
        guessed = r["mask"] > 0
        iou = (guessed & truth).sum() / (guessed | truth).sum()
        self.assertGreater(iou, 0.97)
        self.assertEqual(r["report"]["region_count"], 1)
        self.assertEqual(r["report"]["footprint"]["valid_pixels"], 2000)
        self.assertGreater(r["report"]["footprint"]["changed_fraction"], 0.97)
        self.assertEqual(r["report"]["changed_pixels"], int(guessed.sum()))
        self.assertEqual(r["report"]["regions"][0]["box"], [40, 40, 50, 40])

    def test_minimum(self):
        r = analyze(*fixture(), minimum=5000)
        self.assertFalse(r["mask"].any())

    def test_empty_footprints(self):
        a, b = fixture()
        r = analyze(a, b, footprint=a)
        self.assertIsNone(r["report"]["footprint"]["changed_fraction"])

    def test_invalid_inputs(self):
        a, b = fixture()
        small = png(np.zeros((64, 64), np.uint8))
        for pair in [
            (a, small),
            (a, b"unknown"),
            (b"", a),
            (a, png(np.zeros((10, 10), np.uint8))),
            (a, png(np.zeros((120, 160, 4), np.uint8))),
        ]:
            with self.assertRaises(ValueError):
                analyze(*pair)
        for args in [
            {"minimum": 0},
            {"threshold": float("nan")},
            {"method": "invalid"},
            {"footprint": small},
        ]:
            with self.assertRaises(ValueError):
                analyze(a, b, **args)

    def test_bounds(self):
        for bounds in [
            [1, 2, 3],
            [0, 95, 10, 96],
            [170, 4, -170, 6],
            [0, 0, 0, 1],
            [float("nan"), 0, 2, 2],
        ]:
            with self.assertRaises(ValueError):
                validate_bounds(bounds)

    def test_geotiff(self):
        r = analyze(*fixture(), bounds=[10, 20, 11.6, 21.2], threshold=0.5)
        ring = r["geo"]["features"][0]["geometry"]["coordinates"][0]
        np.testing.assert_allclose(
            ring, [[10.4, 20.4], [10.9, 20.4], [10.9, 20.8], [10.4, 20.8], [10.4, 20.4]]
        )
        with tifffile.TiffFile(io.BytesIO(geotiff(r))) as f:
            page = f.pages[0]
            self.assertEqual(page.tags[34735].value[-1], 4326)
            self.assertEqual(page.tags[33922].value[3:5], (10.0, 21.2))
            np.testing.assert_allclose(page.tags[33550].value[:2], [0.01, 0.01])
            np.testing.assert_array_equal(page.asarray(), r["mask"])

    def test_surface_area(self):
        a, _ = fixture()
        b = png(np.full((120, 160, 3), 255, np.uint8))
        r = analyze(a, b, bounds=[10, 0, 11, 1])
        expected = 6371.0088**2 * math.radians(1) * math.sin(math.radians(1))
        self.assertAlmostEqual(r["report"]["area_km2"], expected, 6)

    def test_unknown_registration(self):
        a, b = fixture()
        self.assertEqual(
            analyze(a, b)["report"]["registration"]["status"], "Unverified"
        )
        with self.assertRaises(ValueError):
            analyze(a, b, align=True)

    def test_translation(self):
        a = np.random.default_rng(44).integers(0, 256, (360, 420, 3), dtype=np.uint8)
        b = cv.warpAffine(a, np.float32([[1, 0, 10], [0, 1, -6]]), (420, 360))
        adjusted, valid, info = register(a, b, True)
        self.assertTrue(info["applied"])
        self.assertAlmostEqual(info["offset_px"], math.hypot(10, 6), delta=0.5)
        self.assertLess(valid.mean(), 1)
        self.assertLess(np.abs(adjusted.astype(float) - a)[valid > 0].mean(), 5)
        self.assertFalse(valid[:, -1].any())

    def test_recorded_model(self):
        metrics = json.loads((EXAMPLES / "metrics.json").read_text())
        for key, digest in metrics["inputs"].items():
            self.assertEqual(
                hashlib.sha256((EXAMPLES / key).read_bytes()).hexdigest(), digest
            )
        a, b = map(decode, demo())
        raw = baseline(a, b)
        pred = predict(features(a, b))
        pred[raw < 0.025] = 0
        labels = json.loads((EXAMPLES / "labels.json").read_text())
        for name, scores in [("logistic", pred), ("absolute_change", raw)]:
            actual = metrics[name]
            for kind, key in [("positive", "tp"), ("negative", "fp")]:
                coords = [
                    (770 + int(c[1:]) * 60, 30 + (ord(c[0]) - 65) * 60)
                    for c in labels["test"][kind].split()
                ]
                hits = sum(scores[y, x] >= actual["threshold"] for y, x in coords)
                self.assertEqual(hits, actual[key])
            self.assertAlmostEqual(
                actual["f1"],
                2 * actual["tp"] / (2 * actual["tp"] + actual["fp"] + actual["fn"]),
            )

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for n, data in zip(["a", "b"], fixture()):
                (root / (n + ".png")).write_bytes(data)
            cmd = [
                sys.executable,
                "app.py",
                "--before",
                str(root / "a.png"),
                "--after",
                str(root / "b.png"),
                "--out",
                str(root / "out"),
            ]
            subprocess.run(cmd, capture_output=True, check=True)
            self.assertTrue((root / "out" / "report.json").exists())
            self.assertEqual(
                subprocess.run(cmd, capture_output=True, check=False).returncode, 2
            )


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))
        self.headers = {"x-disastermap": "1"}
        a, b = fixture()
        self.inputs = {
            "before": ("a.png", a, "image/png"),
            "after": ("b.png", b, "image/png"),
        }

    def test_headers(self):
        self.assertEqual(self.client.post("/api/analyze").status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/analyze",
                headers={**self.headers, "origin": "https://other.invalid"},
            ).status_code,
            403,
        )
        self.assertEqual(self.client.get("/api/health").json(), {"ready": True})

    def test_bad_requests(self):
        for data in [
            {"sample": True},
            {"threshold": -1},
            {"bounds": "invalid"},
            {"minimum": "abc"},
        ]:
            self.assertEqual(
                self.client.post(
                    "/api/analyze", headers=self.headers, files=self.inputs, data=data
                ).status_code,
                422,
            )

    def test_archive(self):
        res = self.client.post(
            "/api/analyze",
            headers=self.headers,
            files=self.inputs,
            data={"download": True},
        )
        self.assertEqual(res.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(res.content)) as f:
            self.assertEqual(
                set(f.namelist()),
                {"mask.png", "valid.png", "overlay.png", "report.json"},
            )
