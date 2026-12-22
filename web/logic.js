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
