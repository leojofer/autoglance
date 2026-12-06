"use client";

import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Wordmark } from "@/components/brand";
import { foldCells, foldPeak, type HeatCell } from "@/lib/analysis/heat";
import type { AnalysisState } from "@/lib/analysis/reducer";
import { STEPS, type StepId } from "@/lib/analysis/steps";
import { Backdrop } from "./backdrop";
import { Crowd } from "./crowd";
import { ErrorState } from "./error-state";
import { Results } from "./results";
import { SimulatedTag } from "./simulated-tag";
import { Stage } from "./stage";
import { useJobEvents, usePlayhead } from "./use-analysis";
import { Versions } from "./versions";
import { VisitorScene, type SceneMode } from "./visitor-scene";
import { WaitingHint } from "./waiting-hint";

/**
 * Steps that share one scene element. Within a scene, steps change by
 * animating the same nodes; between scenes, the old one fades out over the
 * new one, so there is never a hard cut or a blank frame.
 */
const SCENE: Record<StepId, string> = {
  skeleton: "page",
  "sales-page": "page",
  monitor: "page",
  "heat-map": "page",
  visitor: "page",
  crowd: "crowd",
  consolidate: "crowd",
  versions: "versions",
  pick: "versions",
  results: "results",
};
const LEAVE_MS = 600;

export default function Analysis({ id }: { id: string }) {
  const { state, lost } = useJobEvents(id);
  const step = usePlayhead(id, state.reached);
  const loading = !state.error && !lost && (step === null || !state.layout || step === "skeleton");
  // The backdrop stays at one place in the tree, so its drift never restarts between the wordmark and 01.
  return (
    <>
      <Sequence step={step} state={state} lost={lost} />
      <Backdrop on={loading} />
    </>
  );
}

function Sequence({ step, state, lost }: { step: StepId | null; state: AnalysisState; lost: boolean }) {
  const attention = useMemo(() => state.attention && foldCells(state.attention.grid), [state.attention]);

  if (state.error) return <ErrorState code={state.error.code} />;
  if (lost) return <ErrorState code="internal" />;
  if (step === null || !state.layout) return <Wordmark className="animate-[fade-in_500ms_ease-out_both,breathe_2400ms_500ms_ease-in-out_infinite]" />;
  const waiting = STEPS.findIndex((s) => s.id === step) === state.reached && step !== "results";

  return (
    <>
      <Crossfade sceneKey={SCENE[step]}>
        <Scene step={step} state={state} attention={attention} waiting={waiting} />
      </Crossfade>
      {isSimulated(step, state) && <SimulatedTag />}
      {waiting && <WaitingHint step={step} dark={SCENE[step] === "crowd"} />}
    </>
  );
}

/** Keeps the previous scene on screen, fading out, while the next one animates in. */
function Crossfade({ sceneKey, children }: { sceneKey: string; children: ReactNode }) {
  const [shown, setShown] = useState({ key: sceneKey, node: children });
  const [leaving, setLeaving] = useState<{ key: string; node: ReactNode } | null>(null);

  if (shown.key !== sceneKey) {
    setLeaving(shown);
    setShown({ key: sceneKey, node: children });
  } else if (shown.node !== children) {
    setShown({ key: sceneKey, node: children });
  }

  useEffect(() => {
    if (!leaving) return;
    const timer = setTimeout(() => setLeaving(null), LEAVE_MS);
    return () => clearTimeout(timer);
  }, [leaving]);

  // One keyed list: the scene that leaves keeps its React instance (only its
  // wrapper's class changes), so its animations don't restart as it fades.
  const scenes = leaving ? [leaving, shown] : [shown];
  return (
    <div className="relative h-dvh w-full overflow-clip bg-background">
      {scenes.map((scene) => {
        const out = scene !== shown;
        return (
          <div
            key={scene.key}
            aria-hidden={out || undefined}
            className={`absolute inset-0 ${out ? "pointer-events-none animate-fade-out" : ""}`}
          >
            {scene.node}
          </div>
        );
      })}
    </div>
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
    case "versions":
    case "pick":
      return state.versions.some((version) => version.simulated) || state.scores.some((score) => score.simulated);
    case "results":
      return Boolean(state.improved?.simulated || state.results?.simulated);
  }
}

const MODE: Partial<Record<StepId, SceneMode>> = {
  skeleton: "full",
  "sales-page": "full",
  monitor: "monitor",
  "heat-map": "monitor",
  visitor: "aside",
};

function Scene({
  step,
  state,
  attention: heat,
  waiting,
}: {
  step: StepId;
  state: AnalysisState;
  attention: HeatCell[] | null;
  waiting: boolean;
}) {
  const { layout, captured, attention, hero, visits, merged, versions, scores, improved, results } = state;
  switch (step) {
    case "skeleton":
    case "sales-page":
    case "monitor":
    case "heat-map":
    case "visitor":
      // One element across 01–05: the page becomes a monitor, gets its heat map, then moves aside for the visitor.
      return (
        <Stage label="Where people look first">
          <VisitorScene
            src={step === "skeleton" ? null : captured!.fold}
            skeleton={layout!}
            mode={MODE[step]}
            waiting={waiting}
            heat={step === "heat-map" || step === "visitor" ? heat : null}
            annotate={step === "heat-map" && attention ? { peak: foldPeak(attention.grid) } : null}
            visitor={
              step === "visitor" && hero
                ? {
                    avatar: hero.persona.avatar,
                    seed: hero.persona.seed,
                    label: `${hero.persona.name}: ${hero.persona.bio}`,
                    scanpath: hero.scanpath,
                  }
                : null
            }
          />
        </Stage>
      );
    case "crowd":
    case "consolidate":
      // One scene: the grid stays put while the merged page comes forward.
      return (
        <Crowd
          thumb={captured!.thumb}
          fold={captured!.fold}
          visits={visits}
          hero={hero}
          merged={step === "consolidate" ? merged : null}
        />
      );
    case "versions":
    case "pick":
      return (
        <Versions
          fold={captured!.fold}
          merged={merged!}
          versions={versions}
          scores={scores}
          picked={step === "pick" ? (improved?.version ?? null) : null}
        />
      );
    case "results":
      return (
        <Results
          before={captured!.fold}
          tree={captured!.tree}
          improved={improved!}
          results={results}
          tested={versions.length}
          hasPrice={layout!.blocks.some((block) => block.role === "price")}
        />
      );
  }
}
