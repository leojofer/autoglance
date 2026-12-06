// Records a finished pipeline job as a web replay fixture.
//   bun scripts/record-job.ts <report.json URL> <fixture name>
// The report is the job's folded event log (modal_app/pipeline.py `fold`). Its
// files are downloaded to public/fixtures/<name>/ and the log is rebuilt in
// the order the pipeline emits it.
import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { Envelope, Report } from "@/lib/schema.gen";

type JobEvent = Envelope["event"];

const [reportUrl, name] = process.argv.slice(2);
if (!reportUrl || !name) throw new Error("usage: record-job.ts <report.json URL> <fixture name>");

const assets = join("public/fixtures", name);
rmSync(assets, { recursive: true, force: true });
mkdirSync(assets, { recursive: true });
mkdirSync(join("fixtures", name), { recursive: true });

async function download(url: string): Promise<Response> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  return response;
}

/** Saves one artifact next to the fixture and returns its public path. */
async function save(url: string): Promise<string> {
  const file = url.slice(url.lastIndexOf("/") + 1);
  writeFileSync(join(assets, file), Buffer.from(await (await download(url)).arrayBuffer()));
  return `/fixtures/${name}/${file}`;
}

const report = (await (await download(reportUrl)).json()) as Report;
const { found, layout, captured, attention, hero, visits, merged, versions, scores, improved, results, error } = report;

const events: (JobEvent | null | undefined)[] = [
  found,
  layout,
  captured && {
    ...captured,
    fold: await save(captured.fold),
    full: await save(captured.full),
    mobile: await save(captured.mobile),
    thumb: await save(captured.thumb),
    tree: await save(captured.tree),
  },
  attention,
  hero,
  ...visits,
  merged,
  ...(await Promise.all(versions.map(async (v) => ({ ...v, fold: await save(v.fold), full: await save(v.full) })))),
  ...scores,
  improved && { ...improved, fold: await save(improved.fold), full: await save(improved.full), preview: "" },
  results,
  error,
];
const log = events
  .filter((event): event is JobEvent => Boolean(event))
  // The preview Worker doesn't exist yet; the pipeline points preview at the fold too.
  .map((event) => (event.t === "page.improved" ? { ...event, preview: event.fold } : event));
if (!error) log.push({ t: "done", report: `/fixtures/${name}/report.json` });
writeFileSync(join(assets, "report.json"), JSON.stringify(report));

const lines = log.map((event, seq) => JSON.stringify({ seq, event }));
writeFileSync(join("fixtures", name, "events.ndjson"), lines.join("\n") + "\n");
console.log(`wrote fixtures/${name}/events.ndjson (${lines.length} events) and ${assets}/ from ${report.id}`);
