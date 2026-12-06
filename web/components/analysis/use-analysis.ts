"use client";

import { useEffect, useReducer, useState } from "react";
import { INITIAL, isTerminal, parseEnvelope, reduce, type AnalysisState } from "@/lib/analysis/reducer";
import { advance, START, STEPS, visibleStep, type Playhead, type StepId } from "@/lib/analysis/steps";

/**
 * Folds the job's event stream into AnalysisState. The browser's EventSource
 * resends Last-Event-ID on reconnect; a reload replays the log from the start.
 * `lost` is true when the stream can't be opened at all (unknown job).
 */
export function useJobEvents(id: string): { state: AnalysisState; lost: boolean } {
  const [state, dispatch] = useReducer(reduce, INITIAL);
  const [lost, setLost] = useState(false);

  useEffect(() => {
    const source = new EventSource(`/api/jobs/${encodeURIComponent(id)}/events`);
    source.onmessage = (message) => {
      const envelope = parseEnvelope(message.data);
      if (!envelope) return;
      dispatch(envelope);
      if (isTerminal(envelope)) source.close();
    };
    source.onerror = () => {
      if (source.readyState === EventSource.CLOSED) setLost(true);
    };
    return () => source.close();
  }, [id]);

  return { state, lost };
}

/**
 * Walks the step machine toward `reached`, holding each step for its minimum
 * dwell. The playhead survives a reload, so steps already seen don't replay.
 */
export function usePlayhead(id: string, reached: number): StepId | null {
  const [playhead, setPlayhead] = useState<Playhead>(() => restore(id));

  useEffect(() => {
    const now = Date.now();
    const { playhead: next, wakeAt } = advance(playhead, reached, now);
    if (next === playhead && wakeAt === null) return;
    const timer = setTimeout(
      () => setPlayhead((current) => advance(current, reached, Date.now()).playhead),
      next === playhead ? wakeAt! - now : 0,
    );
    return () => clearTimeout(timer);
  }, [playhead, reached]);

  useEffect(() => save(id, playhead), [id, playhead]);

  return visibleStep(playhead, reached);
}

const key = (id: string) => `autoglance:playhead:${id}`;

function restore(id: string): Playhead {
  try {
    const step = parseInt(sessionStorage.getItem(key(id)) ?? "", 10);
    // Clamped: a playhead saved before the machine lost a step can't point past its end.
    return step >= 0 ? { step: Math.min(step, STEPS.length - 1), since: 0 } : START;
  } catch {
    return START;
  }
}

function save(id: string, playhead: Playhead) {
  try {
    if (playhead.step >= 0) sessionStorage.setItem(key(id), String(playhead.step));
  } catch {}
}
