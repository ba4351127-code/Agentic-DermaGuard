import {
  root,
  $,
  icon,
  esc,
  heading,
  agents,
  groups,
  pageContext,
  showError,
} from "./client.js";
import { screening, savedResult } from "./screening.js";
import { historyPage, comparison, profile } from "./records.js";
function home() {
  const flow = groups
    .map(
      (group) =>
        '<div class="flowgroup">' +
        group
          .map(
            (i) =>
              '<div class="agent"><b>A' +
              i +
              "</b><small>" +
              agents[i] +
              "</small></div>",
          )
          .join("") +
        "</div>",
    )
    .join('<span aria-hidden="true">→</span>');
  root.innerHTML = `<section class="hero"><div class="hero-copy"><div class="eyebrow">Dermatology research workspace</div><h1>Intelligent Skin <span>Lesion Screening</span></h1><p>Follow a dermoscopic image from quality review to a screening decision. Explore the visual evidence and the reasons behind each result.</p><div class="actions"><a class="btn primary" href="#screening">Start Screening ${icon("arrow-right")}</a><a href="#how">How it works</a></div></div><figure><img src="/static/skin.svg" alt="Illustrated skin cross-section with the lesion region and scan layer marked"><figcaption>Dermoscopic analysis · Illustration</figcaption></figure></section>
  <section class="section" id="about"><h2>Inside a screening</h2><div class="cards">${[
    [
      "focus",
      "Image quality",
      "Review focus, exposure and visible defects before interpreting the model output.",
    ],
    [
      "layers",
      "Explainable AI",
      "Inspect available attribution maps and lesion boundaries alongside the original image.",
    ],
    [
      "shield-check",
      "Safety-first review",
      "See how image quality, patient context and safety flags inform the final decision.",
    ],
  ]
    .map(
      ([i, t, d]) =>
        '<article class="card">' +
        icon(i) +
        "<h3>" +
        t +
        "</h3><p>" +
        d +
        "</p></article>",
    )
    .join("")}</div></section>
  <section class="section architecture" id="architecture"><div class="eyebrow">Multi-agent architecture</div><h2>How the agents work together</h2><div class="flow">${flow}</div></section>
  <section class="section" id="how"><h2>How it works</h2><ol class="steps"><li><strong>Choose an image</strong><p>Upload a de-identified dermoscopic image and add any available context.</p></li><li><strong>Run the screening</strong><p>Agents assess the input, review the lesion and coordinate a decision.</p></li><li><strong>Review the evidence</strong><p>Read the reason, next step and limitations. Save a record by opting in before analysis.</p></li></ol><p class="notice">This research prototype provides screening information. Clinical decisions require a qualified professional.</p></section>`;
}
let current;
function render() {
  current?.close();
  current = pageContext();
  const ctx = current;
  const [path = "home", ...args] = location.hash.slice(1).split("/");
  const pages = {
    screening,
    history: historyPage,
    compare: comparison,
    profile,
    result: savedResult,
  };
  const homePage = [
    "",
    "home",
    "about",
    "how",
    "architecture",
    "content",
  ].includes(path);
  const tab = homePage
    ? "home"
    : { compare: "history", result: "history" }[path] || path;
  document.querySelectorAll("nav a").forEach((a) => {
    if (a.hash === "#" + tab) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  root.focus({ preventScroll: true });
  window.scrollTo(0, 0);
  document.title =
    ({
      home: "Home",
      screening: "New Screening",
      history: "History",
      profile: "Profile",
      compare: "Comparison",
      result: "Screening result",
    }[homePage ? "home" : path] || "Workspace") + " | DermaGuard";
  if (homePage) {
    home();
    if (["about", "how", "architecture"].includes(path))
      $("#" + path)?.scrollIntoView();
    return;
  }
  if (!Object.hasOwn(pages, path)) {
    root.innerHTML = heading(
      "Page unavailable",
      "Choose a page from the navigation.",
    );
    return;
  }
  Promise.resolve(pages[path](ctx, ...args)).catch((error) => {
    if (ctx.signal.aborted) return;
    root.innerHTML =
      heading("Workspace unavailable", "") + '<p role="alert"></p>';
    showError(ctx, error, $("p[role]"));
  });
}
window.addEventListener("hashchange", render);
document.querySelector(".skip").onclick = (e) => {
  e.preventDefault();
  root.focus();
};
render();
