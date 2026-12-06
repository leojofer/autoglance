/**
 * Marks a step whose data came from a stand-in model (stub eyes, fake crowd
 * or fake rewrite) rather than the real one. Small and out of the way.
 */
export function SimulatedTag() {
  return (
    <p
      title="This step ran on a stand-in model, not the real one yet."
      className="pointer-events-auto fixed top-sm left-sm z-10 rounded-full bg-surface px-xs py-[2px] font-body text-[11px] leading-[16px] tracking-[0.04em] text-subtle uppercase"
    >
      Simulated
    </p>
  );
}
