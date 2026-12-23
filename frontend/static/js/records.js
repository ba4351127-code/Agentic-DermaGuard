import { auth } from "./auth.js";
import {
  root,
  $,
  esc,
  heading,
  collection,
  record,
  available,
  percent,
  showError,
  message,
} from "./client.js";
const date = (value) => {
  const d = new Date(value);
  return value && Number.isFinite(d.getTime())
    ? d.toLocaleString()
    : "Date unavailable";
};
const linkId = (id) => encodeURIComponent(id);
async function thumbnail(ctx, node, id) {
  try {
    node.src = await ctx.image(record(id) + "/image");
  } catch {
    node.alt = "Image unavailable";
  }
}
export async function historyPage(ctx) {
  root.innerHTML =
    heading(
      "Screening history",
      "Review saved records or select two completed screenings to compare.",
    ) +
    `<section class="panel"><div class="row between"><h2>Private records</h2><button disabled id="compare">Compare selected</button></div><div id="records"></div><p role="status" id="historyStatus">Loading records…</p><button id="more" hidden>Load more</button><a class="btn" href="#profile">Manage account</a></section>`;
  let cursor = null,
    loading = false;
  const selected = new Map(),
    groups = new Map(),
    ids = new Set(),
    list = $("#records"),
    status = $("#historyStatus"),
    more = $("#more"),
    compare = $("#compare");
  function update() {
    compare.disabled = selected.size !== 2;
    list
      .querySelectorAll("input")
      .forEach((c) => (c.disabled = selected.size >= 2 && !c.checked));
  }
  compare.onclick = () => {
    const [earlier, current] = [...selected.values()].sort(
      (a, b) => Date.parse(a.created_at) - Date.parse(b.created_at),
    );
    location.hash =
      "compare/" +
      linkId(earlier.screening_id) +
      "/" +
      linkId(current.screening_id);
  };
  function append(s) {
    const id = s.screening_id;
    if (!id || ids.has(id)) return;
    ids.add(id);
    const key = s.lesion_id || null;
    if (!groups.has(key)) {
      const block = document.createElement("section"),
        title = document.createElement("h3");
      title.textContent = key
        ? "Lesion group · " + key
        : "No lesion group supplied";
      block.append(title);
      list.append(block);
      groups.set(key, block);
    }
    const row = document.createElement("div");
    row.className = "historyrow";
    row.innerHTML = `<img class="thumb" alt="Screening thumbnail"><div><strong>${esc(date(s.created_at))}</strong><p>${esc([s.status, s.prediction, s.decision].filter(Boolean).join(" · "))}</p></div><a href="#result/${linkId(id)}">View record</a>`;
    const group = groups.get(key);
    group.append(row);
    thumbnail(ctx, $("img", row), id);
    if (key) {
      const again = document.createElement("a");
      again.href = "#screening/" + encodeURIComponent(key);
      again.textContent = "Screen same lesion";
      row.append(again);
    }
    if (s.status === "completed") {
      const label = document.createElement("label");
      label.className = "check";
      const check = document.createElement("input");
      check.type = "checkbox";
      label.append(check, "Compare");
      row.append(label);
      check.onchange = () => {
        if (check.checked) selected.set(id, s);
        else selected.delete(id);
        update();
      };
      const report = document.createElement("button");
      report.textContent = "Download report";
      row.append(report);
      report.onclick = async () => {
        report.disabled = true;
        try {
          const res = await ctx.request(record(id) + "/report.pdf");
          if (!res.headers.get("content-type")?.startsWith("application/pdf"))
            throw Error("Report unavailable.");
          const a = document.createElement("a");
          a.href = ctx.url(await res.blob());
          a.download = "screening-report.pdf";
          a.click();
        } catch (e) {
          showError(ctx, e, status);
        } finally {
          report.disabled = false;
        }
      };
    }
    const del = document.createElement("button");
    del.textContent = "Delete";
    row.append(del);
    del.onclick = async () => {
      if (
        !confirm(
          "Permanently delete this screening and its saved images and report?",
        )
      )
        return;
      del.disabled = true;
      try {
        await ctx.request(record(id), { method: "DELETE" });
        selected.delete(id);
        ids.delete(id);
        row.remove();
        if (group.children.length === 1) {
          group.remove();
          groups.delete(key);
        }
        update();
        status.textContent = ids.size
          ? "Record deleted."
          : "No saved screenings.";
      } catch (e) {
        showError(ctx, e, status);
        del.disabled = false;
      }
    };
  }
  async function load() {
    if (loading) return;
    loading = true;
    more.disabled = true;
    try {
      const data = await ctx.json(
        collection +
          "?limit=20" +
          (cursor ? "&cursor=" + encodeURIComponent(cursor) : ""),
      );
      ctx.signal.throwIfAborted();
      if (!Array.isArray(data.items))
        throw Error("Screening history is unavailable.");
      data.items.forEach(append);
      cursor = data.next_cursor;
      status.textContent = ids.size
        ? ""
        : "No saved screenings. Opt in when starting a screening to see it here.";
      more.hidden = !cursor;
      more.textContent = "Load more";
      update();
    } catch (e) {
      showError(ctx, e, status);
      more.hidden = false;
      more.textContent = "Retry";
    } finally {
      more.disabled = false;
      loading = false;
    }
  }
  more.onclick = load;
  await load();
}
export async function comparison(ctx, baseline, id) {
  root.innerHTML =
    heading(
      "Compare screenings",
      "Review changes in appearance and model output across two saved images.",
    ) +
    '<a href="#history">Back to history</a><section class="section panel" id="comparison"><p role="status">Loading comparison…</p></section>';
  const panel = $("#comparison");
  try {
    const { comparison: c } = await ctx.json(record(id) + "/compare", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ baseline_screening_id: baseline }),
    });
    if (!c?.same_owner) throw Error("Comparison unavailable.");
    panel.innerHTML = `<div class="row between"><strong>Earlier · ${esc(date(c.baseline?.created_at))}</strong><strong>Current · ${esc(date(c.current?.created_at))}</strong></div><div class="comparison" hidden><img alt="Current screening"><img alt="Earlier screening"></div><label>Earlier image coverage<input id="slider" type="range" min="0" max="100" value="50" disabled></label><p role="status"></p><h2>Measured differences</h2><p>${typeof c.prediction_changed === "boolean" ? (c.prediction_changed ? "The predicted class changed." : "The predicted class stayed the same.") : "Prediction comparison unavailable."} ${esc(c.baseline?.prediction || "—")} → ${esc(c.current?.prediction || "—")}</p><dl><dt>Interval</dt><dd>${esc(available(c.interval_days))} days</dd><dt>Confidence difference</dt><dd>${Number.isFinite(c.confidence_delta) ? (c.confidence_delta * 100).toFixed(1) + " percentage points" : "Unavailable"}</dd></dl><h3>Comparison reliability</h3><p>${esc(c.lesion?.note || (c.lesion?.available ? "Registered masks available." : "Registered mask comparison unavailable."))}</p>${c.lesion?.available ? "<dl><dt>Mask overlap (IoU)</dt><dd>" + esc(available(c.lesion.overlap_iou)) + "</dd><dt>Area difference</dt><dd>" + percent(c.lesion.area_delta_fraction) + "</dd></dl>" : ""}<p class="notice">Lighting, distance and camera angle can change how a lesion looks. These measurements cannot establish disease progression.</p>`;
    const images = [...panel.querySelectorAll("img")];
    const paths = [id, baseline];
    const staged = await Promise.allSettled(
      images.map(async (img, i) => {
        img.src = await ctx.image(record(paths[i]) + "/image");
        await img.decode();
      }),
    );
    ctx.signal.throwIfAborted();
    const slider = $("#slider");
    if (staged.every((x) => x.status === "fulfilled")) {
      $(".comparison").hidden = false;
      slider.disabled = false;
      slider.oninput = () =>
        (images[1].style.clipPath =
          "inset(0 " + (100 - slider.value) + "% 0 0)");
      slider.oninput();
    } else {
      $("[role=status]", panel).textContent = "Image comparison unavailable.";
    }
  } catch (e) {
    if (!ctx.signal.aborted)
      panel.innerHTML =
        "<h2>Comparison unavailable</h2><p>" + esc(message(e)) + "</p>";
  }
}
export async function profile(ctx) {
  root.innerHTML =
    heading(
      "Profile",
      "Manage your account and the screenings you choose to save.",
    ) +
    '<div class="cols"><section class="panel" id="identity"><p role="status">Checking account…</p></section><aside class="panel"><h2>Consent and records</h2><p>Each screening has its own save control. Saved records appear in your private history, where you can review, download or delete them.</p><a class="btn" href="#history">Open history</a></aside></div>';
  const panel = $("#identity");
  async function refresh() {
    let user = null;
    if (auth) {
      try {
        user = await auth.session();
        ctx.signal.throwIfAborted();
      } catch (e) {
        showError(ctx, e, $("[role=status]", panel));
        return;
      }
    }
    if (user) {
      panel.innerHTML =
        "<h2>Account</h2><p>" +
        esc(user.email || user.displayName || "Signed in") +
        '</p><button id="logout">Log out</button><p role="status"></p>';
      $("#logout").onclick = async (e) => {
        e.target.disabled = true;
        try {
          await auth.logout();
          ctx.signal.throwIfAborted();
          await refresh();
        } catch (err) {
          showError(ctx, err, $("[role=status]", panel));
          e.target.disabled = false;
        }
      };
      return;
    }
    let register = false;
    function form() {
      panel.innerHTML = `<h2>${register ? "Register" : "Log in"}</h2><form class="stack"><label>Email<input type="email" name="email" autocomplete="email" required></label><label>Password<input type="password" name="password" autocomplete="${register ? "new-password" : "current-password"}" required></label><button class="primary" ${auth ? "" : "disabled"}>${register ? "Create account" : "Log in"}</button></form><button id="switch">${register ? "Use an existing account" : "Register a new account"}</button><p role="status">${auth ? "" : "Account access is unavailable until the authentication provider is connected."}</p>`;
      $("#switch").onclick = () => {
        register = !register;
        form();
      };
      $("form", panel).onsubmit = async (e) => {
        e.preventDefault();
        const f = e.currentTarget,
          b = $("button", f);
        b.disabled = true;
        $("#switch").disabled = true;
        try {
          await auth[register ? "register" : "login"]({
            email: f.email.value,
            password: f.password.value,
          });
          f.password.value = "";
          ctx.signal.throwIfAborted();
          await refresh();
          if (register && panel.querySelector("form"))
            $("[role=status]", panel).textContent =
              "Check your email for any confirmation steps, then log in.";
        } catch (err) {
          showError(ctx, err, $("[role=status]", panel));
        } finally {
          b.disabled = false;
          const toggle = $("#switch", panel);
          if (toggle) toggle.disabled = false;
        }
      };
    }
    form();
  }
  await refresh();
}
