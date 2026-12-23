// Pure rules for the screen. No DOM here, so `node --test` can check it.
const DAY_START = 6;
const NIGHT_START = 20;

export function mode(now, override) {
  if (override && now < override.until) return override.mode;
  const h = now.getHours();
  return h >= DAY_START && h < NIGHT_START ? "day" : "night";
}

export function nextSwitch(now) {
  const h = now.getHours();
  const next = new Date(now);
  if (h < DAY_START) next.setHours(DAY_START, 0, 0, 0);
  else if (h < NIGHT_START) next.setHours(NIGHT_START, 0, 0, 0);
  else {
    next.setDate(next.getDate() + 1);
    next.setHours(DAY_START, 0, 0, 0);
  }
  return next;
}

export function isStale(entry, maxAgeS, nowMs, fetchFailed) {
  if (fetchFailed || !entry || entry.error || entry.data == null) return true;
  return !entry.updated_at || nowMs / 1000 - entry.updated_at > maxAgeS;
}

export function clockText(date) {
  const h = date.getHours() % 12 || 12;
  return `${h}:${String(date.getMinutes()).padStart(2, "0")}`;
}

export function countdown(epochS, nowMs) {
  const minutes = Math.floor((epochS * 1000 - nowMs) / 60000);
  if (minutes <= 0) return "now";
  return minutes > 60 ? clockText(new Date(epochS * 1000)) : `${minutes} min`;
}

// A poll that overlaps a light tap would show the state from before the tap.
export function pollOutdated(startedMs, writesInFlight, lastWriteDoneMs) {
  return writesInFlight > 0 || startedMs <= lastWriteDoneMs;
}

// Rebuilding a button while it is being pressed loses the press.
export function makeGate() {
  const seen = new Map();
  return (name, signature) => {
    if (seen.get(name) === signature) return false;
    seen.set(name, signature);
    return true;
  };
}

export function leaveText(plan, nowMs) {
  if (plan.leave_now || plan.leave_by * 1000 < nowMs) return "Leave now";
  return `Leave by ${clockText(new Date(plan.leave_by * 1000))}`;
}

export function gameDetail(game, now) {
  const day = new Date(game.start * 1000);
  if (game.state !== "post" || day.toDateString() === now.toDateString()) return game.detail;
  return `${game.detail}, ${day.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })}`;
}

export function upcoming(events, nowMs) {
  return events.filter((e) => e.all_day || e.end * 1000 > nowMs);
}

export function dueText(epochS, hasTime, now) {
  const due = new Date(epochS * 1000);
  const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((midnight(due) - midnight(now)) / 86400000);
  if (days < 0 || (hasTime && due < now)) return "Overdue";
  if (days === 0) return hasTime ? `Today ${clockText(due)}` : "Today";
  if (days === 1) return "Tomorrow";
  return due.toLocaleDateString("en-US", { weekday: "short" });
}

// Removes by id (a refresh replaces the objects). Returns how to put it back, or null.
export function takeOut(items, id) {
  const index = items.findIndex((i) => i.id === id);
  if (index < 0) return null;
  const [item] = items.splice(index, 1);
  return () => { items.splice(index, 0, item); };
}

export function tomorrowText(event, now, stale) {
  if (!event) return "";
  const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
  const start = new Date(event.start * 1000);
  if (start.toDateString() !== tomorrow.toDateString()) return "";
  return `First tomorrow: ${clockText(start)} ${event.title}${stale ? ` (${stale})` : ""}`;
}

export function progressPercent(track, playing, sinceMs) {
  if (!track?.duration_ms) return 0;
  const done = track.progress_ms + (playing ? sinceMs : 0);
  return Math.min(100, Math.max(0, (done / track.duration_ms) * 100));
}

export function pickDevice(devices, chosenId) {
  const device = devices.find((d) => d.id === chosenId) ?? devices.find((d) => d.active)
    ?? (devices.length === 1 ? devices[0] : null);
  return device?.id ?? null;
}

export function renewText(days) {
  if (days == null || days > 14) return "";
  const when = days > 1 ? `in ${days} days` : days === 1 ? "tomorrow" : "today";
  return `Spotify sign-in ends ${when}`;
}

// An ad or private session plays without track details, and still has to move.
export function needsTransfer(data) {
  return Boolean(data?.playing || data?.track);
}

export function inAfternoon(now) {
  return now.getHours() >= 12 && now.getHours() < NIGHT_START;
}

// The same pick all day; "Another" moves along.
export function pick(list, now, skips) {
  const day = Math.floor(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) / 86400000);
  return list[(day + skips) % list.length];
}

export function outingsFor(outings, weather) {
  const bad = weather && (weather.precip_probability >= 50 || weather.high_f < 45);
  return bad ? outings.filter((o) => !o.outdoor) : outings;
}

function ago(epochS, now) {
  const days = Math.floor((now.getTime() / 1000 - epochS) / 86400);
  if (days < 1) return "today";
  if (days === 1) return "yesterday";
  if (days < 14) return `${days} days ago`;
  return days < 60 ? `${Math.floor(days / 7)} weeks ago` : `${Math.floor(days / 30)} months ago`;
}

export function thingsToDo(outings, projects, now) {
  const work = projects.map((p) => `Work on ${p.name} (last touched ${ago(p.pushed_at, now)})`);
  const out = outings.map((o) => o.text);
  const length = Math.max(out.length, work.length);
  return Array.from({ length }, (_, i) => [out[i], work[i]]).flat().filter(Boolean);
}

function postBy(epochS, now) {
  if (!epochS || epochS * 1000 < now.getTime()) return "";
  const due = new Date(epochS * 1000);
  const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((midnight(due) - midnight(now)) / 86400000);
  if (days === 0) return "post today";
  if (days === 1) return "post by tomorrow";
  const options = days < 7 ? { weekday: "short" } : { month: "short", day: "numeric" };
  return `post by ${due.toLocaleDateString("en-US", options)}`;
}

// event-tracker's ranking, from the top; the built-in list only when it has nothing.
export function videoIdea(ideas, fallback, now, skips) {
  if (!ideas?.length) return { text: pick(fallback, now, skips), note: "" };
  const idea = ideas[skips % ideas.length];
  return { text: idea.text, note: postBy(idea.post_by, now) };
}
