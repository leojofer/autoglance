import type { StepId } from "@/lib/analysis/steps";

/** What the pipeline is doing while the playhead waits on `step`'s successor. */
const NEXT: Partial<Record<StepId, string>> = {
  skeleton: "Opening your page…",
  "sales-page": "Looking at your page…",
  "heat-map": "Finding your visitors…",
  visitor: "Sending in 100 visitors…",
  crowd: "Watching them browse…",
  consolidate: "Writing four new versions…",
  versions: "Testing each version on the same 100 visitors…",
};

/** Shown only when the playhead has caught up with the data, so the screen never sits still. */
export function WaitingHint({ step, dark = false }: { step: StepId; dark?: boolean }) {
  const text = NEXT[step];
  if (!text) return null;
  return (
    <p
      role="status"
      key={step}
      className={`pointer-events-none fixed inset-x-0 bottom-md z-10 text-center font-body text-sm leading-sm motion-safe:animate-breathe ${dark ? "text-on-night/60" : "text-subtle"}`}
    >
      {text}
    </p>
  );
}
