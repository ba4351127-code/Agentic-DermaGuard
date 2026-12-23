import { $, esc, record } from "./client.js";
const types = {
  gradcam_heatmap: "Grad-CAM",
  quality_overlay: "Quality defects",
  segmentation_mask: "Lesion boundary",
};
function boundary(img) {
  const canvas = document.createElement("canvas");
  canvas.width = img.naturalWidth;
  canvas.height = img.naturalHeight;
  const pen = canvas.getContext("2d");
  pen.drawImage(img, 0, 0);
  const frame = pen.getImageData(0, 0, canvas.width, canvas.height),
    bytes = frame.data;
  const w = canvas.width,
    h = canvas.height,
    mask = new Uint8Array(w * h);
  for (let i = 0; i < mask.length; i++) mask[i] = bytes[i * 4] > 0;
  for (let i = 0; i < mask.length; i++) {
    const x = i % w,
      y = Math.floor(i / w);
    const edge =
      mask[i] &&
      (x === 0 ||
        y === 0 ||
        x === w - 1 ||
        y === h - 1 ||
        !mask[i - 1] ||
        !mask[i + 1] ||
        !mask[i - w] ||
        !mask[i + w]);
    bytes.set([20, 220, 180, edge ? 255 : 0], 4 * i);
  }
  pen.putImageData(frame, 0, 0);
  canvas.setAttribute("aria-label", "Estimated lesion boundary");
  return canvas;
}
export async function viewer(ctx, host, source, id) {
  host.innerHTML = `<h2>Visual evidence</h2><p role="status" id="visStatus">Loading available evidence…</p><div class="viewport"><div class="surface"></div></div><div class="controls"><label>Image view<select id="mode"><option value="original">Original image</option><option value="heat" disabled>Grad-CAM view</option><option value="blend" disabled>Blended overlay</option></select></label><label>Overlay opacity<input id="opacity" type="range" min="0" max="100" value="65"></label><label>Zoom<input id="zoom" type="range" min="100" max="300" step="10" value="100"></label></div><div id="toggles" class="actions"></div><div id="legends"></div><button id="reset" type="button">Reset view</button>`;
  const surface = $(".surface", host),
    mode = $("#mode", host),
    opacity = $("#opacity", host),
    zoom = $("#zoom", host),
    notes = [],
    layers = {};
  const checks = {};
  for (const kind of ["quality_overlay", "segmentation_mask"]) {
    const label = document.createElement("label");
    label.className = "check";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.disabled = true;
    label.append(input, types[kind]);
    $("#toggles", host).append(label);
    checks[kind] = input;
  }
  let original;
  function paint() {
    surface.style.width = zoom.value + "%";
    for (const [kind, layer] of Object.entries(layers)) {
      layer.hidden =
        kind === "gradcam_heatmap"
          ? mode.value === "original"
          : !checks[kind].checked;
      layer.style.opacity =
        kind === "gradcam_heatmap" && mode.value === "heat"
          ? 1
          : opacity.value / 100;
    }
  }
  host.oninput = paint;
  $("#reset", host).onclick = () => {
    mode.value = "original";
    opacity.value = 65;
    zoom.value = 100;
    Object.values(checks).forEach((c) => (c.checked = false));
    paint();
  };
  try {
    if (!source) throw Error();
    original = new Image();
    original.alt = "Original dermoscopic image";
    original.src = source;
    await original.decode();
    ctx.signal.throwIfAborted();
    surface.append(original);
  } catch {
    if (!ctx.signal.aborted)
      $("#visStatus", host).textContent =
        "Original image unavailable. Aligned overlays cannot be displayed.";
    return;
  }
  let assets = [];
  if (id) {
    try {
      const listed = await ctx.json(record(id) + "/visuals");
      if (listed.screening_id === id && Array.isArray(listed.assets))
        assets = listed.assets;
    } catch {
      ctx.signal.throwIfAborted();
    }
  }
  function legend(label, color) {
    const chip = document.createElement("span");
    chip.className = "legend";
    if (/^#[0-9a-f]{6}$/i.test(color)) {
      const box = document.createElement("i");
      box.className = "swatch";
      box.style.backgroundColor = color;
      chip.append(box);
    }
    chip.append(label);
    $("#legends", host).append(chip);
  }
  for (const [kind, title] of Object.entries(types)) {
    const asset = assets.find((a) => a.kind === kind);
    if (!asset) {
      notes.push(title);
      continue;
    }
    try {
      const img = new Image();
      img.alt = title;
      img.src = await ctx.image(asset.url || record(id) + "/visuals/" + kind);
      await img.decode();
      ctx.signal.throwIfAborted();
      if (
        img.naturalWidth !== original.naturalWidth ||
        img.naturalHeight !== original.naturalHeight ||
        img.naturalWidth !== asset.width ||
        img.naturalHeight !== asset.height
      )
        throw Error();
      const layer = kind === "segmentation_mask" ? boundary(img) : img;
      layer.className = "layer";
      layer.hidden = true;
      surface.append(layer);
      layers[kind] = layer;
      if (kind === "gradcam_heatmap") {
        mode.options[1].disabled = mode.options[2].disabled = false;
        legend(
          [title, asset.method, asset.target_class].filter(Boolean).join(" · "),
        );
      } else {
        checks[kind].disabled = false;
        if (kind === "segmentation_mask")
          legend("Estimated boundary", "#14dcb4");
      }
      const entries = Array.isArray(asset.legend)
        ? asset.legend
        : asset.legend?.labels || [];
      for (const item of entries)
        legend(item.label || item.name || item.code, item.color);
      if (kind === "quality_overlay" && !entries.length)
        for (const flag of asset.quality?.flags || [])
          legend(flag.code, flag.color);
    } catch {
      if (ctx.signal.aborted) return;
      notes.push(title);
    }
  }
  $("#visStatus", host).textContent = notes.length
    ? "Unavailable: " + notes.join(", ") + "."
    : "Source-aligned evidence is available.";
  paint();
}
