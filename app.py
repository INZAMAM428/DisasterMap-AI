"""DisasterMap AI local dashboard and CLI."""

import argparse
import base64
import io
import json
import sys
import threading
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from starlette.middleware.trustedhost import TrustedHostMiddleware

from analysis import MAX_FILE, analyze, archive, demo, files, png
from model import BASE, EXAMPLES

app = FastAPI(title="DisasterMap AI", docs_url=None, redoc_url=None)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
)
work = threading.BoundedSemaphore(1)


@app.middleware("http")
async def policy(request: Request, call_next):
    if request.method == "POST":
        local = str(request.base_url).rstrip("/")
        if (
            request.headers.get("origin", local) != local
            or request.headers.get("x-disastermap") != "1"
        ):
            return JSONResponse({"detail": "Use the local dashboard."}, 403)
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or int(size) > 3 * MAX_FILE + 65536:
            return JSONResponse({"detail": "Invalid or oversized upload."}, 413)
    res = await call_next(request)
    res.headers["Cache-Control"] = "no-store"
    res.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data: blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    )
    return res


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Check the comparison parameters."}, 422)


@app.get("/api/health")
def health():
    return {"ready": (BASE / "weights.json").is_file()}


@app.get("/api/metrics")
def metrics():
    return json.loads((EXAMPLES / "metrics.json").read_text())


def preview(array):
    b = io.BytesIO()
    Image.fromarray(array).save(b, format="JPEG", quality=92)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def read_upload(item):
    return item.file.read(MAX_FILE + 1) if item else None


@app.post("/api/analyze")
def process(
    before: Annotated[UploadFile | None, File()] = None,
    after: Annotated[UploadFile | None, File()] = None,
    footprint: Annotated[UploadFile | None, File()] = None,
    sample: bool = Form(False),
    method: str = Form("difference"),
    threshold: float | None = Form(None),
    minimum: int = Form(64),
    align: bool = Form(False),
    bounds: str = Form(""),
    download: bool = Form(False),
):
    if not work.acquire(blocking=False):
        raise HTTPException(429, "One analysis is already running.")
    try:
        if sample:
            if any([before, after, footprint, bounds]):
                raise ValueError("The demo cannot be combined with user inputs.")
            a, b = demo()
        elif before and after:
            a, b = read_upload(before), read_upload(after)
        else:
            raise ValueError("Choose both images.")
        try:
            extent = [float(v) for v in bounds.split(",")] if bounds else None
        except ValueError:
            raise ValueError(
                "Use decimal coordinates in west, south, east, north order."
            ) from None
        result = analyze(
            a, b, method, threshold, minimum, align, extent, read_upload(footprint)
        )
        if download:
            return Response(
                archive(result),
                media_type="application/zip",
                headers={
                    "Content-Disposition": 'attachment; filename="disastermap.zip"'
                },
            )
        return {
            "report": result["report"],
            "before": preview(result["before"]),
            "after": preview(result["after"]),
            "overlay": preview(result["overlay"]),
            "mask": "data:image/png;base64,"
            + base64.b64encode(png(result["mask"])).decode(),
        }
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    finally:
        work.release()


app.mount("/", StaticFiles(directory=BASE / "web", html=True))


def command():
    if len(sys.argv) == 1:
        import uvicorn

        uvicorn.run(app, host="127.0.0.1", port=8007)
        return
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--demo", action="store_true")
    for k in ["before", "after", "footprint"]:
        p.add_argument("--" + k, type=Path)
    p.add_argument("--bounds", type=float, nargs=4, metavar=("W", "S", "E", "N"))
    p.add_argument("--align", action="store_true")
    p.add_argument("--method", choices=["sindh", "difference"])
    p.add_argument("--threshold", type=float)
    p.add_argument("--minimum", type=int, default=64)
    p.add_argument("--out", type=Path, default=Path("outputs"))
    args = p.parse_args()

    def read(path):
        if path.stat().st_size > MAX_FILE:
            p.error("File exceeds 8 MiB.")
        return path.read_bytes()

    try:
        if args.demo:
            if any([args.before, args.after, args.bounds, args.footprint]):
                p.error("Do not supply other images or bounds with --demo.")
            a, b = demo()
        elif args.before and args.after:
            a, b = read(args.before), read(args.after)
        else:
            p.error("Supply --demo or both image paths.")
        method = args.method or ("sindh" if args.demo else "difference")
        result = analyze(
            a,
            b,
            method,
            args.threshold,
            args.minimum,
            args.align,
            args.bounds,
            read(args.footprint) if args.footprint else None,
        )
        args.out.mkdir(parents=True, exist_ok=False)
        for name, data in files(result):
            (args.out / name).write_bytes(data)
        print(
            json.dumps(
                {k: v for k, v in result["report"].items() if k != "regions"}, indent=2
            )
        )
    except (OSError, ValueError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    command()
