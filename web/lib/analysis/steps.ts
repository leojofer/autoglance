import type { Envelope } from "@/lib/schema.gen";

export type JobEvent = Envelope["event"];

export type Trigger = JobEvent["t"];

export interface Step {
  id: string;
  /** The Paper artboard this step is drawn from. */
  artboard: string;
  trigger: Trigger;
  minDwellMs: number;
}

/**
 * The steps of the analysis sequence, in order. A step becomes reachable
 * when its trigger event arrives. Steps that share a trigger play one after
 * the other, each after the previous one's dwell.
 */
export const STEPS = [
  { id: "skeleton", artboard: "01 — Skeleton", trigger: "page.layout", minDwellMs: 1500 },
  { id: "sales-page", artboard: "02 — Sales page", trigger: "page.captured", minDwellMs: 2000 },
  { id: "monitor", artboard: "03 — Zoom out to monitor", trigger: "attention.map", minDwellMs: 1600 },
  { id: "heat-map", artboard: "04 — Heat map", trigger: "attention.map", minDwellMs: 2500 },
  { id: "visitor", artboard: "05 — Visitor with cursor", trigger: "crowd.hero", minDwellMs: 6500 },
  { id: "crowd", artboard: "06 — 100 visitors", trigger: "crowd.visit", minDwellMs: 3000 },
  { id: "consolidate", artboard: "07 — Consolidate", trigger: "crowd.merged", minDwellMs: 3500 },
  // The demo's "variants" and "pick": the versions are drawn in beside the original, each gets its score, the best comes forward.
  { id: "versions", artboard: "08 — Versions", trigger: "page.version", minDwellMs: 4500 },
  { id: "pick", artboard: "09 — Pick", trigger: "page.improved", minDwellMs: 2400 },
  // Paper's 08 (before/after) and 09 (results) as one screen; its metrics fill in when `results` arrives.
  { id: "results", artboard: "10 — Results", trigger: "page.improved", minDwellMs: 0 },
] as const satisfies readonly Step[];

export type StepId = (typeof STEPS)[number]["id"];

/** Index into STEPS, or -1 for "before the first step". */
export type StepIndex = number;

export const NOT_STARTED: StepIndex = -1;

/** The furthest step that `trigger` makes reachable, or -1 if it unlocks none. */
export function lastStepFor(trigger: Trigger): StepIndex {
  return STEPS.findLastIndex((step) => step.trigger === trigger);
}

/** Which step is on screen, and since when (ms). */
export interface Playhead {
  step: StepIndex;
  since: number;
}

export const START: Playhead = { step: NOT_STARTED, since: 0 };

/**
 * Moves the playhead at most one step toward `reached`. A step is left only
 * after its minimum dwell. Returns the new playhead and when to call again,
 * or null when the playhead has caught up.
 */
export function advance(
  playhead: Playhead,
  reached: StepIndex,
  now: number,
): { playhead: Playhead; wakeAt: number | null } {
  if (playhead.step >= reached) return { playhead, wakeAt: null };
  const leaveAt =
    playhead.step === NOT_STARTED ? now : playhead.since + STEPS[playhead.step].minDwellMs;
  if (now < leaveAt) return { playhead, wakeAt: leaveAt };
  const next = { step: playhead.step + 1, since: now };
  return { playhead: next, wakeAt: next.step < reached ? now + STEPS[next.step].minDwellMs : null };
}

/**
 * The step to render. A playhead restored after a reload can be ahead of the
 * replayed events for a moment, so nothing renders until they catch up.
 */
export function visibleStep(playhead: Playhead, reached: StepIndex): StepId | null {
  if (playhead.step === NOT_STARTED || playhead.step > reached) return null;
  return STEPS[playhead.step].id;
}
