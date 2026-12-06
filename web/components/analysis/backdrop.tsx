"use client";

import { useState } from "react";

/**
 * Light drifting over the opening wait, from the wordmark until the
 * screenshot replaces 01's skeleton. Three soft burgundy and grey pools,
 * multiplied over whatever is on screen so the white page tints without
 * covering it. Only transforms animate; under reduced motion they sit still.
 * When `on` turns off the light fades out with the screenshot's fade-in,
 * then unmounts.
 */
export function Backdrop({ on }: { on: boolean }) {
  const [gone, setGone] = useState(false);
  if (gone) return null;
  return (
    <div
      aria-hidden
      onTransitionEnd={() => !on && setGone(true)}
      className={`pointer-events-none fixed inset-0 z-[5] overflow-clip mix-blend-multiply transition-opacity duration-[900ms] ease-out ${on ? "opacity-100" : "opacity-0"}`}
    >
      <Pool className="-top-[25vmax] -left-[20vmax] motion-safe:animate-wander-a" color="color-mix(in srgb, var(--color-on-background) 10%, transparent)" />
      <Pool className="-right-[25vmax] -bottom-[25vmax] motion-safe:animate-wander-b" color="color-mix(in srgb, var(--color-on-background) 8%, transparent)" />
      <Pool className="top-[10vh] left-[20vw] motion-safe:animate-wander-c" color="color-mix(in srgb, var(--color-muted) 35%, transparent)" />
    </div>
  );
}

function Pool({ className, color }: { className: string; color: string }) {
  return (
    <div
      className={`absolute size-[70vmax] rounded-full will-change-transform ${className}`}
      style={{ backgroundImage: `radial-gradient(closest-side, ${color}, transparent)` }}
    />
  );
}
