import test from "node:test";
import assert from "node:assert/strict";
import {
  mode, nextSwitch, isStale, countdown, pollOutdated, makeGate, leaveText, gameDetail,
} from "../web/logic.js";

const at = (h, m = 0) => new Date(2026, 11, 21, h, m);

test("day from 06:00, night from 20:00", () => {
  assert.equal(mode(at(5, 59), null), "night");
  assert.equal(mode(at(6), null), "day");
  assert.equal(mode(at(19, 59), null), "day");
  assert.equal(mode(at(20), null), "night");
});

test("a tap overrides until the next switch", () => {
  const override = { mode: "night", until: nextSwitch(at(9)) };
  assert.equal(override.until.getHours(), 20);
  assert.equal(mode(at(19, 59), override), "night");
  assert.equal(mode(new Date(2026, 11, 22, 6), override), "day");
  assert.equal(nextSwitch(at(22)).getTime(), new Date(2026, 11, 22, 6).getTime());
});

test("stale on error, lost connection, old or missing data", () => {
  const now = 1_000_000_000;
  const good = { data: [], updated_at: now / 1000 - 10, error: null };
  assert.equal(isStale(good, 60, now, false), false);
  assert.equal(isStale({ ...good, error: "boom" }, 60, now, false), true);
  assert.equal(isStale(good, 60, now, true), true);
  assert.equal(isStale({ ...good, updated_at: now / 1000 - 61 }, 60, now, false), true);
  assert.equal(isStale({ ...good, data: null }, 60, now, false), true);
  assert.equal(isStale(undefined, 60, now, false), true);
});

test("countdown", () => {
  const now = new Date(2026, 11, 21, 8, 0).getTime();
  assert.equal(countdown(now / 1000 - 5, now), "now");
  assert.equal(countdown(now / 1000 + 250, now), "4 min");
  assert.equal(countdown(now / 1000 + 7200, now), "10:00");
});

test("a light poll that overlaps a tap is ignored", () => {
  assert.equal(pollOutdated(1000, 1, 0), true); // write still in flight
  assert.equal(pollOutdated(1000, 0, 1500), true); // started before the write finished
  assert.equal(pollOutdated(2000, 0, 1500), false);
});

test("a panel is only rebuilt when it changes, so presses aren't lost", () => {
  const changed = makeGate();
  assert.equal(changed("lights", "a"), true);
  assert.equal(changed("lights", "a"), false);
  assert.equal(changed("lights", "b"), true);
});

test("an old leave-by time turns into Leave now", () => {
  const now = new Date(2026, 11, 23, 18, 0).getTime();
  const plan = { leave_by: now / 1000 + 600, leave_now: false };
  assert.equal(leaveText(plan, now), "Leave by 6:10");
  assert.equal(leaveText(plan, now + 11 * 60000), "Leave now");
  assert.equal(leaveText({ ...plan, leave_now: true }, now), "Leave now");
});

test("a final from another day shows its date", () => {
  const now = new Date(2026, 11, 22, 8, 0);
  const game = (d) => ({ state: "post", detail: "Final", start: d.getTime() / 1000 });
  assert.equal(gameDetail(game(new Date(2026, 11, 19, 13)), now), "Final, Sat, Dec 19");
  assert.equal(gameDetail(game(new Date(2026, 11, 22, 1)), now), "Final");
});
