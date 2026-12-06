"use client";

import Image from "next/image";
import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from "react";
import type { PageImproved } from "@/lib/schema.gen";

/**
 * Where 07 left the page: the merged monitor's screen, as a share of the
 * 1440×900 artboard (ONE at 380,237, 680 wide, showing 05's aside scene).
 */
const ONE_SCALE = 680 / 1440;
const FROM_07 = `translate(${((380 + 90 * ONE_SCALE) / 1440) * 100}%, ${((237 + 91 * ONE_SCALE) / 900) * 100}%) scale(${(960 * ONE_SCALE) / 1440})`;

const START = 100;
const SWEEP_MS = 900;
const HOLD_MS = 1600;
const CENTRE = 50;
const KEY_STEP = 5;

/**
 * Paper's 08: the page before and after, stacked full-bleed at the same
 * 1440×900 crop. Drag the divider (or use the arrow keys) to reveal the
 * original on the left and the improved page on the right. On entry the
 * divider sweeps from the right edge to the left, showing the whole improved
 * page, holds, then settles in the centre, to show it moves.
 */
export function Optimized({ before, improved }: { before: string; improved: PageImproved }) {
  const frame = useRef<HTMLDivElement>(null);
  const [sweeping, setSweeping] = useState(() => !window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [position, setPosition] = useState(sweeping ? START : CENTRE);
  const dragging = useRef(false);
  const [full, setFull] = useState(false);

  useEffect(() => {
    if (!sweeping) return;
    // Paint the divider at the right edge, sweep it all the way left so the
    // whole improved page shows, hold, then settle in the centre.
    let id = requestAnimationFrame(() => (id = requestAnimationFrame(() => setPosition(0))));
    const settle = setTimeout(() => setPosition(CENTRE), SWEEP_MS + HOLD_MS);
    const done = setTimeout(() => setSweeping(false), 2 * SWEEP_MS + HOLD_MS);
    return () => {
      cancelAnimationFrame(id);
      clearTimeout(settle);
      clearTimeout(done);
    };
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
        className="relative origin-top-left cursor-ew-resize touch-pan-y overflow-clip select-none motion-safe:animate-from-merged"
        style={{ aspectRatio: "1440 / 900", width: "min(100vw, 100dvh * 1.6)", "--from": FROM_07 } as CSSProperties}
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
      <button
        type="button"
        onClick={() => setFull(true)}
        className="absolute top-sm right-sm z-10 flex h-[40px] items-center rounded-[20px] bg-background px-sm font-body text-sm leading-sm text-foreground shadow-[0_0_0_1px_rgb(17_17_17/0.12),0_8px_24px_rgb(17_17_17/0.28)] tablet:top-md tablet:right-md"
      >
        Open full page
      </button>
      {full && <FullPage src={improved.full} onClose={() => setFull(false)} />}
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

/** The whole improved page, scrollable, over everything. Esc or the button closes it. */
function FullPage({ src, onClose }: { src: string; onClose: () => void }) {
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    close.current?.focus();
    const onKey = (event: globalThis.KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="The whole improved page"
      className="fixed inset-0 z-20 overflow-y-auto bg-[rgb(17_17_17/0.72)] motion-safe:animate-fade-in"
      onClick={onClose}
    >
      <button
        ref={close}
        type="button"
        onClick={onClose}
        className="fixed top-sm right-sm z-30 flex h-[40px] items-center rounded-[20px] bg-background px-sm font-body text-sm leading-sm text-foreground tablet:top-md tablet:right-md"
      >
        Close
      </button>
      {/* A full-page screenshot is thousands of px tall; a plain img keeps its natural height. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={src}
        alt="The whole page after the changes"
        className="mx-auto my-md block w-[min(1440px,100vw-32px)] rounded-md bg-background"
        onClick={(event) => event.stopPropagation()}
      />
    </div>
  );
}
