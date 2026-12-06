"use client";

import { memo, useMemo, type CSSProperties } from "react";
import { fixationCells, foldCells } from "@/lib/analysis/heat";
import type { CrowdHero, CrowdMerged, CrowdVisit, Friction } from "@/lib/schema.gen";
import { Stage } from "./stage";
import { VisitorScene } from "./visitor-scene";

const COLS = 10;
const ROWS = 10;

/** A visitor's scene (artboard 05) shrunk to a tile, as in Paper's 06 and 07. */
const Tile = memo(function Tile({
  thumb,
  visit,
  width,
  className = "",
  style,
}: {
  thumb: string;
  visit: CrowdVisit;
  width: number;
  className?: string;
  style?: CSSProperties;
}) {
  const heat = useMemo(() => fixationCells(visit.fixations), [visit.fixations]);
  return (
    <div
      className={`relative shrink-0 overflow-clip rounded-[6px] ${className}`}
      style={{ width, height: (width * 900) / 1440, ...style }}
    >
      <div className="absolute top-0 left-0 origin-top-left" style={{ transform: `scale(${width / 1440})` }}>
        <VisitorScene src={thumb} heat={heat} visitor={{ avatar: visit.avatar, label: visit.segment }} />
      </div>
    </div>
  );
});

/** Paper's 06: a 10×10 grid of 128×80 tiles, filling in as visits stream. */
function Grid({ thumb, visits }: { thumb: string; visits: CrowdVisit[] }) {
  const bySlot = new Map(visits.map((visit) => [visit.i, visit]));
  return (
    <div className="flex h-full w-full flex-col items-center justify-center gap-[6px] p-[18px]">
      {Array.from({ length: ROWS }, (_, row) => (
        <div key={row} className="flex shrink-0 gap-[6px]">
          {Array.from({ length: COLS }, (_, col) => {
            const visit = bySlot.get(row * COLS + col);
            return visit ? (
              <Tile key={col} thumb={thumb} visit={visit} width={128} className="motion-safe:animate-tile-in" />
            ) : (
              <div key={col} className="h-[80px] w-[128px] shrink-0" />
            );
          })}
        </div>
      ))}
    </div>
  );
}

export function CrowdGrid({ thumb, visits }: { thumb: string; visits: CrowdVisit[] }) {
  return (
    <Stage label={`${visits.length} of 100 visitors`}>
      <Grid thumb={thumb} visits={visits} />
      <p className="sr-only" aria-live="polite">
        {visits.length} of 100 visitors have looked at the page
      </p>
    </Stage>
  );
}

/** Paper's 07: the ghosts around "the one", left to right, top to bottom; the bottom centre makes room for friction. */
const GHOSTS = [
  { left: 40, top: 40, opacity: 0.18 },
  { left: 592, top: 30, opacity: 0.3 },
  { left: 1144, top: 40, opacity: 0.18 },
  { left: 60, top: 370, opacity: 0.3 },
  { left: 1124, top: 370, opacity: 0.3 },
  { left: 40, top: 700, opacity: 0.18 },
  { left: 1144, top: 700, opacity: 0.18 },
];
const ONE = { left: 380, top: 237, width: 680 };

/** Paper's 07: the grid fades and collapses into one monitor with the crowd's merged heat map. */
export function Consolidate({
  thumb,
  fold,
  visits,
  merged,
  hero,
}: {
  thumb: string;
  fold: string;
  visits: CrowdVisit[];
  merged: CrowdMerged;
  hero: CrowdHero | null;
}) {
  const heat = useMemo(() => foldCells(merged.grid), [merged.grid]);
  const avatar = hero?.persona.avatar ?? visits[0]?.avatar;

  return (
    <Stage label="The crowd, merged into one heat map">
      <div className="absolute inset-0 motion-safe:animate-collapse motion-reduce:hidden" aria-hidden>
        <Grid thumb={thumb} visits={visits} />
      </div>
      {GHOSTS.map((ghost, i) =>
        visits[i] ? (
          <Tile
            key={i}
            thumb={thumb}
            visit={visits[i]}
            width={256}
            className="absolute! motion-safe:animate-ghost-in"
            style={{ left: ghost.left, top: ghost.top, opacity: ghost.opacity }}
          />
        ) : null,
      )}
      <div
        className="absolute h-[425px] w-[680px] overflow-clip motion-safe:animate-merge-in"
        style={{ left: ONE.left, top: ONE.top }}
      >
        <div className="absolute top-0 left-0 origin-top-left" style={{ transform: `scale(${ONE.width / 1440})` }}>
          <VisitorScene
            src={fold}
            heat={heat}
            visitor={avatar ? { avatar, label: "All 100 visitors" } : null}
          />
        </div>
      </div>
      <FrictionList friction={merged.friction} />
    </Stage>
  );
}

function FrictionList({ friction }: { friction: Friction[] }) {
  return (
    <ul className="absolute top-[690px] left-[400px] flex w-[640px] flex-col gap-[14px] motion-safe:animate-friction-in">
      {friction.slice(0, 3).map((item) => (
        <li key={item.id} className="flex items-baseline gap-sm">
          <span className="w-[64px] shrink-0 text-right font-display text-[24px] leading-[28px] font-ultrabold tracking-tight text-on-background">
            {Math.round(item.share_of_visitors * 100)}%
          </span>
          <span className="font-body text-[16px] leading-[22px] text-subtle">{item.summary}</span>
        </li>
      ))}
    </ul>
  );
}
