"use client";

import Image from "next/image";
import { useMemo, useState, type CSSProperties, type ReactNode, type Ref } from "react";
import { blobs as toBlobs, FOLD, HEAT_COLOUR, type HeatCell } from "@/lib/analysis/heat";

/**
 * Paper's "Monitor": bezel, 16:10 screen and stand, drawn at 996 px wide and
 * fluid from there. Every length is a share of the monitor's own width.
 */
const MONITOR_W = 996;
const mw = (px: number) => `calc(${px} * 100cqw / ${MONITOR_W})`;

export function Monitor({
  children,
  className = "",
  style,
}: {
  children: ReactNode;
  className?: string;
  style?: CSSProperties;
}) {
  return (
    <div className={`flex flex-col items-center [container-type:inline-size] ${className}`} style={style}>
      <div className="w-full bg-[#151313]" style={{ padding: mw(18), borderRadius: mw(26) }}>
        <div
          className="relative aspect-[1440/900] w-full overflow-clip bg-background [container-type:size]"
          style={{ borderRadius: mw(8) }}
        >
          {children}
        </div>
      </div>
      <svg viewBox="0 0 320 118" aria-hidden style={{ width: mw(320) }} className="block shrink-0">
        <path d="M118 0 H202 L214 100 H106 Z" fill="#2A2626" />
        <rect x="30" y="100" width="260" height="16" rx="8" fill="#151313" />
      </svg>
    </div>
  );
}

/** A screenshot filling the screen, top-aligned. With `fadeIn` it appears once decoded, never half-painted. */
export function Screenshot({ src, className = "", fadeIn = false }: { src: string; className?: string; fadeIn?: boolean }) {
  const [loaded, setLoaded] = useState(!fadeIn);
  return (
    <Image
      src={src}
      alt=""
      fill
      unoptimized
      priority
      onLoad={() => setLoaded(true)}
      className={`object-cover object-top transition-opacity duration-700 ease-out ${loaded ? "opacity-100" : "opacity-0"} ${className}`}
    />
  );
}

/**
 * Soft attention blobs over the fold, like Paper's "Heat Map" frame: radial
 * gradients behind a 22 px blur (at a 960 px screen), at 85% opacity.
 */
export function HeatLayer({ cells, className = "opacity-85" }: { cells: HeatCell[]; className?: string }) {
  const drawn = useMemo(() => toBlobs(cells), [cells]);
  return (
    <div
      aria-hidden
      className={`absolute inset-0 ${className}`}
      style={{ filter: `blur(calc(22 * 100cqw / 960))` }}
    >
      {drawn.map((blob, i) => (
        <div
          key={i}
          className="absolute rounded-full"
          style={{
            left: `${((blob.cx - blob.w / 2) / FOLD.w) * 100}%`,
            top: `${((blob.cy - blob.h / 2) / FOLD.h) * 100}%`,
            width: `${(blob.w / FOLD.w) * 100}%`,
            height: `${(blob.h / FOLD.h) * 100}%`,
            backgroundImage: blob.gradient,
          }}
        />
      ))}
    </div>
  );
}

/**
 * The visitor's gaze: a lime-green dot, centred on its box's top-left corner so a
 * translate puts its centre exactly on a point. `size` is its diameter in px.
 * The lead dot is frosted glass: a translucent green fill over a blurred
 * backdrop, a soft blurred green core and a thin green border. A trail dot is a
 * plain fading ghost.
 */
export function GazeDot({
  ref,
  size,
  kind = "lead",
  className = "",
  style,
}: {
  ref?: Ref<HTMLDivElement>;
  size: number;
  kind?: "lead" | "trail";
  className?: string;
  style?: CSSProperties;
}) {
  const box: CSSProperties = { width: size, height: size, margin: -size / 2 };
  if (kind === "trail") {
    return (
      <div
        ref={ref}
        aria-hidden
        className={`pointer-events-none absolute top-0 left-0 rounded-full will-change-transform ${className}`}
        style={{
          ...box,
          backgroundImage: `radial-gradient(circle at 50% 50% in oklab, ${HEAT_COLOUR} 0%, ${HEAT_COLOUR}99 45%, ${HEAT_COLOUR}00 100%)`,
          ...style,
        }}
      />
    );
  }
  return (
    <div
      ref={ref}
      aria-hidden
      className={`pointer-events-none absolute top-0 left-0 overflow-clip rounded-full will-change-transform ${className}`}
      style={{
        ...box,
        border: `2px solid ${HEAT_COLOUR}D9`,
        backgroundColor: `${HEAT_COLOUR}33`,
        backdropFilter: "blur(6px)",
        WebkitBackdropFilter: "blur(6px)",
        boxShadow: `0 0 ${size * 0.5}px ${HEAT_COLOUR}40`,
        ...style,
      }}
    >
      <div
        className="absolute inset-[22%] rounded-full"
        style={{ backgroundColor: `${HEAT_COLOUR}99`, filter: `blur(${size * 0.12}px)` }}
      />
    </div>
  );
}
