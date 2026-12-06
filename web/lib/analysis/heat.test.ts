import { describe, expect, test } from "bun:test";
import demoLog from "@/fixtures/demo/events.ndjson";
import type { JobEvent } from "@/lib/analysis/pending-events";
import type { AttentionMap, CrowdVisit } from "@/lib/schema.gen";
import { money, percent, points, relativeChange } from "./format";
import { blobs, fixationCells, foldCells, isMobileScanpath, toFold } from "./heat";

const events: JobEvent[] = demoLog
  .split("\n")
  .filter(Boolean)
  .map((line) => JSON.parse(line).event);
const attention = events.find((e) => e.t === "attention.map") as AttentionMap;
const visits = events.filter((e) => e.t === "crowd.visit") as CrowdVisit[];

describe("heat map", () => {
  test("the attention grid is cropped to the rows over the fold", () => {
    const cells = foldCells(attention.grid);
    expect(cells).toHaveLength(12 * 8);
    expect(Math.max(...cells.map((c) => c.heat))).toBe(1);
    expect(cells.at(-1)!.y).toBeLessThan(900);
    expect(cells.at(-1)!.x + cells.at(-1)!.w).toBeCloseTo(1440);
  });

  test("blobs paint coolest first and skip cold cells", () => {
    const cells = foldCells(attention.grid);
    const drawn = blobs(cells);
    expect(drawn.length).toBeGreaterThanOrEqual(3);
    expect(drawn.length).toBeLessThan(cells.length);
    expect(drawn.at(-1)!.gradient).toContain("#E5172E 0%");
  });

  test("a visitor's fixations bin into the fold by dwell", () => {
    const cells = fixationCells(visits[0].fixations);
    expect(cells).toHaveLength(96);
    expect(cells.some((c) => c.heat === 1)).toBe(true);
    expect(fixationCells([])).toEqual([]);
  });

  test("mobile scanpaths map their first viewport onto the desktop fold", () => {
    const mobile = visits.filter((v) => isMobileScanpath(v.fixations));
    expect(mobile.length).toBeGreaterThan(10);
    expect(mobile.length).toBeLessThan(visits.length);
    expect(toFold({ x: 195, y: 422, duration_ms: 1 }, true)).toEqual({ x: 720, y: 450 });
  });
});

describe("format", () => {
  test("results numbers", () => {
    expect(percent(0.1586)).toBe("15.9%");
    expect(percent(0.18, 0)).toBe("18%");
    expect(relativeChange(0.1102, 0.0484)).toBe("+44%");
    expect(points(-0.11)).toBe("−11 pts");
    expect(money(3.17)).toBe("$3.17");
  });
});
