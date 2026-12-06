"use client";

import { memo, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { fixationCells, foldCells } from "@/lib/analysis/heat";
import type { CrowdHero, CrowdMerged, CrowdVisit, Friction } from "@/lib/schema.gen";
import { HeatField } from "./heat-field";
import { Stage } from "./stage";

const COLS = 10;
const ROWS = 10;
/** The demo's 10×10 grid of pages, in artboard px, centred. */
const TILE = { w: 100, h: 62.5, gap: 6 };
const GRID = { w: COLS * TILE.w + (COLS - 1) * TILE.gap, h: ROWS * TILE.h + (ROWS - 1) * TILE.gap };
const GRID_POS = { left: (1440 - GRID.w) / 2, top: (900 - GRID.h) / 2 };
const FILL_MS = 1800;
/** Visits that arrive together flip in one by one, over at most FILL_MS for the whole crowd. */
const STAGGER_MS = FILL_MS / (COLS * ROWS);
/** The tiles start flipping in once the scene has gone dark. */
const START_MS = 500;

/** Where the merged page sits once it has come forward, in artboard px (the demo's big screen). */
export const MERGED = { left: 359, top: 112, width: 722, height: (722 * 900) / 1440 };
/** It starts as big as the whole grid: the hundred visits collapse into one page. */
const MERGED_FROM = `translate(${GRID_POS.left - MERGED.left}px, ${GRID_POS.top - MERGED.top}px) scale(${GRID.w / MERGED.width})`;

/** One visit: the page as a shared thumbnail (one decode for all 100) under that visitor's heat. */
const Tile = memo(function Tile({
  thumb,
  fixations,
  label,
  className = "",
  style,
}: {
  thumb: string;
  fixations: CrowdVisit["fixations"];
  label: string;
  className?: string;
  style?: CSSProperties;
}) {
  const heat = useMemo(() => fixationCells(fixations), [fixations]);
  return (
    <div
      role="img"
      aria-label={label}
      className={`relative overflow-clip rounded-[3px] bg-white bg-cover bg-top shadow-[0_0_0_1.5px_#e4f22255] ${className}`}
      style={{ width: TILE.w, height: TILE.h, backgroundImage: `url("${thumb}")`, ...style }}
    >
      <HeatField cells={heat} />
    </div>
  );
});

/**
 * Steps 06 and 07 as one scene, as in the demo: the page goes dark with a lime floor, the
 * hundred visits flip up into a 10×10 grid that tips back and rises again, a scan line sweeps
 * it, and once the crowd is merged the tiles dim and the merged heat map comes forward.
 */
export function Crowd({
  thumb,
  fold,
  visits,
  hero,
  merged,
}: {
  thumb: string;
  fold: string;
  visits: CrowdVisit[];
  hero: CrowdHero | null;
  merged: CrowdMerged | null;
}) {
  const [mountedAt] = useState(() => performance.now());
  const order = new Map(visits.map((visit, k) => [visit.i, k]));
  const bySlot = new Map(visits.map((visit) => [visit.i, visit]));

  return (
    <Stage clear label={merged ? "The crowd, merged into one heat map" : `${visits.length} of 100 visitors`}>
      <Night />
      <Brackets />
      <div className="absolute [perspective:1728px]" style={{ left: GRID_POS.left, top: GRID_POS.top }}>
        <div
          className="landing-tilt relative grid [transform-style:preserve-3d]"
          style={{ gridTemplateColumns: `repeat(${COLS}, ${TILE.w}px)`, gap: TILE.gap }}
        >
          {Array.from({ length: COLS * ROWS }, (_, slot) => {
            const visit = bySlot.get(slot);
            const dim = merged ? "landing-dim" : "";
            if (visit) {
              return (
                <TileIn key={slot} at={mountedAt + START_MS + order.get(slot)! * STAGGER_MS}>
                  {(delayMs) => (
                    <Tile
                      thumb={thumb}
                      fixations={visit.fixations}
                      label={visit.segment}
                      className={merged ? dim : "landing-tile-in"}
                      style={merged ? undefined : { animationDelay: `${delayMs}ms` }}
                    />
                  )}
                </TileIn>
              );
            }
            // Slot 0 holds the hero until its own visit lands.
            if (slot === 0 && hero) {
              return <Tile key={slot} thumb={thumb} fixations={hero.scanpath} label={hero.persona.segment} className={dim} />;
            }
            return <div key={slot} style={{ width: TILE.w, height: TILE.h }} />;
          })}
          <div aria-hidden className="landing-scan pointer-events-none absolute inset-x-[-14px] top-0 h-[4px]" />
        </div>
      </div>
      {merged && <Merged fold={fold} merged={merged} />}
      <p className="sr-only" aria-live="polite">
        {visits.length} of 100 visitors have looked at the page
      </p>
    </Stage>
  );
}

/** Fixes a tile's animation delay when it first mounts. */
function TileIn({ at, children }: { at: number; children: (delayMs: number) => ReactNode }) {
  const [delayMs] = useState(() => Math.max(0, at - performance.now()));
  return children(delayMs);
}

/** The dark behind the crowd: a lime perspective floor and a soft lime glow in the middle. */
function Night() {
  return (
    <div aria-hidden className="landing-night-in absolute inset-0 bg-night">
      <div className="landing-floor absolute inset-x-[-288px] top-[45%] bottom-[-432px]" />
      <div className="absolute inset-0 bg-[radial-gradient(closest-side,#e4f2221f,transparent)]" />
    </div>
  );
}

/** Lime brackets framing the grid. */
function Brackets() {
  const corners = [
    "top-[-14px] left-[-14px] border-t-2 border-l-2",
    "top-[-14px] right-[-14px] border-t-2 border-r-2",
    "bottom-[-14px] left-[-14px] border-b-2 border-l-2",
    "right-[-14px] bottom-[-14px] border-r-2 border-b-2",
  ];
  return (
    <div aria-hidden className="landing-hud-in absolute" style={{ ...GRID_POS, width: GRID.w, height: GRID.h }}>
      {corners.map((c) => (
        <span key={c} className={`absolute size-[29px] border-glow ${c}`} />
      ))}
    </div>
  );
}

/** The crowd's merged heat map over the page, ringed in lime, with what got in their way underneath. */
function Merged({ fold, merged }: { fold: string; merged: CrowdMerged }) {
  const heat = useMemo(() => foldCells(merged.grid), [merged.grid]);
  return (
    <>
      <div
        className="landing-picked absolute origin-top-left overflow-clip rounded-[6px] bg-white bg-cover bg-top"
        style={{ ...MERGED, backgroundImage: `url("${fold}")`, "--from": MERGED_FROM } as CSSProperties}
      >
        <HeatField cells={heat} />
      </div>
      <FrictionList friction={merged.friction} />
    </>
  );
}

function FrictionList({ friction }: { friction: Friction[] }) {
  return (
    <ul
      className="absolute flex flex-col gap-[12px] motion-safe:animate-friction-in"
      style={{ left: MERGED.left, top: MERGED.top + MERGED.height + 40, width: MERGED.width }}
    >
      {friction.slice(0, 3).map((item) => (
        <li key={item.id} className="flex items-baseline gap-[12px]">
          <span aria-hidden className="size-[8px] shrink-0 -translate-y-[2px] rounded-full bg-glow" />
          <span className="font-body text-[16px] leading-[22px] text-on-night">{item.summary}</span>
        </li>
      ))}
    </ul>
  );
}
