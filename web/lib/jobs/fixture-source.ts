import demo from "@/fixtures/demo/events.ndjson";
import unreachable from "@/fixtures/unreachable/events.ndjson";
import type { Envelope } from "@/lib/schema.gen";
import type { JobSource } from "./source";

const FIXTURES = {
  demo: parseLog(demo),
  unreachable: parseLog(unreachable),
};

type FixtureName = keyof typeof FIXTURES;

/** How long the real pipeline takes to produce each event, roughly. */
const DELAY_MS: Record<Envelope["event"]["t"], number> = {
  "page.found": 900,
  "page.layout": 1800,
  "page.captured": 4500,
  "attention.map": 2500,
  "crowd.hero": 3500,
  // Live visits arrive in bursts; the grid staggers them itself (crowd.tsx).
  "crowd.visit": 20,
  "crowd.merged": 1800,
  // The versions are written in parallel and arrive close together; then each is tested on the crowd.
  "page.version": 2200,
  "version.scored": 1800,
  // The best version and its numbers follow at once: they were measured while scoring.
  "page.improved": 600,
  results: 400,
  error: 2500,
  done: 500,
};

interface Clock {
  now(): number;
  sleep(ms: number, signal: AbortSignal): Promise<void>;
}

const realClock: Clock = {
  now: () => Date.now(),
  sleep: (ms, signal) =>
    new Promise((resolve) => {
      const timer = setTimeout(resolve, ms);
      signal.addEventListener("abort", () => (clearTimeout(timer), resolve()), { once: true });
    }),
};

/**
 * Replays a recorded event log as if a pipeline were producing it. The job id
 * carries the fixture and the creation time, so every connection to the same
 * job sees the same log on the same schedule, with no storage.
 */
export function createFixtureSource(clock: Clock = realClock): JobSource {
  return {
    async create(url) {
      const random = crypto.getRandomValues(new Uint32Array(1))[0].toString(36);
      return `${pickFixture(url)}-${clock.now().toString(36)}-${random}`;
    },

    async events(id, after, signal) {
      const job = parseJobId(id);
      if (!job) return null;
      return replay(FIXTURES[job.fixture], job.createdAt, after, signal, clock);
    },
  };
}

async function* replay(
  log: Envelope[],
  createdAt: number,
  after: number,
  signal: AbortSignal,
  clock: Clock,
): AsyncGenerator<Envelope> {
  let due = createdAt;
  for (const envelope of log) {
    due += DELAY_MS[envelope.event.t];
    if (envelope.seq <= after) continue;
    const wait = due - clock.now();
    if (wait > 0) await clock.sleep(wait, signal);
    if (signal.aborted) return;
    yield envelope;
    if (envelope.event.t === "error") return;
  }
  // The recorded log stops here; a real job would still be running.
  if (!signal.aborted) await new Promise((resolve) => signal.addEventListener("abort", resolve, { once: true }));
}

/** A hostname containing "error" replays the failing fixture. */
function pickFixture(url: string): FixtureName {
  return new URL(url).hostname.includes("error") ? "unreachable" : "demo";
}

function parseJobId(id: string): { fixture: FixtureName; createdAt: number } | null {
  const match = /^(\w+)-([0-9a-z]+)-[0-9a-z]+$/.exec(id);
  if (!match || !(match[1] in FIXTURES)) return null;
  return { fixture: match[1] as FixtureName, createdAt: parseInt(match[2], 36) };
}

function parseLog(ndjson: string): Envelope[] {
  return ndjson
    .split("\n")
    .filter((line) => line.trim())
    .map((line) => JSON.parse(line) as Envelope);
}
