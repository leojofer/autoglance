"use client";

import { useId, useMemo } from "react";
import { blobs, FOLD, type Blob, type HeatCell } from "@/lib/analysis/heat";

/** Turbo, sampled from sparse (blue) to dense (deep red); interpolated between samples. */
const TURBO: [number, number, number][] = [
  [0.19, 0.07, 0.23],
  [0.27, 0.38, 0.82],
  [0.21, 0.64, 0.98],
  [0.1, 0.85, 0.81],
  [0.27, 0.97, 0.53],
  [0.64, 0.99, 0.24],
  [0.89, 0.87, 0.2],
  [0.99, 0.65, 0.2],
  [0.95, 0.38, 0.11],
  [0.8, 0.16, 0.02],
  [0.58, 0.04, 0.01],
];
/** How see-through each density is: thin attention stays clear, only the hottest cores get strong. */
const TURBO_ALPHA = [0, 0, 0.08, 0.18, 0.28, 0.36, 0.44, 0.52, 0.58, 0.63, 0.68];
/** How much density each heat tier adds. */
const KERNEL_WEIGHT = [0.45, 0.65, 0.85, 1];

const table = (channel: number) => TURBO.map((c) => c[channel]).join(" ");

/**
 * A fixation-density map in the turbo colour scale over a fold-shaped box: each blob is a soft
 * density kernel, the overlapping density is read back from alpha and mapped through turbo, so
 * it reads like eye-tracking output. Thin density stays nearly clear so the page shows through.
 */
export function HeatField({ cells, className = "" }: { cells: HeatCell[]; className?: string }) {
  const drawn = useMemo(() => blobs(cells), [cells]);
  const id = useId();
  return (
    <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden className={`absolute inset-0 size-full ${className}`}>
      <defs>
        <radialGradient id={`${id}k`}>
          <stop offset="0" stopColor="#000" stopOpacity="1" />
          <stop offset="0.45" stopColor="#000" stopOpacity="0.55" />
          <stop offset="1" stopColor="#000" stopOpacity="0" />
        </radialGradient>
        <filter id={`${id}t`} x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
          <feGaussianBlur stdDeviation="1.6" />
          <feColorMatrix type="matrix" values="0 0 0 1 0  0 0 0 1 0  0 0 0 1 0  0 0 0 1 0" />
          <feComponentTransfer>
            <feFuncR type="table" tableValues={table(0)} />
            <feFuncG type="table" tableValues={table(1)} />
            <feFuncB type="table" tableValues={table(2)} />
            <feFuncA type="table" tableValues={TURBO_ALPHA.join(" ")} />
          </feComponentTransfer>
        </filter>
      </defs>
      <g filter={`url(#${id}t)`}>
        {drawn.map((blob, i) => (
          <ellipse
            key={i}
            cx={(blob.cx / FOLD.w) * 100}
            cy={(blob.cy / FOLD.h) * 100}
            rx={(blob.w / FOLD.w) * 50}
            ry={(blob.h / FOLD.h) * 50}
            fill={`url(#${id}k)`}
            opacity={KERNEL_WEIGHT[blob.tier]}
          />
        ))}
      </g>
    </svg>
  );
}

/**
 * Crosshairs on the three strongest attention peaks, numbered with their share of the page's
 * attention. `peak` is the warmest cell's share, which the normalised heat is a fraction of.
 * Sized in the container's units, so it scales with the screen it sits on.
 */
export function Fixations({ cells, peak }: { cells: HeatCell[]; peak: number }) {
  const top = useMemo(() => strongest(blobs(cells)), [cells]);
  return (
    <div aria-hidden className="absolute inset-0 text-[1.5cqw] leading-none font-light tracking-[0.04em] text-foreground">
      {top.map((blob, i) => (
        <div key={i} className="absolute" style={{ left: `${(blob.cx / FOLD.w) * 100}%`, top: `${(blob.cy / FOLD.h) * 100}%` }}>
          <span className="absolute size-[3.2cqw] -translate-1/2 rounded-full border border-foreground/80" />
          <span className="absolute h-px w-[5.2cqw] -translate-1/2 bg-foreground/80" />
          <span className="absolute h-[5.2cqw] w-px -translate-1/2 bg-foreground/80" />
          <span className="absolute top-[1.8cqw] left-[2.2cqw] rounded-[0.3cqw] bg-white/85 px-[0.7cqw] py-[0.4cqw] whitespace-nowrap tabular-nums">
            F{i + 1} · {share(blob.mass * peak)}
          </span>
        </div>
      ))}
    </div>
  );
}

function strongest(drawn: Blob[]): Blob[] {
  return [...drawn].sort((a, b) => b.mass - a.mass).slice(0, 3);
}

const share = (value: number) => `${(value * 100).toFixed(value < 0.1 ? 1 : 0)}%`;

/** The turbo scale from sparse to dense, labelled from the warmest cell's share down to none. */
export function ColorBar({ peak, className = "", style }: { peak: number; className?: string; style?: React.CSSProperties }) {
  const gradient = `linear-gradient(to top, ${TURBO.slice(1)
    .map((c) => `rgb(${c.map((v) => Math.round(v * 255)).join(" ")})`)
    .join(", ")})`;
  return (
    <div
      aria-hidden
      className={`absolute flex gap-[9px] font-body text-[11px] leading-none font-light tracking-[0.04em] text-subtle ${className}`}
      style={style}
    >
      <div className="w-[10px] rounded-full" style={{ backgroundImage: gradient }} />
      <div className="flex flex-col justify-between tabular-nums">
        {[1, 0.75, 0.5, 0.25, 0].map((t) => (
          <span key={t}>{share(peak * t)}</span>
        ))}
      </div>
      <span className="absolute top-full left-0 mt-[14px] whitespace-nowrap">attention per cell</span>
    </div>
  );
}
