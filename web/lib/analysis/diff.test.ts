import { describe, expect, test } from "bun:test";
import demoLog from "@/fixtures/demo/events.ndjson";
import type { InsertBlock, PageImproved, PageTree } from "@/lib/schema.gen";
import tree from "@/public/fixtures/demo/tree.json";
import { changesOf, onFold, stat, statBlocks, wordDiff, type Op, type Run } from "./diff";

const NO_STYLE = { color: null, background: null, typography: null, radius: null };
const block = (role: InsertBlock["role"], text: string | null, children: InsertBlock[] = []): InsertBlock => ({
  role,
  text,
  like: null,
  href: null,
  style: NO_STYLE,
  children,
});

const demoTree = tree as PageTree;
const improved = demoLog
  .split("\n")
  .filter(Boolean)
  .map((line) => JSON.parse(line).event)
  .find((event) => event.t === "page.improved") as PageImproved;

const join = (runs: Run[]) => runs.map((run) => run.text).join("");
const marked = (runs: Run[]) => runs.filter((run) => run.marked).map((run) => run.text.trim());

describe("word diff", () => {
  test("marks only the words that changed, and joins back to each side", () => {
    const { removed, added } = wordDiff("Start your free trial today", "Start your 14-day free trial");
    expect(join(removed)).toBe("Start your free trial today");
    expect(join(added)).toBe("Start your 14-day free trial");
    expect(marked(removed)).toEqual(["today"]);
    expect(marked(added)).toEqual(["14-day"]);
  });

  test("a shortened headline keeps its shared start plain", () => {
    const { removed, added } = wordDiff("A Proven Method and More", "A Proven Method");
    expect(marked(added)).toEqual([]);
    expect(marked(removed)).toEqual(["and More"]);
  });

  test("empty before is all added", () => {
    expect(wordDiff("", "New")).toEqual({ removed: [], added: [{ text: "New", marked: true }] });
  });
});

describe("changes of the demo job", () => {
  const changes = changesOf(improved.ops, demoTree);

  test("one change per op, in order, keyed by op id", () => {
    expect(changes.map((c) => c.id)).toEqual(improved.ops.map((op) => op.op_id));
    expect(changes.map((c) => c.rationale)).toEqual(improved.ops.map((op) => op.rationale));
  });

  test("each change carries the study its op cites", () => {
    const cited = changesOf(improved.ops, demoTree, improved.sources);
    expect(cited.map((c) => c.source?.id ?? null)).toEqual(improved.ops.map((op) => op.source_id));
    for (const change of cited) {
      expect(change.source?.url).toStartWith("https://");
      expect(change.source?.finding.length).toBeGreaterThan(0);
    }
  });

  test("without the job's sources a change shows no citation", () => {
    expect(changes.map((c) => c.source)).toEqual(improved.ops.map(() => null));
  });

  test("a rewrite shows the old text from the tree against the new", () => {
    const rewrite = changes[0];
    expect(rewrite.verb).toBe("Rewrite");
    expect(rewrite.target).toBe("h1 heading");
    expect(rewrite.lines.map((l) => l.sign)).toEqual(["-", "+"]);
    expect(join(rewrite.lines[0].runs)).toBe("A Proven Method to Organize Your Digital Life and Unlock Your Creative Potential");
    expect(join(rewrite.lines[1].runs)).toBe("A Proven Method to Organize Your Digital Life");
    expect(marked(rewrite.lines[0].runs)).toEqual(["and Unlock Your Creative Potential"]);
    expect(rewrite.anchor).toEqual({ box: { x: 95, y: 259, w: 609, h: 220 }, kind: "block" });
  });

  test("a repeat adds the copied button below its new neighbour", () => {
    const repeat = changes[1];
    expect(repeat.verb).toBe("Repeat");
    expect(repeat.lines.map((l) => l.sign)).toEqual([" ", "+"]);
    expect(join(repeat.lines[0].runs)).toBe("View our Wall of Love");
    expect(join(repeat.lines[1].runs)).toBe("Yes, I want to build my Second Brain");
    expect(repeat.anchor?.kind).toBe("insertion");
  });

  test("stat counts added and removed lines", () => {
    expect(stat(changes)).toEqual({ added: 2, removed: 1 });
  });
});

describe("every op kind", () => {
  const ops: Op[] = [
    {
      op_id: "o1",
      rationale: "r",
      friction_id: null,
      source_id: null,
      op: "restyle",
      id: "n39",
      token_refs: { ...NO_STYLE, color: "c2", background: "c0" },
    },
    { op_id: "o2", rationale: "r", friction_id: null, source_id: null, op: "move", id: "n39", after_id: "n209" },
    { op_id: "o3", rationale: "r", friction_id: null, source_id: null, op: "remove", id: "n36" },
    {
      op_id: "o4",
      rationale: "r",
      friction_id: null,
      source_id: null,
      op: "insert",
      after_id: "n36",
      block: block("list", null, [block("list_item", "No credit card"), block("list_item", "Cancel anytime")]),
    },
  ];
  const [restyle, move, remove, insert] = changesOf(ops, demoTree);

  test("a restyle shows each token before and after, with swatches", () => {
    expect(restyle.lines.map((l) => [l.sign, l.label, join(l.runs), l.swatch])).toEqual([
      [" ", "button", "Yes, I want to build my Second Brain", undefined],
      ["-", "color", "#1b3c46", "#1b3c46"],
      ["+", "color", "#ffffff", "#ffffff"],
      ["-", "background", "#ffbd00", "#ffbd00"],
      ["+", "background", "#0a0d25", "#0a0d25"],
    ]);
  });

  test("a move removes the block where it was and adds it after its new neighbour", () => {
    expect(move.lines.map((l) => l.sign)).toEqual(["-", "+"]);
    expect(join(move.lines[1].runs)).toContain("now after button “View our Wall of Love”");
  });

  test("a remove is one red line", () => {
    expect(remove.lines.map((l) => [l.sign, l.label])).toEqual([["-", "heading"]]);
  });

  test("an insert adds the block and its children, indented", () => {
    expect(insert.lines.map((l) => [l.sign, l.label, l.depth ?? 0])).toEqual([
      [" ", "heading", 0],
      ["+", "list", 0],
      ["+", "list_item", 1],
      ["+", "list_item", 1],
    ]);
  });

  test("a source id the job's sources don't list cites nothing", () => {
    const [change] = changesOf(
      [{ op_id: "o1", rationale: "r", friction_id: null, source_id: "made-up", op: "remove", id: "n36" }],
      demoTree,
      improved.sources,
    );
    expect(change.source).toBeNull();
  });

  test("without the tree a change still says what it adds", () => {
    const [rewrite] = changesOf(
      [{ op_id: "o1", rationale: "r", friction_id: null, source_id: null, op: "replace_text", id: "n36", text: "New" }],
      null,
    );
    expect(rewrite.lines).toEqual([{ sign: "+", label: "n36", runs: [{ text: "New", marked: false }] }]);
    expect(rewrite.anchor).toBeNull();
  });
});

describe("stat blocks and fold", () => {
  test("five squares in proportion, at least one of each side present", () => {
    expect(statBlocks({ added: 2, removed: 1 })).toEqual(["+", "+", "+", "-", "-"]);
    expect(statBlocks({ added: 20, removed: 1 })).toEqual(["+", "+", "+", "+", "-"]);
    expect(statBlocks({ added: 0, removed: 0 })).toEqual([" ", " ", " ", " ", " "]);
  });

  test("anchors below the fold have no place on the screenshot", () => {
    expect(onFold({ box: { x: 0, y: 950, w: 100, h: 10 }, kind: "block" })).toBeNull();
    expect(onFold({ box: { x: 144, y: 90, w: 144, h: 90 }, kind: "block" })).toEqual({ left: 0.1, top: 0.1, width: 0.1, height: 0.1 });
    expect(onFold({ box: { x: 0, y: 800, w: 1440, h: 200 }, kind: "block" })?.height).toBeCloseTo(100 / 900);
  });
});
