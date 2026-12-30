const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const gib = mib => `${(mib / 1024).toFixed(1)} GiB`;
const size = b => `${(b / 2 ** 30).toFixed(1)} GiB`;
const icon = n => `<svg class="i" aria-hidden="true"><use href="#i-${n}"/></svg>`;
// an icon button's picture and its name, which is also its hover label
function face(b, n, label) {
  const k = `${n}|${label}`; if (b._k === k) return; b._k = k;
  b.innerHTML = icon(n); b.setAttribute("aria-label", label); b.dataset.tip = label;
}
const VIEWS = ["chat", "memory", "models", "settings"];
let S = null, view = "chat", models = { models: [], catalog: [] }, plans = {}, dismissed = "", online = true;

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error?.message || `Granite answered ${r.status}`);
  return data;
}
function say(text) {
  if (!text || text === dismissed) return;
  $("#banner span").textContent = text; $("#banner").hidden = false;
}
$("#banner-x").onclick = () => { dismissed = $("#banner span").textContent; $("#banner").hidden = true; };
const attempt = fn => async (...a) => { try { await fn(...a); } catch (e) { dismissed = ""; say(e.message); } };

/* ---- navigation ---- */
function show(v) {
  view = VIEWS.includes(v) ? v : "chat";
  for (const n of VIEWS) $(`#v-${n}`).hidden = n !== view;
  for (const b of $("#nav").children) b.toggleAttribute("aria-current", b.dataset.view === view);
  history.replaceState(null, "", `#${view}`);
  if (view === "models") loadModels();
  if (view === "settings") { fillSettings(); drawLog(); }
  draw();
}
$("#nav").onclick = e => { const b = e.target.closest("[data-view]"); if (b) show(b.dataset.view); };

/* ---- state ---- */
async function poll() {
  try {
    S = await api("/api/state"); online = true;
    if (S.engine.state === "failed") say(S.engine.error);
    draw();
  } catch { online = false; $("#state").textContent = "Granite is not running"; $("#pill").className = "pill is-failed"; $("#load-btn").hidden = true; }
  setTimeout(poll, S?.engine.state === "loading" ? 500 : 1000);
}
function draw() {
  if (!S || !online) return;
  const e = S.engine, live = S.metrics?.live, last = S.settings.last_model, btn = $("#load-btn");
  const pct = live?.load?.percent;
  $("#state").textContent = {
    off: "No model loaded", failed: "Not loaded", stopping: "Unloading",
    loading: `Loading ${e.model}${pct != null ? `, ${Math.round(pct)}%` : ""}`, ready: e.model }[e.state];
  $("#state").title = $("#state").textContent;
  btn.hidden = !(e.state === "ready" || e.state === "loading" || ((e.state === "off" || e.state === "failed") && last));
  face(btn, ...(e.state === "ready" ? ["eject", "Unload"] : e.state === "loading" ? ["close", "Cancel"] : ["play", "Load the last model"]));
  $("#pill").className = `pill is-${e.state}`;
  $("#load-bar").style.width = e.state === "loading" ? `${(pct || 0) * .85}%` : "0";
  const g = S.gpu, on = e.state === "ready" || e.state === "loading";
  $("#live").innerHTML = `${g ? `<span style="--c:var(--vram)" data-tip="Graphics memory in use">${icon("gpu")}<b class="num">${gib(g.used_mib)}</b></span>` : ""}<span style="--c:var(--ram)" data-tip="${on ? "RAM Granite uses" : "RAM in use"}">${icon("ram")}<b class="num">${gib(on ? S.engine.rss_mib || 0 : S.ram.total_mib - S.ram.free_mib)}</b></span>`;
  const busy = !!reply;
  face($("#send"), ...(busy ? ["stop", "Stop"] : ["send", "Send"]));
  $("#send").disabled = !busy && e.state !== "ready";
  if (!thread.length) drawThread();
  if (view === "memory") drawMemory();
  if (view === "models") drawModels();
}
$("#load-btn").onclick = attempt(async () => {
  const st = S.engine.state;
  if (st === "ready" || st === "loading") await api("/api/unload", {}); else await load(S.settings.last_model);
});
async function load(path) { dismissed = ""; $("#banner").hidden = true; await api("/api/load", { path }); S.engine.state = "loading"; draw(); }

/* ---- chat ---- */
let thread = [], reply = null;
function rich(text) {
  return text.split(/```/).map((part, i, all) => {
    if (i % 2) { const nl = part.indexOf("\n"); return `<div class="code"><pre><code>${esc(nl < 0 ? part : part.slice(nl + 1))}</code></pre><button class="ib" data-copy aria-label="Copy code">${icon("copy")}</button></div>`; }
    return esc(part.replace(/^\n+/, i ? "" : "$&")).replace(/`([^`\n]+)`/g, "<code>$1</code>").replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>").replace(/^#{1,4} (.+)$/gm, "<b>$1</b>");
  }).join("");
}
function drawThread() {
  const el = $("#thread"), stick = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
  if (!thread.length) {
    const st = S?.engine.state, ready = st === "ready";
    const html = ready ? `<h1>${esc(S.engine.model)}</h1><p>Ready. Everything stays on this PC.</p>`
      : st === "loading" ? `<h1>Loading</h1><p>You can keep using your PC.</p>`
      : `<h1>Pick a model to start</h1><button class="btn" data-go="models">${icon("models")}Models</button>`;
    if (el._h !== html) { el.innerHTML = `<div class="empty"><img src="favicon.svg" alt="" width="92" height="92">${html}</div>`; el._h = html; }
    return;
  }
  el._h = "";
  el.innerHTML = thread.map((m, i) => m.role === "user" ? `<div class="msg user">${esc(m.content)}</div>`
    : `<div class="msg">${m.thought ? `<details data-i="${i}"${m.open ? " open" : ""}><summary>${icon("think")}${m.content ? "Thoughts" : "Thinking"}</summary>${esc(m.thought)}</details>` : ""}${rich(m.content)}${m.error ? `<p class="fail">${esc(m.error)}</p>` : ""}</div>`).join("");
  if (stick) el.scrollTop = el.scrollHeight;
}
$("#thread").addEventListener("click", e => {
  const go = e.target.closest("[data-go]"); if (go) show(go.dataset.go);
  const cp = e.target.closest("[data-copy]"); if (cp) copy(cp, cp.previousElementSibling.textContent);
  const d = e.target.closest("details"); if (d && e.target.closest("summary")) thread[+d.dataset.i].open = !d.open;
});
async function copy(button, text) {
  try { await navigator.clipboard.writeText(text); } catch { return say("The browser did not allow copying."); }
  button.innerHTML = icon("check"); setTimeout(() => { button.innerHTML = icon("copy"); }, 1200);
}
$("#think").onclick = e => { const b = e.currentTarget; b.setAttribute("aria-pressed", b.getAttribute("aria-pressed") !== "true"); };
$("#ask").onsubmit = async e => {
  e.preventDefault();
  if (reply) return reply.abort();
  const text = $("#q").value.trim();
  if (!text || S?.engine.state !== "ready") return;
  const history = thread.filter(m => m.content && !m.error).map(({ role, content }) => ({ role, content }));
  const out = { role: "assistant", content: "", thought: "" };
  thread.push({ role: "user", content: text }, out);
  $("#q").value = ""; grow(); $("#speed").textContent = "";
  reply = new AbortController(); drawThread(); $("#thread").scrollTop = 1e9; draw();
  let queued = false;
  const paint = () => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; drawThread(); }); } };
  try {
    const body = { model: S.engine.model, messages: [...history, { role: "user", content: text }], stream: true, stream_options: { include_usage: true } };
    if ($("#think").getAttribute("aria-pressed") !== "true") body.reasoning_effort = "none";
    const r = await fetch("/v1/chat/completions", { method: "POST", signal: reply.signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error?.message || `The engine answered ${r.status}`);
    const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += value;
      const lines = buf.split("\n"); buf = lines.pop();
      for (const line of lines) {
        if (!line.startsWith("data:") || line.includes("[DONE]")) continue;
        const d = JSON.parse(line.slice(5));
        if (d.error) throw new Error(d.error.message);
        const delta = d.choices?.[0]?.delta || {};
        out.content += delta.content || ""; out.thought += delta.reasoning_content || delta.reasoning || "";
        const rate = d.timings?.predicted_per_second;
        if (rate) $("#speed").textContent = `${rate.toFixed(1)} tokens/s`;
        paint();
      }
    }
  } catch (err) { if (err.name !== "AbortError") out.error = err.message; }
  reply = null; drawThread(); draw(); $("#q").focus();
};
const grow = () => { const q = $("#q"); q.style.height = "auto"; q.style.height = `${q.scrollHeight}px`; };
$("#q").oninput = grow;
$("#q").onkeydown = e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!reply) $("#ask").requestSubmit(); } };
$("#clear").onclick = () => { reply?.abort(); thread = []; $("#speed").textContent = ""; drawThread(); $("#q").focus(); };

/* ---- the slab: one grain per expert block ---- */
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
const STONE = [58, 59, 64];
let grains = null;
// a fixed pseudo-random sequence, so the stone keeps its shape between frames and visits
const rand = seed => () => (seed = (seed * 16807) % 2147483647) / 2147483647;
function cut(n, w, h) {
  const cols = Math.max(1, Math.round(Math.sqrt(n * w / h))), rows = Math.ceil(n / cols), r = rand(7), cw = w / cols, ch = h / rows, pts = [];
  for (let y = 0; y <= rows; y++) for (let x = 0; x <= cols; x++)
    pts.push([(x + (x && x < cols ? (r() - .5) * .85 : 0)) * cw, (y + (y && y < rows ? (r() - .5) * .85 : 0)) * ch]);
  return { key: `${n}:${w}:${h}`, cols, pts, shade: Array.from({ length: cols * rows }, () => .78 + r() * .34), cells: cols * rows };
}
function drawSlab(map) {
  const c = $("#slab"), w = c.clientWidth, h = c.clientHeight, dpr = devicePixelRatio || 1;
  if (!w) return;
  const n = map ? map.tier.length : 2600;
  if (grains?.key !== `${n}:${w}:${h}`) grains = cut(n, w, h);
  c.width = w * dpr; c.height = h * dpr;
  const g = c.getContext("2d"); g.scale(dpr, dpr);
  const tier = { 0: rgb(css("--vram")), 1: rgb(css("--vram")), 2: rgb(css("--ram")), 3: rgb(css("--ssd")) };
  g.lineWidth = .6; g.strokeStyle = "#101114";
  for (let i = 0; i < grains.cells; i++) {
    const known = map && i < n, heat = known ? 1 - Math.exp(-(map.recent[i] || 0) / 8) : 0;
    const k = grains.shade[i] * (known ? .5 + .6 * heat : 1), col = known ? tier[map.tier[i]] || STONE : STONE;
    const x = i % grains.cols, y = i / grains.cols | 0, a = y * (grains.cols + 1) + x, b = a + grains.cols + 1;
    g.fillStyle = `rgb(${col.map(v => Math.min(255, v * k) | 0)})`;
    g.beginPath();
    for (const p of [a, a + 1, b + 1, b]) g.lineTo(...grains.pts[p]);
    g.closePath(); g.fill(); g.stroke();
  }
}
new ResizeObserver(() => { if (view === "memory" && S) drawMemory(); }).observe($("#slab"));

const keyHtml = parts => parts.map(([name, v, color]) => `<span style="--c:${color}">${name} <b class="num">${v}</b></span>`).join("");
function bar(id, parts, total, limit) {
  const el = $(`#${id}-bar`);
  if (el.children.length !== parts.length + (limit ? 1 : 0)) el.innerHTML = parts.map(() => "<i></i>").join("") + (limit ? "<u></u>" : "");
  parts.forEach(([name, v, color], i) => { const s = el.children[i]; s.style.cssText = `--c:${color};flex:${Math.max(0, v)} 0 0`; s.title = `${name}: ${gib(v)}`; });
  if (limit) { el.lastChild.style.left = `${Math.min(100, limit.at / total * 100)}%`; el.lastChild.title = limit.title; }
  $(`#${id}-key`).innerHTML = keyHtml(parts.map(([n, v, c]) => [n, gib(v), c]));
}
function drawMemory() {
  const { gpu, ram, engine: e, metrics: m } = S, on = e.state === "ready" || e.state === "loading", map = m?.experts_map;
  drawSlab(map);
  if (map) {
    const count = t => map.tier.filter(v => v === t).length, n = map.tier.length, pct = t => `${Math.round(count(t) / n * 100)}%`;
    $("#slab-sub").textContent = "Each grain is a piece of the model. Brighter means used more recently.";
    $("#slab-key").innerHTML = keyHtml([["Graphics memory", pct(0), "var(--vram)"], ["System memory", pct(2), "var(--ram)"], ["Disk", pct(3), "var(--ssd)"]]);
  } else {
    $("#slab-sub").textContent = on ? "The map appears after the first reply." : "Load a model to see where its pieces live.";
    $("#slab-key").innerHTML = "";
  }
  if (gpu) {
    const mine = on ? Math.min(e.vram_mib || 0, gpu.used_mib) : 0;
    bar("vram", [["Granite", mine, "var(--vram)"], ["Other programs", gpu.used_mib - mine, "var(--others)"], ["Free", gpu.free_mib, "var(--free)"]], gpu.total_mib,
      { at: S.settings.vram_budget_mib, title: `Granite's limit: ${gib(S.settings.vram_budget_mib)}` });
    $("#vram-free").textContent = `limit ${gib(S.settings.vram_budget_mib)}`;
  }
  const used = ram.total_mib - ram.free_mib, mine = on ? Math.min(e.rss_mib || 0, used) : 0;
  bar("ram", [["Granite", mine, "var(--ram)"], ["Other programs", used - mine, "var(--others)"], ["Free", ram.free_mib, "var(--free)"]], ram.total_mib);
  $("#ram-free").textContent = ram.limited_by === "commit" ? `${gib(ram.available_mib)} usable (page file)` : `${gib(ram.available_mib)} usable`;
  speedChart((m?.requests || []).filter(r => r.decode_tok_s).slice(0, 24).reverse());
  const ev = S.guard.events;
  $("#events").innerHTML = !S.guard.on ? "<li>The memory guard is off. Turn it on in Settings.</li>" : ev.length ? ev.map(x =>
    `<li class="${esc(x.kind)}"><time>${new Date(x.t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</time>${esc(x.text)}</li>`).join("")
    : "<li>Watching. Nothing has needed action.</li>";
  const f = [["gpu", "Graphics card", gpu ? `${gpu.name}${gpu.arch ? "" : " (not supported)"}` : "None found"], ["cpu", "Processor", S.cpu.name]];
  if (gpu?.util_pct != null) f.push(["load", "GPU load", `${gpu.util_pct}%`]);
  if (gpu?.temp_c != null) f.push(["temp", "Temperature", `${gpu.temp_c} °C`]);
  if (gpu?.power_w != null) f.push(["plug", "Power", `${Math.round(gpu.power_w)} W`]);
  if (e.load_s && e.state === "ready") f.push(["clock", "Load time", `${Math.round(e.load_s)} s`]);
  $("#facts").innerHTML = f.map(([i, k, v]) => `<div title="${k}"><dt>${icon(i)}<span class="sr">${k}</span></dt><dd>${esc(v)}</dd></div>`).join("");
}
let chartKey = "";
function speedChart(rows) {
  const el = $("#speed-chart"), key = JSON.stringify(rows.map(r => r.decode_tok_s)) + el.clientWidth;
  if (key === chartKey) return; chartKey = key;
  if (!rows.length) { el.innerHTML = '<p class="muted">The speed of each reply will show here.</p>'; return; }
  const w = el.clientWidth, h = 130, top = Math.max(...rows.map(r => r.decode_tok_s)), max = Math.ceil(top / 10) * 10, L = 30, B = 16, bw = Math.min(24, (w - L) / rows.length - 2);
  const y = v => (h - B) * (1 - v / max) + 6, base = y(0);
  el.innerHTML = `<svg role="img" aria-label="Tokens per second of the last ${rows.length} replies">${[0, max / 2, max].map(v =>
    `<line x1="${L}" x2="${w}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${L - 7}" y="${y(v) + 4}" text-anchor="end">${v}</text>`).join("")}${rows.map((r, i) => {
    const x = L + 4 + i * (bw + 2), t = y(r.decode_tok_s), k = Math.min(4, base - t, bw / 2);
    return `<path fill="var(--vram)" d="M${x} ${base}V${t + k}q0 ${-k} ${k} ${-k}h${bw - 2 * k}q${k} 0 ${k} ${k}V${base}Z"/><rect data-i="${i}" x="${x - 1}" y="0" width="${bw + 2}" height="${h}" fill="transparent"/>`;
  }).join("")}</svg><div class="tip" hidden></div>`;
  const tip = el.querySelector(".tip");
  el.onpointermove = ev => {
    const i = ev.target.dataset?.i; tip.hidden = i === undefined; if (tip.hidden) return;
    tip.textContent = `${rows[i].decode_tok_s.toFixed(1)} tokens/s, ${rows[i].output_tokens} tokens`;
    tip.style.left = `${Math.max(80, Math.min(w - 80, L + 4 + i * (bw + 2) + bw / 2))}px`; tip.style.top = `${y(rows[i].decode_tok_s)}px`;
  };
  el.onpointerleave = () => { tip.hidden = true; };
}

/* ---- models ---- */
async function loadModels() {
  models = await api("/api/models"); plans = {};
  drawModels();
  for (const m of models.models) if (!m.error) { try { plans[m.path] = await api("/api/plan", { path: m.path }); } catch { /* listed without a forecast */ } }
  drawModels();
}
let lastDownload = "";
function drawModels() {
  const e = S.engine, d = S.download, idle = e.state === "off" || e.state === "failed";
  if (d.state !== lastDownload) { const was = lastDownload; lastDownload = d.state; if (d.state === "done" && was) loadModels(); if (d.state === "failed") say(`Download failed: ${d.error}`); }
  $("#folder").textContent = models.folder || "";
  const mine = models.models.map((m, i) => {
    const p = plans[m.path], here = !idle && e.model === m.name;
    const bad = m.error || (idle && p?.ok === false), label = here ? "Unload" : "Load";
    return `<div class="model${here ? "" : " off"}"><img class="stone" src="favicon.svg" alt="" width="40" height="40"><h3>${esc(m.name)}</h3>
      <button class="ib big${here ? "" : " go"}" data-load="${i}" aria-label="${label}" data-tip="${label}"${(here ? e.state === "stopping" : !idle || bad) ? " disabled" : ""}>${icon(here ? "eject" : "play")}</button>
      ${m.error ? "" : `<div class="tags"><span title="File size">${icon("disk")}${size(m.size)}</span>${p?.ok && idle ? `<span title="Graphics memory it may use" style="--c:var(--vram)">${icon("gpu")}${gib(p.vram_budget_mib)}</span><span title="RAM it will use" style="--c:var(--ram)">${icon("ram")}${gib(p.ram_model_mib)}</span>` : ""}${m.drafter ? `<span title="Has a drafter, which speeds up replies">${icon("bolt")}Drafter</span>` : ""}</div>`}
      <p class="${bad ? "blocked" : ""}">${esc(m.error ? `Cannot be used: ${m.error}` : here ? "Loaded" : !idle ? "Unload the other model to use this one." : p ? (p.ok ? p.notes : [p.summary, ...p.notes]).join(" ") : "")}</p></div>`;
  }).join("") || '<p class="muted gap">No models yet. Download one below.</p>';
  const el = $("#models"); if (el._h !== mine) { el.innerHTML = mine; el._h = mine; }
  const have = new Set(models.models.map(m => m.name + ".basalt"));
  const cat = models.catalog.map(c => {
    const run = d.id === c.id && (d.state === "running" || d.state === "checking");
    const left = run && d.rate ? Math.round((d.total - d.done) / d.rate / 60) : null;
    const got = have.has(c.file), label = got ? "Downloaded" : run ? "Pause" : `Download ${size(c.bytes)}`;
    return `<div class="model${got ? "" : " off"}"><img class="stone" src="favicon.svg" alt="" width="40" height="40"><h3>${esc(c.title)}</h3>
      <button class="ib big" data-get="${c.id}" aria-label="${label}" data-tip="${label}"${got || d.state === "checking" ? " disabled" : ""}>${icon(got ? "check" : run ? "pause" : "download")}</button>
      <div class="tags"><span title="Download size">${icon("disk")}${size(c.bytes)}</span><span title="Least graphics memory" style="--c:var(--vram)">${icon("gpu")}from 4 GiB</span><span title="RAM it needs" style="--c:var(--ram)">${icon("ram")}about 20 GiB</span></div>
      <p>${esc(c.detail)}. ${esc(c.license)}.</p>
      ${run ? `<progress max="${d.total || 1}" value="${d.state === "checking" ? d.total : d.done}"></progress><p class="num">${d.state === "checking" ? "Checking the file" : `${size(d.done)} of ${size(d.total)}${left != null ? `, about ${left} min left` : ""}`}</p>` : ""}</div>`;
  }).join("");
  const cel = $("#catalog"); if (cel._h !== cat) { cel.innerHTML = cat; cel._h = cat; }
}
$("#models").onclick = attempt(async e => {
  const i = e.target.closest("[data-load]")?.dataset.load; if (i === undefined) return;
  const m = models.models[i];
  if (S.engine.model === m.name && S.engine.state !== "failed") await api("/api/unload", {}); else await load(m.path);
});
$("#catalog").onclick = attempt(async e => {
  const id = e.target.closest("[data-get]")?.dataset.get; if (!id) return;
  await api(S.download.state === "running" ? "/api/download/cancel" : "/api/download", { id });
});

/* ---- settings ---- */
const labels = () => {
  $("#o-vram").textContent = gib(+$("#s-vram").value);
  for (const b of $("#modes").children) { b.setAttribute("aria-pressed", b.dataset.mib === $("#s-vram").value); b.disabled = +b.dataset.mib > +$("#s-vram").max; }
  $("#o-ram").textContent = +$("#s-ram").value ? gib(+$("#s-ram").value) : "Automatic";
};
function fillSettings() {
  if (!S) return setTimeout(fillSettings, 200);
  const s = S.settings;
  $("#s-vram").max = S.gpu ? Math.floor((S.gpu.total_mib - 1024) / 256) * 256 : 15360;
  const fast = $("#modes").lastElementChild;              // on a smaller card, as much as the card can spare
  fast.dataset.mib = Math.min(11264, $("#s-vram").max); fast.lastElementChild.textContent = `${Math.round(fast.dataset.mib / 1024)} GiB`;
  $("#mode-note").textContent = "Gaming leaves the most room for a game. Replies are about half as fast.";
  $("#s-vram").value = s.vram_budget_mib; $("#s-ram").value = s.ram_reserve_mib; $("#s-ctx").value = s.context;
  $("#s-drafts").value = s.drafts; $("#s-guard").checked = s.guard; $("#s-dir").value = s.models_dir; $("#saved").textContent = "";
  $("#api-url").textContent = `${location.origin}/v1`; $("#about").textContent = `Granite ${S.version}. Built on Basalt by Jesús Gulfo and contributors (MIT).`;
  labels();
}
$("#s-vram").oninput = $("#s-ram").oninput = labels;
$("#modes").onclick = attempt(async e => {
  const b = e.target.closest("button"); if (!b) return;
  S.settings = await api("/api/settings", { vram_budget_mib: +b.dataset.mib });
  $("#s-vram").value = b.dataset.mib; labels();
  $("#mode-note").textContent = S.engine.state === "ready" ? "Saved. Unload and load the model to switch." : "Saved.";
});
$("#api-copy").onclick = e => copy(e.currentTarget, $("#api-url").textContent);
$("#settings").onsubmit = attempt(async e => {
  e.preventDefault();
  S.settings = await api("/api/settings", { vram_budget_mib: +$("#s-vram").value, ram_reserve_mib: +$("#s-ram").value, context: +$("#s-ctx").value,
    drafts: +$("#s-drafts").value, guard: $("#s-guard").checked, models_dir: $("#s-dir").value.trim() });
  $("#saved").textContent = S.engine.state === "ready" ? "Saved. Applies the next time you load." : "Saved.";
});
async function drawLog() { try { $("#log").textContent = (await api("/api/logs")).lines.join("\n") || "Nothing yet."; } catch { /* shown by poll */ } }
$("#v-settings details").addEventListener("toggle", drawLog);
$("#quit").onclick = attempt(async () => { await api("/api/quit", {}); $("#state").textContent = "Granite is closing"; });

show(location.hash.slice(1)); poll();
