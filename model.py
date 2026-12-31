"""Apply a small logistic pixel classifier without a model runtime."""

import json
from pathlib import Path

import cv2 as cv
import numpy as np

BASE = Path(__file__).resolve().parent
EXAMPLES = BASE / "examples"
FEATURES = [
    "r0",
    "g0",
    "b0",
    "r1",
    "g1",
    "b1",
    "blue0",
    "blue1",
    "blue_gain",
    "green_loss",
    "mean_absolute_change",
]


def features(a, b):
    def channels(x):
        img = cv.GaussianBlur(x, (9, 9), 2).astype(np.float32) / 255
        return cv.split(img)

    r, g, z = channels(a)
    u, v, w = channels(b)
    old = z - np.maximum(r, g)
    new = w - np.maximum(u, v)
    delta = (np.abs(u - r) + np.abs(v - g) + np.abs(w - z)) / 3
    return np.stack([r, g, z, u, v, w, old, new, new - old, g - v, delta], axis=-1)


def predict(x, weights=None):
    if weights is None:
        weights = json.loads((BASE / "weights.json").read_text())
    if weights["features"] != FEATURES:
        raise ValueError("Unexpected feature order.")
    logit = (
        np.einsum(
            "...f,f->...", x, np.asarray(weights["coefficients"], dtype=np.float32)
        )
        + weights["intercept"]
    )
    return 1 / (1 + np.exp(-np.clip(logit, -40, 40)))


def baseline(a, b):
    return cv.GaussianBlur(
        cv.absdiff(a, b).astype(np.float32).mean(axis=2) / 255, (9, 9), 2
    )
