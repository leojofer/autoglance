import { describe, expect, test } from "bun:test";
import demoLog from "@/fixtures/demo/events.ndjson";
import type { InsertBlock, PageTree, PageVersion } from "@/lib/schema.gen";
import tree from "@/public/fixtures/demo/tree.json";
import { changesOf, onFold, type Op } from "./diff";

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
/** The "Better order" version: a shorter headline, then a repeated button. */
const improved = demoLog
  .split("\n")
  .filter(Boolean)
  .map((line) => JSON.parse(line).event)
  .find((event) => event.t === "page.version" && event.i === 3) as PageVersion;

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

  test("a rewrite says what got shorter, in the page's own words", () => {
    const rewrite = changes[0];
    expect(rewrite.title).toBe("Shorter headline");
    expect(rewrite.before).toEqual({ lines: ["A Proven Method to Organize Your Digital Life and Unlock Your Creative Potential"] });
    expect(rewrite.after).toEqual({ lines: ["A Proven Method to Organize Your Digital Life"] });
    expect(rewrite.anchor).toEqual({ box: { x: 95, y: 259, w: 609, h: 220 }, kind: "block" });
  });

  test("a repeat says where the copied button goes", () => {
    const repeat = changes[1];
    expect(repeat.title).toBe("Button repeated further down");
    expect(repeat.before).toBeNull();
    expect(repeat.after).toEqual({ lines: ["Yes, I want to build my Second Brain"], look: undefined });
    expect(repeat.note).toBe("A second one goes right after the “View our Wall of Love” button.");
    expect(repeat.anchor?.kind).toBe("insertion");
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

  test("a restyle shows the element's look before and after, from the page's tokens", () => {
    expect(restyle.title).toBe("Button stands out more");
    expect(restyle.before?.lines).toEqual(["Yes, I want to build my Second Brain"]);
    expect(restyle.before?.look).toMatchObject({ color: "#1b3c46", background: "#ffbd00" });
    expect(restyle.after?.look).toMatchObject({ color: "#ffffff", background: "#0a0d25" });
    expect(restyle.after?.look?.font).toEqual(restyle.before?.look?.font);
  });

  test("a move says which way it goes and what it now follows", () => {
    expect(move.title).toBe("Button moved down");
    expect(move.after).toBeNull();
    expect(move.note).toBe("Now sits right after the “View our Wall of Love” button.");
  });

  test("a remove shows only what goes", () => {
    expect([remove.title, remove.before?.lines.length, remove.after]).toEqual(["Headline removed", 1, null]);
  });

  test("an insert shows the new block's words in reading order", () => {
    expect(insert.title).toBe("New list");
    expect(insert.before).toBeNull();
    expect(insert.after).toEqual({ lines: ["No credit card", "Cancel anytime"] });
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
    expect([rewrite.title, rewrite.before, rewrite.after]).toEqual(["New text wording", null, { lines: ["New"] }]);
    expect(rewrite.anchor).toBeNull();
  });
});

describe("fold", () => {
  test("anchors below the fold have no place on the screenshot", () => {
    expect(onFold({ box: { x: 0, y: 950, w: 100, h: 10 }, kind: "block" })).toBeNull();
    expect(onFold({ box: { x: 144, y: 90, w: 144, h: 90 }, kind: "block" })).toEqual({ left: 0.1, top: 0.1, width: 0.1, height: 0.1 });
    expect(onFold({ box: { x: 0, y: 800, w: 1440, h: 200 }, kind: "block" })?.height).toBeCloseTo(100 / 900);
  });
});
