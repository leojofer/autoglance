import type { Change, Sample } from "./diff";
import { percent } from "./format";

/**
 * A prompt to paste into a coding agent working on the site's source, so it can make the
 * winning version's changes there. It names each change in the page's own words (what to
 * look for and what it becomes), says why, and asks the agent to keep everything else as is.
 */
export function agentPrompt({
  url,
  changes,
  tested,
  conversion,
}: {
  /** The page's address, when the captured tree has arrived. */
  url: string | null;
  changes: Change[];
  /** How many versions the crowd tried. */
  tested: number;
  /** Before and after, once `results` has arrived. */
  conversion: { before: number; after: number } | null;
}): string {
  const page = url ? `the sales page at ${url}` : "our sales page";
  const evidence = [
    tested > 1 ? `autoglance wrote ${tested} versions of ${page} and tested each on the same 100 simulated visitors.` : null,
    conversion
      ? conversion.after === conversion.before
        ? `This version did best, and held conversion at ${percent(conversion.before)}.`
        : `This version did best: conversion went from ${percent(conversion.before)} to ${percent(conversion.after)}.`
      : tested > 1
        ? "This version did best."
        : null,
  ]
    .filter(Boolean)
    .join(" ");

  const steps = changes.map((change, i) => {
    const lines = [`${i + 1}. ${change.title}`];
    if (change.before?.lines.length) lines.push(`   Find: ${quote(change.before)}`);
    const same = change.before && change.after && quote(change.before) === quote(change.after);
    if (change.after?.lines.length && !same) lines.push(`   ${change.before ? "Change to" : "Add"}: ${quote(change.after)}`);
    if (change.after?.look) lines.push(`   Look: ${look(change.after)}`);
    if (change.op === "remove") lines.push("   Remove it.");
    if (change.note) lines.push(`   Where: ${change.note}`);
    lines.push(`   Why: ${change.rationale}`);
    if (change.source) lines.push(`   Backed by: ${change.source.authors}, ${change.source.year}, ${change.source.url}`);
    return lines.join("\n");
  });

  return [
    `Apply these ${changes.length} ${changes.length === 1 ? "change" : "changes"} to ${page} in this codebase.`,
    evidence,
    "Find each element by the text quoted below. Keep the page's existing components, design tokens and styles: reuse them rather than adding new ones, and change nothing else. If an element can't be found, say so instead of guessing.",
    steps.join("\n\n"),
    "When you're done, list each change with the file you edited.",
  ]
    .filter(Boolean)
    .join("\n\n");
}

const quote = (sample: Sample) => sample.lines.map((line) => `“${line}”`).join(" / ");

function look({ look }: Sample): string {
  if (!look) return "";
  const parts = [
    look.color && `text colour ${look.color}`,
    look.background && `background ${look.background}`,
    look.font && `${look.font.family} ${look.font.size}px weight ${look.font.weight}`,
    look.radius !== undefined && `corner radius ${look.radius}px`,
  ];
  return parts.filter(Boolean).join(", ");
}
