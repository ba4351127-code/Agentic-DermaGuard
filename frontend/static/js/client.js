import { apiURL as endpoint, bearer } from "./auth.js";
export const root = document.querySelector("main");
export const $ = (selector, within = root) => within.querySelector(selector);
export const icon = (name) =>
  '<svg aria-hidden="true" class="icon"><use href="/static/icons.svg#' +
  name +
  '"/></svg>';
export const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
export const heading = (title, description) =>
  '<div class="page-title"><h1>' +
  esc(title) +
  "</h1><p>" +
  esc(description) +
  "</p></div>";
export const agents = [
  "Input Validation",
  "Image Quality",
  "Diagnosis",
  "Lesion Analysis",
  "Patient Context",
  "Safety Review",
  "Final Coordination",
];
export const groups = [[0], [1], [2, 3], [4], [5], [6]];
export const collection = "/api/v2/screenings";
export const record = (id) => collection + "/" + encodeURIComponent(id);
export const available = (value) => value ?? "Unavailable";
export const percent = (value) =>
  Number.isFinite(value) ? (100 * value).toFixed(1) + "%" : "Unavailable";
export function pageContext() {
  const controller = new AbortController(),
    urls = new Set();
  return {
    signal: controller.signal,
    close() {
      controller.abort();
      urls.forEach(URL.revokeObjectURL);
      urls.clear();
    },
    url(blob) {
      controller.signal.throwIfAborted();
      const url = URL.createObjectURL(blob);
      urls.add(url);
      return url;
    },
    release(url) {
      if (urls.delete(url)) URL.revokeObjectURL(url);
    },
    async request(path, options = {}) {
      const legacy = path === "/predict";
      const headers = new Headers(options.headers);
      const token = legacy ? null : await bearer();
      if (token) headers.set("Authorization", "Bearer " + token);
      const res = await fetch(endpoint(path), {
        cache: "no-store",
        credentials: "omit",
        redirect: "error",
        signal: controller.signal,
        ...options,
        headers,
      });
      if (!res.ok) {
        const messages = {
          400: "The request could not be read.",
          401: "Sign in to access your private records.",
          403: "Access was denied.",
          404: "This resource or service is unavailable.",
          405: "This service is unavailable.",
          413: "The image exceeds the upload limit.",
          415: "Choose a JPEG or PNG image.",
          422: "Check the image and optional details.",
          429: "The service is busy. Try again shortly.",
          503: "The processing service is unavailable.",
        };
        throw Error(
          messages[res.status] ||
            "The service could not complete this request.",
        );
      }
      return res;
    },
    async json(path, options) {
      const res = await this.request(path, options);
      if (!res.headers.get("content-type")?.includes("json"))
        throw Error("This service is unavailable.");
      return res.json();
    },
    async image(path) {
      const res = await this.request(path);
      if (!/^image\/(png|jpeg)\b/i.test(res.headers.get("content-type") || ""))
        throw Error("Image unavailable.");
      return this.url(await res.blob());
    },
  };
}
export function message(error) {
  return error instanceof TypeError
    ? "Unable to reach the service. Check your connection and try again."
    : error.message || "Request failed.";
}
export function showError(ctx, error, target) {
  if (!ctx.signal.aborted && target) target.textContent = message(error);
}
export function validResult(r) {
  return (
    r &&
    ["REFER", "RE_IMAGE", "INVALID_INPUT", "AUTO_TRIAGE"].includes(
      r.decision,
    ) &&
    typeof r.agents === "object" &&
    r.agents &&
    Array.isArray(r.rationale)
  );
}
