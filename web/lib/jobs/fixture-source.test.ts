import { describe, expect, test } from "bun:test";
import type { Envelope } from "@/lib/analysis/pending-events";
import { createFixtureSource } from "./fixture-source";

function fakeClock(start: number) {
  let now = start;
  return {
    now: () => now,
    sleep: async (ms: number) => {
      now += ms;
    },
    set: (t: number) => (now = t),
  };
}

async function collect(events: AsyncIterable<Envelope>, count: number): Promise<Envelope[]> {
  const out: Envelope[] = [];
  for await (const envelope of events) {
    out.push(envelope);
    if (out.length === count) break;
  }
  return out;
}

describe("fixture source", () => {
  test("replays the demo log in order, after the given seq", async () => {
    const clock = fakeClock(1_000_000);
    const source = createFixtureSource(clock);
    const id = await source.create("https://halden.example/");
    const all = await collect((await source.events(id, -1, new AbortController().signal))!, 3);
    expect(all.map((e) => e.event.t)).toEqual(["page.found", "page.layout", "page.captured"]);

    const resumed = await collect((await source.events(id, 1, new AbortController().signal))!, 1);
    expect(resumed.map((e) => e.seq)).toEqual([2]);
  });

  test("events become available on the recorded schedule", async () => {
    const clock = fakeClock(1_000_000);
    const source = createFixtureSource(clock);
    const id = await source.create("https://halden.example/");
    const [found] = await collect((await source.events(id, -1, new AbortController().signal))!, 1);
    expect(found.seq).toBe(0);
    expect(clock.now()).toBeGreaterThan(1_000_000);
  });

  test("a hostname containing 'error' replays a log that ends in an error", async () => {
    const source = createFixtureSource(fakeClock(0));
    const id = await source.create("https://error.example.com/");
    const events = await collect((await source.events(id, -1, new AbortController().signal))!, 10);
    expect(events.at(-1)?.event).toMatchObject({ t: "error", code: "unreachable" });
  });

  test("the non-terminal demo log stays open until aborted", async () => {
    const source = createFixtureSource(fakeClock(0));
    const id = await source.create("https://halden.example/");
    const abort = new AbortController();
    const iterator = (await source.events(id, 3, abort.signal))![Symbol.asyncIterator]();
    const pending = iterator.next();
    abort.abort();
    expect((await pending).done).toBe(true);
  });

  test("unknown job ids are rejected", async () => {
    const source = createFixtureSource(fakeClock(0));
    expect(await source.events("nope", -1, new AbortController().signal)).toBeNull();
    expect(await source.events("hacked-1-1", -1, new AbortController().signal)).toBeNull();
  });
});
