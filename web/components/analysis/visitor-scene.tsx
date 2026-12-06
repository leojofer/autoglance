"use client";

import { useEffect, useRef } from "react";
import { FOLD, isMobileScanpath, toFold, type HeatCell } from "@/lib/analysis/heat";
import type { Fixation } from "@/lib/schema.gen";
import { Cursor, HeatLayer, Monitor, Screenshot } from "./monitor";

/** Paper artboards 03–05, in artboard px. */
const MONITOR = { w: 996, h: 754, screenInset: 18, screenScale: 960 / 1440 };
const CENTRED_LEFT = (1440 - MONITOR.w) / 2;
const ASIDE_LEFT = 72;
const TOP = (900 - MONITOR.h) / 2;
const VISITOR = { left: 1120, top: 300, tip: 6 };

export interface SceneVisitor {
  avatar: string;
  /** Who this is, for screen readers. */
  label: string;
  /** Animated once, then the cursor rests beside the emoji. */
  scanpath?: Fixation[];
}

/**
 * The monitor scene of 03–05 and every tile of 06–07: the page in a monitor,
 * optionally with a heat map, optionally with a visitor beside it. Without a
 * visitor the monitor is centred (03–04); with one it moves aside (05).
 */
export function VisitorScene({
  src,
  heat,
  visitor,
  zoomIn = false,
}: {
  src: string;
  heat: HeatCell[] | null;
  visitor: SceneVisitor | null;
  /** Start from the screen filling the artboard, as 02 left it (03). */
  zoomIn?: boolean;
}) {
  return (
    <div className="relative h-[900px] w-[1440px]">
      <Monitor
        className={`absolute transition-[left] duration-900 ease-in-out motion-reduce:transition-none ${zoomIn ? "motion-safe:animate-zoom-out" : ""}`}
        style={{
          width: MONITOR.w,
          top: TOP,
          left: visitor ? ASIDE_LEFT : CENTRED_LEFT,
          transformOrigin: `${MONITOR.w / 2}px ${MONITOR.screenInset + 300}px`,
        }}
      >
        <Screenshot src={src} />
        {heat && <HeatLayer cells={heat} className="motion-safe:animate-heat-in" />}
      </Monitor>
      {visitor && <Visitor visitor={visitor} />}
    </div>
  );
}

function Visitor({ visitor }: { visitor: SceneVisitor }) {
  const cursor = useRef<SVGSVGElement>(null);
  const { scanpath } = visitor;

  useEffect(() => {
    const path = scanpath && aboveFold(scanpath);
    if (!path?.length || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const animation = cursor.current?.animate(cursorKeyframes(path), {
      duration: scanpathDuration(path),
      delay: 900,
      easing: "linear",
      fill: "both",
    });
    return () => animation?.cancel();
  }, [scanpath]);

  return (
    <div
      role="img"
      aria-label={visitor.label}
      className="absolute h-[260px] w-[260px] motion-safe:animate-visitor-in"
      style={{ left: VISITOR.left, top: VISITOR.top }}
    >
      <Cursor ref={cursor} />
      <div className="absolute top-[52px] left-[40px] font-[Inter,system-ui,sans-serif] text-[160px] leading-[170px] text-black">
        {visitor.avatar}
      </div>
    </div>
  );
}

/** The fixations on the first screen: the hero's scanpath for the viewport the monitor shows. */
function aboveFold(scanpath: Fixation[]): Fixation[] {
  const mobile = isMobileScanpath(scanpath);
  return scanpath.filter((fixation) => toFold(fixation, mobile).y < FOLD.h);
}

const TRAVEL_MS = 320;
const RETURN_MS = 700;

function scanpathDuration(scanpath: Fixation[]): number {
  return scanpath.reduce((sum, f) => sum + TRAVEL_MS + f.duration_ms, 0) + RETURN_MS;
}

/** The cursor glides to each fixation, rests there for its duration, then returns beside the emoji. */
function cursorKeyframes(scanpath: Fixation[]): Keyframe[] {
  const total = scanpathDuration(scanpath);
  const mobile = isMobileScanpath(scanpath);
  const rest = "translate(0px, 0px)";
  const frames: Keyframe[] = [{ transform: rest, offset: 0, easing: "ease-in-out" }];
  let t = 0;
  for (const fixation of scanpath) {
    const { x, y } = toFold(fixation, mobile);
    const dx = ASIDE_LEFT + MONITOR.screenInset + x * MONITOR.screenScale - VISITOR.left - VISITOR.tip;
    const dy = TOP + MONITOR.screenInset + y * MONITOR.screenScale - VISITOR.top - VISITOR.tip;
    const at = `translate(${dx}px, ${dy}px)`;
    t += TRAVEL_MS;
    frames.push({ transform: at, offset: t / total });
    t += fixation.duration_ms;
    frames.push({ transform: at, offset: t / total, easing: "ease-in-out" });
  }
  frames.push({ transform: rest, offset: 1 });
  return frames;
}
