import test from "node:test";
import assert from "node:assert/strict";
import {
  mode, nextSwitch, isStale, countdown, pollOutdated, makeGate, leaveText, gameDetail, upcoming, dueText, takeOut, tomorrowText, progressPercent, pickDevice, renewText, needsTransfer,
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

test("ended events drop off, all-day ones stay", () => {
  const now = new Date(2026, 11, 22, 12, 0).getTime();
  const s = now / 1000;
  const list = [
    { title: "done", start: s - 7200, end: s - 3600, all_day: false },
    { title: "now", start: s - 60, end: s + 60, all_day: false },
    { title: "all", start: s - 40000, end: s + 40000, all_day: true },
  ];
  assert.deepEqual(upcoming(list, now).map((e) => e.title), ["now", "all"]);
});

test("due labels", () => {
  const now = new Date(2026, 11, 22, 12, 0); // Tuesday
  const s = (d, h = 0) => new Date(2026, 11, d, h).getTime() / 1000;
  assert.equal(dueText(s(22), false, now), "Today");
  assert.equal(dueText(s(22, 17), true, now), "Today 5:00");
  assert.equal(dueText(s(23), false, now), "Tomorrow");
  assert.equal(dueText(s(25), false, now), "Fri");
  assert.equal(dueText(s(22, 9), true, now), "Overdue");
  assert.equal(dueText(s(20), false, now), "Overdue");
});

test("ticking a task after a refresh removes that task, and can restore it", () => {
  const items = [{ id: "a" }, { id: "b" }, { id: "c" }]; // fresh objects from a poll
  const undoIt = takeOut(items, "a");
  assert.deepEqual(items.map((i) => i.id), ["b", "c"]);
  undoIt();
  assert.deepEqual(items.map((i) => i.id), ["a", "b", "c"]);
  assert.equal(takeOut(items, "gone"), null);
  assert.equal(items.length, 3);
});

test("first tomorrow is only shown if it really is tomorrow, and marked if old", () => {
  const now = new Date(2026, 11, 22, 22, 0);
  const event = (d) => ({ title: "Class", start: new Date(2026, 11, d, 10).getTime() / 1000 });
  assert.equal(tomorrowText(event(23), now, ""), "First tomorrow: 10:00 Class");
  assert.equal(tomorrowText(event(23), now, "as of 2:12"), "First tomorrow: 10:00 Class (as of 2:12)");
  assert.equal(tomorrowText(event(17), now, ""), "");
  assert.equal(tomorrowText(null, now, ""), "");
});

test("progress moves on while playing and stays within the song", () => {
  const track = { progress_ms: 50000, duration_ms: 200000 };
  assert.equal(progressPercent(track, false, 10000), 25);
  assert.equal(progressPercent(track, true, 10000), 30);
  assert.equal(progressPercent(track, true, 999999), 100);
  assert.equal(progressPercent(null, true, 0), 0);
  assert.equal(progressPercent({ progress_ms: 5, duration_ms: 0 }, true, 0), 0);
});

test("play goes to the chosen device, else the active one, else the only one", () => {
  const pc = { id: "pc", active: false };
  const phone = { id: "ph", active: true };
  assert.equal(pickDevice([pc, phone], "pc"), "pc");
  assert.equal(pickDevice([pc, phone], "gone"), "ph");
  assert.equal(pickDevice([pc], null), "pc");
  assert.equal(pickDevice([pc, { id: "x", active: false }], null), null);
  assert.equal(pickDevice([], null), null);
});

test("sign-in warning only in the last two weeks", () => {
  assert.equal(renewText(15), "");
  assert.equal(renewText(null), "");
  assert.equal(renewText(14), "Spotify sign-in ends in 14 days");
  assert.equal(renewText(1), "Spotify sign-in ends tomorrow");
  assert.equal(renewText(0), "Spotify sign-in ends today");
});

test("choosing a device moves anything that is playing, even without track details", () => {
  assert.equal(needsTransfer({ playing: true, track: null }), true);
  assert.equal(needsTransfer({ playing: false, track: { title: "x" } }), true);
  assert.equal(needsTransfer({ playing: false, track: null }), false);
  assert.equal(needsTransfer(undefined), false);
});
