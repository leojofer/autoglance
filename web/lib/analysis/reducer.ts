import type {
  AttentionMap,
  CrowdHero,
  CrowdMerged,
  CrowdVisit,
  JobError,
  PageCaptured,
  PageFound,
  PageLayout,
  Results,
} from "@/lib/schema.gen";
import { PENDING_EVENT_TYPES, type Envelope, type PageImproved } from "./pending-events";
import { lastStepFor, NOT_STARTED, type StepIndex } from "./steps";

export interface AnalysisState {
  /** The last applied `seq`. Envelopes at or below it are duplicates. */
  seq: number;
  found: PageFound | null;
  layout: PageLayout | null;
  captured: PageCaptured | null;
  attention: AttentionMap | null;
  hero: CrowdHero | null;
  /** Crowd visits in arrival order, at most one per visitor index. */
  visits: CrowdVisit[];
  merged: CrowdMerged | null;
  improved: PageImproved | null;
  results: Results | null;
  /** Terminal: once set, later events are ignored. */
  error: JobError | null;
  /** The furthest step whose trigger has arrived. */
  reached: StepIndex;
}

export const INITIAL: AnalysisState = {
  seq: -1,
  found: null,
  layout: null,
  captured: null,
  attention: null,
  hero: null,
  visits: [],
  merged: null,
  improved: null,
  results: null,
  error: null,
  reached: NOT_STARTED,
};

export function reduce(state: AnalysisState, { seq, event }: Envelope): AnalysisState {
  if (seq <= state.seq || state.error) return state;
  const next = { ...state, seq, reached: Math.max(state.reached, lastStepFor(event.t)) };
  switch (event.t) {
    case "page.found":
      return { ...next, found: event };
    case "page.layout":
      return { ...next, layout: event };
    case "page.captured":
      return { ...next, captured: event };
    case "attention.map":
      return { ...next, attention: event };
    case "crowd.hero":
      return { ...next, hero: event };
    case "crowd.visit":
      return state.visits.some((visit) => visit.i === event.i)
        ? next
        : { ...next, visits: [...state.visits, event] };
    case "crowd.merged":
      return { ...next, merged: event };
    case "page.improved":
      return { ...next, improved: event };
    case "results":
      return { ...next, results: event };
    case "error":
      return { ...next, error: event };
    case "done":
      return next;
  }
}

const EVENT_TYPES = new Set<string>([
  "page.found",
  "page.layout",
  "page.captured",
  "attention.map",
  "crowd.hero",
  "crowd.visit",
  "crowd.merged",
  "results",
  "error",
  "done",
  // PENDING: accepted ahead of schema.py; see pending-events.ts.
  ...PENDING_EVENT_TYPES,
]);

/** The last event of a job's log: nothing follows it. */
export function isTerminal({ event }: Envelope): boolean {
  return event.t === "error" || event.t === "done";
}

/** Parses one SSE `data` payload. Returns null for anything this client can't apply. */
export function parseEnvelope(data: string): Envelope | null {
  let value: unknown;
  try {
    value = JSON.parse(data);
  } catch {
    return null;
  }
  if (typeof value !== "object" || value === null) return null;
  const { seq, event } = value as { seq?: unknown; event?: { t?: unknown } };
  if (!Number.isInteger(seq) || typeof event?.t !== "string" || !EVENT_TYPES.has(event.t)) {
    return null;
  }
  return value as Envelope;
}
