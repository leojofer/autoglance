"use client";

import { useEffect, useRef } from "react";
import { FOLD, type HeatCell } from "@/lib/analysis/heat";
import type { Fixation, PageLayout } from "@/lib/schema.gen";
import { ColorBar, Fixations, HeatField } from "./heat-field";
import { GazeDot, Monitor, Screenshot } from "./monitor";
import { PersonaFigure } from "./persona-figure";
import { Skeleton } from "./skeleton";

/** Paper artboards 03–05, in artboard px. */
const MONITOR = { w: 996, h: 754, screenInset: 18, screenScale: 960 / 1440 };
const CENTRED_LEFT = (1440 - MONITOR.w) / 2;
const ASIDE_LEFT = 72;
const TOP = (900 - MONITOR.h) / 2;
/** `gaze` is where the green dot rests in the visitor's box, beside the figure; it glides from there. */
const VISITOR = { left: 1120, top: 300, gaze: 24 };

export interface SceneVisitor {
  avatar: string;
  /** Varies the drawn figure's skin and shirt; stable per visitor. */
  seed?: string | number;
  /** Who this is, for screen readers. */
  label: string;
  /** Animated once, then the gaze dot rests beside the figure. */
  scanpath?: Fixation[];
}

/**
 * Where the page sits on the artboard:
 * - full: the screen fills the artboard, as the page itself (01–02),
 * - monitor: the monitor centred (03–04),
 * - aside: the monitor moved left to make room for a visitor (05).
 */
export type SceneMode = "full" | "monitor" | "aside";

/** Monitor transforms per mode, origin at the monitor's top-left. Transform only, so moves stay on the GPU. */
const FULL_SCALE = 1440 / 960;
const TRANSFORM: Record<SceneMode, string> = {
  full: `translate(${-(CENTRED_LEFT + MONITOR.screenInset * FULL_SCALE)}px, ${-(TOP + MONITOR.screenInset * FULL_SCALE)}px) scale(${FULL_SCALE})`,
  monitor: "none",
  aside: `translateX(${ASIDE_LEFT - CENTRED_LEFT}px)`,
};

/**
 * The page scene of 01–05 and of 07's merged monitor. One element across
 * 01–05: the skeleton, the screenshot over it, the monitor pulling back
 * from the screen, the heat map and the visitor all happen to the same nodes,
 * so nothing remounts and the screenshot never reloads.
 */
export function VisitorScene({
  src,
  heat,
  visitor,
  mode = visitor ? "aside" : "monitor",
  skeleton,
  waiting = false,
  annotate = null,
}: {
  src: string | null;
  heat: HeatCell[] | null;
  /** The warmest cell's share of the page's attention: crosshairs on the peaks and the colour bar beside the monitor (04). */
  annotate?: { peak: number } | null;
  visitor: SceneVisitor | null;
  mode?: SceneMode;
  /** Drawn under the screenshot until it has loaded (01). */
  skeleton?: PageLayout;
  /** The next stage hasn't reported yet: keep something gently moving. */
  waiting?: boolean;
}) {
  return (
    <div className="relative h-[900px] w-[1440px]">
      <Monitor
        className="absolute origin-top-left transition-transform duration-[900ms] ease-[cubic-bezier(0.65,0,0.35,1)] will-change-transform motion-reduce:transition-none"
        style={{ width: MONITOR.w, top: TOP, left: CENTRED_LEFT, transform: TRANSFORM[mode] }}
      >
        <div
          className={`absolute inset-0 ${waiting ? "motion-safe:animate-[drift_7s_ease-in-out_infinite_alternate]" : ""}`}
        >
          {skeleton && <Skeleton layout={skeleton} shimmer={!src} />}
          {src && <Screenshot src={src} fadeIn />}
        </div>
        <HeatField
          cells={heat ?? []}
          className={`transition-opacity duration-[1400ms] ease-out ${heat ? "opacity-100" : "opacity-0"}`}
        />
        {heat && annotate && (
          <div className="landing-heat-in absolute inset-0">
            <Fixations cells={heat} peak={annotate.peak} />
          </div>
        )}
      </Monitor>
      {annotate && (
        <ColorBar
          peak={annotate.peak}
          className="landing-heat-in"
          style={{ left: CENTRED_LEFT + MONITOR.w + 29, top: TOP + MONITOR.screenInset, height: 600 }}
        />
      )}
      {visitor && <Visitor visitor={visitor} />}
    </div>
  );
}

function Visitor({ visitor }: { visitor: SceneVisitor }) {
  return (
    <div
      role="img"
      aria-label={visitor.label}
      className="absolute h-[260px] w-[260px] motion-safe:animate-visitor-in"
      style={{ left: VISITOR.left, top: VISITOR.top }}
    >
      <GlidingGaze scanpath={visitor.scanpath} />
      <PersonaFigure avatar={visitor.avatar} seed={visitor.seed} className="absolute top-[52px] left-[40px] h-[170px] w-[160px]" />
    </div>
  );
}

const LEAD_SIZE = 46;
/** The trail: ghost dots running the same path a little later each, smaller and fainter, so they read as one soft streak. */
const TRAIL = Array.from({ length: 10 }, (_, i) => {
  const k = (i + 1) / 10;
  return { lagMs: 26 * (i + 1), size: LEAD_SIZE * 0.8 * (1 - 0.6 * k), opacity: 0.5 * (1 - k) ** 1.4 };
});

/**
 * A green dot that glides along the hero's scanpath, resting on each fixation
 * for its dwell, with a fading gradient trail behind it; then it settles back
 * beside the figure. The trail catches up and hides under the dot whenever it rests.
 */
function GlidingGaze({ scanpath }: { scanpath?: Fixation[] }) {
  const lead = useRef<HTMLDivElement>(null);
  const trail = useRef<(HTMLDivElement | null)[]>([]);

  useEffect(() => {
    const path = scanpath && aboveFold(scanpath);
    if (!path?.length || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const keyframes = gazeKeyframes(path);
    const duration = scanpathDuration(path);
    const animations = [lead.current, ...trail.current].map((dot, i) =>
      dot?.animate(keyframes, {
        duration,
        delay: 900 + (i === 0 ? 0 : TRAIL[i - 1].lagMs),
        easing: "linear",
        fill: "both",
      }),
    );
    return () => animations.forEach((animation) => animation?.cancel());
  }, [scanpath]);

  return (
    <>
      <div aria-hidden className="absolute inset-0" style={{ filter: "blur(3px)" }}>
        {TRAIL.toReversed().map(({ size, opacity }, j) => {
          const i = TRAIL.length - 1 - j;
          return (
            <GazeDot
              key={i}
              ref={(el) => {
                trail.current[i] = el;
              }}
              size={size}
              kind="trail"
              style={{ left: VISITOR.gaze, top: VISITOR.gaze, opacity }}
            />
          );
        })}
      </div>
      <GazeDot ref={lead} size={LEAD_SIZE} style={{ left: VISITOR.gaze, top: VISITOR.gaze }} />
    </>
  );
}

/** The fixations on the first screen: the hero's scanpath for the viewport the monitor shows. */
function aboveFold(scanpath: Fixation[]): Fixation[] {
  return scanpath.filter((fixation) => fixation.y < FOLD.h);
}

const TRAVEL_MS = 320;
const RETURN_MS = 700;

function scanpathDuration(scanpath: Fixation[]): number {
  return scanpath.reduce((sum, f) => sum + TRAVEL_MS + f.duration_ms, 0) + RETURN_MS;
}

/** The gaze glides to each fixation, rests there for its duration, then returns beside the figure. */
function gazeKeyframes(scanpath: Fixation[]): Keyframe[] {
  const total = scanpathDuration(scanpath);
  const rest = "translate(0px, 0px)";
  const frames: Keyframe[] = [{ transform: rest, offset: 0, easing: "ease-in-out" }];
  let t = 0;
  for (const fixation of scanpath) {
    const { x, y } = fixation;
    const dx = ASIDE_LEFT + MONITOR.screenInset + x * MONITOR.screenScale - VISITOR.left - VISITOR.gaze;
    const dy = TOP + MONITOR.screenInset + y * MONITOR.screenScale - VISITOR.top - VISITOR.gaze;
    const at = `translate(${dx}px, ${dy}px)`;
    t += TRAVEL_MS;
    frames.push({ transform: at, offset: t / total });
    t += fixation.duration_ms;
    frames.push({ transform: at, offset: t / total, easing: "ease-in-out" });
  }
  frames.push({ transform: rest, offset: 1 });
  return frames;
}
