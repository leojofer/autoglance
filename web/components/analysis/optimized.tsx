"use client";

import Image from "next/image";
import { useState } from "react";
import type { PageImproved } from "@/lib/schema.gen";

type Op = PageImproved["ops"][number];

const OP_LABELS: Record<Op["op"], string> = {
  replace_text: "Rewrite",
  restyle: "Restyle",
  move: "Move",
  clone: "Repeat",
  insert: "Add",
  remove: "Remove",
};

/**
 * Paper's 08: the improved page full-bleed, at the same fitted box as 02.
 * The ops sit on top with accept/discard toggles; for now they only change
 * the local selection.
 */
export function Optimized({ improved }: { improved: PageImproved }) {
  const [kept, setKept] = useState(() => new Set(improved.ops.map((op) => op.op_id)));
  const toggle = (id: string) =>
    setKept((current) => {
      const next = new Set(current);
      if (!next.delete(id)) next.add(id);
      return next;
    });

  return (
    <main className="relative flex h-dvh w-full items-start justify-center tablet:items-center overflow-clip bg-background">
      <div
        className="relative overflow-clip motion-safe:animate-fade-in"
        style={{ aspectRatio: "1440 / 900", width: "min(100vw, 100dvh * 1.6)" }}
      >
        <Image src={improved.fold} alt="The improved page" fill unoptimized priority className="object-cover object-top" />
      </div>
      <section
        aria-label="Changes"
        className="absolute inset-x-sm bottom-sm flex max-h-[60dvh] flex-col gap-sm overflow-y-auto rounded-md bg-background p-[20px] shadow-[0_12px_40px_rgb(17_17_17/0.14)] motion-safe:animate-panel-in tablet:inset-x-auto tablet:right-md tablet:bottom-md tablet:w-[380px]"
      >
        <h2 className="font-display text-base leading-base font-ultrabold tracking-normal text-foreground">
          {improved.ops.length} changes
        </h2>
        <ul className="flex flex-col gap-sm">
          {improved.ops.map((op) => {
            const on = kept.has(op.op_id);
            return (
              <li key={op.op_id} className="flex items-start gap-sm">
                <div className={`flex grow flex-col gap-[2px] transition-opacity ${on ? "" : "opacity-45"}`}>
                  <span className="font-body text-[12px] leading-[16px] tracking-[0.04em] text-subtle uppercase">
                    {OP_LABELS[op.op]}
                  </span>
                  <span className="font-body text-sm leading-sm text-foreground">{op.rationale}</span>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={on}
                  aria-label={`Keep: ${op.rationale}`}
                  onClick={() => toggle(op.op_id)}
                  className={`relative mt-[2px] h-[24px] w-[40px] shrink-0 rounded-full transition-colors ${on ? "bg-on-background" : "bg-muted"}`}
                >
                  <span
                    className={`absolute top-[3px] left-[3px] size-[18px] rounded-full bg-on-primary transition-transform ${on ? "translate-x-[16px]" : ""}`}
                  />
                </button>
              </li>
            );
          })}
        </ul>
      </section>
    </main>
  );
}
