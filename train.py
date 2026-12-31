"""Fit on northern samples. Evaluate both methods on a separate southern grid."""

import hashlib
import json

import numpy as np
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix
from sklearn.preprocessing import StandardScaler

from model import BASE, EXAMPLES, FEATURES, baseline, features, predict


def samples(name):
    data = json.loads((EXAMPLES / "labels.json").read_text())
    grid = data["grid"]
    coords = []
    labels = []
    for label, key in [(1, "positive"), (0, "negative")]:
        for cell in data[name][key].split():
            x = grid["origin_x"] + (ord(cell[0]) - ord("A")) * grid["stride"]
            y = grid[name + "_y"] + int(cell[1:]) * grid["stride"]
            coords.append((y, x))
            labels.append(label)
    assert len(set(coords)) == len(coords)
    return np.array(coords).T, np.asarray(labels)


def metrics(y, scores, threshold):
    tn, fp, fn, tp = map(
        int, confusion_matrix(y, scores >= threshold, labels=[0, 1]).ravel()
    )
    return {
        "threshold": threshold,
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "precision": tp / max(1, tp + fp),
        "recall": tp / max(1, tp + fn),
        "f1": 2 * tp / max(1, 2 * tp + fp + fn),
        "iou": tp / max(1, tp + fp + fn),
    }


def run():
    a, b = [
        np.asarray(Image.open(EXAMPLES / (n + ".webp")).convert("RGB"))
        for n in ("before", "after")
    ]
    x = features(a, b)
    tr, y = samples("train")
    te, t = samples("test")
    assert tr[0].max() + 8 < te[0].min()
    train = x[tuple(tr)].astype(float)
    scaler = StandardScaler().fit(train)
    clf = LogisticRegression(C=0.7, class_weight="balanced", max_iter=500).fit(
        scaler.transform(train), y
    )
    coef = clf.coef_[0] / scaler.scale_
    weights = {
        "features": FEATURES,
        "coefficients": coef.tolist(),
        "intercept": float(clf.intercept_[0] - scaler.mean_ @ coef),
    }
    scores = predict(x, weights)
    scores[baseline(a, b) < 0.025] = 0
    raw = baseline(a, b)
    thresholds = np.arange(1, 50) / 100
    tuned = max(thresholds, key=lambda h: metrics(y, raw[tuple(tr)], float(h))["f1"])
    results = {
        "errors": [
            {
                "x": int(col),
                "y": int(row),
                "score": round(float(scores[row, col]), 4),
                "kind": "Missed change" if truth else "False positive",
            }
            for (row, col), truth in zip(te.T, t)
            if (scores[row, col] >= 0.5) != bool(truth)
        ],
        "training_points": len(y),
        "test_points": len(t),
        "test_positives": int(t.sum()),
        "logistic": metrics(t, scores[tuple(te)], 0.5),
        "absolute_change": metrics(t, raw[tuple(te)], float(tuned)),
        "inputs": {
            f: hashlib.sha256((EXAMPLES / f).read_bytes()).hexdigest()
            for f in ("before.webp", "after.webp", "labels.json")
        },
    }
    for path, value in [
        (BASE / "weights.json", weights),
        (EXAMPLES / "metrics.json", results),
    ]:
        path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    run()
