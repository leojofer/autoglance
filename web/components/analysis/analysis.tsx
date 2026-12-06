"use client";

import { useMemo } from "react";
import { Wordmark } from "@/components/brand";
import { foldCells } from "@/lib/analysis/heat";
import type { AnalysisState } from "@/lib/analysis/reducer";
import { STEPS, type StepId } from "@/lib/analysis/steps";
import { Consolidate, CrowdGrid } from "./crowd";
import { ErrorState } from "./error-state";
import { Optimized } from "./optimized";
import { PageFrame } from "./page-frame";
import { Results } from "./results";
import { SimulatedTag } from "./simulated-tag";
import { Stage } from "./stage";
import { useJobEvents, usePlayhead } from "./use-analysis";
import { VisitorScene } from "./visitor-scene";
import { WaitingHint } from "./waiting-hint";

export default function Analysis({ id }: { id: string }) {
  const { state, lost } = useJobEvents(id);
  const step = usePlayhead(id, state.reached);
  const attention = useMemo(() => state.attention && foldCells(state.attention.grid), [state.attention]);

  if (state.error) return <ErrorState code={state.error.code} />;
  if (lost) return <ErrorState code="internal" />;
  if (step === null || !state.layout) return <Wordmark className="animate-breathe" />;

  return (
    <>
      <Scene step={step} state={state} attention={attention} />
      {isSimulated(step, state) && <SimulatedTag />}
      {STEPS.findIndex((s) => s.id === step) === state.reached && <WaitingHint step={step} />}
    </>
  );
}

/** Whether the data on screen at `step` came from a stand-in model. */
function isSimulated(step: StepId, state: AnalysisState): boolean {
  switch (step) {
    case "skeleton":
    case "sales-page":
      return false;
    case "monitor":
    case "heat-map":
      return Boolean(state.attention?.simulated);
    case "visitor":
      return Boolean(state.hero?.simulated);
    case "crowd":
      return state.visits.some((visit) => visit.simulated);
    case "consolidate":
      return Boolean(state.merged?.simulated);
    case "optimized":
      return Boolean(state.improved?.simulated);
    case "results":
      return Boolean(state.results?.simulated);
  }
}

function Scene({
  step,
  state,
  attention,
}: {
  step: StepId;
  state: AnalysisState;
  attention: ReturnType<typeof foldCells> | null;
}) {
  const { captured, hero, visits, merged, improved, results } = state;
  switch (step) {
    case "skeleton":
      return <PageFrame layout={state.layout!} captured={null} />;
    case "sales-page":
      return <PageFrame layout={state.layout!} captured={captured} />;
    case "monitor":
    case "heat-map":
    case "visitor":
      // One element across 03–05, so the monitor glides aside instead of remounting.
      return (
        <Stage label="Where people look first">
          <VisitorScene
            src={captured!.fold}
            zoomIn
            heat={step === "monitor" ? null : attention}
            visitor={
              step === "visitor" && hero
                ? {
                    avatar: hero.persona.avatar,
                    label: `${hero.persona.name}: ${hero.persona.bio}`,
                    scanpath: hero.scanpath,
                  }
                : null
            }
          />
        </Stage>
      );
    case "crowd":
      return <CrowdGrid thumb={captured!.thumb} visits={visits} />;
    case "consolidate":
      return <Consolidate thumb={captured!.thumb} fold={captured!.fold} visits={visits} merged={merged!} hero={hero} />;
    case "optimized":
      return <Optimized before={captured!.fold} improved={improved!} />;
    case "results":
      return <Results results={results!} fold={improved?.fold ?? captured!.fold} />;
  }
}
