"""Exercise the local demo, controls, georeferenced uploads and exports."""

import io
import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import httpx
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright


def check(p, tmp):
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.set_default_timeout(75000)
    p.goto("http://127.0.0.1:8007")
    p.locator("#percent").filter(has_text="%").wait_for()
    assert p.inner_text("#error") == ""
    p.screenshot(path="docs/dashboard.jpg", quality=91)
    p.click("#about")
    p.locator("#body").filter(has_text="Classifier").wait_for()
    assert p.locator("#body button").count() == 11
    p.locator("#body button").first.click()
    assert not p.is_checked("#highlight")
    p.click("#regions")
    p.locator("#body button").nth(1).click()
    p.click("#fit")
    p.click("#plus")
    p.click("#minus")
    p.click("[data-layer=compare]")
    p.uncheck("#highlight")
    p.fill("#minimum", "400")
    assert p.is_disabled("#download")
    with p.expect_response("**/api/analyze") as r:
        p.click("#apply")
    assert r.value.ok
    p.locator("#busy").wait_for(state="hidden")
    p.click("#new")
    img = Image.new("RGB", (160, 120), "black")
    img.save(tmp / "a.png")
    ImageDraw.Draw(img).rectangle((40, 40, 89, 79), fill="white")
    img.save(tmp / "b.png")
    for name, path in [("before", "a.png"), ("after", "b.png"), ("footprint", "b.png")]:
        if name == "footprint":
            p.click("summary")
        p.set_input_files("[name=" + name + "]", tmp / path)
    p.fill("[name=bounds]", "67,26,67.1,26.1")
    p.click("#run")
    p.locator("#extra").filter(has_text="footprint overlap").wait_for()
    assert p.inner_text("#count") == "1"
    p.click("[data-layer=mask]")
    with p.expect_download() as download:
        p.click("#download")
    with zipfile.ZipFile(download.value.path()) as files:
        r = json.loads(files.read("report.json"))
        assert r["footprint"]["valid_pixels"] == 2000 and r["area_km2"] > 0
        assert len(json.loads(files.read("regions.geojson"))["features"]) == 1
        assert Image.open(io.BytesIO(files.read("mask.png"))).size == (160, 120)
        assert "change.tif" in files.namelist()
    p.set_viewport_size({"width": 390, "height": 844})
    assert p.evaluate("document.body.scrollWidth") <= 390
    assert not errors, errors
    print("Browser checks passed")


if __name__ == "__main__":
    proc = subprocess.Popen([sys.executable, "app.py"])
    try:
        for i in range(100):
            if proc.poll() is not None:
                raise RuntimeError("Server failed to start")
            try:
                if httpx.get("http://127.0.0.1:8007/", trust_env=False).is_success:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.2)
        with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
            browser = pw.chromium.launch(
                executable_path=os.getenv("CHROME_BIN"), args=["--disable-gpu"]
            )
            try:
                check(
                    browser.new_page(viewport={"width": 1440, "height": 1020}),
                    Path(tmp),
                )
            finally:
                browser.close()
    finally:
        proc.terminate()
        proc.wait()
