// Turns recorded pipeline output into a web replay fixture.
//   bun scripts/import-capture.ts ../fixtures/capture/buildingasecondbrain demo \
//     [../fixtures/crowd/demo ../fixtures/score/demo]
// The capture dir supplies steps 01–02. With crowd and score dirs the log goes
// on through 09: attention map, hero, 100 visits, merged map, an improved page
// and results, in the order the pipeline emits them.
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { Envelope, JobEvent, PageImproved } from "@/lib/analysis/pending-events";

const [source, name, crowd, score] = process.argv.slice(2);
if (!source || !name || (crowd && !score)) {
  throw new Error("usage: import-capture.ts <capture dir> <fixture name> [<crowd dir> <score dir>]");
}

const assets = join("public/fixtures", name);
rmSync(assets, { recursive: true, force: true });
mkdirSync(assets, { recursive: true });
mkdirSync(join("fixtures", name), { recursive: true });

const readLines = (path: string) => readFileSync(path, "utf8").split("\n").filter(Boolean);
const readJson = <T>(path: string) => JSON.parse(readFileSync(path, "utf8")) as T;

const events: JobEvent[] = readLines(join(source, "events.ndjson")).map((line) => {
  const { event } = JSON.parse(line) as Envelope;
  if (event.t !== "page.captured") return event;
  const files = { ...event };
  for (const key of ["fold", "full", "mobile", "thumb", "tree"] as const) {
    cpSync(join(source, files[key]), join(assets, files[key]));
    files[key] = `/fixtures/${name}/${files[key]}`;
  }
  return files;
});

if (crowd && score) {
  const crowdEvents = readLines(join(crowd, "events.ndjson")).map((line) => JSON.parse(line) as JobEvent);
  const results = join(score, "results.priced.json");
  events.push(
    readJson<JobEvent>(join(score, "attention.map.json")),
    ...crowdEvents,
    readJson<JobEvent>(join(score, "crowd.merged.json")),
    improvedPlaceholder(name),
    readJson<JobEvent>(existsSync(results) ? results : join(score, "results.json")),
  );
}

const log = events.map((event, seq) => JSON.stringify({ seq, event }));
writeFileSync(join("fixtures", name, "events.ndjson"), log.join("\n") + "\n");
console.log(`wrote fixtures/${name}/events.ndjson (${log.length} events) and ${assets}/`);

/**
 * PLACEHOLDER until the render stage records a real before/after: the
 * original screenshots with ops that answer the merged friction list.
 */
function improvedPlaceholder(fixture: string): PageImproved {
  const base = `/fixtures/${fixture}`;
  return {
    t: "page.improved",
    ops: [
      {
        op_id: "op1",
        op: "replace_text",
        rationale: "Name who it’s for in the headline, so first-timers know in one glance it’s for them.",
      },
      {
        op_id: "op2",
        op: "restyle",
        rationale: "Give the main CTA the accent colour and more weight, so it stops getting skipped.",
      },
      {
        op_id: "op3",
        op: "insert",
        rationale: "Add a short proof row under the CTA for visitors arriving from an ad.",
      },
    ],
    fold: `${base}/fold.jpg`,
    full: `${base}/full.jpg`,
    preview: `${base}/fold.jpg`,
  };
}
