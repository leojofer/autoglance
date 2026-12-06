"use client";

import { useEffect, useMemo, useState } from "react";
import { changesOf, onFold, type Change, type Sample } from "@/lib/analysis/diff";
import type { PageImproved, PageTree, Source } from "@/lib/schema.gen";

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
 * The page's changes as a list of plain cards: what changed in a few words,
 * the page's own words (or look) before and after, why, and the study that
 * backs it. Pointing at a change reports it through `onActive`, so the
 * screenshot can pin where it is.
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
  return (
    <section aria-labelledby="changes-title" className="flex w-full flex-col gap-sm motion-safe:animate-panel-in">
      <header className="flex flex-col gap-[4px]">
        <h2 id="changes-title" className="font-display text-base leading-base font-ultrabold tracking-normal text-foreground">
          {changes.length} {changes.length === 1 ? "change" : "changes"} to your page
        </h2>
        <p className="font-body text-sm leading-sm text-subtle">Each number matches a pin on your page.</p>
      </header>
      <ol className="flex flex-col gap-xs">
        {changes.map((change, i) => (
          <Card key={change.id} number={i + 1} change={change} active={active === change.id} onActive={onActive} />
        ))}
      </ol>
    </section>
  );
}

function Card({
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
      aria-label={`Change ${number}: ${change.title}`}
      onPointerEnter={() => onActive(change.id)}
      onPointerLeave={() => onActive(null)}
      onFocus={() => onActive(change.id)}
      onBlur={() => onActive(null)}
      className={`@container flex flex-col gap-[12px] rounded-md px-sm py-[16px] outline-none motion-safe:transition-[background-color,box-shadow] motion-safe:duration-200 ${
        active ? "bg-[#fafcef] shadow-[0_0_0_1.5px_var(--color-on-background)]" : "bg-background shadow-[0_0_0_1px_rgb(17_17_17/0.1)]"
      }`}
    >
      <div className="flex items-start gap-[10px]">
        <Pin number={number} on={pinned} active={active} />
        <h3 className="font-display text-[17px] leading-[22px] font-ultrabold tracking-normal text-foreground">{change.title}</h3>
      </div>
      {(change.before || change.after) && <Samples change={change} />}
      {change.note && <p className="font-body text-sm leading-sm text-foreground">{change.note}</p>}
      <p className="font-body text-sm leading-sm text-subtle">{change.rationale}</p>
      {change.source && <Citation source={change.source} />}
    </li>
  );
}

/** Before and after side by side with an arrow between, stacked when the card is narrow; one panel when only one side exists. */
function Samples({ change }: { change: Change }) {
  const { before, after } = change;
  const both = before && after;
  return (
    <div className={both ? "grid grid-cols-1 items-stretch gap-[6px] @md:grid-cols-[1fr_auto_1fr]" : "flex"}>
      {before && <Panel label={after ? "Before" : change.op === "remove" ? "Taken out" : "Moving"} sample={before} tone="before" />}
      {both && (
        <span aria-hidden className="self-center justify-self-center font-body text-[15px] leading-none text-subtle">
          <span className="@md:hidden">↓</span>
          <span className="hidden @md:inline">→</span>
        </span>
      )}
      {after && <Panel label={before ? "After" : "New"} sample={after} tone="after" />}
    </div>
  );
}

function Panel({ label, sample, tone }: { label: string; sample: Sample; tone: "before" | "after" }) {
  const after = tone === "after";
  return (
    <figure
      className={`flex min-w-0 grow flex-col gap-[6px] rounded-sm px-[12px] py-[10px] ${
        after ? "bg-background shadow-[0_0_0_1px_rgb(58_74_0/0.22)]" : "bg-surface"
      }`}
    >
      <figcaption className={`font-body text-[11px] leading-[14px] tracking-[0.06em] uppercase ${after ? "text-on-background" : "text-subtle"}`}>
        {label}
      </figcaption>
      {sample.look ? (
        <Styled sample={sample} />
      ) : (
        <div className={`flex flex-col gap-[2px] font-body text-[15px] leading-[22px] break-words ${after ? "text-foreground" : "text-subtle"}`}>
          {sample.lines.length > 0 ? sample.lines.map((line, i) => <p key={i}>{line}</p>) : <p>—</p>}
        </div>
      )}
    </figure>
  );
}

/** The element drawn with the look its tokens give it, so a restyle shows rather than tells. */
function Styled({ sample }: { sample: Sample }) {
  const { color, background, font, radius } = sample.look!;
  return (
    <span
      className="max-w-full self-start font-body break-words shadow-[inset_0_0_0_1px_rgb(17_17_17/0.08)]"
      style={{
        color,
        background,
        fontFamily: font ? `"${font.family}", var(--font-body)` : undefined,
        fontWeight: font?.weight,
        fontSize: Math.min(20, Math.max(13, font?.size ?? 15)),
        lineHeight: 1.3,
        borderRadius: radius ?? 6,
        padding: background ? "8px 14px" : "2px 0",
        boxShadow: background ? undefined : "none",
      }}
    >
      {sample.lines.join(" ") || "Aa"}
    </span>
  );
}

/**
 * The study behind a change, as a quiet footnote: what it found, then who
 * and when, linking to the source.
 * Only ever drawn from the job's curated `sources`, never from model text.
 */
function Citation({ source }: { source: Source }) {
  return (
    <p className="border-t border-[rgb(17_17_17/0.08)] pt-[10px] font-body text-[12px] leading-[18px] text-subtle">
      <span className="text-foreground">“{source.finding}”</span> {source.authors}, {source.year},{" "}
      <a
        href={source.url}
        target="_blank"
        rel="noopener noreferrer"
        className="underline decoration-[rgb(17_17_17/0.25)] underline-offset-2 hover:text-foreground hover:decoration-foreground"
      >
        {source.title}
        <span aria-hidden>{"\u00a0"}↗</span>
        <span className="sr-only"> (opens in a new tab)</span>
      </a>
    </p>
  );
}

/** The change's number, matching its pin on the screenshot; hollow when the change is below the fold. */
function Pin({ number, on, active }: { number: number; on: boolean; active: boolean }) {
  return (
    <span
      title={on ? "Pinned on the screenshot" : "Below the fold"}
      className={`mt-[-1px] flex size-[24px] shrink-0 items-center justify-center rounded-full font-display text-[12px] leading-none font-ultrabold ${
        on ? (active ? "bg-on-background text-on-primary" : "bg-foreground text-on-primary") : "text-subtle shadow-[inset_0_0_0_1.5px_var(--color-muted)]"
      }`}
    >
      {number}
    </span>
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
                  ? `absolute inset-x-0 top-0 h-[2px] -translate-y-1/2 bg-on-background`
                  : `absolute inset-0 rounded-[4px] ${strong ? "bg-on-background/10 shadow-[0_0_0_2px_var(--color-on-background)]" : "shadow-[0_0_0_1.5px_rgb(58_74_0/0.7)]"}`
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
