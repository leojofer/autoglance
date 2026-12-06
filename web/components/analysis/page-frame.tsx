"use client";

import Image from "next/image";
import { useState } from "react";
import type { LayoutBlock, PageCaptured, PageLayout } from "@/lib/schema.gen";

/** Skeleton fills from Paper's "01 — Skeleton": darker for what the eye lands on first. */
const STRONG = "#EEEDEA";
const SOFT = "#F2F1EE";
const STRONG_ROLES = new Set<LayoutBlock["role"]>(["heading", "logo", "button", "price"]);

/** Corner radius caps from the same artboard. Everything else is a pill. */
const RADIUS: Partial<Record<LayoutBlock["role"], number>> = {
  logo: 6,
  heading: 12,
  image: 28,
  video: 28,
  form: 16,
  testimonial: 16,
  group: 16,
};

/**
 * The user's page at its captured viewport, scaled to fit the window. Grey
 * blocks first (01), then the screenshot fades in over them (02).
 */
export function PageFrame({ layout, captured }: { layout: PageLayout; captured: PageCaptured | null }) {
  const { w, h } = layout.viewport;
  const [loaded, setLoaded] = useState(false);
  const px = (value: number) => `calc(${value} * 100cqw / ${w})`;

  return (
    <div className="flex h-dvh w-full items-center justify-center overflow-clip bg-background">
      <div
        className="relative overflow-clip bg-background [container-type:size]"
        style={{ aspectRatio: `${w} / ${h}`, width: `min(100vw, 100dvh * ${w / h})` }}
      >
        <div className="absolute inset-0 animate-fade-in" aria-hidden>
          {layout.blocks
            .filter(({ box }) => box.y < h)
            .map(({ role, box }, i) => (
              <div
                key={i}
                className="absolute"
                style={{
                  left: `${(box.x / w) * 100}%`,
                  top: `${(box.y / h) * 100}%`,
                  width: `${(box.w / w) * 100}%`,
                  height: `${(box.h / h) * 100}%`,
                  borderRadius: px(Math.min(box.h / 2, RADIUS[role] ?? Infinity)),
                  backgroundColor: STRONG_ROLES.has(role) ? STRONG : SOFT,
                }}
              />
            ))}
        </div>
        {captured && (
          <Image
            src={captured.fold}
            alt=""
            fill
            unoptimized
            priority
            onLoad={() => setLoaded(true)}
            className={`object-cover object-top transition-opacity duration-700 ease-out ${loaded ? "opacity-100" : "opacity-0"}`}
          />
        )}
      </div>
    </div>
  );
}
