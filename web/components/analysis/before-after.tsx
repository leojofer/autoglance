"use client";

import Image from "next/image";
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

const START = 100;
const SWEEP_MS = 1100;
/** The monitor's grow-in, plus a beat. */
const ENTER_MS = 1100;
const CENTRE = 50;
const KEY_STEP = 5;

export const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * The page before and after, stacked at the same 1440×900 crop and filling
 * the parent. Drag the divider (or use the arrow keys) to reveal the original
 * on the left and the improved page on the right. On entry the whole improved
 * page shows, then the divider slides in from the right and stops halfway.
 */
export function BeforeAfter({ before, after }: { before: string; after: string }) {
  const frame = useRef<HTMLDivElement>(null);
  const [sweeping, setSweeping] = useState(() => !reducedMotion());
  const [position, setPosition] = useState(sweeping ? START : CENTRE);
  const dragging = useRef(false);

  useEffect(() => {
    if (!sweeping) return;
    // Once the monitor has grown in, the handle slides in from the right edge and stops halfway.
    const settle = setTimeout(() => setPosition(CENTRE), ENTER_MS);
    const done = setTimeout(() => setSweeping(false), ENTER_MS + SWEEP_MS);
    return () => {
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

  const motion = sweeping ? "transition-[clip-path,left] duration-[1100ms] ease-[cubic-bezier(0.65,0,0.35,1)]" : "";

  return (
    <div
      ref={frame}
      className="absolute inset-0 cursor-ew-resize touch-pan-y overflow-clip select-none"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
    >
      <Image src={before} alt="Your page before" fill unoptimized priority draggable={false} className="object-cover object-top" />
      <div className={`absolute inset-0 ${motion}`} style={{ clipPath: `inset(0 0 0 ${position}%)` }}>
        <Image src={after} alt="Your page after the changes" fill unoptimized priority draggable={false} className="object-cover object-top" />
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
        className={`absolute inset-y-0 w-[3px] -translate-x-1/2 bg-white shadow-[0_0_14px_#0006] outline-none focus-visible:shadow-[0_0_0_3px_var(--color-glow)] ${motion}`}
        style={{ left: `${position}%` }}
      >
        <span className="absolute top-1/2 left-1/2 flex size-[36px] -translate-1/2 items-center justify-center gap-[6px] rounded-full bg-white font-body text-[15px] text-foreground shadow-[0_6px_22px_#0004] tablet:size-[48px] tablet:text-[18px]">
          <span>‹</span>
          <span>›</span>
        </span>
      </div>
      <Corner side="left">Before</Corner>
      <Corner side="right">After</Corner>
    </div>
  );
}

/** "Before" on dark glass at the bottom left, "After" in lime at the bottom right, as in the demo. */
function Corner({ side, children }: { side: "left" | "right"; children: string }) {
  return (
    <span
      className={`pointer-events-none absolute bottom-xs tablet:bottom-sm ${
        side === "left" ? "left-xs bg-foreground/80 text-white tablet:left-sm" : "right-xs bg-glow text-foreground tablet:right-sm"
      } rounded-full px-[10px] py-[5px] font-body text-[12px] leading-none tablet:px-[14px] tablet:py-[7px] tablet:text-[13px]`}
    >
      {children}
    </span>
  );
}

/** The whole improved page, scrollable, over everything. Esc or the button closes it. */
export function FullPage({ src, onClose }: { src: string; onClose: () => void }) {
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
