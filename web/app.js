const $ = (id) => document.getElementById(id);
const canvas = $("canvas"),
  ctx = canvas.getContext("2d");
let report,
  images,
  source,
  layer = "compare",
  scale = 1,
  cx = 0,
  cy = 0,
  drag,
  region,
  last,
  busy = false;
const fmt = (n) => n.toLocaleString("en-US");
const pct = (n) => (n == null ? "n/a" : (100 * n).toFixed(2) + "%");
function add(p, t, v) {
  const e = document.createElement(t);
  e.textContent = v;
  p.append(e);
  return e;
}
function size() {
  return [canvas.clientWidth, canvas.clientHeight];
}
function draw() {
  if (!images) return;
  const [w, h] = size(),
    d = window.devicePixelRatio || 1;
  if (!w || !h) return;
  canvas.width = Math.round(w * d);
  canvas.height = Math.round(h * d);
  ctx.scale(d, d);
  const sw = report.width * scale,
    sh = report.height * scale;
  const x = w / 2 - cx * scale,
    y = h / 2 - cy * scale;
  const render = (k) => ctx.drawImage(images[k], x, y, sw, sh);
  if (layer === "compare") {
    render("before");
    const split = (w * Number($("split").value)) / 100;
    ctx.save();
    ctx.beginPath();
    ctx.rect(split, 0, w - split, h);
    ctx.clip();
    render($("highlight").checked ? "overlay" : "after");
    ctx.restore();
    ctx.strokeStyle = "white";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(split, 0);
    ctx.lineTo(split, h);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(split, h / 2, 18, 0, Math.PI * 2);
    ctx.fillStyle = "#ffffff";
    ctx.fill();
    ctx.fillStyle = "#182336";
    ctx.font = "bold 19px system-ui";
    ctx.textAlign = "center";
    ctx.fillText("‹ ›", split, h / 2 + 6);
  } else render(layer);
  if (region) {
    const [rx, ry, rw, rh] = region;
    ctx.strokeStyle = "#fff";
    ctx.lineWidth = 2;
    ctx.setLineDash([7, 4]);
    ctx.strokeRect(x + rx * scale, y + ry * scale, rw * scale, rh * scale);
  }
}
function fit(fill = false) {
  if (!report) return;
  const [w, h] = size();
  scale = (fill ? Math.max : Math.min)(w / report.width, h / report.height);
  cx = report.width / 2;
  cy = report.height / 2;
  region = null;
  draw();
}
function zoom(mult, px = canvas.clientWidth / 2, py = canvas.clientHeight / 2) {
  if (!report) return;
  const [w, h] = size(),
    old = scale;
  scale = Math.min(
    Math.max(20, Math.max(w / report.width, h / report.height) * 4),
    Math.max(0.5 * Math.min(w / report.width, h / report.height), old * mult),
  );
  cx += (px - w / 2) * (1 / old - 1 / scale);
  cy += (py - h / 2) * (1 / old - 1 / scale);
  clamp();
}
function clamp() {
  cx = Math.max(0, Math.min(report.width, cx));
  cy = Math.max(0, Math.min(report.height, cy));
  draw();
}
function choose(mode) {
  layer = mode;
  region = null;
  document
    .querySelectorAll("[data-layer]")
    .forEach((el) => el.classList.toggle("active", el.dataset.layer === mode));
  $("before").hidden = !["compare", "before"].includes(mode);
  $("after").hidden = mode === "before";
  $("before").textContent = source?.sample ? "04 Aug 2022" : "Earlier";
  $("after").textContent =
    mode === "mask" ? "Change mask" : source?.sample ? "28 Aug 2022" : "Later";
  $("slider").hidden = mode !== "compare";
  $("highlight").parentElement.hidden = mode !== "compare";
  $("legend").hidden = !(
    mode === "overlay" ||
    (mode === "compare" && $("highlight").checked)
  );
  draw();
}
document
  .querySelectorAll("[data-layer]")
  .forEach((el) => (el.onclick = () => choose(el.dataset.layer)));
$("highlight").onchange = () => choose(layer);
$("fit").onclick = () => fit();
$("plus").onclick = () => zoom(1.4);
$("minus").onclick = () => zoom(1 / 1.4);
$("split").oninput = draw;
new ResizeObserver(draw).observe(canvas);
canvas.onwheel = (e) => {
  e.preventDefault();
  zoom(e.deltaY < 0 ? 1.16 : 1 / 1.16, e.offsetX, e.offsetY);
};
canvas.onpointerdown = (e) => {
  if (!report) return;
  canvas.setPointerCapture(e.pointerId);
  drag = {
    x: e.offsetX,
    y: e.offsetY,
    cx,
    cy,
    split:
      layer === "compare" &&
      Math.abs(e.offsetX - (canvas.clientWidth * $("split").value) / 100) < 25,
  };
};
canvas.onlostpointercapture = () => (drag = null);
canvas.onpointermove = (e) => {
  if (!report) return;
  const [w, h] = size();
  if (drag) {
    if (drag.split) {
      $("split").value = (e.offsetX / w) * 100;
      draw();
    } else {
      cx = drag.cx + (drag.x - e.offsetX) / scale;
      cy = drag.cy + (drag.y - e.offsetY) / scale;
      clamp();
    }
  }
  const x = Math.floor(cx + (e.offsetX - w / 2) / scale),
    y = Math.floor(cy + (e.offsetY - h / 2) / scale);
  if (x < 0 || x >= report.width || y < 0 || y >= report.height) {
    $("coords").textContent = "Outside scene";
    return;
  }
  if (report.bounds) {
    const [west, south, east, north] = report.bounds;
    $("coords").textContent =
      (north - ((north - south) * (y + 0.5)) / report.height).toFixed(5) +
      ", " +
      (west + ((east - west) * (x + 0.5)) / report.width).toFixed(5);
  } else $("coords").textContent = "x " + x + " · y " + y + " px";
};
canvas.onpointerleave = () =>
  ($("coords").textContent = "Drag to pan · Scroll to zoom");
canvas.onkeydown = (e) => {
  if (!report) return;
  if (e.key === "+" || e.key === "=") zoom(1.25);
  if (e.key === "-") zoom(0.8);
  if (e.key.startsWith("Arrow")) {
    e.preventDefault();
    cx += (50 / scale) * ((e.key === "ArrowRight") - (e.key === "ArrowLeft"));
    cy += (50 / scale) * ((e.key === "ArrowDown") - (e.key === "ArrowUp"));
    clamp();
  }
};
function panel(title) {
  $("heading").textContent = title;
  $("body").replaceChildren();
  $("info").showModal();
  return $("body");
}
document
  .querySelectorAll(".close")
  .forEach((b) => (b.onclick = () => b.closest("dialog").close()));
$("regions").onclick = () => {
  if (!report) return;
  const body = panel("Connected regions");
  add(
    body,
    "p",
    "Showing " +
      report.regions.length +
      " of " +
      report.region_count +
      " regions by pixel count. Choose one to locate its bounding box. Scores are averages, not damage probabilities.",
  );
  for (const r of report.regions) {
    const el = add(
      body,
      "button",
      "#" +
        r.rank +
        "   ·   " +
        fmt(r.pixels) +
        " pixels   ·   " +
        r.mean_score.toFixed(3) +
        " mean score",
    );
    el.onclick = () => {
      $("info").close();
      choose("overlay");
      region = r.box;
      const [x, y, w, h] = r.box;
      cx = x + w / 2;
      cy = y + h / 2;
      scale = 0.8 * Math.min(canvas.clientWidth / w, canvas.clientHeight / h);
      draw();
      canvas.scrollIntoView({ block: "center" });
    };
  }
};
$("reg").onclick = () => {
  if (!report) return;
  const b = panel("Registration · " + report.registration.status),
    r = report.registration;
  add(
    b,
    "p",
    r.inliers + " inliers among " + r.matches + " candidate landmark matches.",
  );
  if (r.offset_px != null)
    add(
      b,
      "p",
      "Estimated maximum corner displacement before correction · " +
        r.offset_px +
        " px.",
    );
  add(
    b,
    "p",
    r.applied
      ? "The later image was warped onto the earlier grid. Gray edges are excluded."
      : "No geometric correction was applied.",
  );
  add(
    b,
    "p",
    "Landmarks may cluster in one part of an image. Check individual locations before interpreting a highlighted region.",
  );
};
$("about").onclick = async () => {
  const b = panel("Model and data");
  add(
    b,
    "p",
    "The Sindh demo uses false-color Landsat 8 and 9 images from 4 and 28 August 2022. A small logistic classifier flags new blue or cyan appearance. Colors can also change because of cloud cover or the way an image is processed.",
  );
  const a = add(
    b,
    "a",
    "NASA Earth Observatory · Joshua Stevens / USGS Landsat →",
  );
  a.href =
    "https://science.nasa.gov/earth/earth-observatory/devastating-floods-in-pakistan-150279/";
  a.target = "_blank";
  a.rel = "noreferrer";
  add(
    b,
    "p",
    "The general method measures average absolute channel differences. Use it for other aligned images. User bounds enable area estimates, GeoTIFF and GeoJSON bounding boxes. No coordinates are assumed for the demo.",
  );
  const r = await (await fetch("/api/metrics")).json();
  add(b, "h3", "Point evaluation");
  add(
    b,
    "p",
    r.training_points +
      " northern training locations · " +
      r.test_points +
      " southern test locations. Visual labels from one image pair, without independent flood surveys.",
  );
  for (const [k, v] of [
    ["Classifier", r.logistic],
    ["Difference", r.absolute_change],
  ])
    add(b, "p", k + " · F1 " + v.f1.toFixed(3) + " · IoU " + v.iou.toFixed(3));
  if (source?.sample) {
    add(b, "h3", "Inspect classifier errors");
    add(
      b,
      "p",
      "Recorded at threshold 0.50 before mask cleanup. Select a location and drag the divider across the white square to compare the original images.",
    );
    for (const point of r.errors) {
      const go = add(
        b,
        "button",
        point.kind +
          " · (" +
          point.x +
          ", " +
          point.y +
          ") · score " +
          point.score.toFixed(3),
      );
      go.onclick = () => {
        $("info").close();
        $("highlight").checked = false;
        $("split").value = 36;
        choose("compare");
        cx = point.x + 0.5;
        cy = point.y + 0.5;
        scale = 3;
        region = [point.x - 4, point.y - 4, 9, 9];
        draw();
        canvas.scrollIntoView({ block: "center" });
      };
    }
  }
};
function payload(input, opts, download = false) {
  const form = new FormData();
  for (const [k, v] of Object.entries({ ...input, ...opts, download }))
    if (v !== null && v !== "") form.append(k, v);
  return form;
}
async function send(input, opts, download = false) {
  const res = await fetch("/api/analyze", {
    method: "POST",
    headers: { "X-DisasterMap": "1" },
    body: payload(input, opts, download),
  });
  if (!res.ok)
    throw Error((await res.json()).detail || "Could not compare these images.");
  return download ? res.blob() : res.json();
}
function updateBusy(value) {
  busy = value;
  for (const k of [
    "download",
    "apply",
    "demo",
    "new",
    "run",
    "method",
    "threshold",
    "minimum",
    "align",
  ])
    $(k).disabled = value;
  $("busy").hidden = !value;
  $("run").textContent = value ? "Analyzing…" : "Analyze pair";
}
function options() {
  return {
    method: $("method").value,
    threshold: +$("threshold").value,
    minimum: +$("minimum").value,
    align: $("align").checked,
  };
}
function dirty() {
  if (!report) return;
  const changed = JSON.stringify(options()) !== JSON.stringify(last);
  $("apply").textContent = changed ? "Apply changes" : "Update analysis";
  $("download").disabled = changed || busy;
}
$("settings").oninput = () => {
  $("value").textContent = (+$("threshold").value).toFixed(2);
  dirty();
};
$("method").onchange = () => {
  $("threshold").value = $("method").value === "sindh" ? 0.5 : 0.16;
  $("settings").oninput();
};
async function run(input, opts, fresh) {
  if (busy) return;
  updateBusy(true);
  $("error").textContent = "";
  $("problem").textContent = "";
  try {
    const data = await send(input, opts);
    const pics = {};
    await Promise.all(
      ["before", "after", "overlay", "mask"].map(async (k) => {
        const img = new Image();
        img.src = data[k];
        await img.decode();
        pics[k] = img;
      }),
    );
    images = pics;
    report = data.report;
    source = input;
    last = opts;
    if ($("upload").open) $("upload").close();
    $("method").value = opts.method;
    $("threshold").value = opts.threshold;
    $("minimum").value = opts.minimum;
    $("align").checked = opts.align;
    $("method").querySelector("[value=sindh]").disabled = !source.sample;
    $("value").textContent = opts.threshold.toFixed(2);
    $("tag").textContent = input.sample
      ? "Satellite change detection  /  Demo"
      : "Local comparison";
    $("title").textContent = input.sample
      ? "Sindh, Pakistan"
      : "Image comparison";
    $("meta").textContent =
      (input.sample
        ? "Landsat 8 & 9 · False color"
        : input.before.name + " → " + input.after.name) +
      " · " +
      report.width +
      " × " +
      report.height +
      " px";
    $("credit").hidden = !input.sample;
    $("percent").textContent = pct(report.changed_fraction);
    $("bar").style.width = pct(report.changed_fraction);
    $("pixels").textContent = fmt(report.changed_pixels);
    $("count").textContent = fmt(report.region_count);
    $("reg").textContent = report.registration.status + " →";
    const notes = [];
    if (report.area_km2 != null)
      notes.push("Approx. " + report.area_km2.toFixed(3) + " km² flagged");
    if (report.footprint)
      notes.push(pct(report.footprint.changed_fraction) + " footprint overlap");
    if (["Unverified", "Offset detected"].includes(report.registration.status))
      notes.push("Verify image alignment before interpretation.");
    $("extra").textContent = notes.join(" · ");
    if (fresh) {
      $("split").value = 39;
      $("highlight").checked = true;
      choose("compare");
      fit(input.sample);
    } else choose(layer);
  } catch (e) {
    $($("upload").open ? "problem" : "error").textContent = e.message;
  } finally {
    updateBusy(false);
    if (!report) {
      $("download").disabled = true;
      $("apply").disabled = true;
    }
    dirty();
  }
}
$("new").onclick = () => {
  $("problem").textContent = "";
  $("upload").showModal();
};
$("pair").onsubmit = (e) => {
  e.preventDefault();
  const form = new FormData(e.target);
  const files = Object.fromEntries(form.entries());
  if (!files.footprint.size) delete files.footprint;
  files.bounds = files.bounds.trim();
  run(
    files,
    { method: "difference", threshold: 0.16, minimum: 64, align: false },
    true,
  );
};
$("settings").onsubmit = (e) => {
  e.preventDefault();
  run(source, options(), false);
};
$("download").onclick = async () => {
  updateBusy(true);
  try {
    const data = await send(source, last, true);
    const a = document.createElement("a");
    a.href = URL.createObjectURL(data);
    a.download = "disastermap.zip";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  } catch (e) {
    $("error").textContent = e.message;
  } finally {
    updateBusy(false);
    dirty();
  }
};
$("demo").onclick = () =>
  run(
    { sample: true },
    { method: "sindh", threshold: 0.5, minimum: 64, align: false },
    true,
  );
$("demo").click();
