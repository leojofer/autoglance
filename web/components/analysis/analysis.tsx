"use client";

import { Wordmark } from "@/components/brand";
import { ErrorState } from "./error-state";
import { PageFrame } from "./page-frame";
import { useJobEvents, usePlayhead } from "./use-analysis";

export default function Analysis({ id }: { id: string }) {
  const { state, lost } = useJobEvents(id);
  const step = usePlayhead(id, state.reached);

  if (state.error) return <ErrorState code={state.error.code} />;
  if (lost) return <ErrorState code="internal" />;
  if (step === null || !state.layout) return <Wordmark className="animate-breathe" />;
  return <PageFrame layout={state.layout} captured={step === "skeleton" ? null : state.captured} />;
}
