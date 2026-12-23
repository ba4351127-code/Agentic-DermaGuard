import { events } from "./events.js";
import {
  root,
  $,
  esc,
  icon,
  heading,
  agents,
  groups,
  record,
  collection,
  available,
  percent,
  validResult,
  showError,
} from "./client.js";
import { viewer } from "./viewer.js";
const labels = {
  bcc: "Basal cell carcinoma",
  mel: "Melanoma",
  nv: "Melanocytic nevus",
  df: "Dermatofibroma",
  bkl: "Benign keratosis-like lesion",
  akiec: "Actinic keratosis / intraepithelial carcinoma",
  vasc: "Vascular lesion",
};
const decisions = {
  REFER: ["Refer for review", "Arrange review with a qualified clinician."],
  RE_IMAGE: [
    "New image needed",
    "Capture a clearer dermoscopic image and repeat the screening.",
  ],
  INVALID_INPUT: [
    "Input rejected",
    "Choose a supported dermoscopic image and try again.",
  ],
  AUTO_TRIAGE: [
    "Automatic triage",
    "Review the returned decision with a qualified clinician.",
  ],
};
const states = [
  "pending",
  "running",
  "completed",
  "warning",
  "failed",
  "skipped",
];
export function screening(ctx, lesionId) {
  root.innerHTML =
    heading("New screening", "Upload a de-identified image for analysis.") +
    `<div class="cols"><form class="panel" id="screen"><fieldset class="stack"><h2>Dermoscopic image</h2><div class="drop" id="drop">${icon("image-up")}<strong>Drop your image here</strong><small>JPEG or PNG · Up to 10 MB and 2.1 megapixels</small><img id="preview" alt="Selected dermoscopic image" hidden><input hidden id="file" type="file" accept=".jpg,.jpeg,.png,image/jpeg,image/png"><div class="actions"><button id="choose" type="button">Choose image</button><button id="remove" hidden type="button">Remove</button></div></div>
  <h3>Patient context <small>Optional</small></h3><div class="metadata"><label>Age (years)<input name="age" type="number" min="0" max="120" step="1"></label><label>Sex<select name="sex"><option value="">Unspecified</option><option value="female">Female</option><option value="male">Male</option></select></label><label>Lesion location<input name="lesion_location" placeholder="e.g. Forearm"></label></div>
  <label class="check"><input type="checkbox" id="consent">Save this screening to my private history</label><label class="check" hidden id="retention"><input id="retain" type="checkbox">Also retain the image and visual evidence for comparison</label><small>Saving requires a signed-in account. Leave unchecked for a single screening.</small><button class="primary">Start Analysis ${icon("arrow-right")}</button></fieldset><p role="alert" class="error status" id="error"></p></form>
  <aside class="stack"><div class="panel"><h2>Image guidance</h2><p>Keep the lesion in focus, include its edges and use even lighting. Avoid glare, rulers and identifying details.</p></div><div class="panel"><h2>Agent progress</h2><p id="activity" role="status">Waiting for an image.</p><progress hidden aria-label="Analysis in progress"></progress><div>${groups.map((g) => g.map((i) => '<div class="stage"><span>A' + i + " · " + agents[i] + '</span><span id="stage' + i + '">Pending</span></div>').join("")).join("")}</div><small>A2 and A3 run in parallel.</small></div></aside></div>`;
  const form = $("#screen"),
    file = $("#file"),
    drop = $("#drop"),
    preview = $("#preview"),
    error = $("#error"),
    activity = $("#activity");
  let selected,
    previewUrl,
    generation = 0,
    busy = false;
  function remove() {
    generation++;
    ctx.release(previewUrl);
    selected = null;
    previewUrl = null;
    preview.hidden = true;
    preview.removeAttribute("src");
    $("#remove").hidden = true;
    $("#choose").textContent = "Choose image";
    file.value = "";
    activity.textContent = "Waiting for an image.";
  }
  async function choose(item) {
    if (busy) return;
    remove();
    error.textContent = "";
    if (!item) return;
    if (
      !/\.(jpe?g|png)$/i.test(item.name) ||
      !item.size ||
      item.size > 10000000
    ) {
      error.textContent = "Choose a non-empty JPEG or PNG up to 10 MB.";
      return;
    }
    const version = generation,
      url = ctx.url(item),
      img = new Image();
    img.src = url;
    try {
      await img.decode();
      if (version !== generation || ctx.signal.aborted) return;
      if (img.naturalWidth * img.naturalHeight > 2100000)
        throw Error("Choose an image up to 2.1 megapixels.");
      selected = item;
      previewUrl = url;
      preview.src = url;
      preview.hidden = false;
      $("#remove").hidden = false;
      $("#choose").textContent = "Replace image";
      activity.textContent = "Ready for analysis.";
    } catch (e) {
      if (version === generation)
        error.textContent =
          e.name === "EncodingError"
            ? "This image could not be decoded."
            : e.message;
    } finally {
      if (previewUrl !== url) ctx.release(url);
    }
  }
  $("#choose").onclick = () => file.click();
  $("#remove").onclick = () => {
    remove();
    error.textContent = "";
  };
  file.onchange = () => choose(file.files[0]);
  drop.ondragover = (e) => {
    e.preventDefault();
    drop.classList.add("over");
  };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = (e) => {
    e.preventDefault();
    drop.classList.remove("over");
    choose(e.dataTransfer.files[0]);
  };
  $("#consent").onchange = (e) => {
    $("#retention").hidden = !e.target.checked;
    if (!e.target.checked) $("#retain").checked = false;
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    if (busy) return;
    if (!selected) {
      error.textContent = "Choose an image before starting analysis.";
      $("#choose").focus();
      return;
    }
    const body = new FormData(form);
    for (const key of [...body.keys()]) {
      const value = body.get(key).trim();
      if (value) body.set(key, value);
      else body.delete(key);
    }
    body.set(
      "image",
      selected,
      selected.name.toLowerCase().endsWith(".png")
        ? "screening.png"
        : "screening.jpg",
    );
    const save = $("#consent").checked;
    busy = true;
    $("fieldset").disabled = true;
    error.textContent = "";
    $("progress").hidden = false;
    for (let i = 0; i < 7; i++) $("#stage" + i).textContent = "Pending";
    activity.textContent = save
      ? "Creating a private screening…"
      : "Analysis in progress. Individual stage updates are unavailable.";
    let created = false;
    try {
      let result, id;
      if (save) {
        body.set("retain_images", String($("#retain").checked));
        if (lesionId) body.set("lesion_id", lesionId);
        const job = await ctx.json(collection, { method: "POST", body });
        id = job.screening_id;
        if (!id) throw Error("The service did not return a screening ID.");
        created = true;
        result = await monitor(ctx, id, job, activity);
      } else result = await ctx.json("/predict", { method: "POST", body });
      await dashboard(ctx, result, previewUrl, id);
    } catch (e) {
      showError(ctx, e, error);
      if (!ctx.signal.aborted) {
        activity.textContent = created
          ? "Check History for the saved screening before starting another."
          : "Analysis could not be completed.";
      }
    } finally {
      busy = false;
      if (form.isConnected) {
        $("fieldset").disabled = false;
        $("progress").hidden = true;
      }
    }
  };
}
async function monitor(ctx, id, job, activity) {
  const path = job.result_url || record(id);
  const stream = new AbortController();
  let wake,
    terminal = false;
  const stop = () => {
    stream.abort();
    wake?.();
  };
  ctx.signal.addEventListener("abort", stop, { once: true });
  const updates = events(
    ctx,
    job.events_url || record(id) + "/events",
    id,
    stream.signal,
    (v) => {
      const stage = /^A([0-6])$/i.exec(v.stage);
      if (stage && states.includes(v.status))
        $("#stage" + stage[1]).textContent = v.status;
      activity.textContent = v.message || "Processing the saved screening.";
      if (["failed", "completed"].includes(v.type)) {
        terminal = true;
        wake?.();
      }
    },
    () => {
      activity.textContent =
        "Waiting for service updates. Checking the saved record.";
    },
  );
  try {
    const until = Date.now() + 180000;
    while (Date.now() < until) {
      ctx.signal.throwIfAborted();
      const data = await ctx.json(path);
      if (data.screening?.status === "failed")
        throw Error("The saved screening failed during processing.");
      if (data.screening?.status === "completed" && validResult(data.result))
        return data.result;
      if (!terminal)
        await new Promise((resolve) => {
          const timer = setTimeout(resolve, 3000);
          wake = () => {
            clearTimeout(timer);
            resolve();
          };
        });
      else {
        terminal = false;
      }
    }
    throw Error(
      "Processing is taking longer than expected. Open History to check the record.",
    );
  } finally {
    stop();
    ctx.signal.removeEventListener("abort", stop);
    await updates;
  }
}
export async function savedResult(ctx, id) {
  root.innerHTML = heading("Screening result", "Loading the private record…");
  const data = await ctx.json(record(id));
  if (data.screening?.status !== "completed") {
    root.innerHTML =
      heading(
        "Screening result",
        "Record status: " + available(data.screening?.status),
      ) + '<a href="#history">Return to history</a>';
    return;
  }
  let source;
  try {
    source = await ctx.image(record(id) + "/image");
  } catch {
    ctx.signal.throwIfAborted();
  }
  await dashboard(ctx, data.result, source, id);
}
async function dashboard(ctx, r, source, id) {
  ctx.signal.throwIfAborted();
  if (!validResult(r))
    throw Error("A complete screening result is unavailable.");
  const a = r.agents,
    [decision, next] = decisions[r.decision];
  const field = (label, value) =>
    "<dt>" + esc(label) + "</dt><dd>" + esc(available(value)) + "</dd>";
  root.innerHTML =
    heading("Screening result", "Research screening summary") +
    `<div class="cols"><section class="panel"><p class="eyebrow">Image quality · ${esc(a.A1?.quality_status || "Unavailable")}</p><h2>${esc(r.prediction ? labels[r.prediction] || r.prediction : "No class prediction returned")}</h2><h3>Final decision · ${decision}</h3><ul>${r.rationale.map((reason) => "<li>" + esc(reason) + "</li>").join("")}</ul><p class="notice"><strong>Recommended next step</strong><br>${next}</p></section><aside class="panel"><h2>Limitations</h2><p>Model output depends on image quality and available context. A qualified clinician should interpret these findings.</p>${(a.A3?.feature_evidence?.limitations || []).map((x) => "<p>" + esc(x) + "</p>").join("")}</aside></div><section class="section panel" id="visual"></section><details class="section"><summary>Advanced details</summary><dl>${field("Confidence", r.confidence)}${field("Prediction margin", a.A2?.margin)}${field(
      "Model versions",
      Object.entries(a)
        .filter(([, v]) => v.model_version)
        .map(([k, v]) => k + " · " + v.model_version)
        .join(", ") || null,
    )}${field("Safety flags", [a.A5?.safety_flag, ...(a.A5?.triggers || [])].filter(Boolean).join(", ") || null)}</dl><h3>Class probabilities</h3><dl>${
      Object.entries(r.class_probabilities || {})
        .map(([k, v]) => field(labels[k] || k, percent(v)))
        .join("") || "Unavailable"
    }</dl><h3>Raw agent evidence</h3><pre>${esc(JSON.stringify(a, null, 2))}</pre></details><p class="section"><a href="#screening" id="again">Start another screening</a></p>`;
  $("#again").onclick = (e) => {
    if (location.hash === "#screening") {
      e.preventDefault();
      location.reload();
    }
  };
  root.focus();
  window.scrollTo(0, 0);
  await viewer(ctx, $("#visual"), source, id);
}
