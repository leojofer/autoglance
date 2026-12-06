import { describe, expect, test } from "bun:test";
import demoLog from "@/fixtures/demo/events.ndjson";
import unreachableLog from "@/fixtures/unreachable/events.ndjson";
import type { Envelope } from "@/lib/schema.gen";
import { INITIAL, parseEnvelope, reduce, type AnalysisState } from "./reducer";

const envelopes = (ndjson: string) =>
  ndjson
    .split("\n")
    .filter(Boolean)
    .map((line) => parseEnvelope(line)!);

const full = envelopes(demoLog);
/** The capture part of the demo log: page.found, page.layout, page.captured. */
const demo = full.slice(0, 3);
const run = (events: Envelope[], from: AnalysisState = INITIAL) => events.reduce(reduce, from);
const at = (t: string) => full.findIndex(({ event }) => event.t === t);

describe("reduce", () => {
  test("the demo log reaches the sales page with layout and screenshots", () => {
    const state = run(demo);
    expect(state.seq).toBe(demo[2].seq);
    expect(state.found?.title).toContain("Second Brain");
    expect(state.layout?.blocks.length).toBeGreaterThan(0);
    expect(state.captured?.fold).toBe("/fixtures/demo/fold.jpg");
    expect(state.reached).toBe(1);
    expect(state.error).toBeNull();
  });

  test("page.found alone reaches no step; page.layout reaches the skeleton", () => {
    expect(run(demo.slice(0, 1)).reached).toBe(-1);
    expect(run(demo.slice(0, 2)).reached).toBe(0);
  });

  test("resuming from a mid-stream seq ends in the same state as one pass", () => {
    const resumed = run(demo.slice(2), run(demo.slice(0, 2)));
    expect(resumed).toEqual(run(demo));
  });

  test("a duplicate seq is ignored", () => {
    const once = run(demo);
    expect(reduce(once, demo[2])).toBe(once);
    expect(run([demo[0], demo[1], demo[1], demo[2]])).toEqual(once);
  });

  test("an out-of-order lower seq is ignored", () => {
    const state = run([demo[0], demo[2], demo[1]]);
    expect(state.seq).toBe(demo[2].seq);
    expect(state.layout).toBeNull();
    expect(state.captured).not.toBeNull();
  });

  test("an error is terminal", () => {
    const failed = run(envelopes(unreachableLog));
    expect(failed.error?.code).toBe("unreachable");
    const after = reduce(failed, { seq: 9, event: demo[1].event });
    expect(after).toBe(failed);
  });

  test("an error mid-stream keeps what arrived before it", () => {
    const state = run([
      demo[0],
      demo[1],
      { seq: 3, event: { t: "error", code: "timeout", message: "load timed out" } },
    ]);
    expect(state.layout).not.toBeNull();
    expect(state.error?.code).toBe("timeout");
    expect(state.reached).toBe(0);
  });

  test("done keeps the captured page and moves seq", () => {
    const state = run([...demo, { seq: 3, event: { t: "done", report: "https://art/r.json" } }]);
    expect(state.seq).toBe(3);
    expect(state.captured).toEqual(run(demo).captured);
    expect(state.reached).toBe(run(demo).reached);
  });
});

describe("reduce, steps 03–10", () => {
  test("the full demo log reaches the results with every part folded in", () => {
    const state = run(full);
    expect(state.attention?.grid.cols).toBe(12);
    expect(state.hero?.persona.avatar).toBeTruthy();
    expect(state.visits).toHaveLength(100);
    expect(state.merged?.friction.length).toBeGreaterThan(0);
    expect(state.improved?.ops.length).toBeGreaterThan(0);
    expect(state.results?.op_ids).toEqual(state.improved!.ops.map((op) => op.op_id));
    expect(state.versions).toHaveLength(4);
    expect(state.scores).toHaveLength(4);
    expect(state.reached).toBe(9);
  });

  test("each event moves the reached step forward", () => {
    const reachedAfter = (t: string) => run(full.slice(0, at(t) + 1)).reached;
    expect(reachedAfter("attention.map")).toBe(3);
    expect(reachedAfter("crowd.hero")).toBe(4);
    expect(reachedAfter("crowd.visit")).toBe(5);
    expect(reachedAfter("crowd.merged")).toBe(6);
    expect(reachedAfter("page.version")).toBe(7);
    expect(reachedAfter("version.scored")).toBe(7);
    expect(reachedAfter("page.improved")).toBe(9);
    expect(reachedAfter("results")).toBe(9);
  });

  test("a visitor seen twice under a new seq is kept once", () => {
    const visit = full[at("crowd.visit")];
    const state = run([...full.slice(0, at("crowd.visit") + 1), { seq: visit.seq + 500, event: visit.event }]);
    expect(state.visits).toHaveLength(1);
    expect(state.seq).toBe(visit.seq + 500);
  });
});

describe("parseEnvelope", () => {
  test("accepts page.improved", () => {
    expect(parseEnvelope(JSON.stringify(full[at("page.improved")]))?.event.t).toBe("page.improved");
  });


  test("rejects malformed and unknown payloads", () => {
    expect(parseEnvelope("not json")).toBeNull();
    expect(parseEnvelope('{"seq":"1","event":{"t":"page.found"}}')).toBeNull();
    expect(parseEnvelope('{"seq":1,"event":{"t":"crowd.sneeze"}}')).toBeNull();
    expect(parseEnvelope('{"seq":1,"event":{"t":"page.found","title":"x","favicon":null}}')).not.toBeNull();
  });
});
