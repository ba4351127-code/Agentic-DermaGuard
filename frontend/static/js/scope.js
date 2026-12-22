// Procedural illustration only. No inputs from the screening workspace.
(() => {
  let seed = 732;
  const random = () => (seed = Math.imul(seed, 16807) >>> 0) / 4294967296;
  const field = Float32Array.from({ length: 65536 }, () => random() - 0.5);
  const at = (x, y) => field[(x & 255) + ((y & 255) << 8)];
  const blend = (a, b, t) => a + (b - a) * t * t * (3 - 2 * t);
  function noise(x, y) {
    const i = Math.floor(x),
      j = Math.floor(y);
    return blend(
      blend(at(i, j), at(i + 1, j), x - i),
      blend(at(i, j + 1), at(i + 1, j + 1), x - i),
      y - j,
    );
  }
  const canvas = document.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  const n = canvas.width;
  const bitmap = ctx.createImageData(n, n);
  const clamp = (t) => Math.max(0, Math.min(1, t));
  const heights = new Float32Array(n * n);
  for (let j = 0; j < n; j++)
    for (let i = 0; i < n; i++) {
      const x = (2 * i) / n - 1,
        y = (2 * j) / n - 1;
      const radius = Math.hypot(x, y);
      if (radius > 1.01) continue;
      const detail = noise(x * 85, y * 85) + 0.46 * noise(x * 190, y * 190);
      const medium = noise(x * 23, y * 23) + 0.5 * noise(x * 45, y * 45);
      const cells = noise(x * 7, y * 7) + 0.6 * noise(x * 14, y * 14);
      const grain = random() - 0.5;
      const edge =
        Math.hypot(x * 0.91, y * 1.13 + x * 0.18) +
        0.27 * noise(4 * x, 4 * y) +
        0.125 * cells +
        0.073 * medium +
        0.026 * detail;
      const pigment = clamp((0.63 - edge) * 4.7 + 0.25 * cells);
      const depth = clamp(
        pigment *
          (0.78 +
            0.55 * cells +
            0.36 * medium +
            0.23 * detail +
            0.3 * noise(x * 2, y * 2)),
      );
      const m = j * n + i;
      heights[m] = edge;
      const light =
        22 * cells + 18 * medium + 20 * detail + 21 * grain - radius ** 3 * 34;
      const copper = [
        255 + light - 190 * depth - 19 * pigment,
        187 + light - 126 * depth - 35 * pigment,
        147 + light - 95 * depth - 32 * pigment,
      ];
      const contour = Math.exp(-Math.abs(edge - 0.54) * 34);
      const illum =
        (1 - pigment) * 0.4 + contour + depth * 0.18 + 0.08 * medium;
      const cyan = [4 + illum * 16, 23 + illum * 95, 39 + illum * 92];
      const f = clamp((x + 0.025) * 20);
      for (let c = 0; c < 3; c++)
        bitmap.data[m * 4 + c] = copper[c] * (1 - f) + cyan[c] * f;
      bitmap.data[m * 4 + 3] = 255;
    }
  ctx.putImageData(bitmap, 0, 0);
  ctx.globalCompositeOperation = "screen";
  for (let y = 0; y < n; y += 8) {
    ctx.beginPath();
    for (let x = n / 2; x < n; x += 4) {
      const h = heights[y * n + x];
      ctx.lineTo(x, y - 28 * Math.exp(-h * h * 3));
    }
    ctx.strokeStyle = "#5ceee544";
    ctx.lineWidth = 1;
    ctx.stroke();
  }
  for (let y = 0; y < n; y += 8)
    for (let x = n / 2; x < n; x += 8) {
      const h = heights[y * n + x];
      const light =
        1.35 * Math.exp(-Math.abs(h - 0.53) * 12) + 0.4 * random() + 0.15;
      ctx.fillStyle = h < 0.55 ? "#61fcda" : "#55dafb";
      ctx.beginPath();
      ctx.arc(x, y - 28 * Math.exp(-h * h * 3), light * 1.65, 0, Math.PI * 2);
      ctx.fill();
    }
  for (let k = 0; k < 1400; k++) {
    const x = Math.floor(n * (0.5 + random() * 0.5)),
      y = Math.floor(random() * n);
    if (Math.abs(heights[y * n + x] - 0.54) < 0.09) {
      ctx.fillStyle = "#91ffec";
      ctx.fillRect(x, y - 12, random() * 5, 3);
    }
  }
  const ring = document.querySelector("#reticle");
  const ticks = Array.from(
    { length: 180 },
    (_, k) =>
      `<path transform="rotate(${2 * k} 300 255)" d="M300 50v-${k % 5 ? 5 : 12}" opacity="${k % 5 ? 0.36 : 0.9}"/>`,
  ).join("");
  ring.innerHTML = `<defs><linearGradient id="line" gradientUnits="userSpaceOnUse" x1="300" x2="300" y1="0" y2="510"><stop stop-color="#2dd4bf" stop-opacity="0"/><stop offset=".2" stop-color="white"/><stop offset=".8" stop-color="white"/><stop offset="1" stop-color="#2dd4bf" stop-opacity="0"/></linearGradient></defs>
<g fill="none" stroke="#367584" stroke-width=".8"><circle cx="300" cy="255" r="196"/><circle cx="300" cy="255" r="225"/><circle cx="300" cy="255" r="247" stroke-dasharray="1 6"/>
<path d="M0 255h103m394 0h103M300 0v510" stroke-dasharray="3 4"/>
<g stroke="#8cd8db">${ticks}</g>
<circle cx="300" cy="255" r="225" stroke="#2dd4bf" stroke-width="2.5" stroke-dasharray="136 571" transform="rotate(-48 300 255)"/>
<path d="M300 4V506" stroke="url(#line)" stroke-width="2" class="beam"/>
<path d="M73 255h24m406 0h24M300 28v20m0 414v20" stroke="#ecffff" stroke-width="2"/>
<g stroke="#79ede1"><path d="M178 124l-49-49H12M416 329l54 54h115"/><circle cx="178" cy="124" r="5"/><circle cx="416" cy="329" r="5"/></g></g>
<g fill="#bcdae3" font-family="monospace" letter-spacing="1.4" font-size="12"><text x="12" y="65">DERMOSCOPY</text><text x="585" y="403" text-anchor="end">AI ANALYSIS</text></g>`;
})();
