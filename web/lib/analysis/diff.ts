import type { Box, InsertBlock, Node, PageImproved, PageTree, Source, StyleRefs } from "@/lib/schema.gen";

export type Op = PageImproved["ops"][number];

/** How a sample looks, resolved from the page's style tokens. */
export interface Look {
  color?: string;
  background?: string;
  font?: { family: string; size: number; weight: number };
  radius?: number;
}

/** A piece of the page as a reader sees it: its words, line by line, and for a restyle how it looks. */
export interface Sample {
  lines: string[];
  look?: Look;
}

/** Where a change sits on the original page, in page px, for pinning it on the screenshot. */
export interface Anchor {
  box: Box;
  /** `block` outlines the node itself; `insertion` marks the gap below it, where new content goes. */
  kind: "block" | "insertion";
}

/**
 * One op told in plain words: a short title, the page's own words (or look)
 * before and after, a note on where it lands, and why. Keyed by `id` (the op id).
 */
export interface Change {
  id: string;
  op: Op["op"];
  /** What changed, in a few words: "Shorter headline", "Button moved up". */
  title: string;
  /** What the page had; null when the change adds something new. */
  before: Sample | null;
  /** What the page gets; null when the change takes something away. */
  after: Sample | null;
  /** Where the change lands, when that's the point of it: "Now right after the “Wall of Love” link." */
  note: string | null;
  rationale: string;
  frictionId: string | null;
  /** The study that backs the change, from the job's own `sources`; null when the op cites none we know. */
  source: Source | null;
  anchor: Anchor | null;
}

const QUOTE_MAX = 140;
const NO_STYLE: StyleRefs = { color: null, background: null, typography: null, radius: null };

type Indexed = Pick<Node, "id" | "role" | "tag" | "text" | "attrs" | "box" | "style" | "children">;
type Role = Node["role"] | InsertBlock["role"];

/** Each role in everyday words. */
const NOUNS: Record<Role, string> = {
  heading: "heading",
  paragraph: "text",
  list: "list",
  list_item: "list item",
  image: "image",
  video: "video",
  button: "button",
  link: "link",
  form: "form",
  input: "field",
  price: "price",
  testimonial: "testimonial",
  logo: "logo",
  nav: "menu",
  group: "section",
};

/** Every node in the tree by id, sections included (a section reads as a group). */
function index(tree: PageTree | null): Map<string, Indexed> {
  const nodes = new Map<string, Indexed>();
  if (!tree) return nodes;
  const walk = (node: Indexed) => {
    nodes.set(node.id, node);
    node.children.forEach(walk);
  };
  for (const section of tree.sections) {
    walk({ id: section.id, role: "group", tag: "section", text: null, attrs: {}, box: section.box, style: NO_STYLE, children: section.children });
  }
  return nodes;
}

function clip(text: string, max = QUOTE_MAX): string {
  const flat = text.replace(/\s+/g, " ").trim();
  return flat.length > max ? `${flat.slice(0, max - 1).trimEnd()}…` : flat;
}

/** The words a node shows, or what stands in for them (alt text, a label, its own text spread over its children). */
function textOf(node: Indexed): string {
  if (node.text) return clip(node.text);
  const stand = node.attrs.alt || node.attrs["aria-label"] || node.attrs.placeholder;
  if (stand) return clip(stand);
  const inner = node.children.map(textOf).filter(Boolean).join(" ");
  return inner ? clip(inner) : "";
}

/** A node in everyday words: the page's main heading is its headline; unknown nodes are "element". */
function nounOf(node: Indexed | undefined): string {
  if (!node) return "element";
  return node.tag === "h1" ? "headline" : NOUNS[node.role];
}

/** `the “View our Wall of Love” link`, for pointing at a neighbour. */
function mention(node: Indexed | undefined): string {
  if (!node) return "another part of the page";
  const text = textOf(node);
  return text ? `the “${clip(text, 48)}” ${nounOf(node)}` : `the ${nounOf(node)}`;
}

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** What a rewrite did, judged by how the length moved: "Shorter headline". */
function rewriteTitle(noun: string, before: string, after: string): string {
  if (!before) return `New ${noun} wording`;
  const ratio = after.length / before.length;
  if (ratio < 0.8) return `Shorter ${noun}`;
  if (ratio > 1.25) return `More specific ${noun}`;
  return `Clearer ${noun}`;
}

/** The look a set of style refs gives, from the page's tokens; refs the tokens don't know are left out. */
function lookOf(tree: PageTree | null, refs: StyleRefs): Look {
  const tokens = tree?.tokens;
  const color = (id: string | null) => (id ? tokens?.colors.find((t) => t.id === id)?.value : undefined);
  const type = refs.typography ? tokens?.typography.find((t) => t.id === refs.typography) : undefined;
  const radius = refs.radius ? tokens?.radii.find((t) => t.id === refs.radius)?.value : undefined;
  return {
    color: color(refs.color),
    background: color(refs.background),
    font: type && { family: type.family, size: type.size, weight: type.weight },
    radius,
  };
}

/** `refs` over `base`: the keys `refs` sets win. */
function overlay(base: StyleRefs, refs: StyleRefs): StyleRefs {
  return {
    color: refs.color ?? base.color,
    background: refs.background ?? base.background,
    typography: refs.typography ?? base.typography,
    radius: refs.radius ?? base.radius,
  };
}

const setsAny = (refs: StyleRefs) => Object.values(refs).some(Boolean);

/** An inserted block's words, its own first, then its children's, in reading order. */
function blockText(block: InsertBlock): string[] {
  return [...(block.text ? [clip(block.text)] : []), ...block.children.flatMap(blockText)];
}

const said = (node: Indexed | undefined): Sample => ({ lines: node ? [textOf(node)].filter(Boolean) : [] });

/** Whether `node` ends up higher on the page once it sits after `after`. */
const goesUp = (node: Indexed | undefined, after: Indexed | undefined) =>
  !!node && !!after && after.box.y + after.box.h <= node.box.y;

const blockAt = (node: Indexed | undefined): Anchor | null => (node ? { box: node.box, kind: "block" } : null);
const gapAfter = (node: Indexed | undefined): Anchor | null => (node ? { box: node.box, kind: "insertion" } : null);

/**
 * The page's changes, one per op, in the order the rewrite proposed them.
 * `tree` is the captured page tree; without it, a change still shows what it
 * adds and why, but not what it replaces. `sources` are the studies the ops
 * cite (`page.improved.sources`); each change carries the one it names.
 */
export function changesOf(ops: Op[], tree: PageTree | null, sources: readonly Source[] = []): Change[] {
  const nodes = index(tree);
  const cited = new Map(sources.map((source) => [source.id, source]));

  return ops.map((op): Change => {
    const base = {
      id: op.op_id,
      op: op.op,
      note: null,
      rationale: op.rationale,
      frictionId: op.friction_id ?? null,
      source: (op.source_id && cited.get(op.source_id)) || null,
    };
    switch (op.op) {
      case "replace_text": {
        const node = nodes.get(op.id);
        const noun = node?.role === "button" ? "button label" : nounOf(node) === "element" ? "text" : nounOf(node);
        const was = node?.text ? clip(node.text) : "";
        return {
          ...base,
          title: rewriteTitle(noun, was, op.text),
          before: was ? { lines: [was] } : null,
          after: { lines: [clip(op.text)] },
          anchor: blockAt(node),
        };
      }
      case "restyle": {
        const node = nodes.get(op.id);
        const noun = nounOf(node);
        const style = node?.style ?? NO_STYLE;
        const stands = (node?.role === "button" || node?.role === "link") && !!(op.token_refs.background || op.token_refs.color);
        return {
          ...base,
          title: stands ? `${capital(noun)} stands out more` : `New look for the ${noun}`,
          before: { ...said(node), look: lookOf(tree, style) },
          after: { ...said(node), look: lookOf(tree, overlay(style, op.token_refs)) },
          anchor: blockAt(node),
        };
      }
      case "move": {
        const node = nodes.get(op.id);
        const after = nodes.get(op.after_id);
        return {
          ...base,
          title: `${capital(nounOf(node))} moved ${goesUp(node, after) ? "up" : "down"}`,
          before: said(node),
          after: null,
          note: `Now sits right after ${mention(after)}.`,
          anchor: blockAt(node),
        };
      }
      case "clone": {
        const node = nodes.get(op.id);
        const after = nodes.get(op.after_id);
        const style = node?.style ?? NO_STYLE;
        const text = op.overrides.text ?? (node ? textOf(node) : "");
        const restyled = setsAny(op.overrides.style);
        return {
          ...base,
          title: `${capital(nounOf(node))} repeated ${goesUp(node, after) ? "higher up" : "further down"}`,
          before: null,
          after: { lines: text ? [clip(text)] : [], look: restyled ? lookOf(tree, overlay(style, op.overrides.style)) : undefined },
          note: `A second one goes right after ${mention(after)}.`,
          anchor: gapAfter(after),
        };
      }
      case "insert": {
        const after = nodes.get(op.after_id);
        return {
          ...base,
          title: `New ${NOUNS[op.block.role]}`,
          before: null,
          after: { lines: blockText(op.block) },
          note: `Goes right after ${mention(after)}.`,
          anchor: gapAfter(after),
        };
      }
      case "remove": {
        const node = nodes.get(op.id);
        return { ...base, title: `${capital(nounOf(node))} removed`, before: said(node), after: null, anchor: blockAt(node) };
      }
    }
  });
}

/** Where a change's anchor falls on the 1440×900 fold, as shares of it, or null when it's below the fold. */
export function onFold(anchor: Anchor, fold = { w: 1440, h: 900 }): { left: number; top: number; width: number; height: number } | null {
  const { box, kind } = anchor;
  const top = kind === "insertion" ? box.y + box.h : box.y;
  const height = kind === "insertion" ? 0 : box.h;
  if (top >= fold.h || top + height <= 0) return null;
  const clippedTop = Math.max(0, top);
  const clippedBottom = Math.min(fold.h, top + height);
  return {
    left: Math.max(0, box.x) / fold.w,
    top: clippedTop / fold.h,
    width: Math.min(box.w, fold.w - Math.max(0, box.x)) / fold.w,
    height: (clippedBottom - clippedTop) / fold.h,
  };
}
