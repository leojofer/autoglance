import { describe, expect, test } from "bun:test";
import { advance, lastStepFor, START, STEPS, visibleStep, type Playhead } from "./steps";

const indexOf = (id: string) => STEPS.findIndex((step) => step.id === id);
const SKELETON = indexOf("skeleton");
const SALES = indexOf("sales-page");

/** Calls advance whenever it asks to be woken, until `until`. Returns each step entered and when. */
function play(reachedAt: [number, number][], until: number): [string, number][] {
  let playhead: Playhead = START;
  const entered: [string, number][] = [];
  const times = new Set(reachedAt.map(([t]) => t));
  let wakeAt: number | null = null;
  for (let now = 0; now <= until; now++) {
    const reached = Math.max(-1, ...reachedAt.filter(([t]) => t <= now).map(([, step]) => step));
    if (!times.has(now) && wakeAt !== now) continue;
    const result = advance(playhead, reached, now);
    if (result.playhead !== playhead) entered.push([STEPS[result.playhead.step].id, now]);
    playhead = result.playhead;
    wakeAt = result.wakeAt;
  }
  return entered;
}

describe("triggers", () => {
  test("each built event unlocks its step; planned ones exist in the machine", () => {
    expect(STEPS).toHaveLength(10);
    expect(lastStepFor("page.found")).toBe(-1);
    expect(lastStepFor("page.layout")).toBe(SKELETON);
    expect(lastStepFor("page.captured")).toBe(SALES);
    expect(lastStepFor("attention.map")).toBe(indexOf("heat-map"));
    expect(lastStepFor("page.improved")).toBe(STEPS.length - 1);
    expect(STEPS.at(-1)!.id).toBe("results");
    // The metrics fill in on the final screen; their arrival unlocks no step of its own.
    expect(lastStepFor("results")).toBe(-1);
  });
});

describe("advance", () => {
  test("a step starts only when its event arrives", () => {
    expect(play([], 5000)).toEqual([]);
    expect(play([[700, SKELETON]], 5000)).toEqual([["skeleton", 700]]);
  });

  test("a fast follow-up event waits for the skeleton's minimum dwell", () => {
    const dwell = STEPS[SKELETON].minDwellMs;
    expect(play([[100, SKELETON], [200, SALES]], 10_000)).toEqual([
      ["skeleton", 100],
      ["sales-page", 100 + dwell],
    ]);
  });

  test("a slow follow-up event starts its step on arrival", () => {
    expect(play([[100, SKELETON], [6000, SALES]], 10_000)).toEqual([
      ["skeleton", 100],
      ["sales-page", 6000],
    ]);
  });

  test("events that arrive together still play every step in order", () => {
    const dwell = STEPS[SKELETON].minDwellMs;
    expect(play([[0, SALES]], 10_000)).toEqual([
      ["skeleton", 0],
      ["sales-page", dwell],
    ]);
  });

  test("steps sharing a trigger play one after the other", () => {
    const monitor = indexOf("monitor");
    const heat = indexOf("heat-map");
    const start: Playhead = { step: SALES, since: 0 };
    const first = advance(start, heat, 5000);
    expect(first.playhead.step).toBe(monitor);
    expect(first.wakeAt).toBe(5000 + STEPS[monitor].minDwellMs);
    expect(advance(first.playhead, heat, first.wakeAt!).playhead.step).toBe(heat);
  });
});

describe("artboards", () => {
  test("are numbered 01, 02, … in step order", () => {
    expect(STEPS.map((step) => step.artboard.slice(0, 2))).toEqual(
      STEPS.map((_, i) => String(i + 1).padStart(2, "0")),
    );
  });
});

describe("visibleStep", () => {
  test("nothing renders before the first step", () => {
    expect(visibleStep(START, -1)).toBeNull();
  });

  test("a playhead restored after reload waits for the replay, then shows its step without replaying earlier ones", () => {
    const restored: Playhead = { step: SALES, since: 0 };
    expect(visibleStep(restored, -1)).toBeNull();
    expect(visibleStep(restored, SKELETON)).toBeNull();
    expect(visibleStep(restored, SALES)).toBe("sales-page");
    expect(advance(restored, SALES, 10).playhead).toBe(restored);
  });
});
