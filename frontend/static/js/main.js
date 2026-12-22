const $ = (s) => document.querySelector(s);
const icon = (name) =>
  '<svg aria-hidden="true"><use href="/static/icons.svg#' + name + '"/></svg>';
const home = document.body.dataset.page === "home";
const brand = `<a class="brand" href="home.html"><svg viewBox="0 0 40 40" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="3.3"><path d="M20 3a17 17 0 1 1-17 17M20 10a10 10 0 1 1-10 10M4 5l16 15" /></g><circle cx="20" cy="20" r="4" fill="currentColor"/></svg>Agentic-DermaGuard</a>`;
const nav = [
  ["platform", "Platform", "house"],
  ["architecture", "AI Architecture", "workflow"],
  ["how", "How It Works", "scan-search"],
  ["about", "About", "info"],
];
const links = nav
  .map(
    ([id, name, symbol]) =>
      `<a href="${home ? "" : "home.html"}#${id}" aria-label="${name}" data-tip="${name}">${icon(symbol)}<span>${name}</span></a>`,
  )
  .join("");
$("header").innerHTML =
  `<div class="wrap between">${brand}<nav id="links">${links}</nav>${home ? '<a class="btn" href="upload.html">Launch Screening ' + icon("arrow-up-right") + "</a>" : "<small>" + icon("flask-conical") + "Research prototype</small>"}<button id="menu" aria-label="Toggle navigation" aria-controls="links" aria-expanded="false">${icon("menu")}</button></div>`;
$("footer").innerHTML =
  `<div class="wrap between"><p>Research prototype. This is not a clinically validated diagnostic service.</p><a href="https://github.com/ba4351127-code/Agentic-DermaGuard">GitHub ${icon("arrow-up-right")}</a></div>`;
function toggle(open) {
  $("nav").classList.toggle("open", open);
  $("#menu").setAttribute("aria-expanded", open);
  $("#menu").innerHTML = icon(open ? "x" : "menu");
}
$("#menu").onclick = () => toggle(!$("nav").classList.contains("open"));
$("nav").onclick = () => toggle(false);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") toggle(false);
});
document
  .querySelectorAll("[data-icon]")
  .forEach((el) => (el.outerHTML = icon(el.dataset.icon)));
const agents = [
  [
    "Input Validation",
    "file-check",
    "Checks whether the input resembles a dermoscopic lesion image.",
  ],
  [
    "Image Quality",
    "focus",
    "Checks sharpness, brightness, contrast and obstructions before classification.",
  ],
  [
    "Diagnosis",
    "brain-circuit",
    "Combines multiple classifiers into a probability distribution across lesion classes.",
  ],
  [
    "Lesion Analysis",
    "scan-search",
    "Examines shape, border and color features alongside classification.",
  ],
  [
    "Patient Context",
    "user-round",
    "Organizes optional age, sex and lesion location and flags missing context.",
  ],
  [
    "Safety Review",
    "shield-check",
    "Checks safety rules and can veto automatic triage.",
  ],
  [
    "Final Coordination",
    "clipboard-check",
    "Combines available evidence into a screening decision and rationale.",
  ],
];
const page = document.body.dataset.page;
if ($(".flow")) {
  const tag = home ? "button" : "div";
  const node = (i) =>
    `<${tag} class="agent">${icon(agents[i][1])}<span>A${i}</span>${agents[i][0]}</${tag}>`;
  const flow =
    node(0) +
    node(1) +
    '<div class="parallel">' +
    node(2) +
    node(3) +
    "</div>" +
    node(4) +
    node(5) +
    node(6);
  $(".flow").innerHTML = flow;
  // Trace the branch from the actual icon centers, including after the layout stacks.
  function connect(flow, selector) {
    const network = document.createElementNS(
      "http://www.w3.org/2000/svg",
      "svg",
    );
    network.classList.add("network");
    flow.append(network);
    const observer = new ResizeObserver(() => {
      const rect = flow.getBoundingClientRect();
      if (!rect.width) return;
      const vertical = getComputedStyle(flow).flexDirection === "column";
      const points = [
        ...flow.querySelectorAll(vertical ? ".agent" : selector),
      ].map((el) => {
        const r = el.getBoundingClientRect();
        return [
          r.left - rect.left + r.width / 2,
          r.top - rect.top + r.height / 2,
          r.width / 2,
          r.height / 2,
        ];
      });
      network.innerHTML = [
        [0, 1],
        [1, 2],
        [1, 3],
        [2, 4],
        [3, 4],
        [4, 5],
        [5, 6],
      ]
        .map(([a, b]) => {
          const [x, y, w, h] = points[a],
            [u, v, r, t] = points[b];
          const d = vertical
            ? "M" +
              x +
              " " +
              (y + h) +
              " V" +
              (y + h + v - t) / 2 +
              " H" +
              u +
              " V" +
              (v - t)
            : "M" +
              (x + w) +
              " " +
              y +
              " H" +
              (x + u) / 2 +
              " V" +
              v +
              " H" +
              (u - r);
          return '<path d="' + d + '"/>';
        })
        .join("");
    });
    observer.observe(flow);
  }
  connect($(".flow"), ".agent svg");
  if (home) {
    const mini = (i) => "<span>A" + i + "</span>";
    $("#mini").innerHTML =
      mini(0) +
      mini(1) +
      '<div class="parallel">' +
      mini(2) +
      mini(3) +
      "</div>" +
      mini(4) +
      mini(5) +
      mini(6);
    connect($("#mini"), "span");
    const captions = [
      "Input validation",
      "Image quality",
      "Five-model ensemble",
      "Lesion evidence",
      "Patient context",
      "Safety review",
      "Final coordination",
    ];
    const copy = [
      "Screens for dermoscopic images before analysis.",
      "Checks focus, exposure, glare and obstructions.",
      "Two ResNets, EfficientNet, DenseNet and MobileNet combine their predictions across seven lesion classes.",
      "Estimates boundaries to examine asymmetry, border and color variation.",
      "Organizes optional age, sex and lesion location.",
      "Checks policy rules and can veto automatic triage.",
      "Combines the available evidence into one decision and explains why.",
    ];
    const art = [
      '<g fill="none" stroke="#2dd4bf"><path d="M25 25v-16h16m38 0h16v16m0 26v16h-16m-38 0h-16v-16"/><circle cx="60" cy="38" r="21" stroke-dasharray="2 2"/><path d="M50 37l7 7 13-13"/></g>',
      Array.from({ length: 44 }, (_, k) => {
        const a = 5 + Math.abs(Math.sin(k * 0.43) * Math.sin(k * 0.11)) * 28;
        return (
          '<path stroke="' +
          (k % 3 ? "#38bdf8" : "#2dd4bf") +
          '" d="M' +
          (k * 2.6 + 4) +
          " " +
          (38 - a) +
          "v" +
          2 * a +
          '"/>'
        );
      }).join(""),
      [0, 1, 2, 3, 4]
        .map(
          (i) =>
            `<g transform="translate(0 ${i * 10})"><path d="M15 18L60 1L105 18L60 35Z" fill="#103045" stroke="${i === 4 ? "#2dd4bf" : "#38bdf8"}"/></g>`,
        )
        .reverse()
        .join(""),
      Array.from(
        { length: 9 },
        (_, k) =>
          `<path transform="translate(60 38) scale(${1 - k * 0.086})" d="M-38 1C-30-29-8-38 8-31S50-15 33 4S19 21 8 30S-49 30-38 1Z" stroke="#2dd4bf" fill="none"/>`,
      ).join(""),
    ];
    $(".bento").innerHTML = agents
      .map(
        ([title, symbol], i) =>
          `<article><div><div class="meta">${icon(symbol)} A${i}</div><h3>${captions[i]}</h3><p>${copy[i]}</p></div>${art[i] ? '<svg viewBox="0 0 120 76" aria-hidden="true">' + art[i] + "</svg>" : ""}</article>`,
      )
      .join("");
    const buttons = [...document.querySelectorAll(".agent")];
    let active = 0;
    buttons.forEach(
      (b, i) =>
        (b.onclick = () => {
          active = i;
          buttons.forEach((a) => a.setAttribute("aria-pressed", a === b));
          $("#number").textContent = "A" + i;
          $("#agentName").textContent = captions[i];
          $("#explain").textContent = agents[i][2];
        }),
    );
    $("#next").onclick = () => buttons[(active + 1) % buttons.length].click();
    buttons[2].click();
  }
}
function zoom(level = 1) {
  const el = $(".viewport");
  el.style.setProperty("--zoom", level);
  el.scrollLeft = (el.scrollWidth - el.clientWidth) / 2;
  el.scrollTop = (el.scrollHeight - el.clientHeight) / 2;
  $("#scale").textContent = level * 100 + "%";
  $("#minus").disabled = $("#fit").disabled = level <= 1;
  $("#plus").disabled = level >= 3;
  $("#plus").onclick = () => zoom(level + 0.5);
  $("#minus").onclick = () => zoom(level - 0.5);
  $("#fit").onclick = () => zoom();
}
async function waitForService(apiBase, status, heading) {
  const deadline = Date.now() + 5 * 60 * 1000;
  let attempts = 0;
  while (Date.now() < deadline) {
    attempts += 1;
    heading.textContent = "Starting the screening service";
    status.textContent = attempts === 1
      ? "Waking the service. This can take about a minute after idle. Your image has not been uploaded."
      : "Still waiting for the service to become ready. Your image has not been uploaded.";
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 12000);
    try {
      const response = await fetch(`${apiBase}/health`, {
        method: "GET",
        cache: "no-store",
        signal: controller.signal,
      });
      if (response.ok) {
        const health = await response.json().catch(() => null);
        if (health?.status === "ok") return;
      }
    } catch {
      // Render may return a transient response while a free instance starts.
    } finally {
      clearTimeout(timeout);
    }
    await new Promise((resolve) => setTimeout(resolve, 3000));
  }
  throw Error("The service did not become ready within five minutes. Your image was not uploaded; please retry.");
}
if (!home) zoom();
function add(parent, tag, value) {
  const el = document.createElement(tag);
  el.textContent = value;
  parent.append(el);
  return el;
}
if (page === "upload") {
  const form = $("form"),
    file = $("#skinImage"),
    preview = $("#imagePreview"),
    message = $("#uploadMessage"),
    submit = $("[type=submit]"),
    dialog = $("dialog"),
    status = $("#screeningStatus"),
    heading = $("#busy");
  let url;
  function clear(error = "") {
    if (url) URL.revokeObjectURL(url);
    file.value = "";
    preview.removeAttribute("src");
    $("#selected").hidden = $("#edit").hidden = true;
    $("#guidance").hidden = false;
    $("#fileName").textContent = "";
    $("#empty").hidden = false;
    message.textContent = error;
  }
  function select() {
    const f = file.files[0];
    if (!f) return clear();
    if (
      !["image/jpeg", "image/png"].includes(f.type) ||
      !/[.](jpe?g|png)$/i.test(f.name)
    )
      return clear("Select a JPG, JPEG or PNG image.");
    if (!f.size || f.size > 10000000)
      return clear("Select a nonempty image up to 10 MB.");
    if (url) URL.revokeObjectURL(url);
    message.textContent = "";
    url = URL.createObjectURL(f);
    preview.src = url;
    $("#fileName").textContent = f.name;
    $("#selected").hidden = $("#edit").hidden = false;
    $("#guidance").hidden = true;
    zoom();
    $("#empty").hidden = true;
  }
  preview.onerror = () => clear("Cannot read this image. Choose another file.");
  file.onchange = select;
  preview.onload = () => zoom();
  document
    .querySelectorAll(".browse")
    .forEach((b) => (b.onclick = () => file.click()));
  $("#remove").onclick = () => clear();
  const drop = $("#drop");
  drop.ondragover = (e) => {
    e.preventDefault();
    drop.classList.add("over");
  };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = (e) => {
    e.preventDefault();
    drop.ondragleave();
    if (submit.disabled) return;
    if (e.dataTransfer.files.length !== 1)
      return clear("Drop one image at a time.");
    file.files = e.dataTransfer.files;
    select();
  };
  dialog.oncancel = (e) => e.preventDefault();
  window.onpageshow = () => {
    submit.disabled = false;
    dialog.close();
    try {
      sessionStorage.removeItem("screening");
    } catch {}
    clear();
    form.reset();
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    if (submit.disabled) return;
    if (!file.files.length) return clear("Select a lesion image first.");
    const data = new FormData(form);
    for (const [key, value] of [...data])
      if (typeof value === "string") {
        if (value.trim()) data.set(key, value.trim());
        else data.delete(key);
      }
    submit.disabled = true;
    message.textContent = "";
    status.textContent = "";
    dialog.showModal();
    try {
      const apiBase = window.DERMAGUARD_API_BASE_URL || "";
      if (!apiBase) throw Error("The screening service is not configured.");
      await waitForService(apiBase, status, heading);
      heading.textContent = "Analyzing your image";
      status.textContent = "Service ready. Sending your image once for screening.";
      const response = await fetch(`${apiBase}/predict`, { method: "POST", body: data });
      const result = await response.json().catch(() => null);
      if (!response.ok || !result?.decision)
        throw Error(
          typeof result?.detail === "string"
            ? result.detail
            : "Unexpected response (HTTP " +
                response.status +
                "). Please retry.",
        );
      await preview.decode();
      const canvas = document.createElement("canvas");
      const scale = Math.min(
        1,
        1100 / Math.max(preview.naturalWidth, preview.naturalHeight),
      );
      canvas.width = Math.max(1, preview.naturalWidth * scale);
      canvas.height = Math.max(1, preview.naturalHeight * scale);
      canvas
        .getContext("2d")
        .drawImage(preview, 0, 0, canvas.width, canvas.height);
      sessionStorage.setItem(
        "screening",
        JSON.stringify({ image: canvas.toDataURL("image/jpeg", 0.92), result }),
      );
      location.assign("analysis.html");
    } catch (err) {
      dialog.close();
      submit.disabled = false;
      message.textContent =
        err.name === "QuotaExceededError"
          ? "Insufficient tab storage to display this report."
          : "Screening service error: " + err.message;
    }
  };
}
const percent = (n) => (100 * n).toFixed(2) + "%";
function showReport({ image, result: r }) {
  $("#missing").hidden = true;
  $("#report").hidden = false;
  $("#uploadedImage").src = image;
  $("#decision").classList.add(r.decision);
  $("#decisionValue").textContent = r.decision;
  $("#advice").textContent =
    {
      REFER: "Specialist evaluation recommended",
      RE_IMAGE: "Retake the image in focus with even lighting and no glare.",
      INVALID_INPUT: "Image rejected. Submit a valid dermoscopic lesion image.",
    }[r.decision] || "Screening decision";
  const a = r.agents || {};
  const reasons = {
    INVALID_INPUT: [a.A0?.reason],
    RE_IMAGE: a.A1?.reasons,
    REFER: a.A5?.justification,
  };
  $("#reason").textContent = (reasons[r.decision] || []).join(" ");

  const scores = $("#scores");
  if (r.prediction || typeof r.confidence === "number") {
    const pair = add(scores, "div", "");
    pair.className = "pair";
    const metric = (title, value) => {
      const cell = add(pair, "div", title);
      add(cell, "b", value);
    };
    if (r.prediction) metric("Predicted class", r.prediction);
    if (typeof r.confidence === "number")
      metric("Model confidence", percent(r.confidence));
  }
  const probs = Object.entries(r.class_probabilities || {}).sort(
    (a, b) => b[1] - a[1],
  );
  if (probs.length) add(scores, "h4", "Class probabilities");
  for (const [label, value] of probs) {
    const row = add(scores, "div", "");
    row.className = "bar";
    add(row, "b", label);
    const track = add(row, "div", "");
    add(track, "div", "").style.width = value * 100 + "%";
    add(row, "span", value > 0 && value < 0.00005 ? "<0.01%" : percent(value));
  }
  if (!scores.children.length) {
    $(".results").classList.add("limited");
    scores.innerHTML = icon("layers");
    add(scores, "h3", "No classification returned");
    add(scores, "p", "Review the decision and the available evidence below.");
  } else
    add(scores, "p", "Model confidence does not establish clinical certainty.");
  for (const line of r.rationale || []) add($("#rationaleList"), "li", line);
  const summaries = [
    a.A0?.reason,
    [a.A1?.quality_status, ...(a.A1?.issues || [])].filter(Boolean).join(" · "),
    a.A2?.pred && "Predicted class · " + a.A2.pred,
    a.A3?.suspicion_score != null
      ? "Suspicion score " + a.A3.suspicion_score.toFixed(3)
      : "",
    a.A4?.context_evidence
      ?.map((e) => e.field.replaceAll("_", " ") + " " + e.value)
      .join(" · "),
    a.A5?.justification?.join(" ") || a.A5?.safety_flag,
    a.A6?.triage_decision,
  ];
  agents.forEach(([name, symbol, description], i) => {
    const output = a["A" + i];
    const card = add($("#agents"), "details", "");
    card.className = "agent-result-card";
    const summary = add(card, "summary", "");
    summary.innerHTML = icon(symbol) + "<b>A" + i + " · " + name + "</b>";
    add(
      summary,
      "span",
      summaries[i] || (output ? "View evidence" : "No evidence returned"),
    );
    const jump = add($("#jump"), "button", "A" + i);
    jump.setAttribute("aria-label", "Show " + name);
    jump.onclick = () => {
      card.open = true;
      summary.focus({ preventScroll: true });
      card.scrollIntoView({ block: "center" });
    };
    card.ontoggle = () => jump.setAttribute("aria-pressed", card.open);
    const body = add(card, "div", "");
    add(body, "p", description);
    if (!output) return;
    const metrics = add(body, "dl", "");
    const fact = (title, value) => {
      if (value == null || value === "") return;
      add(metrics, "dt", title.replaceAll("_", " "));
      add(metrics, "dd", String(value));
    };
    if (i === 1) fact("Quality score", output.quality_score);
    if (i === 3) {
      Object.entries(output.feature_evidence?.features || {}).forEach(
        ([k, v]) => fact(k, v),
      );
      for (const note of output.feature_evidence?.limitations || [])
        add(body, "p", note);
    }
    if (i === 4)
      for (const flag of output.missing_field_flags || [])
        fact("Missing field", flag);
    if (i === 5) {
      fact("Safety flag", output.safety_flag);
      fact("Triggers", output.triggers?.join(", "));
      if (output.veto_auto_triage != null)
        fact("Automatic triage vetoed", output.veto_auto_triage ? "Yes" : "No");
    }
    add(body, "h4", "Agent output");
    add(body, "pre", JSON.stringify(output, null, 2));
  });
}
if (page === "analysis") {
  $("#print").onclick = () => window.print();
  const report = sessionStorage.getItem("screening");
  if (report) showReport(JSON.parse(report));
  else $("#print").hidden = true;
}
