import {
  mode, nextSwitch, isStale, clockText, countdown, pollOutdated, makeGate, leaveText, gameDetail,
} from "./logic.js";

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text; // feed text is never parsed as HTML
  return node;
};

// ---- API ----------------------------------------------------------------
const keyInUrl = new URLSearchParams(location.hash.slice(1)).get("key");
if (keyInUrl) localStorage.setItem("apiKey", keyInUrl);

async function api(path, method = "GET") {
  const headers = {};
  const key = localStorage.getItem("apiKey");
  if (key) headers["X-API-KEY"] = key;
  if (method !== "GET") headers["X-SmartPanel"] = "1";
  const resp = await fetch(path, { method, headers, cache: "no-store", signal: AbortSignal.timeout(20000) });
  if (!resp.ok) throw new Error(`${resp.status}`);
  return resp.json();
}

// ---- State: the last good answer is kept when a request fails ------------
const state = {};
const failed = {};

const changed = makeGate();
const fetchedAt = {};
let lightsBusy = 0;
let lightsWritten = 0;

async function poll(name, path, every) {
  const started = Date.now();
  try {
    const answer = await api(path);
    if (name !== "lights" || !pollOutdated(started, lightsBusy, lightsWritten)) state[name] = answer;
    fetchedAt[name] = Date.now();
    failed[name] = false;
  } catch {
    failed[name] = true;
  }
  render();
  setTimeout(() => poll(name, path, every), every * 1000);
}

function staleText(name, maxAge) {
  const entry = state[name];
  if (!isStale(entry, maxAge, Date.now(), failed[name])) return "";
  return entry?.updated_at ? `as of ${clockText(new Date(entry.updated_at * 1000))}` : "not available";
}

// ---- Clock and mode ------------------------------------------------------
let override = null;
$("clock").addEventListener("click", () => {
  const now = new Date();
  override = { mode: mode(now, override) === "day" ? "night" : "day", until: nextSwitch(now) };
  render();
});

function renderClock(now) {
  document.body.className = mode(now, override);
  $("time").textContent = clockText(now);
  $("date").textContent = now.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
}

// ---- Panels --------------------------------------------------------------
const degrees = (v) => (v == null ? "–" : `${Math.round(v)}°`);

function renderWeather() {
  const w = state.weather?.data;
  const night = document.body.className === "night";
  $("weather-stale").textContent = staleText("weather", 3 * 3600);
  if (!w) {
    for (const id of ["temp", "range", "wear", "note"]) $(id).textContent = "";
    return;
  }
  $("temp").textContent = degrees(w.current_temp_f);
  const t = w.tomorrow;
  $("range").textContent = night
    ? `Tomorrow ${degrees(t.high_f)}, low ${degrees(t.low_f)}, ${t.precip_probability ?? 0}% rain`
    : `High ${degrees(w.high_f)}, low ${degrees(w.low_f)}`;
  $("wear").textContent = w.wear.length ? `Wear: ${w.wear.join(", ")}` : "";
  $("note").textContent = w.note ?? "";
}

let lightError = "";

async function changeLight(path, ids, on) {
  const lights = state.lights?.data ?? [];
  const before = lights.filter((l) => ids.includes(l.uniqueId)).map((l) => [l, l.on]);
  before.forEach(([l]) => (l.on = on)); // show it at once
  lightError = "";
  lightsBusy++;
  render();
  try {
    const result = await api(path, "POST");
    if (result.failed_ids?.length) throw new Error("partial");
  } catch {
    before.forEach(([l, was]) => (l.on = was));
    lightError = "Couldn't reach Homebridge";
    setTimeout(() => { lightError = ""; render(); }, 8000);
  }
  lightsBusy--;
  lightsWritten = Date.now();
  render();
}

function renderLights() {
  const lights = state.lights?.data ?? [];
  const stale = staleText("lights", 60);
  $("lights-stale").textContent = stale;
  $("lights-error").textContent = lightError;
  const night = document.body.className === "night";
  if (!changed("lights", JSON.stringify([night, stale, lights]))) return;
  const on = lights.filter((l) => l.on);
  // By day, only what was left on; at night, everything.
  const nodes = (night ? lights : on).map((l) => {
    const b = el("button", `light${l.on ? " on" : ""}`, l.name);
    b.type = "button";
    b.setAttribute("aria-pressed", l.on);
    b.onclick = () => changeLight(`/api/lights/${encodeURIComponent(l.uniqueId)}/toggle`, [l.uniqueId], !l.on);
    return b;
  });
  if (on.length) {
    const all = el("button", "light all", "All off");
    all.type = "button";
    all.onclick = () => changeLight("/api/lights/all_off", on.filter((l) => l.type === "Lightbulb").map((l) => l.uniqueId), false);
    nodes.push(all);
  } else if (!night && !stale) {
    nodes.push(el("div", "sub", "All lights are off"));
  }
  $("lights-list").replaceChildren(...nodes);
}

function renderDepartures() {
  const d = state.departures?.data;
  $("departures-stale").textContent = staleText("departures", 90);
  const now = Date.now();
  const rows = (d?.departures ?? [])
    .filter((x) => x.time * 1000 > now) // never count down to a train that has gone
    .map((x) => {
      const row = el("div", "row");
      const kind = x.route === "L" || x.route === "B" ? x.route : x.route.startsWith("T") ? "" : "bus";
      row.append(el("span", `tag ${kind}`, x.route), el("span", "grow", x.to));
      if (x.live) row.append(el("span", "live", "live"));
      row.append(el("b", "", countdown(x.time, now)));
      return row;
    });
  $("departures-list").replaceChildren(...(rows.length ? rows : [el("div", "sub", "No departures listed")]));
  $("alerts").replaceChildren(...(d?.alerts ?? []).slice(0, 2).map((a) => el("div", "alert", `${a.route}: ${a.text}`)));
}

const at = (epoch) => clockText(new Date(epoch * 1000));

async function setGoing(game) {
  try {
    await api(`/api/games/${encodeURIComponent(game.id)}/going`, game.going ? "DELETE" : "POST");
    state.games = await api("/api/games");
  } catch { /* the button keeps its old state */ }
  render();
}

function renderGames() {
  const games = Array.isArray(state.games) ? state.games : [];
  const now = Date.now();
  $("game-stale").textContent = failed.games && fetchedAt.games ? `as of ${clockText(new Date(fetchedAt.games))}` : "";
  const leave = games.map((g) => (g.plan ? leaveText(g.plan, now) : ""));
  if (!changed("games", JSON.stringify([games, leave, failed.games, Boolean(state.scores?.data)]))) return;
  const nodes = games.map((g, i) => {
    const box = el("div", `game${g.today && g.going ? " today" : ""}`);
    const head = el("div", "row");
    const when = g.today
      ? `Today ${at(g.start)}`
      : new Date(g.start * 1000).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
    const title = el("div", "grow");
    title.append(el("div", "", `vs ${g.opponent}`), el("div", "sub", when));
    const button = el("button", `go${g.going ? " yes" : ""}`, g.going ? "Going ✓" : "I'm going");
    button.type = "button";
    button.onclick = () => setGoing(g);
    head.append(title, button);
    box.append(head);
    if (g.plan) {
      const p = g.plan;
      box.append(el("div", "leave", leave[i]));
      // Once that L has gone, its times are no use
      if (p.l_departs * 1000 > now) {
        box.append(el("div", "sub", `L at ${at(p.l_departs)}, B at ${at(p.b_departs)}, arrive ${at(p.arrive)}`));
      }
    }
    return box;
  });
  const empty = failed.games ? "Games not available"
    : !state.scores?.data ? "Loading games" : "No home games listed";
  $("game-list").replaceChildren(...(nodes.length ? nodes : [el("div", "sub", empty)]));
}

function match(game) {
  const box = el("div", "match");
  const { home, away } = game;
  const started = game.state !== "pre";
  for (const [side, other] of [[away, home], [home, away]]) {
    const line = el("div", `score${started && Number(side.score) < Number(other.score) ? " behind" : ""}`);
    line.append(el("span", "", side.name), el("b", "", started ? side.score : ""));
    box.append(line);
  }
  box.append(el("div", "sub", gameDetail(game, new Date())));
  if (game.leaders.length) box.append(el("div", "sub", game.leaders.map((l) => `${l.name} ${l.text}`).join(", ")));
  return box;
}

function renderScores() {
  const s = state.scores?.data;
  $("scores-stale").textContent = staleText("scores", 120);
  const nodes = [s?.sixers, s?.eagles].filter(Boolean).map(match);
  $("scores-list").replaceChildren(...(nodes.length ? nodes : [el("div", "sub", "No game today")]));
}

function renderBanner() {
  const pihole = state.pihole;
  let text = "";
  if (Object.values(failed).some(Boolean)) text = "Can't reach the hub. Showing the last data.";
  else if (pihole?.data?.status === "disabled") text = "Pi-hole blocking is off";
  else if (pihole?.error && pihole.error !== "not yet fetched") text = "Pi-hole isn't responding";
  $("banner").textContent = text;
}

function render() {
  renderClock(new Date());
  if (lightsBusy === 0 || state.lights) renderLights();
  renderWeather();
  renderDepartures();
  renderGames();
  renderScores();
  renderBanner();
}

// ---- Start ---------------------------------------------------------------
poll("weather", "/api/weather/today", 60);
poll("lights", "/api/lights", 5);
poll("departures", "/api/departures", 15);
poll("scores", "/api/scores", 15);
poll("games", "/api/games", 10);
poll("pihole", "/api/pihole", 60);
setInterval(render, 5000);
render();

// Reload once a night to pick up updates, but only if the hub is there to serve it.
const loadedOn = new Date().toDateString();
setInterval(async () => {
  const now = new Date();
  if (now.getHours() !== 4 || now.toDateString() === loadedOn) return;
  try {
    if ((await fetch("/healthz", { cache: "no-store" })).ok) location.reload();
  } catch { /* try again next minute */ }
}, 60000);
