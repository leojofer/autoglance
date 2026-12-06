"use client";

import { useEffect, useMemo, useState } from "react";
import { changesOf, onFold, stat, statBlocks, type Change, type DiffLine } from "@/lib/analysis/diff";
import type { PageImproved, PageTree } from "@/lib/schema.gen";

/** Git's diff colors: line backgrounds, the darker marks for changed words, the gutter. */
const LINE = {
  "-": { row: "bg-[#ffebe9]", mark: "bg-[#ff818266]", gutter: "bg-[#ffd7d5] text-[#82071e]", sign: "−" },
  "+": { row: "bg-[#e6ffec]", mark: "bg-[#abf2bc]", gutter: "bg-[#ccffd8] text-[#116329]", sign: "+" },
  " ": { row: "bg-background", mark: "", gutter: "bg-surface text-subtle", sign: " " },
} as const;
const BLOCK = { "+": "bg-[#2da44e]", "-": "bg-[#cf222e]", " ": "bg-muted" } as const;

const MONO = "font-mono text-[13px] leading-[20px]";

/**
 * Fetches the captured page tree once, for the text each change replaces.
 * Until it arrives (or if it can't be read) the changes show without it.
 */
export function usePageTree(src: string | null): PageTree | null {
  const [tree, setTree] = useState<PageTree | null>(null);
  useEffect(() => {
    if (!src) return;
    const controller = new AbortController();
    fetch(src, { signal: controller.signal })
      .then((response) => (response.ok ? response.json() : null))
      .then((json: PageTree | null) => json && setTree(json))
      .catch(() => {});
    return () => controller.abort();
  }, [src]);
  return tree;
}

export function useChanges(improved: PageImproved, tree: PageTree | null): Change[] {
  return useMemo(() => changesOf(improved.ops, tree), [improved.ops, tree]);
}

/**
 * The page's changes as a Git-style diff: a header with the count and
 * `+added −removed` with Git's five squares, then one hunk per change with
 * red and green lines (changed words marked darker) and the reason under it.
 * Pointing at a change reports it through `onActive`, so the screenshot can
 * pin where it is.
 */
export function Changes({
  changes,
  active,
  onActive,
}: {
  changes: Change[];
  active: string | null;
  onActive: (id: string | null) => void;
}) {
  const totals = stat(changes);

  return (
    <section
      aria-label="What changed"
      className="w-full overflow-clip rounded-md shadow-[0_0_0_1px_rgb(17_17_17/0.12)] motion-safe:animate-panel-in"
    >
      <header className="flex flex-wrap items-center justify-between gap-xs border-b border-[rgb(17_17_17/0.12)] bg-surface px-sm py-[12px]">
        <h2 className="font-display text-base leading-base font-ultrabold tracking-normal text-foreground">
          {changes.length} {changes.length === 1 ? "change" : "changes"} to your page
        </h2>
        <div className={`flex items-center gap-[10px] ${MONO}`} aria-label={`${totals.added} lines added, ${totals.removed} removed`}>
          <span className="text-[#116329]">+{totals.added}</span>
          <span className="text-[#82071e]">−{totals.removed}</span>
          <span className="flex gap-[2px]" aria-hidden>
            {statBlocks(totals).map((kind, i) => (
              <span key={i} className={`size-[8px] rounded-[1px] ${BLOCK[kind]}`} />
            ))}
          </span>
        </div>
      </header>
      <ol className="flex flex-col">
        {changes.map((change, i) => (
          <Hunk
            key={change.id}
            number={i + 1}
            change={change}
            active={active === change.id}
            onActive={onActive}
          />
        ))}
      </ol>
    </section>
  );
}

function Hunk({
  number,
  change,
  active,
  onActive,
}: {
  number: number;
  change: Change;
  active: boolean;
  onActive: (id: string | null) => void;
}) {
  const pinned = change.anchor !== null && onFold(change.anchor) !== null;
  return (
    <li
      // Focusable so a keyboard user can pin it on the screenshot too.
      tabIndex={0}
      aria-label={`Change ${number}: ${change.verb} ${change.target}`}
      onPointerEnter={() => onActive(change.id)}
      onPointerLeave={() => onActive(null)}
      onFocus={() => onActive(change.id)}
      onBlur={() => onActive(null)}
      className={`border-b border-[rgb(17_17_17/0.08)] outline-none last:border-b-0 ${active ? "bg-[#fbf7f7]" : "bg-background"}`}
    >
      <div className="flex flex-wrap items-center gap-x-[10px] gap-y-[4px] px-sm pt-[12px] pb-[8px]">
        <Pin number={number} on={pinned} active={active} />
        <span className="rounded-full bg-on-background px-[8px] py-[1px] font-body text-[11px] leading-[16px] tracking-[0.04em] text-on-primary uppercase">
          {change.verb}
        </span>
        <span className={`${MONO} text-foreground`}>{change.target}</span>
        <span className={`${MONO} ml-auto text-subtle`}>{change.id}</span>
      </div>
      <div className="mx-sm overflow-x-auto rounded-sm shadow-[0_0_0_1px_rgb(17_17_17/0.1)]">
        <table className={`w-full border-collapse ${MONO}`}>
          <tbody>
            {change.lines.map((line, i) => (
              <Line key={i} line={line} />
            ))}
          </tbody>
        </table>
      </div>
      <p className="px-sm pt-[8px] pb-[14px] font-body text-sm leading-sm text-subtle">
        <span className="text-foreground">Why: </span>
        {change.rationale}
      </p>
    </li>
  );
}

/** The change's number, matching its pin on the screenshot; hollow when the change is below the fold. */
function Pin({ number, on, active }: { number: number; on: boolean; active: boolean }) {
  return (
    <span
      title={on ? "Pinned on the screenshot above" : "Below the fold"}
      className={`flex size-[22px] shrink-0 items-center justify-center rounded-full font-display text-[12px] leading-none font-ultrabold ${
        on ? (active ? "bg-on-background text-on-primary" : "bg-foreground text-on-primary") : "text-subtle shadow-[inset_0_0_0_1.5px_var(--color-muted)]"
      }`}
    >
      {number}
    </span>
  );
}

function Line({ line }: { line: DiffLine }) {
  const look = LINE[line.sign];
  return (
    <tr className={look.row}>
      <td className={`w-[28px] min-w-[28px] text-center align-top select-none ${look.gutter}`} aria-hidden>
        {look.sign}
      </td>
      <td className="w-px py-[2px] pr-[12px] pl-[10px] align-top whitespace-nowrap text-subtle" style={{ paddingLeft: 10 + (line.depth ?? 0) * 16 }}>
        <span className="sr-only">{line.sign === "-" ? "removed " : line.sign === "+" ? "added " : ""}</span>
        {line.label}
      </td>
      <td className="py-[2px] pr-sm align-top text-foreground">
        {line.swatch && (
          <span
            aria-hidden
            className="mr-[6px] inline-block size-[12px] translate-y-[1px] rounded-[3px] shadow-[inset_0_0_0_1px_rgb(17_17_17/0.2)]"
            style={{ background: line.swatch }}
          />
        )}
        {line.runs.map((run, i) =>
          run.marked ? (
            <mark key={i} className={`rounded-[2px] text-foreground ${look.mark}`}>
              {run.text}
            </mark>
          ) : (
            <span key={i}>{run.text}</span>
          ),
        )}
      </td>
    </tr>
  );
}

/**
 * Numbered pins over the screenshot, one per change that sits on the fold:
 * an outline round a changed block, a line where new content goes in.
 * The active change is drawn strong, the rest faint.
 */
export function ChangePins({ changes, active }: { changes: Change[]; active: string | null }) {
  return (
    <div className="pointer-events-none absolute inset-0" aria-hidden>
      {changes.map((change, i) => {
        const place = change.anchor && onFold(change.anchor);
        if (!place) return null;
        const strong = active === change.id;
        const insertion = change.anchor!.kind === "insertion";
        return (
          <div
            key={change.id}
            className={`absolute transition-opacity duration-300 ${active && !strong ? "opacity-35" : "opacity-100"}`}
            style={{
              left: `${place.left * 100}%`,
              top: `${place.top * 100}%`,
              width: `${place.width * 100}%`,
              height: insertion ? 0 : `${place.height * 100}%`,
            }}
          >
            <div
              className={
                insertion
                  ? `absolute inset-x-0 top-0 h-[2px] -translate-y-1/2 bg-[#2da44e]`
                  : `absolute inset-0 rounded-[4px] ${strong ? "bg-[#5e0b16]/10 shadow-[0_0_0_2px_var(--color-on-background)]" : "shadow-[0_0_0_1.5px_rgb(94_11_22/0.7)]"}`
              }
            />
            <span
              // Insertions number the line's right end, so they don't sit on the block above's pin;
              // a pin at the screen's edge tucks inside rather than being cut off.
              className={`absolute ${place.top < 0.05 ? "top-[2px]" : "-top-[10px]"} ${
                insertion ? (place.left + place.width > 0.98 ? "right-[2px]" : "-right-[10px]") : place.left < 0.015 ? "left-[2px]" : "-left-[10px]"
              } flex size-[20px] items-center justify-center rounded-full font-display text-[11px] leading-none font-ultrabold text-on-primary shadow-[0_0_0_1.5px_rgb(255_255_255/0.9),0_2px_8px_rgb(17_17_17/0.25)] ${strong ? "scale-125 bg-on-background" : "bg-foreground"} transition-transform`}
            >
              {i + 1}
            </span>
          </div>
        );
      })}
    </div>
  );
}
