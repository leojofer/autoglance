"use client";

import { useLayoutEffect, useRef, useState, type ReactNode } from "react";

/** Paper's artboard size. Scenes are laid out in its px and scaled to fit the window. */
export const ARTBOARD = { w: 1440, h: 900 };

/**
 * A 1440×900 artboard, scaled to fit the window and centred, like
 * PageFrame's box, so 02 → 03 starts from the same frame.
 */
export function Stage({
  children,
  label,
  clear = false,
}: {
  children: ReactNode;
  label?: string;
  /** No white behind the artboard, so a scene that brings its own backdrop can fade it in over the last one. */
  clear?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(0);

  useLayoutEffect(() => {
    const element = ref.current!;
    const fit = () => setScale(Math.min(element.clientWidth / ARTBOARD.w, element.clientHeight / ARTBOARD.h));
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return (
    <main ref={ref} aria-label={label} className={`relative h-dvh w-full overflow-clip ${clear ? "" : "bg-background"}`}>
      <div
        className="absolute top-1/2 left-1/2 h-[900px] w-[1440px] overflow-clip"
        style={{ transform: `translate(-50%, -50%) scale(${scale})`, visibility: scale ? undefined : "hidden" }}
      >
        {children}
      </div>
    </main>
  );
}
