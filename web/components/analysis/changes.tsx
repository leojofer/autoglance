"use client";

import { useEffect, useMemo, useState } from "react";
import { changesOf, onFold, stat, statBlocks, type Change, type DiffLine } from "@/lib/analysis/diff";
import type { PageImproved, PageTree, Source } from "@/lib/schema.gen";

/** Git's diff colors: line backgrounds, the darker marks for changed words, the gutter. */
const LINE = {
  "-": { row: "bg-[#ffebe9]", mark: "bg-[#ff818266]", gutter: "bg-[#ffd7d5] text-[#82071e]", sign: "−" },
  "+": { row: "bg-[#e6ffec]", mark: "bg-[#abf2bc]", gutter: "bg-[#ccffd8] text-[#116329]", sign: "+" },
  " ": { row: "bg-background", mark: "", gutter: "bg-surface text-subtle", sign: " " },
} as const;
const BLOCK = { "+": "bg-[#2da44e]", "-": "bg-[#cf222e]", " ": "bg-muted" } as const;

const MONO = "font-mono text-[13px] leading-[20px]";
const NO_SOURCES: Source[] = [];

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
  // A report from before citations existed has no `sources`.
  const sources = improved.sources ?? NO_SOURCES;
  return useMemo(() => changesOf(improved.ops, tree, sources), [improved.ops, tree, sources]);
}

/**
 * The page's changes as a Git-style diff: a header with the count and
 * `+added −removed` with Git's five squares, then one hunk per change with
 * red and green lines (changed words marked darker), the reason under it,
 * and the study that backs it.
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
      <p className={`px-sm pt-[8px] font-body text-sm leading-sm text-subtle ${change.source ? "pb-[10px]" : "pb-[14px]"}`}>
        <span className="text-foreground">Why: </span>
        {change.rationale}
      </p>
      {change.source && <Citation source={change.source} />}
    </li>
  );
}

/**
 * The study behind a change: what it found, then who found it and where, linking to the source.
 * Only ever drawn from the job's curated `sources`, never from model text.
 */
function Citation({ source }: { source: Source }) {
  return (
    <figure className="mx-sm mb-[14px] flex gap-[10px] rounded-sm bg-surface px-[12px] py-[10px] shadow-[inset_3px_0_0_var(--color-on-background)]">
      <svg aria-hidden viewBox="0 0 16 16" className="mt-[2px] size-[14px] shrink-0 fill-on-background">
        <path d="M2 2.75C2 2.34 2.34 2 2.75 2h3.5C7.2 2 8 2.4 8 3.25 8 2.4 8.8 2 9.75 2h3.5c.41 0 .75.34.75.75v9.5c0 .41-.34.75-.75.75H9.9c-.6 0-1.1.3-1.4.8a.6.6 0 0 1-1 0c-.3-.5-.8-.8-1.4-.8H2.75A.75.75 0 0 1 2 12.25Zm5.25 1.5c0-.5-.4-.75-1-.75H3.5v8h2.6c.42 0 .8.08 1.15.22Zm1.5 7.47c.35-.14.73-.22 1.15-.22h2.6v-8H9.75c-.6 0-1 .25-1 .75Z" />
      </svg>
      <div className="flex min-w-0 flex-col gap-[4px]">
        <blockquote className="font-body text-sm leading-sm text-foreground">{source.finding}</blockquote>
        <figcaption className="font-body text-[12px] leading-[18px] text-subtle">
          <a
            href={source.url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-foreground underline decoration-[rgb(17_17_17/0.3)] underline-offset-2 hover:decoration-foreground"
          >
            {source.title}
            <span aria-hidden> ↗</span>
            <span className="sr-only"> (opens in a new tab)</span>
          </a>
          <span>
            {" "}
            · {source.authors}, {source.publisher}, {source.year}
          </span>
        </figcaption>
      </div>
    </figure>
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
