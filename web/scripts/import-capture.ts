// Turns a capture output dir into a web replay fixture.
//   bun scripts/import-capture.ts ../fixtures/capture/buildingasecondbrain demo
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { Envelope } from "@/lib/schema.gen";

const [source, name] = process.argv.slice(2);
if (!source || !name) throw new Error("usage: import-capture.ts <capture dir> <fixture name>");

const assets = join("public/fixtures", name);
rmSync(assets, { recursive: true, force: true });
mkdirSync(assets, { recursive: true });
mkdirSync(join("fixtures", name), { recursive: true });

const lines = readFileSync(join(source, "events.ndjson"), "utf8").split("\n").filter(Boolean);
const events = lines.map((line) => {
  const envelope = JSON.parse(line) as Envelope;
  if (envelope.event.t !== "page.captured") return envelope;
  const files = { ...envelope.event };
  for (const key of ["fold", "full", "mobile", "thumb", "tree"] as const) {
    cpSync(join(source, files[key]), join(assets, files[key]));
    files[key] = `/fixtures/${name}/${files[key]}`;
  }
  return { ...envelope, event: files };
});
writeFileSync(join("fixtures", name, "events.ndjson"), events.map((e) => JSON.stringify(e)).join("\n") + "\n");
console.log(`wrote fixtures/${name}/events.ndjson and ${assets}/`);
