"use client";

import { memo, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { blobs, fixationCells, foldCells } from "@/lib/analysis/heat";
import type { CrowdHero, CrowdMerged, CrowdVisit, Friction } from "@/lib/schema.gen";
import { PersonaFigure } from "./persona-figure";
import { Stage } from "./stage";
import { VisitorScene } from "./visitor-scene";

const COLS = 10;
const ROWS = 10;

/** Artboard 05's layout, in artboard px: the monitor moved aside and the visitor beside it. */
const SCENE = { left: 72, top: 73, monitor: 996, inset: 18, screen: 960, visitor: { left: 1160, top: 352 } };
const GAP = 6;
const TILE = { w: 128, h: 80 };
const FILL_MS = 1800;
/** Visits that arrive together appear one by one, over at most FILL_MS for the whole crowd. */
const STAGGER_MS = FILL_MS / (COLS * ROWS);

/**
 * Artboard 05 shrunk to a tile. 100 of these are on screen at once, so a tile
 * is plain boxes: the page is one shared thumbnail as a CSS background (one
 * decode for all of them), and the heat is unblurred gradients, already soft
 * at this size.
 */
const Tile = memo(function Tile({
  thumb,
  fixations,
  avatar,
  seed,
  label,
  width,
  delayMs = 0,
  className = "",
  style,
}: {
  thumb: string;
  fixations: CrowdVisit["fixations"];
  avatar: string;
  seed: string | number;
  label: string;
  width: number;
  delayMs?: number;
  className?: string;
  style?: CSSProperties;
}) {
  const heat = useMemo(() => blobs(fixationCells(fixations)), [fixations]);
  const k = width / 1440;
  const screen = SCENE.screen * k;
  return (
    <div
      role="img"
      aria-label={label}
      className={`relative shrink-0 [contain:strict] ${className}`}
      style={{ width, height: (width * 900) / 1440, animationDelay: `${delayMs}ms`, ...style }}
    >
      <div
        className="absolute bg-[#151313]"
        style={{
          left: SCENE.left * k,
          top: SCENE.top * k,
          padding: SCENE.inset * k,
          borderRadius: 26 * k,
        }}
      >
        <div
          className="relative overflow-clip bg-background bg-cover bg-top"
          style={{ width: screen, height: (screen * 900) / 1440, backgroundImage: `url("${thumb}")`, borderRadius: 8 * k }}
        >
          {heat.map((blob, i) => (
            <div
              key={i}
              className="absolute rounded-full opacity-85"
              style={{
                left: `${((blob.cx - blob.w / 2) / 1440) * 100}%`,
                top: `${((blob.cy - blob.h / 2) / 900) * 100}%`,
                width: `${(blob.w / 1440) * 100}%`,
                height: `${(blob.h / 900) * 100}%`,
                backgroundImage: blob.gradient,
              }}
            />
          ))}
        </div>
      </div>
      <div
        className="absolute bg-[#2A2626]"
        style={{ left: (SCENE.left + 438) * k, top: (SCENE.top + 654) * k, width: 120 * k, height: 90 * k }}
      />
      <PersonaFigure
        avatar={avatar}
        seed={seed}
        className="absolute"
        style={{ left: SCENE.visitor.left * k, top: SCENE.visitor.top * k, width: 160 * k, height: 170 * k }}
      />
    </div>
  );
});

function visitTile(visit: CrowdVisit, thumb: string, width: number, extra: Partial<Parameters<typeof Tile>[0]> = {}) {
  return (
    <Tile
      thumb={thumb}
      fixations={visit.fixations}
      avatar={visit.avatar}
      seed={visit.i}
      label={visit.segment}
      width={width}
      {...extra}
    />
  );
}

/** Paper's 06: a 10×10 grid of 128×80 tiles, filling in as visits stream. */
function Grid({
  thumb,
  visits,
  hero,
  stagger = true,
}: {
  thumb: string;
  visits: CrowdVisit[];
  hero: CrowdHero | null;
  /** Off when the grid is already full on screen (07), so it never blinks out. */
  stagger?: boolean;
}) {
  // When each tile may appear: arrival order × STAGGER_MS after the grid mounted, or at once if later.
  const [mountedAt] = useState(() => performance.now());
  const order = new Map(visits.map((visit, k) => [visit.i, k]));
  const bySlot = new Map(visits.map((visit) => [visit.i, visit]));
  return (
    <div className="flex h-full w-full flex-col items-center justify-center p-[18px]" style={{ gap: GAP }}>
      {Array.from({ length: ROWS }, (_, row) => (
        <div key={row} className="flex shrink-0" style={{ gap: GAP }}>
          {Array.from({ length: COLS }, (_, col) => {
            const slot = row * COLS + col;
            const visit = bySlot.get(slot);
            if (visit && !stagger) return <div key={col}>{visitTile(visit, thumb, TILE.w)}</div>;
            if (visit) {
              return (
                <TileIn key={col} at={mountedAt + order.get(slot)! * STAGGER_MS}>
                  {(delayMs) => visitTile(visit, thumb, TILE.w, { delayMs, className: "motion-safe:animate-tile-in" })}
                </TileIn>
              );
            }
            // Slot 0 holds the hero until its own visit lands, so 06 zooms out of 05's scene, never a blank.
            if (slot === 0 && hero) {
              return (
                <Tile
                  key={col}
                  thumb={thumb}
                  fixations={hero.scanpath}
                  avatar={hero.persona.avatar}
                  seed={hero.persona.seed}
                  label={hero.persona.segment}
                  width={TILE.w}
                />
              );
            }
            return <div key={col} className="shrink-0" style={{ width: TILE.w, height: TILE.h }} />;
          })}
        </div>
      ))}
    </div>
  );
}

/** Fixes a tile's animation delay when it first mounts. */
function TileIn({ at, children }: { at: number; children: (delayMs: number) => ReactNode }) {
  const [delayMs] = useState(() => Math.max(0, at - performance.now()));
  return children(delayMs);
}

/** Tile 0's box on the artboard: 06 starts zoomed in on it, which is exactly 05's frame. */
const GRID_W = COLS * TILE.w + (COLS - 1) * GAP;
const GRID_H = ROWS * TILE.h + (ROWS - 1) * GAP;
const ZOOM = 1440 / TILE.w;
const FROM_05 = `translate(${-((1440 - GRID_W) / 2) * ZOOM}px, ${-((900 - GRID_H) / 2) * ZOOM}px) scale(${ZOOM})`;

export function CrowdGrid({ thumb, visits, hero }: { thumb: string; visits: CrowdVisit[]; hero: CrowdHero | null }) {
  return (
    <Stage label={`${visits.length} of 100 visitors`}>
      <div
        className="absolute inset-0 origin-top-left motion-safe:animate-[grow-out_900ms_cubic-bezier(0.65,0,0.35,1)_both]"
        style={{ "--from": FROM_05 } as CSSProperties}
      >
        <Grid thumb={thumb} visits={visits} hero={hero} />
      </div>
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
/** 07's merged scene: artboard 05 at this box, in artboard px. */
export const ONE = { left: 380, top: 237, width: 680 };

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
  const seed = hero ? hero.persona.seed : visits[0]?.i;

  return (
    <Stage label="The crowd, merged into one heat map">
      <div className="absolute inset-0 motion-safe:animate-collapse motion-reduce:hidden" aria-hidden>
        <Grid thumb={thumb} visits={visits} hero={hero} stagger={false} />
      </div>
      {GHOSTS.map((ghost, i) =>
        visits[i] ? (
          <div key={i} className="absolute motion-safe:animate-ghost-in" style={{ left: ghost.left, top: ghost.top, opacity: ghost.opacity }}>
            {visitTile(visits[i], thumb, 256)}
          </div>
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
            visitor={avatar ? { avatar, seed, label: "All 100 visitors" } : null}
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
        <li key={item.id} className="flex items-baseline gap-[12px]">
          <span aria-hidden className="size-[8px] shrink-0 -translate-y-[2px] rounded-full bg-on-background" />
          <span className="font-body text-[16px] leading-[22px] text-foreground">{item.summary}</span>
        </li>
      ))}
    </ul>
  );
}
