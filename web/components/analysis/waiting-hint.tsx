import type { StepId } from "@/lib/analysis/steps";

/** What the pipeline is doing while the playhead waits on `step`'s successor. */
const NEXT: Partial<Record<StepId, string>> = {
  skeleton: "Opening your page…",
  "sales-page": "Looking at your page…",
  "heat-map": "Finding your visitors…",
  visitor: "Sending in 100 visitors…",
  crowd: "Watching them browse…",
  consolidate: "Rewriting the page…",
  optimized: "Testing the new version on the same visitors…",
};

/** Shown only when the playhead has caught up with the data, so the screen never sits still. */
export function WaitingHint({ step }: { step: StepId }) {
  const text = NEXT[step];
  if (!text) return null;
  return (
    <p
      role="status"
      key={step}
      className="pointer-events-none fixed inset-x-0 bottom-md z-10 text-center font-body text-sm leading-sm text-subtle motion-safe:animate-breathe"
    >
      {text}
    </p>
  );
}
