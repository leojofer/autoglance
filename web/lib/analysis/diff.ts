import type { Box, InsertBlock, Node, PageImproved, PageTree, Source, StyleRefs } from "@/lib/schema.gen";

export type Op = PageImproved["ops"][number];

/** A run of a diff line; `marked` runs are the words that actually changed (Git's word diff). */
export interface Run {
  text: string;
  marked: boolean;
}

/**
 * One line of a change's diff. `-` is what the page had, `+` what it gets,
 * ` ` is context that stays as it was.
 */
export interface DiffLine {
  sign: "-" | "+" | " ";
  /** What kind of thing the line shows: a role ("heading"), or a style key ("color"). */
  label: string;
  runs: Run[];
  /** A CSS color to show beside the line, for color tokens. */
  swatch?: string;
  /** Nesting depth, for an inserted block's children. */
  depth?: number;
}

/** Where a change sits on the original page, in page px, for pinning it on the screenshot. */
export interface Anchor {
  box: Box;
  /** `block` outlines the node itself; `insertion` marks the gap below it, where new content goes. */
  kind: "block" | "insertion";
}

/**
 * One op as a reviewable change: what it does, where, the lines it removes
 * and adds, and why. Keyed by `id` (the op id), so later work can hang more
 * on each change (a cited study, an accept toggle) without touching this.
 */
export interface Change {
  id: string;
  op: Op["op"];
  /** A short verb for the op, like "Rewrite". */
  verb: string;
  /** What the op acts on, in words: `h1 heading`. */
  target: string;
  lines: DiffLine[];
  rationale: string;
  frictionId: string | null;
  /** The study that backs the change, from the job's own `sources`; null when the op cites none we know. */
  source: Source | null;
  anchor: Anchor | null;
}

export const VERBS: Record<Op["op"], string> = {
  replace_text: "Rewrite",
  restyle: "Restyle",
  move: "Move",
  clone: "Repeat",
  insert: "Add",
  remove: "Remove",
};

const QUOTE_MAX = 140;
/** Context lines only say where a change is, so they stay short. */
const CONTEXT_MAX = 64;
const NO_STYLE: StyleRefs = { color: null, background: null, typography: null, radius: null };

type Indexed = Pick<Node, "id" | "role" | "tag" | "text" | "attrs" | "box" | "style" | "children">;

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

/** `h1 heading` (a heading's level says something; an `a` or `div` doesn't), or the node id when the tree is missing. */
function nameOf(node: Indexed | undefined, id: string): string {
  if (!node) return id;
  return /^h[1-6]$/.test(node.tag) ? `${node.tag} ${node.role}` : node.role;
}

/** `button “Join now”`, for pointing at a neighbour. */
function mention(node: Indexed | undefined, id: string): string {
  if (!node) return id;
  const text = textOf(node);
  return text ? `${node.role} “${clip(text, 48)}”` : nameOf(node, id);
}

const plain = (text: string): Run[] => [{ text, marked: false }];

/**
 * Word diff of two strings: the shared words stay plain, the rest are marked,
 * on each side. Whitespace is kept with the word before it, so the runs
 * join back into the original text.
 */
export function wordDiff(before: string, after: string): { removed: Run[]; added: Run[] } {
  const a = before.match(/\S+\s*/g) ?? [];
  const b = after.match(/\S+\s*/g) ?? [];
  const key = (word: string) => word.trim();
  // Longest common subsequence over words, small enough for a headline or a paragraph.
  const table = Array.from({ length: a.length + 1 }, () => new Array<number>(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      table[i][j] = key(a[i]) === key(b[j]) ? table[i + 1][j + 1] + 1 : Math.max(table[i + 1][j], table[i][j + 1]);

  const removed: Run[] = [];
  const added: Run[] = [];
  const push = (runs: Run[], text: string, marked: boolean) => {
    const last = runs.at(-1);
    if (last && last.marked === marked) last.text += text;
    else runs.push({ text, marked });
  };
  let i = 0;
  let j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && key(a[i]) === key(b[j])) {
      push(removed, a[i++], false);
      push(added, b[j++], false);
    } else if (j < b.length && (i === a.length || table[i][j + 1] >= table[i + 1][j])) {
      push(added, b[j++], true);
    } else {
      push(removed, a[i++], true);
    }
  }
  return { removed, added };
}

/** A style reference in words: `#ffbd00`, `Poppins 16/26 600`, `8px`, with a swatch for colors. */
function token(tree: PageTree | null, id: string): { text: string; swatch?: string } {
  const tokens = tree?.tokens;
  const color = tokens?.colors.find((t) => t.id === id);
  if (color) return { text: color.value, swatch: color.value };
  const type = tokens?.typography.find((t) => t.id === id);
  if (type) return { text: `${type.family} ${Math.round(type.size)}/${Math.round(type.line_height)} ${type.weight}` };
  const radius = tokens?.radii.find((t) => t.id === id);
  if (radius) return { text: `${radius.value}px` };
  return { text: id };
}

const STYLE_KEYS = ["color", "background", "typography", "radius"] as const satisfies readonly (keyof StyleRefs)[];

/** `-`/`+` pairs for each style key that `refs` sets, against what `node` had. */
function styleLines(tree: PageTree | null, node: Indexed | undefined, refs: StyleRefs, depth = 0): DiffLine[] {
  const lines: DiffLine[] = [];
  for (const key of STYLE_KEYS) {
    const next = refs[key];
    if (!next) continue;
    const was = node?.style[key];
    if (was === next) continue;
    if (was) {
      const old = token(tree, was);
      lines.push({ sign: "-", label: key, runs: plain(old.text), swatch: old.swatch, depth });
    }
    const now = token(tree, next);
    lines.push({ sign: "+", label: key, runs: plain(now.text), swatch: now.swatch, depth });
  }
  return lines;
}

/** An inserted block and its children as `+` lines, indented by depth. */
function blockLines(tree: PageTree | null, block: InsertBlock, depth = 0): DiffLine[] {
  const own: DiffLine = { sign: "+", label: block.role, runs: plain(block.text ? clip(block.text) : ""), depth };
  return [own, ...block.children.flatMap((child) => blockLines(tree, child, depth + 1))];
}

/** A node as one line of the given sign: its role and its text. */
function nodeLine(sign: DiffLine["sign"], node: Indexed | undefined, id: string, note?: string): DiffLine {
  const text = node ? clip(textOf(node), sign === " " ? CONTEXT_MAX : QUOTE_MAX) : "";
  return { sign, label: node?.role ?? id, runs: plain(note ? `${text}${text ? "  " : ""}${note}` : text) };
}

const blockAt = (node: Indexed | undefined): Anchor | null => (node ? { box: node.box, kind: "block" } : null);
const gapAfter = (node: Indexed | undefined): Anchor | null => (node ? { box: node.box, kind: "insertion" } : null);

/**
 * The page's changes, one per op, in the order the rewrite proposed them.
 * `tree` is the captured page tree; without it, a change still shows what it
 * adds and why, but not the text it replaces. `sources` are the studies the
 * ops cite (`page.improved.sources`); each change carries the one it names.
 */
export function changesOf(ops: Op[], tree: PageTree | null, sources: readonly Source[] = []): Change[] {
  const nodes = index(tree);
  const cited = new Map(sources.map((source) => [source.id, source]));

  return ops.map((op): Change => {
    const base = {
      id: op.op_id,
      op: op.op,
      verb: VERBS[op.op],
      rationale: op.rationale,
      frictionId: op.friction_id ?? null,
      source: (op.source_id && cited.get(op.source_id)) || null,
    };
    switch (op.op) {
      case "replace_text": {
        const node = nodes.get(op.id);
        const before = node?.text ?? "";
        const words = wordDiff(before, op.text);
        const lines: DiffLine[] = [];
        if (node) lines.push({ sign: "-", label: node.role, runs: words.removed });
        lines.push({ sign: "+", label: node?.role ?? op.id, runs: node ? words.added : plain(op.text) });
        return { ...base, target: nameOf(node, op.id), lines, anchor: blockAt(node) };
      }
      case "restyle": {
        const node = nodes.get(op.id);
        const lines = [nodeLine(" ", node, op.id), ...styleLines(tree, node, op.token_refs)];
        return { ...base, target: nameOf(node, op.id), lines, anchor: blockAt(node) };
      }
      case "move": {
        const node = nodes.get(op.id);
        const after = nodes.get(op.after_id);
        const lines = [
          nodeLine("-", node, op.id),
          nodeLine("+", node, op.id, `now after ${mention(after, op.after_id)}`),
        ];
        return { ...base, target: nameOf(node, op.id), lines, anchor: blockAt(node) };
      }
      case "clone": {
        const node = nodes.get(op.id);
        const after = nodes.get(op.after_id);
        const text = op.overrides.text ?? (node ? textOf(node) : "");
        const lines: DiffLine[] = [
          nodeLine(" ", after, op.after_id),
          { sign: "+", label: node?.role ?? op.id, runs: plain(clip(text)) },
          ...styleLines(tree, node, op.overrides.style, 1),
        ];
        return { ...base, target: nameOf(node, op.id), lines, anchor: gapAfter(after) };
      }
      case "insert": {
        const after = nodes.get(op.after_id);
        const lines = [nodeLine(" ", after, op.after_id), ...blockLines(tree, op.block)];
        return { ...base, target: op.block.role, lines, anchor: gapAfter(after) };
      }
      case "remove": {
        const node = nodes.get(op.id);
        return { ...base, target: nameOf(node, op.id), lines: [nodeLine("-", node, op.id)], anchor: blockAt(node) };
      }
    }
  });
}

/** Lines added and removed across all changes, like Git's `+12 −3`. */
export function stat(changes: Change[]): { added: number; removed: number } {
  let added = 0;
  let removed = 0;
  for (const change of changes)
    for (const line of change.lines) {
      if (line.sign === "+") added++;
      if (line.sign === "-") removed++;
    }
  return { added, removed };
}

/**
 * Git's five squares: how many of five are green, how many red, in proportion
 * to the lines added and removed, the rest grey.
 */
export function statBlocks({ added, removed }: { added: number; removed: number }): ("+" | "-" | " ")[] {
  const total = added + removed;
  if (total === 0) return [" ", " ", " ", " ", " "];
  let green = Math.round((added / total) * 5);
  if (added > 0 && green === 0) green = 1;
  if (removed > 0 && green === 5) green = 4;
  return Array.from({ length: 5 }, (_, i) => (i < green ? "+" : "-"));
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
