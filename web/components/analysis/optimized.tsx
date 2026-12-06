"use client";

import Image from "next/image";
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import type { PageImproved } from "@/lib/schema.gen";

const START = 100;
const CENTRE = 50;
const KEY_STEP = 5;

/**
 * Paper's 08: the page before and after, stacked full-bleed at the same
 * 1440×900 crop. Drag the divider (or use the arrow keys) to reveal the
 * original on the left and the improved page on the right. On entry the
 * divider sweeps once from the right edge to the centre, to show it moves.
 */
export function Optimized({ before, improved }: { before: string; improved: PageImproved }) {
  const frame = useRef<HTMLDivElement>(null);
  const [sweeping, setSweeping] = useState(() => !window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [position, setPosition] = useState(sweeping ? START : CENTRE);
  const dragging = useRef(false);

  useEffect(() => {
    if (!sweeping) return;
    // Two frames: the first paints the divider at the edge, the second starts the sweep.
    let id = requestAnimationFrame(() => (id = requestAnimationFrame(() => setPosition(CENTRE))));
    return () => cancelAnimationFrame(id);
    // Once, on entry.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const moveTo = (clientX: number) => {
    const box = frame.current!.getBoundingClientRect();
    setPosition(Math.min(100, Math.max(0, ((clientX - box.left) / box.width) * 100)));
  };
  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    dragging.current = true;
    setSweeping(false);
    event.currentTarget.setPointerCapture(event.pointerId);
    moveTo(event.clientX);
  };
  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (dragging.current) moveTo(event.clientX);
  };
  const onPointerUp = () => {
    dragging.current = false;
  };
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const next = { ArrowLeft: position - KEY_STEP, ArrowRight: position + KEY_STEP, Home: 0, End: 100 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    setSweeping(false);
    setPosition(Math.min(100, Math.max(0, next)));
  };

  const motion = sweeping ? "transition-[clip-path,left] duration-[900ms] ease-[cubic-bezier(0.65,0,0.35,1)]" : "";

  return (
    <main className="relative flex h-dvh w-full items-start justify-center overflow-clip bg-background tablet:items-center">
      <div
        ref={frame}
        className="relative cursor-ew-resize touch-pan-y overflow-clip select-none motion-safe:animate-fade-in"
        style={{ aspectRatio: "1440 / 900", width: "min(100vw, 100dvh * 1.6)" }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
      >
        <Image src={before} alt="Your page before" fill unoptimized priority draggable={false} className="object-cover object-top" />
        <div className={`absolute inset-0 ${motion}`} style={{ clipPath: `inset(0 0 0 ${position}%)` }}>
          <Image src={improved.fold} alt="Your page after the changes" fill unoptimized priority draggable={false} className="object-cover object-top" />
        </div>
        <div
          role="slider"
          tabIndex={0}
          aria-label="Compare before and after"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(position)}
          aria-valuetext={`${Math.round(position)}% before, ${Math.round(100 - position)}% after`}
          onKeyDown={onKeyDown}
          className={`absolute inset-y-0 w-[2px] -translate-x-1/2 bg-on-primary shadow-[0_0_0_1px_rgb(17_17_17/0.25)] outline-none focus-visible:shadow-[0_0_0_3px_var(--color-on-background)] ${motion}`}
          style={{ left: `${position}%` }}
        >
          <span className="absolute top-1/2 left-1/2 flex size-[40px] -translate-1/2 items-center justify-center rounded-full bg-on-primary font-body text-[14px] text-foreground shadow-[0_4px_16px_rgb(17_17_17/0.18)]">
            ↔
          </span>
        </div>
        <Corner side="left">Before</Corner>
        <Corner side="right">After</Corner>
      </div>
      {improved.ops.length === 0 && (
        <p className="absolute inset-x-0 bottom-md text-center font-body text-sm leading-sm text-subtle">
          No changes proposed: this page already does what the crowd needed.
        </p>
      )}
    </main>
  );
}

function Corner({ side, children }: { side: "left" | "right"; children: string }) {
  return (
    <span
      className={`pointer-events-none absolute bottom-sm ${side === "left" ? "left-sm" : "right-sm"} rounded-full bg-background/85 px-xs py-[2px] font-body text-[12px] leading-[16px] tracking-[0.04em] text-foreground uppercase`}
    >
      {children}
    </span>
  );
}
