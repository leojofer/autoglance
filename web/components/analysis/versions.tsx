"use client";

import { useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { percent, relativeChange } from "@/lib/analysis/format";
import { foldCells } from "@/lib/analysis/heat";
import type { CrowdMerged, PageVersion, VersionScored } from "@/lib/schema.gen";
import { MERGED } from "./crowd";
import { HeatField } from "./heat-field";
import { Stage } from "./stage";

/** How many versions the pipeline writes (modal_app/rewrite/prompt.py FOCUSES). */
const COUNT = 4;
const card = (left: number, top: number, width: number) => ({ left, top, width, height: (width * 900) / 1440 });
/** The demo's variants layout, in artboard px: the original on the left, the versions in a 2×2 grid. */
const ORIGINAL = card(72, 273, 518);
export const VERSION_CARDS = [card(662, 170, 346), card(1022, 170, 346), card(662, 480, 346), card(1022, 480, 346)];
const ORIGINAL_FROM = `translate(${MERGED.left - ORIGINAL.left}px, ${MERGED.top - ORIGINAL.top}px) scale(${MERGED.width / ORIGINAL.width})`;
/** The first version starts drawing once the original has moved aside; later ones as they arrive. */
const GENERATE_MS = 900;
const GENERATE_STAGGER_MS = 550;
const LETTERS = "ABCD";

/**
 * Steps 08 and 09 as one scene, as in the demo's "variants" and "pick": the merged page
 * glides aside, each new version is drawn in beside it behind a lime scan line, each gets
 * its conversion rate from the same visitors, and on `picked` the rest dim while the best
 * one is ringed in lime. The results screen's monitor then grows out of that card.
 */
export function Versions({
  fold,
  merged,
  versions,
  scores,
  picked,
}: {
  fold: string;
  merged: CrowdMerged;
  versions: PageVersion[];
  scores: VersionScored[];
  /** The winning version's index, once `page.improved` names it. */
  picked: number | null;
}) {
  const [mountedAt] = useState(() => performance.now());
  const heat = useMemo(() => foldCells(merged.grid), [merged.grid]);
  const order = new Map(versions.map((v, k) => [v.i, k]));
  const byIndex = new Map(versions.map((v) => [v.i, v]));
  const scoreOf = new Map(scores.map((s) => [s.i, s]));
  const before = scores[0] ? scores[0].conversion_rate - scores[0].delta : null;

  return (
    <Stage label={picked === null ? `${versions.length} of ${COUNT} versions written` : "The best version"}>
      {/* The crowd's dark gives way to the page. */}
      <div aria-hidden className="absolute inset-0 bg-night motion-safe:animate-fade-out motion-reduce:hidden" />
      <Card box={ORIGINAL} className="landing-from" style={{ "--from": ORIGINAL_FROM } as CSSProperties} dim={picked !== null}>
        <div className="absolute inset-0 bg-cover bg-top" style={{ backgroundImage: `url("${fold}")` }} />
        <HeatField cells={heat} />
      </Card>
      <Caption box={ORIGINAL} dim={picked !== null} title="Your page" rate={before} />

      {VERSION_CARDS.map((box, i) => {
        const version = byIndex.get(i);
        const score = scoreOf.get(i);
        const dim = picked !== null && picked !== i;
        if (!version) return <Slot key={i} box={box} />;
        return (
          <Generated key={i} at={mountedAt + GENERATE_MS + order.get(i)! * GENERATE_STAGGER_MS}>
            {(delayMs) => (
              <>
                <Card box={box} generating delayMs={delayMs} dim={dim} picked={picked === i}>
                  <div className="absolute inset-0 bg-cover bg-top" style={{ backgroundImage: `url("${version.fold}")` }} />
                </Card>
                <Caption
                  box={box}
                  dim={dim}
                  title={`${LETTERS[i]} · ${version.focus}`}
                  rate={score?.conversion_rate ?? null}
                  change={score && before !== null ? relativeChange(before, score.delta) : null}
                  best={picked === i}
                  pending={!score}
                />
              </>
            )}
          </Generated>
        );
      })}
    </Stage>
  );
}

/** Fixes a card's animation delay when it first mounts. */
function Generated({ at, children }: { at: number; children: (delayMs: number) => ReactNode }) {
  const [delayMs] = useState(() => Math.max(0, at - performance.now()));
  return children(delayMs);
}

type Box = ReturnType<typeof card>;

function Card({
  box,
  generating = false,
  delayMs = 0,
  dim = false,
  picked = false,
  className = "",
  style,
  children,
}: {
  box: Box;
  generating?: boolean;
  delayMs?: number;
  dim?: boolean;
  picked?: boolean;
  className?: string;
  style?: CSSProperties;
  children: ReactNode;
}) {
  return (
    <div
      className={`absolute origin-top-left ${dim ? "landing-dim" : ""} ${className}`}
      style={{ left: box.left, top: box.top, width: box.width, height: box.height, ...style }}
    >
      <div
        className={`absolute inset-0 overflow-clip rounded-[6px] bg-white transition-shadow duration-500 ${
          picked
            ? "shadow-[0_0_0_4px_#e4f222,0_24px_80px_#e4f22266]"
            : "shadow-[0_0_0_1.5px_#11111122,0_14px_43px_#11111114]"
        } ${generating ? "landing-generate" : ""}`}
        style={{ animationDelay: `${delayMs}ms` }}
      >
        {children}
      </div>
      {generating && (
        <div
          aria-hidden
          className="landing-generate-line pointer-events-none absolute inset-x-[-9px] top-0 h-[3px]"
          style={{ animationDelay: `${delayMs}ms` }}
        />
      )}
    </div>
  );
}

/** Where a version will be drawn, before it arrives. */
function Slot({ box }: { box: Box }) {
  return (
    <div
      aria-hidden
      className="absolute rounded-[6px] border border-dashed border-foreground/15 motion-safe:animate-breathe"
      style={{ left: box.left, top: box.top, width: box.width, height: box.height }}
    />
  );
}

/** Under a card: what it is, and how it converted once the crowd has tried it. */
function Caption({
  box,
  title,
  rate,
  change = null,
  dim = false,
  best = false,
  pending = false,
}: {
  box: Box;
  title: string;
  rate: number | null;
  change?: string | null;
  dim?: boolean;
  best?: boolean;
  pending?: boolean;
}) {
  return (
    <div
      className={`absolute flex items-center justify-between gap-xs font-body text-[14px] leading-[18px] ${dim ? "landing-dim" : ""}`}
      style={{ left: box.left, top: box.top + box.height + 12, width: box.width }}
    >
      <span className="truncate text-foreground">{title}</span>
      {rate !== null ? (
        <span className="flex shrink-0 items-center gap-[8px] motion-safe:animate-fade-in">
          <span className="font-display font-ultrabold tabular-nums">{percent(rate)}</span>
          {change && (
            <span
              className={`rounded-full px-[8px] py-[2px] text-[12px] leading-[16px] ${
                best ? "bg-glow text-foreground" : "bg-surface text-subtle"
              }`}
            >
              {best ? `Best · ${change}` : change}
            </span>
          )}
        </span>
      ) : pending ? (
        <span className="shrink-0 text-subtle motion-safe:animate-breathe">testing…</span>
      ) : null}
    </div>
  );
}
